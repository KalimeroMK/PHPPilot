# PHP, Laravel, Symfony & Yii2/Yii3 IDE Suite

[← Back to Main README](../README.md)

PHPPilot extends Sublime Text 4 into a full PHP framework IDE (~250 MB RAM) alongside `LSP-intelephense`.

---

## Cmd/Ctrl+Click Navigation

`Cmd+Click` (`Ctrl+Click` on Linux/Windows) and `Cmd+Alt+B` (`Ctrl+Alt+B`) run `claude_goto_definition`, resolving **Laravel, Symfony, and Yii2/Yii3** helper strings, tags, and template references directly and handing off standard PHP symbols to `LSP-intelephense`.

| Framework | You click | It opens |
|---|---|---|
| **Laravel** | `view('emails.layout')`, `@extends`, `@include` | `resources/views/emails/layout.blade.php` |
| **Laravel** | `<x-forms.input />`, `<livewire:brand.table />`, `@livewire('brand.table')` | Blade component / Livewire view + backing PHP class |
| **Laravel** | `config('modules.default.namespace')` | `config/modules.php` at the nested key's line |
| **Laravel** | `__('auth.failed')`, `trans(...)` | `lang/<locale>/auth.php` at the key's line |
| **Laravel** | `route('billing.pay')` | `->name('billing.pay')` line across `routes/*.php` and `Modules/*/Routes/*.php` |
| **Symfony** | `$this->render('order/show.html.twig')`, Twig `{% extends %}`, `{% include %}` | `templates/order/show.html.twig` (and `@Bundle/...` paths) |
| **Symfony** | `$this->generateUrl('order_show')`, Twig `path('order_show')` / `url(...)` | PHP 8 `#[Route(..., name: 'order_show')]` attribute line or `config/routes*.yaml` |
| **Symfony** | `$this->getParameter('app.support_email')` | Parameter definition line in `config/services.yaml` or `config/packages/*.yaml` |
| **Yii2 / Yii3** | `$this->render('detail')`, `renderPartial(...)`, `renderAjax(...)` | Controller-specific `views/<controller-id>/detail.php` (module-aware), else `views/**` |
| **Yii2 / Yii3** | `@app/...`, `@common/...`, `@frontend/...`, `@backend/...` | Resolved file path on disk |
| **Yii2 / Yii3** | `Yii::t('app', 'Save Order')` | `messages/<locale>/app.php` at `'Save Order' =>` |
| **Yii2 / Yii3** | `Url::to(['order-item/view'])`, `Url::toRoute(...)` | `OrderItemController.php` at `function actionView(` |
| **Any** | Real PHP symbol / class / method | Handed off to `LSP-intelephense` (`lsp_symbol_definition`) |

---

## Live Framework Autocomplete

`php_completions.py` provides zero-RAM string autocomplete (`on_query_completions`, cached for 15s per project) the moment you type `'`, `"`, `.`, `/`, or `:` inside framework helpers in `.php`, `.blade.php`, and `.twig` files:

- **Routes:** `route('|')` (Laravel), `$this->generateUrl('|')` / Twig `path('|')` (Symfony), `Url::to(['|'])` (Yii)
- **Views & Components:** `view('emails.|')`, `@include('|')`, `<x-forms.|`, `<livewire:|`, `$this->render('checkout/|')` (Symfony Twig & Yii controller views)
- **Config & Translations:** `config('modules.|')` (inserts only the remaining segment after `.` without duplicating prefixes), `$this->getParameter('|')`, `__('auth.|')`, `Yii::t('app', '|')`

---

## PhpStorm Shortcuts, Test Runner & Live App REPL

| Shortcut (macOS / Linux & Win) | Command | What it does |
|---|---|---|
| `Alt+Enter` | `PHPPilot: Smart Actions` | Combines Intelephense LSP quick-fixes (auto-import `use`, implement methods, etc.) with AI Fix, Inline Edit, Source↔Test jump, and Test Runner in one popup |
| `Cmd+I` / `Ctrl+I` | `PHPPilot: Inline Edit...` | Rewrites selected code or current line in-place with indentation alignment and `[✓ Accept ⌘↵]` / `[✕ Reject Esc]` phantom |
| `Cmd+Shift+.` / `Ctrl+Shift+.` | `PHPPilot: Fix Error at Cursor` | Reads the LSP diagnostic at/near cursor (falling back to PHPStan on `.php`) and sends a surgical root-cause fix prompt |
| `Cmd+Alt+T` / `Ctrl+Alt+T` | `PHPPilot: Jump Between Source and Test` | Jumps both ways between a PHP class and its Pest, PHPUnit, Symfony `tests/`, or Yii Codeception `Cest`/`Unit` test (offers to generate if missing) |
| `Cmd+Shift+Y` / `Ctrl+Shift+Y` | `PHPPilot: Run PHP Test at Cursor` | Extracts the exact Pest `it()`/`test()`, PHPUnit `test*`/`#[Test]`, or Codeception method under cursor and runs it with `--filter` in the embedded PTY terminal |
| `Cmd+Shift+E` / `Ctrl+Shift+E` | `PHPPilot: Run PHP in App (Tinker / Console)` | Evaluates selected PHP (or `PHPPilot: Open PHP Scratchpad`) inside the booted Laravel (`artisan tinker`), Symfony (`App\Kernel` + `$container`), or Yii (`Application`) container and renders JSON output in an inline phantom |

