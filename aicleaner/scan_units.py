"""One read-only tool per progress step. Both UIs use the normal scanner boundaries."""
from .catalog import TOOL_MAP

_EN = {"claude_desktop": "Claude Desktop", "chatgpt": "ChatGPT Desktop",
       "doubao_work": "Doubao Work", "other_ai": "Other AI tools", "model_hub": "Model cache",
       "dev_cache": "MCP / dependencies", "system": "Crash dumps", "unknown": "Unclassified"}
GRANT_HINT = "请在系统隐私或文件夹权限设置中核实该工具目录的读取权限，再重试。"


def plan(tools=None, fast=False):
    return [dict(id=key, name=tool.name, name_en=_EN.get(key, tool.name))
            for key, tool in TOOL_MAP.items()
            if (tools is None or key in tools) and not (fast and key == "unknown")]


def scan_unit(unit, fast=False, *, tool_status=None, cancelled=None):
    import time
    from threading import Event

    from . import paths
    from .scanner import Scanner

    if unit not in TOOL_MAP:
        raise ValueError("未知扫描单元")
    denied = Event()
    deadline = time.monotonic() + 45

    def observe(error=None):
        if cancelled and cancelled():
            raise InterruptedError("扫描已停止")
        if error is not None:
            denied.set()
        # Cooperative time limit on large trees, below the iframe RPC deadline.
        if time.monotonic() > deadline:
            raise RuntimeError("扫描单元超时")

    token = paths.scan_observer.set(observe)
    try:
        result = Scanner().scan(tools=[unit], include_unknown=not fast, tool_status=tool_status)
    finally:
        paths.scan_observer.reset(token)
    observe()
    if denied.is_set():
        result.update(permission_required=True, grant_hint=GRANT_HINT)
    return result
