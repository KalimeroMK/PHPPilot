# PHPPilot for Sublime Text

[![tests](https://github.com/KalimeroMK/PHPPilot/actions/workflows/tests.yml/badge.svg)](https://github.com/KalimeroMK/PHPPilot/actions/workflows/tests.yml)

A lightweight (~250 MB RAM) PHP, **Laravel**, **Symfony**, and **Yii2/Yii3** IDE & multi-model AI assistant for Sublime Text 4 — powered by [Kimi](https://kimi.ai/), [Google Gemini](https://deepmind.google/technologies/gemini/), [Claude Code](https://claude.ai/claude-code), [Ollama](https://ollama.com/), [OpenAI](https://openai.com/), [Codex CLI](https://github.com/openai/codex), [GitHub Copilot CLI](https://github.com/features/copilot/cli), [DeepSeek](https://api-docs.deepseek.com/), and `LSP-intelephense`.

**Built on top of [tommo/sublime-claude](https://github.com/tommo/sublime-claude) (MIT License)** — extended into a full-featured PHP framework IDE suite with live string autocomplete, PhpStorm-style `Alt+Enter` smart actions, `Cmd+I` inline edits, single-method test runner, live Tinker/Kernel/Yii REPL, Pint/PHP-CS-Fixer/PHPStan/Psalm integration, MCP & Skills marketplaces, and 1074 unit tests.

**Repository:** https://github.com/KalimeroMK/PHPPilot

---

## Table of Contents

- [Quick Start](#quick-start)
- [Comparison with Original](#comparison-with-original)
- [What's New](#whats-new)
- [Requirements](#requirements)
- [Installation](#installation)
- [Backends](#backends)
- [Usage](#usage)
  - [Commands](#commands)
  - [Inline Input Mode](#inline-input-mode)
  - [Attach File / Image](#attach-file--image)
  - [Drag & Drop](#drag--drop)
- [Settings](#settings)
  - [Backend Selection](#backend-selection)
  - [General Settings](#general-settings)
  - [PHP / Laravel / Symfony / Yii Settings](#php--laravel--symfony--yii-settings)
  - [Permission Modes](#permission-modes)
  - [Project Settings](#project-settings-sublime-project)
- [Context & PHP IDE Suite](#context)
  - [Smart Context (Auto)](#smart-context-auto)
  - [Cmd/Ctrl+Click Navigation (Laravel / Symfony / Yii)](#cmdctrlclick-to-go-to-definition)
  - [Live Framework Autocomplete](#live-framework-autocomplete)
  - [PhpStorm Shortcuts, Test Runner & Live App REPL](#phpstorm-shortcuts-test-runner--live-app-repl)
  - [Step Debugging (Xdebug)](#step-debugging-xdebug)
  - [Namespace Follows the File](#namespace-follows-the-file)
  - [@-Commands](#-commands)
  - [Laravel, Symfony & Yii Context Commands](#laravel-symfony--yii-context-commands)
  - [Related Files (Manual)](#related-files-manual)
- [Voice Input](#voice-input)
- [Terminal Integration](#terminal-integration)
- [Sessions](#sessions)
  - [Auto-Restart on Bridge Crash](#auto-restart-on-bridge-crash)
  - [Session Tags](#session-tags)
  - [Token Usage Graph](#token-usage-graph)
  - [Persistent Memory](#persistent-memory)
- [Output View](#output-view)
  - [Diff Preview & Undo](#diff-preview--undo)
  - [Context Window Gauge](#context-window-gauge)
  - [Agent Swarm Monitor](#agent-swarm-monitor)
  - [Skills Marketplace](#skills-marketplace)
  - [MCP Marketplace](#mcp-marketplace)
- [MCP Tools (Sublime Integration)](#mcp-tools-sublime-integration)
- [Subagents](#subagents)
- [Tests](#tests)
- [Architecture](#architecture)
- [Troubleshooting & FAQ](#troubleshooting--faq)
- [License](#license)

---

## Quick Start

Install in 10 seconds with a single command (auto-configures `PHPPilot`, `Package Control`, `LSP`, and `LSP-intelephense`):

```bash
# macOS & Linux:
curl -fsSL https://raw.githubusercontent.com/KalimeroMK/PHPPilot/main/install.sh | bash
```

```powershell
# Windows (PowerShell):
irm https://raw.githubusercontent.com/KalimeroMK/PHPPilot/main/install.ps1 | iex
```

Or via **Sublime Package Control**:
- **Official Channel:** `Cmd+Shift+P` → `Package Control: Install Package` → **`PHPPilot`**
- **Direct GitHub Repo (instant):** `Cmd+Shift+P` → `Package Control: Add Repository` → `https://github.com/KalimeroMK/PHPPilot` → `Package Control: Install Package`

Then open Sublime Text 4:
1. Open your PHP / Laravel / Symfony / Yii folder (`PHPPilot` offers 1-click install if any LSP or Blade/Twig package is missing).
2. Press `Cmd+Alt+C` (`Ctrl+Alt+C`) or `Cmd+Shift+P` → **`PHPPilot: New Session`**.
3. Configure optional API keys / local Ollama URL via `Preferences > Package Settings > PHPPilot > Settings`.

[↑ Back to Top](#table-of-contents)

---

## Comparison with Original

| Feature | tommo/sublime-claude | This Extended Version |
|---------|---------------------|----------------------|
| **Backends** | Claude, Codex, Copilot, DeepSeek | + Kimi CLI, Gemini, Ollama, OpenAI |
| **Context Tools** | Manual add only | Smart Context, `@codebase` TF-IDF search, `@web` DuckDuckGo, auto-related files |
| **PHP Framework Suite** | — | **Laravel, Symfony & Yii2/Yii3**: `@model` (Eloquent, Doctrine `#[ORM]`, Yii ActiveRecord), `@routes` (`routes/*.php`, modules, `#[Route]`, YAML), `@module`, `@artisan`/`@console`, `@quality` (Pint, PHP-CS-Fixer, PHPStan, Psalm), `@branch` |
| **Live PHP Autocomplete** | — | Zero-RAM `on_query_completions` popup inside `route()`, `view()`, `config()`, `__()`, `<x-…>`, Twig `path()`/`render()`, Yii `Url::to()`/`Yii::t()` |
| **Framework Navigation** | — | Cmd+Click on Blade, Livewire, Twig, Symfony routes/params, Yii controller views/aliases/routes, plus clickable `file:line` & tool folding in chat |
| **PhpStorm Workflows** | — | `Alt+Enter` Smart Actions (LSP quick-fixes + AI), `Cmd+Alt+T` Source↔Test jump, `Cmd+Shift+Y` Run Test at Cursor (Pest/PHPUnit/Codeception), `Cmd+Shift+E` Live App REPL / Tinker Scratchpad, Pint / PHP-CS-Fixer auto-format on save |
| **Inline Edit (`Cmd+I`)** | — | In-place editor rewrite with `[✓ Accept]` / `[✕ Reject]` phantom (`Cmd+Enter` / `Esc`) |
| **Dev Workflows** | — | Slash switcher (`/claude`, `/kimi`, `/gemini`, `/ollama`, `/model`), `Fix Error at Cursor` (`Cmd+Shift+.`), `Review Branch`, `Generate PHP Test` |
| **Namespace on Move** | — | Moving or renaming a `.php` file fixes its namespace from the `psr-4` map and updates every `use` of the old name |
| **Step Debugging** | — | One-command Xdebug setup through the Debugger package, framework-aware `debugger_configurations`, and a `debug` tool that reads the live stack and evaluates in the paused frame |
| **MCP Marketplace** | — | 21 curated MCP servers, one-click install |
| **Skills Marketplace** | — | 27 curated skills (global / per-project) |
| **Monitoring** | — | Swarm Monitor, Token Usage Graph, Context Gauge |
| **Undo Last Edit** | — | One-click undo of the most recent Write/Edit tool |
| **Voice Input** | — | macOS voice-to-text via Whisper |
| **Drag & Drop** | — | Drop files/images onto output view |
| **Attach File / Image** | — | `Cmd+Shift+F` — attach any file or image to context |
| **Persistent Memory** | — | AI remembers facts across sessions |
| **Session Tags** | — | Label sessions for organization (e.g. `bugfix, refactor`) |
| **Auto-Restart** | Manual restart on crash | Heartbeat + auto-restart on bridge crash |
| **Generate Commit** | — | Generate commit message from `git diff --staged` |
| **Git Status** | — | Show `git status --short` in output view |
| **LSP Tools** | hover, definition, references, symbols, workspace_symbols, diagnostics | + completion, signature_help, type_definition, implementation, call_hierarchy, inlay_hint, rename, code_action (14 total) |
| **Tests** | Minimal | 1074 unit tests, mock Sublime API |

[↑ Back to Top](#table-of-contents)

---

## What's New

This build extends the base project with additional features, bug fixes, and a full test suite.

### Additional Features (not in the original)

| Feature | Description |
|---------|-------------|
| **Inline Edit (`Cmd+I` / `Ctrl+I`)** | Rewrite selected code or current line in-place with automatic indentation alignment and `[✓ Accept ⌘↵]` / `[✕ Reject Esc]` phantom bar |
| **Slash Backend & Model Switcher** | Switch providers or models straight from `◎` input: `/claude`, `/kimi`, `/gemini`, `/ollama`, `/openai`, `/codex`, `/copilot`, `/deepseek`, `/backend <name>`, `/model <id>` |
| **Fix Error at Cursor (`Cmd+Shift+.`)** | Reads LSP diagnostics at/near the cursor (falling back to PHPStan for `.php`) and sends a surgical root-cause fix prompt |
| **Generate PHP Test** | Detects Pest vs PHPUnit from `composer.json`, computes `Unit` vs `Feature` target path, attaches Laravel model schema when applicable, and generates + runs the test |
| **Branch Review (`@branch`)** | Collects `git diff` against the base branch (or working tree) plus Pint/PHPStan findings on changed PHP files; paired with `PHPPilot: Review Branch` |
| **Clickable Paths & Tool Folding** | `Cmd+Click` opens project-relative, `#L35`, and shortened `.../file.php:line` references in the code pane, or folds/unfolds tool output blocks |
| **Context Window Gauge** | Visual 10-segment bar in the status bar showing context usage percentage with color coding (🟢🟡🔴) |
| **Auto-Compact Context** | Automatically sends `/compact` when context exceeds a threshold (default 70%) — prevents empty responses from context overflow |
| **Claude CLI Auto-Detection** | Auto-finds `claude` binary in common paths (`~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`) when not in PATH |
| **Session Tags** | Label sessions with comma-separated tags (e.g. `bugfix, refactor`) — shown in status bar and persisted across restarts |
| **Attach File / Image** | Single command (`Cmd+Shift+F`) for attaching any file or image to context — auto-detects file type and sends images as binary |
| **Drag & Drop** | Drop files or images directly onto the output view — automatically added to context |
| **Token Usage Graph** | `PHPPilot: Show Usage Graph` — ASCII bar chart of token usage per query, 100-query history persisted |
| **Agent Swarm Monitor** | `PHPPilot: Swarm Monitor` — dashboard showing all active sessions, subsessions, statuses, and costs |
| **MCP Marketplace** | `PHPPilot: MCP Marketplace` — browse and install 21 curated MCP servers with one-click auto-install |
| **Skills Marketplace** | `PHPPilot: Skills Marketplace` — browse and install 27 curated skills (global or per-project). Skills inject into `~/.claude/CLAUDE.md` or `./CLAUDE.md` |
| **Undo Last Edit** | One-click undo of the most recent Write/Edit file change |
| **Smart Context** | Auto-adds current scope, git-modified files, relevant open files, and symbol definitions to queries — with caching and `.gitignore` filtering |
| **Persistent Memory** | AI remembers facts, preferences, and decisions across sessions via `.claude/memory.json` |
| **Scroll Respect** | Viewport-aware auto-scroll — doesn't jump to bottom when reading history |
| **Generate Commit Message** | Generate commit message from `git diff --staged` |
| **Git Status** | Show `git status --short` in output view |
| **Laravel Model Truth** | `@model` replays the migrations — `database/migrations` plus every per-module and tenant directory — so the AI sees the table's real columns, types, nullability and foreign keys instead of guessing from `$fillable` |
| **Project-Wide Route Map** | `@routes` parses every file that declares routes, nests group prefixes/names/middleware correctly and expands `Route::resource`. On a modular project that is 428 routes where the old `routes/*.php` scan found 11 |
| **Module Slices** | `@module <Name>` gives one feature's whole vertical: models with tables and relations, controllers with their methods, form requests with their validation rules, actions, DTOs, policies, observers, repositories, migrations and routes |
| **Artisan Bridge** | `@artisan route:list / db:table / model:show / about` asks the running app for what only the framework knows. Configurable command, so a dockerised app works too |
| **PHP Quality Loop** | `@quality` runs the project's own Pint and PHPStan and feeds the findings back — a signal intelephense diagnostics cannot give, since they know nothing about your PHPStan level or Pint ruleset |
| **Blade & Livewire Navigation** | Cmd/Ctrl+Click resolves `<x-forms.input />` and `<livewire:brand.table />` component tags, which carry no quotes and so were invisible to the helper-call resolver |
| **Full LSP Tool Surface** | 14 `lsp` subcommands give Claude the language server's own view of the code — `completion` (what is callable here), `signature_help`, `type_definition`, `implementation`, `call_hierarchy`, `inlay_hint`, `rename` and `code_action`, alongside the original hover/definition/references/symbols/diagnostics |
| **Step Debugging (Xdebug)** | `PHPPilot: Set Up PHP Debugging (Xdebug)` installs the [Debugger](https://github.com/daveleroy/sublime_debugger) package and writes `debugger_configurations` for what the project has (Sail path mapping, `artisan` / `bin/console` / `yii`, Pest or PHPUnit). The agent's `debug` tool reads the live session: `status`, `stack`, `scopes`, `locals`, `evaluate` |
| **Namespace Follows the File** | Moving or renaming a `.php` file fixes its `namespace` from the `psr-4` map in `composer.json`, renames the class to match the file, and updates every `use` and fully qualified mention of the old name. `fix_namespace_on_move`: `ask` / `always` / `never` |
| **Undo Clear Output** | `PHPPilot: Undo Clear Output` restores the output view after `Clear Output`. The restore logic existed but no command reached it |
| **Continuous Integration** | GitHub Actions runs the suite on Python 3.10, 3.12, 3.13 and 3.14 on every push and pull request, plus a pyflakes job that fails on undefined names |
| **LSP Install Check** | Auto-detects opened folders/files and offers one-click install of `LSP`, `LSP-intelephense` (`composer.json`), `Laravel Blade` (`artisan`), `PHP-Twig` (`bin/console`), `LSP-typescript`, `LSP-pyright`, `LSP-gopls`, `LSP-rust-analyzer` (auto-bootstrapping Package Control on fresh Sublime installs) |
| **Comprehensive Test Suite** | 1074 unit tests covering all core utilities, running in ~6s with a mock Sublime API |

### Bug Fixes

| Issue | Fix |
|-------|-----|
| `Bash(git:*)` also allowed `git status && curl x \| bash` | An auto-allow pattern matched if any one command in the line matched, and nothing looked inside `$(...)` or backticks. Every command in the chain has to be covered now, substitutions included; `cd`, `export` and the like ride along, `source` does not. The Always button saves one pattern per command so the same line does not prompt again |
| A directory grant could be escaped with `..` | `Edit(/srv/app/)` also matched `/srv/app/../../root/.ssh/authorized_keys`. Paths are normalized before they are compared |
| `rm -rf $HOME` passed the guardrail | `$HOME`, `${HOME}` and `~` are now blocked at the same depth as absolute paths |
| `@web` ran with TLS verification off | `web_search.py` disabled certificate and hostname checks for results that go straight into the prompt. Verification is back on |
| A Copilot turn that asked for permission hung forever | `copilot_main` awaited each request, so while a query ran nothing read stdin and the permission response never arrived. All five bridges now share the `BaseBridge` loop, which dispatches each request as a task |
| A bridge gave no reply to a request that was valid JSON but not an object | It reached the handler as a string and the error path crashed too. The loop answers `-32600` and keeps reading |
| A repeated permission response killed the Claude bridge's handler | `set_result` was called on a future that was already done. It is checked first, as the other bridges did |
| `Git Status` and `Generate Commit Message` froze the editor | Both ran `git` on Sublime's main thread with a 10-second timeout, twice for the commit message. They run on a worker thread |
| `Clear Notifications` raised `NameError` instead of showing the error | The message was read from `except ... as e` inside a `lambda` that ran after Python had cleared `e` |
| `Permission Mode...` marked the wrong mode | The picker assumed `default` when the setting was absent; sessions start in `acceptEdits`. Both read the same default |
| The MCP socket lived at a guessable path in `/tmp` | The runtime directory was spelled out in four files. It is defined once, prefers `XDG_RUNTIME_DIR`, and refuses a directory owned by another user |
| Persona picker defaulted to the wrong port | `persona_client` said 5050, the documented `persona_url` says 5002. The picker itself existed twice, in `New Session` and `Switch Session...`; it is one module now |
| `@model` and `@routes` in the `@` menu did nothing | The menu offered them but the handler had no branch for either, so choosing one silently closed the panel. Any `@`-command now inserts its text |
| PHPStan reported a clean file it had never analysed | It crashes on PHP's stock 128M limit and returns zero errors; runs now default to 512M |
| Pint and PHPStan findings were silently dropped | Both wrap their JSON in banner text, so parsing the whole stream failed and read as "nothing to fix" |
| The terminal panel showed stale output and escape junk | It was a text appender, not a terminal: `clear` was stripped rather than honoured so old output stayed, `\r` never overwrote a line, and the `?2004h` / `]0;title` sequences every shell emits were left in the buffer. The panel now hosts the same `pyte` PTY the tabs and the agent use |
| Toggling the terminal panel erased its scrollback | `create_output_panel` returns the existing view but empties it, and the panel was recreated on every show |
| `default_model` in the settings file did nothing | The built-in fallback was checked before the user's own setting, and it is always set, so every claude session requested `opus` no matter what the file said. Precedence is now `default_models[backend]` > `default_model` > built-in, with `anthropic_model` kept working as a claude-only alias |
| A resumed session opened an empty tab | Nothing said which conversation it was or whether the resume had connected, so a working resume looked identical to a broken one. The tab now opens with a recap: turn count, when it was last active, and the last exchanges |
| Messages shown at session start were written nowhere | `output.text()` appends to the conversation turn in progress and returns silently when there is none — which is always the case at init, so the "Session expired" notice never appeared. Those go through `output.note()` now |
| A command sent to a just-opened terminal vanished | A freshly spawned `zsh -i -l` sources its rc files before reading stdin; sends now wait for the prompt |
| Import error | Fixed `ClaudeInsertCommand`/`ClaudeReplaceCommand` imported from wrong module |
| Python 3.8-syntax compatibility | Replaced `int \| None`, `dict[]`, `list[]` with `Optional`, `Dict`, `List` — kept for the `.python-version` 3.8 alias |
| Mouse selection unresponsive | Fixed dynamic `read_only` toggling to allow selection while protecting conversation history |
| Input mode leaks | Blocked typing/pasting outside the input area when in input mode |
| Orphaned view reconnection | Fixed blank lines being added on every reconnect after Sublime restart |
| Reset input mode | Fixed command to properly re-enter input mode after cleanup instead of leaving view in an unusable state |
| Duplicate event handlers | Removed duplicate `on_activated` and non-existent imports that caused runtime errors |
| Dead code cleanup | Removed unused commands and modules that added unnecessary bloat |
| **Stderr pipe deadlock** | `--verbose` filled stderr pipe (~64KB), blocked stdout. Fixed by redirecting stderr to per-session log file |
| **StreamReader chunk limit** | `readline()` crashed on large tool results (>64KB). Fixed by chunked reading with manual newline splitting |
| **Claude CLI not in PATH** | Sublime Text on macOS doesn't inherit shell PATH. Fixed by `claude_cli_path` setting + auto-detection of common install paths |
| **Session lock deadlock** | Per-query CLI spawned new process with `--resume`, but old process held session lock. Fixed by persistent CLI process |
| **Bridge race condition** | `_drain_stale()` 0.05s timeout could cancel `_start_query()` mid-flight, leaving zombie subprocess. Removed |
| **Python 3.13/3.14 compat** | Removed deprecated `loop=` kwargs from `asyncio.StreamReader`/`StreamReaderProtocol`; replaced `imghdr` (removed in 3.13) with a magic-byte detector |
| **Duplicate command and listener registration** | `claude_code.py` and `commands.py` re-exported classes whose defining modules are themselves top-level plugin modules, so Sublime registered each one 2–3 times: 186 registrations for 102 commands, and `ClaudeCodeEventListener` twice — every `on_activated`/`on_close`/`on_post_save` fired twice after any plugin file was saved. Both modules now pin `__all__` |
| **Bridge skipped Python 3.14** | Interpreter detection stopped at `python3.13`, so a machine whose newest Python is 3.14 fell through to `python3` — 3.9 here, below the bridge's minimum |
| **`code_action` returned nothing** | `context.diagnostics` was sent empty, but intelephense's quickfixes are diagnostic-driven: the same position gave 0 actions with `[]` and 4 with the line's diagnostic passed through |
| **`code_action --apply` refused everything** | Intelephense's actions carry a `Command` rather than an edit and it answers `codeAction/resolve` with `Unhandled method`, so the apply path always hit its "carries no edit" branch. It now falls through to `workspace/executeCommand` |
| **MCP config race** | Per-session temp files for MCP config and stderr logs prevent collisions between parallel sessions |

[↑ Back to Top](#table-of-contents)

---

## Requirements

- Sublime Text 4 (build 4205+ runs plugins on Python 3.14; older builds use the
  3.8 host, which still works — package code is kept 3.8-syntax-clean)
- Python 3.10+ for the bridge (auto-detected newest-first: python3.15 … python3.10, then uv, then pyenv)
- Optional, for the `lsp` tools: the `LSP` package plus a language server
  (`LSP-intelephense`, `LSP-typescript`, `LSP-pyright`, `LSP-gopls`,
  `LSP-rust-analyzer`). The plugin offers to install both on first run —
  `LSP` alone is a framework with no server, so both are needed.
- One or more backends:
  - **Claude** — `claude` CLI (v2.1+, native binary)
  - **Kimi / Gemini** — `kimi` Code CLI (`~/.kimi-code/bin/kimi`, persistent `kimi acp` server powering `kimi-code/*` and `google/gemini-*` models)
  - **Ollama** — local models (qwen, llama, mistral, etc.)
  - **OpenAI-compatible** — any OpenAI-compatible API server
  - **DeepSeek** — API key only
  - **Codex CLI** — optional
  - **GitHub Copilot CLI** — optional

```bash
# Kimi/Claude (required for claude backend)
claude update   # or install from https://claude.ai/claude-code

# Ollama (optional, for local models)
brew install ollama
ollama pull qwen2.5:7b

# Codex CLI (optional)
npm install -g @openai/codex
```

**Note:** Authenticate your chosen CLI before using this plugin. For Kimi/Claude, run `claude` once to authenticate.

[↑ Back to Top](#table-of-contents)

---

## Installation

### Option 1: One-Command Installer (macOS / Linux / Windows)

Installs `PHPPilot` into Sublime's `Packages/PHPPilot` folder, registers `LSP` + `LSP-intelephense` in Package Control, and verifies `php`, `node`, `python3`, and AI CLIs:

```bash
# macOS & Linux
curl -fsSL https://raw.githubusercontent.com/KalimeroMK/PHPPilot/main/install.sh | bash
```

```powershell
# Windows PowerShell
irm https://raw.githubusercontent.com/KalimeroMK/PHPPilot/main/install.ps1 | iex
```

Update anytime from inside Sublime via `Cmd+Shift+P` → **`PHPPilot: Update Plugin`** (or re-run the command above).

### Option 2: Sublime Package Control

1. `Cmd+Shift+P` / `Ctrl+Shift+P` → **`Package Control: Install Package`** → **`PHPPilot`**
   *(Before the official channel PR merges, run `Package Control: Add Repository` → `https://github.com/KalimeroMK/PHPPilot` first. See [`packaging/SUBMISSION.md`](packaging/SUBMISSION.md) for the channel entry.)*

### Option 3: Manual Git Clone / Symlink

```bash
# macOS
ln -s /path/to/sublime-claude ~/Library/Application\ Support/Sublime\ Text/Packages/PHPPilot

# Linux
ln -s /path/to/sublime-claude ~/.config/sublime-text/Packages/PHPPilot

# Windows
mklink /D "%APPDATA%\Sublime Text\Packages\PHPPilot" C:\path\to\sublime-claude
```

[↑ Back to Top](#table-of-contents)

---

## Backends

The plugin auto-detects which backend to use based on your settings:

| Backend | Trigger | Description |
|---------|---------|-------------|
| **Claude** | Default (no `openai_base_url` set) | Cloud API / subscription via persistent `claude` CLI |
| **Kimi** | `default_backend: "kimi"` or `/kimi` | Persistent `kimi acp` JSON-RPC server (`kimi-code/*`) |
| **Gemini** | `default_backend: "gemini"` or `/gemini` | Persistent `kimi acp` JSON-RPC server (`google/gemini-*`) |
| **Ollama** | `openai_base_url` is set (or `/ollama`) | Local models via Ollama NDJSON streaming |
| **OpenAI-compatible** | `openai_base_url` is set (or `/openai`) | Any OpenAI-compatible SSE server |
| **DeepSeek** | `deepseek_api_key` is set (or `/deepseek`) | Anthropic-compatible endpoint |
| **Codex** | `default_backend: "codex"` (or `/codex`) | OpenAI Codex CLI |
| **Copilot** | `default_backend: "copilot"` (or `/copilot`) | GitHub Copilot SDK |

You can also force a backend with `"default_backend": "claude" | "kimi" | "gemini" | "openai" | "deepseek" | "codex" | "copilot"`.

[↑ Back to Top](#table-of-contents)

---

## Usage

### Commands

All commands available via Command Palette (`Cmd+Shift+P` / `Ctrl+Shift+P`): type **"PHPPilot"**

| Command | Keybinding | Description |
|---------|------------|-------------|
| **Inline Edit...** | `Cmd+I` / `Ctrl+I` | Rewrite selected code or current line in-place with `[✓ Accept]` / `[✕ Reject]` phantom |
| **Accept Inline Edit** | `Cmd+Enter` / `Ctrl+Enter` | Accept pending inline edit preview |
| **Reject Inline Edit** | `Escape` | Revert pending inline edit back to original code |
| **Fix Error at Cursor** | `Cmd+Shift+.` / `Ctrl+Shift+.` | Send LSP diagnostic (or PHPStan error) at cursor for a surgical fix |
| **Smart Actions (Alt+Enter)** | `Alt+Enter` | Unified menu of Intelephense LSP quick-fixes + AI Fix + Inline Edit + PHP Test actions |
| **Format PHP File (Pint / PHP-CS-Fixer)** | *(Auto on Save)* | Format `.php` file using project `pint.json` or `.php-cs-fixer*.php` (also runs automatically on save) |
| **Jump Between Source and Test** | `Cmd+Alt+T` / `Ctrl+Alt+T` | Toggle between PHP class and its Pest/PHPUnit/Codeception test (or offer to create it) |
| **Run PHP Test at Cursor** | `Cmd+Shift+Y` / `Ctrl+Shift+Y` | Run the single Pest `it()` / PHPUnit `#[Test]` / Codeception method under cursor in terminal |
| **Run PHP Test File / Re-run Last** | — | Run the full test file or re-run the last PHP test from anywhere |
| **Run PHP in App (Tinker / Console)** | `Cmd+Shift+E` / `Ctrl+Shift+E` | Evaluate selected PHP (or Scratchpad) inside booted Laravel/Symfony/Yii app with inline phantom result |
| **Open PHP Scratchpad** | — | Open an interactive `PHP Scratchpad.php` buffer bound to your project container |
| **Generate PHP Test** | — | Generate and run Pest or PHPUnit test for active `.php` file |
| **Review Branch** | — | Review branch diff vs base branch with Pint/PHP-CS-Fixer/PHPStan/Psalm report |
| **Go to Definition (Laravel/Yii aware)** | `Cmd+Alt+B` / `Cmd+Click` | Navigate Blade/Livewire/Twig/Laravel/Symfony/Yii strings, else hand off to LSP |
| Query | — | Send a query to Claude |
| Query Selection | — | Query about selected code |
| Query File | — | Query about current file |
| Add Current File | — | Add file to context (+ auto-related files) |
| Add Selection | — | Add selection to context |
| Add Open Files | — | Add all open files to context |
| Add Current Folder | — | Add folder path to context |
| Clear Context | — | Clear pending context |
| New Session | — | Start a fresh session (auto-detects backend) |
| New Session with Backend... | — | Pick backend manually |
| Configure Settings | — | Open settings file |
| Undo Message | `Cmd+Z` | Rewind conversation — shows quick panel to select target turn |
| **Undo Last Edit** | — | Undo the most recent Write/Edit file change |
| **Add Memory** | — | Save a persistent fact/preference for AI to remember |
| **List Memories** | — | Browse and delete stored memories |
| **Clear All Memories** | — | Wipe all stored memories |
| Copy Conversation | — | Copy full conversation to clipboard |
| Save Checkpoint... | — | Save current conversation state |
| View Session History... | — | Browse conversation history |
| Restart Session | — | Restart current session, keep output view |
| Resume Session... | — | Resume a previous session |
| Switch Session... | — | Switch between active sessions |
| Fork Session | — | Fork current session (branch conversation) |
| Fork Session... | — | Fork from a saved session |
| Rename Session... | — | Name the current session |
| **Tag Session...** | — | Add comma-separated tags to session |
| Sleep Session | — | Put session to sleep (disconnect, keep view) |
| Wake Session | — | Reconnect a sleeping session |
| Stop Session | — | Disconnect and stop |
| Toggle Output | `Cmd+Alt+C` | Show/hide output view |
| Interrupt | `Alt+Escape` | Stop current query |
| Queue Prompt | — | Queue a prompt while query is running |
| Reset Input Mode | — | Force re-enter input mode |
| Select Effort | — | Choose reasoning effort (low/high/max) |
| Select Model | — | Switch model for current session |
| Set Default Model | — | Set default model for new sessions |
| Refresh Models | — | Refresh model list from API |
| Search Sessions | — | Search across all saved sessions |
| Clear Notifications | — | Clear all notification badges |
| Permission Mode... | — | Toggle permission mode (default/acceptEdits/bypass) |
| Manage Auto-Allowed Tools... | — | View/remove auto-allowed tool patterns |
| Open Link at Cursor | `Cmd+Click` | Open URL or `file:line` / `.../short/path` in editor (or fold tool output) |
| Toggle Tool Output Fold | — | Fold or unfold tool output block under cursor |
| **Show Usage** | — | Show token usage for current query |
| **Show Usage Graph** | — | ASCII bar chart of token usage per query |
| **Attach File...** | `Cmd+Shift+F` | Attach any file or image to context (auto-detects type) |
| **Swarm Monitor** | — | Dashboard of all active sessions and subsessions |
| **MCP Marketplace** | — | Browse and install 21 MCP servers with one click |
| **Check / Install PHP & LSP Setup** | — | Verify and one-click install `LSP`, `LSP-intelephense`, `Laravel Blade` / `PHP-Twig` (+ check `php` & `node` binaries) |
| **Generate Commit Message** | — | Generate commit message from `git diff --staged` |
| **Git Status** | — | Show `git status --short` in output view |
| **Voice Input** | `Cmd+Shift+R` | Record audio, transcribe via Whisper API, insert text (macOS only) |
| Open Terminal | — | Open a new embedded PTY terminal tab |
| Toggle Terminal | ``Ctrl+` `` | Show/hide PTY-based terminal panel |
| Send to Terminal | ``Ctrl+Shift+` `` | Send command to terminal panel |
| Output Settings | — | Edit `ClaudeOutput.sublime-settings` |
| **Skills Marketplace** | — | Browse and install 27 curated skills |
| **List Active Skills** | — | Show currently active skills |
| **Disable All Skills** | — | Disable all active skills |

### Inline Input Mode

The output view features an inline input area (marked with `◎`) where you type prompts directly:

- **Enter** - Submit prompt
- **Shift+Enter** - Insert newline (multiline prompts)
- **Slash commands** - `/claude`, `/kimi`, `/gemini`, `/ollama`, `/openai`, `/codex`, `/copilot`, `/deepseek`, `/backend <name>` (optional prompt after command sends immediately), `/model [id]`, `/clear`, `/compact`, `/context`
- **@** - Open context menu (add files, `@codebase`, `@git`, `@branch`, `@web`, `@model`, `@routes`, `@module`, `@artisan`, `@quality`, browse, or clear context)
- **Alt+Escape** - Interrupt current query

When a permission prompt appears:
- **Y/N** - Allow or deny the tool
- **S** - Allow same tool for 30 seconds
- **A** - Always allow this tool pattern
- **B** - **Batch Allow** — auto-approves all Write/Edit tools for the current query (useful for multi-file refactoring)

For Write/Edit tools, the permission block shows a **diff preview** so you can see exactly what will change before approving.

### Attach File / Image

**`PHPPilot: Attach File...`** (`Cmd+Shift+F`) — attach any file to the current session:
- **Images** (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.svg`) → sent as binary context with correct MIME type
- **Regular files** → sent as text content
- Uses native macOS file picker (or input panel on other platforms)

### Drag & Drop

Drop files directly onto the **Claude output view**:
- **Images** (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.svg`) → automatically added as image context
- **Regular files** → automatically added as file context

### Menu

Tools > PHPPilot

### Context Menu

Right-click in any editor buffer for quick access to:
- **PHPPilot: Ask AI** — query about the current selection (or current line)
- **PHPPilot: Inline Edit...** — rewrite selection/line in-place (`Cmd+I` / `Ctrl+I`)
- **PHPPilot** submenu:
  - **Smart Actions (Alt+Enter)** — unified LSP quick-fixes + AI actions
  - **Fix Error at Cursor** — fix the LSP or PHPStan error on the current line (`Cmd+Shift+.`)
  - **Format PHP File (Pint / PHP-CS-Fixer)** — format with project config
  - **Jump Between Source and Test** — toggle PHP class ↔ test (`Cmd+Alt+T`)
  - **Run PHP Test at Cursor** — run single test method in terminal (`Cmd+Shift+Y`)
  - **Run PHP in App (Tinker / Console)** — evaluate PHP in booted app (`Cmd+Shift+E`)
  - **Generate PHP Test** — generate and run a Pest/PHPUnit test for the active PHP class
  - **Attach File...** — attach a file or image to session context

---

## Settings

`Preferences > Package Settings > PHPPilot > Settings`

### Choosing the model

`Cmd+Shift+P` → **PHPPilot: Settings** opens the settings file next to the
defaults. Which model a new session asks for is resolved most-specific-first:

```
default_models[backend]   >   default_model   >   built-in fallback
```

```json
{
    "default_model": "opus",
    "default_models": {"claude": "opus", "openai": "qwen2.5:7b"}
}
```

To change it without editing the file: **PHPPilot: Select Model** switches the
running session, **PHPPilot: Set Default Model** persists the choice. The status
bar shows the model in use.

`anthropic_model` still works as a claude-only alias for `default_model`.

If a session starts with no model chosen for its backend, the settings file
opens so the choice gets made rather than silently defaulted — once per backend
per Sublime run, and the session starts meanwhile. Turn it off with
`"prompt_for_model": false`.

**Reading the model name honestly:** an Anthropic-compatible provider echoes
back whatever model name you send it, and it receives Claude Code's own system
prompt. So a Kimi or gateway session will report a Claude model in the status
bar *and* answer "I am Claude" if you ask it — neither is evidence of who
served the request. The destination is what you set in `anthropic_base_url`.

[↑ Back to Top](#table-of-contents)

---

### Backend Selection

The plugin auto-detects the backend from what you configure. You can also force one explicitly.

**Kimi / Claude (default):**
```json
{
    "anthropic_base_url": "https://api.kimi.com/coding/",
    "anthropic_api_key": "sk-ant-api03-...",
    "anthropic_model": "kimi-for-coding"
}
```
If left empty, the plugin uses your global `claude` CLI configuration (`~/.claude/settings.json`).

**Ollama (local):**
```json
{
    "openai_base_url": "http://localhost:11434",
    "openai_model": "qwen2.5:7b"
}
```

**OpenAI-compatible (custom server):**
```json
{
    "openai_base_url": "https://api.example.com/v1",
    "openai_api_key": "sk-...",
    "openai_model": "gpt-4o"
}
```

**DeepSeek:**
```json
{
    "deepseek_api_key": "sk-..."
}
```

**Force a specific backend:**
```json
{
    "default_backend": "claude"
}
```
Options: `"claude"`, `"kimi"`, `"gemini"`, `"openai"`, `"deepseek"`, `"codex"`, `"copilot"`

### General Settings

```json
{
    "python_path": "python3",
    "allowed_tools": ["Read", "Write", "Edit", "Bash", "Glob", "Grep", "WebFetch", "WebSearch"],
    "permission_mode": "acceptEdits",
    "effort": "high",
    "smart_context_enabled": true,
    "auto_add_current_file": true
}
```

- **python_path** — Path to Python 3.10+ interpreter. Leave as `"python3"` for auto-detection.
- **allowed_tools** — Tools the AI can use without confirmation
- **permission_mode** — `"default"`, `"acceptEdits"`, `"bypassPermissions"`
- **effort** — Reasoning effort: `"low"`, `"high"`, `"max"`
- **smart_context_enabled** — Auto-expand queries with relevant context (`true` / `false`)
- **auto_add_current_file** — Automatically add active file to context (`true` / `false`)
- **auto_compact_threshold** — Auto-send `/compact` when context exceeds this % of model limit. `0` to disable. Default: `70`
- **claude_cli_path** — Path to `claude` CLI binary. Leave as `"claude"` for PATH, or set absolute path (e.g. `"/Users/you/.local/bin/claude"`)
- **claude_extra_args** — Extra CLI arguments for `claude` (e.g. `"--max-budget-usd 5 --verbose"`)
- **claude_side_panel** — Show chat in a narrow right-side panel (`true` / `false`). Splits window into 2 columns (78% code, 22% chat) like VS Code. Default: `true`

### PHP / Laravel / Symfony / Yii Settings

| Setting | Default | What it does |
|---------|---------|--------------|
| `artisan_command` | `"php artisan"` | How `@artisan` and Laravel REPL invoke artisan (Docker: `"docker compose exec -T app php artisan"`) |
| `symfony_console_command` | `"php bin/console"` | How `@console` invokes Symfony's `bin/console` |
| `yii_command` | `"php yii"` | How `@console` invokes Yii2/Yii3 CLI |
| `php_command` | `"php"` | PHP binary/command used by Symfony/Yii/Composer Live App REPL (`Cmd+Shift+E`) |
| `php_test_command` | `""` | Optional custom/Docker test runner command for `Cmd+Shift+Y` (auto-detects Pest, PHPUnit, `./bin/phpunit`, Codeception when empty) |
| `artisan_timeout` | `20` | Seconds before an artisan/console/REPL call times out |
| `php_format_on_save` | `true` | Automatically format saved `.php` files using the project's Pint or PHP-CS-Fixer (debounced when `save_on_modified` is active) |
| `php_format_timeout` | `15` | Seconds before a format-on-save run times out |
| `php_pint` | `true` | Run Laravel Pint in `@quality` / `@branch` when `pint.json` is present |
| `php_cs_fixer` | `true` | Run PHP-CS-Fixer in `@quality` / `@branch` when `.php-cs-fixer*.php` is present |
| `php_phpstan` | `true` | Run PHPStan/Larastan in `@quality` / `@branch` when `phpstan.neon*` is present |
| `php_psalm` | `true` | Run Psalm in `@quality` / `@branch` when `psalm.xml*` is present |
| `php_pint_command` | — | Override binary/Docker command for Pint |
| `php_cs_fixer_command` | — | Override binary/Docker command for PHP-CS-Fixer |
| `php_phpstan_command` | — | Override binary/Docker command for PHPStan |
| `php_psalm_command` | — | Override binary/Docker command for Psalm |
| `php_phpstan_level` | — | Override the level in `phpstan.neon` for `@quality` only |
| `php_phpstan_memory_limit` | `"512M"` | PHP's stock 128M makes PHPStan crash and report nothing |
| `php_timeout` | `120` | Seconds before a Pint/PHP-CS-Fixer/PHPStan/Psalm run times out |
| `routes_max` | `150` | Cap on unfiltered `@routes` output |
| `inline_edit_model` | `"haiku"` | Optional model override for `Cmd+I` / `Ctrl+I` Inline Edit |
| `output_color_scheme` | `""` | Optional custom color scheme for AI tabs (empty = inherit editor color scheme) |

**A note on PATH:** an editor launched from the Dock inherits a minimal PATH, so
a Homebrew or asdf `php` is invisible to it even though the same command works
in your terminal. The plugin adds the usual locations
(`/opt/homebrew/bin`, `/usr/local/bin`, Composer's global bin) before running
anything. If your setup is unusual, point the `*_command` settings at absolute
paths.

[↑ Back to Top](#table-of-contents)

---

### Permission Modes

| Mode | Behavior | Safest for |
|------|----------|------------|
| `default` | Prompt for all tool actions | Sensitive codebases, production repos |
| `acceptEdits` | Auto-accept Read/Write/Edit; prompt for Bash/Web | Daily development, trusted projects |
| `bypassPermissions` | Skip all permission checks | Local testing, throwaway code |

**Recommendation:** Use `acceptEdits` for normal work — it removes friction for file operations while still confirming destructive commands (`Bash`, `WebSearch`). Use `default` when touching production code. Use `bypassPermissions` only for quick experiments.

### Auto-allowing read-only LSP subcommands

`lsp` is permission-gated like any MCP tool. The twelve read-only subcommands are
safe to auto-allow; `rename` and `code_action` are deliberately left out so they
always prompt:

```jsonc
// .claude/settings.json
"autoAllowedMcpTools": [
  "mcp__sublime__lsp(hover:*)",
  "mcp__sublime__lsp(definition:*)",
  "mcp__sublime__lsp(references:*)",
  "mcp__sublime__lsp(symbols:*)",
  "mcp__sublime__lsp(workspace_symbols:*)",
  "mcp__sublime__lsp(diagnostics:*)",
  "mcp__sublime__lsp(completion:*)",
  "mcp__sublime__lsp(signature_help:*)",
  "mcp__sublime__lsp(type_definition:*)",
  "mcp__sublime__lsp(implementation:*)",
  "mcp__sublime__lsp(call_hierarchy:*)",
  "mcp__sublime__lsp(inlay_hint:*)"
]
```

### Project Settings (.sublime-project)

```json
{
  "settings": {
    "claude_additional_dirs": [
      "/path/to/extra/dir",
      "~/another/dir"
    ],
    "claude_env": {
      "MY_VAR": "value"
    }
  }
}
```

- **claude_additional_dirs** — Extra `--add-dir` paths for CLI access
- **claude_env** — Environment variables passed to bridge

[↑ Back to Top](#table-of-contents)

---

## Context

Add files, selections, or folders as context before your query:

1. Use **Add Current File**, **Add Selection**, etc. to queue context
2. Context shown with 📎 indicator in output view
3. Context is attached to your next query, then cleared

Requires an active session (use **New Session** first).

### Smart Context (Auto)

The plugin automatically enriches queries with relevant context when no explicit context is provided:

- **Current scope** — function/class at cursor position (via `view.symbols()`)
- **Git-modified files** — staged files + last 3 commits
- **Relevant open files** — same directory, same extension (score-based ranking)
- **Symbol definitions** — uses Sublime's built-in symbol index (`window.symbol_locations()`)

Requires the `LSP` package plus a language server for your language
(`LSP-intelephense` for PHP, `LSP-typescript`, `LSP-pyright`, `LSP-gopls`,
`LSP-rust-analyzer`). The plugin offers to install both on first run.

| Subcommand | LSP method | Capability |
|---|---|---|
| `hover <file> <line> <col>` | `textDocument/hover` | `hoverProvider` |
| `definition <file> <line> <col>` | `textDocument/definition` | `definitionProvider` |
| `type_definition <file> <line> <col>` | `textDocument/typeDefinition` | `typeDefinitionProvider` † |
| `implementation <file> <line> <col>` | `textDocument/implementation` | `implementationProvider` † |
| `references <file> <line> <col>` | `textDocument/references` | `referencesProvider` |
| `completion <file> <line> <col>` | `textDocument/completion` | `completionProvider` |
| `signature_help <file> <line> <col>` | `textDocument/signatureHelp` | `signatureHelpProvider` |
| `call_hierarchy <file> <line> <col> [incoming\|outgoing]` | `callHierarchy/*Calls` | `callHierarchyProvider` ‡ |
| `inlay_hint <file> <start_line> <end_line>` | `textDocument/inlayHint` | `inlayHintProvider` |
| `symbols <file>` | `textDocument/documentSymbol` | `documentSymbolProvider` |
| `workspace_symbols <query>` | `workspace/symbol` | `workspaceSymbolProvider` |
| `diagnostics [file]` | reads LSP's pushed-diagnostic cache | — |
| `rename <file> <line> <col> <new_name> [--apply]` | `textDocument/rename` | `renameProvider` † |
| `code_action <file> <line> <col> [--apply <index>]` | `textDocument/codeAction` | `codeActionProvider` |

† Intelephense advertises these only with a premium licence. Without one the
subcommand returns `No LSP server with <capability> capability` rather than
failing silently.

‡ Intelephense does not implement call hierarchy at all, licence or not —
verified against 1.18.5, which returns `No LSP server with callHierarchyProvider
capability`. The subcommand is there for servers that do support it
(gopls, rust-analyzer, typescript-language-server).

`rename` and `code_action` describe the change and write nothing unless
`--apply` is passed. Line and col are 0-based.

### Cmd/Ctrl+Click to go to definition

The package ships a mousemap that turns `super+click` into go-to-definition
wherever a language server offers `definitionProvider` — the same thing PhpStorm
and VS Code do. It is gated twice: on the capability, so it never fires without a
server, and against the Claude output view, where `super+click` opens links
instead. Where neither context matches, Sublime's own `super+click` (additive
multi-cursor) is untouched.

If you already have this in `Packages/User/Default (OSX).sublime-mousemap`,
delete it — `User` outranks package mousemaps and would shadow this one.

`super+click` runs `claude_goto_definition`, which resolves **Laravel, Symfony, and Yii2/Yii3** helper strings, tags, and template references itself and hands off to the language server for everything else. `super+alt+b` (`ctrl+alt+b` on Linux/Windows) and `PHPPilot: Go to Definition (Laravel/Yii aware)` do the same across `.php`, `.blade.php`, and `.twig` files.

| Framework | You click | It opens |
|---|---|---|
| **Laravel** | `view('emails.layout')`, `@extends`, `@include` | `resources/views/emails/layout.blade.php` |
| **Laravel** | `<x-forms.input />`, `<livewire:brand.table />` | Blade component/Livewire view + backing PHP class |
| **Laravel** | `config('modules.default.namespace')` | `config/modules.php` at the nested key's line |
| **Laravel** | `__('auth.failed')`, `trans(...)` | `lang/<locale>/auth.php` at the key's line |
| **Laravel** | `route('billing.pay')` | `->name('billing.pay')` line across `routes/*.php` **and** `Modules/*/Routes/*.php` |
| **Symfony** | `$this->render('order/show.html.twig')`, Twig `{% extends %}`, `{% include %}` | `templates/order/show.html.twig` (and `@Bundle/...` paths) |
| **Symfony** | `$this->generateUrl('order_show')`, Twig `path('order_show')` / `url(...)` | Exact PHP 8 `#[Route(..., name: 'order_show')]` attribute line or `config/routes*.yaml` |
| **Symfony** | `$this->getParameter('app.support_email')` | Parameter definition line in `config/services.yaml` or `config/packages/*.yaml` |
| **Yii2 / Yii3** | `$this->render('detail')`, `renderPartial(...)`, `renderAjax(...)` | Controller-specific `views/<controller-id>/detail.php` (module-aware), else `views/**` |
| **Yii2 / Yii3** | `@app/...`, `@common/...`, `@frontend/...`, `@backend/...` | Resolved file path on disk |
| **Yii2 / Yii3** | `Yii::t('app', 'Save Order')` | `messages/<locale>/app.php` at `'Save Order' =>` |
| **Yii2 / Yii3** | `Url::to(['order-item/view'])`, `Url::toRoute(...)` | `OrderItemController.php` at `function actionView(` |
| **Any** | Real PHP symbol / class / method | Handed off to `LSP-intelephense` (`lsp_symbol_definition`) |

`$request->route('importId')` reads a route *parameter*, not a named route, so it is deliberately ignored — as is any `->` or `::` prefixed call sharing a Laravel helper's name.

The project root is found by walking up from the clicked file for `artisan`, `bin/console`, `yii`, or `composer.json`, so modular layouts (`app/Modules/<M>/...`) always resolve against the real root.

### Live Framework Autocomplete

`php_completions.py` provides zero-RAM string autocomplete (`on_query_completions`, cached for 15s per project) the moment you type `'`, `"`, `.`, `/`, or `:` inside framework helpers in `.php`, `.blade.php`, and `.twig` files:

- **Routes:** `route('|')` (Laravel), `$this->generateUrl('|')` / Twig `path('|')` (Symfony), `Url::to(['|'])` (Yii)
- **Views & Components:** `view('emails.|')`, `@include('|')`, `<x-forms.|`, `<livewire:|`, `$this->render('checkout/|')` (Symfony Twig & Yii controller views)
- **Config & Translations:** `config('modules.|')` (inserts only the remaining segment after `.` without duplicating prefixes), `$this->getParameter('|')`, `__('auth.|')`, `Yii::t('app', '|')`

### PhpStorm Shortcuts, Test Runner & Live App REPL

Designed to replace heavy PhpStorm workflows on ~250 MB RAM alongside `LSP-intelephense`:

| Shortcut (macOS / Linux & Win) | Command | What it does |
|---|---|---|
| `Alt+Enter` | `PHPPilot: Smart Actions` | Combines Intelephense LSP quick-fixes (auto-import `use`, implement methods, etc.) with AI Fix, Inline Edit, Source↔Test jump, and Test Runner in one popup |
| `Cmd+I` / `Ctrl+I` | `PHPPilot: Inline Edit...` | Rewrites selected code or current line in-place with indentation alignment and `[✓ Accept ⌘↵]` / `[✕ Reject Esc]` phantom |
| `Cmd+Shift+.` / `Ctrl+Shift+.` | `PHPPilot: Fix Error at Cursor` | Reads the LSP diagnostic at/near cursor (falling back to PHPStan on `.php`) and sends a surgical root-cause fix prompt |
| `Cmd+Alt+T` / `Ctrl+Alt+T` | `PHPPilot: Jump Between Source and Test` | Jumps both ways between a PHP class and its Pest, PHPUnit, Symfony `tests/`, or Yii Codeception `Cest`/`Unit` test (offers to generate if missing) |
| `Cmd+Shift+Y` / `Ctrl+Shift+Y` | `PHPPilot: Run PHP Test at Cursor` | Extracts the exact Pest `it()`/`test()`, PHPUnit `test*`/`#[Test]`, or Codeception method under cursor and runs it with `--filter` in the embedded PTY terminal |
| `Cmd+Shift+E` / `Ctrl+Shift+E` | `PHPPilot: Run PHP in App (Tinker / Console)` | Evaluates selected PHP (or `PHPPilot: Open PHP Scratchpad`) inside the booted Laravel (`artisan tinker`), Symfony (`App\Kernel` + `$container`), or Yii (`Application`) container and renders JSON output in an inline phantom |

### Namespace Follows the File

Drag a class into another folder and its `namespace` is wrong, every `use` of
it is wrong, and nothing tells you until something breaks. PHPPilot watches
for the move and offers to fix both.

It reads the `psr-4` map out of `composer.json` (including `autoload-dev`,
longest directory first, so `src/Domain/` beats `src/`), works out the
namespace the new location implies, rewrites the file's own declaration, and
updates every fully qualified mention of the old name across the project:

```php
// app/Http/OrderController.php, before and after moving app/User.php → app/Models/
use App\User;              →  use App\Models\User;
use App\UserProfile;       →  use App\UserProfile;        // left alone
public function show(User $user)  // the short name is untouched
```

A leading `\` is kept, so `new \App\User()` becomes `new \App\Models\User()`.
Renaming the file renames the class too, since PSR-4 requires them to match.
`vendor/`, `node_modules/`, `storage/`, `var/` and the rest are not searched.

Controlled by `fix_namespace_on_move`: `"ask"` (default) shows what would
change and waits, `"always"` just does it, `"never"` switches it off. There is
also **`PHPPilot: Fix Namespace for This File`** in the palette for a file
whose namespace drifted some other way.

### Step Debugging (Xdebug)

PHPPilot does not implement a debugger. It drives the
[Debugger](https://github.com/daveleroy/sublime_debugger) package, which speaks
the Debug Adapter Protocol and installs the official
[xdebug/vscode-php-debug](https://github.com/xdebug/vscode-php-debug) adapter.

Run **`PHPPilot: Set Up PHP Debugging (Xdebug)`** once. It installs Debugger
through Package Control if it is missing, then writes the `debugger_configurations`
this project needs into your `.sublime-project`. Afterwards run
**`Debugger: Install Adapters`** and pick PHP.

What gets generated depends on what the project actually has:

| Configuration | Written when |
|---|---|
| `Listen for Xdebug` | always |
| `Listen for Xdebug (Sail)` | `laravel/sail` is in `composer.json`, mapped to `/var/www/html` |
| `Listen for Xdebug (Docker)` | a Compose file exists; the container path is a guess you should check |
| `Debug current file` | always |
| `Debug artisan command` / `bin/console` / `yii` | that script exists in the project root |
| `Debug Pest (current file)` or `Debug PHPUnit (current file)` | that binary exists in `vendor/bin` |

Entries carry a `"phppilot": true` marker. Re-running the command refreshes
those and never touches a configuration you wrote or edited yourself, even if
it has the same name.

Stepping stays on the Debugger package's own key bindings. The palette entries
`PHPPilot: Debug — Toggle Breakpoint`, `Start`, `Continue`, `Step Over`,
`Step In`, `Step Out`, `Run to Cursor` and `Add Watch Expression` forward to it
and explain themselves if it is not installed.

Node.js has to be on `PATH`, because the PHP adapter is a Node program.
`PHPPilot: Check / Install PHP & LSP Setup` reports both that and a missing
Debugger package.

#### Asking the model about a live breakpoint

This is the part PhpStorm cannot do. While execution is stopped, the agent has
a `debug` MCP tool that reads the real runtime state instead of inferring it
from the source:

```
debug("status")                              → paused at /srv/app/Http/OrderController.php:42
debug("stack 10")                            → the call stack at that stop
debug("scopes")                              → which scopes exist at the frame
debug("locals")                              → $total = 0, $items = array(2), ...
debug("locals Superglobals")                 → any other scope by name
debug("evaluate $order->items->count()")     → runs it in the paused frame
```

Everything but `evaluate` is read-only, and all of it answers "the session is
running" rather than guessing when nothing is paused. So `Fix Error at Cursor`
on a breakpoint can be answered with the value that is actually `null`, not
with a theory about which value might be.

### `@model` and `@routes`

Both read the project source directly — no `artisan`, no booting the app, so
they work when the app cannot boot.

```
@model ApiKey     table, connection, fillable, hidden, casts, @property
                  docblocks and relations, read out of the model file
@routes           every route in routes/*.php with verb, prefixed URI, name,
                  controller::action and file:line
```

`@model` searches `app/`, `src/` and `models/`, preferring a path containing
`Models/`, so a modular layout (`app/Modules/<M>/Infrastructure/Models/`) is
found. `@routes` understands `Route::match(['get','post'], ...)`, where the verb
array comes before the URI — a parser keying on the first argument silently
drops those.

### Stopping intelephense complaining about Blade files

`.blade.php` ends in `.php`, so intelephense's default `*.php` association
picks Blade files up and then reports every `@extends` and `@foreach` as a
syntax error. Exclude them:

```jsonc
// Packages/User/LSP-intelephense.sublime-settings
"settings": {
  "intelephense": {
    "files": {
      "exclude": [
        // the defaults must be repeated — overriding this array replaces it
        "**/.git/**", "**/.svn/**", "**/.hg/**", "**/CVS/**",
        "**/.DS_Store/**", "**/node_modules/**", "**/bower_components/**",
        "**/vendor/**/{Tests,tests}/**", "**/.history/**",
        "**/vendor/**/vendor/**",
        "**/*.blade.php"
      ]
    }
  }
}
```

Blade files then get no PHP intelligence at all, which is the right trade —
intelephense cannot parse Blade either way. Restart the server afterwards
(`LSP: Restart Server`).

`code_action` passes the diagnostics at the requested line into the request —
intelephense's quickfixes are diagnostic-driven and it offers nothing without
them. Its actions carry a `Command` rather than an edit and it does not
implement `codeAction/resolve`, so `--apply` runs them through
`workspace/executeCommand`; the listing reports `has_edit` and `has_command` so
you can tell which path an action will take.

**Settings:**
```json
{
    "smart_context_enabled": true,
    "auto_add_current_file": true
}
```

Disable `smart_context_enabled` to skip auto-context injection. Disable `auto_add_current_file` to prevent automatically adding the active file to context.

### @-Commands

Type `@` in the inline input area to trigger the context menu, or type commands directly in your prompt:

| Command | Description |
|---------|-------------|
| `@codebase <query>` | Search entire project for relevant code (TF-IDF, no API needed) |
| `@git` | Add `git diff --staged` (or unstaged) to context |
| `@branch [base]` | Add branch diff vs base branch (or working tree) + Pint/PHPStan report on changed PHP files |
| `@file:<path>` | Inline reference to a specific file |
| `@web <query>` | Search the web via DuckDuckGo (no API key) |
| `@terminal` | Inject current terminal output into context |
| `@model <Name>` | Laravel Eloquent (migration replay), Symfony Doctrine (`#[ORM]`), or Yii ActiveRecord (`tableName()`, relations) |
| `@routes [filter]` | Project-wide routes across Laravel (`routes/*.php` + modules) and Symfony (`#[Route]` attributes + `config/routes*.yaml`) |
| `@module <Name>` | One module's whole vertical slice |
| `@artisan <sub>` / `@console <sub>` | Ask the running app: Laravel `artisan`, Symfony `bin/console` (`debug:router`, `lint:twig`), or Yii `php yii` |
| `@quality [path]` | Run configured Pint, PHP-CS-Fixer, PHPStan, and Psalm |

**`@codebase`** finds the most relevant files based on your query keywords and adds them to context automatically:

```
◎ @codebase how does authentication work? ▶
```

This will:
1. Index the project (first use only, ~1-10s depending on size)
2. Search for files matching keywords like `auth`, `login`, `authenticate`
3. Add top 5 matching code chunks to your query context

**How it works:** Uses TF-IDF over a local SQLite database — no embeddings API or Ollama required. Indexes are stored per-project in `~/.claude/codebase_index/` (never polluting your repository root) and auto-refresh every 24 hours.

**`@web`** searches DuckDuckGo and adds top results to your query context — no API key required:

```
◎ @web latest python asyncio best practices ▶
```

This will:
1. Query DuckDuckGo Lite via HTTPS
2. Parse title, URL, and snippet from results
3. Add top 5 results as context for your query

**Privacy note:** Searches go directly to DuckDuckGo (not your AI backend). No tracking, no API key needed.

**`@terminal`** injects the screen of the terminal panel — the one you are
looking at — into your query context:

```
◎ @terminal why is this test failing? ▶
```

This will:
1. Capture the last ~2000 characters of terminal output
2. Add them as a `note` context item for the AI to analyze
3. Useful for debugging build errors, test failures, or server logs

Requires an active terminal session (use **Toggle Terminal** first, or it auto-starts on first `@terminal` use).

### Laravel, Symfony & Yii Context Commands

These read the project source directly — no running app or database needed, so they still answer on a project that cannot boot.

- **`@model <Name>`:**
  - **Laravel:** Replays `database/migrations` plus per-module/tenant migration directories in order so the AI sees real columns, types, nullability, and foreign keys alongside relations.
  - **Symfony (Doctrine ORM):** Parses `#[ORM\Entity]`, `#[ORM\Table(name: '...')]`, `#[ORM\Column(...)]` (types, lengths, nullability, primary keys), and `ManyToOne` / `OneToMany` / `ManyToMany` / `OneToOne` relations.
  - **Yii2 / Yii3 (ActiveRecord):** Extracts `tableName()` (stripping `{{%...}}` prefixes) and `getX()` -> `hasOne()` / `hasMany()` relations.
- **`@routes [filter]`:**
  - **Laravel:** Parses `routes/*.php` and modular `Modules/*/Routes/*.php`, nesting group prefixes/names/middleware and expanding `Route::resource` / `apiResource`.
  - **Symfony:** Combines class-level and method-level PHP 8 `#[Route(...)]` attributes across `src/Controller/**` plus `config/routes*.yaml`.
- **`@console <sub>` / `@artisan <sub>`:**
  - Live ground truth when the app can boot: `php artisan` (`route:list`, `db:table`, `model:show`, `about`), `php bin/console` (`debug:router --format=json`, `debug:container`, `lint:twig`), or `php yii` (`route`, `migrate/history`).
- **`@quality [path]`:**
  - Runs whichever quality tools the project actually configures: **Laravel Pint** (`pint.json`), **PHP-CS-Fixer** (`.php-cs-fixer*.php`), **PHPStan / Larastan** (`phpstan.neon*`, 512M default memory limit), and **Psalm** (`psalm.xml*`).

### Cmd/Ctrl+Click: Blade components and Livewire

Alongside `view()`, `config()`, `route()` and `__()`, a Cmd/Ctrl+Click now
resolves component tags, which carry no quotes and so were invisible to the
helper-call resolver:

| Source | Resolves to |
|--------|-------------|
| `<x-forms.input />` | `resources/views/components/forms/input.blade.php`, and `app/View/Components/Forms/Input.php` when present |
| `<livewire:brand.table />` | `app/Livewire/Brand/Table.php` (or legacy `app/Http/Livewire`), plus its Blade view |
| `@livewire('brand.table')` | same as above |

A modular app that keeps Livewire classes inside the module is found by a
project-wide search when the conventional paths miss.

### Related Files (Manual)

When you explicitly add a file, related files are automatically included (up to 5):

- **Test/sibling files** — `user.py` → `user_test.py`, `test_user.py`
- **Imported modules** — parsed from `import` / `from` / `require` / `use` statements in the first 30 lines
- **Convention-based paths** — `User.php` → `controllers/UserController.php`

Supported: Python, JavaScript/TypeScript, PHP, Go.

Disable by removing the `_add_related_files` call in `session.py` if you prefer manual context only.

[↑ Back to Top](#table-of-contents)

---

## Voice Input

**`PHPPilot: Voice Input`** (`Cmd+Shift+R`) — speak instead of typing (macOS only):

1. Press `Cmd+Shift+R` to start recording
2. Speak your prompt
3. Press `Cmd+Shift+R` again to stop
4. Audio is sent to OpenAI Whisper API and transcribed
5. Text is inserted into the input area

**Requirements:**
- macOS (`afrecord` for audio capture)
- **Microphone permission** for Sublime Text in System Settings → Privacy & Security → Microphone
- OpenAI API key set in settings: `"openai_api_key": "sk-..."`

**Privacy note:** Audio is sent to OpenAI's Whisper API for transcription. For local-only transcription, use macOS built-in dictation (Fn twice) instead.

[↑ Back to Top](#table-of-contents)

---

## Terminal Integration

A full embedded PTY terminal inside Sublime Text — shared between you and the AI agent. You can type commands interactively; the agent can run commands and **block until they complete**, reading the captured output.

### Keybindings

| Keybinding | Action |
|-----------|--------|
| `Cmd+Shift+P` → "PHPPilot: Open Terminal" | Open a new terminal tab |
| ``Ctrl+` `` | Toggle the terminal panel |
| ``Ctrl+Shift+` `` | Send a command to the panel without focusing it |
| `Cmd+Shift+P` → "PHPPilot: Restart Terminal" | Kill the panel's shell and start a fresh one |

The panel and the tabs run the same emulator, so `clear`, progress bars, colour
and TUI programs behave identically in both. The panel keeps its shell and
scrollback across toggles; closing the window kills it.

### Features

- **Real PTY** — `htop`, `vim`, `less`, `npm init`, SSH, and REPLs work correctly
- **Agent blocking** — `terminal_run("npm test", wait=60)` blocks until the shell returns to prompt
- **Panel or tab** — the same `pyte` terminal either way; the panel holds one long-lived shell, tabs are per-session
- **Multiple tabs** — Each session gets its own terminal; users can open additional tabs
- **Index targeting** — Target any terminal by its `#N` index (shown in tab title)
- **Shell integration** — OSC 133 hooks for zsh/bash/fish give ~50ms prompt detection
- **SSH/REPL support** — 300ms output quiescence fallback for remote shells and interactive programs
- **Session restore** — Terminal tabs reopen after Sublime restart with cwd preserved
- **ANSI rendering** — Full color support via custom color scheme (not stripped)

### Agent MCP Tools

The agent gets four terminal tools via MCP:

- `terminal_run(command, wait=30, index=None)` — Run command and block until done
- `terminal_read(lines=100, index=None)` — Read current screen buffer
- `terminal_send(text, index=None)` — Send keystrokes to a running program
- `terminal_close(index=None)` — Close a terminal tab

See [`docs/terminal.md`](docs/terminal.md) for the full agent guide.

### How It Works

1. The `Terminal` class spawns a real PTY via `ptyprocess`
2. A `pyte` screen emulator parses ANSI sequences into a buffer
3. A render thread syncs the buffer to a Sublime view every ~30ms
4. For agent commands, `start_capture()` records raw output until prompt detection fires (OSC 133 → PGID → quiescence)

[↑ Back to Top](#table-of-contents)

---

## Sessions

Sessions are automatically saved and can be resumed later. Each session tracks:
- Session name (auto-generated from first prompt, or manually set)
- **Tags** — comma-separated labels for organization (e.g. `bugfix, refactor`)
- **Bookmarks** — star sessions to pin them to the top of resume/switch lists
- Project directory
- Cumulative cost
- Per-query token usage history (up to 100 queries)

**Multiple sessions per window** - Each "New Session" creates a separate output view. Switch between them like normal tabs.

Use **PHPPilot: Resume Session...** to pick and continue a previous conversation.

After Sublime restarts, orphaned output views are registered as sleeping sessions. Press Enter or use **Wake Session** to reconnect.

### Undo

**`Cmd+Z`** (Undo Message) shows a quick panel listing all undoable turns, newest first:
```
3 — refactor auth middleware…
2 — add user validation…
1 — initial project setup…
```
Selecting one rewinds the session to before that turn. You can undo multiple steps in one action.

### Auto-Restart on Bridge Crash

If the bridge process dies (OOM, timeout, Broken pipe), the plugin **automatically restarts and resumes** the conversation:

- **Heartbeat monitoring** — 15s interval checks bridge health via JSON-RPC ping
- **Stall detection** — warns at 60s without activity, auto-restarts at 120s
- **Pre-query health check** — auto-restarts before sending if bridge is dead
- **Post-error recovery** — auto-restarts after a crash mid-query
- **Persistent CLI** — the `claude` subprocess lives for the entire session; new prompts are sent as JSON lines on stdin instead of spawning new processes. This eliminates the session lock deadlock that occurred when the old process still held the lock.
- Resume uses the same `session_id`, so Anthropic continues the conversation if still available

You rarely need to manually restart — the agent just keeps working.

### Session Tags

Tag sessions for organization:
1. **PHPPilot: Tag Session...** — enter comma-separated tags
2. Tags appear in status bar as `[tag1,tag2]`
3. Tags are persisted in `~/.claude-sublime/sessions.json` and restored on reconnect

### Session Bookmarks

Star sessions to keep them at the top of the resume/switch panels:
1. **PHPPilot: Switch Session...**
2. Select **☆ Star Session** (or **★ Unstar Session** if already starred)
3. Starred sessions show a `★` prefix and float above unstarred ones

Bookmarks are persisted per-project in `.claude/bookmarks.json`.

### Token Usage Graph

**PHPPilot: Show Usage Graph** displays an ASCII bar chart of token usage per query:
```
Q  1: in [██████░░░░░░░░░░░░░░] 5,000
      out [▓░░░░░░░░░░░░░░░░░░░] 1,200
Q  2: in [██████████░░░░░░░░░░] 8,000
      out [▓▓▓▓░░░░░░░░░░░░░░░░] 3,000
...
**Total: 40,000 in + 13,200 out = 53,200 tokens**
**Queries: 4 | Est. cost: $0.0234**
```

Tracks up to 100 queries per session, persisted across restarts.

### Persistent Memory

**PHPPilot: Add Memory** — save facts, preferences, and decisions that AI remembers across sessions:

```bash
# Saved automatically in .claude/memory.json (project-level)
# Or ~/.claude/memory.json (global fallback)
```

**How it works:**
1. Before each query, top 5 relevant memories are injected as context:
   ```
   <memories>
     [coding_style] Use camelCase for JS variables
     [stack] Laravel 12 with PHP 8.3
     [conventions] Always validate user input before DB queries
   </memories>
   ```
2. After each response, AI extracts new memories automatically ("use X approach", "remember to Y")
3. Relevance scoring based on keyword overlap + category boosts

**Commands:**
- **Add Memory** — save a new fact/preference
- **List Memories** — browse and delete stored memories
- **Clear All Memories** — wipe everything

Max 50 memories per project, auto-pruned by relevance score.

[↑ Back to Top](#table-of-contents)

---

## Output View

The output view shows:

- `◎ prompt ▶` - Your query (multiline supported)
- `⋯` - Working indicator (disappears when done)
- `○ Tool` - Tool pending
- `● Tool` - Tool completed (with diff preview for Write/Edit)
- Response text with syntax highlighting
- `── time · ctx ──` - Completion footer

### Diff Preview & Undo

When the AI uses **Write** or **Edit** tools:

1. **Before execution** — the permission block shows a diff preview of the proposed changes
2. **After execution** — the completed tool line shows the actual unified diff with an `[Undo]` button
3. **Hover over `[Undo]`** — shows a popup with a link to revert the file to its original state
4. **Command Palette** — `PHPPilot: Undo Last Edit` to undo the most recent file change

Diffs are computed from the actual file snapshot taken before execution, so undo is accurate even for multiple consecutive edits.

View title shows session status:
- `◉` Active + working
- `◇` Active + idle
- `•` Inactive + working
- `⏸` Sleeping (bridge stopped)
- `❓` Waiting for permission/question response

Non-Claude sessions show the backend name in the tab title (e.g. `[kimi]`, `[gemini]`, `[openai]`). By default, all AI output tabs and the embedded terminal inherit your active Sublime `color_scheme` so switching focus between panes never shifts Adaptive window colors (set `"output_color_scheme"` in `ClaudeCode.sublime-settings` or `"color_scheme"` in `ClaudeOutput.sublime-settings` only if you want a custom chat theme).

Supports markdown formatting and fenced code blocks with language-specific syntax highlighting.

### Context Window Gauge

Status bar shows a visual gauge of context window utilization:
```
Claude: ready, effort:high, sonnet.4.5, ctx:45k, 🟡 ████████░░ 75%
```

- **10-segment bar** (`█` = filled, `░` = empty)
- **Color coding:** 🟢 <70%, 🟡 70-90%, 🔴 >90%
- **Model-aware limits:** 200K Claude, 128K GPT-4o, 64K DeepSeek, 32K Mistral

### Agent Swarm Monitor

**`PHPPilot: Swarm Monitor`** — dashboard showing all active sessions in the current window:

| Status | Name | Backend | Queries | Cost | Parent | Tags |
|--------|------|---------|---------|------|--------|------|
| 🟢 Working | Main | claude | 5 | $0.1234 | — | bugfix |
| 💤 Sleeping | Worker | openai | 2 | $0.0567 | Main | — |
| ⏸ Idle | Cache | deepseek | 10 | $0.8901 | — | refactor |

- **Status icons:** 🟢 Working / 💤 Sleeping / 🟡 Connecting / ⏸ Idle
- **Subsession tracking** — shows parent session name
- **Window-scoped** — only shows sessions in the current Sublime window

### Skills Marketplace

**`PHPPilot: Skills Marketplace`** — browse and install 27 curated skills with one click:

- **TDD Workflow** — RED-GREEN-REFACTOR with 80%+ coverage and git checkpoints
- **Security Review** — OWASP-aligned checklist (secrets, XSS, SQL injection, auth, rate limiting)
- **API Design** — REST patterns: resource naming, status codes, pagination, versioning
- **Search First** — research-before-coding workflow (adopt/extend/build decision matrix)
- **Frontend Patterns** — React, Next.js, state management, performance, forms, accessibility
- **Backend Patterns** — repository/service layers, database optimization, caching, auth
- **Deployment Patterns** — CI/CD, Docker, health checks, rollback strategies
- **Verification Loop** — build, type check, lint, tests, security scan, diff review
- **Laravel Boost** — comprehensive Laravel: architecture, Eloquent, security, TDD with Pest
- **PHP Strict**, **Python Clean**, **TypeScript Strict**, **Rust**, **Go**
- **Domain-Driven Design**, **Microservices**, **Functional Programming**

**How it works:**
1. Select a skill from the quick panel
2. Choose scope: 🌍 **Global** (all projects → `~/.claude/CLAUDE.md`) or 📁 **Project** (current project → `./CLAUDE.md`)
3. Skills are injected between `<!-- [Claude Sublime Skills] START/END -->` markers
4. User content is preserved — only the managed section is updated
5. Additional commands: `PHPPilot: List Active Skills`, `PHPPilot: Disable All Skills`

### MCP Marketplace

**`PHPPilot: MCP Marketplace`** — browse and install MCP servers with one click:

Available servers (21 curated):
- **Web Fetch** — fetch any web page for context
- **File System** — read/write files in allowed directories
- **GitHub** — search repos, read issues/PRs
- **Git** — `git log`, `diff`, `blame`
- **PostgreSQL / SQLite** — query databases
- **Brave Search** — web search via API
- **Puppeteer** — browser automation
- **Sequential Thinking** — structured problem-solving
- **Memory** — persistent knowledge graph across sessions
- **Slack** — read channels, send messages
- **Sentry** — read and analyze issues
- **Firecrawl** — scrape any web page to structured markdown
- **Figma** — read designs, extract tokens and component specs
- **Linear** — create issues, search tickets, update status
- **Perplexity** — AI-powered web search with citations
- **Tavily** — AI search engine optimized for LLMs
- **Chrome DevTools** — debug browser from Claude (DOM, console, network)
- **Kubeshark** — Kubernetes network observability
- **Exa** — AI-powered web search and content crawling
- **Spec Workflow** — spec-driven development with dashboard

**How it works:**
1. Select a server from the quick panel
2. Confirm installation (shows required env vars like `GITHUB_PAT`)
3. Automatically updates `.mcp.json` in your project (or `~/.claude.json` globally)
4. Uses `npx -y` — no manual `npm install` needed
5. Template variables auto-resolved: `${project_root}`, `${database_path}`

[↑ Back to Top](#table-of-contents)

---

## MCP Tools (Sublime Integration)

Allow Claude to query Sublime Text's editor state via MCP (Model Context Protocol).

### Setup

1. MCP config is loaded from `~/.claude.json` (global), then project `.claude/settings.json`, then `.mcp.json`
2. Start a new session - status bar shows `ready (MCP: sublime)`

### Available Tools

Claude gets two MCP tools:

**`sublime_eval`** - Execute Python code in Sublime's context:
```python
# Available helpers:
get_open_files()                    # List open file paths
get_symbols(query, file_path=None)  # Search project symbol index
goto_symbol(query)                  # Navigate to symbol definition
list_tools()                        # List saved tools

# Available modules: sublime, sublime_plugin
# Use 'return' to return values
```

**`sublime_tool`** - Run saved tools from `.claude/sublime_tools/<name>.py`

### Creating Saved Tools

Save reusable tools to `.claude/sublime_tools/`:

```python
# .claude/sublime_tools/find_references.py
"""Find all references to a symbol in the project"""
query = "MyClass"  # or get from context
symbols = get_symbols(query)
return [{"file": s["file"], "line": s["row"]} for s in symbols]
```

Add a docstring at the top - it's shown when calling `list_tools()`.

### Session Spawning

- `spawn_session(prompt, name?, profile?, persona_id?, backend?, fork_current?)` - Spawn a subsession
- `list_sessions()` - List active sessions in current window
- `list_personas()` - List available personas from persona server
- `list_profiles()` - List profiles and checkpoints

### Alarm System (Event-Driven Waiting)

Instead of polling for subsession completion, sessions can set alarms to "sleep" and wake when events occur. This enables efficient async coordination.

**Usage Pattern:**
```python
# Spawn a subsession
result = spawn_session("Run all tests", name="test-runner")
subsession_id = str(result["view_id"])

# Set alarm to wake when subsession completes (via MCP tool)
set_alarm(
    event_type="subsession_complete",
    event_params={"subsession_id": subsession_id},
    wake_prompt="Tests completed. Summarize results from test-runner."
)
# Main session ends query (goes idle), alarm monitors in background
# When subsession completes, alarm fires and injects wake_prompt
```

**Event Types:**
- `subsession_complete` - Wake when subsession finishes: `{subsession_id: str}`
- `time_elapsed` - Wake after N seconds: `{seconds: int}`
- `agent_complete` - Same as subsession_complete: `{agent_id: str}`

**MCP Tools:**
- `set_alarm(event_type, event_params, wake_prompt, alarm_id=None)`
- `cancel_alarm(alarm_id)`

Subsessions automatically notify the bridge when they complete. The alarm fires by injecting the wake_prompt into the main session as a new query.

[↑ Back to Top](#table-of-contents)

---

## Subagents

### Custom Agents

Define additional agents in `.claude/settings.json`:

```json
{
  "agents": {
    "nim-expert": {
      "description": "Use for Nim language questions and idioms",
      "prompt": "You are a Nim expert. Help with Nim-specific patterns and macros.",
      "tools": ["Read", "Grep", "Glob"],
      "model": "haiku"
    },
    "test-runner": {
      "description": "Use to run tests and analyze failures",
      "prompt": "Run tests and analyze results. Focus on failures.",
      "tools": ["Bash", "Read"]
    }
  }
}
```

- **description** - When Claude should use this agent (use "PROACTIVELY" for auto-invocation)
- **prompt** - System prompt for the agent
- **tools** - Restrict available tools (read-only, execute-only, etc.)
- **model** - Use `haiku` for simple tasks, `sonnet`/`opus` for complex

Agents run with separate context, preventing conversation bloat. Custom agents override built-ins with the same name.

[↑ Back to Top](#table-of-contents)

---

## Tests

Run the test suite from the project root:

```bash
cd ~/PhpstormProjects/sublime-claude
python3 -m unittest discover tests/          # add -v for per-test output
```

**1074 tests** covering all core utilities:
- Context window gauge, session tags, drag-drop, usage graph
- Attach commands (image/file auto-detect, MIME mapping)
- Swarm monitor (status icons, session tracking)
- MCP marketplace (config loading, install logic, template variables)
- Smart context (scope, git, open files, symbol definitions)
- Diff preview and undo logic
- Persistent memory (relevance scoring, auto-extraction)
- Scroll behavior, incremental rendering
- Constants, error handling, logging, prompt building
- Command parsing, context parsing, session state machine
- JSON-RPC client, tool routing, settings merging
- BackendSpec registry, TOOL_FORMATTERS registry
- Terminal integration (panel reuse, terminal key-binding settings, send-when-ready)
- Model resolution precedence, including the legacy `anthropic_model` alias and
  that it stays out of the non-claude backends, and telling a chosen model from
  a fallen-back one
- Resume recap: stripping the smart-context preamble off a stored prompt,
  pairing replies to prompts, and skipping sidechain, meta and synthetic turns
- Undo quick panel, session bookmarks, live output settings
- Sleep protection (background tool abort, orphan cleanup)
- Auto-sleep thresholds and the wake/auto-restart idle-clock reset
- Event listener teardown, settings reload, close-window scoping
- `Session._on_init` on both the ready and error paths
- LSP result formatters, the client's async-thread guard, and all 14 subcommands
  against a fake client — including that `rename` and `code_action` write nothing
  without `--apply`
- Permission patterns: that a Bash chain is only allowed when every command in
  it is covered, that `$(...)` and backticks are looked inside, and that a
  directory grant cannot be escaped with `..`
- The shared bridge loop: concurrent dispatch, parse errors, handler
  exceptions, and that no bridge reimplements it
- Persona picker, the close-session dialog, and the git helpers
- That every plugin-host module still parses as Python 3.8
- That every command named in the palette, the menus and the keymaps is a
  class Sublime will actually register, and that none is registered twice
- That the node check is answered by injected lookups, so a CI runner with its
  own node cannot pass a test that asked for a machine without one
- Namespace on move: the psr-4 lookup, that a longer class name with the same
  prefix is not rewritten, that a root `\\` survives, and that the file's own
  composer.json wins over another open project's
- Xdebug: which configurations each project shape generates, that a hand-edited
  one is never overwritten, that no unexpandable `${...}` reaches the Debugger
  package, and the read-only debug tools against a fake session
- LSP install detection by marker file, and permission patterns for the `lsp`
  subcommand
- Migration replay: column types, modifiers, `morphs`/`timestamps`/`softDeletes`
  expansion, drops and renames, and discovery across modular and tenant
  migration directories
- Route parsing: nested group prefixes/names/middleware, `Route::resource` and
  `apiResource` expansion, array-syntax groups, and module route discovery
- Module summaries, form-request rule extraction, and the decoy-directory guard
  that keeps `tests/Feature/Modules` from shadowing the real module
- The artisan and Pint/PHPStan bridges against a fake runner — JSON buried in
  banner output, PHPStan's exit code 1 meaning "found errors" rather than
  "failed", and the PATH a Dock-launched editor does not inherit

All tests run in ~1s without requiring Sublime Text to be open (uses mock API).
`tests/plugin_pkg.py` aliases the repo root as a package so tests exercise the
real modules through their relative imports rather than a copy of the logic.

[↑ Back to Top](#table-of-contents)

---

## Architecture

```
┌─────────────────┐     JSON-RPC/stdio     ┌─────────────────┐
│  Sublime Text   │ ◄────────────────────► │  bridge/main.py │ (Kimi/Claude)
│ (Python 3.14)   │                        │  (CLI wrapper)  │
│                 │                        └────────┬────────┘
│                 │                                 │
│                 │        JSON-RPC/stdio           │  Persistent CLI
│                 │ ◄────────────────────► ┌────────┴────────┐
│                 │                        │  claude_agent_  │
│                 │                        │  sdk/__init__.py│
│                 │                        │  (persistent    │
│                 │                        │   subprocess)   │
│                 │                        └────────┬────────┘
│                 │                                 │ stdin/stdout
│                 │                        ┌────────┴────────┐
│                 │                        │   claude CLI    │
│                 │                        │  (one per       │
│                 │                        │   session)      │
│                 │                        └─────────────────┘
│                 │
│                 │     JSON-RPC/stdio     ┌─────────────────┐
│                 │ ◄────────────────────► │  bridge/openai_ │ (Ollama/OpenAI)
│                 │                        │  main.py        │
│                 │                        └────────┬────────┘
│                 │     JSON-RPC/stdio     ┌────────┴────────┐
│                 │ ◄────────────────────► │  bridge/codex_  │ (Codex)
│                 │                        │  main.py        │
│                 │                        └────────┬────────┘
│                 │     JSON-RPC/stdio     ┌────────┴────────┐
│                 │ ◄────────────────────► │  bridge/copilot_│ (Copilot)
│                 │                        │  main.py        │
└─────────────────┘                        └─────────────────┘
        │
        │ Unix socket
        ▼
┌─────────────────┐     stdio     ┌─────────────────┐
│  mcp_server.py  │ ◄──────────► │  mcp/server.py  │
│  (socket server)│              │  (MCP server)   │
└─────────────────┘              └─────────────────┘
        │
        │ PTY (embedded terminal)
        ▼
┌─────────────────────────────────────────┐
│  terminal/ package                      │
│  ├─ terminal.py   — PTY lifecycle,     │
│  │                  blocking capture    │
│  ├─ ptty.py       — pyte screen emu    │
│  ├─ render.py     — ANSI → Sublime     │
│  └─ commands.py   — open/key/paste     │
└─────────────────────────────────────────┘
```

The plugin runs in Sublime's bundled plugin host (Python 3.14 as of build 4207) and spawns a separate bridge process on its own Python 3.10+ interpreter. Each bridge translates between Sublime's JSON-RPC protocol and the backend CLI:

### Persistent CLI Architecture (Claude/Kimi)

Instead of spawning a new `claude` process for every query, the bridge maintains **one persistent subprocess per session**:

1. **Launch** — `claude -p --output-format=stream-json --input-format=stream-json` starts once per session
2. **Query** — Each prompt is sent as a JSON line on stdin: `{"type":"user","message":{...}}`
3. **Read** — A background task reads JSON lines from stdout into an `asyncio.Queue`
4. **Interrupt** — `SIGKILL` terminates the process; next query starts a fresh one
5. **Stderr** — Redirected to `/tmp/sublime-claude-<uid>/claude_cli_stderr_{session_id}.log` to prevent pipe deadlock

This eliminates the session lock deadlock that occurred when a new `claude --resume` process tried to acquire the lock while the old process still held it.

### Backends
- **Claude**: `bridge/main.py` — Wraps `claude` CLI v2.1+ with persistent subprocess, `--strict-mcp-config`, and bidirectional stdio control protocol
- **Kimi / Gemini**: `bridge/kimi_main.py` — Persistent `kimi acp` JSON-RPC server (`kimi-code/*` and `google/gemini-*` models) with live token streaming, MCP injection, permissions, and instant turn cancellation
- **Ollama/OpenAI**: `bridge/openai_main.py` — Live NDJSON/SSE streaming, tool permissions & guardrails, vision images, TLS verification (`openai_verify_ssl`), and `~/.claude/openai_sessions/` resume persistence
- **Codex**: `bridge/codex_main.py` — Codex app-server protocol
- **Copilot**: `bridge/copilot_main.py` — GitHub Copilot SDK
- **DeepSeek**: `bridge/main.py` — Same Claude bridge, Anthropic-compatible endpoint

```
sublime-claude/
├── Core:
│   ├── claude_code.py          # Plugin entry point
│   ├── core.py                 # Session lifecycle coordination
│   ├── session.py              # Re-export compatibility layer
│   ├── session_core.py         # Session facade (delegates to collaborators)
│   ├── session_bridge.py       # Bridge lifecycle (start/stop/sleep/wake)
│   ├── session_query.py        # Query handling, smart context, @-commands
│   ├── session_context.py      # Pending files/selections, prompt building
│   ├── session_permissions.py  # Permission/plan/question UI
│   ├── session_state.py        # sessions.json, retain files, rewind
│   ├── session_notifications.py # Bridge notification dispatcher
│   ├── session_status.py       # Status bar, spinner, context gauge
│   ├── session_ui.py           # Phantom overlays (connecting, sleeping)
│   ├── session_services.py     # Notification subscriptions
│   ├── session_heartbeat.py    # Stall detection, auto-restart
│   └── session_env.py          # Environment & persistence helpers
│
├── Output & Rendering:
│   ├── output.py               # Output view facade (mixins + incremental render)
│   ├── output_models.py        # Data classes (ToolCall, Conversation, Todo)
│   ├── output_format.py        # TOOL_FORMATTERS registry + result formatters
│   ├── output_plan.py          # Plan UI renderer mixin
│   ├── output_permissions.py   # Permission UI renderer mixin
│   ├── output_question.py      # Question UI renderer mixin
│   └── output_input.py         # Input mode controller mixin
│
├── Commands (split by domain):
│   ├── commands.py             # Compatibility facade (__all__ = [])
│   ├── commands_core.py        # Core commands (query, interrupt, toggle)
│   ├── commands_session.py     # Session commands (new, resume, wake, fork)
│   ├── commands_context.py     # Context & git commands (add file, attach, branch review)
│   ├── commands_dev.py         # Fix Error at Cursor & Generate PHP Test
│   ├── inline_edit.py          # Cmd+I in-place editor rewrite + Accept/Reject phantom
│   ├── commands_tools.py       # Tool commands (undo edit, MCP marketplace)
│   ├── commands_ui.py          # UI commands (slash switcher, clickable paths, fold, usage)
│   ├── commands_nav.py         # Framework-aware Cmd/Ctrl+Click go-to-definition
│   ├── commands_terminal.py    # Integrated PTY terminal panel + UI palette sync
│   └── commands_voice.py       # Voice input commands (macOS only)
│
├── Context, Search & PHP/Laravel/Symfony/Yii:
│   ├── smart_context.py        # Auto context expansion (git, symbols, scope)
│   ├── codebase_search.py      # TF-IDF @codebase search (SQLite index)
│   ├── web_search.py           # DuckDuckGo @web search (no API key)
│   ├── context_parser.py       # Context menus & @ picker
│   ├── framework_nav.py        # Laravel/Symfony/Yii models, routes, modules & nav
│   ├── php_frameworks.py       # Symfony (Twig, #[Route], Doctrine) & Yii2/Yii3 resolvers
│   ├── php_completions.py      # Live string-argument autocomplete (routes, views, config, trans)
│   ├── php_formatter.py        # Project Pint / PHP-CS-Fixer auto-format on save
│   ├── php_repl.py             # Live Tinker / Symfony Kernel / Yii app evaluator & Scratchpad
│   ├── laravel_artisan.py      # Live artisan bridge (Docker-ready)
│   └── php_quality.py          # Pint, PHP-CS-Fixer, PHPStan & Psalm runner
│
├── Backends & Config:
│   ├── backends.py             # BackendSpec registry (centralized config)
│   ├── settings.py             # Settings loading & merging
│   └── constants.py            # Config & magic strings
│
├── MCP & Extensions:
│   ├── mcp_server.py           # Multi-threaded MCP socket server (Unix socket)
│   ├── mcp_handlers_editor.py  # Editor, git-cached file search, symbol & view handlers
│   ├── mcp_handlers_session.py # Session, subsession & alarm handlers
│   ├── tool_router.py          # MCP tool dispatch to Sublime
│   ├── persona_client.py       # Optional persona server client
│   └── skills_manager.py       # Skills marketplace (install/manage)
│
├── LSP integration:
│   ├── lsp_client.py           # The only importer of LSP.plugin.* — the test seam
│   ├── lsp_tools.py            # The 14 lsp subcommands
│   ├── lsp_format.py           # Pure result formatters (stdlib only)
│   └── lsp_install.py          # First-run LSP + language-server check
│
├── Terminal (embedded PTY):
│   └── terminal/
│       ├── terminal.py         # PTY lifecycle, blocking capture
│       ├── ptty.py             # pyte screen emulator
│       ├── render.py           # ANSI → Sublime view rendering
│       ├── commands.py         # Terminal commands (open/key/paste)
│       ├── event.py            # Terminal view lifecycle listener
│       └── key.py              # ANSI key-code generator
│
├── Infrastructure:
│   ├── rpc.py                  # JSON-RPC client (stdio)
│   ├── listeners.py            # Event handlers (input, clicks, drag-drop)
│   ├── permissions.py          # Shared permission & guardrail validation
│   ├── error_handler.py        # Error handling decorators
│   ├── logger.py               # File-based logging
│   ├── prompt_builder.py       # Prompt construction
│   ├── command_parser.py       # Slash command parsing
│   ├── memory.py               # Persistent memory across sessions
│   └── notalone.py             # Notalone pool & channel-mode integration
│
├── Bridge (Python 3.10+ subprocesses):
│   └── bridge/
│       ├── base.py             # Base bridge class
│       ├── main.py             # Claude/DeepSeek bridge (CLI wrapper)
│       ├── kimi_main.py        # Kimi & Gemini bridge (persistent `kimi acp` server)
│       ├── openai_main.py      # Ollama/OpenAI bridge (streaming + tools)
│       ├── codex_main.py       # Codex bridge (app-server)
│       ├── copilot_main.py     # Copilot bridge (Copilot SDK)
│       └── rpc_helpers.py      # Shared JSON-RPC helpers
│
└── MCP Protocol:
    └── mcp/
        └── server.py           # MCP protocol server implementation
```

All bridges emit identical JSON-RPC notifications to Sublime, so the output view, permissions, and MCP tools work the same regardless of backend.

[↑ Back to Top](#table-of-contents)

---

## Troubleshooting & FAQ

### "python3 not found" or bridge won't start

Sublime Text's `PATH` can differ from your terminal's. The plugin searches for Python in this order:
1. `python3.15`, `python3.14`, `python3.13`, `python3.12`, `python3.11`, `python3.10`
2. `python3`
3. `uv`
4. `pyenv`

**Fix:** Set the full path in settings:
```json
{ "python_path": "/usr/local/bin/python3.12" }
```

Find your Python path with: `which python3.12` (or `pyenv which python`)

### Session stuck / Enter doesn't work

Usually means the input mode state got corrupted. Try:
1. `Cmd+Shift+P` → "PHPPilot: Reset Input Mode"
2. If that fails, `PHPPilot: Restart Session` (keeps conversation history)
3. If Sublime froze entirely, check Console (`View > Show Console`) for `plugin_host` errors

### Enter inserts a newline instead of accepting a completion

Not a plugin problem — it is one Sublime setting. Sublime's built-in binding is

```json
{"keys": ["enter"], "command": "commit_completion",
 "context": [{"key": "auto_complete_visible"},
             {"key": "setting.auto_complete_commit_on_tab", "operand": false}]}
```

so it only fires while `auto_complete_commit_on_tab` is `false` — which is
Sublime's default. Set it to `true` and Enter falls through to inserting a
newline while Tab keeps committing, because Tab's binding carries no such
condition. Check `Packages/User/Preferences.sublime-settings`:

```jsonc
"auto_complete_commit_on_tab": false
```

With `false`, Enter and Tab both accept a completion.

Worth ruling out first: no keymap in this package binds Enter outside the Claude
output view — both of its `enter` bindings are gated on
`setting.claude_output`, so they never reach a source file.

### @codebase index is broken / outdated

Delete the index files to force a rebuild:
```bash
rm -f ~/.claude/codebase_index/*.db
```

Next `@codebase` query will re-index automatically.

### "claude" not found / `[Errno 2] No such file or directory: 'claude'`

Sublime Text on macOS (launched as a GUI app) doesn't inherit your shell's `PATH`. If `claude` is installed in `~/.local/bin` (Anthropic's default), Sublime can't find it.

**Fix 1 (recommended):** The plugin auto-detects common paths (`~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`). Just restart Sublime Text after updating the plugin.

**Fix 2:** Set the explicit path in settings:
```json
{ "claude_cli_path": "/Users/you/.local/bin/claude" }
```

**Fix 3:** Create a symlink in a standard PATH directory:
```bash
ln -s ~/.local/bin/claude /usr/local/bin/claude
```

### Empty responses / spinner stuck after reading large files

If Claude reads a large file and then the spinner stops spinning with no output, the context window is full. The plugin now auto-compacts when context exceeds 70%.

**If it still happens:**
1. Send `/compact` manually to summarize conversation history
2. Or lower the threshold: `{ "auto_compact_threshold": 50 }`
3. Start a fresh session for very large refactoring tasks

### "Broken pipe" or bridge crashes repeatedly

The plugin has auto-restart built-in. If it keeps failing:
1. Check Python version: `python3 --version` (must be 3.10+)
2. Check the claude CLI is authenticated: `claude --version`
3. Check `~/.claude/settings.json` for invalid config
4. Restart Sublime Text (some plugin state can only be cleared on restart)

### Voice Input not working (macOS)

1. Grant microphone permission to Sublime Text:
   **System Settings → Privacy & Security → Microphone → Sublime Text**
2. Ensure `afrecord` is available: `which afrecord`
3. Ensure OpenAI API key is set in plugin settings

### Diff colors not showing

Diff highlighting requires a color scheme that defines these scopes:
- `diff.inserted` (green)
- `diff.deleted` (red)
- `comment` (gray for unchanged lines)

Most popular schemes (Monokai, Mariana, One Dark) support these out of the box.

### How do I migrate from tommo/sublime-claude?

1. Backup your sessions: `cp .sessions.json ~/.claude-sublime/sessions.json` (or let the plugin auto-migrate `.sessions.json` on first start)
2. Remove the old plugin: `rm -rf "Packages/sublime-claude"`
3. Install PHPPilot: `curl -fsSL https://raw.githubusercontent.com/KalimeroMK/PHPPilot/main/install.sh | bash` (or `git clone https://github.com/KalimeroMK/PHPPilot PHPPilot`)
4. Copy your API keys from old settings to new settings file

### Can I use this without Claude API?

Yes. Set up Ollama (free, local) or DeepSeek (cheaper than Claude):
```json
// Ollama
{ "openai_base_url": "http://localhost:11434", "openai_model": "qwen2.5:7b" }

// DeepSeek
{ "deepseek_api_key": "sk-..." }
```

### Terminal panel not showing

1. Ensure your shell is executable: `echo $SHELL` (defaults to `/bin/bash` if not set)
2. Check Console (`View > Show Console`) for errors from the panel's shell
3. The terminal uses `ptyprocess` — macOS/Linux only (Windows PTY support is limited)
4. ANSI is interpreted by a `pyte` screen, not stripped, so colour and TUI apps
   render. If a program still looks wrong, `PHPPilot: Restart Terminal` gives it a
   fresh screen

### "Session lock" or queries stalling for 120s

This was fixed by the persistent CLI architecture. If you still see stalls:
1. Check stderr logs: `tail -f /tmp/sublime-claude-$(id -u)/claude_cli_stderr_*.log`
2. Check if the `claude` CLI process is alive: `ps aux | grep claude`
3. The bridge heartbeat (15s) will auto-restart after 300s of no activity
4. Manually restart: `PHPPilot: Restart Session`

### Debug logs

- **Bridge debug log**: `/tmp/sublime-claude-<uid>/claude_bridge.log` (auto-rotates at 2MB; `0700` per-user directory)
- **CLI stderr** (per-session): `/tmp/sublime-claude-<uid>/claude_cli_stderr_{session_id}.log`
- **MCP config** (per-session): `/tmp/sublime-claude-<uid>/claude_mcp_servers_{session_id}.json`
- **Saved sessions**: `~/.claude-sublime/sessions.json`
- **OpenAI/Ollama transcripts**: `~/.claude/openai_sessions/{session_id}.jsonl`

### How do I disable auto-context?

```json
{
    "smart_context_enabled": false,
    "auto_add_current_file": false
}
```

[↑ Back to Top](#table-of-contents)

---

## License

MIT License — see [LICENSE](LICENSE) for the full text.

[↑ Back to Top](#table-of-contents)
