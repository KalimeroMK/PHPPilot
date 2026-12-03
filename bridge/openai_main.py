#!/usr/bin/env python3
"""
Bridge for OpenAI-compatible APIs (Ollama, vLLM, OpenAI, Groq, etc.).
Communicates via JSON-RPC over stdio, talks to API via HTTP.
Supports streaming, permissions/guardrails, vision images, session persistence,
and function calling for tools: Read, Write, Edit, Bash, Glob, Grep.
Auto-detects Ollama and uses its native /api/chat endpoint for better tool support.
"""
import asyncio
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

# Import shared utilities
sys.path.insert(0, str(Path(__file__).parent.parent))
from settings import load_project_settings
from logger import get_bridge_logger
from permissions import match_permission_pattern, validate_bash_guardrails

_logger = get_bridge_logger()

from rpc_helpers import send, send_error, send_result, send_notification
from base import BaseBridge, run_bridge


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------

OPENAI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "Read",
            "description": "Read the contents of a file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                },
                "required": ["file_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Write",
            "description": "Write content to a file (create or overwrite).",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["file_path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Edit",
            "description": "Replace old_string with new_string in a file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "old_string": {"type": "string"},
                    "new_string": {"type": "string"},
                },
                "required": ["file_path", "old_string", "new_string"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Bash",
            "description": "Run a shell command.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["command", "description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Glob",
            "description": "Find files matching a pattern.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string"},
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "Grep",
            "description": "Search for text in files.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string"},
                    "path": {"type": "string"},
                },
                "required": ["pattern"],
            },
        },
    },
]

OLLAMA_TOOLS = OPENAI_TOOLS


# ---------------------------------------------------------------------------
# Tool executors
# ---------------------------------------------------------------------------

def _tool_Read(args: dict, cwd: str) -> str:
    path = args.get("file_path", "")
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception as e:
        return f"Error reading file: {e}"


def _tool_Write(args: dict, cwd: str) -> str:
    path = args.get("file_path", "")
    content = args.get("content", "")
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    try:
        dir_name = os.path.dirname(path)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return f"File written successfully: {path}"
    except Exception as e:
        return f"Error writing file: {e}"


def _tool_Edit(args: dict, cwd: str) -> str:
    path = args.get("file_path", "")
    old = args.get("old_string", "")
    new = args.get("new_string", "")
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        if old not in text:
            return f"Error: old_string not found in {path}"
        text = text.replace(old, new, 1)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return f"File edited successfully: {path}"
    except Exception as e:
        return f"Error editing file: {e}"


def _tool_Bash(args: dict, cwd: str) -> str:
    command = args.get("command", "")
    try:
        result = subprocess.run(
            command, shell=True, cwd=cwd,
            capture_output=True, text=True, timeout=120
        )
        output = result.stdout
        if result.stderr:
            output += "\n" + result.stderr
        if result.returncode != 0:
            return f"Exit code {result.returncode}:\n{output}"
        return output or "(no output)"
    except subprocess.TimeoutExpired:
        return "Error: command timed out after 120s"
    except Exception as e:
        return f"Error running command: {e}"


def _tool_Glob(args: dict, cwd: str) -> str:
    import glob as glob_module
    pattern = args.get("pattern", "")
    if not os.path.isabs(pattern):
        pattern = os.path.join(cwd, pattern)
    try:
        files = glob_module.glob(pattern, recursive=True)
        return "\n".join(files[:50]) or "(no matches)"
    except Exception as e:
        return f"Error: {e}"


def _tool_Grep(args: dict, cwd: str) -> str:
    pattern = args.get("pattern", "")
    path = args.get("path", cwd)
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            matches = []
            for i, line in enumerate(lines, 1):
                if re.search(pattern, line):
                    matches.append(f"{i}: {line.rstrip()}")
            return "\n".join(matches[:50]) or "(no matches)"
        else:
            matches = []
            for root, _dirs, files in os.walk(path):
                for fname in files:
                    fpath = os.path.join(root, fname)
                    try:
                        with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                            for i, line in enumerate(f, 1):
                                if re.search(pattern, line):
                                    matches.append(f"{fpath}:{i}: {line.rstrip()}")
                                    if len(matches) >= 50:
                                        break
                        if len(matches) >= 50:
                            break
                    except Exception:
                        pass
                if len(matches) >= 50:
                    break
            return "\n".join(matches) or "(no matches)"
    except Exception as e:
        return f"Error: {e}"


