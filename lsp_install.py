"""First-run and on-open check for LSP, language servers, and Blade/Twig syntax packages."""
import os
import shutil

import sublime
import sublime_plugin

from .constants import OUTPUT_VIEW_SETTING

SETTINGS_FILE = "ClaudeCode.sublime-settings"
SETTING_KEY = "lsp_install_prompt"

_CHECKED_ROOTS = set()

# marker file -> the LSP-* package that serves that language
_MARKERS = (
    ("composer.json", "LSP-intelephense"),
    ("tsconfig.json", "LSP-typescript"),
    ("package.json", "LSP-typescript"),
    ("pyproject.toml", "LSP-pyright"),
    ("requirements.txt", "LSP-pyright"),
    ("go.mod", "LSP-gopls"),
    ("Cargo.toml", "LSP-rust-analyzer"),
)

# framework marker -> (recommended syntax package, alternative package names)
_SYNTAX_PACKAGES = (
    ("artisan", "Laravel Blade", ("Laravel Blade", "Laravel Blade Highlighter")),
    ("bin/console", "PHP-Twig", ("PHP-Twig", "Twig")),
)


def server_for_markers(names):
    """First matching server for the marker files present, in _MARKERS order."""
    present = set(names)
    for marker, package in _MARKERS:
        if marker in present:
            return package
    return None


def _detect_server(folders, marker_exists):
    for marker, package in _MARKERS:
        for folder in folders:
            if marker_exists(os.path.join(folder, marker)):
                return package
    return None


def _detect_syntax_extras(folders, marker_exists, installed):
    extras = []
    for rel_marker, primary_pkg, accepted_pkgs in _SYNTAX_PACKAGES:
        norm_marker = rel_marker.replace("/", os.sep)
        has_marker = any(
            marker_exists(os.path.join(folder, norm_marker))
            or marker_exists(os.path.join(folder, rel_marker))
            for folder in folders
        )
        if has_marker and not any(installed(p) for p in accepted_pkgs):
            extras.append(primary_pkg)
    return extras


def _default_prompt(packages, reason):
    message = (
        "Claude Code: {}\n\n"
        "Install {} with Package Control?".format(reason, ", ".join(packages))
    )
    answer = sublime.yes_no_cancel_dialog(message, "Install", "Not now")
    if answer == sublime.DIALOG_YES:
        return "install"
    if answer == sublime.DIALOG_NO:
        return "later"
    return "never"


def install_with_package_control(packages, installed=None, run_cmd=None, schedule=None, attempts=20):
    """Install `packages` via Package Control, bootstrapping Package Control first if missing."""
    if installed is None:
        from . import lsp_client
        installed = lsp_client.is_package_installed
    if run_cmd is None:
        run_cmd = sublime.run_command
    if schedule is None:
        schedule = sublime.set_timeout

    pkg_list = list(packages)
    if installed("Package Control"):
        run_cmd("install_packages", {"packages": pkg_list, "unattended": False})
        return

    run_cmd("install_package_control")
    sublime.status_message(
        "Claude: Installing Package Control first, then {}...".format(", ".join(pkg_list))
    )

    def poll_pc(remaining):
        if installed("Package Control"):
            run_cmd("install_packages", {"packages": pkg_list, "unattended": False})
        elif remaining > 0:
            schedule(lambda: poll_pc(remaining - 1), 1500)

    schedule(lambda: poll_pc(attempts), 1500)


def _default_install(packages):
    install_with_package_control(packages)


def _default_save(value):
    settings = sublime.load_settings(SETTINGS_FILE)
    settings.set(SETTING_KEY, value)
    sublime.save_settings(SETTINGS_FILE)


