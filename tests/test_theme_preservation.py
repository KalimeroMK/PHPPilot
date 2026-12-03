"""Tests ensuring AI output and terminal views preserve the user's active color scheme."""
import unittest

from tests.plugin_pkg import load


class FakeSettings:
    def __init__(self, initial=None):
        self.data = dict(initial or {})

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    def erase(self, key):
        self.data.pop(key, None)

    def has(self, key):
        return key in self.data

    def add_on_change(self, tag, cb):
        pass


class FakeView:
    def __init__(self, vid=1):
        self._id = vid
        self._settings = FakeSettings()
        self._sel = []
        self.syntax = None

    def id(self):
        return self._id

    def is_valid(self):
        return True

    def settings(self):
        return self._settings

    def set_name(self, name):
        self._name = name

    def set_scratch(self, val):
        pass

    def set_read_only(self, val):
        pass

    def assign_syntax(self, syntax):
        self.syntax = syntax

    def sel(self):
        class Sel:
            def clear(self_s):
                self._sel.clear()

            def add(self_s, reg):
                self._sel.append(reg)

        return Sel()


class FakeWindow:
    def __init__(self):
        self._view = FakeView(42)

    def new_file(self):
        return self._view

    def num_groups(self):
        return 2

    def set_view_index(self, view, group, idx):
        pass

    def focus_group(self, group):
        pass

    def focus_view(self, view):
        pass


class ThemePreservationTest(unittest.TestCase):
    def test_output_view_does_not_override_user_color_scheme_by_default(self):
        import sublime
        orig_load = sublime.load_settings
        try:
            sublime.load_settings = lambda name: FakeSettings({})
            output_mod = load("output")
            win = FakeWindow()
            ov = output_mod.OutputView(win)
            ov.show(focus=False)
            self.assertIsNone(
                win._view.settings().get("color_scheme"),
                "OutputView must inherit the user's global color_scheme instead of forcing Ayu Mirage",
            )
        finally:
            sublime.load_settings = orig_load

    def test_backends_do_not_force_custom_hidden_tmtheme(self):
        backends = load("backends")
        for name, spec in backends.BACKENDS.items():
            self.assertEqual(
                spec.theme,
                "",
                "Backend '{}' forced color_scheme {!r}, causing Adaptive theme flicker".format(name, spec.theme),
            )


if __name__ == "__main__":
    unittest.main()