TOOL_DISPATCH = {
    "Read": _tool_Read,
    "Write": _tool_Write,
    "Edit": _tool_Edit,
    "Bash": _tool_Bash,
    "Glob": _tool_Glob,
    "Grep": _tool_Grep,
}


# ---------------------------------------------------------------------------
# HTTP & Streaming helpers
# ---------------------------------------------------------------------------

def _make_ctx(verify_ssl: bool = True):
    import ssl
    ctx = ssl.create_default_context()
    if not verify_ssl:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


_TOOL_TAG_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_BARE_TOOL_RE = re.compile(r'\{[^{}]*"name"\s*:\s*"(?P<name>[^"]+)"[^{}]*"arguments"\s*:\s*(?P<args>\{.*?\})[^{}]*\}', re.S)


def extract_text_tool_calls(content):
    """Tool calls a model emitted as text instead of the structured field."""
    if not content or '"name"' not in content:
        return [], content
    calls = []
    spans = []
    for m in _TOOL_TAG_RE.finditer(content):
        blob = m.group(1)
        try:
            obj = json.loads(blob)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("name"):
            calls.append(obj)
            spans.append(m.span())
    if not calls:
        for m in _BARE_TOOL_RE.finditer(content):
            try:
                obj = json.loads(m.group(0))
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("name") and isinstance(obj.get("arguments"), dict):
                calls.append(obj)
                spans.append(m.span())
    if not calls:
        return [], content
    cleaned = content
    for a, b in reversed(spans):
        cleaned = cleaned[:a] + cleaned[b:]
    cleaned = cleaned.replace("<tool_call>", "").replace("</tool_call>", "").strip()
    normalized = [
        {"id": "call_" + uuid.uuid4().hex[:8], "type": "function",
         "function": {"name": c["name"], "arguments": c.get("arguments", {})}}
        for c in calls
    ]
    return normalized, cleaned


class _StreamTextFilter:
    """Streams normal text immediately while holding back <tool_call> or bare JSON tool calls."""
    _TAG = "<tool_call>"

    def __init__(self):
        self.full = ""
        self._buf = ""
        self._holding = False

    def feed(self, piece: str) -> str:
        if not piece:
            return ""
        self.full += piece
        if self._holding:
            return ""
        self._buf += piece
        if self._TAG in self._buf:
            idx = self._buf.index(self._TAG)
            out = self._buf[:idx]
            self._buf = ""
            self._holding = True
            return out
        stripped = self._buf.lstrip()
        if stripped.startswith('{"') or stripped == "{":
            if '"name"' in stripped:
                self._holding = True
                return ""
            if len(stripped) < 40:
                return ""
        hold_len = 0
        max_k = min(len(self._buf), len(self._TAG) - 1)
        for k in range(max_k, 0, -1):
            if self._TAG.startswith(self._buf[-k:]):
                hold_len = k
                break
        if hold_len:
            out = self._buf[:-hold_len]
            self._buf = self._buf[-hold_len:]
            return out
        out = self._buf
        self._buf = ""
        return out

    def flush(self) -> str:
        if self._holding:
            return ""
        out = self._buf
        self._buf = ""
        return out


async def _http_post(url: str, payload: dict, headers: dict, timeout: int = 600, verify_ssl: bool = True) -> dict:
    import urllib.request
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        None,
        lambda: _http_post_sync(req, timeout, verify_ssl)
    )


def _http_post_sync(req, timeout: int = 600, verify_ssl: bool = True) -> dict:
    import urllib.request
    with urllib.request.urlopen(req, context=_make_ctx(verify_ssl=verify_ssl), timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def _stream_lines(
    url: str,
    payload: dict,
    headers: dict,
    timeout: int = 600,
    verify_ssl: bool = True,
) -> AsyncIterator[str]:
    """POST JSON and yield response lines asynchronously as they arrive."""
    import urllib.request
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[Any] = asyncio.Queue()
    stop_flag = threading.Event()
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")

    def reader():
        try:
            with urllib.request.urlopen(req, context=_make_ctx(verify_ssl=verify_ssl), timeout=timeout) as resp:
                while not stop_flag.is_set():
                    raw = resp.readline()
                    if not raw:
                        break
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    loop.call_soon_threadsafe(queue.put_nowait, line)
        except Exception as e:
            loop.call_soon_threadsafe(queue.put_nowait, e)
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=reader, daemon=True).start()
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            if isinstance(item, Exception):
                raise item
            yield item
    finally:
        stop_flag.set()


