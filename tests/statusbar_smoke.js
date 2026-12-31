// Exercise the real activation code without an editor, timer, subprocess or home directory.
'use strict';
const assert = require('node:assert/strict');
const src = require('node:fs').readFileSync(require.resolve('../extensions/prune-statusbar/extension.js'), 'utf8');
const hosts = { Cursor: 'cursor', Windsurf: 'windsurf', 'TRAE SOLO': 'trae', Trae: 'trae',
  Antigravity: 'antigravity', Kiro: 'kiro', Qoder: 'qoder', Code: 'vscode' };

for (const [appName, key] of Object.entries(hosts)) {
  const commands = {}, item = { show() { this.visible = true; } }, config = {};
  let request, timer, launch, changed;
  const vscode = {
    env: { appName }, StatusBarAlignment: { Right: 2 },
    window: { createStatusBarItem(alignment) { assert.equal(alignment, 2); return item; } },
    MarkdownString: class {
      value = '';
      appendText(t) { this.value += t; return this; }
      appendMarkdown(t) { this.value += t; return this; }
    },
    workspace: {
      getConfiguration: () => ({ get: (k, fallback) => config[k] ?? fallback }),
      onDidChangeConfiguration(f) { changed = f; }
    },
    commands: { registerCommand(name, f) { commands[name] = f; } }
  };
  const child = {
    execFile(file, args, opts, done) {
      request = { file, args: [...args], opts, done };
      return { kill() {} };
    },
    spawn(file, args, opts) {
      launch = { file, args: [...args], opts };
      return { once() {}, unref() { launch.unref = true; } };
    }
  };
  const context = { subscriptions: [] }, test = {
    module: {}, require: id => ({ vscode, child_process: child })[id],
    setTimeout(fn, delay) { timer = { fn, delay }; },
    clearTimeout() { timer = null; }
  };
  require('node:vm').runInNewContext(src, test);
  test.module.exports.activate(context);
  assert(item.visible);
  assert.equal(request.file, 'prune');
  assert.equal(request.opts.shell, false);
  assert.deepEqual(request.args, ['--statusline', '--harness', key, '--status-format', 'json',
    '--ttl', '180', '--lang', 'zh']);

  const data = JSON.stringify({
    harness: { name: appName, total_bytes: 2048, safe_bytes: 0 },
    all: { tool_count: 28, total_bytes: 3072, safe_bytes: 1024 },
    top_tools: [{ name: 'Codex', total_bytes: 2048 }], stale: true
  });
  request.done(null, data);
  assert.equal(item.text, '$(database) Prune · ' + appName + ' 2.0 KB | 全部 3.0 KB (↓1.0 KB)');
  assert.match(item.tooltip.value, /Codex/);
  assert.equal(timer.delay, 5000);
  timer.fn();
  request.done(null, data);
  assert.equal(timer.delay, 180000);

  config.command = '"C:\\Program Files\\Python\\python.exe" "C:\\Prune Source\\app.py"';
  config.lang = 'en';
  config.refreshSeconds = 5;
  changed({ affectsConfiguration: () => true });
  assert.equal(request.file, 'C:\\Program Files\\Python\\python.exe');
  assert.equal(request.args[0], 'C:\\Prune Source\\app.py');
  assert(request.args.includes('30'));
  request.done(null, data);
  assert.match(item.tooltip.value, /All 28 AI tools/);
  commands[item.command]();
  assert.equal(launch.file, request.file);
  assert.deepEqual(launch.args, [request.args[0], '--open-ui']);
  assert(launch.unref && launch.opts.detached && launch.opts.shell === false);
  commands['prune.refresh']();
  assert(request.args.includes('--refresh'));
  request.done({ code: 'ENOENT' });
  assert.match(item.text, /Not installed/);
  context.subscriptions.at(-1).dispose();
  assert.equal(timer, null);
}
