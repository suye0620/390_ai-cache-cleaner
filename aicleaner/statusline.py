"""Read-only live scopes. Only a refresh loads the scanner and session inventory."""
import io
import json
import os
import stat
import sys
import time

from . import format_size, runtime_cache
from .rules import TOOL_MAP

_CACHE = "status-cache.json"
_APP_CACHE = "app-scan.json"
_LOCK = "status-refresh.lock"
_VERSION = "1.0"
_STDIN_LIMIT = 65536
_ALIASES = {"claude": "claude_code", "claude-code": "claude_code", "code": "vscode",
            "trae-solo": "trae", "traesolo": "trae", "doubao": "doubao_work"}
_FIELDS = ("total_bytes", "cleanable_bytes", "safe_bytes")


def harness_key(value):
    key = value.strip().lower()
    key = _ALIASES.get(key, key)
    if key not in TOOL_MAP:
        raise ValueError("未知的 --harness，请使用 --describe 中的工具键")
    return key


def _available(fd, remaining):
    if os.name == "nt":
        import ctypes
        import msvcrt
        if stat.S_ISREG(os.fstat(fd).st_mode):
            return remaining
        # select() on Windows accepts sockets only. Never read an idle pipe.
        count = ctypes.c_ulong()
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(fd))
        if ctypes.windll.kernel32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(count), None):
            return min(count.value, remaining)
        return 0
    import select
    return remaining if select.select([fd], [], [], 0)[0] else 0


def read_stdin(stream=None):
    """Read only immediately available bytes. Never wait for a newline or EOF."""
    stream = sys.stdin if stream is None else stream
    try:
        if stream is None or stream.isatty():
            return {}
        if isinstance(stream, (io.StringIO, io.BytesIO)):
            raw = stream.read(_STDIN_LIMIT)
            if isinstance(raw, str):
                raw = raw.encode()
        else:
            raw = bytearray()
            fd = stream.fileno()
            while len(raw) < _STDIN_LIMIT and (n := _available(fd, _STDIN_LIMIT - len(raw))):
                chunk = os.read(fd, n)
                if not chunk:
                    break
                raw.extend(chunk)
        data = json.loads(raw.decode("utf-8")) if 0 < len(raw) <= _STDIN_LIMIT else None
        return data if isinstance(data, dict) else {}
    except (AttributeError, OSError, TypeError, ValueError, RecursionError, OverflowError):
        return {}


def _string(value):
    if isinstance(value, str) and value.strip() and "\0" not in value and value.isprintable():
        return value


def _context(harness, current_session, transcript_path, data):
    env = os.getenv("PRUNE_HARNESS")
    key = harness_key(harness or env) if harness or env else None
    sid = _string(current_session) or _string(os.getenv("AICLEAN_CURRENT_SESSION"))
    supplied = _string(data.get("session_id"))
    path = os.fspath(transcript_path) if transcript_path else None
    if not sid or not supplied or supplied == sid:
        path = path or _string(data.get("transcript_path"))
        sid = sid or supplied
    if path and not os.path.isabs(path):
        workspace = data.get("workspace")
        cwd = _string(workspace.get("current_dir")) if isinstance(workspace, dict) else None
        cwd = cwd or _string(data.get("cwd"))
        if cwd and os.path.isabs(cwd):
            path = os.path.join(cwd, path)
        elif not transcript_path:
            path = None
    if not key:
        hint = _string(data.get("harness"))
        if hint and _ALIASES.get(hint.lower(), hint.lower()) in TOOL_MAP:
            key = harness_key(hint)
        elif supplied or _string(data.get("transcript_path")):
            key = "claude_code"
    return key, sid, os.path.abspath(path) if path else None


def _stat(path):
    """Validate the entire parent chain before counting one regular file."""
    if not isinstance(path, str) or not os.path.isabs(path):
        return None
    try:
        fake = os.getenv("AICLEAN_FAKE_ROOT")
        if fake:
            root = os.path.normcase(os.path.abspath(fake))
            if os.path.commonpath([root, os.path.normcase(os.path.abspath(path))]) != root:
                return None
        if sys.platform == "darwin" and path.startswith(("/var/", "/tmp/")):
            path = "/private" + path
        parent = os.path.dirname(path)
        if os.path.normcase(os.path.realpath(parent)) != os.path.normcase(parent):
            return None
        st = os.lstat(path)
        if stat.S_ISREG(st.st_mode) and not getattr(st, "st_file_attributes", 0) & 0x400:
            return st.st_size
    except (OSError, ValueError):
        pass
    return None


