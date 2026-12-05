# Remote Gateway & SSH Bridge

[← Back to Main README](../README.md)

**PHPPilot Remote Gateway** brings **JetBrains Gateway** and **Zed Remote Development** (`ssh://user@host/path/to/project`) workflows to Sublime Text 4. Keep Sublime's instant native UI on your laptop while your codebase, PHP runtime, Composer dependencies, tests, static analyzers, and terminal run on a remote Linux or macOS server.

---

## How It Works

<p align="center">
  <img src="assets/remote-gateway-flow.svg" alt="PHPPilot Remote Gateway & Zero-Install SSH Bridge Architecture" width="100%" />
</p>

```text
[Local Machine: Sublime Text 4]            [Remote Server: Linux / macOS]
┌────────────────────────────────────┐     ┌────────────────────────────────────┐
│ PHPPilot Remote Gateway Client     │     │ Zero-Install Remote Agent (Stdlib) │
│  ├─ Local Mirror (~/.cache/...)    │ SSH │  ├─ Streamed over SSH stdio        │
│  ├─ Instant Push-on-Save (Cmd+S)   │◄═══►│  ├─ Atomic File Read / Write / Stat│
│  ├─ Pull-on-Activate & Sync        │JSON │  ├─ Remote ripgrep Codebase Search │
│  ├─ Native Sidebar & Ctrl+P        │-RPC │  ├─ Artisan / Console / REPL / Tests│
│  ├─ SSH PTY Integrated Terminal    │     │  ├─ Pint / PHP-CS-Fixer / PHPStan  │
│  └─ Xdebug Reverse Tunnel (-R 9003)│     │  └─ Xdebug connects back to local  │
└────────────────────────────────────┘     └────────────────────────────────────┘
```

- **Zero Server Installation:** Nothing needs to be pre-installed on the remote server beyond standard `python3` and SSH access. On connect, PHPPilot compresses and streams `bridge/remote_agent.py` over the SSH stdio channel into memory.
- **Native Sublime Speed:** Project source files (excluding `vendor/`, `node_modules/`, `.git/`, `storage/`, `var/`, `runtime/`, and `.DS_Store`) are mirrored into `~/.cache/phppilot-remote/<host>/<project>/` with priority given to `app/`, `Modules/`, `src/`, `routes/`, `config/`, `database/`, `resources/`, `templates/`, and `tests/`.
- **Instant Save & Live Refresh:** Pressing `Cmd+S` (`Ctrl+S`) pushes the file over the persistent JSON-RPC SSH bridge in milliseconds. Focusing a tab automatically checks the remote SHA-256 hash and pulls external changes (e.g. from `git pull` or `php artisan make:*`).

---

## Connecting to a Remote Server

1. Open Command Palette (`Cmd+Shift+P` / `Ctrl+Shift+P`) → **`PHPPilot: Remote Gateway — Connect to Server (SSH)...`** (or via `Tools > PHPPilot > Remote Gateway (SSH Bridge)`).
2. Pick a bookmarked/recent host or enter an SSH URI:
   ```text
   ssh://root@192.168.10.50/srv/code/LaravelEcomm
   ssh://deploy@prod.example.com:2222/var/www/app
   user@host:/srv/code/my-project
   ```
3. PHPPilot connects, detects the remote PHP version, framework (`Laravel`, `Symfony`, `Yii2`, `Yii3`), and installed tools, syncs the workspace mirror, attaches the folder to your Sublime sidebar, and displays the connection badge in the status bar:
   ```text
   🌐 Remote: root@192.168.10.50 (/srv/code/LaravelEcomm) [Laravel PHP 8.4]
   ```

---

## Command Palette Commands

| Command | ID | Description |
|---|---|---|
| **PHPPilot: Remote Gateway — Connect to Server (SSH)...** | `claude_remote_connect` | Connect to a saved or new SSH URI and attach the mirrored project to Sublime |
| **PHPPilot: Remote Gateway — Disconnect** | `claude_remote_disconnect` | Close the active SSH bridge for the current window |
| **PHPPilot: Remote Gateway — Sync Workspace Now** | `claude_remote_sync` | Perform an incremental batch sync of remote project files |
| **PHPPilot: Remote Gateway — Open Remote File...** | `claude_remote_open_file` | Fuzzy-search the live remote file tree and pull + open the chosen file |
| **PHPPilot: Remote Gateway — Search Remote Codebase (ripgrep)...** | `claude_remote_search` | Run `ripgrep` directly on the remote server and jump to `file:line:col` |
| **PHPPilot: Remote Gateway — Forward Port / Xdebug Tunnel...** | `claude_remote_forward_port` | Add local (`8000:127.0.0.1:8000`) or reverse (`-R 9003:127.0.0.1:9003`) SSH port forwards |
| **PHPPilot: Remote Gateway — Status & Connection Info** | `claude_remote_status` | Inspect remote OS, PHP version, detected framework, available tools, and active SSH tunnels |

---

## Transparent Remote PHP Workflows

When a window or folder is connected through the Remote Gateway, all PHPPilot PHP features automatically execute on the remote server:

- **Integrated Terminal (`Ctrl+\``):** Automatically spawns an interactive `ssh -t` PTY session directly inside the remote project directory.
- **Run PHP Test at Cursor (`Cmd+Shift+Y` / `Ctrl+Shift+Y`):** Runs Pest, PHPUnit, or Codeception inside the remote SSH terminal.
- **Live App REPL (`Cmd+Shift+E` / `Ctrl+Shift+E`):** Evaluates selected PHP or the PHP Scratchpad inside the remote server's booted Laravel (`artisan tinker`), Symfony (`App\Kernel`), or Yii container.
- **Format on Save (Pint / PHP-CS-Fixer):** Uses the remote project's `./vendor/bin/pint` or `./vendor/bin/php-cs-fixer` even when `vendor/` is not downloaded locally.
- **Static Analysis (`@quality`, `Fix Error at Cursor`):** Runs `phpstan`, `psalm`, `pint`, and `php-cs-fixer` on the remote server and maps remote absolute paths (`/srv/code/app/...`) back to your local mirror paths.
- **Remote Xdebug Step Debugging:** Automatically opens an SSH reverse tunnel (`-R 9003:127.0.0.1:9003`) and generates the `"Listen for Xdebug (Remote SSH Bridge)"` configuration with exact `pathMappings` between the remote server path and `${workspaceFolder}`.

---

## Configuration

In `Preferences > Package Settings > PHPPilot > Settings`:

```json
{
    "remote_forward_xdebug": true,
    "remote_xdebug_port": 9003,
    "remote_sync_max_files": 10000,
    "remote_ssh_key": "~/.ssh/id_ed25519",
    "remote_hosts": [
        "ssh://root@192.168.10.50/srv/code/LaravelEcomm",
        "ssh://deploy@staging.example.com:2222/var/www/app"
    ]
}
```

Or per-project in your `.sublime-project`:

```json
{
    "settings": {
        "phppilot_remote": {
            "host": "192.168.10.50",
            "user": "root",
            "port": 22,
            "remote_path": "/srv/code/LaravelEcomm",
            "forward_xdebug": true,
            "xdebug_port": 9003,
            "port_forwards": ["8000:127.0.0.1:8000"]
        }
    }
}
```
