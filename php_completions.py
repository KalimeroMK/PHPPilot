"""Live string-argument autocomplete for Laravel, Symfony, and Yii2/Yii3."""
import json
import os
import re
import time

import sublime
import sublime_plugin

from . import framework_nav, php_frameworks
from .constants import OUTPUT_VIEW_SETTING

_CACHE = {}
_CACHE_TTL = 15.0
_SKIP_DIRS = {"vendor", "node_modules", ".git", "var", "storage", "runtime"}

_PATTERNS = (
    # Blade / Livewire tags (no quotes)
    ("component", re.compile(r"<x-(?P<typed>[A-Za-z0-9_.\-]*)$")),
    ("livewire", re.compile(r"<livewire:(?P<typed>[A-Za-z0-9_.\-]*)$")),
    ("livewire", re.compile(r"@livewire\s*\(\s*['\"](?P<typed>[^'\"]*)$")),
    # Blade directives
    ("view", re.compile(r"@(?:extends|includeIf|include|component|each)\s*\(\s*['\"](?P<typed>[^'\"]*)$")),
    # Twig tags
    ("view", re.compile(r"\{%\s*(?:extends|include|embed|import|from)\s+['\"](?P<typed>[^'\"]*)$")),
    # Yii::t('cat', 'msg
    ("yii_t_msg", re.compile(r"\bYii::t\s*\(\s*['\"](?P<cat>[^'\"]+)['\"]\s*,\s*['\"](?P<typed>[^'\"]*)$")),
    # Yii Url::to(['route' or Url::toRoute('route'
    ("route", re.compile(r"\bUrl::(?:to|toRoute)\s*\(\s*\[?\s*['\"](?P<typed>[^'\"]*)$")),
    # Symfony methods
    ("route", re.compile(r"->\s*(?:generateUrl|redirectToRoute)\s*\(\s*['\"](?P<typed>[^'\"]*)$")),
    ("config", re.compile(r"->\s*(?:getParameter|hasParameter)\s*\(\s*['\"](?P<typed>[^'\"]*)$")),
    ("view", re.compile(r"->\s*(?:render|renderView|renderPartial|renderAjax)\s*\(\s*['\"](?P<typed>[^'\"]*)$")),
    # Unprefixed helpers (Laravel / Twig)
    ("route", re.compile(r"(?<![->:])\b(?:route|path|url)\s*\(\s*['\"](?P<typed>[^'\"]*)$")),
    ("view", re.compile(r"(?<![->:])\b(?:view|include)\s*\(\s*['\"](?P<typed>[^'\"]*)$")),
    ("config", re.compile(r"(?<![->:])\bconfig\s*\(\s*['\"](?P<typed>[^'\"]*)$")),
    ("trans", re.compile(r"(?<![->:])\b(?:__|trans|trans_choice)\s*\(\s*['\"](?P<typed>[^'\"]*)$")),
)


def completion_context_at_line(line_before_cursor):
    """Return (kind, typed_prefix, extra) if cursor is inside a framework helper argument."""
    if not line_before_cursor:
        return None
    for kind, pat in _PATTERNS:
        m = pat.search(line_before_cursor)
        if m:
            extra = m.groupdict().get("cat", "")
            return kind, m.group("typed"), extra
    return None


def _cached(key, builder):
    now = time.monotonic()
    hit = _CACHE.get(key)
    if hit and (now - hit[0]) < _CACHE_TTL:
        return hit[1]
    val = builder()
    _CACHE[key] = (now, val)
    return val


