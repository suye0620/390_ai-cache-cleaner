# Prune — AI Cache Status Bar

See how much disk space your editor and all tracked AI tools use without
leaving your editor. The down arrow shows the **safe cleanup estimate**.
Hover for the editor breakdown and five largest tools. Click to open the
local Prune visual UI. The extension never performs cleanup.

## Install

1. Install the Prune CLI locally (for example, `pipx install prune-ai`).
   Check that `prune --statusline --status-format json` works.
2. Use **Extensions → Install from VSIX…** or run:

   ```sh
   code --install-extension prune-statusbar-2.1.0.vsix
   ```

   In Cursor, Windsurf, Trae, TRAE SOLO or Antigravity, use the same VSIX
   in the editor's Extensions view or substitute its CLI for `code`.

## Configure

In the editor's **User Settings**, set `prune.command` if the editor cannot
find the local CLI. This machine setting accepts an executable path or an
interpreter followed by an absolute path to the checkout's `app.py`.
Quote interpreter paths containing spaces. No shell is used.

```json
{
  "prune.command": "python3 \"/Users/me/Prune source/app.py\"",
  "prune.refreshSeconds": 180,
  "prune.lang": "en"
}
```

The default language is `zh`; the minimum refresh interval is 30 seconds.
Use **Prune: Refresh AI Disk Usage** to request a fresh scan or **Prune:
Open Visual UI** to reopen the local UI. The extension runs on the UI
machine and uses the CLI's disk statistics, not the contents of your chats.
