"""Shared helpers for the onbelay scripts. Python >= 3.8, standard library only."""
import codecs
import copy
import datetime
import difflib
import glob as globmod
import hashlib
import json
import os
import re
import subprocess
import sys

KIT = "onbelay"
CONFIG_NAME = KIT + ".config.json"
STATE_DIRNAME = "." + KIT
ENV_PREFIX = KIT.upper()
HERE = os.path.dirname(os.path.abspath(__file__))

TIERS = ["LIGHT", "UI", "STANDARD", "DEEP"]
STATES = ["ready", "blocked", "held", "done"]
CARD_KINDS = ["business", "money", "scope", "permission", "guard"]
CARD_SECTIONS = ["Question", "Blocks", "Example", "Options", "Recommendation",
                 "Default", "Answer", "Applied"]
ALWAYS_LOCAL_HOSTS = ["localhost", "127.0.0.1", "*.local", "::1"]

DEFAULTS = {
    "version": 1,
    "base_branch": "main",
    "protected_branches": ["main", "master", "release/*"],
    "commands": {},
    "tiers": {"default": "STANDARD", "floor": []},
    "models": {
        "LIGHT": {"class": "fast", "effort": "medium"},
        "UI": {"class": "balanced", "effort": "high"},
        "STANDARD": {"class": "balanced", "effort": "high"},
        "DEEP": {"class": "strong", "effort": "high"},
    },
    "model_aliases": {"fast": "haiku", "balanced": "sonnet", "strong": "opus"},
    "docs": {"map": []},
    "protect": {
        "packs": ["stripe", "database-url", "git-protected", "process", "infra"],
        "extra_packs": [],
        "hosts": {"local": [], "staging": [], "production": []},
        "mcp_env": {},
    },
    "away": {"max_continues": 25, "max_minutes": 120, "spend_cmd": None, "max_spend": None,
             "build_found_work": False},
}


class UsageError(Exception):
    """Bad arguments or unusable input: exit 2."""


class ConfigError(Exception):
    """The config file is missing a required key, has an unknown one, or is not JSON."""


# ---------- small utilities ----------

def blen(text):
    return len(text.encode("utf-8"))


def read_text(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def write_text(path, text):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def iso_minute(dt):
    return dt.strftime("%Y-%m-%dT%H:%MZ")


def iso_second(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(text):
    """Parse 2026-01-12T15:00Z or 2026-01-12T15:00:00Z (strptime: fromisoformat rejects Z before 3.11)."""
    text = text.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%MZ", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return datetime.datetime.strptime(text, fmt).replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            pass
    raise ValueError("not a UTC time: %r" % text)


def slugify(text, limit=40):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:limit].strip("-")


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for key, val in over.items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], val)
        else:
            out[key] = copy.deepcopy(val)
    return out


def emit_json(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


# ---------- globs: * is one path segment, ** is any depth, a trailing / is the whole folder ----------

_GLOB_CACHE = {}


def glob_normal(pattern):
    """`dir/` means everything under dir; a leading ./ or / is the project root."""
    out = pattern
    while out.startswith("./"):
        out = out[2:]
    out = out.lstrip("/")
    if out.endswith("/"):
        out += "**"
    return out


def glob_regex(pattern):
    if pattern in _GLOB_CACHE:
        return _GLOB_CACHE[pattern]
    key = pattern
    pattern = glob_normal(pattern)
    out = []
    i, n = 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif ch == "*":
            out.append("[^/]*")
            i += 1
        elif ch == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(ch))
            i += 1
    rx = re.compile("^" + "".join(out) + "$")
    _GLOB_CACHE[key] = rx
    return rx


def glob_match(pattern, path):
    path = path.replace(os.sep, "/")
    if path.startswith("./"):
        path = path[2:]
    return bool(glob_regex(pattern).match(path))


