#!/usr/bin/env python3
"""
Bridge for Kimi Code CLI (`kimi`), powering both Kimi and Gemini subscriptions.
Runs `kimi -p <prompt> --output-format stream-json` per turn and preserves
conversation state across turns and restarts via `-S <session_id>`.
"""
import asyncio
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).parent.parent))
from logger import get_bridge_logger
from rpc_helpers import send_error, send_notification, send_result
from base import BaseBridge, run_bridge

_logger = get_bridge_logger()

_MODEL_ALIASES = {
    "kimi-for-coding": "kimi-code/kimi-for-coding",
    "kimi-for-coding-highspeed": "kimi-code/kimi-for-coding-highspeed",
    "k3": "kimi-code/k3",
    "k3.1-pro": "kimi-code/k3.1-pro",
    "gemini-4-carbon": "google/gemini-4-carbon",
    "gemini-3.8-flash": "google/gemini-3.8-flash",
    "gemini-2.5-pro": "google/gemini-2.5-pro",
    "gemini-2.5-flash": "google/gemini-2.5-flash",
}


def _resolve_kimi_path(configured: str = "") -> str:
    if configured and configured != "kimi" and os.path.isfile(configured):
        return configured
    home = os.path.expanduser("~")
    # Prefer kimi-code (~/.kimi-code/bin/kimi) over legacy /opt/homebrew/bin/kimi (kimi-cli v1)
    preferred = os.path.join(home, ".kimi-code", "bin", "kimi")
    if os.path.isfile(preferred) and os.access(preferred, os.X_OK):
        return preferred
    found = shutil.which("kimi")
    if found:
        return found
    for candidate in (
        "/opt/homebrew/bin/kimi",
        "/usr/local/bin/kimi",
        os.path.join(home, ".local", "bin", "kimi"),
    ):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return "kimi"


def _normalize_tool_input(name: str, args: dict) -> dict:
    out = dict(args or {})
    if name in ("Read", "Write", "Edit", "ReadMediaFile"):
        if "path" in out and "file_path" not in out:
            out["file_path"] = out["path"]
    return out


