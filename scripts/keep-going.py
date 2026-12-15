#!/usr/bin/env python3
"""keep-going: the away loop's Stop hook.

Usage:
  keep-going.py arm [--max-continues N] [--max-minutes M]   write .onbelay/away.json
  keep-going.py disarm                                       delete it
  keep-going.py brief                                        print the away brief
  keep-going.py --hook                                       Stop hook (JSON on stdin)

While armed, a stop is refused (and the next ledger item named) as long as a ready item exists
and the caps hold. Otherwise the loop ends: AWAY-BRIEF.md is written, away.json is deleted and
the stop goes through. Caps: max continues, max minutes, an optional spend command, and two
refusals in a row with no change to the ledger or the open cards. Any error lets the stop go.
"""
import argparse
import hashlib
import os
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

DONE_STATUSES = {"completed", "complete", "done", "failed", "killed", "stopped", "cancelled", "canceled"}


def away_path(state):
    return os.path.join(state, "away.json")


def brief_path(state):
    return os.path.join(state, "AWAY-BRIEF.md")


def fingerprint(state):
    names = sorted(os.path.basename(p) for p, _ in _lib.list_cards(state, "open"))
    digest = _lib.file_sha256([_lib.ledger_path(state)])
    return hashlib.sha256((digest + "\n" + "\n".join(names)).encode("utf-8")).hexdigest()


def build_brief(state, reason):
    _, items, _ = _lib.load_ledger(state)
    cards = _lib.list_cards(state, "open")
    done = [i for i in items if i["receipt"]]
    merge = [i for i in done if i["state"] == "done"]
    unstarted = [i for i in items if not i["receipt"]]
    lines = ["# Away brief", "", "Stopped: %s." % reason, "", "## Done", ""]
    lines += ["- %s %s: receipt %s" % (i["id"], i["title"], i["receipt"]) for i in done] or ["- nothing"]
    lines += ["", "## Answer these", ""]
    lines += ["- %s (%s, blocks %s, default %s): %s" % (
        m.get("id"), m.get("kind"), m.get("blocks"), m.get("default"), os.path.relpath(p, os.path.dirname(state)))
        for p, m in cards] or ["- nothing"]
    lines += ["", "## Merge these", ""]
    lines += ["- %s on %s (receipt %s)" % (i["id"], i["branch"] or "its branch", i["receipt"][:12])
              for i in merge] or ["- nothing"]
    held = [i for i in done if i["state"] == "held"]
    lines += ["- %s waits on card %s before merging" % (i["id"], i["card"]) for i in held]
    lines += ["", "## Not started", ""]
    lines += ["- %s [%s] %s" % (i["id"], i["state"], i["title"]) for i in unstarted] or ["- nothing"]
    return "\n".join(lines) + "\n"


def end(state, reason):
    _lib.write_text(brief_path(state), build_brief(state, reason))
    if os.path.exists(away_path(state)):
        os.remove(away_path(state))
    _lib.emit_json({"systemMessage": "%s away loop ended: %s. Read %s." % (
        _lib.KIT, reason, os.path.join(_lib.STATE_DIRNAME, "AWAY-BRIEF.md"))})
    return 0


def spend_reached(root, away):
    # The command is read from the tracked, validated config at hook time, never from away.json
    # (a local state file any process can write), and it runs without a shell.
    try:
        cfg = _lib.load_config(root).get("away") or {}
    except Exception:
        return None
    cmd, cap = cfg.get("spend_cmd"), away.get("max_spend")
    if not cmd or cap is None:
        return None
    try:
        argv = shlex.split(cmd)
        out = subprocess.run(argv, shell=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             universal_newlines=True, timeout=5).stdout.strip()
        spent = float(out.split()[0])
    except Exception:
        return "spend unreadable from spend_cmd"
    if spent >= float(cap):
        return "spend %s reached the cap of %s" % (spent, cap)
    return None


def running_tasks(tasks):
    for task in tasks or []:
        if isinstance(task, dict):
            status = str(task.get("status") or task.get("state") or "running").lower()
            if status not in DONE_STATUSES:
                return True
        elif task:
            return True
    return False


