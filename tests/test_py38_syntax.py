"""Plugin-host modules must parse as Python 3.8.

The package declares 3.14 in .python-version, and since build 4207 that is the
only modern plugin host Sublime ships. The modules are still kept
3.8-syntax-clean because ST <= 4200 has a 3.8 host and accepts the package
under that alias. bridge/*.py and claude_agent_sdk/ are exempt: they run on
the user's own interpreter (3.10+ per pyproject.toml).
"""
import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUBPROCESS_ONLY = {"bridge", "claude_agent_sdk", "tests", "docs", ".git"}


def _plugin_host_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in SUBPROCESS_ONLY and not d.startswith(".")]
        for name in filenames:
            if name.endswith(".py"):
                yield os.path.join(dirpath, name)


class Py38SyntaxTest(unittest.TestCase):
    def test_plugin_host_modules_parse_as_py38(self):
        failures = []
        checked = 0
        for path in _plugin_host_files():
            checked += 1
            with open(path, encoding="utf-8") as f:
                source = f.read()
            try:
                ast.parse(source, filename=path, feature_version=(3, 8))
            except SyntaxError as e:
                failures.append("{}:{} {}".format(
                    os.path.relpath(path, ROOT), e.lineno, e.msg))
        self.assertGreater(checked, 40, "walk found almost nothing; check the filter")
        self.assertEqual(failures, [], "not valid Python 3.8:\n" + "\n".join(failures))


if __name__ == "__main__":
    unittest.main()
