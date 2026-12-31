# AI 缓存清理 2.0

找出 Claude Code、Codex、Cursor 等工具留下的缓存、日志、会话和模型。方块图显示总占用，清理预览列出按当前规则和时间条件实际命中的文件或目录。扫描与清理都在本机进行。

![AI 缓存清理界面演示](assets/demo.gif)

**BLOCK 块图**按面积显示占用，**ASCII 树图**按工具列出可清理量和总占用。筛选或折叠分组后，点「复制 ASCII 报告」即可分享当前树图，保留勾选状态、优先级和时间条件。

## 运行

支持 **Windows、macOS 和 Linux**。从源码运行需要 Python 3.10+，扫描、命令行和浏览器界面只用 Python 标准库。直接启动时，装有 `pywebview` 就打开桌面窗口，否则使用默认浏览器；加 `--browser` 可直接使用浏览器。

**Windows**（PowerShell 或命令提示符）：

```powershell
python app.py
python app.py --report
```

也可以双击 `启动.bat`（缺少 `pywebview` 时会尝试联网安装），或从 [Releases](https://github.com/Liyucheng1997/ai-cache-cleaner/releases/latest) 下载 Windows 可执行文件。

**macOS / Linux**（终端）：

```sh
python3 app.py
python3 app.py --browser
python3 app.py --report
```

| 平台 | 常用识别位置 | 默认移除方式 | 进程检测 / 打开位置 |
| --- | --- | --- | --- |
| Windows | 用户目录、AppData、应用沙盒 | 系统回收站 | `tasklist` / 资源管理器 |
| macOS | 用户目录、`~/Library` 下的 Application Support、Caches、Logs | 废纸篓（`~/.Trash`） | `ps`（含应用包名）/ Finder |
| Linux | 用户目录、XDG 配置和缓存等目录 | FreeDesktop 回收站（含 `.trashinfo`） | `ps` / `xdg-open` |

## 从扫描到清理

1. **定位占用。** 方块越大，占用越多。可按总占用或可清理量比较，点击分组标题放大某个工具。悬停方块或右侧列表时，另一侧同步高亮。
2. **缩小范围。** 按 `/` 搜索工具、规则、分类、描述或路径，结果实时更新。切换「按优先级 / 按工具 / 按类型」后点击图例筛选，也可以只看可清理项。筛选不会自动取消已勾选的项目，清理前留意「含筛选外」提示。
3. **核对明细。** 点击项目查看清理影响、最大的 10 项和所在位置。超过 6 个位置时可展开，路径可复制或打开。支持时间筛选的项目可调整天数；「预览待清理明细」按执行时的规则重新计算数量、体积和拦截数，并列出最大的样例。切换深浅主题会保留预览。
4. **确认操作。** 首次扫描默认勾选可清理的 1 级项目。若提示软件正在运行，先退出对应程序，再点「重新检测」。确认框会汇总所选项的预览。执行时会重新检查文件，实际结果可能因文件变化或占用而不同。
5. **导出报告。** 「导出」可保存完整扫描结果：Markdown 表格列出可读体积、字节数和路径，JSON 保留结构化数据。报告可能包含本机用户名和项目路径，分享前请检查。

| 优先级 | 典型内容 | 清理影响 |
| --- | --- | --- |
| 1 安全清理 | 浏览器缓存、包缓存、部分日志 | 缓存可再生成，可能需要重新下载 |
| 2 建议清理 | 旧版本、编辑快照、部分归档会话 | 可能失去历史版本或回退能力 |
| 3 谨慎清理 | 会话、工作树、模型、虚拟机镜像 | 可能丢失记录和未合并修改，或需要重新下载 |
| 4 建议保留 | 配置、登录信息、记忆、规则未覆盖的其他数据 | 只展示 |
| 5 未识别 | 名称疑似与 AI 相关、尚无规则的大目录 | 只展示 |

默认移到回收站或废纸篓，**清空后才释放磁盘空间**。回收失败会报告错误，不自动改为永久删除。清理不跟随符号链接或目录联接；末级链接只移除链接本身。逐文件清理跳过受保护的文件名和目录，Codex 还保护数据库和记忆等内容。整项清理会移除整个匹配项，请先检查范围。

## 先试用演示目录

`tools/make_demo.py` 每次都会**重建项目下的 `demo_home`**，请勿在其中存放自己的文件。默认生成 Windows 布局，与 `--fake-root` 的默认路径布局一致。以下命令在 Windows 上把 `python3` 换成 `python` 即可。

```sh
python3 tools/make_demo.py
python3 app.py --fake-root demo_home --browser
```

`--platform` 可选 `windows`、`macos`、`linux`。模拟非默认布局时，启动程序也要指定相同的 `AICLEAN_FAKE_PLATFORM`。例如在 macOS / Linux 终端：

```sh
python3 tools/make_demo.py --platform macos
AICLEAN_FAKE_PLATFORM=macos python3 app.py --fake-root demo_home --report
```

在演示模式下，用户数据位于 `demo_home/home`，回收的文件保存在 `demo_home/Trash`。可用 Cherry Studio 的浏览器缓存试验位置折叠，用 Codex 的两类快照比较时间筛选。

## 命令行

`--report` 只打印扫描报告，`--json` 单独使用时输出原有 JSON 报告。`--tool`、`--priority`、`--rule` 都可重复指定，同一条件内任选其一，不同条件取交集；可用 `--exclude-tool`、`--exclude-rule` 排除例外。下面的例子使用默认 Windows 演示布局，去掉 `--fake-root demo_home` 才会操作当前用户目录。

```sh
python3 tools/make_demo.py
python3 app.py --fake-root demo_home --json --tool codex --tool cursor --priority 1
python3 app.py --fake-root demo_home --clean --dry-run --json
python3 app.py --fake-root demo_home --clean --tool codex --priority 1 --age 30
# 仅在核对上一步预览并明确确认后执行：
python3 app.py --fake-root demo_home --clean --tool codex --priority 1 --age 30 --yes --mode recycle
```

- `--clean` 默认只预览；未指定规则或级别时只选 1 级。显式 `--rule` 可选择 1–3 级，4、5 级不能清理。支持时间筛选时，`--rule ID:天数` 优先于 `--age DAYS`，其次用规则默认值；`0` 表示不限时间。
- `--clean --yes` 直接执行，`--apply` 执行已确认的计划。默认 `--mode recycle`；`--mode delete` 会永久删除，无法撤销。
- 退出码：`0` 成功，`1` 部分失败或有拦截，`2` 参数错误，`3` 计划无效、过期或目标软件仍在运行。

## 给 AI Agent 调用（CLI / Skill / MCP）

在仓库根目录运行 `python3 app.py --describe` 可查看协议、工具标识和优先级。也可加载 [通用 Skill](skills/ai-cache-cleaner/SKILL.md)。

**1. 扫描与检视。** 例如只看 Codex，再核对 30 天前的日志：

```sh
python3 app.py --format agent --tool codex --fast --min-size 10MB --limit 10
python3 app.py --inspect cx_logs --age 30 --format agent
```

`--format agent` 输出 JSON，`--format agent-md` 直接展示 Markdown。`--fast` 跳过未识别目录；`--min-size` 按项目总占用筛选，支持字节数、KB、MB、GB。`--limit` 默认展示 20 项，填 0 不限，`--verbose` 展开更多样本和路径。Agent 清理预览中的 `--limit` 仅裁剪样本列表，确认摘要仍列出所有命中规则。展示条数不限制清理范围，请显式选规则。

**2. 生成计划，等用户确认。** 下面的命令不删除缓存。向用户展示规则、天数、回收方式、样本、预计体积与警告；提示先退出运行中的目标软件。

```sh
python3 app.py --clean --rule cx_logs:30 --save-plan --format agent
```

**3. 仅在明确确认后执行。** 用计划返回的 `plan_id` 和 `confirm_token` 替换占位符，或使用返回的 `apply_command`。

```sh
python3 app.py --apply <plan_id> --confirm <confirm_token> --format agent
```

计划默认有效 30 分钟，仅可执行一次。运行中阻断时可退出软件后重试；更改范围或模式、计划失效，或复查时各规则的目标数量、体积、拦截数发生变化，都要重新生成并确认。执行前会按规则重新计算路径，预览不锁定文件。移入回收站 / 废纸篓的体积（`trashed_bytes`）要清空后才释放，与永久删除（`freed_bytes`）分开报告。

**MCP Stdio**：在客户端的服务器配置中添加以下条目。若工作目录不在仓库根目录，请将 `app.py` 换成绝对路径。

```json
{"command": "python3", "args": ["app.py", "--mcp"]}
```

先用 `scan_ai_caches`、`inspect_cache_rule`，再用 `plan_cache_clean` 预览；用 `check_running_ai_tools` 复查进程。收到用户明确确认后才调用 `apply_cache_clean`。

## 能识别的工具

| 工具 | 主要内容 |
| --- | --- |
| Claude Code / Claude 桌面版 | 会话、文件与 Shell 快照、调试和 MCP 日志、旧版本、浏览器缓存、Cowork 镜像、Windows 沙盒缓存 |
| Codex / ChatGPT 桌面版 | Codex 会话与归档、`shell_snapshots`、`turn-diff-snapshots`、日志、旧运行环境、图片和工作树；桌面版浏览器缓存 |
| Cursor / Windsurf / Trae / Kiro / Qoder / Antigravity / VS Code | 编辑器缓存、日志、文件历史、工作区、扩展旧版本、Cline / Roo Code / Kilo Code 任务和检查点 |
| Zed / Cherry Studio / Chatbox | Zed 编辑器缓存、桌面应用浏览器缓存及日志 |
| Gemini CLI / Copilot CLI / OpenCode / Continue / Aider / Qwen Code | 会话、检查点、代码索引、日志或缓存 |
| Ollama / LM Studio / Hugging Face / PyTorch / ModelScope | 本地模型、数据集、运行日志、安装包或编译缓存 |
| Triton / vLLM / MLX | 本地推理与编译缓存 |
| MCP 与开发依赖 | npx、npm、uv、pip、pnpm、bun、conda 安装包、Playwright / Puppeteer 旧版浏览器；含 macOS 的 `~/Library/Caches` 和 Linux 的 XDG 缓存路径 |

## 开发与测试

规则在 [aicleaner/rules.py](aicleaner/rules.py)。`contents` 保留目录、清理其中的匹配项；`whole` 移除整个匹配项；`files` 按文件名筛选；`old_versions` 按名称分组保留最新版本。同一版本号优先保留稳定版。

测试只需 Python 标准库，使用临时目录和 `AICLEAN_FAKE_ROOT`，模拟三种平台布局。HTTP 集成测试在 `127.0.0.1` 临时端口运行，不需要外网。

```powershell
# Windows
python -m unittest discover -s tests -v
```

```sh
# macOS / Linux
python3 -m unittest discover -s tests -v
```

修改前端后可用 `node --check web/app.js` 检查语法。Windows 下运行 `build.bat` 可用 PyInstaller 打包为 `dist\AICacheCleaner.exe`。
