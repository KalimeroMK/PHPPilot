"""Tests for Cmd+I Inline Edit preview, fence stripping, Accept, and Reject."""
import unittest

from tests.mock_sublime import Region
from tests.plugin_pkg import load


class FakeEditorView:
    def __init__(self, view_id, text):
        self._id = view_id
        self._text = text
        self._settings = {}
        self._regions = {}
        self.phantoms = []

    def id(self):
        return self._id

    def size(self):
        return len(self._text)

    def substr(self, reg):
        return self._text[reg.begin():reg.end()]

    def line(self, target):
        if isinstance(target, Region):
            s = self._text.rfind("\n", 0, target.begin()) + 1
            e = self._text.find("\n", target.end())
        else:
            s = self._text.rfind("\n", 0, target) + 1
            e = self._text.find("\n", target)
        if e == -1:
            e = len(self._text)
        return Region(s, e)

    def settings(self):
        return self._settings

    def add_regions(self, key, regions, scope="", icon="", flags=0):
        self._regions[key] = list(regions)

    def get_regions(self, key):
        return list(self._regions.get(key, []))

    def erase_regions(self, key):
        self._regions.pop(key, None)

    def run_command(self, cmd, args=None):
        if cmd == "claude_replace_region_internal" and args:
            s = int(args["start"])
            e = int(args["end"])
            txt = args["text"]
            self._text = self._text[:s] + txt + self._text[e:]


class InlineEditTest(unittest.TestCase):
    def test_strip_markdown_fences_handles_php_fences_and_trailing_newline(self):
        ie = load("inline_edit")
        raw = "```php\n    public function sum(int $a, int $b): int\n    {\n        return $a + $b;\n    }\n```\n"
        original = "    public function sum($a, $b) { return $a + $b; }"
        cleaned = ie.strip_markdown_fences(raw, original_text=original)
        self.assertEqual(
            cleaned,
            "    public function sum(int $a, int $b): int\n    {\n        return $a + $b;\n    }",
        )

    def test_strip_markdown_fences_realigns_indentation_when_model_drops_leading_spaces(self):
        ie = load("inline_edit")
        raw = "public function net(float $a): float\n{\n    return $a;\n}\n"
        original = "    public function net($a) { return $a; }"
        cleaned = ie.strip_markdown_fences(raw, original_text=original)
        self.assertEqual(
            cleaned,
            "    public function net(float $a): float\n    {\n        return $a;\n    }",
        )

    def test_apply_preview_and_accept_keeps_new_code_and_clears_pending_state(self):
        ie = load("inline_edit")
        initial = "<?php\nclass Calc {\n    public function double($x) { return $x * 2; }\n}\n"
        view = FakeEditorView(901, initial)
        line_reg = view.line(initial.index("public function double"))
        orig_slice = view.substr(line_reg)
        replacement = "    public function double(int $x): int\n    {\n        return $x * 2;\n    }"

        ie.apply_inline_edit_preview(
            view,
            line_reg.begin(),
            line_reg.end(),
            orig_slice,
            replacement,
            instruction="add strict types",
        )
        self.assertIn("double(int $x): int", view.substr(Region(0, view.size())))
        self.assertTrue(view.settings().get("claude_inline_edit_pending"))
        self.assertTrue(ie.has_pending_inline_edit(view))

        self.assertTrue(ie.accept_inline_edit(view))
        self.assertIn("double(int $x): int", view.substr(Region(0, view.size())))
        self.assertFalse(bool(view.settings().get("claude_inline_edit_pending")))
        self.assertFalse(ie.has_pending_inline_edit(view))
        self.assertEqual(view.get_regions("claude_inline_edit"), [])

    def test_apply_preview_and_reject_restores_exact_original_bytes(self):
        ie = load("inline_edit")
        initial = "<?php\nclass Calc {\n    public function double($x) { return $x * 2; }\n}\n"
        view = FakeEditorView(902, initial)
        line_reg = view.line(initial.index("public function double"))
        orig_slice = view.substr(line_reg)
        replacement = "    public function double(int $x): int { return $x * 999; }"

        ie.apply_inline_edit_preview(
            view,
            line_reg.begin(),
            line_reg.end(),
            orig_slice,
            replacement,
            instruction="change multiplier",
        )
        self.assertIn("999", view.substr(Region(0, view.size())))

        self.assertTrue(ie.reject_inline_edit(view))
        self.assertEqual(view.substr(Region(0, view.size())), initial)
        self.assertFalse(bool(view.settings().get("claude_inline_edit_pending")))
        self.assertFalse(ie.has_pending_inline_edit(view))

    def test_resolve_claude_bin_honors_claude_cli_path_setting(self):
        ie = load("inline_edit")
        self.assertEqual(
            ie._resolve_claude_bin({"claude_cli_path": "/custom/claude-bin"}),
            "/custom/claude-bin",
        )


if __name__ == "__main__":
    unittest.main()
