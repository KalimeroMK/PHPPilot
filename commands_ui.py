"""Claude Code UI, slash-input, link, fold, and memory commands."""
import json
import os
import platform
import sublime
import sublime_plugin

from . import backends
from .command_parser import CommandParser
from .core import get_active_session, get_session_for_view, create_session
from .output_models import ToolCall


class ClaudeCodeTogglePermissionModeCommand(sublime_plugin.WindowCommand):
    """Toggle between permission modes."""

    MODES = ["default", "acceptEdits", "bypassPermissions"]
    MODE_LABELS = {
        "default": "Default (prompt for all)",
        "acceptEdits": "Accept Edits (auto-approve file ops)",
        "bypassPermissions": "Bypass (allow all - use with caution)",
    }

    def run(self):
        settings = sublime.load_settings("ClaudeCode.sublime-settings")
        current = settings.get("permission_mode", "default")

        items = []
        current_idx = 0
        for i, mode in enumerate(self.MODES):
            label = self.MODE_LABELS[mode]
            if mode == current:
                label = f"● {label}"
                current_idx = i
            else:
                label = f"  {label}"
            items.append(label)

        def on_select(idx):
            if idx >= 0:
                new_mode = self.MODES[idx]
                settings.set("permission_mode", new_mode)
                sublime.save_settings("ClaudeCode.sublime-settings")
                sublime.status_message(f"Claude: permission mode = {new_mode}")

                s = get_active_session(self.window)
                if s and s.client:
                    s.client.send("set_permission_mode", {"mode": new_mode})

        self.window.show_quick_panel(items, on_select, selected_index=current_idx)


# --- Input Mode Commands ---


