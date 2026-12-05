# Backends, Configuration & Commands Reference

[← Back to Main README](../README.md)

---

## Supported AI Backends

| Backend | Trigger | Description |
|---|---|---|
| **Claude** | Default (no `openai_base_url` set) | Cloud API / subscription via persistent `claude` CLI |
| **Kimi** | `default_backend: "kimi"` or `/kimi` | Persistent `kimi acp` JSON-RPC server (`kimi-code/*`) |
| **Gemini** | `default_backend: "gemini"` or `/gemini` | Persistent `kimi acp` JSON-RPC server (`google/gemini-*`) |
| **Ollama** | `openai_base_url` is set (or `/ollama`) | Local models via Ollama NDJSON streaming |
| **OpenAI-compatible** | `openai_base_url` is set (or `/openai`) | Any OpenAI-compatible SSE server |
| **DeepSeek** | `deepseek_api_key` is set (or `/deepseek`) | Anthropic-compatible endpoint |
| **Codex** | `default_backend: "codex"` (or `/codex`) | OpenAI Codex CLI |
| **Copilot** | `default_backend: "copilot"` (or `/copilot`) | GitHub Copilot SDK |

Switch on the fly from the `◎` chat input with `/claude`, `/kimi`, `/gemini`, `/ollama`, `/openai`, `/codex`, `/copilot`, `/deepseek`, `/backend <name>`, or `/model <id>`.

---

## Settings (`Preferences > Package Settings > PHPPilot > Settings`)

### Model Precedence

```text
default_models[backend]   >   default_model   >   built-in fallback
```

```json
{
    "default_backend": "claude",
    "default_model": "opus",
    "default_models": {
        "claude": "opus",
        "kimi": "kimi-for-coding",
        "openai": "qwen2.5:7b"
    }
}
```

### Provider Configuration Examples

**Kimi / Anthropic-compatible:**
```json
{
    "anthropic_base_url": "https://api.kimi.com/coding/",
    "anthropic_api_key": "sk-ant-api03-...",
    "anthropic_model": "kimi-for-coding"
}
```

**Ollama (Local):**
```json
{
    "openai_base_url": "http://localhost:11434",
    "openai_model": "qwen2.5:7b"
}
```

**OpenAI / Custom Server:**
```json
{
    "openai_base_url": "https://api.example.com/v1",
    "openai_api_key": "sk-...",
    "openai_model": "gpt-4o"
}
```

### General & PHP Settings

| Setting | Default | Description |
|---|---|---|
| `python_path` | `"python3"` | Python 3.10+ interpreter for bridge processes (auto-detected) |
| `permission_mode` | `"acceptEdits"` | `"default"` (prompt all), `"acceptEdits"`, or `"bypassPermissions"` |
| `effort` | `"high"` | Reasoning effort: `"low"`, `"high"`, `"max"` |
| `smart_context_enabled` | `true` | Auto-inject scope, git-modified files, and symbols |
| `auto_add_current_file` | `true` | Auto-attach active file when querying |
| `auto_compact_threshold` | `70` | Auto-send `/compact` when context usage exceeds this % |
| `claude_side_panel` | `true` | Split window into 2 columns (code left, AI chat right) |
| `artisan_command` | `"php artisan"` | Laravel CLI command (supports Docker prefix) |
| `symfony_console_command` | `"php bin/console"` | Symfony CLI command |
| `yii_command` | `"php yii"` | Yii2/Yii3 CLI command |
| `php_command` | `"php"` | PHP binary used by Live App REPL |
| `php_test_command` | `""` | Custom test runner override for `Cmd+Shift+Y` |
| `php_format_on_save` | `true` | Auto-format saved `.php` files with Pint or PHP-CS-Fixer |
| `fix_namespace_on_move` | `"ask"` | Fix PSR-4 namespace and `use` imports on file move (`"ask"`, `"always"`, `"never"`) |
| `php_phpstan_memory_limit` | `"512M"` | Memory limit passed to PHPStan |
| `remote_forward_xdebug` | `true` | Auto-forward `-R 9003:127.0.0.1:9003` over SSH Remote Gateway |
| `remote_sync_max_files` | `10000` | Max project files mirrored locally by Remote Gateway |
| `remote_hosts` | `[]` | Bookmarked SSH URIs shown in `Remote Gateway — Connect to Server (SSH)...` |

---

## Full Command Palette Reference

Type **`PHPPilot`** in `Cmd+Shift+P` / `Ctrl+Shift+P`:

| Command | Keybinding | Description |
|---|---|---|
| **New Session** | — | Start a fresh AI session |
| **New Session with Backend...** | — | Choose AI backend manually |
| **Toggle Output** | `Cmd+Alt+C` / `Ctrl+Alt+C` | Show or hide the AI output view |
| **Inline Edit...** | `Cmd+I` / `Ctrl+I` | Rewrite selected code in-place with Accept/Reject phantom |
| **Smart Actions (Alt+Enter)** | `Alt+Enter` | Unified menu of LSP quick-fixes + AI actions + Test Runner |
| **Fix Error at Cursor** | `Cmd+Shift+.` / `Ctrl+Shift+.` | Fix LSP or PHPStan error at cursor |
| **Go to Definition (Laravel/Yii aware)** | `Cmd+Click` / `Cmd+Alt+B` | Jump to framework routes, views, configs, translations, or LSP definition |
| **Jump Between Source and Test** | `Cmd+Alt+T` / `Ctrl+Alt+T` | Toggle between PHP class and Pest/PHPUnit/Codeception test |
| **Run PHP Test at Cursor** | `Cmd+Shift+Y` / `Ctrl+Shift+Y` | Run single test method under cursor in PTY terminal |
| **Run PHP in App (Tinker / Console)** | `Cmd+Shift+E` / `Ctrl+Shift+E` | Evaluate PHP inside booted Laravel/Symfony/Yii container |
| **Format PHP File (Pint / PHP-CS-Fixer)** | *(Auto on Save)* | Format active `.php` file |
| **Fix Namespace for This File** | — | Sync namespace and project-wide `use` imports to PSR-4 path |
| **Set Up PHP Debugging (Xdebug)** | — | Install Debugger package and generate framework `debugger_configurations` |
| **Remote Gateway — Connect to Server (SSH)...** | — | Connect to `ssh://user@host/path` and mirror workspace |
| **Remote Gateway — Disconnect / Sync / Search / Open File / Forward Port / Status** | — | Manage active SSH Remote Gateway session |
| **Toggle Terminal** | ``Ctrl+` `` | Show/hide embedded `pyte` PTY terminal panel |
| **Attach File...** | `Cmd+Shift+F` / `Ctrl+Shift+F` | Attach file or image to session context |
| **Voice Input** | `Cmd+Shift+R` | Record and transcribe voice prompt via Whisper (macOS) |
| **Undo Message** | `Cmd+Z` (in chat) | Rewind conversation to an earlier turn |
| **Undo Last Edit** | — | Revert the most recent Write/Edit file modification |
| **Skills Marketplace / MCP Marketplace** | — | One-click install from 27 curated skills and 21 MCP servers |
| **Swarm Monitor / Show Usage Graph** | — | Inspect active sessions, subsessions, token usage, and cost |
