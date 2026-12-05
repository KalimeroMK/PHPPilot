"""Run the project's own PHP quality tools and report what they say.

The model writes PHP and never learns that Pint would reformat it or that
PHPStan rejects it at the configured level. LSP diagnostics come from
intelephense and do not know about Larastan rules, so this is a separate
signal. Parsing is split from execution so it is testable without a process.
"""
import json
import os
import shlex
import subprocess

DEFAULT_TIMEOUT = 120


# A GUI app launched from the Dock inherits a minimal PATH (/usr/bin:/bin:...),
# so `php` installed by Homebrew or asdf is simply not found. Same binary, same
# machine, works from a terminal — a confusing failure worth pre-empting.
_EXTRA_PATH = (
    "/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin",
    "/usr/local/sbin", os.path.expanduser("~/.composer/vendor/bin"),
    os.path.expanduser("~/.config/composer/vendor/bin"),
)


def _env_with_path():
    env = dict(os.environ)
    parts = env.get("PATH", "").split(os.pathsep)
    for extra in _EXTRA_PATH:
        if extra and extra not in parts and os.path.isdir(extra):
            parts.append(extra)
    env["PATH"] = os.pathsep.join(p for p in parts if p)
    return env


def _default_run(root, argv, timeout):
    try:
        p = subprocess.Popen(argv, cwd=root, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True,
                             env=_env_with_path())
        out, err = p.communicate(timeout=timeout)
        return p.returncode, out, err
    except subprocess.TimeoutExpired:
        p.kill()
        return 124, "", "timed out after {}s".format(timeout)
    except OSError as e:
        return 127, "", str(e)


def _resolve_runner(root, runner):
    if runner is not None:
        return runner
    from . import remote_bridge
    return remote_bridge.get_runner_for_root(root, _default_run)


def remote_has_tool(root, name):
    """Return True when `root` belongs to an active Remote Gateway whose server has `name`."""
    try:
        from . import remote_bridge
        gw = remote_bridge.get_gateway_for_path(root)
        if gw and gw.is_connected():
            key = "has_" + name.replace("-", "_")
            return bool((gw.server_info or {}).get(key))
    except Exception:
        pass
    return False


def _map_remote_findings(root, items):
    """Map remote server absolute paths in tool JSON output back to local mirror paths."""
    if not items or not root:
        return items
    try:
        from . import remote_bridge
        gw = remote_bridge.get_gateway_for_path(root)
        if not gw:
            return items
        remote_prefix = gw.spec.remote_path.rstrip("/")
        for entry in items:
            if not isinstance(entry, dict):
                continue
            fpath = entry.get("file") or ""
            if fpath and (fpath == remote_prefix or fpath.startswith(remote_prefix + "/")):
                entry["file"] = gw.to_local_path(fpath)
    except Exception:
        pass
    return items


def tool_path(root, name, exists=os.path.exists):
    """The project's own binary, else the bare name to try on PATH."""
    local = os.path.join(root, "vendor", "bin", name)
    if exists(local):
        return local
    if remote_has_tool(root, name):
        return "./vendor/bin/" + name
    return name


def has_config(root, names, exists=os.path.exists):
    for n in names:
        if exists(os.path.join(root, n)):
            return os.path.join(root, n)
    return None


def _rel(root, path):
    """Path as the tool should see it — relative paths are already correct.

    os.path.relpath resolves a relative input against the *current* directory,
    which turns "app/X.php" into a ../../.. chain the tool cannot open.
    """
    if not os.path.isabs(path):
        return path
    try:
        return os.path.relpath(path, root)
    except ValueError:
        return path


def _json_payload(text):
    """The JSON body of a tool's output, ignoring banners around it.

    PHPStan prints "Note: Using configuration file ..." before the JSON and a
    warning block after it, so json.loads on the whole stream always fails.
    (laravel_artisan has the same helper; these two modules stay independent so
    either can be missing without breaking the other.)
    """
    text = (text or "").strip()
    if not text:
        return None
    candidates = [(text.find(o), o, c) for o, c in (("[", "]"), ("{", "}"))
                  if text.find(o) >= 0]
    for _pos, opener, closer in sorted(candidates):
        start = text.find(opener)
        end = text.rfind(closer)
        if end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    return None


def parse_pint(out):
    """Files Pint would change, from its JSON report."""
    payload = _json_payload(out)
    if not isinstance(payload, dict):
        return []
    files = []
    for f in payload.get("files", []):
        if not isinstance(f, dict):
            if f:
                files.append({"file": f, "fixers": []})
            continue
        # real Pint emits {"path": ..., "fixers": [...]}; older/other builds
        # have been seen with name/appliedFixers, so accept both
        name = f.get("path") or f.get("name")
        if name:
            files.append({"file": name,
                          "fixers": f.get("fixers") or f.get("appliedFixers") or []})
    return files


