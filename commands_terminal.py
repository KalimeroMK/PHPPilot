"""Terminal commands — a real PTY terminal hosted in an output panel.

The panel used to be a plain text appender that stripped CSI escapes with one
regex. That is not a terminal: `clear` was erased rather than honoured so old
output stayed on screen, `\r` never overwrote a line, and the `?2004h` /
`]0;title` sequences every shell emits around its prompt were left in the
buffer as literal junk.

The package already vendors a pyte-backed VT emulator (terminal/), which the
MCP tools use. This hosts that same Terminal in a panel, so the panel and the
agent share one implementation.
"""
import os

import sublime
import sublime_plugin

from .constants import PACKAGE_NAME

PANEL_NAME = "Claude Terminal"
PANEL_ID = "output.{}".format(PANEL_NAME)
_DEFAULT_TERMINAL_SCHEME = "Packages/{}/ClaudeCode.hidden-color-scheme".format(PACKAGE_NAME)

# Settings a terminal view needs; "claude_terminal" is also what the package's
# key bindings match on, so without it every keystroke goes to the editor.
_VIEW_SETTINGS = {
    "claude_terminal": True,
    "claude_terminal_tag": "claude-panel",
    "gutter": False,
    "line_numbers": False,
    "highlight_line": False,
    "draw_centered": False,
    "word_wrap": False,
    "auto_complete": False,
    "draw_white_space": "none",
    "draw_unicode_white_space": False,
    "draw_indent_guides": False,
    "scroll_past_end": False,
    "color_scheme": _DEFAULT_TERMINAL_SCHEME,
}


_LAST_TERMINAL_PALETTE = {}


def _is_light_hex(color):
    c = (color or "").lstrip("#")
    if len(c) < 6:
        return False
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
        return (0.299 * r + 0.587 * g + 0.114 * b) > 160
    except ValueError:
        return False


def terminal_color_scheme_for_ui(force_bg=None, force_fg=None, target_name="ClaudeTerminalAuto.hidden-color-scheme"):
    """Return a terminal color_scheme matching the user's active Sublime color_scheme background."""
    import json

    default_scheme = _DEFAULT_TERMINAL_SCHEME
    try:
        ui = sublime.ui_info() if hasattr(sublime, "ui_info") else {}
        if not isinstance(ui, dict):
            return default_scheme
        palette = ((ui.get("color_scheme") or {}).get("palette")) or {}
        bg = force_bg or palette.get("background")
        fg = force_fg or palette.get("foreground")
        if not (isinstance(bg, str) and isinstance(fg, str) and bg.startswith("#")):
            return default_scheme

        pkg_root = os.path.dirname(os.path.abspath(__file__))
        auto_file = os.path.join(pkg_root, target_name)
        res_path = "Packages/{}/{}".format(PACKAGE_NAME, target_name)
        sig = (
            bg, fg,
            palette.get("redish"), palette.get("greenish"),
            palette.get("yellowish"), palette.get("bluish"),
            palette.get("purplish"), palette.get("cyanish"),
        )
        if _LAST_TERMINAL_PALETTE.get(target_name) == sig and os.path.isfile(auto_file):
            return res_path

        base_file = os.path.join(pkg_root, "ClaudeCode.hidden-color-scheme")
        with open(base_file, "r", encoding="utf-8") as f:
            scheme = json.load(f)

        vars_map = scheme.setdefault("variables", {})
        vars_map["background"] = bg
        vars_map["foreground"] = fg
        vars_map["caret"] = fg
        vars_map["block_caret"] = fg
        for pal_key, var_keys in (
            ("redish", ("red", "light_red")),
            ("greenish", ("green", "light_green")),
            ("yellowish", ("brown", "light_brown")),
            ("bluish", ("blue", "light_blue")),
            ("purplish", ("magenta", "light_magenta")),
            ("cyanish", ("cyan", "light_cyan")),
        ):
            val = palette.get(pal_key)
            if isinstance(val, str) and val.startswith("#"):
                for vk in var_keys:
                    vars_map[vk] = val

        globals_map = scheme.setdefault("globals", {})
        globals_map["background"] = bg

        tmp_file = auto_file + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(scheme, f, indent=2)
        os.replace(tmp_file, auto_file)
        _LAST_TERMINAL_PALETTE[target_name] = sig
        return res_path
    except Exception:
        return default_scheme


