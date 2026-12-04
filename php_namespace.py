"""Keep a PHP file's namespace right when the file moves.

PhpStorm fixes the namespace and every `use` of a class when you drag it into
another folder, and that is the moment people go back to PhpStorm. Sublime
gives us the event; composer.json gives us the PSR-4 map; the rest is here.

Everything in this module is a pure function over strings and paths so it can
be tested without an editor. The listener that calls it lives at the bottom.
"""
import json
import os
import re

import sublime
import sublime_plugin

from .constants import OUTPUT_VIEW_SETTING

# "namespace App\Models;" or "namespace App\Models {"
_NAMESPACE_RE = re.compile(r'^[ \t]*namespace[ \t]+([^;{\s]+)[ \t]*[;{]', re.MULTILINE)
# "class Foo", "final class Foo", "abstract class Foo", interface/trait/enum
_TYPE_RE = re.compile(
    r'^[ \t]*(?:(?:final|abstract|readonly)[ \t]+)*(class|interface|trait|enum)[ \t]+(\w+)',
    re.MULTILINE)

SKIP_DIRS = {"vendor", "node_modules", ".git", "storage", "var", "cache", "build", "dist"}


# ── composer PSR-4 ──────────────────────────────────────────────────────────

def psr4_map(root, read=None):
    """{namespace prefix: directory} from composer.json, longest prefix first.

    autoload-dev is included, because a test class moving between directories
    needs the same treatment as an app class.
    """
    read = read or _read_file
    raw = read(os.path.join(root, "composer.json"))
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []

    pairs = []
    for key in ("autoload", "autoload-dev"):
        section = data.get(key) or {}
        for prefix, paths in (section.get("psr-4") or {}).items():
            if isinstance(paths, str):
                paths = [paths]
            for path in paths:
                pairs.append((prefix, path.strip("/")))
    # longest directory first, so "src/Domain/" wins over "src/"
    pairs.sort(key=lambda p: len(p[1]), reverse=True)
    return pairs


def namespace_for_path(root, file_path, pairs=None, read=None):
    """The namespace PSR-4 says this file should declare, or None."""
    pairs = psr4_map(root, read) if pairs is None else pairs
    if not pairs:
        return None

    rel = os.path.relpath(file_path, root).replace(os.sep, "/")
    if rel.startswith(".."):
        return None
    directory = os.path.dirname(rel)

    for prefix, base in pairs:
        base_prefix = base + "/" if base else ""
        if directory == base or (base_prefix and directory.startswith(base_prefix)):
            tail = directory[len(base):].strip("/")
            namespace = prefix.rstrip("\\")
            if tail:
                namespace += "\\" + tail.replace("/", "\\")
            return namespace
        if not base and directory:
            return prefix.rstrip("\\") + "\\" + directory.replace("/", "\\")
    return None


# ── reading a file's own declarations ───────────────────────────────────────

def declared_namespace(source):
    match = _NAMESPACE_RE.search(source)
    return match.group(1) if match else None


def declared_type(source):
    """(kind, name) of the first class/interface/trait/enum, or (None, None)."""
    match = _TYPE_RE.search(source)
    return (match.group(1), match.group(2)) if match else (None, None)


def fqn(namespace, name):
    return "{}\\{}".format(namespace, name) if namespace else name


# ── rewriting ───────────────────────────────────────────────────────────────

def rewrite_declaration(source, new_namespace, new_type_name=None):
    """Set the file's own namespace, and optionally rename its type."""
    out = source
    if new_namespace:
        if _NAMESPACE_RE.search(out):
            out = _NAMESPACE_RE.sub(
                lambda m: m.group(0).replace(m.group(1), new_namespace, 1), out, count=1)
        else:
            # No declaration at all: put one after the opening tag.
            out = re.sub(r'^<\?php[ \t]*\r?\n',
                         lambda m: m.group(0) + "\nnamespace {};\n".format(new_namespace),
                         out, count=1)

    if new_type_name:
        kind, old_name = declared_type(out)
        if kind and old_name and old_name != new_type_name:
            out = re.sub(r'\b{}\b'.format(re.escape(old_name)), new_type_name, out)
    return out


