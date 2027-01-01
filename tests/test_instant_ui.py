"""Instant MCP shell and isolated, per-tool updates. No real user directories."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

from fixtures_cleaner import FakeHome, PROJECT, write
from aicleaner import _inventory, agent, mcp_app, mcp_server, runtime_cache, scanner, statusline


def call(name, **args):
    return mcp_server._call(dict(name=name, arguments=args))["structuredContent"]


class InstantUI(FakeHome):
    def setUp(self):
        super().setUp()
        os.environ.pop("PRUNE_MCP_APP_HTML", None)
        os.environ.pop("PRUNE_HARNESS", None)
        os.environ.pop("AICLEAN_CURRENT_SESSION", None)
        write(self.h(".codex/log/example.log"), 1024, age_days=45)
        write(self.h(".codex/config.toml"), 512)
        write(self.h(".claude/cache/blob"), 4096)
        write(self.h(".gemini/antigravity/conversations/c1.pb"), 800)
        write(self.h(".gemini/settings.json"), 7)
        self.addCleanup(mcp_server._plans.clear)

    def test_cold_and_stale_open_do_not_scan_or_spawn(self):
        for cached in (False, True):
            with self.subTest(cached=cached):
                if cached:
                    statusline.collect_status()
                    cache = statusline._cached()
                    cache["updated_at"] -= 180
                    runtime_cache.write_json("status-cache.json", cache)
                before = self.snapshot()
                with patch.object(agent, "scan_caches", side_effect=AssertionError), \
                        patch.object(scanner.Scanner, "scan", side_effect=AssertionError), \
                        patch.object(statusline, "_background_refresh", side_effect=AssertionError), \
                        patch.object(_inventory, "_discover", side_effect=AssertionError):
                    start = time.perf_counter()
                    data = call("open_prune_ui", tools=["codex"], harness="codex")
                    self.assertLess(time.perf_counter() - start, .3)
                self.assertEqual(before, self.snapshot())
                self.assertTrue(data["stale"])
                self.assertIsNone(data["all"])
                self.assertEqual(data["phase"], "pending")
                self.assertEqual([u["id"] for u in data["units"]], ["codex"])
                if cached:
                    self.assertEqual(data["cached_at"], cache["updated_at"])
                    self.assertEqual([t["total_bytes"] for t in data["snapshot"]], [1536])
                else:
                    self.assertIsNone(data["cached_at"])
                    self.assertFalse(data["snapshot"])

    def test_units_exactly_match_full_and_filtered_scans(self):
        with open(self.h("BigLLMCache"), "wb") as file:
            file.truncate(25 * 1024 * 1024)
        for filters in (dict(fast=False), dict(fast=True), dict(tools=["gemini", "codex"], fast=True)):
            with self.subTest(**filters):
                expected = agent.scan_caches(limit=0, **filters)
                self.processes.reset_mock()
                plan = call("app_scan_plan", **filters)
                found, total = [], 0
                for unit in plan["units"]:
                    self.assertTrue(unit["name"] and unit["name_en"])
                    part = call("app_scan_unit", unit=unit["id"], fast=filters["fast"], scan_id=plan["scan_id"])
                    self.assertTrue(all(i["tool"] == unit["id"] for i in part["items"]))
                    found.extend(part["items"])
                    total += part["total_bytes"]
                self.processes.assert_called_once()
                self.assertEqual(total, expected["summary"]["total_bytes"])
                def sizes(items):
                    return sorted((i["id"], i["total_bytes"], i["cleanable_bytes"]) for i in items)
                self.assertEqual(sizes(found), sizes(expected["items"]))
        cached = call("open_prune_ui")
        self.assertFalse(cached["stale"])
        self.assertEqual(cached["all"]["total_bytes"], 1536 + 4096 + 800 + 7)
        self.assertNotIn(self.home, json.dumps(cached))

    def test_invalid_or_partial_units_never_seed_cache(self):
        plan = call("app_scan_plan", tools=["codex"])
        for args in (dict(unit="claude_code", scan_id=plan["scan_id"]),
                     dict(unit="codex", scan_id="expired"), dict(unit="../"), dict(unit="codex", fast=1)):
            with self.assertRaises(ValueError):
                call("app_scan_unit", **args)
        part = call("app_scan_unit", unit="codex", scan_id=plan["scan_id"])
        self.assertEqual(part["total_bytes"], 1536)
        self.assertIsNone(call("open_prune_ui")["cached_at"])
        self.assertFalse(Path(self.root, "cache").exists())

    def test_two_views_can_interleave_without_replaying_units(self):
        left = call("app_scan_plan", tools=["codex", "claude_code"], fast=True)
        right = call("app_scan_plan", tools=["codex"])
        self.assertNotEqual(left["scan_id"], right["scan_id"])
        for plan, key, fast in ((left, "codex", True), (right, "codex", False), (left, "claude_code", True)):
            part = call("app_scan_unit", unit=key, fast=fast, scan_id=plan["scan_id"])
            self.assertEqual(part["unit"], key)
            with self.assertRaises(ValueError):
                call("app_scan_unit", unit=key, fast=fast, scan_id=plan["scan_id"])
        self.assertFalse(mcp_server._plans)
        self.assertIsNone(call("open_prune_ui")["cached_at"])

    def test_nested_permission_failure_reports_hint_and_keeps_other_units(self):
        target = self.h(".codex/log")
        scandir = os.scandir

        def denied(path):
            if path == target:
                raise PermissionError(target)
            return scandir(path)

        with patch("os.scandir", side_effect=denied):
            part = call("app_scan_unit", unit="codex")
        self.assertTrue(part["permission_required"])
        self.assertTrue(part["grant_hint"])
        self.assertNotIn(self.home, json.dumps(part))
        other = call("app_scan_unit", unit="claude_code")
        self.assertEqual(other["total_bytes"], 4096)
        self.assertNotIn("permission_required", other)

    def test_app_only_visibility_and_describe(self):
        listing = mcp_server._respond(b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}')
        tools = json.loads(mcp_server._json(listing))["result"]["tools"]
        private = {"app_scan_plan", "app_scan_unit"}
        hidden = {t["name"] for t in tools
                  if t.get("_meta", {}).get("ui", {}).get("visibility") == ["app"]}
        self.assertEqual(hidden, private)
        public = [t for t in tools if t["name"] not in private]
        self.assertEqual(len(public), 12)
        manifest = subprocess.check_output([sys.executable, PROJECT / "app.py", "--describe"], cwd=self.root)
        self.assertLess(len(manifest), 4096)
        for key in private:
            self.assertNotIn(key, manifest.decode())
            self.assertNotIn(key, json.dumps(public))

    def test_inline_progress_and_script(self):
        html = mcp_app.render_mcp_app_html()
        for marker in ('role="progressbar"', 'id="elapsed"', 'id="percent"', 'id="stop"', 'id="refresh"',
                       'class="skeleton"', "app_scan_unit", "app_scan_plan", "prefers-reduced-motion",
                       "grant_hint", "serverTools", "scan_ai_caches"):
            self.assertIn(marker, html)
        self.assertNotRegex(html, r"(?i)https?://")
        script = html.split("<script>")[1].split("</script>")[0]
        subprocess.run(["node", "--check"], input=script.encode(), cwd=self.root, check=True)
