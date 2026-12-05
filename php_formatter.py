"""Project-aware PHP formatter on save (Laravel Pint / PHP-CS-Fixer) with typing & loop guards."""
import hashlib
import os
import shlex
import tempfile
import threading

import sublime
import sublime_plugin

from . import framework_nav, php_quality
from .constants import OUTPUT_VIEW_SETTING, RUNTIME_DIR

_LAST_DIGESTS = {}
_SAVE_SEQ = {}
_SKIP_SEGMENTS = ("/vendor/", "/storage/", "/bootstrap/cache/", "/var/cache/", "/node_modules/")


def _sha256(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def record_formatted_digest(file_path, text):
    if file_path:
        _LAST_DIGESTS[os.path.normpath(file_path)] = _sha256(text)


def is_already_formatted_digest(file_path, text):
    if not file_path:
        return False
    return _LAST_DIGESTS.get(os.path.normpath(file_path)) == _sha256(text)


def _detect_formatter_argv(root, target_arg, settings, exists=os.path.exists):
    has_pint = (
        php_quality.has_config(root, ("pint.json", "pint.json.dist"), exists)
        or exists(os.path.join(root, "vendor", "bin", "pint"))
        or php_quality.remote_has_tool(root, "pint")
    )
    if has_pint and settings.get("php_pint", True):
        raw_cmd = settings.get("php_pint_command")
        cmd_str = raw_cmd.strip() if isinstance(raw_cmd, str) else ""
        argv = shlex.split(cmd_str) if cmd_str else [php_quality.tool_path(root, "pint", exists)]
        argv += [target_arg, "--quiet"]
        return "pint", argv, bool(cmd_str and "docker" in cmd_str)

    has_fixer = (
        php_quality.has_config(root, (".php-cs-fixer.php", ".php-cs-fixer.dist.php"), exists)
        or php_quality.remote_has_tool(root, "php-cs-fixer")
    )
    if has_fixer and settings.get("php_cs_fixer", True):
        raw_cmd = settings.get("php_cs_fixer_command")
        cmd_str = raw_cmd.strip() if isinstance(raw_cmd, str) else ""
        argv = shlex.split(cmd_str) if cmd_str else [php_quality.tool_path(root, "php-cs-fixer", exists)]
        argv += ["fix", target_arg, "--quiet", "--using-cache=no"]
        return "php-cs-fixer", argv, bool(cmd_str and "docker" in cmd_str)

    return None, None, False


def format_php_source(root, src_text, file_path="", settings=None, runner=None, exists=os.path.exists):
    """Format `src_text` using the project's Pint or PHP-CS-Fixer config.

    Returns the new formatted string when changed, or None when unchanged/unconfigured.
    """
    if not root or not src_text:
        return None
    settings = settings or {}
    timeout = settings.get("php_format_timeout", 15)

    if runner is None:
        try:
            from . import remote_bridge
            gw = remote_bridge.get_gateway_for_path(file_path or root)
            if gw and gw.is_connected():
                return gw.format_php(src_text, timeout=timeout, file_path=file_path, cwd=root)
        except Exception:
            pass
        runner = php_quality._default_run

    tool_name, _probe_argv, is_docker = _detect_formatter_argv(root, "probe.php", settings, exists=exists)
    if not tool_name:
        return None

    if is_docker and file_path and os.path.isfile(file_path):
        rel_target = php_quality._rel(root, file_path)
        _, argv, _ = _detect_formatter_argv(root, rel_target, settings, exists=exists)
        code, _out, _err = runner(root, argv, timeout)
        if code != 0:
            return None
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                updated = f.read()
        except OSError:
            return None
        return updated if (updated and updated != src_text) else None

    tmp_dir = RUNTIME_DIR
    os.makedirs(tmp_dir, mode=0o700, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix="fmt_", suffix=".php", dir=tmp_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tf:
            tf.write(src_text)
        _, argv, _ = _detect_formatter_argv(root, tmp_path, settings, exists=exists)
        code, _out, _err = runner(root, argv, timeout)
        if code != 0:
            return None
        with open(tmp_path, "r", encoding="utf-8") as tf:
            formatted = tf.read()
        if not formatted or formatted == src_text:
            return None
        return formatted
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def apply_formatted_if_unmodified(view, expected_change_count, formatted_text, save_after=True):
    """Apply `formatted_text` only if the user has not typed since `expected_change_count`."""
    if not view or not view.is_valid():
        return False
    if view.change_count() != expected_change_count:
        return False
    file_path = view.file_name() or ""
    record_formatted_digest(file_path, formatted_text)
    view.run_command("claude_apply_formatted_php", {"text": formatted_text})
    if save_after and file_path:
        view.run_command("save")
    return True


def _project_root_for_view(view):
    window = view.window()
    folders = window.folders() if window else []
    root = framework_nav.find_root(view.file_name(), folders)
    if root:
        return root
    return folders[0] if folders else None


def _formatter_settings_dict():
    s = sublime.load_settings("ClaudeCode.sublime-settings")
    return {
        "php_pint": s.get("php_pint", True),
        "php_cs_fixer": s.get("php_cs_fixer", True),
        "php_pint_command": s.get("php_pint_command"),
        "php_cs_fixer_command": s.get("php_cs_fixer_command"),
        "php_format_timeout": s.get("php_format_timeout", 15),
    }


def _eligible_php_file(view):
    s = view.settings()
    if s.get(OUTPUT_VIEW_SETTING) or s.get("claude_terminal") or s.get("claude_inline_edit_pending"):
        return None
    file_path = view.file_name() or ""
    if not file_path.endswith(".php") or file_path.endswith(".blade.php"):
        return None
    norm = file_path.replace("\\", "/")
    if any(seg in norm for seg in _SKIP_SEGMENTS):
        return None
    return file_path


def sync_lsp_format_override(view, enabled=None):
    """Disable generic LSP PSR-12 format_on_save on .php views handled by project Pint / PHP-CS-Fixer."""
    if enabled is None:
        enabled = bool(sublime.load_settings("ClaudeCode.sublime-settings").get("php_format_on_save", True))
    if not enabled:
        return False
    file_path = _eligible_php_file(view)
    if not file_path:
        return False
    root = _project_root_for_view(view)
    if not root:
        return False
    tool_name, _argv, _docker = _detect_formatter_argv(root, "probe.php", _formatter_settings_dict())
    if not tool_name:
        return False
    view.settings().set("lsp_format_on_save", False)
    return True


class ClaudeApplyFormattedPhpCommand(sublime_plugin.TextCommand):
    """Replace buffer text with formatted PHP while preserving cursor row/col and scroll viewport."""

    def run(self, edit, text=""):
        vp = self.view.viewport_position()
        cursors = [self.view.rowcol(r.b) for r in self.view.sel()]

        self.view.replace(edit, sublime.Region(0, self.view.size()), text)

        total_lines = max(1, text.count("\n") + 1)
        self.view.sel().clear()
        for row, col in cursors:
            safe_row = min(row, total_lines - 1)
            line_reg = self.view.line(self.view.text_point(safe_row, 0))
            max_col = max(0, line_reg.size())
            pt = self.view.text_point(safe_row, min(col, max_col))
            self.view.sel().add(sublime.Region(pt, pt))
        self.view.set_viewport_position(vp, False)


class ClaudeFormatPhpFileCommand(sublime_plugin.TextCommand):
    """Format the active PHP file on demand using the project's Pint or PHP-CS-Fixer."""

    def is_enabled(self):
        return bool(_eligible_php_file(self.view))

    def is_visible(self):
        return self.is_enabled()

    def run(self, edit):
        file_path = _eligible_php_file(self.view)
        if not file_path:
            return
        root = _project_root_for_view(self.view)
        if not root:
            sublime.status_message("No project folder found for PHP formatter")
            return
        snap_cc = self.view.change_count()
        snap_text = self.view.substr(sublime.Region(0, self.view.size()))
        cfg = _formatter_settings_dict()

        def worker():
            formatted = format_php_source(root, snap_text, file_path=file_path, settings=cfg)
            if not formatted:
                sublime.set_timeout(lambda: sublime.status_message("PHP format: already clean"), 0)
                return
            sublime.set_timeout(
                lambda: (
                    apply_formatted_if_unmodified(self.view, snap_cc, formatted, save_after=True)
                    and sublime.status_message("Formatted with project Pint / PHP-CS-Fixer")
                ),
                0,
            )

        threading.Thread(target=worker, daemon=True).start()


class PhpFormatOnSaveListener(sublime_plugin.EventListener):
    """Run project Pint / PHP-CS-Fixer automatically on save, debouncing save_on_modified."""

    def on_load_async(self, view):
        sync_lsp_format_override(view)

    def on_activated_async(self, view):
        sync_lsp_format_override(view)

    def on_post_save_async(self, view):
        if not sublime.load_settings("ClaudeCode.sublime-settings").get("php_format_on_save", True):
            return
        file_path = _eligible_php_file(view)
        if not file_path:
            return
        current_text = view.substr(sublime.Region(0, view.size()))
        if is_already_formatted_digest(file_path, current_text):
            return
        root = _project_root_for_view(view)
        if not root:
            return

        vid = view.id()
        seq = _SAVE_SEQ.get(vid, 0) + 1
        _SAVE_SEQ[vid] = seq

        save_on_mod = bool(sublime.load_settings("Preferences.sublime-settings").get("save_on_modified", False))
        delay_ms = 650 if save_on_mod else 0

        def run_check():
            if _SAVE_SEQ.get(vid) != seq or not view.is_valid():
                return
            snap_cc = view.change_count()
            snap_text = view.substr(sublime.Region(0, view.size()))
            if is_already_formatted_digest(file_path, snap_text):
                return
            cfg = _formatter_settings_dict()

            def worker():
                formatted = format_php_source(root, snap_text, file_path=file_path, settings=cfg)
                if not formatted:
                    record_formatted_digest(file_path, snap_text)
                    return
                if _SAVE_SEQ.get(vid) != seq:
                    return
                sublime.set_timeout(
                    lambda: apply_formatted_if_unmodified(view, snap_cc, formatted, save_after=True),
                    0,
                )

            threading.Thread(target=worker, daemon=True).start()

        if delay_ms > 0:
            sublime.set_timeout_async(run_check, delay_ms)
        else:
            run_check()
