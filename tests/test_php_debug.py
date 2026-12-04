"""Tests for the Xdebug integration.

The Debugger package is not installed in CI, so every path through here is
exercised against fakes. That is also the point of the design: php_debug never
imports Debugger at module level, so PHPPilot loads fine without it.
"""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.mock_sublime import sublime  # noqa: E402  installs the mock
from tests.plugin_pkg import load  # noqa: E402

php_debug = load("php_debug")


def _project(files=(), composer=""):
    root = tempfile.mkdtemp()
    for rel in files:
        path = os.path.join(root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("")
    if composer:
        with open(os.path.join(root, "composer.json"), "w") as f:
            f.write(composer)
    return root


def _names(configs):
    return [c["name"] for c in configs]


class RequirementsTest(unittest.TestCase):
    """Every lookup is injected: a real /usr/local/bin/node on the CI runner
    used to answer a test that had asked for a machine with no node."""

    NO_NODE = {"which": lambda n: None, "is_executable": lambda p: False}

    def test_missing_lists_both_when_nothing_is_there(self):
        missing = php_debug.missing_requirements(installed=lambda p: False, **self.NO_NODE)
        self.assertEqual(len(missing), 2)
        self.assertIn("Debugger package", missing)

    def test_nothing_missing_when_both_present(self):
        self.assertEqual(php_debug.missing_requirements(
            installed=lambda p: True, which=lambda n: "/usr/bin/node"), [])

    def test_node_found_on_path(self):
        self.assertTrue(php_debug.node_available(which=lambda n: "/usr/bin/node"))

    def test_node_absent(self):
        self.assertFalse(php_debug.node_available(**self.NO_NODE))

    def test_node_found_in_a_fallback_directory(self):
        """A GUI-launched editor often has a thinner PATH than a shell."""
        seen = []
        found = php_debug.node_available(
            which=lambda n: None,
            is_executable=lambda p: seen.append(p) or p.endswith("/opt/homebrew/bin/node"))
        self.assertTrue(found)
        self.assertTrue(seen)

    def test_the_tilde_in_a_fallback_directory_is_expanded(self):
        checked = []
        php_debug.node_available(which=lambda n: None,
                                 is_executable=lambda p: checked.append(p) or False)
        self.assertTrue(all(not p.startswith("~") for p in checked), checked)


class BuildConfigurationsTest(unittest.TestCase):
    def tearDown(self):
        for root in getattr(self, "_roots", []):
            shutil.rmtree(root, ignore_errors=True)

    def _make(self, **kwargs):
        root = _project(**kwargs)
        self._roots = getattr(self, "_roots", []) + [root]
        return root

    def test_plain_php_project_gets_the_two_universal_entries(self):
        root = self._make(composer="{}")
        configs, warnings = php_debug.build_configurations(root)
        self.assertEqual(_names(configs), ["Listen for Xdebug", "Debug current file"])
        self.assertEqual(warnings, [])

    def test_listen_uses_the_xdebug_3_port(self):
        root = self._make(composer="{}")
        configs, _ = php_debug.build_configurations(root)
        self.assertEqual(configs[0]["port"], 9003)
        self.assertEqual(configs[0]["type"], "php")

    def test_laravel_gets_an_artisan_entry(self):
        root = self._make(files=["artisan"], composer='{"require":{"laravel/framework":"^11"}}')
        configs, _ = php_debug.build_configurations(root)
        self.assertIn("Debug artisan command", _names(configs))

    def test_configurations_use_no_variable_the_debugger_cannot_expand(self):
        """It expands ${...} against Sublime's variables and raises on the rest."""
        import re
        root = self._make(files=["artisan", "vendor/bin/pest", "docker-compose.yml"],
                          composer='{"require":{"laravel/sail":"^1"}}')
        configs, _ = php_debug.build_configurations(root)
        allowed = {"file", "folder", "workspaceFolder", "workspaceRoot", "packages",
                   "file_path", "file_name", "file_base_name", "project", "project_path"}
        found = set()
        for config in configs:
            for value in re.findall(r"\$\{([^}]*)\}", repr(config)):
                found.add(value)
        self.assertEqual(found - allowed, set())

    def test_symfony_gets_a_console_entry(self):
        root = self._make(files=["bin/console"],
                          composer='{"require":{"symfony/framework-bundle":"^7"}}')
        configs, _ = php_debug.build_configurations(root)
        self.assertIn("Debug bin/console command", _names(configs))

    def test_yii_gets_a_yii_entry(self):
        root = self._make(files=["yii"], composer='{"require":{"yiisoft/yii2":"^2"}}')
        configs, _ = php_debug.build_configurations(root)
        self.assertIn("Debug yii command", _names(configs))

    def test_a_framework_without_its_script_gets_no_console_entry(self):
        """detect_php_framework also matches on composer.json alone."""
        root = self._make(composer='{"require":{"laravel/framework":"^11"}}')
        configs, _ = php_debug.build_configurations(root)
        self.assertNotIn("Debug artisan command", _names(configs))

    def test_pest_is_preferred_over_phpunit(self):
        root = self._make(files=["vendor/bin/pest", "vendor/bin/phpunit"], composer="{}")
        configs, _ = php_debug.build_configurations(root)
        self.assertIn("Debug Pest (current file)", _names(configs))
        self.assertNotIn("Debug PHPUnit (current file)", _names(configs))

    def test_phpunit_alone(self):
        root = self._make(files=["vendor/bin/phpunit"], composer="{}")
        configs, _ = php_debug.build_configurations(root)
        self.assertIn("Debug PHPUnit (current file)", _names(configs))

    def test_no_test_entry_without_a_runner(self):
        root = self._make(composer="{}")
        configs, _ = php_debug.build_configurations(root)
        self.assertTrue(configs)
        for name in _names(configs):
            self.assertNotIn("Debug PHPUnit", name)
            self.assertNotIn("Debug Pest", name)

    def test_sail_adds_the_container_path_mapping(self):
        root = self._make(files=["artisan", "docker-compose.yml"],
                          composer='{"require":{"laravel/sail":"^1"}}')
        configs, warnings = php_debug.build_configurations(root)
        sail = [c for c in configs if c["name"] == "Listen for Xdebug (Sail)"]
        self.assertEqual(len(sail), 1)
        self.assertEqual(sail[0]["pathMappings"], {"/var/www/html": "${workspaceFolder}"})
        self.assertEqual(warnings, [], "Sail's document root is known, so no warning")

    def test_plain_docker_adds_a_mapping_and_says_to_check_it(self):
        root = self._make(files=["docker-compose.yml"], composer="{}")
        configs, warnings = php_debug.build_configurations(root)
        self.assertIn("Listen for Xdebug (Docker)", _names(configs))
        self.assertEqual(len(warnings), 1)
        self.assertIn("pathMappings", warnings[0])

    def test_every_generated_entry_is_marked_as_ours(self):
        root = self._make(files=["artisan", "vendor/bin/pest"],
                          composer='{"require":{"laravel/sail":"^1"}}')
        configs, _ = php_debug.build_configurations(root)
        self.assertTrue(all(c.get("phppilot") for c in configs))


class MergeConfigurationsTest(unittest.TestCase):
    def test_everything_is_added_to_an_empty_project(self):
        merged, added, kept = php_debug.merge_configurations(
            None, [{"name": "a", "phppilot": True}])
        self.assertEqual(added, ["a"])
        self.assertEqual(merged, [{"name": "a", "phppilot": True}])

    def test_a_hand_written_entry_is_never_touched(self):
        mine = {"name": "Listen for Xdebug", "type": "php", "port": 9000}
        merged, added, kept = php_debug.merge_configurations(
            [mine], [{"name": "Listen for Xdebug", "port": 9003, "phppilot": True}])
        self.assertEqual(merged, [mine], "the user's port 9000 survives")
        self.assertEqual(added, [])
        self.assertEqual(kept, ["Listen for Xdebug"])

    def test_our_own_entry_is_refreshed(self):
        old = {"name": "Listen for Xdebug", "port": 9000, "phppilot": True}
        new = {"name": "Listen for Xdebug", "port": 9003, "phppilot": True}
        merged, added, kept = php_debug.merge_configurations([old], [new])
        self.assertEqual(merged, [new])
        self.assertEqual(kept, ["Listen for Xdebug"])

    def test_unrelated_entries_are_preserved_and_ordered_first(self):
        other = {"name": "Debug Node thing", "type": "node"}
        merged, added, _ = php_debug.merge_configurations(
            [other], [{"name": "Listen for Xdebug", "phppilot": True}])
        self.assertEqual(merged[0], other)
        self.assertEqual(added, ["Listen for Xdebug"])

    def test_running_twice_adds_nothing_the_second_time(self):
        generated = [{"name": "Listen for Xdebug", "phppilot": True}]
        merged, _, _ = php_debug.merge_configurations([], generated)
        merged2, added2, _ = php_debug.merge_configurations(merged, generated)
        self.assertEqual(added2, [])
        self.assertEqual(len(merged2), 1)


class ApplyConfigurationsTest(unittest.TestCase):
    def setUp(self):
        self.root = _project(files=["artisan"], composer='{"require":{"laravel/framework":"^11"}}')
        self.addCleanup(shutil.rmtree, self.root, True)
        self.window = MagicMock()
        self.window.folders.return_value = [self.root]
        self.stored = {}
        self.window.project_data.side_effect = lambda: dict(self.stored)
        self.window.set_project_data.side_effect = lambda d: self.stored.update(d)

    def test_configurations_land_at_the_top_level_of_the_project_file(self):
        """Debugger reads debugger_configurations from project_data, not settings."""
        result = php_debug.apply_configurations(self.window)
        self.assertIn("debugger_configurations", self.stored)
        self.assertIn("Debug artisan command", _names(self.stored["debugger_configurations"]))
        self.assertEqual(result["total"], len(self.stored["debugger_configurations"]))

    def test_other_project_keys_survive(self):
        self.stored["folders"] = [{"path": "."}]
        php_debug.apply_configurations(self.window)
        self.assertEqual(self.stored["folders"], [{"path": "."}])

    def test_no_folder_is_an_error_not_a_crash(self):
        window = MagicMock()
        window.folders.return_value = []
        self.assertIn("error", php_debug.apply_configurations(window))


class FakeFrame:
    def __init__(self, name, path, line):
        self.name = name
        self.source = type("S", (), {"path": path, "name": os.path.basename(path)})()
        self.line = line


class FakeFuture:
    def __init__(self, value=None, done=True):
        self._value, self._done = value, done

    def done(self):
        return self._done

    def result(self):
        return self._value


class FakeThread:
    def __init__(self, frames=None, done=True, reason="breakpoint"):
        self._children = FakeFuture(frames or [], done) if frames is not None else None
        self.stopped_reason = reason


class FakeSession:
    def __init__(self, paused=True, thread=None, frame=None, variables=None):
        self.is_paused = paused
        self.selected_thread = thread
        self.selected_frame = frame
        self.threads = [thread] if thread else []
        self.variables = variables or []
        self.evaluated = []

    async def evaluate_expression(self, expression, context):
        self.evaluated.append((expression, context))
        return type("R", (), {"result": "42", "type": "int"})()


def _debugger_module_for(session):
    mod = MagicMock()
    mod.Debugger.get.return_value = type("D", (), {"session": session, "sessions": []})()
    return mod


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.window = MagicMock()
        self._orig = php_debug.is_debugger_installed
        php_debug.is_debugger_installed = lambda installed=None: True
        self.addCleanup(setattr, php_debug, "is_debugger_installed", self._orig)

    def test_package_missing_is_said_plainly(self):
        php_debug.is_debugger_installed = lambda installed=None: False
        out = php_debug.status(self.window)
        self.assertFalse(out["installed"])
        self.assertIn("not installed", out["summary"])

    def test_no_session(self):
        mod = MagicMock()
        mod.Debugger.get.return_value = None
        out = php_debug.status(self.window, debugger_module=mod)
        self.assertFalse(out["running"])

    def test_running_but_not_paused(self):
        out = php_debug.status(self.window,
                               debugger_module=_debugger_module_for(FakeSession(paused=False)))
        self.assertTrue(out["running"])
        self.assertFalse(out["paused"])
        self.assertIn("not paused", out["summary"])

    def test_paused_reports_the_frame(self):
        frame = FakeFrame("OrderController@store", "/srv/app/Http/OrderController.php", 42)
        session = FakeSession(thread=FakeThread([frame]), frame=frame)
        out = php_debug.status(self.window, debugger_module=_debugger_module_for(session))
        self.assertTrue(out["paused"])
        self.assertEqual(out["frame"], "/srv/app/Http/OrderController.php:42")
        self.assertIn("breakpoint", out["summary"])


class StackTest(unittest.TestCase):
    def setUp(self):
        self.window = MagicMock()

    def test_no_session(self):
        mod = MagicMock()
        mod.Debugger.get.return_value = None
        self.assertIn("error", php_debug.stack(self.window, debugger_module=mod))

    def test_running_session_has_no_stack(self):
        out = php_debug.stack(self.window,
                              debugger_module=_debugger_module_for(FakeSession(paused=False)))
        self.assertIn("running", out["error"])

    def test_frames_are_numbered_with_their_location(self):
        frames = [FakeFrame("store", "/srv/a.php", 10), FakeFrame("handle", "/srv/b.php", 3)]
        session = FakeSession(thread=FakeThread(frames))
        out = php_debug.stack(self.window, debugger_module=_debugger_module_for(session))
        self.assertEqual(out["frames"], 2)
        self.assertIn("#0 store  /srv/a.php:10", out["summary"])
        self.assertIn("#1 handle  /srv/b.php:3", out["summary"])

    def test_limit_is_honoured(self):
        frames = [FakeFrame("f{}".format(i), "/srv/a.php", i) for i in range(30)]
        session = FakeSession(thread=FakeThread(frames))
        out = php_debug.stack(self.window, limit=3,
                              debugger_module=_debugger_module_for(session))
        self.assertEqual(out["frames"], 30)
        self.assertEqual(len(out["summary"].splitlines()), 3)

    def test_an_unfetched_stack_says_so_instead_of_blocking(self):
        session = FakeSession(thread=FakeThread([], done=False))
        out = php_debug.stack(self.window, debugger_module=_debugger_module_for(session))
        self.assertIn("still being fetched", out["error"])


class ScopesTest(unittest.TestCase):
    def setUp(self):
        self.window = MagicMock()

    def test_scopes_are_listed_with_their_values(self):
        scope = type("V", (), {"name": "Locals", "value": "4 variables"})()
        session = FakeSession(variables=[scope])
        out = php_debug.scopes(self.window, debugger_module=_debugger_module_for(session))
        self.assertEqual(out["scopes"], ["Locals"])
        self.assertIn("Locals: 4 variables", out["summary"])

    def test_nothing_loaded_yet(self):
        out = php_debug.scopes(self.window,
                               debugger_module=_debugger_module_for(FakeSession()))
        self.assertIn("error", out)


class FakeCore:
    """Runs the coroutine straight away, the way the real loop eventually would."""

    @staticmethod
    def run(coro):
        import asyncio
        asyncio.new_event_loop().run_until_complete(coro)


class FakeScope:
    def __init__(self, name, children=None):
        self.name = name
        self.value = None
        self._children = children or []

    async def children(self):
        return self._children


class FakeVariable:
    def __init__(self, name, value):
        self.name = name
        self.value = value


class VariablesTest(unittest.TestCase):
    def setUp(self):
        self.window = MagicMock()

    def _session(self, scopes, paused=True):
        session = FakeSession(paused=paused)
        session.variables = scopes
        return session

    def test_locals_are_expanded_with_their_values(self):
        scope = FakeScope("Locals", [FakeVariable("$total", "0"),
                                     FakeVariable("$items", "array(2)")])
        box, event = php_debug.variables_async(
            self.window, "Locals",
            debugger_module=_debugger_module_for(self._session([scope])),
            core_module=FakeCore)
        self.assertTrue(event.wait(timeout=1))
        self.assertIsNone(box["error"])
        self.assertEqual(box["value"]["count"], 2)
        self.assertIn("$total = 0", box["value"]["summary"])

    def test_the_scope_name_is_matched_case_insensitively(self):
        scope = FakeScope("Superglobals", [FakeVariable("$_GET", "array(0)")])
        box, event = php_debug.variables_async(
            self.window, "superglobals",
            debugger_module=_debugger_module_for(self._session([scope])),
            core_module=FakeCore)
        self.assertTrue(event.wait(timeout=1))
        self.assertEqual(box["value"]["scope"], "Superglobals")

    def test_an_unknown_scope_lists_the_real_ones(self):
        box, event = php_debug.variables_async(
            self.window, "Nope",
            debugger_module=_debugger_module_for(self._session([FakeScope("Locals")])),
            core_module=FakeCore)
        self.assertTrue(event.is_set())
        self.assertIn("Locals", box["error"])

    def test_a_running_session_refuses(self):
        box, event = php_debug.variables_async(
            self.window, "Locals",
            debugger_module=_debugger_module_for(self._session([], paused=False)),
            core_module=FakeCore)
        self.assertTrue(event.is_set())
        self.assertIn("running", box["error"])

    def test_an_empty_scope_says_so(self):
        box, event = php_debug.variables_async(
            self.window, "Locals",
            debugger_module=_debugger_module_for(self._session([FakeScope("Locals", [])])),
            core_module=FakeCore)
        self.assertTrue(event.wait(timeout=1))
        self.assertEqual(box["value"]["summary"], "  (empty)")


class EvaluateTest(unittest.TestCase):
    def setUp(self):
        self.window = MagicMock()

    def test_result_is_boxed_and_the_event_is_set(self):
        session = FakeSession()
        box, event = php_debug.evaluate_async(
            self.window, "$order->total",
            debugger_module=_debugger_module_for(session), core_module=FakeCore)
        self.assertTrue(event.wait(timeout=1))
        self.assertIsNone(box["error"])
        self.assertEqual(box["value"]["result"], "42")
        self.assertEqual(session.evaluated, [("$order->total", "repl")])

    def test_no_session_sets_the_event_immediately(self):
        mod = MagicMock()
        mod.Debugger.get.return_value = None
        box, event = php_debug.evaluate_async(self.window, "$x", debugger_module=mod,
                                              core_module=FakeCore)
        self.assertTrue(event.is_set())
        self.assertIn("No debug session", box["error"])

    def test_running_session_refuses(self):
        box, event = php_debug.evaluate_async(
            self.window, "$x", debugger_module=_debugger_module_for(FakeSession(paused=False)),
            core_module=FakeCore)
        self.assertTrue(event.is_set())
        self.assertIn("running", box["error"])

    def test_an_adapter_error_is_reported_not_raised(self):
        class Boom(FakeSession):
            async def evaluate_expression(self, expression, context):
                raise RuntimeError("undefined variable")

        box, event = php_debug.evaluate_async(
            self.window, "$nope", debugger_module=_debugger_module_for(Boom()),
            core_module=FakeCore)
        self.assertTrue(event.wait(timeout=1))
        self.assertIn("undefined variable", box["error"])

    def test_the_event_is_a_threading_event_the_socket_thread_can_wait_on(self):
        _box, event = php_debug.evaluate_async(
            self.window, "$x", debugger_module=_debugger_module_for(FakeSession()),
            core_module=FakeCore)
        self.assertIsInstance(event, threading.Event().__class__)


class ToolRouterTest(unittest.TestCase):
    def setUp(self):
        self.router = load("tool_router").create_sublime_router()

    def _code(self, cmd):
        return self.router.route("debug", {"cmd": cmd})

    def test_status_is_the_default(self):
        self.assertEqual(self._code(""), "return debug_status()")
        self.assertEqual(self._code("status"), "return debug_status()")

    def test_stack_takes_an_optional_limit(self):
        self.assertEqual(self._code("stack"), "return debug_stack(20)")
        self.assertEqual(self._code("stack 5"), "return debug_stack(5)")

    def test_stack_with_a_non_number(self):
        self.assertIn("error", self._code("stack soon"))

    def test_scopes_lists_the_scope_names(self):
        self.assertEqual(self._code("scopes"), "return debug_scopes()")

    def test_locals_reads_values_and_defaults_to_the_locals_scope(self):
        for cmd in ("locals", "variables", "vars"):
            self.assertEqual(self._code(cmd), "return debug_locals('Locals')")

    def test_locals_takes_a_scope_name(self):
        self.assertEqual(self._code("locals Superglobals"),
                         "return debug_locals('Superglobals')")

    def test_evaluate_passes_the_whole_expression(self):
        code = self._code("evaluate $order->items->count()")
        self.assertEqual(code, "return debug_evaluate('$order->items->count()')")

    def test_evaluate_without_an_expression(self):
        self.assertIn("error", self._code("evaluate"))

    def test_unknown_subcommand_lists_the_real_ones(self):
        code = self._code("rewind")
        self.assertIn("rewind", code)
        self.assertIn("status, stack, scopes, evaluate", code)


class PaletteWiringTest(unittest.TestCase):
    """Every debug entry in the palette has to name a command that exists."""

    def _palette(self):
        import json
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "Default.sublime-commands"), encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def _snake(class_name):
        import re
        name = re.sub(r"(?<!^)(?=[A-Z])", "_", class_name).lower()
        return name[:-len("_command")] if name.endswith("_command") else name

    def test_every_debug_command_in_the_palette_is_implemented(self):
        import inspect
        mod = load("commands_debug")
        implemented = {self._snake(n) for n, obj in vars(mod).items()
                       if inspect.isclass(obj) and n.endswith("Command")}
        wanted = {e["command"] for e in self._palette()
                  if e["command"].startswith("claude_php_debug")}
        self.assertTrue(wanted, "no debug entries in the palette")
        self.assertEqual(wanted - implemented, set())

    def test_every_forwarded_action_is_known(self):
        mod = load("commands_debug")
        actions = {e.get("args", {}).get("action") for e in self._palette()
                   if e["command"] == "claude_php_debug"}
        self.assertTrue(actions)
        self.assertEqual(actions - set(mod.DEBUG_ACTIONS), set())

    def test_forwarding_calls_the_debugger_package(self):
        mod = load("commands_debug")
        window = MagicMock()
        cmd = mod.ClaudePhpDebugCommand()
        cmd.window = window
        orig = php_debug.is_debugger_installed
        php_debug.is_debugger_installed = lambda installed=None: True
        self.addCleanup(setattr, php_debug, "is_debugger_installed", orig)
        cmd.run(action="step_over")
        window.run_command.assert_called_once_with("debugger", {"action": "step_over"})

    def test_forwarding_without_the_package_explains_itself(self):
        mod = load("commands_debug")
        window = MagicMock()
        cmd = mod.ClaudePhpDebugCommand()
        cmd.window = window
        orig = php_debug.is_debugger_installed
        php_debug.is_debugger_installed = lambda installed=None: False
        self.addCleanup(setattr, php_debug, "is_debugger_installed", orig)
        sublime.message_dialog = MagicMock()
        cmd.run(action="step_over")
        window.run_command.assert_not_called()
        self.assertIn("Set Up PHP Debugging", sublime.message_dialog.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
