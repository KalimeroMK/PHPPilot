"""Live PHP App REPL & Scratchpad (Tinkerwell-style evaluation for Laravel, Symfony, Yii, and Composer)."""
import base64
import html
import os
import re
import shlex
import threading
import time

import sublime
import sublime_plugin

from . import framework_nav, laravel_artisan
from .constants import OUTPUT_VIEW_SETTING

_REPL_PHANTOMS = {}


def prepare_php_eval_code(raw_code):
    """Clean PHP snippet and auto-return its trailing expression."""
    text = (raw_code or "").strip()
    text = re.sub(r"^<\?(?:php)?\b", "", text, flags=re.I).strip()
    text = re.sub(r"\?>\s*$", "", text).strip()
    text = re.sub(r"\bdeclare\s*\(\s*strict_types\s*=\s*\d+\s*\)\s*;", "", text, flags=re.I).strip()

    lines = [
        ln for ln in text.splitlines()
        if ln.strip() and not ln.lstrip().startswith("//")
    ]
    if not lines:
        return ""

    last = lines[-1].strip().rstrip(";").strip()
    no_wrap_prefixes = (
        "return ", "return(", "echo ", "print ", "var_dump", "print_r",
        "dump(", "dd(", "if ", "if(", "foreach", "for ", "for(",
        "while", "switch", "try", "class ", "function ", "throw ", "}",
    )
    if last and not last.startswith(no_wrap_prefixes) and not last.endswith("}"):
        lines[-1] = "return ({});".format(last)
    elif not lines[-1].rstrip().endswith((";", "}")):
        lines[-1] = lines[-1].rstrip() + ";"

    return "\n".join(lines)


def _wrapped_eval_b64(prepared_code):
    return base64.b64encode((prepared_code + "\n").encode("utf-8")).decode("ascii")


def _result_printer_php(b64):
    return (
        "$__val = eval(base64_decode('" + b64 + "')); "
        "if ($__val !== null) { "
        "if (is_object($__val) && method_exists($__val, 'toArray')) { $__val = $__val->toArray(); } "
        "$__json = json_encode($__val, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES); "
        "echo ($__json !== false) ? $__json : print_r($__val, true); "
        "}"
    )


def execute_php_in_app(project_root, php_code, settings=None, runner=None, timeout=20):
    """Evaluate `php_code` inside the project's booted Laravel, Symfony, Yii, or Composer context."""
    settings = settings or {}
    if runner is None:
        from . import remote_bridge
        runner = remote_bridge.get_runner_for_root(project_root, laravel_artisan._default_run)
    prepared = prepare_php_eval_code(php_code)
    if not prepared:
        return {"ok": False, "framework": None, "output": "", "error": "Empty PHP snippet", "elapsed_ms": 0}

    fw = framework_nav.detect_framework(project_root) if project_root else None
    b64 = _wrapped_eval_b64(prepared)
    eval_stmt = _result_printer_php(b64)
    php_cmd = (settings.get("php_command") or "php").strip()

    t0 = time.monotonic()
    if fw == "laravel":
        artisan_cmd = (settings.get("artisan_command") or "php artisan").strip()
        argv = shlex.split(artisan_cmd) + ["tinker", "--execute={}".format(eval_stmt)]
    elif fw == "symfony":
        boot = (
            "require 'vendor/autoload.php'; "
            "if (class_exists('Symfony\\Component\\Dotenv\\Dotenv') && file_exists('.env')) { "
            "(new Symfony\\Component\\Dotenv\\Dotenv())->bootEnv('.env'); } "
            "$__env = $_SERVER['APP_ENV'] ?? $_ENV['APP_ENV'] ?? 'dev'; "
            "$kernel = new App\\Kernel($__env, true); $kernel->boot(); "
            "$container = $kernel->getContainer(); "
            + eval_stmt
        )
        argv = shlex.split(php_cmd) + ["-r", boot]
    elif fw in ("yii2", "yii3"):
        if fw == "yii2":
            boot = (
                "require 'vendor/autoload.php'; "
                "if (file_exists('vendor/yiisoft/yii2/Yii.php')) { require 'vendor/yiisoft/yii2/Yii.php'; } "
                "foreach (['config/console.php', 'console/config/main.php', 'config/web.php'] as $__cfg) { "
                "if (file_exists($__cfg)) { new yii\\console\\Application(require $__cfg); break; } } "
                + eval_stmt
            )
        else:
            boot = "if (file_exists('vendor/autoload.php')) { require 'vendor/autoload.php'; } " + eval_stmt
        argv = shlex.split(php_cmd) + ["-r", boot]
    else:
        boot = "if (file_exists('vendor/autoload.php')) { require 'vendor/autoload.php'; } " + eval_stmt
        argv = shlex.split(php_cmd) + ["-r", boot]

    code, out, err = runner(project_root or os.getcwd(), argv, timeout)
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    cleaned_out = (out or "").strip()
    cleaned_err = (err or "").strip()

    return {
        "ok": code == 0,
        "framework": fw or "php",
        "output": cleaned_out if cleaned_out else cleaned_err,
        "error": "" if code == 0 else (cleaned_err or cleaned_out or "PHP evaluation failed"),
        "elapsed_ms": elapsed_ms,
    }


