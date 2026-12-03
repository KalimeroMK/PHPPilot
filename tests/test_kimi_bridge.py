"""Tests for bridge/kimi_main.py and kimi/gemini backend specs."""
import asyncio
import json
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))
sys.path.insert(0, ROOT)

from tests.plugin_pkg import load


class KimiBridgeAndBackendsTest(unittest.TestCase):
    def test_kimi_and_gemini_registered_in_backends(self):
        backends = load("backends")
        self.assertIn("kimi", backends.BACKENDS)
        self.assertIn("gemini", backends.BACKENDS)
        self.assertEqual(backends.get("kimi").bridge_script, "kimi_main.py")
        self.assertEqual(backends.get("gemini").bridge_script, "kimi_main.py")
        self.assertTrue(backends.get("gemini").fallback_model.startswith("google/gemini"))

    def test_kimi_bridge_streams_tools_text_and_tracks_resume_session_id(self):
        import kimi_main as km

        lines = [
            json.dumps({"role": "meta", "type": "system.version", "version": "2.8.1"}),
            json.dumps({
                "role": "assistant",
                "tool_calls": [{
                    "type": "function",
                    "id": "tc_1",
                    "function": {"name": "Read", "arguments": json.dumps({"path": "app/Models/User.php"})},
                }],
            }),
            json.dumps({"role": "tool", "tool_call_id": "tc_1", "content": "<?php class User {}"}),
            json.dumps({"role": "assistant", "content": "Found `User` model."}),
            json.dumps({
                "role": "meta",
                "type": "session.resume_hint",
                "session_id": "session_abc123",
            }),
        ]

        class FakeStdout:
            def __init__(self, payload_lines):
                self._buf = ("\n".join(payload_lines) + "\n").encode()
                self._sent = False

            async def read(self, _n=65536):
                if self._sent:
                    return b""
                self._sent = True
                return self._buf

        class FakeStderr:
            async def read(self):
                return b""

        class FakeProc:
            def __init__(self):
                self.stdout = FakeStdout(lines)
                self.stderr = FakeStderr()
                self.returncode = 0

            async def wait(self):
                return 0

            def kill(self):
                self.returncode = -9

        spawned_cmds = []

        async def fake_exec(*cmd, **_kwargs):
            spawned_cmds.append(list(cmd))
            return FakeProc()

        bridge = km.Bridge()
        events = []
        results = []

        with patch.object(km, "_resolve_kimi_path", return_value="/usr/local/bin/kimi"), \
             patch("asyncio.create_subprocess_exec", side_effect=fake_exec), \
             patch.object(km, "send_notification", side_effect=lambda m, p: events.append((m, p))), \
             patch.object(km, "send_result", side_effect=lambda i, r: results.append((i, r))):
            asyncio.run(bridge.initialize(1, {
                "cwd": ROOT,
                "model": "google/gemini-4-carbon",
                "permission_mode": "acceptEdits",
            }))
            asyncio.run(bridge.query(2, {"prompt": "Inspect User model"}))
            asyncio.run(bridge.query(3, {"prompt": "Follow up"}))

        # First query had no -S flag; second query must pass -S session_abc123
        self.assertNotIn("-S", spawned_cmds[0])
        self.assertIn("-S", spawned_cmds[1])
        s_idx = spawned_cmds[1].index("-S")
        self.assertEqual(spawned_cmds[1][s_idx + 1], "session_abc123")

        # Tool input 'path' normalized to 'file_path' for Sublime OutputView rendering
        tool_uses = [p for m, p in events if m == "message" and p.get("type") == "tool_use"]
        self.assertEqual(tool_uses[0]["name"], "Read")
        self.assertEqual(tool_uses[0]["input"]["file_path"], "app/Models/User.php")

        deltas = [p["text"] for m, p in events if m == "message" and p.get("type") == "text_delta"]
        self.assertIn("Found `User` model.", deltas)


if __name__ == "__main__":
    unittest.main()
