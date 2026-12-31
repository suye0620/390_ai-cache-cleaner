"""在一次性临时目录中体验 Prune，不读写项目的 demo_home。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aicleaner.cli import main_demo


if __name__ == "__main__":
    sys.exit(main_demo())
