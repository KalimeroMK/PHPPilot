"""Symfony, Yii2/Yii3, and extended PHP framework intelligence (stdlib only)."""
import json
import os
import re
import shlex

from . import laravel_artisan

_SKIP_DIRS = {"vendor", "node_modules", ".git", "var", "storage", "public", "web", "runtime"}

_TWIG_TAG = re.compile(
    r"""\{%\s*(?P<tag>extends|include|embed|import|from)\s+(?P<q>['"])(?P<arg>[^'"]+)(?P=q)"""
)
_SYMFONY_CALL = re.compile(
    r"""(?P<prefix>->\s*|::\s*)?\b(?P<name>renderView|generateUrl|redirectToRoute|getParameter|hasParameter|path|url|include)\s*\(\s*(?P<q>['"])(?P<arg>[^'"]+)(?P=q)"""
)
_YII_T = re.compile(
    r"""\bYii::t\s*\(\s*(?P<cq>['"])(?P<cat>[^'"]+)(?P=cq)\s*,\s*(?P<mq>['"])(?P<msg>[^'"]+)(?P=mq)"""
)
_YII_URL = re.compile(
    r"""\bUrl::(?:to|toRoute)\s*\(\s*\[?\s*(?P<q>['"])(?P<arg>[^'"]+)(?P=q)"""
)
_YII_ALIAS = re.compile(
    r"""(?P<q>['"])(?P<arg>@(?:app|common|frontend|backend|console| webroot)/[^'"]+)(?P=q)"""
)


def detect_php_framework(root, exists=os.path.exists):
    """Return 'laravel' | 'symfony' | 'yii3' | 'yii2' | None."""
    check_file = os.path.isfile if exists is os.path.exists else exists
    if check_file(os.path.join(root, "artisan")):
        return "laravel"
    if check_file(os.path.join(root, "bin", "console")):
        return "symfony"
    if check_file(os.path.join(root, "yii")) or check_file(os.path.join(root, "yii.bat")):
        composer_check = os.path.join(root, "composer.json")
        if exists(composer_check):
            try:
                with open(composer_check, encoding="utf-8") as f:
                    if "yiisoft/yii-runner" in f.read():
                        return "yii3"
            except OSError:
                pass
        return "yii2"

    composer = os.path.join(root, "composer.json")
    if exists(composer):
        try:
            with open(composer, encoding="utf-8") as f:
                body = f.read()
        except OSError:
            return None
        if "laravel/framework" in body:
            return "laravel"
        if "symfony/framework-bundle" in body or "symfony/http-kernel" in body:
            return "symfony"
        if "yiisoft/yii-runner" in body:
            return "yii3"
        if "yiisoft/yii2" in body:
            return "yii2"
    return None


def call_at_extended(text, point):
    """Match Symfony Twig/Controller and Yii2/Yii3 helper calls at `point`."""
    for m in _TWIG_TAG.finditer(text):
        s, e = m.span("arg")
        if s <= point <= e:
            return "twig_template", m.group("arg")

    for m in _YII_T.finditer(text):
        s1, e1 = m.span("cat")
        s2, e2 = m.span("msg")
        if (s1 <= point <= e1) or (s2 <= point <= e2):
            return "yii_t", "{}::{}".format(m.group("cat"), m.group("msg"))

    for m in _YII_URL.finditer(text):
        s, e = m.span("arg")
        if s <= point <= e:
            return "yii_route", m.group("arg")

    for m in _YII_ALIAS.finditer(text):
        s, e = m.span("arg")
        if s <= point <= e:
            return "yii_alias", m.group("arg")

    for m in _SYMFONY_CALL.finditer(text):
        s, e = m.span("arg")
        if not (s <= point <= e):
            continue
        name = m.group("name")
        prefix = m.group("prefix") or ""
        if name == "renderView":
            return "render", m.group("arg")
        if name in ("generateUrl", "redirectToRoute") and prefix:
            return "symfony_route", m.group("arg")
        if name in ("getParameter", "hasParameter") and prefix:
            return "symfony_param", m.group("arg")
        if name in ("path", "url") and not prefix:
            return "symfony_route", m.group("arg")
        if name == "include" and not prefix:
            return "twig_template", m.group("arg")

    return None


