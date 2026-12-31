"""只在临时 home 上验证会话清单、授权、计划和三个通道。"""
import io
import json
import os
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from fixtures_cleaner import DAY, FakeHome, write
from test_agent_and_mcp import AgentHome, call, rpc
from aicleaner import agent, engine, fsutil, server, sessions, transcripts
from tools.make_demo import session_examples

SID = "019cb702-7e78-77ce-8807-12d09fafb53b"
AG = ".gemini/antigravity/brain/a"
CHAT = AG + "/.system_generated/logs/transcript.jsonl"
LOG = AG + "/.system_generated/logs/tool.log"
KEY = "antigravity:a"
SECRETS = ["sk-0123456789ab", "ghp_0123456789abcd", "AIza0123456789abcdefghijk",
           "Bearer 0123456789.ab_cd", "password=not-for-export", '"api_key": "do not reveal"',
           "secret='quoted value'", "token: sample_token", "passwd=SomePass!",
           "-----BEGIN RSA PRIVATE KEY-----\nVERY_PRIVATE\n-----END RSA PRIVATE KEY-----"]


def apply(plan):
    return agent.apply_plan(plan["plan_id"], plan["confirm_token"])


def put(path, *rows, age=0, array=False):
    data = json.dumps(rows) if array else "\n".join(map(json.dumps, rows))
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data, encoding="utf-8")
    when = time.time() - age * DAY
    os.utime(p, (when, when))
    return p


