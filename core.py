"""Claude Code core - session management and plugin lifecycle."""
import time
from typing import Optional

import sublime

from .session import Session, load_saved_sessions
from .constants import (
    OUTPUT_VIEW_SETTING,
    ACTIVE_VIEW_SETTING,
    BACKEND_SETTING,
)


_auto_sleep_timer = None


def _disable_inactive_sheet_dimming_unless_user_set() -> None:
    """Prevent side-by-side editor/AI panes from washing out when switching focus.

    Themes such as Monokai Pro Light apply `background_modifier: blend(#ede7e5 0%)`
    to `!highlighted` sheets whenever Sublime's default `inactive_sheet_dimming`
    is true, turning the unfocused pane white/beige on every click. Respects any
    explicit `inactive_sheet_dimming` entry in Packages/User/Preferences.sublime-settings.
    """
    try:
        user_dict = {}
        try:
            raw = sublime.load_resource("Packages/User/Preferences.sublime-settings")
            parsed = sublime.decode_value(raw)
            if isinstance(parsed, dict):
                user_dict = parsed
        except Exception:
            pass
        if "inactive_sheet_dimming" not in user_dict:
            sublime.load_settings("Preferences.sublime-settings").set("inactive_sheet_dimming", False)
    except Exception:
        pass


def _repoint_legacy_package_paths() -> None:
    """Restored views can still reference the old Packages/ClaudeCode folder."""
    from .constants import PACKAGE_NAME
    old = "Packages/ClaudeCode/"
    new = "Packages/{}/".format(PACKAGE_NAME)
    if old == new:
        return
    for window in sublime.windows():
        for view in window.views():
            vs = view.settings()
            for key in ("syntax", "color_scheme"):
                value = vs.get(key)
                if isinstance(value, str) and value.startswith(old):
                    vs.set(key, new + value[len(old):])


def plugin_loaded() -> None:
    """Called when plugin is loaded. Start MCP server and notalone client."""
    # Initialize session registry on sublime module (singleton)
    if not hasattr(sublime, '_claude_sessions'):
        sublime._claude_sessions = {}

    try:
        _repoint_legacy_package_paths()
    except Exception:
        pass

    _disable_inactive_sheet_dimming_unless_user_set()
    try:
        sublime.load_settings("Preferences.sublime-settings").add_on_change(
            "phppilot_inactive_dimming", _disable_inactive_sheet_dimming_unless_user_set
        )
    except Exception:
        pass

    # Record Sublime's async worker so lsp_client can refuse to block it.
    # LSP delivers request responses on that thread; blocking it means the
    # response can never arrive, which shows up as every request timing out.
    from . import lsp_client
    sublime.set_timeout_async(lsp_client._mark_async_thread, 0)

    # First-run check for LSP + a language server (never blocks startup)
    def _lsp_check():
        from . import lsp_install
        try:
            lsp_install.check()
        except Exception as e:
            print("[Claude] LSP install check skipped: {}".format(e))
    sublime.set_timeout(_lsp_check, 2000)

    # Start MCP server
    from . import mcp_server
    mcp_server.start()

    # Start optional notalone client only when enabled or socket is present
    import os
    settings = sublime.load_settings("ClaudeCode.sublime-settings")
    if settings.get("notalone_enabled", False) or os.path.exists(os.path.expanduser("~/.notalone/notalone.sock")):
        from . import notalone
        notalone.start()

    # Register orphaned claude output views as sleeping sessions
    def register_orphans():
        import re
        saved_sessions = load_saved_sessions()

        for window in sublime.windows():
            for view in window.views():
                if not view.settings().get(OUTPUT_VIEW_SETTING):
                    continue
                if view.id() in sublime._claude_sessions:
                    continue

                # Extract session name from view title
                name = view.name()
                name = re.sub(r'^[◉◇•❓⏸⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]\s*', '', name)
                if name.startswith("Claude: "):
                    name = name[8:]
                if name.startswith("[") and "] " in name:
                    name = name[name.index("] ") + 2:]
                if name.endswith("\u2026"):
                    name = name[:-1]
                session_name = name if name and name != "Claude" else None

                # Find resume_id from saved sessions
                resume_id = None
                if session_name:
                    for saved in saved_sessions:
                        saved_name = saved.get("name") or ""
                        if not saved.get("session_id"):
                            continue
                        if saved_name == session_name or saved_name.startswith(session_name):
                            resume_id = saved.get("session_id")
                            session_name = saved_name
                            break

                if not resume_id:
                    continue

                # Ensure scratch is restored (may have been unset by previous buggy code)
                if not view.is_scratch():
                    view.set_scratch(True)

                backend = view.settings().get(BACKEND_SETTING, "claude")
                session = Session(window, resume_id=resume_id, backend=backend)
                session.name = session_name
                # Restore tags and usage history from saved session
                for saved in saved_sessions:
                    if saved.get("session_id") == resume_id:
                        session.tags = saved.get("tags", [])
                        session._usage_history = saved.get("usage_history", [])
                        break
                session.output.view = view
                session.output._apply_output_settings()
                sublime.load_settings("ClaudeOutput.sublime-settings").add_on_change(
                    f"claude_output_{view.id()}", session.output._apply_output_settings
                )
                session.draft_prompt = ""
                sublime._claude_sessions[view.id()] = session
                session._apply_sleep_ui()
        schedule_auto_sleep()

    sublime.set_timeout(register_orphans, 500)

    # Background index open projects to avoid blocking UI on first @codebase query
    def _start_codebase_indexing():
        try:
            from .session_query import _start_background_index
            for window in sublime.windows():
                for folder in window.folders():
                    _start_background_index(folder)
        except Exception as e:
            print(f"[Claude] Background codebase index error: {e}")

    sublime.set_timeout(_start_codebase_indexing, 3000)  # Delay 3s to avoid slowing startup


