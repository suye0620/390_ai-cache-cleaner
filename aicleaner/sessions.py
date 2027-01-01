"""会话索引、经授权的本地 Review 和精选计划。只有 _review 会打开聊天记录。"""
import os
import stat
from collections import Counter

from . import artifacts, engine, fsutil
from ._inventory import _checked, _discover, _permission
from .catalog import AI_PROVIDERS, SESSION_TOOLS
from .fsutil import format_size as fmt
from .scanner import disk_info
from .transcripts import read_digest, redact_text

_IMPORTANCE = {"low": "低（可优先清理）", "medium": "中（建议核对）", "high": "高（建议保留）"}


def _keys(keys):
    if not isinstance(keys, (list, tuple)) or not keys or not all(isinstance(k, str) and k.strip() for k in keys):
        raise ValueError("session_keys 必须是非空会话键列表")
    return list(dict.fromkeys(keys))


def _select(tools, current, age, size, limit, keys=None, include_errors=True):
    from . import agent

    agent._natural(age, "min_age_days")
    agent._natural(limit, "limit")
    threshold = agent.parse_size(size)
    if type(include_errors) is not bool:
        raise ValueError("include_permission_errors 必须是布尔值")
    selected = None if keys is None else set(_keys(keys))
    items = _discover(tools, current)
    if selected is not None:
        missing = selected - {s.row["key"] for s in items}
        if missing and not any(s.row["access"] != "ok" for s in items):
            raise ValueError("会话键不存在或与工具筛选不符，请重新列出会话")
        items = [s for s in items if s.row["key"] in selected or (missing and s.row["access"] != "ok")]
    good = [s for s in items if s.row["access"] == "ok" and s.row["age_days"] >= age
            and s.row["total_bytes"] >= threshold]
    good.sort(key=lambda s: (-s.row["intermediate_bytes"], -s.row["total_bytes"], s.row["key"]))
    errors = [s for s in items if s.row["access"] != "ok"] if include_errors else []
    return good[:limit or None] + errors, max(0, len(good) - limit) if limit else 0


def _action(row, review=False):
    from .agent import _command

    if row["access"] != "ok":
        return dict(id="grant_permission", key=row["key"], message=row["grant_hint"])
    args = "--sessions --session-key " + row["key"]  # 键的可变部分已百分号编码
    if not review and row["has_transcript"]:
        return dict(id="review_session_transcripts", key=row["key"],
                    message="仅在同意读取后 Review", review_command=_command(args + " --review --read-transcripts"))
    rec = row.get("recommendation", "clean_intermediates")
    if rec == "keep" or (rec != "clean_all" and not row["intermediates"]):
        return None
    scope = "all" if rec == "clean_all" else "intermediates"
    return dict(id="plan_session_clean", key=row["key"], scope=scope, requires_confirmation=True,
                message="高风险：包含聊天记录，仅在明确要求时预览" if scope == "all" else "仅预览中间产物",
                plan_command=_command(args + " --save-plan --scope " + scope))


