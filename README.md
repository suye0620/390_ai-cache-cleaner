<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
    <img src="assets/hero-light.svg" width="100%" alt="Prune · AI 空间修剪 — 在本机审计 AI 编程工具的缓存、旧版产物与会话">
  </picture>
</p>

<p align="center">点开一个方块，看看谁占了空间、哪些文件可以回收、哪些需要留下。</p>

<p align="center">
  <a href="#安装与打开">安装与打开</a> ·
  <a href="#preview">界面预览</a> ·
  <a href="#核心能力">核心能力</a> ·
  <a href="#实时状态栏">实时状态栏</a> ·
  <a href="#产物与会话-review">产物与会话 Review</a> ·
  <a href="#agent-与-mcp">Agent 与 MCP</a> ·
  <a href="#安全设计">安全设计</a>
</p>

## 安装与打开

### 1. 桌面应用（无需配置环境）

从 [GitHub Releases](https://github.com/yoyo-wu98/390_ai-cache-cleaner/releases) 下载适合本机的文件，与同一版本的 `SHA256SUMS.txt` 核对后打开。

| 系统 | 打开方式 |
| --- | --- |
| macOS | 打开 `.dmg`，将 `Prune.app` 拖到「应用程序」。也可从 `.zip` 解压出 `.app`。 |
| Windows | 双击 `.exe`。 |
| Linux | 解压 `.tar.gz` 后运行 `./prune`，用默认浏览器查看。需要桌面入口时运行 `sh install-desktop.sh`。 |

### 2. 命令行 / 源码直接运行

**用 wheel。** 从同一发布页下载 wheel，在下载目录任选一种方式。需要 Python 3.10+，浏览器、CLI 和 MCP 只用标准库。

```sh
uvx --from ./prune_ai-2.1.0-py3-none-any.whl prune --demo  # 临时体验
pipx install ./prune_ai-2.1.0-py3-none-any.whl             # 安装到本机
```

**用安装脚本。** 先下载并查看脚本，再执行。脚本默认取最新发布，核对下载文件的 SHA-256，优先使用 uv 或 pipx 安装 wheel，否则安装对应平台的应用。可用环境变量 `PRUNE_VERSION=v2.1.0` 指定版本，`PRUNE_REPO=owner/repo` 切换发布仓库。

```sh
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/yoyo-wu98/390_ai-cache-cleaner/main/scripts/install.sh -o install.sh
sh install.sh
```

```powershell
# Windows PowerShell
irm https://raw.githubusercontent.com/yoyo-wu98/390_ai-cache-cleaner/main/scripts/install.ps1 -OutFile install.ps1
.\install.ps1
```

将安装目录加入 `PATH` 后，运行 `prune` 打开界面，或运行 `prune --demo` 先看模拟数据。wheel 另提供 `prune-demo` 和 `prune-mcp`，分别等同于 `prune --demo` 和 `prune --mcp`。

**已有源码。** 在仓库根目录运行以下任一命令（Windows 可将 `python3` 换为 `python`）。直接运行 `app.py` 或双击 `启动.bat` 时，已安装可选的 `pywebview` 则使用桌面窗口，否则使用浏览器。

```sh
python3 app.py --browser  # 在本机浏览器打开
python3 tools/preview.py  # 隔离演示，终端打印的 ai-outputs 路径可用于目录审计
python3 app.py --report   # 只读报告
```

演示结束后按 <kbd>Ctrl</kbd> + <kbd>C</kbd> 退出并移除临时目录。

### 3. 各 AI 工具一键接入（Harness / Plugin / MCP）

安装 CLI 后，先预览目标和路径。只用源码时，把下文的 `prune` 换成 `python3 app.py`，注册后保留源码目录。

```sh
prune --install-harness all          # 预览，不写文件
prune --install-harness all --yes    # 核对后，仅为已检测到的工具写入配置
```

也可以只选一项或多项，例如 `prune --install-harness codex --install-harness cursor`。点名的目标即使未检测到也可创建配置。变更已有配置前会在同目录备份为带时间戳的 `.prune.bak`；遇到符号链接或无法安全合并的配置会拒绝写入。安装不执行清理。

| 工具 | `--install-harness` 参数 | 安装位置或配置项 |
| --- | --- | --- |
| Antigravity | `antigravity` | 独立插件 `~/.gemini/config/plugins/prune/`，不读写 `~/.gemini/config/config.json` |
| Claude Code | `claude_code` | `~/.claude.json` → `mcpServers.prune`；可选[状态栏](#实时状态栏) |
| Claude Desktop | `claude_desktop` | `%APP_SUPPORT%/Claude/claude_desktop_config.json` → `mcpServers.prune` |
| Codex | `codex` | 优先从本地市场安装 `prune@prune-marketplace`；未找到 Codex CLI 时才写入 `~/.codex/config.toml` 的 `[mcp_servers.prune]` |
| Cursor | `cursor` | `~/.cursor/mcp.json` → `mcpServers.prune` |
| Windsurf | `windsurf` | `~/.codeium/windsurf/mcp_config.json` → `mcpServers.prune` |
| Trae / Trae CN / TRAE SOLO | `trae` | 按已安装版本定位，如 `%APP_SUPPORT%/Trae/User/mcp.json` → `mcpServers.prune` |
| VS Code | `vscode` | `%APP_SUPPORT%/Code/User/mcp.json` → `servers.prune`（stdio） |
| OpenCode | `opencode` | `~/.config/opencode/opencode.json` → `mcp.prune`（local） |

`%APP_SUPPORT%` 指 macOS 的 `~/Library/Application Support`、Windows 的 `%APPDATA%` 或 Linux 的 `$XDG_CONFIG_HOME`（默认 `~/.config`）。

<p align="center">
  <img src="assets/demo-install.gif" width="900" alt="命令行先预览接入项，确认后在临时目录安装 Codex 和 Antigravity 插件及 Claude Code 状态栏">
  <br><sub>接入演示 · 临时目录中的 CLI 结果，使用 <code>--with-statusline</code> 一并配置 Claude Code 状态栏。</sub>
</p>

**打开界面。** 重启客户端，确认 MCP 工具列表中有 `open_prune_ui`，然后说「打开 Prune 可视化界面，只看占用」。在 [Antigravity App](https://antigravity.google/docs/mcp-apps/) 中，`open_prune_ui` 提供侧栏和整页入口，`scan_ai_caches` 可在对话中内嵌空间图。仅支持文本的客户端可要求「在浏览器打开 Prune」，调用 `open_prune_ui` 并传 `{"launch_browser":true}`。见 [12 个 MCP 工具](#agent-与-mcp)。

<p align="center">
  <img src="assets/demo-mcp-app.gif" width="900" alt="Prune 内嵌空间图按工具显示扫描进度，点击 Codex 日志查看详情">
  <br><sub>内嵌空间图 · 模拟宿主逐项接收扫描结果。进度按已完成的工具数计算，可随时停止后续扫描。</sub>
</p>
<p align="center">
  <img src="assets/demo-statusbar.gif" width="900" alt="鼠标悬停查看本会话、Codex 和全部 AI 工具的占用，点击打开 Prune">
  <br><sub>模拟编辑器 · 悬停查看三个范围的占用，点击状态栏打开界面。</sub>
</p>

**原生插件。** 需要一并加载 Skill、命令或规则时，可改用下面的方式，不必重复注册同一 MCP 服务。插件包 `prune-plugins-v2.1.0.zip` 解压后须保留隐藏目录，客户端要能执行 `python3`（3.10+）。

- **Antigravity**：安装器直接复制原生插件，入口为 `plugin.json` 和 `mcp_config.json`。
- **Claude Code**：在会话中依次执行 [Marketplace 命令](https://code.claude.com/docs/en/plugins/install)：
  ```text
  /plugin marketplace add yoyo-wu98/390_ai-cache-cleaner
  /plugin install prune@prune-marketplace
  ```
- **Codex**：先运行 `prune --install-harness codex` 查看拟执行的命令，确认后加 `--yes`。安装器先注册[本地市场](https://developers.openai.com/plugins/build/plugins)，再安装插件；重启 Codex 后可在「插件」中查看 Prune。没有 CLI 时仅注册 MCP 服务，不会显示为原生插件。迁移时只移除与安装器写入格式和命令匹配的旧条目，保留自定义配置。开发仓库或打包安装会按需暂存独立插件文件，避免把工作目录一起复制到插件缓存。也可在干净的插件包解压目录中手动运行：
  ```sh
  codex plugin marketplace add "$PWD"
  codex plugin add prune@prune-marketplace
  codex plugin list
  ```
  市场入口为 `.agents/plugins/marketplace.json`。Codex 通过 `.codex-plugin/mcp.json` 在插件目录启动 Python，Claude Code 继续使用根目录的 `.mcp.json`。
- **Cursor**：支持本地插件的版本可将整包解压至 [本地插件目录](https://forum.cursor.com/t/local-plugin-is-not-being-picked-up-by-cursor/156549) `~/.cursor/plugins/local/prune/`，确认目录下有 `.cursor-plugin/plugin.json`。重新加载窗口后输入 `/prune`。

若其他客户端无法解析 `.mcp.json` 中的 `${CLAUDE_PLUGIN_ROOT}`，改用上表的 MCP 注册方式。

**撤销接入。** 运行 `prune --uninstall-harness all` 预览，确认后加 `--yes`。也可把 `all` 换成单个目标。安装器仅处理 Prune 的接入项。卸载 Codex 原生插件需要 Codex CLI，会依次移除插件和对应的本地市场。其他客户端市场安装的插件和 VSIX 请在客户端内卸载。

<p align="center">
  <a name="preview"></a>
  <img src="assets/demo.gif" width="100%" alt="Prune 从深色 BLOCK 缩放到 ASCII 树图，审计目录、授权查看会话摘要，再切换浅色主题">
  <br>
  <sub>本机演示 · 使用隔离的模拟目录和合成对话，未执行清理。</sub>
</p>

<table>
  <tr>
    <td width="50%">
      <a href="assets/preview-ascii.png"><img src="assets/preview-ascii.png" width="100%" alt="按工具折叠的 ASCII 树图，逐行对照可清理量与总占用"></a>
      <br><code>01 / ASCII 交互树图</code>
    </td>
    <td width="50%">
      <a href="assets/preview-light.png"><img src="assets/preview-light.png" width="100%" alt="浅色 BLOCK 块图，用面积和纹理区分空间占用与优先级"></a>
      <br><code>02 / 建筑制图纸浅色主题</code>
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <a href="assets/preview-sessions.png"><img src="assets/preview-sessions.png" width="100%" alt="授权后展开 Antigravity 会话，对照脱敏摘要、最终成果与中间产物"></a>
      <br><code>03 / 跨会话产物与脱敏 Review</code>
    </td>
  </tr>
</table>

## 核心能力

```text
Prune
  ├─ 01  Rules       193 条内置规则，定位缓存、日志、模型与产物
  ├─ 02  Directory   指定输出目录，找出同族旧版、备份与中间产物
  └─ 03  Sessions    按会话区分成果与草稿，授权后才做跨会话脱敏 Review

  Scan → Inspect / Review → Plan & Confirm → Delete / Trash
```

**BLOCK 看分布，ASCII 核对明细。** 点击组名放大或折叠，按 <kbd>/</kbd> 搜索。切换「总占用 / 可清理」，就能看出时间条件和保留规则排除了多少内容。勾选项不会随筛选消失，确认前留意「含筛选外」。

### 清理方式按整份计划决定

**扫描和预览不删除文件。** 执行时，只有全部为 P1 安全项的计划默认永久删除。混选按最高风险确定整份计划的默认方式，不会把其中的 P1 单独永久删除。

| 风险 | 计划范围 | 默认方式 |
| --- | --- | --- |
| 低风险 · 直接删除释放空间 | 仅 P1 安全缓存、日志、临时文件、崩溃报告 | `delete`，不进回收站，无法撤销。想保留恢复机会可选 `--mode recycle` |
| 中风险 · 需确认 | 常规 P2 / P3、旧版、备份、目录产物、会话中间产物 | `recycle`，确认后移入回收站 |
| 高风险 · 默认可撤销（移入废纸篓） | 会话记录、用户数据类规则（含 P2 归档会话）、`scope=all` 及其他高风险项 | `recycle`。P4 / P5 仍只展示，不能通过切换模式清理 |

在 Web 或 MCP App 预览中选择清理方式，或创建计划时指定 CLI `--mode recycle|delete`、MCP `mode`。中高风险仅在明确要求永久删除时才选 `delete`，再确认该计划。**改变方式须重新预览并确认。** MCP App 只生成预览，不执行清理。

## 实时状态栏

```sh
prune --statusline --harness claude
prune --statusline --harness cursor --status-format json --lang en
prune --statusline --status-format mini --watch --interval 120
prune --open-ui
prune --tray
```

用 `--current-session ID`、`AICLEAN_CURRENT_SESSION` 或 `--transcript-path PATH` 指定当前会话。也可以把 Claude Code 的 `statusLine` 命令设为 `prune --statusline --no-wait --link`。Prune 只取标准输入当前可读的前 64 KiB，使用会话 ID、路径和工作目录，不打开聊天正文。工具可由 `--harness`、`PRUNE_HARNESS` 或输入元数据指定。会话和当前工具可分别省略。

**统计口径。** 总占用包含保留项；中文「可清」为默认天数下的 P1 + P2，`↓` 和英文 `safe` 仅计 P1。全部 AI 按 28 个工具键汇总，不搜索未识别目录。状态栏只展示估算，不执行回收。会话的主记录按次取文件大小，关联目录随快照更新；遇到同名会话可用记录路径区分。

**刷新。** 默认缓存 120 秒。首次调用同步扫描；`--no-wait` 首次先显示省略号，过期时立即返回旧值并合并后台刷新。用 `--refresh` 或 `--ttl 0` 强制同步重扫。系统缓存目录的 `prune/status-cache.json` 保存各工具统计及有限的近期会话元数据（ID、记录路径、关联大小）；本地服务地址保存在同目录的 `ui-server.json`。两个文件在 POSIX 上均为 0600。`--link` 仅在本地服务在线时生成 OSC 8 链接。

**Claude Code。** 预览 `prune --install-harness claude_code --with-statusline`，核对后加 `--yes`。除注册 MCP 外，此选项还会将 `~/.claude/settings.json` 的 `statusLine` 设为运行 `prune --statusline --harness claude_code` 的命令。卸载时只移除指向 Prune 的状态栏；需要恢复以前的命令时，从安装前的备份取回该项。

**编辑器。** 安装 Prune CLI 后，从发布页下载 `prune-statusbar-2.1.0.vsix`，或运行 `python3 packaging/build.py --target vsix` 在 `dist/` 构建。以下示例在文件所在目录预览 VS Code 的 MCP 和状态栏安装，确认后加 `--yes`。自动安装需要对应编辑器的命令在 `PATH` 中。

```sh
prune --install-harness vscode --with-vsix ./prune-statusbar-2.1.0.vsix
```

仅装状态栏可用 `code --install-extension ./prune-statusbar-2.1.0.vsix`，或在支持 VSIX 的 VS Code、Cursor、Windsurf、Trae、Antigravity 扩展菜单选择「从 VSIX 安装」。单击状态栏打开完整界面，复用已启动的本机服务。找不到 CLI 时设置 [prune.command](extensions/prune-statusbar/README.md)。

**菜单栏和终端。** 按需生成单独的文件，已有配置由你手动合并：

```sh
prune --write-swiftbar "$HOME/SwiftBar/prune.2m.sh"  # 将 SwiftBar / xbar 指向该目录
prune --write-waybar ./prune-waybar.json             # 合并后在 modules-right 加入 custom/prune
```

原生托盘可在 Prune 所在的 Python 环境装 `pystray pillow`（macOS 也可装 `rumps`）。未安装时，`prune --tray` 输出 Waybar、tmux、Starship、zsh 和 PowerShell 配置示例，不改动用户配置。

## 产物与会话 Review

**目录审计。** 进入「产物审计」，指定一个输出目录。若 `report_v1.md` 旁标明 → `report_v2.md`，先打开新版核实内容，再勾选旧版。整目录按一项计算，默认不勾选。

**全部会话产物。** 列表只看元数据。可以直接核对草稿和最终成果，无需读取聊天记录。要了解上下文，先勾选会话，再点「授权并 Review 聊天记录」；未勾选时，范围是当前筛选下所有可访问会话。

展开会话即可对照首条需求、最近回复、脱敏次数和文件明细。**阅读授权不等于清理授权。** Web 端需二次确认，且只允许清理所选会话的中间产物。

**评审引擎。** 默认「规则初筛」完全离线。点「扫描可用 AI」可查看本地模型、已配置的 API 和已安装的 CLI；扫描不发送会话。选择 AI 后，须另外勾选同意发送脱敏摘要。Web 输入的密钥仅用于本次请求，不保存。AI 失败时保留规则评分。

## Agent 与 MCP

**12 个面向模型的 MCP 工具** · `python3 app.py --mcp`，标准输出只写协议结果。

| 范围 | 工具 |
| --- | --- |
| 可视化 | `open_prune_ui` |
| 缓存 | `scan_ai_caches` · `inspect_cache_rule` · `plan_cache_clean` |
| 目录 | `scan_stale_artifacts` · `plan_artifact_clean` |
| 会话 | `list_all_sessions` · `detect_ai_reviewers` · `review_session_transcripts` · `plan_session_clean` |
| 复查与执行 | `check_running_ai_tools` · `apply_cache_clean` |

目录计划用 `rel_paths`，会话计划用 `session_keys`。跨会话读取先请求授权，再传 `consent_read_transcripts: true`。可选 `ai_provider`、`ai_model`、`ai_base_url`，仅在另获发送授权后传 `consent_send_to_ai: true`。三类计划均须展示范围、体积和风险，获得明确确认后才能执行。

计划返回 `risk_tier`（`low` / `medium` / `high`）、策略默认值 `default_mode`、本次方式 `mode`、是否需确认 `requires_confirmation` 和本次是否可撤销 `reversible`。例如，纯 P1 选择回收后，`default_mode` 仍为 `delete`，但 `mode` 为 `recycle`、`reversible` 为 `true`。

支持 MCP Apps 的客户端调用 `open_prune_ui`（参数 `{}`）或 `scan_ai_caches` 即可内嵌显示空间图（`ui://prune/app.html`）。`open_prune_ui` 先返回 `phase: pending` 和可用的缓存汇总，不等待磁盘扫描。支持应用调用工具的宿主会按工具刷新空间图，淡显的缓存数据由新结果逐项替换；单项失败不影响后续扫描。只支持旧式调用的宿主尝试一次普通扫描，仅显示已用时间。另有两个仅供界面使用的工具（`app_scan_plan`、`app_scan_unit`），不计入上表。点击方块检视规则，勾选 P1–P3 只生成预览；会话页只列元数据。开发时可用 `PRUNE_MCP_APP_HTML` 指定本地 HTML 文件，重新读取资源即生效。

`open_prune_ui` 与 `scan_ai_caches` 可传 `harness` 和 `current_session`，顶部随扫描刷新本会话、当前工具和全部 AI 的占用。筛选后不会把局部扫描冒充全量。需要完整界面时，点击「在浏览器中打开完整界面」或调用 `open_prune_ui` 并传 `{"launch_browser":true}`。独立服务只监听本机，返回可点击的链接；闲置 30 分钟后自动退出。默认调用不启动浏览器或 HTTP 服务。

加载 [skills/ai-cache-cleaner/SKILL.md](skills/ai-cache-cleaner/SKILL.md)，或在使用 `mcpServers` 的客户端手动添加以下配置。将 `app.py` 换成绝对路径，Windows 可将 `python3` 换成 `python`。安装 wheel 后，若客户端可找到 `prune-mcp`，也可将 `prune` 项的值替换为 `{"command":"prune-mcp","args":[]}`。

```json
{
  "mcpServers": {
    "prune": { "command": "python3", "args": ["app.py", "--mcp"] }
  }
}
```

将 `./ai-outputs` 换成实际输出目录。体验演示时保持服务运行，另开终端使用它打印的绝对路径。

```sh
python3 app.py --describe
python3 app.py --format agent-md --fast
python3 app.py --artifacts ./ai-outputs --age 7 --format agent-md
```

跨会话 Review 先用 `--sessions --review` 核对待授权范围。**仅在明确同意后**，将 `KEY` 换成获准的会话键：

```sh
python3 app.py --sessions --review --read-transcripts --session-key KEY --format agent-md
```

可选 AI 语义评审：先查可用引擎，再对已获读取授权的会话核对发送目标。以下以已安装模型的 Ollama 为例。第二条命令未授权发送，返回 `ai_consent_required`（退出码 3）；展示 `ai_target`、会话清单和 `ai_consent_prompt`，仅在另获明确同意后对同一目标和范围追加 `--ai-consent-send`。

```sh
python3 app.py --ai-backends --format agent-md
python3 app.py --sessions --review --session-key KEY --read-transcripts --ai-provider ollama --format agent
```

- `--ai-provider none` 为默认值；`auto` 优先选有模型的 Ollama / LM Studio，再选已配置的 API、已安装的 AI CLI。指定本地服务用 `ollama`、`lmstudio`；指定 CLI 用 `claude`、`codex`、`gemini`、`kimi`、`dsh`。本机 CLI 也可能联网；脱敏摘要仍可能含业务信息。
- 内置 API：`deepseek`、`openai`、`moonshot`、`gemini_api` 对应 `DEEPSEEK_API_KEY`、`OPENAI_API_KEY`、`MOONSHOT_API_KEY`、`GEMINI_API_KEY`。自定义 OpenAI 兼容接口用 `--ai-provider api`，通过 `PRUNE_AI_BASE_URL`、`PRUNE_AI_MODEL`、`PRUNE_AI_API_KEY` 配置。可用 `--ai-base-url`、`--ai-model` 指定地址和模型。CLI 和 MCP 不接受密钥参数。
- 环境密钥只用于默认或已配置的同源接口（协议、主机、端口相同）。**自定义接口请配套设置 `PRUNE_AI_BASE_URL`**；若未设置，`PRUNE_AI_API_KEY` 将用于显式指定的自定义地址，务必先核对目标。

## 安全设计

1. **按确认的方式执行。** 回收失败绝不静默改为永久删除；清空回收站或废纸篓后才释放空间。
2. **不穿越链接。** 不跟随符号链接或目录联接，不沿链接处理目标内容。
3. **复核新版。** 清理同族旧版前再次核验保留版本，缺失或变化就拦截。
4. **先授权，再读取。** 跨会话读取需明确同意，识别出的常见密钥自动替换为 `[REDACTED]`。
5. **逐次确认。** Agent 清理统一走一次性 `plan_id + confirm_token`；缓存和会话计划检测到相关软件运行时默认阻断。

---

<details>
<summary><strong>完整识别清单（28 类 AI 工具 · 193 条规则）</strong></summary>

| 工具或类别 | `--tool` | 规则 | 主要识别内容 |
| --- | --- | ---: | --- |
| Claude Code | `claude_code` | 14 | 会话、文件与 Shell 快照、MCP 日志、下载、计划、旧版本 |
| Claude 桌面版 | `claude_desktop` | 9 | 浏览器缓存、Cowork 镜像、沙盒缓存、安装包 |
| Codex | `codex` | 15 | 会话与归档、快照、建议、迁移、听写、附件、工作树、旧运行环境 |
| ChatGPT 桌面版 | `chatgpt` | 1 | Windows 应用包内的浏览器缓存 |
| Cursor | `cursor` | 8 | 编辑器缓存、历史、扩展和插件任务 |
| Windsurf | `windsurf` | 8 | 同上 |
| Trae / Trae CN / TRAE SOLO | `trae` | 34 | 四套编辑器目录、系统缓存与 Agent 回退快照 |
| DeepSeek Harness (DSH) | `dsh` | 6 | 运行缓存、日志、崩溃、旧运行环境、会话附件与会话记录 |
| Kimi | `kimi` | 5 | 桌面版/Kimi Code/WebBridge 缓存、更新缓存、日志、崩溃与会话 |
| WorkBuddy | `workbuddy` | 5 | WorkBuddy/CodeBuddy 缓存、日志、崩溃、临时与会话（不碰 `~/WorkBuddy`） |
| 豆包 Work | `doubao_work` | 5 | 豆包 Work 与桌面版缓存、日志、崩溃、临时与会话 |
| Kiro | `kiro` | 8 | 编辑器缓存、历史、扩展和插件任务 |
| Qoder | `qoder` | 8 | 同上 |
| Antigravity | `antigravity` | 14 | 编辑器、会话草稿、修订、临时媒体、操作录像 |
| Gemini CLI | `gemini` | 1 | 项目临时数据 |
| VS Code | `vscode` | 8 | 编辑器缓存、历史、扩展和插件任务 |
| Zed | `zed` | 2 | 编辑器缓存、日志 |
| Cherry Studio | `cherry_studio` | 2 | 浏览器缓存、日志 |
| Chatbox | `chatbox` | 2 | 浏览器缓存、日志 |
| GitHub Copilot | `copilot` | 2 | CLI 会话、日志 |
| OpenCode | `opencode` | 4 | 代码快照、日志、桌面缓存、自动安装的依赖 |
| 其他 AI 工具 | `other_ai` | 5 | Continue 索引与会话、Aider 缓存、Qwen Code 临时数据 |
| Ollama | `ollama` | 5 | 本地模型、日志、更新与界面缓存 |
| LM Studio | `lmstudio` | 3 | 本地模型、服务日志、浏览器缓存 |
| 模型缓存 | `model_hub` | 7 | Hugging Face、PyTorch、ModelScope、Triton、vLLM、MLX 等 |
| MCP / 依赖缓存 | `dev_cache` | 11 | npx、npm、uv、pip、pnpm、bun、conda、浏览器旧版等 |
| 崩溃转储 | `system` | 1 | AI 应用崩溃转储 |
| 未识别目录 | `unknown` | 0 | 按目录名与大小动态发现，仅展示 |

[规则源表](aicleaner/rules.py) 中，1 级为可再生缓存等安全项，2 级含旧版本与回退快照，3 级含模型、工作树及会话。**4 级保留项和 5 级未识别项只展示。** 首次扫描只预选可清理的 1 级项。

**内置产物规则** · 在「按类型 → 中间与旧版产物」查看。

| 工具 | 规则 ID · 默认天数 | 边界 |
| --- | --- | --- |
| Antigravity | `ag_brain_sys` 7、`ag_brain_scratch` 14、`ag_artifact_revs` 7 | 仅会话内日志、草稿、证据和数字修订；保留主文档，不碰顶层 scratch 项目 |
| Codex | `cx_intermediate` 14、`cx_artifacts` 30、`cx_plans` 30 | 建议、迁移、听写、可视化、附件和计划，重要内容先另存 |
| Claude Code | `cc_downloads` 14、`cc_plans` 30 | 下载残留与计划草稿 |
| DeepSeek Harness | `dsh_attachments` 30 | 会话附件，先确认无需留存 |

**会话关联**

- Antigravity 识别 `brain/<ID>`；Claude Code 按项目和会话 ID 关联历史与待办；Codex 只关联能唯一匹配的差异与 Shell 快照。
- DSH 识别 `~/.dsh/sessions` 下的会话，支持 `.jsonl.zstd` 压缩记录。
- Kimi 识别 `~/.kimi-code/sessions` 和 `~/.kimi/sessions` 下的会话，支持会话目录和 `agents/<代理>` 下的 `wire.jsonl`。
- WorkBuddy / CodeBuddy 和豆包 Work 支持平铺的会话文件，也支持按会话 ID 或「项目 / 会话 ID」组织的目录。
- TRAE SOLO / TRAE SOLO CN 等编辑器内的 Cline、Roo Code、Kilo Code 按扩展和任务 ID 关联检查点。

</details>

<details>
<summary><strong>完整 CLI 参数、筛选与退出码参考</strong></summary>

| 入口 | 参数及行为 |
| --- | --- |
| 启动 | `-h` / `--help`、`--version`；`--browser` 用浏览器，`--serve` 只开本地服务，`--port 0` 自动选端口 |
| 隔离 | `--fake-root DIR` 或 `AICLEAN_FAKE_ROOT` 把用户目录映射到 `DIR/home`、回收站映射到 `DIR/Trash`。默认模拟 Windows 布局，`AICLEAN_FAKE_PLATFORM` 可设为 `windows`、`macos`、`linux` |
| 输出 | `--report` 文本报告，`--json` 保留原报告结构；`--format` 选 `text`、`json`、`agent`（结构化 JSON）、`agent-md`；`--describe` 输出接口清单，`--mcp` 走 stdio |
| 工具接入 | `--install-harness TARGET`、`--uninstall-harness TARGET` 可重复，`all` 选已检测工具；默认预览，`--yes` 才写入。安装时可选 `--with-statusline` 或 `--with-vsix PATH` |
| 过滤 | `--tool KEY`、`--priority 1…5`、`--rule ID[:DAYS]` 可重复，同类取并集、不同类取交集；`--exclude-tool`、`--exclude-rule` 排除例外 |
| 检视 | `--inspect ID` 给出影响与精确预览；`--fast` 跳过未识别目录；`--min-size` 按总量筛选，支持字节或 KB、MB、GB、TB |
| 展示 | `--verbose` 展开 Agent 样本；`--limit` 默认 Agent 20、目录和会话各 30、Review 15，0 不限。展示上限不限制清理范围 |
| 缓存 | `--clean` 默认仅预览，可显式加 `--dry-run`。未指定规则或级别时只选 1 级。时间阈值依次取规则后缀、`--age DAYS`、规则默认值；0 不限 |
| 目录 | `--artifacts DIR`，`--kind` 可选 `old_version`、`backup`、`intermediate`；重复 `--select REL_PATH` 精选扫描返回的相对路径 |
| 会话 | `--sessions` 只列元数据，`--age` 为最少未活动天数；`--review` 评估重要性，按 `--session-key KEY` 精选，可重复；`--read-transcripts` 仅授权本次读取 |
| 会话范围 | `--current-session ID` 或 `AICLEAN_CURRENT_SESSION` 只能填真实当前 ID。计划默认 `--scope intermediates`；仅经明确要求才用包含聊天记录的 `--scope all` |
| 计划 | `--save-plan` 保存一次性计划；仅纯 P1 默认 `delete`，其余默认 `recycle`。可用 `--mode recycle` 选择回收，明确要求永久删除时用 `--mode delete` |
| 执行 | 确认后才用 `--apply PLAN_ID --confirm TOKEN`。先退出目标软件；`--allow-running` 仅在单独授权后用于计划执行 |

**只预览，不执行：**

```sh
python3 app.py --inspect cx_logs --age 30 --format agent-md
python3 app.py --clean --rule cx_logs:30 --save-plan --format agent                 # 纯 P1，预览永久删除
python3 app.py --clean --rule cx_logs:30 --mode recycle --save-plan --format agent  # 同一范围，预览移入回收站
python3 app.py --artifacts ./ai-outputs --select report_v1.md --save-plan --format agent
python3 app.py --sessions --session-key KEY --save-plan --format agent
```

- **目录**默认向下 6 层、至少 7 天，日志至少 3 天，补丁至少 7 天。拒绝系统目录、主目录和链接根，跳过版本库元数据、依赖和虚拟环境。`--kind` 可重复；保存计划不允许非零 `--limit`。**省略 `--select` 会纳入全部匹配项。** 自定义目录无法推断写入进程，请先停止写入。
- **会话**遇 `consent_required`，先展示 `pending_consent_sessions` 和 `consent_prompt`，只对同意的范围重试。遇 `permission_required`，按 `grant_hint` 核实系统权限。大文件取首尾各 128 KiB；Zstandard 压缩日志只抽样头部，缺少 `compression.zstd` 时按元数据评估。摘要和报告仍可能包含项目名、用户路径或业务信息。
- **会话计划**必须指定键，不接受列表过滤条件。两种范围都保护最终成果、记忆、受保护文件和 Codex 数据库。权限与评分均不替代清理确认。
- **执行边界**：计划有效期 30 分钟，仅消费一次；执行前重算目标，变化时按计划类型拒绝执行或拦截对应项。`--clean --yes` 仅限已明确确认的纯 P1 清理，不能跳过中高风险计划的确认。回执中 `trashed_bytes` 与 `freed_bytes` 分别表示移入回收站和实际释放量。

**退出码** · `0` 成功 · `1` 部分失败或拦截 · `2` 参数错误 · `3` 需授权、计划无效或过期、运行阻断或系统操作失败。

</details>

<details>
<summary><strong>跨平台适配、本地 HTTP 与测试打包</strong></summary>

| 平台 | 识别位置 | 选择 `recycle` 时的去向 | 进程 / 打开位置 |
| --- | --- | --- | --- |
| Windows | 用户目录、AppData、应用沙盒 | 系统回收站 | tasklist / 资源管理器 |
| macOS | 用户目录、Library 下的 Application Support、Caches、Logs | 废纸篓 | ps / Finder |
| Linux | 用户目录、XDG 配置和缓存 | FreeDesktop 回收站 | ps / xdg-open |

**本地 HTTP** · 只监听 `127.0.0.1`。内置规则 `/api/{preview,plan,clean}`、目录审计 `/api/artifacts/{scan,plan,clean}` 与会话审计 `/api/sessions/{list,review,plan,clean}` 均使用 POST，校验 Host、X-Token 并共享忙锁。Web 先向对应的 `plan` 提交范围和可选的 `mode`，用户确认后向 `clean` 只提交 `plan_id` 和 `confirm_token`。旧版直接传 `items` 的 `/api/clean` 仅接受纯 P1。

`GET /api/sessions/ai-backends` 同样校验 Host、X-Token。Web Review 缺少读取或所需的 AI 发送授权返回 403。导出文件为 `prune-report.md`、`prune-report.json`；复制 ASCII 报告保留当前筛选与勾选，不包含本机路径。

**开发验证** · Python 测试使用临时目录与回环 HTTP，不需要真实用户数据。

```sh
python3 -W default -m unittest discover -s tests -v
node --check web/app.js
git diff --check
git diff --check main..HEAD
```

**构建** · 在对应系统的虚拟环境执行，产物默认写入 `dist/`。Windows 仍可用 `build.bat` 生成 `dist\Prune.exe`。

```sh
python -m pip install build setuptools wheel ".[build]"
python packaging/build.py --target auto     # 本机应用及压缩包
python packaging/build.py --target plugins  # dist/prune-plugins-v2.1.0.zip
python packaging/build.py --target vsix     # dist/prune-statusbar-2.1.0.vsix
python -m build                             # sdist、wheel
```

发布工作流由 `v*` 标签或手动触发，测试通过后构建三平台应用和 Python 包，附带 `SHA256SUMS.txt` 发布至 GitHub Releases。

</details>

---

<p align="center"><sub>Prune · AI 空间修剪　/　开源项目 · 欢迎提交规则与测试　/　v2.1.0</sub></p>
