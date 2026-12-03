"""Tests for ClaudeSDKClient stream-json control protocol and CLI flags."""
import asyncio
import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
)


class FakeStdin:
    def __init__(self, on_write=None):
        self.lines = []
        self._on_write = on_write

    def write(self, data: bytes):
        for line in data.decode().splitlines():
            if line.strip():
                obj = json.loads(line)
                self.lines.append(obj)
                if self._on_write:
                    self._on_write(obj)

    async def drain(self):
        return None


class FakeStdout:
    def __init__(self):
        self._q = asyncio.Queue()

    def push_json(self, obj: dict):
        self._q.put_nowait((json.dumps(obj) + "\n").encode())

    def close(self):
        self._q.put_nowait(b"")

    async def read(self, _n: int = 65536) -> bytes:
        return await self._q.get()


class FakeProc:
    def __init__(self, on_stdin_write=None):
        self.stdout = FakeStdout()
        self.stdin = FakeStdin(on_write=on_stdin_write)
        self.returncode = None
        self.killed = False

    def kill(self):
        self.killed = True
        self.returncode = -9
        self.stdout.close()


class ClaudeSDKControlProtocolTest(unittest.TestCase):
    def test_build_cmd_wires_permission_prompt_stdio_sandbox_and_tools_disabled(self):
        async def allow_cb(tool_name, tool_input, ctx=None):
            return PermissionResultAllow(updated_input=tool_input)

        opts = ClaudeAgentOptions(
            cli_path="/usr/local/bin/claude",
            permission_mode="acceptEdits",
            can_use_tool=allow_cb,
            sandbox={"enabled": True, "auto_allow_bash_if_sandboxed": True},
            tools_enabled=False,
        )
        client = ClaudeSDKClient(opts)
        client._session_id = "11111111-2222-3333-4444-555555555555"
        cmd = client._build_cmd()

        self.assertIn("--permission-prompt-tool", cmd)
        idx = cmd.index("--permission-prompt-tool")
        self.assertEqual(cmd[idx + 1], "stdio")

        self.assertIn("--tools", cmd)
        t_idx = cmd.index("--tools")
        self.assertEqual(cmd[t_idx + 1], "")

        self.assertIn("--settings", cmd)
        s_idx = cmd.index("--settings")
        self.assertEqual(
            json.loads(cmd[s_idx + 1]),
            {"sandbox": {"enabled": True, "auto_allow_bash_if_sandboxed": True}},
        )

    def test_incoming_can_use_tool_allow_and_deny_send_control_response(self):
        async def run():
            decisions = {}

            async def can_use_tool(tool_name, tool_input, ctx=None):
                if decisions.get(tool_name):
                    modified = dict(tool_input)
                    modified["checked"] = True
                    return PermissionResultAllow(updated_input=modified)
                return PermissionResultDeny(message="Blocked by user")

            opts = ClaudeAgentOptions(can_use_tool=can_use_tool)
            client = ClaudeSDKClient(opts)

            got_responses = asyncio.Event()

            def on_write(obj):
                if len(proc.stdin.lines) >= 2:
                    got_responses.set()

            proc = FakeProc(on_stdin_write=on_write)
            client._proc = proc
            client._reader_task = asyncio.create_task(client._read_stdout())

            decisions["Edit"] = True
            proc.stdout.push_json({
                "type": "control_request",
                "request_id": "perm_1",
                "request": {
                    "subtype": "can_use_tool",
                    "tool_name": "Edit",
                    "input": {"file_path": "a.py"},
                },
            })
            proc.stdout.push_json({
                "type": "control_request",
                "request_id": "perm_2",
                "request": {
                    "subtype": "can_use_tool",
                    "tool_name": "Bash",
                    "input": {"command": "rm -rf /"},
                },
            })

            await asyncio.wait_for(got_responses.wait(), timeout=2.0)
            proc.stdout.push_json({
                "type": "result",
                "session_id": "s1",
                "duration_ms": 10,
                "is_error": False,
                "num_turns": 1,
                "total_cost_usd": 0.0,
            })
            proc.stdout.close()

            msgs = []
            async for m in client.receive_messages():
                msgs.append(m)

            self.assertEqual(len(msgs), 1)
            self.assertIsInstance(msgs[0], ResultMessage)

            by_id = {r["response"]["request_id"]: r["response"] for r in proc.stdin.lines}
            self.assertEqual(by_id["perm_1"]["subtype"], "success")
            self.assertEqual(by_id["perm_1"]["response"]["behavior"], "allow")
            self.assertEqual(
                by_id["perm_1"]["response"]["updatedInput"],
                {"file_path": "a.py", "checked": True},
            )
            self.assertEqual(by_id["perm_2"]["subtype"], "success")
            self.assertEqual(by_id["perm_2"]["response"]["behavior"], "deny")
            self.assertEqual(by_id["perm_2"]["response"]["message"], "Blocked by user")

        asyncio.run(run())

    def test_control_cancel_request_cancels_inflight_permission(self):
        async def run():
            started = asyncio.Event()
            cancelled = asyncio.Event()

            async def slow_can_use_tool(tool_name, tool_input, ctx=None):
                started.set()
                try:
                    await asyncio.sleep(60)
                except asyncio.CancelledError:
                    cancelled.set()
                    raise

            client = ClaudeSDKClient(ClaudeAgentOptions(can_use_tool=slow_can_use_tool))
            proc = FakeProc()
            client._proc = proc
            client._reader_task = asyncio.create_task(client._read_stdout())

            proc.stdout.push_json({
                "type": "control_request",
                "request_id": "perm_slow",
                "request": {
                    "subtype": "can_use_tool",
                    "tool_name": "Bash",
                    "input": {"command": "sleep 10"},
                },
            })
            await asyncio.wait_for(started.wait(), timeout=2.0)

            proc.stdout.push_json({
                "type": "control_cancel_request",
                "request_id": "perm_slow",
            })
            await asyncio.wait_for(cancelled.wait(), timeout=2.0)
            proc.stdout.close()
            await client._reader_task
            self.assertEqual(proc.stdin.lines, [])

        asyncio.run(run())

    def test_outgoing_set_model_set_permission_mode_and_interrupt_use_control_protocol(self):
        async def run():
            client = ClaudeSDKClient(ClaudeAgentOptions(permission_mode="default"))

            def auto_ack(obj):
                if obj.get("type") == "control_request":
                    proc.stdout.push_json({
                        "type": "control_response",
                        "response": {
                            "subtype": "success",
                            "request_id": obj["request_id"],
                            "response": {},
                        },
                    })

            proc = FakeProc(on_stdin_write=auto_ack)
            client._proc = proc
            client._reader_task = asyncio.create_task(client._read_stdout())

            await client.set_model("sonnet")
            await client.set_permission_mode("acceptEdits")
            await client.interrupt()

            subtypes = [line["request"]["subtype"] for line in proc.stdin.lines]
            self.assertEqual(subtypes, ["set_model", "set_permission_mode", "interrupt"])
            self.assertFalse(proc.killed)

            await client.disconnect()
            self.assertTrue(proc.killed)

        asyncio.run(run())

    def test_query_spawns_process_with_interrupted_false_and_reads_messages(self):
        async def run():
            client = ClaudeSDKClient(ClaudeAgentOptions())
            client._session_id = "22222222-2222-2222-2222-222222222222"
            proc = FakeProc()

            async def fake_exec(*_args, **_kwargs):
                proc.stdout.push_json({
                    "type": "result",
                    "session_id": "22222222-2222-2222-2222-222222222222",
                    "duration_ms": 5,
                    "is_error": False,
                    "num_turns": 1,
                    "total_cost_usd": 0.01,
                })
                proc.stdout.close()
                return proc

            with patch("builtins.open", unittest.mock.mock_open()), \
                 patch("asyncio.create_subprocess_exec", side_effect=fake_exec):
                await client.query("Hello")
                msgs = [m async for m in client.receive_messages()]

            self.assertFalse(client._interrupted)
            self.assertEqual(len(msgs), 1)
            self.assertIsInstance(msgs[0], ResultMessage)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
