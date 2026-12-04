"""MCP socket server for Sublime Text integration.

Socket lifecycle and eval dispatch live here; editor/symbol/view tools live in
`mcp_handlers_editor.py` and session/terminal/notification tools live in
`mcp_handlers_session.py`.
"""
import json
import os
import socket
import threading
import time

import sublime
import sublime_plugin

from .constants import (
    MCP_SOCKET_PATH,
    PROFILES_FILE,
    USER_PROFILES_DIR,
)
from . import lsp_tools
from .mcp_handlers_debug import MCPDebugHandlersMixin
from .mcp_handlers_editor import MCPEditorHandlersMixin
from .mcp_handlers_session import (
    MCPSessionAndTerminalHandlersMixin,
    chatroom_create,
    chatroom_history,
    chatroom_join,
    chatroom_leave,
    chatroom_list,
    chatroom_post,
    chatroom_rooms_for_session,
    get_project_profiles_path as _get_project_profiles_path,
)

SOCKET_PATH = MCP_SOCKET_PATH
USER_PROFILES_PATH = str(USER_PROFILES_DIR / PROFILES_FILE)

_server = None


def _save_checkpoint(name: str, session_id: str, description: str, to_project: bool = True) -> bool:
    """Save a checkpoint to profiles.json."""
    if to_project:
        path = _get_project_profiles_path()
        if not path:
            return False
    else:
        path = USER_PROFILES_PATH

    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"profiles": {}, "checkpoints": {}}
    if os.path.exists(path):
        try:
            with open(path, "r") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            print("[Claude MCP] Error loading checkpoint data: {}".format(e))

    if "checkpoints" not in data:
        data["checkpoints"] = {}
    data["checkpoints"][name] = {
        "session_id": session_id,
        "description": description,
    }

    try:
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
        return True
    except Exception as e:
        print("[Claude MCP] Error saving checkpoint: {}".format(e))
        return False


def start():
    """Start the MCP socket server."""
    global _server
    if _server:
        return
    _server = MCPSocketServer()
    _server.start()


def stop():
    """Stop the MCP socket server."""
    global _server
    if _server:
        _server.stop()
        _server = None


