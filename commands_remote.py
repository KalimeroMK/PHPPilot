"""Sublime Text commands and event listeners for PHPPilot Remote Gateway & SSH Bridge."""
import json
import os
import threading
from typing import List, Optional

import sublime
import sublime_plugin

from . import remote_bridge
from .constants import OUTPUT_VIEW_SETTING

_REMOTE_STATUS_KEY = "00_phppilot_remote"
_AUTO_RECONNECTING = set()


def _format_gateway_badge(gw: remote_bridge.RemoteGatewaySession) -> str:
    info = gw.server_info or {}
    fw = (info.get("framework") or "php").capitalize()
    php_v = info.get("php_version") or ""
    php_part = " PHP {}".format(php_v) if php_v else ""
    return "🌐 Remote: {} ({}) [{}{}]".format(
        gw.spec.ssh_destination,
        gw.spec.remote_path,
        fw,
        php_part,
    )


def _update_window_remote_status(window: sublime.Window) -> None:
    if not window:
        return
    gw = remote_bridge.get_gateway_for_window(window)
    for view in window.views():
        if gw and gw.is_connected():
            view.set_status(_REMOTE_STATUS_KEY, _format_gateway_badge(gw))
        else:
            view.erase_status(_REMOTE_STATUS_KEY)


def _attach_folder_to_window(window: sublime.Window, folder_path: str, spec: remote_bridge.RemoteTargetSpec) -> None:
    if not window:
        return
    data = window.project_data() or {}
    raw_folders = list(data.get("folders") or [])
    norm_target = os.path.normpath(folder_path)
    cache_prefix = os.path.normpath(remote_bridge.DEFAULT_CACHE_ROOT)

    kept_folders = []
    for f in raw_folders:
        if not isinstance(f, dict):
            continue
        fpath = os.path.normpath(f.get("path", ""))
        if (
            fpath == norm_target
            or fpath == cache_prefix
            or fpath.startswith(cache_prefix + os.sep)
            or os.path.isfile(os.path.join(fpath, ".phppilot-remote.json"))
        ):
            continue
        kept_folders.append(f)

    kept_folders.insert(0, {
        "path": folder_path,
        "name": "{} [{}]".format(spec.project_name, spec.ssh_destination),
        "file_exclude_patterns": [".phppilot-remote.json"],
    })
    data["folders"] = kept_folders
    settings = dict(data.get("settings") or {})
    settings["phppilot_remote"] = spec.to_dict()
    data["settings"] = settings
    window.set_project_data(data)


def connect_window_to_remote(
    window: sublime.Window,
    raw_spec: object,
    on_complete: Optional[callable] = None,
    transport: Optional[object] = None,
    run_async: bool = True,
) -> None:
    """Connect `window` to `raw_spec`, sync its local mirror workspace, and attach it to Sublime."""
    try:
        spec = remote_bridge.parse_remote_spec(raw_spec)
    except ValueError as e:
        sublime.error_message("PHPPilot Remote Gateway:\n{}".format(e))
        return

    settings = sublime.load_settings("ClaudeCode.sublime-settings")
    if settings:
        if settings.get("remote_forward_xdebug") is not None and isinstance(raw_spec, str):
            spec.forward_xdebug = bool(settings.get("remote_forward_xdebug", True))
        if settings.get("remote_xdebug_port") and isinstance(raw_spec, str):
            spec.xdebug_port = int(settings.get("remote_xdebug_port", 9003))
        if settings.get("remote_ssh_key") and not spec.ssh_key:
            spec.ssh_key = str(settings.get("remote_ssh_key")).strip()

    sublime.status_message("PHPPilot: Connecting to {}...".format(spec.uri))

    def _worker():
        old_gw = remote_bridge.get_gateway_for_window(window)
        if old_gw:
            old_gw.disconnect()

        session = remote_bridge.RemoteGatewaySession(spec, transport=transport)
        try:
            info = session.connect()
            max_files = int((settings.get("remote_sync_max_files") if settings else 10000) or 10000)
            sync_stats = session.sync_workspace(max_files=max_files)
            try:
                remote_bridge.bind_gateway_to_window(session, window.id())
            except Exception:
                pass
            remote_bridge.save_remote_host(spec)

            def _on_ui():
                _attach_folder_to_window(window, session.local_root, spec)
                _update_window_remote_status(window)
                sublime.status_message(
                    "PHPPilot Remote Connected: {} — synced {} files ({} total) [{}]".format(
                        spec.uri,
                        sync_stats.get("synced", 0),
                        sync_stats.get("total", 0),
                        (info.get("framework") or "php").capitalize(),
                    )
                )
                if on_complete:
                    on_complete(session, info, sync_stats)

            sublime.set_timeout(_on_ui, 0)
        except Exception as e:
            session.disconnect()
            sublime.set_timeout(
                lambda err=str(e): sublime.error_message(
                    "PHPPilot Remote Gateway connection failed for {}:\n\n{}".format(spec.uri, err)
                ),
                0,
            )

    if run_async:
        threading.Thread(target=_worker, daemon=True).start()
    else:
        _worker()


