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
        fname = view.file_name() if view else ""
        return bool(fname and fname.endswith(".php"))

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