def _studly(word):
    return "".join(p[:1].upper() + p[1:] for p in re.split(r"[-_]", word) if p)


def _kebab_from_studly(word):
    return re.sub(r"(?<!^)(?=[A-Z])", "-", word).lower()


def _join_uri(*parts):
    segs = []
    for p in parts:
        for seg in (p or "").strip("/").split("/"):
            if seg:
                segs.append(seg)
    return "/" + "/".join(segs)


def resolve_yii_alias(arg, root, exists=os.path.exists):
    mapping = {
        "@app/": root + os.sep,
        "@common/": os.path.join(root, "common") + os.sep,
        "@frontend/": os.path.join(root, "frontend") + os.sep,
        "@backend/": os.path.join(root, "backend") + os.sep,
        "@console/": os.path.join(root, "console") + os.sep,
    }
    for prefix, base in mapping.items():
        if arg.startswith(prefix):
            cand = os.path.normpath(base + arg[len(prefix):])
            if exists(cand):
                return [{"path": cand, "line": 0}]
            if not cand.endswith(".php") and exists(cand + ".php"):
                return [{"path": cand + ".php", "line": 0}]
    return []


def resolve_extended(
    kind,
    arg,
    root,
    framework="laravel",
    caller_file=None,
    exists=os.path.exists,
    read=None,
    walk=None,
    glob_files=None,
):
    """Resolve Symfony, Yii2/Yii3, and modular Laravel references."""
    if read is None:
        def read(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read()
    if walk is None:
        walk = os.walk

    if kind == "yii_alias" or (isinstance(arg, str) and arg.startswith("@") and framework in ("yii2", "yii3")):
        hit = resolve_yii_alias(arg, root, exists)
        if hit:
            return hit

    # Symfony Twig templates
    if kind == "twig_template" or (kind == "render" and (framework == "symfony" or arg.endswith(".twig"))):
        candidates = []
        if arg.startswith("@") and "/" in arg:
            bundle, sub = arg[1:].split("/", 1)
            candidates.append(os.path.join(root, "templates", "bundles", bundle + "Bundle", sub))
            candidates.append(os.path.join(root, "templates", sub))
        else:
            candidates.append(os.path.join(root, "templates", arg))
            candidates.append(os.path.join(root, "app", "Resources", "views", arg))
        return [{"path": c, "line": 0} for c in candidates if exists(c)]

    # Symfony named routes (#[Route(..., name: '...')] or config/routes*.yaml)
    if kind == "symfony_route" or (kind == "route" and framework == "symfony"):
        out = []
        for r in symfony_routes(root, read=read, walk=walk, exists=exists):
            if r.get("name") == arg and r.get("full_path"):
                out.append({"path": r["full_path"], "line": r.get("line", 0)})
        return out

    # Symfony container parameters
    if kind == "symfony_param":
        yaml_files = [os.path.join(root, "config", "services.yaml")]
        pkg_dir = os.path.join(root, "config", "packages")
        if exists(pkg_dir):
            for dirpath, _dirs, files in walk(pkg_dir):
                for fn in sorted(files):
                    if fn.endswith((".yaml", ".yml")):
                        yaml_files.append(os.path.join(dirpath, fn))
        pat = re.compile(r"^\s*['\"]?%s['\"]?\s*:" % re.escape(arg))
        out = []
        for yp in yaml_files:
            if not exists(yp):
                continue
            try:
                lines = read(yp).splitlines()
            except OSError:
                continue
            for idx, ln in enumerate(lines):
                if pat.search(ln):
                    out.append({"path": yp, "line": idx + 1})
        return out

    # Yii controller-aware views
    if kind in ("render", "renderPartial", "renderAjax") and framework in ("yii2", "yii3"):
        view_rel = arg if arg.endswith(".php") else arg + ".php"
        candidates = []
        if arg.startswith("//"):
            candidates.append(os.path.join(root, "views", view_rel.lstrip("/")))
        elif arg.startswith("/"):
            candidates.append(os.path.join(root, "views", view_rel.lstrip("/")))
        elif caller_file:
            base = os.path.basename(caller_file)
            if base.endswith("Controller.php"):
                ctrl_id = _kebab_from_studly(base[:-14])
                app_dir = os.path.dirname(os.path.dirname(caller_file))
                candidates.append(os.path.join(app_dir, "views", ctrl_id, view_rel))
                candidates.append(os.path.join(root, "views", ctrl_id, view_rel))
                candidates.append(os.path.join(root, "resources", "views", ctrl_id, view_rel))
        for cand in candidates:
            if exists(cand):
                return [{"path": cand, "line": 0}]

        # Fallback search across views/ directories
        target_name = os.path.basename(view_rel)
        hits = []
        for vdir in ("views", "resources/views", "frontend/views", "backend/views"):
            start = os.path.join(root, vdir)
            if exists(start):
                if glob_files is not None:
                    for p in sorted(glob_files(start, target_name)):
                        hits.append({"path": p, "line": 0})
                else:
                    for dirpath, _dirs, files in walk(start):
                        if target_name in files:
                            hits.append({"path": os.path.join(dirpath, target_name), "line": 0})
        return hits

    # Yii::t('cat', 'message')
    if kind == "yii_t" and "::" in arg:
        cat, msg = arg.split("::", 1)
        out = []
        msg_pat = re.compile(r"""['"]%s['"]\s*=>""" % re.escape(msg))
        for mroot_rel in ("messages", "common/messages", "frontend/messages", "backend/messages"):
            mroot = os.path.join(root, mroot_rel)
            if not exists(mroot):
                continue
            for dirpath, _dirs, files in walk(mroot):
                target_fn = cat.replace("/", os.sep) + ".php"
                cand = os.path.join(dirpath, os.path.basename(target_fn))
                if os.path.basename(target_fn) in files and exists(cand):
                    lineno = 0
                    try:
                        for i, ln in enumerate(read(cand).splitlines()):
                            if msg_pat.search(ln):
                                lineno = i + 1
                                break
                    except OSError:
                        pass
                    out.append({"path": cand, "line": lineno})
        return out

    # Yii Url::to(['order-item/view'])
    if kind == "yii_route":
        cleaned = arg.strip("/")
        parts = [p for p in cleaned.split("/") if p]
        if len(parts) >= 2:
            ctrl_id, action_id = parts[-2], parts[-1]
        elif len(parts) == 1:
            ctrl_id, action_id = parts[0], "index"
        else:
            return []
        ctrl_file_name = _studly(ctrl_id) + "Controller.php"
        action_method = "action" + _studly(action_id)
        action_pat = re.compile(r"\bfunction\s+%s\s*\(" % re.escape(action_method))
        out = []
        for dirpath, dirs, files in walk(root):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            if ctrl_file_name in files:
                full = os.path.join(dirpath, ctrl_file_name)
                lineno = 0
                try:
                    for i, ln in enumerate(read(full).splitlines()):
                        if action_pat.search(ln):
                            lineno = i + 1
                            break
                except OSError:
                    pass
                out.append({"path": full, "line": lineno})
        return out

    return []


_ROUTE_ATTR = re.compile(r"#\[(?:[\w\\]*\\)?Route\s*\((?P<args>.*?)\)\]")
_YAML_TOP_KEY = re.compile(r"^(?P<name>[A-Za-z0-9_.\-]+)\s*:\s*$")


def _parse_route_attr_args(args_str):
    path_val = ""
    name_val = ""
    methods = []

    m_named_path = re.search(r"""\bpath\s*:\s*['"]([^'"]*)['"]""", args_str)
    if m_named_path:
        path_val = m_named_path.group(1)
    else:
        m_pos = re.match(r"""^\s*['"]([^'"]*)['"]""", args_str)
        if m_pos:
            path_val = m_pos.group(1)

    m_name = re.search(r"""\bname\s*:\s*['"]([^'"]*)['"]""", args_str)
    if m_name:
        name_val = m_name.group(1)

    m_methods = re.search(r"""\bmethods\s*:\s*\[([^\]]*)\]""", args_str)
    if m_methods:
        methods = [x.upper() for x in re.findall(r"""['"]([^'"]+)['"]""", m_methods.group(1))]
    else:
        m_single = re.search(r"""\bmethods\s*:\s*['"]([^'"]+)['"]""", args_str)
        if m_single:
            methods = [m_single.group(1).upper()]

    return path_val, name_val, methods


def symfony_routes(root, read=None, walk=None, exists=os.path.exists):
    """Parse Symfony PHP 8 #[Route] controller attributes and config/routes*.yaml."""
    if read is None:
        def read(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read()
    if walk is None:
        walk = os.walk

    routes = []
    src_dir = os.path.join(root, "src")
    if exists(src_dir):
        for dirpath, dirs, files in walk(src_dir):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            for fn in sorted(files):
                if not fn.endswith(".php"):
                    continue
                full = os.path.join(dirpath, fn)
                try:
                    lines = read(full).splitlines()
                except OSError:
                    continue
                if "Route" not in "\n".join(lines):
                    continue

                class_prefix = ""
                class_name_prefix = ""
                ctrl_short = fn[:-4]
                pending_attrs = []

                for idx, ln in enumerate(lines):
                    for am in _ROUTE_ATTR.finditer(ln):
                        p_val, n_val, meths = _parse_route_attr_args(am.group("args"))
                        pending_attrs.append((idx + 1, p_val, n_val, meths))

                    cm = re.search(r"\bclass\s+(\w+)", ln)
                    if cm:
                        ctrl_short = cm.group(1)
                        if pending_attrs:
                            _, class_prefix, class_name_prefix, _ = pending_attrs[-1]
                            pending_attrs = []
                        continue

                    fm = re.search(r"public\s+function\s+(\w+)\s*\(", ln)
                    if fm and pending_attrs:
                        method_name = fm.group(1)
                        for attr_line, p_val, n_val, meths in pending_attrs:
                            uri = _join_uri(class_prefix, p_val)
                            rname = (class_name_prefix + n_val) if n_val else ""
                            verb = "|".join(meths) if meths else "ANY"
                            routes.append({
                                "file": fn,
                                "full_path": full,
                                "line": attr_line,
                                "verb": verb,
                                "uri": uri,
                                "prefix": class_prefix,
                                "name": rname,
                                "action": "{}::{}".format(ctrl_short, method_name),
                                "module": "",
                            })
                        pending_attrs = []

    # Also parse config/routes.yaml and config/routes/*.yaml
    yaml_candidates = [os.path.join(root, "config", "routes.yaml")]
    routes_dir = os.path.join(root, "config", "routes")
    if exists(routes_dir):
        for dirpath, _dirs, files in walk(routes_dir):
            for fn in sorted(files):
                if fn.endswith((".yaml", ".yml")):
                    yaml_candidates.append(os.path.join(dirpath, fn))

    for yp in yaml_candidates:
        if not exists(yp):
            continue
        try:
            lines = read(yp).splitlines()
        except OSError:
            continue
        cur_name = None
        cur_line = 0
        cur_path = ""
        cur_ctrl = ""
        cur_methods = "ANY"

        def flush_yaml():
            if cur_name and cur_path:
                routes.append({
                    "file": os.path.basename(yp),
                    "full_path": yp,
                    "line": cur_line,
                    "verb": cur_methods,
                    "uri": cur_path if cur_path.startswith("/") else "/" + cur_path,
                    "prefix": "",
                    "name": cur_name,
                    "action": cur_ctrl.split("\\")[-1],
                    "module": "",
                })

        for idx, ln in enumerate(lines):
            if not ln.strip() or ln.lstrip().startswith("#"):
                continue
            tm = _YAML_TOP_KEY.match(ln)
            if tm and tm.group(1) != "controllers":
                flush_yaml()
                cur_name = tm.group(1)
                cur_line = idx + 1
                cur_path = ""
                cur_ctrl = ""
                cur_methods = "ANY"
                continue
            if cur_name:
                mp = re.match(r"^\s+path\s*:\s*(.+)$", ln)
                if mp:
                    cur_path = mp.group(1).strip().strip("'\"")
                mc = re.match(r"^\s+controller\s*:\s*(.+)$", ln)
                if mc:
                    cur_ctrl = mc.group(1).strip().strip("'\"")
                mm = re.match(r"^\s+methods\s*:\s*(.+)$", ln)
                if mm:
                    raw_m = mm.group(1).strip().strip("[]")
                    cur_methods = "|".join(x.strip().strip("'\"").upper() for x in raw_m.split(",") if x.strip())
        flush_yaml()

    return routes


_PHP_TO_COL_TYPE = {
    "int": "integer",
    "string": "string",
    "bool": "boolean",
    "float": "float",
    "array": "json",
    "DateTimeImmutable": "datetime_immutable",
    "DateTime": "datetime",
}


def enrich_model_summary(out, src):
    """Add Doctrine ORM (#[ORM\\...]) and Yii ActiveRecord metadata into `model_summary` dict."""
    if "class" not in out:
        cm = re.search(r"\b(?:final\s+|abstract\s+|readonly\s+)*class\s+(\w+)", src)
        if cm:
            out["class"] = cm.group(1)

    # 1. Doctrine #[ORM\Table(name: '...')] or @ORM\Table(name="...")
    if "table" not in out:
        dm = re.search(r"""#\[(?:ORM\\)?Table\s*\([^]]*?\bname\s*:\s*['"]([^'"]+)['"]""", src)
        if not dm:
            dm = re.search(r"""@ORM\\Table\s*\([^)]*?\bname\s*=\s*['"]([^'"]+)['"]""", src)
        if dm:
            out["table"] = dm.group(1)

    # 2. Yii ActiveRecord tableName()
    if "table" not in out:
        ym = re.search(
            r"""function\s+tableName\s*\([^)]*\)\s*\{[^}]*?return\s+['"]([^'"]+)['"]""",
            src,
            re.S,
        )
        if ym:
            raw_tbl = ym.group(1).strip()
            raw_tbl = re.sub(r"^\{\{%?", "", raw_tbl)
            raw_tbl = re.sub(r"\}\}$", "", raw_tbl)
            out["table"] = raw_tbl

    # 3. Doctrine property attributes -> columns & relations
    lines = src.splitlines()
    attr_buf = []
    columns = list(out.get("columns") or [])
    existing_rels = {r["name"] for r in out.get("relations", [])}

    for ln in lines:
        stripped = ln.strip()
        if stripped.startswith("#[") or stripped.startswith("* @ORM\\") or stripped.startswith("/**") or stripped.startswith("*/"):
            attr_buf.append(stripped)
            continue
        pm = re.match(
            r"^(?:public|protected|private)\s+(?:readonly\s+)?(?P<ptype>[?\w\\|]+)?\s*\$(?P<prop>\w+)",
            stripped,
        )
        if pm and attr_buf:
            joined_attrs = " ".join(attr_buf)
            prop_name = pm.group("prop")
            ptype = (pm.group("ptype") or "").strip()
            nullable_php = ptype.startswith("?") or "null" in ptype.split("|")
            clean_ptype = ptype.lstrip("?").split("|")[0].split("\\")[-1]

            if "Column" in joined_attrs:
                tm = re.search(r"""\btype\s*[:=]\s*['"]([^'"]+)['"]""", joined_attrs)
                col_type = tm.group(1) if tm else _PHP_TO_COL_TYPE.get(clean_ptype, clean_ptype or "string")
                lm = re.search(r"""\blength\s*[:=]\s*(\d+)""", joined_attrs)
                if lm:
                    col_type = "{}({})".format(col_type, lm.group(1))
                col_entry = {"name": prop_name, "type": col_type}
                if re.search(r"#\[(?:ORM\\)?Id\b|@ORM\\Id\b", joined_attrs):
                    col_entry["pk"] = True
                nm = re.search(r"\bnullable\s*[:=]\s*(true|false)", joined_attrs, re.I)
                if nm:
                    if nm.group(1).lower() == "true":
                        col_entry["nullable"] = True
                elif nullable_php and not col_entry.get("pk"):
                    col_entry["nullable"] = True
                if re.search(r"\bunique\s*[:=]\s*true", joined_attrs, re.I):
                    col_entry["unique"] = True
                columns.append(col_entry)

            rm = re.search(
                r"(?:#\[(?:ORM\\)?|@ORM\\)(?P<rkind>ManyToOne|OneToMany|ManyToMany|OneToOne)\s*\((?P<rargs>[^)\]]*)",
                joined_attrs,
            )
            if rm and prop_name not in existing_rels:
                rargs = rm.group("rargs")
                tm_ent = re.search(r"targetEntity\s*[:=]\s*([\w\\]+)", rargs)
                target = tm_ent.group(1).split("\\")[-1] if tm_ent else clean_ptype
                out["relations"].append({
                    "name": prop_name,
                    "kind": rm.group("rkind"),
                    "target": target,
                })
                existing_rels.add(prop_name)

            attr_buf = []
        elif stripped:
            attr_buf = []

    if columns:
        out["columns"] = columns

    # 4. Yii ActiveRecord getRelation() -> hasOne / hasMany
    yii_rel_re = re.compile(
        r"public\s+function\s+get(?P<rname>[A-Z]\w*)\s*\([^)]*\)[^{]*\{[^}]*?\$this->(?P<rkind>hasOne|hasMany)\s*\(\s*(?P<target>[\w\\]+)",
        re.S,
    )
    for m in yii_rel_re.finditer(src):
        raw_name = m.group("rname")
        rel_name = raw_name[0].lower() + raw_name[1:]
        if rel_name not in existing_rels:
            out["relations"].append({
                "name": rel_name,
                "kind": m.group("rkind"),
                "target": m.group("target").split("\\")[-1],
            })
            existing_rels.add(rel_name)

    return out


def run_framework_console(root, framework, sub, arg="", command_override="", timeout=20, runner=None):
    """Execute Symfony `bin/console` or Yii `./yii` commands and return (body, err)."""
    runner = runner or laravel_artisan._default_run
    if framework == "symfony":
        base_cmd = command_override or "php bin/console"
        if sub in ("routes", "route", "debug:router"):
            argv = shlex.split(base_cmd) + ["debug:router", "--format=json"]
            code, out, err = runner(root, argv, timeout)
            if code != 0:
                return "", (err or out or "bin/console debug:router failed").strip()
            payload = laravel_artisan._json_payload(out)
            if isinstance(payload, dict):
                rows = []
                for rname, rinfo in payload.items():
                    if not isinstance(rinfo, dict):
                        continue
                    rows.append({
                        "verb": rinfo.get("method") or "ANY",
                        "uri": rinfo.get("path") or "",
                        "name": rname,
                        "action": ((rinfo.get("defaults") or {}).get("_controller") or "").split("\\")[-1],
                        "file": "console",
                        "line": "",
                        "prefix": "",
                        "module": "",
                    })
                return json.dumps(rows, indent=2)[:8000], ""
            return out[:8000], ""
        cmd_args = [sub] + (arg.split() if arg else [])
        code, out, err = runner(root, shlex.split(base_cmd) + cmd_args, timeout)
        return (out[:8000] if code == 0 else ""), ("" if code == 0 else (err or out).strip())

    if framework in ("yii2", "yii3"):
        base_cmd = command_override or "php yii"
        cmd_args = [sub] + (arg.split() if arg else [])
        code, out, err = runner(root, shlex.split(base_cmd) + cmd_args, timeout)
        return (out[:8000] if code == 0 else ""), ("" if code == 0 else (err or out).strip())

    return "", "Unsupported console framework: {}".format(framework)
