"""Regression tests for multi-step context inflation (501k bug), /compact string crash, --resume respawn, and spinner cleanup."""
import unittest
from unittest.mock import MagicMock

from tests.plugin_pkg import load


class CompactAndContextBugsTest(unittest.TestCase):
    def test_sdk_convert_event_handles_string_content_after_compact(self):
        import claude_agent_sdk as sdk

        client = sdk.ClaudeSDKClient(sdk.ClaudeAgentOptions())
        # Post-compact user summary event has string `content`, not list of dicts
        user_ev = {
            "type": "user",
            "message": {"role": "user", "content": "This session is continued from a compacted summary."},
        }
        parsed_u = client._convert_event(user_ev)
        self.assertIsInstance(parsed_u, sdk.UserMessage)

        asst_ev = {
            "type": "assistant",
            "message": {"role": "assistant", "content": "Plain string reply"},
        }
        parsed_a = client._convert_event(asst_ev)
        self.assertIsInstance(parsed_a, sdk.AssistantMessage)
        self.assertEqual(parsed_a.content[0].text, "Plain string reply")

    def test_sdk_uses_resume_instead_of_session_id_when_respawning_initialized_session(self):
        import claude_agent_sdk as sdk

        client = sdk.ClaudeSDKClient(sdk.ClaudeAgentOptions())
        client._session_id = "2e83862b-a799-48cf-a524-8a358308bfcc"

        first_cmd = client._build_cmd()
        self.assertIn("--session-id=2e83862b-a799-48cf-a524-8a358308bfcc", first_cmd)

        # Simulate CLI emitting init -> session file now exists on disk!
        client._convert_event({
            "type": "system",
            "subtype": "init",
            "session_id": "2e83862b-a799-48cf-a524-8a358308bfcc",
        })
        respawn_cmd = client._build_cmd()
        self.assertIn("--resume=2e83862b-a799-48cf-a524-8a358308bfcc", respawn_cmd)
        self.assertNotIn("--session-id=2e83862b-a799-48cf-a524-8a358308bfcc", respawn_cmd)

    def test_result_cumulative_usage_does_not_overwrite_real_step_context_size(self):
        sn = load("session_notifications")

        sess = MagicMock()
        sess.context_usage = None
        sess._last_step_usage = None
        sess.total_cost = 0.0
        sess.query_count = 1
        sess._usage_history = []

        handler = sn.NotificationHandler(sess)
        # Step 28 of a tool loop has 18,947 real tokens in context window
        step_usage = {
            "input_tokens": 947,
            "cache_read_input_tokens": 18000,
            "cache_creation_input_tokens": 0,
            "output_tokens": 350,
        }
        handler._handle_turn_usage({"usage": step_usage})

        # ResultMessage at end of 28-step turn reports cumulative sum (501,000 tokens!)
        cumulative_usage = {
            "input_tokens": 21000,
            "cache_read_input_tokens": 480000,
            "cache_creation_input_tokens": 0,
            "output_tokens": 8200,
        }
        handler._handle_result({
            "session_id": "abc",
            "duration_ms": 102000,
            "total_cost_usd": 0.45,
            "usage": cumulative_usage,
        })

        # Context window gauge & auto-compact check MUST see 18,947, NOT 501,000!
        total_ctx = (
            sess.context_usage["input_tokens"]
            + sess.context_usage["cache_read_input_tokens"]
            + sess.context_usage["cache_creation_input_tokens"]
        )
        self.assertEqual(total_ctx, 18947)
        # While billing history records cumulative 501,000
        self.assertEqual(sess._usage_history[-1]["in"], 501000)

    def test_on_done_clears_working_spinner_when_turn_ends_without_result_meta(self):
        sq = load("session_query")

        class DummySession(sq.SessionQueryMixin):
            def __init__(self):
                self.current_tool = None
                self.working = True
                self.name = "test"
                self.client = MagicMock()
                self._response_callback = None
                self._pending_retain = None
                self._queued_prompts = []
                self._inject_pending = False
                self._input_mode_entered = False
                self.window = MagicMock()
                self.output = MagicMock()
                self.output.view = None
                self.output.current = MagicMock()
                self.output.current.working = True

            def _status(self, _msg):
                pass

            def _enter_input_with_draft(self):
                pass

        ds = DummySession()
        ds._on_done({"status": "complete"})
        self.assertFalse(ds.output.current.working)
        ds.output._render_current.assert_called()

    def test_tools_enabled_false_only_disables_openai_unless_claude_tools_enabled_explicitly_false(self):
        sb = load("session_bridge")
        # User set "tools_enabled": false for local Ollama model -> must NOT cripple Claude/Kimi native tools!
        s_dict = {"tools_enabled": False}
        self.assertFalse(sb.resolve_tools_enabled_for_backend(s_dict, "openai"))
        self.assertTrue(sb.resolve_tools_enabled_for_backend(s_dict, "claude"))
        self.assertTrue(sb.resolve_tools_enabled_for_backend(s_dict, "kimi"))

        # Explicit claude_tools_enabled: False disables Claude tools too
        self.assertFalse(sb.resolve_tools_enabled_for_backend({"claude_tools_enabled": False}, "claude"))


if __name__ == "__main__":
    unittest.main()