def _session_index(items, current=None):
    """Snapshot associated folders once, leaving the active transcript live.

    Bound both the private cache and its decoding cost. Never cache chat contents,
    project summaries, sample names, or file lists from intermediate folders.
    """
    index = {}
    budget = 512 * 1024
    for item in sorted(items, key=lambda i: (i.row["session_id"] == current, i.latest), reverse=True):
        row = item.row
        if row["access"] != "ok":
            continue
        files = [entry for _, entry in item.transcripts[:2]]
        record = [row["tool"], row["total_bytes"] - sum(f.size for f in files), [f.path for f in files]]
        sid = row["session_id"]
        budget -= len(json.dumps([sid, record]))
        if budget < 0:
            break
        index.setdefault(sid, []).append(record)
    return index


def _extra_session(index, key, sid, path):
    """Only count a private <sid>/ tree; never walk a shared project or cwd."""
    if not path or _stat(path) is None:
        return
    if any(path in row[2] for rows in index.values() for row in rows):
        return
    parent, name = os.path.split(path)
    stem = name.removesuffix(".jsonl")
    sid = sid or (stem if name.endswith(".jsonl") else None)
    if not sid or sid in (".", "..") or os.path.basename(sid) != sid:
        return
    if os.path.basename(parent) == sid:
        folder = parent
    elif name == sid + ".jsonl":
        folder = os.path.join(parent, sid)
    else:
        return
    from . import paths, sessions
    if (folder in paths.allowed_bases() or folder == os.path.dirname(folder)
            or folder == paths.expand_one("~/.gemini/antigravity/scratch")
            or sessions._protected(sid)):
        return
    # Reuse the metadata walk's link, permission, and protected-name checks.
    item = sessions._Session(key or "claude_code", sid, "status")
    for member in item.children(folder):
        child = os.path.join(folder, member)
        if child != path:
            item.add(child, member, "intermediate")
    index.setdefault(sid, []).append([key, sum(item.sizes.values()), [path]])


def _session(index, key, sid, path):
    if not sid and not path:
        return None
    try:
        matches = index.get(sid, []) if sid else (r for rows in index.values() for r in rows)
        rows = [r for r in matches if not path or path in r[2]]
        if len(rows) > 1 and key:
            rows = [r for r in rows if key == r[0]]
        if len(rows) == 1:
            _, base, files = rows[0]
            if type(base) is not int or not 0 <= base < 2**80 or not isinstance(files, list) or len(files) > 2:
                return None
            sizes = [_stat(p) for p in files]
            if path and sizes[files.index(path)] is None:
                return None
            total = base + sum(n or 0 for n in sizes)
        elif path:
            total = _stat(path)
            if total is None:
                return None
        else:
            return None
    except (AttributeError, TypeError, IndexError, KeyError, ValueError):
        return None
    return dict(session_id=sid, total_bytes=total, total_human=format_size(total))


def _totals(items):
    from .agent import cleanable_size

    tools = {key: dict.fromkeys(_FIELDS, 0) for key in TOOL_MAP}
    for item in items:
        if item["tool"] == "unknown":
            continue  # MCP's full scan may also include unclassified directories.
        tool = tools[item["tool"]]
        tool["total_bytes"] += item["total"]
        if item["priority"] in (1, 2):
            size = cleanable_size(item)
            tool["cleanable_bytes"] += size
            if item["priority"] == 1:
                tool["safe_bytes"] += size
    return tools


def _scope(sizes, **meta):
    return dict(**meta, **sizes, total_human=format_size(sizes["total_bytes"]),
                safe_human=format_size(sizes["safe_bytes"]))


def _scopes(tools, key):
    harness = _scope(tools[key], key=key, name=TOOL_MAP[key].name) if key else None
    ranked = sorted((k for k in tools if tools[k]["total_bytes"]),
                    key=lambda k: (-tools[k]["total_bytes"], k))
    breakdown = [dict(key=k, name=TOOL_MAP[k].name, total_bytes=tools[k]["total_bytes"],
                      safe_bytes=tools[k]["safe_bytes"]) for k in ranked]
    total = {field: sum(t[field] for t in tools.values()) for field in _FIELDS}
    return harness, _scope(total, tool_count=len(TOOL_MAP), top_tools=breakdown[:5]), breakdown


