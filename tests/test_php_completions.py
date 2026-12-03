"""Tests for Phase 2: Live Framework String Autocomplete (Laravel, Symfony, Yii)."""
import os
import tempfile
import unittest

from tests.plugin_pkg import load


class PhpFrameworkCompletionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_laravel_route_view_component_and_config_completions_with_dot_prefix_handling(self):
        pc = load("php_completions")
        with open(os.path.join(self.root, "artisan"), "w") as f:
            f.write("#!/usr/bin/env php\n")
        os.makedirs(os.path.join(self.root, "routes"), exist_ok=True)
        with open(os.path.join(self.root, "routes", "api.php"), "w") as f:
            f.write("<?php\nRoute::get('/v1/orders', [OrderController::class, 'index'])->name('orders.index');\n")

        os.makedirs(os.path.join(self.root, "resources", "views", "emails"), exist_ok=True)
        with open(os.path.join(self.root, "resources", "views", "emails", "invoice.blade.php"), "w") as f:
            f.write("<h1>Invoice</h1>\n")

        os.makedirs(os.path.join(self.root, "resources", "views", "components", "forms"), exist_ok=True)
        with open(os.path.join(self.root, "resources", "views", "components", "forms", "input.blade.php"), "w") as f:
            f.write("<input />\n")

        os.makedirs(os.path.join(self.root, "config"), exist_ok=True)
        with open(os.path.join(self.root, "config", "modules.php"), "w") as f:
            f.write("<?php\nreturn [\n    'namespace' => 'App\\\\Modules',\n    'cache_ttl' => 3600,\n];\n")

        # 1. route('ord -> full completion 'orders.index'
        r_items = pc.completions_for_line(
            "return redirect()->to(route('ord", "ord", self.root, "laravel"
        )
        self.assertTrue(any(it["insert"] == "orders.index" for it in r_items))

        # 2. config('modules. -> sublime_prefix is "", must insert ONLY 'namespace', NOT 'modules.namespace'!
        c_items = pc.completions_for_line(
            "$ns = config('modules.", "", self.root, "laravel"
        )
        inserts = [it["insert"] for it in c_items]
        self.assertIn("namespace", inserts)
        self.assertNotIn("modules.namespace", inserts)

        # 3. view('emails. -> inserts 'invoice'
        v_items = pc.completions_for_line(
            "return view('emails.", "", self.root, "laravel"
        )
        self.assertIn("invoice", [it["insert"] for it in v_items])

        # 4. <x-forms. -> inserts 'input'
        x_items = pc.completions_for_line(
            "<x-forms.", "", self.root, "laravel"
        )
        self.assertIn("input", [it["insert"] for it in x_items])

    def test_symfony_twig_and_route_completions(self):
        pc = load("php_completions")
        os.makedirs(os.path.join(self.root, "bin"), exist_ok=True)
        with open(os.path.join(self.root, "bin", "console"), "w") as f:
            f.write("#!/usr/bin/env php\n")
        os.makedirs(os.path.join(self.root, "templates", "checkout"), exist_ok=True)
        with open(os.path.join(self.root, "templates", "checkout", "cart.html.twig"), "w") as f:
            f.write("<div>Cart</div>\n")
        os.makedirs(os.path.join(self.root, "src", "Controller"), exist_ok=True)
        with open(os.path.join(self.root, "src", "Controller", "CheckoutController.php"), "w") as f:
            f.write("<?php\nclass CheckoutController {\n    #[Route('/cart', name: 'checkout_cart')]\n    public function cart() {}\n}\n")

        t_items = pc.completions_for_line(
            "return $this->render('checkout/", "", self.root, "symfony"
        )
        self.assertIn("cart.html.twig", [it["insert"] for it in t_items])

        p_items = pc.completions_for_line(
            "<a href=\"{{ path('check", "check", self.root, "symfony"
        )
        self.assertIn("checkout_cart", [it["insert"] for it in p_items])

    def test_yii_route_and_controller_view_completions(self):
        pc = load("php_completions")
        with open(os.path.join(self.root, "yii"), "w") as f:
            f.write("#!/usr/bin/env php\n")
        os.makedirs(os.path.join(self.root, "controllers"), exist_ok=True)
        ctrl = os.path.join(self.root, "controllers", "SiteController.php")
        with open(ctrl, "w") as f:
            f.write("<?php\nclass SiteController {\n    public function actionLogin() {}\n}\n")
        os.makedirs(os.path.join(self.root, "views", "site"), exist_ok=True)
        with open(os.path.join(self.root, "views", "site", "login.php"), "w") as f:
            f.write("<form></form>\n")

        u_items = pc.completions_for_line(
            "Url::to(['si", "si", self.root, "yii2", caller_file=ctrl
        )
        self.assertIn("site/login", [it["insert"] for it in u_items])

        v_items = pc.completions_for_line(
            "return $this->render('lo", "lo", self.root, "yii2", caller_file=ctrl
        )
        self.assertIn("login", [it["insert"] for it in v_items])


if __name__ == "__main__":
    unittest.main()
