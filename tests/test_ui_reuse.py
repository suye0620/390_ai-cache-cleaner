"""Loopback UI registration and reuse; no external browser or real home."""
import io
import json
import os
import stat
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from fixtures_cleaner import FakeHome
from aicleaner import cli, mcp_server, server


class TestUIReuse(FakeHome):
    def setUp(self):
        super().setUp()
        self.record = Path(self.root, "cache", "ui-server.json")

    def start_ui(self, port=0):
        _, httpd, url = server.serve(port)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return url

    def test_ui_record_lifetime(self):
        self.assertIsNone(server.running_ui_url())
        _, httpd, url = server.serve()
        try:
            self.assertEqual(json.loads(self.record.read_bytes()), {"url": url, "pid": os.getpid()})
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(self.record.stat().st_mode), 0o600)
            self.assertEqual(server.running_ui_url(), url)
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertFalse(self.record.exists())

    def test_close_only_removes_own_record(self):
        _, httpd, _ = server.serve()
        try:
            url = self.start_ui()
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(server.running_ui_url(), url)

    def test_symlink_record_not_used_or_replaced(self):
        self.record.parent.mkdir()
        target = Path(self.root, "untouched")
        target.write_bytes(b'{"pid":1,"url":"http://127.0.0.1:1234/"}')
        try:
            self.record.symlink_to(target)
        except OSError as exc:
            self.skipTest(str(exc))
        with patch.object(server, "HTTPConnection") as conn:
            self.start_ui()
            self.assertIsNone(server.running_ui_url())
            conn.assert_not_called()
        self.assertTrue(self.record.is_symlink())
        self.assertEqual(json.loads(target.read_bytes())["pid"], 1)

    def test_strict_loopback_probe(self):
        self.record.parent.mkdir()
        with patch.object(server, "HTTPConnection") as conn:
            for url in ("http://example.org/", "http://127.0.0.1:65536/",
                        "http://127.0.0.1:80@other.host/", "http://127.0.0.1:80/path", None):
                self.record.write_text(json.dumps({"url": url, "pid": 42}), encoding="utf-8")
                self.assertIsNone(server.running_ui_url())
            conn.assert_not_called()
            url = "http://127.0.0.1:80/"
            self.record.write_text(json.dumps({"url": url, "pid": 42}), encoding="utf-8")
            response = conn.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.getheader.return_value = "Unrelated"
            self.assertIsNone(server.running_ui_url())
            conn.assert_called_once_with("127.0.0.1", 80, timeout=0.3)
            conn.return_value.request.assert_called_once_with("GET", "/", headers={"Host": "127.0.0.1:80"})
            conn.return_value.request.side_effect = TimeoutError
            self.assertIsNone(server.running_ui_url())

    def test_concurrent_clicks_start_one_server(self):
        spawn = Mock(side_effect=self.start_ui)
        barrier = threading.Barrier(2)

        def click():
            barrier.wait(timeout=5)
            return server.open_ui(spawn=spawn)

        with patch("webbrowser.open", return_value=True) as browser, ThreadPoolExecutor(2) as pool:
            clicks = [pool.submit(click) for _ in range(2)]
            expected = clicks[0].result()
            self.assertEqual(clicks[1].result(), expected)
        self.assertEqual(expected, (server.running_ui_url(), True))
        spawn.assert_called_once_with(0)
        self.assertEqual(browser.call_count, 2)

    def test_mcp_and_cli_reuse(self):
        url = self.start_ui()
        with patch("webbrowser.open", return_value=True) as browser, \
                patch.object(mcp_server, "_spawn_ui") as mcp_spawn, patch.object(server, "_spawn_ui") as spawn:
            data = mcp_server._open_ui(launch_browser=True)["structuredContent"]
            self.assertTrue(data["browser_opened"])
            self.assertEqual(data["ui_url"], url)
            with patch("sys.argv", ["app.py", "--open-ui"]), redirect_stdout(io.StringIO()):
                self.assertIn(cli.main(), (0, None))
        self.assertEqual([call.args for call in browser.call_args_list], [(url,), (url,)])
        mcp_spawn.assert_not_called()
        spawn.assert_not_called()