def project_files(root):
    """Paths git sees under root (tracked, plus untracked ones not ignored); None outside git."""
    try:
        proc = subprocess.run(["git", "-C", root, "ls-files", "-z", "--cached", "--others",
                               "--exclude-standard"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    names = proc.stdout.decode("utf-8", "surrogateescape").split("\0")
    return sorted(set(n for n in names if n))


def _wider(glob):
    """The whole-folder form of a glob that may have meant one: lib/auth/* or app/api -> .../**."""
    if glob.endswith("/*"):
        return glob + "*"
    last = glob.rstrip("/").rsplit("/", 1)[-1]
    if glob and not glob.endswith("/") and not any(ch in last for ch in "*?[."):
        return glob + "/**"
    return None


def glob_report(config, files):
    """One row per tiers.floor glob and docs.map code glob: how many files match, a sample file
    and the tier tier.py gives that sample. config is merged over DEFAULTS."""
    rows = []
    entries = [("tiers.floor[%d]" % i, r.get("glob", ""), r.get("tier"))
               for i, r in enumerate(config["tiers"].get("floor", []))]
    entries += [("docs.map[%d].code" % i, e.get("code", ""), None)
                for i, e in enumerate(config.get("docs", {}).get("map", []))]
    for where, glob, tier in entries:
        hits = [f for f in files if glob_match(glob, f)]
        row = {"where": where, "glob": glob, "tier": tier, "count": len(hits),
               "sample": hits[0] if hits else None, "sample_tier": None, "wider": None, "wider_count": 0}
        if hits:
            row["sample_tier"] = file_tier(config, hits[0])
        alt = _wider(glob)
        if alt:
            more = sum(1 for f in files if glob_match(alt, f))
            if more > len(hits):
                row["wider"], row["wider_count"] = alt, more
        rows.append(row)
    return rows


def glob_line(row):
    if not row["count"]:
        text = "%s %s matches no file" % (row["where"], row["glob"])
        if row["wider"]:
            text += "; for the whole folder write %s (%d files)" % (row["wider"], row["wider_count"])
        return text
    text = "%s %s -> %s" % (row["where"], row["glob"], row["sample"])
    if row["sample_tier"]:
        text += " is %s" % row["sample_tier"]
    text += " (%d file%s match)" % (row["count"], "" if row["count"] == 1 else "s")
    if row["wider"]:
        text += "; %s would cover %d" % (row["wider"], row["wider_count"])
    return text


# ---------- root, config, state ----------

def find_root(explicit=None, start=None):
    """--root wins; else walk up from start (hook cwd or cwd) to a folder holding the config."""
    if explicit:
        return os.path.abspath(explicit)
    cur = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.isfile(os.path.join(cur, CONFIG_NAME)):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def schema_path():
    return os.path.join(HERE, "config.schema.json")


def load_config(root, strict=True):
    """Return the config merged over DEFAULTS. root None means defaults only."""
    if not root:
        return copy.deepcopy(DEFAULTS)
    path = os.path.join(root, CONFIG_NAME)
    if not os.path.isfile(path):
        return copy.deepcopy(DEFAULTS)
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise ConfigError("%s: %s" % (path, exc))
    if strict:
        errors = validate_schema(data, read_json(schema_path()))
        if errors:
            raise ConfigError("%s: %s" % (path, "; ".join(errors)))
    if not isinstance(data, dict):
        raise ConfigError("%s: not an object" % path)
    return deep_merge(DEFAULTS, data)


def file_at(root, ref, rel):
    """Text of rel (relative to root) as committed at ref, or None when ref has no such file."""
    rc, _ = git(["rev-parse", "--verify", "--quiet", ref + "^{commit}"], cwd=root)
    if rc != 0:
        raise UsageError("unknown ref %s" % ref)
    spec = "%s:./%s" % (ref, rel)
    rc, _ = git(["cat-file", "-e", spec], cwd=root)
    if rc != 0:
        return None
    try:
        out = subprocess.run(["git", "show", spec], cwd=root, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True)
    except OSError as exc:
        raise UsageError("git not runnable: %s" % exc)
    if out.returncode != 0:
        raise UsageError("git show %s failed: %s" % (spec, out.stderr.strip()))
    return out.stdout


def config_at(root, ref):
    """The config as committed at ref, merged over DEFAULTS; DEFAULTS when ref has none.
    Gates given --base read their rules here, so a change cannot loosen the gate judging it."""
    text = file_at(root, ref, CONFIG_NAME)
    if text is None:
        return copy.deepcopy(DEFAULTS)
    where = "%s:%s" % (ref, CONFIG_NAME)
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ConfigError("%s: %s" % (where, exc))
    errors = validate_schema(data, read_json(schema_path()))
    if errors:
        raise ConfigError("%s: %s" % (where, "; ".join(errors)))
    if not isinstance(data, dict):
        raise ConfigError("%s: not an object" % where)
    return deep_merge(DEFAULTS, data)


def gate_config(args, root):
    """--base REF: the config at REF. Otherwise (--files-from, local runs) the working tree's."""
    base = getattr(args, "base", None)
    return config_at(root, base) if base else load_config(root)


def git(args, cwd=None, check=False):
    """Run git; return (returncode, stdout stripped). Never raises on a non-zero exit unless check."""
    try:
        proc = subprocess.run(["git"] + list(args), cwd=cwd, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True)
    except OSError as exc:
        if check:
            raise UsageError("git not runnable: %s" % exc)
        return 127, ""
    if check and proc.returncode != 0:
        raise UsageError("git %s failed: %s" % (" ".join(args), proc.stderr.strip()))
    return proc.returncode, proc.stdout.strip()


def main_worktree(root):
    """State sits in the main worktree, so a lane worktree shares the ledger and cards."""
    rc, out = git(["rev-parse", "--git-common-dir"], cwd=root)
    if rc != 0 or not out:
        return root
    common = out if os.path.isabs(out) else os.path.normpath(os.path.join(root, out))
    if os.path.basename(common) == ".git":
        return os.path.dirname(common)
    return root


def state_dir(root):
    return os.path.join(main_worktree(root), STATE_DIRNAME)


def away_active(state):
    if os.environ.get(ENV_PREFIX + "_AWAY") == "1":
        return True
    return bool(state) and os.path.isfile(os.path.join(state, "away.json"))


# ---------- minimal JSON Schema (the subset config.schema.json uses) ----------

_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def validate_schema(value, schema, where="$", root=None):
    root = root if root is not None else schema
    if "$ref" in schema:
        ref = schema["$ref"]
        node = root
        for part in ref.lstrip("#/").split("/"):
            node = node[part]
        return validate_schema(value, node, where, root)
    errors = []
    types = schema.get("type")
    if types is not None:
        types = types if isinstance(types, list) else [types]
        if not any(_TYPES[t](value) for t in types):
            return ["%s: expected %s" % (where, "|".join(types))]
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: %r not one of %s" % (where, value, schema["enum"]))
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        errors.append("%s: %r does not match %s" % (where, value, schema["pattern"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool) and "minimum" in schema:
        if value < schema["minimum"]:
            errors.append("%s: below %s" % (where, schema["minimum"]))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append("%s: fewer than %d items" % (where, schema["minItems"]))
        if "items" in schema:
            for idx, item in enumerate(value):
                errors.extend(validate_schema(item, schema["items"], "%s[%d]" % (where, idx), root))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s: missing %s" % (where, key))
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            sub = "%s.%s" % (where, key)
            if key in props:
                errors.extend(validate_schema(item, props[key], sub, root))
            elif extra is False:
                errors.append("%s: unknown key" % sub)
            elif isinstance(extra, dict):
                errors.extend(validate_schema(item, extra, sub, root))
    return errors


# ---------- config errors a person can fix from the message alone ----------

def _schema_at(schema, parts):
    """The schema node at a $.a.b[0].c path (the key itself last), or None."""
    node = schema
    for part in parts:
        while isinstance(node, dict) and "$ref" in node:
            ref = node["$ref"]
            node = schema
            for piece in ref.lstrip("#/").split("/"):
                node = node[piece]
        if part == "[]":
            node = node.get("items") if isinstance(node, dict) else None
        else:
            props = node.get("properties", {}) if isinstance(node, dict) else {}
            node = props.get(part)
        if node is None:
            return None
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        node = schema
        for piece in ref.lstrip("#/").split("/"):
            node = node[piece]
    return node


def schema_hint(error, schema):
    """A fix for one validate_schema message, or ''."""
    match = re.match(r"^\$(\S*): unknown key$", error)
    if not match:
        return ""
    parts = [p for p in re.split(r"\.|(\[\d+\])", match.group(1)) if p]
    parts = ["[]" if p.startswith("[") else p for p in parts]
    key, parent = parts[-1], _schema_at(schema, parts[:-1])
    allowed = list((parent or {}).get("properties", {}))
    if not allowed:
        return ""
    near = difflib.get_close_matches(key, allowed, n=1)
    hint = "allowed here: %s" % ", ".join(allowed)
    return ("did you mean %s? " % near[0] if near else "") + hint


def json_hint(text, exc):
    """A fix for a JSON syntax error: comments and trailing commas are the usual hand edits."""
    lines = text.splitlines()
    for num, line in enumerate(lines, 1):
        bare = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
        if "//" in bare or "/*" in bare or bare.lstrip().startswith("#"):
            return "line %d: JSON allows no comments; delete the comment" % num
    lineno = getattr(exc, "lineno", None)
    before = text[:getattr(exc, "pos", 0)].rstrip()
    if before.endswith(",") and "Expecting" in str(exc):
        return "line %d: delete the comma before the closing bracket" % (before.count("\n") + 1)
    if lineno:
        return "line %d column %d: fix the JSON there" % (lineno, getattr(exc, "colno", 0))
    return ""


def config_problems(path):
    """(data or None, [message]) for the config at path; each message ends with its fix."""
    try:
        text = read_text(path)
    except (OSError, ValueError) as exc:
        return None, ["%s: cannot read: %s" % (path, exc)]
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, ["%s is not valid JSON (%s); %s" % (os.path.basename(path), exc, json_hint(text, exc))]
    schema = read_json(schema_path())
    out = []
    for err in validate_schema(data, schema):
        hint = schema_hint(err, schema)
        out.append(err + ("; " + hint if hint else ""))
    return data, out


# ---------- frontmatter ----------

def _scalar(raw):
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        inner = raw[1:-1]
        return inner.replace("''", "'") if raw[0] == "'" else inner.replace('\\"', '"')
    if raw.startswith("[") and raw.endswith("]"):
        body = raw[1:-1].strip()
        return [_scalar(p) for p in body.split(",")] if body else []
    if raw in ("null", "~", ""):
        return None if raw != "" else ""
    if raw in ("true", "false"):
        return raw == "true"
    return raw


def parse_frontmatter(text):
    """Return (meta, body). Supports key: value, quoted values, [a, b] lists and > or | blocks."""
    if not text.startswith("---"):
        return {}, text
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return {}, text
    end = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end = idx
            break
    if end is None:
        return {}, text
    meta = {}
    idx = 1
    while idx < end:
        line = lines[idx]
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not match:
            idx += 1
            continue
        key, raw = match.group(1), match.group(2)
        if raw.strip() in (">", "|", ">-", "|-", ">+", "|+"):
            block = []
            idx += 1
            while idx < end and (lines[idx].startswith(" ") or not lines[idx].strip()):
                block.append(lines[idx].strip())
                idx += 1
            joiner = " " if raw.strip().startswith(">") else "\n"
            meta[key] = joiner.join(b for b in block if b) if joiner == " " else joiner.join(block).strip()
            continue
        meta[key] = _scalar(raw)
        idx += 1
    return meta, "\n".join(lines[end + 1:])


# ---------- diff and body arguments ----------

def add_diff_args(parser):
    parser.add_argument("--base", help="diff REF...HEAD")
    parser.add_argument("--files-from", help="file listing changed paths, one per line")


def add_body_args(parser):
    parser.add_argument("--body-file", help="PR body text")
    parser.add_argument("--event", help="GitHub event JSON (pull_request.body)")


def default_base(root, config):
    base = config.get("base_branch", "main")
    for ref in ("origin/" + base, base):
        rc, _ = git(["rev-parse", "--verify", "--quiet", ref + "^{commit}"], cwd=root)
        if rc == 0:
            return ref
    return None


def git_unquote(name):
    """A path as git prints it without -z: "..." with C escapes and octal bytes; others as given."""
    if len(name) < 2 or not (name.startswith('"') and name.endswith('"')):
        return name
    try:
        raw = codecs.escape_decode(name[1:-1].encode("ascii"))[0]
    except (UnicodeEncodeError, ValueError):
        return name
    return raw.decode("utf-8", "surrogateescape")


def changed_files(args, root, config):
    if getattr(args, "files_from", None):
        try:
            text = read_text(args.files_from)
        except OSError as exc:
            raise UsageError("cannot read %s: %s" % (args.files_from, exc))
        return [git_unquote(l.strip()) for l in text.splitlines() if l.strip()]
    base = args.base or default_base(root, config)
    if not base:
        raise UsageError("no --base and no %s branch to diff against" % config.get("base_branch"))
    # -z: names exactly as stored, never quoted; --no-renames: a move lists its old path and its new one
    try:
        proc = subprocess.run(["git", "diff", "-z", "--no-renames", "--name-only", base + "...HEAD"],
                              cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        raise UsageError("git not runnable: %s" % exc)
    if proc.returncode != 0:
        raise UsageError("git diff %s...HEAD failed" % base)
    names = proc.stdout.decode("utf-8", "surrogateescape").split("\0")
    return [n for n in names if n]


def event_body(path):
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise UsageError("cannot read event %s: %s" % (path, exc))
    pr = data.get("pull_request") or {}
    return pr.get("body") or ""


def event_author(path):
    """The login that opened the pull request in a GitHub event file, or ''."""
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise UsageError("cannot read event %s: %s" % (path, exc))
    user = (data.get("pull_request") or {}).get("user") or {}
    return user.get("login") or ""


def read_body(args, root, config):
    if getattr(args, "body_file", None):
        try:
            return read_text(args.body_file)
        except OSError as exc:
            raise UsageError("cannot read %s: %s" % (args.body_file, exc))
    if getattr(args, "event", None):
        return event_body(args.event)
    base = getattr(args, "base", None) or default_base(root, config)
    if not base:
        return ""
    rc, out = git(["log", "--format=%B", base + "..HEAD"], cwd=root)
    return out if rc == 0 else ""


# ---------- tiers ----------

def tier_rank(tier):
    return TIERS.index(tier)


def file_tier(config, path):
    best = None
    for rule in config["tiers"].get("floor", []):
        if glob_match(rule["glob"], path):
            if best is None or tier_rank(rule["tier"]) > tier_rank(best):
                best = rule["tier"]
    return best or config["tiers"].get("default", "STANDARD")


def change_floor(config, files):
    tiers = [file_tier(config, f) for f in files]
    if not tiers:
        return "LIGHT"
    return max(tiers, key=tier_rank)


# ---------- ledger ----------

LEDGER_RX = re.compile(
    r"^- \[(?P<state>[a-z]+)\] (?P<id>L-\d{3,}) (?P<title>.+?) \| tier:(?P<tier>\S+)"
    r" \| deps:(?P<deps>\S+) \| branch:(?P<branch>\S+) \| card:(?P<card>\S+)"
    r" \| receipt:(?P<receipt>\S+)\s*$")
SHA40 = re.compile(r"^[0-9a-f]{40}$")


def ledger_path(state):
    return os.path.join(state, "ledger.md")


def parse_ledger(text):
    """Return (items, errors). An item is a dict; deps is a list; '-' fields become None."""
    items, errors = [], []
    for num, line in enumerate(text.splitlines(), 1):
        if not line.startswith("- ["):
            continue
        match = LEDGER_RX.match(line)
        if not match:
            errors.append("line %d: not a ledger line: %s" % (num, line))
            continue
        item = match.groupdict()
        item["line"] = num
        item["deps"] = [] if item["deps"] == "-" else item["deps"].split(",")
        for key in ("branch", "card", "receipt"):
            if item[key] == "-":
                item[key] = None
        items.append(item)
    return items, errors


def format_item(item):
    return "- [%s] %s %s | tier:%s | deps:%s | branch:%s | card:%s | receipt:%s" % (
        item["state"], item["id"], item["title"], item["tier"],
        ",".join(item["deps"]) or "-", item["branch"] or "-", item["card"] or "-",
        item["receipt"] or "-")


def load_ledger(state):
    path = ledger_path(state)
    if not os.path.isfile(path):
        return "", [], []
    text = read_text(path)
    items, errors = parse_ledger(text)
    return text, items, errors


def save_item(state, item):
    """Rewrite the one line that holds item['id'], keeping every other line as it was."""
    path = ledger_path(state)
    lines = read_text(path).split("\n")
    for idx, line in enumerate(lines):
        match = LEDGER_RX.match(line)
        if match and match.group("id") == item["id"]:
            lines[idx] = format_item(item)
            write_text(path, "\n".join(lines))
            return
    raise UsageError("no ledger item %s" % item["id"])


def next_item(items):
    """First ready or held item without a receipt whose deps all have one."""
    by_id = dict((it["id"], it) for it in items)
    for item in items:
        if item["state"] not in ("ready", "held") or item["receipt"]:
            continue
        if all(by_id.get(dep) and by_id[dep]["receipt"] for dep in item["deps"]):
            return item
    return None


def receipt_resolves(sha, cwd):
    rc, _ = git(["cat-file", "-e", sha + "^{commit}"], cwd=cwd)
    return rc == 0


# ---------- question cards ----------

CARD_NAME = re.compile(r"^(Q-\d{4})-?([a-z0-9-]*)\.md$")


def cards_dir(state, which="open"):
    return os.path.join(state, "questions", which)


def list_cards(state, which="open"):
    """Return [(path, meta)] sorted by name."""
    folder = cards_dir(state, which)
    out = []
    if not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if CARD_NAME.match(name):
            path = os.path.join(folder, name)
            try:
                meta, _ = parse_frontmatter(read_text(path))
            except OSError:
                meta = {}
            out.append((path, meta))
    return out


def find_card(state, ident):
    for which in ("open", "closed"):
        for path, meta in list_cards(state, which):
            name = os.path.basename(path)
            if ident in (meta.get("id"), name, name[:-3]) or name.startswith(ident + "-"):
                return which, path, meta
    return None, None, None


def next_card_id(state):
    top = 0
    for which in ("open", "closed"):
        for path, _ in list_cards(state, which):
            top = max(top, int(CARD_NAME.match(os.path.basename(path)).group(1)[2:]))
    return "Q-%04d" % (top + 1)


def redact(text):
    text = re.sub(r"\b([sr]k)_(live|test)_[0-9A-Za-z]+", r"\1_\2_<redacted>", text)
    text = re.sub(r"(://[^:/@\s]+):[^@\s]+@", r"\1:<redacted>@", text)
    return text


def new_card(state, kind, blocks, title, default="none", key=None, question=None,
             example=None, options=None, recommendation=None):
    """Write questions/open/Q-NNNN-SLUG.md; when key matches an open card, return that card instead."""
    if key:
        for path, meta in list_cards(state, "open"):
            if meta.get("key") == key:
                return path, False
    card_id = next_card_id(state)
    slug = slugify(title) or kind
    path = os.path.join(cards_dir(state, "open"), "%s-%s.md" % (card_id, slug))
    key = key or "%s:%s:%s" % (kind, blocks or "-", slug)
    body = [
        "---",
        "id: %s" % card_id,
        "kind: %s" % kind,
        "blocks: %s" % (blocks or "-"),
        "asked: %s" % iso_minute(now_utc()),
        "default: %s" % (default or "none"),
        "key: %s" % key,
        "---",
        "# %s" % title,
        "",
        "## Question",
        question or title,
        "",
        "## Blocks",
        blocks or "-",
        "",
        "## Example",
        example or "(add one concrete case)",
        "",
        "## Options",
        options or "- A: (option)\n- B: (option)",
        "",
        "## Recommendation",
        recommendation or "(the asker's pick and why)",
        "",
        "## Default",
        "none" if not default or default == "none" else "%s (work proceeds on it)" % default,
        "",
        "## Answer",
        "",
        "## Applied",
        "",
    ]
    os.makedirs(cards_dir(state, "closed"), exist_ok=True)
    write_text(path, "\n".join(body))
    return path, True


# ---------- hooks ----------

def read_hook_input():
    raw = sys.stdin.read()
    if not raw.strip():
        return {}, raw
    try:
        data = json.loads(raw)
    except ValueError:
        return None, raw
    return (data if isinstance(data, dict) else None), raw


def file_sha256(paths):
    digest = hashlib.sha256()
    for path in paths:
        if os.path.isfile(path):
            with open(path, "rb") as fh:
                digest.update(fh.read())
        digest.update(b"\0")
    return digest.hexdigest()


def kit_root(explicit=None, start=None):
    """The kit checkout: --root, else nearest ancestor holding kit.json, else this script's parent."""
    if explicit:
        return os.path.abspath(explicit)
    cur = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.isfile(os.path.join(cur, "kit.json")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.dirname(HERE)


def list_glob(root, pattern):
    return sorted(globmod.glob(os.path.join(root, pattern)))


# ---------- kit measurement (budget-check and validate facts share it) ----------

INJECTION_BYTES = 1536
SKILL_MAX_BYTES = 8192
DESCRIPTION_MAX_CHARS = 300
DEFAULT_CAPS = {"skills": 10, "agents": 5, "scripts": 12, "always_loaded_bytes": 8192}
BLOCK_BEGIN = "<!-- %s:begin -->" % KIT
BLOCK_END = "<!-- %s:end -->" % KIT


def agents_block(root):
    """The managed AGENTS.md block: the template if present, else the marked span of AGENTS.md."""
    tmpl = os.path.join(root, "templates", "agents-block.md")
    if os.path.isfile(tmpl):
        return read_text(tmpl), "templates/agents-block.md"
    agents = os.path.join(root, "AGENTS.md")
    if os.path.isfile(agents):
        text = read_text(agents)
        start, end = text.find(BLOCK_BEGIN), text.find(BLOCK_END)
        if start != -1 and end > start:
            return text[start:end + len(BLOCK_END)], "AGENTS.md"
        return text, "AGENTS.md"
    return "", None


def _described(path, name):
    text = read_text(path)
    meta, _ = parse_frontmatter(text)
    desc = meta.get("description") or ""
    if not isinstance(desc, str):
        desc = str(desc)
    return {"name": name, "path": path, "bytes": blen(text), "description": desc,
            "desc_chars": len(desc), "desc_bytes": blen(desc), "meta": meta}


def measure_kit(root):
    kit_path = os.path.join(root, "kit.json")
    kit = read_json(kit_path) if os.path.isfile(kit_path) else {}
    caps = dict(DEFAULT_CAPS)
    caps.update(kit.get("caps") or {})
    skills = [_described(p, os.path.basename(os.path.dirname(p)))
              for p in list_glob(root, os.path.join("skills", "*", "SKILL.md"))]
    agents = [_described(p, os.path.splitext(os.path.basename(p))[0])
              for p in list_glob(root, os.path.join("agents", "*.md"))]
    scripts = [p for p in list_glob(root, os.path.join("scripts", "*.py"))
               if not os.path.basename(p).startswith("_")]
    support = [p for p in list_glob(root, os.path.join("scripts", "*.py"))
               if os.path.basename(p).startswith("_")]
    block, block_src = agents_block(root)
    desc_bytes = sum(x["desc_bytes"] for x in skills + agents)
    always = blen(block) + desc_bytes + INJECTION_BYTES
    return {
        "kit": kit, "caps": caps, "skills": skills, "agents": agents,
        "scripts": scripts, "support": support,
        "scripts_bytes": sum(os.path.getsize(p) for p in scripts + support),
        "block_bytes": blen(block), "block_src": block_src,
        "desc_bytes": desc_bytes, "injection": INJECTION_BYTES, "always": always,
    }


def budget_violations(m):
    caps, out = m["caps"], []
    for key, items in (("skills", m["skills"]), ("agents", m["agents"]), ("scripts", m["scripts"])):
        if len(items) > caps[key]:
            out.append("%s: %d over the cap of %d" % (key, len(items), caps[key]))
    if m["always"] > caps["always_loaded_bytes"]:
        out.append("always-loaded: %d bytes over the cap of %d" % (m["always"], caps["always_loaded_bytes"]))
    for skill in m["skills"]:
        if skill["bytes"] > SKILL_MAX_BYTES:
            out.append("skills/%s/SKILL.md: %d bytes over %d" % (skill["name"], skill["bytes"], SKILL_MAX_BYTES))
    for item in m["skills"] + m["agents"]:
        if not item["description"]:
            out.append("%s: no description" % item["name"])
        elif item["desc_chars"] > DESCRIPTION_MAX_CHARS:
            out.append("%s: description %d chars over %d" % (item["name"], item["desc_chars"], DESCRIPTION_MAX_CHARS))
    return out


def thousands(num):
    return "{:,}".format(num)


def run_main(main):
    """Map UsageError to exit 2 and ConfigError to exit 2 with a message."""
    try:
        code = main(sys.argv[1:])
    except (UsageError, ConfigError) as exc:
        sys.stderr.write("%s: %s\n" % (os.path.basename(sys.argv[0]), exc))
        code = 2
    sys.exit(code or 0)