def hook(data):
    root = _lib.find_root(start=data.get("cwd") or os.getcwd())
    if not root:
        return 0
    state = _lib.state_dir(root)
    path = away_path(state)
    # 1. not armed
    if not os.path.isfile(path):
        return 0
    away = _lib.read_json(path)
    # 2. one session owns the loop
    session = data.get("session_id")
    if away.get("session_id") is None:
        away["session_id"] = session
    elif away["session_id"] != session:
        return 0
    # 3. a background task will wake the session itself
    if running_tasks(data.get("background_tasks")):
        _lib.write_json(path, away)
        return 0
    # 4. next item and fingerprint
    _, items, _ = _lib.load_ledger(state)
    nxt = _lib.next_item(items)
    fp = fingerprint(state)
    # 5. caps
    minutes = (_lib.now_utc() - _lib.parse_utc(away["armed_at"])).total_seconds() / 60.0
    if nxt is None:
        return end(state, "no ready item left")
    if away.get("continues", 0) >= away["max_continues"]:
        return end(state, "reached %d continues" % away["max_continues"])
    if minutes >= away["max_minutes"]:
        return end(state, "reached %d minutes" % away["max_minutes"])
    spent = spend_reached(root, away)
    if spent:
        return end(state, spent)
    # 6. stall: refused before and nothing changed since
    if data.get("stop_hook_active") and fp == away.get("last_fp"):
        away["strikes"] = away.get("strikes", 0) + 1
    else:
        away["strikes"] = 0
    if away["strikes"] >= 2:
        return end(state, "stalled: two refusals with no change to the ledger or the cards")
    # 7. refuse the stop
    away["continues"] = away.get("continues", 0) + 1
    away["last_fp"] = fp
    _lib.write_json(path, away)
    reason = ("%s away mode: keep going. Next item: %s [%s] %s. Build it to READY with a receipt "
              "(ledger.py set %s --receipt SHA). Park any business, money, scope or permission "
              "question as a card (ledger.py card new) and move on; do not wait for an answer. "
              "Continue %d of %d.") % (_lib.KIT, nxt["id"], nxt["tier"], nxt["title"], nxt["id"],
                                       away["continues"], away["max_continues"])
    _lib.emit_json({"decision": "block", "reason": reason})
    return 0


def cmd_arm(args, root, config):
    state = _lib.state_dir(root)
    caps = config["away"]
    away = {
        "armed_at": _lib.iso_second(_lib.now_utc()),
        "session_id": None,
        "continues": 0,
        "strikes": 0,
        "last_fp": None,
        "max_continues": args.max_continues or caps["max_continues"],
        "max_minutes": args.max_minutes or caps["max_minutes"],
        "max_spend": caps.get("max_spend"),
    }
    os.makedirs(state, exist_ok=True)
    _lib.write_json(away_path(state), away)
    print("armed: %s (max %d continues, %d minutes)" % (
        os.path.relpath(away_path(state), root), away["max_continues"], away["max_minutes"]))
    return 0


def main(argv):
    if argv[:1] == ["--hook"]:
        try:
            data, _ = _lib.read_hook_input()
            return hook(data) if data else 0
        except Exception as exc:  # never trap a session in a broken loop
            sys.stderr.write("keep-going: %s\n" % exc)
            return 0
    parser = argparse.ArgumentParser(prog="keep-going.py")
    parser.add_argument("--root")
    sub = parser.add_subparsers(dest="cmd")
    p_arm = sub.add_parser("arm")
    p_arm.add_argument("--max-continues", type=int)
    p_arm.add_argument("--max-minutes", type=int)
    sub.add_parser("disarm")
    sub.add_parser("brief")
    args = parser.parse_args(argv)
    root = _lib.find_root(args.root)
    if not root or not os.path.isfile(os.path.join(root, _lib.CONFIG_NAME)):
        raise _lib.UsageError("no %s in %s; run setup first" % (_lib.CONFIG_NAME, root or "this folder or above"))
    try:
        config = _lib.load_config(root)
    except _lib.ConfigError as exc:
        raise _lib.UsageError("%s; fix it or run setup first" % exc)
    state = _lib.state_dir(root)
    if args.cmd == "arm":
        return cmd_arm(args, root, config)
    if args.cmd == "disarm":
        if os.path.exists(away_path(state)):
            os.remove(away_path(state))
        print("disarmed")
        return 0
    if args.cmd == "brief":
        sys.stdout.write(build_brief(state, "brief requested"))
        return 0
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    _lib.run_main(main)