def pint(root, paths=None, command=None, timeout=DEFAULT_TIMEOUT, runner=None,
         exists=os.path.exists, fix=False):
    """What Pint would reformat. `fix=True` actually rewrites the files."""
    runner = _resolve_runner(root, runner)
    argv = shlex.split(command) if command else [tool_path(root, "pint", exists)]
    if not fix:
        argv.append("--test")
    argv += ["--format=json"]
    argv += [_rel(root, p) for p in (paths or [])]
    code, out, err = runner(root, argv, timeout)
    if code == 127:
        return None, (err or "pint not found").strip()
    found = _map_remote_findings(root, parse_pint(out))
    # a failed run that printed no JSON must not read as "nothing to fix"
    if not found and code not in (0, 1):
        return None, (err or out or "pint failed").strip()
    return found, ""


def parse_phpstan(out):
    """Errors from PHPStan's JSON output, flattened to one list."""
    payload = _json_payload(out)
    if not isinstance(payload, dict):
        return []
    errors = []
    files = payload.get("files") or {}
    for path, body in files.items():
        for m in body.get("messages", []):
            errors.append({"file": path, "line": m.get("line"),
                           "message": m.get("message", ""),
                           "identifier": m.get("identifier", "")})
    for m in payload.get("errors", []) or []:
        if isinstance(m, str):
            errors.append({"file": "", "line": None, "message": m, "identifier": ""})
    return errors


def phpstan(root, paths=None, command=None, timeout=DEFAULT_TIMEOUT, runner=None,
            exists=os.path.exists, level=None, memory_limit="512M"):
    """PHPStan/Larastan findings for the given paths."""
    runner = _resolve_runner(root, runner)
    argv = shlex.split(command) if command else [tool_path(root, "phpstan", exists)]
    argv += ["analyse", "--error-format=json", "--no-progress"]
    if memory_limit:
        argv += ["--memory-limit", str(memory_limit)]
    if level is not None:
        argv += ["--level", str(level)]
    argv += [_rel(root, p) for p in (paths or [])]
    code, out, err = runner(root, argv, timeout)
    if code == 127:
        return None, (err or "phpstan not found").strip()
    parsed = _map_remote_findings(root, parse_phpstan(out))
    if not parsed and code not in (0, 1):
        return None, (err or out or "phpstan failed").strip()
    return parsed, ""


def php_cs_fixer(root, paths=None, command=None, timeout=DEFAULT_TIMEOUT, runner=None,
                 exists=os.path.exists, fix=False):
    """What PHP-CS-Fixer (standard in Symfony/Yii) would reformat."""
    runner = _resolve_runner(root, runner)
    argv = shlex.split(command) if command else [tool_path(root, "php-cs-fixer", exists)]
    argv.append("fix")
    if not fix:
        argv.append("--dry-run")
    argv += ["--format=json", "--using-cache=no"]
    argv += [_rel(root, p) for p in (paths or [])]
    code, out, err = runner(root, argv, timeout)
    if code == 127:
        return None, (err or "php-cs-fixer not found").strip()
    found = _map_remote_findings(root, parse_pint(out))
    # php-cs-fixer exits 0 (clean) or 8 (needs fixing) in dry-run mode
    if not found and code not in (0, 8):
        return None, (err or out or "php-cs-fixer failed").strip()
    return found, ""


def parse_psalm(out):
    """Errors from Psalm's JSON output (`[{file_name, line_from, message, type, severity}]`)."""
    payload = _json_payload(out)
    if not isinstance(payload, list):
        return []
    errors = []
    for m in payload:
        if not isinstance(m, dict):
            continue
        if m.get("severity") and m.get("severity") != "error":
            continue
        errors.append({
            "file": m.get("file_name") or m.get("file_path") or "",
            "line": m.get("line_from"),
            "message": m.get("message", ""),
            "identifier": m.get("type", ""),
        })
    return errors


def psalm(root, paths=None, command=None, timeout=DEFAULT_TIMEOUT, runner=None,
          exists=os.path.exists):
    """Psalm static analysis findings for the given paths."""
    runner = _resolve_runner(root, runner)
    argv = shlex.split(command) if command else [tool_path(root, "psalm", exists)]
    argv += ["--output-format=json", "--no-progress"]
    argv += [_rel(root, p) for p in (paths or [])]
    code, out, err = runner(root, argv, timeout)
    if code == 127:
        return None, (err or "psalm not found").strip()
    parsed = _map_remote_findings(root, parse_psalm(out))
    if not parsed and code not in (0, 1, 2):
        return None, (err or out or "psalm failed").strip()
    return parsed, ""


