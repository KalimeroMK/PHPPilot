# Phase 3: OpenAI / Ollama Bridge Parity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring `bridge/openai_main.py` (Ollama + OpenAI-compatible servers) to security and feature parity with the Claude bridge: proper TLS verification, tool permission prompts + Bash guardrails, real token streaming (`text_delta`), multimodal image support, and persistent JSONL session transcripts for `resume` / `wake` / recap.

**Architecture:** Three incremental TDD tasks on `bridge/openai_main.py` (plus a 4-line fallback in `session_state.py:find_jsonl_path` and setting documentation in `ClaudeCode.sublime-settings`), preserving `_filter_tools` and `extract_text_tool_calls` contracts tested by `test_filter_tools.py` and `test_tool_call_recovery.py`.

**Tech Stack:** Python 3.10+ `asyncio`, `urllib.request`, `ssl`, `permissions.py` shared pattern matcher, `unittest`.

---

### Task 1: TLS Verification by Default, Tool Deduplication & Single `shutdown` Response

**Files:**
- Modify: `bridge/openai_main.py`
- Modify: `ClaudeCode.sublime-settings`
- Create: `tests/test_openai_bridge.py`

- [x] **Step 1: Write failing tests for `_make_ctx(verify_ssl=True/False)`, deduplicated `OLLAMA_TOOLS is OPENAI_TOOLS`, and single `send_result` on `shutdown`**
- [x] **Step 2: Run `python3 -m unittest tests.test_openai_bridge -v` and confirm failure**
- [x] **Step 3: Implement `_make_ctx(verify_ssl)`, alias `OLLAMA_TOOLS = OPENAI_TOOLS`, and split `_cancel_active_query()` out of `interrupt()`**
- [x] **Step 4: Run `python3 -m unittest tests.test_openai_bridge -v` and confirm pass**

---

### Task 2: Interactive Permission Prompts & Bash Guardrails in `openai_main.py`

**Files:**
- Modify: `bridge/openai_main.py`
- Modify: `tests/test_openai_bridge.py`

- [x] **Step 1: Write failing tests for Bash guardrail blocking (`rm -rf /`, `blocked_commands`), `acceptEdits` prompting on `Bash` while auto-allowing `Edit`, `default` prompting on `Write`, and `set_permission_mode`**
- [x] **Step 2: Run `python3 -m unittest tests.test_openai_bridge -v` and confirm failure**
- [x] **Step 3: Implement `_validate_bash_command`, `_authorize_tool`, `permission_response`, `cancel_pending`, and `set_permission_mode` in `openai_main.py`**
- [x] **Step 4: Run `python3 -m unittest tests.test_openai_bridge -v` and confirm pass**

---

### Task 3: Streaming (`text_delta`), Multimodal Images & Persistent Resume Transcripts

**Files:**
- Modify: `bridge/openai_main.py`
- Modify: `session_state.py:225-244`
- Modify: `tests/test_openai_bridge.py`

- [x] **Step 1: Write failing tests for Ollama NDJSON streaming (with usage + `<tool_call>` suppression), OpenAI SSE streaming (with chunked tool_calls), multimodal `images`, and JSONL session persistence across `resume` + `StateManager.recap()`**
- [x] **Step 2: Run `python3 -m unittest tests.test_openai_bridge -v` and confirm failure**
- [x] **Step 3: Implement streaming HTTP reader, image message formatting, and `~/.claude/openai_sessions/<session_id>.jsonl` persistence**
- [x] **Step 4: Run full test suite and Python 3.8 syntax check**
