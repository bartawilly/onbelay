#!/usr/bin/env python3
"""lane: a worktree per builder, with its brief files and a registry of what it started.

Usage:
  lane.py new NAME --item ID           worktree ../REPO-lanes/NAME on branch lane/NAME, lane folder
                                       .onbelay/lanes/NAME/{BRIEF,RULINGS,READY,RESUME}.md
  lane.py reg NAME [--pid N] [--cleanup CMD]   record a process or a cleanup command for the lane
  lane.py list
  lane.py clean NAME                   run its cleanups, stop its recorded pids, remove the worktree
Options: --root DIR. Only recorded pids are stopped; nothing is killed by name or pattern.
A cleanup is one command with plain arguments, run without a shell. It must parse with no
shell operators, $ or backticks, and the protect guard must allow it; both are checked when
it is recorded and again before clean runs it.
"""
import argparse
import os
import re
import shlex
import signal
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
FILES = [("BRIEF.md", "brief.md"), ("RULINGS.md", "RULINGS.md"), ("READY.md", "READY.md"), ("RESUME.md", None)]
STUB = {
    "BRIEF.md": "# Brief: %(item)s\n\nGoal, scope, files, tests, gates, report format, stop point.\n",
    "RULINGS.md": "# Rulings: %(name)s\n\nOne line per decision made in this lane, with its reason.\n",
    "READY.md": "# READY: %(name)s\n\nHEAD: <40-hex sha>\n",
    "RESUME.md": "# Resume: %(name)s\n\nItem %(item)s on branch %(branch)s in %(path)s.\n"
                 "Re-read BRIEF.md and RULINGS.md, check `git status`, then carry on.\n",
}


SHELL_ONLY = "();<>|&"
ONE_COMMAND = ("a cleanup is one command with plain arguments: no shell operators, $, backticks or "
               "line breaks; record each command with its own --cleanup")


def cleanup_argv(cmd):
    """Split a cleanup into argv, or say why it cannot run without a shell."""
    if not isinstance(cmd, str) or not cmd.strip() or any(c in cmd for c in "$`\n\r"):
        return None, ONE_COMMAND
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=SHELL_ONLY)
        lex.whitespace_split = True
        tokens = list(lex)
        argv = shlex.split(cmd)
    except ValueError as exc:
        return None, "%s (%s)" % (ONE_COMMAND, exc)
    if any(t and all(c in SHELL_ONLY for c in t) for t in tokens) or not argv:
        return None, ONE_COMMAND
    return argv, None


def guard_verdict(root, cmd, cwd):
    """The protect guard's decision for cmd; anything that goes wrong counts as a deny."""
    try:
        import protect  # read only: lanes reuse the guard's judgement, never change it
        config = _lib.load_config(root)  # a broken config refuses every cleanup
        verdict = tuple(protect.judge(cmd, config, cwd))
        decision = verdict[0]
    except Exception as exc:  # noqa: BLE001 - fail closed on any guard error
        return "deny", "guard error: %s" % exc
    return decision, " ".join(str(v) for v in verdict[1:4])


def check_cleanup(root, cmd, cwd):
    """Return (argv, None) when cmd may run, else (None, reason)."""
    argv, why = cleanup_argv(cmd)
    if argv is None:
        return None, why
    decision, detail = guard_verdict(root, cmd, cwd)
    if decision != "allow":
        return None, "protect says %s (%s); a lane only runs cleanups the guard allows" % (decision, detail)
    return argv, None


def registry_path(state):
    return os.path.join(state, "lanes", "registry.json")


def load_registry(state):
    path = registry_path(state)
    return _lib.read_json(path) if os.path.isfile(path) else {"lanes": {}}


def template(root, name):
    for folder in (os.path.join(os.path.dirname(_lib.HERE), "templates"),
                   os.path.join(root, _lib.STATE_DIRNAME, "templates")):
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            return _lib.read_text(path)
    return None


