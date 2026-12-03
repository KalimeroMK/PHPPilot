"""Editor, file-search, symbol, and view handlers for Sublime MCP server."""
import fnmatch
import json
import os
import re
import subprocess
import time
from typing import Dict, List, Optional, Tuple

import sublime

_FILE_LIST_CACHE: Dict[str, Tuple[float, List[str]]] = {}
_FILE_LIST_TTL_SECONDS = 15.0

_SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", "venv", ".venv",
    "env", ".env", "dist", "build", ".cache", ".tox", "vendor",
}


def _collect_folder_files(folder: str, root_folder: str) -> List[str]:
    """Return relative file paths under `folder`, cached for 15s and using git ls-files when possible."""
    cache_key = "{}::{}".format(folder, root_folder)
    now = time.monotonic()
    cached = _FILE_LIST_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _FILE_LIST_TTL_SECONDS:
        return cached[1]

    files: Optional[List[str]] = None
    if os.path.exists(os.path.join(folder, ".git")):
        try:
            proc = subprocess.run(
                ["git", "-C", folder, "ls-files", "--cached", "--others", "--exclude-standard"],
                capture_output=True, text=True, timeout=3,
            )
            if proc.returncode == 0:
                files = []
                for rel in proc.stdout.splitlines():
                    if not rel or os.path.basename(rel).startswith("."):
                        continue
                    full = os.path.join(folder, rel) if folder != root_folder else None
                    files.append(os.path.relpath(full, root_folder) if full else rel)
                if not files:
                    files = None
        except Exception:
            files = None

    if files is None:
        files = []
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = [
                d for d in dirnames
                if not d.startswith(".") and d not in _SKIP_DIRS
            ]
            for filename in filenames:
                if filename.startswith("."):
                    continue
                full_path = os.path.join(dirpath, filename)
                files.append(os.path.relpath(full_path, root_folder))

    _FILE_LIST_CACHE[cache_key] = (now, files)
    return files


