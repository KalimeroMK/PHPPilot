# Phase 1: Core Bugfixes & Consistency Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the entire test suite 100% green and eliminate all verified runtime crashes (`AttributeError`/`NameError`), missing keybindings/commands (`[B] Batch Allow`, `Cmd+Z`, `Cmd+Alt+C`), dead RPC/MCP routes, broken project memory persistence, and duplicated `DEFAULT_MODELS` tables.

**Architecture:** Six self-contained tasks touching leaf and wiring modules without altering core protocols yet (Phase 2 handles the `claude_agent_sdk` control-request protocol and threading; Phase 3 upgrades `bridge/openai_main.py`; Phase 4 handles path hygiene and docs). Every root `.py` file stays Python 3.8-syntax-clean (`ast.parse(..., feature_version=(3, 8))`) per `NOTES.md`.

**Tech Stack:** Sublime Text 4 plugin host, Python unittest suite (`python3 -m unittest discover tests/`), `tests/plugin_pkg.py` real-module loader, `tests/mock_sublime.py`.

---

## Master Roadmap (All 4 Phases to Completion)

- **Phase 1 (Completed):** Fix failing test, fix session-tag crash, wire `[B] Batch Allow` + missing keybindings, fix MCP/Bridge missing symbols (`unregister_notification`, `chatroom_*`, `set_permission_mode`), fix project-scoped `memory.json` & noisy regexes, deduplicate `DEFAULT_MODELS` across command modules.
- **Phase 2 (SDK Permission Control Protocol & Non-Blocking Runtime):** Handle `control_request` / `control_response` (`can_use_tool`) and `--permission-mode manual` mapping in `claude_agent_sdk/__init__.py`; make `MCPSocketServer` multi-threaded with newline-framed reads; move Whisper HTTP (`commands_voice.py`) and `osascript` picker (`commands_context.py`) off the Sublime UI thread.
- **Phase 3 (OpenAI / Ollama Bridge Parity):** Enable TLS verification by default in `bridge/openai_main.py`, deduplicate tool schemas, fix double `shutdown` response, add `permission_request` + `guardrails` for `Write/Edit/Bash`, add streaming (`text_delta`), image support, and JSONL session persistence for `resume`/`wake`.
- **Phase 4 (Path Hygiene, Cross-Platform Keymaps & Docs Sync):** Move `.claude_codebase.db` to `~/.claude/codebase_index/<hash>.db`, move `.sessions.json` to `~/.claude/sublime_sessions.json` with atomic writes and auto-migration, move `/tmp` sockets/logs to `~/.claude/run/` (`0700`), unify Macedonian/English UI strings, add Linux/Windows keymaps, and sync `README.md` / `ROADMAP.md` / `CHANNEL_SPEC.md`.

---

## File Structure for Phase 1

