#!/usr/bin/env python3
"""keep-going: the away loop's Stop hook.

Usage:
  keep-going.py arm [--max-continues N] [--max-minutes M]   write .onbelay/away.json
  keep-going.py disarm                                       delete it (and write the summary)
  keep-going.py brief                                        print the summary
  keep-going.py --hook                                       Stop hook (JSON on stdin)

While armed, a stop is refused (and the next ledger item named) as long as a ready item exists
and the caps hold. Otherwise the loop ends: AWAY-BRIEF.md is written, away.json is deleted and
the stop goes through. Caps: max continues, max minutes, an optional spend command, and two
refusals in a row with no change to the ledger or the open cards. Suggested items (found work
nobody asked for) are not ready work and are left out of that change check. Any error lets the
stop go. What a person may read is in plain words; ids stay in parentheses.
"""
import argparse
import hashlib
import os
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

SUGGESTED = "suggested"
DONE_STATUSES = {"completed", "complete", "done", "failed", "killed", "stopped", "cancelled", "canceled"}


def away_path(state):
    return os.path.join(state, "away.json")


def brief_path(state):
    return os.path.join(state, "AWAY-BRIEF.md")


def fingerprint(state):
    names = sorted(os.path.basename(p) for p, _ in _lib.list_cards(state, "open"))
    text, _, _ = _lib.load_ledger(state)
    kept = [line for line in text.split("\n") if not line.startswith("- [%s] " % SUGGESTED)]
    digest = hashlib.sha256("\n".join(kept).encode("utf-8")).hexdigest()
    return hashlib.sha256((digest + "\n" + "\n".join(names)).encode("utf-8")).hexdigest()


def span(minutes):
    """Whole minutes as a person says them: 1 minute, 2 hours, 1 hour 30 minutes."""
    minutes = int(minutes)
    if minutes < 1:
        return "less than a minute"
    hours, mins = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append("%d hour%s" % (hours, "" if hours == 1 else "s"))
    if mins:
        parts.append("%d minute%s" % (mins, "" if mins == 1 else "s"))
    return " ".join(parts)


def steps(count):
    return "%d step%s" % (count, "" if count == 1 else "s")


def minutes_since(away):
    return (_lib.now_utc() - _lib.parse_utc(away["armed_at"])).total_seconds() / 60.0


def card_summary(path, meta):
    try:
        _, body = _lib.parse_frontmatter(_lib.read_text(path))
    except Exception:
        body = ""
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return "%s question" % (meta.get("kind") or "a")


def done_line(item):
    where = ["branch %s" % item["branch"]] if item["branch"] else []
    where.append("commit %s" % item["receipt"][:7])
    ids = [item["id"]]
    tail = ""
    if item["state"] == "held":
        tail = ", built on my best guess, waiting on your answer before it merges"
        ids.append(item["card"])
    return "- %s: %s%s (%s)" % (item["title"], ", ".join(where), tail, ", ".join(ids))


def holds_up(item, meta):
    if not item:
        return "nothing on the list"
    what = "%s (%s)" % (item["title"], item["id"])
    default = meta.get("default") or "none"
    if default == "none":
        return what
    if item["receipt"]:
        return "merging %s, built on my best guess (option %s)" % (what, default)
    return "merging %s; I go ahead on my best guess (option %s)" % (what, default)


def unstarted_line(item, by_id):
    if item["state"] == "blocked":
        why, ids = "waiting on your answer", [item["id"], item["card"]]
    elif item["state"] == "held":
        why, ids = "not reached; I will build it on my best guess, waiting on your answer", [item["id"], item["card"]]
    else:
        waits = [by_id[d]["title"] for d in item["deps"] if d in by_id and not by_id[d]["receipt"]]
        why = "waits for %s" % ", ".join(waits) if waits else "not reached"
        ids = [item["id"]]
    return "- %s: %s (%s)" % (item["title"], why, ", ".join(i for i in ids if i))


def build_brief(state, ending):
    _, items, _ = _lib.load_ledger(state)
    by_id = dict((i["id"], i) for i in items)
    cards = _lib.list_cards(state, "open")
    done = [i for i in items if i["receipt"]]
    found = [i for i in items if not i["receipt"] and i["state"] == SUGGESTED]
    unstarted = [i for i in items if not i["receipt"] and i["state"] != SUGGESTED]
    lines = ["# While you were away", "", "## Done", ""]
    lines += [done_line(i) for i in done] or ["Nothing."]
    lines += ["", "## Needs you", ""]
    lines += ["- %s (%s). Holds up: %s." % (card_summary(p, m), m.get("id"),
                                           holds_up(by_id.get(m.get("blocks")), m))
              for p, m in cards] or ["Nothing."]
    lines += ["", "## Found, not started", ""]
    if found:
        lines += ['Say "do <title>" to start one.']
        lines += ["- %s (%s)" % (i["title"], i["id"]) for i in found]
    else:
        lines += ["Nothing."]
    lines += ["", "## Not started", ""]
    lines += [unstarted_line(i, by_id) for i in unstarted] or ["Nothing."]
    lines += ["", ending]
    return "\n".join(lines) + "\n"