def _normalize_usage(raw: Optional[dict]) -> dict:
    if not raw:
        return {}
    inp = raw.get("input_tokens")
    if inp is None:
        inp = raw.get("prompt_tokens", 0)
    out = raw.get("output_tokens")
    if out is None:
        out = raw.get("completion_tokens", 0)
    if not inp and not out:
        return {}
    return {"input_tokens": int(inp or 0), "output_tokens": int(out or 0)}


# ---------------------------------------------------------------------------
# Bridge
# ---------------------------------------------------------------------------

class Bridge(BaseBridge):
    def __init__(self):
        super().__init__(name="openai")
        self.base_url: str = ""
        self.api_key: str = ""
        self.model: str = ""
        self.session_id: str = ""
        self._messages: List[dict] = []
        self._system_prompt: str = ""
        self._cwd: str = "."
        self._allowed_tools: List[str] = []
        self._tools_enabled: bool = True
        self._permission_mode: str = "acceptEdits"
        self._request_timeout: int = 600
        self._verify_ssl: bool = True
        self._is_ollama = False
        self.pending_permissions: Dict[int, asyncio.Future] = {}
        self.permission_id: int = 0

    def _transcript_path(self) -> Optional[str]:
        if not self.session_id:
            return None
        base = os.path.expanduser("~/.claude/openai_sessions")
        os.makedirs(base, exist_ok=True)
        return os.path.join(base, f"{self.session_id}.jsonl")

    def _load_transcript(self) -> List[dict]:
        path = self._transcript_path()
        if not path or not os.path.isfile(path):
            return []
        restored: List[dict] = []
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    raw = entry.get("raw_message")
                    if isinstance(raw, dict) and raw.get("role"):
                        restored.append(raw)
        except OSError:
            return []
        return restored

    def _save_transcript(self) -> None:
        path = self._transcript_path()
        if not path:
            return
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            with open(path, "w", encoding="utf-8") as f:
                for msg in self._messages:
                    role = msg.get("role", "")
                    content = msg.get("content", "")
                    if isinstance(content, list):
                        plain = "\n".join(
                            p.get("text", "") for p in content
                            if isinstance(p, dict) and p.get("type") == "text"
                        )
                    else:
                        plain = content or ""
                    if role == "user":
                        etype = "user"
                    elif role == "assistant" and not msg.get("tool_calls"):
                        etype = "assistant"
                    elif role == "assistant":
                        etype = "assistant_tool"
                    else:
                        etype = role
                    entry = {
                        "type": etype,
                        "uuid": msg.get("_uuid") or str(uuid.uuid4()),
                        "timestamp": msg.get("_ts") or now_iso,
                        "message": {"role": role, "content": plain},
                        "raw_message": {k: v for k, v in msg.items() if not k.startswith("_")},
                    }
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception as e:
            _logger.warning(f"Failed to persist OpenAI session transcript: {e}")

    async def handle_request(self, req: dict) -> None:
        id = req.get("id")
        method = req.get("method", "")
        params = req.get("params", {})

        try:
            if method == "initialize":
                await self.initialize(id, params)
            elif method == "query":
                await self.query(id, params)
            elif method == "interrupt":
                await self.interrupt(id)
            elif method == "shutdown":
                await self.shutdown(id)
            elif method == "permission_response":
                await self.handle_permission_response(id, params)
            elif method == "cancel_pending":
                await self.cancel_pending(id)
            elif method == "set_permission_mode":
                mode = params.get("mode")
                if mode:
                    self._permission_mode = mode
                send_result(id, {"ok": True})
            elif method == "set_model":
                model = params.get("model")
                if model:
                    self.model = model
                send_result(id, {"ok": True})
            else:
                send_error(id, -32601, f"Method not found: {method}")
        except Exception as e:
            send_error(id, -32000, str(e))

    async def initialize(self, id: int, params: dict) -> None:
        self._cwd = params.get("cwd", ".")
        settings = load_project_settings(self._cwd)

        self._allowed_tools = params.get("allowed_tools", [])
        self._tools_enabled = params.get("tools_enabled", True)
        self._permission_mode = params.get("permission_mode", "acceptEdits")
        self._request_timeout = int(params.get("request_timeout", 600) or 600)
        env_verify = os.environ.get("OPENAI_VERIFY_SSL")
        if "openai_verify_ssl" in params:
            self._verify_ssl = bool(params["openai_verify_ssl"])
        elif "openai_verify_ssl" in settings:
            self._verify_ssl = bool(settings["openai_verify_ssl"])
        elif env_verify is not None:
            self._verify_ssl = env_verify.strip().lower() not in ("0", "false", "no")
        else:
            self._verify_ssl = True

        self.base_url = (settings.get("openai_base_url")
                         or os.environ.get("OPENAI_BASE_URL", "")
                         or os.environ.get("CLAUDE_OPENAI_BASE_URL", "")
                         or params.get("openai_base_url", ""))
        self.api_key = (settings.get("openai_api_key")
                        or os.environ.get("OPENAI_API_KEY", "")
                        or os.environ.get("CLAUDE_OPENAI_API_KEY", "")
                        or params.get("openai_api_key", ""))
        self.model = (settings.get("openai_model")
                      or os.environ.get("OPENAI_MODEL", "")
                      or os.environ.get("CLAUDE_OPENAI_MODEL", "")
                      or params.get("openai_model", ""))

        self.base_url = self.base_url.rstrip("/")

        if params.get("model"):
            self.model = params["model"]

        resume_id = params.get("resume")
        if resume_id:
            self.session_id = resume_id
        else:
            self.session_id = str(uuid.uuid4())

        self._system_prompt = params.get("system_prompt", "")
        self._messages = self._load_transcript() if resume_id else []
        if not self._messages and self._system_prompt:
            self._messages.append({"role": "system", "content": self._system_prompt})

        # Auto-detect Ollama by checking /api/tags
        self._is_ollama = False
        if self.base_url:
            try:
                import urllib.request
                req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
                with urllib.request.urlopen(req, context=_make_ctx(verify_ssl=self._verify_ssl), timeout=5) as resp:
                    _ = resp.read()
                    self._is_ollama = True
                    _logger.info("Detected Ollama server, using native /api/chat")
            except Exception:
                _logger.info("Using OpenAI-compatible /v1/chat/completions endpoint")

        if not self.base_url:
            send_error(id, -32000, "openai_base_url not configured.")
            return
        if not self.model:
            send_error(id, -32000, "openai_model not configured.")
            return

        _logger.info(f"OpenAI bridge initialized: base_url={self.base_url}, model={self.model}, ollama={self._is_ollama}")
        send_result(id, {
            "status": "initialized",
            "session_id": self.session_id,
            "mcp_servers": [],
            "agents": [],
        })

    def _build_user_message(self, prompt: str, images: list) -> dict:
        if not images:
            return {"role": "user", "content": prompt}
        if self._is_ollama:
            b64_images = [
                img["data"] for img in images
                if isinstance(img, dict) and img.get("data")
            ]
            if b64_images:
                return {"role": "user", "content": prompt, "images": b64_images}
            return {"role": "user", "content": prompt}
        parts = []
        for img in images:
            if isinstance(img, dict) and img.get("data"):
                mime = img.get("mime_type", "image/png")
                parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{img['data']}"},
                })
        parts.append({"type": "text", "text": prompt})
        return {"role": "user", "content": parts}

    async def query(self, id: int, params: dict) -> None:
        prompt = params.get("prompt", "")
        images = params.get("images") or []
        if not prompt and not images:
            send_error(id, -32602, "Missing prompt")
            return

        self.interrupted = False
        self._messages.append(self._build_user_message(prompt, images))

        async def run_query():
            t0 = time.monotonic()
            try:
                if self._is_ollama:
                    await self._chat_ollama(id, t0)
                else:
                    await self._chat_openai(id, t0)
                self._save_transcript()
            except Exception as e:
                _logger.error(f"Query error: {e}")
                import traceback
                _logger.error(traceback.format_exc())
                send_error(id, -32000, f"Query failed: {str(e)}")

        self.current_task = asyncio.create_task(run_query())
        try:
            await self.current_task
        except asyncio.CancelledError:
            send_result(id, {"status": "interrupted"})

    async def _chat_ollama(self, id: int, t0: float = 0.0) -> None:
        """Chat using Ollama native /api/chat endpoint with live NDJSON streaming."""
        url = f"{self.base_url}/api/chat"
        tools = self._filter_tools(OLLAMA_TOOLS)
        headers = {"Content-Type": "application/json"}
        total_in = 0
        total_out = 0
        turn = 0

        max_turns = 25
        for turn in range(max_turns):
            if self.interrupted:
                break

            payload = {
                "model": self.model,
                "messages": self._messages,
                "stream": True,
            }
            if tools:
                payload["tools"] = tools

            filt = _StreamTextFilter()
            tool_calls: List[dict] = []
            emitted_len = 0

            async for line in _stream_lines(url, payload, headers, self._request_timeout, self._verify_ssl):
                if self.interrupted:
                    break
                if not line.strip():
                    continue
                try:
                    chunk = json.loads(line)
                except ValueError:
                    continue
                msg = chunk.get("message") or {}
                if msg.get("thinking"):
                    send_notification("message", {"type": "thinking", "thinking": msg["thinking"]})
                piece = msg.get("content") or ""
                if piece:
                    delta = filt.feed(piece)
                    if delta:
                        emitted_len += len(delta)
                        send_notification("message", {"type": "text_delta", "text": delta})
                if msg.get("tool_calls"):
                    tool_calls.extend(msg["tool_calls"])
                if chunk.get("done"):
                    total_in += int(chunk.get("prompt_eval_count") or 0)
                    total_out += int(chunk.get("eval_count") or 0)

            tail = filt.flush()
            if tail:
                emitted_len += len(tail)
                send_notification("message", {"type": "text_delta", "text": tail})

            content = filt.full
            if not tool_calls:
                recovered, cleaned = extract_text_tool_calls(content)
                if recovered:
                    tool_calls = recovered
                    content = cleaned
                    if len(cleaned) > emitted_len:
                        rem = cleaned[emitted_len:]
                        if rem:
                            send_notification("message", {"type": "text_delta", "text": rem})
                elif filt._holding and content:
                    send_notification("message", {"type": "text_delta", "text": content})

            if not tool_calls:
                self._messages.append({"role": "assistant", "content": content})
                break

            normalized_tcs = []
            for tc in tool_calls:
                func = tc.get("function", {})
                tc_id = tc.get("id") or ("call_" + uuid.uuid4().hex[:8])
                normalized_tcs.append({
                    "id": tc_id,
                    "type": "function",
                    "function": {
                        "name": func.get("name", ""),
                        "arguments": func.get("arguments", {}),
                    },
                })
                send_notification("message", {
                    "type": "tool_use",
                    "id": tc_id,
                    "name": func.get("name", ""),
                    "input": func.get("arguments", {}),
                    "background": False,
                })

            self._messages.append({
                "role": "assistant",
                "content": content,
                "tool_calls": normalized_tcs,
            })

            for tc in normalized_tcs:
                func = tc["function"]
                name = func["name"]
                args = func.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}

                result_text, is_error = await self._execute_tool(name, args)
                tc_id = tc["id"]

                send_notification("message", {
                    "type": "tool_result",
                    "tool_use_id": tc_id,
                    "content": result_text,
                    "is_error": is_error,
                })

                self._messages.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "content": result_text,
                })

        usage = {"input_tokens": total_in, "output_tokens": total_out} if (total_in or total_out) else {}
        dur_ms = int((time.monotonic() - t0) * 1000) if t0 else 0
        send_notification("message", {
            "type": "result",
            "session_id": self.session_id,
            "duration_ms": dur_ms,
            "is_error": False,
            "num_turns": turn + 1,
            "total_cost_usd": 0.0,
            "usage": usage,
            "stop_reason": "stop",
        })
        send_result(id, {"status": "complete"})

    async def _chat_openai(self, id: int, t0: float = 0.0) -> None:
        """Chat using OpenAI-compatible /v1/chat/completions with SSE streaming."""
        url = f"{self.base_url}/v1/chat/completions"
        tools = self._filter_tools(OPENAI_TOOLS)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_usage: dict = {}
        finish_reason: Optional[str] = "stop"
        turn = 0

        max_turns = 25
        for turn in range(max_turns):
            if self.interrupted:
                break

            payload = {
                "model": self.model,
                "messages": self._messages,
                "stream": True,
            }
            if tools:
                payload["tools"] = tools
                payload["tool_choice"] = "auto"

            filt = _StreamTextFilter()
            tc_by_index: Dict[int, dict] = {}
            emitted_len = 0
            non_sse_lines: List[str] = []
            saw_sse = False

            async for line in _stream_lines(url, payload, headers, self._request_timeout, self._verify_ssl):
                if self.interrupted:
                    break
                stripped = line.strip()
                if not stripped or stripped.startswith(":"):
                    continue
                if stripped.startswith("data:"):
                    saw_sse = True
                    data_str = stripped[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except ValueError:
                        continue
                    if chunk.get("usage"):
                        last_usage = _normalize_usage(chunk["usage"])
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    c0 = choices[0]
                    if c0.get("finish_reason"):
                        finish_reason = c0["finish_reason"]
                    delta_obj = c0.get("delta") or {}
                    piece = delta_obj.get("content") or ""
                    if piece:
                        out_piece = filt.feed(piece)
                        if out_piece:
                            emitted_len += len(out_piece)
                            send_notification("message", {"type": "text_delta", "text": out_piece})
                    for tc_delta in delta_obj.get("tool_calls") or []:
                        idx = tc_delta.get("index", 0)
                        entry = tc_by_index.setdefault(idx, {
                            "id": "",
                            "type": "function",
                            "function": {"name": "", "arguments": ""},
                        })
                        if tc_delta.get("id"):
                            entry["id"] = tc_delta["id"]
                        fn_delta = tc_delta.get("function") or {}
                        if fn_delta.get("name"):
                            entry["function"]["name"] += fn_delta["name"]
                        if fn_delta.get("arguments"):
                            entry["function"]["arguments"] += fn_delta["arguments"]
                else:
                    non_sse_lines.append(line)

            tool_calls: List[dict] = []
            if not saw_sse and non_sse_lines:
                # Fallback for servers that ignore stream=True and return a plain JSON body
                body = json.loads("\n".join(non_sse_lines))
                if body.get("usage"):
                    last_usage = _normalize_usage(body["usage"])
                choice = body["choices"][0]
                finish_reason = choice.get("finish_reason")
                msg = choice["message"]
                content = msg.get("content") or ""
                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    recovered, content = extract_text_tool_calls(content)
                    if recovered:
                        tool_calls = recovered
                if content:
                    send_notification("message", {"type": "text_delta", "text": content})
            else:
                tail = filt.flush()
                if tail:
                    emitted_len += len(tail)
                    send_notification("message", {"type": "text_delta", "text": tail})
                content = filt.full
                if tc_by_index:
                    for idx in sorted(tc_by_index.keys()):
                        tc = tc_by_index[idx]
                        if not tc["id"]:
                            tc["id"] = "call_" + uuid.uuid4().hex[:8]
                        tool_calls.append(tc)
                if not tool_calls:
                    recovered, cleaned = extract_text_tool_calls(content)
                    if recovered:
                        tool_calls = recovered
                        content = cleaned
                        if len(cleaned) > emitted_len:
                            rem = cleaned[emitted_len:]
                            if rem:
                                send_notification("message", {"type": "text_delta", "text": rem})
                    elif filt._holding and content:
                        send_notification("message", {"type": "text_delta", "text": content})

            if not tool_calls:
                self._messages.append({"role": "assistant", "content": content})
                break

            for tc in tool_calls:
                func = tc["function"]
                raw_args = func.get("arguments", {})
                parsed_args = raw_args
                if isinstance(raw_args, str):
                    try:
                        parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                    except json.JSONDecodeError:
                        parsed_args = {}
                send_notification("message", {
                    "type": "tool_use",
                    "id": tc["id"],
                    "name": func["name"],
                    "input": parsed_args,
                    "background": False,
                })

            assistant_msg = {
                "role": "assistant",
                "content": content,
                "tool_calls": [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["function"]["name"],
                            "arguments": (tc["function"]["arguments"]
                                          if isinstance(tc["function"]["arguments"], str)
                                          else json.dumps(tc["function"]["arguments"])),
                        },
                    }
                    for tc in tool_calls
                ],
            }
            self._messages.append(assistant_msg)

            for tc in tool_calls:
                func = tc["function"]
                name = func["name"]
                args = func.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args) if args.strip() else {}
                    except json.JSONDecodeError:
                        args = {}

                result_text, is_error = await self._execute_tool(name, args)

                send_notification("message", {
                    "type": "tool_result",
                    "tool_use_id": tc["id"],
                    "content": result_text,
                    "is_error": is_error,
                })

                self._messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": result_text,
                })

        dur_ms = int((time.monotonic() - t0) * 1000) if t0 else 0
        send_notification("message", {
            "type": "result",
            "session_id": self.session_id,
            "duration_ms": dur_ms,
            "is_error": False,
            "num_turns": turn + 1,
            "total_cost_usd": 0.0,
            "usage": last_usage,
            "stop_reason": finish_reason,
        })
        send_result(id, {"status": "complete"})

    async def _authorize_tool(self, tool_name: str, args: dict) -> Tuple[bool, str]:
        """Validate guardrails and enforce permission_mode before running a tool."""
        settings = load_project_settings(self._cwd)
        guardrails = settings.get("guardrails", {})

        if tool_name == "Bash":
            cmd = args.get("command", "")
            is_safe, warning = validate_bash_guardrails(cmd, guardrails)
            if not is_safe:
                return False, f"Error: Blocked dangerous command: {warning}"

        if self._permission_mode == "plan" and tool_name in ("Write", "Edit", "Bash"):
            return False, "Error: Plan mode is read-only"

        require_approval = guardrails.get("require_approval_for", [])
        force_prompt = (
            tool_name == "Bash"
            and any(p.lower() in args.get("command", "").lower() for p in require_approval)
        )

        if not force_prompt:
            if self._permission_mode == "bypassPermissions":
                return True, ""
            if self._permission_mode in ("acceptEdits", "auto"):
                if tool_name in ("Read", "Glob", "Grep", "Write", "Edit"):
                    return True, ""
            auto_allowed = settings.get("autoAllowedMcpTools", [])
            for pattern in auto_allowed:
                if match_permission_pattern(tool_name, args, pattern):
                    return True, ""

        self.permission_id += 1
        pid = self.permission_id
        fut = asyncio.get_running_loop().create_future()
        self.pending_permissions[pid] = fut
        send_notification("permission_request", {
            "id": pid,
            "tool": tool_name,
            "input": args,
        })
        try:
            allowed = await asyncio.wait_for(fut, timeout=3600)
            if allowed:
                return True, ""
            return False, "Error: User denied permission"
        except asyncio.TimeoutError:
            return False, "Error: Permission request timed out"
        finally:
            self.pending_permissions.pop(pid, None)

    async def _execute_tool(self, name: str, args: dict) -> Tuple[str, bool]:
        executor = TOOL_DISPATCH.get(name)
        if not executor:
            return f"Error: Unknown tool: {name}", True
        allowed, deny_reason = await self._authorize_tool(name, args)
        if not allowed:
            return deny_reason, True
        loop = asyncio.get_running_loop()
        result_text = await loop.run_in_executor(None, executor, args, self._cwd)
        is_error = result_text.startswith("Error") or result_text.startswith("Exit code")
        return result_text, is_error

    async def handle_permission_response(self, id: int, params: dict) -> None:
        pid = params.get("id")
        allow = bool(params.get("allow", False))
        fut = self.pending_permissions.get(pid)
        if fut and not fut.done():
            fut.set_result(allow)
        send_result(id, {"status": "ok"})

    async def cancel_pending(self, id: int) -> None:
        count = 0
        for _pid, fut in list(self.pending_permissions.items()):
            if not fut.done():
                fut.set_result(False)
                count += 1
        self.pending_permissions.clear()
        send_result(id, {"status": "ok", "cancelled": count})

    def _filter_tools(self, tools: list) -> list:
        # a chat-only session sends no tools; some local models (abliterated
        # qwen among them) garble a plain generation request when tools are
        # present, so this is how you get clean code output from them
        if not self._tools_enabled:
            return []
        if not self._allowed_tools:
            return tools
        allowed = set(self._allowed_tools)
        return [t for t in tools if t["function"]["name"] in allowed]

    async def _cancel_active_query(self) -> None:
        self.interrupted = True
        for _pid, fut in list(self.pending_permissions.items()):
            if not fut.done():
                fut.set_result(False)
        self.pending_permissions.clear()
        if self.current_task and not self.current_task.done():
            self.current_task.cancel()
            try:
                await self.current_task
            except asyncio.CancelledError:
                pass

    async def interrupt(self, id: int) -> None:
        await self._cancel_active_query()
        send_result(id, {"status": "interrupted"})

    async def shutdown(self, id: int) -> None:
        self.running = False
        await self._cancel_active_query()
        send_result(id, {"status": "shutdown"})


if __name__ == "__main__":
    asyncio.run(run_bridge(Bridge))