class Bridge(BaseBridge):
    def __init__(self):
        super().__init__(name="kimi")
        self.cli_path: str = "kimi"
        self.cwd: str = "."
        self.model: str = ""
        self.session_id: Optional[str] = None
        self.permission_mode: str = "acceptEdits"
        self.additional_dirs: List[str] = []
        self._proc: Optional[asyncio.subprocess.Process] = None

    async def handle_request(self, req: dict) -> None:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params", {})

        try:
            if method == "initialize":
                await self.initialize(req_id, params)
            elif method == "query":
                await self.query(req_id, params)
            elif method == "interrupt":
                await self.interrupt(req_id)
            elif method == "shutdown":
                await self.shutdown(req_id)
            elif method == "set_model":
                model = params.get("model")
                if model:
                    self.model = _MODEL_ALIASES.get(model, model)
                send_result(req_id, {"ok": True})
            elif method == "set_permission_mode":
                mode = params.get("mode")
                if mode:
                    self.permission_mode = mode
                send_result(req_id, {"ok": True})
            else:
                send_error(req_id, -32601, f"Method not found: {method}")
        except Exception as e:
            send_error(req_id, -32000, str(e))

    async def initialize(self, req_id: int, params: dict) -> None:
        self.cli_path = _resolve_kimi_path(params.get("kimi_cli_path", ""))
        self.cwd = params.get("cwd") or os.getcwd()
        self.permission_mode = params.get("permission_mode", "acceptEdits")
        self.additional_dirs = list(params.get("additional_dirs") or [])
        raw_model = params.get("model") or ""
        self.model = _MODEL_ALIASES.get(raw_model, raw_model)

        resume_id = params.get("resume")
        if resume_id:
            self.session_id = resume_id

        send_notification("message", {
            "type": "system",
            "subtype": "init",
            "data": {"model": self.model or "kimi"},
        })
        send_result(req_id, {
            "status": "initialized",
            "session_id": self.session_id or "",
            "mcp_servers": [],
            "agents": [],
        })

    def _build_cmd(self, prompt: str) -> List[str]:
        cmd = [
            self.cli_path,
            "-p", prompt,
            "--output-format", "stream-json",
        ]
        if self.session_id:
            cmd.extend(["-S", self.session_id])
        if self.model:
            cmd.extend(["-m", self.model])
        if self.permission_mode == "plan":
            cmd.append("--plan")
        for extra_dir in self.additional_dirs:
            if extra_dir:
                cmd.extend(["--add-dir", str(extra_dir)])
        return cmd

    def _handle_stream_obj(self, obj: dict) -> None:
        role = obj.get("role")
        if role == "meta":
            if obj.get("type") == "session.resume_hint" and obj.get("session_id"):
                self.session_id = obj["session_id"]
            return

        if role == "assistant":
            for tc in obj.get("tool_calls") or []:
                func = tc.get("function") or {}
                name = func.get("name", "")
                raw_args = func.get("arguments", {})
                if isinstance(raw_args, str):
                    try:
                        parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                    except ValueError:
                        parsed_args = {}
                elif isinstance(raw_args, dict):
                    parsed_args = raw_args
                else:
                    parsed_args = {}
                send_notification("message", {
                    "type": "tool_use",
                    "id": tc.get("id", ""),
                    "name": name,
                    "input": _normalize_tool_input(name, parsed_args),
                    "background": False,
                })

            content = obj.get("content")
            if isinstance(content, str) and content:
                send_notification("message", {"type": "text_delta", "text": content})
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict):
                        ptype = part.get("type")
                        if ptype == "text" and part.get("text"):
                            send_notification("message", {"type": "text_delta", "text": part["text"]})
                        elif ptype in ("think", "thinking") and part.get("think"):
                            send_notification("message", {"type": "thinking", "thinking": part["think"]})
            return

        if role == "tool":
            content = obj.get("content", "")
            if isinstance(content, list):
                content = "\n".join(
                    p.get("text", str(p)) if isinstance(p, dict) else str(p)
                    for p in content
                )
            is_err = bool(obj.get("is_error")) or str(content).startswith("<system>ERROR")
            send_notification("message", {
                "type": "tool_result",
                "tool_use_id": obj.get("tool_call_id", ""),
                "content": str(content),
                "is_error": is_err,
            })

    async def query(self, req_id: int, params: dict) -> None:
        prompt = params.get("prompt", "")
        if not prompt:
            send_error(req_id, -32602, "Missing prompt")
            return

        if self.current_task and not self.current_task.done():
            await self._terminate_proc()

        self.interrupted = False

        async def run_query():
            t0 = time.monotonic()
            cmd = self._build_cmd(prompt)
            cwd = self.cwd if os.path.isdir(self.cwd) else os.getcwd()
            self._proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
            )
            buf = b""
            while True:
                if self.interrupted:
                    break
                chunk = await self._proc.stdout.read(65536)
                if not chunk:
                    if buf.strip():
                        try:
                            self._handle_stream_obj(json.loads(buf.decode("utf-8", errors="replace")))
                        except ValueError:
                            pass
                    break
                buf += chunk
                while b"\n" in buf:
                    idx = buf.index(b"\n")
                    line = buf[:idx]
                    buf = buf[idx + 1:]
                    text_line = line.decode("utf-8", errors="replace").strip()
                    if not text_line:
                        continue
                    try:
                        self._handle_stream_obj(json.loads(text_line))
                    except ValueError:
                        continue

            stderr_bytes = await self._proc.stderr.read()
            rc = await self._proc.wait()
            self._proc = None
            dur_ms = int((time.monotonic() - t0) * 1000)

            if self.interrupted:
                send_result(req_id, {"status": "interrupted"})
                return

            if rc != 0:
                err_text = stderr_bytes.decode("utf-8", errors="replace").strip() or f"kimi exited with code {rc}"
                send_error(req_id, -32000, err_text)
                return

            send_notification("message", {
                "type": "result",
                "session_id": self.session_id or "",
                "duration_ms": dur_ms,
                "is_error": False,
                "num_turns": 1,
                "total_cost_usd": 0.0,
                "usage": {},
                "stop_reason": "stop",
            })
            send_result(req_id, {"status": "complete"})

        self.current_task = asyncio.create_task(run_query())
        try:
            await self.current_task
        except asyncio.CancelledError:
            await self._terminate_proc()
            send_result(req_id, {"status": "interrupted"})
        except Exception as e:
            _logger.error(f"Kimi bridge query error: {e}")
            send_error(req_id, -32000, str(e))

    async def _terminate_proc(self) -> None:
        self.interrupted = True
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.kill()
            except ProcessLookupError:
                pass
            self._proc = None
        if self.current_task and not self.current_task.done():
            self.current_task.cancel()
            try:
                await self.current_task
            except asyncio.CancelledError:
                pass

    async def interrupt(self, req_id: int) -> None:
        await self._terminate_proc()
        send_result(req_id, {"status": "interrupted"})

    async def shutdown(self, req_id: int) -> None:
        self.running = False
        await self._terminate_proc()
        send_result(req_id, {"status": "shutdown"})


if __name__ == "__main__":
    asyncio.run(run_bridge(Bridge))