def stopped(away, reason):
    return "Stopped after %s: %s." % (span(minutes_since(away)), reason)


def end(state, away, reason):
    _lib.write_text(brief_path(state), build_brief(state, stopped(away, reason)))
    if os.path.exists(away_path(state)):
        os.remove(away_path(state))
    _lib.emit_json({"systemMessage": "%s: stopped working alone after %s: %s. The summary is in %s." % (
        _lib.KIT, span(minutes_since(away)), reason, os.path.join(_lib.STATE_DIRNAME, "AWAY-BRIEF.md"))})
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
        return "I could not read the spending (spend_cmd)"
    if spent >= float(cap):
        return "spending reached %s, the limit is %s" % (spent, cap)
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


def found_work_rule(root):
    try:
        build = _lib.load_config(root)["away"].get("build_found_work") is True
    except Exception:
        build = False
    if build:
        return ("Work you find on the way goes on the list (ledger.py add TITLE --tier T --suggested); "
                "this project builds found work too.")
    return ("Work you find on the way goes on the list as a suggestion and is not built "
            "(ledger.py add TITLE --tier T --suggested).")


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
    minutes = minutes_since(away)
    if nxt is None:
        return end(state, away, "nothing left I can build without you")
    if away.get("continues", 0) >= away["max_continues"]:
        return end(state, away, "reached the limit of %s" % steps(away["max_continues"]))
    if minutes >= away["max_minutes"]:
        return end(state, away, "reached the limit of %s" % span(away["max_minutes"]))
    spent = spend_reached(root, away)
    if spent:
        return end(state, away, spent)
    # 6. stall: refused before and nothing changed since
    if data.get("stop_hook_active") and fp == away.get("last_fp"):
        away["strikes"] = away.get("strikes", 0) + 1
    else:
        away["strikes"] = 0
    if away["strikes"] >= 2:
        return end(state, away, "I was no longer getting anywhere (two stops in a row with "
                                "nothing new on the list or in the questions)")
    # 7. refuse the stop
    away["continues"] = away.get("continues", 0) + 1
    away["last_fp"] = fp
    _lib.write_json(path, away)
    reason = ("%s: still working alone (step %d of %d). Next job: %s (%s, %s). Build it and record "
              "its commit (ledger.py set %s --receipt SHA). A business, money, scope or permission "
              "decision is the person's: write it down as a question (ledger.py card new) and move "
              "on; do not wait for an answer. %s") % (
        _lib.KIT, away["continues"], away["max_continues"], nxt["title"], nxt["id"], nxt["tier"], nxt["id"],
        found_work_rule(root))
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
    print("Working alone for up to %s or %s, whichever comes first. Say 'I'm back' or 'stop' any time."
          % (span(away["max_minutes"]), steps(away["max_continues"])))
    return 0


def cmd_disarm(state):
    path = away_path(state)
    if not os.path.isfile(path):
        print("Not working alone; nothing to stop.")
        return 0
    try:
        away = _lib.read_json(path)
        _lib.write_text(brief_path(state), build_brief(
            state, stopped(away, "you said you were back or asked me to stop")))
        said = "Stopped working alone after %s. The summary is in %s." % (
            span(minutes_since(away)), os.path.join(_lib.STATE_DIRNAME, "AWAY-BRIEF.md"))
    except Exception:  # a broken state file must never keep the loop on
        said = "Stopped working alone."
    os.remove(path)
    print(said)
    return 0


def last_ending(state):
    """The 'Stopped after ...' line of the summary a finished run left, if any."""
    try:
        lines = _lib.read_text(brief_path(state)).rstrip("\n").splitlines()
    except (OSError, ValueError):
        return None
    return lines[-1] if lines and lines[-1].startswith("Stopped after ") else None


def cmd_brief(state):
    path = away_path(state)
    ending = last_ending(state) or "Not working alone right now."
    if os.path.isfile(path):
        try:
            away = _lib.read_json(path)
            ending = "Still working alone: %s so far, step %d of %d." % (
                span(minutes_since(away)), away.get("continues", 0), away["max_continues"])
        except Exception:
            ending = "Working alone (its state file is unreadable)."
    sys.stdout.write(build_brief(state, ending))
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
        return cmd_disarm(state)
    if args.cmd == "brief":
        return cmd_brief(state)
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    _lib.run_main(main)
