"""
Compatibility wrapper for claude_agent_sdk using Claude Code CLI
(--output-format=stream-json --input-format=stream-json).

This replaces the private claude-agent-sdk Python package which is no longer
available. It wraps the official `claude` CLI binary and converts its JSON
stream events into the same dataclass objects the original SDK produced,
including bidirectional control_request / control_response handling over stdio.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Union


def _runtime_dir() -> str:
    """Same directory the plugin host uses; constants.py owns the definition."""
    try:
        from constants import RUNTIME_DIR
        return RUNTIME_DIR
    except Exception:
        # Running outside the plugin tree (bare SDK use): keep a private dir.
        path = os.path.join(tempfile.gettempdir(), "sublime-claude")
        os.makedirs(path, mode=0o700, exist_ok=True)
        return path


# ---------------------------------------------------------------------------
# Dataclasses (same interface as original SDK)
# ---------------------------------------------------------------------------

@dataclass
class TextBlock:
    text: str


@dataclass
class ThinkingBlock:
    thinking: str


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict


@dataclass
class ToolResultBlock:
    tool_use_id: str
    content: Any
    is_error: bool = False


@dataclass
class AssistantMessage:
    content: list
    usage: Optional[dict] = None


@dataclass
class UserMessage:
    content: list


@dataclass
class SystemMessage:
    subtype: str
    data: Optional[dict] = None


@dataclass
class ResultMessage:
    session_id: str
    duration_ms: int
    is_error: bool
    num_turns: int
    total_cost_usd: float
    usage: Optional[dict] = None
    stop_reason: Optional[str] = None


@dataclass
class StreamEvent:
    event: dict


@dataclass
class PermissionResultAllow:
    updated_input: Optional[dict] = None


@dataclass
class PermissionResultDeny:
    message: str = ""
    interrupt: bool = False


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------

@dataclass
class ClaudeAgentOptions:
    allowed_tools: list = field(default_factory=list)
    permission_mode: str = "default"
    cwd: Optional[str] = None
    system_prompt: str = ""
    can_use_tool: Optional[Callable] = None
    resume: Optional[str] = None
    fork_session: bool = False
    setting_sources: list = field(default_factory=list)
    max_buffer_size: int = 100 * 1024 * 1024
    include_partial_messages: bool = True
    cli_path: str = "claude"
    model: Optional[str] = None
    betas: Optional[list] = None
    effort: Optional[str] = None
    sandbox: Optional[dict] = None
    mcp_servers: Optional[dict] = None
    agents: Optional[dict] = None
    plugins: Optional[list] = None
    extra_args: Optional[dict] = None
    tools_enabled: bool = True


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

class ClaudeSDKClient:
    def __init__(self, options: ClaudeAgentOptions):
        self.options = options
        self._session_id: Optional[str] = options.resume
        self._has_started_once: bool = bool(options.resume)
        self._message_queue: asyncio.Queue[Any] = asyncio.Queue()
        self._reader_task: Optional[asyncio.Task] = None
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._stderr_file: Optional[Any] = None
        self._interrupted = False
        self._model: Optional[str] = options.model
        self._rt_dir = _runtime_dir()
        self._log_path = os.path.join(self._rt_dir, "claude_bridge.log")
        self._write_lock: Optional[asyncio.Lock] = None
        self._req_counter: int = 0
        self._pending_control_responses: Dict[str, asyncio.Future] = {}
        self._inflight_control_requests: Dict[str, asyncio.Task] = {}

    def _log(self, msg: str) -> None:
        try:
            with open(self._log_path, "a") as f:
                f.write(f"[sdk_wrapper] {msg}\n")
        except Exception:
            pass

    async def _write_stdin(self, payload: dict) -> None:
        if not self._proc or not self._proc.stdin:
            raise RuntimeError("CLI stdin is not available")
        if self._write_lock is None:
            self._write_lock = asyncio.Lock()
        line = (json.dumps(payload) + "\n").encode()
        async with self._write_lock:
            self._proc.stdin.write(line)
            await self._proc.stdin.drain()

    async def connect(self) -> None:
        """Verify CLI availability and set up session."""
        proc = await asyncio.create_subprocess_exec(
            self.options.cli_path, "--version",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(f"claude CLI not available: {stderr.decode()}")
        self._log(f"claude CLI OK: {stdout.decode().strip()}")
        # Honor session-id from extra_args (set by bridge for fresh sessions)
        if not self._session_id and self.options.extra_args:
            sid = self.options.extra_args.get("session-id")
            if sid:
                self._session_id = sid
        if not self._session_id:
            self._session_id = str(uuid.uuid4())
        self._log(f"session_id={self._session_id}")

    async def _send_control_request(self, request: dict, timeout: float = 10.0) -> dict:
        if not (self._proc and self._proc.returncode is None and self._proc.stdin):
            return {}
        self._req_counter += 1
        req_id = f"req_{self._req_counter}_{uuid.uuid4().hex[:8]}"
        fut = asyncio.get_running_loop().create_future()
        self._pending_control_responses[req_id] = fut
        try:
            await self._write_stdin({
                "type": "control_request",
                "request_id": req_id,
                "request": request,
            })
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            self._pending_control_responses.pop(req_id, None)

    async def set_model(self, model: str) -> None:
        self._model = model
        if self._proc and self._proc.returncode is None:
            try:
                await self._send_control_request({"subtype": "set_model", "model": model})
            except Exception as e:
                self._log(f"set_model control request error: {e}")

    async def set_permission_mode(self, mode: str) -> None:
        self.options.permission_mode = mode
        if self._proc and self._proc.returncode is None:
            try:
                await self._send_control_request({"subtype": "set_permission_mode", "mode": mode})
            except Exception as e:
                self._log(f"set_permission_mode control request error: {e}")

    async def query(self, prompt: Union[str, AsyncIterator]) -> None:
        """Write the prompt directly to the persistent CLI stdin."""
        await self._ensure_process()

        if isinstance(prompt, str):
            content = [{"type": "text", "text": prompt}]
        else:
            # async generator of messages (multimodal)
            messages = []
            async for msg in prompt:
                messages.append(msg)
            first = messages[0]
            if isinstance(first, dict) and "message" in first:
                msg = first["message"]
                content = msg.get("content", [])
            else:
                content = [{"type": "text", "text": str(messages)}]

        input_msg = {
            "type": "user",
            "message": {"role": "user", "content": content},
        }
        self._log(f"input={json.dumps(input_msg)[:200]}")
        await self._write_stdin(input_msg)

    async def receive_messages(self) -> AsyncIterator[Any]:
        """Yield SDK message objects from the persistent CLI output queue."""
        while True:
            msg = await self._message_queue.get()
            if msg is None:
                break
            yield msg

    def _build_cmd(self) -> List[str]:
        cmd = [
            self.options.cli_path,
            "-p",
            "--output-format", "stream-json",
            "--input-format", "stream-json",
            "--verbose",
        ]
        if self.options.include_partial_messages:
            cmd.append("--include-partial-messages")

        if self.options.can_use_tool and self.options.permission_mode != "bypassPermissions":
            cmd.extend(["--permission-prompt-tool", "stdio"])

        if self.options.permission_mode:
            cmd.extend(["--permission-mode", self.options.permission_mode])

        if not self.options.tools_enabled:
            cmd.extend(["--tools", ""])

        if self.options.sandbox:
            cmd.extend(["--settings", json.dumps({"sandbox": self.options.sandbox})])

        if self.options.resume or self._has_started_once:
            cmd.append(f"--resume={self._session_id}")
        elif self._session_id:
            cmd.append(f"--session-id={self._session_id}")
        else:
            self._session_id = str(uuid.uuid4())
            cmd.append(f"--session-id={self._session_id}")

        if self.options.fork_session:
            cmd.append("--fork-session")

        if self._model:
            cmd.extend(["--model", self._model])

        if self.options.allowed_tools:
            tools_str = ",".join(self.options.allowed_tools)
            cmd.extend(["--allowed-tools", tools_str])

        if self.options.system_prompt:
            cmd.extend(["--append-system-prompt", self.options.system_prompt])

        if self.options.effort:
            cmd.extend(["--effort", self.options.effort])

        if self.options.betas:
            for beta in self.options.betas:
                cmd.extend(["--betas", beta])

        if self.options.extra_args:
            for key, val in self.options.extra_args.items():
                if key == "session-id":
                    continue
                arg_name = f"--{key}"
                if isinstance(val, list):
                    for v in val:
                        cmd.extend([arg_name, str(v)])
                else:
                    cmd.extend([arg_name, str(val)])

        if self.options.mcp_servers:
            mcp_path = os.path.join(self._rt_dir, f"claude_mcp_servers_{self._session_id}.json")
            with open(mcp_path, "w") as f:
                json.dump({"mcpServers": self.options.mcp_servers}, f)
            cmd.extend(["--mcp-config", mcp_path, "--strict-mcp-config"])

        if self.options.agents:
            agents_json = json.dumps(self.options.agents)
            cmd.extend(["--agents", agents_json])

        if self.options.plugins:
            for plugin_dir in self.options.plugins:
                cmd.extend(["--plugin-dir", plugin_dir])

        return cmd

    async def _ensure_process(self) -> None:
        """Start the persistent CLI process if not already running."""
        proc_alive = self._proc is not None and self._proc.returncode is None
        reader_alive = self._reader_task is not None and not self._reader_task.done()

        if proc_alive and reader_alive:
            return  # Process is healthy

        # Drain stale queue messages (e.g. None sentinel from dead reader)
        while not self._message_queue.empty():
            try:
                self._message_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

        await self._kill_process()
        self._interrupted = False
        self._write_lock = None

        cwd = self.options.cwd or os.getcwd()
        cmd = self._build_cmd()

        self._log(f"cmd={cmd}")
        self._stderr_file = open(os.path.join(self._rt_dir, f"claude_cli_stderr_{self._session_id}.log"), "wb")
        self._proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=self._stderr_file,
            cwd=cwd,
        )
        self._reader_task = asyncio.create_task(self._read_stdout())

    async def _handle_control_request(self, data: dict) -> None:
        request_id = data.get("request_id", "")
        req = data.get("request") or {}
        subtype = req.get("subtype", "")
        try:
            if subtype == "can_use_tool":
                if not self.options.can_use_tool:
                    raise RuntimeError("can_use_tool callback is not configured")
                orig_input = req.get("input") or {}
                res = await self.options.can_use_tool(
                    req.get("tool_name", ""),
                    orig_input,
                    req,
                )
                if isinstance(res, PermissionResultAllow):
                    response_data: dict = {
                        "behavior": "allow",
                        "updatedInput": res.updated_input if res.updated_input is not None else orig_input,
                    }
                elif isinstance(res, PermissionResultDeny):
                    response_data = {
                        "behavior": "deny",
                        "message": res.message,
                    }
                    if res.interrupt:
                        response_data["interrupt"] = True
                else:
                    raise TypeError(f"Invalid permission callback result: {type(res)}")
            else:
                raise RuntimeError(f"Unsupported control_request subtype: {subtype}")

            await self._write_stdin({
                "type": "control_response",
                "response": {
                    "subtype": "success",
                    "request_id": request_id,
                    "response": response_data,
                },
            })
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self._log(f"control_request {subtype} error: {e}")
            try:
                await self._write_stdin({
                    "type": "control_response",
                    "response": {
                        "subtype": "error",
                        "request_id": request_id,
                        "error": str(e),
                    },
                })
            except Exception:
                pass
        finally:
            self._inflight_control_requests.pop(request_id, None)

    def _dispatch_raw_event(self, data: dict) -> Any:
        etype = data.get("type")
        if etype == "control_request":
            req_id = data.get("request_id", "")
            task = asyncio.create_task(self._handle_control_request(data))
            if req_id:
                self._inflight_control_requests[req_id] = task
            return None

        if etype == "control_cancel_request":
            cancel_id = data.get("request_id", "")
            inflight = self._inflight_control_requests.pop(cancel_id, None)
            if inflight and not inflight.done():
                inflight.cancel()
            return None

        if etype == "control_response":
            resp = data.get("response") or {}
            req_id = resp.get("request_id", "")
            fut = self._pending_control_responses.pop(req_id, None)
            if fut and not fut.done():
                if resp.get("subtype") == "error":
                    fut.set_exception(RuntimeError(resp.get("error", "Control request failed")))
                else:
                    fut.set_result(resp.get("response") or {})
            return None

        return self._convert_event(data)

    async def _read_stdout(self) -> None:
        """Read JSON lines from stdout and enqueue SDK objects.

        Uses chunked reading instead of readline() to avoid the default
        64KB StreamReader limit that breaks on large tool results.
        """
        try:
            buffer = b""
            while True:
                if self._interrupted:
                    break
                chunk = await self._proc.stdout.read(65536)
                if not chunk:
                    rc = None
                    if self._proc:
                        try:
                            await asyncio.wait_for(self._proc.wait(), timeout=1.0)
                        except Exception:
                            pass
                        rc = self._proc.returncode
                        self._log(f"stdout EOF, returncode={rc}")
                    # Process any remaining data in buffer
                    if buffer.strip():
                        try:
                            data = json.loads(buffer.decode())
                            msg = self._dispatch_raw_event(data)
                            if msg:
                                await self._message_queue.put(msg)
                        except json.JSONDecodeError:
                            pass
                    if rc not in (0, None) and not self._interrupted:
                        err_tail = f"claude CLI exited with code {rc}"
                        try:
                            stderr_path = os.path.join(self._rt_dir, f"claude_cli_stderr_{self._session_id}.log")
                            if os.path.isfile(stderr_path):
                                with open(stderr_path, "r", encoding="utf-8", errors="replace") as sf:
                                    lines = [ln.strip() for ln in sf.read().splitlines() if ln.strip()]
                                if lines:
                                    err_tail = lines[-1]
                        except Exception:
                            pass
                        await self._message_queue.put(SystemMessage("error", {"message": err_tail}))
                    break
                buffer += chunk
                while b"\n" in buffer:
                    idx = buffer.index(b"\n")
                    line = buffer[:idx + 1]
                    buffer = buffer[idx + 1:]
                    try:
                        data = json.loads(line.decode())
                    except json.JSONDecodeError:
                        continue
                    msg = self._dispatch_raw_event(data)
                    if msg:
                        await self._message_queue.put(msg)
        except Exception as e:
            self._log(f"read_stdout error: {e}")
            if not self._interrupted:
                await self._message_queue.put(SystemMessage("error", {"message": str(e)}))
        finally:
            for fut in list(self._pending_control_responses.values()):
                if not fut.done():
                    fut.set_exception(RuntimeError("CLI process exited"))
            self._pending_control_responses.clear()
            for task in list(self._inflight_control_requests.values()):
                if not task.done():
                    task.cancel()
            self._inflight_control_requests.clear()
            await self._message_queue.put(None)
            if self._proc:
                try:
                    if self._proc.returncode is None:
                        self._proc.kill()
                except ProcessLookupError:
                    pass
                self._proc = None
            if self._stderr_file:
                try:
                    self._stderr_file.close()
                except Exception:
                    pass
                self._stderr_file = None

    def _convert_event(self, data: dict) -> Any:
        etype = data.get("type")

        if etype == "system":
            subtype = data.get("subtype", "")
            if subtype == "init":
                self._has_started_once = True
                if data.get("session_id"):
                    self._session_id = data["session_id"]
            return SystemMessage(subtype, data)

        if etype == "stream_event":
            return StreamEvent(data.get("event", {}))

        if etype == "assistant":
            msg = data.get("message") if isinstance(data.get("message"), dict) else {}
            raw_content = msg.get("content", [])
            content = []
            if isinstance(raw_content, str):
                if raw_content:
                    content.append(TextBlock(text=raw_content))
            elif isinstance(raw_content, list):
                for block in raw_content:
                    if isinstance(block, str):
                        content.append(TextBlock(text=block))
                        continue
                    if not isinstance(block, dict):
                        continue
                    btype = block.get("type")
                    if btype == "text":
                        content.append(TextBlock(text=block.get("text", "")))
                    elif btype == "thinking":
                        content.append(ThinkingBlock(thinking=block.get("thinking", "")))
                    elif btype == "tool_use":
                        content.append(ToolUseBlock(
                            id=block.get("id", ""),
                            name=block.get("name", ""),
                            input=block.get("input", {}),
                        ))
            usage = msg.get("usage")
            return AssistantMessage(content=content, usage=usage)

        if etype == "user":
            msg = data.get("message") if isinstance(data.get("message"), dict) else {}
            raw_content = msg.get("content", [])
            content = []
            if isinstance(raw_content, list):
                for block in raw_content:
                    if not isinstance(block, dict):
                        continue
                    btype = block.get("type")
                    if btype == "tool_result":
                        content.append(ToolResultBlock(
                            tool_use_id=block.get("tool_use_id", ""),
                            content=block.get("content"),
                            is_error=block.get("is_error", False),
                        ))
            return UserMessage(content=content)

        if etype == "result":
            self._has_started_once = True
            if data.get("session_id"):
                self._session_id = data["session_id"]
            return ResultMessage(
                session_id=data.get("session_id", ""),
                duration_ms=data.get("duration_ms", 0),
                is_error=data.get("is_error", False),
                num_turns=data.get("num_turns", 0),
                total_cost_usd=data.get("total_cost_usd", 0.0),
                usage=data.get("usage"),
                stop_reason=data.get("stop_reason"),
            )

        return None

    async def _kill_process(self) -> None:
        self._interrupted = True
        if self._proc:
            try:
                if self._proc.returncode is None:
                    self._proc.kill()
            except ProcessLookupError:
                pass
            self._proc = None
        if self._reader_task and not self._reader_task.done():
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            self._reader_task = None
        if self._stderr_file:
            try:
                self._stderr_file.close()
            except Exception:
                pass
            self._stderr_file = None

    async def interrupt(self) -> None:
        """Send graceful interrupt control request; fall back to killing subprocess."""
        if self._proc and self._proc.returncode is None and self._proc.stdin:
            try:
                await self._send_control_request({"subtype": "interrupt"}, timeout=2.0)
                return
            except Exception as e:
                self._log(f"graceful interrupt failed ({e}), killing subprocess")
        await self._kill_process()

    async def disconnect(self) -> None:
        """Clean up resources and terminate subprocess."""
        await self._kill_process()