def check(root, paths=None, settings=None, runner=None, exists=os.path.exists):
    """Run whichever tools the project actually configures.

    Returns {"pint": [...], "php_cs_fixer": [...], "phpstan": [...], "psalm": [...], "skipped": [...], "errors": [...]}.
    """
    settings = settings or {}
    result = {
        "pint": [],
        "php_cs_fixer": [],
        "phpstan": [],
        "psalm": [],
        "skipped": [],
        "errors": [],
    }

    has_pint = (
        has_config(root, ("pint.json", "pint.json.dist"), exists)
        or exists(os.path.join(root, "vendor", "bin", "pint"))
        or remote_has_tool(root, "pint")
    )
    has_fixer = has_config(root, (".php-cs-fixer.php", ".php-cs-fixer.dist.php"), exists)

    if settings.get("php_pint", True) and has_pint:
        found, err = pint(root, paths, settings.get("php_pint_command"),
                          settings.get("php_timeout", DEFAULT_TIMEOUT),
                          runner, exists)
        if found is None:
            result["errors"].append("pint: " + err)
        else:
            result["pint"] = found
    elif settings.get("php_cs_fixer", True) and has_fixer:
        found, err = php_cs_fixer(root, paths, settings.get("php_cs_fixer_command"),
                                  settings.get("php_timeout", DEFAULT_TIMEOUT),
                                  runner, exists)
        if found is None:
            result["errors"].append("php-cs-fixer: " + err)
        else:
            result["php_cs_fixer"] = found
    elif settings.get("php_pint", True):
        result["skipped"].append("pint (no pint.json)")

    has_phpstan = has_config(root, ("phpstan.neon", "phpstan.neon.dist", "phpstan.dist.neon"), exists)
    has_psalm = has_config(root, ("psalm.xml", "psalm.xml.dist"), exists)

    ran_sa = False
    if settings.get("php_phpstan", True) and has_phpstan:
        ran_sa = True
        found, err = phpstan(root, paths, settings.get("php_phpstan_command"),
                             settings.get("php_timeout", DEFAULT_TIMEOUT),
                             runner, exists, settings.get("php_phpstan_level"),
                             settings.get("php_phpstan_memory_limit", "512M"))
        if found is None:
            result["errors"].append("phpstan: " + err)
        else:
            result["phpstan"] = found

    if settings.get("php_psalm", True) and has_psalm:
        ran_sa = True
        found, err = psalm(root, paths, settings.get("php_psalm_command"),
                           settings.get("php_timeout", DEFAULT_TIMEOUT),
                           runner, exists)
        if found is None:
            result["errors"].append("psalm: " + err)
        else:
            result["psalm"] = found

    if not ran_sa and settings.get("php_phpstan", True):
        result["skipped"].append("phpstan (no phpstan.neon)")

    return result


def format_report(result, root="", limit=40):
    """Render a check() result for the prompt."""
    lines = []
    for style_key, label in (("pint", "pint"), ("php_cs_fixer", "php-cs-fixer")):
        style_files = result.get(style_key) or []
        if style_files:
            lines.append("[{}] {} file(s) need formatting:".format(label, len(style_files)))
            for f in style_files[:limit]:
                fixers = ", ".join(f.get("fixers") or [])
                lines.append("  {}{}".format(_rel(root, f["file"]) if root else f["file"],
                                             " — " + fixers if fixers else ""))
    for sa_key, label in (("phpstan", "phpstan"), ("psalm", "psalm")):
        errors = result.get(sa_key) or []
        if errors:
            lines.append("[{}] {} error(s):".format(label, len(errors)))
            for e in errors[:limit]:
                where = _rel(root, e["file"]) if root and e.get("file") else e.get("file", "")
                loc = "{}:{}".format(where, e["line"]) if e.get("line") else where
                ident = " [{}]".format(e["identifier"]) if e.get("identifier") else ""
                lines.append("  {} {}{}".format(loc, e["message"], ident))
            if len(errors) > limit:
                lines.append("  ... and {} more".format(len(errors) - limit))
    for note in result.get("errors") or []:
        lines.append("[tool error] " + note)
    if not lines:
        skipped = result.get("skipped") or []
        return "[php quality] clean" + (" (skipped: {})".format(", ".join(skipped))
                                        if skipped else "")
    return "\n".join(lines)
