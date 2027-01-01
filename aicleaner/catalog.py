"""Shared tool metadata and protocol choices. No scan, HTTP or review dependencies."""
from collections import namedtuple

# Static descriptors: read by tools/list, status prompts and scan planning.
Tool = namedtuple("Tool", "key name color roots procs desc", defaults=((), (), ""))

CHERRY_BASES = ["%APP_SUPPORT%/Cherry Studio", "%APP_SUPPORT%/CherryStudio", "%APP_SUPPORT%/cherry-studio"]
CHATBOX_BASES = ["%APP_SUPPORT%/[Cc]hatbox"]
TRAE_APPS = ["Trae", "Trae CN", "TRAE SOLO", "TRAE SOLO CN"]
TRAE_MAC_CACHES = ["~/Library/Caches/com.trae.app*", "~/Library/Caches/com.trae.cn*",
                   "~/Library/Caches/com.trae.solo*"]
DSH_BASES = ["%APP_SUPPORT%/DeepSeek Harness", "%LOCALAPPDATA%/DeepSeek Harness"]
KIMI_BASES = ["%APP_SUPPORT%/kimi-desktop", "%APP_SUPPORT%/Kimi", "%LOCALAPPDATA%/kimi-desktop"]
KIMI_CACHES = ["~/Library/Caches/com.moonshot.kimichat", "~/Library/Caches/kimi-desktop",
               "~/Library/Caches/kimi-code/compile"]
KIMI_UPDATES = ["~/Library/Caches/com.moonshot.kimichat.ShipIt", "~/Library/Caches/kimi-desktop-updater"]
# ~/WorkBuddy 是用户任务成果目录，不属于应用数据。CodeBuddyExtension 只匹配浏览器缓存。
WB_HOMES = ["~/.workbuddy", "~/.workbuddy-ai", "~/.codebuddy"]
WB_CACHE_BASES = ([f"{base}/{app}" for base in ("%APP_SUPPORT%", "%LOCALAPPDATA%")
                   for app in ("WorkBuddy", "CodeBuddy", "CodeBuddyExtension")]
                  + ["~/Library/Application Support/com.tencent.workbuddy.mac"])
WB_BASES = [base for base in WB_CACHE_BASES if not base.endswith("/CodeBuddyExtension")]
WB_CACHES = ["~/Library/Caches/com.tencent.workbuddy.mac", "~/Library/Caches/WorkBuddy",
             "~/Library/Caches/CodeBuddy"]
WB_LOGS = ["~/Library/Logs/WorkBuddy", "~/Library/Logs/CodeBuddy"]
DBW_HOMES = ["~/.doubao", "~/.doubaowork", "~/.doubao-work"]
DBW_APPS = ["Doubao", "DoubaoWork", "Doubao Work"]
DBW_BASES = ([f"%APP_SUPPORT%/{app}" for app in DBW_APPS + ["豆包", "豆包Work"]]
             + [f"%LOCALAPPDATA%/{app}" for app in DBW_APPS])
DBW_CACHES = ["~/Library/Caches/com.doubao*", "~/Library/Caches/com.bytedance.doubao*"]
DBW_LOGS = [f"~/Library/Logs/{app}" for app in DBW_APPS]

