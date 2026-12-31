"""Loopback scan progress, cancellation and cache isolation on a synthetic home."""
import json
import threading
from http.client import HTTPConnection
from unittest.mock import patch

from fixtures_cleaner import FakeHome, write
from aicleaner import scan_units
from aicleaner.server import serve


class TestWebProgress(FakeHome):
    def setUp(self):
        super().setUp()
        write(self.h(".claude", "cache", "blob"), 512)
        write(self.h(".codex", "log", "old.log"), 1024)
        self.app, self.server, _ = serve(0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.wait_idle)

    def wait_idle(self):
        self.assertTrue(self.app.busy.acquire(timeout=10))
        self.app.busy.release()

    def api(self, path, body=None, *, status=200, token=True, host=None):
        headers = {"X-Token": self.app.token} if token else {}
        if host:
            headers["Host"] = host
        conn = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            payload = None if body is None else json.dumps(body)
            conn.request("GET" if body is None else "POST", "/api/" + path, payload, headers)
            with conn.getresponse() as response:
                self.assertEqual(response.status, status)
                return json.load(response)
        finally:
            conn.close()

    def test_progress_and_stop_require_host_and_token(self):
        self.api("scan/progress", token=False, status=401)
        self.api("scan/progress", host="invalid.local", status=403)
        self.api("scan/stop", {}, token=False, status=403)
        self.api("scan/stop", {}, host="invalid.local", status=403)
        self.assertFalse(self.api("scan/stop", {})["ok"])

    def test_partial_refresh_stop_and_retry(self):
        original = self.app.scanner.scan()
        write(self.h(".claude", "cache", "blob"), 2048)
        started, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        scan = scan_units.scan_unit

        def pause(unit, **kwargs):
            if unit == "codex":
                started.set()
                release.wait(timeout=5)
            return scan(unit, **kwargs)

        with patch.object(scan_units, "scan_unit", side_effect=pause):
            self.assertTrue(self.api("scan", {})["ok"])
            self.assertTrue(started.wait(timeout=5))
            state = self.api("scan/progress")
            active = state["scan"]
            self.assertEqual(active["current"], "Codex")
            self.assertEqual(active["bytes"], 2048)
            self.assertEqual(active["cached_at"], original["scanned_at"])
            self.assertEqual({i["id"]: i["total"] for i in state["partial"]["items"]},
                             {"cc_cache": 2048, "cx_logs": 1024})
            self.assertIsNone(self.api("scan/progress?after=" + state["cursor"])["partial"])
            self.assertEqual(self.api("result"), original)
            self.assertFalse(self.api("scan", {})["ok"])
            self.assertFalse(self.api("scan/stop", {"scan_id": "stale"})["ok"])
            self.assertTrue(self.api("scan/stop", {"scan_id": active["scan_id"]})["ok"])
            release.set()
            self.wait_idle()
        self.assertEqual(self.api("status")["scan"]["phase"], "cancelled")
        self.assertEqual(self.api("result"), original)
        self.assertTrue(self.api("scan", {})["ok"])
        self.wait_idle()
        done = self.api("scan/progress")["scan"]
        self.assertEqual(done["phase"], "done")
        self.assertEqual(done["total"], done["done"])
        self.assertEqual(done["bytes"], 3072)
        self.assertNotEqual(done["scan_id"], active["scan_id"])
        self.assertEqual(sum(i["total"] for i in self.api("result")["items"]), 3072)

    def test_errors_are_reported_and_other_units_continue(self):
        scan = scan_units.scan_unit

        def fail(unit, **kwargs):
            if unit == "claude_code":
                raise PermissionError()
            if unit == "claude_desktop":
                raise OSError("test failure")
            return scan(unit, **kwargs)

        with patch.object(scan_units, "scan_unit", side_effect=fail):
            self.assertTrue(self.api("scan", {})["ok"])
            self.wait_idle()
        done = self.api("scan/progress")["scan"]
        self.assertEqual(done["phase"], "done")
        self.assertEqual(done["bytes"], 1024)
        denied, error = done["issues"]
        self.assertTrue(denied["permission_required"])
        self.assertTrue(denied["grant_hint"])
        self.assertEqual(error["error"], "test failure")
