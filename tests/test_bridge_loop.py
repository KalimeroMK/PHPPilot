"""Tests for the JSON-RPC loop every bridge shares.

Each bridge used to carry its own copy of this loop. They had drifted:
copilot_main awaited each request instead of spawning a task, so a query that
asked for permission could never read the answer. These tests pin the
behaviour the shared loop has to keep.
"""
import asyncio
import importlib
import json
import os
import sys
import unittest
from unittest.mock import patch

BRIDGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bridge")
if BRIDGE_DIR not in sys.path:
    sys.path.insert(0, BRIDGE_DIR)

def _base():
    """The live `base` module.

    tests/test_bridge_imports.py drops modules from sys.modules and imports
    them again on purpose, which makes a second BaseBridge class. Binding
    `BaseBridge` at import time would compare a bridge against the wrong one,
    so every test resolves it now.
    """
    return importlib.import_module("base")


def _reader(*lines):
    """A StreamReader already holding these lines, then EOF."""
    reader = asyncio.StreamReader()
    for line in lines:
        reader.feed_data(line.encode() if isinstance(line, str) else line)
    reader.feed_eof()
    return reader


def _recording_bridge(**kwargs):
    """A BaseBridge subclass built against the live base module."""

    class RecordingBridge(_base().BaseBridge):
        def __init__(self, **kw):
            super().__init__(name="test", **kw)
            self.seen = []
            self.logs = []
            self.order = []

        def log(self, message):
            self.logs.append(message)

        async def handle_request(self, req):
            self.seen.append(req)
            if req.get("method") == "slow":
                self.order.append("slow-start")
                await asyncio.sleep(0.05)
                self.order.append("slow-end")
            elif req.get("method") == "boom":
                raise RuntimeError("handler blew up")
            else:
                self.order.append(req.get("method"))

    return RecordingBridge(**kwargs)


class DispatchTest(unittest.IsolatedAsyncioTestCase):
    async def test_each_line_reaches_the_handler(self):
        bridge = _recording_bridge()
        await bridge.dispatch_lines(_reader(
            '{"id": 1, "method": "a"}\n',
            '{"id": 2, "method": "b"}\n',
        ))
        await asyncio.sleep(0)
        self.assertEqual([r["method"] for r in bridge.seen], ["a", "b"])

    async def test_a_slow_request_does_not_block_the_next_one(self):
        """The reason the loop spawns tasks: permission responses arrive mid-query."""
        bridge = _recording_bridge()
        await bridge.dispatch_lines(_reader(
            '{"id": 1, "method": "slow"}\n',
            '{"id": 2, "method": "fast"}\n',
        ))
        await asyncio.sleep(0.1)
        self.assertEqual(bridge.order, ["slow-start", "fast", "slow-end"])

    async def test_eof_ends_the_loop(self):
        bridge = _recording_bridge()
        await bridge.dispatch_lines(_reader())
        self.assertEqual(bridge.seen, [])

    async def test_running_false_ends_the_loop(self):
        bridge = _recording_bridge()
        bridge.running = False
        await bridge.dispatch_lines(_reader('{"id": 1, "method": "a"}\n'))
        self.assertEqual(bridge.seen, [])

    async def test_malformed_json_is_reported_and_the_loop_survives(self):
        bridge = _recording_bridge()
        with patch.object(_base(), "send_error") as send_error:
            await bridge.dispatch_lines(_reader(
                'not json at all\n',
                '{"id": 2, "method": "b"}\n',
            ))
            await asyncio.sleep(0)
        self.assertEqual(send_error.call_args[0][:2], (None, -32700))
        self.assertEqual([r["method"] for r in bridge.seen], ["b"])

    async def test_valid_json_that_is_not_an_object_is_rejected(self):
        """`"hello"` parses fine, then reached handle_request as a str."""
        bridge = _recording_bridge()
        with patch.object(_base(), "send_error") as send_error:
            await bridge.dispatch_lines(_reader(
                '"hello"\n',
                '[1, 2]\n',
                '{"id": 3, "method": "c"}\n',
            ))
            await asyncio.sleep(0)
        codes = [call[0][1] for call in send_error.call_args_list]
        self.assertEqual(codes, [-32600, -32600])
        self.assertEqual([r["method"] for r in bridge.seen], ["c"])

    async def test_a_handler_exception_answers_that_request_id(self):
        bridge = _recording_bridge()
        with patch.object(_base(), "send_error") as send_error:
            await bridge.dispatch_lines(_reader('{"id": 9, "method": "boom"}\n'))
            await asyncio.sleep(0)
        req_id, code, message = send_error.call_args[0][:3]
        self.assertEqual(req_id, 9)
        self.assertEqual(code, -32000)
        self.assertIn("handler blew up", message)

    async def test_one_bad_handler_does_not_stop_later_requests(self):
        bridge = _recording_bridge()
        with patch.object(_base(), "send_error"):
            await bridge.dispatch_lines(_reader(
                '{"id": 1, "method": "boom"}\n',
                '{"id": 2, "method": "b"}\n',
            ))
            await asyncio.sleep(0)
        self.assertEqual([r["method"] for r in bridge.seen], ["boom", "b"])


