"""内置产物规则、自定义目录和各调用通道；只操作临时模拟根。"""
import json
import os
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from fixtures_cleaner import FakeHome, write
from test_agent_and_mcp import AgentHome, call
from test_cleaner import link_directory
from aicleaner import agent, artifacts, engine, fsutil, scanner, server
from aicleaner.rules import CATEGORIES, PROTECTED_NAMES, RULE_MAP


def apply(plan):
    return agent.apply_plan(plan["plan_id"], plan["confirm_token"])


class TestBuiltins(FakeHome):
    def test_artifact_rules_preserve_projects_and_documents(self):
        brain = ".gemini/antigravity/brain/session/"
        cases = {
            "ag_brain_sys": (1, 7, [brain + p for p in (".system_generated/job.log",
                                  ".tempmediaStorage/image", "browser_sandbox/tmp")]),
            "ag_brain_scratch": (2, 14, [brain + "scratch/test.py", brain + "browser_evidence/page.png"]),
            "ag_artifact_revs": (2, 7, [brain + "plan.md.resolved.0", brain + "plan.md.resolved.1"]),
            "cx_intermediate": (2, 14, [".codex/" + d + "/log" for d in (
                "ambient-suggestions", "rollout-migrations", "dictation-history")]),
            "cx_artifacts": (3, 30, [".codex/visualizations/a", ".codex/attachments/b"]),
            "cx_plans": (3, 30, [".codex/plans/a.md"]),
            "cc_downloads": (2, 14, [".claude/downloads/f"]),
            "cc_plans": (3, 30, [".claude/plans/c.md"]),
        }
        kept = [".gemini/antigravity/scratch/project/test.py", brain + "plan.md", brain + "plan.md.resolved",
                brain + "plan.md.resolved.notes", brain + "folder.md.resolved.2/keep.md",
                brain + "missing.md.resolved.9", brain + "scratch/item/settings.json",
                ".codex/attachments/sub/state.sqlite", ".claude/plans/item/auth.json"]
        for name in kept:
            write(self.h(name), 20, 90)
        recent = [brain + "plan.md.resolved.2", brain + "scratch/job/new", ".codex/plans/current.md"]
        for name in recent:
            write(self.h(name), 15, 2)
        for _, _, files in cases.values():
            for name in files:
                write(self.h(name), 50, 60)
        self.assertEqual(CATEGORIES["artifact"], "中间与旧版产物")
        for platform in ("windows", "linux", "macos"):
            with self.subTest(platform=platform), patch.dict(os.environ, AICLEAN_FAKE_PLATFORM=platform):
                result = scanner.Scanner().scan(ids=cases)
                self.assertEqual({i["id"] for i in result["items"] if i["category"] == "artifact"}, set(cases))
        for rid, (priority, age, names) in cases.items():
            rule = RULE_MAP[rid]
            self.assertEqual((rule.priority, rule.age), (priority, age))
            self.assertEqual(rule.age_by, "file" if rid == "ag_artifact_revs" else "entry")
            self.assertEqual(engine.preview(rule, age)["count"], len(names))
            self.assertEqual(self.clean(rid, mode="recycle")["freed"], 50 * len(names))
            self.assertFalse(any(Path(self.h(n)).exists() for n in names))
        self.assertTrue(all(Path(self.h(n)).exists() for n in kept + recent))


class AuditHome(FakeHome):
    def setUp(self):
        super().setUp()
        self.out = Path(self.h("output"))
        self.out.mkdir()

    def put(self, *names, size=32, age=21):
        for name in names:
            write(self.out / name, size, age)

    def rows(self, **kw):
        data = artifacts.scan_artifacts(self.out, limit=0, **kw)
        return {i["rel_path"]: i for i in data["items"]}

    def plan(self, **kw):
        return artifacts.create_artifact_plan(self.out, **kw)


