#!/usr/bin/env python3
"""session-start: what a new session must know first, in at most 1,536 bytes.

Usage: session-start.py --hook | --text [--root DIR]

Order: overdue checks from STATE.md, then STATE.md itself (trimmed to fit), then the next
ledger item, then the open cards. Without a project root the hook stays silent.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

LIMIT = _lib.INJECTION_BYTES
CHECK = re.compile(r"^\s*- \[ \] (\S+)\s+(.*)$")
MAX_CARDS = 5


def overdue_checks(state_text):
    now = _lib.now_utc()
    out = []
    for line in state_text.splitlines():
        match = CHECK.match(line)
        if not match:
            continue
        try:
            when = _lib.parse_utc(match.group(1))
        except ValueError:
            continue
        if when < now:
            out.append("- OVERDUE %s %s" % (match.group(1), match.group(2)))
    return out


def trim(text, budget):
    raw = text.encode("utf-8")
    if len(raw) <= budget:
        return text
    marker = "\n[... trimmed; read .onbelay/STATE.md]"
    keep = max(0, budget - _lib.blen(marker))
    return raw[:keep].decode("utf-8", "ignore") + marker


def build(root):
    state = _lib.state_dir(root)
    state_file = os.path.join(state, "STATE.md")
    state_text = _lib.read_text(state_file).strip() if os.path.isfile(state_file) else ""
    head = ["[%s] Session start. Status answers come from these files, never from memory." % _lib.KIT]
    _, problems = _lib.config_problems(os.path.join(root, _lib.CONFIG_NAME))
    if problems:  # the guard refuses shell commands until the config loads, so say how to fix it
        head.append("%s does not load; fix it with the file editor first: %s" % (
            _lib.CONFIG_NAME, problems[0].replace(root + os.sep, "")))
    overdue = overdue_checks(state_text)
    if overdue:
        head.append("Overdue checks (act on these first):")
        head.extend(overdue)
    tail = []
    _, items, errors = _lib.load_ledger(state)
    nxt = _lib.next_item(items) if not errors else None
    if errors:
        tail.append("Ledger has %d bad lines: run ledger.py check." % len(errors))
    elif nxt:
        tail.append("Next item: %s [%s] %s" % (nxt["id"], nxt["tier"], nxt["title"]))
    elif items:
        tail.append("Next item: none ready.")
    cards = _lib.list_cards(state, "open")
    if cards:
        tail.append("Open cards (%d):" % len(cards))
        for path, meta in cards[:MAX_CARDS]:
            tail.append("- %s %s blocks %s, default %s" % (
                meta.get("id"), meta.get("kind"), meta.get("blocks"), meta.get("default")))
        if len(cards) > MAX_CARDS:
            tail.append("- and %d more in .onbelay/questions/open/" % (len(cards) - MAX_CARDS))
    if len(head) == 1 and not state_text and not tail:
        return ""
    head_text = "\n".join(head)
    tail_text = "\n".join(tail)
    fixed = _lib.blen(head_text) + _lib.blen(tail_text) + len("\nSTATE.md:\n\n") + 2
    body = head_text
    if state_text:
        room = LIMIT - fixed
        if room > 80:
            body += "\nSTATE.md:\n" + trim(state_text, room)
    if tail_text:
        body += "\n" + tail_text
    return trim(body, LIMIT)


def main(argv):
    parser = argparse.ArgumentParser(prog="session-start.py")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--hook", action="store_true")
    mode.add_argument("--text", action="store_true")
    parser.add_argument("--root")
    args = parser.parse_args(argv)
    if args.hook:
        try:
            data, _ = _lib.read_hook_input()
            root = _lib.find_root(args.root, start=(data or {}).get("cwd"))
            if not root:
                return 0
            text = build(root)
            if text:
                _lib.emit_json({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                       "additionalContext": text}})
        except Exception as exc:
            sys.stderr.write("session-start: %s\n" % exc)
        return 0
    root = _lib.find_root(args.root)
    if not root:
        raise _lib.UsageError("no %s here or above" % _lib.CONFIG_NAME)
    text = build(root)
    if text:
        print(text)
    return 0


if __name__ == "__main__":
    _lib.run_main(main)
