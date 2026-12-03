"""Tests for project-aware PHP Format on Save (Pint / PHP-CS-Fixer) with loop & typing guards."""
import os
import tempfile
import unittest

from tests.mock_sublime import Region
from tests.plugin_pkg import load


class PhpFormatOnSaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_formats_via_pint_temp_file_when_pint_json_present(self):
        fmt = load("php_formatter")
        with open(os.path.join(self.root, "pint.json"), "w") as f:
            f.write('{"preset": "laravel"}\n')

        messy = "<?php\nclass A{public function x( $a ){return $a;}}\n"
        clean = "<?php\n\ndeclare(strict_types=1);\n\nclass A\n{\n    public function x($a)\n    {\n        return $a;\n    }\n}\n"

        def fake_runner(cwd, argv, timeout):
            # Temp file path is passed to pint; rewrite it just like real pint does
            target_tmp = [a for a in argv[1:] if not a.startswith("-")][0]
            with open(target_tmp, "w", encoding="utf-8") as tf:
                tf.write(clean)
            return 0, "", ""

        out = fmt.format_php_source(self.root, messy, runner=fake_runner)
        self.assertEqual(out, clean)

    def test_uses_php_cs_fixer_when_configured_and_returns_none_when_unchanged(self):
        fmt = load("php_formatter")
        with open(os.path.join(self.root, ".php-cs-fixer.dist.php"), "w") as f:
            f.write("<?php return [];\n")

        already_clean = "<?php\n\nclass Clean {}\n"
        seen_argv = []

        def fake_runner(cwd, argv, timeout):
            seen_argv.append(argv)
            return 0, "", ""

        out = fmt.format_php_source(self.root, already_clean, runner=fake_runner)
        self.assertIsNone(out)
        self.assertIn("fix", seen_argv[0])

    def test_digest_guard_blocks_infinite_save_loop(self):
        fmt = load("php_formatter")
        path = "/proj/app/Order.php"
        text = "<?php\n\ndeclare(strict_types=1);\n"
        fmt.record_formatted_digest(path, text)
        self.assertTrue(fmt.is_already_formatted_digest(path, text))
        self.assertFalse(fmt.is_already_formatted_digest(path, text + "// edited\n"))

    def test_aborts_apply_if_user_typed_during_background_format(self):
        fmt = load("php_formatter")

        class FakeTypingView:
            def __init__(self):
                self.cc = 10
                self.commands = []

            def is_valid(self):
                return True

            def change_count(self):
                return self.cc

            def file_name(self):
                return "/proj/app/Order.php"

            def run_command(self, cmd, args=None):
                self.commands.append((cmd, args))

        view = FakeTypingView()
        # User typed a keystroke while pint was running: change_count moved 10 -> 11
        view.cc = 11
        applied = fmt.apply_formatted_if_unmodified(view, expected_change_count=10, formatted_text="<?php\n")
        self.assertFalse(applied)
        self.assertEqual(view.commands, [])

    def test_disables_lsp_generic_format_on_save_for_php_views_when_project_formatter_exists(self):
        fmt = load("php_formatter")
        with open(os.path.join(self.root, "pint.json"), "w") as f:
            f.write("{}\n")

        class FakeSettings(dict):
            def set(self, k, v):
                self[k] = v

        class FakeWindow:
            def __init__(self, r):
                self._r = r

            def folders(self):
                return [self._r]

        class FakePhpView:
            def __init__(self, r, fname):
                self._w = FakeWindow(r)
                self._f = fname
                self._s = FakeSettings()

            def window(self):
                return self._w

            def file_name(self):
                return self._f

            def settings(self):
                return self._s

        php_v = FakePhpView(self.root, os.path.join(self.root, "app", "Order.php"))
        fmt.sync_lsp_format_override(php_v, enabled=True)
        self.assertIs(php_v.settings().get("lsp_format_on_save"), False)


if __name__ == "__main__":
    unittest.main()
