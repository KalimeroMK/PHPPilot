# Phase 2: SDK Control Protocol & Non-Blocking Runtime Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore end-to-end tool permissions (`can_use_tool`), live `set_model`/`set_permission_mode`/graceful `interrupt`, `sandbox`, and `tools_enabled` in `claude_agent_sdk`, and eliminate main-thread / single-connection stalls in `MCPSocketServer`, `Voice Input`, and `Attach File`.

**Architecture:** Three focused tasks: (1) implement the official Claude Code `stream-json` bidirectional control protocol (`control_request`, `control_response`, `control_cancel_request`, `--permission-prompt-tool stdio`, `--settings`, `--tools`) inside `claude_agent_sdk/__init__.py` and wire `tools_enabled` from `bridge/main.py`; (2) frame Unix socket reads until `\n` and dispatch each client socket on a daemon thread in `mcp_server.py`; (3) run Whisper HTTP transcription and macOS `osascript` file selection on background worker threads, marshalling Sublime UI mutations through `sublime.set_timeout`.

**Tech Stack:** Python `asyncio` subprocess stdio (`claude_agent_sdk`), `socket` + `threading` (`mcp_server.py`), `unittest` + `tests/plugin_pkg.py`.

---

### Task 1: Bidirectional Control Protocol in `claude_agent_sdk/__init__.py`

**Files:**
- Modify: `claude_agent_sdk/__init__.py`
- Modify: `bridge/main.py:287-305`
- Create: `tests/test_claude_sdk_control.py`

- [x] **Step 1: Write failing tests for CLI flags, incoming `can_use_tool`, `control_cancel_request`, and outgoing `set_model` / `set_permission_mode` / `interrupt`**
- [x] **Step 2: Run `python3 -m unittest tests.test_claude_sdk_control -v` and confirm failure**
- [x] **Step 3: Implement control protocol and CLI flags in `claude_agent_sdk/__init__.py` and pass `tools_enabled` in `bridge/main.py`**
- [x] **Step 4: Run `python3 -m unittest tests.test_claude_sdk_control -v` and confirm pass**

---

### Task 2: Multi-Threaded `MCPSocketServer` & Newline-Framed Reads

**Files:**
- Modify: `mcp_server.py:130-155`
- Create: `tests/test_mcp_server_concurrency.py`

- [x] **Step 1: Write failing tests for >64KB multi-chunk request framing and concurrent connection handling while one call blocks**
- [x] **Step 2: Run `python3 -m unittest tests.test_mcp_server_concurrency -v` and confirm failure**
- [x] **Step 3: Add `_recv_line(conn)` helper and spawn daemon thread per accepted connection in `MCPSocketServer._run`**
- [x] **Step 4: Run `python3 -m unittest tests.test_mcp_server_concurrency -v` and confirm pass**

---

### Task 3: Off-Main-Thread Whisper Upload & macOS File Picker

**Files:**
- Modify: `commands_voice.py:40-142`
- Modify: `commands_context.py:158-186`
- Modify: `tests/test_voice_input.py`
- Modify: `tests/test_attach_commands.py`

- [x] **Step 1: Write failing tests for off-main-thread transcription, `Cmd+Shift+R` status message, and non-blocking `osascript` cancel (`-128`) handling**
- [x] **Step 2: Run `python3 -m unittest tests.test_voice_input tests.test_attach_commands -v` and confirm failure**
- [x] **Step 3: Move Whisper HTTP upload and `osascript` subprocess to worker threads with `sublime.set_timeout` UI callbacks**
- [x] **Step 4: Run full test suite and Python 3.8 syntax check**