| File | Responsibility | Change |
|---|---|---|
| `laravel_artisan.py` | Artisan subprocess env & output parsing | Deduplicate existing `PATH` entries in `_env_with_path()` |
| `tests/test_laravel_artisan.py` | Artisan unit tests | Add explicit duplicate-in-`os.environ["PATH"]` regression test |
| `commands_session.py` | Session management commands | Fix `s._save_state()` -> `s._save_session()`; replace `DEFAULT_MODELS` with `backends.default_models_dict()` |
| `tests/test_session_tags.py` | Session tag tests | Exercise real `ClaudeCodeTagSessionCommand._done` via `tests.plugin_pkg.load` |
| `commands_ui.py` | Permission, undo & UI commands | Add `ClaudePermissionBatchCommand`; replace `DEFAULT_MODELS` with `backends.default_models_dict()` |
| `Default.sublime-keymap` | Package keybindings | Bind `b` (`claude_permission_batch`), `super+alt+c` (`claude_code_toggle`), and `super+z` (`claude_undo_message` outside input box) |
| `tests/test_batch_allow.py` | Batch Allow tests | Exercise real `ClaudePermissionBatchCommand` and `Default.sublime-keymap` entries |
| `mcp_server.py` | Sublime Unix socket MCP executor | Import `Path`; add `_unregister_notification` and `chatroom_*` helpers to `exec_globals` |
| `tool_router.py` | MCP call -> Python snippet router | Pass `_caller_view_id` cleanly in `chatroom_handler` instead of undefined `view.id()` |
| `bridge/main.py` | Claude/Kimi JSON-RPC bridge | Remove dead notification RPC branches; handle `set_permission_mode` |
| `claude_agent_sdk/__init__.py` | Persistent `claude` CLI wrapper | Add `set_permission_mode()` on `ClaudeSDKClient` |
| `tests/test_tool_router.py` | Router & MCP execution tests | Verify `unregister_notification` and `chatroom` routes execute against `MCPSocketServer._eval` |
| `memory.py` | Persistent memory storage & scoring | Write to `<cwd>/.claude/memory.json` when `cwd` is a project dir; add `record_memory_use()`; tighten auto-extraction regexes |
| `session_query.py` | Query orchestration | Call `record_memory_use(cwd, relevant)` so `use_count` persists |
| `tests/test_memory.py` (new) | Persistent memory unit tests | Cover project vs global path, `record_memory_use`, and tightened extraction |
| `commands_tools.py` | Model & marketplace commands | Replace `DEFAULT_MODELS` with `backends.default_models_dict()`; include all `backends.BACKENDS` in `ClaudeSetDefaultModelCommand` |
| `commands_context.py` | Context & git commands | Replace `DEFAULT_MODELS` with `backends.default_models_dict()` |
| `tests/test_model_resolution.py` | Model resolution & command list tests | Assert all `commands_*.py` share `backends.default_models_dict()` and `ClaudeSetDefaultModelCommand` lists all 5 backends |

---

### Task 1: Fix `PATH` Deduplication in `laravel_artisan.py`

**Files:**
- Modify: `laravel_artisan.py:34-42`
- Test: `tests/test_laravel_artisan.py:52-71`

- [x] **Step 1: Write the failing regression test**

Add `test_deduplicates_preexisting_duplicates_in_environ_path` to `PathTest` in `tests/test_laravel_artisan.py`:

```python
    def test_deduplicates_preexisting_duplicates_in_environ_path(self):
        old_path = os.environ.get("PATH", "")
        try:
            os.environ["PATH"] = "/usr/bin" + os.pathsep + "/bin" + os.pathsep + "/usr/bin"
            parts = [p for p in art._env_with_path()["PATH"].split(os.pathsep) if p]
            self.assertEqual(len(parts), len(set(parts)))
            self.assertEqual(parts[:2], ["/usr/bin", "/bin"])
        finally:
            os.environ["PATH"] = old_path
```

- [x] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests.test_laravel_artisan -v`
Expected: FAIL on `test_no_duplicate_entries` and `test_deduplicates_preexisting_duplicates_in_environ_path` with `AssertionError`.

- [x] **Step 3: Implement order-preserving deduplication in `laravel_artisan.py`**

Replace `_env_with_path` in `laravel_artisan.py:34-41`:

```python
def _env_with_path():
    env = dict(os.environ)
    raw_parts = env.get("PATH", "").split(os.pathsep)
    seen = set()
    parts = []
    for p in raw_parts:
        if p and p not in seen:
            seen.add(p)
            parts.append(p)
    for extra in _EXTRA_PATH:
        if extra and extra not in seen and os.path.isdir(extra):
            seen.add(extra)
            parts.append(extra)
    env["PATH"] = os.pathsep.join(parts)
    return env
```

- [x] **Step 4: Run test suite to verify it passes**

Run: `python3 -m unittest tests.test_laravel_artisan -v`
Expected: PASS (all tests in `test_laravel_artisan` green).

- [ ] **Step 5: Commit**

```bash
git add laravel_artisan.py tests/test_laravel_artisan.py
git commit -m "fix(laravel): deduplicate preexisting PATH entries in _env_with_path"
```

---

### Task 2: Fix `ClaudeCodeTagSessionCommand` Crash (`_save_state` -> `_save_session`)

**Files:**
- Modify: `commands_session.py:232-243`
- Test: `tests/test_session_tags.py`

- [x] **Step 1: Write the failing test against the real command class**

Append a real-module test class to `tests/test_session_tags.py`:

```python
from unittest.mock import MagicMock, patch
from tests.plugin_pkg import load