class ClaudeSubmitInputCommand(sublime_plugin.TextCommand):
    """Handle Enter key in input mode - submit the prompt."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if not s:
            return

        # Wake sleeping session on Enter
        if s.is_sleeping:
            s.wake()
            return

        # Check for question free-text input first
        if s.output.submit_question_input():
            return

        if not s.output.is_input_mode():
            return

        text = s.output.get_input_text().strip()

        # Ignore empty input
        if not text:
            return

        # Check for slash commands
        cmd = CommandParser.parse(text)
        if cmd:
            s.output.exit_input_mode(keep_text=False)
            s.draft_prompt = ""
            self._handle_command(s, cmd)
            return

        s.output.exit_input_mode(keep_text=False)
        s.draft_prompt = ""

        # If session is working, queue the prompt instead
        if s.working:
            s.queue_prompt(text)
        else:
            s.query(text)

    def _handle_command(self, session, cmd):
        """Handle a slash command."""
        if cmd.name == "clear":
            self._cmd_clear(session)
        elif cmd.name == "compact":
            self._cmd_compact(session)
        elif cmd.name == "context":
            self._cmd_context(session)
        elif cmd.name == "model":
            self._cmd_model(session, cmd.args)
        elif cmd.name == "backend":
            parts = cmd.args.split(None, 1) if cmd.args else []
            if not parts:
                session.window.run_command("claude_code_start_with_backend")
                session.output.enter_input_mode()
                return
            target = CommandParser.resolve_backend_alias(parts[0])
            if not target:
                session.output.note("\n*Unknown backend `{}`.*\n".format(parts[0]))
                session.output.enter_input_mode()
                return
            rest = parts[1] if len(parts) > 1 else ""
            self._cmd_switch_backend(session, target, rest)
        elif CommandParser.resolve_backend_alias(cmd.name):
            self._cmd_switch_backend(session, CommandParser.resolve_backend_alias(cmd.name), cmd.args)
        else:
            # Unknown command - send as regular prompt to Claude
            session.query(cmd.raw)

    def _cmd_model(self, session, arg: str):
        arg = (arg or "").strip()
        if not arg:
            session.window.run_command("claude_select_model")
            session.output.enter_input_mode()
            return
        from .session_env import _resolve_model_id
        real_model, _ctx = _resolve_model_id(arg)
        if session.client:
            session.client.send("set_model", {"model": real_model})
        session.sdk_model = real_model
        session._update_status_bar()
        session.output.note("\n*Model switched to `{}`.*\n".format(real_model))
        sublime.status_message("Claude: model = {}".format(real_model))
        session.output.enter_input_mode()

    def _cmd_switch_backend(self, session, target_backend: str, followup_prompt: str = ""):
        followup = (followup_prompt or "").strip()
        if session.backend == target_backend:
            if followup:
                session.query(followup)
            else:
                session.output.note("\n*Already on `{}`.*\n".format(target_backend))
                session.output.enter_input_mode()
            return

        # Keep current session's input mode usable when switching tabs
        session.output.enter_input_mode()

        # Reuse an idle session on target_backend in the same window if one exists
        existing = None
        for _vid, cand in getattr(sublime, "_claude_sessions", {}).items():
            if cand.window == session.window and cand.backend == target_backend and not cand.working:
                existing = cand
                break

        if existing:
            if existing.is_sleeping:
                existing.wake()
            existing.output.show()
            if existing.output.view and session.window:
                from .constants import ACTIVE_VIEW_SETTING
                session.window.settings().set(ACTIVE_VIEW_SETTING, existing.output.view.id())
            if followup:
                if existing.initialized:
                    existing.query(followup)
                else:
                    existing._queued_prompts.append(followup)
            elif existing.initialized and not existing.output.is_input_mode():
                existing.output.enter_input_mode()
            sublime.status_message("Claude: switched to {}".format(target_backend))
            return

        new_sess = create_session(session.window, backend=target_backend)
        if followup:
            if new_sess.initialized:
                new_sess.query(followup)
            else:
                new_sess._queued_prompts.append(followup)
        sublime.status_message("Claude: started {} session".format(target_backend))

    def _cmd_clear(self, session):
        """Clear conversation history."""
        session.output.clear()
        sublime.status_message("Claude: conversation cleared")

    def _cmd_compact(self, session):
        """Send /compact to Claude for context summarization."""
        session.query("/compact", display_prompt="/compact")

    def _cmd_context(self, session):
        """Show pending context items."""
        if not session.pending_context:
            session.output.text("\n*No pending context.*\n")
        else:
            lines = ["\n*Pending context:*"]
            for item in session.pending_context:
                lines.append(f"  📎 {item.name}")
            lines.append("")
            session.output.text("\n".join(lines))
        session.output.enter_input_mode()



class ClaudeReplaceContentCommand(sublime_plugin.TextCommand):
    """Replace entire view content."""
    def run(self, edit, content):
        self.view.replace(edit, sublime.Region(0, self.view.size()), content)



class ClaudeInsertNewlineCommand(sublime_plugin.TextCommand):
    """Insert newline in input mode (Shift+Enter)."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if s and s.output.is_input_mode():
            for region in self.view.sel():
                if s.output.is_in_input_region(region.begin()):
                    self.view.insert(edit, region.begin(), "\n")


# --- Permission Commands ---


class ClaudePermissionAllowCommand(sublime_plugin.TextCommand):
    """Handle Y key - allow permission or approve plan."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if s:
            if not s.output.handle_plan_key("y"):
                s.output.handle_permission_key("y")



class ClaudePermissionDenyCommand(sublime_plugin.TextCommand):
    """Handle N key - deny permission or reject plan."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if s:
            if not s.output.handle_plan_key("n"):
                s.output.handle_permission_key("n")



class ClaudeUndoMessageCommand(sublime_plugin.TextCommand):
    """Show quick panel to select how far to undo in the conversation."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if not s:
            return
        if s.working and s.current_tool != "rewinding...":
            return
        turns = s.get_turns_for_undo()
        if not turns:
            return
        labels = [t[0] for t in turns]
        window = self.view.window()
        if not window:
            return

        def on_done(idx):
            if idx < 0:
                return
            _, rewind_id, draft_prompt = turns[idx]
            s._apply_undo(rewind_id, draft_prompt)

        window.show_quick_panel(labels, on_done, placeholder="Undo to before…")


class ClaudeUndoEditCommand(sublime_plugin.TextCommand):
    """Undo a file edit (Write/Edit tool) at cursor position or last edit."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if not s:
            return
        # Try cursor position first
        sel = self.view.sel()
        point = sel[0].begin() if sel else 0
        if s.output.handle_undo_click(point):
            return
        # Fallback: find nearest undoable edit before cursor
        result = s.output.find_undoable_at_cursor(point)
        if result:
            file_path, snapshot = result
            try:
                import os
                dir_path = os.path.dirname(file_path)
                if dir_path and not os.path.exists(dir_path):
                    os.makedirs(dir_path, exist_ok=True)
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(snapshot)
                sublime.status_message(f"Claude: undone edit to {os.path.basename(file_path)}")
                # Remove snapshot from the tool so [Undo] disappears
                for conv in s.output.conversations + ([s.output.current] if s.output.current else []):
                    for event in conv.events:
                        if isinstance(event, ToolCall):
                            if event.tool_input.get("file_path") == file_path and getattr(event, "snapshot", None) is not None:
                                event.snapshot = None
                                event.diff = None
                s.output._render_current()
            except Exception as e:
                sublime.status_message(f"Claude: undo failed: {e}")
        else:
            sublime.status_message("Claude: no undoable edit found")



