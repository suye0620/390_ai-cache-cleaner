"""本地 HTTP 服务：提供界面和 JSON 接口，只监听 127.0.0.1，并用随机令牌防止其他网页调用。"""
import html
import json
import mimetypes
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote

from . import APP_NAME, REPORT_TITLE, engine, fsutil, paths, runtime_cache, scan_units
from .paths import _resource_root, web_dir
from .cleaner import Cleaner
from .rules import RULE_MAP
from .scanner import Scanner

_UI_RECORD = "ui-server.json"
_LOOPBACK = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/")


def running_ui_url():
    """Only reuse a live Prune server. Never follow redirects or use HTTP proxies."""
    record = runtime_cache.read_json(_UI_RECORD) or {}
    url, pid = record.get("url"), record.get("pid")
    match = _LOOPBACK.fullmatch(url) if isinstance(url, str) else None
    if not match or int(match[1]) > 65535 or type(pid) is not int or pid <= 0:
        return None
    conn = HTTPConnection("127.0.0.1", int(match[1]), timeout=0.3)
    try:
        conn.request("GET", "/", headers={"Host": f"127.0.0.1:{match[1]}"})
        with conn.getresponse() as response:
            if response.status == 200 and response.getheader("Server", "").partition(" ")[0] == APP_NAME:
                return url
    except (OSError, HTTPException):
        pass
    finally:
        conn.close()
    return None


def _spawn_ui(port):
    """Wait for the child's bound loopback URL, never share the caller's pipes."""
    command = runtime_cache.cli_command() + ["--serve", "--port", str(port)]
    options = runtime_cache.detached_options()
    options["env"]["PRUNE_UI_CHILD"] = "1"
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, **options)
    ready = queue.Queue()

    def handshake():
        with proc.stdout:
            ready.put(proc.stdout.readline(512))
        proc.wait()  # Reap the detached child if the host outlives it.

    threading.Thread(target=handshake, daemon=True).start()
    try:
        line = ready.get(timeout=8)
    except queue.Empty:
        line = b""
    match = _LOOPBACK.fullmatch(line.strip().decode("ascii", "replace"))
    if not match or int(match[1]) > 65535 or (port and int(match[1]) != port):
        if proc.poll() is None:
            proc.kill()
        raise OSError("Prune 本地服务启动失败")
    return match[0]


def open_ui(port=0, *, spawn=None):
    """Return (URL, browser opened); serialize cold starts across launchers."""
    url = running_ui_url()
    if not url:
        with runtime_cache.locked("ui-launch.lock", timeout=9) as lock:
            url = running_ui_url()
            if not url:
                if lock is None:
                    raise OSError("无法锁定 Prune 本地服务启动文件")
                url = (spawn or _spawn_ui)(port)
    try:
        opened = bool(webbrowser.open(url))
    except (OSError, webbrowser.Error):
        opened = False
    return url, opened


def asset_file(name):
    """Only serve the public UI files, regardless of the bundle layout."""
    if name not in ("mark.svg", "app.css", "app.js", "tokens.css", "index.html"):
        return None
    root = os.path.join(_resource_root(), "assets") if name == "mark.svg" else web_dir()
    full = os.path.join(root, name)
    if os.path.isfile(full) and paths.is_within(os.path.realpath(full), os.path.realpath(root)):
        return full
    return None


def _integer(value, field):
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} 必须是非负整数")
    return value


def _invalid_constant(value):
    # json.loads 默认允许 JSON 标准以外的 NaN 和 Infinity。
    raise ValueError(value)


def _requests(data, single=False):
    items = [data] if single and "items" not in data else data.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("items 必须是非空数组")
    requests, seen = [], set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError("每项必须包含字符串 id")
        rule = RULE_MAP.get(item["id"])
        if rule is None or rule.priority > 3 or rule.id in seen:
            raise ValueError("规则不存在、不可清理或重复")
        seen.add(rule.id)
        requests.append({"id": rule.id, "age": _integer(item.get("age", rule.age), "age")})
    return requests


def _web_result(result):
    if "message" in result:
        # 不向界面返回可能包含令牌的强制执行命令。
        return 409, {"error": result["message"], "status": result["status"],
                     "running_tools": result.get("running_tools", [])}
    return 200, result