def _is_resource_indexed(scheme_path):
    if not scheme_path or scheme_path == _DEFAULT_TERMINAL_SCHEME:
        return True
    if not hasattr(sublime, "find_resources"):
        return True
    target_name = os.path.basename(scheme_path)
    try:
        matches = sublime.find_resources(target_name) or []
    except Exception:
        return True
    return any(r == scheme_path or r == target_name or r.endswith("/" + target_name) for r in matches)


def _apply_color_scheme_when_indexed(view, scheme_path, retries=10):
    """Set `color_scheme` on `view` only after Sublime's resource indexer sees the file."""
    if not view or (hasattr(view, "is_valid") and not view.is_valid()):
        return False
    settings = view.settings()
    if _is_resource_indexed(scheme_path):
        settings.set("color_scheme", scheme_path)
        return True
    settings.set("color_scheme", _DEFAULT_TERMINAL_SCHEME)
    if retries > 0:
        sublime.set_timeout(
            lambda: _apply_color_scheme_when_indexed(view, scheme_path, retries - 1),
            150,
        )
    return False


def plugin_loaded():
    """Pre-seed generated terminal color scheme files on startup so FSEvents indexes them early."""
    pkg_root = os.path.dirname(os.path.abspath(__file__))
    base_file = os.path.join(pkg_root, "ClaudeCode.hidden-color-scheme")
    if os.path.isfile(base_file):
        for target_name in (
            "ClaudeTerminalAuto.hidden-color-scheme",
            "ClaudeTerminalPanel.hidden-color-scheme",
        ):
            target_path = os.path.join(pkg_root, target_name)
            if not os.path.isfile(target_path):
                try:
                    with open(base_file, "rb") as src, open(target_path, "wb") as dst:
                        dst.write(src.read())
                except OSError:
                    pass
    terminal_color_scheme_for_ui(target_name="ClaudeTerminalAuto.hidden-color-scheme")
    terminal_color_scheme_for_ui(target_name="ClaudeTerminalPanel.hidden-color-scheme")


def _get_terminal(view):
    from .terminal.terminal import Terminal
    return Terminal.from_id(view.id()) if view else None


def panel_view(window, create=False):
    """The terminal panel's view.

    create_output_panel() returns the same view but wipes its contents, so an
    existing panel is looked up instead of recreated — otherwise every toggle
    would erase the scrollback.
    """
    view = window.find_output_panel(PANEL_NAME)
    if view or not create:
        return view
    view = window.create_output_panel(PANEL_NAME)
    settings = view.settings()
    for key, value in _VIEW_SETTINGS.items():
        settings.set(key, value)
    scheme = terminal_color_scheme_for_ui()
    _apply_color_scheme_when_indexed(view, scheme)
    try:
        st = view.style() if hasattr(view, "style") else {}
        if isinstance(st, dict):
            actual_bg = st.get("background")
            actual_fg = st.get("foreground")
            if _is_light_hex(actual_bg) and _is_light_hex(actual_fg):
                dark_fg = (((sublime.ui_info() or {}).get("color_scheme") or {}).get("palette") or {}).get("background") or "#2d2a2e"
                panel_scheme = terminal_color_scheme_for_ui(
                    force_bg=actual_bg,
                    force_fg=dark_fg,
                    target_name="ClaudeTerminalPanel.hidden-color-scheme",
                )
                _apply_color_scheme_when_indexed(view, panel_scheme)
    except Exception:
        pass
    return view


def panel_is_visible(window):
    return window.active_panel() == PANEL_ID


