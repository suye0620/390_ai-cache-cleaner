"""Prune's embedded MCP App. No Web server, remote resources or JS dependencies."""
import os
from pathlib import Path

from . import __version__
from .catalog import UI_MIME, UI_URI
from .paths import web_dir

def render_mcp_app_html():
    """Inline the same theme tokens as the browser UI; re-read development overrides."""
    override = os.getenv("PRUNE_MCP_APP_HTML")
    if override:
        if override.lstrip().startswith("<"):
            return override
        return Path(override).expanduser().read_text(encoding="utf-8")
    tokens = Path(web_dir(), "tokens.css").read_text(encoding="utf-8")
    return _DOCUMENT.replace("/* tokens */", tokens).replace("__VERSION__", __version__)


_DOCUMENT = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prune · Visual Space Map</title>
<style>
/* tokens */
:root {
  --paper:var(--color-background-primary,var(--bg));
  --sheet:var(--color-background-secondary,var(--panel));
  --ink:var(--color-text-primary,var(--text));
  --dim:var(--color-text-secondary,var(--text-2));
  --accent:var(--color-text-info,var(--primary));
  --hair:1px solid var(--color-border-tertiary,var(--line-strong));
  --code:var(--font-mono,var(--mono));
}
body {padding:10px; background:var(--paper); color:var(--ink); font-family:var(--font-sans,var(--font))}
fieldset {width:100%; min-inline-size:0; margin:0; padding:0; border:0}
header, nav, footer, .row, .row button {display:flex; align-items:center; gap:6px}
header, nav, footer {flex-wrap:wrap}
header b, code, nav, #stats, .size, .branch, #map, #status {font-family:var(--code)}
header b {letter-spacing:.08em; font-size:15px}
header b::before {content:"▙ "; color:var(--accent)}
#status, .note, .branch {font-size:12px; color:var(--dim); overflow-wrap:anywhere}
#status[aria-busy=true] {color:var(--accent)}
#status[data-error=true] {color:var(--danger)}
#refresh, #stop {margin-left:auto}
#stop {color:var(--ink); border-color:var(--accent)}
#badge {background:var(--sheet); padding:3px 6px; border-radius:3px}
#progress {margin-top:7px; font:12px/1.6 var(--code); color:var(--dim)}
#measurement {display:flex; align-items:baseline; gap:9px}
#step {flex:1; color:var(--ink); overflow-wrap:anywhere}
#percent {color:var(--accent); font-weight:600}
#track {position:relative; height:5px; background:color-mix(in oklab,var(--dim) 18%,transparent);
  margin-top:5px; overflow:hidden; border-radius:4px}
#bar {width:0; height:100%; border-radius:inherit; background:var(--accent); transition:width .18s ease-out}
#track.wait::after {content:""; position:absolute; inset:0; background:var(--accent); width:34%;
  transform:translateX(-110%); animation:loading .2s linear}
#track.fallback::after {animation:loading 1.4s linear infinite}
@keyframes loading {to {transform:translateX(310%)}}
@media (prefers-reduced-motion: reduce) {
  #track.wait::after {transform:none; width:100%; background:repeating-linear-gradient(120deg,var(--accent) 0 4px,transparent 4px 10px)}
}
#issues {color:var(--p2); font-size:12px; max-height:84px; overflow:auto}
#issues div {margin-top:5px}
#map.skeleton {display:grid; grid-template-columns:45fr 30fr 25fr; grid-template-rows:3fr 2fr;
  gap:3px; background:var(--paper)}
.skeleton i {background:color-mix(in oklab,var(--dim) 9%,var(--sheet)); border:var(--hair)}
.skeleton i:first-child {grid-row:span 2}
#explorer :is(#map,.row) button:disabled {opacity:1}
#explorer :is(#map,.row) button.cached {opacity:.55}
#map button.cached b {color:var(--ink)}
#scopes {display:flex; flex-wrap:wrap; gap:5px; margin-top:10px}
#scopes div {flex:1 1 124px; padding:7px 9px; background:var(--sheet); border-left:2px solid var(--accent)}
#scopes small {display:block; color:var(--dim); font-size:11px}
#scopes b {font:600 14px var(--code); overflow-wrap:anywhere}
header button, nav button, footer button, #close {border:var(--hair); padding:4px 8px; background:var(--sheet)}
button:enabled:hover, button[aria-pressed=true] {color:var(--accent); border-color:currentColor}
button:focus-visible {outline-offset:-2px}
#stats {display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); margin:10px 0; border-block:var(--hair)}
#stats div {padding:8px 4px; font-size:11px; color:var(--tone,var(--dim))}
#stats b {display:block; color:var(--ink); font-size:clamp(12px,2.4vw,16px); overflow-wrap:anywhere}
nav {font-size:12px}
#map {position:relative; height:clamp(150px,34vw,212px); overflow:hidden; background:var(--sheet)}
#map button {container-type:size; position:absolute; overflow:hidden; white-space:nowrap; text-align:left; border-radius:0;
  background:color-mix(in oklab,var(--tone) 18%,var(--sheet)); box-shadow:inset 0 0 0 1px var(--paper)}
