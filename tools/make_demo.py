"""生成一个演示用的假用户目录（demo_home），用来安全地试用清理功能。

    python tools/make_demo.py
    python app.py --fake-root demo_home --browser

    python3 tools/make_demo.py --platform macos
    AICLEAN_FAKE_PLATFORM=macos python3 app.py --fake-root demo_home --browser
"""
import argparse
import json
import os
import random
import shutil
import sys
import time
from pathlib import Path

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT)
from aicleaner import paths

ROOT = os.path.join(PROJECT, "demo_home")
MB = 1024 * 1024


def f(path, size, age=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fp:
        fp.truncate(int(size))
    t = time.time() - age * 86400
    os.utime(path, (t, t))


def many(base, n, size, max_age, ext=".jsonl", sub=None):
    for i in range(n):
        age = random.uniform(0, max_age)
        name = f"{i:04x}{random.randint(0, 1 << 30):08x}{ext}"
        f(os.path.join(base, sub(i) if sub else "", name), size * random.uniform(0.3, 1.7), age)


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


def main():
    parser = argparse.ArgumentParser(description="在项目目录下重新生成 demo_home 演示数据")
    parser.add_argument("--platform", choices=("windows", "macos", "linux"), default="windows",
                        help="模拟目录布局（默认 windows）")
    platform = parser.parse_args().platform
    windows = platform == "windows"
    # 只在本脚本进程中使用项目内的演示目录，不沿用调用者的用户目录或 XDG 配置。
    os.environ.update(AICLEAN_FAKE_ROOT=ROOT, AICLEAN_FAKE_PLATFORM=platform)
    bases = paths.bases()
    H, A, cache = bases["~"], bases["%APP_SUPPORT%"], bases["%APP_CACHE%"]
    random.seed(7)
    if os.path.exists(ROOT):
        shutil.rmtree(ROOT)
    # Claude Code
    for p in ("F--work-web", "F--work-api", "C--Users-demo"):
        many(os.path.join(H, ".claude", "projects", p), 30, 0.4 * MB, 120)
        f(os.path.join(H, ".claude", "projects", p, "memory", "MEMORY.md"), 2000, 200)
    many(os.path.join(H, ".claude", "file-history"), 20, 0.3 * MB, 60, ".bak", sub=lambda i: f"s{i % 6}")
    many(os.path.join(H, ".claude", "shell-snapshots"), 15, 0.02 * MB, 10, ".sh")
    f(os.path.join(H, ".claude", "settings.json"), 900)
    f(os.path.join(H, ".claude", ".credentials.json"), 400)
    many(os.path.join(H, ".claude", "plugins"), 8, 1 * MB, 30, ".js")
    for v in ("2.1.226", "2.1.258", "2.1.310"):
        f(os.path.join(H, ".local", "share", "claude", "versions", v), 12 * MB, 30)
    many(os.path.join(bases["%TMP%"], "claude"), 12, 1.5 * MB, 20, ".txt", sub=lambda i: f"proj{i % 4}")
    # Claude 桌面版
    cd = os.path.join(cache, "Claude-Data", "claude_demo") if windows else os.path.join(A, "Claude")
    many(os.path.join(cd, "Cache", "Cache_Data"), 30, 0.5 * MB, 5, "")
    many(os.path.join(cd, "Code Cache", "js"), 20, 0.3 * MB, 5, "")
    many(os.path.join(cd, "logs"), 10, 0.4 * MB, 30, ".log")
    if windows:
        f(os.path.join(cd, "vm_bundles", "claudevm.bundle", "rootfs.vhdx"), 60 * MB, 10)
        for v in ("2.1.304", "2.1.308"):
            f(os.path.join(cd, "claude-code", v, "claude.exe"), 9 * MB, 20)
    many(os.path.join(cd, "local-agent-mode-sessions"), 6, 2 * MB, 30, ".json")
    # Codex
    many(os.path.join(H, ".codex", "sessions"), 60, 0.35 * MB, 200, ".jsonl.zst",
         sub=lambda i: os.path.join("2026", f"{i % 10 + 1:02d}", f"{i % 27 + 1:02d}"))
    many(os.path.join(H, ".codex", "log"), 6, 0.3 * MB, 40, ".log")
    many(os.path.join(H, ".codex", "generated_images"), 10, 0.8 * MB, 90, ".png")
    f(os.path.join(H, ".codex", "thread_history_1.sqlite"), 18 * MB)
    f(os.path.join(H, ".codex", "auth.json"), 300)
    for d in ("codex-primary-runtime", "codex-primary-runtime.previous-1a2b"):
        f(os.path.join(H, ".cache", "codex-runtimes", d, "node.exe" if windows else "node"), 8 * MB, 40)
    # Cursor
    many(os.path.join(A, "Cursor", "Cache", "Cache_Data"), 20, 0.5 * MB, 3, "")
    many(os.path.join(A, "Cursor", "CachedData"), 10, 0.6 * MB, 20, ".bin", sub=lambda i: f"c{i % 3}")
    many(os.path.join(A, "Cursor", "User", "workspaceStorage"), 24, 0.6 * MB, 150, ".vscdb", sub=lambda i: f"ws{i % 8}")
    for v in ("anysphere.cursorpyright-1.0.2", "anysphere.cursorpyright-1.0.5", "github.copilot-1.300.0"):
        f(os.path.join(H, ".cursor", "extensions", v, "dist.js"), 4 * MB, 30)
    many(os.path.join(A, "Cursor", "User", "globalStorage", "saoudrizwan.claude-dev", "checkpoints"),
         10, 1.2 * MB, 60, ".pack", sub=lambda i: f"t{i % 5}")
    # 模型与依赖
    f(os.path.join(H, ".ollama", "models", "blobs", "sha256-qwen"), 70 * MB, 90)
    f(os.path.join(H, ".ollama", "models", "blobs", "sha256-llama"), 45 * MB, 200)
    f(os.path.join(H, ".cache", "huggingface", "hub", "models--bert", "model.safetensors"), 25 * MB, 120)
    npm = os.path.join(cache, "npm-cache") if windows else os.path.join(H, ".npm")
    uv = os.path.join(cache, "uv", "cache") if windows else os.path.join(cache, "uv")
    many(os.path.join(npm, "_npx"), 12, 1 * MB, 40, ".js", sub=lambda i: f"npx{i % 5}")
    many(os.path.join(uv, "archive-v0"), 20, 1.2 * MB, 30, ".whl")
    for v in ("chromium-1140", "chromium-1155", "ffmpeg-1010"):
        f(os.path.join(cache, "ms-playwright", v, "chrome.exe" if windows else "chrome"), 14 * MB, 60)
    # 未识别
    f(os.path.join(A, "SuperAgent Studio", "data.bin"), 30 * MB, 10)

    # 新样例放在最后，保留原演示文件的随机序列。八个缓存位置可试用详情页的展开/收起。
    many(os.path.join(H, ".codex", "shell_snapshots"), 12, 0.1 * MB, 14, ".sh")
    many(os.path.join(H, ".codex", "turn-diff-snapshots"), 16, 0.5 * MB, 60, ".diff")
    for sub in ("Cache", "Code Cache", "GPUCache", "GrShaderCache", "ShaderCache",
                "DawnGraphiteCache", "DawnWebGPUCache", "GraphiteDawnCache"):
        many(os.path.join(A, "Cherry Studio", sub), 3, 0.5 * MB, 7, ".bin")
    f(os.path.join(H, ".triton", "cache", "kernel.cubin"), 8 * MB, 12)
    f(os.path.join(H, ".cache", "vllm", "graph.bin"), 16 * MB, 30)
    if platform == "macos":
        f(os.path.join(H, ".cache", "mlx", "kernel.metallib"), 6 * MB, 10)
    # 会话中间产物：同一文档的旧修订、近期修订与主文档可对照预览。
    brain = os.path.join(H, ".gemini", "antigravity", "brain", "demo-session")
    f(os.path.join(brain, ".system_generated", "execution.log"), 3 * MB, 15)
    f(os.path.join(brain, "scratch", "draft.csv"), 2 * MB, 30)
    f(os.path.join(brain, "browser_evidence", "step.png"), 4 * MB, 21)
    f(os.path.join(brain, "plan.md.resolved.0"), 512 * 1024, 20)
    f(os.path.join(brain, "plan.md.resolved.1"), 512 * 1024, 2)
    f(os.path.join(brain, "plan.md"), 512 * 1024)
    f(os.path.join(H, ".codex", "rollout-migrations", "batch.jsonl"), 5 * MB, 28)
    f(os.path.join(H, ".codex", "visualizations", "chart.html"), 2 * MB, 45)
    f(os.path.join(H, ".codex", "plans", "review.md"), 64 * 1024, 45)
    f(os.path.join(H, ".claude", "downloads", "sample.zip"), 3 * MB, 21)
    f(os.path.join(H, ".claude", "plans", "analysis.md"), 64 * 1024, 45)
    session_examples(H)
    print("演示目录已生成：", ROOT)
    if not windows:
        print(f"启动前请设置环境变量 AICLEAN_FAKE_PLATFORM={platform}，并指定 --fake-root demo_home。")


if __name__ == "__main__":
    sys.exit(main())