def start_terminal(window, view, cwd=None, cmd=None):
    """Spawn a shell against the panel view."""
    from .terminal.terminal import Terminal

    old = _get_terminal(view)
    if old:
        old.kill()
    # cleanup marks a finished terminal so it is never rendered again
    view.settings().erase("claude_terminal_view.finished")

    if not cwd and window.folders():
        cwd = window.folders()[0]
    if not cmd:
        try:
            from . import remote_bridge
            gw = remote_bridge.get_gateway_for_window(window) or remote_bridge.get_gateway_for_path(cwd)
            if gw and gw.is_connected():
                cmd = remote_bridge.build_ssh_pty_command(gw.spec)
                cwd = gw.local_root
        except Exception:
            pass
    if not cmd:
        cmd = [os.environ.get("SHELL", "/bin/bash"), "-i", "-l"]

    terminal = Terminal(view)
    terminal.start(
        cmd=cmd,
        cwd=cwd,
        env={},
        title=None,
        default_title=PANEL_NAME,
        show_in_panel=True,
        panel_name=PANEL_NAME,
        tag="claude-panel",
        # closing the view would destroy the panel; leaving it lets the exit
        # message stand and the next toggle start a fresh shell
        auto_close=False,
    )
    return terminal


def show_panel(window, focus=True):
    """Show the panel, starting or restarting the shell when needed."""
    view = panel_view(window, create=True)
    terminal = _get_terminal(view)
    if not terminal or not terminal.is_alive():
        terminal = start_terminal(window, view)
    window.run_command("show_panel", {"panel": PANEL_ID})
    if focus:
        # keystrokes only reach the terminal when its view has focus
        window.focus_view(view)
    return view


def hide_panel(window):
    window.run_command("hide_panel", {"panel": PANEL_ID})


def send_when_ready(view, text, attempts=40):
    """Write to the shell once it is actually reading.

    A freshly spawned `zsh -i -l` sources its rc files before it reads stdin,
    and anything written in that window is swallowed — so a command typed into
    a terminal the same action just started would silently vanish.
    """
    terminal = _get_terminal(view)
    if not terminal or not terminal.is_alive():
        return
    ready = any(line.strip() for line in terminal.screen.display)
    if ready or attempts <= 0:
        terminal.send_string(text)
        return
    sublime.set_timeout(lambda: send_when_ready(view, text, attempts - 1), 100)


class ClaudeToggleTerminalCommand(sublime_plugin.WindowCommand):
    """Toggle the integrated terminal panel."""

    def run(self) -> None:
        if panel_is_visible(self.window):
            hide_panel(self.window)
        else:
            show_panel(self.window)


class ClaudeTerminalSendCommand(sublime_plugin.WindowCommand):
    """Type or send a command into the integrated terminal without focusing it."""

    def run(self, text: str = None) -> None:
        view = show_panel(self.window, focus=False)

        def on_done(cmd_text: str) -> None:
            cmd_text = (cmd_text or "").strip()
            if not cmd_text:
                return
            terminal = _get_terminal(view)
            if not terminal or not terminal.is_alive():
                sublime.status_message("Claude: terminal is not running")
                return
            send_when_ready(view, cmd_text + "\n")

        if text is not None:
            on_done(text)
        else:
            self.window.show_input_panel("Terminal:", "", on_done, None, None)


class ClaudeTerminalRestartCommand(sublime_plugin.WindowCommand):
    """Kill the panel's shell and start a fresh one."""

    def run(self) -> None:
        view = panel_view(self.window, create=True)
        view.run_command("claude_terminal_nuke")
        start_terminal(self.window, view)
        self.window.run_command("show_panel", {"panel": PANEL_ID})
        self.window.focus_view(view)

    def is_enabled(self) -> bool:
        return panel_view(self.window) is not None


class ClaudeTerminalPanelListener(sublime_plugin.EventListener):
    """Keep the shell from outliving the window that hosts it."""

    def on_pre_close_window(self, window):
        view = panel_view(window)
        terminal = _get_terminal(view)
        if terminal:
            terminal.kill()