def _collect_candidate_hosts(window: sublime.Window) -> List[dict]:
    seen = set()
    candidates = []

    if window:
        pdata = window.project_data() or {}
        psettings = pdata.get("settings") or {}
        proj_remote = psettings.get("phppilot_remote")
        if proj_remote:
            try:
                sp = remote_bridge.parse_remote_spec(proj_remote)
                seen.add(sp.uri)
                candidates.append(sp.to_dict())
            except Exception:
                pass

    settings = sublime.load_settings("ClaudeCode.sublime-settings")
    configured = (settings.get("remote_hosts") if settings else None) or []
    for item in configured:
        try:
            sp = remote_bridge.parse_remote_spec(item)
            if sp.uri not in seen:
                seen.add(sp.uri)
                candidates.append(sp.to_dict())
        except Exception:
            continue

    for item in remote_bridge.load_saved_remote_hosts():
        try:
            sp = remote_bridge.parse_remote_spec(item)
            if sp.uri not in seen:
                seen.add(sp.uri)
                candidates.append(sp.to_dict())
        except Exception:
            continue

    return candidates


class ClaudeRemoteConnectCommand(sublime_plugin.WindowCommand):
    """Connect Sublime Text 4 to a remote server over SSH (JetBrains Gateway / Zed style)."""

    def run(self, uri: Optional[str] = None) -> None:
        if uri:
            connect_window_to_remote(self.window, uri)
            return

        candidates = _collect_candidate_hosts(self.window)
        if not candidates:
            self._prompt_new_uri()
            return

        items = [
            [
                c.get("uri") or "{}@{}:{}".format(c.get("user", ""), c.get("host", ""), c.get("remote_path", "")),
                "Host: {} · Path: {} · Xdebug port: {}".format(
                    c.get("host", ""),
                    c.get("remote_path", ""),
                    c.get("xdebug_port", 9003),
                ),
            ]
            for c in candidates
        ]
        items.append([
            "+ Connect to New Remote Server (SSH)...",
            "Enter ssh://user@host[:port]/path/to/project",
        ])

        def _on_pick(idx: int) -> None:
            if idx < 0:
                return
            if idx == len(candidates):
                self._prompt_new_uri()
                return
            connect_window_to_remote(self.window, candidates[idx])

        self.window.show_quick_panel(items, _on_pick)

    def _prompt_new_uri(self) -> None:
        default_text = "ssh://user@host/srv/code/project"
        self.window.show_input_panel(
            "Remote SSH URI (ssh://user@host[:port]/path/to/project):",
            default_text,
            lambda val: connect_window_to_remote(self.window, val) if (val or "").strip() else None,
            None,
            None,
        )


class ClaudeRemoteDisconnectCommand(sublime_plugin.WindowCommand):
    """Disconnect the active Remote Gateway session for this window."""

    def run(self) -> None:
        gw = remote_bridge.get_gateway_for_window(self.window)
        if not gw:
            sublime.status_message("PHPPilot: No active Remote Gateway connection in this window")
            return
        uri = gw.spec.uri
        gw.disconnect()
        _update_window_remote_status(self.window)
        sublime.status_message("PHPPilot: Disconnected from {}".format(uri))


class ClaudeRemoteSyncCommand(sublime_plugin.WindowCommand):
    """Synchronize the local mirror workspace with the remote server."""

    def run(self) -> None:
        gw = remote_bridge.get_gateway_for_window(self.window)
        if not gw or not gw.is_connected():
            sublime.status_message("PHPPilot: Not connected to a Remote Gateway")
            return

        sublime.status_message("PHPPilot: Syncing workspace from {}...".format(gw.spec.uri))

        def _worker():
            try:
                stats = gw.sync_workspace()
                sublime.set_timeout(
                    lambda: sublime.status_message(
                        "PHPPilot Remote Sync complete: {} updated, {} unchanged ({} total)".format(
                            stats.get("synced", 0),
                            stats.get("unchanged", 0),
                            stats.get("total", 0),
                        )
                    ),
                    0,
                )
            except Exception as e:
                sublime.set_timeout(
                    lambda err=str(e): sublime.status_message("PHPPilot Remote Sync failed: {}".format(err)),
                    0,
                )

        threading.Thread(target=_worker, daemon=True).start()