class MCPEditorHandlersMixin:
    """Mixin providing editor inspection, file search, symbol lookup, and view reading."""

    def _get_open_files(self) -> list:
        window = self._get_window()
        if not window:
            return []
        return [v.file_name() for v in window.views() if v.file_name()]

    def _get_window_summary(self) -> dict:
        window = self._get_window()
        if not window:
            return {"error": "No window"}

        lines = []
        folders = window.folders()
        if folders:
            lines.append("Project: {}".format(folders[0]))
            for f in folders[1:]:
                lines.append("  + {}".format(f))

        active_view = window.active_view()
        if active_view and active_view.file_name():
            row, col = active_view.rowcol(active_view.sel()[0].begin()) if active_view.sel() else (0, 0)
            lines.append("Active: {}:{}:{}".format(active_view.file_name(), row + 1, col + 1))

        all_views = window.views()
        open_files = [v.file_name() for v in all_views if v.file_name()]
        dirty_files = {v.file_name() for v in all_views if v.file_name() and v.is_dirty()}

        lines.append("Open files ({}):".format(len(open_files)))
        for f in open_files[:20]:
            marker = " *" if f in dirty_files else ""
            lines.append("  • {}{}".format(os.path.basename(f), marker))
        if len(open_files) > 20:
            lines.append("  ... and {} more".format(len(open_files) - 20))

        return {
            "summary": "\n".join(lines),
            "open_count": len(open_files),
            "dirty_count": len(dirty_files),
        }

    def _find_file(self, query: str, pattern: str = None, limit: int = 20) -> list:
        window = self._get_window()
        if not window:
            return []
        folders = window.folders()
        if not folders:
            return []

        root_folder = folders[0]
        all_files: List[str] = []
        for folder in folders:
            for rel_path in _collect_folder_files(folder, root_folder):
                if pattern:
                    filename = os.path.basename(rel_path)
                    if "**" in pattern:
                        if not fnmatch.fnmatch(rel_path, pattern):
                            continue
                    elif not (fnmatch.fnmatch(filename, pattern) or fnmatch.fnmatch(rel_path, pattern)):
                        continue
                all_files.append(rel_path)

        if not all_files:
            return []

        query_lower = query.lower()
        scored = []
        for path in all_files:
            filename = os.path.basename(path).lower()
            path_lower = path.lower()
            if filename == query_lower:
                scored.append((0, path))
            elif filename.startswith(query_lower):
                scored.append((1, path))
            elif query_lower in filename:
                scored.append((2, path))
            elif query_lower in path_lower:
                scored.append((3, path))
            else:
                idx = 0
                for char in query_lower:
                    idx = path_lower.find(char, idx)
                    if idx == -1:
                        break
                    idx += 1
                else:
                    scored.append((4, path))

        scored.sort(key=lambda x: (x[0], x[1]))
        return [path for _, path in scored[:limit]]

    def _get_symbols(self, query, file_path: str = None, limit: int = 10) -> dict:
        window = self._get_window()
        if not window:
            return {"success": False, "error": "No window"}

        if isinstance(query, str):
            query = query.strip()
            if query.startswith("["):
                try:
                    symbols = json.loads(query)
                except json.JSONDecodeError:
                    symbols = [query]
            elif "," in query:
                symbols = [s.strip() for s in query.split(",") if s.strip()]
            else:
                symbols = [query]
        elif isinstance(query, list):
            symbols = [str(s).strip() for s in query if str(s).strip()]
        else:
            symbols = []

        if not symbols:
            return {"success": False, "error": "No symbols provided"}

        lines = []
        all_locations = []
        for sym in symbols:
            locations = window.lookup_symbol_in_index(sym)
            if file_path:
                locations = [loc for loc in locations if loc[0] == file_path]
            if not locations:
                lines.append("'{}': not found".format(sym))
                continue

            lines.append("'{}' ({} matches):".format(sym, len(locations)))
            for loc in (locations[:limit] if limit > 0 else locations):
                fp, display_name, (row, col) = loc[0], loc[1], loc[2]
                lines.append("  • {}:{}:{} - {}".format(os.path.basename(fp), row, col, display_name))
                all_locations.append({"symbol": sym, "file": fp, "row": row, "col": col})

            if len(locations) > limit:
                lines.append("  ... and {} more".format(len(locations) - limit))

        return {"summary": "\n".join(lines), "locations": all_locations[:50]}

    def _list_tools(self) -> list:
        window = self._get_window()
        if not window or not window.folders():
            return []

        tools_dir = os.path.join(window.folders()[0], ".claude", "sublime_tools")
        if not os.path.exists(tools_dir):
            return []

        tools = []
        for filename in os.listdir(tools_dir):
            if not filename.endswith(".py"):
                continue
            name = filename[:-3]
            tool_path = os.path.join(tools_dir, filename)
            try:
                with open(tool_path, "r") as f:
                    code = f.read()
                desc = "No description"
                if code.startswith('"""'):
                    end = code.find('"""', 3)
                    if end > 0:
                        desc = code[3:end].strip()
                elif code.startswith("'''"):
                    end = code.find("'''", 3)
                    if end > 0:
                        desc = code[3:end].strip()
                tools.append({"name": name, "description": desc})
            except (ValueError, IndexError):
                tools.append({"name": name, "description": "No description"})
        return tools

    def _goto_symbol(self, query: str) -> dict:
        window = self._get_window()
        if not window:
            return {"error": "No window"}

        locations = window.lookup_symbol_in_index(query)
        if not locations:
            return {"error": "Symbol '{}' not found".format(query)}

        loc = locations[0]
        path, name, (row, col) = loc[0], loc[1], loc[2]
        window.open_file("{}:{}:{}".format(path, row, col), sublime.ENCODED_POSITION)
        return {"file": path, "name": name, "row": row, "col": col}

    def _read_view(
        self,
        file_path: str = None,
        view_name: str = None,
        head: int = None,
        tail: int = None,
        grep: str = None,
        grep_i: str = None,
        max_chars: int = 50000,
    ) -> dict:
        window = self._get_window()
        if not window:
            return {"error": "No window"}

        view = None
        identifier = None

        if view_name:
            for v in window.views():
                if v.name() == view_name:
                    view = v
                    identifier = view_name
                    break
            if not view:
                return {"error": "View not found: {}".format(view_name)}
        elif file_path:
            if not os.path.isabs(file_path):
                for folder in window.folders():
                    full_path = os.path.join(folder, file_path)
                    if os.path.exists(full_path):
                        file_path = full_path
                        break
            file_path = os.path.normpath(file_path)
            identifier = file_path
            for v in window.views():
                if v.file_name() and os.path.normpath(v.file_name()) == file_path:
                    view = v
                    break
            if not view:
                if os.path.exists(file_path):
                    view = window.open_file(file_path, sublime.TRANSIENT)
                    start = time.time()
                    while view.is_loading() and time.time() - start < 2.0:
                        time.sleep(0.05)
                else:
                    return {"error": "File not found: {}".format(file_path)}
        else:
            return {"error": "Must provide either file_path or view_name"}

        if not view:
            return {"error": "Could not open view for: {}".format(identifier)}

        content = view.substr(sublime.Region(0, view.size()))
        all_lines = content.split("\n")
        original_line_count = len(all_lines)

        if grep or grep_i:
            pattern = grep if grep else grep_i
            flags = re.IGNORECASE if grep_i else 0
            try:
                regex = re.compile(pattern, flags)
                all_lines = [line for line in all_lines if regex.search(line)]
            except re.error as e:
                return {"error": "Invalid regex pattern: {}".format(e)}

        if head is not None and tail is not None:
            return {"error": "Cannot specify both head and tail"}
        elif head is not None:
            all_lines = all_lines[:head]
        elif tail is not None:
            all_lines = all_lines[-tail:] if tail < len(all_lines) else all_lines

        content = "\n".join(all_lines)
        truncated = False
        if max_chars > 0 and len(content) > max_chars:
            content = content[:max_chars]
            truncated = True

        result = {
            "content": content,
            "size": len(content),
            "line_count": len(all_lines),
            "original_line_count": original_line_count,
            "truncated": truncated,
        }
        if file_path:
            result["file_path"] = file_path
        if view_name:
            result["view_name"] = view_name
        if grep or grep_i:
            result["grep_pattern"] = grep if grep else grep_i
            result["grep_case_insensitive"] = bool(grep_i)
        if head is not None:
            result["head"] = head
        if tail is not None:
            result["tail"] = tail
        return result
