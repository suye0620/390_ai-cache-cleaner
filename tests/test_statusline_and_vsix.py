"""Live status and release checks: all cache, session and install paths are disposable."""
import io
import json
import os
import stat
import subprocess
import sys
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from fixtures_cleaner import FakeHome, PROJECT, write
from aicleaner import _inventory, mcp_app, mcp_server, runtime_cache, scanner, server, statusline
from aicleaner.rules import TOOL_MAP

SID = "12345678-9abc-4def-8123-456789abcdef"


class TestStatus(FakeHome):
    def setUp(self):
        super().setUp()
        for key in ("AICLEAN_CURRENT_SESSION", "PRUNE_HARNESS", "PRUNE_MCP_APP_HTML"):
            os.environ.pop(key, None)
        self.cache = Path(self.root, "cache/status-cache.json")
        self.transcript = Path(self.h(".claude/projects/demo", SID + ".jsonl"))
        self.info = {"session_id": SID, "transcript_path": str(self.transcript)}
        write(self.transcript, 120)
        write(self.transcript.with_suffix("") / "logs/tool.log", 32)
        write(self.h(".claude/file-history", SID, "backup"), 8, 30)
        write(self.h(".claude/cache/blob"), 20)
        write(self.h(".claude/debug/recent"), 12)
        write(self.h(".claude/todos/new"), 3)
        write(self.h(".codex/cache/blob"), 300)
        write(self.h(".codex/log/recent"), 10)
        write(self.h("AppData/Roaming/Cursor/Cache/blob"), 90)
        write(self.h(".dsh/cache/blob"), 80)
        write(self.h(".kimi-code/cache/blob"), 70)
        write(self.h("AppData/Roaming/Code/Cache/blob"), 60)

    def cli(self, *args, data=b"", code=0):
        env = dict(os.environ, HOME=self.home, USERPROFILE=self.home, PATH=self.root,
                   PYTHONNOUSERSITE="1", PYTHONWARNINGS="default")
        proc = subprocess.run([sys.executable, PROJECT / "app.py", "--statusline", *args],
                              cwd=self.root, env=env, input=data, capture_output=True, timeout=25)
        self.assertEqual(proc.returncode, code, proc.stderr)
        if not code:
            self.assertEqual(proc.stderr, b"")
        return proc.stdout.decode("utf-8").strip()

    def link(self, path, target):
        try:
            path.symlink_to(target, target_is_directory=target.is_dir())
        except OSError as exc:
            self.skipTest(str(exc))

    def test_scopes_and_default_age_buckets_before_ranking(self):
        data = statusline.collect_status("claude", current_session=SID)
        self.assertEqual(data["session"]["total_bytes"], 160)
        # Young P1 debug and P2 todo files are occupied, not yet cleanable.
        expected = {"claude_code": (195, 28, 20), "codex": (310, 300, 300), "cursor": (90, 90, 90),
                    "dsh": (80, 80, 80), "kimi": (70, 70, 70), "vscode": (60, 60, 60)}
        fields = ("total_bytes", "cleanable_bytes", "safe_bytes")
        with patch.object(scanner.Scanner, "scan", side_effect=AssertionError("unexpected rescan")):
            for key, sizes in expected.items():
                with self.subTest(key=key):
                    tool = statusline.collect_status(key)["harness"]
                    self.assertEqual(tuple(tool[f] for f in fields), sizes)
        self.assertEqual(data["all"]["tool_count"], 28)
        self.assertEqual(tuple(data["all"][f] for f in fields), tuple(map(sum, zip(*expected.values()))))
        self.assertEqual(data["top_tools"], data["all"]["top_tools"])
        self.assertEqual([t["key"] for t in data["top_tools"]], ["codex", "claude_code", "cursor", "dsh", "kimi"])
        for entry in data["top_tools"]:
            self.assertEqual(set(entry), {"key", "name", "total_bytes", "safe_bytes"})

    def test_fresh_live_session_no_inventory_or_rescan(self):
        first = statusline.collect_status("claude", current_session=SID)
        self.assertFalse(first["stale"])
        write(self.transcript, 420)
        old = self.cache.read_bytes()
        with patch.object(scanner.Scanner, "scan") as scan, patch.object(_inventory, "_discover") as discover, \
                patch("subprocess.Popen") as popen:
            for info in (self.info, dict(self.info, transcript_path=self.transcript.name,
                                        workspace={"current_dir": str(self.transcript.parent)}),
                         dict(self.info, transcript_path=self.transcript.name, cwd=str(self.transcript.parent))):
                now = statusline.collect_status(stdin_data=info)
                self.assertEqual(now["harness"]["key"], "claude_code")
                self.assertEqual(now["session"]["total_bytes"], 460)
                self.assertEqual(first["all"], now["all"])
            scan.assert_not_called()
            discover.assert_not_called()
            popen.assert_not_called()
        self.assertEqual(self.cache.read_bytes(), old)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.cache.stat().st_mode), 0o600)
        self.assertEqual(list(self.cache.parent.iterdir()), [self.cache])

    def test_environment_aliases_and_independent_harness(self):
        with patch.dict(os.environ, AICLEAN_CURRENT_SESSION=SID, PRUNE_HARNESS="code"):
            data = statusline.collect_status()
            self.assertEqual(data["session"]["total_bytes"], 160)
            self.assertEqual(data["harness"]["key"], "vscode")
            self.assertEqual(statusline.collect_status("trae-solo")["harness"]["key"], "trae")
            self.assertEqual(statusline.collect_status("doubao")["harness"]["key"], "doubao_work")
        for key in TOOL_MAP:
            self.assertEqual(statusline.harness_key(key), key)
        with self.assertRaises(ValueError):
            statusline.collect_status("not-a-tool")

    def test_session_links_and_transcript_fallback(self):
        target = Path(self.h("other/enormous"))
        write(target, 100000)
        self.link(self.transcript.with_suffix("") / "external", target)
        self.link(self.transcript.with_suffix("") / "linked-dir", target.parent)
        private = Path(self.h("custom/run.jsonl"))
        write(private, 77)
        write(private.parent / "run/logs/trace", 12)
        write(private.parent / "another.jsonl", 2000)
        self.link(private.parent / "run/foreign", target)
        result = statusline.collect_status(current_session="run", transcript_path=private)
        self.assertEqual(result["session"]["total_bytes"], 89)
        self.assertEqual(statusline.collect_status(current_session=SID)["session"]["total_bytes"], 160)
        self.assertEqual(statusline.collect_status(transcript_path=self.transcript)["session"]["total_bytes"], 160)
        self.link(private.parent / "link", target)
        self.link(private.parent / "alias", target.parent)
        for path in (private.parent / "link", private.parent / "alias/enormous",
                     Path(self.root).parent / "outside", private.parent):
            self.assertIsNone(statusline.collect_status(transcript_path=path)["session"])

    def test_more_session_layouts(self):
        write(self.h(".codex/sessions/2026/01/01/rollout-2026-" + SID + ".jsonl"), 42)
        write(self.h(".codex/turn-diff-snapshots", SID + ".diff"), 7)
        write(self.h(".kimi/sessions/project/kim/agents/main/wire.jsonl"), 30)
        write(self.h(".kimi/sessions/project/kim/tmp/run"), 9)
        write(self.h(".gemini/antigravity/brain/ag/scratch/run"), 10)
        write(self.h(".gemini/antigravity/brain/ag/.system_generated/logs/transcript.jsonl"), 13)
        write(self.h(".gemini/antigravity/scratch/ag/project"), 111)
        for tool, sid, expected in (("codex", SID, 49), ("claude", SID, 160),
                                    ("kimi", "kim", 39), ("antigravity", "ag", 23)):
            data = statusline.collect_status(tool, current_session=sid)
            self.assertEqual(data["session"]["total_bytes"], expected)
        self.assertIsNone(statusline.collect_status(current_session=SID)["session"])

    def test_stale_returns_previous_and_starts_one_detached_refresh(self):
        first = statusline.collect_status()
        snapshot = json.loads(self.cache.read_bytes())
        snapshot["updated_at"] -= 300
        self.cache.write_text(json.dumps(snapshot), encoding="utf-8")
        with patch("subprocess.Popen") as popen, patch.object(scanner.Scanner, "scan") as scan, \
                ThreadPoolExecutor(8) as pool:
            rows = list(pool.map(lambda _: statusline.collect_status(), range(16)))
            scan.assert_not_called()
            popen.assert_called_once()
        self.assertTrue(all(r["stale"] and r["all"] == first["all"] for r in rows))
        argv, = popen.call_args.args
        self.assertEqual(argv[-2:], ["--statusline", "--refresh-only"])
        self.assertEqual(popen.call_args.kwargs["stdout"], subprocess.DEVNULL)
        self.assertGreater(float(self.cache.with_name("status-refresh.lock").read_bytes()), 0)

    def test_no_wait_and_forced_scans(self):
        with patch("subprocess.Popen") as popen:
            status = statusline.collect_status(no_wait=True, stdin_data=self.info)
            self.assertTrue(status["stale"])
            self.assertFalse(self.cache.exists())
            popen.assert_called_once()
        for n, params in enumerate((dict(ttl=0), dict(refresh=True, no_wait=True)), start=1):
            write(self.h(".codex/cache/extra"), n)
            with patch("os.replace", wraps=os.replace) as replace:
                data = statusline.collect_status("codex", **params)
            self.assertFalse(data["stale"])
            self.assertEqual(data["harness"]["safe_bytes"], 300 + n)
            self.assertEqual(Path(replace.call_args.args[1]), self.cache)
        write(self.h(".codex/cache/extra"), 25)
        self.assertEqual(self.cli("--refresh-only"), "")
        self.assertEqual(statusline.collect_status("codex")["harness"]["safe_bytes"], 325)

    def test_reject_symlinked_cache_and_directory(self):
        destination = Path(self.root, "out")
        destination.mkdir()
        self.link(self.cache.parent, destination)
        self.assertGreater(statusline.collect_status()["all"]["total_bytes"], 0)
        self.assertEqual(list(destination.iterdir()), [])
        self.cache.parent.unlink()
        self.cache.parent.mkdir()
        sentinel = destination / "untouched"
        sentinel.write_bytes(b"untouched")
        self.link(self.cache, sentinel)
        self.assertIsNone(runtime_cache.read_json(self.cache.name))
        self.assertFalse(runtime_cache.write_json(self.cache.name, {}))
        statusline.collect_status()
        self.assertTrue(self.cache.is_symlink())
        self.assertEqual(sentinel.read_bytes(), b"untouched")

    def test_malformed_cache_and_platform_switch(self):
        self.cache.parent.mkdir()
        self.cache.write_bytes(b"not-json")
        self.assertEqual(statusline.collect_status("cursor")["harness"]["total_bytes"], 90)
        for platform, path, size in (("linux", ".config/Cursor/Cache/other", 47),
                                      ("macos", "Library/Application Support/Cursor/Cache/other", 52)):
            write(self.h(path), size)
            with patch.dict(os.environ, AICLEAN_FAKE_PLATFORM=platform):
                self.assertEqual(statusline.collect_status("cursor")["harness"]["total_bytes"], size)

    def test_formats_and_link_only_for_text(self):
        for lang in ("zh", "en"):
            en = lang == "en"
            data = statusline.collect_status("claude", current_session=SID, lang=lang)
            text = statusline.format_status(data, "compact", lang)
            mini = statusline.format_status(data, "mini", lang)
            self.assertIn("Session 160 B" if en else "本会话 160 B", text)
            self.assertIn("Claude Code 195 B", text)
            self.assertIn("All AI" if en else "全部 AI", text)
            self.assertIn("(20 B safe)" if en else "（可清 28 B）", text)
            self.assertEqual(mini, "Prune S:160B H:195B All:805B ↓620B")
            self.assertEqual(json.loads(statusline.format_status(data, "json", lang)), data)
            self.assertIn("Claude Code", data["tooltip"])
            xbar = statusline.format_status(data, "xbar", lang)
            self.assertTrue(xbar.startswith("Prune 805B ↓620B\n---\n"))
            for token in ("Claude Code", "bash=", "--open-ui", "terminal=false", "refresh=true",
                          "Open Prune Visual UI" if en else "打开 Prune 可视化界面"):
                self.assertIn(token, xbar)
        plain = statusline.collect_status()
        self.assertEqual(plain["mini"], "Prune All:805B ↓620B")
        self.assertIsNone(plain["session"])
        self.assertIsNone(plain["harness"])
        self.assertEqual(statusline.format_status(plain, link=True), plain["text"])
        _, httpd, url = server.serve()
        try:
            self.assertEqual(statusline.format_status(plain, link=True),
                             f"\x1b]8;;{url}\x1b\\{plain['text']}\x1b]8;;\x1b\\")
            self.assertNotIn("\x1b", statusline.format_status(plain, "json", link=True))
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_bounded_stdin_even_without_eof(self):
        for bad in (b"{", b"[]", b"\xff", b"[" * 1500, b'{"a":1' + b" " * 65536 + b"}"):
            stream = io.BytesIO(bad)
            self.assertEqual(statusline.read_stdin(stream), {})
            self.assertLessEqual(stream.tell(), 65536)
        read, write_fd = os.pipe()
        with os.fdopen(read, "rb") as stream, os.fdopen(write_fd, "wb", buffering=0) as writer:
            self.assertEqual(statusline.read_stdin(stream), {})
            writer.write(json.dumps(self.info).encode())
            self.assertEqual(statusline.read_stdin(stream), self.info)

    def test_cli_pipeline_and_mutual_exclusion(self):
        args = ("--harness", "claude_code", "--status-format", "json")
        data = json.loads(self.cli(*args, data=json.dumps(self.info).encode()))
        self.assertEqual(data["session"]["total_bytes"], 160)
        self.assertEqual(data["harness"]["key"], "claude_code")
        self.assertNotIn(self.home, json.dumps(data))
        for bad in (b"partial", b'{"session_id":{},"workspace":3,"transcript_path":[]}'):
            self.assertIsNone(json.loads(self.cli(*args, data=bad))["session"])
        for option in ("--report", "--tray", "--clean", "--sessions", "--ai-backends", "--serve"):
            self.assertEqual(self.cli(option, code=2), "")

    def test_mcp_reuses_full_scan_and_preserves_filters(self):
        raw = scanner.Scanner().scan(include_unknown=False)
        statusline.collect_status()
        before = self.snapshot()
        for name in ("open_prune_ui", "scan_ai_caches"):
            args = dict(harness="claude", current_session=SID)
            with patch.object(scanner.Scanner, "scan", return_value=raw) as scan:
                result = mcp_server._call(dict(name=name, arguments=args))["structuredContent"]
                self.assertEqual(scan.call_count, int(name == "scan_ai_caches"))
            self.assertEqual(result["session"]["total_bytes"], 160)
            self.assertEqual(result["harness"]["key"], "claude_code")
            self.assertEqual(result["all"]["total_bytes"], 805)
            self.assertEqual(result["filters"]["current_session"], SID)
        filtered = mcp_server._open_ui(tools=["codex"], harness="codex")["structuredContent"]
        self.assertIsNone(filtered["all"])
        self.assertEqual(filtered["harness"]["safe_bytes"], 300)
        self.assertEqual(before, self.snapshot())
        html = mcp_app.render_mcp_app_html()
        for label in ("Current Session", "Current Harness", "All AI Tools"):
            self.assertIn(label, html)
        script = html.split("<script>")[1].split("</script>")[0]
        subprocess.run(["node", "--check"], input=script.encode(), cwd=self.root, check=True)


