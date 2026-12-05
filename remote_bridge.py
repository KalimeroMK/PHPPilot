"""Remote Gateway & SSH Bridge for PHPPilot (JetBrains Gateway / Zed Remote style).

Allows Sublime Text 4 to connect to a remote Linux/macOS host over SSH:
- Zero-install remote bootstrap: streams `bridge/remote_agent.py` over SSH stdio
- Local workspace mirror (`~/.cache/phppilot-remote/<host>/<project>`) so Sublime's
  Sidebar, Goto Anything (`Ctrl+P`), completions, and `Cmd+Click` navigation work natively
- Instant push-on-save and on-demand pull/refresh
- Transparent remote execution for Pest/PHPUnit/Codeception tests, Artisan/Console,
  Live Tinker/Symfony/Yii REPL, Pint/PHP-CS-Fixer formatting, PHPStan/Psalm,
  and interactive SSH PTY in the integrated terminal panel
- Automatic SSH reverse port forwarding (`-R 9003:127.0.0.1:9003`) + path mappings
  for remote Xdebug step debugging
"""
import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
import threading
import time
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple


DEFAULT_CACHE_ROOT = os.path.expanduser("~/.cache/phppilot-remote")
HOSTS_HISTORY_FILE = os.path.expanduser("~/.claude-sublime/remote_hosts.json")

_SSH_URI_RE = re.compile(
    r"^ssh://(?:(?P<user>[^@:/]+)@)?(?P<host>[^:/]+)(?::(?P<port>\d+))?(?P<path>/.*)$"
)
_SCP_STYLE_RE = re.compile(
    r"^(?:(?P<user>[^@:/]+)@)?(?P<host>[^:/]+)(?::(?P<port>\d+))?:(?P<path>/.*)$"
)


@dataclass
class RemoteTargetSpec:
    host: str
    remote_path: str
    user: str = ""
    port: int = 22
    ssh_key: str = ""
    ssh_options: List[str] = field(default_factory=list)
    forward_xdebug: bool = True
    xdebug_port: int = 9003
    port_forwards: List[str] = field(default_factory=list)
    remote_python: str = "python3"
    local_mirror_root: str = ""

    @property
    def ssh_destination(self) -> str:
        return "{}@{}".format(self.user, self.host) if self.user else self.host

    @property
    def uri(self) -> str:
        user_prefix = "{}@".format(self.user) if self.user else ""
        port_part = ":{}".format(self.port) if self.port and int(self.port) != 22 else ""
        path_norm = "/" + self.remote_path.lstrip("/")
        return "ssh://{}{}{}{}".format(user_prefix, self.host, port_part, path_norm)

    @property
    def project_name(self) -> str:
        base = os.path.basename(self.remote_path.rstrip("/")) or "project"
        return re.sub(r"[^A-Za-z0-9._-]+", "_", base)

    def resolve_local_mirror_root(self, cache_root: str = DEFAULT_CACHE_ROOT) -> str:
        if self.local_mirror_root:
            return os.path.abspath(os.path.expanduser(self.local_mirror_root))
        host_key = re.sub(r"[^A-Za-z0-9._-]+", "_", "{}_{}".format(self.host, self.port or 22))
        digest = hashlib.sha256(self.uri.encode("utf-8")).hexdigest()[:8]
        folder = "{}_{}".format(self.project_name, digest)
        return os.path.abspath(os.path.join(cache_root, host_key, folder))

    def to_dict(self) -> dict:
        return {
            "uri": self.uri,
            "host": self.host,
            "user": self.user,
            "port": self.port,
            "remote_path": self.remote_path,
            "ssh_key": self.ssh_key,
            "ssh_options": list(self.ssh_options),
            "forward_xdebug": self.forward_xdebug,
            "xdebug_port": self.xdebug_port,
            "port_forwards": list(self.port_forwards),
            "remote_python": self.remote_python,
            "local_mirror_root": self.local_mirror_root,
        }