class TestDiscovery(FakeHome):
    def test_isolated_demo_examples_and_breakdown(self):
        session_examples(self.home)
        result = sessions.list_sessions()
        self.assertEqual(len(result["sessions"]), 3)
        rows = {r["tool"]: r for r in result["sessions"]}
        ag = rows["antigravity"]
        self.assertEqual(ag["intermediate_bytes"], 256 * 1024)
        self.assertEqual(ag["transcript_paths"], [".system_generated/logs/transcript.jsonl"])
        self.assertEqual([i["name"] for i in ag["deliverables"]], ["walkthrough.md"])
        self.assertEqual(rows["claude_code"]["intermediate_bytes"], 2 * 1024**2)
        self.assertEqual(rows["codex"]["session_id"], SID)
        for row in rows.values():
            self.assertTrue(row["transcript_consent_required"])
            self.assertFalse(row["is_own_session"])
            self.assertEqual(row["total_bytes"], sum(row[k + "_bytes"] for k in ("intermediate", "deliverable", "transcript")))
            self.assertNotIn(self.home, json.dumps(row))
        review = sessions.review_sessions(consent_read_transcripts=True)
        self.assertEqual({i["importance"] for i in review["sessions"]}, {"low", "medium", "high"})
        self.assertTrue(all(i["digest"]["last_reply"] for i in review["sessions"]))
        self.assertEqual(review["summary"]["by_recommendation"]["clean_intermediates"], 2)

    def test_brain_fallbacks_protection_and_filters(self):
        for name in ("scratch/a", "browser_sandbox/page", "browser_evidence/page", ".tempmediaStorage/image",
                     ".system_generated/log", "plan.md.resolved.1"):
            write(self.h(AG, name), 15, age_days=12)
        write(self.h(AG, "plan.md"), 11, age_days=12)
        write(self.h(AG, "upload.png"), 23, age_days=12)
        write(self.h(".gemini/antigravity/scratch/project/src.py"), 123)
        put(self.h(AG, "transcript-old.jsonl"), {"role": "user", "text": "回退记录"}, age=12)
        write(self.h(AG + "2/summary.md"), 42)
        row, = sessions.list_sessions(min_size=100, min_age_days=7)["sessions"]
        self.assertEqual((row["intermediate_bytes"], row["deliverable_bytes"]), (90, 34))
        self.assertEqual(row["transcript_paths"], ["transcript-old.jsonl"])
        self.assertEqual(row["age_days"], 12)
        self.assertEqual(sessions.list_sessions(limit=1)["summary"]["omitted_sessions"], 1)
        review = sessions.review_sessions(consent_read_transcripts=True)
        first, second = review["sessions"]
        self.assertEqual(first["digest"]["first_request"], "回退记录")
        self.assertEqual(second["summary_paths"], ["summary.md"])
        self.assertFalse(second["has_transcript"])
        self.assertEqual(second["review_status"], "metadata_only")

    def test_claude_codex_exact_association_and_archives(self):
        for name in ("projects/p/c.jsonl", "projects/p/c/tool-results/t", "projects/p/memory/p.md",
                     "file-history/c/prev", "todos/c-agent.json", "todos/copy.json"):
            write(self.h(".claude", name), 17)
        write(self.h(f".codex/sessions/x/y/rollout-2026-{SID}.jsonl.zst"), 5)
        write(self.h(".codex/archived_sessions/arch.jsonl"), 9)
        for name in (f"shell_snapshots/{SID}.sh", f"turn-diff-snapshots/{SID}/state",
                     f"shell_snapshots/{SID}more.sh", "shell_snapshots/archived.sh"):
            write(self.h(".codex", name), 11)
        rows = {r["session_id"]: r for r in sessions.list_sessions(limit=0)["sessions"]}
        self.assertEqual(set(rows), {"c", SID, "arch"})
        self.assertEqual(rows["c"]["key"], "claude_code:p:c")
        self.assertEqual(rows["c"]["intermediate_bytes"], 51)
        self.assertEqual(rows[SID]["intermediate_bytes"], 22)
        self.assertEqual(rows["arch"]["intermediate_bytes"], 0)
        write(self.h(f".codex/archived_sessions/{SID}.jsonl"), 13)
        repeated = sessions.list_sessions(tools=["codex"])["sessions"]
        self.assertEqual(len({r["key"] for r in repeated}), 3)
        self.assertTrue(all(not r["intermediates"] for r in repeated))

    def test_editor_paths_platforms_and_both_json_sources(self):
        for platform, root in (("windows", "AppData/Roaming"), ("macos", "Library/Application Support"),
                               ("linux", ".config")):
            with self.subTest(platform=platform), patch.dict(os.environ, AICLEAN_FAKE_PLATFORM=platform):
                for app, ext in (("Code", "saoudrizwan.claude-dev"), ("Cursor", "rooveterinaryinc.roo-cline"),
                                 ("Trae CN", "kilocode.kilo-code")):
                    base = Path(self.h(root, app, "User/globalStorage", ext))
                    write(base / "checkpoints/42/a", 19)
                    task = base / "tasks/42"
                    if app == "Code":
                        put(task / "ui_messages.json", {"say": "task", "text": "任务"},
                            {"say": "text", "text": "答复"}, array=True)
                    else:
                        put(task / "api_conversation_history.json", {"role": "user", "content": "任务"},
                            {"role": "assistant", "content": [{"text": "答复"}]}, array=True)
                rows = sessions.review_sessions(consent_read_transcripts=True)["sessions"]
                self.assertEqual({r["key"] for r in rows}, {"vscode:cline:42", "cursor:roo:42", "traecn:kilo:42"})
                self.assertEqual(len(sessions.list_sessions(tools=["roo"])["sessions"]), 1)
                for r in rows:
                    self.assertEqual(r["intermediate_bytes"], 19)
                    self.assertEqual((r["digest"]["first_request"], r["digest"]["last_reply"]), ("任务", "答复"))

    def test_scandir_and_lstat_denials_visible_without_retry_or_chmod(self):
        write(self.h(CHAT))
        for func, target in (("scandir", self.h(AG)), ("lstat", self.h(CHAT)),
                             ("scandir", self.h(".gemini/antigravity/brain"))):
            original = getattr(os, func)

            def deny(path, *args, **kw):
                if str(path) == target:
                    raise PermissionError(target)
                return original(path, *args, **kw)

            with self.subTest(func=func, target=target), patch.object(os, func, deny), patch("os.chmod") as chmod:
                denied, = sessions.list_sessions(min_size="1GB")["permission_required_items"]
                self.assertEqual(denied["access"], "permission_required")
                self.assertTrue(denied["permission_reason"] and denied["grant_hint"])
                self.assertEqual(sessions.list_sessions(include_permission_errors=False)["sessions"], [])
                row, = sessions.review_sessions(consent_read_transcripts=True)["sessions"]
                self.assertEqual(row["review_status"], "permission_required")
                self.assertEqual(row["recommendation"], "grant_permission")
                with self.assertRaises(PermissionError):
                    sessions.create_session_plan([row["key"]])
                chmod.assert_not_called()

    @unittest.skipIf(os.name == "nt", "Windows 创建软链接需要权限")
    def test_linked_parents_and_files_not_followed(self):
        other = Path(self.root, "other")
        write(other / "b.jsonl")
        Path(self.h(".codex")).symlink_to(other, target_is_directory=True)
        brain = Path(self.h(AG))
        brain.mkdir(parents=True)
        (brain / "transcript.jsonl").symlink_to(other / "b.jsonl")
        (brain / "scratch").symlink_to(other, target_is_directory=True)
        os.link(other / "b.jsonl", brain / "transcript-two.jsonl")
        row, = sessions.list_sessions()["sessions"]
        self.assertFalse(row["has_transcript"])
        self.assertFalse(row["intermediates"])
        with self.assertRaises(ValueError):
            sessions.create_session_plan([row["key"]], scope="all")


