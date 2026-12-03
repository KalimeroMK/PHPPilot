"""Tests for Phase 4: Live PHP App REPL / Tinker Scratchpad across Laravel, Symfony, Yii, and Composer."""
import os
import tempfile
import unittest

from tests.plugin_pkg import load


class PhpReplTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_prepare_eval_strips_php_tags_and_wraps_final_expression(self):
        repl = load("php_repl")
        raw = "<?php\ndeclare(strict_types=1);\n$a = 20;\n$a + 22"
        code = repl.prepare_php_eval_code(raw)
        self.assertNotIn("<?php", code)
        self.assertNotIn("strict_types", code)
        self.assertIn("return ($a + 22);", code)

    def test_laravel_uses_artisan_tinker_execute_command(self):
        repl = load("php_repl")
        with open(os.path.join(self.root, "artisan"), "w") as f:
            f.write("#!/usr/bin/env php\n")

        captured = {}

        def fake_runner(root, argv, timeout):
            captured["argv"] = argv
            return 0, '{\n  "count": 42\n}\n', ""

        res = repl.execute_php_in_app(
            self.root,
            "User::count()",
            settings={"artisan_command": "docker compose exec -T app php artisan"},
            runner=fake_runner,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(captured["argv"][:6], ["docker", "compose", "exec", "-T", "app", "php"])
        self.assertIn("tinker", captured["argv"])
        self.assertTrue(any(a.startswith("--execute=") for a in captured["argv"]))
        self.assertIn("42", res["output"])

    def test_symfony_builds_kernel_bootstrap_and_executes_via_php_r(self):
        repl = load("php_repl")
        os.makedirs(os.path.join(self.root, "bin"), exist_ok=True)
        with open(os.path.join(self.root, "bin", "console"), "w") as f:
            f.write("#!/usr/bin/env php\n")

        captured = {}

        def fake_runner(root, argv, timeout):
            captured["argv"] = argv
            return 0, '"ok-symfony"', ""

        res = repl.execute_php_in_app(self.root, "$container->has('router')", runner=fake_runner)
        self.assertTrue(res["ok"])
        self.assertEqual(captured["argv"][:2], ["php", "-r"])
        self.assertIn("App\\Kernel", captured["argv"][2])
        self.assertEqual(res["framework"], "symfony")

    def test_real_php_cli_evaluates_enum_and_array_expression_live(self):
        import shutil
        if not shutil.which("php"):
            self.skipTest("php CLI not installed")
        repl = load("php_repl")
        res = repl.execute_php_in_app(self.root, "['sum' => 19 + 23, 'php' => PHP_MAJOR_VERSION]")
        self.assertTrue(res["ok"], msg=res.get("error"))
        self.assertIn('"sum": 42', res["output"])


if __name__ == "__main__":
    unittest.main()