def parse_remote_spec(raw: Any) -> RemoteTargetSpec:
    """Parse an SSH URI (`ssh://user@host:22/path`), `user@host:/path`, or dict into RemoteTargetSpec."""
    if isinstance(raw, RemoteTargetSpec):
        return raw

    if isinstance(raw, dict):
        uri = raw.get("uri")
        if uri and not raw.get("host"):
            base = parse_remote_spec(uri)
        else:
            host = (raw.get("host") or "").strip()
            remote_path = (raw.get("remote_path") or raw.get("path") or "").strip()
            if not host or not remote_path:
                raise ValueError("Remote spec dict requires 'host' and 'remote_path'")
            base = RemoteTargetSpec(
                host=host,
                remote_path=remote_path if remote_path.startswith("/") else "/" + remote_path,
                user=(raw.get("user") or "").strip(),
                port=int(raw.get("port") or 22),
            )
        if "user" in raw and raw["user"]:
            base.user = str(raw["user"]).strip()
        if "port" in raw and raw["port"]:
            base.port = int(raw["port"])
        if "ssh_key" in raw and raw["ssh_key"]:
            base.ssh_key = str(raw["ssh_key"]).strip()
        if "ssh_options" in raw and isinstance(raw["ssh_options"], list):
            base.ssh_options = [str(x) for x in raw["ssh_options"]]
        if "forward_xdebug" in raw:
            base.forward_xdebug = bool(raw["forward_xdebug"])
        if "xdebug_port" in raw and raw["xdebug_port"]:
            base.xdebug_port = int(raw["xdebug_port"])
        if "port_forwards" in raw and isinstance(raw["port_forwards"], list):
            base.port_forwards = [str(x) for x in raw["port_forwards"]]
        if "remote_python" in raw and raw["remote_python"]:
            base.remote_python = str(raw["remote_python"]).strip()
        if "local_mirror_root" in raw and raw["local_mirror_root"]:
            base.local_mirror_root = str(raw["local_mirror_root"]).strip()
        return base

    if not isinstance(raw, str):
        raise ValueError("Unsupported remote specification: {!r}".format(raw))

    text = raw.strip()
    m = _SSH_URI_RE.match(text) or _SCP_STYLE_RE.match(text)
    if not m:
        raise ValueError(
            "Invalid SSH remote target {!r}. Expected 'ssh://user@host[:port]/path/to/project' "
            "or 'user@host:/path/to/project'".format(text)
        )
    return RemoteTargetSpec(
        host=m.group("host"),
        user=m.group("user") or "",
        port=int(m.group("port") or 22),
        remote_path=m.group("path"),
    )


def _agent_bootstrap_payload() -> str:
    agent_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bridge", "remote_agent.py")
    with open(agent_path, "rb") as f:
        src = f.read()
    compressed = zlib.compress(src, 9)
    return base64.b64encode(compressed).decode("ascii")


def build_ssh_base_args(spec: RemoteTargetSpec, include_tunnels: bool = True) -> List[str]:
    """Build common `ssh` CLI flags for a RemoteTargetSpec."""
    args = [
        "ssh",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
    ]
    if spec.port and int(spec.port) != 22:
        args.extend(["-p", str(int(spec.port))])
    if spec.ssh_key:
        args.extend(["-i", os.path.expanduser(spec.ssh_key)])
    for opt in spec.ssh_options:
        args.extend(["-o", opt])
    if include_tunnels:
        if spec.forward_xdebug and spec.xdebug_port:
            p = int(spec.xdebug_port)
            args.extend(["-R", "{}:127.0.0.1:{}".format(p, p)])
        for fwd in spec.port_forwards:
            fwd_str = str(fwd).strip()
            if not fwd_str:
                continue
            if fwd_str.startswith("-L") or fwd_str.startswith("-R"):
                args.extend(shlex.split(fwd_str))
            else:
                args.extend(["-L", fwd_str])
    return args


