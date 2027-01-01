"""只用临时用户目录、回环 HTTP 和当前 Python 解释器验证完整调用链。"""
import json
import os
import subprocess
import sys
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from fixtures_cleaner import PROJECT, FakeHome, write
from aicleaner.rules import RULE_MAP
from aicleaner.server import serve

APP = PROJECT / "app.py"


class SampleHome(FakeHome):
    def setUp(self):
        super().setUp()
        self.cache = Path(self.h(".claude", "cache", "blob.bin"))
        self.log = Path(self.h(".codex", "log", "old.log"))
        self.session = Path(self.h(".codex", "sessions", "old.jsonl"))
        self.auth = Path(self.h(".codex", "auth.json"))
        for path, size in ((self.cache, 2048), (self.log, 1024), (self.session, 512), (self.auth, 512)):
            write(path, size, age_days=60)

    def assert_cleaned(self):
        self.assertFalse(self.log.exists())
        self.assertFalse(list(Path(self.root, "Trash").rglob(self.log.name)))
        self.assertEqual(self.auth.read_bytes(), b"x" * 512)
        self.assertEqual(self.session.read_bytes(), b"x" * 512)
        self.assertFalse(self.cache.exists())
        copies = list(Path(self.root, "Trash").rglob(self.cache.name))
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].read_bytes(), b"x" * 2048)


