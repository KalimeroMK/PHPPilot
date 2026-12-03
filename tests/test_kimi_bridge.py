"""Tests for persistent Kimi ACP bridge (bridge/kimi_main.py) and Kimi/Gemini backends."""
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


class _EmptyStderr:
    async def readline(self):
        return b""


class FakeACPProcess:
    """Simulates `kimi acp` stdio JSON-RPC server."""

    def __init__(self):
        self.sent = []
        self._out_q = asyncio.Queue()
        self.returncode = None
        self.killed = False
        self.stdin = self
        self.stdout = self
        self.stderr = _EmptyStderr()

    def write(self, data: bytes):
        for raw_line in data.decode("utf-8").splitlines():
            if not raw_line.strip():
                continue
            msg = json.loads(raw_line)
            self.sent.append(msg)
            self._auto_respond(msg)

    async def drain(self):
        return None

    def close(self):
        pass

    async def readline(self):
        return await self._out_q.get()

    async def read(self, _n=65536):
        return await self._out_q.get()

    async def wait(self):
        self.returncode = 0
        return 0

    def kill(self):
        self.killed = True
        self.returncode = -9
        self._out_q.put_nowait(b"")

    def push_server_msg(self, obj: dict):
        self._out_q.put_nowait((json.dumps(obj) + "\n").encode("utf-8"))

    def _auto_respond(self, msg: dict):
        req_id = msg.get("id")
        method = msg.get("method")
        if method == "initialize":
            self.push_server_msg({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"protocolVersion": 1, "agentCapabilities": {"loadSession": True}},
            })
        elif method in ("session/new", "session/resume"):
            self.push_server_msg({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"sessionId": "session_acp_123", "configOptions": []},
            })
        elif method == "session/set_config_option":
            self.push_server_msg({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"configOptions": []},
            })
        elif method == "session/prompt":
            # Stream thought, tool call + update + completion, text chunks, then end_turn
            self.push_server_msg({
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": "session_acp_123",
                    "update": {
                        "sessionUpdate": "agent_thought_chunk",
                        "content": {"type": "text", "text": "Checking file..."},
                    },
                },
            })
            self.push_server_msg({
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": "session_acp_123",
                    "update": {
                        "sessionUpdate": "tool_call",
                        "toolCallId": "tc_acp_1",
                        "title": "Read",
                        "kind": "read",
                        "status": "pending",
                    },
                },
            })
            self.push_server_msg({
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": "session_acp_123",
                    "update": {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": "tc_acp_1",
                        "status": "in_progress",
                        "rawInput": {"path": "app/Models/User.php"},
                        "locations": [{"path": "/proj/app/Models/User.php"}],
                    },
                },
            })
            self.push_server_msg({
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": "session_acp_123",
                    "update": {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": "tc_acp_1",
                        "status": "completed",
                        "rawOutput": "1\t<?php class User {}",
                    },
                },
            })
            self.push_server_msg({
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": "session_acp_123",
                    "update": {
                        "sessionUpdate": "agent_message_chunk",
                        "content": {"type": "text", "text": "Found "},
                    },
                },
            })
            self.push_server_msg({
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": "session_acp_123",
                    "update": {
                        "sessionUpdate": "agent_message_chunk",
                        "content": {"type": "text", "text": "User."},
                    },
                },
            })
            self.push_server_msg({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"stopReason": "end_turn"},
            })


class KimiACPBridgeTest(unittest.TestCase):
    def test_kimi_and_gemini_registered_in_backends(self):
        backends = load("backends")
        self.assertIn("kimi", backends.BACKENDS)
        self.assertIn("gemini", backends.BACKENDS)
        self.assertEqual(backends.get("kimi").bridge_script, "kimi_main.py")
        self.assertEqual(backends.get("gemini").bridge_script, "kimi_main.py")

    def test_persistent_acp_session_streams_tokens_tools_and_reuses_single_process(self):
        import kimi_main as km

        spawned = []
        fake_proc = FakeACPProcess()

        async def fake_exec(*cmd, **_kwargs):
            spawned.append(list(cmd))
            return fake_proc

        async def run():
            bridge = km.Bridge()
            events = []
            results = []

            with patch.object(km, "_resolve_kimi_path", return_value="/usr/local/bin/kimi"), \
                 patch("asyncio.create_subprocess_exec", side_effect=fake_exec), \
                 patch.object(km, "send_notification", side_effect=lambda m, p: events.append((m, p))), \
                 patch.object(km, "send_result", side_effect=lambda i, r: results.append((i, r))):
                await bridge.initialize(1, {
                    "cwd": ROOT,
                    "view_id": "42",
                    "model": "google/gemini-4-carbon",
                    "permission_mode": "acceptEdits",
                    "effort": "low",
                })
                await bridge.query(2, {"prompt": "Inspect User"})
                await bridge.query(3, {"prompt": "Second turn on same warm ACP server"})
                await bridge.handle_request({"id": 4, "method": "set_model", "params": {"model": "kimi-code/k3.1-pro"}})
                await bridge.interrupt(5)
                self.assertFalse(fake_proc.killed)
                await bridge.shutdown(6)
                self.assertTrue(fake_proc.killed)

            # Only ONE `kimi acp` subprocess was ever spawned across both turns!
            self.assertEqual(len(spawned), 1)
            self.assertEqual(spawned[0], ["/usr/local/bin/kimi", "acp"])

            # Sublime MCP server was injected into session/new
            snew_calls = [m for m in fake_proc.sent if m.get("method") == "session/new"]
            self.assertEqual(len(snew_calls), 1)
            mcp_names = [s["name"] for s in snew_calls[0]["params"]["mcpServers"]]
            self.assertIn("sublime", mcp_names)

            # Incremental token streaming & tool normalization verified
            deltas = [p["text"] for m, p in events if m == "message" and p.get("type") == "text_delta"]
            self.assertEqual(deltas[:2], ["Found ", "User."])

            tool_uses = [p for m, p in events if m == "message" and p.get("type") == "tool_use"]
            self.assertEqual(tool_uses[0]["name"], "Read")
            self.assertEqual(tool_uses[0]["input"]["file_path"], "/proj/app/Models/User.php")

            cancels = [m for m in fake_proc.sent if m.get("method") == "session/cancel"]
            self.assertEqual(len(cancels), 1)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
