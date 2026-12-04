"""Tests for git integration commands."""
import unittest
import sys
import os
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from constants import MAX_DIFF_LENGTH


class GitDiffCaptureTest(unittest.TestCase):
    """Test git diff capture logic."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        # Init git repo
        import subprocess
        subprocess.run(["git", "init"], cwd=self.tmpdir, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=self.tmpdir, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.tmpdir, capture_output=True)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_git_diff_staged(self):
        """Capture staged diff."""
        import subprocess
        # Create and stage a file
        with open(os.path.join(self.tmpdir, "test.py"), "w") as f:
            f.write("def hello():\n    return 'world'\n")
        subprocess.run(["git", "add", "test.py"], cwd=self.tmpdir, capture_output=True)

        result = subprocess.run(
            ["git", "-C", self.tmpdir, "diff", "--staged"],
            capture_output=True, text=True, timeout=10
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("hello", result.stdout)

    def test_git_diff_unstaged(self):
        """Capture unstaged diff when file is modified after staging."""
        import subprocess
        # Create and commit a file
        with open(os.path.join(self.tmpdir, "test.py"), "w") as f:
            f.write("def hello():\n    return 'world'\n")
        subprocess.run(["git", "add", "test.py"], cwd=self.tmpdir, capture_output=True)
        subprocess.run(["git", "commit", "-m", "initial"], cwd=self.tmpdir, capture_output=True)

        # Modify the file
        with open(os.path.join(self.tmpdir, "test.py"), "w") as f:
            f.write("def hello():\n    return 'modified'\n")

        # No staged diff
        staged = subprocess.run(
            ["git", "-C", self.tmpdir, "diff", "--staged"],
            capture_output=True, text=True, timeout=10
        )
        self.assertEqual(staged.stdout.strip(), "")

        # Unstaged diff should show changes
        unstaged = subprocess.run(
            ["git", "-C", self.tmpdir, "diff"],
            capture_output=True, text=True, timeout=10
        )
        self.assertIn("modified", unstaged.stdout)

    def test_git_status(self):
        """Capture git status."""
        import subprocess
        with open(os.path.join(self.tmpdir, "test.py"), "w") as f:
            f.write("x = 1\n")

        result = subprocess.run(
            ["git", "-C", self.tmpdir, "status", "--short"],
            capture_output=True, text=True, timeout=10
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("test.py", result.stdout)

    def test_diff_truncation(self):
        """Large diffs are truncated to 20KB."""
        import subprocess
        # Create a large file
        with open(os.path.join(self.tmpdir, "large.py"), "w") as f:
            f.write("x = 1\n" * 5000)
        subprocess.run(["git", "add", "large.py"], cwd=self.tmpdir, capture_output=True)

        result = subprocess.run(
            ["git", "-C", self.tmpdir, "diff", "--staged"],
            capture_output=True, text=True, timeout=10
        )
        diff = result.stdout.strip()
        if len(diff) > MAX_DIFF_LENGTH:
            diff = diff[:MAX_DIFF_LENGTH] + "\n\n... [truncated]\n"
        self.assertIn("[truncated]", diff)


class BranchReviewContextTest(unittest.TestCase):
    """Tests for @branch expansion and collect_branch_review_context."""

    def setUp(self):
        import subprocess
        self.tmpdir = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-b", "main"], cwd=self.tmpdir, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=self.tmpdir, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.tmpdir, capture_output=True)
        with open(os.path.join(self.tmpdir, "phpstan.neon"), "w") as f:
            f.write("parameters:\n    level: 5\n")
        os.makedirs(os.path.join(self.tmpdir, "app"), exist_ok=True)
        with open(os.path.join(self.tmpdir, "app", "OrderService.php"), "w") as f:
            f.write("<?php\nclass OrderService {\n    public function total() { return 1; }\n}\n")
        subprocess.run(["git", "add", "."], cwd=self.tmpdir, capture_output=True)
        subprocess.run(["git", "commit", "-m", "initial"], cwd=self.tmpdir, capture_output=True)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_collects_feature_branch_diff_against_main_and_runs_php_quality(self):
        import subprocess
        from tests.plugin_pkg import load
        sq = load("session_query")

        subprocess.run(["git", "checkout", "-b", "feat/discount"], cwd=self.tmpdir, capture_output=True)
        php_path = os.path.join(self.tmpdir, "app", "OrderService.php")
        with open(php_path, "w") as f:
            f.write("<?php\nclass OrderService {\n    public function total() { return $undefinedVar; }\n}\n")
        subprocess.run(["git", "add", "."], cwd=self.tmpdir, capture_output=True)
        subprocess.run(["git", "commit", "-m", "break total"], cwd=self.tmpdir, capture_output=True)

        fake_phpstan_json = (
            '{"totals":{"errors":0,"file_errors":1},'
            '"files":{"app/OrderService.php":{"errors":1,"messages":['
            '{"message":"Undefined variable: $undefinedVar","line":3,"ignorable":true}'
            ']}},"errors":[]}'
        )

        def fake_runner(root, argv, timeout):
            if "phpstan" in argv[0]:
                return 1, fake_phpstan_json, ""
            return 0, '{"files":[]}', ""

        info = sq.collect_branch_review_context(
            self.tmpdir,
            settings={"php_pint": False, "php_phpstan": True},
            quality_runner=fake_runner,
        )
        self.assertEqual(info["branch"], "feat/discount")
        self.assertEqual(info["base"], "main")
        self.assertIn("app/OrderService.php", info["changed_files"])
        self.assertIn("$undefinedVar", info["diff"])
        self.assertIn("Undefined variable: $undefinedVar", info["quality"])
        self.assertIn("[phpstan]", info["content"])

    def test_expand_at_branch_preserves_trailing_prose_when_not_a_git_ref(self):
        import subprocess
        from tests.plugin_pkg import load
        sq = load("session_query")

        subprocess.run(["git", "checkout", "-b", "feat/check"], cwd=self.tmpdir, capture_output=True)
        with open(os.path.join(self.tmpdir, "README.md"), "w") as f:
            f.write("# Updated\n")
        subprocess.run(["git", "add", "README.md"], cwd=self.tmpdir, capture_output=True)
        subprocess.run(["git", "commit", "-m", "docs"], cwd=self.tmpdir, capture_output=True)

        class DummyWindow:
            def __init__(self, root):
                self._root = root

            def folders(self):
                return [self._root]

            def active_view(self):
                return None

        class DummySession(sq.SessionQueryMixin):
            def __init__(self, root):
                self.window = DummyWindow(root)
                self.pending_context = []

        sess = DummySession(self.tmpdir)
        cleaned = sess._expand_at_commands("@branch review security and edge cases")
        self.assertEqual(cleaned.strip(), "review security and edge cases")
        self.assertEqual(len(sess.pending_context), 1)
        self.assertIn("README.md", sess.pending_context[0].content)


class GitHelperTest(unittest.TestCase):
    """The helpers the git commands call from their worker thread."""

    def setUp(self):
        import subprocess
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        for cmd in (["git", "init"],
                    ["git", "config", "user.email", "test@test.com"],
                    ["git", "config", "user.name", "Test"]):
            subprocess.run(cmd, cwd=self.tmpdir, capture_output=True)

    def _helpers(self):
        from tests.plugin_pkg import load
        mod = load("commands_context")
        return mod._git, mod.collect_commit_diff

    def test_git_returns_stdout(self):
        _git, _ = self._helpers()
        with open(os.path.join(self.tmpdir, "a.py"), "w") as f:
            f.write("x = 1\n")
        self.assertIn("a.py", _git(self.tmpdir, "status", "--short"))

    def test_git_returns_empty_string_outside_a_repo(self):
        _git, _ = self._helpers()
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside, True)
        self.assertEqual(_git(outside, "status", "--short"), "")

    def test_collect_commit_diff_prefers_staged(self):
        import subprocess
        _, collect_commit_diff = self._helpers()
        with open(os.path.join(self.tmpdir, "a.py"), "w") as f:
            f.write("def staged():\n    pass\n")
        subprocess.run(["git", "add", "a.py"], cwd=self.tmpdir, capture_output=True)
        self.assertIn("staged", collect_commit_diff(self.tmpdir))

    def test_collect_commit_diff_falls_back_to_unstaged(self):
        import subprocess
        _, collect_commit_diff = self._helpers()
        path = os.path.join(self.tmpdir, "a.py")
        with open(path, "w") as f:
            f.write("x = 1\n")
        subprocess.run(["git", "add", "a.py"], cwd=self.tmpdir, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=self.tmpdir, capture_output=True)
        with open(path, "w") as f:
            f.write("x = 2\n")
        self.assertIn("x = 2", collect_commit_diff(self.tmpdir))

    def test_collect_commit_diff_truncates(self):
        import subprocess
        _, collect_commit_diff = self._helpers()
        with open(os.path.join(self.tmpdir, "big.py"), "w") as f:
            f.write("x = 1\n" * 20000)
        subprocess.run(["git", "add", "big.py"], cwd=self.tmpdir, capture_output=True)
        diff = collect_commit_diff(self.tmpdir)
        self.assertTrue(diff.endswith("... [truncated]\n"))
        self.assertLessEqual(len(diff), MAX_DIFF_LENGTH + 32)


if __name__ == "__main__":
    unittest.main()