class SerializeTest(unittest.TestCase):
    def test_nested_dataclasses_become_plain_data(self):
        from dataclasses import dataclass, field

        @dataclass
        class Inner:
            text: str

        @dataclass
        class Outer:
            name: str
            blocks: list = field(default_factory=list)

        bridge = _recording_bridge()
        out = bridge.serialize(Outer(name="x", blocks=[Inner("hi")]))
        self.assertEqual(out, {"name": "x", "blocks": [{"text": "hi"}]})

    def test_plain_values_pass_through(self):
        bridge = _recording_bridge()
        self.assertEqual(bridge.serialize({"a": [1, "b", None]}), {"a": [1, "b", None]})


class EveryBridgeUsesTheSharedLoopTest(unittest.TestCase):
    """A bridge that reimplements the loop is how the copilot bug happened."""

    BRIDGES = {
        "main": "Bridge",
        "openai_main": "Bridge",
        "kimi_main": "Bridge",
        "codex_main": "CodexBridge",
        "copilot_main": "CopilotBridge",
    }

    def _bridge_class(self, module, name):
        """Re-import the bridge so it binds to whatever `base` is loaded now."""
        _base()
        sys.modules.pop(module, None)
        return getattr(importlib.import_module(module), name)

    def test_all_bridges_subclass_base(self):
        for module, name in self.BRIDGES.items():
            with self.subTest(bridge=module):
                cls = self._bridge_class(module, name)
                self.assertTrue(issubclass(cls, _base().BaseBridge))

    def test_no_bridge_defines_its_own_read_loop(self):
        for module, name in self.BRIDGES.items():
            with self.subTest(bridge=module):
                cls = self._bridge_class(module, name)
                self.assertNotIn("dispatch_lines", cls.__dict__,
                                 "{} reimplements the read loop".format(module))
                self.assertNotIn("run", cls.__dict__,
                                 "{} reimplements run()".format(module))

    def test_all_bridges_construct_without_arguments(self):
        for module, name in self.BRIDGES.items():
            with self.subTest(bridge=module):
                bridge = self._bridge_class(module, name)()
                self.assertTrue(bridge.running)
                self.assertGreater(bridge.buffer_limit, 0)

    def test_mutable_state_is_per_instance(self):
        """A dict on the class is shared by every session in the process."""
        for module, name in self.BRIDGES.items():
            with self.subTest(bridge=module):
                cls = self._bridge_class(module, name)
                shared = [k for k, v in vars(cls).items()
                  if isinstance(v, (dict, list, set)) and not k.startswith("__")]
                self.assertEqual(shared, [], "{} holds mutable class state".format(module))


if __name__ == "__main__":
    unittest.main()