def _credentials(data):
    if set(data) != {"plan_id", "confirm_token"}:
        raise ValueError("请先预览计划，确认后仅提交 plan_id 和 confirm_token")
    return data


def _artifact_request(data, planning):
    from . import artifacts

    allowed = {"directory", "min_age_days", "kinds"}
    allowed.update({"rel_paths", "mode", "fingerprints"} if planning else {"limit"})
    if data.keys() - allowed or not isinstance(data.get("directory"), str):
        raise ValueError("请指定目录，检查是否含未知参数")
    if not planning:
        return 200, artifacts.scan_artifacts(**data)

    # Web 只为显式勾选项生成计划，不得因漏传或传空而选中全部。
    selected = data.get("rel_paths")
    if not isinstance(selected, list) or not selected:
        raise ValueError("rel_paths 必须是非空数组")
    fingerprints = data.pop("fingerprints", None)
    if fingerprints is not None and not isinstance(fingerprints, dict):
        raise ValueError("fingerprints 必须是对象")
    plan = artifacts.create_artifact_plan(**data)
    if fingerprints is not None and fingerprints != {i["rel_path"]: i["fingerprint"] for i in plan["items"]}:
        return 409, {"error": "所选产物或保留版本已变化，请重新扫描"}
    return 200, plan


# Web 不接受自报当前会话、目标路径、强制放行或含聊天记录的会话计划。
_SESSION_FIELDS = {
    "/api/sessions/list": {"tools", "min_age_days", "limit", "min_size"},
    "/api/sessions/review": {"tools", "min_age_days", "limit", "session_keys",
                             "consent_read_transcripts", "max_excerpt_chars", "ai_provider", "ai_model",
                             "ai_base_url", "ai_api_key", "consent_send_to_ai"},
    "/api/sessions/plan": {"session_keys", "scope", "mode", "fingerprints"},
}


def _session_request(route, data):
    from . import sessions

    if data.keys() - _SESSION_FIELDS[route]:
        raise ValueError("未知会话参数")
    if "session_keys" in data or route.endswith("/plan"):
        keys = data.get("session_keys")
        if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k for k in keys):
            raise ValueError("session_keys 必须是非空字符串数组")
    if route.endswith("/list"):
        data.setdefault("limit", 0)
        return 200, sessions.list_sessions(**data)
    if route.endswith("/review"):
        return 200, sessions.review_sessions(**data)

    if data.get("scope", "intermediates") != "intermediates" or not isinstance(data.get("fingerprints", {}), dict):
        raise ValueError("Web 会话计划仅支持中间产物，fingerprints 必须是对象")
    fingerprints = data.pop("fingerprints", None)
    try:
        plan = sessions.create_session_plan(**data)
    except PermissionError as exc:
        return 403, sessions.permission_response(exc)
    if fingerprints is not None and fingerprints != {i["key"]: i["fingerprint"] for i in plan["items"]}:
        return 409, {"error": "所选会话已变化，请刷新后重新核对"}
    return 200, plan


def _reveal(path):
    if not os.path.lexists(path):
        return False
    directory = not fsutil.is_link(path) and os.path.isdir(path)
    if os.name == "nt":
        args = ["explorer", path] if directory else ["explorer", "/select,", path]
    elif sys.platform == "darwin":
        args = ["open", path] if directory else ["open", "-R", path]
    else:
        args = ["xdg-open", path if directory else os.path.dirname(path)]
    try:
        subprocess.Popen(args)
    except OSError:
        return False
    return True


def _markdown(result):
    def cell(value):
        return html.escape(str(value)).replace("\\", "\\\\").replace("|", "\\|").replace(
            "\r", " ").replace("\n", " ")

    tools = {t["key"]: t["name"] for t in result["tools"]}
    items = result["items"]
    total = sum(i["total"] for i in items)
    lines = [f"# {REPORT_TITLE}", "",
             f"平台：{result['disk']['platform']} · {len(items)} 项 · 合计 {fsutil.format_size(total)}（{total} 字节）",
             "", "| 工具 | 项目 | 优先级 | 文件数 | 占用 | 占用（字节） | 路径 |",
             "| --- | --- | --- | ---: | ---: | ---: | --- |"]
    for item in items:
        fields = (tools.get(item["tool"], item["tool"]), item["name"],
                  result["priorities"][str(item["priority"])]["label"],
                  item["files"], fsutil.format_size(item["total"]), item["total"], "、".join(item["paths"]))
        lines.append("| " + " | ".join(map(cell, fields)) + " |")
    return "\n".join(lines) + "\n"