class TagSessionCommandRealTest(unittest.TestCase):
    """Exercise the real ClaudeCodeTagSessionCommand._done method."""

    def test_done_persists_via_save_session(self):
        cmds = load("commands_session")
        window = MagicMock()
        cmd = cmds.ClaudeCodeTagSessionCommand(window)

        fake_session = MagicMock(spec=["tags", "_update_status_bar", "_save_session"])
        fake_session.tags = []

        with patch.object(cmds, "get_active_session", return_value=fake_session):
            cmd._done("bugfix, refactor , ")

        self.assertEqual(fake_session.tags, ["bugfix", "refactor"])
        fake_session._update_status_bar.assert_called_once()
        fake_session._save_session.assert_called_once()
```

- [x] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests.test_session_tags -v`
Expected: FAIL with `AttributeError: Mock object has no attribute '_save_state'`.

- [x] **Step 3: Fix method call in `commands_session.py`**

Update `ClaudeCodeTagSessionCommand._done` in `commands_session.py:232-243`:

```python
    def _done(self, tags: str) -> None:
        s = get_active_session(self.window)
        if not s:
            return
        if tags.strip():
            s.tags = [t.strip() for t in tags.split(",") if t.strip()]
        else:
            s.tags = []
        s._update_status_bar()
        s._save_session()
        sublime.status_message(f"Tags: {', '.join(s.tags) if s.tags else 'none'}")
```

- [x] **Step 4: Run test to verify it passes**

Run: `python3 -m unittest tests.test_session_tags -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add commands_session.py tests/test_session_tags.py
git commit -m "fix(session): call _save_session instead of nonexistent _save_state on tag update"
```

---

### Task 3: Wire `[B] Batch Allow` Command and Missing Keybindings (`b`, `Cmd+Z`, `Cmd+Alt+C`)

**Files:**
- Modify: `commands_ui.py:356-364`
- Modify: `Default.sublime-keymap:83-101, 250-264`
- Test: `tests/test_batch_allow.py`

- [x] **Step 1: Write the failing test for `ClaudePermissionBatchCommand` and keymap bindings**

Add real command and keymap tests to `tests/test_batch_allow.py`:

```python
import json
import re
from unittest.mock import MagicMock, patch
from tests.plugin_pkg import ROOT, load


class BatchAllowWiringTest(unittest.TestCase):
    def test_batch_command_invokes_handle_permission_key_b(self):
        cmds_ui = load("commands_ui")
        self.assertTrue(hasattr(cmds_ui, "ClaudePermissionBatchCommand"))
        view = MagicMock()
        cmd = cmds_ui.ClaudePermissionBatchCommand(view)
        session = MagicMock()
        with patch.object(cmds_ui, "get_session_for_view", return_value=session):
            cmd.run(MagicMock())
        session.output.handle_permission_key.assert_called_once_with("b")

    def test_keymap_binds_b_toggle_and_undo_message(self):
        keymap_path = os.path.join(ROOT, "Default.sublime-keymap")
        with open(keymap_path, "r", encoding="utf-8") as f:
            raw = re.sub(r"^\s*//.*$", "", f.read(), flags=re.M)
        entries = json.loads(raw)
        commands = {e["command"]: e for e in entries}
        self.assertIn("claude_permission_batch", commands)
        self.assertEqual(commands["claude_permission_batch"]["keys"], ["b"])
        self.assertIn("claude_code_toggle", commands)
        self.assertEqual(commands["claude_code_toggle"]["keys"], ["super+alt+c"])
        self.assertIn("claude_undo_message", commands)
```