class TestReview(FakeHome):
    def test_list_plan_and_mixed_review_never_open_transcripts(self):
        own = put(self.h(CHAT), {"role": "user", "text": "当前正文"})
        other = put(self.h(".claude/projects/p/other.jsonl"), {"type": "user", "message": {"content": "其他正文"}})
        write(self.h(LOG), 8)
        original = os.open

        def guarded(path, *args, **kwargs):
            if Path(path) in (own, other):
                self.fail("不得在此阶段打开任何聊天正文")
            return original(path, *args, **kwargs)

        with patch.dict(os.environ, AICLEAN_CURRENT_SESSION="a"), patch("os.open", guarded), \
                patch("builtins.open", side_effect=AssertionError), patch("io.open", wraps=io.open) as opened:
            listing = sessions.list_sessions()
            self.assertTrue(listing["sessions"][0]["is_own_session"])
            self.assertFalse(listing["sessions"][0]["transcript_consent_required"])
            result = sessions.review_sessions()
            self.assertEqual(result["status"], "consent_required")
            self.assertEqual([i["session_id"] for i in result["pending_consent_sessions"]], ["other"])
            self.assertIn("授权", result["consent_prompt"])
            self.assertNotIn("正文", json.dumps(result, ensure_ascii=False))
            opened.assert_not_called()
            sessions.create_session_plan([KEY], scope="all")
            self.assertTrue(all(isinstance(c.args[0], int) for c in opened.call_args_list))
            with self.assertRaises(ValueError):
                sessions.review_sessions(consent_read_transcripts="true")
        own_review = sessions.review_sessions(session_keys=[KEY], current_session="a")
        self.assertEqual(own_review["sessions"][0]["digest"]["first_request"], "当前正文")

    def test_permission_denied_only_at_read(self):
        write(self.h(CHAT))
        with patch("os.open", side_effect=PermissionError), patch("os.chmod") as chmod:
            row, = sessions.review_sessions(consent_read_transcripts=True)["sessions"]
            self.assertEqual(row["review_status"], "permission_required")
            self.assertIn("权限", row["grant_hint"])
            self.assertNotIn("digest", row)
            chmod.assert_not_called()

    def test_redact_all_surfaces_before_truncation(self):
        for secret in SECRETS:
            self.assertEqual(sessions.redact_text(secret), "[REDACTED]")
        put(self.h(CHAT), {"role": "user", "text": " ".join(SECRETS)},
            {"role": "user", "text": "最后需求"}, {"role": "assistant", "text": "答复 " + SECRETS[-1]})
        result = sessions.review_sessions(consent_read_transcripts=True)
        row = result["sessions"][0]
        d = row["digest"]
        self.assertEqual((d["turns"], d["last_request"], d["last_reply"]), (2, "最后需求", "答复 [REDACTED]"))
        self.assertGreaterEqual(d["redacted_count"], len(SECRETS))
        for text in ("0123456789", "not-for-export", "do not reveal", "quoted value", "SomePass", "VERY_PRIVATE",
                     "sample_token", "PRIVATE KEY"):
            self.assertNotIn(text, json.dumps(result))
        short = sessions.review_sessions(max_excerpt_chars=10, consent_read_transcripts=True)["sessions"][0]["digest"]
        self.assertEqual(short["first_request"], "[REDACTED]")
        self.assertTrue(short["truncated"])

    def test_large_head_tail_budget_and_malformed_input(self):
        first = b'{"role":"user","text":"first"}'
        last = b'{"role":"assistant","text":"last"}'

        class Count(io.BytesIO):
            consumed = 0

            def read(self, size=-1):
                data = super().read(size)
                self.consumed += len(data)
                return data

        for filename, body in (("a.jsonl", first + b"\ninvalid\n" + b"x" * 10**6 + b"\n" + last),
                               ("ui_messages.json", b"[" + first + b',{"ignored":"' + b"x" * 10**6 + b'"},' + last + b"]")):
            with Count(body) as buf:
                d, note = transcripts.read_digest(buf, filename, 240)
                self.assertTrue(d["truncated"])
                self.assertEqual((d["first_request"], d["last_reply"]), ("first", "last"))
                self.assertLessEqual(buf.consumed, 262144)
                self.assertIn("抽样", note)

    def test_codex_events_and_claude_tool_messages(self):
        put(self.h(".codex/sessions/ro.jsonl"),
            {"type": "event_msg", "payload": {"type": "user_message", "message": "重复"}},
            {"type": "response_item", "payload": {"role": "user", "content": [{"type": "input_text", "text": "首问"}]}},
            {"type": "response_item", "payload": {"type": "function_call", "arguments": "隐藏参数"}},
            {"type": "response_item", "payload": {"role": "assistant", "content": [{"type": "output_text", "text": "答"}]}})
        put(self.h(".claude/projects/p/claude.jsonl"),
            {"type": "user", "message": {"content": "首问"}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "input": "隐藏参数"},
                                                         {"type": "text", "text": "答"}]}})
        for row in sessions.review_sessions(consent_read_transcripts=True)["sessions"]:
            d = row["digest"]
            self.assertEqual((d["turns"], d["first_request"], d["last_reply"], d["tool_calls"]), (1, "首问", "答", 1))
            self.assertNotIn("隐藏参数", str(row))

    def test_antigravity_step_summary_and_scoped_consent(self):
        primary = put(self.h(CHAT), {"step": {"type": "USER_INPUT", "user_input": {"items": [{"text": "查耗时"}]}}},
                      {"step": {"type": "PLANNER_RESPONSE", "step_summary": "统计完成 token=hidden"}})
        put(self.h(AG, "transcript-old.jsonl"), {"role": "user", "text": "备用聊天"})
        put(self.h(".codex/sessions/x.jsonl"), {"role": "user", "text": "另一会话"})
        with patch("os.open", wraps=os.open) as opened:
            result = sessions.review_sessions(session_keys=[KEY], consent_read_transcripts=True)
        self.assertEqual([c.args[0] for c in opened.call_args_list], [str(primary)])
        digest = result["sessions"][0]["digest"]
        self.assertEqual((digest["first_request"], digest["last_reply"]), ("查耗时", "统计完成 [REDACTED]"))

    def test_zstd_degrades_and_native_when_available(self):
        path = Path(self.h(".codex/sessions/z.jsonl.zst"))
        write(path)
        with patch.dict(sys.modules, {"compression": None, "compression.zstd": None}):
            row, = sessions.review_sessions(consent_read_transcripts=True)["sessions"]
            self.assertEqual(row["note"], "需要 zstd 支持，已基于元数据评估")
        try:
            from compression import zstd
        except ImportError:
            return
        path.write_bytes(zstd.compress(b'{"role":"user","text":"zstd password=test"}\n'))
        row, = sessions.review_sessions(consent_read_transcripts=True)["sessions"]
        self.assertEqual(row["digest"]["first_request"], "zstd [REDACTED]")

    def test_age_digest_and_recommendation(self):
        put(self.h(".codex/archived_sessions/old.jsonl"), {"role": "user", "text": "test"}, age=45)
        row, = sessions.review_sessions(consent_read_transcripts=True)["sessions"]
        self.assertEqual((row["importance"], row["recommendation"]), ("low", "clean_all"))
        self.assertTrue(row["reasons"])
        self.assertIn("--scope all", sessions.review_sessions(consent_read_transcripts=True)["recommended_actions"][0]["plan_command"])


