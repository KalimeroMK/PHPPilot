"""Tests for fixing a PHP file's namespace after it moves."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.mock_sublime import sublime  # noqa: E402  installs the mock
from tests.plugin_pkg import load  # noqa: E402

ns = load("php_namespace")

COMPOSER = '''{
  "autoload": {"psr-4": {"App\\\\": "app/", "Domain\\\\": "src/Domain/"}},
  "autoload-dev": {"psr-4": {"Tests\\\\": "tests/"}}
}'''


class Psr4MapTest(unittest.TestCase):
    def _map(self, composer=COMPOSER):
        return ns.psr4_map("/p", read=lambda path: composer)

    def test_app_and_dev_prefixes_are_both_read(self):
        prefixes = [p for p, _d in self._map()]
        self.assertIn("App\\", prefixes)
        self.assertIn("Tests\\", prefixes)

    def test_longest_directory_comes_first(self):
        self.assertEqual(self._map()[0][1], "src/Domain")

    def test_a_missing_composer_is_not_an_error(self):
        self.assertEqual(ns.psr4_map("/p", read=lambda path: None), [])

    def test_broken_composer_is_not_an_error(self):
        self.assertEqual(ns.psr4_map("/p", read=lambda path: "{not json"), [])

    def test_a_string_path_works_like_a_list(self):
        pairs = ns.psr4_map("/p", read=lambda path: '{"autoload":{"psr-4":{"A\\\\":"a/"}}}')
        self.assertEqual(pairs, [("A\\", "a")])


class NamespaceForPathTest(unittest.TestCase):
    def _ns(self, rel):
        return ns.namespace_for_path("/p", os.path.join("/p", rel),
                                     read=lambda path: COMPOSER)

    def test_directly_under_the_root(self):
        self.assertEqual(self._ns("app/User.php"), "App")

    def test_one_level_down(self):
        self.assertEqual(self._ns("app/Models/User.php"), "App\\Models")

    def test_deep(self):
        self.assertEqual(self._ns("app/Http/Controllers/OrderController.php"),
                         "App\\Http\\Controllers")

    def test_the_longer_prefix_wins(self):
        self.assertEqual(self._ns("src/Domain/Order/Order.php"), "Domain\\Order")

    def test_dev_prefix(self):
        self.assertEqual(self._ns("tests/Feature/OrderTest.php"), "Tests\\Feature")

    def test_outside_every_root(self):
        self.assertIsNone(self._ns("public/index.php"))

    def test_outside_the_project(self):
        self.assertIsNone(ns.namespace_for_path("/p", "/elsewhere/X.php",
                                                read=lambda path: COMPOSER))


class DeclarationTest(unittest.TestCase):
    def test_reads_the_namespace(self):
        self.assertEqual(ns.declared_namespace("<?php\n\nnamespace App\\Models;\n"), "App\\Models")

    def test_reads_a_braced_namespace(self):
        self.assertEqual(ns.declared_namespace("<?php\nnamespace App {\n}"), "App")

    def test_no_namespace(self):
        self.assertIsNone(ns.declared_namespace("<?php\nclass X {}"))

    def test_reads_the_type(self):
        self.assertEqual(ns.declared_type("<?php\nfinal class User {}"), ("class", "User"))

    def test_reads_interfaces_traits_enums(self):
        for src, want in (("<?php\ninterface A {}", ("interface", "A")),
                          ("<?php\ntrait B {}", ("trait", "B")),
                          ("<?php\nenum C {}", ("enum", "C")),
                          ("<?php\nabstract class D {}", ("class", "D")),
                          ("<?php\nreadonly final class E {}", ("class", "E"))):
            self.assertEqual(ns.declared_type(src), want)

    def test_no_type(self):
        self.assertEqual(ns.declared_type("<?php\n$x = 1;"), (None, None))


class RewriteTest(unittest.TestCase):
    def test_namespace_is_replaced_in_place(self):
        out = ns.rewrite_declaration("<?php\n\nnamespace App;\n\nclass User {}\n", "App\\Models")
        self.assertIn("namespace App\\Models;", out)
        self.assertIn("class User {}", out)

    def test_a_file_without_a_namespace_gets_one(self):
        out = ns.rewrite_declaration("<?php\n\nclass User {}\n", "App\\Models")
        self.assertIn("namespace App\\Models;", out)
        self.assertLess(out.index("namespace"), out.index("class User"))

    def test_renaming_the_type_renames_its_uses_in_the_file(self):
        src = "<?php\nnamespace App;\nclass User\n{\n    public static function make(): User {}\n}\n"
        out = ns.rewrite_declaration(src, "App", "Customer")
        self.assertIn("class Customer", out)
        self.assertIn("): Customer {}", out)
        self.assertNotIn("User", out)

    def test_references_are_whole_name_only(self):
        src = "<?php\nuse App\\Models\\User;\nuse App\\Models\\UserProfile;\n"
        out, count = ns.rewrite_references(src, "App\\Models\\User", "Domain\\User")
        self.assertEqual(count, 1)
        self.assertIn("use Domain\\User;", out)
        self.assertIn("use App\\Models\\UserProfile;", out)

    def test_leading_backslash_mentions_are_left_whole(self):
        src = "<?php\n$x = new \\App\\Models\\User();\n"
        out, count = ns.rewrite_references(src, "App\\Models\\User", "Domain\\User")
        self.assertEqual(count, 1)
        self.assertIn("new \\Domain\\User()", out)

    def test_same_name_changes_nothing(self):
        out, count = ns.rewrite_references("<?php\nuse A\\B;", "A\\B", "A\\B")
        self.assertEqual(count, 0)


class PlanAndApplyTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self._write("composer.json", COMPOSER)

    def _write(self, rel, body):
        path = os.path.join(self.root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(body)
        return path

    def _read(self, rel):
        with open(os.path.join(self.root, rel.replace("/", os.sep))) as f:
            return f.read()

    def test_a_move_into_a_subdirectory_is_planned(self):
        moved = self._write("app/Models/User.php", "<?php\n\nnamespace App;\n\nclass User {}\n")
        plan = ns.plan_move(self.root, os.path.join(self.root, "app/User.php"), moved)
        self.assertEqual(plan["old_fqn"], "App\\User")
        self.assertEqual(plan["new_fqn"], "App\\Models\\User")
        self.assertFalse(plan["renamed"])

    def test_a_rename_is_planned_too(self):
        moved = self._write("app/Customer.php", "<?php\n\nnamespace App;\n\nclass User {}\n")
        plan = ns.plan_move(self.root, os.path.join(self.root, "app/User.php"), moved)
        self.assertTrue(plan["renamed"])
        self.assertEqual(plan["new_fqn"], "App\\Customer")

    def test_a_file_already_in_the_right_place_is_skipped(self):
        path = self._write("app/Models/User.php",
                           "<?php\n\nnamespace App\\Models;\n\nclass User {}\n")
        self.assertIn("already matches", ns.plan_move(self.root, path, path)["skip"])

    def test_a_file_outside_every_psr4_root_is_skipped(self):
        path = self._write("public/index.php", "<?php\nclass Kernel {}\n")
        self.assertIn("outside every psr-4 root", ns.plan_move(self.root, path, path)["skip"])

    def test_a_project_without_psr4_is_skipped(self):
        os.remove(os.path.join(self.root, "composer.json"))
        path = self._write("app/User.php", "<?php\nnamespace App;\nclass User {}\n")
        self.assertIn("psr-4", ns.plan_move(self.root, path, path)["skip"])

    def test_a_file_with_no_class_is_skipped(self):
        path = self._write("app/helpers.php", "<?php\nfunction x() {}\n")
        self.assertIn("no class", ns.plan_move(self.root, path, path)["skip"])

    def test_non_php_is_skipped(self):
        self.assertIn("not a PHP file", ns.plan_move(self.root, "a.txt", "b.txt")["skip"])

    def test_referencing_files_are_found_and_vendor_is_not_searched(self):
        self._write("app/Http/OrderController.php",
                    "<?php\nnamespace App\\Http;\nuse App\\User;\nclass OrderController {}\n")
        self._write("vendor/pkg/Thing.php", "<?php\nuse App\\User;\n")
        moved = self._write("app/Models/User.php", "<?php\nnamespace App;\nclass User {}\n")
        plan = ns.plan_move(self.root, os.path.join(self.root, "app/User.php"), moved)
        names = [os.path.basename(p) for p in plan["referencing_files"]]
        self.assertEqual(names, ["OrderController.php"])

    def test_apply_rewrites_the_file_and_its_references(self):
        self._write("app/Http/OrderController.php",
                    "<?php\nnamespace App\\Http;\n\nuse App\\User;\n\n"
                    "class OrderController\n{\n    public function show(User $u) {}\n}\n")
        moved = self._write("app/Models/User.php", "<?php\n\nnamespace App;\n\nclass User {}\n")
        plan = ns.plan_move(self.root, os.path.join(self.root, "app/User.php"), moved)
        result = ns.apply_move(plan)

        self.assertIn("namespace App\\Models;", self._read("app/Models/User.php"))
        controller = self._read("app/Http/OrderController.php")
        self.assertIn("use App\\Models\\User;", controller)
        self.assertIn("public function show(User $u)", controller, "the short name stays")
        self.assertEqual(len(result["references_updated"]), 1)

    def test_apply_renames_the_class_when_the_file_was_renamed(self):
        moved = self._write("app/Customer.php", "<?php\n\nnamespace App;\n\nclass User {}\n")
        plan = ns.plan_move(self.root, os.path.join(self.root, "app/User.php"), moved)
        ns.apply_move(plan)
        self.assertIn("class Customer", self._read("app/Customer.php"))

    def test_apply_leaves_a_file_that_only_mentions_a_longer_name(self):
        self._write("app/Other.php", "<?php\nnamespace App;\nuse App\\UserProfile;\n")
        moved = self._write("app/Models/User.php", "<?php\nnamespace App;\nclass User {}\n")
        plan = ns.plan_move(self.root, os.path.join(self.root, "app/User.php"), moved)
        ns.apply_move(plan)
        self.assertIn("use App\\UserProfile;", self._read("app/Other.php"))


class HandleMoveTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        with open(os.path.join(self.root, "composer.json"), "w") as f:
            f.write(COMPOSER)
        os.makedirs(os.path.join(self.root, "app", "Models"))
        self.moved = os.path.join(self.root, "app", "Models", "User.php")
        with open(self.moved, "w") as f:
            f.write("<?php\n\nnamespace App;\n\nclass User {}\n")

        self.view = MagicMock()
        self.view.file_name.return_value = self.moved
        window = MagicMock()
        window.folders.return_value = [self.root]
        self.view.window.return_value = window
        sublime.status_message = MagicMock()

    def _old(self):
        return os.path.join(self.root, "app", "User.php")

    def test_declining_the_dialog_writes_nothing(self):
        ran = []
        ns.handle_move(self.view, self._old(), setting="ask",
                       ask=lambda *a, **k: False, run=lambda plan: ran.append(plan))
        self.assertEqual(ran, [])

    def test_accepting_applies_the_plan(self):
        ran = []
        ns.handle_move(self.view, self._old(), setting="ask", ask=lambda *a, **k: True,
                       run=lambda plan: ran.append(plan) or {"references_updated": []})
        self.assertEqual(len(ran), 1)
        self.assertEqual(ran[0]["new_fqn"], "App\\Models\\User")

    def test_always_does_not_ask(self):
        asked = []
        ns.handle_move(self.view, self._old(), setting="always",
                       ask=lambda *a, **k: asked.append(1) or True,
                       run=lambda plan: {"references_updated": []})
        self.assertEqual(asked, [])

    def test_never_does_nothing(self):
        ran = []
        self.assertIsNone(ns.handle_move(self.view, self._old(), setting="never",
                                         run=lambda plan: ran.append(plan)))
        self.assertEqual(ran, [])

    def test_a_move_that_changes_nothing_returns_the_skip(self):
        plan = ns.handle_move(self.view, self.moved, setting="always")
        self.assertIsNone(plan)

    def test_the_description_names_both_sides(self):
        plan = ns.plan_move(self.root, self._old(), self.moved)
        text = ns.describe(plan)
        self.assertIn("App\\User", text)
        self.assertIn("App\\Models\\User", text)


class ProjectRootTest(unittest.TestCase):
    """A file's psr-4 map comes from its own composer.json, not another project's."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.a = os.path.join(self.root, "project-a")
        self.b = os.path.join(self.root, "project-b")
        for d in (self.a, self.b):
            os.makedirs(os.path.join(d, "app"))
            with open(os.path.join(d, "composer.json"), "w") as f:
                f.write(COMPOSER)
        self.file_in_b = os.path.join(self.b, "app", "User.php")
        with open(self.file_in_b, "w") as f:
            f.write("<?php\nnamespace App;\nclass User {}\n")

    def _view(self, path, folders):
        view = MagicMock()
        view.file_name.return_value = path
        window = MagicMock()
        window.folders.return_value = folders
        view.window.return_value = window
        return view

    def test_the_containing_window_folder_wins(self):
        view = self._view(self.file_in_b, [self.a, self.b])
        self.assertEqual(ns._project_root(view), self.b)

    def test_a_file_outside_every_folder_uses_its_own_composer(self):
        view = self._view(self.file_in_b, [self.a])
        self.assertEqual(ns._project_root(view), self.b,
                         "must not fall back to the unrelated open project")

    def test_composer_root_walks_up(self):
        deep = os.path.join(self.b, "app", "Models", "Nested")
        os.makedirs(deep)
        self.assertEqual(ns.composer_root(os.path.join(deep, "X.php")), self.b)

    def test_no_composer_anywhere(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty, True)
        self.assertIsNone(ns.composer_root(os.path.join(empty, "X.php")))

    def test_a_view_with_no_file(self):
        self.assertIsNone(ns._project_root(self._view(None, [self.a])))


class PathMemoryTest(unittest.TestCase):
    def test_a_view_is_remembered_and_forgotten(self):
        view = MagicMock()
        view.id.return_value = 42
        view.file_name.return_value = "/p/app/User.php"
        ns.remember_path(view)
        self.assertEqual(ns.previous_path(view), "/p/app/User.php")
        ns.forget_path(view)
        self.assertIsNone(ns.previous_path(view))

    def test_a_view_with_no_file_is_not_remembered(self):
        view = MagicMock()
        view.id.return_value = 43
        view.file_name.return_value = None
        ns.remember_path(view)
        self.assertIsNone(ns.previous_path(view))


if __name__ == "__main__":
    unittest.main()
