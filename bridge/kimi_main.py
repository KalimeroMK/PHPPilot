#!/usr/bin/env python3
"""
Persistent Agent Client Protocol (ACP) bridge for Kimi Code CLI (`kimi acp`).
Powers both Kimi (`kimi-code/*`) and Google Gemini (`google/gemini-*`) sessions
over a single warm subprocess per session, with live token streaming, Sublime MCP
injection, interactive permissions, and instant turn cancellation.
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

_KIND_TO_TOOL = {
    "read": "Read",
    "edit": "Edit",
    "write": "Write",
    "delete": "Bash",
    "execute": "Bash",
    "search": "Grep",
    "fetch": "WebFetch",
}


def _resolve_kimi_path(configured: str = "") -> str:
    if configured and configured != "kimi" and os.path.isfile(configured):
        return configured
    home = os.path.expanduser("~")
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


def _acp_mode(permission_mode: str) -> str:
    return {
        "default": "default",
        "manual": "default",
        "plan": "plan",
        "acceptEdits": "auto",
        "auto": "auto",
        "bypassPermissions": "yolo",
    }.get(permission_mode or "acceptEdits", "auto")


def _acp_thinking(effort: str) -> str:
    return {
        "low": "low",
        "medium": "medium",
        "high": "high",
        "max": "high",
    }.get(effort or "medium", "medium")


def _tool_name_from_acp(title: str, kind: str) -> str:
    first = (title or "").split()[0]
    if first in ("Read", "Write", "Edit", "Bash", "Glob", "Grep", "WebSearch", "WebFetch"):
        return first
    return _KIND_TO_TOOL.get(kind or "", first or "Tool")


def _normalize_tool_input(tool_name: str, raw_input: dict, locations: list) -> dict:
    out = dict(raw_input or {})
    loc_path = ""
    if locations and isinstance(locations[0], dict):
        loc_path = locations[0].get("path") or ""
    if tool_name in ("Read", "Write", "Edit"):
        if loc_path:
            out["file_path"] = loc_path
        elif "path" in out and "file_path" not in out:
            out["file_path"] = out["path"]
    elif tool_name == "Bash" and "command" not in out and "cmd" in out:
        out["command"] = out["cmd"]
    return out


class Bridge(BaseBridge):
    def __init__(self):
        super().__init__(name="kimi-acp")
        self.cli_path: str = "kimi"
        self.cwd: str = "."
        self.view_id: str = ""
        self.model: str = ""
        self.permission_mode: str = "acceptEdits"
        self.effort: str = "medium"
        self.session_id: Optional[str] = None
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._reader_task: Optional[asyncio.Task] = None
        self._stderr_task: Optional[asyncio.Task] = None
        self._write_lock: Optional[asyncio.Lock] = None
        self._rpc_id: int = 0
        self._pending_rpc: Dict[int, asyncio.Future] = {}
        self._query_req_id: Optional[int] = None
        self._tools_state: Dict[str, dict] = {}
        self.pending_permissions: Dict[int, tuple] = {}
        self.permission_counter: int = 0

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
            elif method == "permission_response":
                await self.handle_permission_response(req_id, params)
            elif method == "cancel_pending":
                await self.cancel_pending(req_id)
            elif method == "set_model":
                model = params.get("model")
                if model:
                    self.model = _MODEL_ALIASES.get(model, model)
                    if self.session_id and self._proc_alive():
                        await self._acp_request("session/set_config_option", {
                            "sessionId": self.session_id,
                            "configId": "model",
                            "value": self.model,
                        })
                send_result(req_id, {"ok": True})
            elif method == "set_permission_mode":
                mode = params.get("mode")
                if mode:
                    self.permission_mode = mode
                    if self.session_id and self._proc_alive():
                        await self._acp_request("session/set_config_option", {
                            "sessionId": self.session_id,
                            "configId": "mode",
                            "value": _acp_mode(mode),
                        })
                send_result(req_id, {"ok": True})
            else:
                send_error(req_id, -32601, f"Method not found: {method}")
        except Exception as e:
            send_error(req_id, -32000, str(e))

    def _proc_alive(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def _send_acp(self, payload: dict) -> None:
        if not self._proc or not self._proc.stdin:
            raise RuntimeError("kimi acp stdin not available")
        if self._write_lock is None:
            self._write_lock = asyncio.Lock()
        raw = (json.dumps(payload) + "\n").encode("utf-8")
        async with self._write_lock:
            self._proc.stdin.write(raw)
            await self._proc.stdin.drain()

    async def _acp_request(self, method: str, params: dict = None, timeout: float = 120.0) -> dict:
        self._rpc_id += 1
        rid = self._rpc_id
        fut = asyncio.get_running_loop().create_future()
        self._pending_rpc[rid] = fut
        msg: Dict[str, Any] = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        try:
            await self._send_acp(msg)
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            self._pending_rpc.pop(rid, None)

    async def _ensure_acp_server(self) -> None:
        if self._proc_alive() and self._reader_task and not self._reader_task.done():
            return
        await self._kill_proc()
        self._write_lock = None
        cwd = self.cwd if os.path.isdir(self.cwd) else os.getcwd()
        self._proc = await asyncio.create_subprocess_exec(
            self.cli_path, "acp",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
        )
        self._reader_task = asyncio.create_task(self._read_acp_stdout())
        self._stderr_task = asyncio.create_task(self._drain_stderr())
        await self._acp_request("initialize", {
            "protocolVersion": 1,
            "clientCapabilities": {},
        }, timeout=30.0)

    def _sublime_mcp_servers(self) -> List[dict]:
        plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        mcp_server_path = os.path.join(plugin_dir, "mcp", "server.py")
        if not os.path.exists(mcp_server_path):
            return []
        args = [mcp_server_path]
        if self.view_id:
            args.append(f"--view-id={self.view_id}")
        return [{"name": "sublime", "command": sys.executable, "args": args, "env": []}]

    async def initialize(self, req_id: int, params: dict) -> None:
        self.cli_path = _resolve_kimi_path(params.get("kimi_cli_path", ""))
        self.cwd = params.get("cwd") or os.getcwd()
        self.view_id = str(params.get("view_id") or "")
        self.permission_mode = params.get("permission_mode", "acceptEdits")
        self.effort = params.get("effort", "medium")
        raw_model = params.get("model") or ""
        self.model = _MODEL_ALIASES.get(raw_model, raw_model)
        resume_id = params.get("resume")

        await self._ensure_acp_server()

        mcp_servers = self._sublime_mcp_servers()
        session_res = None
        if resume_id:
            try:
                session_res = await self._acp_request("session/resume", {
                    "sessionId": resume_id,
                    "cwd": self.cwd,
                    "mcpServers": mcp_servers,
                }, timeout=30.0)
            except Exception as e:
                _logger.warning(f"kimi acp resume failed ({e}), creating fresh session")
        if not session_res:
            session_res = await self._acp_request("session/new", {
                "cwd": self.cwd,
                "mcpServers": mcp_servers,
            }, timeout=30.0)

        self.session_id = session_res.get("sessionId") or resume_id or ""

        for cfg_id, cfg_val in (
            ("model", self.model),
            ("mode", _acp_mode(self.permission_mode)),
            ("thinking", _acp_thinking(self.effort)),
        ):
            if cfg_val:
                try:
                    await self._acp_request("session/set_config_option", {
                        "sessionId": self.session_id,
                        "configId": cfg_id,
                        "value": cfg_val,
                    }, timeout=15.0)
                except Exception as e:
                    _logger.warning(f"set_config_option {cfg_id}={cfg_val} skipped: {e}")

        send_notification("message", {
            "type": "system",
            "subtype": "init",
            "data": {"model": self.model or "kimi"},
        })
        send_result(req_id, {
            "status": "initialized",
            "session_id": self.session_id,
            "mcp_servers": ["sublime"] if mcp_servers else [],
            "agents": [],
        })

    async def query(self, req_id: int, params: dict) -> None:
        prompt = params.get("prompt", "")
        images = params.get("images") or []
        if not prompt and not images:
            send_error(req_id, -32602, "Missing prompt")
            return

        await self._ensure_acp_server()
        self.interrupted = False
        self._got_first_delta = False
        self._tools_state.clear()
        self._query_req_id = req_id

        prompt_blocks: List[dict] = []
        for img in images:
            if isinstance(img, dict) and img.get("data"):
                prompt_blocks.append({
                    "type": "image",
                    "data": img["data"],
                    "mimeType": img.get("mime_type", "image/png"),
                })
        if prompt:
            prompt_blocks.append({"type": "text", "text": prompt})

        async def run_turn():
            t0 = time.monotonic()
            res = await self._acp_request(
                "session/prompt",
                {"sessionId": self.session_id, "prompt": prompt_blocks},
                timeout=int(params.get("request_timeout", 600) or 600),
            )
            dur_ms = int((time.monotonic() - t0) * 1000)
            stop_reason = (res or {}).get("stopReason", "end_turn")
            if self.interrupted or stop_reason == "cancelled":
                send_result(req_id, {"status": "interrupted"})
                return
            send_notification("message", {
                "type": "result",
                "session_id": self.session_id or "",
                "duration_ms": dur_ms,
                "is_error": False,
                "num_turns": 1,
                "total_cost_usd": 0.0,
                "usage": {},
                "stop_reason": stop_reason,
            })
            send_result(req_id, {"status": "complete"})

        self.current_task = asyncio.create_task(run_turn())
        try:
            await self.current_task
        except asyncio.CancelledError:
            send_result(req_id, {"status": "interrupted"})
        except Exception as e:
            _logger.error(f"kimi acp query error: {e}")
            send_error(req_id, -32000, str(e))
        finally:
            self._query_req_id = None

    async def _read_acp_stdout(self) -> None:
        buf = b""
        try:
            while self._proc_alive():
                chunk = await self._proc.stdout.read(65536)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    idx = buf.index(b"\n")
                    raw_line = buf[:idx]
                    buf = buf[idx + 1:]
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    await self._handle_acp_msg(msg)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            _logger.error(f"kimi acp stdout reader error: {e}")
        finally:
            for fut in list(self._pending_rpc.values()):
                if not fut.done():
                    fut.set_exception(RuntimeError("kimi acp exited"))
            self._pending_rpc.clear()

    async def _drain_stderr(self) -> None:
        if not self._proc or not hasattr(self._proc.stderr, "readline"):
            return
        try:
            while self._proc_alive():
                line = await self._proc.stderr.readline()
                if not line:
                    break
        except Exception:
            pass

    async def _handle_acp_msg(self, msg: dict) -> None:
        if "id" in msg and ("result" in msg or "error" in msg):
            rid = msg["id"]
            fut = self._pending_rpc.get(rid)
            if fut and not fut.done():
                if "error" in msg and msg["error"]:
                    err = msg["error"]
                    err_text = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                    fut.set_exception(RuntimeError(err_text))
                else:
                    fut.set_result(msg.get("result") or {})
            return

        if "id" in msg and "method" in msg:
            asyncio.create_task(self._handle_acp_server_request(msg))
            return

        if msg.get("method") == "session/update":
            update = (msg.get("params") or {}).get("update") or {}
            self._handle_session_update(update)

    def _handle_session_update(self, update: dict) -> None:
        su = update.get("sessionUpdate")
        if su == "agent_message_chunk":
            content = update.get("content") or {}
            text = content.get("text", "") if isinstance(content, dict) else ""
            if text:
                if not getattr(self, "_got_first_delta", False):
                    text = text.lstrip("\n")
                    self._got_first_delta = True
                if text:
                    send_notification("message", {"type": "text_delta", "text": text})
            return

        if su == "agent_thought_chunk":
            content = update.get("content") or {}
            text = content.get("text", "") if isinstance(content, dict) else ""
            if text:
                send_notification("message", {"type": "thinking", "thinking": text})
            return

        if su == "tool_call":
            tc_id = update.get("toolCallId", "")
            if not tc_id:
                return
            self._tools_state[tc_id] = {
                "title": update.get("title", ""),
                "kind": update.get("kind", ""),
                "emitted_use": False,
                "emitted_result": False,
            }
            if update.get("rawInput"):
                self._emit_tool_use_once(tc_id, update)
            return

        if su == "tool_call_update":
            tc_id = update.get("toolCallId", "")
            if not tc_id:
                return
            st = self._tools_state.setdefault(tc_id, {
                "title": update.get("title", ""),
                "kind": update.get("kind", ""),
                "emitted_use": False,
                "emitted_result": False,
            })
            if update.get("title"):
                st["title"] = update["title"]
            if update.get("kind"):
                st["kind"] = update["kind"]

            status = update.get("status", "")
            if not st["emitted_use"] and (update.get("rawInput") is not None or status in ("completed", "failed")):
                self._emit_tool_use_once(tc_id, update)

            if status in ("completed", "failed") and not st["emitted_result"]:
                st["emitted_result"] = True
                raw_out = update.get("rawOutput")
                if raw_out is None:
                    parts = []
                    for c in update.get("content") or []:
                        inner = c.get("content") if isinstance(c, dict) else None
                        if isinstance(inner, dict) and inner.get("text"):
                            parts.append(inner["text"])
                    raw_out = "\n".join(parts)
                send_notification("message", {
                    "type": "tool_result",
                    "tool_use_id": tc_id,
                    "content": str(raw_out or "")[:10000],
                    "is_error": status == "failed",
                })

    def _emit_tool_use_once(self, tc_id: str, update: dict) -> None:
        st = self._tools_state.get(tc_id)
        if not st or st["emitted_use"]:
            return
        st["emitted_use"] = True
        name = _tool_name_from_acp(st.get("title", ""), st.get("kind", ""))
        norm_in = _normalize_tool_input(
            name,
            update.get("rawInput") or {},
            update.get("locations") or [],
        )
        send_notification("message", {
            "type": "tool_use",
            "id": tc_id,
            "name": name,
            "input": norm_in,
            "background": False,
        })

    async def _handle_acp_server_request(self, msg: dict) -> None:
        acp_req_id = msg["id"]
        method = msg.get("method", "")
        params = msg.get("params") or {}

        if method == "session/request_permission":
            options = params.get("options") or []
            allow_opt = next(
                (o["optionId"] for o in options if "allow" in (o.get("kind") or "").lower() or "allow" in (o.get("optionId") or "").lower()),
                options[0]["optionId"] if options else "allow",
            )
            deny_opt = next(
                (o["optionId"] for o in options if "reject" in (o.get("kind") or "").lower() or "deny" in (o.get("optionId") or "").lower()),
                None,
            )
            tc = params.get("toolCall") or {}
            tool_name = _tool_name_from_acp(tc.get("title", ""), tc.get("kind", ""))
            tool_in = _normalize_tool_input(tool_name, tc.get("rawInput") or {}, tc.get("locations") or [])

            self.permission_counter += 1
            pid = self.permission_counter
            fut = asyncio.get_running_loop().create_future()
            self.pending_permissions[pid] = (fut, allow_opt, deny_opt)

            send_notification("permission_request", {
                "id": pid,
                "tool": tool_name,
                "input": tool_in,
            })
            try:
                allowed = await asyncio.wait_for(fut, timeout=3600)
            except asyncio.TimeoutError:
                allowed = False
            finally:
                self.pending_permissions.pop(pid, None)

            if allowed:
                outcome = {"outcome": "selected", "optionId": allow_opt}
            elif deny_opt:
                outcome = {"outcome": "selected", "optionId": deny_opt}
            else:
                outcome = {"outcome": "cancelled"}

            await self._send_acp({
                "jsonrpc": "2.0",
                "id": acp_req_id,
                "result": {"outcome": outcome},
            })
        else:
            await self._send_acp({
                "jsonrpc": "2.0",
                "id": acp_req_id,
                "result": {},
            })

    async def handle_permission_response(self, req_id: int, params: dict) -> None:
        pid = params.get("id")
        allow = bool(params.get("allow", False))
        entry = self.pending_permissions.get(pid)
        if entry:
            fut, _allow_opt, _deny_opt = entry
            if not fut.done():
                fut.set_result(allow)
        send_result(req_id, {"status": "ok"})

    async def cancel_pending(self, req_id: int) -> None:
        count = 0
        for _pid, (fut, _, _) in list(self.pending_permissions.items()):
            if not fut.done():
                fut.set_result(False)
                count += 1
        self.pending_permissions.clear()
        send_result(req_id, {"status": "ok", "cancelled": count})

    async def interrupt(self, req_id: int) -> None:
        self.interrupted = True
        for _pid, (fut, _, _) in list(self.pending_permissions.items()):
            if not fut.done():
                fut.set_result(False)
        self.pending_permissions.clear()
        if self.session_id and self._proc_alive():
            try:
                await self._send_acp({
                    "jsonrpc": "2.0",
                    "method": "session/cancel",
                    "params": {"sessionId": self.session_id},
                })
            except Exception:
                pass
        send_result(req_id, {"status": "interrupted"})

    async def _kill_proc(self) -> None:
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.kill()
                await self._proc.wait()
            except Exception:
                pass
        self._proc = None
        for task in (self._reader_task, self._stderr_task):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._reader_task = None
        self._stderr_task = None

    async def shutdown(self, req_id: int) -> None:
        self.running = False
        self.interrupted = True
        if self.current_task and not self.current_task.done():
            self.current_task.cancel()
            try:
                await self.current_task
            except asyncio.CancelledError:
                pass
        await self._kill_proc()
        send_result(req_id, {"status": "shutdown"})


if __name__ == "__main__":
    asyncio.run(run_bridge(Bridge))