def check(installed=None, marker_exists=os.path.exists, folders=None, setting=None,
          prompt=None, install=None, save_setting=None, force=False):
    """Prompt once for whatever LSP, language server, or Blade/Twig syntax packages are missing."""
    if installed is None:
        from . import lsp_client
        installed = lsp_client.is_package_installed
    if prompt is None:
        prompt = _default_prompt
    if install is None:
        install = _default_install
    if save_setting is None:
        save_setting = _default_save
    if setting is None:
        setting = sublime.load_settings(SETTINGS_FILE).get(SETTING_KEY, "ask")
    if folders is None:
        window = sublime.active_window()
        folders = window.folders() if window else []

    if (setting == "never" and not force) or not folders:
        return []

    missing = []
    if not installed("LSP"):
        missing.append("LSP")

    server = _detect_server(folders, marker_exists)
    if server and not installed(server):
        missing.append(server)

    for extra_pkg in _detect_syntax_extras(folders, marker_exists, installed):
        if extra_pkg not in missing:
            missing.append(extra_pkg)

    if not missing:
        return []

    if "LSP" in missing:
        reason = "the lsp tools need the LSP package to talk to a language server."
    elif server and server in missing:
        reason = "LSP is installed but has no server for this project."
    else:
        reason = "recommended template syntax highlighting is missing for this project."

    answer = prompt(missing, reason)
    if answer == "install":
        install(missing)
    elif answer == "never":
        save_setting("never")
    return missing


def check_once_for_folders(folders, runner=None):
    """Run `check` at most once per unique folder set during the current Sublime session."""
    clean = tuple(sorted(f for f in (folders or []) if f))
    if not clean or clean in _CHECKED_ROOTS:
        return False
    _CHECKED_ROOTS.add(clean)
    if runner is not None:
        runner(list(clean))
    else:
        sublime.set_timeout(lambda: check(folders=list(clean)), 300)
    return True


def _has_binary_on_mac_or_path(name):
    if shutil.which(name):
        return True
    for d in ("/opt/homebrew/bin", "/usr/local/bin", os.path.expanduser("~/.nvm/current/bin")):
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return True
    return False


class LspSetupEventListener(sublime_plugin.EventListener):
    """Trigger one-click LSP / PHP package check as soon as a project folder or file is opened."""

    def _maybe_check(self, view):
        s = view.settings()
        if s.get(OUTPUT_VIEW_SETTING) or s.get("claude_terminal"):
            return
        window = view.window()
        folders = list(window.folders()) if window else []
        if not folders and view.file_name():
            from . import framework_nav
            root = framework_nav.find_root(view.file_name(), [])
            if root:
                folders = [root]
        if folders:
            check_once_for_folders(folders)

    def on_load_async(self, view):
        self._maybe_check(view)

    def on_activated_async(self, view):
        self._maybe_check(view)


class ClaudeCheckLspSetupCommand(sublime_plugin.WindowCommand):
    """Manually verify and one-click install LSP, language server, and template syntax packages."""

    def run(self):
        folders = list(self.window.folders())
        if not folders:
            view = self.window.active_view()
            if view and view.file_name():
                from . import framework_nav
                root = framework_nav.find_root(view.file_name(), [])
                if root:
                    folders = [root]
                else:
                    folders = [os.path.dirname(view.file_name())]

        if not folders:
            sublime.message_dialog("Open a project folder or file first to check its LSP setup.")
            return

        missing = check(folders=folders, force=True)
        if missing:
            return

        warnings = []
        has_composer = any(os.path.exists(os.path.join(f, "composer.json")) for f in folders)
        if has_composer:
            if not _has_binary_on_mac_or_path("php"):
                warnings.append("`php` binary not found in PATH")
            if not _has_binary_on_mac_or_path("node"):
                warnings.append("`node` binary not found (required by LSP-intelephense)")

            from . import php_debug
            if not php_debug.is_debugger_installed():
                warnings.append(
                    "step debugging is not set up. Run "
                    "'PHPPilot: Set Up PHP Debugging (Xdebug)' to install it.")

        if warnings:
            sublime.message_dialog("Sublime packages are installed, but:\n- " + "\n- ".join(warnings))
        else:
            sublime.status_message("Claude: Environment ready — LSP, language server, PHP, Node.js and the debugger are all installed")