---

## Namespace Follows the File

When a `.php` file is moved or renamed, PHPPilot reads the `psr-4` map out of `composer.json` (including `autoload-dev`, longest directory first), computes the new namespace, rewrites the file's `namespace` and `class` name, and updates every `use` and fully qualified reference across the project:

```php
// Before and after moving app/User.php → app/Models/User.php
use App\User;         →  use App\Models\User;
use App\UserProfile;  →  use App\UserProfile;  // untouched
```

Controlled by `fix_namespace_on_move`: `"ask"` (default), `"always"`, or `"never"`, plus **`PHPPilot: Fix Namespace for This File`** in the Command Palette.

---

## Step Debugging (Xdebug)

Run **`PHPPilot: Set Up PHP Debugging (Xdebug)`** once. It installs the [Debugger](https://github.com/daveleroy/sublime_debugger) package if missing and writes framework-aware `debugger_configurations` into your `.sublime-project`:

| Configuration | Written when |
|---|---|
| `Listen for Xdebug` | Always |
| `Listen for Xdebug (Remote SSH Bridge)` | Connected via PHPPilot Remote Gateway (auto-maps remote path to `${workspaceFolder}`) |
| `Listen for Xdebug (Sail)` | `laravel/sail` is in `composer.json`, mapped to `/var/www/html` |
| `Listen for Xdebug (Docker)` | A Docker Compose file exists |
| `Debug current file` | Always |
| `Debug artisan command` / `bin/console` / `yii` | Framework CLI entry point exists in project root |
| `Debug Pest (current file)` / `Debug PHPUnit (current file)` | Test binary exists in `vendor/bin` |

While execution is paused at a breakpoint, the AI agent can inspect live runtime state via the `debug` MCP tool (`status`, `stack`, `scopes`, `locals`, `evaluate`).

---

## Context & `@`-Commands

Type `@` in the `◎` inline input area or include commands directly in your prompt:

| Command | Description |
|---|---|
| `@codebase <query>` | Local SQLite TF-IDF codebase search (no external API needed) |
| `@git` | Add `git diff --staged` (or unstaged) to context |
| `@branch [base]` | Add branch diff vs base branch + Pint/PHPStan report on changed PHP files |
| `@file:<path>` | Inline reference to a specific file |
| `@web <query>` | Search DuckDuckGo Lite (no API key) |
| `@terminal` | Inject active terminal panel screen output into context |
| `@model <Name>` | Laravel Eloquent (migration replay), Symfony Doctrine (`#[ORM]`), or Yii ActiveRecord (`tableName()`, relations) |
| `@routes [filter]` | Project-wide routes across Laravel (`routes/*.php` + modules) and Symfony (`#[Route]` attributes + `config/routes*.yaml`) |
| `@module <Name>` | One module's full vertical slice (models, controllers, form requests, actions, DTOs, policies, routes, migrations) |
| `@artisan <sub>` / `@console <sub>` | Query the live app: `php artisan`, Symfony `bin/console`, or Yii `php yii` |
| `@quality [path]` | Run configured Pint, PHP-CS-Fixer, PHPStan, and Psalm |

---

## Excluding Blade Files from Intelephense

To prevent Intelephense from reporting false syntax errors on `@extends` and `@foreach` in `.blade.php` files, add `**/*.blade.php` to `Packages/User/LSP-intelephense.sublime-settings`:

```jsonc
{
  "settings": {
    "intelephense": {
      "files": {
        "exclude": [
          "**/.git/**", "**/.svn/**", "**/.hg/**", "**/CVS/**",
          "**/.DS_Store/**", "**/node_modules/**", "**/bower_components/**",
          "**/vendor/**/{Tests,tests}/**", "**/.history/**",
          "**/vendor/**/vendor/**",
          "**/*.blade.php"
        ]
      }
    }
  }
}
```