def build_ssh_agent_command(spec: RemoteTargetSpec) -> List[str]:
    """Build the full `ssh` command that launches the zero-install remote_agent over stdio."""
    payload = _agent_bootstrap_payload()
    py_bootstrap = (
        "import base64,sys,zlib;"
        "sys.argv=['remote_agent.py',sys.argv[1]];"
        "exec(compile(zlib.decompress(base64.b64decode('{}')).decode('utf-8'),'remote_agent.py','exec'))"
    ).format(payload)
    remote_cmd = "{} -u -c {} {}".format(
        shlex.quote(spec.remote_python or "python3"),
        shlex.quote(py_bootstrap),
        shlex.quote(spec.remote_path),
    )
    args = build_ssh_base_args(spec, include_tunnels=True)
    args.extend(["-T", spec.ssh_destination, remote_cmd])
    return args


def build_ssh_pty_command(spec: RemoteTargetSpec, inner_command: Optional[str] = None) -> List[str]:
    """Build an interactive `ssh -t` command for the integrated Sublime terminal panel."""
    args = build_ssh_base_args(spec, include_tunnels=False)
    if inner_command:
        remote_sh = "cd {} && {}".format(shlex.quote(spec.remote_path), inner_command)
    else:
        remote_sh = "cd {} && exec ${{SHELL:-/bin/bash}} -l".format(shlex.quote(spec.remote_path))
    args.extend(["-t", spec.ssh_destination, remote_sh])
    return args


class SubprocessRpcTransport:
    """Thread-safe JSON-RPC 2.0 stdio transport for the SSH bridge process."""

    def __init__(self, cmd: List[str], env: Optional[Dict[str, str]] = None):
        self.cmd = list(cmd)
        self.env = env
        self.proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._req_id = 0
        self._pending: Dict[int, Tuple[threading.Event, dict]] = {}
        self._running = False
        self.last_stderr: List[str] = []

    def start(self) -> None:
        proc_env = os.environ.copy()
        if self.env:
            proc_env.update(self.env)
        self.proc = subprocess.Popen(
            self.cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            env=proc_env,
        )
        self._running = True
        threading.Thread(target=self._stdout_loop, daemon=True).start()
        threading.Thread(target=self._stderr_loop, daemon=True).start()

    def _stdout_loop(self) -> None:
        while self._running and self.proc and self.proc.stdout:
            try:
                line = self.proc.stdout.readline()
                if not line:
                    break
                msg = json.loads(line.decode("utf-8", errors="replace"))
                req_id = msg.get("id")
                with self._lock:
                    slot = self._pending.pop(req_id, None)
                if slot:
                    ev, holder = slot
                    holder.update(msg)
                    ev.set()
            except Exception:
                continue
        with self._lock:
            pending_items = list(self._pending.values())
            self._pending.clear()
        for ev, holder in pending_items:
            err_tail = " | ".join(self.last_stderr[-3:]) if self.last_stderr else "Bridge process closed"
            holder["error"] = {"code": -32000, "message": err_tail}
            ev.set()

    def _stderr_loop(self) -> None:
        while self._running and self.proc and self.proc.stderr:
            try:
                line = self.proc.stderr.readline()
                if not line:
                    break
                decoded = line.decode("utf-8", errors="replace").rstrip()
                if decoded:
                    self.last_stderr.append(decoded)
                    if len(self.last_stderr) > 50:
                        self.last_stderr = self.last_stderr[-50:]
            except Exception:
                break

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        self._running = False
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=3)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None

    def call(self, method: str, params: Optional[dict] = None, timeout: float = 30.0) -> dict:
        if not self.is_alive() or not self.proc or not self.proc.stdin:
            err_tail = " | ".join(self.last_stderr[-3:]) if self.last_stderr else "SSH bridge is not running"
            raise RuntimeError(err_tail)
        ev = threading.Event()
        holder: dict = {}
        with self._lock:
            self._req_id += 1
            req_id = self._req_id
            self._pending[req_id] = (ev, holder)
            payload = (
                json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
                + "\n"
            ).encode("utf-8")
            self.proc.stdin.write(payload)
            self.proc.stdin.flush()

        if not ev.wait(timeout):
            with self._lock:
                self._pending.pop(req_id, None)
            raise TimeoutError("Remote RPC '{}' timed out after {}s".format(method, timeout))

        if "error" in holder:
            err_obj = holder["error"] or {}
            raise RuntimeError(err_obj.get("message") or str(err_obj))
        return holder.get("result") or {}