class ClaudeClearNotificationsCommand(sublime_plugin.WindowCommand):
    """List and clear active notifications."""
    def run(self) -> None:
        import threading

        def fetch():
            import json, socket
            sock_path = os.path.expanduser("~/.notalone/notalone.sock")
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.settimeout(5)
                sock.connect(sock_path)
                sock.sendall((json.dumps({"method": "list"}) + "\n").encode())
                data = b""
                while b"\n" not in data:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                sock.close()
                result = json.loads(data.decode().strip())
                notifications = result.get("notifications", [])
            except Exception as e:
                sublime.set_timeout(lambda: sublime.status_message(f"notalone not available: {e}"), 0)
                return

            if not notifications:
                sublime.set_timeout(lambda: sublime.status_message("No active notifications"), 0)
                return

            items = []
            for n in notifications:
                ntype = n.get("type", "?")
                nid = n.get("id", "?")
                params = n.get("params", {})
                desc = params.get("display_message") or params.get("wake_prompt", "")[:50] or str(params)[:50]
                items.append([f"{ntype}: {desc}", f"id: {nid}"])

            def show():
                def on_select(idx):
                    if idx < 0:
                        return
                    # Clear selected notification
                    nid = notifications[idx].get("id")
                    if nid:
                        threading.Thread(target=lambda: _unregister(nid, sock_path), daemon=True).start()

                self.window.show_quick_panel(items, on_select)

            sublime.set_timeout(show, 0)

        def _unregister(nid, sock_path):
            import json, socket
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.settimeout(5)
                sock.connect(sock_path)
                sock.sendall((json.dumps({"method": "unregister", "notification_id": nid}) + "\n").encode())
                data = sock.recv(4096)
                sock.close()
                sublime.set_timeout(lambda: sublime.status_message(f"Cleared notification {nid}"), 0)
            except Exception as e:
                sublime.set_timeout(lambda: sublime.status_message(f"Failed to clear: {e}"), 0)

        threading.Thread(target=fetch, daemon=True).start()



class ClaudePermissionAllowSessionCommand(sublime_plugin.TextCommand):
    """Handle S key - allow for 30s."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if s:
            s.output.handle_permission_key("s")



class ClaudePermissionAllowAllCommand(sublime_plugin.TextCommand):
    """Handle A key - allow all for this tool."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if s:
            s.output.handle_permission_key("a")