class TestExtension(FakeHome):
    def test_extension_metadata_node_and_host_smoke(self):
        root = PROJECT / "extensions/prune-statusbar"
        pkg = json.loads((root / "package.json").read_bytes())
        self.assertEqual((pkg["name"], pkg["publisher"], pkg["version"]),
                         ("prune-statusbar", "yoyo-wu98", "2.1.0"))
        self.assertEqual(pkg["engines"], {"vscode": "^1.85.0"})
        self.assertEqual(pkg["activationEvents"], ["onStartupFinished"])
        self.assertFalse(pkg.get("dependencies"))
        commands = pkg["contributes"]["commands"]
        self.assertEqual([c["command"] for c in commands], ["prune.openUi", "prune.refresh"])
        subprocess.run(["node", "--check", root / "extension.js"], cwd=self.root, check=True)
        subprocess.run(["node", PROJECT / "tests/statusbar_smoke.js"], cwd=self.root, check=True)

    def test_vsix_structure_and_release_workflow(self):
        subprocess.run([sys.executable, PROJECT / "packaging/build.py", "--target", "vsix",
                        "--dist-dir", self.root], cwd=self.root, check=True)
        with zipfile.ZipFile(Path(self.root, "prune-statusbar-2.1.0.vsix")) as archive:
            self.assertIsNone(archive.testzip())
            for name in ("package.json", "extension.js", "README.md"):
                self.assertEqual(archive.read("extension/" + name),
                                 (PROJECT / "extensions/prune-statusbar" / name).read_bytes())
            xml = ElementTree.fromstring(archive.read("extension.vsixmanifest"))
            identity = xml.find(".//{*}Identity")
            self.assertEqual(identity.get("Publisher"), "yoyo-wu98")
            self.assertEqual(identity.get("Version"), "2.1.0")
            ElementTree.fromstring(archive.read("[Content_Types].xml"))
        release = (PROJECT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertIn("packaging/build.py --target vsix", release)
        self.assertIn("dist/prune-statusbar-*.vsix", release)


if __name__ == "__main__":
    unittest.main()
