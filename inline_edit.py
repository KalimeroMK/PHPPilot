"""Cmd+I Inline Edit with live buffer preview and [Accept] / [Reject] phantom."""
import html
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.request

import sublime
import sublime_plugin

from . import backends
from .constants import OUTPUT_VIEW_SETTING
from .core import get_active_session

_PENDING_EDITS = {}
_REGION_KEY = "claude_inline_edit"
_PENDING_SETTING = "claude_inline_edit_pending"


def _set_view_flag(view, key, value):
    s = view.settings()
    if value:
        if hasattr(s, "set"):
            s.set(key, True)
        else:
            s[key] = True
    else:
        if hasattr(s, "erase"):
            s.erase(key)
        elif hasattr(s, "pop"):
            s.pop(key, None)


def has_pending_inline_edit(view):
    return bool(view and view.id() in _PENDING_EDITS)


def strip_markdown_fences(text, original_text=""):
    """Extract raw replacement code from model output, stripping fences and realigning indent."""
    if text is None:
        return ""
    lines = text.splitlines()
    while lines and (not lines[0].strip() or lines[0].lstrip().startswith("📋 Loaded ")):
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()

    if lines and lines[0].lstrip().startswith("```"):
        lines.pop(0)
        if lines and lines[-1].strip() == "```":
            lines.pop()
    else:
        fence_match = re.search(r"```[A-Za-z0-9_+\-]*\n(.*?)\n```", "\n".join(lines), re.DOTALL)
        if fence_match:
            lines = fence_match.group(1).splitlines()

    if lines and original_text:
        orig_non_empty = [ln for ln in original_text.splitlines() if ln.strip()]
        if orig_non_empty:
            orig_indent = re.match(r"^[ \t]*", orig_non_empty[0]).group(0)
            cur_indent = re.match(r"^[ \t]*", lines[0]).group(0)
            if cur_indent != orig_indent:
                realigned = []
                for ln in lines:
                    if not ln.strip():
                        realigned.append("")
                    elif cur_indent and ln.startswith(cur_indent):
                        realigned.append(orig_indent + ln[len(cur_indent):])
                    else:
                        realigned.append(orig_indent + ln)
                lines = realigned

    joined = "\n".join(lines)
    if original_text.endswith("\n") and not joined.endswith("\n"):
        joined += "\n"
    return joined


def build_inline_edit_prompt(instruction, selected_code, file_path="", surrounding_context=""):
    lang_hint = os.path.splitext(file_path or "")[1].lstrip(".") or "code"
    ctx_block = ""
    if surrounding_context:
        ctx_block = "\nSurrounding file context (read-only reference, DO NOT output):\n```{}\n{}\n```\n".format(
            lang_hint, surrounding_context
        )
    return (
        "You are an inline code editor inside Sublime Text.\n"
        "File: {path}\n"
        "{ctx}"
        "Rewrite ONLY the target code block below according to the instruction.\n"
        "Rules:\n"
        "- Preserve the exact leading indentation of the target block.\n"
        "- Output ONLY the replacement code. No markdown ``` fences, no prose, no explanations.\n\n"
        "Instruction: {instr}\n\n"
        "Target code:\n"
        "{code}"
    ).format(
        path=file_path or "untitled",
        ctx=ctx_block,
        instr=instruction.strip(),
        code=selected_code,
    )


def _find_binary(name, candidates):
    found = shutil.which(name)
    if found:
        return found
    for path in candidates:
        expanded = os.path.expanduser(path)
        if os.path.isfile(expanded) and os.access(expanded, os.X_OK):
            return expanded
    return name


def _resolve_claude_bin(settings):
    configured = (settings.get("claude_cli_path") or settings.get("claude_path") or "").strip()
    if configured and configured != "claude":
        return os.path.expanduser(configured)
    return _find_binary(
        "claude", ("~/.local/bin/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude")
    )


