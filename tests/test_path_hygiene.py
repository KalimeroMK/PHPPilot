"""Tests for path hygiene, runtime dir permissions, atomic sessions, and logger.warning."""
import json
import os
import stat
import tempfile
import unittest
from unittest.mock import patch

from tests.plugin_pkg import ROOT, load


class PathHygieneAndRuntimeTest(unittest.TestCase):
    def test_runtime_dir_is_private_per_user_under_tmp(self):
        constants = load("constants")
        self.assertTrue(hasattr(constants, "RUNTIME_DIR"))
        self.assertTrue(constants.MCP_SOCKET_PATH.startswith(constants.RUNTIME_DIR + "/"))
        self.assertTrue(constants.BRIDGE_LOG_PATH.startswith(constants.RUNTIME_DIR + "/"))
        self.assertTrue(os.path.isdir(constants.RUNTIME_DIR))
        if hasattr(os, "getuid"):
            mode = stat.S_IMODE(os.stat(constants.RUNTIME_DIR).st_mode)
            self.assertEqual(mode, 0o700)

    def test_logger_and_context_logger_support_warning(self):
        logger_mod = load("logger")
        with tempfile.NamedTemporaryFile(mode="r+", delete=False) as f:
            log_path = f.name
        try:
            lg = logger_mod.Logger(log_path)
            lg.warning("bad json")
            ctx = logger_mod.ContextLogger(lg, "init")
            ctx.warning("fallback used")
            with open(log_path, "r") as f:
                text = f.read()
            self.assertIn("WARN: bad json", text)
            self.assertIn("WARN: [init] fallback used", text)
        finally:
            if os.path.exists(log_path):
                os.remove(log_path)

    def test_codebase_search_stores_db_outside_project_root_and_migrates_legacy(self):
        cs_mod = load("codebase_search")
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.join(tmp, "home")
            proj = os.path.join(tmp, "repo")
            os.makedirs(home)
            os.makedirs(proj)

            with patch.dict(os.environ, {"HOME": home}):
                search = cs_mod.CodebaseSearch(proj)
                self.assertFalse(search.db_path.startswith(proj))
                self.assertFalse(os.path.exists(os.path.join(proj, ".claude_codebase.db")))
                self.assertTrue(os.path.exists(search.db_path))

            # Verify legacy .claude_codebase.db in a project root is migrated away
            proj2 = os.path.join(tmp, "legacy_repo")
            os.makedirs(proj2)
            legacy_db = os.path.join(proj2, ".claude_codebase.db")
            import sqlite3
            with sqlite3.connect(legacy_db) as conn:
                conn.execute("CREATE TABLE files (path TEXT PRIMARY KEY, content TEXT, mtime REAL, size INTEGER)")
                conn.execute("INSERT INTO files VALUES ('a.py', 'x', 1.0, 1)")

            with patch.dict(os.environ, {"HOME": home}):
                search2 = cs_mod.CodebaseSearch(proj2)
                self.assertFalse(os.path.exists(legacy_db))
                self.assertTrue(os.path.exists(search2.db_path))
                with sqlite3.connect(search2.db_path) as conn:
                    rows = conn.execute("SELECT path FROM files").fetchall()
                self.assertEqual(rows, [("a.py",)])

    def test_sessions_saved_outside_package_root_atomically_with_legacy_migration(self):
        env_mod = load("session_env")
        with tempfile.TemporaryDirectory() as tmp:
            user_dir = os.path.join(tmp, ".claude-sublime")
            legacy_file = os.path.join(tmp, "pkg_sessions.json")
            new_file = os.path.join(user_dir, "sessions.json")

            with open(legacy_file, "w") as f:
                json.dump([{"session_id": "legacy-1", "name": "Old"}], f)

            with patch.object(env_mod, "SESSIONS_FILE", new_file), \
                 patch.object(env_mod, "_LEGACY_SESSIONS_FILE", legacy_file, create=True):
                loaded = env_mod.load_saved_sessions(force_reload=True)
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0]["session_id"], "legacy-1")
                self.assertTrue(os.path.isfile(new_file))

                env_mod.save_sessions([{"session_id": "new-2", "name": "Fresh"}])
                reloaded = env_mod.load_saved_sessions(force_reload=True)
                self.assertEqual(reloaded[0]["session_id"], "new-2")

        # Default SESSIONS_FILE must NOT live inside the package source tree
        self.assertFalse(
            os.path.abspath(env_mod.SESSIONS_FILE).startswith(os.path.abspath(ROOT) + os.sep)
        )


class UIAndCrossPlatformBindingsTest(unittest.TestCase):
    def test_no_cyrillic_ui_strings_remain_in_plugin_python_sources(self):
        import glob
        import re
        cyrillic_re = re.compile(r"[\u0400-\u04FF]")
        offending = []
        for pattern in ("*.py", "bridge/*.py", "mcp/*.py", "terminal/*.py"):
            for path in sorted(glob.glob(os.path.join(ROOT, pattern))):
                with open(path, "r", encoding="utf-8") as f:
                    for lineno, line in enumerate(f, 1):
                        if cyrillic_re.search(line):
                            offending.append("{}:{}".format(os.path.relpath(path, ROOT), lineno))
        self.assertEqual(offending, [])

    def test_linux_and_windows_keymaps_and_mousemaps_are_valid_json(self):
        import re
        for fname in (
            "Default (Linux).sublime-keymap",
            "Default (Windows).sublime-keymap",
            "Default (Linux).sublime-mousemap",
            "Default (Windows).sublime-mousemap",
        ):
            full = os.path.join(ROOT, fname)
            self.assertTrue(os.path.isfile(full), "Missing {}".format(fname))
            with open(full, "r", encoding="utf-8") as f:
                raw = re.sub(r"^\s*//.*$", "", f.read(), flags=re.M)
            parsed = json.loads(raw)
            self.assertIsInstance(parsed, list)
            self.assertGreater(len(parsed), 0)
            if fname.endswith(".sublime-keymap"):
                cmds = {e["command"] for e in parsed}
                self.assertIn("claude_code_toggle", cmds)
                self.assertIn("claude_undo_message", cmds)
                self.assertIn("claude_attach_file", cmds)
            else:
                cmds = {e["command"] for e in parsed}
                self.assertIn("claude_goto_definition", cmds)
                self.assertIn("claude_open_link", cmds)


if __name__ == "__main__":
    unittest.main()
