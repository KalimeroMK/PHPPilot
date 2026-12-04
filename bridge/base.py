"""Base bridge class with shared JSON-RPC loop and utilities.

Every backend bridge (Claude, OpenAI, Kimi, Codex, Copilot) inherits from
BaseBridge and implements handle_request. The loop lives here because each
copy of it used to drift: one dispatched serially, so a permission response
could not be read while the query that asked for it was still awaiting.
"""
import asyncio
import json
import sys
from abc import abstractmethod
from typing import Any, Optional

from rpc_helpers import send_error


class BaseBridge:
    """Base class for JSON-RPC bridges communicating over stdio."""

    def __init__(self, name: str = "bridge", buffer_limit: int = 1024 * 1024 * 1024):
        self.name = name
        self.buffer_limit = buffer_limit
        self.running = True
        self.current_task: Optional[asyncio.Task] = None
        self.interrupted = False

    def log(self, message: str) -> None:
        """One diagnostic line. Bridges with their own log file override this."""
        sys.stderr.write("[{}] {}\n".format(self.name, message))
        sys.stderr.flush()

    @abstractmethod
    async def handle_request(self, req: dict) -> None:
        """Handle a single JSON-RPC request.

        Subclasses must implement this method to dispatch requests
        to backend-specific handlers.
        """
        raise NotImplementedError

    async def run(self) -> None:
        """Attach a reader to stdin and dispatch everything that arrives."""
        self.log("starting")
        reader = await self.open_stdin()
        self.log("StreamReader limit {} bytes".format(self.buffer_limit))
        await self.dispatch_lines(reader)

    async def open_stdin(self) -> asyncio.StreamReader:
        """Wrap stdin in a StreamReader with this bridge's buffer limit."""
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader(limit=self.buffer_limit)
        protocol = asyncio.StreamReaderProtocol(reader)
        await loop.connect_read_pipe(lambda: protocol, sys.stdin)
        return reader

    async def dispatch_lines(self, reader: asyncio.StreamReader) -> None:
        """Read newline-delimited JSON-RPC and hand each request to a task."""
        while self.running:
            try:
                line = await reader.readline()
                if not line:
                    break
                req = json.loads(line.decode())
                if not isinstance(req, dict):
                    # Valid JSON, wrong shape. Left alone it reached the
                    # handler as a str and blew up where nothing could answer.
                    send_error(None, -32600, "Invalid Request: expected a JSON object")
                    self.log("ignored non-object request: {}".format(type(req).__name__))
                    continue
                # Never await here: a query can wait on a permission response
                # that only arrives if this loop keeps reading.
                asyncio.create_task(self._safe_handle(req))
            except asyncio.LimitOverrunError as e:
                send_error(None, -32000, f"Message too large: {e}")
                self.log("limit overrun: {}".format(e))
                try:
                    await reader.readuntil(b'\n')
                except Exception:
                    pass
            except json.JSONDecodeError as e:
                send_error(None, -32700, f"Parse error: {e}")
                self.log("JSON decode error: {}".format(e))
            except Exception as e:
                send_error(None, -32000, f"Internal error: {e}")
                self.log("reader error: {}".format(e))

    async def _safe_handle(self, req: dict) -> None:
        """Wrap handle_request with error handling."""
        try:
            await self.handle_request(req)
        except Exception as e:
            req_id = req.get("id") if isinstance(req, dict) else None
            send_error(req_id, -32000, str(e))
            self.log("request handler error: {}".format(e))

    def serialize(self, obj: Any) -> Any:
        """Serialize dataclass objects to JSON-compatible dicts."""
        from dataclasses import asdict, is_dataclass
        if is_dataclass(obj) and not isinstance(obj, type):
            return {k: self.serialize(v) for k, v in asdict(obj).items()}
        if isinstance(obj, list):
            return [self.serialize(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self.serialize(v) for k, v in obj.items()}
        return obj


async def run_bridge(bridge_class: type, **kwargs) -> None:
    """Instantiate and run a bridge class.

    Usage:
        if __name__ == "__main__":
            asyncio.run(run_bridge(MyBridge))
    """
    bridge = bridge_class(**kwargs)
    await bridge.run()
