"""Tests for PHPPilot dynamic package naming, Package Control metadata, and 1-command installer."""
import json
import os
import re
import subprocess
import tempfile
import unittest

from tests.plugin_pkg import PKG, ROOT, load


class PhpPilotPackagingTest(unittest.TestCase):
    def test_plugin_name_is_phppilot_and_package_name_is_dynamic(self):
        c = load("constants")
        self.assertEqual(c.PLUGIN_NAME, "PHPPilot")
        self.assertEqual(c.PACKAGE_NAME, PKG)

    def test_no_hardcoded_packages_claudecode_in_menus_or_commands(self):
        for rel in ("Main.sublime-menu", "Default.sublime-commands", "output.py", "commands_terminal.py", "commands_core.py"):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                content = f.read()
            self.assertNotIn(
                "Packages/ClaudeCode/",
                content,
                "{} still hardcodes Packages/ClaudeCode/".format(rel),
            )
            self.assertNotIn(
                "${packages}/ClaudeCode/",
                content,
                "{} still hardcodes ${{packages}}/ClaudeCode/".format(rel),
            )

    def test_restored_views_are_repointed_from_legacy_package_folder(self):
        from unittest import mock

        class _Settings(dict):
            def set(self, key, value):
                self[key] = value

        class _View:
            def __init__(self, values):
                self._s = _Settings(values)

            def settings(self):
                return self._s

        class _Window:
            def __init__(self, views):
                self._views = views

            def views(self):
                return self._views

        legacy = _View({
            "syntax": "Packages/ClaudeCode/ClaudeOutput.sublime-syntax",
            "color_scheme": "Packages/ClaudeCode/ClaudeCode.hidden-color-scheme",
        })
        other = _View({"syntax": "Packages/PHP/PHP.sublime-syntax"})
        core = load("core")
        with mock.patch.object(core.sublime, "windows", lambda: [_Window([legacy, other])], create=True):
            core._repoint_legacy_package_paths()
        self.assertEqual(legacy.settings()["syntax"], "Packages/{}/ClaudeOutput.sublime-syntax".format(PKG))
        self.assertEqual(legacy.settings()["color_scheme"], "Packages/{}/ClaudeCode.hidden-color-scheme".format(PKG))
        self.assertEqual(other.settings()["syntax"], "Packages/PHP/PHP.sublime-syntax")

    def test_package_control_unpack_marker_and_messages_exist(self):
        self.assertTrue(
            os.path.isfile(os.path.join(ROOT, ".no-sublime-package")),
            ".no-sublime-package is required so bridge/ and mcp/ subprocesses exist on disk",
        )
        msg_json_path = os.path.join(ROOT, "messages.json")
        self.assertTrue(os.path.isfile(msg_json_path))
        with open(msg_json_path, encoding="utf-8") as f:
            msgs = json.load(f)
        self.assertIn("install", msgs)
        for rel_txt in msgs.values():
            full_txt = os.path.join(ROOT, rel_txt)
            self.assertTrue(os.path.isfile(full_txt), "Missing message file: {}".format(rel_txt))
            with open(full_txt, encoding="utf-8") as tf:
                body = tf.read()
            self.assertIn("PHPPilot", body)
            self.assertIn("tommo/sublime-claude", body)

    def test_package_control_channel_entry_is_valid(self):
        entry_path = os.path.join(ROOT, "packaging", "package_control_channel.json")
        self.assertTrue(os.path.isfile(entry_path))
        with open(entry_path, encoding="utf-8") as f:
            entry = json.load(f)
        self.assertEqual(entry["name"], "PHPPilot")
        self.assertTrue(entry["releases"][0]["tags"])

    def test_install_sh_syntax_and_local_sandbox_install(self):
        script = os.path.join(ROOT, "install.sh")
        self.assertTrue(os.path.isfile(script))
        chk = subprocess.run(["bash", "-n", script], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, msg=chk.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            pkgs_dir = os.path.join(tmp, "Packages")
            env = dict(os.environ, SUBLIME_PACKAGES_DIR=pkgs_dir)
            run = subprocess.run(
                ["bash", script, "--local", ROOT],
                capture_output=True,
                text=True,
                env=env,
                timeout=20,
            )
            self.assertEqual(run.returncode, 0, msg=run.stderr + "\n" + run.stdout)
            installed_pkg = os.path.join(pkgs_dir, "PHPPilot")
            self.assertTrue(os.path.isdir(installed_pkg))
            self.assertTrue(os.path.isfile(os.path.join(installed_pkg, ".no-sublime-package")))
            pc_settings = os.path.join(pkgs_dir, "User", "Package Control.sublime-settings")
            self.assertTrue(os.path.isfile(pc_settings))
            with open(pc_settings, encoding="utf-8") as f:
                pc_data = json.load(f)
            self.assertIn("LSP", pc_data.get("installed_packages", []))
            self.assertIn("LSP-intelephense", pc_data.get("installed_packages", []))


if __name__ == "__main__":
    unittest.main()