def _collect_routes(root, framework):
    def build():
        items = []
        if framework in ("yii2", "yii3"):
            for dirpath, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
                for fn in sorted(files):
                    if not fn.endswith("Controller.php") or fn == "Controller.php":
                        continue
                    ctrl_id = php_frameworks._kebab_from_studly(fn[:-14])
                    full = os.path.join(dirpath, fn)
                    try:
                        with open(full, encoding="utf-8", errors="replace") as f:
                            src = f.read()
                    except OSError:
                        continue
                    for am in re.finditer(r"public\s+function\s+action([A-Z]\w*)\s*\(", src):
                        act_id = php_frameworks._kebab_from_studly(am.group(1))
                        route_str = "{}/{}".format(ctrl_id, act_id)
                        items.append((route_str, "{}::action{}".format(fn[:-4], am.group(1))))
            return items

        for r in framework_nav.route_summary(root):
            name = r.get("name")
            if not name:
                continue
            ann = "{} {}".format(r.get("verb", ""), r.get("uri", "")).strip()
            items.append((name, ann))
        return items

    return _cached(("route", root, framework), build)


def _collect_views(root, framework, caller_file=None):
    if framework == "symfony":
        def build_twig():
            out = []
            tdir = os.path.join(root, "templates")
            if os.path.isdir(tdir):
                for dirpath, dirs, files in os.walk(tdir):
                    dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
                    for fn in sorted(files):
                        if fn.endswith(".twig"):
                            rel = os.path.relpath(os.path.join(dirpath, fn), tdir).replace("\\", "/")
                            out.append((rel, "Twig"))
            return out

        return _cached(("view_twig", root), build_twig)

    if framework in ("yii2", "yii3"):
        ctrl_id = ""
        if caller_file and os.path.basename(caller_file).endswith("Controller.php"):
            ctrl_id = php_frameworks._kebab_from_studly(os.path.basename(caller_file)[:-14])

        def build_yii():
            out = []
            if ctrl_id:
                app_dir = os.path.dirname(os.path.dirname(caller_file))
                for vbase in (os.path.join(app_dir, "views", ctrl_id), os.path.join(root, "views", ctrl_id)):
                    if os.path.isdir(vbase):
                        for fn in sorted(os.listdir(vbase)):
                            if fn.endswith(".php"):
                                out.append((fn[:-4], "views/{}".format(ctrl_id)))
            vroot = os.path.join(root, "views")
            if os.path.isdir(vroot):
                for dirpath, _dirs, files in os.walk(vroot):
                    for fn in sorted(files):
                        if fn.endswith(".php"):
                            rel = os.path.relpath(os.path.join(dirpath, fn), vroot).replace("\\", "/")[:-4]
                            out.append(("//" + rel, "views"))
            return out

        return _cached(("view_yii", root, ctrl_id), build_yii)

    def build_blade():
        out = []
        vdir = os.path.join(root, "resources", "views")
        if os.path.isdir(vdir):
            for dirpath, dirs, files in os.walk(vdir):
                dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
                for fn in sorted(files):
                    if fn.endswith(".blade.php"):
                        rel = os.path.relpath(os.path.join(dirpath, fn), vdir).replace("\\", "/")
                        dotted = rel[:-10].replace("/", ".")
                        out.append((dotted, "Blade"))
        return out

    return _cached(("view_blade", root), build_blade)


def _collect_components(root):
    def build():
        out = []
        cdir = os.path.join(root, "resources", "views", "components")
        if os.path.isdir(cdir):
            for dirpath, _dirs, files in os.walk(cdir):
                for fn in sorted(files):
                    if fn.endswith(".blade.php"):
                        rel = os.path.relpath(os.path.join(dirpath, fn), cdir).replace("\\", "/")
                        dotted = rel[:-10].replace("/", ".")
                        if dotted.endswith(".index"):
                            dotted = dotted[:-6]
                        out.append((dotted, "Component"))
        return out

    return _cached(("component", root), build)


def _collect_livewire(root):
    def build():
        out = []
        seen = set()
        lw_views = os.path.join(root, "resources", "views", "livewire")
        if os.path.isdir(lw_views):
            for dirpath, _dirs, files in os.walk(lw_views):
                for fn in sorted(files):
                    if fn.endswith(".blade.php"):
                        rel = os.path.relpath(os.path.join(dirpath, fn), lw_views).replace("\\", "/")
                        dotted = rel[:-10].replace("/", ".")
                        seen.add(dotted)
                        out.append((dotted, "Livewire"))
        return out

    return _cached(("livewire", root), build)