class App:
    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.scanner = Scanner()
        self.cleaner = Cleaner()
        self.busy = threading.Lock()
        self.last_request = time.monotonic()
        self._stop = threading.Event()
        self.partial = None  # 仅进度接口可见；导出、打开位置和清理只用完成的快照。

    def scan_progress(self, after):
        with self.scanner.lock:
            state = dict(self.scanner.state)
            cursor = f"{state.get('scan_id', '')}:{state['done']}"
            partial = self.partial if after != cursor else None
        return {"scan": state, "cursor": cursor, "partial": partial}

    def stop_scan(self, scan_id):
        with self.scanner.lock:
            state = self.scanner.state
            if not scan_id or state.get("scan_id") != scan_id or state["phase"] != "scanning":
                return False
            self._stop.set()
            state["phase"] = "stopping"
            return True

    def _scan_all(self, units):
        scanner = self.scanner
        state = scanner.state
        tools = Scanner().refresh_processes()
        cached = (scanner.result or {}).get("items", [])
        found, issues, snapshot = [], [], None
        for done, unit in enumerate(units, 1):
            with scanner.lock:
                if state["phase"] == "stopping":
                    break
                state.update(current=unit["name"], current_en=unit["name_en"])
            try:
                data = scan_units.scan_unit(unit["id"], tool_status=tools, cancelled=self._stop.is_set)
                found.extend(data["items"])
                if data.get("permission_required"):
                    issues.append({**unit, "permission_required": True, "grant_hint": data["grant_hint"]})
                snapshot = {k: data[k] for k in ("home", "disk", "priorities", "categories")}
            except PermissionError:
                issues.append({**unit, "permission_required": True, "grant_hint": scan_units.GRANT_HINT})
            except Exception as exc:  # 一个工具失败时，继续其余工具。
                if self._stop.is_set():
                    break
                issues.append({**unit, "error": str(exc) or type(exc).__name__})
            cached = [i for i in cached if i["tool"] != unit["id"]]
            with scanner.lock:
                state.update(done=done, bytes=sum(i["total"] for i in found), issues=list(issues),
                             cached_at=scanner.result["scanned_at"] if cached else None)
                if snapshot:
                    self.partial = dict(snapshot, tools=tools, elapsed=round(time.time() - state["started"], 1),
                                        items=sorted(found + cached, key=lambda i: -i["total"]))

        with scanner.lock:
            state.update(current="", current_en="", cached_at=None)
            if state["phase"] == "stopping":
                state["phase"] = "cancelled"
            elif snapshot is None:
                state["phase"] = "failed"
            else:
                now = time.time()
                scanner.items = {i["id"]: i for i in found}
                scanner.covered.clear()
                scanner.result = dict(snapshot, tools=tools, items=sorted(found, key=lambda i: -i["total"]),
                                      scanned_at=now, elapsed=round(now - state["started"], 1))
                state["phase"] = "done"
            self.partial = None

    def _reset_scan(self):
        with self.scanner.lock:
            self.scanner.state = {"phase": "idle", "done": 0, "total": 0, "current": "", "started": 0}

    def start_scan(self, ids=None):
        units = scan_units.plan() if ids is None else None
        if not self.busy.acquire(blocking=False):
            return False
        if ids is None:
            with self.scanner.lock:
                self._stop.clear()
                self.scanner.state = {"phase": "scanning", "scan_id": secrets.token_hex(8),
                                      "done": 0, "total": len(units), "current": "", "started": time.time()}
        else:
            self._reset_scan()

        def job():
            try:
                if ids is None:
                    self._scan_all(units)
                else:
                    self.scanner.scan(ids)
            except Exception as exc:
                with self.scanner.lock:
                    self.partial = None
                    self.scanner.state.update(phase="failed", error=str(exc))
            finally:
                self.busy.release()
        threading.Thread(target=job, daemon=True).start()
        return True

    def start_clean(self, data):
        from . import agent

        if not self.busy.acquire(blocking=False):
            return 409, {"error": "正在扫描或清理"}

        def job():
            try:
                report = self.cleaner.run(requests, mode)
                self.scanner.scan([r["id"] for r in report])  # 清理后只重扫这些项
            finally:
                self.busy.release()
        started = False
        try:
            if "items" in data:  # 兼容旧版仅 P1 的单次确认请求。
                if data.keys() - {"items", "mode"}:
                    raise ValueError("未知清理参数")
                requests, mode = _requests(data), data.get("mode")
                blocked = agent.check_direct(requests)
                if blocked:
                    return _web_result(blocked)
            else:
                body = agent.claim_plan(**_credentials(data), expected_type="cache")
                if "status" in body:
                    return _web_result(body)
                requests, mode = body["requests"], body["mode"]
            self._reset_scan()
            threading.Thread(target=job, daemon=True).start()
            started = True
            return 200, {"ok": True}
        finally:
            if not started:
                self.busy.release()


