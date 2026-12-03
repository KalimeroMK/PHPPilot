"""Tests for Phase 3: Jump Source<->Test, Run Test at Cursor, and PHP-CS-Fixer / Psalm quality."""
import json
import os
import tempfile
import unittest

from tests.plugin_pkg import load


class SourceTestJumpAndRunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_jumps_both_ways_between_symfony_service_and_phpunit_test(self):
        dev = load("commands_dev")
        os.makedirs(os.path.join(self.root, "bin"), exist_ok=True)
        with open(os.path.join(self.root, "bin", "console"), "w") as f:
            f.write("#!/usr/bin/env php\n")
        with open(os.path.join(self.root, "bin", "phpunit"), "w") as f:
            f.write("#!/usr/bin/env php\n")

        src_file = os.path.join(self.root, "src", "Service", "InvoiceTotaler.php")
        test_file = os.path.join(self.root, "tests", "Service", "InvoiceTotalerTest.php")
        os.makedirs(os.path.dirname(src_file), exist_ok=True)
        os.makedirs(os.path.dirname(test_file), exist_ok=True)
        with open(src_file, "w") as f:
            f.write("<?php\nnamespace App\\Service;\nclass InvoiceTotaler {}\n")
        test_body = "\n".join([
            "<?php",
            "namespace App\\Tests\\Service;",
            "use PHPUnit\\Framework\\Attributes\\Test;",
            "class InvoiceTotalerTest",
            "{",
            "    #[Test]",
            "    public function calculates_vat_correctly(): void",
            "    {",
            "        $this->assertTrue(true);",
            "    }",
            "}",
        ])
        with open(test_file, "w") as f:
            f.write(test_body)

        to_test = dev.resolve_test_counterpart(self.root, src_file)
        self.assertEqual(to_test["direction"], "to_test")
        self.assertTrue(to_test["exists"])
        self.assertEqual(to_test["target"], test_file)

        to_src = dev.resolve_test_counterpart(self.root, test_file)
        self.assertEqual(to_src["direction"], "to_source")
        self.assertTrue(to_src["exists"])
        self.assertEqual(to_src["target"], src_file)

        run_info = dev.build_php_test_command_at_cursor(self.root, test_file, test_body, cursor_line_0based=8)
        self.assertEqual(run_info["filter"], "calculates_vat_correctly")
        self.assertEqual(
            run_info["command"],
            "./bin/phpunit tests/Service/InvoiceTotalerTest.php --filter calculates_vat_correctly",
        )

    def test_extracts_pest_it_description_for_filter(self):
        dev = load("commands_dev")
        with open(os.path.join(self.root, "composer.json"), "w") as f:
            json.dump({"require-dev": {"pestphp/pest": "^3.0"}}, f)
        os.makedirs(os.path.join(self.root, "vendor", "bin"), exist_ok=True)
        with open(os.path.join(self.root, "vendor", "bin", "pest"), "w") as f:
            f.write("#!/bin/sh\n")

        pest_file = os.path.join(self.root, "tests", "Feature", "OrderFlowTest.php")
        os.makedirs(os.path.dirname(pest_file), exist_ok=True)
        pest_body = "\n".join([
            "<?php",
            "it('rejects negative order quantities', function () {",
            "    expect(false)->toBeFalse();",
            "});",
        ])
        with open(pest_file, "w") as f:
            f.write(pest_body)

        run_info = dev.build_php_test_command_at_cursor(self.root, pest_file, pest_body, cursor_line_0based=2)
        self.assertEqual(run_info["filter"], "rejects negative order quantities")
        self.assertEqual(
            run_info["command"],
            "./vendor/bin/pest tests/Feature/OrderFlowTest.php --filter 'rejects negative order quantities'",
        )

    def test_supports_yii_codeception_cest_runner(self):
        dev = load("commands_dev")
        with open(os.path.join(self.root, "codeception.yml"), "w") as f:
            f.write("paths:\n  tests: tests\n")
        os.makedirs(os.path.join(self.root, "vendor", "bin"), exist_ok=True)
        with open(os.path.join(self.root, "vendor", "bin", "codecept"), "w") as f:
            f.write("#!/bin/sh\n")

        cest_file = os.path.join(self.root, "tests", "functional", "LoginCest.php")
        os.makedirs(os.path.dirname(cest_file), exist_ok=True)
        cest_body = "\n".join([
            "<?php",
            "class LoginCest",
            "{",
            "    public function userCanLogin(FunctionalTester $I)",
            "    {",
            "        $I->amOnPage('/login');",
            "    }",
            "}",
        ])
        with open(cest_file, "w") as f:
            f.write(cest_body)

        run_info = dev.build_php_test_command_at_cursor(self.root, cest_file, cest_body, cursor_line_0based=5)
        self.assertEqual(
            run_info["command"],
            "./vendor/bin/codecept run tests/functional/LoginCest.php:userCanLogin",
        )


class PhpCsFixerAndPsalmQualityTest(unittest.TestCase):
    def test_parses_php_cs_fixer_and_psalm_in_check_and_format_report(self):
        pq = load("php_quality")
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, ".php-cs-fixer.dist.php"), "w") as f:
                f.write("<?php return new PhpCsFixer\\Config();\n")
            with open(os.path.join(root, "psalm.xml"), "w") as f:
                f.write("<psalm/>\n")

            fixer_json = '{"files":[{"name":"src/Order.php","appliedFixers":["ordered_imports","no_unused_imports"]}]}'
            psalm_json = '[{"file_name":"src/Order.php","line_from":14,"message":"PossiblyNullReference","type":"PossiblyNullReference","severity":"error"}]'

            def fake_runner(_r, argv, _t):
                exe = os.path.basename(argv[0])
                if "php-cs-fixer" in exe:
                    return 8, fixer_json, ""
                if "psalm" in exe:
                    return 2, psalm_json, ""
                return 0, "", ""

            res = pq.check(root, ["src/Order.php"], runner=fake_runner)
            self.assertEqual(len(res["php_cs_fixer"]), 1)
            self.assertEqual(res["php_cs_fixer"][0]["fixers"], ["ordered_imports", "no_unused_imports"])
            self.assertEqual(len(res["psalm"]), 1)
            self.assertEqual(res["psalm"][0]["line"], 14)

            report = pq.format_report(res, root)
            self.assertIn("[php-cs-fixer]", report)
            self.assertIn("ordered_imports", report)
            self.assertIn("[psalm]", report)
            self.assertIn("src/Order.php:14", report)


if __name__ == "__main__":
    unittest.main()