def _envelope(items, omitted, *, review=False, pending=None):
    from .agent import SCHEMA_VERSION, _display

    rows = [s.row for s in items]
    denied = [r for r in rows if r["access"] != "ok"]
    summary = dict(returned_sessions=len(rows), omitted_sessions=omitted, permission_required=len(denied))
    for role in ("total", "intermediate", "deliverable", "transcript"):
        size = sum(r[role + "_bytes"] for r in rows)
        summary[role + "_bytes"] = size
        summary[role + "_human"] = fmt(size)
    result = dict(schema_version=SCHEMA_VERSION, action="session_review" if review else "sessions",
                  status="consent_required" if pending else "ok", sessions=rows, summary=summary,
                  permission_required_items=denied, recommended_actions=[])
    title = "会话重要性评估" if review else "全部会话产物（未读聊天正文）"
    lines = ["## " + title, f"列出 {len(rows)} 项，中间产物 {summary['intermediate_human']}，"
             f"总计 {summary['total_human']}；省略 {omitted} 项。"]
    if review:
        summary["by_importance"] = dict(Counter(r["importance"] for r in rows if "importance" in r))
        summary["by_recommendation"] = dict(Counter(r["recommendation"] for r in rows if "recommendation" in r))
    if pending:
        prompt = (f"是否授权只读解析以下 {len(pending)} 个其他会话的本地聊天记录？"
                  "输出前会脱敏常见密钥和密码。授权仅限本次 Review，不代表同意清理。")
        result.update(pending_consent_sessions=pending, consent_prompt=prompt)
        lines.extend(["", prompt, "同意后才可添加 --read-transcripts。"])
    lines += ["", "| 工具 / 会话键 | 中间产物 / 总量 | 未活动 | 权限或评估 |",
              "| --- | ---: | ---: | --- |"]
    details = []
    for r in rows:
        key = _display(r["key"])
        if r["access"] != "ok":
            state = "无系统权限：" + _display(r["permission_reason"] + "；" + r["grant_hint"])
        elif "importance" in r:
            r["importance_label"] = _IMPORTANCE[r["importance"]]
            ai = r.get("ai_review", {})
            tag = f"[AI·{_display(ai['model'] or ai['provider'])}]" if r["scoring_source"] == "ai" else "[规则初筛]"
            state = tag + " " + r["importance_label"] + " " + _display("；".join(r["reasons"]))
            digest = r["digest"]
            details.append(f"\n- {key} · {digest['turns']} 轮 · 脱敏 {digest['redacted_count']} 处 " + r["note"])
            if ai.get("summary"):
                details.append("  - AI 摘要：" + _display(ai["summary"]))
            elif ai.get("status") == "error":
                details.append("  - " + _display(ai["error"]) + "，已回退规则初筛。")
            for name, field in (("首条需求", "first_request"), ("最近需求", "last_request"), ("最近回复", "last_reply")):
                if digest[field]:
                    details.append(f"  - {name}：{_display(digest[field])}")
        else:
            state = "需授权" if r["transcript_consent_required"] else "当前会话" if r["is_own_session"] else "无聊天记录"
            for label, entries in (("中间产物", r["intermediates"]), ("保留成果", r["deliverables"])):
                if entries:
                    names = "、".join(f"{e.get('rel_path', e['name'])} ({e['size_human']})" for e in entries)
                    details.append(f"- {key} · {label}：{_display(names)}")
        lines.append(f"| {r['tool_name']} / {key} | {r['intermediate_human']} / {r['total_human']} "
                     f"| {r['age_days']} 天 | {state} |")
        action = _action(r, review and not pending)
        if action:
            result["recommended_actions"].append(action)
    result["presentation"] = {"markdown": "\n".join(lines + details)}
    return result


def list_sessions(*, tools=None, min_age_days=0, min_size=0, limit=30, current_session=None,
                  include_permission_errors=True):
    """全程仅用文件系统元数据。受限项单列，不因大小、年龄或分页被隐藏。"""
    items, omitted = _select(tools, current_session, min_age_days, min_size, limit,
                             include_errors=include_permission_errors)
    return _envelope(items, omitted)


def _score(row):
    d = row["digest"]
    age, turns = row["age_days"], d["turns"]
    docs = len(row["deliverables"])
    ratio = round(100 * row["intermediate_bytes"] / max(1, row["total_bytes"]))
    reasons = [f"{age} 天未活动，识别到 {turns} 轮需求、{d['tool_calls']} 次工具调用，{docs} 项最终成果"]
    keep = [reason for applies, reason in (
        (row["is_own_session"], "当前会话"), (age <= 3 and docs, "近 3 天活跃且有最终成果"),
        (docs >= 2, "有多份最终成果"), (turns >= 10, "多轮工作记录")) if applies]
    if keep:
        importance, rec = "high", "keep"
        reasons.append("、".join(keep) + "，建议保留")
    elif age >= 30 and not docs and 0 < turns <= 2 and not d["truncated"] and not row["note"]:
        importance, rec = "low", "clean_intermediates" if row["intermediates"] else "clean_all"
        reasons.append("仅少量短对话且无最终成果；清理聊天记录仍须单独确认")
    else:
        importance = "low" if ratio >= 80 and age >= 14 and not docs else "medium"
        rec = "clean_intermediates" if row["intermediates"] and age >= 3 else "keep"
        reasons.append("请先核对会话用途和留存需要")
    if rec == "clean_intermediates":
        reasons.append(f"中间产物占 {ratio}%，可仅清理中间产物，保留聊天记录和最终成果")
    row.update(importance=importance, recommendation=rec, reasons=reasons, scoring_source="heuristic",
               heuristic_importance=importance, heuristic_recommendation=rec)


