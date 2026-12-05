"""Zero-dependency remote server agent for PHPPilot Remote Gateway (JetBrains Gateway / Zed style).

This module uses ONLY Python 3 standard library so its source code can be
streamed directly over `ssh user@host python3 -u -c ...` to any remote Linux,
macOS, or container host without pre-installing packages on the server.
"""
import base64
from collections import deque
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time

DEFAULT_SKIP_DIRS = {
    ".git",
    "vendor",
    "node_modules",
    "storage",
    "var",
    "runtime",
    ".idea",
    ".vscode",
    "__pycache__",
    ".pytest_cache",
    "target",
    "dist",
    "build",
    "tmp",
    "temp",
    "cache",
    ".cache",
    "worktrees",
    ".worktrees",
    ".phpunit",
    ".phpunit.cache",
    ".next",
    ".nuxt",
    ".output",
    ".turbo",
    ".vite",
    "coverage",
    "~",
}

SKIP_FILENAMES = {
    ".DS_Store",
    "Thumbs.db",
    ".phppilot-remote.json",
}

PRIORITY_TOP_DIRS = (
    "app",
    "Modules",
    "modules",
    "src",
    "routes",
    "config",
    "database",
    "resources",
    "templates",
    "tests",
    "bin",
    "bootstrap",
    "lang",
    "translations",
    "messages",
)
_PRIORITY_RANK = {name: idx for idx, name in enumerate(PRIORITY_TOP_DIRS)}
_DEPRIORITIZED_TOP_DIRS = {"public", "assets", "static"}

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip",
    ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".woff", ".woff2",
    ".ttf", ".eot", ".otf", ".mp3", ".mp4", ".mov", ".avi", ".sqlite",
    ".sqlite3", ".db", ".phar", ".so", ".dylib", ".dll", ".exe", ".bin",
}