- [x] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests.test_batch_allow -v`
Expected: FAIL (`ClaudePermissionBatchCommand` missing in `commands_ui`).

- [x] **Step 3: Add `ClaudePermissionBatchCommand` and keybindings**

In `commands_ui.py` right after `ClaudePermissionAllowAllCommand` (`commands_ui.py:362`), add:

```python
class ClaudePermissionBatchCommand(sublime_plugin.TextCommand):
    """Handle B key - batch allow Write/Edit for current query."""
    def run(self, edit):
        s = get_session_for_view(self.view)
        if s:
            s.output.handle_permission_key("b")
```

In `Default.sublime-keymap`, add the `"b"` permission binding right after `"a"` (`Default.sublime-keymap:100`), plus `super+alt+c` (`claude_code_toggle`) and `super+z` (`claude_undo_message`, gated so typing inside the prompt input box retains normal text undo):

```json
    {
        "keys": [
            "b"
        ],
        "command": "claude_permission_batch",
        "context": [
            {
                "key": "setting.claude_output",
                "operator": "equal",
                "operand": true
            },
            {
                "key": "setting.claude_input_mode",
                "operator": "equal",
                "operand": false
            }
        ]
    },
    {
        "keys": [
            "super+alt+c"
        ],
        "command": "claude_code_toggle"
    },
    {
        "keys": [
            "super+z"
        ],
        "command": "claude_undo_message",
        "context": [
            {
                "key": "setting.claude_output",
                "operator": "equal",
                "operand": true
            },
            {
                "key": "setting.claude_input_mode",
                "operator": "equal",
                "operand": false
            }
        ]
    },
    {
        "keys": [
            "super+z"
        ],
        "command": "claude_undo_message",
        "context": [
            {
                "key": "setting.claude_output",
                "operator": "equal",
                "operand": true
            },
            {
                "key": "claude_outside_input_area",
                "operator": "equal",
                "operand": true
            }
        ]
    },
```

- [x] **Step 4: Run test to verify it passes**

Run: `python3 -m unittest tests.test_batch_allow -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add commands_ui.py Default.sublime-keymap tests/test_batch_allow.py
git commit -m "fix(ui): wire ClaudePermissionBatchCommand and missing keybindings"
```

---

### Task 4: Fix Missing MCP `exec_globals` Symbols & Bridge `set_permission_mode`

**Files:**
- Modify: `mcp_server.py:1-18, 295-355, 1485-1505`
- Modify: `tool_router.py:187-236`
- Modify: `bridge/main.py:166-200`
- Modify: `claude_agent_sdk/__init__.py:161-164`
- Test: `tests/test_tool_router.py`

- [x] **Step 1: Write failing tests for MCP `unregister_notification`, `chatroom`, and `set_permission_mode`**

Add to `tests/test_tool_router.py`:

```python
import asyncio
from unittest.mock import MagicMock, patch
from tests.plugin_pkg import load


class SublimeRouterEvalIntegrationTest(unittest.TestCase):
    def test_unregister_notification_resolves_in_mcp_eval(self):
        tr = load("tool_router")
        ms = load("mcp_server")
        router = tr.create_sublime_router()
        code = router.route("unregister_notification", {"notification_id": "ntf-123"})

        srv = ms.MCPSocketServer()
        with patch.object(srv, "_unregister_notification", return_value={"ok": True}) as mock_unreg:
            res = srv._eval(code, caller_view_id=42)
        mock_unreg.assert_called_once_with("ntf-123")
        self.assertEqual(res, {"ok": True})

    def test_chatroom_commands_resolve_in_mcp_eval_without_view_nameerror(self):
        tr = load("tool_router")
        ms = load("mcp_server")
        router = tr.create_sublime_router()
        code = router.route("chatroom", {"cmd": "join general"})

        srv = ms.MCPSocketServer()
        with patch.object(ms, "chatroom_join", return_value={"joined": "general"}) as mock_join:
            res = srv._eval(code, caller_view_id=77)
        mock_join.assert_called_once_with(77, "general")
        self.assertEqual(res, {"joined": "general"})
```

- [x] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests.test_tool_router -v`
Expected: FAIL (`AttributeError` / `NameError: name 'unregister_notification' is not defined` and `NameError: name 'view' is not defined`).

