"""Tests for Claude: Fix Error at Cursor and Claude: Generate PHP Test workflows."""
import json
import os
import tempfile
import unittest

from tests.plugin_pkg import load


class FixErrorAtCursorTest(unittest.TestCase):
    def test_prefers_error_on_cursor_line_over_warning_and_distant_diagnostics(self):
        dev = load("commands_dev")
        sample = "\n".join([
            "<?php",
            "namespace App\\Services;",
            "",
            "class TotalCalculator",
            "{",
            "    public function calc(array $items): int",
            "    {",
            "        return $missingVar + count($items);",
            "    }",
            "}",
        ])
        diags = [
            {"severity": "warning", "message": "Unused import", "line": 1, "col": 0, "source": "intelephense"},
            {"severity": "warning", "message": "Style hint", "line": 7, "col": 8, "source": "intelephense"},
            {"severity": "error", "message": "Undefined variable '$missingVar'.", "line": 7, "col": 15, "source": "intelephense"},
        ]
        built = dev.build_fix_error_prompt(
            "/proj/app/Services/TotalCalculator.php",
            sample,
            cursor_line_0based=7,
            diagnostics_list=diags,
        )
        self.assertIsNotNone(built)
        self.assertEqual(built["line"], 8)
        self.assertIn("Undefined variable '$missingVar'.", built["summary"])
        self.assertIn("TotalCalculator.php:8", built["prompt"])
        self.assertIn("> |         return $missingVar + count($items);", built["prompt"])

    def test_falls_back_to_nearest_phpstan_error_when_lsp_empty(self):
        dev = load("commands_dev")
        sample = "<?php\nfunction broken(): string {\n    return 123;\n}\n"
        phpstan_errors = [
            {"file": "app/broken.php", "line": 3, "message": "Function broken() should return string but returns int.", "identifier": "return.type"},
        ]
        built = dev.build_fix_error_prompt(
            "/proj/app/broken.php",
            sample,
            cursor_line_0based=0,
            diagnostics_list=[],
            phpstan_errors=phpstan_errors,
        )
        self.assertIsNotNone(built)
        self.assertEqual(built["line"], 3)
        self.assertIn("[phpstan]", built["summary"])
        self.assertIn("return.type", built["summary"])

    def test_returns_none_when_no_errors_exist(self):
        dev = load("commands_dev")
        built = dev.build_fix_error_prompt("/proj/app/clean.php", "<?php\n", 0, [], [])
        self.assertIsNone(built)


class GeneratePhpTestPlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_detects_pest_and_maps_repository_to_unit_test(self):
        dev = load("commands_dev")
        with open(os.path.join(self.root, "composer.json"), "w") as f:
            json.dump({"require-dev": {"pestphp/pest": "^3.0"}}, f)
        os.makedirs(os.path.join(self.root, "vendor", "bin"), exist_ok=True)
        pest_bin = os.path.join(self.root, "vendor", "bin", "pest")
        with open(pest_bin, "w") as f:
            f.write("#!/bin/sh\n")

        src = os.path.join(self.root, "app", "Modules", "Core", "Repositories", "EloquentRepository.php")
        os.makedirs(os.path.dirname(src), exist_ok=True)
        with open(src, "w") as f:
            f.write("<?php\nnamespace App\\Modules\\Core\\Repositories;\nclass EloquentRepository {}\n")

        plan = dev.plan_php_test_for_file(self.root, src)
        self.assertEqual(plan["runner"], "pest")
        self.assertEqual(plan["suite"], "Unit")
        self.assertEqual(
            plan["test_rel"],
            "tests/Unit/Modules/Core/Repositories/EloquentRepositoryTest.php",
        )
        self.assertEqual(
            plan["run_command"],
            "./vendor/bin/pest tests/Unit/Modules/Core/Repositories/EloquentRepositoryTest.php",
        )
        self.assertIn("Pest", plan["prompt"])

    def test_detects_phpunit_and_maps_controller_to_feature_test(self):
        dev = load("commands_dev")
        with open(os.path.join(self.root, "composer.json"), "w") as f:
            json.dump({"require-dev": {"phpunit/phpunit": "^11.0"}}, f)
        with open(os.path.join(self.root, "artisan"), "w") as f:
            f.write("#!/usr/bin/env php\n")

        src = os.path.join(self.root, "app", "Http", "Controllers", "OrderController.php")
        os.makedirs(os.path.dirname(src), exist_ok=True)
        with open(src, "w") as f:
            f.write("<?php\nnamespace App\\Http\\Controllers;\nclass OrderController {}\n")

        plan = dev.plan_php_test_for_file(self.root, src)
        self.assertEqual(plan["runner"], "phpunit")
        self.assertEqual(plan["suite"], "Feature")
        self.assertEqual(plan["test_rel"], "tests/Feature/Http/Controllers/OrderControllerTest.php")
        self.assertEqual(plan["run_command"], "php artisan test tests/Feature/Http/Controllers/OrderControllerTest.php")


if __name__ == "__main__":
    unittest.main()
