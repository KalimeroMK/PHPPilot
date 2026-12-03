"""Tests for slash command parsing."""
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from command_parser import CommandParser, SlashCommand


class CommandParserTest(unittest.TestCase):
    """Test slash command parsing."""

    def test_parse_simple_command(self):
        """Parse simple /command."""
        result = CommandParser.parse("/clear")
        self.assertIsNotNone(result)
        self.assertEqual(result.name, "clear")
        self.assertEqual(result.args, "")
        self.assertEqual(result.raw, "/clear")

    def test_parse_with_args(self):
        """Parse command with arguments."""
        result = CommandParser.parse("/compact aggressive")
        self.assertEqual(result.name, "compact")
        self.assertEqual(result.args, "aggressive")

    def test_parse_with_multiple_args(self):
        """Parse command with multiple arguments."""
        result = CommandParser.parse("/context files only")
        self.assertEqual(result.name, "context")
        self.assertEqual(result.args, "files only")

    def test_no_slash_returns_none(self):
        """Text without slash returns None."""
        result = CommandParser.parse("hello world")
        self.assertIsNone(result)

    def test_empty_string_returns_none(self):
        """Empty string returns None."""
        result = CommandParser.parse("")
        self.assertIsNone(result)

    def test_whitespace_before_slash(self):
        """Leading whitespace is stripped."""
        result = CommandParser.parse("  /clear")
        self.assertEqual(result.name, "clear")

    def test_case_insensitive(self):
        """Command name is lowercased."""
        result = CommandParser.parse("/CLEAR")
        self.assertEqual(result.name, "clear")

    def test_slash_only_returns_none(self):
        """Just slash returns None."""
        result = CommandParser.parse("/")
        self.assertIsNone(result)

    def test_builtin_commands_exist(self):
        """Builtin commands are defined."""
        self.assertIn("clear", CommandParser.BUILTIN_COMMANDS)
        self.assertIn("compact", CommandParser.BUILTIN_COMMANDS)
        self.assertIn("context", CommandParser.BUILTIN_COMMANDS)

    def test_builtin_commands_have_descriptions(self):
        """Builtin commands have non-empty descriptions."""
        for name, desc in CommandParser.BUILTIN_COMMANDS.items():
            self.assertTrue(len(desc) > 0)

    def test_slash_command_dataclass(self):
        """SlashCommand stores all fields."""
        cmd = SlashCommand(name="test", args="arg1 arg2", raw="/test arg1 arg2")
        self.assertEqual(cmd.name, "test")
        self.assertEqual(cmd.args, "arg1 arg2")
        self.assertEqual(cmd.raw, "/test arg1 arg2")

    def test_provider_and_model_slash_commands_are_builtins(self):
        for name in ("model", "backend", "claude", "kimi", "gemini", "ollama", "openai", "deepseek"):
            self.assertTrue(CommandParser.is_builtin(name), f"/{name} should be builtin")
        self.assertEqual(CommandParser.resolve_backend_alias("ollama"), "openai")
        self.assertEqual(CommandParser.resolve_backend_alias("gemini"), "gemini")
        self.assertIsNone(CommandParser.resolve_backend_alias("unknown_xyz"))


class SlashCommandExecutionTest(unittest.TestCase):
    def test_slash_model_switches_session_model_live(self):
        from unittest.mock import MagicMock
        from tests.plugin_pkg import load

        cmds_ui = load("commands_ui")
        cmd_obj = cmds_ui.ClaudeSubmitInputCommand()
        cmd_obj.view = MagicMock()

        sess = MagicMock()
        sess.backend = "claude"
        sess.client = MagicMock()
        parsed = CommandParser.parse("/model haiku")
        cmd_obj._handle_command(sess, parsed)

        sess.client.send.assert_called_once_with("set_model", {"model": "haiku"})
        self.assertEqual(sess.sdk_model, "haiku")
        sess._update_status_bar.assert_called_once()
        sess.output.enter_input_mode.assert_called_once()

    def test_slash_provider_creates_or_switches_backend_and_queues_prompt(self):
        from unittest.mock import MagicMock, patch
        from tests.plugin_pkg import load, reset_sessions

        reset_sessions()
        cmds_ui = load("commands_ui")
        cmd_obj = cmds_ui.ClaudeSubmitInputCommand()
        cmd_obj.view = MagicMock()

        sess = MagicMock()
        sess.backend = "claude"
        sess.window = MagicMock()

        new_sess = MagicMock()
        new_sess.initialized = False
        new_sess._queued_prompts = []

        with patch.object(cmds_ui, "create_session", return_value=new_sess) as mock_create:
            cmd_obj._handle_command(sess, CommandParser.parse("/gemini explain this controller"))

        mock_create.assert_called_once_with(sess.window, backend="gemini")
        self.assertEqual(new_sess._queued_prompts, ["explain this controller"])


if __name__ == "__main__":
    unittest.main()