def rewrite_references(source, old_fqn, new_fqn):
    """Point `use` statements and fully qualified mentions at the new name.

    Returns (new_source, number_of_replacements). Only whole FQNs are touched,
    so App\\Models\\User never matches App\\Models\\UserProfile.
    """
    if old_fqn == new_fqn:
        return source, 0
    # The optional leading backslash is PHP's root marker, so it is part of the
    # mention and kept; a backslash before *that* would mean a longer name.
    pattern = re.compile(
        r'(?<![\w\\])(\\?){}(?![\w\\])'.format(re.escape(old_fqn)))
    out, count = pattern.subn(lambda m: m.group(1) + new_fqn, source)
    return out, count


def find_referencing_files(root, old_fqn, walk=None, read=None, limit=2000):
    """Project files whose text mentions the old fully qualified name."""
    walk = walk or os.walk
    read = read or _read_file
    needle = old_fqn
    short = old_fqn.rsplit("\\", 1)[-1]
    hits = []
    seen = 0
    for dirpath, dirnames, filenames in walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if not name.endswith(".php"):
                continue
            seen += 1
            if seen > limit:
                return hits
            path = os.path.join(dirpath, name)
            body = read(path)
            if not body or short not in body:
                continue
            if needle in body:
                hits.append(path)
    return hits


def plan_move(root, old_path, new_path, read=None, walk=None):
    """What has to change after old_path became new_path.

    Returns a dict describing the work, or {"skip": reason} when there is
    nothing sensible to do. Nothing is written here.
    """
    read = read or _read_file
    if not new_path.endswith(".php"):
        return {"skip": "not a PHP file"}

    source = read(new_path)
    if source is None:
        return {"skip": "cannot read {}".format(new_path)}

    pairs = psr4_map(root, read)
    if not pairs:
        return {"skip": "composer.json has no psr-4 autoload map"}

    old_namespace = declared_namespace(source)
    new_namespace = namespace_for_path(root, new_path, pairs)
    if new_namespace is None:
        return {"skip": "{} is outside every psr-4 root".format(
            os.path.relpath(new_path, root))}

    kind, type_name = declared_type(source)
    if not type_name:
        return {"skip": "no class, interface, trait or enum declared"}

    new_type_name = os.path.splitext(os.path.basename(new_path))[0]
    renamed = new_type_name != type_name

    if old_namespace == new_namespace and not renamed:
        return {"skip": "namespace already matches the new location"}

    old = fqn(old_namespace, type_name)
    new = fqn(new_namespace, new_type_name)
    referencing = find_referencing_files(root, old, walk=walk, read=read) if old != new else []
    referencing = [p for p in referencing if os.path.abspath(p) != os.path.abspath(new_path)]

    return {
        "old_fqn": old,
        "new_fqn": new,
        "old_namespace": old_namespace,
        "new_namespace": new_namespace,
        "type_name": type_name,
        "new_type_name": new_type_name,
        "renamed": renamed,
        "kind": kind,
        "file": new_path,
        "referencing_files": referencing,
    }


def apply_move(plan, read=None, write=None):
    """Carry out a plan from plan_move. Returns what changed."""
    read = read or _read_file
    write = write or _write_file

    source = read(plan["file"])
    updated = rewrite_declaration(source, plan["new_namespace"],
                                  plan["new_type_name"] if plan["renamed"] else None)
    if updated != source:
        write(plan["file"], updated)

    changed = []
    for path in plan["referencing_files"]:
        body = read(path)
        if body is None:
            continue
        new_body, count = rewrite_references(body, plan["old_fqn"], plan["new_fqn"])
        if count:
            write(path, new_body)
            changed.append((path, count))
    return {"file": plan["file"], "references_updated": changed}


def _read_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def _write_file(path, body):
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)


# ── the editor side ─────────────────────────────────────────────────────────

SETTINGS_FILE = "ClaudeCode.sublime-settings"
SETTING_KEY = "fix_namespace_on_move"   # "ask" (default) | "always" | "never"

# view id -> the path we last saw it at, so on_post_move knows where it came from
_LAST_PATHS = {}


def remember_path(view):
    path = view.file_name()
    if path:
        _LAST_PATHS[view.id()] = path


def previous_path(view):
    return _LAST_PATHS.get(view.id())


def forget_path(view):
    _LAST_PATHS.pop(view.id(), None)


