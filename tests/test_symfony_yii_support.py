"""Tests for Phase 1: Symfony, Yii2/Yii3, and Modular Laravel intelligence."""
import json
import os
import tempfile
import unittest

from tests.plugin_pkg import load


class FrameworkDetectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_detects_symfony_by_bin_console_or_composer(self):
        fn = load("framework_nav")
        os.makedirs(os.path.join(self.root, "bin"), exist_ok=True)
        with open(os.path.join(self.root, "bin", "console"), "w") as f:
            f.write("#!/usr/bin/env php\n")
        self.assertEqual(fn.detect_framework(self.root), "symfony")

    def test_detects_yii3_by_composer_package(self):
        fn = load("framework_nav")
        with open(os.path.join(self.root, "composer.json"), "w") as f:
            json.dump({"require": {"yiisoft/yii-runner-console": "^2.0"}}, f)
        self.assertEqual(fn.detect_framework(self.root), "yii3")


class SymfonyNavigationAndMetadataTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "bin"), exist_ok=True)
        with open(os.path.join(self.root, "bin", "console"), "w") as f:
            f.write("#!/usr/bin/env php\n")
        os.makedirs(os.path.join(self.root, "templates", "order"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "src", "Controller"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "src", "Entity"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "config"), exist_ok=True)

        self.twig_file = os.path.join(self.root, "templates", "order", "show.html.twig")
        with open(self.twig_file, "w") as f:
            f.write("{% extends 'base.html.twig' %}\n<a href=\"{{ path('order_show', {id: 1}) }}\">Show</a>\n")
        self.base_twig = os.path.join(self.root, "templates", "base.html.twig")
        with open(self.base_twig, "w") as f:
            f.write("<html></html>\n")

        self.ctrl_file = os.path.join(self.root, "src", "Controller", "OrderController.php")
        with open(self.ctrl_file, "w") as f:
            f.write("\n".join([
                "<?php",
                "namespace App\\Controller;",
                "use Symfony\\Component\\Routing\\Attribute\\Route;",
                "",
                "#[Route('/orders', name: 'order_')]",
                "class OrderController",
                "{",
                "    #[Route('/{id}', name: 'show', methods: ['GET'])]",
                "    public function show(int $id)",
                "    {",
                "        return $this->render('order/show.html.twig');",
                "    }",
                "}",
            ]))

        self.entity_file = os.path.join(self.root, "src", "Entity", "Order.php")
        with open(self.entity_file, "w") as f:
            f.write("\n".join([
                "<?php",
                "namespace App\\Entity;",
                "use Doctrine\\ORM\\Mapping as ORM;",
                "",
                "#[ORM\\Entity]",
                "#[ORM\\Table(name: 'sales_orders')]",
                "class Order",
                "{",
                "    #[ORM\\Id]",
                "    #[ORM\\Column(type: 'integer')]",
                "    private ?int $id = null;",
                "",
                "    #[ORM\\Column(type: 'string', length: 120, nullable: false)]",
                "    private string $reference;",
                "",
                "    #[ORM\\ManyToOne(targetEntity: Customer::class)]",
                "    private ?Customer $customer = null;",
                "}",
            ]))

        with open(os.path.join(self.root, "config", "services.yaml"), "w") as f:
            f.write("parameters:\n    app.support_email: 'help@example.com'\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_symfony_controller_render_resolves_twig_template(self):
        fn = load("framework_nav")
        code = "return $this->render('order/show.html.twig');"
        pt = code.index("order/show")
        call = fn.call_at(code, pt)
        self.assertIsNotNone(call)
        targets = fn.resolve(call[0], call[1], self.root, framework="symfony")
        self.assertEqual(targets, [{"path": self.twig_file, "line": 0}])

    def test_twig_extends_and_path_helper_resolve_to_template_and_attribute_route(self):
        fn = load("framework_nav")
        with open(self.twig_file) as f:
            twig_src = f.read()

        ext_call = fn.call_at(twig_src, twig_src.index("base.html.twig"))
        self.assertIsNotNone(ext_call)
        self.assertEqual(
            fn.resolve(ext_call[0], ext_call[1], self.root, framework="symfony"),
            [{"path": self.base_twig, "line": 0}],
        )

        path_call = fn.call_at(twig_src, twig_src.index("order_show"))
        self.assertIsNotNone(path_call)
        route_targets = fn.resolve(path_call[0], path_call[1], self.root, framework="symfony")
        self.assertEqual(route_targets, [{"path": self.ctrl_file, "line": 8}])

    def test_symfony_get_parameter_resolves_to_services_yaml_line(self):
        fn = load("framework_nav")
        code = "$mail = $this->getParameter('app.support_email');"
        call = fn.call_at(code, code.index("app.support_email"))
        self.assertIsNotNone(call)
        targets = fn.resolve(call[0], call[1], self.root, framework="symfony")
        self.assertEqual(
            targets,
            [{"path": os.path.join(self.root, "config", "services.yaml"), "line": 2}],
        )

    def test_symfony_route_summary_combines_class_and_method_attributes(self):
        fn = load("framework_nav")
        routes = fn.route_summary(self.root)
        self.assertEqual(len(routes), 1)
        self.assertEqual(routes[0]["name"], "order_show")
        self.assertEqual(routes[0]["uri"], "/orders/{id}")
        self.assertEqual(routes[0]["verb"], "GET")
        self.assertEqual(routes[0]["action"], "OrderController::show")

    def test_doctrine_entity_summary_extracts_table_columns_and_relations(self):
        fn = load("framework_nav")
        found = fn.find_model(self.root, "Order")
        self.assertEqual(found, self.entity_file)
        info = fn.model_summary(found)
        self.assertEqual(info["table"], "sales_orders")
        col_names = {c["name"]: c["type"] for c in info.get("columns", [])}
        self.assertEqual(col_names.get("id"), "integer")
        self.assertEqual(col_names.get("reference"), "string(120)")
        rel_names = [r["name"] for r in info.get("relations", [])]
        self.assertIn("customer", rel_names)


class YiiNavigationAndMetadataTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        with open(os.path.join(self.root, "yii"), "w") as f:
            f.write("#!/usr/bin/env php\n")
        os.makedirs(os.path.join(self.root, "controllers"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "views", "order-item"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "models"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "messages", "mk"), exist_ok=True)

        self.ctrl_file = os.path.join(self.root, "controllers", "OrderItemController.php")
        with open(self.ctrl_file, "w") as f:
            f.write("\n".join([
                "<?php",
                "namespace app\\controllers;",
                "class OrderItemController extends \\yii\\web\\Controller",
                "{",
                "    public function actionView($id)",
                "    {",
                "        return $this->render('detail');",
                "    }",
                "}",
            ]))
        self.view_file = os.path.join(self.root, "views", "order-item", "detail.php")
        with open(self.view_file, "w") as f:
            f.write("<div>Detail</div>\n")

        self.model_file = os.path.join(self.root, "models", "Invoice.php")
        with open(self.model_file, "w") as f:
            f.write("\n".join([
                "<?php",
                "namespace app\\models;",
                "class Invoice extends \\yii\\db\\ActiveRecord",
                "{",
                "    public static function tableName()",
                "    {",
                "        return '{{%billing_invoices}}';",
                "    }",
                "    public function getCustomer()",
                "    {",
                "        return $this->hasOne(Customer::class, ['id' => 'customer_id']);",
                "    }",
                "}",
            ]))

        self.msg_file = os.path.join(self.root, "messages", "mk", "app.php")
        with open(self.msg_file, "w") as f:
            f.write("<?php\nreturn [\n    'Save Order' => 'Зачувај нарачка',\n];\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_yii_controller_render_resolves_controller_specific_view_dir(self):
        fn = load("framework_nav")
        code = "return $this->render('detail');"
        call = fn.call_at(code, code.index("detail"))
        targets = fn.resolve(
            call[0], call[1], self.root, framework="yii2", caller_file=self.ctrl_file
        )
        self.assertEqual(targets, [{"path": self.view_file, "line": 0}])

    def test_yii_translation_and_url_route_resolve(self):
        fn = load("framework_nav")
        t_code = "echo Yii::t('app', 'Save Order');"
        t_call = fn.call_at(t_code, t_code.index("Save Order"))
        self.assertIsNotNone(t_call)
        t_targets = fn.resolve(t_call[0], t_call[1], self.root, framework="yii2")
        self.assertEqual(t_targets, [{"path": self.msg_file, "line": 3}])

        u_code = "$url = Url::to(['order-item/view', 'id' => 5]);"
        u_call = fn.call_at(u_code, u_code.index("order-item/view"))
        self.assertIsNotNone(u_call)
        u_targets = fn.resolve(u_call[0], u_call[1], self.root, framework="yii2")
        self.assertEqual(u_targets, [{"path": self.ctrl_file, "line": 5}])

    def test_yii_active_record_model_summary_strips_table_prefix_and_reads_relations(self):
        fn = load("framework_nav")
        found = fn.find_model(self.root, "Invoice")
        self.assertEqual(found, self.model_file)
        info = fn.model_summary(found)
        self.assertEqual(info["table"], "billing_invoices")
        self.assertEqual(info["relations"][0]["kind"], "hasOne")
        self.assertEqual(info["relations"][0]["target"], "Customer")


class ModularLaravelRouteResolveTest(unittest.TestCase):
    def test_laravel_route_helper_resolves_modular_route_file(self):
        fn = load("framework_nav")
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "artisan"), "w") as f:
                f.write("#!/usr/bin/env php\n")
            mod_routes = os.path.join(root, "app", "Modules", "Billing", "Routes")
            os.makedirs(mod_routes, exist_ok=True)
            rfile = os.path.join(mod_routes, "api.php")
            with open(rfile, "w") as f:
                f.write("<?php\nRoute::post('/pay', [PayController::class, 'pay'])->name('billing.pay');\n")

            code = "$url = route('billing.pay');"
            call = fn.call_at(code, code.index("billing.pay"))
            targets = fn.resolve(call[0], call[1], root, framework="laravel")
            self.assertEqual(targets, [{"path": rfile, "line": 2}])


if __name__ == "__main__":
    unittest.main()