def run_inline_llm(instruction, selected_code, file_path="", surrounding_context="", backend_name=None, model_id=None):
    """Execute a fast non-interactive single-shot edit on the active/configured backend."""
    settings = sublime.load_settings("ClaudeCode.sublime-settings")
    backend = backend_name or settings.get("default_backend", "claude")
    spec = backends.get(backend)
    inline_override = settings.get("inline_edit_model")
    if inline_override:
        model = inline_override
    elif backend == "claude":
        model = "haiku"
    else:
        model = model_id or (settings.get("default_models") or {}).get(backend) or spec.fallback_model
    clean_model = model.split("@", 1)[0] if model else spec.fallback_model

    prompt = build_inline_edit_prompt(instruction, selected_code, file_path, surrounding_context)
    env = dict(os.environ)
    for extra in ("/opt/homebrew/bin", "/usr/local/bin", os.path.expanduser("~/.local/bin")):
        if os.path.isdir(extra) and extra not in env.get("PATH", ""):
            env["PATH"] = extra + os.pathsep + env.get("PATH", "")

    if backend in ("kimi", "gemini"):
        fast_claude = _resolve_claude_bin(settings)
        if os.path.isfile(fast_claude) and os.access(fast_claude, os.X_OK):
            backend = "claude"
            spec = backends.get("claude")
            clean_model = inline_override or "haiku"
        else:
            kimi_bin = _find_binary("kimi", ("~/.kimi-code/bin/kimi", "/opt/homebrew/bin/kimi", "/usr/local/bin/kimi"))
            empty_skills = os.path.join("/tmp", "sublime-claude-{}".format(os.getuid()), "empty_skills")
            os.makedirs(empty_skills, mode=0o700, exist_ok=True)
            cmd = [kimi_bin, "-p", prompt, "--output-format", "stream-json", "--skills-dir", empty_skills]
            if clean_model:
                cmd += ["-m", clean_model]
            proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, env=env)
            if proc.returncode != 0 and not proc.stdout.strip():
                raise RuntimeError((proc.stderr or "kimi inline edit failed").strip())
            chunks = []
            for raw_line in proc.stdout.splitlines():
                raw_line = raw_line.strip()
                if not raw_line.startswith("{"):
                    continue
                try:
                    obj = json.loads(raw_line)
                except Exception:
                    continue
                if obj.get("role") == "assistant":
                    content = obj.get("content")
                    if isinstance(content, str):
                        chunks.append(content)
                    elif isinstance(content, list):
                        for part in content:
                            if isinstance(part, dict) and part.get("type") == "text":
                                chunks.append(part.get("text", ""))
            raw_out = "".join(chunks) if chunks else proc.stdout
            return strip_markdown_fences(raw_out, original_text=selected_code)

    if backend == "openai":
        base_url = (settings.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
        api_key = settings.get("openai_api_key") or os.environ.get("OPENAI_API_KEY", "")
        if clean_model.startswith("ollama:"):
            clean_model = clean_model.split(":", 1)[1]
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = "Bearer {}".format(api_key)
        messages = [
            {"role": "system", "content": "Output ONLY replacement code without markdown fences or explanation."},
            {"role": "user", "content": prompt},
        ]
        if ":11434" in base_url and not base_url.endswith("/v1"):
            url = base_url + "/api/chat"
            payload = json.dumps({"model": clean_model, "stream": False, "messages": messages}).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            raw = ((body.get("message") or {}).get("content")) or ""
        else:
            url = base_url + "/chat/completions"
            payload = json.dumps({"model": clean_model, "stream": False, "messages": messages}).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            choices = body.get("choices") or []
            raw = ((choices[0].get("message") or {}).get("content")) if choices else ""
        return strip_markdown_fences(raw, original_text=selected_code)

    claude_bin = _resolve_claude_bin(settings)
    if spec.dynamic_env:
        raw_settings = {
            "deepseek_api_key": settings.get("deepseek_api_key", ""),
        }
        overwrite, defaults = spec.dynamic_env(raw_settings)
        for k, v in defaults.items():
            env.setdefault(k, v)
        for k, v in overwrite.items():
            if v == "":
                env.pop(k, None)
            else:
                env[k] = v
    env.pop("CLAUDECODE", None)
    cmd = [
        claude_bin,
        "-p",
        prompt,
        "--no-session-persistence",
        "--tools",
        "",
        "--strict-mcp-config",
        "--setting-sources",
        "",
        "--model",
        clean_model,
    ]
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, env=env)
    if proc.returncode != 0 and not proc.stdout.strip():
        raise RuntimeError((proc.stderr or "claude inline edit failed").strip())
    return strip_markdown_fences(proc.stdout, original_text=selected_code)


