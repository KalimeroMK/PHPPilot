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

    def test_global_fallback_used_when_cwd_is_none_and_delete_respects_source(self):
        with patch.dict(os.environ, {"HOME": self.home}):
            ok = mem.add_memory(None, "Prefer concise diffs without comments", "preferences")
            self.assertTrue(ok)
            global_file = os.path.join(self.home, ".claude", "memory.json")
            proj_file = os.path.join(self.proj, ".claude", "memory.json")
            self.assertTrue(os.path.isfile(global_file))
            items = mem.list_memories(self.proj)
            self.assertEqual(len(items), 1)
            deleted = mem.delete_memory(self.proj, items[0]["id"])
            self.assertTrue(deleted)
            self.assertEqual(mem.list_memories(self.proj), [])
            self.assertFalse(os.path.isfile(proj_file))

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