- [x] **Step 3: Wire missing globals in `mcp_server.py`, `tool_router.py`, `bridge/main.py`, and `claude_agent_sdk/__init__.py`**

1. In `mcp_server.py`, add `from pathlib import Path` at the top (`mcp_server.py:6`), add `_unregister_notification` on `MCPSocketServer` right after `_register_notification` (`mcp_server.py:1319`), and expose `unregister_notification`, `CALLER_VIEW_ID`, and `chatroom_*` inside `exec_globals` (`mcp_server.py:320-355`):

```python
    def _unregister_notification(self, notification_id: str) -> dict:
        """Cancel a registered notification via notalone2 daemon."""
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
```

And inside `MCPSocketServer._eval` (`exec_globals`):

```python
            "unregister_notification": self._unregister_notification,
            "chatroom_list": chatroom_list,
            "chatroom_rooms_for_session": chatroom_rooms_for_session,
            "chatroom_create": chatroom_create,
            "chatroom_join": chatroom_join,
            "chatroom_leave": chatroom_leave,
            "chatroom_post": chatroom_post,
            "chatroom_history": chatroom_history,
            "CALLER_VIEW_ID": caller_view_id,
```

2. In `tool_router.py:204-227`, replace `view.id()` with `CALLER_VIEW_ID`:

```python
        elif action == 'rooms':
            return "return chatroom_rooms_for_session(CALLER_VIEW_ID)"
        elif action == 'create':
            if len(parts) < 2:
                return "return {'error': 'Usage: create <room_id> [name]'}"
            room_id = parts[1]
            name = ' '.join(parts[2:]) if len(parts) > 2 else room_id
            return f"return chatroom_create(room_id={room_id!r}, name={name!r})"
        elif action == 'join':
            if len(parts) < 2:
                return "return {'error': 'Usage: join <room_id>'}"
            return f"return chatroom_join(CALLER_VIEW_ID, {parts[1]!r})"
        elif action == 'leave':
            if len(parts) < 2:
                return "return {'error': 'Usage: leave <room_id>'}"
            return f"return chatroom_leave(CALLER_VIEW_ID, {parts[1]!r})"
        elif action == 'post':
            if len(parts) < 3:
                return "return {'error': 'Usage: post <room_id> <message>'}"
            room_id = parts[1]
            content = ' '.join(parts[2:])
            return f"return chatroom_post(CALLER_VIEW_ID, {room_id!r}, {content!r})"
```

3. In `claude_agent_sdk/__init__.py:161-164`, add `set_permission_mode`:

```python
    async def set_model(self, model: str) -> None:
        self._model = model

    async def set_permission_mode(self, mode: str) -> None:
        self.options.permission_mode = mode
```

4. In `bridge/main.py:166-200`, remove the three deleted-method branches (`register_notification`, `list_notifications`, `discover_services` — now handled directly by `mcp_server.py`) and add `set_permission_mode`:

```python
            elif method == "signal_subsession_complete":
                result = await self.signal_subsession_complete(
                    subsession_id=None,
                    result_summary=params.get("result_summary")
                )
                send_result(id, result)
            elif method == "subsession_complete":
                subsession_id = params.get("subsession_id")
                if subsession_id:
                    await self.signal_subsession_complete(subsession_id)
            elif method == "set_permission_mode":
                mode = params.get("mode")
                if mode and self.options:
                    self.options.permission_mode = mode
                if mode and self.client and hasattr(self.client, "set_permission_mode"):
                    await self.client.set_permission_mode(mode)
                send_result(id, {"ok": True})
            elif method == "set_model":
```

