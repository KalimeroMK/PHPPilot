"""Tests for menu integrity, command visibility gating, and session restart backend preservation."""
import json
import os
import re
import unittest

from tests.plugin_pkg import ROOT, load


class FakeViewSettings(dict):
    def set(self, k, v):
        self[k] = v


class FakeMenuView:
    def __init__(self, fname="", claude_output=False, claude_terminal=False):
        self._fname = fname
        self._settings = FakeViewSettings()
        if claude_output:
            self._settings["claude_output"] = True
        if claude_terminal:
            self._settings["claude_terminal"] = True

    def file_name(self):
        return self._fname

    def name(self):
        return ""

    def is_scratch(self):
        return False

    def settings(self):
        return self._settings


class FakeMenuWindow:
    def __init__(self, active_view):
        self._av = active_view

    def active_view(self):
        return self._av

    def folders(self):
        return ["/proj"]


class MenusAndVisibilityTest(unittest.TestCase):
    def test_no_duplicate_preferences_sublime_menu_file(self):
        self.assertFalse(
            os.path.exists(os.path.join(ROOT, "Preferences.sublime-menu")),
            "Preferences.sublime-menu duplicates Main.sublime-menu Package Settings",
        )

    def test_main_menu_uses_cross_platform_edit_settings_not_osx_hardcode(self):
        with open(os.path.join(ROOT, "Main.sublime-menu"), encoding="utf-8") as f:
            raw = f.read()
        self.assertNotIn("Default (OSX).sublime-keymap", raw)
        parsed = json.loads(re.sub(r"(?m)^\s*//.*$", "", raw))
        self.assertGreaterEqual(len(parsed), 2)

    def test_php_commands_hide_on_non_php_and_ai_views_and_show_on_php(self):
        dev = load("commands_dev")
        fmt = load("php_formatter")
        repl = load("php_repl")
        ie = load("inline_edit")
        core_cmds = load("commands_core")

        def txt(cls, v):
            inst = cls.__new__(cls)
            inst.view = v
            return inst

        php_v = FakeMenuView("/proj/app/Order.php")
        js_v = FakeMenuView("/proj/resources/app.js")
        ai_v = FakeMenuView("", claude_output=True)

        # TextCommands on PHP vs JS vs AI chat
        self.assertTrue(txt(dev.ClaudeRunPhpTestAtCursorCommand, php_v).is_visible())
        self.assertFalse(txt(dev.ClaudeRunPhpTestAtCursorCommand, js_v).is_visible())
        self.assertFalse(txt(dev.ClaudeRunPhpTestAtCursorCommand, ai_v).is_visible())

        self.assertTrue(txt(fmt.ClaudeFormatPhpFileCommand, php_v).is_visible())
        self.assertFalse(txt(fmt.ClaudeFormatPhpFileCommand, js_v).is_visible())

        self.assertTrue(txt(repl.ClaudeRunPhpInAppCommand, php_v).is_visible())
        self.assertFalse(txt(repl.ClaudeRunPhpInAppCommand, js_v).is_visible())
        self.assertFalse(txt(repl.ClaudeRunPhpInAppCommand, ai_v).is_visible())

        # General editor commands show on PHP & JS, hide on AI chat
        self.assertTrue(txt(ie.ClaudeInlineEditCommand, js_v).is_visible())
        self.assertFalse(txt(ie.ClaudeInlineEditCommand, ai_v).is_visible())
        self.assertTrue(txt(core_cmds.ClaudeCodeQuerySelectionCommand, js_v).is_visible())
        self.assertFalse(txt(core_cmds.ClaudeCodeQuerySelectionCommand, ai_v).is_visible())

        # WindowCommands for PHP hide on JS & AI chat, show on PHP
        win_php = FakeMenuWindow(php_v)
        win_js = FakeMenuWindow(js_v)
        win_ai = FakeMenuWindow(ai_v)

        for cls in (dev.ClaudeJumpSourceTestCommand, dev.ClaudeGeneratePhpTestCommand):
            c_php = cls()
            c_php.window = win_php
            self.assertTrue(c_php.is_visible())

            c_js = cls()
            c_js.window = win_js
            self.assertFalse(c_js.is_visible())

            c_ai = cls()
            c_ai.window = win_ai
            self.assertFalse(c_ai.is_visible())


if __name__ == "__main__":
    unittest.main()
