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


class DebugWaitTest(MCPSocketServerConcurrencyTest):
    """The debug adapter answers on the main thread, so the wait happens here."""

    def test_evaluate_result_is_unwrapped_for_the_caller(self):
        box = {"value": {"expression": "$x", "result": "42", "type": "int"}, "error": None}
        event = threading.Event()
        event.set()
        with patch.object(ms.MCPSocketServer, "_debug_evaluate",
                          return_value={"_wait_debug": True, "_box": box,
                                        "_event": event, "_timeout": 2}):
            resp = _send_mcp_request(self.sock_path, {"code": "return debug_evaluate('$x')"})
        self.assertEqual(resp["result"]["result"], "42")
        self.assertNotIn("_wait_debug", resp["result"])

    def test_an_adapter_error_comes_back_as_an_error(self):
        box = {"value": None, "error": "undefined variable"}
        event = threading.Event()
        event.set()
        with patch.object(ms.MCPSocketServer, "_debug_evaluate",
                          return_value={"_wait_debug": True, "_box": box,
                                        "_event": event, "_timeout": 2}):
            resp = _send_mcp_request(self.sock_path, {"code": "return debug_evaluate('$x')"})
        self.assertEqual(resp["result"], {"error": "undefined variable"})

    def test_a_silent_adapter_times_out_instead_of_hanging(self):
        box = {"value": None, "error": None}
        event = threading.Event()  # never set
        with patch.object(ms.MCPSocketServer, "_debug_evaluate",
                          return_value={"_wait_debug": True, "_box": box,
                                        "_event": event, "_timeout": 0.2}):
            resp = _send_mcp_request(self.sock_path, {"code": "return debug_evaluate('$x')"})
        self.assertIn("did not answer", resp["result"]["error"])

    def test_read_only_debug_calls_need_no_wait(self):
        with patch.object(ms.MCPSocketServer, "_debug_status",
                          return_value={"installed": True, "running": False}):
            resp = _send_mcp_request(self.sock_path, {"code": "return debug_status()"})
        self.assertEqual(resp["result"], {"installed": True, "running": False})


class FindFileCacheAndSplitTest(unittest.TestCase):
    def test_mcp_server_split_into_focused_modules(self):
        from tests.plugin_pkg import ROOT
        editor_mod = load("mcp_handlers_editor")
        sess_mod = load("mcp_handlers_session")
        self.assertTrue(hasattr(editor_mod, "MCPEditorHandlersMixin"))
        self.assertTrue(hasattr(sess_mod, "MCPSessionAndTerminalHandlersMixin"))
        with open(os.path.join(ROOT, "mcp_server.py"), "r", encoding="utf-8") as f:
            line_count = sum(1 for _ in f)
        self.assertLess(line_count, 450)

    def test_find_file_caches_directory_listing_within_ttl(self):
        import tempfile
        from unittest.mock import MagicMock

        editor_mod = load("mcp_handlers_editor")
        editor_mod._FILE_LIST_CACHE.clear()

        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "app", "Models"))
            with open(os.path.join(tmp, "app", "Models", "Brand.php"), "w") as f:
                f.write("<?php")
            with open(os.path.join(tmp, "app", "Models", "User.php"), "w") as f:
                f.write("<?php")

            srv = ms.MCPSocketServer()
            win = MagicMock()
            win.folders.return_value = [tmp]

            walk_calls = []
            orig_walk = os.walk

            def counting_walk(*args, **kwargs):
                walk_calls.append(args[0])
                return orig_walk(*args, **kwargs)

            with patch.object(srv, "_get_window", return_value=win), \
                 patch("os.walk", side_effect=counting_walk):
                r1 = srv._find_file("Brand")
                r2 = srv._find_file("User")

            self.assertEqual(r1, [os.path.join("app", "Models", "Brand.php")])
            self.assertEqual(r2, [os.path.join("app", "Models", "User.php")])
            self.assertEqual(len(walk_calls), 1, "Second _find_file call should hit TTL cache")


if __name__ == "__main__":
    unittest.main()
