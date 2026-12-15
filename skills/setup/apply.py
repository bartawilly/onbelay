#!/usr/bin/env python3
"""Install or remove onbelay in a project. Python >= 3.8, stdlib only.

Usage:
  apply.py apply [--answers FILE] [--git-hooks] [--ci] [--dry-run] [--root DIR]
  apply.py remove [--root DIR]

apply   checks everything first and writes nothing when a check fails. It writes
        onbelay.config.json (detected commands and branches when absent; --answers FILE merges a
        JSON object of answers over it, lists replaced), the managed block in AGENTS.md, an import
        block in CLAUDE.md, and .onbelay/ (bin/, memory/INDEX.md, ledger.md, .gitignore). The
        config is checked against the schema before anything is written and is written last.
        It prints the floor tier a sample file under each glob gets, and globs that match nothing.
        --git-hooks installs the hooks in the git common dir (shared by every worktree) and points
        core.hooksPath there. Hooks that ran before (in .git/hooks or a local or global
        core.hooksPath) are chained: ours call the old pre-commit and pre-push first and fail when
        they fail. If another kind of hook would stop running, it refuses. --ci adds the gates
        workflow. --dry-run prints what would change and writes nothing.
        Run it from the repository root: inside an outer repository it refuses unless --root says
        where. One config at the root serves every package below it.
        A CLAUDE.md that is the same file as AGENTS.md (a link) gets the block once; one that is
        not UTF-8 or links outside the project is left alone. CRLF files stay CRLF. Running it
        again changes nothing unless the kit changed.
remove  undoes what apply recorded in .onbelay/installed.json, restoring edited files and git
        config byte for byte. It keeps the config and the state (ledger, cards, memory) so
        nothing you wrote is lost.

The kit is found from ONBELAY_KIT, then an ancestor of this file holding kit.json, then
CLAUDE_PLUGIN_ROOT. Exit codes: 0 done, 1 refused, 2 usage.
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys

BEGIN = "<!-- onbelay:begin -->"
END = "<!-- onbelay:end -->"
CONFIG = "onbelay.config.json"
WORKFLOW = os.path.join(".github", "workflows", "onbelay-gates.yml")
LOCAL_STATE = ["ledger.md", "STATE.md", "questions/", "briefs/", "lanes/", "away.json", "AWAY-BRIEF.md"]

GITIGNORE = "# onbelay local state: kept out of git\n" + "".join(x + "\n" for x in LOCAL_STATE)
INDEX = "# Memory index\n\n## Always\n\n## On demand\n"
LEDGER = "# Ledger\n"

HOOKS_NAME = "onbelay-hooks"     # under the git common dir, so every worktree shares it
LEGACY_HOOKS = ".onbelay/hooks"  # where older versions put them, inside the checkout
SHIPPED_HOOKS = ("pre-commit", "pre-push")
# Per-clone hook state lives in the clone's own git config, never in the tracked installed.json.
SECTION = "onbelay"
PREV_KEY = SECTION + ".previousHooksPath"
LOCAL_KEY = SECTION + ".previousLocalHooksPath"
ON_KEY = SECTION + ".hooksInstalled"

FIND_BIN = """# A checkout without onbelay.config.json (an older branch, another worktree) has nothing of ours.
[ -f onbelay.config.json ] || exit 0
# The gate scripts: this checkout's, else the main worktree's when .onbelay/bin is not committed.
bin=.onbelay/bin
if [ ! -d "$bin" ]; then
  common=$(cd "$(git rev-parse --git-common-dir)" && pwd)
  bin="$(dirname "$common")/.onbelay/bin"
fi
if [ ! -d "$bin" ]; then
  echo "onbelay: no .onbelay/bin here or in the main worktree; run the setup skill again" >&2
  exit 1
fi
"""

PRE_COMMIT = """#!/bin/sh
# onbelay pre-commit. Managed by the setup skill; local edits are overwritten.
# The hook that ran here before setup runs first (git config onbelay.previousHooksPath).
prev=$(git config --get onbelay.previousHooksPath)
if [ -n "$prev" ] && [ -x "$prev/pre-commit" ]; then
  "$prev/pre-commit" "$@" || exit 1