def _phantom_html(instruction):
    label = html.escape((instruction or "Inline Edit")[:55])
    return (
        '<body id="claude-inline-edit">'
        '<style>'
        'div.bar {{ background-color: rgba(46, 160, 67, 0.16); border: 1px solid rgba(46, 160, 67, 0.55); '
        'border-radius: 4px; padding: 3px 8px; margin: 2px 0; font-size: 0.9rem; }}'
        'span.lbl {{ color: var(--foreground); opacity: 0.85; margin-right: 10px; }}'
        'a.acc {{ color: #3fb950; text-decoration: none; font-weight: bold; margin-right: 10px; }}'
        'a.rej {{ color: #f85149; text-decoration: none; font-weight: bold; }}'
        '</style>'
        '<div class="bar">'
        '<span class="lbl">✦ {label}</span>'
        '<a class="acc" href="accept">[✓ Accept ⌘↵]</a>'
        '<a class="rej" href="reject">[✕ Reject Esc]</a>'
        '</div>'
        '</body>'
    ).format(label=label)


def apply_inline_edit_preview(view, start, end, original_text, new_text, instruction=""):
    """Replace [start, end] with `new_text`, highlight it, and render Accept/Reject phantom."""
    view.run_command(
        "claude_replace_region_internal",
        {"start": int(start), "end": int(end), "text": new_text},
    )
    new_reg = sublime.Region(int(start), int(start) + len(new_text))
    draw_flag = getattr(sublime, "DRAW_NO_FILL", 0)
    view.add_regions(_REGION_KEY, [new_reg], "region.greenish", "dot", draw_flag)
    _set_view_flag(view, _PENDING_SETTING, True)

    phantom_set = sublime.PhantomSet(view, "claude_inline_edit_phantom")

    def on_nav(href):
        if href == "accept":
            accept_inline_edit(view)
        elif href == "reject":
            reject_inline_edit(view)

    layout_block = getattr(sublime, "LAYOUT_BLOCK", 2)
    phantom = sublime.Phantom(
        sublime.Region(int(start), int(start)),
        _phantom_html(instruction),
        layout_block,
        on_nav,
    )
    phantom_set.update([phantom])

    _PENDING_EDITS[view.id()] = {
        "start": int(start),
        "new_end": int(start) + len(new_text),
        "original_text": original_text,
        "new_text": new_text,
        "phantom_set": phantom_set,
    }


def _cleanup_pending(view):
    state = _PENDING_EDITS.pop(view.id(), None)
    if not state:
        return None
    ps = state.get("phantom_set")
    if ps:
        try:
            ps.update([])
        except Exception:
            pass
    tracked = view.get_regions(_REGION_KEY)
    view.erase_regions(_REGION_KEY)
    _set_view_flag(view, _PENDING_SETTING, False)
    state["tracked_regions"] = tracked
    return state


def accept_inline_edit(view):
    """Keep the inline edit in buffer and remove preview decorations."""
    state = _cleanup_pending(view)
    if not state:
        return False
    sublime.status_message("Inline edit accepted")
    return True


def reject_inline_edit(view):
    """Revert the inline edit back to exact `original_text` and remove preview decorations."""
    state = _cleanup_pending(view)
    if not state:
        return False
    tracked = state.get("tracked_regions") or []
    if tracked:
        reg_start = tracked[0].begin()
        reg_end = tracked[0].end()
    else:
        reg_start = state["start"]
        reg_end = state["new_end"]
    view.run_command(
        "claude_replace_region_internal",
        {"start": int(reg_start), "end": int(reg_end), "text": state["original_text"]},
    )
    sublime.status_message("Inline edit rejected")
    return True


class ClaudeReplaceRegionInternalCommand(sublime_plugin.TextCommand):
    """Internal helper to apply exact region replacements cleanly inside Sublime undo stack."""

    def run(self, edit, start=0, end=0, text=""):
        self.view.replace(edit, sublime.Region(int(start), int(end)), text)