def composer_root(file_path, exists=os.path.exists):
    """Nearest directory at or above file_path that has a composer.json."""
    directory = os.path.dirname(file_path or "") or None
    seen = set()
    while directory and directory not in seen and directory != os.path.dirname(directory):
        seen.add(directory)
        if exists(os.path.join(directory, "composer.json")):
            return directory
        directory = os.path.dirname(directory)
    return None


def _project_root(view):
    """The root whose composer.json governs this file.

    A window folder only counts when the file is actually inside it. Falling
    back to folders[0] would read another project's psr-4 map, which is how a
    file opened from outside the project got told it had no autoload map.
    """
    path = view.file_name()
    if not path:
        return None

    window = view.window()
    folders = list(window.folders()) if window else []
    for folder in folders:
        if path.startswith(folder + os.sep) and os.path.exists(
                os.path.join(folder, "composer.json")):
            return folder

    root = composer_root(path)
    if root:
        return root

    for folder in folders:
        if path.startswith(folder + os.sep):
            return folder
    return None


def describe(plan):
    lines = ["{} → {}".format(plan["old_fqn"], plan["new_fqn"])]
    count = len(plan["referencing_files"])
    if count:
        lines.append("{} other file{} reference{} it.".format(
            count, "" if count == 1 else "s", "s" if count == 1 else ""))
    else:
        lines.append("Nothing else references it.")
    return "\n".join(lines)


def handle_move(view, old_path, setting=None, ask=None, run=None):
    """Offer to fix the namespace of a file that just moved. Returns the plan."""
    new_path = view.file_name()
    if not new_path or not old_path or old_path == new_path:
        return None

    settings = sublime.load_settings(SETTINGS_FILE)
    setting = setting or settings.get(SETTING_KEY, "ask")
    if setting == "never":
        return None

    root = _project_root(view)
    if not root:
        return None

    plan = plan_move(root, old_path, new_path)
    if plan.get("skip"):
        return plan

    if setting != "always":
        ask = ask or sublime.ok_cancel_dialog
        if not ask("PHPPilot: this file moved.\n\n{}\n\nUpdate them?".format(describe(plan)),
                   "Update"):
            return plan

    run = run or apply_move
    result = run(plan)
    total = sum(count for _path, count in result["references_updated"])
    sublime.status_message("PHPPilot: {} → {}, {} reference{} updated".format(
        plan["old_fqn"], plan["new_fqn"], total, "" if total == 1 else "s"))
    return plan


class PhpNamespaceMoveListener(sublime_plugin.EventListener):
    """Watch where PHP files live, and react when one of them moves."""

    def on_load_async(self, view):
        remember_path(view)

    def on_activated_async(self, view):
        if not view.settings().get(OUTPUT_VIEW_SETTING):
            remember_path(view)

    def on_post_save_async(self, view):
        remember_path(view)

    def on_close(self, view):
        forget_path(view)

    def on_post_move_async(self, view):
        old_path = previous_path(view)
        remember_path(view)
        name = view.file_name() or ""
        if not name.endswith(".php"):
            return
        try:
            handle_move(view, old_path)
        except Exception as e:
            print("[PHPPilot] namespace fix failed: {}".format(e))


class ClaudeFixNamespaceCommand(sublime_plugin.WindowCommand):
    """Make the open PHP file's namespace match where it now sits."""

    def is_enabled(self):
        view = self.window.active_view()
        return bool(view and (view.file_name() or "").endswith(".php"))

    def run(self):
        view = self.window.active_view()
        if not view or not view.file_name():
            return
        root = _project_root(view)
        if not root:
            sublime.status_message("PHPPilot: no project folder")
            return

        plan = plan_move(root, view.file_name(), view.file_name())
        if plan.get("skip"):
            sublime.status_message("PHPPilot: nothing to fix ({})".format(plan["skip"]))
            return
        if not sublime.ok_cancel_dialog(
                "PHPPilot: namespace does not match the file's location.\n\n{}\n\nUpdate them?"
                .format(describe(plan)), "Update"):
            return
        result = apply_move(plan)
        total = sum(count for _path, count in result["references_updated"])
        sublime.status_message("PHPPilot: {} → {}, {} reference{} updated".format(
            plan["old_fqn"], plan["new_fqn"], total, "" if total == 1 else "s"))
