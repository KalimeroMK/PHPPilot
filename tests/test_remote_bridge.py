"""Unit and integration tests for PHPPilot Remote Gateway & SSH Bridge."""
import base64
import json
import os
import shutil
import sys
import tempfile
import unittest
import zlib

from tests.plugin_pkg import load

remote_bridge = load("remote_bridge")
commands_remote = load("commands_remote")
laravel_artisan = load("laravel_artisan")
php_quality = load("php_quality")
php_repl = load("php_repl")
php_formatter = load("php_formatter")
php_debug = load("php_debug")


class RemoteSpecParsingTest(unittest.TestCase):
    def test_parses_full_ssh_uri_with_user_and_port(self):
        spec = remote_bridge.parse_remote_spec("ssh://deploy@10.20.30.40:2222/srv/code/zitcha")
        self.assertEqual(spec.user, "deploy")
        self.assertEqual(spec.host, "10.20.30.40")
        self.assertEqual(spec.port, 2222)
        self.assertEqual(spec.remote_path, "/srv/code/zitcha")
        self.assertEqual(spec.ssh_destination, "deploy@10.20.30.40")
        self.assertEqual(spec.uri, "ssh://deploy@10.20.30.40:2222/srv/code/zitcha")
        self.assertEqual(spec.project_name, "zitcha")

    def test_parses_scp_style_target(self):
        spec = remote_bridge.parse_remote_spec("root@prod.example.com:/var/www/laravel")
        self.assertEqual(spec.user, "root")
        self.assertEqual(spec.host, "prod.example.com")
        self.assertEqual(spec.port, 22)
        self.assertEqual(spec.remote_path, "/var/www/laravel")
        self.assertEqual(spec.uri, "ssh://root@prod.example.com/var/www/laravel")

    def test_parses_dict_specification_with_port_forwards(self):
        spec = remote_bridge.parse_remote_spec({
            "host": "devbox.internal",
            "user": "zoran",
            "port": 2200,
            "remote_path": "/home/zoran/app",
            "forward_xdebug": True,
            "xdebug_port": 9003,
            "port_forwards": ["8000:127.0.0.1:8000"],
        })
        self.assertEqual(spec.uri, "ssh://zoran@devbox.internal:2200/home/zoran/app")
        ssh_cmd = remote_bridge.build_ssh_agent_command(spec)
        self.assertIn("-p", ssh_cmd)
        self.assertIn("2200", ssh_cmd)
        self.assertIn("-R", ssh_cmd)
        self.assertIn("9003:127.0.0.1:9003", ssh_cmd)
        self.assertIn("-L", ssh_cmd)
        self.assertIn("8000:127.0.0.1:8000", ssh_cmd)

    def test_bootstrap_payload_decompresses_to_valid_python(self):
        payload = remote_bridge._agent_bootstrap_payload()
        raw_src = zlib.decompress(base64.b64decode(payload)).decode("utf-8")
        compile(raw_src, "remote_agent.py", "exec")
        self.assertIn("class RemoteAgentServer", raw_src)

    def test_build_ssh_pty_command_cd_into_remote_project(self):
        spec = remote_bridge.parse_remote_spec("ssh://root@10.0.0.5/srv/code/my-app")
        pty_cmd = remote_bridge.build_ssh_pty_command(spec)
        self.assertEqual(pty_cmd[0], "ssh")
        self.assertIn("-t", pty_cmd)
        self.assertIn("root@10.0.0.5", pty_cmd)
        self.assertIn("cd /srv/code/my-app", pty_cmd[-1])

    def test_invalid_remote_uri_raises_value_error(self):
        with self.assertRaises(ValueError):
            remote_bridge.parse_remote_spec("not-an-ssh-uri")


class RemoteAgentAndGatewayIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="phppilot_remote_test_")
        self.remote_root = os.path.join(self.tmp_dir, "remote_srv")
        self.cache_root = os.path.join(self.tmp_dir, "local_cache")
        os.makedirs(os.path.join(self.remote_root, "app", "Models"), exist_ok=True)
        os.makedirs(os.path.join(self.remote_root, "routes"), exist_ok=True)
        os.makedirs(os.path.join(self.remote_root, "vendor", "autoload_ignore"), exist_ok=True)

        with open(os.path.join(self.remote_root, "artisan"), "w", encoding="utf-8") as f:
            f.write("#!/usr/bin/env php\n<?php echo 'artisan';\n")
        with open(os.path.join(self.remote_root, "composer.json"), "w", encoding="utf-8") as f:
            json.dump({"require": {"laravel/framework": "^11.0"}}, f)
        with open(os.path.join(self.remote_root, "app", "Models", "User.php"), "w", encoding="utf-8") as f:
            f.write("<?php\nnamespace App\\Models;\nclass User {}\n")
        with open(os.path.join(self.remote_root, "routes", "web.php"), "w", encoding="utf-8") as f:
            f.write("<?php\nRoute::get('/dashboard', 'DashboardController@index');\n")
        with open(os.path.join(self.remote_root, "vendor", "autoload_ignore", "skip.php"), "w", encoding="utf-8") as f:
            f.write("<?php // should be skipped\n")

    def tearDown(self):
        remote_bridge.clear_all_gateways()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _make_connected_session(self, use_subprocess=False):
        spec = remote_bridge.RemoteTargetSpec(
            host="test.remote.local",
            user="dev",
            port=22,
            remote_path=self.remote_root,
        )
        if use_subprocess:
            agent_script = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "bridge",
                "remote_agent.py",
            )
            transport = remote_bridge.SubprocessRpcTransport([sys.executable, "-u", agent_script, self.remote_root])
        else:
            transport = remote_bridge.DirectAgentTransport(self.remote_root)
        session = remote_bridge.RemoteGatewaySession(spec, transport=transport, cache_root=self.cache_root)
        session.connect()
        return session

    def test_connect_and_sync_workspace_over_real_stdio_subprocess(self):
        session = self._make_connected_session(use_subprocess=True)
        try:
            self.assertTrue(session.is_connected())
            self.assertEqual(session.server_info.get("framework"), "laravel")

            stats = session.sync_workspace()
            self.assertEqual(stats["total"], 4)  # artisan, composer.json, User.php, web.php (vendor skipped)
            self.assertEqual(stats["synced"], 4)
            self.assertTrue(os.path.isfile(os.path.join(session.local_root, "app", "Models", "User.php")))
            self.assertFalse(os.path.exists(os.path.join(session.local_root, "vendor")))

            # Second sync with no changes should report 0 synced, 4 unchanged
            stats2 = session.sync_workspace()
            self.assertEqual(stats2["synced"], 0)
            self.assertEqual(stats2["unchanged"], 4)
        finally:
            session.disconnect()

    def test_push_file_and_detect_remote_changes(self):
        session = self._make_connected_session()
        session.sync_workspace()

        local_user = os.path.join(session.local_root, "app", "Models", "User.php")
        new_code = "<?php\nnamespace App\\Models;\nclass User { public string $name = 'Zoran'; }\n"
        res = session.push_file(local_user, content=new_code)
        self.assertTrue(res.get("ok"))

        with open(os.path.join(self.remote_root, "app", "Models", "User.php"), "r", encoding="utf-8") as rf:
            self.assertEqual(rf.read(), new_code)

        # Pushing identical content again is a fast no-op
        res_noop = session.push_file(local_user, content=new_code)
        self.assertTrue(res_noop.get("unchanged"))

        # Modify file directly on remote server and verify refresh_if_remote_changed pulls it
        remote_updated = "<?php\nnamespace App\\Models;\nclass User { public int $id = 42; }\n"
        with open(os.path.join(self.remote_root, "app", "Models", "User.php"), "w", encoding="utf-8") as rf:
            rf.write(remote_updated)

        refresh = session.refresh_if_remote_changed(local_user)
        self.assertTrue(refresh.get("changed"))
        with open(local_user, "r", encoding="utf-8") as lf:
            self.assertEqual(lf.read(), remote_updated)

    def test_path_traversal_outside_project_root_is_rejected(self):
        session = self._make_connected_session()
        with self.assertRaises(RuntimeError):
            session.transport.call("read_file", {"path": "../../etc/passwd"})

    def test_remote_search_text_maps_local_and_remote_paths(self):
        session = self._make_connected_session()
        session.sync_workspace()
        matches = session.search_text("DashboardController")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["path"], "routes/web.php")
        self.assertEqual(matches[0]["local_path"], os.path.join(session.local_root, "routes", "web.php"))

    def test_transparent_runner_hooks_for_artisan_quality_and_repl(self):
        session = self._make_connected_session()
        session.sync_workspace()

        # Verify get_gateway_for_path resolves both local mirror root and subfiles
        self.assertIs(remote_bridge.get_gateway_for_path(session.local_root), session)
        self.assertIs(
            remote_bridge.get_gateway_for_path(os.path.join(session.local_root, "app", "Models", "User.php")),
            session,
        )

        # Execute Python one-liner via laravel_artisan.run routed automatically to remote server
        ok, out, err = laravel_artisan.run(
            session.local_root,
            ["-c", "import os; print(os.path.basename(os.getcwd()))"],
            command=sys.executable,
        )
        self.assertTrue(ok, err)
        self.assertEqual(out.strip(), "remote_srv")

        # Verify php_debug.build_configurations includes Remote SSH Bridge Xdebug mapping
        configs, _warnings = php_debug.build_configurations(session.local_root)
        remote_cfgs = [c for c in configs if c.get("name") == "Listen for Xdebug (Remote SSH Bridge)"]
        self.assertEqual(len(remote_cfgs), 1)
        self.assertEqual(
            remote_cfgs[0]["pathMappings"],
            {self.remote_root: "${workspaceFolder}"},
        )

    def test_saved_remote_hosts_persistence(self):
        hist_file = os.path.join(self.tmp_dir, "remote_hosts.json")
        spec1 = remote_bridge.parse_remote_spec("ssh://root@host1.example.com/srv/app1")
        spec2 = remote_bridge.parse_remote_spec("ssh://deploy@host2.example.com:2222/srv/app2")
        remote_bridge.save_remote_host(spec1, history_file=hist_file)
        remote_bridge.save_remote_host(spec2, history_file=hist_file)
        loaded = remote_bridge.load_saved_remote_hosts(history_file=hist_file)
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0]["uri"], spec2.uri)
        self.assertEqual(loaded[1]["uri"], spec1.uri)

    def test_list_files_skips_ds_store_and_prioritizes_source_dirs_ahead_of_public(self):
        os.makedirs(os.path.join(self.remote_root, "public", "assets"), exist_ok=True)
        os.makedirs(os.path.join(self.remote_root, "tests", "Feature"), exist_ok=True)
        with open(os.path.join(self.remote_root, ".DS_Store"), "w", encoding="utf-8") as f:
            f.write("junk")
        with open(os.path.join(self.remote_root, "public", "assets", "app.js"), "w", encoding="utf-8") as f:
            f.write("console.log(1);")
        with open(os.path.join(self.remote_root, "tests", "Feature", "OrderTest.php"), "w", encoding="utf-8") as f:
            f.write("<?php // test")

        session = self._make_connected_session()
        listed = session.list_remote_files(max_files=10000)
        paths = [entry["path"] for entry in listed]
        self.assertNotIn(".DS_Store", paths)
        self.assertIn("routes/web.php", paths)
        self.assertIn("tests/Feature/OrderTest.php", paths)
        self.assertIn("public/assets/app.js", paths)
        # Source dirs (app, routes, tests) must appear before deprioritized public/
        self.assertLess(paths.index("routes/web.php"), paths.index("public/assets/app.js"))
        self.assertLess(paths.index("tests/Feature/OrderTest.php"), paths.index("public/assets/app.js"))

    def test_phpstan_and_formatter_map_remote_paths_and_detect_remote_tools(self):
        session = self._make_connected_session()
        session.server_info["has_pint"] = True
        session.server_info["has_phpstan"] = True

        # Remote Pint detected without pint.json or local vendor/bin/pint
        tool_name, argv, _is_docker = php_formatter._detect_formatter_argv(
            session.local_root,
            "app/Models/User.php",
            {"php_pint": True},
        )
        self.assertEqual(tool_name, "pint")
        self.assertEqual(argv[0], "./vendor/bin/pint")

        # Remote PHPStan absolute path mapped back to local mirror path
        remote_web = self.remote_root.rstrip("/") + "/routes/web.php"
        fake_json = json.dumps({
            "files": {
                remote_web: {
                    "messages": [{"line": 12, "message": "Undefined variable $foo", "identifier": "variable.undefined"}]
                }
            }
        })
        findings, err = php_quality.phpstan(
            session.local_root,
            runner=lambda _r, _a, _t: (1, fake_json, ""),
        )
        self.assertEqual(err, "")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["file"], os.path.join(session.local_root, "routes", "web.php"))
        report = php_quality.format_report({"phpstan": findings}, root=session.local_root)
        self.assertIn("routes/web.php:12", report)

    def test_terminal_color_scheme_waits_for_sublime_find_resources_indexing(self):
        import sublime
        ct = load("commands_terminal")

        class DummySettings:
            def __init__(self):
                self.data = {}
            def set(self, k, v):
                self.data[k] = v
            def get(self, k, d=None):
                return self.data.get(k, d)

        class DummyView:
            def __init__(self):
                self._s = DummySettings()
            def is_valid(self):
                return True
            def settings(self):
                return self._s

        orig_find = getattr(sublime, "find_resources", None)
        orig_timeout = sublime.set_timeout
        try:
            calls = {"count": 0}
            target_scheme = "Packages/PHPPilot/ClaudeTerminalAuto.hidden-color-scheme"

            def fake_find_resources(name):
                calls["count"] += 1
                # Not indexed on first check, indexed on second check
                if calls["count"] >= 2:
                    return [target_scheme]
                return []

            scheduled = []
            sublime.find_resources = fake_find_resources
            sublime.set_timeout = lambda cb, _ms: scheduled.append(cb)

            v = DummyView()
            applied_immediately = ct._apply_color_scheme_when_indexed(v, target_scheme, retries=3)
            self.assertFalse(applied_immediately)
            self.assertEqual(v.settings().get("color_scheme"), ct._DEFAULT_TERMINAL_SCHEME)
            self.assertEqual(len(scheduled), 1)

            # Now run the scheduled retry after FSEvents indexes the file
            scheduled[0]()
            self.assertEqual(v.settings().get("color_scheme"), target_scheme)
        finally:
            sublime.set_timeout = orig_timeout
            if orig_find is not None:
                sublime.find_resources = orig_find
            elif hasattr(sublime, "find_resources"):
                delattr(sublime, "find_resources")

    def test_attach_folder_replaces_previous_remote_mirror_and_hides_marker_file(self):
        class DummyWindow:
            def __init__(self, pdata):
                self._pdata = pdata
            def project_data(self):
                return self._pdata
            def set_project_data(self, data):
                self._pdata = data

        old_remote = os.path.join(remote_bridge.DEFAULT_CACHE_ROOT, "10.0.0.1_22", "old_11111111")
        new_remote = os.path.join(remote_bridge.DEFAULT_CACHE_ROOT, "10.0.0.1_22", "new_22222222")
        win = DummyWindow({
            "folders": [
                {"path": old_remote, "name": "old [root@10.0.0.1]"},
                {"path": "/Users/dev/local-notes"},
            ]
        })
        spec = remote_bridge.parse_remote_spec("ssh://root@10.0.0.1/srv/code/new")
        commands_remote._attach_folder_to_window(win, new_remote, spec)
        folders = win.project_data()["folders"]
        self.assertEqual(len(folders), 2)
        self.assertEqual(folders[0]["path"], new_remote)
        self.assertEqual(folders[0]["file_exclude_patterns"], [".phppilot-remote.json"])
        self.assertEqual(folders[1]["path"], "/Users/dev/local-notes")

    def test_multi_project_parent_mount_round_robin_skeleton_and_subfolders_named_yii(self):
        parent_root = os.path.join(self.tmp_dir, "parent_srv_code")
        # Create a subfolder named 'yii' (directory, NOT a yii binary file) and 'alpha_big' + 'zitcha'
        os.makedirs(os.path.join(parent_root, "yii", "src"), exist_ok=True)
        os.makedirs(os.path.join(parent_root, "alpha_big", "deep"), exist_ok=True)
        os.makedirs(os.path.join(parent_root, "zitcha", "app"), exist_ok=True)
        os.makedirs(os.path.join(parent_root, "empty_project", "config"), exist_ok=True)
        os.makedirs(os.path.join(parent_root, ".cache"), exist_ok=True)
        os.makedirs(os.path.join(parent_root, "worktrees"), exist_ok=True)

        with open(os.path.join(parent_root, ".cache", "ignored.php"), "w", encoding="utf-8") as f:
            f.write("<?php // skipped")
        for idx in range(20):
            with open(os.path.join(parent_root, "alpha_big", "deep", "File{}.php".format(idx)), "w", encoding="utf-8") as f:
                f.write("<?php // alpha")
        with open(os.path.join(parent_root, "zitcha", "app", "Order.php"), "w", encoding="utf-8") as f:
            f.write("<?php // zitcha")
        with open(os.path.join(parent_root, "yii", "src", "Widget.php"), "w", encoding="utf-8") as f:
            f.write("<?php // yii dir")

        spec = remote_bridge.RemoteTargetSpec(
            host="parent.remote.local",
            user="root",
            port=22,
            remote_path=parent_root,
        )
        transport = remote_bridge.DirectAgentTransport(parent_root)
        session = remote_bridge.RemoteGatewaySession(spec, transport=transport, cache_root=self.cache_root)
        info = session.connect()
        # A directory named 'yii' must NOT be detected as the yii2 binary
        self.assertEqual(info["framework"], "php")

        # Sync with a tight max_files=6 budget: round-robin must still include zitcha and yii!
        stats = session.sync_workspace(max_files=6)
        self.assertTrue(stats["truncated"])
        self.assertTrue(os.path.isfile(os.path.join(session.local_root, "zitcha", "app", "Order.php")))
        self.assertTrue(os.path.isfile(os.path.join(session.local_root, "yii", "src", "Widget.php")))
        # Directory skeleton up to depth 2 is created even for empty_project/config
        self.assertTrue(os.path.isdir(os.path.join(session.local_root, "empty_project", "config")))
        self.assertFalse(os.path.exists(os.path.join(session.local_root, ".cache")))

    def test_dynamic_subproject_vendor_bin_in_exec_and_format_php(self):
        parent_root = os.path.join(self.tmp_dir, "parent_multi")
        sub_proj = os.path.join(parent_root, "sub_laravel")
        vendor_bin = os.path.join(sub_proj, "vendor", "bin")
        os.makedirs(vendor_bin, exist_ok=True)
        os.makedirs(os.path.join(sub_proj, "app"), exist_ok=True)
        with open(os.path.join(sub_proj, "composer.json"), "w", encoding="utf-8") as f:
            f.write("{}")

        # Create a fake executable `pint` inside sub_laravel/vendor/bin/pint
        pint_script = os.path.join(vendor_bin, "pint")
        with open(pint_script, "w", encoding="utf-8") as f:
            f.write("#!{}\nimport sys\np = sys.argv[1]\nopen(p, 'w').write('<?php\\n// formatted by subproject pint\\n')\n".format(sys.executable))
        os.chmod(pint_script, 0o755)

        spec = remote_bridge.RemoteTargetSpec(
            host="multi.remote.local",
            user="root",
            port=22,
            remote_path=parent_root,
        )
        session = remote_bridge.RemoteGatewaySession(
            spec,
            transport=remote_bridge.DirectAgentTransport(parent_root),
            cache_root=self.cache_root,
        )
        session.connect()
        session.sync_workspace()

        target_local_file = os.path.join(session.local_root, "sub_laravel", "app", "Demo.php")
        formatted = php_formatter.format_php_source(
            os.path.join(session.local_root, "sub_laravel"),
            "<?php echo 1;",
            file_path=target_local_file,
        )
        self.assertEqual(formatted, "<?php\n// formatted by subproject pint\n")


if __name__ == "__main__":
    unittest.main()
