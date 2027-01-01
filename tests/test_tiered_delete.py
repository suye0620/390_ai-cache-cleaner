"""分级清理策略：所有计划、执行和回收站均限于 FakeHome。"""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from fixtures_cleaner import PROJECT, write
from test_agent_and_mcp import AgentHome
from aicleaner import agent, cleaner, mcp_app, mcp_server
from aicleaner.rules import RULE_MAP


def mcp(name, **arguments):
    return mcp_server._call({"name": name, "arguments": arguments})["structuredContent"]


def apply(plan):
    return agent.apply_plan(plan["plan_id"], plan["confirm_token"])


class TestTieredDelete(AgentHome):
    def check_policy(self, plan, tier, mode):
        self.assertEqual(plan["risk_tier"], tier)
        self.assertEqual(plan["default_mode"], "delete" if tier == "low" else "recycle")
        self.assertEqual(plan["mode"], mode)
        self.assertIs(plan["reversible"], mode == "recycle")
        self.assertIs(plan["requires_confirmation"], True)
        self.assertTrue(plan["dry_run"])

    def test_only_nonempty_pure_p1_cache_defaults_to_delete(self):
        for priorities in ([], [1], [1, 1], [1, 2], [3], [1, 4], [5]):
            with self.subTest(priorities=priorities):
                expected = "delete" if set(priorities) == {1} else "recycle"
                self.assertEqual(agent.default_mode_for_plan(priorities=priorities), expected)
        for kind, scope in (("artifact", None), ("session", "intermediates"), ("session", "all")):
            self.assertEqual(cleaner.default_mode_for_plan(priorities=[1], kind=kind, scope=scope), "recycle")

    def test_high_priorities_stay_display_only_even_with_mode_override(self):
        for level in (4, 5):
            with self.subTest(level=level):
                policy = cleaner.plan_policy(priorities=[1, level])
                self.assertEqual((policy["risk_tier"], policy["mode"]), ("high", "recycle"))
                self.assertTrue(policy["reversible"] and policy["requires_confirmation"])
                with self.assertRaises(ValueError):
                    agent.select_requests(priorities=[1, level])
                with patch.object(RULE_MAP["cx_logs"], "priority", level), self.assertRaises(ValueError):
                    agent.create_plan(["cx_logs"], mode="delete")
        self.assertTrue(self.log.exists())

    def test_p1_default_is_bound_to_the_saved_plan_and_frees_space(self):
        plan = agent.create_plan(["cc_cache", "cx_logs", "cx_tmp", "cd_crash"])
        self.check_policy(plan, "low", "delete")
        self.assertTrue(self.log.exists() and self.cache.exists())
        result = apply(plan)
        self.assertEqual((result["freed_bytes"], result["trashed_bytes"]), (6144, 0))
        self.assertFalse(self.log.exists() or self.cache.exists() or Path(self.root, "Trash").exists())
        self.assertEqual(apply(plan)["status"], "invalid_plan")

    def test_cleaner_uses_one_default_for_the_whole_batch(self):
        worker = cleaner.Cleaner()
        worker.run([{"id": "cc_cache"}])
        self.assertEqual(worker.status()["report"]["mode"], "delete")
        self.assertFalse(self.cache.exists() or Path(self.root, "Trash").exists())
        worker.run([{"id": "cx_logs"}, {"id": "cc_backups"}])
        self.assertEqual(worker.status()["report"]["mode"], "recycle")
        self.assertTrue(Path(self.root, "Trash", self.log.name).is_file())

    def test_cli_json_and_agent_preview_and_explicit_recycle(self):
        args = ("--clean", "--rule", "cx_logs")
        self.check_policy(json.loads(self.cli(*args, "--json")), "low", "delete")
        self.check_policy(self.output(*args), "low", "delete")
        plan = self.output(*args, "--mode", "recycle", "--save-plan")
        self.check_policy(plan, "low", "recycle")
        result = apply(plan)
        self.assertEqual((result["freed_bytes"], result["trashed_bytes"]), (0, 2048))
        self.assertTrue(Path(self.root, "Trash", self.log.name).is_file())

    def test_cli_yes_cannot_bypass_medium_or_high_confirmation(self):
        for rid in ("cc_backups", "ol_models", "cx_sessions"):
            with self.subTest(rule=rid):
                self.cli("--clean", "--rule", "cx_logs", "--rule", rid, "--mode", "delete", "--yes", code=2)
                self.assertTrue(self.log.exists() and self.session.exists())
        result = self.output("--clean", "--rule", "cx_logs", "--yes")
        self.assertEqual((result["mode"], result["freed_bytes"]), ("delete", 2048))

    def test_mixed_cache_plans_take_highest_risk_even_if_preview_truncated(self):
        for rid, tier in (("cc_backups", "medium"), ("ol_models", "medium"), ("playwright", "medium"),
                          ("cx_runtimes", "medium"), ("cx_sessions", "high"), ("cx_images", "high"),
                          ("cx_archived", "high"), ("cx_artifacts", "high"), ("cx_worktrees", "high")):
            with self.subTest(rule=rid):
                plan = agent.create_plan(["cx_logs", rid])
                self.check_policy(agent.plan_view(plan, limit=1), tier, "recycle")
                self.assertEqual(agent.apply_plan(plan["plan_id"], "")["status"], "invalid_plan")
                self.assertTrue(self.log.exists())

    def test_increased_risk_after_preview_blocks_default_delete(self):
        plan = agent.create_plan(["cx_logs"])
        with patch.object(RULE_MAP["cx_logs"], "high_risk", True):
            self.assertEqual(apply(plan)["status"], "invalid_plan")
            self.check_policy(agent.create_plan(["cx_logs"]), "high", "recycle")
        self.assertTrue(self.log.exists())

    def test_web_and_mcp_app_advertise_the_same_policy(self):
        for js in ((PROJECT / "web/app.js").read_text(encoding="utf-8"), mcp_app.render_mcp_app_html()):
            for label in ("低风险 · 直接删除释放空间", "中风险 · 需确认", "高风险 · 默认可撤销（移入废纸篓）"):
                self.assertIn(label, js)
        tools = {tool["name"]: tool for tool in mcp_server.TOOLS}
        for name in ("plan_cache_clean", "plan_artifact_clean", "plan_session_clean"):
            tool = tools[name]
            self.assertEqual(tool["_meta"]["ui"]["resourceUri"], "ui://prune/app.html")
            field = tool["inputSchema"]["properties"]["mode"]
            self.assertNotIn("default", field)
            self.assertCountEqual(field["enum"], ["recycle", "delete"])

    def test_mcp_cache_defaults_and_overrides(self):
        self.check_policy(mcp("plan_cache_clean", rules=["cx_logs"]), "low", "delete")
        self.check_policy(mcp("plan_cache_clean", rules=["cx_logs"], mode="recycle"), "low", "recycle")
        plan = mcp("plan_cache_clean", rules=["cx_logs", "cc_backups"], mode="delete")
        self.check_policy(plan, "medium", "delete")
        self.assertTrue(self.log.exists())
        with self.assertRaises(ValueError):
            mcp("apply_cache_clean", plan_id=plan["plan_id"], confirm_token=plan["confirm_token"], mode="delete")
        self.assertEqual(apply(plan)["freed_bytes"], 2048)

    def test_artifact_kinds_are_medium_and_require_their_own_token(self):
        out = Path(self.h("output"))
        names = ["report_v1.md", "report_v2.md", "doc.bak", "app.pyc"]
        for name in names:
            write(out / name, 32, age_days=20)
        plan = mcp("plan_artifact_clean", directory=str(out))
        self.check_policy(plan, "medium", "recycle")
        self.assertCountEqual([i["kind"] for i in plan["items"]], ["old_version", "backup", "intermediate"])
        direct = agent.create_artifact_plan(out, mode="delete")
        self.check_policy(direct, "medium", "delete")
        self.assertEqual(agent.apply_plan(plan["plan_id"], direct["confirm_token"])["status"], "invalid_plan")
        self.assertTrue(all((out / name).exists() for name in names))
        self.assertEqual(apply(plan)["trashed_bytes"], 96)
        self.assertTrue((out / "report_v2.md").is_file())

    def session_targets(self):
        logs = Path(self.h(".gemini/antigravity/brain/a/.system_generated/logs"))
        write(logs / "tool.log", 50, age_days=30)
        write(logs / "transcript.jsonl", 100, age_days=30)
        return logs / "transcript.jsonl"

    def test_session_intermediates_default_to_medium_and_keep_transcript(self):
        chat = self.session_targets()
        plan = mcp("plan_session_clean", session_keys=["antigravity:a"])
        self.check_policy(plan, "medium", "recycle")
        self.assertEqual(plan["scope"], "intermediates")
        self.assertEqual(apply(plan)["trashed_bytes"], 50)
        self.assertTrue(chat.exists())

    def test_session_all_recycles_and_cannot_be_upgraded_after_preview(self):
        chat = self.session_targets()
        plan = self.output("--sessions", "--session-key", "antigravity:a", "--scope", "all", "--save-plan")
        self.check_policy(plan, "high", "recycle")
        path = Path(self.root, "plans", plan["plan_id"] + ".json")
        original = path.read_bytes()
        path.write_text(json.dumps(dict(json.loads(original), mode="delete")), encoding="utf-8")
        self.assertEqual(apply(plan)["status"], "invalid_plan")
        self.assertTrue(chat.exists())
        path.write_bytes(original)
        result = apply(plan)
        self.assertEqual((result["freed_bytes"], result["trashed_bytes"]), (0, 150))
        self.assertTrue(Path(self.root, "Trash", chat.name).is_file())

    def test_session_all_direct_delete_requires_explicit_mode_and_confirmation(self):
        chat = self.session_targets()
        args = dict(session_keys=["antigravity:a"], scope="all")
        self.check_policy(mcp("plan_session_clean", **args), "high", "recycle")
        plan = mcp("plan_session_clean", **args, mode="delete")
        self.check_policy(plan, "high", "delete")
        self.assertEqual(agent.apply_plan(plan["plan_id"], "")["status"], "invalid_plan")
        self.assertTrue(chat.exists())
        result = apply(plan)
        self.assertEqual((result["freed_bytes"], result["trashed_bytes"]), (150, 0))
        self.assertFalse(chat.exists() or Path(self.root, "Trash").exists())

    def test_session_all_recycle_failure_never_falls_back_to_delete(self):
        chat = self.session_targets()
        plan = agent.create_session_plan(["antigravity:a"], scope="all")
        Path(self.root, "Trash").write_bytes(b"unavailable")
        result = apply(plan)
        self.assertEqual((result["status"], result["freed_bytes"], result["trashed_bytes"]), ("partial", 0, 0))
        self.assertTrue(chat.exists())


if __name__ == "__main__":
    unittest.main()
