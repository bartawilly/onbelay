#!/usr/bin/env python3
"""Install or remove onbelay in a project. Python >= 3.8, stdlib only.

Usage:
  apply.py apply [--git-hooks] [--ci] [--root DIR]
  apply.py remove [--root DIR]

apply   writes onbelay.config.json (only if absent), the managed block in AGENTS.md, an import
        block in CLAUDE.md, and .onbelay/ (bin/, hooks/, memory/INDEX.md, ledger.md, .gitignore).
        --git-hooks points core.hooksPath at .onbelay/hooks; --ci adds the gates workflow.
        Running it again changes nothing unless the kit changed.
remove  undoes what apply recorded in .onbelay/installed.json. It keeps the config and the state
        (ledger, cards, memory) so nothing you wrote is lost.

The kit is found from ONBELAY_KIT, then an ancestor of this file holding kit.json, then
CLAUDE_PLUGIN_ROOT. Exit codes: 0 done, 1 refused, 2 usage.
"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys

BEGIN = "<!-- onbelay:begin -->"
END = "<!-- onbelay:end -->"
WORKFLOW = os.path.join(".github", "workflows", "onbelay-gates.yml")
LOCAL_STATE = ["ledger.md", "STATE.md", "questions/", "briefs/", "lanes/", "away.json", "AWAY-BRIEF.md"]

GITIGNORE = "# onbelay local state: kept out of git\n" + "".join(x + "\n" for x in LOCAL_STATE)
INDEX = "# Memory index\n\n## Always\n\n## On demand\n"
LEDGER = "# Ledger\n"

PRE_COMMIT = """#!/bin/sh
# onbelay pre-commit. Managed by the setup skill; local edits are overwritten.
python3 .onbelay/bin/memory-lint.py || exit 1
python3 .onbelay/bin/validate.py config || exit 1
"""

PRE_PUSH = """#!/bin/sh
# onbelay pre-push. Managed by the setup skill; local edits are overwritten.
refs=$(cat)
printf '%s\\n' "$refs" | python3 .onbelay/bin/protect.py pre-push || exit 1
base=$(python3 -c 'import json; print(json.load(open("onbelay.config.json")).get("base_branch", "main"))' 2>/dev/null || echo main)
if git rev-parse -q --verify "$base" >/dev/null; then
  python3 .onbelay/bin/doc-freshness.py --base "$base" || exit 1
  python3 .onbelay/bin/tier.py check --base "$base" || exit 1