TOOLS = [
    Tool("claude_code", "Claude Code", "#d97757",
         ["~/.claude", "~/.local/share/claude", "~/.cache/claude",
          "%LOCALAPPDATA%/claude-cli-nodejs", "%TMP%/claude"],
         ["claude.exe"], "Anthropic 的命令行编程助手"),
    Tool("claude_desktop", "Claude 桌面版", "#a8674d",
         ["%LOCALAPPDATA%/Claude-Data/*", "%APP_SUPPORT%/Claude", "%LOCALAPPDATA%/Claude",
          "%LOCALAPPDATA%/AnthropicClaude", "%LOCALAPPDATA%/Packages/Claude_*"],
         ["claude.exe"], "Claude 桌面应用（含 Cowork 与内置 Claude Code）"),
    Tool("codex", "Codex", "#10a37f",
         ["~/.codex", "~/.cache/codex-runtimes", "%LOCALAPPDATA%/Packages/OpenAI.Codex_*",
          "%LOCALAPPDATA%/OpenAI/Codex", "%APP_SUPPORT%/Codex"],
         ["codex.exe"], "OpenAI 的编程助手（CLI / 桌面版）"),
    Tool("chatgpt", "ChatGPT 桌面版", "#5aa889",
         ["%LOCALAPPDATA%/Packages/OpenAI.ChatGPT-Desktop_*"], ["chatgpt.exe"]),
    Tool("cursor", "Cursor", "#4e79a7", ["%APP_SUPPORT%/Cursor", "~/.cursor"], ["cursor.exe"]),
    Tool("windsurf", "Windsurf", "#59a5d8",
         ["%APP_SUPPORT%/Windsurf", "~/.windsurf", "~/.codeium"], ["windsurf.exe"]),
    Tool("trae", "Trae", "#e15759",
         [f"%APP_SUPPORT%/{app}" for app in TRAE_APPS]
         + ["~/.trae", "~/.trae-cn", "~/.trae-solo", "~/.trae-solo-cn"]
         + TRAE_MAC_CACHES + [f"%LOCALAPPDATA%/{app}" for app in TRAE_APPS],
         ["trae.exe", "trae cn.exe", "trae solo.exe", "trae solo cn.exe"], "Trae / Trae CN / TRAE SOLO 编辑器"),
    Tool("dsh", "DeepSeek Harness", "#5b6ef5",
         ["~/.dsh"] + DSH_BASES + ["~/Library/Caches/com.deepseek.dsh", "~/Library/Logs/DeepSeek Harness"],
         ["dsh.exe", "deepseek harness.exe", "deepseek-harness.exe"], "DeepSeek 命令行与桌面 Agent 运行时（DSH）"),
    Tool("kimi", "Kimi", "#14b8a6",
         ["~/.kimi", "~/.kimi-code", "~/.kimi-work", "~/.kimi-webbridge"] + KIMI_BASES
         + ["%LOCALAPPDATA%/kimi-code"] + KIMI_CACHES + KIMI_UPDATES + ["~/Library/Logs/kimi-desktop"],
         ["kimi.exe", "kimi-desktop.exe", "kimi-code.exe", "kimi-webbridge.exe"],
         "Kimi 桌面版、Kimi Code、Kimi Work 与 WebBridge"),
    Tool("workbuddy", "WorkBuddy", "#0ea5e9",
         WB_HOMES + ["~/.local/share/codebuddy"] + WB_CACHE_BASES + WB_CACHES + WB_LOGS,
         ["workbuddy.exe", "codebuddy.exe"], "腾讯 WorkBuddy / CodeBuddy 桌面与插件运行时"),
    Tool("doubao_work", "豆包 Work", "#ec4899",
         DBW_HOMES + DBW_BASES + DBW_CACHES + DBW_LOGS,
         ["doubao.exe", "doubaowork.exe", "doubao work.exe", "豆包.exe", "豆包work.exe"], "豆包 Work 与豆包桌面版"),
    Tool("kiro", "Kiro", "#9467bd", ["%APP_SUPPORT%/Kiro", "~/.kiro"], ["kiro.exe"]),
    Tool("qoder", "Qoder", "#2ca089", ["%APP_SUPPORT%/Qoder", "~/.qoder"], ["qoder.exe"]),
    Tool("antigravity", "Antigravity", "#4285f4",
         ["%APP_SUPPORT%/Antigravity", "~/.antigravity", "~/.gemini/antigravity",
          "~/.gemini/antigravity-browser-profile"], ["antigravity.exe"]),
    Tool("gemini", "Gemini CLI", "#8ab4f8", ["~/.gemini"], []),
    Tool("vscode", "VS Code", "#007acc", ["%APP_SUPPORT%/Code", "~/.vscode"],
         ["code.exe", "visual studio code.exe"], "含 Copilot、Cline、Roo Code 等 AI 插件"),
    Tool("zed", "Zed", "#4771cb",
         ["%LOCALAPPDATA%/Zed", "~/Library/Application Support/Zed", "~/.local/share/zed", "~/.config/zed"],
         ["zed.exe", "zed-editor.exe"]),
    Tool("cherry_studio", "Cherry Studio", "#ed5b75", CHERRY_BASES,
         ["cherry studio.exe", "cherrystudio.exe", "cherry-studio.exe"]),
    Tool("chatbox", "Chatbox", "#2487ce", CHATBOX_BASES, ["chatbox.exe"]),
    Tool("copilot", "GitHub Copilot", "#6e40c9",
         ["~/.copilot", "%LOCALAPPDATA%/github-copilot",
          "%LOCALAPPDATA%/Packages/Microsoft.Copilot_*"], ["copilot.exe"]),
    Tool("opencode", "OpenCode", "#f28e2b",
         ["~/.local/share/opencode", "~/.cache/opencode", "%APPDATA%/ai.opencode.desktop",
          "%LOCALAPPDATA%/ai.opencode.desktop"],
         ["opencode.exe"]),
    Tool("other_ai", "其他 AI 工具", "#ff9da7", ["~/.continue", "~/.aider", "~/.qwen"], []),
    Tool("ollama", "Ollama", "#6b6b6b", ["~/.ollama", "%LOCALAPPDATA%/Ollama", "%APPDATA%/ollama app.exe"],
         ["ollama.exe", "ollama app.exe"], "本地大模型运行工具"),
    Tool("lmstudio", "LM Studio", "#6a5acd",
         ["~/.lmstudio", "~/.cache/lm-studio", "%APP_SUPPORT%/LM Studio"], ["lm studio.exe"]),
    Tool("model_hub", "模型缓存", "#b07aa1",
         ["~/.cache/huggingface", "~/.cache/torch", "~/.cache/modelscope", "~/.cache/whisper",
          "~/.u2net", "~/.paddlex", "~/.cache/paddle", "%LOCALAPPDATA%/torch_extensions",
          "~/.triton", "~/.cache/vllm", "~/.cache/mlx"], ["vllm.exe", "mlx_lm.server.exe"],
         "Hugging Face、PyTorch、ModelScope 等模型与本地推理编译缓存"),
    Tool("dev_cache", "MCP / 依赖缓存", "#d4a72c", [], ["node.exe", "uv.exe", "uvx.exe"],
         "MCP 服务器和 AI 工具依赖的 npm / uv / pip / Playwright 等缓存"),
    Tool("system", "崩溃转储", "#9c755f", [], []),
    Tool("unknown", "未识别目录", "#8e8ec4", [], []),
]
TOOL_MAP = {t.key: t for t in TOOLS}

