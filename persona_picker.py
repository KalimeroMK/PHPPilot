"""Shared persona picker UI.

ClaudeCodeStartCommand and ClaudeCodeSwitchCommand both offer "From Persona…",
and both used to carry their own copy of this flow. Both now call in here, so
a change to the persona handshake happens once.
"""
import threading
import uuid

import sublime

from . import persona_client


def show_persona_picker(window, persona_url: str, backend: str = "claude") -> None:
    """Fetch personas off the main thread, then offer them in a quick panel."""

    def fetch_and_show():
        personas = persona_client.list_personas(persona_url)
        if not personas:
            sublime.set_timeout(lambda: sublime.status_message("No personas available"), 0)
            return

        # Unlocked first, then locked
        unlocked = [p for p in personas if not p.get("is_locked")]
        locked = [p for p in personas if p.get("is_locked")]

        options = []
        for p in unlocked:
            tags = ", ".join(p.get("tags", [])) if p.get("tags") else ""
            desc = p.get("notes", tags) or "No description"
            options.append((p["id"], "👤 {}".format(p["alias"]), desc[:60]))

        for p in locked:
            locked_by = p.get("locked_by_session", "unknown")
            options.append((p["id"], "🔒 {}".format(p["alias"]), "Locked by {}".format(locked_by)))

        def show_panel():
            items = [[opt[1], opt[2]] for opt in options]

            def on_select(idx):
                if idx < 0:
                    return
                start_with_persona(window, options[idx][0], persona_url, backend=backend)

            window.show_quick_panel(items, on_select)

        sublime.set_timeout(show_panel, 0)

    threading.Thread(target=fetch_and_show, daemon=True).start()


def start_with_persona(window, persona_id: int, persona_url: str = None,
                       backend: str = "claude") -> None:
    """Lock the persona on the server, then open a session configured from it."""
    from .core import create_session
    from .settings import load_project_settings

    if not persona_url:
        cwd = window.folders()[0] if window.folders() else None
        persona_url = load_project_settings(cwd).get("persona_url")

    if not persona_url:
        sublime.error_message("persona_url not configured in settings")
        return

    def acquire_and_start():
        # Session id doubles as the lock holder on the persona server
        session_id = "sublime-{}".format(uuid.uuid4().hex[:8])

        result = persona_client.acquire_persona(
            session_id, persona_id=persona_id, base_url=persona_url)

        if "error" in result:
            error = result["error"]
            sublime.set_timeout(
                lambda: sublime.error_message("Failed to acquire persona: {}".format(error)), 0)
            return

        persona = result.get("persona", {})
        ability = result.get("ability", {})
        handoff_notes = result.get("handoff_notes")

        # Fall back to persona-level fields when the ability carries none
        profile_config = {
            "model": ability.get("model") or persona.get("model") or "sonnet",
            "system_prompt": ability.get("system_prompt") or persona.get("system_prompt") or "",
            "persona_id": persona_id,
            "persona_session_id": session_id,
            "persona_url": persona_url,
            "description": "Persona: {}".format(persona.get("alias", "unknown")),
        }

        def start():
            s = create_session(window, profile=profile_config, backend=backend)
            if handoff_notes:
                s.output.text("\n*Handoff notes:* {}\n".format(handoff_notes))
            sublime.status_message("Acquired persona: {}".format(persona.get("alias", "unknown")))

        sublime.set_timeout(start, 0)

    threading.Thread(target=acquire_and_start, daemon=True).start()
