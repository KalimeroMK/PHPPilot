"""Tests for MCP tool routing."""
import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.mock_sublime import sublime, sublime_plugin

from tool_router import ToolRouter


class ToolRouterTest(unittest.TestCase):
    """Test tool routing registry."""

    def test_register_and_lookup(self):
        """Tools can be registered and looked up."""
        router = ToolRouter()
        router.register("test_tool", lambda args: "test_result")
        
        self.assertTrue(router.has_tool("test_tool"))
        result = router.route("test_tool", {})
        self.assertEqual(result, "test_result")

    def test_missing_tool(self):
        """Missing tool raises ValueError."""
        router = ToolRouter()
        with self.assertRaises(ValueError) as ctx:
            router.route("nonexistent", {})
        self.assertIn("Unknown tool", str(ctx.exception))

    def test_multiple_tools(self):
        """Multiple tools can be registered."""
        router = ToolRouter()
        router.register("tool_a", lambda args: "a")
        router.register("tool_b", lambda args: "b")
        
        self.assertEqual(router.route("tool_a", {}), "a")
        self.assertEqual(router.route("tool_b", {}), "b")

    def test_tool_args_passed(self):
        """Arguments are passed to tool handler."""
        router = ToolRouter()
        router.register("echo", lambda args: args.get("msg", ""))
        
        result = router.route("echo", {"msg": "hello"})
        self.assertEqual(result, "hello")

    def test_has_tool_false(self):
        """has_tool returns False for unregistered tools."""
        router = ToolRouter()
        self.assertFalse(router.has_tool("unknown"))


import asyncio
from unittest.mock import MagicMock, patch
from tests.plugin_pkg import ROOT, load


class SublimeRouterEvalIntegrationTest(unittest.TestCase):
    def test_unregister_notification_resolves_in_mcp_eval(self):
        tr = load("tool_router")
        ms = load("mcp_server")
        router = tr.create_sublime_router()
        code = router.route("unregister_notification", {"notification_id": "ntf-123"})

        srv = ms.MCPSocketServer()
        with patch.object(srv, "_unregister_notification", return_value={"ok": True}) as mock_unreg:
            res = srv._eval(code, caller_view_id=42)
        mock_unreg.assert_called_once_with("ntf-123")
        self.assertEqual(res, {"ok": True})

    def test_chatroom_commands_resolve_in_mcp_eval_without_view_nameerror(self):
        tr = load("tool_router")
        ms = load("mcp_server")
        router = tr.create_sublime_router()
        code = router.route("chatroom", {"cmd": "join general"})

        srv = ms.MCPSocketServer()
        with patch.object(ms, "chatroom_join", return_value={"joined": "general"}) as mock_join:
            res = srv._eval(code, caller_view_id=77)
        mock_join.assert_called_once_with(77, "general")
        self.assertEqual(res, {"joined": "general"})

    def test_bridge_handles_set_permission_mode(self):
        sys.path.insert(0, os.path.join(ROOT, "bridge"))
        import main as bridge_main
        bridge = bridge_main.Bridge()
        from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient
        bridge.options = ClaudeAgentOptions(permission_mode="default")
        bridge.client = ClaudeSDKClient(options=bridge.options)

        with patch.object(bridge_main, "send_result") as mock_send_result, \
             patch.object(bridge_main, "send_error") as mock_send_error:
            asyncio.run(bridge.handle_request({
                "id": 9,
                "method": "set_permission_mode",
                "params": {"mode": "bypassPermissions"},
            }))
        mock_send_error.assert_not_called()
        mock_send_result.assert_called_once_with(9, {"ok": True})
        self.assertEqual(bridge.options.permission_mode, "bypassPermissions")
        self.assertEqual(bridge.client.options.permission_mode, "bypassPermissions")


if __name__ == "__main__":
    unittest.main()