class ClaudePermissionBatchCommand(sublime_plugin.TextCommand):
    """Handle B key - batch allow Write/Edit for current query."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if s:
            s.output.handle_permission_key("b")



class ClaudeQuestionKeyCommand(sublime_plugin.TextCommand):
    """Handle number/o/enter keys for inline question UI."""
    def run(self, edit, key=""):
        s = get_session_for_view(self.view)
        if s:
            s.output.handle_question_key(key)


# --- Quick Prompts ---

QUICK_PROMPTS = {
    "refresh": "Re-read docs/agent/knowledge_index.md and the relevant guide for the current task. Then continue.",
    "retry": "That didn't work. Read the error carefully and try again with a different approach.",
    "continue": "Continue.",
}



class ClaudeQuickPromptCommand(sublime_plugin.TextCommand):
    """Send a quick prompt by key."""
    def run(self, edit, key: str):
        s = get_session_for_view(self.view)
        if not s:
            return
        prompt = QUICK_PROMPTS.get(key)
        if prompt and s.initialized and not s.working:
            s.query(prompt)


class ClaudePasteImageCommand(sublime_plugin.TextCommand):
    """Paste image from clipboard into context."""

    def run(self, edit):
        import os
        from .core import get_session_for_view

        session = get_session_for_view(self.view)
        if not session:
            sublime.status_message("No active Claude session")
            return

        image_data, mime_type, file_paths_from_clip = self._get_clipboard_image()

        # File/dir paths from Finder copy — use full paths from pasteboard
        if file_paths_from_clip:
            valid_paths = [p for p in file_paths_from_clip if os.path.exists(p)]
            if valid_paths:
                # Paste paths as text into the input
                path_text = "\n".join(valid_paths)
                self.view.run_command("insert", {"characters": path_text})
                sublime.status_message(f"Pasted {len(valid_paths)} path(s)")
                return

        if image_data:
            session.add_context_image(image_data, mime_type)
            sublime.status_message(f"Image added to context ({len(image_data)} bytes)")
            return

        # No image or file paths from pasteboard, check text clipboard
        text = sublime.get_clipboard()
        if text:
            lines = [line.strip() for line in text.split('\n') if line.strip()]
            file_paths = [line for line in lines if os.path.isfile(line)]
            if file_paths:
                for path in file_paths:
                    try:
                        with open(path, 'r', encoding='utf-8') as f:
                            content = f.read()
                        session.add_context_file(path, content)
                    except Exception as e:
                        print(f"[Claude] Failed to add file {path}: {e}")
                sublime.status_message(f"Added {len(file_paths)} file(s) to context")
                return

            print(f"[Claude] paste: trying context paste...")
            if self._try_paste_as_context(session, text):
                print(f"[Claude] paste: added as context")
                return
            print(f"[Claude] paste: plain text insert")
            self.view.run_command("insert", {"characters": text})

    def _try_paste_as_context(self, session, text):
        import os
        from .listeners import _last_copy_meta
        if not _last_copy_meta:
            return False
        if _last_copy_meta["text"] != text:
            return False
        path = _last_copy_meta["file"]
        regions = _last_copy_meta["regions"]
        region_parts = []
        for start, end in regions:
            if start == end:
                region_parts.append(f"L{start}")
            else:
                region_parts.append(f"L{start}-L{end}")
        region_str = ",".join(region_parts)
        label = f"{path}:{region_str}"
        session.add_context_selection(label, text)
        sublime.status_message(f"Pasted as context: {os.path.basename(path)}:{region_str}")
        return True

    def _get_clipboard_image(self):
        """Check if clipboard contains image data using platform-specific helper."""
        import os
        import platform
        import subprocess
        import base64

        try:
            helpers_dir = os.path.join(os.path.dirname(__file__), "helpers")
            system = platform.system()

            if system == "Darwin":
                cmd = ["osascript", "-l", "JavaScript", os.path.join(helpers_dir, "clipboard_image.js")]
            elif system == "Linux":
                cmd = ["bash", os.path.join(helpers_dir, "clipboard_image_linux.sh")]
            elif system == "Windows":
                cmd = ["powershell", "-ExecutionPolicy", "Bypass", "-File", os.path.join(helpers_dir, "clipboard_image_windows.ps1")]
            else:
                return None, None

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            output = result.stdout.strip()

            if output.startswith("file_paths"):
                paths = output.split("\n")[1:]
                paths = [p.strip() for p in paths if p.strip()]
                return None, None, paths

            if output.startswith("image/"):
                lines = output.split("\n")
                mime_type = lines[0]
                b64_data = lines[1] if len(lines) > 1 else ""
                if b64_data:
                    return base64.b64decode(b64_data), mime_type, None

            return None, None, None
        except Exception as e:
            print(f"[Claude] Clipboard error: {e}")
            import traceback
            traceback.print_exc()
            return None, None, None



def _resolve_candidate_path(path_part, folders):
    """Resolve a raw path fragment against disk and project folders."""
    if not path_part or ("/" not in path_part and "." not in path_part):
        return None

    expanded = os.path.expanduser(path_part)
    if os.path.isabs(expanded) and os.path.isfile(expanded):
        return os.path.normpath(expanded)

    rel_clean = path_part[2:] if path_part.startswith("./") else path_part
    for folder in folders or []:
        if not folder:
            continue
        cand = os.path.normpath(os.path.join(folder, rel_clean))
        if os.path.isfile(cand):
            return cand

    if path_part.startswith(".../"):
        suffix = path_part[4:]
    else:
        suffix = rel_clean.lstrip("/")
    suffix_norm = suffix.replace("\\", "/")
    if not suffix_norm:
        return None

    from .mcp_handlers_editor import _collect_folder_files
    suffix_hits = []
    basename_hits = []
    want_basename_only = "/" not in suffix_norm

    for folder in folders or []:
        if not folder or not os.path.isdir(folder):
            continue
        for rel in _collect_folder_files(folder, folder):
            rel_norm = rel.replace("\\", "/")
            if rel_norm == suffix_norm or rel_norm.endswith("/" + suffix_norm):
                full = os.path.normpath(os.path.join(folder, rel))
                if os.path.isfile(full):
                    suffix_hits.append((len(rel_norm), full))
            elif want_basename_only and os.path.basename(rel_norm) == suffix_norm:
                full = os.path.normpath(os.path.join(folder, rel))
                if os.path.isfile(full):
                    basename_hits.append((len(rel_norm), full))

    hits = suffix_hits or basename_hits
    if hits:
        hits.sort(key=lambda item: item[0])
        return hits[0][1]
    return None


def resolve_target_at_column(line, col, folders):
    """Resolve a URL or file[:line[:col]] / file#Lline reference at `col` in `line`."""
    import re

    if not line:
        return None
    col = max(0, min(col, len(line)))

    url_pattern = r'https?://[^\s\]\)>\'"`]+|file://[^\s\]\)>\'"`]+'
    for match in re.finditer(url_pattern, line):
        if match.start() <= col <= match.end():
            return {"kind": "url", "url": match.group().rstrip(".,;")}

    token_pattern = r'[^\s`\'\"()\[\]<>\{\},;]+'
    chosen = None
    for match in re.finditer(token_pattern, line):
        if match.start() <= col <= match.end():
            chosen = match.group()
            break
    if chosen is None:
        for match in re.finditer(token_pattern, line):
            if match.start() - 1 <= col <= match.end() + 1:
                chosen = match.group()
                break
    if not chosen:
        return None

    token = chosen.rstrip(".")
    line_num = None
    col_num = None
    path_part = token

    m_hash = re.search(r'#L?(\d+)(?:-L?\d+)?$', token)
    if m_hash:
        path_part = token[:m_hash.start()]
        line_num = int(m_hash.group(1))
    else:
        m_line_col = re.search(r':(\d+):(\d+)(?:-\d+)?$', token)
        if m_line_col:
            path_part = token[:m_line_col.start()]
            line_num = int(m_line_col.group(1))
            col_num = int(m_line_col.group(2))
        else:
            m_line = re.search(r':L?(\d+)(?:-L?\d+)?$', token)
            if m_line:
                path_part = token[:m_line.start()]
                line_num = int(m_line.group(1))

    resolved = _resolve_candidate_path(path_part, folders)
    if not resolved:
        return None

    result = {"kind": "file", "path": resolved}
    if line_num is not None:
        result["line"] = line_num
    if col_num is not None:
        result["col"] = col_num
    return result