class DirectAgentTransport:
    """In-process transport backed directly by `RemoteAgentServer` (used for local tests & loopback)."""

    def __init__(self, project_root: str):
        from .bridge.remote_agent import RemoteAgentServer
        self.server = RemoteAgentServer(project_root)
        self._alive = False
        self._req_id = 0

    def start(self) -> None:
        self._alive = True

    def is_alive(self) -> bool:
        return self._alive

    def stop(self) -> None:
        self._alive = False

    def call(self, method: str, params: Optional[dict] = None, timeout: float = 30.0) -> dict:
        if not self._alive:
            raise RuntimeError("Direct transport is stopped")
        self._req_id += 1
        resp = self.server.handle_request_sync({
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": method,
            "params": params or {},
        })
        if "error" in resp:
            raise RuntimeError((resp["error"] or {}).get("message") or "RPC error")
        return resp.get("result") or {}


class RemoteGatewaySession:
    """Manages an active Remote Gateway connection + local mirror workspace for a remote project."""

    def __init__(
        self,
        spec: RemoteTargetSpec,
        transport: Optional[Any] = None,
        cache_root: str = DEFAULT_CACHE_ROOT,
    ):
        self.spec = parse_remote_spec(spec)
        self.local_root = self.spec.resolve_local_mirror_root(cache_root=cache_root)
        self.transport = transport or SubprocessRpcTransport(build_ssh_agent_command(self.spec))
        self.server_info: Dict[str, Any] = {}
        self.file_hashes: Dict[str, str] = {}
        self.connected_at: Optional[float] = None
        self._sync_lock = threading.Lock()

    def connect(self, timeout: float = 20.0) -> dict:
        os.makedirs(self.local_root, exist_ok=True)
        self.transport.start()
        self.server_info = self.transport.call("server_info", {}, timeout=timeout)
        self.connected_at = time.time()
        register_gateway(self)
        return self.server_info

    def disconnect(self) -> None:
        unregister_gateway(self)
        self.transport.stop()

    def is_connected(self) -> bool:
        return bool(self.transport and self.transport.is_alive())

    def to_rel_path(self, path: str) -> str:
        if not path:
            return ""
        norm = os.path.normpath(path)
        local_norm = os.path.normpath(self.local_root)
        remote_norm = os.path.normpath(self.spec.remote_path)
        if norm == local_norm or norm == remote_norm:
            return ""
        if norm.startswith(local_norm + os.sep):
            return os.path.relpath(norm, local_norm).replace("\\", "/")
        if norm.startswith(remote_norm + os.sep):
            return os.path.relpath(norm, remote_norm).replace("\\", "/")
        return path.replace("\\", "/").lstrip("/")

    def to_local_path(self, rel_or_remote_path: str) -> str:
        rel = self.to_rel_path(rel_or_remote_path)
        if not rel:
            return self.local_root
        return os.path.join(self.local_root, *rel.split("/"))

    def to_remote_path(self, rel_or_local_path: str) -> str:
        rel = self.to_rel_path(rel_or_local_path)
        if not rel:
            return self.spec.remote_path
        return self.spec.remote_path.rstrip("/") + "/" + rel.lstrip("/")

    def _write_local_mirror_file(self, rel_path: str, file_entry: dict) -> str:
        local_target = self.to_local_path(rel_path)
        os.makedirs(os.path.dirname(local_target), exist_ok=True)
        encoding = file_entry.get("encoding") or "utf-8"
        content = file_entry.get("content") or ""
        raw = (
            base64.b64decode(content.encode("ascii"))
            if encoding == "base64"
            else content.encode("utf-8")
        )
        with open(local_target, "wb") as f:
            f.write(raw)
        sha = file_entry.get("sha256") or hashlib.sha256(raw).hexdigest()
        self.file_hashes[rel_path] = sha
        return local_target

    def sync_workspace(self, max_files: int = 10000, batch_size: int = 50, timeout: float = 60.0) -> dict:
        """Synchronize remote project files into `self.local_root`."""
        with self._sync_lock:
            os.makedirs(self.local_root, exist_ok=True)
            listing = self.transport.call("list_files", {"max_files": max_files}, timeout=timeout)
            remote_files = listing.get("files") or []
            remote_dirs = listing.get("dirs") or []

            for rel_dir in remote_dirs:
                if rel_dir:
                    try:
                        os.makedirs(self.to_local_path(rel_dir), exist_ok=True)
                    except OSError:
                        pass

            to_fetch: List[str] = []
            unchanged = 0
            for item in remote_files:
                rel = item.get("path")
                if not rel:
                    continue
                local_target = self.to_local_path(rel)
                if os.path.isfile(local_target):
                    try:
                        st = os.stat(local_target)
                        if st.st_size == item.get("size") and rel in self.file_hashes:
                            unchanged += 1
                            continue
                    except OSError:
                        pass
                to_fetch.append(rel)

            synced = 0
            for i in range(0, len(to_fetch), batch_size):
                chunk = to_fetch[i:i + batch_size]
                batch_res = self.transport.call("read_files_batch", {"paths": chunk}, timeout=timeout)
                for fentry in batch_res.get("files") or []:
                    if not fentry.get("exists"):
                        continue
                    rel = fentry.get("path")
                    if not rel:
                        continue
                    self._write_local_mirror_file(rel, fentry)
                    synced += 1

            # Persist gateway metadata marker inside local mirror root
            meta_path = os.path.join(self.local_root, ".phppilot-remote.json")
            try:
                with open(meta_path, "w", encoding="utf-8") as mf:
                    json.dump(
                        {
                            "spec": self.spec.to_dict(),
                            "server_info": self.server_info,
                            "last_sync": time.time(),
                        },
                        mf,
                        indent=2,
                    )
            except OSError:
                pass

            return {
                "local_root": self.local_root,
                "remote_path": self.spec.remote_path,
                "total": len(remote_files),
                "dirs_created": len(remote_dirs),
                "synced": synced,
                "unchanged": unchanged,
                "truncated": bool(listing.get("truncated")),
            }

    def pull_file(self, path: str, timeout: float = 20.0) -> dict:
        """Pull a single file from the remote host into the local mirror."""
        rel = self.to_rel_path(path)
        res = self.transport.call("read_file", {"path": rel}, timeout=timeout)
        if not res.get("exists"):
            return {"ok": False, "exists": False, "path": rel}
        local_path = self._write_local_mirror_file(rel, res)
        return {
            "ok": True,
            "exists": True,
            "path": rel,
            "local_path": local_path,
            "sha256": res.get("sha256"),
            "content": res.get("content"),
        }

    def push_file(self, local_or_rel_path: str, content: Optional[str] = None, timeout: float = 20.0) -> dict:
        """Push a modified file from Sublime Text to the remote server."""
        rel = self.to_rel_path(local_or_rel_path)
        if not rel:
            return {"ok": False, "error": "Invalid relative path"}
        if content is None:
            local_full = self.to_local_path(rel)
            with open(local_full, "rb") as f:
                raw = f.read()
            try:
                text = raw.decode("utf-8")
                encoding = "utf-8"
            except UnicodeDecodeError:
                text = base64.b64encode(raw).decode("ascii")
                encoding = "base64"
            local_sha = hashlib.sha256(raw).hexdigest()
        else:
            text = content
            encoding = "utf-8"
            local_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()

        if self.file_hashes.get(rel) == local_sha:
            return {"ok": True, "unchanged": True, "path": rel, "sha256": local_sha}

        res = self.transport.call(
            "write_file",
            {
                "path": rel,
                "content": text,
                "encoding": encoding,
            },
            timeout=timeout,
        )
        if res.get("ok") and res.get("sha256"):
            self.file_hashes[rel] = res["sha256"]
        return res

    def refresh_if_remote_changed(self, local_or_rel_path: str, timeout: float = 10.0) -> dict:
        """Check whether the file changed on the remote server and pull it if needed."""
        rel = self.to_rel_path(local_or_rel_path)
        if not rel or rel == ".phppilot-remote.json":
            return {"changed": False, "path": rel}
        st_res = self.transport.call(
            "stat_files",
            {"paths": [rel], "include_sha256": True},
            timeout=timeout,
        )
        stats = st_res.get("stats") or []
        if not stats or not stats[0].get("exists"):
            return {"changed": False, "exists": False, "path": rel}
        remote_sha = stats[0].get("sha256")
        known_sha = self.file_hashes.get(rel)
        if remote_sha and remote_sha != known_sha:
            pulled = self.pull_file(rel, timeout=timeout)
            return {
                "changed": True,
                "path": rel,
                "local_path": pulled.get("local_path"),
                "sha256": remote_sha,
            }
        return {"changed": False, "path": rel, "sha256": remote_sha}

    def exec_command(
        self,
        argv: List[str],
        timeout: float = 60.0,
        cwd: str = "",
        stdin: Optional[str] = None,
    ) -> Tuple[int, str, str]:
        """Execute a command on the remote host inside `spec.remote_path`.

        Matches the `(returncode, stdout, stderr)` contract of `laravel_artisan._default_run`
        and `php_quality._default_run`.
        """
        rel_cwd = self.to_rel_path(cwd) if cwd else ""
        res = self.transport.call(
            "exec_command",
            {
                "argv": [str(a) for a in argv],
                "timeout": float(timeout),
                "cwd": rel_cwd,
                "stdin": stdin,
                "local_root": self.local_root,
            },
            timeout=max(float(timeout) + 5.0, 15.0),
        )
        return (
            int(res.get("returncode", 1)),
            res.get("stdout") or "",
            res.get("stderr") or "",
        )

    def format_php(
        self,
        src_text: str,
        timeout: float = 15.0,
        tool: Optional[str] = None,
        file_path: str = "",
        cwd: str = "",
    ) -> Optional[str]:
        """Format PHP code using Pint or PHP-CS-Fixer on the remote host."""
        rel_path = self.to_rel_path(file_path) if file_path else ""
        rel_cwd = self.to_rel_path(cwd) if cwd else ""
        res = self.transport.call(
            "format_php",
            {
                "content": src_text,
                "timeout": float(timeout),
                "tool": tool,
                "path": rel_path,
                "cwd": rel_cwd,
            },
            timeout=max(float(timeout) + 5.0, 15.0),
        )
        if res.get("ok") and res.get("changed"):
            return res.get("content")
        return None

    def search_text(
        self,
        query: str,
        max_results: int = 200,
        case_sensitive: bool = False,
        regex: bool = False,
        timeout: float = 20.0,
    ) -> List[dict]:
        """Run ripgrep / regex search on the remote host and include mapped local paths."""
        res = self.transport.call(
            "search_text",
            {
                "query": query,
                "max_results": max_results,
                "case_sensitive": case_sensitive,
                "regex": regex,
            },
            timeout=timeout,
        )
        out = []
        for item in res.get("matches") or []:
            rel = item.get("path") or ""
            entry = dict(item)
            entry["local_path"] = self.to_local_path(rel)
            entry["remote_path"] = self.to_remote_path(rel)
            out.append(entry)
        return out

    def list_remote_files(self, max_files: int = 10000, timeout: float = 20.0) -> List[dict]:
        res = self.transport.call("list_files", {"max_files": max_files}, timeout=timeout)
        return res.get("files") or []