class TestSessionPlan(FakeHome):
    def setUp(self):
        super().setUp()
        self.kept = [self.h(AG, n) for n in ("final.md", "image.png", "scratch/auth.json",
                                            "scratch/nested/AGENTS.md", "scratch/state.sqlite-wal",
                                            "scratch/memory/note", "config.toml.resolved.1")]
        self.movable = [self.h(LOG), self.h(AG, "scratch/nested/temp"), self.h(AG, "browser_evidence/data")]
        for path in [*self.kept, *self.movable, self.h(CHAT)]:
            write(path, 13)

    def test_only_intermediates_and_replay(self):
        before = {p: Path(p).read_bytes() for p in [*self.kept, self.h(CHAT)]}
        plan = sessions.create_session_plan([KEY, KEY])
        self.assertEqual((plan["plan_type"], plan["scope"]), ("session", "intermediates"))
        self.assertEqual(plan["summary"]["size_bytes"], 39)
        receipt = apply(plan)
        self.assertEqual((receipt["trashed_bytes"], receipt["freed_bytes"]), (39, 0))
        self.assertEqual(receipt["status"], "ok")
        self.assertEqual(apply(plan)["status"], "invalid_plan")
        self.assertTrue(all(not Path(p).exists() for p in self.movable))
        self.assertEqual(before, {p: Path(p).read_bytes() for p in before})
        self.assertFalse(Path(self.h(AG, "browser_evidence")).exists())

    def test_ordinary_brain_rule_also_preserves_nested_transcripts(self):
        extra = self.h(AG, ".system_generated/transcript-backup.jsonl")
        write(extra, 24)
        self.clean("ag_brain_sys", age=0, mode="recycle")
        self.assertTrue(Path(self.h(CHAT)).is_file())
        self.assertTrue(Path(extra).is_file())

    def test_recycle_permission_error_is_reported(self):
        plan = sessions.create_session_plan([KEY])
        with patch.object(fsutil, "_trash_dirs", side_effect=PermissionError), patch("os.chmod") as chmod:
            receipt = apply(plan)
            chmod.assert_not_called()
        self.assertEqual(receipt["status"], "partial")
        self.assertEqual(receipt["trashed_bytes"], 0)
        self.assertTrue(receipt["permission_required_items"][0]["grant_hint"])
        self.assertTrue(all(Path(p).exists() for p in self.movable))

    def test_lost_root_permission_during_apply_blocks_targets(self):
        plan = sessions.create_session_plan([KEY])
        original = os.scandir

        def lose_access(folder):
            if folder == self.h(".gemini/antigravity/brain"):
                raise PermissionError(folder)
            return original(folder)

        with patch("os.scandir", lose_access):
            receipt = apply(plan)
            with self.assertRaises(PermissionError):
                sessions.create_session_plan([KEY])
        self.assertEqual(receipt["blocked"], plan["summary"]["target_count"])
        self.assertTrue(receipt["permission_required_items"][0]["grant_hint"])
        self.assertTrue(all(Path(p).exists() for p in self.movable))

    def test_all_preserves_deliverables_project_memory_and_database(self):
        claude = ".claude/projects/p"
        checkpoint = "AppData/Roaming/Code/User/globalStorage/saoudrizwan.claude-dev"
        keep = [claude + "/memory/MEMORY.md", claude + "/c/memory/data", ".codex/state.sqlite",
                ".codex/turn-diff-snapshots/arch/state.sqlite-shm", checkpoint + "/tasks/t/upload.png"]
        remove = [claude + "/c.jsonl", claude + "/c/subagents/r.jsonl", ".claude/todos/c-1.json",
                  ".claude/file-history/c/prev", ".codex/archived_sessions/arch.jsonl",
                  ".codex/turn-diff-snapshots/arch/changes", checkpoint + "/tasks/t/ui_messages.json",
                  checkpoint + "/tasks/t/api_conversation_history.json", checkpoint + "/checkpoints/t/a"]
        for name in keep + remove:
            write(self.h(name), 7)
        keys = [r["key"] for r in sessions.list_sessions()["sessions"]]
        plan = sessions.create_session_plan(keys, scope="all")
        self.assertIn("高风险", plan["presentation"]["markdown"])
        r = apply(plan)
        self.assertEqual((r["trashed_bytes"], r["freed_bytes"], r["blocked"]), (52 + 7 * len(remove), 0, 0))
        for p in [self.h(CHAT), *self.movable, *(self.h(n) for n in remove)]:
            self.assertFalse(Path(p).exists(), p)
        for p in [*self.kept, *(self.h(n) for n in keep)]:
            self.assertTrue(Path(p).is_file(), p)

    def test_running_invalid_key_and_guard(self):
        for keys in ([], [KEY, "../a"], [self.h(LOG)], "antigravity:a"):
            with self.assertRaises(ValueError):
                sessions.create_session_plan(keys)
        with patch.object(engine._TargetGuard, "allows", return_value=False), self.assertRaises(ValueError):
            sessions.create_session_plan([KEY])
        self.processes.return_value = {"antigravity.exe"}
        plan = sessions.create_session_plan([KEY])
        self.assertEqual(plan["summary"]["running_tools"][0]["tool"], "antigravity")
        self.assertEqual(apply(plan)["status"], "blocked_running")
        self.processes.return_value = set()
        self.assertEqual(apply(plan)["status"], "ok")

    def test_integrity_expiry_and_concurrent_single_consumer(self):
        self.assertEqual(apply(sessions.create_session_plan([KEY], ttl_sec=0))["status"], "expired")
        plan = sessions.create_session_plan([KEY])
        f = Path(self.root, "plans", plan["plan_id"] + ".json")
        payload = json.loads(f.read_bytes())
        self.assertNotIn(plan["confirm_token"], str(payload))
        self.assertNotIn(self.h(LOG), str(payload))
        f.write_text(json.dumps(dict(payload, scope="all")), encoding="utf-8")
        self.assertEqual(apply(plan)["status"], "invalid_plan")
        plan = sessions.create_session_plan([KEY])
        with ThreadPoolExecutor(2) as pool:
            receipts = list(pool.map(apply, [plan, plan]))
        self.assertCountEqual([r["status"] for r in receipts], ["ok", "invalid_plan"])
        self.assertTrue(Path(self.h(CHAT)).exists())

    def test_same_size_replacement_and_no_delete_fallback(self):
        plan = sessions.create_session_plan([KEY])
        log = Path(self.h(LOG))
        log.rename(log.with_name("hold.log"))
        write(log, 13)
        self.assertGreater(apply(plan)["blocked"], 0)
        plan = sessions.create_session_plan([KEY])
        Path(self.root, "Trash").write_bytes(b"not a directory")
        receipt = apply(plan)
        self.assertGreater(receipt["failed"], 0)
        self.assertEqual(receipt["freed_bytes"], 0)
        self.assertTrue(all(Path(p).exists() for p in self.movable))

    @unittest.skipIf(os.name == "nt", "Windows 创建软链接需要权限")
    def test_intermediate_swap_after_revalidation(self):
        plan = sessions.create_session_plan([KEY])
        parent = Path(self.h(AG, "scratch"))
        original = fsutil.recycle

        def swap(items, result):
            original(items, result)
            if not parent.is_symlink():
                moved = parent.rename(Path(self.root, "elsewhere"))
                parent.symlink_to(moved, target_is_directory=True)

        with patch.object(fsutil, "recycle", side_effect=swap):
            self.assertGreater(apply(plan)["blocked"], 0)
        self.assertTrue((parent / "nested/temp").exists())

    def test_delete_bytes_and_denial_never_changes_permissions(self):
        plan = sessions.create_session_plan([KEY], mode="delete")
        original = os.unlink

        def refuse(path, *args, **kw):
            if str(path) == self.h(LOG):
                raise PermissionError(path)
            return original(path, *args, **kw)

        with patch("os.unlink", refuse), patch("os.chmod") as chmod:
            receipt = apply(plan)
            chmod.assert_not_called()
        self.assertEqual((receipt["failed"], receipt["freed_bytes"], receipt["trashed_bytes"]), (1, 26, 0))
        self.assertEqual(receipt["permission_required_items"][0]["access"], "permission_required")
        self.assertTrue(Path(self.h(LOG)).exists())