def _render_repl_phantom(view, anchor_pt, res):
    ps = _REPL_PHANTOMS.get(view.id())
    if ps is None:
        ps = sublime.PhantomSet(view, "claude_php_repl")
        _REPL_PHANTOMS[view.id()] = ps

    status_color = "#a9dc76" if res["ok"] else "#ff6188"
    border_rgba = "rgba(169, 220, 118, 0.45)" if res["ok"] else "rgba(255, 97, 136, 0.55)"
    body_text = res["output"] if res["ok"] else res["error"]
    shown = body_text[:2500] + ("\n… [truncated]" if len(body_text) > 2500 else "")
    escaped = html.escape(shown or "(null)").replace("\n", "<br>").replace(" ", "&nbsp;")

    minihtml = (
        '<body id="claude-php-repl">'
        '<style>'
        'div.box {{ background-color: rgba(128, 128, 128, 0.12); border-left: 3px solid {border}; '
        'padding: 6px 10px; margin: 4px 0; border-radius: 3px; font-family: monospace; font-size: 0.9rem; }}'
        'div.hdr {{ margin-bottom: 4px; }}'
        'span.tag {{ color: {color}; font-weight: bold; margin-right: 10px; }}'
        'a.btn {{ color: var(--foreground); opacity: 0.8; text-decoration: none; margin-right: 10px; }}'
        '</style>'
        '<div class="box">'
        '<div class="hdr">'
        '<span class="tag">⚡ {fw} ({ms}ms)</span>'
        '<a class="btn" href="copy">[Copy]</a>'
        '<a class="btn" href="close">[✕ Close]</a>'
        '</div>'
        '<div>{body}</div>'
        '</div>'
        '</body>'
    ).format(
        border=border_rgba,
        color=status_color,
        fw=html.escape(str(res.get("framework") or "php")),
        ms=res.get("elapsed_ms", 0),
        body=escaped,
    )

    def on_nav(href):
        if href == "copy":
            sublime.set_clipboard(body_text)
            sublime.status_message("Copied PHP result to clipboard")
        elif href == "close":
            ps.update([])

    layout_block = getattr(sublime, "LAYOUT_BLOCK", 2)
    ps.update([sublime.Phantom(sublime.Region(anchor_pt, anchor_pt), minihtml, layout_block, on_nav)])


class ClaudeRunPhpInAppCommand(sublime_plugin.TextCommand):
    """Evaluate selected PHP code (or scratchpad buffer) inside booted Laravel/Symfony/Yii app (Cmd+Shift+E)."""

    def is_enabled(self):
        s = self.view.settings()
        if s.get(OUTPUT_VIEW_SETTING) or s.get("claude_terminal"):
            return False
        fname = self.view.file_name() or ""
        vname = self.view.name() or ""
        if fname.endswith(".php") or vname.endswith(".php"):
            return True
        if not fname and hasattr(self.view, "match_selector"):
            try:
                return bool(self.view.match_selector(0, "source.php"))
            except Exception:
                return False
        return False

    def is_visible(self):
        return self.is_enabled()

    def run(self, edit):
        window = self.view.window()
        if not window:
            return
        sel = self.view.sel()
        if sel and not sel[0].empty():
            snippet = self.view.substr(sel[0])
            anchor = self.view.line(sel[0].end()).end()
        elif self.view.is_scratch() or (self.view.name() or "").endswith("Scratchpad.php"):
            snippet = self.view.substr(sublime.Region(0, self.view.size()))
            anchor = self.view.size()
        elif sel:
            line_reg = self.view.line(sel[0].begin())
            snippet = self.view.substr(line_reg)
            anchor = line_reg.end()
        else:
            return

        project_root = window.folders()[0] if window.folders() else (
            os.path.dirname(self.view.file_name()) if self.view.file_name() else os.getcwd()
        )
        st_settings = sublime.load_settings("ClaudeCode.sublime-settings")
        cfg = {
            "artisan_command": st_settings.get("artisan_command", "php artisan"),
            "php_command": st_settings.get("php_command", "php"),
        }
        sublime.status_message("Evaluating PHP in project context...")

        def worker():
            res = execute_php_in_app(project_root, snippet, settings=cfg)
            sublime.set_timeout(lambda: _render_repl_phantom(self.view, anchor, res), 0)

        threading.Thread(target=worker, daemon=True).start()


class ClaudeOpenPhpScratchpadCommand(sublime_plugin.WindowCommand):
    """Open an interactive PHP Scratchpad buffer bound to the current project's app container."""

    def run(self):
        if self.window.num_groups() >= 2:
            self.window.focus_group(0)
        v = self.window.new_file()
        v.set_scratch(True)
        v.set_name("PHP Scratchpad.php")
        try:
            v.assign_syntax("Packages/PHP/PHP.sublime-syntax")
        except Exception:
            pass
        template = (
            "<?php\n"
            "// Press Cmd+Shift+E (or Ctrl+Shift+E) to evaluate in your Laravel / Symfony / Yii app:\n\n"
        )
        v.run_command("claude_replace_region_internal", {"start": 0, "end": 0, "text": template})
        v.sel().clear()
        v.sel().add(sublime.Region(len(template), len(template)))
