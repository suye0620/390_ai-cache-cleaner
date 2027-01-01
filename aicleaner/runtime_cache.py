"""Private runtime records shared by the status line and loopback UI."""
import json
import os
import stat
import sys
import time
from contextlib import contextmanager

from .catalog import TOOL_MAP

_CACHE = "status-cache.json"
_APP_CACHE = "app-scan.json"
_VERSION = "1.0"
_FIELDS = ("total_bytes", "cleanable_bytes", "safe_bytes")


def cli_command(*, legacy=False):
    """-B is not inherited by a child interpreter. Keep the old form for uninstall."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    python = [sys.executable] if legacy else [sys.executable, "-B"]
    if os.path.isdir(os.path.join(os.path.dirname(__file__), "_bundle")):
        return [*python, "-m", "aicleaner.cli"]
    return [*python, os.path.join(os.path.dirname(os.path.dirname(__file__)), "app.py")]


def detached_options():
    import subprocess

    env = os.environ.copy()
    root = os.path.dirname(os.path.dirname(__file__))
    if env.get("AICLEAN_FAKE_ROOT"):
        env["AICLEAN_FAKE_ROOT"] = os.path.abspath(env["AICLEAN_FAKE_ROOT"])
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        root = os.path.dirname(sys.executable)
    detach = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
              if os.name == "nt" else {"start_new_session": True})
    return dict(cwd=root, env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **detach)


def _directory(create):
    fake = os.getenv("AICLEAN_FAKE_ROOT")
    if fake is not None:
        if not fake:
            raise ValueError("模拟根目录不能为空")
        folder = os.path.abspath(os.path.join(fake, "cache"))
    else:
        from .paths import expand_one
        folder = expand_one("%APP_CACHE%/prune")
    # Check before mkdir as well: never create a subdirectory through a link.
    if sys.platform == "darwin" and folder.startswith(("/tmp/", "/var/")):
        folder = "/private" + folder
    if os.path.normcase(os.path.realpath(folder)) != os.path.normcase(folder):
        raise OSError("拒绝链接缓存目录")
    if create:
        os.makedirs(folder, mode=0o700, exist_ok=True)
    st = os.lstat(folder)
    if not stat.S_ISDIR(st.st_mode) or (os.name == "posix" and st.st_uid != os.getuid()):
        raise OSError("无效缓存目录")
    return folder


def _file(name, create=False):
    if not name or os.path.basename(name) != name or name in (".", ".."):
        raise ValueError("无效的缓存名称")
    path = os.path.join(_directory(create), name)
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return path
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
            or getattr(st, "st_file_attributes", 0) & 0x400
            or (os.name == "posix" and st.st_uid != os.getuid())):
        raise OSError("拒绝链接或非普通文件")
    return path


def read_json(name):
    try:
        fd = os.open(_file(name), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as f:
            if os.fstat(fd).st_size > 1024 * 1024:
                return None
            data = json.load(f)
            return data if isinstance(data, dict) else None
    except (OSError, ValueError, RecursionError):
        return None


def _platform():
    return os.getenv("AICLEAN_FAKE_PLATFORM") or ("windows" if os.getenv("AICLEAN_FAKE_ROOT") else sys.platform)


def _cached(name=_CACHE):
    data = read_json(name)
    if not data or data.get("schema_version") != _VERSION or data.get("platform") != _platform():
        return None
    stamp = data.get("updated_at")
    if type(stamp) not in (int, float) or not 0 <= stamp <= time.time():
        return None
    tools = data.get("tools")
    if not isinstance(tools, dict) or tools.keys() != TOOL_MAP.keys():
        return None
    for row in tools.values():
        if not isinstance(row, dict) or row.keys() != set(_FIELDS):
            return None
        if not all(type(v) is int and 0 <= v < 2**80 for v in row.values()):
            return None
    return data


def app_snapshot(tools, harness, current_session):
    """Read only. A cache miss must never trigger collect_status or a background walk."""
    status = _cached()
    cache = max(filter(None, (status, _cached(_APP_CACHE))), key=lambda c: c["updated_at"], default=None)
    if not cache:
        return dict(cached_at=None, stale=True, snapshot=[], session=None, harness=None, all=None)
    from .statusline import _context, _scopes, _session

    key, sid, _ = _context(harness, current_session, None, {})
    allowed = set(tools or TOOL_MAP)
    if key not in allowed:
        key = None
    stamp = cache["updated_at"]
    tool, total, breakdown = _scopes(cache["tools"], key)
    session = None
    if sid and status and isinstance(index := status.get("sessions"), dict):
        rows = index.get(sid)
        if isinstance(rows, list):
            subset = [r for r in rows if isinstance(r, list) and len(r) == 3
                      and isinstance(r[0], str) and r[0] in allowed]
            session = _session({sid: subset}, key, sid, None)
    return dict(cached_at=stamp, stale=time.time() - stamp > 120,
                snapshot=[t for t in breakdown if t["key"] in allowed],
                session=session, harness=tool, all=total if allowed == set(TOOL_MAP) else None)


def write_json(name, data):
    import tempfile

    try:
        path = _file(name, create=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, separators=(",", ":"), allow_nan=False)
            os.replace(tmp, path)
        finally:
            if os.path.lexists(tmp):
                os.unlink(tmp)
        return True
    except (OSError, ValueError):
        return False


def remove_json(name, expected):
    try:
        if read_json(name) == expected:
            os.unlink(_file(name))
    except OSError:
        pass


@contextmanager
def locked(name, timeout=0):
    """Keep the same inode across launches. The OS releases locks even on crashes."""
    f = None
    try:
        try:
            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(_file(name, create=True), flags, 0o600)
            f = os.fdopen(fd, "r+b", buffering=0)
            deadline = time.monotonic() + timeout
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.02)
        except OSError:
            yield None
        else:
            yield f
    finally:
        if f is not None:
            f.close()
