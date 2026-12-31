"""Build the three README GIFs with Pillow, Node Playwright and local Chromium.

Run python3 tools/make_harness_demos.py. Set PLAYWRIGHT_MODULE and CHROMIUM
to explicit local paths if necessary. The install scene needs native Codex;
both the checkout copy and all CLI homes are disposable. No downloads.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aicleaner.demo import f


def isolated(root):
    home = root / "home"
    for name in (".claude", ".codex", ".gemini"):
        (home / name).mkdir(parents=True)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "LANG", "TMPDIR") if k in os.environ}
    return dict(env, HOME=str(home), USERPROFILE=str(home), CODEX_HOME=str(home / ".codex"),
                AICLEAN_FAKE_ROOT=str(root), PRUNE_HARNESS="codex", PYTHONUTF8="1")


def install(root):
    """Only show detected rows from the CLI. Fail rather than simulate a plugin."""
    env = isolated(root)
    src = root / "prune"
    for name in ("app.py", "plugin.json", "mcp_config.json", ".mcp.json",
                 "assets/icon.png", "assets/logo.svg", "assets/mark.svg", ".agents/plugins",
                 ".codex-plugin", "aicleaner", "skills", "rules", "web"):
        source, target = ROOT / name, src / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copyfile(source, target)
    scenes = []
    for apply in (False, True):
        args = ["--install-harness", "all", "--with-statusline", "--json"]
        if apply:
            args.append("--yes")
        run = subprocess.run([sys.executable, "-B", "app.py", *args], env=env, cwd=src,
                             stdout=subprocess.PIPE, timeout=90)
        data = json.loads(run.stdout)
        if run.returncode or data["dry_run"] == apply:
            raise RuntimeError(data)
        rows = [r for r in data["results"] if r["status"] == "detected"]
        for host, component in (("antigravity", "plugin"), ("claude_code", "statusLine"), ("codex", "plugin")):
            row = next((r for r in rows if (r["harness"], r["component"]) == (host, component)), None)
            if not row or row["action"] != ("installed" if apply else "would_install"):
                raise RuntimeError(f"Missing native result for {host}/{component}: {rows}")
        if sys.platform == "darwin" and not apply:
            bundled = ("/Applications/ChatGPT.app/Contents/Resources/codex-cli/"
                       "CodexCLI.app/Contents/MacOS/codex")
            commands = next(r["commands"] for r in rows if r["harness"] == "codex")
            if commands[0][0] != bundled:
                raise RuntimeError("The demo requires the ChatGPT.app bundled Codex on macOS")
        scenes.append({"prompt": "prune " + " ".join(args), "rows": rows})
    return scenes


def demo_data(root):
    # Sparse files. The app scans metadata, never reads or clears these files.
    env = isolated(root)
    for path, gb in (
        (".claude/cache/registry", 4), (".claude/downloads/example.zip", 2),
        (".codex/sessions/2026/12/14/archive.jsonl", 10), (".codex/cache/registry", 9),
        (".codex/log/export.log", 6), ("AppData/Roaming/Cursor/Cache/index", 3),
        (".gemini/antigravity/browser_recordings/sample.mp4", 3),
        ("AppData/Roaming/Code/logs/sample.log", 2), (".ollama/models/model", 4),
        (".cache/huggingface/hub/demo/model.bin", 5), (".npm/_npx/demo/package", 2),
    ):
        f(root / "home" / path, gb * 1024**3, age=45)
    return env


def encode(work, name, durations):
    # One palette avoids flickering text and lets GIF store just changed pixels.
    frames = []
    for i in range(len(durations)):
        with Image.open(work / f"{name}-{i}.png") as frame:
            frames.append(frame.convert("RGB"))
    strip = Image.new("RGB", (450, len(frames) * 280))
    for i, frame in enumerate(frames):
        strip.paste(frame.resize((450, 280), Image.Resampling.NEAREST), (0, i * 280))
    palette = strip.quantize(colors=192)
    images = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    path = work / f"demo-{name}.gif"
    images[0].save(path, save_all=True, append_images=images[1:], loop=0, duration=durations, disposal=1)
    with Image.open(path) as gif:
        for i in range(gif.n_frames):
            gif.seek(i)
            gif.load()
        limit = 1_500_000 if name == "mcp-app" else 600_000
        print(path.name, gif.size, gif.n_frames, "frames", path.stat().st_size, "bytes")
        if path.stat().st_size >= limit or (name == "mcp-app" and not 40 <= gif.n_frames <= 70):
            raise ValueError(f"{name} outside GIF budget")
    return path


def main():
    home = Path.home()
    module = os.getenv("PLAYWRIGHT_MODULE") or next(
        home.glob(".npm/_npx/*/node_modules/playwright"), "playwright")
    shell = os.getenv("CHROMIUM") or next(
        home.glob("Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"), "")
    with tempfile.TemporaryDirectory(prefix="prune-demos-") as tmp:
        work = Path(tmp).resolve()
        options = dict(module=str(module), chromium=str(shell), python=sys.executable,
                       scenes=install(work / "install"), work=str(work))
        env = demo_data(work / "scan")
        cache = "Library/Caches" if sys.platform == "darwin" else ".cache"
        env["PLAYWRIGHT_BROWSERS_PATH"] = os.getenv("PLAYWRIGHT_BROWSERS_PATH", str(home / cache / "ms-playwright"))
        result = subprocess.run(["node", "-e", RENDER], input=json.dumps(options), text=True,
                                cwd=ROOT, env=env, check=True,
                                stdout=subprocess.PIPE, timeout=120)
        output = [encode(work, name, times) for name, times in json.loads(result.stdout).items()]
        for path in output:
            shutil.copyfile(path, ROOT / "assets" / path.name)


RENDER = r"""
(async function main(){
  const cfg = JSON.parse(require("fs").readFileSync(0, "utf8"));
  const browser = await require(cfg.module).chromium.launch({executablePath: cfg.chromium || undefined});
  const page = await browser.newPage({viewport:{width:900,height:560}, locale:"zh-CN", colorScheme:"dark"});
  await page.route("**/*", route => route.abort());
  page.setDefaultTimeout(5000);
  page.on("pageerror", e => { throw e; });
  const times = {};
  async function shot(scene, ms) {
    const list = times[scene] ??= [];
    await page.screenshot({path:`${cfg.work}/${scene}-${list.length}.png`});
    list.push(ms);
  }
  async function frame(title, note, html) {
    await page.setContent(`<!doctype html><meta charset=utf-8><style>
      *{box-sizing:border-box}body{margin:0;background:#0d121b;color:#e3eaf5;
      font:15px/1.6 Menlo,Consolas,monospace;-webkit-font-smoothing:antialiased}
      header{height:40px;padding:0 18px;display:flex;align-items:center;gap:12px;
      color:#b5c3d6;background:#171e29;border-bottom:1px solid #293445;font:14px sans-serif}
      header i{border-radius:50%;width:10px;height:10px;margin-right:38px;
      background:#ec817d;box-shadow:17px 0 #e6c369,34px 0 #6dc196}
      small{margin-left:auto;color:#98acc8;font:13px sans-serif}
      b{color:#7ac4ff}em{color:#89dbb2;font-style:normal}u{color:#e8bc83;text-decoration:none}
      #mouse{position:fixed;left:-100px;top:-100px;z-index:5;pointer-events:none;
      filter:drop-shadow(1px 2px 2px #000)}
      iframe{display:block;width:100%;height:520px;border:0}
    </style>
    <header><i></i>${title}<small>${note}</small></header>${html}
    <svg id=mouse width=22 height=26><path fill=white stroke="#0a1120" stroke-width="1.5"
      d="M1 1L20 14L12 15L16 23L11 25L7 17L1 22Z"/></svg>`);
  }
  async function move(scene, from, to, steps=12) {
    for(let i=1;i<=steps;i++) {
      const t = (1-Math.cos(i*Math.PI/steps))/2;
      const [x,y] = from.map((a,k)=>Math.round(a+(to[k]-a)*t));
      await page.mouse.move(x,y);
      await page.evaluate(([x,y])=>{
        Object.assign(document.querySelector("#mouse").style,{left:x+"px",top:y+"px"});
      },[x,y]);
      await shot(scene, 60);
    }
  }

  async function app() {
    // Serve real resources and tools over stdio. The mock host paces only the
    // replies, so even tiny fixture scans have a frame per completed unit.
    // A real IDE process must not change the synthetic running-app hints.
    const entry="from aicleaner import scanner,mcp_server; scanner.running_processes=set; mcp_server.serve()";
    const child = require("child_process").spawn(cfg.python, ["-B","-c",entry],
      {stdio:["pipe","pipe","inherit"]});
    const lines = require("readline").createInterface({input:child.stdout})[Symbol.asyncIterator]();
    let seq = 0;
    async function rpc(method, params) {
      child.stdin.write(JSON.stringify({jsonrpc:"2.0",id:++seq,method,params})+"\n");
      const {result,error} = JSON.parse((await lines.next()).value);
      if(error || result.isError) throw Error(JSON.stringify(error || result.content));
      return result;
    }
    const scene="mcp-app";
    try {
      await rpc("initialize",{protocolVersion:"2025-11-25",capabilities:{}});
      const {contents} = await rpc("resources/read",{uri:"ui://prune/app.html"});
      const initial = await rpc("tools/call",{name:"open_prune_ui",arguments:{}});
      await frame("Prune　/　MCP App","空间占用　·　模拟数据",
        "<style>header{height:26px}iframe{height:534px}</style><iframe></iframe>");
      await page.evaluate(html=>{
        const iframe = document.querySelector("iframe");
        window.queue = [];
        addEventListener("message", e=>{
          if(e.source===iframe.contentWindow && e.data.jsonrpc==="2.0") queue.push(e.data);
        });
        iframe.srcdoc = html;
      },contents[0].text);
      const send = msg => page.evaluate(msg=>document.querySelector("iframe").contentWindow
        .postMessage({jsonrpc:"2.0",...msg},"*"),msg);
      async function receive() {
        await page.waitForFunction(()=>queue.length);
        return page.evaluate(()=>queue.shift());
      }
      const ui=page.frames()[1];
      let total, units=0, clicked=false;
      while(true) {
        const {id,method,params}=await receive();
        if(method==="ui/initialize") {
          await shot(scene,480);
          await send({id,result:{protocolVersion:params.protocolVersion,hostCapabilities:{serverTools:{}},
            hostContext:{theme:"dark",locale:"zh-CN"}}});
        } else if(method==="ui/notifications/initialized") {
          await send({method:"ui/notifications/tool-result",params:initial});
        } else if(method==="tools/call") {
          const {name}=params;
          if(!["app_scan_plan","app_scan_unit","inspect_cache_rule"].includes(name))
            throw Error("Unexpected tool: "+name);
          if(name==="app_scan_unit") {
            await page.waitForTimeout(100);
            await shot(scene,140);
            units++;
          }
          const result = await rpc(method,params);
          if(name==="app_scan_plan") total=result.structuredContent.units.length;
          await send({id,result});
          if(name==="inspect_cache_rule") break;
        }
        if(total && units===total && !clicked) {
          await ui.locator('#track[aria-valuenow="100"]').waitFor();
          await page.waitForTimeout(200);
          const tile=ui.locator('#map button[title*="Codex"][title*="日志"]').first();
          await tile.waitFor();
          await shot(scene,750);
          await page.screenshot({path:`${cfg.work}/map.png`});
          await ui.locator('#progress').waitFor({state:'hidden'});
          const {x,y,width,height}=await tile.boundingBox();
          const target=[x+width*.65,y+height*.7];
          await move(scene,[790,95],target,15);
          await shot(scene,370);
          await page.mouse.click(...target);
          clicked=true;
        }
      }
      await ui.locator("#detail").waitFor();
      await page.waitForTimeout(350);
      await shot(scene,2400);
    } finally {child.stdin.end();}
  }

  async function statusbar() {
    await frame("Workspace　/　visualize.py","状态栏预览　·　模拟数据",`<style>
      aside{float:left;width:190px;height:480px;background:#111822;color:#9daec2;
        border-right:1px solid #273041;padding:18px 22px;line-height:34px;font-size:14px}
      main{margin-left:190px}main div{display:inline-block;background:#182232;padding:8px 18px;
        border-top:2px solid #77bbef}pre{padding:10px 24px;font:16px/2 Menlo,monospace}
      footer{position:absolute;bottom:0;display:flex;align-items:center;width:100%;height:40px;
        background:#1b3d60;padding:0 12px;font:15px sans-serif}
      button{border:0;background:none;color:white;margin-left:auto;height:100%;padding:0 15px;
        font:600 16px sans-serif}button:hover{background:#355d85}button:active{background:#1671a8}
      section{display:none;position:absolute;right:13px;bottom:48px;width:345px;background:#1a2535;
        border:1px solid #3e526a;box-shadow:0 6px 24px #070d18;padding:16px 19px;font:15px/1.8 sans-serif}
      section span{float:right}hr{border:0;border-bottom:1px solid #33425a}
      button:hover+section{display:block}
      img{display:block;margin:auto;max-width:100%}
    </style>
    <aside>▾　WORKSPACE<br>　▸　data<br>　▸　charts<br>　<b>visualize.py</b><br>　README.md</aside>
    <main><div>visualize.py　 ×</div>
    <pre><small> 1　</small><b>from</b> pathlib <b>import</b> Path
<small> 2　</small>
<small> 3　</small><b>def</b> <em>sizes</em>(folder):
<small> 4　</small>    <b>for</b> file <b>in</b> folder.iterdir():
<small> 5　</small>        <b>if</b> file.is_file():
<small> 6　</small>            <b>yield</b> file.stat().st_size
<small> 7　</small>
<small> 8　</small>total = <em>sum</em>(sizes(Path(<u>"data"</u>)))
<small> 9　</small><em>print</em>(total)</pre></main>
    <footer>⑂　main　　 Python　　 UTF-8
      <button>Prune · 本会话 12 MB | Codex 25 GB | 全部 AI 50 GB</button>
      <section><b>Prune</b>　　 空间占用<hr>
      <span>12 MB</span>本会话<br><span>25 GB</span>Codex<br>
      <span>50 GB</span>全部 AI 工具<hr><em>点击打开 Prune 可视化界面</em></section>
    </footer>`);
    const url="data:image/png;base64,"+require("fs").readFileSync(cfg.work+"/map.png","base64");
    await page.evaluate(url=>{
      document.querySelector("button").onclick=()=>{document.body.innerHTML=`<img src="${url}">`;};
    },url);
    await page.mouse.move(420,217);
    await shot("statusbar",1000);
    await move("statusbar",[420,217],[875,544]);
    await shot("statusbar",1600);
    await page.mouse.down();
    await shot("statusbar",180);
    await page.mouse.up();
    await page.locator("img").waitFor();
    await shot("statusbar",2300);
  }

  async function terminal() {
    await page.setViewportSize({width:900,height:416});
    await frame("Terminal　/　Prune","临时目录　·　CLI 结果摘录",`<style>
      main{padding:20px 28px;font-size:16px}
      #prompt{color:#eaf1f9}#prompt:after{content:"▍";color:#82cbff}
      table{border-collapse:collapse;width:100%;margin-top:15px;text-align:left}
      td,th{height:34px;font-weight:400}th{color:#9baec7;border-bottom:1px solid #354354}
      pre{font:15px/1.6 Menlo,monospace;margin:14px 0 0;color:#9fcfff}
      td:last-child{color:#efc888}table.applied td:last-child{color:#88ddb4}
    </style>
    <main><em>❯ </em><span id=prompt></span><table></table><pre></pre></main>`);
    const prompt=page.locator("#prompt");
    for(const {prompt:text,rows} of cfg.scenes) {
      const current=await prompt.textContent();
      const start=text.startsWith(current) ? current.length : 0;
      for(let i=start;i<text.length;i+=3) {
        await prompt.evaluate((el,t)=>el.textContent=t,text.slice(0,i+3));
        await shot("install",65);
      }
      await shot("install",490);
      await page.evaluate(({rows,work})=>{
        const table=document.querySelector("table");
        table.innerHTML="<tr><th>harness</th><th>component</th><th>status</th><th>action</th></tr>";
        table.classList.toggle("applied",rows[0].action==="installed");
        for(const row of rows) {
          const tr=table.insertRow();
          for(const k of ["harness","component","status","action"]) tr.insertCell().textContent=row[k];
        }
        const {commands}=rows.find(r=>r.harness==="codex" && r.component==="plugin");
        document.querySelector("pre").textContent=commands.map(([bin,...args])=>
          "  codex "+args.map(a=>a.startsWith(work)?"./prune":a).join(" ")).join("\n");
      },{rows,work:cfg.work});
      await shot("install",2100);
    }
  }
  try {
    await app();
    await statusbar();
    await terminal();
    console.log(JSON.stringify(times));
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
"""


if __name__ == "__main__":
    main()
