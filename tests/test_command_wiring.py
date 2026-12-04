"""Every command the UI names has to exist.

Sublime registers command classes by scanning each top-level .py in the
package, so a typo in a palette caption or a menu entry is invisible until
someone clicks it and nothing happens. This walks the same ground: import
every top-level module, collect what Sublime would register, then check every
command referenced from the palette, the menus and the keymaps against it.
"""
import json
import os
import re
import unittest

from tests.plugin_pkg import load

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Commands owned by Sublime itself or by another package we drive on purpose.
EXTERNAL_COMMANDS = {
    "install_package_control",   # Package Control bootstrap
    "install_packages",          # Package Control
    "debugger",                  # the Debugger package, see php_debug.py
    "open_file",
    "edit_settings",
    "prefs_color_scheme",
    "noop",
}

# Third-party modules that only exist inside Sublime (see dependencies.json).
SUBLIME_ONLY_DEPENDENCIES = ("pyte", "ptyprocess", "wcwidth")


def _snake(class_name):
    name = re.sub(r"(?<!^)(?=[A-Z])", "_", class_name).lower()
    return name[:-len("_command")] if name.endswith("_command") else name


def _registered_commands():
    """(names Sublime would register, modules skipped for a missing dependency)."""
    registered = {}
    skipped = []
    for filename in sorted(os.listdir(ROOT)):
        if not filename.endswith(".py"):
            continue
        module_name = filename[:-3]
        try:
            module = load(module_name)
        except ImportError as e:
            if any(dep in str(e) for dep in SUBLIME_ONLY_DEPENDENCIES):
                skipped.append(module_name)
                continue
            raise
        # __all__ is honoured by load_module; claude_code.py relies on that.
        exported = getattr(module, "__all__", None)
        for attr, obj in vars(module).items():
            if exported is not None and attr not in exported:
                continue
            if isinstance(obj, type) and attr.endswith("Command"):
                registered.setdefault(_snake(attr), set()).add(module_name)
    return registered, skipped


def _commands_in(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        data = json.load(f)
    found = set()

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("command"), str):
                found.add(node["command"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return found


def _commands_in_keymap(path):
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        return set()
    with open(full, encoding="utf-8") as f:
        return set(re.findall(r'"command"\s*:\s*"([a-z_0-9]+)"', f.read()))


class CommandWiringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registered, cls.skipped = _registered_commands()

    def test_the_package_registers_commands_at_all(self):
        self.assertGreater(len(self.registered), 80)

    def _check(self, source, commands):
        unresolved = sorted(
            c for c in commands
            if c not in EXTERNAL_COMMANDS and c not in self.registered
            # a module we could not import here cannot be checked
            and not (self.skipped and c.startswith("claude_terminal"))
        )
        self.assertEqual(unresolved, [], "{} names commands that do not exist".format(source))

    def test_palette_entries_resolve(self):
        self._check("Default.sublime-commands", _commands_in("Default.sublime-commands"))

    def test_main_menu_entries_resolve(self):
        self._check("Main.sublime-menu", _commands_in("Main.sublime-menu"))

    def test_context_menu_entries_resolve(self):
        self._check("Context.sublime-menu", _commands_in("Context.sublime-menu"))

    def test_keymap_entries_resolve(self):
        for keymap in ("Default (Linux).sublime-keymap", "Default.sublime-keymap",
                       "Default (Windows).sublime-keymap"):
            self._check(keymap, _commands_in_keymap(keymap))

    def test_no_command_is_registered_from_two_modules(self):
        """Double registration made every listener fire twice; see claude_code.py."""
        doubled = {name: sorted(mods) for name, mods in self.registered.items()
                   if len(mods) > 1}
        self.assertEqual(doubled, {})


if __name__ == "__main__":
    unittest.main()