class ClaudeRemoteOpenFileCommand(sublime_plugin.WindowCommand):
    """Fuzzy-find and open a file directly from the remote server."""

    def run(self) -> None:
        gw = remote_bridge.get_gateway_for_window(self.window)
        if not gw or not gw.is_connected():
            sublime.status_message("PHPPilot: Connect to a Remote Gateway first")
            return

        def _worker():
            try:
                files = gw.list_remote_files(max_files=10000)
            except Exception as e:
                sublime.set_timeout(
                    lambda err=str(e): sublime.status_message("PHPPilot Remote file list failed: {}".format(err)),
                    0,
                )
                return

            if not files:
                sublime.set_timeout(
                    lambda: sublime.status_message("PHPPilot: No files found in {}".format(gw.spec.remote_path)),
                    0,
                )
                return

            panel_items = [
                [f.get("path", ""), "{} bytes · {}".format(f.get("size", 0), gw.spec.ssh_destination)]
                for f in files
            ]

            def _on_select(idx: int) -> None:
                if idx < 0 or idx >= len(files):
                    return
                rel = files[idx].get("path", "")
                pulled = gw.pull_file(rel)
                if pulled.get("ok") and pulled.get("local_path"):
                    self.window.open_file(pulled["local_path"])

            sublime.set_timeout(lambda: self.window.show_quick_panel(panel_items, _on_select), 0)

        threading.Thread(target=_worker, daemon=True).start()


class ClaudeRemoteSearchCommand(sublime_plugin.WindowCommand):
    """Search the remote codebase using remote ripgrep / regex and open matching lines."""

    def run(self, query: Optional[str] = None) -> None:
        gw = remote_bridge.get_gateway_for_window(self.window)
        if not gw or not gw.is_connected():
            sublime.status_message("PHPPilot: Connect to a Remote Gateway first")
            return

        if query:
            self._execute_search(gw, query)
            return

        self.window.show_input_panel(
            "Remote Codebase Search ({}):".format(gw.spec.ssh_destination),
            "",
            lambda q: self._execute_search(gw, q) if (q or "").strip() else None,
            None,
            None,
        )

    def _execute_search(self, gw: remote_bridge.RemoteGatewaySession, query: str) -> None:
        sublime.status_message("PHPPilot: Searching remote codebase for {!r}...".format(query))

        def _worker():
            try:
                matches = gw.search_text(query, max_results=200)
            except Exception as e:
                sublime.set_timeout(
                    lambda err=str(e): sublime.status_message("PHPPilot Remote search failed: {}".format(err)),
                    0,
                )
                return

            if not matches:
                sublime.set_timeout(
                    lambda: sublime.status_message("PHPPilot: No remote matches for {!r}".format(query)),
                    0,
                )
                return

            items = [
                [
                    "{}:{}:{}".format(m.get("path", ""), m.get("line", 1), m.get("column", 1)),
                    (m.get("text") or "").strip()[:140],
                ]
                for m in matches
            ]

            def _on_pick(idx: int) -> None:
                if idx < 0 or idx >= len(matches):
                    return
                chosen = matches[idx]
                rel = chosen.get("path", "")
                pulled = gw.pull_file(rel)
                local_path = pulled.get("local_path") or chosen.get("local_path")
                if local_path:
                    target = "{}:{}:{}".format(
                        local_path,
                        int(chosen.get("line") or 1),
                        int(chosen.get("column") or 1),
                    )
                    self.window.open_file(target, sublime.ENCODED_POSITION)

            sublime.set_timeout(lambda: self.window.show_quick_panel(items, _on_pick), 0)

        threading.Thread(target=_worker, daemon=True).start()


class ClaudeRemoteForwardPortCommand(sublime_plugin.WindowCommand):
    """Add an SSH local/reverse port forward (e.g. 8000:127.0.0.1:8000) to the active Remote Gateway."""

    def run(self, forward_spec: Optional[str] = None) -> None:
        gw = remote_bridge.get_gateway_for_window(self.window)
        if not gw:
            sublime.status_message("PHPPilot: Connect to a Remote Gateway first")
            return

        if forward_spec:
            self._apply_forward(gw, forward_spec)
            return

        self.window.show_input_panel(
            "SSH Port Forward (e.g. 8000:127.0.0.1:8000 or -R 9003:127.0.0.1:9003):",
            "8000:127.0.0.1:8000",
            lambda val: self._apply_forward(gw, val) if (val or "").strip() else None,
            None,
            None,
        )

    def _apply_forward(self, gw: remote_bridge.RemoteGatewaySession, forward_spec: str) -> None:
        spec = gw.spec
        clean = forward_spec.strip()
        if clean not in spec.port_forwards:
            spec.port_forwards.append(clean)
        connect_window_to_remote(self.window, spec)


