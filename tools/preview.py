"""在一次性临时目录中体验 Prune，不读写项目的 demo_home。"""
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from make_demo import MB, PROJECT, f, session_examples


def main():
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
        try:
            return subprocess.call([sys.executable, str(Path(PROJECT) / "app.py"),
                                    "--browser", "--fake-root", root])
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    sys.exit(main())