fi
""" + FIND_BIN + """python3 "$bin/memory-lint.py" || exit 1
python3 "$bin/validate.py" config || exit 1
"""

PRE_PUSH = """#!/bin/sh
# onbelay pre-push. Managed by the setup skill; local edits are overwritten.
# The hook that ran here before setup runs first (git config onbelay.previousHooksPath).
refs=$(cat)
prev=$(git config --get onbelay.previousHooksPath)
if [ -n "$prev" ] && [ -x "$prev/pre-push" ]; then
  printf '%s\\n' "$refs" | "$prev/pre-push" "$@" || exit 1
fi
""" + FIND_BIN + """printf '%s\\n' "$refs" | python3 "$bin/protect.py" pre-push || exit 1
base=$(python3 -c 'import json; print(json.load(open("onbelay.config.json")).get("base_branch", "main"))' 2>/dev/null || echo main)
for ref in "origin/$base" "$base"; do
  if git rev-parse -q --verify "$ref^{commit}" >/dev/null; then
    python3 "$bin/doc-freshness.py" --base "$ref" || exit 1
    python3 "$bin/tier.py" check --base "$ref" || exit 1
    break
  fi
done
"""


class Usage(Exception):
    pass


class Refused(Exception):
    """A check failed before anything was written."""


# ---------- locating things ----------

def find_kit():
    env = os.environ.get("ONBELAY_KIT")
    if env:
        if not os.path.isfile(os.path.join(env, "kit.json")):
            raise Usage("ONBELAY_KIT=%s has no kit.json" % env)
        return os.path.abspath(env)
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.isfile(os.path.join(d, "kit.json")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    plugin = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if plugin and os.path.isfile(os.path.join(plugin, "kit.json")):
        return plugin
    raise Usage(
        "cannot find the onbelay kit (kit.json). A skills-only install carries no scripts: "
        "clone the kit and set ONBELAY_KIT=<path to the clone>, then run this again.")


def load_lib(kit):
    """The kit's scripts/_lib.py: the schema check and the glob rules the gates themselves use."""
    path = os.path.join(kit, "scripts", "_lib.py")
    if not os.path.isfile(path):
        raise Usage("the kit at %s has no scripts/_lib.py" % kit)
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("onbelay_kit_lib", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_root(arg):
    """--root as given; else the git toplevel, refusing when the cwd is a folder below it."""
    if arg:
        return os.path.abspath(arg)
    cwd = os.getcwd()
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    top = p.stdout.strip() if p.returncode == 0 else ""
    if top and os.path.realpath(top) != os.path.realpath(cwd):
        raise Refused(
            "%s is inside the git repository at %s, below its root. onbelay keeps one config at the "
            "repository root, shared by every package under it: run setup from %s. To install in "
            "this folder anyway (its config then applies to commands run under it), pass "
            "--root %s." % (cwd, top, top, cwd))
    return top or cwd


# ---------- small file helpers ----------

def read(path):
    """Text exactly as stored: CRLF stays CRLF (newline="" turns translation off)."""
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def read_loose(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class Tree:
    """Writes files under root and remembers what changed; a dry tree only reports."""

    def __init__(self, root, dry=False):
        self.root = root
        self.dry = dry
        self.changes = []

    def path(self, rel):
        return os.path.join(self.root, rel)

    def show(self, p):
        rel = os.path.relpath(p, self.root)
        return p if rel.startswith("..") else rel.replace(os.sep, "/")

    def log(self, done, plan, what):
        self.changes.append(("would %s " % plan if self.dry else done + " ") + what)

    def write(self, rel, text, mode=None, atomic=False):
        p = self.path(rel)
        try:
            same = os.path.isfile(p) and read(p) == text
        except (OSError, ValueError):
            same = False
        if same:
            if mode is not None and stat.S_IMODE(os.stat(p).st_mode) != mode and not self.dry:
                os.chmod(p, mode)
            return False
        existed = os.path.exists(p)
        self.log("updated" if existed else "created", "update" if existed else "create", self.show(p))
        if self.dry:
            return True
        os.makedirs(os.path.dirname(p), exist_ok=True)
        target = p + ".tmp" if atomic else p
        with open(target, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        if atomic:
            os.replace(target, p)
        if mode is not None:
            os.chmod(p, mode)
        return True

    def remove(self, p):
        self.log("deleted", "delete", self.show(p))
        if not self.dry:
            os.remove(p)

    def rmtree(self, p):
        self.log("deleted", "delete", self.show(p) + "/")
        if not self.dry:
            shutil.rmtree(p)


# ---------- stack detection ----------

def node_commands(root):
    if not os.path.exists(os.path.join(root, "package.json")):
        return None
    try:
        scripts = json.loads(read_loose(os.path.join(root, "package.json"))).get("scripts") or {}
    except (ValueError, AttributeError):
        scripts = {}
    has = lambda f: os.path.exists(os.path.join(root, f))
    pm = "pnpm" if has("pnpm-lock.yaml") else "yarn" if has("yarn.lock") else \
        "bun" if has("bun.lockb") or has("bun.lock") else "npm"
    cmds = {}
    for key in ("test", "lint", "typecheck", "build"):
        if key in scripts:
            cmds[key] = "%s test" % pm if key == "test" else "%s run %s" % (pm, key)
    return "node (%s)" % pm, cmds


def detect(root):
    """Return (stack, commands). commands holds only what the project itself declares."""
    has = lambda f: os.path.exists(os.path.join(root, f))
    text = lambda *names: "".join(read_loose(os.path.join(root, f)) for f in names if os.path.isfile(os.path.join(root, f)))
    node = node_commands(root)
    extra = dict((k, v) for k, v in (node[1] if node else {}).items() if k != "test")
    if has("Gemfile") and re.search(r"""gem\s+['"]rails['"]""", text("Gemfile")):
        rspec = has("spec") or has(".rspec") or "rspec" in text("Gemfile")
        return "rails", dict(extra, test="bundle exec rspec" if rspec else "bin/rails test")
    py_files = ("pyproject.toml", "setup.cfg", "requirements.txt", "requirements-dev.txt", "Pipfile")
    uses_pytest = "pytest" in text(*py_files) or has("pytest.ini") or has("conftest.py")
    if has("manage.py"):
        return "django", dict(extra, test="python3 -m pytest" if uses_pytest else "python3 manage.py test")
    if node:
        return node
    if any(has(f) for f in py_files + ("setup.py",)):
        return "python", {"test": "python3 -m pytest" if uses_pytest else "python3 -m unittest"}
    if has("go.mod"):
        return "go", {"test": "go test ./...", "lint": "go vet ./...", "build": "go build ./..."}
    if has("Cargo.toml"):
        return "rust", {"test": "cargo test", "lint": "cargo clippy", "build": "cargo build"}
    if has("Makefile"):
        make = text("Makefile")
        cmds = {k: "make " + k for k in ("test", "lint", "build") if ("\n%s:" % k) in "\n" + make}
        return "make", cmds
    return None, {}


# ---------- managed blocks ----------

def strip_markers(text):
    text = text.replace("\r\n", "\n").strip("\n")
    if text.startswith(BEGIN) and text.endswith(END):
        text = text[len(BEGIN):-len(END)].strip("\n")
    return text


def eol_of(text):
    return "\r\n" if "\r\n" in text else "\n"


def block(body, eol="\n"):
    text = "%s\n%s\n%s\n" % (BEGIN, body.replace("\r\n", "\n").strip("\n"), END)
    return text.replace("\n", eol)


def block_span(text):
    """(start, end) of the managed block with the line break after it, or None."""
    i = text.find(BEGIN)
    j = text.find(END, i) if i != -1 else -1
    if i == -1 or j == -1:
        return None
    k = j + len(END)
    if text.startswith("\r\n", k):
        k += 2
    elif text.startswith("\n", k):
        k += 1
    return i, k


def unusable(root, rel, sibling):
    """Why setup must not edit rel (a missing link target outside the pair, not UTF-8), or ''."""
    p = os.path.join(root, rel)
    if os.path.islink(p) and not os.path.exists(p):
        if os.path.realpath(p) != os.path.realpath(os.path.join(root, sibling)):
            return "is a link to %s, which does not exist" % os.readlink(p)
        return ""
    if os.path.isfile(p):
        try:
            read(p)
        except UnicodeDecodeError:
            return "is not UTF-8 text"
        except OSError as exc:
            return "cannot be read (%s)" % exc
    return ""


def put_block(tree, rel, body, record):
    """Insert or replace the managed block in the file's own line endings. Records whether the
    file was created or needed a final line break, so remove can put it back byte for byte."""
    p = tree.path(rel)
    if not os.path.exists(p):
        record.setdefault("created", [])
        if rel not in record["created"]:
            record["created"].append(rel)
        tree.write(rel, block(body))
        return
    text = read(p)
    eol = eol_of(text)
    new = block(body, eol)
    span = block_span(text)
    if span:
        tree.write(rel, text[:span[0]] + new + text[span[1]:])
        return
    added = text != "" and not text.endswith("\n")
    record.setdefault("newline_added", {})[rel] = added
    sep = "" if text == "" else (eol + eol if added else eol)
    tree.write(rel, text + sep + new)


def drop_block(tree, rel, record, notes):
    p = tree.path(rel)
    if not os.path.exists(p):
        return
    try:
        text = read(p)
    except (OSError, UnicodeDecodeError):
        notes.append("%s is not UTF-8 text; left it alone" % rel)
        return
    span = block_span(text)
    if not span:
        return
    eol = eol_of(text)
    head, tail = text[:span[0]], text[span[1]:]
    created = rel in record.get("created", []) or not record  # no record: assume apply made it
    if created and not (head + tail).strip():
        # Through a link, delete the file apply created, never the link itself.
        os.remove(os.path.realpath(p))
        tree.changes.append("deleted " + rel)
        return
    if not tail and head.endswith(eol):
        head = head[:-len(eol)]  # the blank line apply put before the block
        if record.get("newline_added", {}).get(rel) and head.endswith(eol):
            head = head[:-len(eol)]
    tree.write(rel, head + tail)


# ---------- git ----------

def git(root, *args):
    return subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True)


def in_git_repo(root):
    p = git(root, "rev-parse", "--is-inside-work-tree")
    return p.returncode == 0 and p.stdout.strip() == "true"


def git_value(root, *args):
    return git(root, *args).stdout.strip()


def branch_exists(root, name):
    return any(git(root, "rev-parse", "-q", "--verify", ref + "^{commit}").returncode == 0
               for ref in ("refs/heads/" + name, "refs/remotes/origin/" + name))


def detect_branches(root, defaults):
    """(base_branch, protected_branches) from origin/HEAD, init.defaultBranch, main or master,
    else the current branch; protected adds develop when it exists. None outside git."""
    if not in_git_repo(root):
        return None
    base = ""
    head = git_value(root, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    if head.startswith("origin/"):
        base = head[len("origin/"):]
    init = git_value(root, "config", "--get", "init.defaultBranch")
    if not base and init and branch_exists(root, init):
        base = init
    for name in ("main", "master"):
        if not base and branch_exists(root, name):
            base = name
    base = base or git_value(root, "symbolic-ref", "-q", "--short", "HEAD") or "main"
    protected = [base] + [b for b in defaults if b != base]
    if base != "develop" and branch_exists(root, "develop"):
        protected.append("develop")
    return base, protected


def hooks_dir(root):
    common = git_value(root, "rev-parse", "--git-common-dir")
    common = common if os.path.isabs(common) else os.path.join(root, common)
    return os.path.normpath(os.path.join(os.path.abspath(common), HOOKS_NAME))


def is_ours(value, ours):
    return bool(value) and (value == LEGACY_HOOKS or os.path.realpath(value) == os.path.realpath(ours))


def previous_hooks(root, ours):
    """Where git looks for hooks before setup: (value to chain to or "", folder, hook names).
    A configured core.hooksPath (local or global) is always chained, so hooks added there
    later still run; the default folder only when it holds a live hook."""
    configured = git_value(root, "config", "--type=path", "--get", "core.hooksPath")
    if is_ours(configured, ours):
        configured = ""
    if configured:
        folder = configured if os.path.isabs(configured) else os.path.join(root, configured)
    else:
        folder = git_value(root, "rev-parse", "--git-path", "hooks")
        folder = os.path.abspath(folder if os.path.isabs(folder) else os.path.join(root, folder))
    names = []
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if not name.endswith(".sample") and os.path.isfile(path) and os.access(path, os.X_OK):
                names.append(name)
    chain = configured or (folder if names else "")
    return chain, folder, names


def plan_hooks(root, wanted):
    """What enabling (or refreshing) the hooks will do, or None; raises Refused before any write."""
    if not in_git_repo(root):
        if wanted:
            raise Refused("--git-hooks: %s is not a git repository; nothing was written" % root)
        return None
    ours = hooks_dir(root)
    local = git_value(root, "config", "--local", "--get", "core.hooksPath")
    installed = is_ours(local, ours)
    if not wanted and not installed:
        return None
    top = git_value(root, "rev-parse", "--show-toplevel")
    if os.path.realpath(top) != os.path.realpath(root):
        raise Refused("--git-hooks: %s is below the root of its git repository (%s), and hooks there "
                      "would run for the whole repository; nothing was written. Run setup at the "
                      "repository root, or leave out --git-hooks" % (root, top))
    if installed:
        return {"dir": ours, "set": local != ours, "local": None, "chain": None}
    chain, folder, names = previous_hooks(root, ours)
    others = [n for n in names if n not in SHIPPED_HOOKS]
    if others:
        raise Refused("--git-hooks: %s holds %s, which would stop running if core.hooksPath moved; "
                      "nothing was written. Call onbelay's pre-commit and pre-push from your own hooks "
                      "instead, or run setup without --git-hooks" % (folder, ", ".join(others)))
    return {"dir": ours, "set": True, "local": local, "chain": chain}


def install_hooks(root, tree, plan, notes):
    tree.write(os.path.join(plan["dir"], "pre-commit"), PRE_COMMIT, 0o755)
    tree.write(os.path.join(plan["dir"], "pre-push"), PRE_PUSH, 0o755)
    if not plan["set"]:
        return
    tree.log("set", "set", "git core.hooksPath=%s" % plan["dir"])
    if tree.dry:
        return
    if plan["chain"]:
        git(root, "config", "--local", PREV_KEY, plan["chain"])
        notes.append("existing hooks in %s run first from ours (git config %s)" % (plan["chain"], PREV_KEY))
    if plan["local"]:
        git(root, "config", "--local", LOCAL_KEY, plan["local"])
    git(root, "config", "--local", ON_KEY, "true")
    git(root, "config", "--local", "core.hooksPath", plan["dir"])


def disable_hooks(root, tree):
    """Undo install_hooks from this clone's git config, restoring the previous local value."""
    if not in_git_repo(root):
        return
    ours = hooks_dir(root)
    installed = git_value(root, "config", "--local", "--get", ON_KEY) == "true"
    if is_ours(git_value(root, "config", "--local", "--get", "core.hooksPath"), ours):
        prev = git_value(root, "config", "--local", "--get", LOCAL_KEY) if installed else ""
        if prev:
            git(root, "config", "--local", "core.hooksPath", prev)
            tree.changes.append("restored git core.hooksPath=%s" % prev)
        else:
            git(root, "config", "--local", "--unset", "core.hooksPath")
            tree.changes.append("unset git core.hooksPath")
    if os.path.isdir(ours):
        tree.rmtree(ours)
    if installed:
        git(root, "config", "--local", "--remove-section", SECTION)


# ---------- the config ----------

def fail_lines(lib, errors, schema):
    out = []
    for err in errors:
        hint = lib.schema_hint(err, schema)
        out.append("  FAIL %s%s" % (err, "; " + hint if hint else ""))
    return "\n".join(out)


def read_answers(lib, path):
    try:
        text = read(path)
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused("--answers %s: cannot read it (%s); nothing was written" % (path, exc))
    try:
        answers = json.loads(text)
    except ValueError as exc:
        raise Refused("--answers %s is not valid JSON (%s); %s; nothing was written" % (
            path, exc, lib.json_hint(text, exc)))
    if not isinstance(answers, dict):
        raise Refused("--answers %s must hold one JSON object; nothing was written" % path)
    return answers


def plan_config(root, lib, answers_path, notes):
    """(text to write or None, the config) after every check; raises Refused, writing nothing."""
    path = os.path.join(root, CONFIG)
    schema = lib.read_json(lib.schema_path())
    branches = detect_branches(root, lib.DEFAULTS["protected_branches"])
    current = None
    if os.path.exists(path):
        current, problems = lib.config_problems(path)
        if problems and (current is None or not answers_path):
            raise Refused("%s does not load, so nothing was written:\n  FAIL %s\nFix the file with an "
                          "editor and run setup again." % (CONFIG, "\n  FAIL ".join(problems)))
        base = current
        if branches and "base_branch" not in current and branches[0] != lib.DEFAULTS["base_branch"]:
            fragment = json.dumps({"base_branch": branches[0], "protected_branches": branches[1]})
            notes.append("%s has no base_branch and this repository's default branch is %s; add %s "
                         "(or pass them with --answers)" % (CONFIG, branches[0], fragment[1:-1]))
    else:
        stack, cmds = detect(root)
        base = {"version": 1, "commands": cmds}
        if branches:
            base["base_branch"], base["protected_branches"] = branches
        notes.append("stack: %s; commands: %s" % (stack, ", ".join(sorted(cmds)) or "none") if stack
                     else "no stack detected; add commands to %s" % CONFIG)
    config = lib.deep_merge(base, read_answers(lib, answers_path)) if answers_path else base
    errors = lib.validate_schema(config, schema)
    if errors:
        raise Refused("the answers do not fit %s, so nothing was written:\n%s" % (
            CONFIG, fail_lines(lib, errors, schema)))
    if current is not None and config == current:
        notes.append("kept the existing %s" % CONFIG)
        return None, config
    return json.dumps(config, indent=2) + "\n", config


def preview(root, lib, config):
    """Lines showing the floor a sample file under each glob gets, as tier.py computes it."""
    merged = lib.deep_merge(lib.DEFAULTS, config)
    if not merged["tiers"].get("floor") and not merged["docs"].get("map"):
        return []
    files = lib.project_files(root)
    if not files:
        return ["globs: not checked (git lists no files here yet)"]
    out = ["globs (the floor tier.py gives a sample file under each; one that matches nothing "
           "protects nothing):"]
    for row in lib.glob_report(merged, files):
        out.append("  %s%s" % ("" if row["count"] else "warn ", lib.glob_line(row)))
    return out


# ---------- commands ----------

def copy_bin(tree, kit):
    """Mirror kit/scripts (minus tests and caches) into .onbelay/bin."""
    src = os.path.join(kit, "scripts")
    want = {}
    for d, dirs, files in os.walk(src):
        dirs[:] = sorted(x for x in dirs if x not in ("tests", "__pycache__"))
        for f in sorted(files):
            if f.endswith((".pyc", ".pyo")):
                continue
            rel = os.path.relpath(os.path.join(d, f), src)
            want[rel] = os.path.join(d, f)
    dst = tree.path(os.path.join(".onbelay", "bin"))
    if os.path.isdir(dst):
        for d, dirs, files in os.walk(dst, topdown=False):
            for f in files:
                rel = os.path.relpath(os.path.join(d, f), dst)
                if rel not in want:
                    tree.remove(os.path.join(d, f))
            if d != dst and not tree.dry and not os.listdir(d):
                os.rmdir(d)
    for rel, srcp in sorted(want.items()):
        mode = 0o755 if rel.endswith(".py") and "/" not in rel else 0o644
        tree.write(os.path.join(".onbelay", "bin", rel), read(srcp), mode)


def shadow_note(root):
    """A config in an ancestor folder that a new one here would shadow, as a note; or None."""
    if os.path.exists(os.path.join(root, CONFIG)):
        return None
    d = os.path.dirname(root)
    while True:
        if os.path.isfile(os.path.join(d, CONFIG)):
            return ("%s already has %s; a config here shadows it for every command run under %s "
                    "(guard hosts, tier floors). Packages normally share the one at the root"
                    % (d, CONFIG, root))
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def cmd_apply(root, git_hooks, ci, answers, dry):
    kit = find_kit()
    lib = load_lib(kit)
    kitmeta = json.loads(read(os.path.join(kit, "kit.json")))
    tree = Tree(root, dry)
    rec_path = os.path.join(".onbelay", "installed.json")
    record = json.loads(read(tree.path(rec_path))) if os.path.exists(tree.path(rec_path)) else {}
    notes = []

    # Every check first: a refusal leaves the project as it was.
    shadow = shadow_note(root)
    config_text, config = plan_config(root, lib, answers, notes)
    why = unusable(root, "AGENTS.md", "CLAUDE.md")
    if why:
        raise Refused("AGENTS.md %s, so setup cannot add its rules there; nothing was written" % why)
    claude_why = unusable(root, "CLAUDE.md", "AGENTS.md")
    hooks = plan_hooks(root, git_hooks)

    template = os.path.join(kit, "templates", "agents-block.md")
    put_block(tree, "AGENTS.md", strip_markers(read(template)), record)
    if claude_why:
        notes.append("CLAUDE.md %s; left it alone. Add a line `@AGENTS.md` to the CLAUDE.md Claude Code "
                     "reads so it loads the rules" % claude_why)
    elif same_file(tree.path("AGENTS.md"), tree.path("CLAUDE.md")):
        notes.append("CLAUDE.md and AGENTS.md are one file; the block went in once")
    else:
        put_block(tree, "CLAUDE.md", "@AGENTS.md", record)

    copy_bin(tree, kit)
    for rel, text in ((".gitignore", GITIGNORE), (os.path.join("memory", "INDEX.md"), INDEX), ("ledger.md", LEDGER)):
        if not os.path.exists(tree.path(os.path.join(".onbelay", rel))):
            tree.write(os.path.join(".onbelay", rel), text)
    if hooks:
        install_hooks(root, tree, hooks, notes)
    if os.path.isdir(tree.path(LEGACY_HOOKS)):
        tree.rmtree(tree.path(LEGACY_HOOKS))
    if ci:
        gates = read(os.path.join(kit, "ci", "gates.yml"))
        wf = tree.path(WORKFLOW)
        ours = record.get("workflow", {}).get(WORKFLOW)
        if os.path.exists(wf) and ours is None:
            notes.append("%s already exists and is not ours; left it alone" % WORKFLOW)
        elif os.path.exists(wf) and digest(wf) != ours:
            notes.append("%s was edited after setup; left it alone" % WORKFLOW)
        else:
            tree.write(WORKFLOW, gates)
            record.setdefault("workflow", {})[WORKFLOW] = sha(gates)
        notes.append("the workflow runs the gate scripts from the base branch's .onbelay/bin: commit "
                     ".onbelay/bin/ and %s with this change, or the gates run the PR's own copy" % CONFIG)

    record["kit_version"] = kitmeta.get("version")
    tree.write(rec_path, json.dumps(record, indent=2, sort_keys=True) + "\n")
    if config_text is not None:  # last: the guard switches on once the config exists
        tree.write(CONFIG, config_text, atomic=True)

    for line in tree.changes or ["no changes"]:
        print(line)
    if dry and config_text is not None:
        print("%s would be:\n%s" % (CONFIG, config_text.rstrip("\n")))
    for n in notes + ([shadow] if shadow else []):
        print("note: " + n)
    for line in preview(root, lib, config):
        print(line)
    return 0


def cmd_remove(root):
    tree = Tree(root)
    rec_path = tree.path(os.path.join(".onbelay", "installed.json"))
    record = json.loads(read(rec_path)) if os.path.exists(rec_path) else {}
    notes = []
    drop_block(tree, "AGENTS.md", record, notes)
    drop_block(tree, "CLAUDE.md", record, notes)
    for sub in ("bin", "hooks"):
        d = tree.path(os.path.join(".onbelay", sub))
        if os.path.isdir(d):
            tree.rmtree(d)
    disable_hooks(root, tree)
    for rel, want in sorted(record.get("workflow", {}).items()):
        p = tree.path(rel)
        if os.path.exists(p):
            if digest(p) == want:
                tree.remove(p)
            else:
                notes.append("%s was edited after setup; kept it" % rel)
    if os.path.exists(rec_path):
        os.remove(rec_path)
    for line in tree.changes or ["no changes"]:
        print(line)
    for n in notes:
        print("note: " + n)
    print("kept: %s and .onbelay/ state (ledger, cards, memory). The guard stays on while %s exists; "
          "delete them by hand to remove every trace." % (CONFIG, CONFIG))
    return 0


def main(argv):
    args = list(argv)
    values = {}
    for opt in ("--root", "--answers"):
        if opt in args:
            i = args.index(opt)
            if i + 1 >= len(args):
                raise Usage("%s needs a value" % opt)
            values[opt] = args[i + 1]
            del args[i:i + 2]
    if not args or args[0] not in ("apply", "remove"):
        raise Usage(__doc__.split("\n\n")[1])
    cmd, flags = args[0], set(args[1:])
    allowed = {"--git-hooks", "--ci", "--dry-run"} if cmd == "apply" else set()
    bad = sorted(flags - allowed) + (["--answers"] if cmd == "remove" and "--answers" in values else [])
    if bad:
        raise Usage("unknown option: %s" % " ".join(bad))
    answers = os.path.abspath(values["--answers"]) if values.get("--answers") else None
    root = find_root(values.get("--root"))
    if cmd == "apply":
        return cmd_apply(root, "--git-hooks" in flags, "--ci" in flags, answers, "--dry-run" in flags)
    return cmd_remove(root)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Usage as exc:
        print("usage: %s" % exc)
        sys.exit(2)
    except Refused as exc:
        print("refused: %s" % exc)
        sys.exit(1)