def scan_scopes(result, filters, harness=None, current_session=None):
    """Use the same untruncated MCP snapshot, never widen a filtered scan."""
    key, sid, _ = _context(harness, current_session, None, {})
    allowed = set(filters.get("tools") or TOOL_MAP) - set(filters.get("exclude_tools") or ())
    if key and key not in allowed:
        key = None
    session = None
    if sid:
        from . import sessions
        selected = allowed.intersection(sessions.SESSION_TOOLS)
        if selected:
            items = sessions._discover(selected)
            session = _session(_session_index(items, sid), key, sid, None)
    if any(filters.get(k) for k in ("priorities", "exclude_rules", "rules")):
        return dict(session=session, harness=None, all=None)
    tool, total, _ = _scopes(_totals(result["items"]), key)
    return dict(session=session, harness=tool, all=total if allowed == set(TOOL_MAP) else None)


def _platform():
    return os.getenv("AICLEAN_FAKE_PLATFORM") or ("windows" if os.getenv("AICLEAN_FAKE_ROOT") else sys.platform)


def _scan(key, current, path):
    from . import sessions
    from .scanner import Scanner

    fake = os.getenv("AICLEAN_FAKE_ROOT")
    if fake is not None:
        if not fake:
            raise ValueError("模拟根目录不能为空")
        if os.path.lexists(fake):
            sessions._checked(os.path.abspath(fake))
    result = Scanner().scan(include_unknown=False)
    index = _session_index(sessions._discover(), current)
    _extra_session(index, key, current, path)
    data = dict(schema_version=_VERSION, platform=_platform(), updated_at=time.time(),
                tools=_totals(result["items"]), sessions=index)
    runtime_cache.write_json(_CACHE, data)
    return data


def _cached(name=_CACHE):
    data = runtime_cache.read_json(name)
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


def save_app_totals(totals, started):
    """Only complete server-computed aggregates. Preserve the separate live-session index."""
    if not totals.keys() >= TOOL_MAP.keys() - {"unknown"} or time.time() - started > 300:
        return
    if (previous := _cached(_APP_CACHE)) and previous["updated_at"] > started:
        return
    tools = dict(totals, unknown=dict.fromkeys(_FIELDS, 0))
    runtime_cache.write_json(_APP_CACHE, dict(schema_version=_VERSION, platform=_platform(),
                                              updated_at=started, tools=tools))


def _background_refresh(key, sid, path):
    import subprocess
    import threading

    # Reserve the launch before spawning. The child holds the same kernel lock
    # for the entire scan, including scans longer than the debounce interval.
    try:
        with runtime_cache.locked(_LOCK) as lock:
            if lock is None:
                return
            now = time.time()
            try:
                if 0 <= now - float(lock.read(64)) < 10:
                    return
            except ValueError:
                pass
            lock.seek(0)
            lock.write(str(now).encode())
            lock.truncate()
            command = [*runtime_cache.cli_command(), "--statusline", "--refresh-only"]
            options = runtime_cache.detached_options()
            options["env"].update(PRUNE_STATUS_ID=sid or "", PRUNE_STATUS_PATH=path or "",
                                  PRUNE_HARNESS=key or "")
            proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, **options)
            threading.Thread(target=proc.wait, daemon=True).start()
    except (OSError, ValueError):
        pass  # The last snapshot remains usable on a read-only filesystem.


def refresh_only():
    with runtime_cache.locked(_LOCK, timeout=1) as lock:
        if lock is not None:
            key, sid, path = _context(None, os.getenv("PRUNE_STATUS_ID"), os.getenv("PRUNE_STATUS_PATH"), {})
            _scan(key, sid, path)
    return 0


