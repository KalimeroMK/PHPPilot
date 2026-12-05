# Architecture, Sessions, MCP Tools & Troubleshooting

[← Back to Main README](../README.md)

---

## System Architecture

```text
┌─────────────────┐     JSON-RPC/stdio     ┌──────────────────────┐
│  Sublime Text 4 │ ◄────────────────────► │ bridge/main.py       │ (Claude / DeepSeek)
│  (Plugin Host)  │ ◄────────────────────► │ bridge/kimi_main.py  │ (Kimi / Gemini ACP)
│                 │ ◄────────────────────► │ bridge/openai_main.py│ (Ollama / OpenAI)
│                 │ ◄────────────────────► │ bridge/codex_main.py │ (Codex CLI)
│                 │ ◄────────────────────► │ bridge/copilot_main  │ (GitHub Copilot)
│                 │ ◄──── SSH stdio ─────► │ bridge/remote_agent  │ (Remote Gateway)
└────────┬────────┘                        └──────────────────────┘
         │
         ├─► Unix Socket: mcp_server.py ◄──► mcp/server.py (14 LSP tools, debug, editor, sessions)
         └─► Embedded PTY: terminal/ (pyte VT emulator + ptyprocess, shared by user & AI)
```

---

## Sessions, Memory & Output View

- **Persistent Subprocesses & Auto-Restart:** Bridges run a single persistent CLI process per session with 15s JSON-RPC heartbeats and automatic crash recovery.
- **Session Tags & Bookmarks:** Star (`★`) or tag (`[bugfix, refactor]`) sessions in `~/.claude-sublime/sessions.json`.
- **Diff Preview & One-Click Undo:** Every `Write` / `Edit` tool displays a unified diff before and after execution with an inline `[Undo]` button (`PHPPilot: Undo Last Edit`).
- **Context Window Gauge:** Visual 10-segment status bar indicator (`🟢 ████████░░ 75%`) with automatic `/compact` when usage exceeds `auto_compact_threshold` (default 70%).
- **Persistent Memory:** Stores project conventions in `.claude/memory.json` (or `~/.claude/memory.json`) and injects the top 5 relevant memories into each turn.
- **Skills & MCP Marketplaces:**
  - `PHPPilot: Skills Marketplace` — 27 curated skills injected cleanly into `./CLAUDE.md` or `~/.claude/CLAUDE.md`.
  - `PHPPilot: MCP Marketplace` — 21 one-click MCP servers written to `.mcp.json` or `~/.claude.json`.

---

## MCP Tools Exposed to the AI Agent

| Tool | Purpose |
|---|---|
| `lsp` | 14 subcommands: `hover`, `definition`, `type_definition`, `implementation`, `references`, `completion`, `signature_help`, `call_hierarchy`, `inlay_hint`, `symbols`, `workspace_symbols`, `diagnostics`, `rename`, `code_action` |
| `debug` | Inspect paused Xdebug sessions: `status`, `stack`, `scopes`, `locals`, `evaluate` |
| `terminal_run` / `terminal_read` / `terminal_send` / `terminal_close` | Execute commands and read output from the embedded `pyte` PTY terminal (see [`terminal.md`](terminal.md)) |
| `sublime_eval` / `sublime_tool` | Run Python inspection helpers or saved `.claude/sublime_tools/*.py` scripts inside Sublime |
| `spawn_session` / `set_alarm` / `cancel_alarm` | Spawn parallel subsessions and wake the parent session when background tasks complete (see [`profiles.md`](profiles.md)) |

---

## Running the Test Suite

All **1089 unit & integration tests** run in ~6 seconds using a mock Sublime API without requiring Sublime Text to be open:

```bash
pytest
# or with standard library unittest:
python3 -m unittest discover tests/
```

---

## Troubleshooting & FAQ

- **`python3 not found` or bridge won't start:** Set `"python_path": "/opt/homebrew/bin/python3.12"` (or `/usr/local/bin/python3`) in `PHPPilot > Settings`.
- **`claude` or `kimi` CLI not found on macOS:** GUI apps launched from the Dock do not inherit shell `PATH`. PHPPilot automatically checks `~/.local/bin`, `~/.kimi-code/bin`, `/opt/homebrew/bin`, and `/usr/local/bin`, or you can set `"claude_cli_path"` explicitly.
- **Enter inserts a newline instead of accepting autocomplete:** Ensure `"auto_complete_commit_on_tab": false` in `Preferences.sublime-settings` so both `Enter` and `Tab` commit completions.
- **Rebuild `@codebase` TF-IDF index:** Run `rm -f ~/.claude/codebase_index/*.db`.
- **Debug logs:**
  - Bridge log: `/tmp/sublime-claude-<uid>/claude_bridge.log`
  - CLI stderr: `/tmp/sublime-claude-<uid>/claude_cli_stderr_{session_id}.log`
  - Saved sessions: `~/.claude-sublime/sessions.json`
  - Saved remote hosts: `~/.claude-sublime/remote_hosts.json`