#map button:is(:hover,:focus-visible) {outline:2px solid var(--tone); outline-offset:-2px; color:var(--ink)}
#map span, #map b {display:block; margin-inline:7px; overflow:hidden; text-overflow:ellipsis}
#map b, .priority {font:600 12px var(--code); color:var(--tone)}
@container (max-width:38px) or (max-height:22px) {
  #map b {display:none}
}
@container (max-width:62px) or (max-height:43px) {
  #map span {display:none}
}
@container (max-height:64px) {
  #map span:last-child {display:none}
}
#caption {margin:6px 0}
#list {max-height:172px; overflow:auto}
#list.expanded {max-height:360px}
.row {border-bottom:var(--hair); padding:3px 1px}
.row button {flex:1; text-align:left; min-height:26px}
.row button .name {overflow:hidden; white-space:nowrap; text-overflow:ellipsis}
.row .size {margin-left:auto; flex:none}
.branch {white-space:pre}
.group {padding:5px 0 0; font-weight:600}
#detail, #plan, #url {background:var(--sheet); border:var(--hair); padding:9px; margin:8px 0; overflow-wrap:anywhere}
#detail, #plan {max-height:260px; overflow:auto}
#policy {display:block; margin-top:8px; font-size:12px}
#planMode {background:var(--sheet); border:var(--hair); padding:3px}
#plan .risk {display:inline-block; padding:2px 6px; margin-bottom:4px; border:1px solid; border-radius:3px}
#plan .low {color:var(--p1)}
#plan .medium {color:var(--p2)}
#plan .high, #plan .delete {color:var(--danger)}
#close {float:right}
#ages {display:flex; flex-wrap:wrap; gap:3px; margin-block:6px}
#ages span {border:var(--hair); padding:2px 4px; font:11px var(--code)}
code {display:block; white-space:pre-wrap; user-select:all; font-size:12px}
article {border-bottom:var(--hair); padding-block:6px; overflow-wrap:anywhere}
footer {margin-top:8px}
footer button {flex:1; font-size:12px}
footer small {display:block; font-size:11px}
#draft:enabled {border-color:var(--accent); color:var(--accent)}
@media(max-width:375px) {
  #stats {grid-template-columns:1fr 1fr}
  nav {gap:3px}
  nav button {padding:4px}
}
</style>
</head>
<body>
<fieldset id="controls" disabled>
  <header>
    <b>PRUNE</b><span role="status" id="status">正在连接…</span>
    <span id="badge" class="note" hidden></span>
    <button id="stop" hidden>停止</button>
    <button id="refresh">↻ 重新扫描</button>
  </header>
  <section id="progress">
    <div id="measurement">
      <span id="step">正在准备扫描…</span><span id="percent"></span><span id="elapsed">0.0 s</span>
    </div>
    <div id="track" role="progressbar" aria-labelledby="step" class="wait" aria-valuemin="0" aria-valuemax="100">
      <div id="bar"></div>
    </div>
  </section>
  <div id="issues" aria-live="polite"></div>
  <fieldset id="explorer">
  <section id="scopes" aria-label="实时空间占用" aria-live="polite"></section>
  <section id="stats" aria-label="总占用及各优先级可清理量">
    <div>Total<b>···</b></div>
    <div style="--tone:var(--p1)">P1 Safe<b>···</b></div>
    <div style="--tone:var(--p2)">P2 Advised<b>···</b></div>
    <div style="--tone:var(--p3)">P3 Cautious<b>···</b></div>
  </section>
  <nav aria-label="视图">
    <button id="block" aria-pressed="true">▓ BLOCK</button>
    <button id="ascii">├ ASCII</button>
    <button id="sessions">Sessions</button>
    <button id="ai_backends">AI Backends</button>
    <button id="artifacts" hidden>Artifacts</button>
  </nav>
  <div id="caption" class="note">等待扫描结果…</div>
  <div id="map" class="skeleton" aria-label="按总占用排列的方块图">
    <i></i><i></i><i></i><i></i><i></i>
  </div>
  <section id="detail" aria-live="polite" hidden>
    <button id="close" aria-label="关闭详情">×</button>
    <div id="info"></div>
  </section>
  <section id="list"></section>
  <label id="policy" hidden>预览方式
    <select id="planMode" autocomplete="off">
      <option value="">自动 · 仅纯 P1 安全项直接删除</option>
      <option value="recycle">移入废纸篓（可撤销）</option>
      <option value="delete">永久删除（不可撤销）</option>
    </select>
  </label>
  <footer>
    <button id="open">在浏览器中打开完整界面<small>Open Full Web UI ↗</small></button>
    <button id="draft" disabled>生成只读清理预览<small>Draft Clean Plan · <span id="count">0</span></small></button>
  </footer>
  <code id="url" hidden></code>
  </fieldset>
  <section id="plan" aria-live="polite" hidden></section>