- [x] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest tests.test_tool_router tests.test_bridge_imports -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add mcp_server.py tool_router.py bridge/main.py claude_agent_sdk/__init__.py tests/test_tool_router.py
git commit -m "fix(mcp,bridge): wire unregister_notification, chatroom globals, and set_permission_mode"
```

---

### Task 5: Fix Project-Scoped Persistent Memory & Tighten Auto-Extraction

**Files:**
- Modify: `memory.py:18-45, 93-110, 165-194`
- Modify: `session_query.py:11-12, 116-129`
- Create: `tests/test_memory.py`

- [x] **Step 1: Write the failing test suite `tests/test_memory.py`**

Create `tests/test_memory.py`:

```python
"""Tests for persistent memory storage, scoping, use_count, and extraction."""
import os
import tempfile
import unittest
from unittest.mock import patch

from tests.plugin_pkg import load

mem = load("memory")


class MemoryScopingAndPersistenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        self.proj = os.path.join(self.tmp.name, "project")
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(self.proj, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_memory_creates_project_memory_file_when_cwd_given(self):
        with patch.dict(os.environ, {"HOME": self.home}):
            ok = mem.add_memory(self.proj, "Use Pest for all feature tests", "conventions")
            self.assertTrue(ok)
            proj_file = os.path.join(self.proj, ".claude", "memory.json")
            global_file = os.path.join(self.home, ".claude", "memory.json")
            self.assertTrue(os.path.isfile(proj_file))
            self.assertFalse(os.path.isfile(global_file))

    def test_global_fallback_used_when_cwd_is_none(self):
        with patch.dict(os.environ, {"HOME": self.home}):
            ok = mem.add_memory(None, "Prefer concise diffs without comments", "preferences")
            self.assertTrue(ok)
            global_file = os.path.join(self.home, ".claude", "memory.json")
            self.assertTrue(os.path.isfile(global_file))
            items = mem.list_memories(self.proj)
            self.assertEqual(len(items), 1)

    def test_record_memory_use_persists_incremented_count(self):
        with patch.dict(os.environ, {"HOME": self.home}):
            mem.add_memory(self.proj, "Always run pint before committing PHP files", "conventions")
            relevant = mem.get_relevant_memories(self.proj, "commit php files pint")
            self.assertEqual(len(relevant), 1)
            mem.record_memory_use(self.proj, [m["id"] for m in relevant])
            reloaded = mem.list_memories(self.proj)
            self.assertEqual(reloaded[0]["use_count"], 2)

    def test_extract_memories_ignores_generic_prose(self):
        with patch.dict(os.environ, {"HOME": self.home}):
            prose = (
                "This class uses the repository pattern to query users.\n"
                "The current PHP version is 8.3 and the library is fast.\n"
                "The design of this module keeps routes separate.\n"
            )
            added = mem.extract_memories_from_response(prose, self.proj)
            self.assertEqual(added, 0)

    def test_extract_memories_captures_explicit_conventions(self):
        with patch.dict(os.environ, {"HOME": self.home}):
            directive = "From now on, always run vendor/bin/phpstan before finishing edits.\n"
            added = mem.extract_memories_from_response(directive, self.proj)
            self.assertEqual(added, 1)


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests.test_memory -v`
Expected: FAIL (`proj_file` does not exist because `add_memory` wrote to `global_file`; `record_memory_use` missing; generic prose falsely extracted).

- [x] **Step 3: Update `memory.py` and `session_query.py`**

Update path resolution, `record_memory_use`, and `extract_memories_from_response` in `memory.py`:

```python
def _is_scratch_cwd(cwd: Optional[str]) -> bool:
    if not cwd:
        return True
    scratch = os.path.normpath(os.path.expanduser("~/.claude/scratch"))
    return os.path.normpath(cwd) == scratch


def _get_memory_path(cwd: Optional[str], for_write: bool = False) -> str:
    """Get path to memory file: project first, then global fallback."""
    if cwd and os.path.isdir(cwd) and not _is_scratch_cwd(cwd):
        project_path = os.path.join(cwd, ".claude", MEMORY_FILE)
        if for_write or os.path.isfile(project_path):
            return project_path
    global_dir = os.path.expanduser("~/.claude")
    os.makedirs(global_dir, exist_ok=True)
    return os.path.join(global_dir, MEMORY_FILE)


def _load_memories(cwd: Optional[str], for_write: bool = False) -> List[Dict[str, Any]]:
    """Load memories from disk."""
    path = _get_memory_path(cwd, for_write=for_write)
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("memories", [])
    except Exception:
        return []


def _save_memories(cwd: Optional[str], memories: List[Dict[str, Any]]) -> None:
    """Save memories to disk, pruning if over limit."""
    path = _get_memory_path(cwd, for_write=True)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    memories.sort(key=lambda m: m.get("relevance_score", 0), reverse=True)
    memories = memories[:DEFAULT_MAX_MEMORIES]
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": "1.0", "memories": memories}, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print("[Claude] Memory save error: {}".format(e))
```

In `add_memory` and `delete_memory` in `memory.py`, load from `_load_memories(cwd, for_write=True)` when `os.path.isfile(_get_memory_path(cwd, for_write=True))` else `[]` for `add_memory` (so global memories don't get copied into a new project file), and add `record_memory_use`:

```python
def add_memory(cwd: Optional[str], fact: str, category: str = "note") -> bool:
    """Add a new memory."""
    if not fact or len(fact) < 5:
        return False
    memories = _load_memories(cwd, for_write=True)
    for mem in memories:
        if mem.get("fact", "").lower() == fact.lower():
            mem["use_count"] = mem.get("use_count", 0) + 1
            mem["last_used"] = time.time()
            _save_memories(cwd, memories)
            return True

    memories.append({
        "id": str(uuid.uuid4())[:8],
        "fact": fact,
        "category": category,
        "created": time.time(),
        "last_used": time.time(),
        "use_count": 1,
        "relevance_score": 0.5,
    })
    _save_memories(cwd, memories)
    return True


def delete_memory(cwd: Optional[str], memory_id: str) -> bool:
    """Delete a memory by ID from whichever file currently serves cwd."""
    path = _get_memory_path(cwd, for_write=False)
    if not os.path.isfile(path):
        return False
    memories = _load_memories(cwd, for_write=False)
    filtered = [m for m in memories if m.get("id") != memory_id]
    if len(filtered) < len(memories):
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"version": "1.0", "memories": filtered}, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            print("[Claude] Memory delete error: {}".format(e))
    return False