def collect_status(harness=None, *, current_session=None, transcript_path=None, stdin_data=None,
                   ttl=120, refresh=False, no_wait=False, lang="zh"):
    if os.getenv("AICLEAN_FAKE_ROOT") == "" or ttl < 0:
        raise ValueError("无效的模拟目录或 TTL")
    if not isinstance(stdin_data, dict):
        stdin_data = {}
    key, sid, path = _context(harness, current_session, transcript_path, stdin_data)
    data = None if refresh or ttl == 0 else _cached()
    if not data and (refresh or ttl == 0 or not no_wait):
        data = _scan(key, sid, path)
        stale = False
    else:
        stale = not data or time.time() - data["updated_at"] > ttl
    if stale:
        _background_refresh(key, sid, path)
    if not data:
        data = dict(updated_at=0, tools={k: dict.fromkeys(_FIELDS, 0) for k in TOOL_MAP})
    tool, total, breakdown = _scopes(data["tools"], key)
    session = _session(data.get("sessions", {}), key, sid, path)
    result = dict(schema_version=_VERSION, updated_at=data["updated_at"], stale=stale,
                  session=session, harness=tool, all=total, top_tools=total["top_tools"], tools=breakdown)
    result.update(_labels(result, lang))
    return result


def _mini(n):
    value, unit = format_size(n).split()
    return value + unit[0]


def _labels(data, lang):
    en = lang == "en"
    if not data["updated_at"]:
        return dict(text="Prune …", mini="Prune …", tooltip="Refreshing…" if en else "刷新中…")
    compact, mini, tip = [], ["Prune"], []
    if session := data["session"]:
        compact.append(("Session " if en else "本会话 ") + session["total_human"])
        mini.append("S:" + _mini(session["total_bytes"]))
        tip.extend(compact)
    for scope, prefix in ((data["harness"], "H:"), (data["all"], "All:")):
        if scope is None:
            continue
        name = scope.get("name", "All AI" if en else "全部 AI")
        size = name + " " + scope["total_human"]
        safe = scope["safe_human"]
        clean = format_size(scope["cleanable_bytes"])
        compact.append(size + (f" ({safe} safe)" if en else f"（可清 {clean}）"))
        mini.append(prefix + _mini(scope["total_bytes"]))
        tip.append(size + (f" · P1 safe {safe} · P1+2 {clean}" if en else f" · P1 安全 {safe} · P1+2 可清 {clean}"))
    mini.append("↓" + _mini(data["all"]["safe_bytes"]))
    if data["top_tools"]:
        tip.append("Top tools:" if en else "占用前五：")
        for t in data["top_tools"]:
            tip.append(t["name"] + " · " + format_size(t["total_bytes"]))
    if data["stale"]:
        tip.append("Refreshing…" if en else "刷新中…")
    return dict(text="Prune · " + " | ".join(compact), mini=" ".join(mini), tooltip="\n".join(tip))


def _xbar(data, lang):
    total = data["all"]
    title = f'Prune {_mini(total["total_bytes"])} ↓{_mini(total["safe_bytes"])}'
    lines = [title, "---"]
    for row in data["tools"]:
        lines.append(f'{row["name"]} {format_size(row["total_bytes"])} · ↓{_mini(row["safe_bytes"])}')
    # xbar takes the executable and arguments as separate attributes, not a shell string.
    exe, *args = runtime_cache.cli_command()
    if not any(any(c in part for c in '"|\r\n') for part in (exe, *args)):
        cmd = f'bash="{exe}"' + "".join(f' param{i}="{arg}"' for i, arg in enumerate([*args, "--open-ui"], 1))
        lines.extend(["---", ("Open Prune Visual UI" if lang == "en" else "打开 Prune 可视化界面")
                      + f" | {cmd} terminal=false"])
    lines.append(("Refresh" if lang == "en" else "刷新统计") + " | refresh=true")
    return "\n".join(lines)


def format_status(status, fmt="compact", lang="zh", link=False):
    if fmt == "json":
        return json.dumps(dict(status, **_labels(status, lang)), ensure_ascii=False, separators=(",", ":"))
    if fmt == "xbar":
        return _xbar(status, lang)
    if fmt not in ("mini", "compact"):
        raise ValueError("无效的状态栏格式")
    text = _labels(status, lang)["mini" if fmt == "mini" else "text"]
    # Do not initialize the HTTP server stack on a prompt without a UI.
    if link and runtime_cache.read_json("ui-server.json"):
        from .server import running_ui_url
        if url := running_ui_url():
            return f"\033]8;;{url}\033\\{text}\033]8;;\033\\"
    return text
