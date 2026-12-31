"""扫描、清理和本地 API 测试共用的隔离用户目录。"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

# 直接运行 tests/test_*.py 时，Python 只把 tests/ 放到模块搜索路径的开头。
PROJECT = Path(__file__).resolve().parents[1]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

DAY = 86400


def write(path, size=1000, age_days=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * size)
    t = time.time() - age_days * DAY
    os.utime(path, (t, t))


class FakeHome(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aiclean-test-")
        self.addCleanup(tmp.cleanup)
        self.root = str(Path(tmp.name).resolve())
        env = patch.dict(os.environ, AICLEAN_FAKE_ROOT=self.root, AICLEAN_FAKE_PLATFORM="windows")
        env.start()
        self.addCleanup(env.stop)
        processes = patch("aicleaner.scanner.running_processes", return_value=set())
        self.processes = processes.start()
        self.addCleanup(processes.stop)
        self.home = os.path.join(self.root, "home")
        self.local = self.h("AppData", "Local")
        self.roaming = self.h("AppData", "Roaming")
        os.makedirs(self.local)
        os.makedirs(self.roaming)

    def h(self, *parts):
        return os.path.normpath(os.path.join(self.home, *parts))

    def snapshot(self):
        """同时比较小型夹具的路径、时间和内容，包含 home 以外的模拟回收站。"""
        return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in Path(self.root).rglob("*")}

    def clean(self, rule_id, age=None, mode="delete"):
        from aicleaner.cleaner import Cleaner
        from aicleaner.rules import RULE_MAP
        age = RULE_MAP[rule_id].age if age is None else age
        return Cleaner().run([{"id": rule_id, "age": age}], mode)[0]
