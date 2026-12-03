"""Tests for bridge/openai_main.py security, permissions, streaming, and resume."""
import asyncio
import io
import json
import os
import ssl
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))
sys.path.insert(0, ROOT)

import openai_main as om  # noqa: E402


class OpenAIBridgeSecurityAndLifecycleTest(unittest.TestCase):
    def test_make_ctx_verifies_tls_by_default(self):
        ctx = om._make_ctx()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_make_ctx_allows_explicit_verify_false_for_self_signed_local(self):
        ctx = om._make_ctx(verify_ssl=False)
        self.assertEqual(ctx.verify_mode, ssl.CERT_NONE)
        self.assertFalse(ctx.check_hostname)

    def test_ollama_and_openai_tools_share_single_definition(self):
        self.assertIs(om.OLLAMA_TOOLS, om.OPENAI_TOOLS)

    def test_shutdown_emits_single_jsonrpc_response(self):
        bridge = om.Bridge()
        with patch.object(om, "send_result") as mock_send_result:
            asyncio.run(bridge.shutdown(5))
        mock_send_result.assert_called_once_with(5, {"status": "shutdown"})


class OpenAIBridgePermissionsAndGuardrailsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = self.tmp.name
        os.makedirs(os.path.join(self.cwd, ".claude"), exist_ok=True)
        self.bridge = om.Bridge()
        self.bridge._cwd = self.cwd

    def tearDown(self):
        self.tmp.cleanup()

    def test_blocks_dangerous_rm_rf_and_guardrail_blocked_commands(self):
        with open(os.path.join(self.cwd, ".claude", "settings.json"), "w") as f:
            json.dump({"guardrails": {"blocked_commands": ["git push --force"]}}, f)
        om._SETTINGS_CACHE_CLEAR = getattr(om, "_SETTINGS_CACHE_CLEAR", None)
        from settings import _SETTINGS_CACHE
        _SETTINGS_CACHE.clear()

        ok_root, msg_root = asyncio.run(
            self.bridge._authorize_tool("Bash", {"command": "rm -rf /"})
        )
        self.assertFalse(ok_root)
        self.assertIn("Dangerous rm command", msg_root)

        ok_push, msg_push = asyncio.run(
            self.bridge._authorize_tool("Bash", {"command": "git push --force origin main"})
        )
        self.assertFalse(ok_push)
        self.assertIn("blocked by guardrail", msg_push.lower())

    def test_accept_edits_allows_edit_but_prompts_for_bash(self):
        self.bridge._permission_mode = "acceptEdits"

        ok_edit, _ = asyncio.run(
            self.bridge._authorize_tool("Edit", {"file_path": "a.py", "old_string": "a", "new_string": "b"})
        )
        self.assertTrue(ok_edit)

        async def run_bash_prompt(approve: bool):
            notifications = []

            def fake_notify(method, params):
                notifications.append((method, params))
                if method == "permission_request":
                    asyncio.get_running_loop().call_soon(
                        lambda: asyncio.create_task(
                            self.bridge.handle_request({
                                "id": 99,
                                "method": "permission_response",
                                "params": {"id": params["id"], "allow": approve},
                            })
                        )
                    )

            with patch.object(om, "send_notification", side_effect=fake_notify), \
                 patch.object(om, "send_result"):
                return await self.bridge._authorize_tool("Bash", {"command": "pytest"})

        allowed, _ = asyncio.run(run_bash_prompt(True))
        self.assertTrue(allowed)

        denied, deny_msg = asyncio.run(run_bash_prompt(False))
        self.assertFalse(denied)
        self.assertIn("denied", deny_msg.lower())

    def test_default_mode_prompts_for_write_and_set_permission_mode_switches_live(self):
        self.bridge._permission_mode = "default"
        prompted = []

        def fake_notify(method, params):
            if method == "permission_request":
                prompted.append(params["tool"])
                asyncio.get_running_loop().call_soon(
                    lambda: asyncio.create_task(
                        self.bridge.handle_request({
                            "id": 100,
                            "method": "permission_response",
                            "params": {"id": params["id"], "allow": True},
                        })
                    )
                )

        with patch.object(om, "send_notification", side_effect=fake_notify), \
             patch.object(om, "send_result"):
            ok, _ = asyncio.run(
                self.bridge._authorize_tool("Write", {"file_path": "x.py", "content": "1"})
            )
            self.assertTrue(ok)
            self.assertEqual(prompted, ["Write"])

            asyncio.run(self.bridge.handle_request({
                "id": 101,
                "method": "set_permission_mode",
                "params": {"mode": "bypassPermissions"},
            }))
            self.assertEqual(self.bridge._permission_mode, "bypassPermissions")

            ok2, _ = asyncio.run(
                self.bridge._authorize_tool("Bash", {"command": "echo hi"})
            )
            self.assertTrue(ok2)
            self.assertEqual(prompted, ["Write"])  # No second prompt


class OpenAIBridgeStreamingImagesAndResumeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        self.cwd = os.path.join(self.tmp.name, "proj")
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(self.cwd, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ollama_streaming_emits_incremental_deltas_usage_and_hides_tool_call_xml(self):
        async def fake_stream_lines(url, payload, headers, timeout, verify_ssl):
            self.assertTrue(payload["stream"])
            chunks = [
                {"message": {"content": "Hello "}, "done": False},
                {"message": {"content": "world!"}, "done": False},
                {"done": True, "prompt_eval_count": 120, "eval_count": 45},
            ]
            for c in chunks:
                yield json.dumps(c)

        bridge = om.Bridge()
        bridge._is_ollama = True
        bridge.base_url = "http://localhost:11434"
        bridge.model = "qwen2.5:7b"
        bridge.session_id = "sess-ollama-1"
        bridge._cwd = self.cwd

        events = []
        with patch.dict(os.environ, {"HOME": self.home}), \
             patch.object(om, "_stream_lines", side_effect=fake_stream_lines, create=True), \
             patch.object(om, "send_notification", side_effect=lambda m, p: events.append((m, p))), \
             patch.object(om, "send_result"):
            asyncio.run(bridge.query(1, {"prompt": "Say hi"}))

        deltas = [p["text"] for m, p in events if m == "message" and p.get("type") == "text_delta"]
        self.assertEqual(deltas, ["Hello ", "world!"])
        results = [p for m, p in events if m == "message" and p.get("type") == "result"]
        self.assertEqual(results[0]["usage"], {"input_tokens": 120, "output_tokens": 45})

    def test_ollama_streaming_suppresses_split_tool_call_xml_and_recovers_tool(self):
        turn = [0]

        async def fake_stream_lines(url, payload, headers, timeout, verify_ssl):
            turn[0] += 1
            if turn[0] == 1:
                chunks = [
                    {"message": {"content": "Checking.\n<tool_"}, "done": False},
                    {"message": {"content": 'call>{"name": "Glob", "arguments": {"pattern": "*.py"}}</tool_call>'}, "done": False},
                    {"done": True},
                ]
            else:
                chunks = [
                    {"message": {"content": "All done."}, "done": False},
                    {"done": True},
                ]
            for c in chunks:
                yield json.dumps(c)

        bridge = om.Bridge()
        bridge._is_ollama = True
        bridge.base_url = "http://localhost:11434"
        bridge.model = "qwen2.5:7b"
        bridge.session_id = "sess-ollama-xml"
        bridge._cwd = self.cwd
        bridge._permission_mode = "acceptEdits"

        events = []
        with patch.dict(os.environ, {"HOME": self.home}), \
             patch.object(om, "_stream_lines", side_effect=fake_stream_lines), \
             patch.object(om, "send_notification", side_effect=lambda m, p: events.append((m, p))), \
             patch.object(om, "send_result"):
            asyncio.run(bridge.query(1, {"prompt": "Find python files"}))

        deltas = [p["text"] for m, p in events if m == "message" and p.get("type") == "text_delta"]
        joined_text = "".join(deltas)
        self.assertNotIn("<tool_call>", joined_text)
        self.assertNotIn("arguments", joined_text)
        self.assertIn("Checking.", joined_text)
        self.assertIn("All done.", joined_text)
        tool_uses = [p for m, p in events if m == "message" and p.get("type") == "tool_use"]
        self.assertEqual(len(tool_uses), 1)
        self.assertEqual(tool_uses[0]["name"], "Glob")

    def test_openai_sse_streaming_reassembles_tool_calls_and_executes(self):
        target_file = os.path.join(self.cwd, "hello.txt")
        with open(target_file, "w") as f:
            f.write("contents-ok")

        turn_counter = [0]

        async def fake_stream_lines(url, payload, headers, timeout, verify_ssl):
            self.assertTrue(payload["stream"])
            turn_counter[0] += 1
            if turn_counter[0] == 1:
                sse_lines = [
                    'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","function":{"name":"Read","arguments":"{\\"file_"}}]}}]}',
                    'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"path\\": \\"hello.txt\\"}"}}]}}]}',
                    'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
                    'data: [DONE]',
                ]
            else:
                sse_lines = [
                    'data: {"choices":[{"delta":{"content":"Read "}}]}',
                    'data: {"choices":[{"delta":{"content":"done"}}]}',
                    'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":50,"completion_tokens":10}}',
                    'data: [DONE]',
                ]
            for line in sse_lines:
                yield line

        bridge = om.Bridge()
        bridge._is_ollama = False
        bridge.base_url = "https://api.example.com"
        bridge.model = "gpt-4o"
        bridge.session_id = "sess-oai-1"
        bridge._cwd = self.cwd
        bridge._permission_mode = "acceptEdits"

        events = []
        with patch.dict(os.environ, {"HOME": self.home}), \
             patch.object(om, "_stream_lines", side_effect=fake_stream_lines, create=True), \
             patch.object(om, "send_notification", side_effect=lambda m, p: events.append((m, p))), \
             patch.object(om, "send_result"):
            asyncio.run(bridge.query(2, {"prompt": "Read hello.txt"}))

        tool_results = [p for m, p in events if m == "message" and p.get("type") == "tool_result"]
        self.assertEqual(len(tool_results), 1)
        self.assertEqual(tool_results[0]["content"], "contents-ok")
        deltas = [p["text"] for m, p in events if m == "message" and p.get("type") == "text_delta"]
        self.assertEqual(deltas, ["Read ", "done"])

    def test_multimodal_images_and_jsonl_resume_with_state_manager_recap(self):
        from tests.plugin_pkg import load
        state_mod = load("session_state")

        async def fake_stream_lines(url, payload, headers, timeout, verify_ssl):
            yield 'data: {"choices":[{"delta":{"content":"I see the image."},"finish_reason":"stop"}]}'
            yield 'data: [DONE]'

        with patch.dict(os.environ, {"HOME": self.home}):
            b1 = om.Bridge()
            b1._is_ollama = False
            b1.base_url = "https://api.example.com"
            b1.model = "gpt-4o"
            b1.session_id = "12345678-1234-1234-1234-123456789abc"
            b1._cwd = self.cwd

            with patch.object(om, "_stream_lines", side_effect=fake_stream_lines, create=True), \
                 patch.object(om, "send_notification"), \
                 patch.object(om, "send_result"):
                asyncio.run(b1.query(1, {
                    "prompt": "Describe this diagram",
                    "images": [{"mime_type": "image/png", "data": "iVBORw0KGgo="}],
                }))

            # User message sent to OpenAI must carry image_url + text blocks
            user_msg = b1._messages[0]
            self.assertIsInstance(user_msg["content"], list)
            self.assertEqual(user_msg["content"][0]["type"], "image_url")
            self.assertIn("data:image/png;base64,iVBORw0KGgo=", user_msg["content"][0]["image_url"]["url"])

            # New bridge resuming the same session_id restores conversation history
            b2 = om.Bridge()
            with patch.object(om, "send_result"):
                asyncio.run(b2.initialize(2, {
                    "cwd": self.cwd,
                    "openai_base_url": "https://api.example.com",
                    "openai_model": "gpt-4o",
                    "resume": "12345678-1234-1234-1234-123456789abc",
                }))
            self.assertEqual(len(b2._messages), 2)
            self.assertEqual(b2._messages[1]["content"], "I see the image.")

            # StateManager.recap() finds the OpenAI JSONL transcript too
            class FakeSession:
                session_id = "12345678-1234-1234-1234-123456789abc"
                _pending_resume_at = None
                def _cwd(self_inner):
                    return self.cwd

            sm = state_mod.StateManager(FakeSession())
            recap = sm.recap()
            self.assertEqual(recap["turns"], 1)
            self.assertEqual(recap["exchanges"][0]["prompt"], "Describe this diagram")
            self.assertEqual(recap["exchanges"][0]["reply"], "I see the image.")


if __name__ == "__main__":
    unittest.main()