class MCPSocketServer(MCPEditorHandlersMixin, MCPSessionAndTerminalHandlersMixin,
                      MCPDebugHandlersMixin):
    """Multi-threaded Unix socket server for MCP eval requests."""

    def __init__(self):
        self.socket = None
        self.running = False
        self.thread = None
        self._eval_lock = threading.Lock()
        self._tls = threading.local()

    @property
    def _caller_view_id(self):
        return getattr(self._tls, "caller_view_id", None)

    @_caller_view_id.setter
    def _caller_view_id(self, value):
        self._tls.caller_view_id = value

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.socket:
            try:
                self.socket.close()
            except OSError:
                pass
        try:
            os.unlink(SOCKET_PATH)
        except OSError:
            pass

    def _run(self):
        try:
            os.unlink(SOCKET_PATH)
        except FileNotFoundError:
            pass

        os.makedirs(os.path.dirname(SOCKET_PATH), mode=0o700, exist_ok=True)
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(SOCKET_PATH)
        self.socket.listen(5)
        self.socket.settimeout(1.0)

        print("[Claude MCP] Listening on {}".format(SOCKET_PATH))

        while self.running:
            try:
                conn, _ = self.socket.accept()
                threading.Thread(
                    target=self._handle_connection,
                    args=(conn,),
                    daemon=True,
                ).start()
            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    print("[Claude MCP] Error: {}".format(e))

    @staticmethod
    def _recv_line(conn: socket.socket, max_bytes: int = 16 * 1024 * 1024) -> str:
        chunks = []
        total = 0
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if b"\n" in chunk or total >= max_bytes:
                break
        if not chunks:
            return ""
        raw = b"".join(chunks)
        nl = raw.find(b"\n")
        if nl != -1:
            raw = raw[:nl]
        return raw.decode("utf-8")

    def _handle_connection(self, conn: socket.socket):
        try:
            conn.settimeout(30.0)
            data = self._recv_line(conn)
            if not data:
                return

            request = json.loads(data.strip())
            code = request.get("code", "")
            tool = request.get("tool")
            view_id = request.get("view_id")

            result = {"result": None, "error": None}
            stripped_code = code.lstrip()
            is_blocking_lsp = (not tool) and (
                stripped_code.startswith("return lsp_")
                or "lsp_" in stripped_code
            )
            if is_blocking_lsp:
                try:
                    result["result"] = self._eval(code, tool, caller_view_id=view_id)
                except Exception as e:
                    result["error"] = str(e)
            else:
                done = threading.Event()

                def do_eval():
                    with self._eval_lock:
                        try:
                            result["result"] = self._eval(code, tool, caller_view_id=view_id)
                            done.set()
                        except Exception as e:
                            result["error"] = str(e)
                            done.set()

                sublime.set_timeout(do_eval, 0)
                done.wait(timeout=30)

            eval_result = result.get("result")
            if isinstance(eval_result, dict) and eval_result.get("_wait_for_init"):
                session = eval_result.pop("_session")
                prompt = eval_result.pop("_prompt")
                wait_for_completion = eval_result.pop("_wait_for_completion", False)
                eval_result.pop("_wait_for_init")

                max_wait = 30
                start_ts = time.time()
                while not session.initialized and time.time() - start_ts < max_wait:
                    time.sleep(0.1)

                if not session.initialized:
                    eval_result["error"] = "Session failed to initialize within 30 seconds"
                else:
                    sublime.set_timeout(lambda: session.query(prompt), 0)
                    if wait_for_completion:
                        start_ts = time.time()
                        while session.working and time.time() - start_ts < max_wait:
                            time.sleep(0.1)
                        if session.working:
                            eval_result["warning"] = "Session still processing after 30 seconds"
                    eval_result["working"] = session.working
                    eval_result["initialized"] = True

            eval_result = result.get("result")
            if isinstance(eval_result, dict) and eval_result.get("_wait_debug"):
                # The debug adapter answers on the main thread's event loop, so
                # the wait has to happen here, on the connection thread.
                box = eval_result.pop("_box")
                event = eval_result.pop("_event")
                timeout = eval_result.pop("_timeout", 15)
                eval_result.pop("_wait_debug")
                if not event.wait(timeout=timeout):
                    result["result"] = {"error": "Debugger did not answer within {}s".format(timeout)}
                elif box.get("error"):
                    result["result"] = {"error": box["error"]}
                else:
                    result["result"] = box.get("value")

            eval_result = result.get("result")
            if isinstance(eval_result, dict) and eval_result.get("_wait_terminal"):
                from .terminal.terminal import Terminal
                _tag = eval_result.pop("_wait_tag")
                _cmd = eval_result.pop("_wait_cmd")
                _secs = eval_result.pop("_wait_secs")
                _wid = eval_result.pop("_wait_window_id", None)
                eval_result.pop("_wait_terminal")

                _terminal = Terminal.from_tag(_tag)
                _opened_new = _terminal is None
                if _opened_new:
                    def _do_open():
                        from . import commands_terminal
                        target_w = None
                        for _w in sublime.windows():
                            if _w.id() == _wid:
                                target_w = _w
                                break
                        if target_w is None:
                            target_w = sublime.active_window()
                        if target_w:
                            pv = commands_terminal.panel_view(target_w, create=True)
                            commands_terminal.start_terminal(target_w, pv)
                    sublime.set_timeout(_do_open, 0)

                    _dl = time.time() + 5.0
                    while time.time() < _dl:
                        _terminal = Terminal.from_tag(_tag)
                        if _terminal:
                            break
                        time.sleep(0.2)

                if not _terminal:
                    result["result"] = {"error": "Terminal failed to open"}
                else:
                    if _opened_new:
                        time.sleep(3.5)
                    _terminal.start_capture()
                    _terminal.send_string(_cmd)
                    _timed_out = not _terminal._capture_event.wait(timeout=_secs)
                    _output, _timed_out = _terminal.stop_capture()
                    _suffix = "\n[timed out]" if _timed_out else ""
                    result["result"] = (_output.strip() + _suffix) if _output.strip() else ("(no output)" + _suffix)

            conn.sendall((json.dumps(result) + "\n").encode())
        except Exception as e:
            import traceback
            print("[Claude MCP] _handle_connection error: {}\n{}".format(e, traceback.format_exc()))
            try:
                conn.sendall((json.dumps({"error": str(e)}) + "\n").encode())
            except OSError:
                pass
        finally:
            conn.close()

    def _get_window(self):
        cached = getattr(self._tls, "cached_window", None)
        cached_vid = getattr(self._tls, "cached_window_vid", None)
        if cached and cached_vid == self._caller_view_id and cached.is_valid():
            return cached
        if self._caller_view_id:
            for w in sublime.windows():
                for v in w.views():
                    if v.id() == self._caller_view_id:
                        self._tls.cached_window = w
                        self._tls.cached_window_vid = self._caller_view_id
                        return w
        active = sublime.active_window()
        if active and active.folders():
            return active
        for w in sublime.windows():
            if w.folders():
                return w
        return active

    def _eval(self, code: str, tool: str = None, caller_view_id: int = None):
        self._caller_view_id = caller_view_id

        if tool:
            window = self._get_window()
            if window and window.folders():
                tool_path = os.path.join(window.folders()[0], ".claude", "sublime_tools", "{}.py".format(tool))
                if os.path.exists(tool_path):
                    with open(tool_path, "r") as f:
                        code = f.read()
                else:
                    raise FileNotFoundError("Tool not found: {}".format(tool_path))
            else:
                raise RuntimeError("No project folder open")

        exec_globals = {
            "sublime": sublime,
            "sublime_plugin": sublime_plugin,
            "get_open_files": self._get_open_files,
            "get_window_summary": self._get_window_summary,
            "find_file": self._find_file,
            "get_symbols": self._get_symbols,
            "goto_symbol": self._goto_symbol,
            "read_view": self._read_view,
            # Debugger tools (Debugger package / Xdebug)
            "debug_status": self._debug_status,
            "debug_stack": self._debug_stack,
            "debug_scopes": self._debug_scopes,
            "debug_locals": self._debug_locals,
            "debug_evaluate": self._debug_evaluate,
            "terminal_run": self._terminal_run,
            "list_tools": self._list_tools,
            # Session tools
            "list_profiles": self._list_profiles,
            "list_personas": self._list_personas,
            "spawn_session": self._spawn_session,
            "send_to_session": self._send_to_session,
            "list_sessions": self._list_sessions,
            "read_session_output": self._read_session_output,
            "list_profile_docs": self._list_profile_docs,
            "read_profile_doc": self._read_profile_doc,
            # Terminal tools (embedded PTY)
            "terminal_list": self._terminal_list,
            "terminal_send": self._terminal_send,
            "terminal_read": self._terminal_read,
            "terminal_close": self._terminal_close,
            # Notification tools (notalone2)
            "register_notification": self._register_notification,
            "unregister_notification": self._unregister_notification,
            "subscribe_to_service": self._subscribe_to_service,
            "signal_subsession_complete": self._signal_subsession_complete,
            "list_notifications": self._list_notifications,
            "discover_services": self._discover_services,
            # Chatroom tools
            "chatroom_list": chatroom_list,
            "chatroom_rooms_for_session": chatroom_rooms_for_session,
            "chatroom_create": chatroom_create,
            "chatroom_join": chatroom_join,
            "chatroom_leave": chatroom_leave,
            "chatroom_post": chatroom_post,
            "chatroom_history": chatroom_history,
            "CALLER_VIEW_ID": caller_view_id,
            # LSP tools
            "lsp_hover": lambda f, l, c: lsp_tools.hover(self._get_window(), f, l, c),
            "lsp_definition": lambda f, l, c: lsp_tools.definition(self._get_window(), f, l, c),
            "lsp_references": lambda f, l, c: lsp_tools.references(self._get_window(), f, l, c),
            "lsp_symbols": lambda f: lsp_tools.symbols(self._get_window(), f),
            "lsp_workspace_symbols": lambda q: lsp_tools.workspace_symbols(self._get_window(), q),
            "lsp_diagnostics": lambda f=None: lsp_tools.diagnostics(self._get_window(), f),
            "lsp_completion": lambda f, l, c, prefix="", detailed=False: lsp_tools.completion(
                self._get_window(), f, l, c, prefix, detailed),
            "lsp_signature_help": lambda f, l, c: lsp_tools.signature_help(
                self._get_window(), f, l, c),
            "lsp_type_definition": lambda f, l, c: lsp_tools.type_definition(
                self._get_window(), f, l, c),
            "lsp_implementation": lambda f, l, c: lsp_tools.implementation(
                self._get_window(), f, l, c),
            "lsp_call_hierarchy": lambda f, l, c, direction="incoming": lsp_tools.call_hierarchy(
                self._get_window(), f, l, c, direction),
            "lsp_inlay_hint": lambda f, s_, e: lsp_tools.inlay_hint(self._get_window(), f, s_, e),
            "lsp_rename": lambda f, l, c, new_name, apply=False: lsp_tools.rename(
                self._get_window(), f, l, c, new_name, apply),
            "lsp_code_action": lambda f, l, c, apply_index=None: lsp_tools.code_action(
                self._get_window(), f, l, c, apply_index),
        }

        window = self._get_window()
        exec_globals["cwd"] = window.folders()[0] if window and window.folders() else None
        exec_globals["AGENT_ID"] = str(caller_view_id) if caller_view_id else None

        if "return " in code:
            lines = code.split("\n")
            new_lines = []
            for line in lines:
                stripped = line.lstrip()
                if stripped.startswith("return "):
                    indent = line[:len(line) - len(stripped)]
                    new_lines.append("{}__result__ = {}".format(indent, stripped[7:]))
                else:
                    new_lines.append(line)
            code = "__result__ = None\n" + "\n".join(new_lines)
        else:
            code = "__result__ = None\n{}".format(code)

        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            compiled = compile(code, "<sublime_eval>", "exec")
            exec(compiled, exec_globals)
        return exec_globals.get("__result__")