fi
"""


class Usage(Exception):
    pass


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


def find_root(arg):
    if arg:
        return os.path.abspath(arg)
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else os.getcwd()


# ---------- small file helpers ----------

def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class Tree:
    """Writes files under root and remembers what changed, for the summary."""

    def __init__(self, root):
        self.root = root
        self.changes = []

    def path(self, rel):
        return os.path.join(self.root, rel)

    def write(self, rel, text, mode=None):
        p = self.path(rel)
        if os.path.isfile(p) and read(p) == text:
            if mode is not None and stat.S_IMODE(os.stat(p).st_mode) != mode:
                os.chmod(p, mode)
            return False
        os.makedirs(os.path.dirname(p), exist_ok=True)
        existed = os.path.exists(p)
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        if mode is not None:
            os.chmod(p, mode)
        self.changes.append(("updated " if existed else "created ") + rel)
        return True


# ---------- stack detection ----------

def detect(root):
    """Return (stack, commands). commands holds only what the project itself declares."""
    has = lambda f: os.path.exists(os.path.join(root, f))
    if has("package.json"):
        try:
            scripts = json.loads(read(os.path.join(root, "package.json"))).get("scripts") or {}
        except ValueError:
            scripts = {}
        pm = "pnpm" if has("pnpm-lock.yaml") else "yarn" if has("yarn.lock") else "bun" if has("bun.lockb") else "npm"
        cmds = {}
        for key in ("test", "lint", "typecheck", "build"):
            if key in scripts:
                cmds[key] = "%s test" % pm if key == "test" else "%s run %s" % (pm, key)
        return "node (%s)" % pm, cmds
    if has("pyproject.toml") or has("setup.py") or has("requirements.txt") or has("setup.cfg"):
        text = ""
        for f in ("pyproject.toml", "setup.cfg", "requirements.txt", "requirements-dev.txt"):
            if has(f):
                text += read(os.path.join(root, f))
        uses_pytest = "pytest" in text or has("pytest.ini") or has("conftest.py")
        return "python", {"test": "python3 -m pytest" if uses_pytest else "python3 -m unittest"}
    if has("go.mod"):
        return "go", {"test": "go test ./...", "lint": "go vet ./...", "build": "go build ./..."}
    if has("Cargo.toml"):
        return "rust", {"test": "cargo test", "lint": "cargo clippy", "build": "cargo build"}
    if has("Makefile"):
        text = read(os.path.join(root, "Makefile"))
        cmds = {k: "make " + k for k in ("test", "lint", "build") if ("\n%s:" % k) in "\n" + text}
        return "make", cmds
    return None, {}


# ---------- managed blocks ----------

def strip_markers(text):
    text = text.strip("\n")
    if text.startswith(BEGIN) and text.endswith(END):
        text = text[len(BEGIN):-len(END)].strip("\n")
    return text


def block(body):
    return "%s\n%s\n%s\n" % (BEGIN, body.strip("\n"), END)


def put_block(tree, rel, body, record):
    """Insert or replace the managed block. Records whether the file was created or needed a newline."""
    p = tree.path(rel)
    new = block(body)
    if not os.path.exists(p):
        record.setdefault("created", [])
        if rel not in record["created"]:
            record["created"].append(rel)
        tree.write(rel, new)
        return
    text = read(p)
    i, j = text.find(BEGIN), text.find(END)
    if i != -1 and j != -1:
        k = j + len(END)
        if text[k:k + 1] == "\n":
            k += 1
        tree.write(rel, text[:i] + new + text[k:])
        return
    added = not text.endswith("\n") and text != ""
    record.setdefault("newline_added", {})[rel] = added
    sep = "" if text == "" else ("\n\n" if added else "\n")
    tree.write(rel, text + sep + new)


def drop_block(tree, rel, record):
    p = tree.path(rel)
    if not os.path.exists(p):
        return
    text = read(p)
    i, j = text.find(BEGIN), text.find(END)
    if i == -1 or j == -1:
        return
    k = j + len(END)
    if text[k:k + 1] == "\n":
        k += 1
    head, tail = text[:i], text[k:]
    if rel in record.get("created", []) and not (head + tail).strip():
        os.remove(p)
        tree.changes.append("deleted " + rel)
        return
    if not tail and head.endswith("\n"):
        head = head[:-1]  # the blank line apply put before the block
        if record.get("newline_added", {}).get(rel) and head.endswith("\n"):
            head = head[:-1]
    tree.write(rel, head + tail)


# ---------- git ----------

def git(root, *args):
    return subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True)


def in_git_repo(root):
    p = git(root, "rev-parse", "--is-inside-work-tree")
    return p.returncode == 0 and p.stdout.strip() == "true"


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
                    os.remove(os.path.join(d, f))
                    tree.changes.append("deleted .onbelay/bin/" + rel)
            if d != dst and not os.listdir(d):
                os.rmdir(d)
    for rel, srcp in sorted(want.items()):
        mode = 0o755 if rel.endswith(".py") and "/" not in rel else 0o644
        tree.write(os.path.join(".onbelay", "bin", rel), read(srcp), mode)


def cmd_apply(root, git_hooks, ci):
    kit = find_kit()
    kitmeta = json.loads(read(os.path.join(kit, "kit.json")))
    tree = Tree(root)
    rec_path = os.path.join(".onbelay", "installed.json")
    record = json.loads(read(tree.path(rec_path))) if os.path.exists(tree.path(rec_path)) else {}
    notes = []

    stack, cmds = detect(root)
    if not os.path.exists(tree.path("onbelay.config.json")):
        tree.write("onbelay.config.json", json.dumps({"version": 1, "commands": cmds}, indent=2) + "\n")
        notes.append("stack: %s; commands: %s" % (stack, ", ".join(sorted(cmds)) or "none") if stack
                     else "no stack detected; add commands to onbelay.config.json")
    else:
        notes.append("kept the existing onbelay.config.json")

    template = os.path.join(kit, "templates", "agents-block.md")
    put_block(tree, "AGENTS.md", strip_markers(read(template)), record)
    put_block(tree, "CLAUDE.md", "@AGENTS.md", record)

    copy_bin(tree, kit)
    tree.write(os.path.join(".onbelay", "hooks", "pre-commit"), PRE_COMMIT, 0o755)
    tree.write(os.path.join(".onbelay", "hooks", "pre-push"), PRE_PUSH, 0o755)
    for rel, text in ((".gitignore", GITIGNORE), (os.path.join("memory", "INDEX.md"), INDEX), ("ledger.md", LEDGER)):
        if not os.path.exists(tree.path(os.path.join(".onbelay", rel))):
            tree.write(os.path.join(".onbelay", rel), text)

    rc = 0
    if git_hooks:
        if not in_git_repo(root):
            notes.append("--git-hooks: not a git repository; hooks were written but not enabled")
            rc = 1
        else:
            current = git(root, "config", "--local", "--get", "core.hooksPath").stdout.strip()
            if current in ("", ".onbelay/hooks"):
                if current == "":
                    git(root, "config", "--local", "core.hooksPath", ".onbelay/hooks")
                    tree.changes.append("set git core.hooksPath=.onbelay/hooks")
                record["hooks_path"] = True
            else:
                notes.append("core.hooksPath is %s; left it alone. Call .onbelay/hooks/pre-commit and "
                             "pre-push from your own hooks to chain them" % current)
    if ci:
        gates = os.path.join(kit, "ci", "gates.yml")
        wf = tree.path(WORKFLOW)
        ours = record.get("workflow", {}).get(WORKFLOW)
        if os.path.exists(wf) and ours is None:
            notes.append("%s already exists and is not ours; left it alone" % WORKFLOW)
        elif os.path.exists(wf) and digest(wf) != ours:
            notes.append("%s was edited after setup; left it alone" % WORKFLOW)
        else:
            tree.write(WORKFLOW, read(gates))
            record.setdefault("workflow", {})[WORKFLOW] = digest(wf)

    record["kit_version"] = kitmeta.get("version")
    tree.write(rec_path, json.dumps(record, indent=2, sort_keys=True) + "\n")

    for line in tree.changes or ["no changes"]:
        print(line)
    for n in notes:
        print("note: " + n)
    return rc


def cmd_remove(root):
    tree = Tree(root)
    rec_path = tree.path(os.path.join(".onbelay", "installed.json"))
    record = json.loads(read(rec_path)) if os.path.exists(rec_path) else {}
    notes = []
    drop_block(tree, "AGENTS.md", record)
    drop_block(tree, "CLAUDE.md", record)
    for sub in ("bin", "hooks"):
        d = tree.path(os.path.join(".onbelay", sub))
        if os.path.isdir(d):
            shutil.rmtree(d)
            tree.changes.append("deleted .onbelay/%s/" % sub)
    if record.get("hooks_path") and in_git_repo(root):
        if git(root, "config", "--local", "--get", "core.hooksPath").stdout.strip() == ".onbelay/hooks":
            git(root, "config", "--local", "--unset", "core.hooksPath")
            tree.changes.append("unset git core.hooksPath")
    for rel, sha in sorted(record.get("workflow", {}).items()):
        p = tree.path(rel)
        if os.path.exists(p):
            if digest(p) == sha:
                os.remove(p)
                tree.changes.append("deleted " + rel)
            else:
                notes.append("%s was edited after setup; kept it" % rel)
    if os.path.exists(rec_path):
        os.remove(rec_path)
    for line in tree.changes or ["no changes"]:
        print(line)
    for n in notes:
        print("note: " + n)
    print("kept: onbelay.config.json and .onbelay/ state (ledger, cards, memory). "
          "Delete them by hand to remove every trace.")
    return 0


def main(argv):
    args = list(argv)
    root_arg = None
    if "--root" in args:
        i = args.index("--root")
        if i + 1 >= len(args):
            raise Usage("--root needs a directory")
        root_arg = args[i + 1]
        del args[i:i + 2]
    if not args or args[0] not in ("apply", "remove"):
        raise Usage(__doc__.split("\n\n")[1])
    cmd, flags = args[0], set(args[1:])
    allowed = {"--git-hooks", "--ci"} if cmd == "apply" else set()
    if flags - allowed:
        raise Usage("unknown option: %s" % " ".join(sorted(flags - allowed)))
    root = find_root(root_arg)
    if cmd == "apply":
        return cmd_apply(root, "--git-hooks" in flags, "--ci" in flags)
    return cmd_remove(root)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Usage as exc:
        print("usage: %s" % exc)
        sys.exit(2)