# ── Active Gateway Registry & Transparent Runner Hook ────────────────────────

_GATEWAYS_LOCK = threading.Lock()
_GATEWAYS_BY_LOCAL_ROOT: Dict[str, RemoteGatewaySession] = {}
_GATEWAYS_BY_WINDOW_ID: Dict[int, RemoteGatewaySession] = {}


def register_gateway(session: RemoteGatewaySession, window_id: Optional[int] = None) -> None:
    norm_root = os.path.normpath(session.local_root)
    with _GATEWAYS_LOCK:
        _GATEWAYS_BY_LOCAL_ROOT[norm_root] = session
        if window_id is not None:
            _GATEWAYS_BY_WINDOW_ID[int(window_id)] = session


def bind_gateway_to_window(session: RemoteGatewaySession, window_id: int) -> None:
    with _GATEWAYS_LOCK:
        _GATEWAYS_BY_WINDOW_ID[int(window_id)] = session


def unregister_gateway(session_or_root: Any) -> None:
    with _GATEWAYS_LOCK:
        if isinstance(session_or_root, RemoteGatewaySession):
            norm_root = os.path.normpath(session_or_root.local_root)
            _GATEWAYS_BY_LOCAL_ROOT.pop(norm_root, None)
            to_del = [wid for wid, s in _GATEWAYS_BY_WINDOW_ID.items() if s is session_or_root]
            for wid in to_del:
                _GATEWAYS_BY_WINDOW_ID.pop(wid, None)
        elif isinstance(session_or_root, str):
            norm_root = os.path.normpath(session_or_root)
            sess = _GATEWAYS_BY_LOCAL_ROOT.pop(norm_root, None)
            if sess:
                to_del = [wid for wid, s in _GATEWAYS_BY_WINDOW_ID.items() if s is sess]
                for wid in to_del:
                    _GATEWAYS_BY_WINDOW_ID.pop(wid, None)


