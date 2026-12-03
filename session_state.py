"""State persistence manager for sessions (sessions.json, retain files, JSONL)."""
import json
import os
import re
from typing import Optional, List, Dict

from .session_env import load_saved_sessions, save_sessions


def _bookmarks_path(project_path: str = None) -> str:
    if project_path:
        return os.path.join(project_path, ".claude", "bookmarks.json")
    return os.path.expanduser("~/.claude/bookmarks.json")


def load_bookmarks(project_path: str = None) -> set:
    """Load starred session IDs for a project."""
    path = _bookmarks_path(project_path)
    if os.path.exists(path):
        try:
            with open(path) as f:
                return set(json.load(f).get("starred", []))
        except Exception:
            pass
    return set()


def save_bookmarks(starred: set, project_path: str = None) -> None:
    path = _bookmarks_path(project_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "w") as f:
            json.dump({"starred": list(starred)}, f, indent=2)
    except Exception as e:
        print(f"[Claude] Failed to save bookmarks: {e}")


def toggle_bookmark(session_id: str, project_path: str = None) -> bool:
    """Toggle star for a session. Returns True if now starred."""
    starred = load_bookmarks(project_path)
    if session_id in starred:
        starred.discard(session_id)
        now_starred = False
    else:
        starred.add(session_id)
        now_starred = True
    save_bookmarks(starred, project_path)
    return now_starred


