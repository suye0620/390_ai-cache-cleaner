"""平台路径展开；AICLEAN_FAKE_ROOT 始终使用隔离的 home，不继承真实用户目录。"""
import os
import sys
from contextvars import ContextVar

# UI units can report otherwise skipped permissions without changing CLI or cleanup semantics.
scan_observer = ContextVar("scan_observer", default=None)


def _resource_root():
    if hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    package = os.path.dirname(os.path.abspath(__file__))
    bundled = os.path.join(package, "_bundle")
    return bundled if os.path.isdir(bundled) else os.path.dirname(package)


def web_dir():
    return os.path.join(_resource_root(), "web")


def record_error(exc):
    if isinstance(exc, PermissionError) and (observe := scan_observer.get()):
        observe(exc)


def platform_name():
    name = os.environ.get("AICLEAN_FAKE_PLATFORM", "").lower() or sys.platform
    if name in ("nt", "windows", "win32", "win"):
        return "windows"
    if name in ("darwin", "macos", "mac"):
        return "macos"
    return "linux"


def _bases(*, need_tmp=True):
    fake = os.environ.get("AICLEAN_FAKE_ROOT")
    home = os.path.abspath(os.path.join(fake, "home") if fake else os.path.expanduser("~"))
    # 既有演示与测试夹具是 Windows 布局，只有显式选择模拟平台才切换。
    platform = "windows" if fake and not os.getenv("AICLEAN_FAKE_PLATFORM") else platform_name()

    def env_dir(key, default):
        path = None if fake else os.environ.get(key)
        if path and os.path.isabs(path) and not is_within(home, path):
            return os.path.normpath(path)
        return default

    roaming = env_dir("APPDATA", os.path.join(home, "AppData", "Roaming"))
    local = env_dir("LOCALAPPDATA", os.path.join(home, "AppData", "Local"))
    temp = env_dir("TEMP", os.path.join(local, "Temp"))
    support, data, cache, logs, tmp = roaming, local, local, local, temp
    if platform != "windows":
        if fake:
            tmp = os.path.join(home, "tmp")
        elif need_tmp:
            # Resolving the app cache must not load tempfile/shutil/compression.
            import tempfile
            tmp = tempfile.gettempdir()
        if platform == "macos":
            library = os.path.join(home, "Library")
            support = data = os.path.join(library, "Application Support")
            cache = os.path.join(library, "Caches")
            logs = os.path.join(library, "Logs")
        else:
            support = env_dir("XDG_CONFIG_HOME", os.path.join(home, ".config"))
            data = env_dir("XDG_DATA_HOME", os.path.join(home, ".local", "share"))
            cache = env_dir("XDG_CACHE_HOME", os.path.join(home, ".cache"))
            logs = env_dir("XDG_STATE_HOME", os.path.join(home, ".local", "state"))
    return {
        "~": home, "%USERPROFILE%": home, "%APPDATA%": roaming, "%LOCALAPPDATA%": local,
        "%TEMP%": temp, "%APP_SUPPORT%": support, "%APP_LOCAL%": data,
        "%APP_CACHE%": cache, "%APP_LOGS%": logs, "%TMP%": tmp,
        # Windows 的 Local/uv 和 Local/pip 还包含非缓存数据，不能当成 POSIX 缓存根。
        "%POSIX_CACHE%": os.path.join(home, ".cache") if platform == "windows" else cache,
    }


def bases():
    return _bases()


def home():
    return _bases()["~"]


def _split(pattern, mapping):
    pattern = pattern.replace("\\", "/")
    key, _, tail = pattern.partition("/")
    base = mapping.get(key)
    return (base, tail) if base else ("", pattern)


def expand_one(pattern):
    """替换路径的首段，不展开通配符。"""
    base, tail = _split(pattern, _bases(need_tmp=pattern.startswith("%TMP%")))
    return os.path.normpath(os.path.join(base, tail))


def expand(pattern):
    """展开规则；只将规则中的通配符用于匹配，用户目录名按字面处理。"""
    mapping = _bases()
    base, tail = _split(pattern, mapping)
    if any(ch in tail for ch in "*?["):
        import glob
        found = glob.glob(os.path.join(glob.escape(base), tail))
    else:
        p = os.path.normpath(os.path.join(base, tail))
        try:
            os.lstat(p)
        except OSError as exc:
            record_error(exc)
            return []
        found = [p]
    if not found or not base:
        return sorted({os.path.normpath(p) for p in found})
    # 以最外层可信根为锚，不把 home 下已被重定向的 AppData、Library 等当成可信根。
    home = mapping["~"]
    anchor = home if is_within(base, home) else base
    real = os.path.realpath(anchor)
    fake = os.environ.get("AICLEAN_FAKE_ROOT")
    if fake and norm_key(real) != norm_key(os.path.join(os.path.realpath(fake), "home")):
        return []

    def safe_parent(path):
        if path == anchor:
            return True
        parent = os.path.dirname(path)
        expected = os.path.join(real, os.path.relpath(parent, anchor))
        # 末级链接可参与清理，但不穿过任何改写扫描位置的父目录链接。
        return is_within(parent, anchor) and norm_key(os.path.realpath(parent)) == norm_key(expected)

    return sorted({os.path.normpath(p) for p in found if safe_parent(p)})


def norm_key(path):
    """用于比较的路径键（Windows 不区分大小写）。"""
    return os.path.normcase(os.path.abspath(path))


def is_within(child, parent):
    c, p = norm_key(child), norm_key(parent)
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)


def allowed_bases():
    return list(dict.fromkeys(p for p in _bases().values() if os.path.dirname(p) != p))
