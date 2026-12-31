"""一次性模拟目录；演示数据不依赖代码仓库。"""
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

MB = 1024 * 1024


def f(path, size, age=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fp:
        fp.truncate(int(size))
    t = time.time() - age * 86400
    os.utime(path, (t, t))


def session_examples(home):
    """仅合成对话；可在独立临时 home 下验证，不需要重建演示目录。"""
    def transcript(path, age, *messages):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in messages), encoding="utf-8")
        t = time.time() - age * 86400
        os.utime(path, (t, t))

    home = Path(home)
    brain = home / ".gemini/antigravity/brain/demo-session"
    transcript(brain / ".system_generated/logs/transcript.jsonl", 1,
               {"role": "user", "content": "请分析导出任务慢的原因，附件中的凭据已替换为 [REDACTED]。"},
               {"role": "assistant", "content": "瓶颈在重复读取图片。改为分批加载，验证过程见 walkthrough.md。"})
    (brain / "walkthrough.md").write_text("# 导出耗时复核\n保留分批加载前后的统计。\n", encoding="utf-8")
    f(brain / "scratch/profile.csv", 256 * 1024, 8)
    sid = "77336a99-d308-4225-a786-79ac3a868273"
    transcript(home / ".claude/projects/F--work-api" / (sid + ".jsonl"), 36,
               {"type": "user", "message": {"content": "本地请求返回 401，日志中令牌为 [REDACTED]。"}},
               {"type": "assistant", "message": {"content": [{"type": "text", "text": "已核对模拟服务，测试通过。"}]}})
    f(home / ".claude/file-history" / sid / "request.bak", 2 * MB, 36)
    sid = "019cb702-7e78-77ce-8807-12d09fafb53b"
    transcript(home / ".codex/sessions/2026/10/09" / f"rollout-2026-10-09T14-30-00-{sid}.jsonl", 8,
               {"type": "event_msg", "payload": {"type": "user_message", "message": "请核对分页导出的总行数。"}},
               {"type": "event_msg", "payload": {"type": "agent_message", "message": "已按主键去重，首尾页与源表一致。"}})
    f(home / ".codex/turn-diff-snapshots" / (sid + ".diff"), MB, 8)


@contextmanager
def preview_home():
    with TemporaryDirectory(prefix="prune-") as root:
        home = Path(root) / "home"
        session_examples(home)
        for path, mb in (
            (".claude/cache/registry", 24), (".claude/downloads/example.zip", 12),
            (".codex/log/export.log", 16), (".codex/generated_images/cover.png", 9),
            (".gemini/antigravity/brain/demo-session/browser_evidence/run.png", 6),
            (".cache/huggingface/hub/demo/model.bin", 32), (".npm/_npx/demo/package", 18),
            ("ai-outputs/chart.csv.bak", 2), ("ai-outputs/render.log", 1),
        ):
            f(home / path, mb * MB, age=21)
        outputs = home / "ai-outputs"
        for version, days, note in [(1, 21, "待复测"), (2, 2, "240 张图片均通过尺寸校验")]:
            report = outputs / f"report_v{version}.md"
            report.write_text(f"# 导出复核 · 示例 v{version}\n\n{note}。\n", encoding="utf-8")
            stamp = time.time() - days * 86400
            os.utime(report, (stamp, stamp))
        print("Prune · 目录审计示例：", outputs, flush=True)
        print("按 Ctrl+C 退出并移除临时演示目录。", flush=True)
        previous = os.environ.get("AICLEAN_FAKE_ROOT")
        os.environ["AICLEAN_FAKE_ROOT"] = root
        try:
            yield
        finally:
            if previous is None:
                del os.environ["AICLEAN_FAKE_ROOT"]
            else:
                os.environ["AICLEAN_FAKE_ROOT"] = previous