class TestSessionChannels(AgentHome):
    def setUp(self):
        super().setUp()
        put(self.h(CHAT), {"role": "user", "text": "对话样本 password=hide123"})
        write(self.h(LOG), 32)

    def test_cli_sessions_consent_review_plan_apply(self):
        self.assertIn("--sessions", json.loads(self.cli("--describe"))["commands"]["sessions"])
        args = ["--sessions", "--tool", "antigravity"]
        self.assertIn("未读聊天正文", self.cli(*args))
        listed = json.loads(self.cli(*args, "--format", "json", "--min-size", "1B", "--age", "0"))
        self.assertEqual([r["key"] for r in listed["sessions"]], [KEY])
        self.assertNotIn("对话样本", str(listed))
        denied = self.output(*args, "--review", code=3)
        self.assertEqual(denied["status"], "consent_required")
        self.assertNotIn("对话样本", str(denied))
        text = self.cli(*args, "--review", "--read-transcripts", "--session-key", KEY, "--format", "agent-md")
        self.assertIn("对话样本", text)
        self.assertNotIn("hide123", text)
        self.assertIn("重要性", text)
        self.assertEqual(self.output(*args, "--review", "--current-session", "a")["status"], "ok")
        for extra in (["--read-transcripts"], ["--save-plan"], ["--review", "--read-trans"],
                      ["--yes"], ["--save-plan", "--session-key", KEY, "--tool", "codex"]):
            self.cli("--sessions", *extra, code=2)
        plan = self.output("--sessions", "--session-key", KEY, "--scope", "intermediates", "--save-plan")
        self.assertTrue(Path(self.h(LOG)).is_file())
        cmd = ["--apply", plan["plan_id"], "--confirm", plan["confirm_token"]]
        self.assertEqual(self.output(*cmd)["trashed_bytes"], 32)
        self.assertEqual(self.output(*cmd, code=3)["status"], "invalid_plan")
        self.assertTrue(Path(self.h(CHAT)).is_file())

    def test_cli_running_blocks_without_consuming(self):
        key = self.output("--sessions", "--tool", "codex")["sessions"][0]["key"]
        plan = self.output("--sessions", "--session-key", key, "--save-plan", "--scope", "all")
        cmd = ["--apply", plan["plan_id"], "--confirm", plan["confirm_token"]]
        self.assertEqual(self.output(*cmd, running=True, code=3)["status"], "blocked_running")
        self.assertEqual(self.output(*cmd)["status"], "ok")

    def test_mcp_stdio_all_three_and_strict_boolean(self):
        msgs = [rpc(1, "tools/list"), call(2, "list_all_sessions", tools=["antigravity"]),
                call(3, "review_session_transcripts", session_keys=[KEY], consent_read_transcripts=False),
                call(4, "review_session_transcripts", session_keys=[KEY], consent_read_transcripts=True),
                call(5, "review_session_transcripts", consent_read_transcripts=1),
                call(6, "review_session_transcripts", current_session="a"),
                call(7, "plan_session_clean", session_keys=[]), call(8, "plan_session_clean", session_keys=[KEY])]
        frames = "".join(json.dumps(m) + "\n" for m in msgs).encode()
        raw = self.cli("--mcp", stdin=frames)
        self.assertNotIn("hide123", raw)
        results = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual(len(results[0]["result"]["tools"]), 10)
        self.assertNotIn("对话样本", str(results[1:3]))
        self.assertEqual(results[2]["result"]["structuredContent"]["status"], "consent_required")
        self.assertIn("对话样本 [REDACTED]", str(results[3]))
        self.assertTrue(all("error" in m for m in results[4:7]))
        plan = results[7]["result"]["structuredContent"]
        msg = call(9, "apply_cache_clean", plan_id=plan["plan_id"], confirm_token=plan["confirm_token"])
        reply = json.loads(self.cli("--mcp", stdin=json.dumps(msg).encode() + b"\n"))
        self.assertEqual(reply["result"]["structuredContent"]["trashed_bytes"], 32)
        self.assertTrue(Path(self.h(CHAT)).exists())

    def test_http_list_consent_clean_and_boundaries(self):
        app, httpd, _ = server.serve(0)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def post(route, status=200, headers=None, **kw):
            conn = HTTPConnection(*httpd.server_address, timeout=5)
            try:
                conn.request("POST", "/api/sessions/" + route, json.dumps(kw).encode(),
                             {"X-Token": app.token, "Content-Type": "application/json", **(headers or {})})
                with conn.getresponse() as response:
                    data = json.loads(response.read())
                    self.assertEqual(response.status, status, data)
                    self.assertEqual(response.getheader("Cache-Control"), "no-store")
                    return data
            finally:
                conn.close()

        for route in ("list", "review", "clean"):
            post(route, 403, {"X-Token": "bad"})
            post(route, 403, {"Host": "invalid.local"})
            with app.busy:
                post(route, 409, consent_read_transcripts=True)
        for flag in (1, "true", False, None):
            denied = post("review", 403, consent_read_transcripts=flag)
            self.assertEqual(denied["status"], "consent_required")
        post("list", 400, current_session="a")
        post("review", 400, consent_read_transcripts=True, session_keys=[])
        row, = post("list", tools=["antigravity"])["sessions"]
        self.assertNotIn("对话样本", str(row))
        review = post("review", session_keys=[KEY], consent_read_transcripts=True)
        self.assertIn("对话样本 [REDACTED]", str(review))
        self.assertNotIn("hide123", str(review))
        for opts in (dict(session_keys=[]), dict(session_keys=["../a"]), dict(session_keys=[KEY], mode="delete"),
                     dict(session_keys=[KEY], allow_running=True), dict(session_keys=[KEY], path=self.h(LOG))):
            post("clean", 400, **opts)
        post("clean", 409, session_keys=[KEY], fingerprints={KEY: "outdated"})
        self.processes.return_value = {"antigravity.exe"}
        blocked = post("clean", 409, session_keys=[KEY])
        self.assertEqual(blocked["status"], "blocked_running")
        self.assertNotIn("--confirm", str(blocked))
        self.processes.return_value = set()
        receipt = post("clean", session_keys=[KEY], mode="recycle", scope="intermediates",
                       fingerprints={KEY: row["fingerprint"]})
        self.assertEqual((receipt["trashed_bytes"], receipt["freed_bytes"]), (32, 0))
        self.assertTrue(Path(self.h(CHAT)).exists())
        self.assertFalse(Path(self.h(LOG)).exists())
        self.assertFalse(app.busy.locked())


if __name__ == "__main__":
    unittest.main()
