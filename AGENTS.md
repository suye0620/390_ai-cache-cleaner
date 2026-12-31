# AI 缓存清理：仓库协作约定

适用于 Codex、Claude Code、Cursor 和 Antigravity。核心、CLI、HTTP 和 MCP 保持 Python 3.10+ 标准库实现；桌面窗口的 `pywebview` 为可选项。

## 代码入口

- `app.py` 分发 CLI、桌面、浏览器和 MCP。保留现有参数、`--json` 结构与 HTTP API；`aicleaner/server.py` 提供本地服务，界面在 `web/`。
- `aicleaner/rules.py` 定义工具、优先级、时间分档和规则；`paths.py` 展开平台路径，`scanner.py` 调度扫描。区分筛选扫描与清理后的增量重扫。
- `aicleaner/engine.py` 统一扫描、预览与安全目标计算；`cleaner.py` 调用 `fsutil.py` 执行回收或删除。
- `aicleaner/agent.py` 负责 Agent 输出、检视和计划，`mcp_server.py` 提供 stdio JSON-RPC。结构化模式的 stdout 只能写协议结果，日志走 stderr。
- `aicleaner/artifacts.py` 只审计显式目录。常规扫描的 `artifact` 分类在 `rules.py`：Antigravity 会话内日志、草稿与数字修订，Codex 建议、迁移、听写、附件和计划，Claude Code 下载和计划。不得将会话 scratch 扩大到 `~/.gemini/antigravity/scratch` 项目目录。

## 安全与调用

见 [操作 Skill](skills/ai-cache-cleaner/SKILL.md)。用 `python3 app.py --describe` 查看接口；`--format agent` 扫描 → `--inspect ID` 检视 → `--clean --rule ID --save-plan` 预览 → 用户明确确认后才用 `--apply PLAN_ID --confirm TOKEN`。MCP 入口为 `python3 app.py --mcp`。

- 不把计划令牌视为用户同意。未经明确确认不得使用 `--yes`、`--apply`、`--mode delete` 或调用 MCP 执行工具。先提示退出目标软件；不可自动强行放行。
- 内置规则只接收规则 ID 和天数。由引擎重新计算，保留 `_TargetGuard`、链接边界和受保护内容检查。4、5 级仅展示。
- 显式目录：`--artifacts DIR --age 7 --format agent` → `--artifacts DIR --select REL_PATH --save-plan` → 明确确认后 `--apply`；MCP 为 `scan_stale_artifacts` → `plan_artifact_clean` → `apply_cache_clean`。Web 入口「产物审计」，两个 POST 接口 `/api/artifacts/scan`、`/api/artifacts/clean` 都要求 Host、X-Token 和忙锁，清理只回收勾选项并二次确认。
- 相对路径仅作当前候选集筛选键，不得直接用客户端、样本或计划中的路径清理。拒绝系统目录、主目录、链接和模拟根越界；跳过版本库、依赖、虚拟环境与保护项。执行前重扫、逐项复核父链与指纹；`old_version` 的 `superseded_by` 消失必须计入 `blocked`。
- 回收失败不改为永久删除。区分已移入回收站 / 废纸篓和已释放空间。

## 验证

测试用 `tempfile.TemporaryDirectory` 和 `AICLEAN_FAKE_ROOT` 隔离。禁止在真实用户目录试清理；不要重建、修改或提交根目录 `demo_home/`。不要运行会重建它的 `tools/make_demo.py`。

```sh
python3 -W default -m unittest discover -s tests -v
node --check web/app.js
git diff --check
git diff --check main..HEAD
```