class TestServer(SampleHome):
    def setUp(self):
        super().setUp()
        self.app, self.server, _ = serve(0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        # 断言中途失败时，也要等后台任务结束再撤销假目录环境。
        self.addCleanup(self.wait_idle)

    def request(self, path, body=None, *, status=200, token=True, headers=None):
        hdr = {"X-Token": self.app.token} if token else {}
        hdr.update(headers or {})
        if isinstance(body, dict):
            hdr["Content-Type"] = "application/json"
            body = json.dumps(body).encode()
        conn = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            conn.request("GET" if body is None else "POST", path, body=body, headers=hdr)
            with conn.getresponse() as response:
                data = response.read().decode()
                self.assertEqual(response.status, status, (path, data[:300]))
                return response.headers, data
        finally:
            conn.close()

    def api(self, route, body=None):
        return json.loads(self.request("/api/" + route, body)[1])

    def wait_idle(self):
        deadline = time.monotonic() + 10
        while True:
            status = self.api("status")
            if not status["busy"]:
                return status
            if time.monotonic() >= deadline:
                self.fail(f"后台任务未结束：{status}")
            time.sleep(0.01)

    def test_http_boundaries(self):
        self.request("/", headers={"Host": "invalid.local"}, status=403)
        for headers in ({}, {"X-Token": "invalid"}):
            self.request("/api/status", token=False, headers=headers, status=401)
            self.request("/api/scan", {}, token=False, headers=headers, status=403)
        headers, page = self.request("/", token=False)
        self.assertEqual(headers["Server"].split()[0], "Prune")
        self.assertIn("<title>Prune — AI 空间修剪</title>", page)
        self.assertIn(f'name="token" content="{self.app.token}"', page)
        directives = {s.strip() for s in headers["Content-Security-Policy"].split(";")}
        for rule in ("default-src 'self'", "script-src 'self'", "style-src 'self' 'unsafe-inline'",
                     "img-src 'self' data:", "object-src 'none'",
                     "base-uri 'none'", "frame-ancestors 'none'", "form-action 'none'"):
            self.assertIn(rule, directives)
        self.request("/assets/app.js", token=False)
        self.request("/assets/mark.svg", token=False)
        self.request("/assets/demo.gif", token=False, status=404)
        for path in ("../app.py", "%2e%2e/app.py", "app.js%00"):
            self.request("/assets/" + path, token=False, status=404)

    def test_invalid_requests(self):
        for length in ("-1", "+2", "abc", "1000001"):
            with self.subTest(length=length):
                self.request("/api/processes", {}, headers={"Content-Length": length}, status=400)
        for body in (b"{", b"[]", b'{"value":NaN}', b'{"value":Infinity}', b'{"value":-Infinity}'):
            with self.subTest(body=body):
                self.request("/api/processes", body, status=400)
        item = {"id": "cc_cache"}
        with patch("aicleaner.server._reveal") as reveal:
            for value in (-1, 0.5, True, "1", None):
                with self.subTest(value=value):
                    self.request("/api/preview", dict(item, age=value), status=400)
                    self.request("/api/clean", {"items": [dict(item, age=value)]}, status=400)
                    self.request("/api/reveal", dict(item, index=value), status=400)
            reveal.assert_not_called()
        for items in ([], [item, item], [{"id": "codex__rest"}], [{"id": "missing"}]):
            for route in ("/api/preview", "/api/clean"):
                with self.subTest(route=route, items=items):
                    self.request(route, {"items": items}, status=400)
        with patch.object(RULE_MAP["cc_cache"], "priority", 4):
            self.request("/api/preview", item, status=400)
            self.request("/api/clean", {"items": [item]}, status=400)
        self.request("/api/clean", {"items": [item], "mode": "bad"}, status=400)

    def test_web_confirmed_plans_are_single_use_and_bind_mode(self):
        low = {"items": [{"id": "cx_logs"}]}
        mixed = {"items": [{"id": "cc_cache"}, {"id": "cx_sessions"}]}
        self.request("/api/plan", low, token=False, status=403)
        with self.app.busy:
            self.request("/api/plan", low, status=409)
            self.request("/api/clean", low, status=409)
        for rid in ("cx_sessions", "cc_backups"):
            self.request("/api/clean", {"items": [{"id": rid}], "mode": "delete"}, status=400)
        self.assertEqual(self.api("preview", low)["mode"], "delete")
        self.assertTrue(self.api("plan", dict(low, mode="recycle"))["reversible"])
        self.assertFalse(self.api("plan", dict(mixed, mode="delete"))["reversible"])
        plan = self.api("plan", mixed)
        self.assertEqual((plan["risk_tier"], plan["mode"], plan["default_mode"]), ("high", "recycle", "recycle"))
        self.assertTrue(plan["requires_confirmation"] and plan["reversible"])
        credentials = {k: plan[k] for k in ("plan_id", "confirm_token")}
        self.request("/api/clean", dict(credentials, mode="delete"), status=400)
        self.request("/api/artifacts/clean", credentials, status=409)
        self.request("/api/clean", dict(credentials, confirm_token=""), status=409)
        self.processes.return_value = {"codex.exe"}
        self.request("/api/clean", credentials, status=409)
        self.assertTrue(self.session.is_file() and self.cache.is_file())
        self.processes.return_value = set()
        self.assertTrue(self.api("clean", credentials)["ok"])
        report = self.wait_idle()["clean"]["report"]
        self.assertEqual((report["mode"], report["freed"]), ("recycle", 2560))
        self.request("/api/clean", credentials, status=409)
        self.assertTrue(Path(self.root, "Trash", self.session.name).is_file())
        self.assertTrue(self.auth.is_file())

    def test_scan_preview_export_and_clean(self):
        before = self.snapshot()
        self.assertTrue(self.api("scan", {})["ok"])
        scan = self.wait_idle()["scan"]
        self.assertEqual(scan["phase"], "done")
        self.assertEqual(scan["done"], scan["total"])
        result = self.api("result")
        self.assertEqual(result["home"], self.home)
        self.assertEqual({i["id"]: i["total"] for i in result["items"]},
                         {"cc_cache": 2048, "cx_logs": 1024, "cx_sessions": 512, "codex__rest": 512})

        cache, log = {"id": "cc_cache"}, {"id": "cx_logs", "age": 30}
        with patch("aicleaner.server._reveal", return_value=True) as reveal:
            self.assertTrue(self.api("reveal", dict(cache, index=0))["ok"])
            self.assertFalse(self.api("reveal", dict(cache, index=1))["ok"])
            reveal.assert_called_once_with(str(self.cache.parent))
        single = self.api("preview", log)
        self.assertEqual((single["count"], single["size"], single["blocked"]), (1, 1024, 0))
        self.assertEqual(single["items"][0]["samples"],
                         [{"path": os.path.join("~", ".codex", "log", "old.log"), "size": 1024}])
        batch = self.api("preview", {"items": [cache, log]})
        self.assertEqual((batch["count"], batch["size"], batch["blocked"]), (2, 3072, 0))
        self.assertEqual(batch["items"][1], single["items"][0])

        self.processes.return_value = {"codex.exe"}
        tools = self.api("processes", {})["tools"]
        self.assertEqual(next(t["running"] for t in tools if t["key"] == "codex"), ["codex.exe"])
        headers, data = self.request("/api/export?format=json")
        self.assertEqual(headers.get_filename(), "prune-report.json")
        self.assertEqual(json.loads(data), dict(result, tools=tools))
        headers, md = self.request("/api/export?format=md")
        self.assertEqual(headers.get_content_type(), "text/markdown")
        self.assertEqual(headers.get_filename(), "prune-report.md")
        self.assertEqual(md.splitlines()[0], "# Prune · AI 空间扫描报告")
        self.assertIn("4.0 KB（4096 字节）", md)
        rows = [line for line in md.splitlines() if line.startswith("|")]
        self.assertEqual(len(rows), len(result["items"]) + 2)
        self.assertIn("| 工具 | 项目 | 优先级 |", rows[0])
        self.assertIn("| --- |", rows[1])
        self.assertIn("| 2.0 KB | 2048 |", rows[2])
        self.assertEqual(self.snapshot(), before)

        self.request("/api/clean", {"items": [log]}, status=409)
        self.processes.return_value = set()
        for mode, item, size in (("recycle", cache, 2048), ("delete", log, 1024)):
            self.assertTrue(self.api("clean", {"items": [item], "mode": mode})["ok"])
            report = self.wait_idle()["clean"]["report"]
            self.assertEqual((report["mode"], report["freed"], report["failed"]), (mode, size, 0))
            self.assertNotIn(item["id"], [i["id"] for i in self.api("result")["items"]])
        self.assert_cleaned()


class TestCLI(SampleHome):
    def cli(self, *args, code=0):
        # 限制子进程的查找目录，避免调用宿主机 ps 等工具。
        env = dict(os.environ, HOME=self.home, USERPROFILE=self.home, PATH=self.root,
                   LOCALAPPDATA=self.local, APPDATA=self.roaming, PYTHONIOENCODING="utf-8",
                   PYTHONNOUSERSITE="1", PYTHONWARNINGS="always::ResourceWarning")
        run = subprocess.run([sys.executable, "-B", str(APP), *args], cwd=self.root, env=env,
                             capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(run.returncode, code, (args, run.stderr, run.stdout[:300]))
        self.assertNotIn("ResourceWarning", run.stderr)
        return run.stderr if code else run.stdout

    def test_version_report_and_filters(self):
        self.assertEqual(self.cli("--version").strip(), "app.py 2.1.0")
        report = self.cli("--report")
        self.assertIn("Claude Code / 通用缓存", report)
        self.assertIn("Codex / 日志", report)
        full = json.loads(self.cli("--json"))
        self.assertEqual(full["home"], self.home)
        self.assertEqual(len(full["items"]), 4)
        match = json.loads(self.cli("--report", "--tool", "codex", "--priority", "1", "--json"))
        self.assertEqual([i["id"] for i in match["items"]], ["cx_logs"])
        self.assertEqual([t["key"] for t in match["tools"]], ["codex"])

    def test_dry_run_and_rejected_priorities_are_read_only(self):
        before = self.snapshot()
        for args in ((), ("--dry-run",)):
            self.assertIn("只读预览", self.cli("--clean", *args))
            self.assertEqual(self.snapshot(), before)
        plan = json.loads(self.cli("--clean", "--dry-run", "--json"))
        self.assertTrue(plan["dry_run"])
        self.assertEqual((plan["mode"], plan["count"], plan["size"]), ("delete", 2, 3072))
        self.assertEqual({i["id"] for i in plan["items"]}, {"cc_cache", "cx_logs"})
        for priority in ("4", "5"):
            self.assertIn("不支持清理", self.cli("--clean", "--priority", priority, code=2))
        self.assertEqual(self.snapshot(), before)

    def test_confirm_recycle_and_delete(self):
        for mode, tool, size in (("recycle", "claude_code", 2048), ("delete", "codex", 1024)):
            result = json.loads(self.cli("--clean", "--yes", "--mode", mode, "--tool", tool, "--json"))
            self.assertFalse(result["dry_run"])
            self.assertEqual((result["mode"], result["freed"], result["failed"], result["blocked"]),
                             (mode, size, 0, 0))
        self.assert_cleaned()


if __name__ == "__main__":
    unittest.main()
