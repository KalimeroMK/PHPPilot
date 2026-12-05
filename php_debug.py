"""Xdebug support, built on the Debugger package (daveleroy/sublime_debugger).

We do not implement DBGp. The Debugger package already speaks the Debug
Adapter Protocol and ships a PHP adapter that installs xdebug/vscode-php-debug,
so this module does the three things it cannot do for us:

1. notice that it (or node) is missing and offer to install it
2. write `debugger_configurations` into the .sublime-project, with the path
   mappings this project actually needs, which is where everyone loses an hour
3. hand the live stack, the variables in scope and `evaluate` to the model, so
   a question about a bug is answered from runtime state instead of a guess

Everything here degrades to a message when the package is absent. Nothing in
PHPPilot depends on it being installed.
"""
import os
import shutil
import threading

DEBUGGER_PACKAGE = "Debugger"
XDEBUG_DEFAULT_PORT = 9003

# Container path -> what the official images use as the document root.
SAIL_CONTAINER_ROOT = "/var/www/html"

# Keeps our generated entries apart from anything the user wrote by hand.
GENERATED_MARK = "phppilot"


# ── requirements ────────────────────────────────────────────────────────────

def is_debugger_installed(installed=None):
    if installed is None:
        from . import lsp_client
        installed = lsp_client.is_package_installed
    return bool(installed(DEBUGGER_PACKAGE))


# Where a GUI-launched editor often fails to see node even though a shell can.
NODE_FALLBACK_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "~/.nvm/current/bin")


def _is_executable(path):
    return os.path.isfile(path) and os.access(path, os.X_OK)


def node_available(which=None, is_executable=None):
    """The PHP adapter is a node program, so node has to be findable.

    `is_executable` is injectable along with `which`: checking the fallback
    directories against the real filesystem made this answer depend on the
    machine, and a CI runner with /usr/local/bin/node said yes to a test that
    had asked for a machine with no node at all.
    """
    which = which or shutil.which
    is_executable = is_executable or _is_executable
    if which("node"):
        return True
    return any(is_executable(os.path.join(os.path.expanduser(d), "node"))
               for d in NODE_FALLBACK_DIRS)


def missing_requirements(installed=None, which=None, is_executable=None):
    """What still has to be installed before a debug session can start."""
    missing = []
    if not is_debugger_installed(installed):
        missing.append("Debugger package")
    if not node_available(which, is_executable):
        missing.append("node (the PHP debug adapter runs on it)")
    return missing


# ── configuration generation ────────────────────────────────────────────────

def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _uses_sail(root, exists=os.path.exists):
    composer = os.path.join(root, "composer.json")
    return exists(composer) and "laravel/sail" in _read(composer)


