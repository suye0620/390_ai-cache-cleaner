"""Shared metadata-only inventory for status, session lists and plan revalidation."""
import hashlib
import os
import re
import stat
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from . import artifacts, engine, fsutil, paths
from .catalog import SESSION_TOOLS, _EDITORS, _FILE_TOOLS, _GENERIC_TOOLS
from .fsutil import format_size as fmt
from .rules import RULE_MAP, TOOL_MAP, TOOL_PROTECTED_NAMES

_PLUGINS = {"saoudrizwan.claude-dev": ("cline", "Cline"),
            "rooveterinaryinc.roo-cline": ("roo", "Roo Code"),
            "kilocode.kilo-code": ("kilo", "Kilo Code")}
_JSONL = (".jsonl", ".jsonl.zst", ".jsonl.zstd")
_INTERMEDIATE_DIRS = {"tmp", "scratch", "logs"}
_GENERIC_DIRS = _INTERMEDIATE_DIRS | {"checkpoints"}
_BRAIN_DIRS = {"scratch", ".system_generated", ".tempmediaStorage", "browser_sandbox", "browser_evidence"}
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.I)


def _permission(path):
    home = paths.home()
    label = "~/" + os.path.relpath(path, home) if paths.is_within(path, home) else str(path)
    hint = {"macos": "请在「系统设置 → 隐私与安全性 → 文件与文件夹」核准该目录的访问权限",
            "windows": "请在文件夹属性的「安全」中核实当前账户的访问权限",
            "linux": "请联系目录所有者核准当前账户的目录访问权限"}[paths.platform_name()]
    return dict(access="permission_required", permission_reason=f"系统拒绝访问 {label}",
                grant_hint=f"{hint}；在受控沙盒中请向用户申请该路径的最小必要权限，再重试。")


def _checked(path):
    """检查从根到末级的每一段。不用吞掉 PermissionError 的 exists/is_dir/glob。"""
    p = Path(path)
    if sys.platform == "darwin" and p.parts[1:2] in (("tmp",), ("var",)):
        p = Path("/private", *p.parts[1:])  # 系统临时目录别名
    for part in (*reversed(p.parents), p):
        s = os.lstat(str(part))
        if fsutil._link_stat(s):
            raise FileNotFoundError("跳过链接")
    return s


def _names(folder):
    if not stat.S_ISDIR(_checked(folder).st_mode):
        return []
    with os.scandir(folder) as it:
        return sorted(e.name for e in it)


def _protected(name, tool=None):
    base, marker, _ = name.lower().partition(".resolved.")
    return (base == "memory" or base in TOOL_PROTECTED_NAMES.get(tool, ())
            or artifacts._protected(name) or bool(marker and artifacts._protected(base)))


def _chat_file(tool, name):
    name = name.lower()
    if name.endswith(_JSONL):
        return True
    return tool in _GENERIC_TOOLS and (name in ("messages.json", "chat.json", "history.json")
                                       or (name.startswith("transcript") and name.endswith(".json")))


@dataclass(slots=True)
class _Target:
    path: str
    stamp: tuple
    size: int
    children: tuple = ()

    def check(self, guard):
        if artifacts._stamp(_checked(self.path)) != self.stamp or not guard.allows(self.path):
            raise ValueError("目标已变化或越界")
        for child in self.children:
            child.check(guard)

    def delete(self, guard, result):
        # 不使用会在 PermissionError 时修改文件权限的删除路径；只处理盘点过的成员。
        if stat.S_ISDIR(self.stamp[2]):
            for child in self.children:
                child.delete(guard, result)
            if artifacts._stamp(_checked(self.path))[:3] != self.stamp[:3] or not guard.allows(self.path):
                raise ValueError("目录已变化")
            os.rmdir(self.path)
        else:
            self.check(guard)
            os.unlink(self.path)
            result.freed += self.size
        result.removed += 1