def _review(item, max_chars, sensitive_values=()):
    row = item.row
    digest = dict(first_request="", last_request="", last_reply="", turns=0, tool_calls=0,
                  redacted_count=0, truncated=False)
    note = "无聊天记录，仅按成果名称、时间和大小评估"
    if item.transcripts and row["access"] == "ok":
        rel, entry = item.transcripts[0]
        try:
            if artifacts._stamp(_checked(entry.path)) != entry.stamp:
                raise ValueError("记录已变化")
            flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(os.open(entry.path, flags), "rb") as stream:
                if os.name == "nt":
                    # Windows 的 fstat 和 lstat 对 ctime 和执行权限位的处理可能不同。
                    fst = os.fstat(stream.fileno())
                    dev, ino, _, size, mtime_ns, _ = entry.stamp
                    changed = (not stat.S_ISREG(fst.st_mode)
                               or (fst.st_dev, fst.st_ino, fst.st_size, fst.st_mtime_ns) != (dev, ino, size, mtime_ns))
                else:
                    changed = artifacts._stamp(os.fstat(stream.fileno())) != entry.stamp
                if changed:
                    raise ValueError("记录已变化")
                digest, note = read_digest(stream, os.path.basename(rel), max_chars, sensitive_values=sensitive_values)
        except PermissionError:
            item.denied(entry.path)
        except (OSError, ValueError, RecursionError):
            note = "记录已变化或无法解析，仅按元数据评估，请刷新后重试"
    if row["access"] != "ok":
        row.update(review_status="permission_required", recommendation="grant_permission", scoring_source="heuristic",
                   heuristic_importance=None, heuristic_recommendation="grant_permission",
                   reasons=[row["grant_hint"]])
        return
    digest.update(deliverables=[redact_text(i["name"], sensitive_values) for i in row["deliverables"]],
                  intermediate_names=[redact_text(i["rel_path"], sensitive_values) for i in row["intermediates"]])
    row.update(digest=digest, note=note, review_status="metadata_only" if note and not digest["turns"] else "ok")
    _score(row)


def review_sessions(*, session_keys=None, tools=None, min_age_days=0, limit=15, consent_read_transcripts=False,
                    current_session=None, max_excerpt_chars=240, min_size=0, ai_provider=None, ai_model=None,
                    ai_base_url=None, ai_api_key=None, consent_send_to_ai=False):
    from .agent import _display, _natural

    if type(consent_read_transcripts) is not bool:
        raise ValueError("consent_read_transcripts 必须是布尔值")
    if type(consent_send_to_ai) is not bool:
        raise ValueError("consent_send_to_ai 必须是布尔值")
    if ai_provider is not None and ai_provider not in AI_PROVIDERS:
        raise ValueError("ai_provider 无效")
    _natural(max_excerpt_chars, "max_excerpt_chars")
    items, omitted = _select(tools, current_session, min_age_days, min_size, limit, session_keys)
    pending = []
    if not consent_read_transcripts:
        pending = [s.row for s in items if not s.row["is_own_session"] and s.row["access"] == "ok"]
    target = None
    if not pending and ai_provider not in (None, "none"):
        from . import ai_review
        target = ai_review.resolve_target(ai_provider, ai_model, ai_base_url, ai_api_key)
    sensitive_values = ai_review.sensitive_values(target.api_key) if target else ()
    # 整批闸门：混合请求在确认前连当前会话也不打开。
    for item in items:
        if pending and item.row["access"] == "ok":
            item.row["review_status"] = "deferred" if item.row["is_own_session"] else "consent_required"
        else:
            _review(item, max_excerpt_chars, sensitive_values)
    rows = [item.row for item in items if item.row["access"] == "ok"]
    stats = ai_review.evaluate_sessions(rows, target) if target and consent_send_to_ai else None
    result = _envelope(items, omitted, review=True, pending=pending)
    if stats:
        result["summary"]["ai_review"] = stats
    elif target:
        info = target.descriptor()
        locality = "本地离线" if target.locality == "local" else "外部接口"
        prompt = (f"是否授权将以下 {len(rows)} 个会话的已脱敏摘要发送给 {target.label} "
                  f"{target.model}（{locality}：{info['base_url_or_cmd']}）进行语义重要性评估？"
                  "绝不发送原始未脱敏聊天记录、密钥或本机绝对路径。")
        result.update(status="ai_consent_required", ai_target=info, ai_consent_prompt=prompt)
        hint = "明确同意后才可添加 --ai-consent-send。"
        if ai_provider == "auto":
            hint += f"重试请用 --ai-provider {target.provider} 并指定上述模型，以固定授权目标。"
        result["presentation"]["markdown"] = _display(prompt) + "\n" + hint + "\n\n" + result["presentation"]["markdown"]
    return result


def permission_response(exc):
    hint = str(exc) if str(exc).startswith("permission_required：") else "请向用户申请目录权限后重试。"
    return dict(status="permission_required", error=hint, grant_hint=hint, message=hint)