def _has_compose_file(root, exists=os.path.exists):
    return any(exists(os.path.join(root, n)) for n in
               ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"))


def _test_runner(root, exists=os.path.exists):
    """(label, relative path) of the test runner this project actually has."""
    for label, rel in (("Pest", os.path.join("vendor", "bin", "pest")),
                       ("PHPUnit", os.path.join("vendor", "bin", "phpunit"))):
        if exists(os.path.join(root, rel)):
            return label, rel.replace(os.sep, "/")
    return None, None


def _console_script(framework, root, exists=os.path.exists):
    """(label, relative path) of the framework's CLI entry point."""
    candidates = {
        "laravel": ("artisan", "artisan"),
        "symfony": ("bin/console", "bin/console"),
        "yii2": ("yii", "yii"),
        "yii3": ("yii", "yii"),
    }
    entry = candidates.get(framework)
    if not entry:
        return None, None
    label, rel = entry
    if exists(os.path.join(root, rel.replace("/", os.sep))):
        return label, rel
    return None, None


def build_configurations(root, framework=None, exists=os.path.exists, port=XDEBUG_DEFAULT_PORT):
    """Debugger configurations for this project, plus anything the user must check.

    Returns (configurations, warnings). Only entries whose entry point exists
    on disk are generated, so the list matches the project rather than a
    template.
    """
    if framework is None:
        from . import php_frameworks
        framework = php_frameworks.detect_php_framework(root, exists)

    configs = []
    warnings = []

    listen = {
        "name": "Listen for Xdebug",
        "type": "php",
        "request": "launch",
        "port": port,
        GENERATED_MARK: True,
    }
    configs.append(listen)

    remote_path_mapping = None
    remote_xdebug_port = port
    try:
        from . import remote_bridge
        gw = remote_bridge.get_gateway_for_path(root)
        if gw:
            remote_path_mapping = gw.spec.remote_path
            remote_xdebug_port = int(gw.spec.xdebug_port or port)
        elif root and exists(os.path.join(root, ".phppilot-remote.json")):
            import json as _json
            raw_meta = _read(os.path.join(root, ".phppilot-remote.json"))
            meta_obj = _json.loads(raw_meta) if raw_meta else {}
            spec_obj = meta_obj.get("spec") or {}
            remote_path_mapping = spec_obj.get("remote_path")
            remote_xdebug_port = int(spec_obj.get("xdebug_port") or port)
    except Exception:
        remote_path_mapping = None

    if remote_path_mapping:
        configs.append({
            "name": "Listen for Xdebug (Remote SSH Bridge)",
            "type": "php",
            "request": "launch",
            "port": remote_xdebug_port,
            "pathMappings": {remote_path_mapping: "${workspaceFolder}"},
            GENERATED_MARK: True,
        })

    if _uses_sail(root, exists):
        configs.append({
            "name": "Listen for Xdebug (Sail)",
            "type": "php",
            "request": "launch",
            "port": port,
            "pathMappings": {SAIL_CONTAINER_ROOT: "${workspaceFolder}"},
            GENERATED_MARK: True,
        })
    elif _has_compose_file(root, exists):
        configs.append({
            "name": "Listen for Xdebug (Docker)",
            "type": "php",
            "request": "launch",
            "port": port,
            "pathMappings": {SAIL_CONTAINER_ROOT: "${workspaceFolder}"},
            GENERATED_MARK: True,
        })
        warnings.append(
            "Docker Compose found: check the pathMappings key of "
            "'Listen for Xdebug (Docker)' against your container's document root "
            "(guessed {}).".format(SAIL_CONTAINER_ROOT))

    configs.append({
        "name": "Debug current file",
        "type": "php",
        "request": "launch",
        "program": "${file}",
        "cwd": "${workspaceFolder}",
        "port": port,
        "runtimeArgs": ["-dxdebug.start_with_request=yes"],
        GENERATED_MARK: True,
    })

    console_label, console_rel = _console_script(framework, root, exists)
    if console_rel:
        configs.append({
            "name": "Debug {} command".format(console_label),
            "type": "php",
            "request": "launch",
            "program": "${workspaceFolder}/" + console_rel,
            # The Debugger package expands ${...} against Sublime's own
            # variables and raises on anything else, so no ${input:...} here.
            # Put the subcommand you want to debug in this list.
            "args": [],
            "cwd": "${workspaceFolder}",
            "port": port,
            "runtimeArgs": ["-dxdebug.start_with_request=yes"],
            GENERATED_MARK: True,
        })

    runner_label, runner_rel = _test_runner(root, exists)
    if runner_rel:
        configs.append({
            "name": "Debug {} (current file)".format(runner_label),
            "type": "php",
            "request": "launch",
            "program": "${workspaceFolder}/" + runner_rel,
            "args": ["${file}"],
            "cwd": "${workspaceFolder}",
            "port": port,
            "runtimeArgs": ["-dxdebug.start_with_request=yes"],
            GENERATED_MARK: True,
        })

    return configs, warnings


def merge_configurations(existing, generated):
    """Add our entries without touching anything the user wrote.

    A generated entry is replaced only if the entry with that name also carries
    our marker. An entry the user edited (marker removed or renamed) is left
    exactly as it is, and we do not add a second one under the same name.

    Returns (merged, added_names, kept_names).
    """
    existing = list(existing or [])
    by_name = {}
    for item in existing:
        if isinstance(item, dict) and item.get("name"):
            by_name[item["name"]] = item

    merged = list(existing)
    added, kept = [], []
    for config in generated:
        name = config.get("name")
        current = by_name.get(name)
        if current is None:
            merged.append(config)
            added.append(name)
        elif current.get(GENERATED_MARK):
            merged[merged.index(current)] = config
            kept.append(name)
        else:
            kept.append(name)
    return merged, added, kept


def apply_configurations(window, root=None, exists=os.path.exists):
    """Write the generated configurations into the window's project data.

    Returns a dict describing what happened; it never raises for a missing
    project file, because set_project_data creates one.
    """
    folders = list(window.folders())
    root = root or (folders[0] if folders else None)
    if not root:
        return {"error": "Open a project folder first."}

    configs, warnings = build_configurations(root, exists=exists)
    data = window.project_data() or {}
    merged, added, kept = merge_configurations(data.get("debugger_configurations"), configs)
    data["debugger_configurations"] = merged
    window.set_project_data(data)
    return {"added": added, "kept": kept, "warnings": warnings, "total": len(merged)}


# ── live session ────────────────────────────────────────────────────────────

def _debugger_module():
    """The Debugger package's debugger module, or None when it is not installed."""
    import importlib
    try:
        return importlib.import_module("Debugger.modules.debugger")
    except Exception:
        return None


def _core_module():
    import importlib
    try:
        return importlib.import_module("Debugger.modules.core")
    except Exception:
        return None


def active_session(window, debugger_module=None):
    """The session the Debugger package is showing for this window, or None."""
    mod = debugger_module or _debugger_module()
    if mod is None:
        return None
    try:
        debugger = mod.Debugger.get(window)
    except Exception:
        return None
    if debugger is None:
        return None
    session = getattr(debugger, "session", None)
    if session is not None:
        return session
    sessions = getattr(debugger, "sessions", None) or []
    return sessions[0] if sessions else None


def _frame_location(frame):
    source = getattr(frame, "source", None)
    path = getattr(source, "path", None) or getattr(source, "name", None) or "?"
    return "{}:{}".format(path, getattr(frame, "line", "?"))


def _cached_frames(thread):
    """Stack frames the Debugger package already fetched, or None.

    Thread.children() returns a future and caches it; the callstack panel fills
    it the moment execution stops, so by the time anyone asks it is usually
    there. We never block waiting for it.
    """
    future = getattr(thread, "_children", None)
    if future is None:
        return None
    try:
        if not future.done():
            return None
        return future.result()
    except Exception:
        return None


def status(window, debugger_module=None):
    """Where the debugger is right now. Reads cached state only."""
    if not is_debugger_installed():
        return {"installed": False,
                "summary": "The Debugger package is not installed. "
                           "Run 'PHPPilot: Set Up PHP Debugging (Xdebug)'."}

    session = active_session(window, debugger_module)
    if session is None:
        return {"installed": True, "running": False,
                "summary": "No debug session. Start one with 'Debugger: Start'."}

    paused = bool(getattr(session, "is_paused", False))
    thread = getattr(session, "selected_thread", None)
    threads = list(getattr(session, "threads", None) or [])
    if thread is None and threads:
        thread = threads[0]

    out = {
        "installed": True,
        "running": True,
        "paused": paused,
        "threads": len(threads),
    }
    if not paused:
        out["summary"] = "Session running, not paused."
        return out

    out["stopped_reason"] = getattr(thread, "stopped_reason", "") if thread else ""
    frame = getattr(session, "selected_frame", None)
    frames = _cached_frames(thread) if thread else None
    if frame is None and frames:
        frame = frames[0]
    if frame is not None:
        out["frame"] = _frame_location(frame)
        out["function"] = getattr(frame, "name", "")
    out["summary"] = "Paused{} at {}".format(
        " ({})".format(out["stopped_reason"]) if out["stopped_reason"] else "",
        out.get("frame", "an unknown location"))
    return out


def stack(window, limit=20, debugger_module=None):
    """The call stack at the current stop."""
    session = active_session(window, debugger_module)
    if session is None:
        return {"error": "No debug session."}
    if not getattr(session, "is_paused", False):
        return {"error": "The session is running; it has no stack until it stops."}

    thread = getattr(session, "selected_thread", None) or \
        (list(getattr(session, "threads", None) or []) or [None])[0]
    if thread is None:
        return {"error": "No stopped thread."}

    frames = _cached_frames(thread)
    if frames is None:
        return {"error": "The stack is still being fetched. Ask again in a moment."}

    lines = []
    for i, frame in enumerate(frames[:limit]):
        lines.append("  #{} {}  {}".format(i, getattr(frame, "name", "?"), _frame_location(frame)))
    return {"frames": len(frames), "summary": "\n".join(lines) or "  (empty stack)"}


def scopes(window, debugger_module=None):
    """The variable scopes at the selected frame, with the values already loaded."""
    session = active_session(window, debugger_module)
    if session is None:
        return {"error": "No debug session."}
    if not getattr(session, "is_paused", False):
        return {"error": "The session is running; variables are only readable at a stop."}

    variables = list(getattr(session, "variables", None) or [])
    if not variables:
        return {"error": "No scopes loaded yet. Ask again in a moment."}

    lines = []
    for scope in variables:
        name = getattr(scope, "name", "?")
        value = getattr(scope, "value", None)
        lines.append("{}{}".format(name, ": {}".format(value) if value else ""))
    return {
        "scopes": [getattr(s, "name", "?") for s in variables],
        "summary": "\n".join(lines),
        "note": "Use evaluate to read a specific variable, e.g. evaluate $order->total",
    }


def _async_box(core, coro_factory, on_missing_core="The Debugger package is not installed."):
    """Run a coroutine on the Debugger package's loop; report through a box.

    The caller waits on the event off the main thread, because the Debugger
    package drives its event loop on the main one and blocking it here would
    deadlock the very response we are waiting for.
    """
    box = {"value": None, "error": None}
    event = threading.Event()

    if core is None:
        box["error"] = on_missing_core
        event.set()
        return box, event

    async def run():
        try:
            box["value"] = await coro_factory()
        except Exception as e:
            box["error"] = str(e)
        finally:
            event.set()

    try:
        core.run(run())
    except Exception as e:
        box["error"] = str(e)
        event.set()
    return box, event


def _paused_session(window, debugger_module, action):
    """(session, error). Reads of runtime state only make sense at a stop."""
    session = active_session(window, debugger_module)
    if session is None:
        return None, "No debug session."
    if not getattr(session, "is_paused", False):
        return None, "The session is running; {} only works at a stop.".format(action)
    return session, None


def variables_async(window, scope_name="Locals", debugger_module=None, core_module=None):
    """Expand one scope into name/value pairs.

    `scopes` can only list what is already loaded, which is the scope names.
    The values live behind an async children() call, so this is the one that
    actually answers "what are the locals here".
    """
    session, error = _paused_session(window, debugger_module, "reading variables")
    if error:
        box = {"value": None, "error": error}
        event = threading.Event()
        event.set()
        return box, event

    wanted = (scope_name or "Locals").lower()
    scopes_loaded = list(getattr(session, "variables", None) or [])
    match = None
    for scope in scopes_loaded:
        if getattr(scope, "name", "").lower() == wanted:
            match = scope
            break
    if match is None:
        box = {"value": None, "error": "No scope named {!r}. Loaded: {}".format(
            scope_name, ", ".join(getattr(s, "name", "?") for s in scopes_loaded) or "none")}
        event = threading.Event()
        event.set()
        return box, event

    async def read():
        children = await match.children()
        rows = []
        for child in children:
            rows.append({"name": getattr(child, "name", "?"),
                         "value": getattr(child, "value", None)})
        return {
            "scope": getattr(match, "name", scope_name),
            "count": len(rows),
            "variables": rows,
            "summary": "\n".join("  {} = {}".format(r["name"], r["value"]) for r in rows)
                       or "  (empty)",
        }

    return _async_box(core_module or _core_module(), read)


def evaluate_async(window, expression, debugger_module=None, core_module=None, context="repl"):
    """Start an evaluate in the paused frame.

    Returns (box, event). The caller waits on the event off the main thread,
    because the Debugger package drives its event loop on the main one and
    blocking it here would deadlock the very response we are waiting for.
    """
    session, error = _paused_session(window, debugger_module, "evaluate")
    if error:
        box = {"value": None, "error": error}
        event = threading.Event()
        event.set()
        return box, event

    async def run():
        response = await session.evaluate_expression(expression, context)
        return {
            "expression": expression,
            "result": getattr(response, "result", None),
            "type": getattr(response, "type", None),
        }

    return _async_box(core_module or _core_module(), run)