class _Session:
    """私有目标与可序列化的公开元信息分开，计划文件不保存任何操作路径。"""

    __slots__ = ("row", "targets", "transcripts", "sizes", "latest", "fallback", "hash")

    def __init__(self, tool, sid, key, *, project=None, plugin=None, targets=False):
        name = TOOL_MAP[tool].name
        if plugin:
            name += " / " + plugin
        self.row = dict(key=key, tool=tool, tool_name=name, session_id=sid, project=project,
                        access="ok", permission_reason="", grant_hint="", intermediates=[],
                        deliverables=[], transcript_paths=[])
        self.targets = [] if targets else None
        self.transcripts = []
        self.sizes = Counter()
        self.latest = self.fallback = 0
        self.hash = hashlib.sha256(key.encode("utf-8")) if key else None

    def denied(self, path):
        self.row.update(_permission(path))

    def children(self, folder):
        try:
            self.fallback = _checked(folder).st_mtime
            return _names(folder)
        except PermissionError:
            self.denied(folder)
        except OSError:
            pass
        return []

    def add(self, path, rel, role):
        """按顶层项展示；混合目录拆分成安全子树，绝不把聊天文件随日志整目录移走。"""
        try:
            st = _checked(path)
            is_dir = stat.S_ISDIR(st.st_mode)
            brain = role == "brain"
            if brain:
                if (is_dir and rel in _BRAIN_DIRS) or (not is_dir and ".resolved." in rel):
                    role = "intermediate"
                elif not is_dir and engine.is_brain_transcript(rel):
                    role = "transcript"
                else:
                    role = "deliverable"
            before = self.sizes[role]
            targets = self._visit(path, rel, role, st, brain)
        except PermissionError as exc:
            self.denied(exc.filename or path)
            return
        except (OSError, RecursionError):
            return  # 不完整的树不能整项清理
        if self.targets is not None:
            self.targets.extend(targets)
        if self.hash is None:
            # Empty intermediate folders still identify a session.
            if targets:
                self.sizes.setdefault(role, 0)
            return
        size = self.sizes[role] - before
        item = dict(name=os.path.basename(path), size_bytes=size, size_human=fmt(size))
        if role == "intermediate" and targets:
            self.row["intermediates"].append(dict(item, rel_path=rel, is_dir=is_dir))
        elif role == "deliverable" and (size or (stat.S_ISREG(st.st_mode) and st.st_nlink == 1)):
            self.row["deliverables"].append(item)

    def _visit(self, path, rel, role, st, brain):
        name = os.path.basename(path)
        if fsutil._link_stat(st):
            return []
        stamp = ()
        if self.hash is not None:
            stamp = artifacts._stamp(st)
            self.hash.update(repr((path, stamp)).encode())
        tool = self.row["tool"]
        if _protected(name, tool) and (role != "deliverable" or tool in _FILE_TOOLS):
            return []
        if stat.S_ISDIR(st.st_mode):
            if name.lower() == "memory" or role == "transcript":
                return []
            self.fallback = max(self.fallback, st.st_mtime)
            children, whole = [], role == "intermediate"
            has_targets = False
            for child in _names(path):
                if tool in _FILE_TOOLS and _protected(child, tool):
                    whole = False
                    continue
                sub = os.path.join(path, child)
                parts = self._visit(sub, rel + "/" + child, role, os.lstat(sub), brain)
                if self.targets is None:
                    # Listing only needs to know whether a safe subtree exists.
                    # Never retain a per-file deletion tree for a read-only request.
                    has_targets |= bool(parts)
                    if not parts:
                        whole = False
                    continue
                if len(parts) != 1 or parts[0].path != sub:
                    whole = False
                children.extend(parts)
            if self.targets is None:
                return whole or has_targets
            if whole:
                return [_Target(path, stamp, sum(c.size for c in children), tuple(children))]
            return children
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            return []
        if brain and role == "intermediate" and engine.is_brain_transcript(name):
            role = "transcript"
        if tool in _FILE_TOOLS and role == "intermediate":
            # 即使日志目录混有聊天或状态文件，默认计划也不能整目录带走。
            if _chat_file(tool, name):
                role = "transcript"
            elif tool == "kimi" and name.lower() == "state.json":
                role = "deliverable"
        self.latest = max(self.latest, st.st_mtime)
        self.sizes[role] += st.st_size
        if role == "transcript":
            self.transcripts.append((rel, _Target(path, stamp, st.st_size)))
        if self.targets is None:
            return role == "intermediate"
        return [_Target(path, stamp, st.st_size)] if role == "intermediate" else []

    def finish(self, current, now):
        row = self.row
        self.sizes["total"] = sum(self.sizes.values())
        row["total_bytes"] = self.sizes["total"]
        if self.hash is None:
            return
        row["transcript_paths"] = [rel for rel, _ in self.transcripts]
        own = bool(current and current == row["session_id"])
        latest = self.latest or self.fallback
        row.update(is_own_session=own, has_transcript=bool(self.transcripts),
                   transcript_consent_required=bool(self.transcripts) and not own,
                   last_active=latest, age_days=max(0, int((now - latest) // 86400)) if latest else 0,
                   fingerprint=self.hash.hexdigest())
        for role in ("intermediate", "deliverable", "transcript", "total"):
            row[role + "_bytes"] = self.sizes[role]
            row[role + "_human"] = fmt(self.sizes[role])

    def selected(self, scope):
        if self.targets is None:
            raise ValueError("只读会话未生成操作目标")
        if scope == "all":
            return self.targets + [entry for _, entry in self.transcripts]
        return self.targets


class _Inventory:
    def __init__(self, target_keys, status_only):
        self.denied = {}
        self.target_keys = target_keys
        self.status_only = status_only

    def session(self, tool, sid, *parts, **meta):
        key = None
        if not self.status_only:
            from urllib.parse import quote
            key = ":".join(quote(part) for part in parts)
        return _Session(tool, sid, key, targets=key in self.target_keys, **meta)


def _entries(folder, tool, inventory, *, session=None):
    """只枚举固定根，拒绝访问的根或子路径也是一条可展示的记录。"""
    def report(path):
        if session is not None:
            session.denied(path)
            return
        key = "permission:" + tool + ":" + hashlib.sha256(os.fsencode(path)).hexdigest()[:20]
        item = _Session(tool, "", key)
        item.denied(path)
        inventory.denied[key] = item

    try:
        for name in _names(folder):
            if tool in _FILE_TOOLS and _protected(name, tool):
                continue
            p = os.path.join(folder, name)
            try:
                st = os.lstat(p)
            except PermissionError:
                report(p)
                continue
            except OSError:
                continue
            if not fsutil._link_stat(st) and (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
                yield name, p, stat.S_ISDIR(st.st_mode)
    except PermissionError:
        report(folder)
    except OSError:
        pass


def _brain(inventory):
    root = paths.expand_one("~/.gemini/antigravity/brain")
    for sid, folder, directory in _entries(root, "antigravity", inventory):
        if not directory or _protected(sid):
            continue
        item = inventory.session("antigravity", sid, "antigravity", sid)
        for name in item.children(folder):
            item.add(os.path.join(folder, name), name, "brain")
        item.transcripts.sort(key=lambda t: t[0] != ".system_generated/logs/transcript.jsonl")
        if item.hash is not None and not item.transcripts:
            item.row["summary_paths"] = [i["name"] for i in item.row["deliverables"]
                                         if i["name"].lower().endswith(".md")]
        yield item


def _associate(items, tool, folders, inventory):
    """每个快照目录只列一次。完整 ID 或分隔符边界；重名、归属不明不选。"""
    index = defaultdict(list)
    for item in items:
        index[item.row["session_id"]].append(item)
    if not index:
        return
    for folder, exact in folders:
        root = paths.expand_one(folder)
        for name, path, _ in _entries(root, tool, inventory):
            matches = [name] if name in index else []
            if not exact:
                matches.extend(name[:m.start()] for m in re.finditer(r"[-_.]", name) if name[:m.start()] in index)
            if len(matches) == 1 and len(index[matches[0]]) == 1:
                index[matches[0]][0].add(path, folder.rsplit("/", 1)[1] + "/" + name, "intermediate")


def _claude(inventory):
    items = []
    root = paths.expand_one("~/.claude/projects")
    for project, folder, directory in _entries(root, "claude_code", inventory):
        if not directory or _protected(project):
            continue
        names = {name: is_dir for name, _, is_dir in _entries(folder, "claude_code", inventory)}
        ids = {n[:-6] for n, d in names.items() if not d and n.endswith(".jsonl")}
        ids.update(n for n, d in names.items() if d and _UUID.fullmatch(n))
        for sid in sorted(ids):
            if sid in ("", ".", "..") or _protected(sid):
                continue
            item = inventory.session("claude_code", sid, "claude_code", project, sid, project=project)
            if names.get(sid + ".jsonl") is False:
                item.add(os.path.join(folder, sid + ".jsonl"), sid + ".jsonl", "transcript")
            if names.get(sid):
                item.add(os.path.join(folder, sid), sid, "intermediate")
            items.append(item)
    _associate(items, "claude_code", [("~/.claude/file-history", True), ("~/.claude/todos", False)], inventory)
    return items


def _codex(inventory):
    items = []
    base = paths.expand_one("~/.codex")
    for sub in ("sessions", "archived_sessions"):
        stack = [os.path.join(base, sub)]
        while stack:
            for name, path, directory in _entries(stack.pop(), "codex", inventory):
                if _protected(name):
                    continue
                if directory:
                    if sub == "sessions":
                        stack.append(path)
                elif name.endswith((".jsonl", ".jsonl.zst")):
                    stem = name.removesuffix(".zst").removesuffix(".jsonl")
                    match = _UUID.search(stem)
                    sid = match[0] if match else stem
                    if sid in ("", ".", ".."):
                        continue
                    rel = os.path.relpath(path, base).replace(os.sep, "/")
                    item = inventory.session("codex", sid, "codex", rel)
                    item.add(path, rel, "transcript")
                    items.append(item)
    _associate(items, "codex", [("~/.codex/turn-diff-snapshots", False),
                                ("~/.codex/shell_snapshots", False)], inventory)
    return items


def _session_members(item, entries, inventory, prefix=""):
    """只在会话根识别中间目录；Kimi 额外识别 agents/<代理>/wire.jsonl。"""
    tool = item.row["tool"]
    dirs = _GENERIC_DIRS if tool in _GENERIC_TOOLS else _INTERMEDIATE_DIRS
    for name, path, directory in entries:
        rel = prefix + name
        if directory and tool == "kimi" and (rel == "agents" or prefix == "agents/"):
            children = _entries(path, tool, inventory, session=item)
            _session_members(item, children, inventory, rel + "/")
        elif directory and not prefix and name.lower() in dirs:
            item.add(path, rel, "intermediate")
        elif not directory and (name == "wire.jsonl" if prefix else _chat_file(tool, name)):
            item.add(path, rel, "transcript")
        else:
            item.add(path, rel, "deliverable")


def _file_sessions(tool, source, root, inventory):
    """同一来源按项目和 ID 定位；同 ID 的平铺记录及其压缩副本共用一个键。"""
    prefix = (tool, source) if source else (tool,)
    generic = tool in _GENERIC_TOOLS
    suffixes = _JSONL + (".json",) if generic else _JSONL
    flat = {}

    def standalone(sid):
        if sid not in flat:
            flat[sid] = inventory.session(tool, sid, *prefix, sid)
        return flat[sid]

    for name, path, directory in _entries(paths.expand_one(root), tool, inventory):
        if not directory:
            suffix = next((s for s in suffixes if name.lower().endswith(s)), None)
            if tool == "kimi" or not suffix:
                continue
            sid = name[:-len(suffix)]
            if sid in ("", ".", "..") or _protected(sid, tool):
                continue
            standalone(sid).add(path, name, "transcript")
            continue

        # WorkBuddy 和豆包同时存在 <sid>/、<project>/<sid>/ 两种布局。
        if generic:
            item = flat.get(name) or inventory.session(tool, name, *prefix, name)
            children = list(_entries(path, tool, inventory, session=item))
            markers = any(n.lower() in _GENERIC_DIRS if d else _chat_file(tool, n) for n, _, d in children)
            if item.row["access"] != "ok" or markers or not any(d for _, _, d in children):
                _session_members(item, children, inventory)
                flat[name] = item
                continue
        else:
            children = _entries(path, tool, inventory)
        for sid, folder, is_dir in children:
            if not is_dir:
                continue
            item = inventory.session(tool, sid, *prefix, name, sid, project=name)
            _session_members(item, _entries(folder, tool, inventory, session=item), inventory)
            if tool == "kimi":
                item.transcripts.sort(key=lambda t: (t[0] != "agents/main/wire.jsonl", t[0] != "wire.jsonl"))
            elif tool == "dsh":
                item.transcripts.sort(key=lambda t: not (t[0].startswith("session") and t[0].endswith(_JSONL)))
            yield item
    yield from flat.values()


def _dsh(inventory):
    return _file_sessions("dsh", None, "~/.dsh/sessions", inventory)


def _kimi(inventory):
    for source in ("kimi-code", "kimi"):
        yield from _file_sessions("kimi", source, f"~/.{source}/sessions", inventory)


def _generic_sessions(tool, sources, inventory):
    for source, root in sources:
        yield from _file_sessions(tool, source, root, inventory)


def _workbuddy(inventory):
    return _generic_sessions("workbuddy", [("workbuddy", "~/.workbuddy/sessions"),
                                          ("workbuddy-ai", "~/.workbuddy-ai/sessions"),
                                          ("codebuddy", "~/.codebuddy/sessions")], inventory)


def _doubao_work(inventory):
    return _generic_sessions("doubao_work", [("doubaowork", "~/.doubaowork/sessions"),
                                            ("doubao-work", "~/.doubao-work/sessions"),
                                            ("doubao", "~/.doubao/sessions")], inventory)


def _editors(tools, inventory):
    for editor in _EDITORS:
        tool = RULE_MAP[editor + "_agent_tasks"].tool
        for pattern in RULE_MAP[editor + "_agent_tasks"].paths:
            ext = pattern.split("/")[-2]
            plugin, title = _PLUGINS[ext]
            if tools and tool not in tools and plugin not in tools:
                continue
            tasks = paths.expand_one(pattern)
            for sid, folder, directory in _entries(tasks, tool, inventory):
                if not directory or _protected(sid):
                    continue
                item = inventory.session(tool, sid, editor, plugin, sid, plugin=title)
                names = item.children(folder)
                chats = ("ui_messages.json", "api_conversation_history.json")
                for name in sorted(names, key=lambda n: n != chats[0]):
                    item.add(os.path.join(folder, name), name, "transcript" if name in chats else "deliverable")
                checkpoint = os.path.join(os.path.dirname(tasks), "checkpoints", sid)
                item.add(checkpoint, "checkpoints/" + sid, "intermediate")
                yield item


def _discover(tools=None, current_session=None, *, target_keys=(), status_only=False):
    if tools is not None and (not isinstance(tools, (list, tuple, set)) or not tools
                              or any(t not in SESSION_TOOLS for t in tools)):
        raise ValueError("tools 必须是有效的会话工具列表")
    if current_session is not None and not isinstance(current_session, str):
        raise ValueError("current_session 必须为字符串")
    if os.getenv("AICLEAN_FAKE_ROOT") == "":
        raise ValueError("模拟根目录不能为空")
    current = current_session or os.getenv("AICLEAN_CURRENT_SESSION")
    inventory, items = _Inventory(target_keys, status_only), []
    for tool, scan in (("antigravity", _brain), ("claude_code", _claude), ("codex", _codex),
                       ("dsh", _dsh), ("kimi", _kimi), ("workbuddy", _workbuddy), ("doubao_work", _doubao_work)):
        if not tools or tool in tools:
            found = scan(inventory)
            if tool in _FILE_TOOLS:
                # 不把空目录、仅含链接或保护文件的目录误报为会话。
                found = (s for s in found if s.sizes or s.row["intermediates"] or s.row["access"] != "ok")
            items.extend(found)
    items.extend(_editors(tools, inventory))
    items.extend(inventory.denied.values())
    now = time.time()
    for item in items:
        item.finish(current, now)
    return items