class ClaudeRemoteStatusCommand(sublime_plugin.WindowCommand):
    """Show connection diagnostics, remote PHP/framework capabilities, and active tunnels."""

    def run(self) -> None:
        gw = remote_bridge.get_gateway_for_window(self.window)
        if not gw or not gw.is_connected():
            sublime.status_message("PHPPilot: No active Remote Gateway connection")
            return

        info = gw.server_info or {}
        tools = [
            name for name, key in (
                ("ripgrep", "has_rg"),
                ("git", "has_git"),
                ("composer", "has_composer"),
                ("Pint", "has_pint"),
                ("PHP-CS-Fixer", "has_php_cs_fixer"),
                ("PHPStan", "has_phpstan"),
                ("Psalm", "has_psalm"),
                ("Pest", "has_pest"),
                ("PHPUnit", "has_phpunit"),
                ("Codeception", "has_codecept"),
            )
            if info.get(key)
        ]
        tunnels = []
        if gw.spec.forward_xdebug:
            tunnels.append("-R {p}:127.0.0.1:{p} (Xdebug)".format(p=gw.spec.xdebug_port))
        tunnels.extend(gw.spec.port_forwards)

        items = [
            ["Remote URI", gw.spec.uri],
            ["Remote Host & OS", "{} ({}, Python {})".format(
                info.get("hostname") or gw.spec.host,
                info.get("platform") or "linux",
                info.get("python_version") or "3.x",
            )],
            ["Framework & PHP", "{} · PHP {}".format(
                (info.get("framework") or "php").capitalize(),
                info.get("php_version") or "unknown",
            )],
            ["Local Mirror Workspace", gw.local_root],
            ["Remote Toolchain", ", ".join(tools) if tools else "standard PHP"],
            ["Active SSH Tunnels", ", ".join(tunnels) if tunnels else "none"],
            ["Tracked Synced Files", "{} files in hash index".format(len(gw.file_hashes))],
        ]
        self.window.show_quick_panel(items, lambda _idx: None)


class ClaudeRemoteGatewayListener(sublime_plugin.EventListener):
    """Automatically pushes saved files to the remote host and refreshes externally changed files."""

    def on_post_save_async(self, view: sublime.View) -> None:
        if not view or view.is_scratch() or view.settings().get(OUTPUT_VIEW_SETTING):
            return
        file_path = view.file_name()
        if not file_path or os.path.basename(file_path) == ".phppilot-remote.json":
            return
        gw = remote_bridge.get_gateway_for_path(file_path)
        if not gw or not gw.is_connected():
            return
        try:
            content = view.substr(sublime.Region(0, view.size()))
            res = gw.push_file(file_path, content=content)
            rel = gw.to_rel_path(file_path)
            if res.get("ok"):
                if not res.get("unchanged"):
                    sublime.status_message("🌐 PHPPilot synced -> {}:{}".format(gw.spec.ssh_destination, rel))
            else:
                sublime.status_message(
                    "⚠️ PHPPilot remote push failed for {}: {}".format(rel, res.get("error", "unknown error"))
                )
        except Exception as e:
            sublime.status_message("⚠️ PHPPilot remote push error: {}".format(e))

    def on_activated_async(self, view: sublime.View) -> None:
        if not view or view.is_scratch() or view.settings().get(OUTPUT_VIEW_SETTING):
            return
        window = view.window()
        if window:
            self._maybe_auto_reconnect_window(window)

        file_path = view.file_name()
        if not file_path:
            return
        gw = remote_bridge.get_gateway_for_path(file_path)
        if not gw or not gw.is_connected():
            view.erase_status(_REMOTE_STATUS_KEY)
            return

        view.set_status(_REMOTE_STATUS_KEY, _format_gateway_badge(gw))
        if view.is_dirty():
            return
        try:
            refreshed = gw.refresh_if_remote_changed(file_path)
            if refreshed.get("changed"):
                rel = refreshed.get("path", "")
                sublime.set_timeout(lambda: view.run_command("revert"), 0)
                sublime.status_message("🌐 PHPPilot pulled remote update for {}".format(rel))
        except Exception:
            pass

    def _maybe_auto_reconnect_window(self, window: sublime.Window) -> None:
        if remote_bridge.get_gateway_for_window(window):
            return
        wid = window.id()
        if wid in _AUTO_RECONNECTING:
            return
        for folder in window.folders() or []:
            marker = os.path.join(folder, ".phppilot-remote.json")
            if os.path.isfile(marker):
                try:
                    with open(marker, "r", encoding="utf-8") as mf:
                        meta = json.load(mf)
                    spec_dict = meta.get("spec")
                    if spec_dict:
                        _AUTO_RECONNECTING.add(wid)
                        spec_dict["local_mirror_root"] = folder
                        connect_window_to_remote(
                            window,
                            spec_dict,
                            on_complete=lambda *_a: _AUTO_RECONNECTING.discard(wid),
                        )
                        return
                except Exception:
                    _AUTO_RECONNECTING.discard(wid)
