'use strict';

const vscode = require('vscode');
const { execFile, spawn } = require('child_process');

function detectHarness() {
  const host = vscode.env.appName.toLowerCase();
  return ['cursor', 'windsurf', 'trae', 'antigravity', 'kiro', 'qoder']
    .find(key => host.includes(key)) || 'vscode';
}

function command() {
  // Machine-scoped: a checkout's workspace settings must never choose the executable.
  const raw = vscode.workspace.getConfiguration('prune').get('command', '').trim();
  const unquote = value => value.replace(/^(["'])(.*)\1$/, '$2');
  const source = raw.match(/^("[^"]+"|'[^']+'|\S+)\s+(.*app\.py["']?)$/i);
  if (source) return [unquote(source[1]), unquote(source[2])];
  return [unquote(raw) || 'prune'];
}

function size(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) throw new Error('Invalid byte count');
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let unit = 0;
  while (bytes >= 1024 && unit < units.length - 1) {
    bytes /= 1024;
    unit++;
  }
  return `${bytes.toFixed(unit ? 1 : 0)} ${units[unit]}`;
}

function render(item, data, en) {
  const { harness, all, top_tools } = data;
  const total = en ? 'All' : '全部';
  const safe = en ? 'safe to clean' : '可安全清理';
  const tip = new vscode.MarkdownString();
  function scope(name, stats) {
    tip.appendMarkdown('**').appendText(name).appendMarkdown('**  \n');
    tip.appendText(`${size(stats.total_bytes)} · ${safe} ${size(stats.safe_bytes)}`)
      .appendMarkdown('\n\n');
  }
  scope(harness.name, harness);
  scope(en ? `All ${all.tool_count} AI tools` : `全部 ${all.tool_count} 个 AI 工具`, all);
  if (top_tools.length) {
    tip.appendMarkdown(en ? '**Top tools by size**\n' : '**占用空间前五名**\n');
    for (const tool of top_tools.slice(0, 5)) {
      tip.appendMarkdown('\n- ').appendText(`${tool.name} · ${size(tool.total_bytes)}`);
    }
  }
  if (data.stale) tip.appendMarkdown(en ? '\n\nCached · refreshing…' : '\n\n缓存数据 · 刷新中…');
  tip.appendMarkdown(en ? '\n\nClick to open Prune Visual UI' : '\n\n点击打开 Prune 可视化界面');
  item.tooltip = tip;
  item.text = `$(database) Prune · ${harness.name} ${size(harness.total_bytes)}`
    + ` | ${total} ${size(all.total_bytes)} (↓${size(all.safe_bytes)})`;
}

function activate(context) {
  const item = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 10);
  item.command = 'prune.openUi';
  item.text = '$(database) Prune …';
  item.show();
  const harness = detectHarness();
  let timer, pending, seconds, lang;
  let generation = 0;

  function unavailable(error) {
    const en = lang === 'en';
    const missing = error.code === 'ENOENT';
    item.text = '$(database) Prune · ' + (missing
      ? (en ? 'Not installed' : '未安装') : (en ? 'Unavailable' : '暂不可用'));
    item.tooltip = en ? 'Install prune-ai or check the prune.command setting.'
      : '请安装 prune-ai 或检查 prune.command 设置。';
  }

  function refresh(force = false, retryStale = true) {
    clearTimeout(timer);
    const id = ++generation;
    pending?.kill();
    const [file, ...args] = command();
    args.push('--statusline', '--harness', harness, '--status-format', 'json',
      '--ttl', String(seconds), '--lang', lang);
    if (force) args.push('--refresh');
    try {
      pending = execFile(file, args, { shell: false, windowsHide: true, timeout: 90000 },
        (error, stdout) => {
          if (id !== generation) return;
          pending = undefined;
          let retry = false;
          try {
            if (error) throw error;
            const data = JSON.parse(stdout);
            render(item, data, lang === 'en');
            // Stale reads already start one background scan. Pick up its result promptly.
            retry = data.stale && retryStale;
          } catch (err) { unavailable(err); }
          timer = setTimeout(() => refresh(false, !retry), retry ? 5000 : seconds * 1000);
        });
    } catch (error) {
      pending = undefined;
      unavailable(error);
      timer = setTimeout(refresh, seconds * 1000);
    }
  }

  function start() {
    const config = vscode.workspace.getConfiguration('prune');
    lang = config.get('lang', 'zh');
    seconds = Math.min(2147483, Math.max(30, Math.round(config.get('refreshSeconds', 180))));
    refresh();
  }

  function openUi() {
    const [file, ...args] = command();
    const failed = () => vscode.window.showWarningMessage(lang === 'en'
      ? 'Cannot open Prune. Install prune-ai or check prune.command.'
      : '无法打开 Prune，请安装 prune-ai 或检查 prune.command。');
    try {
      const child = spawn(file, [...args, '--open-ui'],
        { detached: true, stdio: 'ignore', windowsHide: true, shell: false });
      child.once('error', failed);
      child.once('exit', code => { if (code) failed(); });
      child.unref();
    } catch { failed(); }
  }

  context.subscriptions.push(
    item,
    vscode.commands.registerCommand('prune.openUi', openUi),
    vscode.commands.registerCommand('prune.refresh', () => refresh(true)),
    vscode.workspace.onDidChangeConfiguration(event => {
      if (event.affectsConfiguration('prune')) start();
    }),
    { dispose() { generation++; clearTimeout(timer); pending?.kill(); } }
  );
  start();
}

module.exports = { activate };
