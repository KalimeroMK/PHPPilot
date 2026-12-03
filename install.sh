#!/usr/bin/env bash
# PHPPilot — One-command installer for Sublime Text 4 (macOS & Linux)
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/KalimeroMK/sublime-claude/main/install.sh | bash
set -euo pipefail

REPO_URL="${PHPPILOT_REPO_URL:-https://github.com/KalimeroMK/sublime-claude.git}"
PKG_NAME="PHPPilot"
LOCAL_SRC=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --local)
            LOCAL_SRC="${2:-}"
            shift 2
            ;;
        *)
            shift
            ;;
    esac
done

detect_packages_dir() {
    if [[ -n "${SUBLIME_PACKAGES_DIR:-}" ]]; then
        printf '%s\n' "$SUBLIME_PACKAGES_DIR"
        return
    fi
    case "$(uname -s)" in
        Darwin)
            printf '%s\n' "$HOME/Library/Application Support/Sublime Text/Packages"
            ;;
        Linux)
            if [[ -d "$HOME/.var/app/com.sublimetext.three/config/sublime-text/Packages" ]] && [[ ! -d "$HOME/.config/sublime-text/Packages" ]]; then
                printf '%s\n' "$HOME/.var/app/com.sublimetext.three/config/sublime-text/Packages"
            else
                printf '%s\n' "$HOME/.config/sublime-text/Packages"
            fi
            ;;
        *)
            echo "Unsupported OS for install.sh. On Windows, use install.ps1." >&2
            exit 1
            ;;
    esac
}

PACKAGES_DIR="$(detect_packages_dir)"
TARGET_DIR="$PACKAGES_DIR/$PKG_NAME"
USER_DIR="$PACKAGES_DIR/User"

mkdir -p "$PACKAGES_DIR" "$USER_DIR"

echo "==> Installing $PKG_NAME into: $TARGET_DIR"

# Prevent duplicate command registration if an old loose ClaudeCode clone exists
OLD_DIR="$PACKAGES_DIR/ClaudeCode"
if [[ -e "$OLD_DIR" && ! -L "$OLD_DIR" ]]; then
    BACKUP_ROOT="$(dirname "$PACKAGES_DIR")/Backup_Before_PHPPilot"
    mkdir -p "$BACKUP_ROOT"
    mv "$OLD_DIR" "$BACKUP_ROOT/ClaudeCode-$(date +%Y%m%d%H%M%S)"
    echo "==> Moved legacy Packages/ClaudeCode folder to $BACKUP_ROOT to prevent duplicate commands."
fi

if [[ -n "$LOCAL_SRC" ]]; then
    rm -rf "$TARGET_DIR"
    mkdir -p "$TARGET_DIR"
    python3 - "$LOCAL_SRC" "$TARGET_DIR" <<'PY'
import os, shutil, sys
src, dst = sys.argv[1], sys.argv[2]
ignore = shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".idea", "ClaudeTerminalAuto.hidden-color-scheme")
for item in os.listdir(src):
    if item in (".git", "__pycache__", ".idea", "ClaudeTerminalAuto.hidden-color-scheme"):
        continue
    s_path = os.path.join(src, item)
    d_path = os.path.join(dst, item)
    if os.path.isdir(s_path):
        shutil.copytree(s_path, d_path, ignore=ignore)
    else:
        shutil.copy2(s_path, d_path)
PY
else
    if [[ -d "$TARGET_DIR/.git" ]]; then
        echo "==> Updating existing $PKG_NAME installation..."
        git -C "$TARGET_DIR" pull --ff-only
    elif [[ -L "$TARGET_DIR" ]]; then
        echo "==> $TARGET_DIR is a development symlink — leaving symlink intact."
    else
        rm -rf "$TARGET_DIR"
        git clone --depth 1 "$REPO_URL" "$TARGET_DIR"
    fi
fi

# Register LSP & LSP-intelephense in Package Control.sublime-settings so Sublime auto-installs them + dependencies
python3 - "$USER_DIR/Package Control.sublime-settings" <<'PY'
import json, os, re, sys

pc_path = sys.argv[1]
data = {}
if os.path.isfile(pc_path):
    try:
        with open(pc_path, "r", encoding="utf-8") as f:
            raw = re.sub(r"(?m)^\s*//.*$", "", f.read())
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                data = parsed
    except Exception:
        data = None

if data is not None:
    pkgs = list(data.get("installed_packages") or [])
    for wanted in ("Package Control", "LSP", "LSP-intelephense"):
        if wanted not in pkgs:
            pkgs.append(wanted)
    data["installed_packages"] = sorted(set(pkgs))
    with open(pc_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)
        f.write("\n")
PY

echo ""
echo "==> Environment check:"
for bin_name in php node python3 claude kimi ollama; do
    if command -v "$bin_name" >/dev/null 2>&1; then
        echo "  [OK] $bin_name ($(command -v "$bin_name"))"
    elif [[ "$bin_name" == "kimi" && -x "$HOME/.kimi-code/bin/kimi" ]]; then
        echo "  [OK] kimi ($HOME/.kimi-code/bin/kimi)"
    else
        echo "  [--] $bin_name (optional / not in PATH)"
    fi
done

echo ""
echo "PHPPilot installed successfully!"
echo "Open or restart Sublime Text 4 -> press Cmd+Alt+C (or Tools > PHPPilot > New Session)."
