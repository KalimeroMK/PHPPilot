"""MCP handlers that expose the running debug session to the model.

This is the part PhpStorm cannot do: instead of reasoning about the code and
guessing, the model reads the stack it is actually stopped on and asks the
debugger for a value.

`evaluate` is the only one that has to wait for the adapter. It cannot block
here, because the Debugger package drives its event loop on Sublime's main
thread and this runs on that thread too. It hands the socket server a box and
an event instead, and mcp_server waits on them from the connection thread.
"""
from . import php_debug

EVALUATE_TIMEOUT = 15


class MCPDebugHandlersMixin:
    """Read-only view of the debugger, plus evaluate in the paused frame."""

    def _debug_status(self) -> dict:
        return php_debug.status(self._get_window())

    def _debug_stack(self, limit: int = 20) -> dict:
        return php_debug.stack(self._get_window(), limit=limit)

    def _debug_scopes(self) -> dict:
        return php_debug.scopes(self._get_window())

    def _debug_locals(self, scope: str = "Locals") -> dict:
        box, event = php_debug.variables_async(self._get_window(), scope)
        return {"_wait_debug": True, "_box": box, "_event": event,
                "_timeout": EVALUATE_TIMEOUT}

    def _debug_evaluate(self, expression: str) -> dict:
        expression = (expression or "").strip()
        if not expression:
            return {"error": "Usage: evaluate <expression>"}
        box, event = php_debug.evaluate_async(self._get_window(), expression)
        return {
            "_wait_debug": True,
            "_box": box,
            "_event": event,
            "_timeout": EVALUATE_TIMEOUT,
        }