def cmd_new(root, state, name, item_id):
    if not NAME.match(name):
        raise _lib.UsageError("lane name must be lowercase letters, digits and dashes")
    reg = load_registry(state)
    if name in reg["lanes"]:
        raise _lib.UsageError("lane %s exists" % name)
    _, items, _ = _lib.load_ledger(state)
    item = next((i for i in items if i["id"] == item_id), None)
    if not item:
        raise _lib.UsageError("no ledger item %s" % item_id)
    main = _lib.main_worktree(root)
    path = os.path.join(os.path.dirname(main), os.path.basename(main) + "-lanes", name)
    branch = "lane/" + name
    rc, out = _lib.git(["worktree", "add", "-b", branch, path], cwd=main)
    if rc != 0:
        raise _lib.UsageError("git worktree add failed for %s" % path)
    folder = os.path.join(state, "lanes", name)
    values = {"name": name, "item": "%s %s" % (item["id"], item["title"]), "branch": branch, "path": path}
    for dest, tmpl in FILES:
        text = template(root, tmpl) if tmpl else None
        if text is None:
            text = STUB[dest] % values
        else:
            text = "<!-- lane %s, item %s, branch %s -->\n%s" % (name, item["id"], branch, text)
        _lib.write_text(os.path.join(folder, dest), text)
    reg["lanes"][name] = {"item": item_id, "branch": branch, "path": path,
                          "created": _lib.iso_minute(_lib.now_utc()), "resources": []}
    _lib.write_json(registry_path(state), reg)
    item["branch"] = branch
    _lib.save_item(state, item)
    print(path)
    return 0


def cmd_reg(root, state, name, pid, cleanup):
    reg = load_registry(state)
    if name not in reg["lanes"]:
        raise _lib.UsageError("no lane %s" % name)
    if pid is None and cleanup is None:
        raise _lib.UsageError("give --pid N and/or --cleanup CMD")
    if pid is not None and pid <= 1:
        raise _lib.UsageError("pid must be a single process id above 1")
    if cleanup is not None:
        path = reg["lanes"][name]["path"]
        _, why = check_cleanup(root, cleanup, path if os.path.isdir(path) else root)
        if why:
            raise _lib.UsageError("cleanup %r refused: %s" % (cleanup, why))
    reg["lanes"][name]["resources"].append({"pid": pid, "cleanup": cleanup})
    _lib.write_json(registry_path(state), reg)
    print("%s: %d resources" % (name, len(reg["lanes"][name]["resources"])))
    return 0


def cmd_list(state):
    for name, lane in sorted(load_registry(state)["lanes"].items()):
        print("%s\t%s\t%s\t%s\t%d resources" % (name, lane["item"], lane["branch"], lane["path"],
                                                 len(lane["resources"])))
    return 0


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def cmd_clean(root, state, name):
    reg = load_registry(state)
    lane = reg["lanes"].get(name)
    if not lane:
        raise _lib.UsageError("no lane %s" % name)
    problems = []
    for res in lane["resources"]:
        if res.get("cleanup") is not None:
            # registry.json is local state any process can write, so the string is judged again.
            cwd = lane["path"] if os.path.isdir(lane["path"]) else root
            argv, why = check_cleanup(root, res["cleanup"], cwd)
            if why:
                problems.append("cleanup refused: %r: %s" % (res["cleanup"], why))
            else:
                try:
                    code = subprocess.run(argv, cwd=cwd).returncode
                except OSError as exc:
                    code = "%s" % exc
                if code != 0:
                    problems.append("cleanup failed: %r (%s)" % (res["cleanup"], code))
        pid = res.get("pid")
        if isinstance(pid, int) and pid > 1 and alive(pid):
            os.kill(pid, signal.SIGTERM)
            print("stopped pid %d" % pid)
    if os.path.isdir(lane["path"]):
        rc, _ = _lib.git(["worktree", "remove", lane["path"]], cwd=_lib.main_worktree(root))
        if rc != 0:
            problems.append("worktree %s not removed (uncommitted changes?); commit or move them first" % lane["path"])
    if problems:
        for line in problems:
            print("FAIL " + line)
        return 1
    del reg["lanes"][name]
    _lib.write_json(registry_path(state), reg)
    print("cleaned %s (branch %s kept)" % (name, lane["branch"]))
    return 0


def main(argv):
    parser = argparse.ArgumentParser(prog="lane.py")
    parser.add_argument("--root")
    sub = parser.add_subparsers(dest="cmd")
    p_new = sub.add_parser("new")
    p_new.add_argument("name")
    p_new.add_argument("--item", required=True)
    p_reg = sub.add_parser("reg")
    p_reg.add_argument("name")
    p_reg.add_argument("--pid", type=int)
    p_reg.add_argument("--cleanup")
    sub.add_parser("list")
    p_clean = sub.add_parser("clean")
    p_clean.add_argument("name")
    args = parser.parse_args(argv)
    root = _lib.find_root(args.root)
    if not root:
        raise _lib.UsageError("no %s here or above" % _lib.CONFIG_NAME)
    state = _lib.state_dir(root)
    if args.cmd == "new":
        return cmd_new(root, state, args.name, args.item)
    if args.cmd == "reg":
        return cmd_reg(root, state, args.name, args.pid, args.cleanup)
    if args.cmd == "list":
        return cmd_list(state)
    if args.cmd == "clean":
        return cmd_clean(root, state, args.name)
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    _lib.run_main(main)
