"""Tests for MCPSocketServer newline framing and concurrent connection handling."""
import json
import os
import socket
import threading
import time
import unittest
import uuid
from unittest.mock import patch

from tests.plugin_pkg import load

ms = load("mcp_server")


def _send_mcp_request(sock_path: str, payload: dict, chunk_size: int = 0) -> dict:
    raw = (json.dumps(payload) + "\n").encode()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(3.0)
    try:
        sock.connect(sock_path)
        if chunk_size > 0:
            for i in range(0, len(raw), chunk_size):
                sock.sendall(raw[i:i + chunk_size])
                time.sleep(0.002)
        else:
            sock.sendall(raw)

        buf = b""
        while b"\n" not in buf:
            part = sock.recv(65536)
            if not part:
                break
            buf += part
        return json.loads(buf.decode().strip())
    finally:
        sock.close()


class MCPSocketServerConcurrencyTest(unittest.TestCase):
    def setUp(self):
        self.sock_path = "/tmp/st_mcp_test_{}.sock".format(uuid.uuid4().hex[:8])
        self._patcher = patch.object(ms, "SOCKET_PATH", self.sock_path)
        self._patcher.start()
        self.srv = ms.MCPSocketServer()
        self.srv.start()
        deadline = time.time() + 2.0
        while not os.path.exists(self.sock_path) and time.time() < deadline:
            time.sleep(0.01)

    def tearDown(self):
        self.srv.stop()
        self._patcher.stop()
        if os.path.exists(self.sock_path):
            try:
                os.unlink(self.sock_path)
            except OSError:
                pass

    def test_large_multi_chunk_request_over_64kb_succeeds(self):
        big_str = "x" * 100000
        code = "return len({!r})".format(big_str)
        resp = _send_mcp_request(self.sock_path, {"code": code}, chunk_size=4096)
        self.assertIsNone(resp.get("error"))
        self.assertEqual(resp.get("result"), 100000)

    def test_blocking_wait_on_one_connection_does_not_stall_another(self):
        class SlowSession:
            def __init__(self):
                self.initialized = False
                self.working = False

            def query(self, _prompt):
                pass

        slow_session = SlowSession()

        def release_slow():
            time.sleep(0.6)
            slow_session.initialized = True

        orig_eval = self.srv._eval

        def fake_eval(code, tool=None, caller_view_id=None):
            if code == "__slow__":
                return {
                    "_wait_for_init": True,
                    "_session": slow_session,
                    "_prompt": "hi",
                    "_wait_for_completion": False,
                    "spawned": True,
                }
            return orig_eval(code, tool, caller_view_id=caller_view_id)

        with patch.object(self.srv, "_eval", side_effect=fake_eval):
            slow_out = {}
            t_slow = threading.Thread(
                target=lambda: slow_out.update(_send_mcp_request(self.sock_path, {"code": "__slow__"})),
                daemon=True,
            )
            t_release = threading.Thread(target=release_slow, daemon=True)
            t_slow.start()
            t_release.start()

            time.sleep(0.08)  # Ensure slow connection is accepted and waiting

            t0 = time.time()
            fast_resp = _send_mcp_request(self.sock_path, {"code": "return 40 + 2"})
            fast_elapsed = time.time() - t0

            t_slow.join(timeout=2.0)

        self.assertEqual(fast_resp.get("result"), 42)
        self.assertLess(
            fast_elapsed, 0.35,
            "Fast MCP request was blocked ({:.2f}s) behind slow connection".format(fast_elapsed),
        )
        self.assertTrue(slow_out.get("result", {}).get("initialized"))

    def test_lsp_calls_run_off_sublime_set_timeout_to_prevent_ui_deadlock(self):
        from tests.mock_sublime import sublime
        set_timeout_called = []
        orig_set_timeout = sublime.set_timeout

        def spy_set_timeout(fn, ms=0):
            set_timeout_called.append(True)
            return orig_set_timeout(fn, ms)

        with patch.object(sublime, "set_timeout", side_effect=spy_set_timeout), \
             patch.object(ms.lsp_tools, "hover", return_value={"content": "class Foo"}):
            resp = _send_mcp_request(self.sock_path, {"code": "return lsp_hover('a.php', 1, 1)"})

        self.assertEqual(resp.get("result"), {"content": "class Foo"})
        self.assertEqual(set_timeout_called, [])


if __name__ == "__main__":
    unittest.main()
