"""Preview, register or remove Prune without starting a harness during discovery."""
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import __version__, paths
from .catalog import HARNESSES, TRAE_APPS
from .runtime_cache import cli_command

EDITORS = {"vscode": "code", "cursor": "cursor", "windsurf": "windsurf",
           "trae": "trae", "antigravity": "antigravity"}


def _resources():
    return Path(paths._resource_root())


def _mcp_command():
    if getattr(sys, "frozen", False):
        return [sys.executable, "--mcp"]
    if not os.getenv("AICLEAN_FAKE_ROOT") and shutil.which("prune-mcp"):
        return ["prune-mcp"]
    return [sys.executable, "-B", str(_resources() / "app.py"), "--mcp"]


def _destinations(name):
    """Return (file or plugin directory, indicators). Never inspect Gemini settings."""
    bases = paths.bases()
    home, support = Path(bases["~"]), Path(bases["%APP_SUPPORT%"])
    codex = home / ".codex"
    if not os.getenv("AICLEAN_FAKE_ROOT") and os.getenv("CODEX_HOME"):
        codex = Path(os.environ["CODEX_HOME"]).expanduser().absolute()
    if name == "trae":
        # Do not silently pick the first edition if several are installed.
        users = [support / app / "User" for app in TRAE_APPS]
        return [(user / "mcp.json", [user]) for user in users if user.is_dir()] or [
            (users[0] / "mcp.json", [users[0]])]
    path, *indicators = {
        "antigravity": (home / ".gemini/config/plugins/prune", home / ".gemini"),
        "claude_code": (home / ".claude.json", home / ".claude"),
        "claude_desktop": (support / "Claude/claude_desktop_config.json",),
        "codex": (codex / "config.toml",),
        "cursor": (home / ".cursor/mcp.json", support / "Cursor"),
        "windsurf": (home / ".codeium/windsurf/mcp_config.json", support / "Windsurf", home / ".windsurf"),
        "vscode": (support / "Code/User/mcp.json", support / "Code"),
        "opencode": (home / ".config/opencode/opencode.json", home / ".opencode"),
    }[name]
    if name != "claude_code":
        indicators.append(path.parent)
    return [(path, indicators)]


def _check(path, directory=False):
    """Check all ancestors before reading or creating anything, including junctions."""
    for part in (*reversed(path.parents), path):
        try:
            st = part.lstat()
        except FileNotFoundError:
            return False
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"拒绝链接：{part}")
        if part != path or directory:
            if not stat.S_ISDIR(st.st_mode):
                raise ValueError(f"需要目录：{part}")
        elif not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError(f"拒绝硬链接或非普通文件：{part}")
    return True


def _read(path):
    return path.read_bytes() if _check(path) else None


def _backup_prefix(path):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{path.name}.{stamp}."


def _save_backup(path, before):
    # mkstemp uses exclusive creation with retries even on a coarse Windows clock.
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=_backup_prefix(path), suffix=".prune.bak")
    with os.fdopen(fd, "wb") as saved:
        saved.write(before)
    return Path(name)


def _write(path, before, body):
    if _read(path) != before:
        raise ValueError("配置已变化，请重新预览")
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(body)
        if before is not None:
            backup = _save_backup(path, before)
        for attempt in range(5):
            if _read(path) != before:
                raise ValueError("配置已变化，请重新预览")
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if sys.platform != "win32" or attempt == 4:
                    raise
                time.sleep(0.05)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return backup


def _object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("JSON 包含重复键，保留原文件")
    return data