def _collect_configs(root, framework):
    def build():
        out = []
        if framework == "symfony":
            sfile = os.path.join(root, "config", "services.yaml")
            if os.path.isfile(sfile):
                try:
                    with open(sfile, encoding="utf-8", errors="replace") as f:
                        in_params = False
                        for ln in f:
                            if re.match(r"^parameters\s*:", ln):
                                in_params = True
                                continue
                            if in_params and re.match(r"^\S", ln):
                                in_params = False
                            if in_params:
                                m = re.match(r"^\s{2,6}(['\"]?[A-Za-z0-9_.\-]+['\"]?)\s*:", ln)
                                if m:
                                    out.append((m.group(1).strip("'\""), "services.yaml"))
                except OSError:
                    pass
            return out

        cdir = os.path.join(root, "config")
        if os.path.isdir(cdir):
            for fn in sorted(os.listdir(cdir)):
                if not fn.endswith(".php"):
                    continue
                prefix = fn[:-4]
                full = os.path.join(cdir, fn)
                try:
                    with open(full, encoding="utf-8", errors="replace") as f:
                        src = f.read()
                except OSError:
                    continue
                out.append((prefix, "config/{}".format(fn)))
                body = framework_nav._bracket_body(src, src.find("return"))
                for key, val in framework_nav._array_pairs(body):
                    out.append(("{}.{}".format(prefix, key), "config/{}".format(fn)))
                    if val.lstrip().startswith("["):
                        for sub_k, _sub_v in framework_nav._array_pairs(val.strip()[1:-1]):
                            out.append(("{}.{}.{}".format(prefix, key, sub_k), "config/{}".format(fn)))
        return out

    return _cached(("config", root, framework), build)


def _collect_translations(root, framework, cat=""):
    def build():
        out = []
        if framework in ("yii2", "yii3") and cat:
            for mbase in ("messages", "common/messages", "frontend/messages", "backend/messages"):
                mdir = os.path.join(root, mbase)
                if not os.path.isdir(mdir):
                    continue
                for loc in sorted(os.listdir(mdir)):
                    p = os.path.join(mdir, loc, cat + ".php")
                    if os.path.isfile(p):
                        try:
                            with open(p, encoding="utf-8", errors="replace") as f:
                                src = f.read()
                            body = framework_nav._bracket_body(src, src.find("return"))
                            for k, _v in framework_nav._array_pairs(body):
                                out.append((k, "{}/{}".format(loc, cat)))
                            break
                        except OSError:
                            pass
            return out

        for lbase in ("lang", "resources/lang"):
            ldir = os.path.join(root, lbase)
            if not os.path.isdir(ldir):
                continue
            locales = [d for d in sorted(os.listdir(ldir)) if os.path.isdir(os.path.join(ldir, d))]
            if locales:
                loc_dir = os.path.join(ldir, "en" if "en" in locales else locales[0])
                for fn in sorted(os.listdir(loc_dir)):
                    if not fn.endswith(".php"):
                        continue
                    grp = fn[:-4]
                    try:
                        with open(os.path.join(loc_dir, fn), encoding="utf-8", errors="replace") as f:
                            src = f.read()
                        body = framework_nav._bracket_body(src, src.find("return"))
                        for k, _v in framework_nav._array_pairs(body):
                            out.append(("{}.{}".format(grp, k), fn))
                    except OSError:
                        pass
            for fn in sorted(os.listdir(ldir)):
                if fn.endswith(".json"):
                    try:
                        with open(os.path.join(ldir, fn), encoding="utf-8") as f:
                            data = json.load(f)
                        if isinstance(data, dict):
                            for k in data.keys():
                                out.append((k, fn))
                    except Exception:
                        pass
        return out

    return _cached(("trans", root, framework, cat), build)