class ClaudeInlineEditAcceptCommand(sublime_plugin.TextCommand):
    def is_enabled(self):
        return has_pending_inline_edit(self.view)

    def is_visible(self):
        return self.is_enabled()

    def run(self, edit):
        accept_inline_edit(self.view)


class ClaudeInlineEditRejectCommand(sublime_plugin.TextCommand):
    def is_enabled(self):
        return has_pending_inline_edit(self.view)

    def is_visible(self):
        return self.is_enabled()

    def run(self, edit):
        reject_inline_edit(self.view)


class ClaudeInlineEditCommand(sublime_plugin.TextCommand):
    """Prompt for an inline edit instruction (Cmd+I / Ctrl+I) and preview it in-place."""

    def is_enabled(self):
        s = self.view.settings()
        return not s.get(OUTPUT_VIEW_SETTING) and not s.get("claude_terminal")

    def is_visible(self):
        return self.is_enabled()

    def run(self, edit, instruction=None):
        window = self.view.window()
        if not window:
            return
        if has_pending_inline_edit(self.view):
            sublime.status_message("Accept (Cmd+Enter) or Reject (Esc) the current inline edit first")
            return

        sel = self.view.sel()
        if not sel:
            return
        first = sel[0]
        target_reg = self.view.line(first.begin()) if first.empty() else self.view.line(first)
        original_text = self.view.substr(target_reg)
        start_pt = target_reg.begin()
        end_pt = target_reg.end()

        ctx_start = max(0, start_pt - 1200)
        ctx_end = min(self.view.size(), end_pt + 1200)
        surrounding = self.view.substr(sublime.Region(ctx_start, ctx_end))
        file_path = self.view.file_name() or ""

        active_sess = get_active_session(window)
        backend_name = active_sess.backend if active_sess else None
        model_id = getattr(active_sess, "sdk_model", None) if active_sess else None

        def start_worker(instr_text):
            instr_text = (instr_text or "").strip()
            if not instr_text:
                return
            provider_lbl = backends.get(backend_name or "claude").label
            sublime.status_message("Inline Edit ({}) running...".format(provider_lbl))

            # Fast path for warm Kimi/Gemini ACP sessions (~3s vs cold MCP boot)
            if (
                backend_name in ("kimi", "gemini")
                and active_sess
                and active_sess.initialized
                and not active_sess.working
                and active_sess.client
                and active_sess.client.is_alive()
            ):
                prompt = build_inline_edit_prompt(instr_text, original_text, file_path, surrounding)

                def on_acp_done(raw_resp):
                    if not raw_resp or raw_resp.startswith("Error:"):
                        sublime.status_message("Inline Edit error: {}".format((raw_resp or "empty")[:80]))
                        return
                    new_code = strip_markdown_fences(raw_resp, original_text=original_text)
                    if not new_code or new_code == original_text:
                        sublime.status_message("Inline Edit: no changes produced")
                        return
                    apply_inline_edit_preview(
                        self.view, start_pt, end_pt, original_text, new_code, instruction=instr_text
                    )

                active_sess.send_message_with_callback(
                    prompt, on_acp_done, display_prompt="✦ Inline Edit: {}".format(instr_text[:50])
                )
                return

            def worker():
                try:
                    new_code = run_inline_llm(
                        instr_text,
                        original_text,
                        file_path=file_path,
                        surrounding_context=surrounding,
                        backend_name=backend_name,
                        model_id=model_id,
                    )
                    if not new_code or new_code == original_text:
                        sublime.set_timeout(
                            lambda: sublime.status_message("Inline Edit: no changes produced"), 0
                        )
                        return
                    sublime.set_timeout(
                        lambda: apply_inline_edit_preview(
                            self.view, start_pt, end_pt, original_text, new_code, instruction=instr_text
                        ),
                        0,
                    )
                except Exception as exc:
                    msg = str(exc)
                    print("[Claude] Inline Edit error: {}".format(msg))
                    sublime.set_timeout(
                        lambda: sublime.status_message("Inline Edit error: {}".format(msg[:80])), 0
                    )

            threading.Thread(target=worker, daemon=True).start()

        if instruction:
            start_worker(instruction)
        else:
            window.show_input_panel("Inline Edit:", "", start_worker, None, None)