def make_handler(app, port_ref):
    class Handler(BaseHTTPRequestHandler):
        server_version = APP_NAME

        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8", filename=None):
            if code == 200:
                app.last_request = time.monotonic()
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8", "backslashreplace")
            elif isinstance(body, str):
                body = body.encode("utf-8", "replace")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy",
                                 "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                 "img-src 'self' data:; object-src 'none'; base-uri 'none'; "
                                 "frame-ancestors 'none'; form-action 'none'")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self):
            host = (self.headers.get("Host") or "").lower()
            return host in (f"127.0.0.1:{port_ref[0]}", f"localhost:{port_ref[0]}")

        def _auth_ok(self):
            token = self.headers.get("X-Token", "")
            return token.isascii() and secrets.compare_digest(token, app.token)

        def _json(self):
            lengths = self.headers.get_all("Content-Length", ["0"])
            raw = lengths[0].strip()
            if (self.headers.get("Transfer-Encoding") is not None or len(lengths) != 1
                    or not raw.isascii() or not raw.isdecimal() or len(raw) > 10):
                raise ValueError("Content-Length 无效")
            n = int(raw)
            if n > 1_000_000:
                raise ValueError("Content-Length 超过 1000000 字节")
            if not n:
                return {}
            try:
                self.connection.settimeout(5)
                body = self.rfile.read(n)
            except TimeoutError:
                raise ValueError("读取请求体超时") from None
            if len(body) != n:
                raise ValueError("Content-Length 与请求体长度不符")
            try:
                data = json.loads(body.decode("utf-8"), parse_constant=_invalid_constant)
            except (ValueError, RecursionError):
                raise ValueError("JSON 格式无效") from None
            if not isinstance(data, dict):
                raise ValueError("请求体必须是 JSON 对象")
            return data

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "forbidden"})
            route, _, query = self.path.partition("?")
            if route in ("/", "/index.html"):
                with open(os.path.join(web_dir(), "index.html"), encoding="utf-8") as f:
                    html = f.read().replace("__TOKEN__", app.token)
                return self._send(200, html, "text/html; charset=utf-8")
            if route.startswith("/assets/"):
                full = asset_file(unquote(route[len("/assets/"):]))
                if not full:
                    return self._send(404, {"error": "not found"})
                ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype.endswith("javascript"):
                    ctype += "; charset=utf-8"
                with open(full, "rb") as f:
                    return self._send(200, f.read(), ctype)
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            if route == "/api/sessions/ai-backends":
                from . import ai_review
                return self._send(200, ai_review.detect_backends())
            if route == "/api/status":
                return self._send(200, {"scan": app.scanner.status(), "clean": app.cleaner.status(),
                                        "busy": app.busy.locked()})
            if route == "/api/scan/progress":
                after = parse_qs(query).get("after", [""])[0]
                return self._send(200, {"busy": app.busy.locked(), **app.scan_progress(after),
                                        "clean": app.cleaner.status()})
            if route == "/api/result":
                return self._send(200, app.scanner.result or {})
            if route == "/api/export":
                fmt = parse_qs(query, keep_blank_values=True).get("format", ["json"])
                if fmt not in (["json"], ["md"]):
                    return self._send(400, {"error": "format 必须是 json 或 md"})
                result = app.scanner.result
                if result is None:
                    return self._send(409, {"error": "请先完成扫描"})
                if fmt == ["md"]:
                    return self._send(200, _markdown(result), "text/markdown; charset=utf-8", "prune-report.md")
                return self._send(200, result, filename="prune-report.json")
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok() or not self._auth_ok():
                return self._send(403, {"error": "forbidden"})
            route = self.path.split("?", 1)[0]
            try:
                data = self._json()
                if "mode" in data and data["mode"] not in ("recycle", "delete"):
                    raise ValueError("mode 必须是 recycle 或 delete")
                if route in ("/api/preview", "/api/plan"):
                    items = _requests(data, single=route == "/api/preview")
                if route == "/api/clean":
                    return self._send(*app.start_clean(data))
                if route == "/api/reveal":
                    if not isinstance(data.get("id"), str):
                        raise ValueError("id 必须是字符串")
                    idx = _integer(data.get("index", 0), "index")
            except ValueError as exc:
                return self._send(400, {"error": str(exc)})
            if route == "/api/scan":
                return self._send(200, {"ok": app.start_scan()})
            if route == "/api/scan/stop":
                return self._send(200, {"ok": app.stop_scan(data.get("scan_id"))})
            if route == "/api/processes":
                return self._send(200, {"tools": app.scanner.refresh_processes()})
            if route == "/api/sessions/review":
                if data.get("consent_read_transcripts") is not True:
                    prompt = "是否授权只读解析所选会话的本地聊天记录，并自动脱敏密钥？"
                    return self._send(403, {"status": "consent_required", "error": prompt, "consent_prompt": prompt})
                if data.get("ai_provider") not in (None, "none") and data.get("consent_send_to_ai") is not True:
                    prompt = "是否授权将所选会话的已脱敏摘要发送给所选 AI 进行语义评审？此操作可能使用外部接口。"
                    return self._send(403, {"status": "ai_consent_required", "error": prompt,
                                            "ai_consent_prompt": prompt})
            if (route in ("/api/preview", "/api/plan", "/api/artifacts/scan", "/api/artifacts/plan",
                          "/api/artifacts/clean", "/api/sessions/clean") or route in _SESSION_FIELDS):
                if not app.busy.acquire(blocking=False):
                    return self._send(409, {"error": "正在扫描或清理"})
                try:
                    from . import agent
                    if route == "/api/preview":
                        status, result = 200, engine.preview_many(items)
                        result.update(agent.cache_policy(items, data.get("mode")))
                    elif route == "/api/plan":
                        status, result = 200, agent.create_plan(items, data.get("mode"))
                    elif route.endswith("/clean"):
                        session = route == "/api/sessions/clean"
                        status, result = _web_result(agent.apply_plan(
                            **_credentials(data), expected_type="session" if session else "artifact",
                            expected_scope="intermediates" if session else None))
                    elif route in _SESSION_FIELDS:
                        status, result = _session_request(route, data)
                    else:
                        status, result = _artifact_request(data, planning=route.endswith("/plan"))
                except (ValueError, OSError) as exc:
                    status, result = 400, {"error": str(exc)}
                finally:
                    app.busy.release()
                return self._send(status, result)
            if route == "/api/reveal":
                ps = app.scanner.path_of(data["id"])
                return self._send(200, {"ok": idx < len(ps) and _reveal(ps[idx])})
            return self._send(404, {"error": "not found"})

    return Handler


class _UiServer(ThreadingHTTPServer):
    record = None

    def server_close(self):
        super().server_close()
        if self.record:
            runtime_cache.remove_json(_UI_RECORD, self.record)
            self.record = None


def serve(port=0):
    app = App()
    port_ref = [port]
    httpd = _UiServer(("127.0.0.1", port), make_handler(app, port_ref))
    port_ref[0] = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port_ref[0]}/"
    record = {"url": url, "pid": os.getpid()}
    if runtime_cache.write_json(_UI_RECORD, record):
        httpd.record = record
    return app, httpd, url


__all__ = ["serve", "App", "paths", "web_dir", "asset_file", "running_ui_url", "open_ui"]