def _json_config(text, name, command, row):
    data = json.loads(text, object_pairs_hook=_object)
    if not isinstance(data, dict):
        raise ValueError("配置必须是 JSON 对象")
    if name == "statusLine":
        join = subprocess.list2cmdline if os.name == "nt" else shlex.join
        args = ["--statusline", "--harness", "claude_code"]
        value = {"type": "command", "command": join([*cli_command(), *args])}
        previous = data.get(name)
        if command:
            row["command"] = value["command"]
            if isinstance(previous, dict):
                value = {**previous, **value}
            if previous == value:
                return text
            if previous is not None:
                row["notice"] = "将备份配置并替换已有 statusLine 命令"
            data[name] = value
        elif (isinstance(previous, dict) and previous.get("type") == "command"
              and previous.get("command") in (value["command"], join(["prune", *args]),
                                              join([*cli_command(legacy=True), *args]))):
            del data[name]
        else:
            return text
    else:
        key = {"vscode": "servers", "opencode": "mcp"}.get(name, "mcpServers")
        servers = data.get(key, {})
        if not isinstance(servers, dict):
            raise ValueError(f"{key} 必须是 JSON 对象")
        if not command:
            if "prune" not in servers:
                return text
            del servers["prune"]
        else:
            if name == "opencode":
                value = {"type": "local", "command": command}
            else:
                value = {"command": command[0], "args": command[1:]}
                if name == "vscode":
                    value["type"] = "stdio"
            if servers.get("prune") == value:
                return text
            servers["prune"] = value
            data[key] = servers
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _config(path, name, command, row, migrating=False):
    before = _read(path)
    if before is None and not command:
        return None
    text = before.decode("utf-8-sig") if before else ""
    if name == "codex":
        from ._harness_toml import installer_entry, merge
        updated = merge(text, command)
        if not command and updated != text:
            # PATH may now resolve prune-mcp; recognize both script forms as well.
            script = [str(_resources() / "app.py"), "--mcp"]
            known = [_mcp_command(), ["prune-mcp"], [sys.executable, "-B", *script],
                     [sys.executable, *script]]
            if not installer_entry(text, known, strict=migrating):
                row["notice"] = "保留用户自定义的 [mcp_servers.prune]，请手动检查是否重复"
                return None
    else:
        updated = _json_config(text or "{}", name, command, row)
    if updated == text or (not text and not command):
        return None
    codec = "utf-8-sig" if before and before.startswith(b"\xef\xbb\xbf") else "utf-8"
    body = updated.encode(codec)
    return lambda: _write(path, before, body)


def _plugin_files(codex=False):
    root = _resources()
    files = {name: root / name for name in (
        "plugin.json", "mcp_config.json", "app.py", "assets/logo.svg", "assets/mark.svg",
        "rules/AGENTS.md", "skills/ai-cache-cleaner/SKILL.md",
        "web/index.html", "web/app.js", "web/app.css", "web/tokens.css")}
    files.update({"aicleaner/" + p.name: p for p in Path(__file__).parent.glob("*.py")})
    if codex:
        for name in (".agents/plugins/marketplace.json", ".codex-plugin/plugin.json",
                     ".codex-plugin/mcp.json", "assets/icon.png"):
            files[name] = root / name
    if "aicleaner/cli.py" not in files:
        raise ValueError("安装包缺少独立运行所需的 Python 源文件")
    return {name: source.read_bytes() for name, source in files.items()}


def _plugin_identity(path):
    if not _check(path, directory=True):
        return None
    meta = json.loads(_read(path / "plugin.json") or b"{}", object_pairs_hook=_object)
    if (not isinstance(meta, dict) or meta.get("name") != "prune"
            or meta.get("repository") != "https://github.com/yoyo-wu98/390_ai-cache-cleaner"):
        raise ValueError("目标目录不是 Prune 插件，保留原目录")
    for parent, dirs, names in os.walk(path):
        for entry in dirs + names:
            _check(Path(parent, entry), directory=entry in dirs)
    st = path.lstat()
    return st.st_dev, st.st_ino, st.st_mtime_ns


def _plugin(path, install, codex=False):
    original = _plugin_identity(path)

    def check_current():
        if _plugin_identity(path) != original:
            raise ValueError("插件目录已变化，请重新预览")

    def remove():
        check_current()
        shutil.rmtree(path)

    if not install:
        return remove if original else None

    files = _plugin_files(codex)
    if original and all(_read(path / name) == body for name, body in files.items()):
        return None

    def publish():
        check_current()
        path.parent.mkdir(parents=True, exist_ok=True)
        backup = None
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            stage = Path(tmp) / "prune"
            for name, body in files.items():
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
            if original:
                # Keep the old copy outside the directory scanned for plugins.
                backup = path.parent.parent / (_backup_prefix(path) + uuid4().hex + ".prune.bak")
                path.rename(backup)
            try:
                stage.rename(path)
            except OSError:
                if backup:
                    backup.rename(path)
                raise
        return backup

    return publish


