"""Developer workflow commands: Fix Error at Cursor and Generate PHP Test."""
import json
import os
import threading

import sublime
import sublime_plugin

from .constants import OUTPUT_VIEW_SETTING
from .core import create_session, get_active_session

_SEVERITY_RANK = {
    "error": 0,
    "warning": 1,
    "information": 2,
    "info": 2,
    "hint": 3,
    "unknown": 4,
}


def select_diagnostic_near_line(diagnostics_list, cursor_line_0based):
    """Pick the best diagnostic on `cursor_line_0based`, else the nearest one in the file."""
    if not diagnostics_list:
        return None
    ranked = sorted(
        diagnostics_list,
        key=lambda d: (
            0 if int(d.get("line", 0)) == cursor_line_0based else 1,
            abs(int(d.get("line", 0)) - cursor_line_0based),
            _SEVERITY_RANK.get(str(d.get("severity", "unknown")).lower(), 4),
        ),
    )
    return ranked[0]


def build_fix_error_prompt(
    file_path,
    file_content,
    cursor_line_0based,
    diagnostics_list=None,
    phpstan_errors=None,
):
    """Build a surgical root-cause fix prompt from LSP diagnostics or PHPStan output."""
    diag = select_diagnostic_near_line(diagnostics_list or [], cursor_line_0based)
    target_line = None
    summary = ""

    if diag is not None:
        target_line = int(diag.get("line", cursor_line_0based)) + 1
        src = diag.get("source") or "lsp"
        sev = diag.get("severity") or "error"
        summary = "[{}:{}] {}".format(src, sev, diag.get("message", ""))
    elif phpstan_errors:
        cursor_1based = cursor_line_0based + 1
        ranked_ps = sorted(
            phpstan_errors,
            key=lambda e: abs(int(e.get("line") or cursor_1based) - cursor_1based),
        )
        best = ranked_ps[0]
        target_line = int(best.get("line") or cursor_1based)
        ident = " ({})".format(best["identifier"]) if best.get("identifier") else ""
        summary = "[phpstan] {}{}".format(best.get("message", ""), ident)
    else:
        return None

    lines = (file_content or "").splitlines()
    start_idx = max(1, target_line - 15)
    end_idx = min(len(lines), target_line + 15) if lines else 1
    snippet_lines = []
    for idx in range(start_idx, end_idx + 1):
        text_line = lines[idx - 1] if idx - 1 < len(lines) else ""
        marker = ">" if idx == target_line else " "
        snippet_lines.append("{:4d}{} | {}".format(idx, marker, text_line))

    prompt = (
        "Fix the error in `{path}:{line}`:\n"
        "{summary}\n\n"
        "Code around line {line}:\n"
        "```\n{snippet}\n```\n\n"
        "Apply the minimal root-cause fix directly to `{path}` and verify no new errors are introduced."
    ).format(
        path=file_path,
        line=target_line,
        summary=summary,
        snippet="\n".join(snippet_lines),
    )

    return {
        "line": target_line,
        "summary": summary,
        "prompt": prompt,
    }