def completions_for_line(line_before_cursor, sublime_prefix, root, framework, caller_file=None):
    """Compute framework completions with accurate separator-aware insertion text."""
    ctx = completion_context_at_line(line_before_cursor)
    if not ctx or not root:
        return []
    kind, typed, extra = ctx

    if kind == "route":
        raw_items = _collect_routes(root, framework)
    elif kind == "view":
        raw_items = _collect_views(root, framework, caller_file=caller_file)
    elif kind == "component":
        raw_items = _collect_components(root)
    elif kind == "livewire":
        raw_items = _collect_livewire(root)
    elif kind == "config":
        raw_items = _collect_configs(root, framework)
    elif kind in ("trans", "yii_t_msg"):
        raw_items = _collect_translations(root, framework, cat=extra)
    else:
        return []

    sub_pref = sublime_prefix or ""
    if sub_pref and typed.endswith(sub_pref):
        already_before_word = typed[:-len(sub_pref)]
    elif not sub_pref:
        already_before_word = typed
    else:
        already_before_word = ""

    results = []
    seen = set()
    typed_lower = typed.lower()
    for full_val, ann in raw_items:
        if full_val in seen:
            continue
        if already_before_word:
            if not full_val.startswith(already_before_word):
                continue
            insert_val = full_val[len(already_before_word):]
        else:
            if typed_lower and typed_lower not in full_val.lower():
                continue
            insert_val = full_val
        if not insert_val:
            continue
        seen.add(full_val)
        results.append({
            "trigger": insert_val,
            "insert": insert_val,
            "full": full_val,
            "annotation": ann,
        })
    return results


class FrameworkCompletionListener(sublime_plugin.EventListener):
    """Sublime autocomplete provider for Laravel, Symfony, and Yii string helpers."""

    _SELECTOR = "source.php | text.html.twig | text.html.laravel-blade | text.blade"

    def _root_and_fw(self, view):
        window = view.window()
        folders = window.folders() if window else []
        root = framework_nav.find_root(view.file_name(), folders)
        if not root:
            return None, None
        return root, (framework_nav.detect_framework(root) or "laravel")

    def on_modified_async(self, view):
        s = view.settings()
        if s.get(OUTPUT_VIEW_SETTING) or s.get("claude_terminal"):
            return
        sel = view.sel()
        if not sel or not sel[0].empty():
            return
        pt = sel[0].begin()
        if hasattr(view, "match_selector") and not view.match_selector(pt, self._SELECTOR):
            return
        line_reg = view.line(pt)
        before = view.substr(sublime.Region(line_reg.begin(), pt))
        if not before or before[-1] not in ("'", '"', ".", "/", ":"):
            return
        if completion_context_at_line(before):
            view.run_command(
                "auto_complete",
                {"disable_auto_insert": True, "next_completion_if_showing": False},
            )

    def on_query_completions(self, view, prefix, locations):
        if not locations:
            return None
        s = view.settings()
        if s.get(OUTPUT_VIEW_SETTING) or s.get("claude_terminal"):
            return None
        pt = locations[0]
        if hasattr(view, "match_selector") and not view.match_selector(pt, self._SELECTOR):
            return None

        line_reg = view.line(pt)
        before = view.substr(sublime.Region(line_reg.begin(), pt))
        if not completion_context_at_line(before):
            return None

        root, fw = self._root_and_fw(view)
        if not root:
            return None

        items = completions_for_line(before, prefix, root, fw, caller_file=view.file_name())
        if not items:
            return None

        out = []
        has_ci = hasattr(sublime, "CompletionItem") and not isinstance(
            getattr(sublime, "CompletionItem", None), type(sublime)
        )
        for it in items:
            if has_ci and callable(getattr(sublime, "CompletionItem", None)):
                try:
                    ci = sublime.CompletionItem(
                        trigger=it["trigger"],
                        annotation=it["annotation"],
                        completion=it["insert"],
                        kind=getattr(sublime, "KIND_NAVIGATION", (5, "", "")),
                    )
                    out.append(ci)
                    continue
                except Exception:
                    pass
            out.append(["{}\t{}".format(it["trigger"], it["annotation"]), it["insert"]])
        return out
