"""Tray, terminal and plugin checks without a desktop session or real home."""
import io
import json
import os
import shlex
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from queue import Queue
from unittest.mock import Mock, patch

from fixtures_cleaner import PROJECT, FakeHome
from aicleaner import tray


class TestTray(FakeHome):
    def test_no_backend_guide_and_snippets(self):
        before = self.snapshot()
        with patch.dict(sys.modules, {"pystray": None}), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(tray.run_tray(), 0)
        guide = output.getvalue()
        self.assertIn("pip install pystray pillow", guide)
        self.assertIn("prune --statusline --watch", guide)
        snippets = tray.snippets()
        for key in ("swiftbar", "waybar", "tmux", "starship", "zsh", "powershell"):
            self.assertIn(snippets[key], guide)
        module = json.loads(snippets["waybar"])["custom/prune"]
        self.assertEqual(module["return-type"], "json")
        self.assertIn("--status-format json", module["exec"])
        self.assertEqual(module["on-click"], "prune --open-ui")
        for key in ("tmux", "starship", "zsh", "powershell"):
            self.assertIn("--no-wait", snippets[key])
        self.assertEqual(self.snapshot(), before)

    def test_plugin_quotes_paths_and_never_overwrites(self):
        command = ["/path with spaces/Python", "/app's/source/app.py"]
        with patch("aicleaner.runtime_cache.cli_command", return_value=command):
            path = tray.write_swiftbar(self.home)
        self.assertEqual(path, Path(self.home, "prune.2m.sh"))
        script = path.read_text(encoding="utf-8")
        self.assertEqual(shlex.split(script.splitlines()[1]),
                         ["exec", *command, "--statusline", "--status-format", "xbar"])
        with self.assertRaises(FileExistsError):
            tray.write_swiftbar(path)
        self.assertEqual(path.read_text(encoding="utf-8"), script)
        with patch.dict(os.environ, AICLEAN_FAKE_ROOT=self.local), self.assertRaises(ValueError):
            tray.write_swiftbar(self.h("outside.sh"))

    @unittest.skipUnless(os.name == "posix", "POSIX shell plugin")
    def test_executable_plugin(self):
        os.environ["AICLEAN_FAKE_PLATFORM"] = "macos"
        path = Path(self.h("SwiftBar", "prune.2m.sh"))
        command = [sys.executable, PROJECT / "app.py", "--write-swiftbar", path]
        built = subprocess.run(command, capture_output=True, text=True, timeout=15, check=True)
        self.assertEqual(built.stdout.strip(), str(path))
        self.assertEqual(built.stderr, "")
        self.assertTrue(os.access(path, os.X_OK))
        result = subprocess.run([path], stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=15, check=True)
        self.assertTrue(result.stdout.startswith("Prune "))
        self.assertIn("\n---\n", result.stdout)
        self.assertIn("refresh=true", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_watch_in_place_and_plain_pipe(self):
        for interactive in (True, False):
            output = io.StringIO()
            output.isatty = lambda: interactive
            with redirect_stdout(output), patch("aicleaner.tray.time.sleep", side_effect=KeyboardInterrupt), \
                    patch("aicleaner.statusline.collect_status", return_value={}) as collect, \
                    patch("aicleaner.statusline.format_status", return_value="Prune") as render:
                self.assertEqual(tray.watch("codex", 5, fmt="mini", lang="en", link=True, ttl=20), 0)
            collect.assert_called_once_with(harness="codex", lang="en", ttl=20)
            render.assert_called_once_with({}, fmt="mini", lang="en", link=True)
            self.assertEqual(output.getvalue(), ("\r\033[K" if interactive else "") + "Prune\n")

    def test_background_initial_and_manual_refresh(self):
        titles = Queue()
        values = [{"mini": "Prune All:2M ↓1M"}, {"mini": "Prune All:3M ↓2M"}]
        with patch("aicleaner.statusline.collect_status", side_effect=values) as collect, \
                tray._monitor("cursor", 180, titles.put) as refresh:
            self.assertEqual(titles.get(timeout=3), values[0]["mini"])
            refresh(None)
            self.assertEqual(titles.get(timeout=3), values[1]["mini"])
            self.assertEqual(collect.call_count, 2)
            collect.assert_called_with(harness="cursor", refresh=True)

    def test_pystray_menu(self):
        backend = Mock()
        backend.Menu.side_effect = lambda *items: dict(items)
        backend.MenuItem.side_effect = lambda title, callback, **options: (title, callback)
        with patch.dict(sys.modules, {"pystray": backend, "PIL": Mock()}), \
                patch("aicleaner.tray._monitor") as monitor:
            self.assertEqual(tray.run_tray(), 0)
        icon = backend.Icon.return_value
        icon.run.assert_called_once_with()
        self.assertEqual(list(icon.menu), [tray.OPEN, tray.REFRESH, tray.QUIT])
        self.assertIs(icon.menu[tray.OPEN], tray._open_ui)
        self.assertIs(icon.menu[tray.REFRESH], monitor.return_value.__enter__.return_value)
        with patch("aicleaner.server.open_ui") as open_ui, patch("aicleaner.tray.threading.Thread") as thread:
            icon.menu[tray.OPEN](icon, None)
            thread.assert_called_once_with(target=open_ui, daemon=True)
            thread.return_value.start.assert_called_once_with()
        icon.menu[tray.QUIT](icon, None)
        icon.stop.assert_called_once_with()

    def test_rumps_menu(self):
        backend = Mock()
        backend.MenuItem.side_effect = lambda title, callback: (title, callback)
        with patch.dict(os.environ, AICLEAN_FAKE_PLATFORM="macos"), \
                patch.dict(sys.modules, {"rumps": backend}), patch("aicleaner.tray._monitor"):
            self.assertEqual(tray.run_tray(), 0)
        app = backend.App.return_value
        self.assertEqual(backend.App.call_args.kwargs["quit_button"], tray.QUIT)
        self.assertEqual(list(dict(app.menu)), [tray.OPEN, tray.REFRESH])
        app.run.assert_called_once_with()
        backend.Timer.return_value.start.assert_called_once_with()
        backend.Timer.return_value.stop.assert_called_once_with()