def _codex_cli(home):
    """No child process in ordinary FakeHome tests, even on a developer Mac."""
    if os.getenv("AICLEAN_FAKE_ROOT") and (
            os.getenv("CODEX_HOME") != str(home) or os.getenv("HOME") != str(home.parent)):
        return None
    bundle = Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli")
    for candidate in (bundle / "CodexCLI.app/Contents/MacOS/codex", bundle / "bin/codex"):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    candidate = shutil.which("codex")
    if candidate and sys.platform == "darwin":
        blocked = Path("/usr/local/bin/codex")
        if Path(candidate).resolve() == blocked.resolve():
            return None
    return candidate


def _marketplace_source(home, staged):
    root = _resources()
    # Codex copies the entire tree, even .git and ignored files. Use the clean
    # release root directly, but stage an allowlist for checkouts and bundles.
    omit = (".git", ".codex-home", ".env", ".venv", "build", "dist", "demo_home")
    if (getattr(sys, "frozen", False) or not (root / "aicleaner/cli.py").is_file()
            or home.is_relative_to(root) or any((root / p).exists() for p in omit)):
        return staged
    return root


def _codex_plugin(path, cli, install, row):
    """Preview CLI operations first. Never remove the old MCP before a successful install."""
    from ._harness_toml import plugin_state

    before = _read(path)
    text = before.decode("utf-8-sig") if before else ""
    market, plugin = plugin_state(text)
    home = path.parent
    staged = home / "prune" / "marketplace"
    root = _marketplace_source(home, staged)
    if market is not None:
        if (not isinstance(market, dict) or market.get("source_type") != "local"
                or market.get("source") not in (str(root), str(staged))):
            raise ValueError("已存在其他来源的 prune-marketplace，保留原配置")
        root = Path(market["source"])
    prepare = _plugin(staged, install, codex=True) if root == staged else None
    if prepare:
        row["marketplace_root"] = str(staged)
    raw = _config(path, "codex", None, row, migrating=True)
    commands = row["commands"] = []
    if install:
        commands.append([cli, "plugin", "marketplace", "add", str(root)])
        commands.append([cli, "plugin", "add", "prune@prune-marketplace"])
    else:
        if plugin:
            commands.append([cli, "plugin", "remove", "prune@prune-marketplace"])
        if market is not None:
            commands.append([cli, "plugin", "marketplace", "remove", "prune-marketplace"])
    if raw:
        row["notice"] = "移除安装器创建的 [mcp_servers.prune]"
    if not commands and not prepare:
        return raw

    def run():
        if _read(path) != before:
            raise ValueError("配置已变化，请重新预览")
        if before is not None:
            row["backup"] = str(_save_backup(path, before))
        if prepare and install:
            prepare()
        home.mkdir(parents=True, exist_ok=True)
        for args in commands:
            result = subprocess.run(args, env=dict(os.environ, CODEX_HOME=str(home)),
                                    stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            if result.returncode:
                reason = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
                raise RuntimeError(f"codex plugin ({result.returncode}): {reason}")
        if raw:
            # The CLI rewrites config.toml. Re-read and recheck ownership against its latest bytes.
            remove = _config(path, "codex", None, row, migrating=True)
            if remove:
                remove()
        if prepare and not install:
            prepare()

    return run


def _vsix(path, editor, row):
    """Check the local package. Never start an editor during preview or in FakeHome."""
    if path.suffix.lower() != ".vsix" or not _check(path):
        raise ValueError("请指定本地 Prune .vsix 文件")
    with zipfile.ZipFile(path) as archive:
        try:
            manifest = archive.getinfo("extension/package.json")
        except KeyError:
            raise ValueError("缺少 VSIX 清单") from None
        if manifest.file_size > 1024 * 1024:
            raise ValueError("VSIX 清单过大")
        data = json.loads(archive.read(manifest))
    if not isinstance(data, dict) or (data.get("publisher"), data.get("name"), data.get("version")) != (
            "yoyo-wu98", "prune-statusbar", __version__):
        raise ValueError("请使用当前版本的 Prune 状态栏扩展")
    row["command"] = [editor, "--install-extension", str(path)]

    def run():
        if os.getenv("AICLEAN_FAKE_ROOT"):
            row["action"] = "skipped"
            return
        exe = shutil.which(editor)
        if not exe:
            raise ValueError(f"未找到 {editor} 命令，请在编辑器中从 VSIX 安装")
        listing = subprocess.run([exe, "--list-extensions", "--show-versions"], capture_output=True,
                                 timeout=30, check=True)
        if f"yoyo-wu98.prune-statusbar@{__version__}".encode() in listing.stdout.splitlines():
            row["action"] = "already_configured"
            return
        subprocess.run([exe, *row["command"][1:]], capture_output=True, timeout=120, check=True)

    return run


def _configure(targets, apply, install, with_statusline=False, with_vsix=None):
    if os.getenv("AICLEAN_FAKE_ROOT") == "":
        raise ValueError("模拟根目录不能为空")
    if isinstance(targets, str):
        targets = [targets]
    names = list(dict.fromkeys(["all"] if targets is None else targets))
    if not names or set(names) - {"all", *HARNESSES}:
        raise ValueError("请指定有效的接入工具")
    auto = "all" in names
    if auto:
        names = HARNESSES
    if with_statusline and "claude_code" not in names:
        raise ValueError("--with-statusline 仅用于 claude_code 或 all")
    if with_vsix is not None and not EDITORS.keys() & set(names):
        raise ValueError("--with-vsix 仅用于支持 VSIX 的编辑器或 all")

    command = _mcp_command() if install else None
    verb = "install" if install else "uninstall"
    results = []
    for name in names:
        for index, (path, indicators) in enumerate(_destinations(name)):
            codex = _codex_cli(path.parent) if name == "codex" else None
            detected = bool(codex) or os.path.lexists(path) or any(p.is_dir() for p in indicators)
            status = "detected" if detected else "not_installed"
            parts = [("plugin" if name == "antigravity" or codex else "mcp", path)]
            if name == "claude_code" and (with_statusline or not install):
                parts.append(("statusLine", path.parent / ".claude/settings.json"))
            if with_vsix is not None and name in EDITORS and index == 0:
                parts.append(("vsix", Path(paths.expand_one(os.fspath(with_vsix))).absolute()))
            pending = []
            try:
                # Validate all destinations for this host before the first write.
                for part, dest in parts:
                    row = dict(harness=name, component=part, path=str(dest), status=status, action="skipped")
                    results.append(row)
                    if auto and not detected:
                        continue
                    if codex:
                        change = _codex_plugin(dest, codex, install, row)
                    elif part == "plugin":
                        change = _plugin(dest, install)
                    elif part == "vsix":
                        change = _vsix(dest, EDITORS[name], row)
                    else:
                        change = _config(dest, part if part == "statusLine" else name, command, row)
                    if change:
                        pending.append((row, change))
                    else:
                        row["action"] = "already_configured" if install else "not_configured"
                for row, change in pending:
                    if apply:
                        row["action"] = verb + "ed"
                        backup = change()
                        if backup:
                            row["backup"] = str(backup)
                    else:
                        row["action"] = "would_" + verb
            except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
                row.update(action="error", error=str(exc))

    failed = any(r["action"] == "error" for r in results)
    return dict(action=verb + "_harness", dry_run=not apply, status="error" if failed else "ok",
                results=results)


def install_harnesses(targets=None, apply=False, with_statusline=False, with_vsix=None):
    return _configure(targets, apply, True, with_statusline, with_vsix)


def uninstall_harnesses(targets=None, apply=False):
    return _configure(targets, apply, False)
