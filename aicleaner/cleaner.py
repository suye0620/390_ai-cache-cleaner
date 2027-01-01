"""执行清理。只接受规则 id，具体路径一律由服务端按规则重新计算。"""
import threading
import time

from . import engine, fsutil
from .rules import RULE_MAP


def plan_policy(priorities=(), scope=None, kind="cache", mode=None, *, high_risk=False):
    """按整个选择中最高风险定级。只有明确的纯 P1 缓存范围可默认永久删除。"""
    if mode not in (None, "recycle", "delete"):
        raise ValueError("清理模式只能是 recycle 或 delete")
    levels = tuple(priorities)
    if (high_risk or scope == "all" or kind in ("data", "transcript", "transcripts")
            or any(type(p) is not int or p not in (1, 2, 3) for p in levels)):
        tier = "high"
    elif kind == "cache" and scope is None and levels and all(p == 1 for p in levels):
        tier = "low"
    else:
        tier = "medium"
    default = "delete" if tier == "low" else "recycle"
    effective = default if mode is None else mode
    return dict(risk_tier=tier, default_mode=default, mode=effective,
                requires_confirmation=True, reversible=effective == "recycle")


def default_mode_for_plan(priorities=(), scope=None, kind="cache"):
    return plan_policy(priorities, scope, kind)["default_mode"]


def rule_policy(rules, mode=None):
    """内置规则中的聊天记录和用户数据优先于数字级别（包括 P2 归档会话）。"""
    rules = tuple(rules)
    return plan_policy((r.priority for r in rules), mode=mode,
                       high_risk=any(r.high_risk or r.category in ("session", "data") for r in rules))


class Cleaner:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"phase": "idle", "done": 0, "total": 0, "current": "", "report": None}

    def status(self):
        with self.lock:
            return dict(self.state)

    def _set(self, **kw):
        with self.lock:
            self.state.update(kw)

    def run(self, requests, mode=None):
        """requests: [{"id": 规则id, "age": 天数}]；mode: recycle 回收站 / delete 永久删除。"""
        rules = [(RULE_MAP[r["id"]], int(r.get("age") or 0)) for r in requests if r.get("id") in RULE_MAP]
        policy = rule_policy((rule for rule, _ in rules), mode)
        mode = policy["mode"]
        rules = [(rule, age) for rule, age in rules if rule.priority <= 3]
        self._set(phase="cleaning", done=0, total=len(rules), current="", report=None)
        report, started = [], time.time()
        for rule, age in rules:
            self._set(current=rule.name)
            res = fsutil.Result()
            blocked = 0
            try:
                trees, files, prune, blocked = engine.safe_plan(rule, max(age, 0))
                if mode == "delete":
                    for p, _ in trees:
                        fsutil.delete_tree(p, res)
                    for p, size in files:
                        fsutil.delete_file(p, size, res)
                else:
                    fsutil.recycle(trees + files, res)
                for root in prune:
                    if engine.is_safe_target(root):
                        fsutil.prune_empty_dirs(root, preserve=lambda p: engine.is_protected(rule, p))
            except Exception as exc:  # 单项失败不影响其他项
                res.error(rule.name, exc)
            report.append({"id": rule.id, "name": rule.name, "freed": res.freed, "removed": res.removed,
                           "failed": res.failed, "blocked": blocked, "errors": res.errors})
            with self.lock:
                self.state["done"] += 1
        self._set(phase="done", current="", report={
            "items": report, **policy, "elapsed": round(time.time() - started, 1),
            "freed": sum(r["freed"] for r in report), "failed": sum(r["failed"] for r in report),
        })
        return report