def toggle_tool_fold_at_point(view, pt):
    """Fold or unfold an indented tool output block when `pt` is on its `  ● ...` header."""
    import re

    header_reg = view.line(pt)
    header_text = view.substr(header_reg)
    header_re = re.compile(r"^  [●○⚙⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏✓✗✕]\s+")
    if not header_re.match(header_text):
        return False

    size = view.size()
    pos = header_reg.end() + 1
    last_body_reg = None
    while pos < size:
        next_reg = view.line(pos)
        next_text = view.substr(next_reg)
        is_body = next_text.startswith("    ") or (
            next_text.startswith("  ")
            and not header_re.match(next_text)
            and not next_text.startswith("  ──")
            and not next_text.startswith("  ─ ")
        )
        if not is_body:
            break
        last_body_reg = next_reg
        if next_reg.end() >= size:
            break
        pos = next_reg.end() + 1

    if last_body_reg is None:
        return False

    fold_reg = sublime.Region(header_reg.end(), last_body_reg.end())
    if not view.fold(fold_reg):
        view.unfold(fold_reg)
    return True


class ClaudeToggleToolFoldCommand(sublime_plugin.TextCommand):
    """Fold or unfold the tool call block under the cursor in the Claude output view."""

    def run(self, edit):
        sel = self.view.sel()
        if not sel:
            return
        if not toggle_tool_fold_at_point(self.view, sel[0].begin()):
            sublime.status_message("Cursor is not on a foldable tool header")

    def is_enabled(self):
        return bool(self.view.settings().get("claude_output"))

    def is_visible(self):
        return self.is_enabled()


