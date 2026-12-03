"""Tests for clickable file:line paths (project-relative, shortened, bare) and tool folding."""
import os
import tempfile
import unittest
from unittest.mock import MagicMock

from tests.mock_sublime import Region
from tests.plugin_pkg import load


class ClickableLinksAndFoldTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "app", "Modules", "Core", "Repositories"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "app", "Modules", "Core", "Enums"), exist_ok=True)
        self.repo_file = os.path.join(self.root, "app", "Modules", "Core", "Repositories", "EloquentRepository.php")
        self.enum_file = os.path.join(self.root, "app", "Modules", "Core", "Enums", "HttpStatusCode.php")
        with open(self.repo_file, "w") as f:
            f.write("<?php\n" * 60)
        with open(self.enum_file, "w") as f:
            f.write("<?php\n" * 20)

    def tearDown(self):
        self.tmp.cleanup()

    def test_resolves_project_relative_backtick_file_line_and_col(self):
        cmds_ui = load("commands_ui")
        line = "See (`app/Modules/Core/Repositories/EloquentRepository.php:48:5`) for details."
        col = line.index("EloquentRepository")
        target = cmds_ui.resolve_target_at_column(line, col, [self.root])
        self.assertEqual(target, {
            "kind": "file",
            "path": self.repo_file,
            "line": 48,
            "col": 5,
        })

    def test_resolves_shortened_ellipsis_path_from_tool_header(self):
        cmds_ui = load("commands_ui")
        line = "  ● Read 🐘 .../Enums/HttpStatusCode.php → 48 lines"
        col = line.index("HttpStatusCode")
        target = cmds_ui.resolve_target_at_column(line, col, [self.root])
        self.assertEqual(target["kind"], "file")
        self.assertEqual(target["path"], self.enum_file)

    def test_resolves_hash_line_anchor(self):
        cmds_ui = load("commands_ui")
        line = "Check `EloquentRepository.php#L35` in Repositories."
        col = line.index("EloquentRepository")
        target = cmds_ui.resolve_target_at_column(line, col, [self.root])
        self.assertEqual(target["kind"], "file")
        self.assertEqual(target["path"], self.repo_file)
        self.assertEqual(target["line"], 35)

    def test_toggle_tool_fold_folds_and_unfolds_indented_body(self):
        cmds_ui = load("commands_ui")
        sample = (
            "◎ Run tests ▶\n"
            "  ● ⚡ Bash: phpunit\n"
            "    ┌─\n"
            "    │ OK (12 tests)\n"
            "    └─\n"
            "All tests passed.\n"
        )

        class FakeView:
            def __init__(self, text):
                self._text = text
                self.folded = []

            def size(self):
                return len(self._text)

            def substr(self, reg):
                return self._text[reg.begin():reg.end()]

            def line(self, pt):
                s = self._text.rfind("\n", 0, pt) + 1
                e = self._text.find("\n", pt)
                if e == -1:
                    e = len(self._text)
                return Region(s, e)

            def fold(self, reg):
                if reg in self.folded:
                    return False
                self.folded.append(reg)
                return True

            def unfold(self, reg):
                if reg in self.folded:
                    self.folded.remove(reg)
                    return [reg]
                return []

        view = FakeView(sample)
        header_pt = sample.index("● ⚡ Bash")
        self.assertTrue(cmds_ui.toggle_tool_fold_at_point(view, header_pt))
        self.assertEqual(len(view.folded), 1)
        folded_text = view.substr(view.folded[0])
        self.assertIn("OK (12 tests)", folded_text)
        self.assertNotIn("All tests passed", folded_text)

        # Second click unfolds
        self.assertTrue(cmds_ui.toggle_tool_fold_at_point(view, header_pt))
        self.assertEqual(len(view.folded), 0)

    def test_toggle_tool_fold_handles_two_space_mcp_json_body(self):
        cmds_ui = load("commands_ui")
        sample = (
            "◎ Explain findOrFail ▶\n"
            "  ●  mcp__sublime__get_symbols → {\n"
            "  \"summary\": \"2 matches\"\n"
            "  }\n"
            "  ●  mcp__sublime__read_view → {\n"
            "  \"content\": \"<?php\"\n"
            "  }\n"
            "It returns Model.\n"
        )

        class FakeView:
            def __init__(self, text):
                self._text = text
                self.folded = []

            def size(self):
                return len(self._text)

            def substr(self, reg):
                return self._text[reg.begin():reg.end()]

            def line(self, pt):
                s = self._text.rfind("\n", 0, pt) + 1
                e = self._text.find("\n", pt)
                return Region(s, len(self._text) if e == -1 else e)

            def fold(self, reg):
                if reg in self.folded:
                    return False
                self.folded.append(reg)
                return True

            def unfold(self, reg):
                if reg in self.folded:
                    self.folded.remove(reg)
                    return [reg]
                return []

        view = FakeView(sample)
        pt = sample.index("mcp__sublime__get_symbols")
        self.assertTrue(cmds_ui.toggle_tool_fold_at_point(view, pt))
        self.assertEqual(len(view.folded), 1)
        folded_text = view.substr(view.folded[0])
        self.assertIn('"summary"', folded_text)
        self.assertNotIn("mcp__sublime__read_view", folded_text)


if __name__ == "__main__":
    unittest.main()