def create_session_plan(session_keys, *, scope="intermediates", mode=None, ttl_sec=1800, current_session=None):
    from . import agent

    if scope not in ("intermediates", "all"):
        raise ValueError("scope 仅支持 intermediates/all")
    policy = agent.plan_policy(kind="session", scope=scope, mode=mode)
    keys = _keys(session_keys)
    agent._natural(ttl_sec, "ttl_sec")
    found = {s.row["key"]: s for s in _discover(current_session=current_session, target_keys=set(keys))}
    guard = engine._TargetGuard()
    rows = []
    for key in keys:
        item = found.get(key)
        if item is None:
            tool = key.partition(":")[0]
            item = next((s for s in found.values() if s.row["tool"] == tool and s.row["access"] != "ok"), None)
            if item is None:
                raise ValueError("会话键不在当前清单中，请重新扫描")
        row = item.row
        if row["access"] != "ok":
            raise PermissionError("permission_required：" + row["permission_reason"] + "。" + row["grant_hint"])
        targets = item.selected(scope)
        if not targets:
            raise ValueError("所选会话在该范围内没有可清理目标，请重新核对")
        for entry in targets:
            entry.check(guard)
        size = sum(t.size for t in targets)
        rows.append(dict(key=key, tool=row["tool"], fingerprint=row["fingerprint"], size_bytes=size,
                         size_human=fmt(size), count=len(targets), intermediates=row["intermediates"],
                         transcript_paths=row["transcript_paths"] if scope == "all" else []))
    running = agent.check_running_tools({r["tool"] for r in rows})
    trash = disk_info()["trash_name"]
    warnings = ["高风险：含聊天记录，仍保留成果和受保护内容。" if scope == "all"
                else "仅清理中间产物，保留聊天记录和最终成果。"]
    if running:
        warnings.append("请先退出：" + "、".join(t["name"] for t in running))
    warnings.append("永久删除，无法撤销！" if not policy["reversible"] else f"移入{trash}，清空后才释放空间。")
    total = sum(r["size_bytes"] for r in rows)
    summary = dict(size_bytes=total, size_human=fmt(total), target_count=sum(r["count"] for r in rows),
                   session_count=len(rows), running_tools=running, blocked=0)
    lines = [f"## 会话清理预览 · {len(rows)} 个会话 / {fmt(total)}", agent.policy_text(policy), *warnings]
    for r in rows:
        names = [i["rel_path"] for i in r["intermediates"]] + r["transcript_paths"]
        lines.append(f"- {agent._display(r['key'])} · {r['size_human']}：" + agent._display("、".join(names)))
    lines.append("请核对范围、目标和模式，是否确认执行？")
    envelope = dict(schema_version=agent.SCHEMA_VERSION, action="plan", plan_type="session", dry_run=True,
                    scope=scope, **policy, session_keys=keys, summary=summary, items=rows, warnings=warnings,
                    trash_name=trash, presentation={"markdown": "\n".join(lines)})
    expected = {r["key"]: {k: r[k] for k in ("tool", "fingerprint", "count")} for r in rows}
    return agent._save_plan(envelope, dict(plan_type="session", expected=expected, scope=scope), ttl_sec)


def revalidate(body):
    tools = {r["tool"] for r in body["expected"].values()}
    return {s.row["key"]: s for s in _discover(tools, target_keys=body["expected"])
            if s.row["key"] in body["expected"] or s.row["access"] != "ok"}


class _SessionResult(fsutil.Result):
    """回收站操作会把 OSError 交给 Result.error；保留显式授权状态。"""

    def __init__(self):
        super().__init__()
        self.permission = {}

    def error(self, path, exc):
        if isinstance(exc, PermissionError):
            self.permission = _permission(path)
        super().error(path, exc)


def execute(body, current):
    """只使用重扫所得的目标。整会话身份变化时拒绝扩张，逐项目标在操作前再检查。"""
    mode, items, guard = body["mode"], [], engine._TargetGuard()
    for key, expected in body["expected"].items():
        item = current.get(key)
        res, blocked = _SessionResult(), 0
        row = dict(id=key, key=key)
        if (not item or item.row["access"] != "ok" or item.row["fingerprint"] != expected["fingerprint"]
                or len(item.selected(body["scope"])) != expected["count"]):
            blocked = expected["count"]
            if not item:
                item = next((s for s in current.values() if s.row["tool"] == expected["tool"]
                             and s.row["access"] != "ok"), None)
            if item and item.row["access"] != "ok":
                row.update({k: item.row[k] for k in ("access", "permission_reason", "grant_hint")})
        else:
            for entry in item.selected(body["scope"]):
                try:
                    entry.check(guard)
                except PermissionError:
                    row.update(_permission(entry.path))
                    blocked += 1
                    continue
                except (ValueError, OSError):
                    blocked += 1
                    continue
                try:
                    if mode == "recycle":
                        fsutil.recycle([(entry.path, entry.size)], res)
                    else:
                        entry.delete(guard, res)
                except OSError as exc:
                    res.error(entry.path, exc)
                except ValueError:
                    blocked += 1
            row.update(res.permission)
        items.append(dict(row, freed=res.freed, removed=res.removed, failed=res.failed,
                          blocked=blocked, errors=res.errors))
    return dict(mode=mode, items=items, freed=sum(i["freed"] for i in items),
                failed=sum(i["failed"] for i in items))
