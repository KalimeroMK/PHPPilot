# Phase 4: Path Hygiene, Cross-Platform Keymaps & Documentation Sync Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate repo-polluting files (`.claude_codebase.db` in user projects, `.sessions.json` inside the package folder), isolate `/tmp` IPC/log files per user (`0700`), fix `Logger.warning`, unify all UI messages to English, add Linux/Windows keymaps and mousemaps, and bring `README.md`, `ROADMAP.md`, and `CHANNEL_SPEC.md` completely in line with the code.

**Architecture:** Three tasks: (1) path & runtime isolation across `constants.py`, `logger.py`, `codebase_search.py`, `session_env.py`, `mcp/server.py`, `bridge/main.py`, and `claude_agent_sdk/__init__.py` with seamless migration and atomic writes; (2) UI string unification and platform-specific Sublime keymap/mousemap JSON files validated by unit tests; (3) documentation synchronization and final full-suite verification.

**Tech Stack:** Python stdlib (`hashlib`, `os.replace`, `shutil`, `tempfile`), Sublime Text resource conventions, `unittest`.

---

### Task 1: Runtime Directory (`0700`), Externalized Codebase Index, Atomic `sessions.json` & `Logger.warning`

**Files:**
- Modify: `constants.py`
- Modify: `logger.py`
- Modify: `mcp/server.py`
- Modify: `bridge/main.py`
- Modify: `claude_agent_sdk/__init__.py`
- Modify: `codebase_search.py`
- Modify: `session_env.py`
- Create: `tests/test_path_hygiene.py`

- [x] **Step 1: Write failing tests in `tests/test_path_hygiene.py`**
- [x] **Step 2: Run `python3 -m unittest tests.test_path_hygiene -v` and confirm failure**
- [x] **Step 3: Implement `RUNTIME_DIR`, `Logger.warning`, `~/.claude/codebase_index/` DB storage with legacy migration, and `~/.claude-sublime/sessions.json` with legacy migration + atomic writes**
- [x] **Step 4: Run `python3 -m unittest tests.test_path_hygiene tests.test_constants tests.test_codebase_search tests.test_logger -v` and confirm pass**

---

### Task 2: UI Language Unification & Cross-Platform Keymaps / Mousemaps

**Files:**
- Modify: `commands_context.py`
- Modify: `listeners.py`
- Modify: `commands_tools.py`
- Create: `Default (Linux).sublime-keymap`
- Create: `Default (Windows).sublime-keymap`
- Create: `Default (Linux).sublime-mousemap`
- Create: `Default (Windows).sublime-mousemap`
- Modify: `tests/test_path_hygiene.py`

- [x] **Step 1: Write failing tests asserting zero Cyrillic strings in `.py` source files and valid Linux/Windows keymap & mousemap JSON bindings**
- [x] **Step 2: Run `python3 -m unittest tests.test_path_hygiene -v` and confirm failure**
- [x] **Step 3: Translate remaining Macedonian strings to English and add Linux/Windows keymap & mousemap files**
- [x] **Step 4: Run tests and confirm pass**

---

### Task 3: Sync `README.md`, `ROADMAP.md`, and `CHANNEL_SPEC.md` & Run Final Verification

**Files:**
- Modify: `ROADMAP.md`
- Modify: `CHANNEL_SPEC.md`
- Modify: `README.md`

- [x] **Step 1: Update `ROADMAP.md` and `CHANNEL_SPEC.md` to reflect implemented streaming and channel mode**
- [x] **Step 2: Update `README.md` directory tree, paths, OpenAI/Ollama capabilities, keybindings, and test count**
- [x] **Step 3: Run full `unittest` suite, Python 3.8 syntax check across root and `terminal/`, and `git status` verification**