def clear_all_gateways() -> None:
    with _GATEWAYS_LOCK:
        sessions = list(_GATEWAYS_BY_LOCAL_ROOT.values())
        _GATEWAYS_BY_LOCAL_ROOT.clear()
        _GATEWAYS_BY_WINDOW_ID.clear()
    for s in sessions:
        try:
            s.transport.stop()
        except Exception:
            pass


def get_gateway_for_path(path: Optional[str]) -> Optional[RemoteGatewaySession]:
    if not path:
        return None
    norm = os.path.normpath(path)
    with _GATEWAYS_LOCK:
        for root, sess in _GATEWAYS_BY_LOCAL_ROOT.items():
            if norm == root or norm.startswith(root + os.sep):
                if sess.is_connected():
                    return sess
        for sess in _GATEWAYS_BY_LOCAL_ROOT.values():
            remote_norm = os.path.normpath(sess.spec.remote_path)
            if norm == remote_norm or norm.startswith(remote_norm + os.sep):
                if sess.is_connected():
                    return sess
    return None


def get_gateway_for_window(window: Any) -> Optional[RemoteGatewaySession]:
    if not window:
        return None
    try:
        wid = int(window.id())
    except Exception:
        wid = None
    with _GATEWAYS_LOCK:
        if wid is not None and wid in _GATEWAYS_BY_WINDOW_ID:
            sess = _GATEWAYS_BY_WINDOW_ID[wid]
            if sess.is_connected():
                return sess
    try:
        folders = window.folders() or []
    except Exception:
        folders = []
    for folder in folders:
        gw = get_gateway_for_path(folder)
        if gw:
            return gw
    try:
        view = window.active_view()
        if view and view.file_name():
            return get_gateway_for_path(view.file_name())
    except Exception:
        pass
    return None