def record_memory_use(cwd: Optional[str], memory_ids: List[str]) -> None:
    """Persist incremented use_count and last_used for injected memories."""
    if not memory_ids:
        return
    id_set = set(memory_ids)
    path = _get_memory_path(cwd, for_write=False)
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        memories = data.get("memories", [])
        changed = False
        now = time.time()
        for mem in memories:
            if mem.get("id") in id_set:
                mem["use_count"] = mem.get("use_count", 0) + 1
                mem["last_used"] = now
                changed = True
        if changed:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"version": "1.0", "memories": memories}, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print("[Claude] Memory use update error: {}".format(e))
```

And tighten `extract_memories_from_response` in `memory.py`:

```python
def extract_memories_from_response(response: str, cwd: Optional[str]) -> int:
    """Auto-extract explicit convention/preference commitments from AI response."""
    patterns = [
        (r'\b(?:from now on|going forward)[,\s]+[^.\n]{10,180}[.\n]', "conventions"),
        (r'\b(?:i will remember to|noted:\s*|convention:\s*)[^.\n]{10,180}[.\n]', "preferences"),
    ]

    added = 0
    seen = set()
    for pattern, category in patterns:
        for match in re.finditer(pattern, response, re.IGNORECASE):
            fact = match.group().strip()
            if len(fact) > 15 and fact.lower() not in seen:
                seen.add(fact.lower())
                if add_memory(cwd, fact, category):
                    added += 1

    return added
```

In `session_query.py:11` and `116-129`, import `record_memory_use` and replace the in-memory loop:

```python
from .memory import (
    get_relevant_memories,
    format_memory_prompt,
    extract_memories_from_response,
    record_memory_use,
)
```

```python
        # --- Persistent Memory: inject relevant memories ---
        try:
            cwd = self._cwd() if hasattr(self, '_cwd') else None
            relevant = get_relevant_memories(cwd, prompt, max_memories=5, min_score=0.15)
            if relevant:
                memory_text = format_memory_prompt(relevant)
                prompt = memory_text + "\n\n" + prompt
                record_memory_use(cwd, [m.get("id") for m in relevant if m.get("id")])
        except Exception as e:
            print(f"[Claude] Memory injection error: {e}")