class TestScan(AuditHome):
    def test_versions_in_the_same_directory_only(self):
        groups = {
            "report.v3.md": ["report_v1.md", "report-v2.md", "report_ver2.md", "report_rev1.md",
                             "report-r2.md", "report_old.md", "report-draft.md", "report_wip.md"],
            "目录/doc_v1.10.pdf": ["目录/doc_v1.2.pdf", "目录/doc-v1.9.pdf"],
            "copy (2).txt": ["copy (1).txt"], "final.txt": ["final (1).txt", "final-old.txt"],
            "plan.md": ["plan.md.resolved.0", "plan.md.resolved.1"],
            "no-main.md.resolved.10": ["no-main.md.resolved.2", "no-main.md.resolved.3"],
            "x_draft.md": ["x_old.md"], "same_v2.csv": ["same-rev2.csv"],
        }
        for winner, old in groups.items():
            self.put(*old)
            self.put(winner, age=1)
        self.put("lonely_draft.md", "lone.md.resolved.3", "nested/report_v1.md", "report_v1.txt",
                 "another.md", "source_v1.py", "source_v2.py", "abc.sql", "abc_old.sql")
        self.put("report-r1.md", age=1)
        before = self.snapshot()
        rows = self.rows()
        self.assertEqual({k: i["superseded_by"] for k, i in rows.items()},
                         {old: new for new, names in groups.items() for old in names})
        self.assertTrue(all(i["kind"] == "old_version" and i["reason"] for i in rows.values()))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(apply(self.plan())["blocked"], 0)
        self.assertTrue(all((self.out / p).is_file() for p in groups))
        self.assertFalse(self.rows())

    def test_numeric_version_beats_mtime_and_size(self):
        self.put("a_v1.md", size=500, age=9)
        self.put("a_v2.md", size=1, age=90)
        self.put("a_v3.txt", age=100)
        self.assertEqual(self.rows(min_size=100)["a_v1.md"]["superseded_by"], "a_v2.md")
        self.assertFalse(self.rows(min_age_days=10))

    def test_newer_copy_does_not_yield_to_an_older_original(self):
        self.put("a.pdf", "a (1).pdf", age=60)
        self.put("a (2).pdf", age=20)
        row, = self.rows().values()
        self.assertEqual((row["rel_path"], row["superseded_by"]), ("a (1).pdf", "a (2).pdf"))

    def test_age_floors_and_summary(self):
        backups = ["a." + ext for ext in ("bak", "orig", "rej", "tmp", "temp", "part", "crdownload",
                                           "swp", "swo", "backup", "backup-2026")] + ["a~"]
        mid = ["app.pyc", "a.pyo", ".DS_Store", "Thumbs.db", "verification-record-QA.txt"]
        self.put(*backups, *mid, age=0)
        self.put("new.log", age=2)
        self.put("new.patch", age=6)
        self.put("older.log", age=3)
        self.put("older.patch", age=7)
        mid += ["older.log", "older.patch"]
        self.assertEqual(set(self.rows(min_age_days=0, kinds=["backup"])), set(backups))
        self.assertEqual(set(self.rows(min_age_days=0, kinds=["intermediate"])), set(mid))
        self.assertEqual(set(self.rows()), {"older.patch"})
        data = artifacts.scan_artifacts(self.out, min_age_days=0, limit=2)
        n = len(backups) + len(mid)
        self.assertEqual(data["summary"]["total_bytes"], 32 * n)
        self.assertEqual(data["summary"]["by_kind"]["backup"]["count"], len(backups))
        self.assertEqual((len(data["items"]), data["omitted_items"]), (2, n - 2))
        self.assertIn("省略", data["presentation"]["markdown"])
        self.assertTrue(data["recommended_actions"][0]["requires_confirmation"])

    def test_whole_cache_newest_or_unsafe_child_protects_tree(self):
        caches = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox",
                  ".ipynb_checkpoints", "htmlcov"}
        for d in caches:
            self.put(d + "/a.pyc", d + "/sub/b.tmp")
        self.put("new/htmlcov/old.pyc", "safe/.nox/.git/info", "safe/.tox/AGENTS.md",
                 "safe/__pycache__/nested/memories/a.pyc", "safe/htmlcov/state.sqlite")
        self.put("new/htmlcov/new", age=1)
        rows = self.rows()
        self.assertEqual(set(rows), caches)
        self.assertTrue(all(i["is_dir"] and i["size_bytes"] == 64 for i in rows.values()))
        plan = self.plan()
        self.put("htmlcov/credentials/token")
        receipt = apply(plan)
        self.assertEqual(receipt["blocked"], 1)
        self.assertEqual(receipt["trashed_bytes"], 7 * 64)
        self.assertTrue((self.out / "htmlcov/credentials/token").is_file())
        self.assertTrue((self.out / "new/htmlcov/old.pyc").exists())

    def test_depth_and_skipped_names(self):
        skipped = {".git", ".svn", ".hg", ".venv", "venv", "node_modules", "memories-dev"} | PROTECTED_NAMES
        self.put(*(d + "/no.tmp" for d in skipped))
        self.put("config.toml.bak", "AUTH.json~", "auth.json.bak.tmp", "state.sqlite-wal.tmp", "AGENTS.md.resolved.0",
                 "auth_v1.json", "auth_v2.json", "only.bak", "a/yes.tmp", "a/b/deep.tmp",
                 "a/b/c/d/e/f/g/out-of-range.tmp")
        self.assertEqual(set(self.rows(max_depth=0)), {"only.bak"})
        self.assertEqual(set(self.rows(max_depth=1)), {"only.bak", "a/yes.tmp"})
        self.assertEqual(set(self.rows()), {"only.bak", "a/yes.tmp", "a/b/deep.tmp"})

    def test_invalid_roots_and_selection(self):
        self.put("a.tmp", "main.md", "foo_v1.txt", "foo_v2.txt", ".git/no.tmp")
        with tempfile.TemporaryDirectory() as external:
            for path in (external, self.home, self.root, "~", "", None, 1, os.path.abspath(os.sep),
                         "/usr", "/System", "/etc", r"C:\Windows", self.out / "a.tmp",
                         self.out / ".git", self.out / "missing"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    artifacts.validate_root(path)
        for value in (["../a.tmp"], ["./a.tmp"], [str(self.out / "a.tmp")], ["a.tmp", "main.md"],
                      ["foo_v2.txt"], [".git/no.tmp"], ["bad"], [], "a.tmp", [None]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.plan(rel_paths=value)
        for kw in (dict(kinds=[]), dict(kinds=["bad"]), dict(kinds="backup"), dict(limit=-1),
                   dict(min_age_days=True), dict(max_depth=-1), dict(min_size=-1)):
            with self.assertRaises(ValueError):
                artifacts.scan_artifacts(self.out, **kw)
        self.assertFalse(Path(self.root, "plans").exists())

    def test_linked_root_subtree_and_cache_member(self):
        self.put("sub/junk.bak", "htmlcov/a.log")
        for name in ("alias", "htmlcov/link"):
            link_directory(str(self.out / "sub"), str(self.out / name))
        with self.assertRaises(ValueError):
            artifacts.validate_root(self.out / "alias")
        self.assertEqual(set(self.rows()), {"sub/junk.bak"})
        self.assertEqual(artifacts.validate_root("~/output"), str(self.out.resolve()))


class TestArtifactPlan(AuditHome):
    def test_removed_winner_blocks_every_dependent_even_if_another_survives(self):
        self.put("doc_v1.md", "doc_v2.md", "doc_v3.md", "plan.md", "plan.md.resolved.0", "ok.tmp")
        plan = self.plan()
        for name in ("doc_v3.md", "plan.md"):
            (self.out / name).unlink()
        receipt = apply(plan)
        self.assertEqual((receipt["status"], receipt["blocked"], receipt["trashed_bytes"]), ("partial", 3, 32))
        self.assertTrue(all((self.out / name).is_file() for name in
                            ("doc_v1.md", "doc_v2.md", "plan.md.resolved.0")))
        self.assertEqual(apply(plan)["status"], "invalid_plan")

    def test_last_moment_check_between_actions(self):
        self.put("a.tmp", size=200)
        self.put("plan.md", "plan.md.resolved.0")
        plan = self.plan()
        recycle = fsutil.recycle

        def remove_winner(items, res):
            recycle(items, res)
            (self.out / "plan.md").unlink()

        with patch.object(fsutil, "recycle", side_effect=remove_winner):
            receipt = apply(plan)
        self.assertEqual((receipt["blocked"], receipt["trashed_bytes"]), (1, 200))
        self.assertTrue((self.out / "plan.md.resolved.0").is_file())

    def test_new_and_replaced_targets_not_removed(self):
        self.put("a.tmp", "b.bak")
        plan = self.plan()
        (self.out / "a.tmp").rename(self.out / "before")
        self.put("a.tmp", "c.tmp")
        receipt = apply(plan)
        self.assertEqual((receipt["blocked"], receipt["trashed_bytes"], receipt["freed_bytes"]), (1, 32, 0))
        self.assertEqual(set(self.rows()), {"a.tmp", "c.tmp"})

    def test_replaced_parent_cannot_escape(self):
        self.put("nested/a.tmp")
        plan = self.plan()
        outside = Path(self.root, "other")
        (self.out / "nested").rename(outside)
        link_directory(str(outside), str(self.out / "nested"))
        self.assertEqual(apply(plan)["blocked"], 1)
        self.assertTrue((outside / "a.tmp").is_file())

    def test_replaced_root_is_rejected_at_apply(self):
        self.put("a.tmp")
        plan = self.plan()
        held = self.out.rename(Path(self.root, "held"))
        link_directory(str(held), str(self.out))
        self.assertEqual(apply(plan)["blocked"], 1)
        self.assertTrue((held / "a.tmp").is_file())

    @unittest.skipIf(os.name == "nt", "Windows 创建文件软链接需要权限")
    def test_symlink_is_neither_a_target_nor_a_retained_version(self):
        self.put("a_v1.md", "a_v2.md", "other.md")
        (self.out / "alias.tmp").symlink_to(self.out / "other.md")
        plan = self.plan()
        self.assertEqual(plan["rel_paths"], ["a_v1.md"])
        winner = self.out / "a_v2.md"
        winner.unlink()
        winner.symlink_to(self.out / "other.md")
        self.assertFalse(self.rows())
        self.assertEqual(apply(plan)["blocked"], 1)
        self.assertTrue((self.out / "a_v1.md").exists())

    def test_integrity_expiry_and_failed_recycle(self):
        self.put("a.tmp", "b.tmp")
        self.assertEqual(apply(self.plan(ttl_sec=0))["status"], "expired")
        plan = self.plan(rel_paths=["a.tmp"])
        data_path = Path(self.root, "plans", plan["plan_id"] + ".json")
        raw = data_path.read_bytes()
        body = json.loads(raw)
        self.assertEqual(body["plan_type"], "artifact")
        self.assertNotIn(plan["confirm_token"].encode(), raw)
        data_path.write_text(json.dumps(dict(body, rel_paths=["b.tmp"])), encoding="utf-8")
        self.assertEqual(apply(plan)["status"], "invalid_plan")
        data_path.write_bytes(raw)
        Path(self.root, "Trash").write_bytes(b"not a directory")
        receipt = apply(plan)
        self.assertEqual((receipt["failed"], receipt["freed_bytes"], receipt["trashed_bytes"]), (1, 0, 0))
        self.assertEqual(set(self.rows()), {"a.tmp", "b.tmp"})

    def test_selection_beyond_first_page_and_explicit_delete_receipt(self):
        self.put(*(f"{i:02}.tmp" for i in range(40)))
        self.assertEqual(artifacts.scan_artifacts(self.out)["omitted_items"], 10)
        plan = self.plan(rel_paths=["39.tmp"], mode="delete")
        receipt = apply(plan)
        self.assertEqual((receipt["freed_bytes"], receipt["trashed_bytes"]), (32, 0))
        self.assertEqual(len(self.rows()), 39)
        self.assertFalse((self.out / "39.tmp").exists())


class TestChannels(AgentHome):
    def setUp(self):
        super().setUp()
        self.out = self.h("output")
        for name, size in (("x_v1.md", 100), ("x_v2.md", 50), ("log.tmp", 2048), ("result.pyc", 1)):
            write(Path(self.out, name), size, age_days=10)

    def test_cli_scan_select_save_apply(self):
        self.assertIn("--artifacts", json.loads(self.cli("--describe"))["commands"]["artifacts"])
        args = ["--artifacts", self.out, "--age", "7", "--kind", "old_version", "--kind", "backup"]
        scan = json.loads(self.cli(*args, "--min-size", "1KB", "--limit", "1", "--format", "json"))
        self.assertEqual([i["rel_path"] for i in scan["items"]], ["log.tmp"])
        self.assertIn("产物审计", self.cli(*args, "--format", "text"))
        self.assertIn("已有更新版本", self.cli(*args, "--format", "agent-md"))
        self.cli(*args, "--save-plan", "--select", "../log.tmp", code=2)
        self.cli(*args, "--select", "x_v2.md", code=2)
        plan = self.output(*args, "--save-plan", "--select", "x_v1.md", "--select", "log.tmp")
        self.assertEqual(plan["summary"]["target_count"], 2)
        self.assertTrue(Path(self.out, "log.tmp").is_file())
        receipt = self.output("--apply", plan["plan_id"], "--confirm", plan["confirm_token"])
        self.assertEqual((receipt["trashed_bytes"], receipt["freed_bytes"]), (2148, 0))
        self.assertEqual(set(os.listdir(self.out)), {"x_v2.md", "result.pyc"})

    def test_mcp_stdio_scan_plan_apply(self):
        def send(name, **kwargs):
            payload = (json.dumps(call(1, name, **kwargs)) + "\n").encode()
            return json.loads(self.cli("--mcp", stdin=payload))

        data = send("scan_stale_artifacts", directory=self.out, min_age_days=7,
                    min_size="10B", kinds=["old_version"])["result"]
        row, = data["structuredContent"]["items"]
        self.assertEqual(row["superseded_by"], "x_v2.md")
        self.assertTrue(row["reason"])
        self.assertIn("error", send("plan_artifact_clean", directory=self.out, rel_paths=["x_v2.md"]))
        plan = send("plan_artifact_clean", directory=self.out, rel_paths=["x_v1.md"])["result"]["structuredContent"]
        self.assertEqual(plan["plan_type"], "artifact")
        response = send("apply_cache_clean", plan_id=plan["plan_id"], confirm_token=plan["confirm_token"])
        self.assertEqual(response["result"]["structuredContent"]["trashed_bytes"], 100)
        self.assertTrue(Path(self.out, "x_v2.md").exists())
        self.assertFalse(Path(self.out, "x_v1.md").exists())

    def test_http_auth_lock_scan_selected_recycle(self):
        app, httpd, _ = server.serve(0)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def post(route, status=200, headers=None, **kw):
            conn = HTTPConnection(*httpd.server_address, timeout=5)
            try:
                if route != "clean":
                    kw.setdefault("directory", self.out)
                payload = json.dumps(kw).encode()
                conn.request("POST", "/api/artifacts/" + route, payload,
                             {"X-Token": app.token, "Content-Type": "application/json", **(headers or {})})
                with conn.getresponse() as resp:
                    data = json.loads(resp.read())
                    self.assertEqual(resp.status, status, data)
                    return data
            finally:
                conn.close()

        for route in ("scan", "plan", "clean"):
            post(route, 403, {"X-Token": "bad"})
            post(route, 403, {"Host": "invalid.local"})
            with app.busy:
                post(route, 409)
        post("scan", 400, directory=os.path.abspath(os.sep))
        post("clean", 400)
        post("plan", 400)
        post("plan", 400, rel_paths=[])
        post("plan", 400, rel_paths=["../log.tmp"])
        post("clean", 400, rel_paths=["log.tmp"], mode="delete")
        data = post("scan", kinds=["backup"], min_age_days=7)
        row, = data["items"]
        self.assertEqual(row["rel_path"], "log.tmp")
        post("plan", 409, rel_paths=["log.tmp"], fingerprints={"log.tmp": "stale"})
        plan = post("plan", rel_paths=["log.tmp"], fingerprints={"log.tmp": row["fingerprint"]})
        self.assertEqual((plan["risk_tier"], plan["mode"], plan["reversible"]), ("medium", "recycle", True))
        self.assertTrue(Path(self.out, "log.tmp").is_file())
        credentials = {k: plan[k] for k in ("plan_id", "confirm_token")}
        post("clean", 400, mode="delete", **credentials)
        receipt = post("clean", **credentials)
        post("clean", 409, **credentials)
        self.assertEqual((receipt["trashed_bytes"], receipt["freed_bytes"]), (2048, 0))
        self.assertFalse(Path(self.out, "log.tmp").is_file())
        self.assertTrue(Path(self.out, "x_v1.md").is_file())
        direct = post("plan", rel_paths=["x_v1.md"], mode="delete")
        self.assertFalse(direct["reversible"])
        self.assertTrue(Path(self.out, "x_v1.md").is_file())
        result = post("clean", plan_id=direct["plan_id"], confirm_token=direct["confirm_token"])
        self.assertGreater(result["freed_bytes"], 0)
        self.assertEqual(result["trashed_bytes"], 0)
        self.assertFalse(app.busy.locked())


if __name__ == "__main__":
    unittest.main()