</fieldset>
<script>
'use strict';
const $ = id => document.getElementById(id);
function el(tag, text, cls = '') {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}
function status(text, busy = false, error = false) {
  $('status').textContent = text;
  $('status').setAttribute('aria-busy', busy);
  $('status').dataset.error = error;
}
let zh = true;
const tr = (cn, en) => zh ? cn : en;
function locale(lang) {
  zh = /^zh/i.test(lang);
  document.documentElement.lang = zh ? 'zh-CN' : 'en';
  $('refresh').textContent = tr('↻ 重新扫描', '↻ Rescan');
  $('stop').textContent = tr('停止', 'Stop');
  if (!ready) {
    status(tr('正在连接…', 'Connecting…'));
    $('step').textContent = tr('正在准备扫描…', 'Preparing scan…');
    $('caption').textContent = tr('等待扫描结果…', 'Waiting for results…');
  }
}
function fail(err) { status(err.message || '操作失败', false, true); }

// SEP-1865: the immediate parent may be an opaque-origin sandbox proxy.
let seq = 0, hostCapabilities = {}, mode = 'inline', ready = false;
const pending = new Map();
const send = msg => window.parent.postMessage({jsonrpc:'2.0', ...msg}, '*');
function rpc(method, params) {
  return new Promise((resolve, reject) => {
    const id = ++seq;
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error('Host timeout: ' + method));
    }, 60000);
    pending.set(id, {resolve, reject, timer});
    send({id, method, params});
  });
}
function context(update) {
  const root = document.documentElement;
  if (update.locale) locale(update.locale);
  if (update.theme) root.dataset.theme = update.theme;
  if (update.displayMode) mode = update.displayMode;
  for (const [key, value] of Object.entries(update.styles?.variables || {})) {
    if (/^--(color|font)-[\w-]+$/.test(key)) root.style.setProperty(key, value);
  }
  if (ready && update.displayMode) resize();
}
function resize() {
  if (!ready || mode !== 'inline') return;
  const {width, height} = document.body.getBoundingClientRect();
  send({method:'ui/notifications/size-changed', params:{width:Math.ceil(width), height:Math.ceil(height)}});
}
const observer = new ResizeObserver(resize);
window.addEventListener('message', event => {
  const msg = event.data;
  if (event.source !== window.parent || msg?.jsonrpc !== '2.0') return;
  const {id, method, params = {}} = msg;
  if (!method && pending.has(id)) {
    const p = pending.get(id);
    clearTimeout(p.timer);
    pending.delete(id);
    if (msg.error) p.reject(new Error(msg.error.message));
    else p.resolve(msg.result);
    return;
  }
  if (!ready) return;
  switch (method) {
    case 'ping': send({id, result:{}}); break;
    case 'ui/resource-teardown':
      stopScan();
      ready = false;
      observer.disconnect();
      send({id, result:{}});
      break;
    case 'ui/notifications/host-context-changed': context(params); break;
    case 'ui/notifications/tool-input':
      stopScan();
      selected.clear();
      selectionChanged();
      for (const box of document.querySelectorAll('#list input')) box.checked = false;
      $('controls').disabled = true;
      status(tr('正在读取…', 'Loading…'), true);
      break;
    case 'ui/notifications/tool-cancelled':
      $('controls').disabled = false;
      stopScan();
      status(tr('已取消', 'Cancelled'));
      break;
    case 'ui/notifications/tool-result':
      $('controls').disabled = false;
      stopScan();
      try { render(dataOf(params), true); } catch (e) { fail(e); }
      break;
  }
});
function dataOf(result) {
  if (result.isError) throw new Error(result.content?.[0]?.text || '工具调用失败');
  if (result.structuredContent) return result.structuredContent;
  // Some hosts only forward the text blocks, including the server's JSON copy.
  for (const block of result.content || []) {
    if (block.type !== 'text') continue;
    try { return JSON.parse(block.text); } catch { /* Markdown summary */ }
  }
  throw new Error('未收到结构化数据');
}
async function call(name, args, label) {
  const version = draftVersion;
  $('controls').disabled = true;
  status(label, true);
  try {
    const data = dataOf(await rpc('tools/call', {name, arguments:args}));
    if (name === 'plan_cache_clean') {
      if (version !== draftVersion) return;
      if (data.mode !== (args.mode ?? data.default_mode)) throw new Error('计划与所选处理方式不符，请重新预览');
    }
    if (name === 'open_prune_ui') {
      showUrl(data.ui_url);
      if (!data.browser_opened && hostCapabilities.openLinks) {
        await rpc('ui/open-link', {url:data.ui_url});
      }
      status('本地界面已就绪');
    } else {
      render(data);
    }
  } catch (e) { fail(e); }
  finally { $('controls').disabled = false; }
}
function showUrl(url) {
  const parsed = new URL(url);
  if (parsed.protocol !== 'http:' || parsed.hostname !== '127.0.0.1' || parsed.username || parsed.password) {
    throw new Error('无效的本地界面地址');
  }
  $('url').textContent = parsed.href;
  $('url').hidden = false;
}

