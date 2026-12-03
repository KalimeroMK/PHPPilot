# Submitting PHPPilot to Official Sublime Package Control

Everything required by Package Control is already configured in the repository root:

- **`.no-sublime-package`** — instructs Package Control to extract `PHPPilot` into `Packages/PHPPilot/` so `bridge/*.py`, `mcp/server.py`, and `helpers/clipboard_image.*` subprocesses run directly from disk.
- **`dependencies.json`** — automatically installs `ptyprocess`, `pyte`, and `wcwidth` in Sublime's plugin host.
- **`messages.json` & `messages/install.txt`** — displays the quick-start guide and MIT attribution on installation.
- **GitHub Tags (`v1.0.0`, ...)** — Package Control tracks semantic version git tags (`"tags": true`).

## Steps to Submit the Official PR

1. Fork [`wbond/package_control_channel`](https://github.com/wbond/package_control_channel).
2. Open `repository/p.json` and insert the JSON object from [`packaging/package_control_channel.json`](./package_control_channel.json) in alphabetical order under `"packages"` (around `"PHPPilot"`).
3. Open a Pull Request to `wbond/package_control_channel` titled `Add PHPPilot`.

## Instant Installation via Package Control Before PR Merge

Before the official channel PR is merged, anyone can install `PHPPilot` via Package Control in 10 seconds:

1. `Cmd+Shift+P` / `Ctrl+Shift+P` -> **`Package Control: Add Repository`**
2. Paste: `https://github.com/KalimeroMK/sublime-claude`
3. `Cmd+Shift+P` / `Ctrl+Shift+P` -> **`Package Control: Install Package`** -> **`PHPPilot`** *(note: `Add Repository` uses the GitHub repo name unless renamed to `PHPPilot`, while the official channel uses `"name": "PHPPilot"`).*
