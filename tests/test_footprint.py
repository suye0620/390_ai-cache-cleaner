"""Prune startup, bounded scan memory and runtime-only distribution contracts."""
import json
import os
import subprocess
import sys
import tracemalloc
import zipfile
from pathlib import Path

from fixtures_cleaner import FakeHome, PROJECT, write
from aicleaner import _inventory, artifacts, mcp_server
from aicleaner.rules import AGE_STEPS
from aicleaner.scanner import Scanner, cleanable_size


class TestFootprint(FakeHome):
    def setUp(self):
        super().setUp()
        for key in ("AICLEAN_CURRENT_SESSION", "PRUNE_HARNESS", "PRUNE_MCP_APP_HTML"):
            os.environ.pop(key, None)
        self.addCleanup(mcp_server._plans.clear)

    def test_import_stdio_open_and_unit_are_lazy(self):
        # Run in a fresh interpreter, not the unittest runner's populated sys.modules.
        code = """
import sys
import aicleaner.mcp_server
cold = {'aicleaner.scanner', 'aicleaner.rules', 'aicleaner.agent', 'aicleaner.statusline'}
assert not cold.intersection(sys.modules), cold.intersection(sys.modules)
from aicleaner.cli import main
main("--mcp")
blocked = {'ssl', 'urllib', 'urllib.request', 'http.client', 'http.server', 'email', 'aicleaner.server',
           'aicleaner.agent', 'aicleaner.ai_review', 'aicleaner.sessions', 'aicleaner.artifacts',
           'aicleaner.transcripts', 'aicleaner.mcp_app', 'aicleaner.harness', 'aicleaner.tray',
           'aicleaner.demo'}
assert not blocked.intersection(sys.modules), blocked.intersection(sys.modules)
"""
        frames = [("initialize", {}), ("tools/list", {}), ("resources/list", {}),
                  ("tools/call", {"name": "open_prune_ui", "arguments": {}}),
                  ("tools/call", {"name": "app_scan_plan", "arguments": {"tools": ["codex"]}}),
                  ("tools/call", {"name": "app_scan_unit", "arguments": {"unit": "codex"}})]
        stdin = "".join(json.dumps(dict(jsonrpc="2.0", id=i, method=method, params=params)) + "\n"
                        for i, (method, params) in enumerate(frames))
        proc = subprocess.run([sys.executable, "-B", "-S", "-c", code], cwd=PROJECT,
                              input=stdin.encode(), capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, b"")
        replies = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
        self.assertEqual(len(replies), len(frames))
        self.assertEqual(len(replies[1]["tools"]), 14)
        self.assertEqual(replies[3]["structuredContent"]["phase"], "pending")
        self.assertEqual(replies[5]["structuredContent"]["unit"], "codex")

    def test_streaming_unit_5000_files_exact_and_bounded(self):
        key = "claude_code"
        buckets = [0] * len(AGE_STEPS)

        def populate(start, stop):
            for i in range(start, stop):
                size, age = 1 + i % 97, i % 400
                write(self.h(".claude", "file-history", f"{i:05}.dat"), size, age)
                for pos, days in enumerate(AGE_STEPS):
                    if age >= days:
                        buckets[pos] += size

        def measure():
            plan = mcp_server._app_plan(tools=[key])["structuredContent"]
            tracemalloc.start()
            try:
                data = mcp_server._app_unit(key, scan_id=plan["scan_id"])["structuredContent"]
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
            self.assertNotIn(plan["scan_id"], mcp_server._plans)
            return data, peak

        populate(0, 100)
        Scanner().scan(tools=[key])  # Warm worker imports and pattern caches in both runs.
        _, small_peak = measure()
        populate(100, 5000)
        raw, = Scanner().scan(tools=[key])["items"]
        self.assertEqual((raw["files"], raw["total"], raw["buckets"]), (5000, buckets[0], buckets))
        self.assertEqual(len(raw["top"]), 10)
        unit, large_peak = measure()
        row, = unit["items"]
        self.assertEqual(unit["total_bytes"], raw["total"])
        self.assertEqual((row["id"], row["priority"], row["files"], row["total_bytes"], row["cleanable_bytes"]),
                         (raw["id"], raw["priority"], 5000, raw["total"], cleanable_size(raw)))
        self.assertLess(large_peak, small_peak + 512 * 1024)
        self.assertLess(large_peak, 1024 * 1024)

    def test_read_only_inventory_keeps_no_deletion_tree(self):
        for sid in ("empty", "mixed"):
            os.makedirs(self.h(".dsh", "sessions", "project", sid, "tmp"))
        write(self.h(".dsh/sessions/project/mixed/tmp/part"), 123)
        items = _inventory._discover(["dsh"])
        self.assertTrue(all(item.targets is None for item in items))
        rows = {item.row["session_id"]: item.row for item in items}
        self.assertEqual(set(rows), {"empty", "mixed"})
        status = _inventory._discover(["dsh"], status_only=True)
        self.assertEqual({s.row["session_id"]: s.row["total_bytes"] for s in status},
                         {"empty": 0, "mixed": 123})
        selected = rows["mixed"]["key"]
        plan = _inventory._discover(["dsh"], target_keys={selected})
        target, = (s for s in plan if s.targets is not None)
        self.assertEqual(target.row, rows["mixed"])
        self.assertEqual(target.targets[0].children[0].size, 123)

    def test_artifact_limit_preserves_totals_and_tie_order(self):
        folder = self.h("outputs")
        for i in range(90):
            write(os.path.join(folder, f"x{i}.bak"), 1 + i % 7, age_days=8)
        limited = artifacts.scan_artifacts(folder, limit=3)
        full = artifacts.scan_artifacts(folder, limit=0)
        self.assertEqual(limited["items"], full["items"][:3])
        self.assertEqual(limited["summary"], full["summary"])
        self.assertEqual(limited["omitted_items"], 87)

    def test_plugin_archive_is_runtime_only(self):
        subprocess.run([sys.executable, "-B", PROJECT / "packaging/build.py", "--target", "plugins",
                        "--dist-dir", self.root], cwd=self.root, check=True, capture_output=True)
        archive, = Path(self.root).glob("prune-plugins-v*.zip")
        with zipfile.ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            names = set(z.namelist())
            self.assertFalse(any("__pycache__" in n or n.endswith((".pyc", ".pyo", ".gif"))
                                 or Path(n).name.startswith("preview-") for n in names))
            self.assertEqual({n for n in names if n.startswith("assets/")},
                             {"assets/icon.png", "assets/logo.svg", "assets/mark.svg"})
            for name in ("mcp_config.json", ".mcp.json", ".codex-plugin/mcp.json"):
                host = json.loads(z.read(name))["mcpServers"]["prune"]
                self.assertEqual((host["command"], host["args"][0]), ("python3", "-B"))