```

- [x] **Step 4: Run test suite to verify it passes**

Run: `python3 -m unittest tests.test_memory -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add memory.py session_query.py tests/test_memory.py
git commit -m "fix(memory): write project memories to .claude/memory.json and tighten extraction"
```

---

### Task 6: Deduplicate `DEFAULT_MODELS` & Complete Backend List in `ClaudeSetDefaultModelCommand`

**Files:**
- Modify: `commands_session.py:14-55`
- Modify: `commands_tools.py:13-54, 159-170`
- Modify: `commands_context.py:14-55`
- Modify: `commands_ui.py:14-55`
- Test: `tests/test_model_resolution.py`

- [x] **Step 1: Write the failing test in `tests/test_model_resolution.py`**

Append to `tests/test_model_resolution.py`:

```python
class CommandModelListsSyncTest(unittest.TestCase):
    """Every commands_*.py module must source DEFAULT_MODELS from backends.py."""

    def test_all_command_modules_match_backends_registry(self):
        backends_mod = load("backends")
        expected = backends_mod.default_models_dict()
        for mod_name in ("commands_core", "commands_session", "commands_tools",
                         "commands_context", "commands_ui"):
            mod = load(mod_name)
            self.assertEqual(
                mod.DEFAULT_MODELS, expected,
                "{}.DEFAULT_MODELS drifted from backends.BACKENDS".format(mod_name),
            )

    def test_set_default_model_lists_all_registered_backends(self):
        from unittest.mock import MagicMock
        backends_mod = load("backends")
        tools_mod = load("commands_tools")
        window = MagicMock()
        cmd = tools_mod.ClaudeSetDefaultModelCommand(window)
        cmd.run()
        shown_items = window.show_quick_panel.call_args[0][0]
        shown_labels = [item[0] for item in shown_items]
        expected_labels = [spec.label for spec in backends_mod.BACKENDS.values()]
        self.assertEqual(shown_labels, expected_labels)
```

- [x] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests.test_model_resolution -v`
Expected: FAIL (`commands_session.DEFAULT_MODELS drifted from backends.BACKENDS`).

- [x] **Step 3: Replace hardcoded `DEFAULT_MODELS` and hardcoded backend list**

In `commands_session.py`, `commands_tools.py`, `commands_context.py`, and `commands_ui.py`, replace the 40-line `DEFAULT_MODELS = { ... }` block with:

```python
from . import backends
DEFAULT_MODELS = backends.default_models_dict()
```

In `commands_tools.py:159-170`, update `ClaudeSetDefaultModelCommand.run` to pull all registered backends from `backends.BACKENDS`:

```python
class ClaudeSetDefaultModelCommand(sublime_plugin.WindowCommand):
    """Set default model per backend in settings."""
    def run(self) -> None:
        backend_keys = list(backends.BACKENDS.keys())
        items = [
            [backends.BACKENDS[b].label, "Set default model for {}".format(b)]
            for b in backend_keys
        ]

        def on_backend(idx):
            if idx < 0:
                return
            backend = backend_keys[idx]
```

- [x] **Step 4: Run the full test suite and Python 3.8 syntax check**

Run:
```bash
python3 -m unittest discover tests/
python3 -c 'import ast, glob; [ast.parse(open(f).read(), filename=f, feature_version=(3, 8)) for f in glob.glob("*.py") + glob.glob("terminal/*.py")]'
```
Expected: All ~787 tests PASS with 0 failures, and 0 syntax errors.

- [ ] **Step 5: Commit**

```bash
git add commands_session.py commands_tools.py commands_context.py commands_ui.py tests/test_model_resolution.py
git commit -m "refactor(models): source DEFAULT_MODELS from backends registry everywhere"
```