let scan, artifactData, view = 'block';
const selected = new Set();
const eligible = item => item.selectable && [1, 2, 3].includes(item.priority);
let draftVersion = 0;
function clearPlan() {
  draftVersion++;
  $('plan').hidden = true;
  $('plan').replaceChildren();
}
function selectionChanged() {
  $('count').textContent = selected.size;
  $('draft').disabled = !selected.size;
  $('policy').hidden = !selected.size || $('draft').hidden;
  // A permanent override belongs only to the exact selection it was made for.
  if (!selected.size || $('planMode').value === 'delete') $('planMode').value = '';
  clearPlan();
}
function switchView(next) {
  view = next;
  for (const button of document.querySelectorAll('nav button')) {
    button.setAttribute('aria-pressed', button.id === view);
  }
  $('detail').hidden = true;
  $('map').hidden = view !== 'block' || !scan?.items.length;
  $('map').classList.remove('skeleton');
  $('map').replaceChildren();
  $('list').replaceChildren();
  $('list').scrollTop = 0;
  $('list').classList.toggle('expanded', view !== 'block');
  $('draft').hidden = view !== 'block' && view !== 'ascii';
  $('policy').hidden = $('draft').hidden || !selected.size;
  $('plan').hidden = $('draft').hidden || !$('plan').childElementCount;
}
function inspect(item) {
  // Synthetic rest/unknown entries have no rule ID accepted by the inspector.
  if (item.mode === 'keep') showDetail({rule:item, stats:item});
  else call('inspect_cache_rule', {rule_id:item.id}, '检视中…');
}
function ruleButton(item) {
  const button = el('button', '');
  if (item.cached) { button.className = 'cached'; button.disabled = true; }
  button.title = [item.tool_name, item.name, 'P' + item.priority, item.total_human].join(' · ');
  button.setAttribute('aria-label', button.title);
  button.style.setProperty('--tone', 'var(--p' + item.priority + ')');
  button.onclick = () => inspect(item);
  return button;
}
// Binary treemap: bisect the longer edge in proportion to each group's bytes.
function tiles(items, left = 0, top = 0, width = 100, height = 100) {
  if (!items.length) return;
  if (items.length === 1) {
    const item = items[0], tile = ruleButton(item);
    Object.assign(tile.style, {left:left+'%', top:top+'%', width:width+'%', height:height+'%'});
    tile.append(el('b', (item.cached ? '' : 'P' + item.priority + ' · ') + item.total_human),
                el('span', item.tool_name), el('span', item.name));
    $('map').append(tile);
    return;
  }
  const total = items.reduce((sum, item) => sum + item.total_bytes, 0);
  let split = 1, bytes = items[0].total_bytes;
  while (split < items.length - 1 && bytes < total / 2) bytes += items[split++].total_bytes;
  const fraction = bytes / total;
  if (width * 2 > height) {
    const w = width * fraction;
    tiles(items.slice(0, split), left, top, w, height);
    tiles(items.slice(split), left + w, top, width - w, height);
  } else {
    const h = height * fraction;
    tiles(items.slice(0, split), left, top, width, h);
    tiles(items.slice(split), left, top + h, width, height - h);
  }
}
function ruleRow(item, branch) {
  const row = el('div', '', 'row');
  if (branch) row.append(el('span', branch, 'branch'));
  if (eligible(item)) {
    const check = el('input', '');
    check.type = 'checkbox';
    check.setAttribute('aria-label', '预览 ' + item.tool_name + ' · ' + item.name);
    check.checked = selected.has(item.id);
    check.onchange = () => {
      if (check.checked) selected.add(item.id);
      else selected.delete(item.id);
      selectionChanged();
    };
    row.append(check);
  }
  const button = ruleButton(item);
  const title = (branch ? '' : item.tool_name + ' / ') + item.name + (item.running ? ' · 运行中' : '');
  button.append(el('span', item.cached ? '…' : 'P' + item.priority, 'priority'), el('span', title, 'name'),
                el('span', item.total_human, 'size'));
  row.append(button);
  $('list').append(row);
}
function showMap(next) {
  if (!scan) {
    view = next;
    refresh();
    return;
  }
  switchView(next);
  const {summary, items} = scan;
  const stats = document.querySelectorAll('#stats b');
  stats[0].textContent = summary.total_human;
  for (let p = 1; p <= 3; p++) stats[p].textContent = summary.by_priority[p].cleanable_human;
  $('caption').textContent = items.length
    ? tr('按占用显示 ' + items.length + '/' + summary.matched_items + ' 项 · 点击检视，勾选预览 · P1–P3 为可清理量',
         items.length + '/' + summary.matched_items + ' items · Click to inspect, select to preview · P1–P3 show reclaimable bytes')
    : tr('没有匹配项', 'No matching items');
  const ranked = [...items].sort((a, b) => b.total_bytes - a.total_bytes);
  if (view === 'block') {
    tiles(ranked.filter(item => item.total_bytes > 0));
    for (const item of ranked) ruleRow(item, '');
  } else {
    const groups = new Map();
    for (const item of ranked) {
      if (!groups.has(item.tool_name)) groups.set(item.tool_name, []);
      groups.get(item.tool_name).push(item);
    }
    let remaining = groups.size;
    for (const [tool, rows] of groups) {
      const prefix = --remaining ? '│ ' : '  ';
      $('list').append(el('div', (remaining ? '├─ ' : '└─ ') + tool, 'group'));
      rows.forEach((row, i) => ruleRow(row, prefix + (i === rows.length-1 ? '└─' : '├─')));
    }
  }
}
function showDetail({rule, stats, age_breakdown = [], preview}) {
  const info = $('info');
  info.replaceChildren(el('b', rule.tool_name + ' / ' + rule.name + ' · ' + stats.total_human),
                       el('div', [rule.desc, rule.impact, rule.note].filter(Boolean).join(' ')));
  if (rule.running_procs?.length) info.append(el('div', '请先退出：' + rule.running_procs.join(', ')));
  if (rule.age_by && age_breakdown.length) {
    const ages = el('div', '');
    ages.id = 'ages';
    for (const band of age_breakdown) ages.append(el('span', band.days + 'd+ · ' + band.size_human));
    info.append(ages);
  }
  if (preview) info.append(el('div', '默认预览 · ' + stats.cleanable_human + ' · ' + preview.count + ' 项'));
  const paths = preview?.samples.map(s => s.path);
  for (const path of (paths?.length ? paths : rule.paths || []).slice(0, 10)) info.append(el('code', path));
  $('detail').hidden = false;
  $('detail').scrollTop = 0;
  $('detail').scrollIntoView({block:'nearest'});
}
function entry(name, meta) {
  const row = el('article', '');
  row.append(el('strong', name), el('div', meta, 'note'));
  $('list').append(row);
}
function showScopes(data) {
  const strip = $('scopes');
  strip.replaceChildren();
  for (const [label, scope] of [['Current Session', data.session], ['Current Harness', data.harness],
                                ['All AI Tools', data.all]]) {
    if (!scope) continue;
    const tile = el('div', '');
    tile.append(el('small', label), el('b', [scope.name, scope.total_human].filter(Boolean).join(' · ')));
    if (scope.safe_human) tile.append(el('small', 'P1 Safe ↓ ' + scope.safe_human));
    strip.append(tile);
  }
}
function showPlan(data) {
  clearPlan();
  const plan = $('plan'), s = data.summary;
  const labels = {
    low: data.reversible ? '低风险 · 已选择回收' : '低风险 · 直接删除释放空间',
    medium: '中风险 · 需确认',
    high: '高风险 · 默认可撤销（移入废纸篓）'
  };
  if (!data.dry_run || !data.requires_confirmation || !Object.hasOwn(labels, data.risk_tier) ||
      data.default_mode !== (data.risk_tier === 'low' ? 'delete' : 'recycle') ||
      !['delete', 'recycle'].includes(data.mode) || data.reversible !== (data.mode === 'recycle')) {
    throw new Error('无法确认预览的风险或处理方式，请重新生成计划');
  }
  const action = data.reversible ? '移入' + data.trash_name + '（可撤销）' : '永久删除（不可撤销）';
  plan.append(el('strong', labels[data.risk_tier], 'risk ' + data.risk_tier),
              el('div', '本次：' + action + ' · 默认：' + (data.default_mode === 'delete' ? '永久删除' : '回收'), data.mode),
              el('strong', '只读预览 · ' + s.target_count + ' 项 · ' + s.size_human + ' · 拦截 ' + s.blocked));
  if (data.plan_type === 'artifact') plan.append(el('div', data.root));
  for (const row of data.items) {
    if (data.plan_type === 'artifact') {
      plan.append(el('div', [row.rel_path, row.size_human, row.reason].join(' · ')));
    } else if (data.plan_type === 'session') {
      const paths = [...row.intermediates.map(i => i.rel_path), ...row.transcript_paths];
      plan.append(el('div', row.key + ' · ' + row.size_human + ' · ' + paths.join('、')));
    } else {
      plan.append(el('div', row.id + ' · ' + row.age + 'd+ · ' + row.count + ' 项'));
    }
  }
  for (const warning of data.warnings) plan.append(el('div', warning));
  plan.append(el('p', '未执行。请先退出相关软件，核对后仅在明确确认时手动运行：'),
              el('code', data.apply_command));
  plan.hidden = false;
  plan.scrollTop = 0;
}
function render(data, fromHost = false) {
  const s = data.summary;
  if (fromHost) {
    // A plan opened directly by its MCP tool must not start an unrelated scan.
    $('explorer').hidden = $('refresh').hidden = $('issues').hidden = data.action === 'plan';
  }
  if (data.phase === 'pending') {
    if (data.ui_url) showUrl(data.ui_url);
    refresh(data);
    return;
  }
  if (!active && !scan) $('progress').hidden = true;
  status(tr('只读', 'Read only'));
  switch (data.action) {
    case 'scan':
      $('badge').hidden = true;
      scan = data;
      filters = data.filters || filters;
      showScopes(data);
      selected.clear();
      selectionChanged();
      showMap(view === 'ascii' ? view : 'block');
      if (data.ui_url) showUrl(data.ui_url);
      break;
    case 'inspect':
      showDetail(data);
      break;
    case 'sessions':
      switchView('sessions');
      $('caption').textContent = '仅元数据，未读聊天正文 · ' + s.returned_sessions + ' 项 · 省略 ' + s.omitted_sessions;
      for (const row of data.sessions) {
        entry(row.tool_name + ' / ' + row.key, row.access !== 'ok'
          ? row.permission_reason + ' · ' + row.grant_hint
          : row.age_days + 'd · 中间产物 ' + row.intermediate_human + ' / ' + row.total_human);
      }
      break;
    case 'ai_backends':
      switchView('ai_backends');
      $('caption').textContent = '可用 ' + s.available + '/' + s.total + ' · 未发送任何会话';
      for (const b of data.backends) {
        entry((b.available ? '● ' : '○ ') + b.label, [b.locality, b.default_model, b.note].filter(Boolean).join(' · '));
      }
      break;
    case 'artifacts':
      artifactData = data;
      $('artifacts').hidden = false;
      switchView('artifacts');
      $('caption').textContent = data.root + ' · ' + data.items.length + '/' + s.total_items + ' · ' + s.total_human;
      for (const row of data.items) {
        entry(row.rel_path, [row.kind_label, row.size_human, row.age_days + 'd', row.reason, row.superseded_by]
          .filter(Boolean).join(' · '));
      }
      break;
    case 'plan':
      showPlan(data);
      break;
    default: throw new Error('此结果不支持可视化');
  }
}
// Each refresh owns its responses and timers. Stopping drops the in-flight
// result and prevents the next call, without pretending to interrupt host I/O.
let active, hideProgress, filters = {fast:true, limit:30};
function size(n) {
  let i = 0;
  while (n >= 1024 && i < 4) { n /= 1024; i++; }
  return (i ? n.toFixed(1) : n) + ' ' + ['B','KB','MB','GB','TB'][i];
}
function progress(job, name) {
  const pct = job.total ? Math.floor(job.done * 100 / job.total) : 100;
  const text = [tr('正在扫描 ', 'Scanning ') + job.done + ' / ' + job.total, name,
                tr('已发现 ', 'Found ') + size(job.bytes)].filter(Boolean);
  $('step').textContent = text.join(' · ');
  $('percent').textContent = pct + '%';
  $('track').className = '';
  $('track').setAttribute('aria-valuenow', pct);
  $('bar').style.width = pct + '%';
}
function paint(job) {
  const items = [...job.rows.values()].flat();
  if (!items.length && active && job.done < job.total) return;
  const sum = (rows, key) => rows.reduce((n, r) => n + (r[key] || 0), 0);
  const scope = rows => ({
    total_human:size(sum(rows, 'total_bytes')),
    safe_human:size(sum(rows.filter(r => r.priority === 1), 'cleanable_bytes') + sum(rows, 'safe_bytes'))
  });
  const by_priority = {};
  for (const p of [1,2,3]) {
    const clean = sum(items.filter(r => r.priority === p), 'cleanable_bytes');
    by_priority[p] = {cleanable_human:size(clean + (p === 1 ? sum(items, 'safe_bytes') : 0))};
  }
  scan = {items, filters, summary:{matched_items:items.length, by_priority, ...scope(items)}};
  const known = items.filter(r => r.tool !== 'unknown');
  const tool = job.units.find(u => u.id === job.harness);
  const complete = job.done === job.total && !$('issues').childElementCount;
  const all = job.full && scope(known);
  if (all && !complete && (!active || job.done === job.total)) all.name = tr('部分结果', 'Partial');
  showScopes({session:job.session, all,
              harness:tool && {name:tool.name, ...scope(known.filter(r => r.tool === tool.id))}});
  showMap(view === 'ascii' ? view : 'block');
  $('badge').hidden = !items.some(r => r.cached);
  job.painted = performance.now();
}
function reset(job) {
  clearInterval(job.clock);
  active = null;
  $('stop').hidden = true;
  $('refresh').hidden = false;
  $('explorer').disabled = false;
  $('track').className = '';
}
function stopScan() {
  if (!active) return;
  const job = active;
  reset(job);
  if (!job.single && job.done) paint(job);
  $('badge').textContent = tr('含缓存', 'Includes cached data');
  $('step').textContent = tr('已停止 · 已发现 ', 'Stopped · Found ') + size(job.bytes);
  status(tr('已停止', 'Stopped'));
}
function tool(name, args) {
  return rpc('tools/call', {name, arguments:args}).then(dataOf);
}
function cached(job, data) {
  if (!data.snapshot?.length) return;
  const minutes = Math.max(0, Math.floor((Date.now() / 1000 - data.cached_at) / 60));
  $('badge').textContent = tr('缓存于 ' + (minutes ? minutes + ' 分钟前' : '刚刚') + ' · 正在刷新',
                              'Cached ' + (minutes ? minutes + ' min ago' : 'just now') + ' · Refreshing');
  for (const row of data.snapshot) {
    job.rows.set(row.key, [{...row, tool:row.key, tool_name:row.name, name:tr('缓存占用', 'Cached size'),
                            cached:true, priority:4, mode:'keep', total_human:size(row.total_bytes)}]);
  }
  paint(job);
  showScopes(data);
}
async function refresh(data = {}) {
  clearTimeout(hideProgress);
  stopScan();
  filters = data.filters || filters;
  // A filtered scan_ai_caches result must not widen its scope on refresh.
  const single = !hostCapabilities.serverTools || filters.min_size || filters.verbose ||
    ['priorities','exclude_rules','exclude_tools'].some(k => filters[k]);
  const job = active = {single, rows:new Map(), units:data.units || [], total:data.units?.length || 0,
                        done:0, bytes:0, painted:-Infinity, session:data.session};
  const start = performance.now();
  function elapsed() { $('elapsed').textContent = ((performance.now() - start) / 1000).toFixed(1) + ' s'; }
  job.clock = setInterval(elapsed, 200);
  elapsed();
  selected.clear();
  selectionChanged();
  $('detail').hidden = true;
  $('explorer').disabled = true;
  $('issues').replaceChildren();
  $('refresh').hidden = true;
  $('stop').hidden = $('progress').hidden = false;
  $('badge').hidden = true;
  $('percent').textContent = '';
  $('bar').style.width = '0%';
  $('track').removeAttribute('aria-valuenow');
  $('track').className = single ? 'wait fallback' : 'wait';
  status(tr('只读', 'Read only'), true);
  $('step').textContent = single
    ? tr('正在一次性扫描 · 当前模式不提供分项进度', 'Scanning in one pass · Per-tool progress unavailable')
    : tr('正在获取扫描计划…', 'Loading scan plan…');
  try {
    cached(job, data);
    if (single) {
      const result = await tool('scan_ai_caches', filters);
      if (job !== active) return;
      render(result);
      job.bytes = result.summary.total_bytes;
      job.total = job.done = 1;
    } else {
      const fast = filters.fast ?? false;
      const args = {fast};
      for (const key of ['tools','harness','current_session']) {
        if (filters[key]) args[key] = filters[key];
      }
      const plan = await tool('app_scan_plan', args);
      if (job !== active) return;
      Object.assign(job, plan, {total:plan.units.length});
      for (const unit of job.units) {
        const name = zh ? unit.name : unit.name_en || unit.name;
        progress(job, name);
        try {
          const part = await tool('app_scan_unit', {unit:unit.id, fast, scan_id:plan.scan_id});
          if (job !== active) return;
          job.rows.set(unit.id, part.items);
          job.bytes += part.total_bytes;
          if (part.session) job.session = part.session;
          if (part.permission_required) {
            $('issues').append(el('div', name + ' · ' + tr('权限不足。' + part.grant_hint,
              'Access denied. Check read permission for this tool’s folder in system settings, then retry.')));
          }
        } catch (e) {
          if (job !== active) return;
          job.rows.delete(unit.id);
          $('issues').append(el('div', name + ' · ' + e.message));
        }
        job.done++;
        if (job.done < job.total && performance.now() - job.painted >= 250) paint(job);
      }
      const delay = 250 - (performance.now() - job.painted);
      if (delay > 0) await new Promise(resolve => setTimeout(resolve, delay));
      if (job !== active) return;
      paint(job);
    }
    progress(job);
    const count = $('issues').childElementCount;
    const label = count ? tr(count + ' 项需复核', count + ' need review') : tr('扫描完成', 'Scan complete');
    $('step').textContent = label + ' · ' + job.done + ' / ' + job.total + ' · ' + size(job.bytes);
    status(tr('只读', 'Read only'));
    // Let the bar reach 100% before hiding it; per-tool issues stay visible.
    hideProgress = setTimeout(() => { $('progress').hidden = true; }, 800);
  } catch (e) {
    if (job !== active) return;
    $('step').textContent = tr('扫描未完成，可重新扫描', 'Scan incomplete. Rescan to retry.');
    $('badge').textContent = tr('缓存', 'Cached');
    fail(e);
  } finally {
    if (job === active) { elapsed(); reset(job); }
  }
}
$('refresh').onclick = () => refresh();
$('stop').onclick = stopScan;
$('block').onclick = () => showMap('block');
$('ascii').onclick = () => showMap('ascii');
$('close').onclick = () => { $('detail').hidden = true; };
$('sessions').onclick = () => call('list_all_sessions', {}, '读取元数据…');
$('ai_backends').onclick = () => call('detect_ai_reviewers', {}, '检测中…');
$('artifacts').onclick = () => render(artifactData);
$('open').onclick = () => call('open_prune_ui', {launch_browser:true}, '正在打开…');
$('planMode').onchange = clearPlan;
$('draft').onclick = () => {
  const rules = scan.items.filter(item => eligible(item) && selected.has(item.id)).map(item => item.id);
  const choice = $('planMode').value;
  clearPlan();
  if (rules.length) call('plan_cache_clean', choice ? {rules, mode:choice} : {rules}, '生成只读预览…');
};

async function initialize() {
  if (window.parent === window) throw new Error('请在支持 MCP Apps 的客户端中打开');
  const result = await rpc('ui/initialize', {
    protocolVersion:'2026-01-26', appInfo:{name:'Prune', version:'__VERSION__'},
    appCapabilities:{availableDisplayModes:['inline']}
  });
  hostCapabilities = result.hostCapabilities || {};
  locale(navigator.language);
  context(result.hostContext || {});
  send({method:'ui/notifications/initialized', params:{}});
  ready = true;
  $('controls').disabled = false;
  status('只读 · Read only');
  observer.observe(document.body);
}
initialize().catch(fail);
</script>
</body>
</html>
"""
