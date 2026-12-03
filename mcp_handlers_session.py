"""Session, subsession, PTY terminal, and notification handlers for Sublime MCP server."""
import json
import os
from pathlib import Path
import re
import socket
import urllib.request
import uuid

import sublime

from .constants import ACTIVE_VIEW_SETTING, PROFILES_FILE, USER_PROFILES_DIR
from .settings import load_profiles_and_checkpoints

USER_PROFILES_PATH = str(USER_PROFILES_DIR / PROFILES_FILE)


def get_project_profiles_path() -> str:
    window = sublime.active_window()
    if window and window.folders():
        return os.path.join(window.folders()[0], ".claude", "profiles.json")
    return ""


class MCPSessionAndTerminalHandlersMixin:
    """Mixin providing session spawning, PTY terminal control, and daemon notifications."""

    def _list_profiles(self) -> dict:
        project_path = get_project_profiles_path()
        profiles, checkpoints = load_profiles_and_checkpoints(project_path)

        lines = []
        profile_names = []
        checkpoint_names = []

        if profiles:
            lines.append("Profiles:")
            for name, config in profiles.items():
                model = config.get("model", "default")
                desc = config.get("description", "")
                desc_short = " - {}...".format(desc[:40]) if len(desc) > 40 else (" - {}".format(desc) if desc else "")
                lines.append("  • {} ({}){}".format(name, model, desc_short))
                profile_names.append(name)

        if checkpoints:
            lines.append("Checkpoints:")
            for name, config in checkpoints.items():
                desc = config.get("description", "")
                desc_short = " - {}...".format(desc[:40]) if len(desc) > 40 else (" - {}".format(desc) if desc else "")
                lines.append("  • {}{}".format(name, desc_short))
                checkpoint_names.append(name)

        if not lines:
            lines.append("No profiles or checkpoints configured")

        return {"summary": "\n".join(lines), "profiles": profile_names, "checkpoints": checkpoint_names}

    def _list_personas(self) -> dict:
        from .persona_client import list_personas as fetch_personas
        settings = sublime.load_settings("ClaudeCode.sublime-settings")
        persona_url = settings.get("persona_url", "")
        if not persona_url:
            return {"error": "persona_url is not configured in settings"}
        personas = fetch_personas(persona_url)
        if not personas:
            return {"error": "Failed to fetch personas or none available"}
        lines = []
        for p in personas:
            alias = p.get("alias", "?")
            pid = p.get("id", "?")
            locked = p.get("is_locked", False)
            locked_by = p.get("locked_by_session", "")
            tags = ", ".join(p.get("tags", []))
            status = "🔒 {}".format(locked_by) if locked else "available"
            line = "  [{}] {} ({})".format(pid, alias, status)
            if tags:
                line += " [{}]".format(tags)
            lines.append(line)
        return {
            "summary": "Personas ({}):\n{}".format(len(lines), "\n".join(lines)),
            "personas": [{"id": p.get("id"), "alias": p.get("alias"), "is_locked": p.get("is_locked", False)} for p in personas],
        }

    def _spawn_session(
        self,
        prompt: str,
        name: str = None,
        profile: str = None,
        checkpoint: str = None,
        persona_id: int = None,
        fork_current: bool = False,
        wait_for_completion: bool = False,
        backend: str = "claude",
        _caller_view_id: int = None,
    ) -> dict:
        from .core import create_session, get_active_session

        window = self._get_window()
        if not window:
            return {"error": "No window"}

        project_path = get_project_profiles_path()
        profiles, checkpoints = load_profiles_and_checkpoints(project_path)
        profile_config = None
        resume_id = None
        fork = False

        if profile:
            if profile not in profiles:
                return {"error": "Profile '{}' not found".format(profile)}
            profile_config = profiles[profile].copy()
            profile_config["_name"] = profile

        if persona_id:
            from .persona_client import get_persona
            settings = sublime.load_settings("ClaudeCode.sublime-settings")
            persona_url = settings.get("persona_url", "")
            persona = get_persona(persona_id, persona_url) if persona_url else None
            if not persona:
                return {"error": "Failed to fetch persona {}".format(persona_id)}
            ability_version = persona.get("ability_version") or {}
            profile_config = {
                "model": ability_version.get("model") or "sonnet",
                "system_prompt": ability_version.get("system_prompt") or persona.get("system_prompt") or "",
            }
            if not name:
                name = persona.get("alias", "persona-{}".format(persona_id))

        if fork_current:
            caller_session = sublime._claude_sessions.get(_caller_view_id) if _caller_view_id else None
            if not caller_session:
                caller_session = get_active_session(window)
            current_session = caller_session
            if current_session and current_session.session_id:
                same_family = current_session.backend == backend or (
                    current_session.backend in ("claude", "deepseek") and backend in ("claude", "deepseek")
                )
                if not same_family:
                    return {
                        "error": "Cannot fork {!r} session into {!r} backend; session IDs are not portable. Spawn fresh (fork_current=False).".format(
                            current_session.backend, backend
                        )
                    }
                resume_id = current_session.session_id
                fork = True
            else:
                return {"error": "Cannot fork: current session has no session_id"}

        if checkpoint:
            if checkpoint not in checkpoints:
                return {"error": "Checkpoint '{}' not found".format(checkpoint)}
            resume_id = checkpoints[checkpoint].get("session_id")
            fork = True

        subsession_id = "subsession-{}".format(uuid.uuid4().hex[:8])
        if _caller_view_id:
            parent_view_id = _caller_view_id
        else:
            current_session, _ = self._get_session_for_tool()
            parent_view_id = current_session.output.view.id() if current_session and current_session.output.view else None

        initial_context = {
            "subsession_id": subsession_id,
            "parent_view_id": parent_view_id,
        }

        session = create_session(
            window,
            resume_id=resume_id,
            fork=fork,
            profile=profile_config,
            initial_context=initial_context,
            backend=backend,
        )
        if name:
            session.name = name
            session.output.set_name(name)

        view_id = session.output.view.id() if session.output.view else None
        return {
            "_wait_for_init": True,
            "_session": session,
            "_prompt": prompt,
            "_wait_for_completion": wait_for_completion,
            "spawned": True,
            "name": name or "(unnamed)",
            "view_id": view_id,
            "subsession_id": subsession_id,
            "profile": profile,
            "checkpoint": checkpoint,
        }

    def _send_to_session(self, view_id: int, prompt: str) -> dict:
        session = sublime._claude_sessions.get(view_id)
        if not session:
            return {"error": "Session not found for view_id {}".format(view_id)}
        if session.working:
            return {"error": "Session is busy", "view_id": view_id}
        if not session.initialized:
            return {"error": "Session not initialized", "view_id": view_id}
        session.query(prompt)
        return {"sent": True, "view_id": view_id, "name": session.name or "(unnamed)"}

    def _list_sessions(self) -> dict:
        caller_id = self._caller_view_id
        sessions = []
        lines = []
        for view_id, session in sublime._claude_sessions.items():
            if view_id == caller_id:
                continue
            if not getattr(session, "parent_view_id", None):
                continue
            status = "⏳" if session.working else "✓"
            cost = "${:.4f}".format(session.total_cost) if session.total_cost else ""
            name = session.name or "(unnamed)"
            lines.append("{} [{}] {} ({} queries) {}".format(status, view_id, name, session.query_count, cost))
            sessions.append({"view_id": view_id, "name": name, "working": session.working})

        if not lines:
            return {"summary": "No subsessions", "sessions": []}
        return {"summary": "\n".join(lines), "sessions": sessions, "count": len(sessions)}

    def _read_session_output(self, view_id: int, lines: int = None, max_chars: int = 30000) -> dict:
        all_view_ids = list(sublime._claude_sessions.keys())
        session = sublime._claude_sessions.get(view_id)
        if not session:
            return {
                "error": "Session not found for view_id {}".format(view_id),
                "available_sessions": all_view_ids,
            }
        if not session.output or not session.output.view:
            return {"error": "Session output view not found", "view_id": view_id}

        view = session.output.view
        content = view.substr(sublime.Region(0, view.size()))
        if lines:
            all_lines = content.split("\n")
            if len(all_lines) > lines:
                content = "\n".join(all_lines[-lines:])

        truncated = False
        skipped_messages = 0
        if max_chars > 0 and len(content) > max_chars:
            message_pattern = r"\n(?=───|╭|▸|⚠|✓|✗|\n\n)"
            parts = re.split(message_pattern, content)
            kept_parts = []
            total_len = 0
            for part in reversed(parts):
                if total_len + len(part) > max_chars and kept_parts:
                    skipped_messages += 1
                    continue
                kept_parts.insert(0, part)
                total_len += len(part) + 1
            content = "\n".join(kept_parts)
            truncated = True
            if skipped_messages > 0:
                content = "[... {} earlier messages truncated ...]\n\n{}".format(skipped_messages, content)

        return {
            "view_id": view_id,
            "name": session.name or "(unnamed)",
            "working": session.working,
            "output": content,
            "line_count": content.count("\n") + 1 if content else 0,
            "truncated": truncated,
        }

    def _list_profile_docs(self) -> dict:
        window = self._get_window()
        if not window:
            return {"error": "No active window"}
        active_view_id = window.settings().get(ACTIVE_VIEW_SETTING)
        if not active_view_id or active_view_id not in sublime._claude_sessions:
            return {"error": "No active Claude session"}
        session = sublime._claude_sessions[active_view_id]
        if not session.profile_docs:
            return {"docs": [], "count": 0, "note": "No profile docs configured for this session"}
        return {
            "docs": session.profile_docs,
            "count": len(session.profile_docs),
            "profile": session.profile.get("description", "") if session.profile else "",
        }

    def _read_profile_doc(self, path: str) -> dict:
        window = self._get_window()
        if not window:
            return {"error": "No active window"}
        active_view_id = window.settings().get(ACTIVE_VIEW_SETTING)
        if not active_view_id or active_view_id not in sublime._claude_sessions:
            return {"error": "No active Claude session"}
        session = sublime._claude_sessions[active_view_id]
        if path not in session.profile_docs:
            return {
                "error": "File '{}' not in profile docset".format(path),
                "available": session.profile_docs[:10],
                "total": len(session.profile_docs),
            }
        full_path = os.path.join(session._cwd(), path)
        try:
            with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            json.dumps(content)
            return {"path": path, "content": content, "size": len(content)}
        except Exception as e:
            return {"error": "Failed to read {}: {}".format(path, e)}

    # ─── Terminal Tools (embedded PTY terminal) ───────────────────────────

    def _resolve_terminal_tag(self, tag: str = None, target_id: str = None, index: int = None) -> str:
        if index is not None:
            from .terminal.terminal import Terminal
            for t in Terminal.list_all():
                if getattr(t, "index", None) == index:
                    return t.tag
        if index is not None:
            from .terminal.terminal import Terminal
            t = Terminal.from_index(int(index))
            if t and t.tag:
                return t.tag
        if tag:
            from .terminal.terminal import Terminal
            if Terminal.from_tag(tag):
                return tag
        # Default agent terminal runs in the silent background panel instead of opening Group 0 tabs
        return "claude-panel"

    def _terminal_list(self) -> list:
        from .terminal.terminal import Terminal
        result = []
        for t in Terminal.list_all():
            alive = t.is_alive()
            state = "exited"
            if alive:
                content = "".join(
                    "".join(t.screen.buffer[row][col].data for col in sorted(t.screen.buffer[row].keys()))
                    for row in range(t.screen.lines)
                )
                last = next((l for l in reversed(content.splitlines()) if l.strip()), "")
                state = "idle" if re.search(r"[$%#>❯]\s*$", last) else "running"
            result.append({
                "index": getattr(t, "index", None),
                "tag": t.tag,
                "view_id": t.view.id() if t.view else None,
                "title": t.view.name() if t.view else "(unnamed)",
                "state": state,
            })
        return result

    def _terminal_run(self, command: str, tag: str = None, wait: float = 30, target_id: str = None, index: int = None) -> dict:
        tag = self._resolve_terminal_tag(tag, target_id, index)
        cmd = command.rstrip("\n") + "\n"
        window = self._get_window()
        if not wait or wait <= 0:
            from .terminal.terminal import Terminal
            from . import commands_terminal
            t = Terminal.from_tag(tag)
            if not t:
                if window:
                    pv = commands_terminal.panel_view(window, create=True)
                    commands_terminal.start_terminal(window, pv)
                return {"sent": False, "info": "Terminal opening, retry in a moment"}
            t.send_string(cmd)
            return {"sent": True, "tag": tag}
        return {
            "_wait_terminal": True,
            "_wait_tag": tag,
            "_wait_cmd": cmd,
            "_wait_secs": float(wait),
            "_wait_window_id": window.id() if window else None,
        }

    def _terminal_send(self, text: str, tag: str = None, target_id: str = None, index: int = None) -> dict:
        from .terminal.terminal import Terminal
        tag = self._resolve_terminal_tag(tag, target_id, index)
        t = Terminal.from_tag(tag)
        if not t:
            return {"error": "No terminal with tag '{}'".format(tag)}
        t.send_string(text)
        return {"sent": True, "tag": tag}

    def _terminal_read(self, tag: str = None, lines: int = 100, target_id: str = None, index: int = None):
        from .terminal.terminal import Terminal
        tag = self._resolve_terminal_tag(tag, target_id, index)
        t = Terminal.from_tag(tag)
        if not t:
            return {"error": "No terminal with tag '{}'".format(tag)}
        screen = t.screen
        content_lines = []
        for row in range(screen.lines):
            line_buf = screen.buffer.get(row, {})
            text = "".join(line_buf[col].data for col in sorted(line_buf.keys()))
            content_lines.append(text.rstrip())
        while content_lines and not content_lines[-1]:
            content_lines.pop()
        if lines and len(content_lines) > lines:
            content_lines = content_lines[-lines:]
        return "\n".join(content_lines) or "(empty)"

    def _terminal_close(self, tag: str = None, target_id: str = None, index: int = None) -> dict:
        from .terminal.terminal import Terminal
        tag = self._resolve_terminal_tag(tag, target_id, index)
        t = Terminal.from_tag(tag)
        if not t:
            return {"error": "No terminal with tag '{}'".format(tag)}
        t.close()
        return {"closed": True, "tag": tag}

    # ─── Session Lookup & Notification Helpers ────────────────────────────

    def _get_session_for_tool(self, session_id: int = None):
        if session_id is not None:
            if session_id not in sublime._claude_sessions:
                return None, {
                    "error": "Session not found: {}".format(session_id),
                    "available_sessions": list(sublime._claude_sessions.keys()),
                }
            return sublime._claude_sessions[session_id], None

        window = self._get_window()
        if not window:
            return None, {"error": "No active window"}

        view_id = self._caller_view_id
        if not view_id or view_id not in sublime._claude_sessions:
            view_id = window.settings().get("claude_executing_view")
        if not view_id or view_id not in sublime._claude_sessions:
            view_id = window.settings().get(ACTIVE_VIEW_SETTING)
        if not view_id or view_id not in sublime._claude_sessions:
            available = list(sublime._claude_sessions.keys())
            if len(available) == 1:
                view_id = available[0]
            else:
                return None, {
                    "error": "No session context available",
                    "hint": "Multiple sessions active. Focus the target session window.",
                    "available_sessions": available,
                }
        return sublime._claude_sessions[view_id], None

    def _register_notification(self, notification_type: str, params: dict, wake_prompt: str) -> dict:
        session, error = self._get_session_for_tool()
        if error:
            return error
        view_id = session.output.view.id() if session.output and session.output.view else None
        if not view_id:
            return {"error": "Session has no view"}
        socket_path = str(Path.home() / ".notalone" / "notalone.sock")
        session_id = "sublime.{}".format(view_id)
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect(socket_path)
            sock.sendall((json.dumps({
                "method": "register",
                "session_id": session_id,
                "type": notification_type,
                "params": params,
                "wake_prompt": wake_prompt,
            }) + "\n").encode())
            data = b""
            while b"\n" not in data:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                data += chunk
            sock.close()
            resp = json.loads(data.decode().strip())
            if resp.get("notification_id"):
                return {
                    "notification_id": resp["notification_id"],
                    "status": "registered",
                    "session_id": session_id,
                }
            return {"error": resp.get("error", "Registration failed")}
        except FileNotFoundError:
            return {"error": "notalone2 daemon not running"}
        except Exception as e:
            return {"error": str(e)}

    def _unregister_notification(self, notification_id: str) -> dict:
        if not notification_id:
            return {"error": "notification_id is required"}
        socket_path = str(Path.home() / ".notalone" / "notalone.sock")
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect(socket_path)
            sock.sendall((json.dumps({
                "method": "unregister",
                "notification_id": notification_id,
            }) + "\n").encode())
            data = b""
            while b"\n" not in data:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                data += chunk
            sock.close()
            return json.loads(data.decode().strip()) if data.strip() else {"ok": True}
        except FileNotFoundError:
            return {"error": "notalone2 daemon not running"}
        except Exception as e:
            return {"error": str(e)}

    def _subscribe_to_service(self, notification_type: str, params: dict, wake_prompt: str) -> dict:
        session, error = self._get_session_for_tool()
        if error:
            return error
        view_id = session.output.view.id() if session.output and session.output.view else None
        if not view_id:
            return {"error": "Session has no view"}
        socket_path = str(Path.home() / ".notalone" / "notalone.sock")
        session_id = "sublime.{}".format(view_id)
        services = []
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect(socket_path)
            sock.sendall((json.dumps({"method": "services"}) + "\n").encode())
            data = b""
            while b"\n" not in data:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                data += chunk
            sock.close()
            services = json.loads(data.decode().strip()).get("services", [])
        except Exception:
            pass

        endpoint = None
        mode = None
        for svc in services:
            if svc.get("type") == notification_type:
                endpoint = svc.get("endpoint")
                mode = svc.get("mode")
                break

        if endpoint and mode == "channel":
            try:
                post_data = dict(params) if params else {}
                post_data["session_id"] = session_id
                req = urllib.request.Request(
                    endpoint,
                    data=json.dumps(post_data).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    resp.read()
            except Exception as e:
                return {"error": "Failed to subscribe to service endpoint: {}".format(e)}

        return self._register_notification(notification_type, params, wake_prompt)

    def _signal_subsession_complete(self, session_id: int = None, result_summary: str = None) -> dict:
        if session_id is None:
            return {"error": "session_id is required - pass your view_id from spawn result"}
        session = sublime._claude_sessions.get(session_id)
        if not session:
            return {"error": "Session {} not found".format(session_id), "available": list(sublime._claude_sessions.keys())}
        parent_view_id = getattr(session, "parent_view_id", None)
        subsession_id = getattr(session, "subsession_id", None)
        if not parent_view_id:
            return {"error": "Session {} is not a subsession - no parent_view_id".format(session_id)}
        parent_session = sublime._claude_sessions.get(parent_view_id)
        if not parent_session:
            return {"error": "Parent session not found: {}".format(parent_view_id), "available": list(sublime._claude_sessions.keys())}
        if not parent_session.client or not parent_session.initialized:
            return {"error": "Parent session {} not ready".format(parent_view_id)}

        wake_prompt = "✅ Subsession {} completed".format(subsession_id)
        if result_summary:
            wake_prompt += ":\n{}".format(result_summary)

        def try_inject():
            if not parent_session.working:
                parent_session.query(wake_prompt, display_prompt="📬 Subsession complete")
            else:
                sublime.set_timeout(try_inject, 500)

        sublime.set_timeout(try_inject, 0)
        return {
            "status": "signaled",
            "subsession_id": subsession_id,
            "parent_view_id": parent_view_id,
            "result_summary": result_summary,
        }

    def _list_notifications(self) -> dict:
        session, error = self._get_session_for_tool()
        if error:
            return {"notifications": [], "error": str(error)}
        view_id = session.output.view.id() if session.output and session.output.view else None
        if not view_id:
            return {"notifications": [], "error": "Session has no view"}
        socket_path = str(Path.home() / ".notalone" / "notalone.sock")
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect(socket_path)
            sock.sendall((json.dumps({"method": "list", "session_id": "sublime.{}".format(view_id)}) + "\n").encode())
            data = b""
            while b"\n" not in data:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                data += chunk
            sock.close()
            return {"notifications": json.loads(data.decode().strip()).get("notifications", [])}
        except FileNotFoundError:
            return {"notifications": [], "error": "notalone2 daemon not running"}
        except Exception as e:
            return {"notifications": [], "error": str(e)}

    def _discover_services(self) -> dict:
        services = [
            {"type": "timer", "mode": "builtin", "description": "Wake after N seconds", "params": {"seconds": "int"}},
            {"type": "subsession", "mode": "builtin", "description": "Wake when subsession completes", "params": {"subsession_id": "string"}},
        ]
        socket_path = str(Path.home() / ".notalone" / "notalone.sock")
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect(socket_path)
            sock.sendall((json.dumps({"method": "services"}) + "\n").encode())
            data = b""
            while b"\n" not in data:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                data += chunk
            sock.close()
            daemon_services = json.loads(data.decode().strip()).get("services", {})
            if isinstance(daemon_services, dict):
                for service_name, types in daemon_services.items():
                    if not isinstance(types, dict):
                        continue
                    endpoint = types.get("_endpoint")
                    for type_name, type_info in types.items():
                        if type_name.startswith("_") or not isinstance(type_info, dict):
                            continue
                        entry = {
                            "type": type_name,
                            "mode": type_info.get("mode", "notify"),
                            "description": type_info.get("description", ""),
                            "service": service_name,
                        }
                        if endpoint:
                            entry["endpoint"] = endpoint
                        services.append(entry)
            elif isinstance(daemon_services, list):
                for svc in daemon_services:
                    if isinstance(svc, dict) and "type" in svc:
                        services.append(svc)
            return {"services": services}
        except FileNotFoundError:
            return {"services": services, "error": "notalone2 daemon not running"}
        except Exception as e:
            return {"services": services, "error": str(e)}


# ─── Chatroom functions ───────────────────────────────────────────────────────

def _chatroom_command(req: dict) -> dict:
    socket_path = str(Path.home() / ".notalone" / "notalone.sock")
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(10)
        sock.connect(socket_path)
        sock.sendall((json.dumps(req) + "\n").encode())
        data = b""
        while b"\n" not in data:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
        sock.close()
        return json.loads(data.decode().strip())
    except Exception as e:
        return {"error": str(e)}


def chatroom_list() -> dict:
    return _chatroom_command({"method": "chatroom_list"})


def chatroom_rooms_for_session(view_id: int) -> dict:
    return _chatroom_command({"method": "chatroom_rooms_for_session", "session_id": "sublime.{}".format(view_id)})


def chatroom_create(room_id: str = None, name: str = None, max_chars: int = 1000, prompt_hint: int = 500) -> dict:
    req = {"method": "chatroom_create", "max_chars": max_chars, "prompt_hint": prompt_hint}
    if room_id:
        req["room_id"] = room_id
    if name:
        req["name"] = name
    return _chatroom_command(req)


def chatroom_join(view_id: int, room_id: str, role: str = "agent") -> dict:
    return _chatroom_command({
        "method": "chatroom_join",
        "room_id": room_id,
        "session_id": "sublime.{}".format(view_id),
        "role": role,
    })


def chatroom_leave(view_id: int, room_id: str) -> dict:
    return _chatroom_command({
        "method": "chatroom_leave",
        "room_id": room_id,
        "session_id": "sublime.{}".format(view_id),
    })


def chatroom_post(view_id: int, room_id: str, content: str) -> dict:
    return _chatroom_command({
        "method": "chatroom_post",
        "room_id": room_id,
        "session_id": "sublime.{}".format(view_id),
        "content": content,
    })


def chatroom_history(room_id: str, limit: int = 50, before_id: int = 0) -> dict:
    req = {"method": "chatroom_history", "room_id": room_id, "limit": limit}
    if before_id > 0:
        req["before_id"] = before_id
    return _chatroom_command(req)