EXTRA_PATH_DIRS = (
    "/opt/homebrew/bin",
    "/opt/homebrew/sbin",
    "/usr/local/bin",
    "/usr/local/sbin",
    os.path.expanduser("~/.composer/vendor/bin"),
    os.path.expanduser("~/.config/composer/vendor/bin"),
    os.path.expanduser("~/.local/bin"),
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _env_with_extra_path(run_cwd: str = "", fallback_root: str = "") -> dict:
    env = dict(os.environ)
    parts = [p for p in env.get("PATH", "").split(os.pathsep) if p]
    seen = set(parts)
    for candidate_root in (fallback_root, run_cwd):
        if candidate_root:
            vendor_bin = os.path.join(candidate_root, "vendor", "bin")
            if os.path.isdir(vendor_bin) and vendor_bin not in seen:
                parts.insert(0, vendor_bin)
                seen.add(vendor_bin)
    for extra in EXTRA_PATH_DIRS:
        if extra and extra not in seen and os.path.isdir(extra):
            parts.append(extra)
            seen.add(extra)
    env["PATH"] = os.pathsep.join(parts)
    return env


def detect_remote_framework(root: str) -> str:
    if os.path.isfile(os.path.join(root, "artisan")):
        return "laravel"
    if os.path.isfile(os.path.join(root, "bin", "console")):
        return "symfony"
    if os.path.isfile(os.path.join(root, "yii")) or os.path.isfile(os.path.join(root, "yii.bat")):
        comp = os.path.join(root, "composer.json")
        if os.path.isfile(comp):
            try:
                with open(comp, "r", encoding="utf-8", errors="replace") as f:
                    if "yiisoft/yii-runner" in f.read():
                        return "yii3"
            except OSError:
                pass
        return "yii2"
    comp = os.path.join(root, "composer.json")
    if os.path.isfile(comp):
        try:
            with open(comp, "r", encoding="utf-8", errors="replace") as f:
                body = f.read()
            if "laravel/framework" in body:
                return "laravel"
            if "symfony/framework-bundle" in body or "symfony/http-kernel" in body:
                return "symfony"
            if "yiisoft/yii-runner" in body:
                return "yii3"
            if "yiisoft/yii2" in body:
                return "yii2"
        except OSError:
            pass
    return "php"


class RemoteAgentServer:
    """Handles JSON-RPC 2.0 requests against a remote project root directory."""

    def __init__(self, project_root: str):
        self.project_root = os.path.abspath(os.path.expanduser(project_root or "."))

    def _safe_abs_path(self, rel_path: str) -> str:
        rel_norm = (rel_path or "").replace("\\", "/").lstrip("/")
        full = os.path.abspath(os.path.join(self.project_root, rel_norm))
        root_with_sep = self.project_root.rstrip(os.sep) + os.sep
        if full != self.project_root and not full.startswith(root_with_sep):
            raise ValueError("Path escapes project root: {}".format(rel_path))
        return full

    def _rel_path(self, abs_path: str) -> str:
        return os.path.relpath(abs_path, self.project_root).replace("\\", "/")

    def handle_ping(self, params: dict) -> dict:
        return {
            "pong": True,
            "ts": time.time(),
            "project_root": self.project_root,
        }

    def handle_server_info(self, params: dict) -> dict:
        env = _env_with_extra_path(self.project_root)
        path_val = env.get("PATH", "")

        def _has_bin(name: str) -> bool:
            local = os.path.join(self.project_root, "vendor", "bin", name)
            if os.path.isfile(local) and os.access(local, os.X_OK):
                return True
            return shutil.which(name, path=path_val) is not None

        php_version = ""
        php_bin = shutil.which("php", path=path_val)
        if php_bin:
            try:
                out = subprocess.check_output(
                    [php_bin, "-r", "echo PHP_VERSION;"],
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                )
                php_version = out.decode("utf-8", errors="replace").strip()
            except Exception:
                php_version = ""

        return {
            "project_root": self.project_root,
            "exists": os.path.isdir(self.project_root),
            "hostname": socket.gethostname(),
            "platform": platform.system().lower(),
            "python_version": platform.python_version(),
            "php_version": php_version,
            "framework": detect_remote_framework(self.project_root),
            "has_rg": _has_bin("rg"),
            "has_git": _has_bin("git"),
            "has_composer": _has_bin("composer"),
            "has_pint": _has_bin("pint"),
            "has_php_cs_fixer": _has_bin("php-cs-fixer"),
            "has_phpstan": _has_bin("phpstan"),
            "has_psalm": _has_bin("psalm"),
            "has_pest": _has_bin("pest"),
            "has_phpunit": _has_bin("phpunit"),
            "has_codecept": _has_bin("codecept"),
        }

    def _scan_single_dir(
        self,
        dirpath: str,
        skip_dirs: set,
        include_binary: bool,
        max_file_size: int,
        sort_top_level: bool = False,
    ) -> tuple:
        rel_dir = self._rel_path(dirpath)
        try:
            entries = list(os.scandir(dirpath))
        except OSError:
            return [], []

        raw_dirs = []
        raw_files = []
        for entry in entries:
            name = entry.name
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                if name in skip_dirs:
                    continue
                if rel_dir == "bootstrap" and name == "cache":
                    continue
                raw_dirs.append(name)
            elif is_file:
                if name in SKIP_FILENAMES:
                    continue
                ext = os.path.splitext(name)[1].lower()
                if not include_binary and ext in BINARY_EXTENSIONS:
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if max_file_size > 0 and st.st_size > max_file_size:
                    continue
                raw_files.append((name, st.st_size, st.st_mtime))

        if sort_top_level:
            sorted_dirs = sorted(
                raw_dirs,
                key=lambda d: (
                    0 if d in _PRIORITY_RANK else (2 if d in _DEPRIORITIZED_TOP_DIRS else 1),
                    _PRIORITY_RANK.get(d, 0),
                    d.lower(),
                ),
            )
        else:
            sorted_dirs = sorted(raw_dirs)

        raw_files.sort(key=lambda item: item[0])
        file_items = []
        for fname, fsize, fmtime in raw_files:
            full = os.path.join(dirpath, fname)
            file_items.append({
                "path": self._rel_path(full),
                "size": fsize,
                "mtime": fmtime,
            })
        return sorted_dirs, file_items

    def handle_list_files(self, params: dict) -> dict:
        max_files = int(params.get("max_files") or 10000)
        max_file_size = int(params.get("max_file_size") or (2 * 1024 * 1024))
        skip_dirs = set(DEFAULT_SKIP_DIRS)
        extra_skip = params.get("exclude_dirs")
        if isinstance(extra_skip, list):
            skip_dirs.update(str(x) for x in extra_skip)
        include_binary = bool(params.get("include_binary", False))

        if not os.path.isdir(self.project_root):
            return {"files": [], "dirs": [], "total": 0, "truncated": False}

        files = []
        dirs_skeleton = []
        truncated = False

        top_dirs, root_files = self._scan_single_dir(
            self.project_root,
            skip_dirs,
            include_binary,
            max_file_size,
            sort_top_level=True,
        )

        for rf in root_files:
            if len(files) >= max_files:
                truncated = True
                break
            files.append(rf)

        # Collect directory skeleton up to depth 2 and prepare per-top-dir BFS iterators
        def _bfs_top_dir(top_name: str):
            top_abs = os.path.join(self.project_root, top_name)
            q = deque([(top_abs, 1)])
            while q:
                curr_dir, depth = q.popleft()
                sub_dirs, dir_files = self._scan_single_dir(
                    curr_dir,
                    skip_dirs,
                    include_binary,
                    max_file_size,
                    sort_top_level=False,
                )
                for sd in sub_dirs:
                    sd_abs = os.path.join(curr_dir, sd)
                    q.append((sd_abs, depth + 1))
                for fitem in dir_files:
                    yield fitem

        for td in top_dirs:
            td_abs = os.path.join(self.project_root, td)
            dirs_skeleton.append(self._rel_path(td_abs))
            sub_dirs, _ = self._scan_single_dir(
                td_abs,
                skip_dirs,
                include_binary,
                max_file_size,
                sort_top_level=False,
            )
            for sd in sub_dirs:
                dirs_skeleton.append(self._rel_path(os.path.join(td_abs, sd)))

        # Fair Round-Robin across top-level directory BFS streams so every top-level
        # folder (or sub-project in a multi-project parent mount) gets an equal share
        # of max_files before any huge single folder consumes the quota.
        streams = deque(_bfs_top_dir(td) for td in top_dirs)
        while streams and not truncated:
            gen = streams.popleft()
            try:
                item = next(gen)
            except StopIteration:
                continue
            if len(files) >= max_files:
                truncated = True
                break
            files.append(item)
            streams.append(gen)

        if not truncated and streams:
            for gen in streams:
                try:
                    next(gen)
                    truncated = True
                    break
                except StopIteration:
                    continue

        return {
            "files": files,
            "dirs": dirs_skeleton,
            "total": len(files),
            "truncated": truncated,
        }

    def handle_read_file(self, params: dict) -> dict:
        rel_path = params.get("path") or ""
        full = self._safe_abs_path(rel_path)
        if not os.path.isfile(full):
            return {"path": rel_path, "exists": False}

        st = os.stat(full)
        with open(full, "rb") as f:
            raw = f.read()
        digest = _sha256_bytes(raw)
        try:
            text = raw.decode("utf-8")
            return {
                "path": self._rel_path(full),
                "exists": True,
                "encoding": "utf-8",
                "content": text,
                "sha256": digest,
                "mtime": st.st_mtime,
                "size": st.st_size,
            }
        except UnicodeDecodeError:
            return {
                "path": self._rel_path(full),
                "exists": True,
                "encoding": "base64",
                "content": base64.b64encode(raw).decode("ascii"),
                "sha256": digest,
                "mtime": st.st_mtime,
                "size": st.st_size,
            }

    def handle_read_files_batch(self, params: dict) -> dict:
        paths = params.get("paths") or []
        results = []
        for rel in paths:
            try:
                results.append(self.handle_read_file({"path": rel}))
            except Exception as e:
                results.append({"path": rel, "exists": False, "error": str(e)})
        return {"files": results}

    def handle_write_file(self, params: dict) -> dict:
        rel_path = params.get("path") or ""
        full = self._safe_abs_path(rel_path)
        encoding = params.get("encoding") or "utf-8"
        content = params.get("content") or ""
        expected_sha256 = params.get("expected_sha256")

        if expected_sha256 and os.path.isfile(full):
            with open(full, "rb") as rf:
                current_sha = _sha256_bytes(rf.read())
            if current_sha != expected_sha256:
                return {
                    "ok": False,
                    "conflict": True,
                    "path": self._rel_path(full),
                    "remote_sha256": current_sha,
                    "error": "Remote file changed on server since last sync",
                }

        raw = (
            base64.b64decode(content.encode("ascii"))
            if encoding == "base64"
            else content.encode("utf-8")
        )
        parent = os.path.dirname(full)
        os.makedirs(parent, exist_ok=True)

        existing_mode = None
        if os.path.isfile(full):
            try:
                existing_mode = os.stat(full).st_mode
            except OSError:
                existing_mode = None

        fd, tmp_path = tempfile.mkstemp(prefix=".phppilot_sync_", dir=parent)
        try:
            with os.fdopen(fd, "wb") as tf:
                tf.write(raw)
            if existing_mode is not None:
                try:
                    os.chmod(tmp_path, existing_mode)
                except OSError:
                    pass
            os.replace(tmp_path, full)
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

        st = os.stat(full)
        return {
            "ok": True,
            "path": self._rel_path(full),
            "sha256": _sha256_bytes(raw),
            "mtime": st.st_mtime,
            "size": st.st_size,
        }

    def handle_delete_file(self, params: dict) -> dict:
        rel_path = params.get("path") or ""
        full = self._safe_abs_path(rel_path)
        if os.path.isfile(full):
            os.remove(full)
            return {"ok": True, "deleted": True, "path": self._rel_path(full)}
        return {"ok": True, "deleted": False, "path": rel_path}

    def handle_stat_files(self, params: dict) -> dict:
        paths = params.get("paths") or []
        include_sha = bool(params.get("include_sha256", True))
        stats = []
        for rel in paths:
            try:
                full = self._safe_abs_path(rel)
                if not os.path.isfile(full):
                    stats.append({"path": rel, "exists": False})
                    continue
                st = os.stat(full)
                entry = {
                    "path": self._rel_path(full),
                    "exists": True,
                    "mtime": st.st_mtime,
                    "size": st.st_size,
                }
                if include_sha:
                    with open(full, "rb") as f:
                        entry["sha256"] = _sha256_bytes(f.read())
                stats.append(entry)
            except Exception as e:
                stats.append({"path": rel, "exists": False, "error": str(e)})
        return {"stats": stats}

    def handle_search_text(self, params: dict) -> dict:
        query = (params.get("query") or "").strip()
        if not query:
            return {"matches": [], "total": 0}
        max_results = int(params.get("max_results") or 200)
        case_sensitive = bool(params.get("case_sensitive", False))
        is_regex = bool(params.get("regex", False))

        env = _env_with_extra_path(self.project_root)
        rg_bin = shutil.which("rg", path=env.get("PATH", ""))
        if rg_bin:
            cmd = [rg_bin, "--json", "--max-count", str(max_results)]
            if not case_sensitive:
                cmd.append("-i")
            if not is_regex:
                cmd.append("-F")
            for skip in DEFAULT_SKIP_DIRS:
                cmd.extend(["-g", "!{}/**".format(skip)])
            cmd.extend(["--", query, self.project_root])
            try:
                p = subprocess.Popen(
                    cmd,
                    cwd=self.project_root,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True,
                    env=env,
                )
                out, _ = p.communicate(timeout=15)
                matches = []
                for line in (out or "").splitlines():
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        continue
                    if obj.get("type") != "match":
                        continue
                    data = obj.get("data") or {}
                    path_text = ((data.get("path") or {}).get("text")) or ""
                    if path_text:
                        rel = self._rel_path(path_text) if os.path.isabs(path_text) else path_text
                    else:
                        continue
                    line_no = int(data.get("line_number") or 1)
                    line_text = ((data.get("lines") or {}).get("text") or "").rstrip("\r\n")
                    submatches = data.get("submatches") or []
                    col = int(submatches[0].get("start", 0)) + 1 if submatches else 1
                    matches.append({
                        "path": rel,
                        "line": line_no,
                        "column": col,
                        "text": line_text,
                    })
                    if len(matches) >= max_results:
                        break
                return {"matches": matches, "total": len(matches), "engine": "ripgrep"}
            except Exception:
                pass

        flags = 0 if case_sensitive else re.IGNORECASE
        pattern = re.compile(query if is_regex else re.escape(query), flags)
        matches = []
        listed = self.handle_list_files({"max_files": 5000}).get("files", [])
        for item in listed:
            rel = item["path"]
            full = self._safe_abs_path(rel)
            try:
                with open(full, "r", encoding="utf-8") as f:
                    for idx, line in enumerate(f, 1):
                        m = pattern.search(line)
                        if m:
                            matches.append({
                                "path": rel,
                                "line": idx,
                                "column": m.start() + 1,
                                "text": line.rstrip("\r\n"),
                            })
                            if len(matches) >= max_results:
                                return {"matches": matches, "total": len(matches), "engine": "python"}
            except (OSError, UnicodeDecodeError):
                continue
        return {"matches": matches, "total": len(matches), "engine": "python"}

    def _resolve_subproject_root(self, rel_cwd_or_path: str) -> str:
        if not rel_cwd_or_path:
            return self.project_root
        try:
            candidate = self._safe_abs_path(rel_cwd_or_path)
        except ValueError:
            return self.project_root
        if not os.path.isdir(candidate):
            candidate = os.path.dirname(candidate)
        curr = candidate
        root_norm = os.path.normpath(self.project_root)
        markers = (
            "composer.json",
            "pint.json",
            "pint.json.dist",
            ".php-cs-fixer.php",
            ".php-cs-fixer.dist.php",
            os.path.join("vendor", "bin"),
        )
        while curr and (curr == root_norm or curr.startswith(root_norm + os.sep)):
            if any(os.path.exists(os.path.join(curr, m)) for m in markers):
                return curr
            if curr == root_norm:
                break
            parent = os.path.dirname(curr)
            if parent == curr:
                break
            curr = parent
        return candidate if os.path.isdir(candidate) else self.project_root

    def handle_exec_command(self, params: dict) -> dict:
        argv = params.get("argv")
        command = params.get("command")
        timeout = float(params.get("timeout") or 60.0)
        stdin_text = params.get("stdin")
        rel_cwd = params.get("cwd") or ""

        run_cwd = self._resolve_subproject_root(rel_cwd) if rel_cwd else self.project_root
        if not argv:
            if not command:
                return {"returncode": 1, "stdout": "", "stderr": "Missing argv or command", "elapsed_ms": 0}
            argv = shlex.split(command)

        argv = [str(a) for a in argv]
        # Map local project root prefix in arguments to remote project_root if needed
        local_root = params.get("local_root")
        if local_root:
            local_norm = os.path.normpath(local_root)
            mapped_argv = []
            for a in argv:
                if a == local_norm or a == local_root:
                    mapped_argv.append(self.project_root)
                elif a.startswith(local_norm + os.sep) or a.startswith(local_root.rstrip("/") + "/"):
                    suffix = a[len(local_root.rstrip("/")):].lstrip("/\\")
                    mapped_argv.append(os.path.join(self.project_root, suffix))
                else:
                    mapped_argv.append(a)
            argv = mapped_argv

        t0 = time.monotonic()
        try:
            p = subprocess.Popen(
                argv,
                cwd=run_cwd,
                stdin=subprocess.PIPE if stdin_text is not None else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                env=_env_with_extra_path(run_cwd, self.project_root),
            )
            out, err = p.communicate(input=stdin_text, timeout=timeout)
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return {
                "returncode": p.returncode,
                "stdout": out or "",
                "stderr": err or "",
                "elapsed_ms": elapsed_ms,
            }
        except subprocess.TimeoutExpired:
            try:
                p.kill()
            except Exception:
                pass
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return {
                "returncode": 124,
                "stdout": "",
                "stderr": "Command timed out after {}s".format(timeout),
                "elapsed_ms": elapsed_ms,
            }
        except OSError as e:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return {
                "returncode": 127,
                "stdout": "",
                "stderr": str(e),
                "elapsed_ms": elapsed_ms,
            }

    def handle_format_php(self, params: dict) -> dict:
        src_text = params.get("content") or ""
        if not src_text:
            return {"ok": False, "changed": False, "content": src_text}
        timeout = float(params.get("timeout") or 15.0)
        tool_pref = params.get("tool")  # "pint" | "php-cs-fixer" | None
        rel_target = params.get("cwd") or params.get("path") or ""
        run_cwd = self._resolve_subproject_root(rel_target)
        env = _env_with_extra_path(run_cwd, self.project_root)

        pint_bin = os.path.join(run_cwd, "vendor", "bin", "pint")
        if not os.path.isfile(pint_bin):
            pint_bin = os.path.join(self.project_root, "vendor", "bin", "pint")
        if not os.path.isfile(pint_bin):
            pint_bin = shutil.which("pint", path=env.get("PATH", "")) or ""

        fixer_bin = os.path.join(run_cwd, "vendor", "bin", "php-cs-fixer")
        if not os.path.isfile(fixer_bin):
            fixer_bin = os.path.join(self.project_root, "vendor", "bin", "php-cs-fixer")
        if not os.path.isfile(fixer_bin):
            fixer_bin = shutil.which("php-cs-fixer", path=env.get("PATH", "")) or ""

        has_pint_cfg = any(
            os.path.isfile(os.path.join(run_cwd, n))
            for n in ("pint.json", "pint.json.dist")
        ) or os.path.isfile(os.path.join(run_cwd, "vendor", "bin", "pint"))

        has_fixer_cfg = any(
            os.path.isfile(os.path.join(run_cwd, n))
            for n in (".php-cs-fixer.php", ".php-cs-fixer.dist.php")
        )

        chosen_tool = None
        if tool_pref == "pint" and pint_bin:
            chosen_tool = ("pint", pint_bin)
        elif tool_pref == "php-cs-fixer" and fixer_bin:
            chosen_tool = ("php-cs-fixer", fixer_bin)
        elif has_pint_cfg and pint_bin:
            chosen_tool = ("pint", pint_bin)
        elif has_fixer_cfg and fixer_bin:
            chosen_tool = ("php-cs-fixer", fixer_bin)
        elif pint_bin:
            chosen_tool = ("pint", pint_bin)
        elif fixer_bin:
            chosen_tool = ("php-cs-fixer", fixer_bin)

        if not chosen_tool:
            return {"ok": False, "changed": False, "error": "No Pint or PHP-CS-Fixer found on remote server"}

        tool_name, bin_path = chosen_tool
        fd, tmp_path = tempfile.mkstemp(prefix=".phppilot_fmt_", suffix=".php")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tf:
                tf.write(src_text)
            if tool_name == "pint":
                argv = [bin_path, tmp_path, "--quiet"]
            else:
                argv = [bin_path, "fix", tmp_path, "--quiet", "--using-cache=no"]
            rel_run_cwd = self._rel_path(run_cwd) if run_cwd != self.project_root else ""
            res = self.handle_exec_command({"argv": argv, "timeout": timeout, "cwd": rel_run_cwd})
            if res.get("returncode") != 0:
                return {
                    "ok": False,
                    "changed": False,
                    "tool": tool_name,
                    "error": res.get("stderr") or res.get("stdout") or "Formatter exited non-zero",
                }
            with open(tmp_path, "r", encoding="utf-8") as rf:
                formatted = rf.read()
            changed = bool(formatted and formatted != src_text)
            return {
                "ok": True,
                "changed": changed,
                "tool": tool_name,
                "content": formatted if changed else src_text,
            }
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def handle_request_sync(self, req: dict) -> dict:
        req_id = req.get("id")
        method = req.get("method") or ""
        params = req.get("params") or {}
        handlers = {
            "ping": self.handle_ping,
            "server_info": self.handle_server_info,
            "list_files": self.handle_list_files,
            "read_file": self.handle_read_file,
            "read_files_batch": self.handle_read_files_batch,
            "write_file": self.handle_write_file,
            "delete_file": self.handle_delete_file,
            "stat_files": self.handle_stat_files,
            "search_text": self.handle_search_text,
            "exec_command": self.handle_exec_command,
            "format_php": self.handle_format_php,
        }
        handler = handlers.get(method)
        if not handler:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": "Method not found: {}".format(method)},
            }
        try:
            result = handler(params)
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as e:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(e)},
            }


def serve_stdio(project_root: str) -> None:
    server = RemoteAgentServer(project_root)
    sys.stderr.write("[phppilot-remote-agent] ready at {}\n".format(server.project_root))
    sys.stderr.flush()
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if not isinstance(req, dict):
                resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Invalid Request"},
                }
            else:
                resp = server.handle_request_sync(req)
        except ValueError as e:
            resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error: {}".format(e)},
            }
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    root_arg = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    serve_stdio(root_arg)
