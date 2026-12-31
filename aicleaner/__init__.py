"""Prune · AI 空间修剪：识别本地缓存、日志、会话与模型，按优先级给出清理建议。"""

__version__ = "2.1.0"
APP_NAME = "Prune"
APP_TITLE = f"{APP_NAME} — AI 空间修剪"
REPORT_TITLE = f"{APP_NAME} · AI 空间扫描报告"


def format_size(n):
    """Shared by the prompt and filesystem UI without loading OS trash libraries."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
