"""可选系统托盘、终端监视器和可复制的外部状态栏配置。"""
import json
import os
import shlex
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import paths

OPEN, REFRESH, QUIT = "打开 Prune 可视化界面", "立即刷新统计", "退出"


def _waybar(command):
    return {"custom/prune": {
        "exec": f"{command} --statusline --status-format json", "return-type": "json",
        "interval": 120, "on-click": f"{command} --open-ui", "escape": True,
    }}


def snippets():
    """只生成配置文本，不修改用户的登录脚本或桌面设置。"""
    mini = "prune --statusline --status-format mini --no-wait"
    return {
        "swiftbar": 'prune --write-swiftbar "$HOME/SwiftBar/prune.2m.sh"',
        "waybar": json.dumps(_waybar("prune")),
        "tmux": f"set -ag status-right ' #({mini})'",
        "starship": f'[custom.prune]\ncommand = "{mini}"\nwhen = true',
        # Use a long-lived producer. Neither shell launches Python on every prompt.
        "zsh": (f"exec {{prune_fd}}< <({mini} --watch </dev/null); "
                "function _prune_line { if IFS= read -ru $1 RPROMPT; then zle reset-prompt; "
                "else zle -F $1; exec {prune_fd}<&-; fi }; zle -F $prune_fd _prune_line"),
        "powershell": (f"$global:pruneJob = Start-Job {{ {mini} --watch }}; "
                       "function prompt { $next = Receive-Job $global:pruneJob | Select-Object -Last 1; "
                       'if ($next) { $global:pruneText = $next }; "$global:pruneText $PWD> " }'),
    }


def setup_guide():
    cfg = snippets()
    return f"""未找到可用的系统托盘组件，可选以下接入方式：
macOS SwiftBar / xbar（插件目录设为 ~/SwiftBar）：{cfg['swiftbar']}
Windows 托盘：python -m pip install pystray pillow && prune --tray
Linux Waybar（合并到配置，modules-right 加 custom/prune）：{cfg['waybar']}
tmux.conf：{cfg['tmux']}
zsh：{cfg['zsh']}
PowerShell：{cfg['powershell']}
终端实时监视：prune --statusline --watch
Starship（starship.toml）：
{cfg['starship']}"""


def _write_helper(path, filename, content, mode):
    dest = Path(paths.expand_one(os.fspath(path)))
    fake = os.environ.get("AICLEAN_FAKE_ROOT")
    if fake is not None and (not fake or not paths.is_within(dest, fake)
                             or not paths.is_within(dest.resolve(), Path(fake).resolve())):
        raise ValueError("插件路径越出模拟根目录")
    if dest.is_dir():
        dest /= filename
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as plugin:
        plugin.write(content)
    return dest


def write_swiftbar(path):
    """写出独立可执行插件，保留已有文件。菜单栏进程不必继承终端 PATH。"""
    from .runtime_cache import cli_command

    command = shlex.join([*cli_command(), "--statusline", "--status-format", "xbar"])
    return _write_helper(path, "prune.2m.sh", f"#!/bin/sh\nexec {command}\n", 0o700)


def write_waybar(path):
    """生成独立片段，不编辑正在使用的 Waybar 配置。"""
    from .runtime_cache import cli_command

    config = _waybar(shlex.join(cli_command()))
    return _write_helper(path, "prune.json", json.dumps(config, indent=2) + "\n", 0o600)


def watch(harness=None, interval=180, *, fmt="compact", lang="zh", link=False, **kwargs):
    """仅在交互终端重绘单行；管道中的 JSON 等输出保持原始格式。"""
    from .statusline import collect_status, format_status

    if interval <= 0:
        raise ValueError("刷新间隔必须大于 0")
    inline = sys.stdout.isatty() and fmt in ("compact", "mini")
    try:
        while True:
            data = collect_status(harness=harness, lang=lang, **kwargs)
            text = format_status(data, fmt=fmt, lang=lang, link=link)
            if inline:
                print("\r\033[K" + text, end="", flush=True)
            else:
                print(text, flush=True)
            # A stale return queued a background update. Pick it up promptly
            # instead of always displaying the previous 3-minute sample.
            time.sleep(min(2, interval) if data.get("stale") else interval)
    except KeyboardInterrupt:
        if inline:
            print()
    return 0


def _open_ui(sender, item=None):
    from .server import open_ui

    threading.Thread(target=open_ui, daemon=True).start()


@contextmanager
def _monitor(harness, interval, publish):
    """在同一个后台线程串行扫描，连续的手动刷新合并为一次。"""
    from .statusline import collect_status

    wake, stop = threading.Event(), threading.Event()

    def refresh(sender, item=None):
        wake.set()

    def worker():
        while not stop.is_set():
            wake.clear()
            try:
                title = collect_status(harness=harness, refresh=True)["mini"]
            except (OSError, ValueError):
                title = "Prune · 读取失败"
            if not stop.is_set():
                publish(title)
                wake.wait(interval)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    try:
        yield refresh
    finally:
        stop.set()
        wake.set()


def _mac_tray(rumps, harness, interval):
    app = rumps.App("Prune", title="Prune", quit_button=QUIT)
    title = "Prune"

    def publish(value):
        nonlocal title
        title = value

    def tick(timer):
        # AppKit 的界面只能在主线程更新。
        if app.title != title:
            app.title = title

    with _monitor(harness, interval, publish) as refresh:
        app.menu = [rumps.MenuItem(OPEN, callback=_open_ui),
                    rumps.MenuItem(REFRESH, callback=refresh)]
        timer = rumps.Timer(tick, 1)
        timer.start()
        try:
            app.run()
        finally:
            timer.stop()


def run_tray(harness=None, interval=180):
    """按需加载系统托盘后端；标准库环境可直接使用配置提示。"""
    if interval <= 0:
        raise ValueError("刷新间隔必须大于 0")
    if paths.platform_name() == "macos":
        try:
            import rumps
        except ImportError:
            pass
        else:
            _mac_tray(rumps, harness, interval)
            return 0

    try:
        import pystray
        from PIL import Image, ImageDraw
    except Exception:  # pystray 在无图形会话时可能在导入阶段抛出平台异常。
        print(setup_guide())
        return 0

    image = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(image)
    for y in (10, 28, 46):
        draw.rounded_rectangle((7, y, 57, y + 10), radius=5, fill="#36b88b")
    icon = pystray.Icon("Prune", image, "Prune")
    with _monitor(harness, interval, lambda title: setattr(icon, "title", title)) as refresh:
        icon.menu = pystray.Menu(
            pystray.MenuItem(OPEN, _open_ui, default=True),
            pystray.MenuItem(REFRESH, refresh),
            pystray.MenuItem(QUIT, lambda icon, item: icon.stop()),
        )
        icon.run()
    return 0
