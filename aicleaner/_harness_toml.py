"""Edit Codex's Prune table in place; never round-trip the rest of the TOML."""
import json
import re
try:
    import tomllib
except ImportError:  # Python 3.10
    tomllib = None

# A physical line inside an array or string is not a new table. Keep the
# original slices (including CRLF) and collect comments outside quoted values.
_TOKEN = re.compile(
    r'''"""(?:\\.|[^"\\]|"(?!""))*"{3,5}|'''
    r"'''(?:[^']|'(?!''))*'{3,5}|"
    r'''"(?:\\.|[^"\\\n])*"|'[^'\n]*'|#[^\r\n]*|[\[\]{}'"\n]''', re.S)
_SERVERS = r"""(?:mcp_servers|"mcp_servers"|'mcp_servers')"""
_PRUNE = r"""(?:prune|"prune"|'prune')"""
_TABLE = re.compile(rf"^\[+\s*{_SERVERS}\s*\.\s*{_PRUNE}\s*([.\]])")


def _statements(text):
    start, depth, comments = 0, 0, []
    for match in _TOKEN.finditer(text):
        token = match[0]
        if token.startswith("#"):
            comments.append(token)
        elif token in ("[", "{"):
            depth += 1
        elif token in ("]", "}"):
            depth -= 1
        elif token in ("'", '"') or depth < 0:
            raise ValueError("无法安全解析 Codex TOML")
        elif token == "\n" and not depth:
            yield text[start:match.end()], comments
            start, comments = match.end(), []
    if depth:
        raise ValueError("Codex TOML 括号未闭合")
    if start < len(text):
        yield text[start:], comments


def installer_entry(text, commands, strict=False):
    """Only migrate the exact two-field stanza written by the old installer."""
    if not strict:
        # A fallback install may have updated a pre-existing, commented table.
        return any(merge(text, cmd) == text for cmd in commands)
    lines = []
    active = False
    for raw, _ in _statements(text):
        line = raw.strip()
        if line.startswith("["):
            active = bool(_TABLE.match(line))
        if active and line and not line.startswith("#"):
            lines.append(line)
    return any(lines == merge("", cmd).splitlines() for cmd in commands)


def plugin_state(text):
    """Read the two tables created by 'codex plugin' without rewriting them."""
    if tomllib:
        data = tomllib.loads(text)
        markets, plugins = data.get("marketplaces", {}), data.get("plugins", {})
        if not isinstance(markets, dict) or not isinstance(plugins, dict):
            raise ValueError("Codex 的 marketplaces 和 plugins 必须是 TOML 表")
        return markets.get("prune-marketplace"), "prune@prune-marketplace" in plugins
    # Python 3.10: only recognize the CLI's explicit table layout.
    market, plugin, active = None, False, False
    for raw, _ in _statements(text):
        line = raw.strip()
        if line.startswith("["):
            header = line.partition("#")[0].strip().replace('"', "").replace("'", "")
            active = header == "[marketplaces.prune-marketplace]"
            if active:
                market = {}
            plugin |= header == "[plugins.prune@prune-marketplace]"
        elif active and not line.startswith("#"):
            key, _, value = line.partition("=")
            if key.strip() in ("source", "source_type"):
                market[key.strip()] = json.loads(value)
    return market, plugin


def merge(text, command):
    """None removes the table and its subtables. Preserve other plugin options."""
    if tomllib:
        servers = tomllib.loads(text).get("mcp_servers", {})
        if not isinstance(servers, dict):
            raise ValueError("mcp_servers 必须是 TOML 表")
    nl = "\r\n" if "\r\n" in text else "\n"
    out = []
    found = owned = main = False
    section = "root"
    missing = {}
    if command:
        missing = {"command": command[0], "args": command[1:]}

    def field(key):
        value = json.dumps(missing.pop(key), ensure_ascii=False).replace("\x7f", "\\u007f")
        return f"{key} = {value}"

    def finish_table():
        if missing and main:
            if out and not out[-1].endswith("\n"):
                out.append(nl)
            out.extend(field(k) + nl for k in list(missing))

    for raw, comments in _statements(text):
        line = raw.lstrip()
        if line.startswith("["):
            finish_table()
            section = "servers" if re.match(rf"^\[\s*{_SERVERS}\s*\]", line) else "other"
            match = _TABLE.match(line)
            owned = bool(match)
            main = owned and match[1] == "]"
            if main and (found or line.startswith("[[")):
                raise ValueError("不支持重复的或数组形式的 Prune 表")
            found |= main
        elif not line or line.startswith("#"):
            out.append(raw)
            continue
        elif ((section == "root" and re.match(rf"^{_SERVERS}\s*(?:=|\.\s*{_PRUNE}\s*[.=])", line))
              or (section == "servers" and re.match(rf"^{_PRUNE}\s*[.=]", line))):
            raise ValueError("仅支持表形式的 [mcp_servers.prune]")
        if owned and not command:
            out.extend(comment + nl for comment in comments)
            continue
        key = line.partition("=")[0].strip().strip("'\"")
        if main and key in missing:
            raw = field(key) + ("  " + (nl.join(comments)) if comments else "") + nl
        out.append(raw)
    finish_table()
    if command and not found:
        if text and not text.endswith("\n"):
            out.append(nl)
        out.append("[mcp_servers.prune]" + nl)
        out.extend(field(k) + nl for k in list(missing))
    result = "".join(out)
    if tomllib:
        parsed = tomllib.loads(result)
        if not command and "prune" in parsed.get("mcp_servers", {}):
            raise ValueError("仅支持表形式的 [mcp_servers.prune]")
    return result