def get_runner_for_root(
    root: Optional[str],
    fallback_runner: Callable[[str, List[str], float], Tuple[int, str, str]],
) -> Callable[[str, List[str], float], Tuple[int, str, str]]:
    """Return a remote execution runner when `root` belongs to an active Remote Gateway, else `fallback_runner`."""
    gw = get_gateway_for_path(root)
    if gw is not None and gw.is_connected():
        def _remote_runner(r: str, argv: List[str], timeout: float) -> Tuple[int, str, str]:
            return gw.exec_command(argv, timeout=timeout, cwd=r)
        return _remote_runner
    return fallback_runner


# ── Saved Remote Hosts Persistence ───────────────────────────────────────────

def load_saved_remote_hosts(history_file: str = HOSTS_HISTORY_FILE) -> List[dict]:
    if not os.path.isfile(history_file):
        return []
    try:
        with open(history_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_remote_host(spec: RemoteTargetSpec, history_file: str = HOSTS_HISTORY_FILE) -> None:
    entries = load_saved_remote_hosts(history_file=history_file)
    entry = spec.to_dict()
    entry["last_connected"] = time.time()
    filtered = [e for e in entries if e.get("uri") != spec.uri]
    filtered.insert(0, entry)
    filtered = filtered[:30]
    os.makedirs(os.path.dirname(history_file), exist_ok=True)
    tmp = history_file + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(filtered, f, indent=2)
    os.replace(tmp, history_file)
