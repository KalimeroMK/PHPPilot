# PHPPilot for Sublime Text 4

[![tests](https://github.com/KalimeroMK/PHPPilot/actions/workflows/tests.yml/badge.svg)](https://github.com/KalimeroMK/PHPPilot/actions/workflows/tests.yml)

A lightweight (~250 MB RAM) **PHP, Laravel, Symfony, and Yii2/Yii3 IDE**, **SSH Remote Development Gateway** (JetBrains Gateway / Zed style), and **multi-model AI assistant** for Sublime Text 4 — powered by [Kimi](https://kimi.ai/), [Google Gemini](https://deepmind.google/technologies/gemini/), [Claude Code](https://claude.ai/claude-code), [Ollama](https://ollama.com/), [OpenAI](https://openai.com/), [Codex CLI](https://github.com/openai/codex), [GitHub Copilot CLI](https://github.com/features/copilot/cli), [DeepSeek](https://api-docs.deepseek.com/), and `LSP-intelephense`.

**Built on top of [tommo/sublime-claude](https://github.com/tommo/sublime-claude) (MIT License)** — extended with an SSH Remote Gateway, live framework autocomplete, `Cmd+Click` navigation, PhpStorm-style `Alt+Enter` smart actions, `Cmd+I` inline edits, single-method test runner, live Tinker/Kernel/Yii REPL, PSR-4 namespace auto-fix, Xdebug step debugging, and **1092 unit & integration tests**.

<p align="center">
  <img src="docs/assets/phppilot-demo.gif" alt="PHPPilot for Sublime Text 4 — Animated Demo (Remote Gateway, Live Autocomplete, Cmd+I Inline Edit, Live App REPL & Remote Test Runner)" width="100%" />
</p>

---

## Documentation Guides

| Guide | What it covers |
|---|---|
| **[🌐 Remote Gateway & SSH Bridge](docs/remote-gateway.md)** | Zero-install SSH remote development (`ssh://user@host/path`), workspace mirroring, push-on-save, remote `ripgrep`, SSH PTY terminal, and Xdebug reverse tunneling |
| **[🐘 PHP, Laravel, Symfony & Yii IDE Suite](docs/php-ide-suite.md)** | `Cmd+Click` navigation, live string autocomplete, `Alt+Enter` Smart Actions, `Cmd+I` Inline Edit, Test Runner, Live App REPL, PSR-4 namespace auto-fix, Xdebug, and `@model` / `@routes` / `@quality` |
| **[⚙️ Backends, Settings & Commands](docs/configuration.md)** | Configuring Claude, Kimi, Gemini, Ollama, OpenAI, DeepSeek, Codex & Copilot, model selection, permissions, and the full Command Palette reference |
| **[🏗️ Architecture, MCP Tools & FAQ](docs/architecture-and-mcp.md)** | Bridge architecture, 14 LSP MCP tools, live Xdebug MCP inspection, Skills & MCP Marketplaces, sessions, and troubleshooting |
| **[🖥️ Embedded PTY Terminal](docs/terminal.md)** | Interactive `pyte` terminal panel, tabs, and AI agent terminal tools |
| **[👤 Profiles & Subsessions](docs/profiles.md)** | Custom agent profiles, checkpoints, and event-driven subsession alarms |

---

## Quick Start (10-Second Install)

Auto-configures `PHPPilot`, `Package Control`, `LSP`, and `LSP-intelephense`:

```bash
# macOS & Linux:
curl -fsSL https://raw.githubusercontent.com/KalimeroMK/PHPPilot/main/install.sh | bash
```

```powershell
# Windows (PowerShell):
irm https://raw.githubusercontent.com/KalimeroMK/PHPPilot/main/install.ps1 | iex
```

Or via **Sublime Package Control**:
- `Cmd+Shift+P` → `Package Control: Install Package` → **`PHPPilot`** *(or `Package Control: Add Repository` → `https://github.com/KalimeroMK/PHPPilot` first)*.

Then open Sublime Text 4:
1. Open a local PHP project — or connect to a remote server via `Cmd+Shift+P` → **`PHPPilot: Remote Gateway — Connect to Server (SSH)...`** (`ssh://user@host/path/to/project`).
2. Press `Cmd+Alt+C` (`Ctrl+Alt+C`) or `Cmd+Shift+P` → **`PHPPilot: New Session`**.

---

## Remote Gateway & SSH Bridge (JetBrains Gateway / Zed Style)

<p align="center">
  <img src="docs/assets/remote-gateway-flow.svg" alt="PHPPilot Remote Gateway & Zero-Install SSH Bridge Architecture" width="100%" />
</p>

Work on remote Linux/macOS servers with Sublime Text's local UI speed and **zero manual installation** on the server:

1. Run `Cmd+Shift+P` → **`PHPPilot: Remote Gateway — Connect to Server (SSH)...`**
2. Enter your target URI (e.g. `ssh://root@192.168.10.50/srv/code/LaravelEcomm` or `user@host:/var/www/app`).
3. PHPPilot streams a zero-dependency Python agent over SSH stdio, mirrors project source files into `~/.cache/phppilot-remote/`, attaches the folder to your sidebar, pushes every `Cmd+S` save immediately, opens an SSH PTY in the integrated terminal (`Ctrl+\``), and forwards `-R 9003:127.0.0.1:9003` for remote Xdebug step debugging.

👉 **[Read the full Remote Gateway & SSH Bridge guide →](docs/remote-gateway.md)**

---

## Core Shortcuts & Workflows

| Shortcut (macOS / Linux & Win) | Action |
|---|---|
| `Cmd+Alt+C` / `Ctrl+Alt+C` | Toggle AI Chat Side Panel |
| `Cmd+I` / `Ctrl+I` | **Inline Edit** selection or line in-place (`[✓ Accept ⌘↵]` / `[✕ Reject Esc]`) |
| `Alt+Enter` | **Smart Actions** (Intelephense LSP quick-fixes + AI Fix + Inline Edit + PHP Tests) |
| `Cmd+Click` / `Cmd+Alt+B` | **Go to Definition** across Laravel, Blade, Livewire, Symfony, Twig, Yii2/Yii3 & LSP |
| `Cmd+Shift+.` / `Ctrl+Shift+.` | **Fix Error at Cursor** (LSP diagnostic or PHPStan error) |
| `Cmd+Alt+T` / `Ctrl+Alt+T` | **Jump Between Source and Test** (or generate missing Pest/PHPUnit test) |
| `Cmd+Shift+Y` / `Ctrl+Shift+Y` | **Run PHP Test at Cursor** (single Pest, PHPUnit, or Codeception method) |
| `Cmd+Shift+E` / `Ctrl+Shift+E` | **Run PHP in App** (live Tinker / Symfony Kernel / Yii REPL with inline phantom) |
| ``Ctrl+` `` | **Toggle Integrated PTY Terminal** (local shell or remote SSH PTY) |
| `Cmd+Shift+F` / `Ctrl+Shift+F` | **Attach File or Image** to AI session context |

---

## Feature Highlights vs. Original `tommo/sublime-claude`

| Area | Capabilities in PHPPilot |
|---|---|
| **Remote Gateway** | Zero-install SSH bridge (`ssh://user@host/path`), workspace mirror, push-on-save, remote `ripgrep`, remote Artisan/Pint/PHPStan/REPL/Tests, Xdebug reverse tunnel |
| **AI Backends** | Claude, Kimi CLI (`kimi acp`), Google Gemini, Ollama, OpenAI, DeepSeek, Codex CLI, GitHub Copilot CLI + instant `/backend` & `/model` slash switching |
| **PHP Framework Suite** | Laravel, Symfony & Yii2/Yii3 live string autocomplete, `Cmd+Click` navigation, `@model` (migration replay / Doctrine `#[ORM]` / ActiveRecord), `@routes`, `@module`, `@artisan`/`@console`, `@quality`, `@branch` |
| **PhpStorm Ergonomics** | `Alt+Enter` Smart Actions, `Cmd+I` Inline Edit, `Cmd+Shift+Y` Test Runner, `Cmd+Shift+E` Live App REPL & Scratchpad, Pint/PHP-CS-Fixer auto-format on save, PSR-4 namespace auto-fix on file move |
| **Xdebug & LSP** | One-command Xdebug setup (`Debugger` package) + `debug` MCP tool to inspect live stack/locals at breakpoints + all 14 `lsp` MCP subcommands |
| **Marketplaces & Tests** | 27 one-click Skills, 21 one-click MCP servers, Swarm Monitor, Token Usage Graph, Persistent Memory, and **1089 automated tests** |

---

## Running Tests & License

```bash
pytest
```

MIT License — see [LICENSE](LICENSE) for full details.