def plugin_unloaded() -> None:
    """Called when plugin is unloaded. Stop MCP server and notalone client."""
    from . import mcp_server
    mcp_server.stop()

    from . import notalone
    notalone.stop()


def confirm_close_session_view(view: sublime.View) -> None:
    """Ask before closing a session view, then stop the session and close it.

    Runs the dialog from set_timeout: blocking mid-dispatch makes the next
    Cmd+W bypass the keybinding and close the view without asking. Re-checks
    the session because it can disappear while the dialog is up.
    """
    s = sublime._claude_sessions.get(view.id())
    if not s or not (s.initialized or s.is_sleeping):
        view.close()
        return
    if sublime.ok_cancel_dialog("Close this Claude session?", "Close"):
        s.stop()
        if view.id() in sublime._claude_sessions:
            del sublime._claude_sessions[view.id()]
        view.close()


def get_session_for_view(view: sublime.View) -> Optional[Session]:
    """Get session for a specific output view."""
    return sublime._claude_sessions.get(view.id())


def get_active_session(window: sublime.Window) -> Optional[Session]:
    """Get session for active view if it's a Claude output, or last active Claude session in window."""
    view = window.active_view()
    if view and view.settings().get(OUTPUT_VIEW_SETTING):
        return sublime._claude_sessions.get(view.id())
    # Check for last active Claude view in this window
    active_view_id = window.settings().get(ACTIVE_VIEW_SETTING)
    if active_view_id and active_view_id in sublime._claude_sessions:
        session = sublime._claude_sessions[active_view_id]
        if session.window == window:
            return session
    # Fallback: return any session in this window
    for view_id, session in sublime._claude_sessions.items():
        if session.window == window:
            return session
    return None


def create_session(window: sublime.Window, resume_id: Optional[str] = None, fork: bool = False, profile: Optional[dict] = None, initial_context: Optional[dict] = None, backend: str = "claude") -> Session:
    """Create a new session (always creates new, doesn't reuse)."""
    # Clear active marker from previous active session
    old_active = window.settings().get(ACTIVE_VIEW_SETTING)
    if old_active and old_active in sublime._claude_sessions:
        old_session = sublime._claude_sessions[old_active]
        old_session.output.set_name(old_session.name or "Claude")

    s = Session(window, resume_id=resume_id, fork=fork, profile=profile, initial_context=initial_context, backend=backend)
    s.output.show()  # Create view first
    if s.output.view and backend != "claude":
        from . import backends
        spec = backends.get(backend)
        s.output.view.settings().set(BACKEND_SETTING, backend)
        s.output.set_name(spec.label)
        if spec.theme:
            s.output.view.settings().set("color_scheme", spec.theme)
    s.start()
    # Register by view id and mark as active
    if s.output.view:
        view_id = s.output.view.id()
        sublime._claude_sessions[view_id] = s
        window.settings().set(ACTIVE_VIEW_SETTING, view_id)
        print(f"[Claude] create_session: view_id={view_id}")
    else:
        print(f"[Claude] create_session: ERROR - no output view!")
    schedule_auto_sleep()
    return s


def _check_auto_sleep():
    global _auto_sleep_timer
    _auto_sleep_timer = None

    settings = sublime.load_settings("ClaudeCode.sublime-settings")
    timeout_min = settings.get("auto_sleep_minutes", 60)
    if not timeout_min or timeout_min <= 0:
        return

    threshold = time.time() - (timeout_min * 60)

    for view_id, session in list(sublime._claude_sessions.items()):
        if (session.initialized
                and not session.working
                and not session.is_sleeping
                and session.last_idle_at > 0
                and session.last_idle_at < threshold):
            print(f"[Claude] auto-sleep: {session.name} idle for >{timeout_min}m")
            session.sleep()

    schedule_auto_sleep()


def schedule_auto_sleep():
    global _auto_sleep_timer
    if _auto_sleep_timer is None and hasattr(sublime, '_claude_sessions') and sublime._claude_sessions:
        _auto_sleep_timer = sublime.set_timeout(_check_auto_sleep, 60000)