class StateManager:
    """Manages session persistence: sessions.json, retain files, rewind points."""

    def __init__(self, session):
        self._s = session

    # ─── sessions.json ────────────────────────────────────────────────────

    def save(self) -> None:
        """Save session info to disk for later resume."""
        s = self._s
        if not s.session_id:
            return
        sessions = load_saved_sessions()
        # Update or add this session — always move to front (most recently active)
        entry = None
        for i, existing in enumerate(sessions):
            if existing.get("session_id") == s.session_id:
                entry = sessions.pop(i)
                break
        if not entry:
            entry = {"session_id": s.session_id}
        entry["name"] = s.name
        entry["project"] = s._cwd()
        entry["total_cost"] = s.total_cost
        entry["query_count"] = s.query_count
        entry["backend"] = s.backend
        entry["last_activity"] = s.last_activity
        if s.tags:
            entry["tags"] = s.tags.copy()
        else:
            entry.pop("tags", None)
        if s._usage_history:
            entry["usage_history"] = s._usage_history[-50:]  # Keep last 50 queries
        else:
            entry.pop("usage_history", None)
        # Derive state from current session state
        if s.client is not None and s.initialized:
            entry["state"] = "open"
        elif s.session_id and s.client is None and not s.initialized:
            entry["state"] = "sleeping"
        else:
            entry.setdefault("state", "closed")
        if s._pending_resume_at:
            entry["resume_session_at"] = s._pending_resume_at
        else:
            entry.pop("resume_session_at", None)
        sessions.insert(0, entry)
        from .constants import MAX_SESSIONS
        sessions = sessions[:MAX_SESSIONS]
        save_sessions(sessions)

    def persist_state(self, state: str) -> None:
        """Save session with explicit state override."""
        if not self._s.session_id:
            return
        sessions = load_saved_sessions()
        for i, s in enumerate(sessions):
            if s.get("session_id") == self._s.session_id:
                sessions[i]["state"] = state
                save_sessions(sessions)
                return
        # Entry doesn't exist yet — create it
        self.save()

    # ─── Retain files ─────────────────────────────────────────────────────

    def sync_project_retain(self, retain_content: str = None) -> None:
        """Sync project-level retain content to .claude/sublime_project_retain.md."""
        cwd = self._s._cwd()
        if not cwd:
            return
        retain_path = os.path.join(cwd, ".claude", "sublime_project_retain.md")
        if retain_content:
            os.makedirs(os.path.dirname(retain_path), exist_ok=True)
            with open(retain_path, "w") as f:
                f.write(retain_content)
        elif os.path.exists(retain_path):
            os.remove(retain_path)

    def get_retain_path(self) -> Optional[str]:
        """Get path to session's dynamic retain file."""
        if not self._s.session_id:
            return None
        cwd = self._s._cwd()
        if not cwd:
            return None
        return os.path.join(cwd, ".claude", "sessions", f"{self._s.session_id}_retain.md")

    def retain(self, content: str = None, append: bool = False) -> Optional[str]:
        """Write to or read session's retain file for compaction."""
        path = self.get_retain_path()
        if not path:
            print("[Claude] Cannot access retain file - no session_id yet")
            return None

        if content is None:
            if os.path.exists(path):
                with open(path, "r") as f:
                    return f.read()
            return ""

        os.makedirs(os.path.dirname(path), exist_ok=True)
        mode = "a" if append else "w"
        with open(path, mode) as f:
            if append and os.path.exists(path):
                f.write("\n")
            f.write(content)
        print(f"[Claude] Retain file updated: {path}")
        return None

    def clear_retain(self) -> None:
        """Clear session's retain file."""
        path = self.get_retain_path()
        if path and os.path.exists(path):
            os.remove(path)
            print(f"[Claude] Retain file cleared: {path}")

    def _strip_comment_only_content(self, content: str) -> str:
        """Strip lines that are only comments or whitespace."""
        lines = content.split('\n')
        filtered = [line for line in lines if line.strip() and not line.strip().startswith('#')]
        return '\n'.join(filtered).strip()

    def gather_retain_content(self) -> Optional[str]:
        """Gather all retain content from various sources."""
        prompts = []
        cwd = self._s._cwd()

        # 1. Static retain file
        if cwd:
            static_path = os.path.join(cwd, ".claude", "RETAIN.md")
            if os.path.exists(static_path):
                try:
                    with open(static_path, "r") as f:
                        content = self._strip_comment_only_content(f.read())
                    if content:
                        prompts.append(content)
                except Exception as e:
                    print(f"[Claude] Error reading static retain: {e}")

        # 2. Sublime project retain file
        if cwd:
            sublime_retain_path = os.path.join(cwd, ".claude", "sublime_project_retain.md")
            if os.path.exists(sublime_retain_path):
                try:
                    with open(sublime_retain_path, "r") as f:
                        content = self._strip_comment_only_content(f.read())
                    if content:
                        prompts.append(content)
                except Exception as e:
                    print(f"[Claude] Error reading sublime project retain: {e}")

        # 3. Session retain file
        session_retain = self._strip_comment_only_content(self.retain() or "")
        if session_retain:
            prompts.append(session_retain)

        # 4. Profile pre_compact_prompt
        if self._s.profile and self._s.profile.get("pre_compact_prompt"):
            prompts.append(self._s.profile["pre_compact_prompt"])

        if prompts:
            return "\n\n---\n\n".join(prompts)
        return None

    def inject_retain_midquery(self) -> None:
        """Inject retain content by interrupting and restarting with retain prompt."""
        self._s._pending_retain = self.gather_retain_content()
        if self._s._pending_retain:
            self._s.interrupt()

    # ─── JSONL / Rewind ───────────────────────────────────────────────────

    def find_jsonl_path(self) -> Optional[str]:
        """Find the JSONL file for this session."""
        if not self._s.session_id:
            return None
        fname = f"{self._s.session_id}.jsonl"
        projects_dir = os.path.expanduser("~/.claude/projects")
        # Try exact cwd match first
        cwd = self._s._cwd()
        project_key = cwd.replace("/", "-").lstrip("-")
        exact = os.path.join(projects_dir, project_key, fname)
        if os.path.exists(exact):
            return exact
        # Search all project directories
        if os.path.isdir(projects_dir):
            for d in os.listdir(projects_dir):
                candidate = os.path.join(projects_dir, d, fname)
                if os.path.exists(candidate):
                    return candidate
        openai_path = os.path.join(os.path.expanduser("~/.claude/openai_sessions"), fname)
        if os.path.exists(openai_path):
            return openai_path
        return None

    # Smart context is prepended to the prompt as fenced blocks, so the words
    # the user actually typed sit after the last fence.
    _CONTEXT_HEAD = re.compile(
        r"^\[(cursor|recently_modified|open_file|symbol|codebase|model|routes|"
        r"module|terminal|web|git|quality|artisan|file)\]")

    @classmethod
    def strip_context_preamble(cls, text: str) -> str:
        """The user's own words, without the context blocks prepended to them."""
        if not text:
            return ""
        stripped = text.lstrip()
        if not cls._CONTEXT_HEAD.match(stripped):
            return text.strip()
        end = text.rfind("```")
        if end == -1:
            return text.strip()
        return text[end + 3:].strip()

    @staticmethod
    def _entry_text(entry: dict) -> str:
        """Visible text of a transcript entry, ignoring thinking and tool blocks."""
        content = (entry.get("message") or {}).get("content")
        if isinstance(content, str):
            return content
        if not isinstance(content, list):
            return ""
        return "".join(
            b.get("text", "") for b in content
            if isinstance(b, dict) and b.get("type") == "text")

    def recap(self, max_turns: int = 3, max_chars: int = 220) -> dict:
        """What this conversation already contains, for a resumed session.

        A resumed tab is created empty, so without this there is nothing on
        screen to say which conversation it is or whether the resume worked.
        """
        path = self.find_jsonl_path()
        if not path:
            return {}
        exchanges = []
        pending = None
        turns = 0
        last_active = ""
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    if entry.get("isSidechain") or entry.get("isMeta"):
                        continue
                    stamp = entry.get("timestamp") or ""
                    if stamp:
                        last_active = stamp
                    etype = entry.get("type")
                    if etype == "user":
                        text = self.strip_context_preamble(self._entry_text(entry))
                        if not text or self._is_synthetic_turn(text):
                            continue
                        turns += 1
                        pending = {"prompt": text[:max_chars], "reply": ""}
                        exchanges.append(pending)
                    elif etype == "assistant" and pending is not None:
                        text = self._entry_text(entry).strip()
                        if text and not pending["reply"]:
                            pending["reply"] = text[:max_chars]
        except OSError:
            return {}
        return {
            "path": path,
            "turns": turns,
            "last_active": last_active[:19].replace("T", " "),
            "exchanges": exchanges[-max_turns:],
        }

    @staticmethod
    def _is_synthetic_turn(prompt: str) -> bool:
        """Detect prompts that aren't real user messages (bg-task wakes, retain
        injections, interruption markers, channel/subsession events, …) so the
        undo quick panel doesn't list them as rewind targets."""
        if not prompt:
            return True
        first = prompt.lstrip().split("\n", 1)[0]
        # XML-tagged synthetic blocks: <task-notification>, <channel>, <wake>,
        # <subsession>, <inject>, <timer>, etc.
        if first.startswith("<") and ">" in first:
            tag = first[1:first.index(">")].split()[0].lstrip("/")
            if tag in {
                "task-notification", "channel", "subsession",
                "wake", "inject", "timer", "notification", "retain",
            }:
                return True
        # Bracketed synthetic markers
        synthetic_brackets = (
            "[Request interrupted",
            "[retain context]",
            "[Loop]",
        )
        if any(first.startswith(p) for p in synthetic_brackets):
            return True
        return False

    def _read_turns(self) -> list:
        """Read JSONL and return [(prompt, prev_assistant_uuid)] for each user turn."""
        jsonl_path = self.find_jsonl_path()
        if not jsonl_path:
            return []
        turns = []
        last_assistant_uuid = None
        try:
            with open(jsonl_path, "r") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    entry = json.loads(line)
                    if entry.get("isSidechain") or entry.get("isMeta"):
                        continue
                    etype = entry.get("type")
                    if etype == "assistant":
                        uuid = entry.get("uuid")
                        if uuid:
                            last_assistant_uuid = uuid
                    elif etype == "user":
                        msg = entry.get("message", {})
                        content = msg.get("content", [])
                        has_tool_result = (
                            isinstance(content, list) and
                            any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
                        )
                        if has_tool_result:
                            continue
                        prompt = ""
                        if isinstance(content, str):
                            prompt = content
                        elif isinstance(content, list):
                            for block in content:
                                if isinstance(block, dict) and block.get("type") == "text":
                                    prompt += block.get("text", "")
                        turns.append((prompt, last_assistant_uuid))
        except Exception as e:
            print(f"[Claude] _read_turns error: {e}")
        return turns

    def get_turns_for_undo(self) -> list:
        """Return [(label, rewind_id, draft_prompt)] for all undoable turns, newest first."""
        turns = self._read_turns()
        result = []
        for i, (prompt, prev_asst_uuid) in enumerate(turns):
            if not prev_asst_uuid:
                continue  # first turn with no prior assistant — can't rewind here
            if self._is_synthetic_turn(prompt):
                continue  # bg notifications / interrupts / retain injects: not useful as rewind targets
            first_line = prompt.split("\n")[0][:72]
            label = f"{i + 1} — {first_line}" if first_line else f"{i + 1} — (empty)"
            result.append((label, prev_asst_uuid, prompt))
        result.reverse()
        return result

    def find_rewind_point(self) -> tuple:
        """Find the assistant entry uuid to rewind to.
        Skips synthetic turns (bg-task wakes, interrupts, retain injects) so
        undo lands on the user's last real message.
        Returns (uuid, undone_prompt) or (None, "")."""
        turns = self._read_turns()
        if not turns:
            return None, ""
        s = self._s
        if s._pending_resume_at:
            for i, (prompt, asst_uuid) in enumerate(turns):
                if asst_uuid == s._pending_resume_at:
                    # Walk back over synthetic turns to find the previous real one.
                    j = i - 1
                    while j >= 0 and self._is_synthetic_turn(turns[j][0]):
                        j -= 1
                    if j < 1:
                        return None, ""
                    undone_prompt = turns[j][0]
                    rewind_to = turns[j][1]
                    if not rewind_to:
                        return None, ""
                    return rewind_to, undone_prompt
            return None, ""
        # Pick the most recent non-synthetic turn as the undo target.
        idx = len(turns) - 1
        while idx >= 0 and self._is_synthetic_turn(turns[idx][0]):
            idx -= 1
        if idx < 1:
            return None, ""
        undone_prompt = turns[idx][0]
        rewind_to = turns[idx][1]
        if not rewind_to:
            return None, ""
        return rewind_to, undone_prompt