def plan_php_test_for_file(project_root, file_path):
    """Determine Pest/PHPUnit runner, target test path, run command, and prompt for a PHP class."""
    deps = {}
    composer_path = os.path.join(project_root, "composer.json")
    if os.path.isfile(composer_path):
        try:
            with open(composer_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            deps.update(data.get("require") or {})
            deps.update(data.get("require-dev") or {})
        except Exception:
            pass

    has_pest = (
        "pestphp/pest" in deps
        or os.path.isfile(os.path.join(project_root, "tests", "Pest.php"))
    )
    if has_pest:
        runner = "pest"
        if os.path.exists(os.path.join(project_root, "vendor", "bin", "pest")):
            bin_cmd = "./vendor/bin/pest"
        elif os.path.exists(os.path.join(project_root, "artisan")):
            bin_cmd = "php artisan test"
        else:
            bin_cmd = "pest"
    else:
        runner = "phpunit"
        if os.path.exists(os.path.join(project_root, "vendor", "bin", "phpunit")):
            bin_cmd = "./vendor/bin/phpunit"
        elif os.path.exists(os.path.join(project_root, "artisan")):
            bin_cmd = "php artisan test"
        else:
            bin_cmd = "phpunit"

    rel_path = os.path.relpath(file_path, project_root).replace("\\", "/")
    stem = rel_path[:-4] if rel_path.endswith(".php") else rel_path
    parts = [p for p in stem.split("/") if p]
    class_name = parts[-1] if parts else "Target"

    feature_markers = {
        "Controllers", "Http", "Requests", "Middleware",
        "Livewire", "Console", "Commands", "Broadcasting",
    }
    is_feature = (
        any(seg in feature_markers for seg in parts)
        or class_name.endswith(("Controller", "Request", "Middleware", "Command"))
    )
    suite = "Feature" if is_feature else "Unit"

    if parts and parts[0] in ("app", "src"):
        sub_parts = parts[1:]
    else:
        sub_parts = parts

    if len(parts) >= 2 and parts[0] == "Modules" and os.path.isdir(
        os.path.join(project_root, "Modules", parts[1], "Tests")
    ):
        mod_sub = parts[2:] if len(parts) > 2 else [class_name]
        test_rel = "Modules/{}/Tests/{}/{}Test.php".format(parts[1], suite, "/".join(mod_sub))
    else:
        test_rel = "tests/{}/{}Test.php".format(suite, "/".join(sub_parts))

    test_abs = os.path.join(project_root, test_rel)
    run_command = "{} {}".format(bin_cmd, test_rel)
    runner_label = "Pest" if runner == "pest" else "PHPUnit"
    exists_note = (
        "The test file `{}` already exists — extend it cleanly without breaking existing cases."
        if os.path.isfile(test_abs)
        else "Create the test file at `{}`."
    ).format(test_rel)

    extra_model_note = ""
    if "Models" in parts and os.path.isfile(file_path):
        try:
            from . import framework_nav
            info = framework_nav.model_summary(file_path)
            table = framework_nav.table_name_for(info)
            cols = framework_nav.table_columns(project_root, table) if table else []
            if cols:
                col_names = ", ".join(c.get("name", "") for c in cols[:25] if c.get("name"))
                extra_model_note = "\nDatabase columns for `{}`: {}\n".format(table, col_names)
        except Exception:
            pass

    prompt = (
        "Write comprehensive {runner_label} ({suite}) tests for `{source_rel}`.\n"
        "{exists_note}{extra_model_note}\n"
        "Cover:\n"
        "1. Core happy-path behavior of public methods.\n"
        "2. Edge cases, validation/error paths, and boundary inputs.\n"
        "3. Run `{run_command}` afterwards and fix any test issues until green."
    ).format(
        runner_label=runner_label,
        suite=suite,
        source_rel=rel_path,
        exists_note=exists_note,
        extra_model_note=extra_model_note,
        run_command=run_command,
    )

    return {
        "runner": runner,
        "suite": suite,
        "source_rel": rel_path,
        "test_rel": test_rel,
        "test_path": test_abs,
        "run_command": run_command,
        "prompt": prompt,
    }


def _dispatch_to_session(window, prompt, display_prompt, context_items=None):
    session = get_active_session(window) or create_session(window)
    if not session:
        return
    for item in context_items or []:
        session.pending_context.append(item)
    session.output.show()
    if session.initialized:
        session.query(prompt, display_prompt=display_prompt)
    else:
        session._queued_prompts.append(prompt)


class ClaudeFixErrorAtCursorCommand(sublime_plugin.TextCommand):
    """Send the LSP or PHPStan error at/near the cursor to the active AI session for a surgical fix."""

    def is_enabled(self):
        s = self.view.settings()
        return not s.get(OUTPUT_VIEW_SETTING) and not s.get("claude_terminal")

    def is_visible(self):
        return self.is_enabled()

    def run(self, edit):
        window = self.view.window()
        file_path = self.view.file_name()
        if not window or not file_path:
            sublime.status_message("Save the file first to diagnose errors")
            return

        sel = self.view.sel()
        pt = sel[0].begin() if sel else 0
        row, _col = self.view.rowcol(pt)
        content = self.view.substr(sublime.Region(0, self.view.size()))

        diags = []
        try:
            from . import lsp_tools
            res = lsp_tools.diagnostics(window, file_path)
            diags = res.get("diagnostics") or []
        except Exception as e:
            print("[Claude] LSP diagnostics read error: {}".format(e))

        built = build_fix_error_prompt(file_path, content, row, diagnostics_list=diags)
        if built:
            display = "Fix error at {}:{} — {}".format(
                os.path.basename(file_path), built["line"], built["summary"][:60]
            )
            _dispatch_to_session(window, built["prompt"], display)
            return

        project_root = window.folders()[0] if window.folders() else None
        if not (project_root and file_path.endswith(".php")):
            sublime.status_message("No diagnostic found in {}".format(os.path.basename(file_path)))
            return

        sublime.status_message("Checking PHPStan for {}...".format(os.path.basename(file_path)))

        def worker():
            ps_errors = []
            try:
                from . import php_quality
                found, _err = php_quality.phpstan(project_root, [file_path])
                ps_errors = found or []
            except Exception as e:
                print("[Claude] PHPStan fallback error: {}".format(e))

            fallback = build_fix_error_prompt(
                file_path, content, row, diagnostics_list=[], phpstan_errors=ps_errors
            )
            if not fallback:
                sublime.set_timeout(
                    lambda: sublime.status_message(
                        "No LSP or PHPStan error found in {}".format(os.path.basename(file_path))
                    ),
                    0,
                )
                return

            display = "Fix error at {}:{} — {}".format(
                os.path.basename(file_path), fallback["line"], fallback["summary"][:60]
            )
            sublime.set_timeout(
                lambda: _dispatch_to_session(window, fallback["prompt"], display), 0
            )

        threading.Thread(target=worker, daemon=True).start()


class ClaudeGeneratePhpTestCommand(sublime_plugin.WindowCommand):
    """Generate and run a Pest or PHPUnit test for the active PHP file."""

    def is_enabled(self):
        view = self.window.active_view()
        if not view or view.settings().get(OUTPUT_VIEW_SETTING) or view.settings().get("claude_terminal"):
            return False
        fname = view.file_name() or ""
        return bool(fname and fname.endswith(".php"))

    def is_visible(self):
        return self.is_enabled()

    def run(self):
        from .session_core import ContextItem

        view = self.window.active_view()
        file_path = view.file_name() if view else None
        if not file_path or not file_path.endswith(".php"):
            sublime.status_message("Open a .php file to generate tests")
            return

        project_root = self.window.folders()[0] if self.window.folders() else os.path.dirname(file_path)
        content = view.substr(sublime.Region(0, view.size()))
        plan = plan_php_test_for_file(project_root, file_path)

        ctx = ContextItem(
            kind="file",
            name=plan["source_rel"],
            content="File: {}\n```php\n{}\n```".format(plan["source_rel"], content),
        )
        display = "Generate {} test → {}".format(
            "Pest" if plan["runner"] == "pest" else "PHPUnit", plan["test_rel"]
        )
        _dispatch_to_session(self.window, plan["prompt"], display, context_items=[ctx])


_LAST_PHP_TEST_CMD = {}
_SKIP_TEST_WALK = {"vendor", "node_modules", ".git", "var", "storage", "runtime"}


def _is_php_test_file(file_path):
    base = os.path.basename(file_path or "")
    return base.endswith(("Test.php", "Cest.php"))


def resolve_test_counterpart(project_root, file_path):
    """Resolve two-way jump between a PHP source class and its Pest/PHPUnit/Codeception test."""
    from . import framework_nav

    rel = os.path.relpath(file_path, project_root).replace("\\", "/")
    base = os.path.basename(rel)

    if _is_php_test_file(file_path):
        stem = base[:-8] if base.endswith("Test.php") else base[:-8]
        parts = [p for p in rel[:-4].split("/") if p]
        if parts and parts[0].lower() == "tests":
            parts = parts[1:]
        if parts and parts[0].lower() in ("unit", "feature", "functional", "integration"):
            parts = parts[1:]
        sub_rel = "/".join(parts[:-1] + [stem + ".php"]) if parts else (stem + ".php")

        candidates = [
            os.path.join(project_root, "app", sub_rel),
            os.path.join(project_root, "src", sub_rel),
            os.path.join(project_root, sub_rel),
            os.path.join(project_root, "models", stem + ".php"),
            os.path.join(project_root, "controllers", stem + ".php"),
        ]
        for cand in candidates:
            if os.path.isfile(cand):
                return {"direction": "to_source", "target": os.path.normpath(cand), "exists": True}

        # Fallback project walk for `{stem}.php`
        wanted = stem + ".php"
        for dirpath, dirs, files in os.walk(project_root):
            dirs[:] = [d for d in dirs if d not in _SKIP_TEST_WALK and d.lower() != "tests"]
            if wanted in files:
                hit = os.path.join(dirpath, wanted)
                return {"direction": "to_source", "target": os.path.normpath(hit), "exists": True}
        return {"direction": "to_source", "target": candidates[0], "exists": False}

    # Source -> Test
    stem = base[:-4] if base.endswith(".php") else base
    wanted_names = (stem + "Test.php", stem + "Cest.php")
    for troot_rel in ("tests", "Modules"):
        troot = os.path.join(project_root, troot_rel)
        if not os.path.isdir(troot):
            continue
        for dirpath, dirs, files in os.walk(troot):
            dirs[:] = [d for d in dirs if d not in _SKIP_TEST_WALK]
            for wn in wanted_names:
                if wn in files:
                    return {
                        "direction": "to_test",
                        "target": os.path.normpath(os.path.join(dirpath, wn)),
                        "exists": True,
                    }

    fw = framework_nav.detect_framework(project_root) or "laravel"
    parts = [p for p in rel[:-4].split("/") if p]
    if fw == "symfony":
        sub = parts[1:] if (parts and parts[0] == "src") else parts
        target_rel = "tests/{}Test.php".format("/".join(sub))
        return {
            "direction": "to_test",
            "target": os.path.join(project_root, target_rel),
            "exists": False,
        }
    if os.path.isfile(os.path.join(project_root, "codeception.yml")):
        target_rel = "tests/unit/{}Test.php".format("/".join(parts))
        return {
            "direction": "to_test",
            "target": os.path.join(project_root, target_rel),
            "exists": False,
        }

    plan = plan_php_test_for_file(project_root, file_path)
    return {
        "direction": "to_test",
        "target": plan["test_path"],
        "exists": os.path.isfile(plan["test_path"]),
    }


def extract_php_test_filter(file_content, cursor_line_0based):
    """Find the Pest `it()/test()`, PHPUnit `test*` / `#[Test]`, or Codeception Cest method at/above cursor."""
    import re

    lines = (file_content or "").splitlines()
    if not lines:
        return ""
    idx = max(0, min(cursor_line_0based, len(lines) - 1))

    pest_re = re.compile(r"""\b(?:it|test)\s*\(\s*['"]([^'"]+)['"]""")
    fn_re = re.compile(r"""public\s+function\s+(\w+)\s*\(([^)]*)\)""")

    for row in range(idx, -1, -1):
        ln = lines[row]
        pm = pest_re.search(ln)
        if pm:
            return pm.group(1)
        fm = fn_re.search(ln)
        if fm:
            method_name = fm.group(1)
            params = fm.group(2)
            if method_name.startswith("__") or method_name in ("setUp", "tearDown", "_before", "_after"):
                continue
            if method_name.startswith("test"):
                return method_name
            if "Tester" in params:
                return method_name
            above = "\n".join(lines[max(0, row - 4):row])
            if re.search(r"#\[(?:[\w\\]*\\)?Test\b|@test\b", above):
                return method_name
    return ""


def build_php_test_command_at_cursor(project_root, file_path, file_content, cursor_line_0based, settings=None):
    """Build exact shell command to run the PHP test method/block at cursor (Pest, PHPUnit, or Codeception)."""
    import shlex

    settings = settings or {}
    target_test = file_path
    content_for_filter = file_content
    if not _is_php_test_file(file_path):
        counter = resolve_test_counterpart(project_root, file_path)
        target_test = counter["target"]
        if counter["exists"]:
            try:
                with open(target_test, encoding="utf-8", errors="replace") as f:
                    content_for_filter = f.read()
                cursor_line_0based = 0
            except OSError:
                content_for_filter = ""
        else:
            content_for_filter = ""

    rel_test = os.path.relpath(target_test, project_root).replace("\\", "/")
    test_filter = extract_php_test_filter(content_for_filter, cursor_line_0based) if _is_php_test_file(file_path) else ""

    custom_cmd = (settings.get("php_test_command") or "").strip()

    # 1. Codeception (Yii2 standard)
    has_codecept = (
        os.path.isfile(os.path.join(project_root, "codeception.yml"))
        or os.path.exists(os.path.join(project_root, "vendor", "bin", "codecept"))
    )
    if has_codecept and (rel_test.endswith("Cest.php") or os.path.exists(os.path.join(project_root, "vendor", "bin", "codecept"))):
        base = custom_cmd or "./vendor/bin/codecept"
        spec = "{}:{}".format(rel_test, test_filter) if test_filter else rel_test
        cmd = "{} run {}".format(base, spec)
        return {"runner": "codeception", "test_rel": rel_test, "filter": test_filter, "command": cmd}

    # 2. Pest
    deps = {}
    composer_path = os.path.join(project_root, "composer.json")
    if os.path.isfile(composer_path):
        try:
            with open(composer_path, encoding="utf-8") as f:
                data = json.load(f)
            deps.update(data.get("require") or {})
            deps.update(data.get("require-dev") or {})
        except Exception:
            pass
    has_pest = "pestphp/pest" in deps or os.path.isfile(os.path.join(project_root, "tests", "Pest.php"))
    if has_pest:
        if custom_cmd:
            base = custom_cmd
        elif os.path.exists(os.path.join(project_root, "vendor", "bin", "pest")):
            base = "./vendor/bin/pest"
        elif os.path.exists(os.path.join(project_root, "artisan")):
            base = "php artisan test"
        else:
            base = "pest"
        cmd = "{} {}".format(base, rel_test)
        if test_filter:
            cmd += " --filter {}".format(shlex.quote(test_filter))
        return {"runner": "pest", "test_rel": rel_test, "filter": test_filter, "command": cmd}

    # 3. PHPUnit (Laravel, Symfony ./bin/phpunit, Yii ./vendor/bin/phpunit)
    if custom_cmd:
        base = custom_cmd
    elif os.path.exists(os.path.join(project_root, "vendor", "bin", "phpunit")):
        base = "./vendor/bin/phpunit"
    elif os.path.exists(os.path.join(project_root, "bin", "phpunit")):
        base = "./bin/phpunit"
    elif os.path.exists(os.path.join(project_root, "artisan")):
        base = "php artisan test"
    else:
        base = "phpunit"

    cmd = "{} {}".format(base, rel_test)
    if test_filter:
        cmd += " --filter {}".format(shlex.quote(test_filter))
    return {"runner": "phpunit", "test_rel": rel_test, "filter": test_filter, "command": cmd}


class ClaudeJumpSourceTestCommand(sublime_plugin.WindowCommand):
    """Jump between a PHP class and its counterpart test file (Cmd+Alt+T / Ctrl+Alt+T)."""

    def is_enabled(self):
        view = self.window.active_view()
        if not view or view.settings().get(OUTPUT_VIEW_SETTING) or view.settings().get("claude_terminal"):
            return False
        fname = view.file_name() or ""
        return bool(fname and fname.endswith(".php"))

    def is_visible(self):
        return self.is_enabled()

    def run(self):
        view = self.window.active_view()
        file_path = view.file_name() if view else None
        if not file_path or not file_path.endswith(".php"):
            sublime.status_message("Open a .php file to jump between source and test")
            return

        project_root = self.window.folders()[0] if self.window.folders() else os.path.dirname(file_path)
        res = resolve_test_counterpart(project_root, file_path)
        if res["exists"]:
            self.window.open_file(res["target"])
            return

        rel_target = os.path.relpath(res["target"], project_root)
        items = [
            ["Generate Test with AI", rel_target],
            ["Create Empty File", rel_target],
        ]

        def on_pick(idx):
            if idx == 0:
                self.window.run_command("claude_generate_php_test")
            elif idx == 1:
                os.makedirs(os.path.dirname(res["target"]), exist_ok=True)
                with open(res["target"], "w", encoding="utf-8") as f:
                    f.write("<?php\n\ndeclare(strict_types=1);\n")
                self.window.open_file(res["target"])

        self.window.show_quick_panel(items, on_pick)


class ClaudeRunPhpTestAtCursorCommand(sublime_plugin.TextCommand):
    """Run the single PHP test method/block under cursor in the embedded PTY terminal."""

    def is_enabled(self):
        s = self.view.settings()
        if s.get(OUTPUT_VIEW_SETTING) or s.get("claude_terminal"):
            return False
        fname = self.view.file_name() or ""
        return fname.endswith(".php")

    def is_visible(self):
        return self.is_enabled()

    def run(self, edit, whole_file=False):
        window = self.view.window()
        file_path = self.view.file_name()
        if not window or not file_path:
            return
        project_root = window.folders()[0] if window.folders() else os.path.dirname(file_path)
        sel = self.view.sel()
        row, _col = self.view.rowcol(sel[0].begin()) if sel else (0, 0)
        content = "" if whole_file else self.view.substr(sublime.Region(0, self.view.size()))
        st_settings = sublime.load_settings("ClaudeCode.sublime-settings")
        info = build_php_test_command_at_cursor(
            project_root,
            file_path,
            content,
            row,
            settings={"php_test_command": st_settings.get("php_test_command", "")},
        )
        _LAST_PHP_TEST_CMD[project_root] = info["command"]
        window.run_command("claude_terminal_send", {"text": info["command"]})
        sublime.status_message("Running: {}".format(info["command"]))


class ClaudeRunPhpTestFileCommand(sublime_plugin.WindowCommand):
    """Run the entire PHP test file for the active view."""

    def is_enabled(self):
        view = self.window.active_view()
        if not view or view.settings().get(OUTPUT_VIEW_SETTING) or view.settings().get("claude_terminal"):
            return False
        fname = view.file_name() or ""
        return bool(fname and fname.endswith(".php"))

    def is_visible(self):
        return self.is_enabled()

    def run(self):
        view = self.window.active_view()
        if view:
            view.run_command("claude_run_php_test_at_cursor", {"whole_file": True})


class ClaudeRerunLastPhpTestCommand(sublime_plugin.WindowCommand):
    """Re-run the most recently executed PHP test command in the embedded terminal."""

    def run(self):
        project_root = self.window.folders()[0] if self.window.folders() else ""
        cmd = _LAST_PHP_TEST_CMD.get(project_root)
        if not cmd and _LAST_PHP_TEST_CMD:
            cmd = list(_LAST_PHP_TEST_CMD.values())[-1]
        if not cmd:
            sublime.status_message("No previous PHP test run recorded yet")
            return
        self.window.run_command("claude_terminal_send", {"text": cmd})
        sublime.status_message("Re-running: {}".format(cmd))


class ClaudePhpSmartActionsCommand(sublime_plugin.TextCommand):
    """PhpStorm-style Alt+Enter menu combining LSP Code Actions, AI Fix, Inline Edit, and Tests."""

    def is_enabled(self):
        s = self.view.settings()
        return not s.get(OUTPUT_VIEW_SETTING) and not s.get("claude_terminal")

    def is_visible(self):
        return self.is_enabled()

    def run(self, edit):
        window = self.view.window()
        file_path = self.view.file_name()
        if not window:
            return
        sel = self.view.sel()
        pt = sel[0].begin() if sel else 0
        row, col = self.view.rowcol(pt)

        def worker():
            lsp_actions = []
            if file_path:
                try:
                    from . import lsp_tools
                    res = lsp_tools.code_action(window, file_path, row, col)
                    lsp_actions = res.get("actions") or []
                except Exception:
                    lsp_actions = []

            def show_menu():
                items = []
                callbacks = []
                for act in lsp_actions:
                    idx = act.get("index", 0)
                    title = act.get("title", "Code Action")
                    kind = act.get("kind") or "LSP"
                    items.append(["⚡ {}".format(title), kind])
                    callbacks.append(
                        lambda i=idx: threading.Thread(
                            target=lambda: __import__(__package__ + ".lsp_tools", fromlist=["code_action"]).code_action(
                                window, file_path, row, col, apply=i
                            ),
                            daemon=True,
                        ).start()
                    )

                items.append(["✦ Inline Edit Selection / Line...", "Cmd+I"])
                callbacks.append(lambda: self.view.run_command("claude_inline_edit"))

                items.append(["✦ Fix Error at Cursor with AI", "Cmd+Shift+."])
                callbacks.append(lambda: self.view.run_command("claude_fix_error_at_cursor"))

                if file_path and file_path.endswith(".php"):
                    items.append(["⇄ Jump Between Source and Test", "Cmd+Alt+T"])
                    callbacks.append(lambda: window.run_command("claude_jump_source_test"))

                    items.append(["▶ Run PHP Test at Cursor", "Cmd+Shift+Y"])
                    callbacks.append(lambda: self.view.run_command("claude_run_php_test_at_cursor"))

                    items.append(["✦ Generate PHP Test with AI", "Pest / PHPUnit"])
                    callbacks.append(lambda: window.run_command("claude_generate_php_test"))

                def on_select(choice):
                    if 0 <= choice < len(callbacks):
                        callbacks[choice]()

                window.show_quick_panel(items, on_select, placeholder="Smart Actions…")

            sublime.set_timeout(show_menu, 0)

        threading.Thread(target=worker, daemon=True).start()