class ClaudeOpenLinkCommand(sublime_plugin.TextCommand):
    """Open file path or URL under cursor (or fold tool output) with Cmd+click."""

    def is_visible(self):
        return bool(self.view.settings().get("claude_output"))

    def run(self, edit, event=None):
        import webbrowser

        if event:
            pt = self.view.window_to_text((event["x"], event["y"]))
        else:
            sel = self.view.sel()
            if not sel:
                return
            pt = sel[0].begin()

        line_region = self.view.line(pt)
        line = self.view.substr(line_region)
        col = pt - line_region.begin()

        window = self.view.window()
        folders = list(window.folders()) if window else []
        session = get_session_for_view(self.view)
        if session and hasattr(session, "_cwd"):
            cwd = session._cwd()
            if cwd and cwd not in folders:
                folders.append(cwd)

        target = resolve_target_at_column(line, col, folders)
        if target:
            if target["kind"] == "url":
                webbrowser.open(target["url"])
                return
            if target["kind"] == "file" and window:
                if self.view.settings().get("claude_output") and window.num_groups() >= 2:
                    window.focus_group(0)
                encoded = target["path"]
                if target.get("line") is not None:
                    encoded = "{}:{}".format(encoded, target["line"])
                    if target.get("col") is not None:
                        encoded = "{}:{}".format(encoded, target["col"])
                    window.open_file(encoded, sublime.ENCODED_POSITION)
                else:
                    window.open_file(encoded)
                return

        if self.view.settings().get("claude_output") and toggle_tool_fold_at_point(self.view, pt):
            return

        sublime.status_message("No link or file path found at cursor")

    def want_event(self):
        return True


# --- Memory Management Commands ---

class ClaudeMemoryAddCommand(sublime_plugin.TextCommand):
    """Add a persistent memory for this project."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        cwd = s._cwd() if s and hasattr(s, '_cwd') else None

        def on_done(fact):
            if fact and len(fact) > 3:
                from .memory import add_memory
                if add_memory(cwd, fact.strip()):
                    sublime.status_message(f"Claude: memory saved")
                else:
                    sublime.status_message("Claude: memory not saved (empty or duplicate)")

        self.view.window().show_input_panel(
            "Memory (fact/preference/decision):", "", on_done, None, None
        )


class ClaudeMemoryListCommand(sublime_plugin.TextCommand):
    """List and manage persistent memories."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        cwd = s._cwd() if s and hasattr(s, '_cwd') else None

        from .memory import list_memories, delete_memory
        memories = list_memories(cwd)
        if not memories:
            sublime.status_message("Claude: no memories yet")
            return

        items = []
        for mem in memories:
            cat = mem.get("category", "note")
            fact = mem.get("fact", "")[:60]
            items.append([f"[{cat}] {fact}", f"Used {mem.get('use_count', 0)}x"])

        def on_select(idx):
            if idx < 0:
                return
            mem_id = memories[idx].get("id")
            if mem_id and delete_memory(cwd, mem_id):
                sublime.status_message("Claude: memory deleted")
            else:
                sublime.status_message("Claude: failed to delete memory")

        self.view.window().show_quick_panel(items, on_select)


class ClaudeMemoryClearCommand(sublime_plugin.TextCommand):
    """Clear all persistent memories for this project."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        cwd = s._cwd() if s and hasattr(s, '_cwd') else None

        from .memory import _save_memories
        _save_memories(cwd, [])
        sublime.status_message("Claude: all memories cleared")