UI_URI = "ui://prune/app.html"
UI_MIME = "text/html;profile=mcp-app"


HARNESSES = ("antigravity", "claude_code", "claude_desktop", "codex", "cursor",
             "windsurf", "trae", "vscode", "opencode")
KINDS = {"old_version": "同族旧版", "backup": "备份残留", "intermediate": "中间产物"}

_EDITORS = ("vscode", "cursor", "windsurf", "trae", "traecn", "traesolo", "traesolocn",
            "kiro", "qoder", "antigravity")
_GENERIC_TOOLS = ("workbuddy", "doubao_work")
_FILE_TOOLS = ("dsh", "kimi", *_GENERIC_TOOLS)
SESSION_TOOLS = ("claude_code", "codex", *(k for k in _EDITORS if k in TOOL_MAP),
                 "cline", "roo", "kilo", *_FILE_TOOLS)

_LOCAL = {
    "ollama": ("Ollama", "http://127.0.0.1:11434/v1"),
    "lmstudio": ("LM Studio", "http://127.0.0.1:1234/v1"),
}
_APIS = {
    "api": ("自定义 OpenAI 兼容 API", "", "", "PRUNE_AI_API_KEY"),
    "deepseek": ("DeepSeek", "https://api.deepseek.com/v1", "deepseek-chat", "DEEPSEEK_API_KEY"),
    "openai": ("OpenAI", "https://api.openai.com/v1", "gpt-4o-mini", "OPENAI_API_KEY"),
    "moonshot": ("Moonshot", "https://api.moonshot.cn/v1", "moonshot-v1-8k", "MOONSHOT_API_KEY"),
    "gemini_api": ("Gemini API", "https://generativelanguage.googleapis.com/v1beta/openai/",
                   "gemini-2.5-flash", "GEMINI_API_KEY"),
}
_CLI = {
    "claude": ("-p", "--output-format", "text", "--tools", ""),
    "codex": ("exec", "-s", "read-only", "--skip-git-repo-check", "-"),
    "gemini": ("-p", ""),
    "kimi": ("--print",),
    "dsh": ("--print",),
}
AI_PROVIDERS = ("none", "auto", *_LOCAL, *_APIS, *_CLI)
