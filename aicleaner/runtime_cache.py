"""Private runtime records shared by the status line and loopback UI."""
import json
import os
import stat
import sys
import time
from contextlib import contextmanager


def cli_command():
    if getattr(sys, "frozen", False):
        return [sys.executable]
    if os.path.isdir(os.path.join(os.path.dirname(__file__), "_bundle")):
        return [sys.executable, "-m", "aicleaner.cli"]
    return [sys.executable, os.path.join(os.path.dirname(os.path.dirname(__file__)), "app.py")]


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
