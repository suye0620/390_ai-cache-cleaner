/* AI 缓存清理 · 前端 */
(() => {
  'use strict';

  const TOKEN = document.querySelector('meta[name=token]').content;
  const PATH_LIMIT = 6;
  const AGE_STEPS = [0, 1, 3, 7, 14, 30, 60, 90, 180, 365];
  const AGE_LABEL = ['全部', '1 天前', '3 天前', '7 天前', '14 天前', '30 天前', '60 天前', '90 天前', '半年前', '一年前'];
  const AGE_SHORT = ['全部', '1天', '3天', '7天', '14天', '30天', '60天', '90天', '半年', '1年'];
  const CAT_COLORS = {
    cache: '#4e79a7', log: '#59a14f', session: '#e15759', checkpoint: '#f28e2b', temp: '#76b7b2',
    version: '#d4a72c', runtime: '#b07aa1', model: '#9c755f', package: '#ff9da7', crash: '#a5978b',
    data: '#8cc0de', other: '#a0a0a8',
  };

  const $ = (s) => document.querySelector(s);
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const store = {
    get(k, d) { try { const v = localStorage.getItem('aiclean.' + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem('aiclean.' + k, JSON.stringify(v)); } catch { /* 隐私模式等情况下忽略 */ } },
  };

  function fmt(n) {
    if (!n) return '0 B';
    const u = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return (i === 0 ? n : n >= 100 ? n.toFixed(0) : n.toFixed(1)) + ' ' + u[i];
  }
  function ago(ts) {
    if (!ts) return '';
    const d = (Date.now() / 1000 - ts) / 86400;
    if (d < 1) return '今天';
    if (d < 30) return Math.floor(d) + ' 天前';
    if (d < 365) return Math.floor(d / 30) + ' 个月前';
    return (d / 365).toFixed(1) + ' 年前';
  }

  const isUInt = (n) => Number.isSafeInteger(n) && n >= 0;
  function encodeField(key, value) {
    if ((key === 'age' || key === 'index' || typeof value === 'number') && !isUInt(value)) {
      throw new Error(`${key} 必须是安全的非负整数`);
    }
    return value;
  }

  async function api(path, body, asBlob = false) {
    const payload = body == null ? undefined : JSON.stringify(body, encodeField);
    const ctrl = new AbortController();
    const timeout = setTimeout(() => ctrl.abort(), path === '/api/preview' ? 120000 : 20000);
    try {
      const r = await fetch(path, {
        method: body == null ? 'GET' : 'POST',
        headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' },
        body: payload, signal: ctrl.signal,
      });
      if (!r.ok) {
        const { error } = await r.json().catch(() => ({}));
        if (r.status === 401 || r.status === 403) throw new Error('连接已失效，请刷新页面');
        const message = error || `请求失败（HTTP ${r.status}）`;
        throw new Error(r.status === 409 ? `${message}，请稍后重试` : message);
      }
      return asBlob ? await r.blob() : await r.json();
    } catch (e) {
      if (e.name === 'AbortError') throw new Error('请求超时，请重试');
      if (e instanceof TypeError) throw new Error('无法连接本地服务，请检查服务是否运行');
      if (e instanceof SyntaxError) throw new Error('服务返回的数据格式有误');
      throw e;
    } finally {
      clearTimeout(timeout);
    }
  }

  const ICON = {
    check: '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    chev: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>',
    down: '<svg class="chev" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>',
    back: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 6l-6 6 6 6"/></svg>',
    warn: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/></svg>',
    info: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>',
    trash: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/></svg>',
    ok: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    sun: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    moon: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
  };

  // ------------------------------------------------------------ 状态
  const savedAges = store.get('ages', {}) || {};
  const S = {
    data: null, items: [], byId: {}, tools: {},
    selected: new Set(), ages: Object.fromEntries(Object.entries(savedAges).filter(([, age]) => isUInt(age))),
    query: '', onlyClean: false, facet: null, filteredClosed: new Set(),
    freed: 0, recycled: 0, retry: null,
    colorBy: store.get('colorBy', 'priority'), sizeBy: store.get('sizeBy', 'total'),
    mode: 'recycle', zoom: null, focus: null, closed: new Set(['4', '5']), busy: false,
  };

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const prioColor = (p) => css('--p' + p);
  const prioLabel = (p) => S.data?.priorities?.[p]?.label || '';
  const trashName = () => S.data?.disk?.trash_name || (S.data?.disk?.platform === 'macos' ? '废纸篓' : '回收站');
  const toolName = (k) => S.tools[k]?.name || k;
  const catName = (k) => S.data?.categories?.[k] || k;
  const ageOf = (it) => it.age_by ? (S.ages[it.id] ?? it.default_age) : 0;
  const ageLabel = (days) => AGE_LABEL[AGE_STEPS.indexOf(days)] || `${days} 天前`;
  function ageIndex(days) {
    let i = AGE_STEPS.length - 1;
    while (i > 0 && AGE_STEPS[i] > days) i--;
    return i;
  }
  const cleanable = (it) => it.selectable ? it.buckets[ageIndex(ageOf(it))] || 0 : 0;
  const requestItem = (it) => ({ id: it.id, age: ageOf(it) });
  const hasFilters = () => Boolean(S.query || S.onlyClean || S.facet);
  const inZoom = (it) => !S.zoom || it.tool === S.zoom;
  const facetLabel = (key) => ({ priority: prioLabel, tool: toolName, category: catName })[S.colorBy](key);

  function matches(it) {
    if (!inZoom(it) || (S.onlyClean && !cleanable(it))) return false;
    if (S.facet && String(it[S.colorBy]) !== S.facet) return false;
    if (!S.query) return true;
    return [it.name, it.id, toolName(it.tool), it.tool, catName(it.category), it.category, it.desc, ...it.paths]
      .some((value) => value.toLowerCase().includes(S.query));
  }

  function emptyView(cls, message) {
    const view = el('div', cls, message);
    if (hasFilters()) {
      const clear = el('button', 'link', '清除筛选');
      clear.addEventListener('click', clearFilters);
      view.append(clear);
    }
    return view;
  }

  function shade(hex, pct) {
    const n = parseInt(hex.slice(1), 16);
    const f = (c) => Math.round(pct < 0 ? c * (1 + pct) : c + (255 - c) * pct);
    return '#' + [n >> 16, (n >> 8) & 255, n & 255].map((c) => f(c).toString(16).padStart(2, '0')).join('');
  }

  function colorOf(it, idx = 0) {
    if (S.colorBy === 'tool') {
      const c = S.tools[it.tool]?.color || '#999999';
      return S.zoom ? shade(c, [0, -0.18, 0.16, -0.32, 0.3][idx % 5]) : c; // 放大单个工具时用深浅区分各块
    }
    if (S.colorBy === 'category') return CAT_COLORS[it.category] || '#999';
    return prioColor(it.priority);
  }
  function textOn(hex) {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex);
    if (!m) return '#fff';
    const n = parseInt(m[1], 16), r = (n >> 16) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
    const lin = (c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
    const L = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
    return L > 0.18 ? 'rgba(0,0,0,.92)' : '#fff';
  }

  // ------------------------------------------------------------ 方块图布局（squarified）
  function squarify(nodes, x, y, w, h) {
    const out = [];
    const items = nodes.filter((n) => n.value > 0).sort((a, b) => b.value - a.value);
    const total = items.reduce((s, n) => s + n.value, 0);
    if (!total || w <= 0 || h <= 0) return out;
    const scale = (w * h) / total;
    let rest = items.map((n) => ({ node: n, area: n.value * scale }));
    const worst = (row, side) => {
      const s = row.reduce((a, r) => a + r.area, 0);
      let max = -Infinity, min = Infinity;
      for (const r of row) { max = Math.max(max, r.area); min = Math.min(min, r.area); }
      return Math.max((side * side * max) / (s * s), (s * s) / (side * side * min));
    };
    while (rest.length) {
      const side = Math.min(w, h);
      const row = [rest[0]];
      let i = 1;
      while (i < rest.length && worst([...row, rest[i]], side) <= worst(row, side)) { row.push(rest[i]); i++; }
      rest = rest.slice(i);
      const s = row.reduce((a, r) => a + r.area, 0);
      if (w >= h) {
        const rw = s / h; let cy = y;
        for (const r of row) { const rh = r.area / rw; out.push({ node: r.node, x, y: cy, w: rw, h: rh }); cy += rh; }
        x += rw; w -= rw;
      } else {
        const rh = s / w; let cx = x;
        for (const r of row) { const rw2 = r.area / rh; out.push({ node: r.node, x: cx, y, w: rw2, h: rh }); cx += rw2; }
        y += rh; h -= rh;
      }
    }
    return out;
  }

  const valueOf = (it) => (S.sizeBy === 'clean' ? cleanable(it) : it.total);

  function renderTreemap() {
    hideTip();
    $('.row.linked')?.classList.remove('linked');
    const box = $('#treemap');
    box.innerHTML = '';
    if (!S.data) return;
    const W = box.clientWidth, H = box.clientHeight;
    const groups = {};
    for (const it of S.items) {
      if (!matches(it)) continue;
      const v = valueOf(it);
      if (v <= 0) continue;
      (groups[it.tool] ||= { key: it.tool, value: 0, items: [] });
      groups[it.tool].value += v;
      groups[it.tool].items.push({ value: v, item: it });
    }
    const gl = Object.values(groups);
    if (!gl.length) {
      const message = hasFilters() && !S.items.some(matches) ? '无匹配项'
        : S.sizeBy === 'clean' ? '当前没有可清理的内容' : '没有发现 AI 工具的数据';
      box.append(emptyView('map-empty', message));
      return;
    }
    const GAP = 2;
    for (const g of squarify(gl, 0, 0, W, H)) {
      const grp = g.node;
      const gx = g.x + GAP, gy = g.y + GAP, gw = g.w - GAP * 2, gh = g.h - GAP * 2;
      if (gw < 2 || gh < 2) continue;
      const showHead = !S.zoom && gw > 70 && gh > 46;
      const head = showHead ? 24 : 0;
      const pad = S.zoom ? 0 : 3;
      if (!S.zoom) {
        const ge = el('div', 'tm-group');
        Object.assign(ge.style, { left: gx + 'px', top: gy + 'px', width: gw + 'px', height: gh + 'px' });
        if (showHead) {
          const t = S.tools[grp.key] || {};
          const run = t.running?.length && gw >= 155 ? '<span class="run">运行中</span>' : '';
          const size = gw >= (run ? 195 : 140) ? `<span class="gsize">${fmt(grp.value)}</span>` : '';
          const hd = el('button', 'tm-ghead', `<span class="dot" style="background:${t.color}"></span><span class="gname">${esc(t.name || grp.key)}</span>${size}${run}`);
          hd.title = `查看 ${t.name || grp.key} 的详细分布 · ${fmt(grp.value)}${t.running?.length ? ' · 运行中' : ''}`;
          hd.addEventListener('click', () => { S.zoom = grp.key; updateFilters(); $('#crAll').focus(); });
          ge.append(hd);
        }
        box.append(ge);
      }
      squarify(grp.items, gx + pad, gy + head + pad, gw - pad * 2, gh - head - pad * 2).forEach((r, idx) => {
        const it = r.node.item;
        const x = r.x + 1, y = r.y + 1, w = r.w - 2, h = r.h - 2;
        if (w < 1 || h < 1) return;
        const bg = colorOf(it, idx);
        const e = el('div', 'tm-item' + (it.selectable ? '' : ' keep') + (S.selected.has(it.id) ? ' sel' : '') + (S.focus === it.id ? ' focus' : '') + (w > 220 && h > 90 ? ' big' : ''));
        Object.assign(e.style, { left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px', backgroundColor: bg, color: textOn(bg) });
        e.dataset.id = it.id;
        const open = el('button', 'tm-open');
        open.setAttribute('aria-label', `${toolName(it.tool)} · ${it.name}，${fmt(r.node.value)}，查看详情`);
        e.append(open);
        if (w > 54 && h > 28) {
          const label = S.zoom || w > 150 ? it.name : it.name.replace(/（.*?）/, '');
          const extra = w > 166 && S.sizeBy === 'total' && it.selectable && cleanable(it) < it.total;
          const sz = fmt(r.node.value) + (extra ? ` · 可清 ${fmt(cleanable(it))}` : '');
          open.innerHTML = `<span class="tm-name">${esc(label)}</span>${h > 44 && w > 65 ? `<span class="tm-size">${sz}</span>` : ''}`;
        }
        if (cleanable(it) > 0 && w > 30 && h > 28) {
          const check = el('button', 'tm-check', ICON.check);
          check.setAttribute('aria-label', '选择清理：' + it.name);
          check.setAttribute('aria-pressed', S.selected.has(it.id));
          check.title = S.selected.has(it.id) ? '移出清理' : '加入清理';
          check.addEventListener('click', () => toggle(it.id));
          e.append(check);
        }
        open.addEventListener('click', () => openDetail(it.id, '.tm-item'));
        e.addEventListener('mousemove', (ev) => showTip(ev, it));
        e.addEventListener('mouseleave', hideTip);
        linkHover(e, '.row');
        box.append(e);
      });
    }
  }

  function showTip(ev, it) {
    const tip = $('#tip');
    const c = cleanable(it);
    tip.innerHTML = `<div class="tip-title">${esc(it.name)}</div>
      <div class="muted">${esc(toolName(it.tool))} · ${esc(catName(it.category))}</div>
      <div class="tip-row"><span>总占用</span><b>${fmt(it.total)}</b></div>
      ${it.selectable ? `<div class="tip-row"><span>可清理${ageOf(it) ? '（' + ageLabel(ageOf(it)) + '）' : ''}</span><b>${fmt(c)}</b></div>` : ''}
      <div class="tip-row"><span>建议</span><b style="display:inline-flex;align-items:center;gap:5px"><span class="dot" style="background:${prioColor(it.priority)}"></span>${prioLabel(it.priority)}</b></div>`;
    tip.hidden = false;
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    let x = ev.clientX + 14, y = ev.clientY + 14;
    if (x + tw > innerWidth - 8) x = ev.clientX - tw - 14;
    if (y + th > innerHeight - 8) y = ev.clientY - th - 14;
    tip.style.left = x + 'px';
    tip.style.top = y + 'px';
  }
  const hideTip = () => { $('#tip').hidden = true; };

  // ------------------------------------------------------------ 其他区域
  function linkHover(node, other) {
    const peer = () => $(`${other}[data-id="${CSS.escape(node.dataset.id)}"]`);
    node.addEventListener('mouseenter', () => peer()?.classList.add('linked'));
    node.addEventListener('mouseleave', () => peer()?.classList.remove('linked'));
  }

  function renderLegend() {
    const lg = $('#legend');
    lg.replaceChildren();
    const keys = S.colorBy === 'priority' ? Object.keys(S.data.priorities)
      : Object.keys(S.colorBy === 'tool' ? S.tools : S.data.categories);
    const scope = S.items.filter(inZoom);
    for (const key of keys) {
      const items = scope.filter((it) => String(it[S.colorBy]) === key);
      if (!items.length && S.facet !== key) continue;
      const color = S.colorBy === 'priority' ? prioColor(key)
        : S.colorBy === 'tool' ? S.tools[key].color : CAT_COLORS[key];
      const b = el('button', '', `<i class="sw" style="background:${color}"></i>${esc(facetLabel(key))}`);
      if (S.colorBy === 'priority') {
        b.title = S.data.priorities[key].desc;
        b.append(el('span', 'muted', fmt(items.reduce((sum, it) => sum + it.total, 0))));
      }
      b.dataset.facet = key;
      b.setAttribute('aria-pressed', S.facet === key);
      b.addEventListener('click', () => {
        S.facet = S.facet === key ? null : key;
        updateFilters();
        $(`#legend [data-facet="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
      });
      lg.append(b);
    }
    const cr = $('#crumbs');
    if (S.zoom) {
      cr.innerHTML = `<button id="crAll">全部</button><span class="sep">/</span><span>${esc(toolName(S.zoom))}</span>`;
      $('#crAll').addEventListener('click', exitZoom);
    } else cr.innerHTML = '<span>空间分布</span>';
  }

  function renderStats() {
    const it = S.items;
    const sum = (f) => it.reduce((a, i) => a + f(i), 0);
    const total = sum((i) => i.total);
    const p = (n) => sum((i) => (i.priority === n ? cleanable(i) : 0));
    const selSize = sum((i) => (S.selected.has(i.id) ? cleanable(i) : 0));
    const cards = [
      ['AI 相关总占用', fmt(total), `${it.length} 项 · 用时 ${S.data.elapsed} 秒`, 'var(--primary)'],
      ['可安全清理', fmt(p(1)), '纯缓存，会自动重新生成', prioColor(1)],
      ['建议清理', fmt(p(2)), '旧日志、旧版本、临时文件', prioColor(2)],
      ['谨慎清理', fmt(p(3)), '会话与模型，请逐项确认', prioColor(3)],
      ['已选择', fmt(selSize), S.freed || S.recycled ? `本次已释放 ${fmt(S.freed)}` : S.selected.size ? `${S.selected.size} 项待清理` : '尚未选择', 'var(--text-4)'],
    ];
    $('#stats').innerHTML = cards.map(([l, n, s, c]) => `<div class="stat"><div class="stat-label"><span class="dot" style="background:${c}"></span>${l}</div><div class="stat-num">${n}</div><div class="stat-sub">${s}</div></div>`).join('');
    if (S.recycled) {
      const pending = el('div', 'stat-sub');
      pending.textContent = `待清空${trashName()} · ${fmt(S.recycled)}`;
      $('#stats').lastElementChild.append(pending);
    }
    const d = S.data.disk;
    $('#disk').hidden = !d?.total;
    if (d && d.total) {
      $('#diskLabel').textContent = `${d.drive} ${d.platform === 'windows' ? '盘' : '磁盘'}`;
      $('#diskFree').textContent = `剩余 ${fmt(d.free)} / ${fmt(d.total)}`;
      $('#diskUsed').style.width = (d.used / d.total) * 100 + '%';
      $('#diskAi').style.width = Math.min(total / d.total, 1) * 100 + '%';
      $('#disk').title = `已用 ${fmt(d.used)}，其中 AI 相关约 ${fmt(total)}（蓝色）`;
    }
  }

  function renderList() {
    const list = $('#list');
    list.replaceChildren();
    const visible = S.items.filter(matches);
    const closed = hasFilters() ? S.filteredClosed : S.closed;
    $('#filters').hidden = !hasFilters();
    const summary = [`${visible.length} 项匹配`];
    if (S.facet) summary.push(facetLabel(S.facet));
    if (S.onlyClean) summary.push('仅看可清理');
    $('#matches').textContent = summary.join(' · ');
    if (!visible.length) {
      list.append(emptyView('list-empty', hasFilters() ? '无匹配项' : '未发现相关数据'));
      return;
    }
    for (const [p, priority] of Object.entries(S.data.priorities)) {
      const items = visible.filter((i) => String(i.priority) === p);
      if (!items.length) continue;
      const selectable = p <= '3';
      items.sort((a, b) => cleanable(b) - cleanable(a) || b.total - a.total);
      const grp = el('div', 'grp' + (closed.has(p) ? ' closed' : ''));
      const sum = items.reduce((a, i) => a + (selectable ? cleanable(i) : i.total), 0);
      const head = el('button', 'grp-head', `${ICON.down}<span class="dot" style="background:${prioColor(p)}"></span>${esc(priority.label)}<span class="gsum">${selectable ? '可清理 ' : ''}${fmt(sum)}</span>`);
      head.setAttribute('aria-expanded', !closed.has(p));
      head.addEventListener('click', () => {
        if (closed.has(p)) closed.delete(p); else closed.add(p);
        head.setAttribute('aria-expanded', !grp.classList.toggle('closed'));
      });
      grp.append(head, el('div', 'grp-desc', esc(priority.desc)));
      for (const it of items) {
        const c = cleanable(it);
        const row = el('div', 'row');
        row.dataset.id = it.id;
        const t = S.tools[it.tool] || {};
        const age = ageOf(it);
        const size = it.selectable
          ? `${fmt(c)}${c < it.total ? `<small>共 ${fmt(it.total)}${age ? ' · ' + ageLabel(age) : ''}</small>` : ''}`
          : `${fmt(it.total)}<small>仅查看</small>`;
        row.innerHTML = `<input type="checkbox" ${S.selected.has(it.id) ? 'checked' : ''} ${c ? '' : 'disabled'} aria-label="选择清理：${esc(it.name)}">
          <button class="row-open">
            <span class="row-label"><span class="row-name">${esc(it.name)}</span><span class="row-sub"><i class="tdot" style="background:${t.color}"></i>${esc(t.name || it.tool)} · ${esc(catName(it.category))}${t.running?.length ? ' · <span class="running">运行中</span>' : ''}</span></span>
            <span class="row-size">${size}</span><span class="go">${ICON.chev}</span>
          </button>`;
        row.querySelector('input').addEventListener('change', () => toggle(it.id));
        row.querySelector('button').addEventListener('click', () => openDetail(it.id, '.row'));
        linkHover(row, '.tm-item');
        grp.append(row);
      }
      list.append(grp);
    }
  }

  // 两处预览都绑定到对应的 DOM 容器；换档、返回或关闭弹窗后，旧请求不能覆盖新结果。
  async function preview(container, body, limit = 10) {
    container.textContent = '正在核对待清理的文件和目录…';
    try {
      const plan = await api('/api/preview', body);
      if (!container.isConnected) return;
      const samples = plan.items.flatMap((it) => it.samples).sort((a, b) => b.size - a.size).slice(0, limit);
      container.innerHTML = `<strong>共 ${plan.count.toLocaleString()} 个文件/目录，预计释放 ${fmt(plan.size)}，安全拦截 ${plan.blocked}</strong>`;
      if (samples.length) {
        const list = el('ol', 'samples');
        for (const x of samples) list.append(el('li', '', `<code>${esc(x.path)}</code><span>${fmt(x.size)}</span>`));
        container.append(el('div', 'muted', `按体积排序 · 前 ${samples.length} 条`), list);
      }
    } catch (e) {
      container.textContent = `暂时无法预览：${e.message}`;
    }
  }

  function showProcesses(host, items) {
    const running = [...new Set(items.map((it) => it.tool))].map((k) => S.tools[k]).filter((t) => t?.running?.length);
    host.replaceChildren();
    if (!running.length) return;
    const names = running.map((t) => items.length === 1 ? `${t.name}（${t.running.join('、')}）` : t.name);
    const note = el('div', 'd-note', `${ICON.warn}<div>${esc(names.join('、'))} 正在运行，建议退出后再清理，以免跳过占用中的文件。
      <button class="link">重新检测</button></div>`);
    const button = note.querySelector('button');
    button.addEventListener('click', async () => {
      button.disabled = true;
      button.textContent = '检测中…';
      const data = S.data;
      try {
        const { tools } = await api('/api/processes', {});
        if (S.data !== data) return;
        setTools(tools);
        renderTreemap();
        renderList();
        if (S.focus) showProcesses($('#detailProcesses'), [S.byId[S.focus]]);
        const dialogHost = $('dialog[open] .processes');
        if (dialogHost) showProcesses(dialogHost, selectedItems());
        toast('进程状态已更新', 'success');
      } catch (e) {
        toast(e.message, 'error');
      } finally {
        button.disabled = false;
        button.textContent = '重新检测';
      }
    });
    host.append(note);
  }

  async function copyPath(path) {
    try {
      await navigator.clipboard.writeText(path);
    } catch {
      const field = el('textarea', 'copy-field');
      const prev = document.activeElement;
      field.value = path;
      field.readOnly = true;
      document.body.append(field);
      try {
        field.select();
        if (!document.execCommand('copy')) throw new Error();
      } catch {
        return toast('复制失败，请手动选择路径复制', 'error');
      } finally {
        field.remove();
        prev?.focus({ preventScroll: true });
      }
    }
    toast('路径已复制', 'success');
  }

  function ageChart(it) {
    if (!it.selectable || !it.age_by) return '';
    const age = ageOf(it);
    const index = ageIndex(age);
    const max = Math.max(...it.buckets, 1);
    const options = AGE_STEPS.includes(age) ? AGE_STEPS : [...AGE_STEPS, age].sort((a, b) => a - b);
    const bars = it.buckets.map((b, i) => {
      const step = AGE_STEPS[i];
      const percent = it.total ? (100 * b / it.total).toFixed(1) : 0;
      const title = `清理 ≥ ${step} 天前：${fmt(b)}（占本项 ${percent}%）`;
      return `<button data-age="${step}" class="${i === index ? 'on' : ''}" aria-pressed="${i === index}" title="${title}" aria-label="${title}">
        <span style="height:${Math.max(4, b / max * 100)}%"></span><small>${AGE_SHORT[i]}</small>
      </button>`;
    });
    return `<div class="age-box">
      <div class="age-head"><b>时间筛选</b>${age !== it.default_age ? '<button id="resetAge" class="link">恢复默认</button>' : ''}</div>
      <label>只清理 <select class="input" id="ageSel">${options.map((s) => `<option value="${s}" ${s === age ? 'selected' : ''}>${ageLabel(s)}</option>`).join('')}</select> ${it.age_by === 'entry' ? '没有再使用过的内容' : '没有再修改过的文件'}</label>
      <div class="age-caption">清理该时间点及更早内容可释放的空间${age !== AGE_STEPS[index] ? `（按 ${ageLabel(AGE_STEPS[index])} 档估算）` : ''}</div>
      <div class="age-bars">${bars.join('')}</div>
    </div>`;
  }

  function renderDetail() {
    const v = $('#viewDetail');
    const it = S.byId[S.focus];
    if (!it) { v.hidden = true; v.replaceChildren(); $('#viewList').hidden = false; return; }
    $('#viewList').hidden = true;
    v.hidden = false;
    const t = S.tools[it.tool] || {};
    const c = cleanable(it);
    const sel = S.selected.has(it.id);
    const pathRows = it.paths.map((p, i) => `<div class="path"><span>${esc(p)}</span><button data-copy="${i}">复制</button><button data-reveal="${i}">打开</button></div>`);
    const expandLabel = `展开全部 ${it.paths.length} 个位置`;
    const note = it.note ? `<div class="d-note info">${ICON.info}<div>${esc(it.note)}</div></div>` : '';
    const top = it.top?.length ? `<div class="d-sec"><h4>${it.mode === 'old_versions' ? '各版本' : '占用最大的内容'}</h4><table class="top">${it.top.map((x) => `<tr class="${x.cleanable || it.mode === 'keep' ? '' : 'keep'}"><td title="${esc(x.name)}">${esc(x.name)}</td><td>${x.cleanable || it.mode === 'keep' ? ago(x.mtime) : (it.mode === 'old_versions' ? '保留（最新）' : '保留')}</td><td>${fmt(x.size)}</td></tr>`).join('')}</table></div>` : '';
    v.innerHTML = `<button class="d-back" id="dBack">${ICON.back}清理建议</button>
      <div class="d-body">
        <div class="d-tool"><span class="dot" style="background:${t.color}"></span>${esc(t.name || it.tool)}</div>
        <div class="d-name">${esc(it.name)}</div>
        <div class="badges"><span><i class="dot" style="background:var(--p${it.priority})"></i>${prioLabel(it.priority)}</span><span><i class="dot" style="background:${CAT_COLORS[it.category]}"></i>${esc(catName(it.category))}</span><span class="muted">${it.files.toLocaleString()} 个文件 · 最近 ${ago(it.newest)}</span></div>
        <div class="d-nums"><div class="d-num"><div class="l">总占用</div><div class="v">${fmt(it.total)}</div></div>
          <div class="d-num"><div class="l">${it.selectable ? '可清理' : '清理状态'}</div><div class="v" style="color:${it.selectable ? 'var(--text)' : 'var(--text-3)'}">${it.selectable ? fmt(c) : '仅查看'}</div></div></div>
        <div id="detailProcesses"></div>
        <div class="d-sec"><h4>这是什么</h4><p>${esc(it.desc)}</p></div>
        <div class="d-sec"><h4>清理后</h4><p>${esc(it.impact)}</p></div>
        ${note}${ageChart(it)}
        ${c > 0 ? '<div class="d-sec"><button class="btn btn-sm" id="dPreview">预览待清理明细</button><div class="preview" id="detailPreview" role="status"></div></div>' : ''}
        ${top}
        <div class="d-sec"><h4>位置</h4><div class="paths">
          ${pathRows.slice(0, PATH_LIMIT).join('')}
          ${pathRows.length > PATH_LIMIT ? `
            <button class="link" id="dPaths" aria-expanded="false" aria-controls="extraPaths">${expandLabel}</button>
            <div class="paths" id="extraPaths" hidden>${pathRows.slice(PATH_LIMIT).join('')}</div>` : ''}
        </div></div>
        <div class="d-actions">${it.selectable
          ? `<button class="btn ${sel ? '' : 'btn-primary'}" id="dToggle" ${c > 0 || sel ? '' : 'disabled'}>${sel ? '移出清理' : c > 0 ? `加入清理 · ${fmt(c)}` : '当前没有可清理的内容'}</button>`
          : `<button class="btn" disabled>${it.priority === 5 ? '未识别，不提供清理' : '建议保留，不提供清理'}</button>`}</div>
      </div>`;
    showProcesses($('#detailProcesses'), [it]);
    $('#dBack').addEventListener('click', closeDetail);
    $('#dToggle')?.addEventListener('click', () => toggle(it.id));
    $('#dPreview')?.addEventListener('click', async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      await preview($('#detailPreview'), requestItem(it));
      button.disabled = false;
    });

    const setAge = (days, focus) => {
      if (!isUInt(days)) return toast('请选择有效的天数', 'error');
      if (days === it.default_age) delete S.ages[it.id];
      else S.ages[it.id] = days;
      store.set('ages', S.ages);
      if (!cleanable(it)) S.selected.delete(it.id);
      renderAll();
      $(focus)?.focus({ preventScroll: true });
    };
    $('#ageSel')?.addEventListener('change', (e) => setAge(Number(e.target.value), '#ageSel'));
    $('#resetAge')?.addEventListener('click', () => setAge(it.default_age, '#ageSel'));
    v.querySelectorAll('[data-age]').forEach((b) => {
      b.addEventListener('click', () => setAge(Number(b.dataset.age), `[data-age="${b.dataset.age}"]`));
    });
    $('#dPaths')?.addEventListener('click', (e) => {
      const extra = $('#extraPaths');
      extra.hidden = !extra.hidden;
      e.currentTarget.setAttribute('aria-expanded', !extra.hidden);
      e.currentTarget.textContent = extra.hidden ? expandLabel : '收起';
    });
    v.querySelectorAll('[data-copy]').forEach((b) => {
      b.addEventListener('click', () => copyPath(it.paths[Number(b.dataset.copy)]));
    });
    v.querySelectorAll('[data-reveal]').forEach((b) => {
      b.addEventListener('click', async () => {
        try {
          const result = await api('/api/reveal', { id: it.id, index: Number(b.dataset.reveal) });
          if (!result.ok) toast('无法打开该位置', 'error');
        } catch (e) { toast(e.message, 'error'); }
      });
    });
  }

  function renderFoot() {
    const sel = selectedItems();
    const size = sel.reduce((a, i) => a + cleanable(i), 0);
    const hidden = sel.filter((i) => !matches(i)).length;
    $('#selCount').textContent = sel.length ? `已选 ${sel.length} 项${hidden ? `（含筛选外 ${hidden} 项）` : ''}` : '未选择';
    if (S.data) $('#segMode [data-v="recycle"]').textContent = '移到' + trashName();
    $('#btnScan').disabled = S.busy;
    $('#btnExport').disabled = !S.data || S.busy;
    $('#selSize').textContent = fmt(size);
    const b = $('#btnClean');
    b.disabled = !sel.length || !size || S.busy || Boolean(S.retry);
    b.className = 'btn btn-lg ' + (S.mode === 'delete' ? 'btn-danger-solid' : 'btn-primary');
    b.textContent = S.mode === 'delete' ? '永久删除' : '开始清理';
  }

  function renderAll() {
    if (!S.data) return;
    renderStats();
    renderLegend();
    renderTreemap();
    renderList();
    renderDetail();
    renderFoot();
  }

  // ------------------------------------------------------------ 交互
  function toggle(id) {
    const it = S.byId[id];
    if (!it || !cleanable(it)) return;
    if (S.selected.has(id)) S.selected.delete(id); else S.selected.add(id);
    const selected = S.selected.has(id);
    const key = `[data-id="${CSS.escape(id)}"]`;
    const cb = $(`.row${key} input`);
    if (cb) cb.checked = selected;
    const tile = $(`.tm-item${key}`);
    tile?.classList.toggle('sel', selected);
    const check = tile?.querySelector('.tm-check');
    if (check) {
      check.title = selected ? '移出清理' : '加入清理';
      check.setAttribute('aria-pressed', selected);
    }
    if (id === S.focus) {
      $('#dToggle').classList.toggle('btn-primary', !selected);
      $('#dToggle').textContent = selected ? '移出清理' : `加入清理 · ${fmt(cleanable(it))}`;
    }
    renderStats();
    renderFoot();
  }

  function openDetail(id, origin) {
    hideTip();
    S.focus = id;
    S.origin = origin;
    document.querySelectorAll('.linked, .tm-item.focus').forEach((e) => e.classList.remove('linked', 'focus'));
    $(`.tm-item[data-id="${CSS.escape(id)}"]`)?.classList.add('focus');
    renderDetail();
    $('#viewDetail').scrollTop = 0;
    $('#dBack').focus();
  }

  function closeDetail() {
    const source = $(`${S.origin}[data-id="${CSS.escape(S.focus)}"] button`);
    S.focus = null;
    $('#viewDetail').replaceChildren();
    renderDetail();
    $('.tm-item.focus')?.classList.remove('focus');
    (source || $('#search')).focus();
  }

  function quickSelect(level) {
    S.selected.clear();
    if (level) {
      for (const it of S.items) {
        if (matches(it) && it.priority <= level && cleanable(it) > 0) S.selected.add(it.id);
      }
    }
    renderAll();
  }

  function updateFilters() {
    const search = $('#search').value;
    S.query = search.trim().toLowerCase();
    S.onlyClean = $('#onlyClean').checked;
    $('#clearSearch').hidden = !search;
    $('#searchHint').hidden = Boolean(search);
    S.filteredClosed.clear();
    S.focus = null;
    renderAll();
    $('#list').scrollTop = 0;
  }

  function clearFilters() {
    $('#search').value = '';
    $('#onlyClean').checked = false;
    S.facet = null;
    updateFilters();
    $('#search').focus();
  }

  function exitZoom() {
    S.zoom = null;
    updateFilters();
    $('#segColor .active').focus();
  }

  function bindSeg(id, key) {
    const buttons = [...document.querySelectorAll(`#${id} button`)];
    function sync() {
      for (const b of buttons) {
        const active = b.dataset.v === S[key];
        b.setAttribute('role', 'tab');
        b.setAttribute('aria-selected', active);
        b.tabIndex = active ? 0 : -1;
        b.classList.toggle('active', active);
      }
    }
    if (!buttons.some((b) => b.dataset.v === S[key])) S[key] = buttons[0].dataset.v;
    sync();
    buttons.forEach((b, i) => {
      b.addEventListener('keydown', (e) => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
        e.preventDefault();
        const n = buttons.length;
        const next = e.key === 'Home' ? 0 : e.key === 'End' ? n - 1 : (i + (e.key === 'ArrowLeft' ? -1 : 1) + n) % n;
        buttons[next].focus();
        buttons[next].click();
      });
      b.addEventListener('click', () => {
        if (S[key] === b.dataset.v) return;
        S[key] = b.dataset.v;
        sync();
        if (key === 'mode') {
          $('#segMode').classList.toggle('seg-danger', S.mode === 'delete');
          renderFoot();
          return;
        }
        store.set(key, S[key]);
        if (!S.data) return;
        if (key === 'colorBy') {
          S.facet = null;
          renderLegend();
          renderList();
          renderFoot();
        }
        renderTreemap();
      });
    });
  }

  function toast(msg, type = '') {
    const t = el('div', 'toast' + (type ? ' toast-' + type : ''), esc(msg));
    ($('.modal-overlay .toast-host') || $('#toasts')).append(t);
    requestAnimationFrame(() => t.classList.add('show'));
    setTimeout(() => { t.classList.remove('show'); setTimeout(() => t.remove(), 400); }, 2800);
  }

  function modal(html) {
    hideTip();
    setExportMenu(false);
    const dialog = el('dialog', 'modal-overlay', `<div class="modal confirm">${html}</div><div class="toast-host" role="status"></div>`);
    dialog.querySelector('.c-title').id = 'dialogTitle';
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-labelledby', 'dialogTitle');
    document.body.append(dialog);
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    dialog.addEventListener('cancel', (e) => { if (dialog.hasAttribute('aria-busy')) e.preventDefault(); });
    dialog.addEventListener('click', (e) => { if (e.target === dialog && !dialog.hasAttribute('aria-busy')) dialog.close(); });
    dialog.querySelector('[data-x]').addEventListener('click', () => dialog.close());
    dialog.showModal();
    return dialog;
  }

  function selectedItems() {
    return [...S.selected].map((id) => S.byId[id]).filter((i) => i && cleanable(i) > 0);
  }

  function confirmClean() {
    const sel = selectedItems();
    if (!sel.length || S.busy) return;
    const size = sel.reduce((a, i) => a + cleanable(i), 0);
    const mode = S.mode;
    const del = mode === 'delete';
    const action = del ? '永久删除' : `移到${esc(trashName())}`;
    const cautious = sel.filter((i) => i.priority === 3);
    const items = sel.map(requestItem);
    const dialog = modal(`<div class="c-icon ${del ? 'danger' : ''}">${ICON.trash}</div>
      <div class="c-title">${action} ${sel.length} 项？</div>
      <div class="modal-body">
        <div class="muted">按扫描结果估算 ${fmt(size)}</div>
        <div class="c-items">${sel.map((i) => `<div class="c-item"><span class="dot" style="background:${prioColor(i.priority)}"></span><span class="n">${esc(toolName(i.tool))} · ${esc(i.name)}${ageOf(i) ? `（${ageLabel(ageOf(i))}）` : ''}</span><span class="s">${fmt(cleanable(i))}</span></div>`).join('')}</div>
        <div class="preview" role="status"></div>
        <div class="processes"></div>
        ${cautious.length ? `<div class="c-warn">包含 <b>${cautious.length} 项谨慎清理</b>的内容（${cautious.map((i) => esc(i.name)).join('、')}），删除后无法找回或需要重新下载。</div>` : ''}
        <div class="c-warn">${del ? '永久删除后无法撤销，请确认上述内容不再需要。' : `清空${esc(trashName())}后才会真正释放这部分磁盘空间。`}</div>
      </div>
      <div class="modal-footer"><button class="btn" data-x autofocus>取消</button><button class="btn ${del ? 'btn-danger-solid' : 'btn-primary'}" data-ok>${action}</button></div>`);
    showProcesses(dialog.querySelector('.processes'), sel);
    preview(dialog.querySelector('.preview'), { items }, 3);
    const ok = dialog.querySelector('[data-ok]');
    ok.addEventListener('click', async () => {
      dialog.setAttribute('aria-busy', 'true');
      dialog.querySelector('[data-x]').disabled = true;
      ok.disabled = true;
      try {
        const r = await api('/api/clean', { mode, items });
        if (!r.ok) return toast('预览、扫描或清理尚未结束，请稍后重试', 'error');
        dialog.close();
        await waitIdle({ cleaned: true });
      } catch (e) {
        // 响应丢失时无法判断服务端是否已经执行；关闭确认，仅读取最新状态。
        dialog.close();
        toast(e.message + '，请核对最新扫描结果', 'error');
        await waitIdle();
      } finally {
        dialog.removeAttribute('aria-busy');
        dialog.querySelector('[data-x]').disabled = false;
        ok.disabled = false;
      }
    });
  }

  function showReport(rep) {
    for (const x of rep.items) if (!x.failed) S.selected.delete(x.id);
    // 移到回收位置的文件仍占用磁盘，不计入已释放。
    if (rep.mode === 'delete') S.freed += rep.freed;
    else S.recycled += rep.freed;
    renderAll();
    const failed = rep.items.filter((x) => x.failed);
    const blocked = rep.items.reduce((sum, x) => sum + x.blocked, 0);
    modal(`<div class="c-icon ${failed.length || blocked ? '' : 'ok'}">${failed.length || blocked ? ICON.info : ICON.ok}</div>
      <div class="c-title">${rep.mode === 'delete' ? '已释放' : `已移到${esc(trashName())}`} ${fmt(rep.freed)}</div>
      <div class="modal-body">
        <div class="c-items">${rep.items.map((x) => `<div class="c-item"><span class="n">${esc(x.name)}${x.failed ? `<div class="e">${x.failed} 个文件被占用或无权限，已跳过</div>` : ''}</span><span class="s">${fmt(x.freed)}</span></div>`).join('')}</div>
        ${blocked ? `<div class="c-warn">安全拦截 ${blocked} 项，未清理。</div>` : ''}
        ${failed.length ? `<div class="c-warn">部分文件没有删除，通常是对应软件正在运行。退出软件后可以再清理一次。</div><div class="c-errs">${esc(failed.flatMap((x) => x.errors).slice(0, 12).join('\n'))}</div>` : ''}
        ${rep.mode !== 'delete' ? `<div class="c-warn">清空${esc(trashName())}后才会真正释放这部分磁盘空间。</div>` : ''}
      </div>
      <div class="modal-footer"><button class="btn btn-primary" data-x>完成</button></div>`);
  }

  // ------------------------------------------------------------ 扫描与轮询
  function setTools(tools) {
    S.data.tools = tools;
    S.tools = Object.fromEntries(tools.map((t) => [t.key, t]));
  }

  function loadResult(data, first) {
    if (!data.items) throw new Error('暂时没有扫描结果，请重新扫描');
    S.data = data;
    S.items = data.items;
    S.byId = Object.fromEntries(data.items.map((i) => [i.id, i]));
    setTools(data.tools);
    for (const id of S.selected) if (!S.byId[id] || !cleanable(S.byId[id])) S.selected.delete(id);
    if (S.focus && !S.byId[S.focus]) S.focus = null;
    if (S.zoom && !S.items.some(inZoom)) S.zoom = null;
    if (first) for (const it of S.items) if (it.priority === 1 && cleanable(it) > 0) S.selected.add(it.id);
  }

  async function poll() {
    for (;;) {
      const st = await api('/api/status');
      if (!st.busy) return st;
      const cleaning = st.clean.phase === 'cleaning';
      const job = cleaning ? st.clean : st.scan;
      $('#ovTitle').textContent = cleaning ? '正在清理…' : '正在扫描 AI 工具的数据…';
      $('#ovBar').style.width = (job.total ? job.done / job.total * 100 : 0) + '%';
      $('#ovSub').textContent = job.current ? `${job.current}（${job.done}/${job.total}）` : `${job.done}/${job.total}`;
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
  }

  async function waitIdle({ first = false, rescan = false, cleaned = false } = {}) {
    if (S.busy) return;
    S.busy = true;
    S.retry = null;
    renderFoot();
    const ov = $('#overlay');
    $('#treemap').inert = true;
    ov.hidden = false;
    ov.classList.remove('error');
    $('#btnRetry').hidden = true;
    $('#ovTitle').textContent = cleaned ? '正在清理…' : '正在扫描 AI 工具的数据…';
    $('#ovSub').textContent = '';
    $('#ovBar').style.width = '0%';
    try {
      // 首次打开复用五分钟内的结果；清理后的重试只读取状态，绝不重新提交清理。
      if (first && !rescan) {
        await poll();
        const cached = await api('/api/result');
        if (cached.items && Date.now() / 1000 - cached.scanned_at < 300) {
          loadResult(cached, true);
          renderAll();
          ov.hidden = true;
          return;
        }
        rescan = true;
      }
      if (rescan) {
        const r = await api('/api/scan', {});
        if (!r.ok) throw new Error('已有任务正在运行，请稍后重试');
        rescan = false;
      }
      const st = await poll();
      loadResult(await api('/api/result'), first);
      if (cleaned && st.clean.report) showReport(st.clean.report);
      else renderAll();
      ov.hidden = true;
    } catch (e) {
      S.retry = () => waitIdle({ first, rescan, cleaned });
      ov.classList.add('error');
      $('#ovTitle').textContent = '无法更新扫描结果';
      $('#ovSub').textContent = e.message;
      $('#btnRetry').hidden = false;
      $('#btnRetry').focus();
    } finally {
      S.busy = false;
      $('#treemap').inert = !ov.hidden;
      renderFoot();
    }
  }

  // ------------------------------------------------------------ 导出
  function setExportMenu(open) {
    const menu = $('#exportMenu');
    menu.hidden = !open;
    $('#btnExport').setAttribute('aria-expanded', open);
    if (open) menu.querySelector('button').focus();
  }

  async function exportReport(format) {
    setExportMenu(false);
    $('#btnExport').focus();
    try {
      const blob = await api(`/api/export?format=${format}`, null, true);
      const link = el('a');
      link.href = URL.createObjectURL(blob);
      link.download = `aiclean.${format}`;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (e) { toast(e.message, 'error'); }
  }

  function bindExport() {
    const menu = $('#exportMenu');
    const button = $('#btnExport');
    button.addEventListener('click', () => setExportMenu(menu.hidden));
    const options = [...menu.querySelectorAll('button')];
    options.forEach((b) => b.addEventListener('click', () => exportReport(b.dataset.format)));
    menu.addEventListener('keydown', (e) => {
      if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
      e.preventDefault();
      const n = options.length;
      options[(options.indexOf(e.target) + (e.key === 'ArrowDown' ? 1 : n - 1)) % n].focus();
    });
    function dismiss(e) {
      if (!menu.hidden && !e.target.closest('.export')) setExportMenu(false);
    }
    document.addEventListener('click', dismiss);
    document.addEventListener('focusin', dismiss);
  }

  // ------------------------------------------------------------ 主题与事件
  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    $('#btnTheme').innerHTML = theme === 'dark' ? ICON.sun : ICON.moon;
    store.set('theme', theme);
    if (S.data) {
      renderStats();
      renderLegend();
      renderTreemap();
      renderList();
    }
  }

  function bind() {
    $('#btnScan').addEventListener('click', () => waitIdle({ rescan: true, first: !S.data }));
    $('#btnRetry').addEventListener('click', () => S.retry?.());
    $('#btnTheme').addEventListener('click', () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));
    $('#btnClean').addEventListener('click', confirmClean);
    $('#search').addEventListener('input', updateFilters);
    $('#onlyClean').addEventListener('change', updateFilters);
    $('#clearSearch').addEventListener('click', () => {
      $('#search').value = '';
      updateFilters();
      $('#search').focus();
    });
    $('#clearFilters').addEventListener('click', clearFilters);
    bindSeg('segColor', 'colorBy');
    bindSeg('segSize', 'sizeBy');
    bindSeg('segMode', 'mode');
    bindExport();
    document.querySelectorAll('[data-quick]').forEach((b) => b.addEventListener('click', () => quickSelect(Number(b.dataset.quick))));
    document.addEventListener('keydown', (e) => {
      if (e.isComposing || $('dialog[open]')) return; // 原生对话框优先处理 Esc
      if (e.key === '/' && !e.metaKey && !e.ctrlKey && !e.altKey && !e.target.matches('input, textarea, select')) {
        e.preventDefault();
        setExportMenu(false);
        if (S.focus) closeDetail();
        $('#search').focus();
        $('#search').select();
      }
      if (e.key !== 'Escape') return;
      e.preventDefault();
      if (!$('#exportMenu').hidden) {
        setExportMenu(false);
        $('#btnExport').focus();
      } else if (S.focus) closeDetail();
      else if (hasFilters() || $('#search').value) clearFilters();
      else if (S.zoom) exitZoom();
    });
    let timer;
    new ResizeObserver(() => {
      clearTimeout(timer);
      timer = setTimeout(renderTreemap, 60);
    }).observe($('#treemap'));
  }

  const prefersDark = matchMedia('(prefers-color-scheme: dark)').matches;
  applyTheme(store.get('theme', prefersDark ? 'dark' : 'light'));
  bind();
  waitIdle({ first: true });
})();
