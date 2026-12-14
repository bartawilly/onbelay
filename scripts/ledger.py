#!/usr/bin/env python3
"""ledger: the one list of work, and the question cards that hold or block it.

Usage:
  ledger.py next                      ID<TAB>TIER<TAB>TITLE of the first ready|held item without a
                                      receipt whose deps all have one; exit 3 when there is none
  ledger.py list [--json]
  ledger.py add TITLE --tier T [--deps L-001,L-002]
  ledger.py set ID [--state S] [--branch B] [--receipt SHA]
  ledger.py card new --blocks ID --kind K [--title T] [--default LETTER]   prints the card path
  ledger.py card close Q
  ledger.py check                     format, ids, deps, cards and receipts
Options: --root DIR. State lives in the main worktree's .onbelay/.

Line: - [STATE] L-NNN TITLE | tier:T | deps:IDS|- | branch:B|- | card:Q|- | receipt:SHA|-
A card with a default letter makes its item held (building goes on, merging waits), else blocked.
"""
import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402


def context(args):
    root = _lib.find_root(args.root)
    if not root:
        root = os.path.abspath(os.getcwd())
    return root, _lib.state_dir(root)


def require_items(state):
    text, items, errors = _lib.load_ledger(state)
    if errors:
        raise _lib.UsageError("ledger has bad lines: " + "; ".join(errors))
    return items


def find(items, ident):
    for item in items:
        if item["id"] == ident:
            return item
    raise _lib.UsageError("no ledger item %s" % ident)


def public(item):
    return dict((k, item[k]) for k in ("id", "state", "title", "tier", "deps", "branch", "card", "receipt"))


def cmd_next(state):
    item = _lib.next_item(require_items(state))
    if not item:
        return 3
    print("%s\t%s\t%s" % (item["id"], item["tier"], item["title"]))
    return 0


def cmd_list(state, as_json):
    items = require_items(state)
    if as_json:
        print(json.dumps([public(i) for i in items], indent=2))
        return 0
    for item in items:
        print(_lib.format_item(item))
    return 0


def cmd_add(state, title, tier, deps):
    if tier not in _lib.TIERS:
        raise _lib.UsageError("tier must be one of %s" % ", ".join(_lib.TIERS))
    title = " ".join(title.split())
    if not title or " | " in title or title.startswith("|"):
        raise _lib.UsageError("title must be non-empty and hold no ' | '")
    path = _lib.ledger_path(state)
    items = require_items(state) if os.path.isfile(path) else []
    known = set(i["id"] for i in items)
    dep_list = [d.strip() for d in (deps or "").split(",") if d.strip() and d.strip() != "-"]
    for dep in dep_list:
        if dep not in known:
            raise _lib.UsageError("unknown dep %s" % dep)
    top = max([int(i["id"][2:]) for i in items] or [0])
    item = {"state": "ready", "id": "L-%03d" % (top + 1), "title": title, "tier": tier,
            "deps": dep_list, "branch": None, "card": None, "receipt": None}
    text = _lib.read_text(path) if os.path.isfile(path) else "# Ledger\n"
    if not text.endswith("\n"):
        text += "\n"
    _lib.write_text(path, text + _lib.format_item(item) + "\n")
    print(item["id"])
    return 0


def cmd_set(state, root, ident, new_state, branch, receipt):
    item = find(require_items(state), ident)
    if new_state:
        if new_state not in _lib.STATES:
            raise _lib.UsageError("state must be one of %s" % ", ".join(_lib.STATES))
        item["state"] = new_state
    if branch:
        item["branch"] = None if branch == "-" else branch
    if receipt:
        if receipt == "-":
            item["receipt"] = None
        else:
            if not _lib.SHA40.match(receipt):
                print("receipt must be a 40-hex commit id: %s" % receipt)
                return 1
            if not _lib.receipt_resolves(receipt, root):
                print("receipt %s does not resolve to a commit here" % receipt)
                return 1
            item["receipt"] = receipt
            if not new_state and item["state"] == "ready":
                item["state"] = "done"
    if item["state"] == "done" and not item["receipt"]:
        print("done needs a receipt: pass --receipt SHA")
        return 1
    _lib.save_item(state, item)
    print(_lib.format_item(item))
    return 0


def cmd_card_new(state, blocks, kind, title, default):
    if kind not in _lib.CARD_KINDS:
        raise _lib.UsageError("kind must be one of %s" % ", ".join(_lib.CARD_KINDS))
    default = (default or "none").strip()
    if default != "none" and not (len(default) == 1 and default.isalpha() and default.isupper()):
        raise _lib.UsageError("--default is none or one capital letter")
    item = None
    if blocks and blocks != "-":
        item = find(require_items(state), blocks)
    title = " ".join((title or "%s question for %s" % (kind, blocks or "-")).split())
    path, _ = _lib.new_card(state, kind, blocks, title, default=default)
    if item:
        meta, _ = _lib.parse_frontmatter(_lib.read_text(path))
        item["card"] = meta["id"]
        if item["state"] != "done":
            item["state"] = "blocked" if default == "none" else "held"
        _lib.save_item(state, item)
    print(os.path.relpath(path, os.path.dirname(state)))
    return 0


def cmd_card_close(state, ident):
    which, path, meta = _lib.find_card(state, ident)
    if not path:
        raise _lib.UsageError("no card %s" % ident)
    if which == "open":
        dest = os.path.join(_lib.cards_dir(state, "closed"), os.path.basename(path))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(path, dest)
    else:
        dest = path
    card_id = meta.get("id")
    _, items, _ = _lib.load_ledger(state)
    for item in items:
        if item["card"] != card_id:
            continue
        if item["state"] == "blocked":
            item["state"] = "ready"
        elif item["state"] == "held":
            item["state"] = "done" if item["receipt"] else "ready"
        _lib.save_item(state, item)
        print(_lib.format_item(item))
    print(os.path.relpath(dest, os.path.dirname(state)))
    return 0


def cmd_check(state, root):
    path = _lib.ledger_path(state)
    if not os.path.isfile(path):
        print("ledger check: no ledger (nothing to check)")
        return 0
    _, items, errors = _lib.load_ledger(state)
    ids = [i["id"] for i in items]
    for dup in sorted(set(x for x in ids if ids.count(x) > 1)):
        errors.append("%s appears twice" % dup)
    open_ids = set(m.get("id") for _, m in _lib.list_cards(state, "open"))
    all_ids = open_ids | set(m.get("id") for _, m in _lib.list_cards(state, "closed"))
    for item in items:
        where = item["id"]
        if item["state"] not in _lib.STATES:
            errors.append("%s: state %s" % (where, item["state"]))
        if item["tier"] not in _lib.TIERS:
            errors.append("%s: tier %s" % (where, item["tier"]))
        for dep in item["deps"]:
            if dep not in ids:
                errors.append("%s: unknown dep %s" % (where, dep))
        if item["card"] and item["card"] not in all_ids:
            errors.append("%s: card %s not found" % (where, item["card"]))
        if item["state"] in ("blocked", "held") and item["card"] not in open_ids:
            errors.append("%s: %s without an open card" % (where, item["state"]))
        if item["state"] == "done" and not item["receipt"]:
            errors.append("%s: done without a receipt" % where)
        if item["receipt"]:
            if not _lib.SHA40.match(item["receipt"]):
                errors.append("%s: receipt is not 40-hex" % where)
            elif not _lib.receipt_resolves(item["receipt"], root):
                errors.append("%s: receipt %s does not resolve" % (where, item["receipt"]))
    for err in errors:
        print("FAIL " + err)
    print("ledger check: %s (%d items)" % ("FAIL" if errors else "PASS", len(items)))
    return 1 if errors else 0


def main(argv):
    parser = argparse.ArgumentParser(prog="ledger.py")
    parser.add_argument("--root")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("next")
    p_list = sub.add_parser("list")
    p_list.add_argument("--json", action="store_true")
    p_add = sub.add_parser("add")
    p_add.add_argument("title")
    p_add.add_argument("--tier", required=True)
    p_add.add_argument("--deps")
    p_set = sub.add_parser("set")
    p_set.add_argument("id")
    p_set.add_argument("--state")
    p_set.add_argument("--branch")
    p_set.add_argument("--receipt")
    p_card = sub.add_parser("card")
    card_sub = p_card.add_subparsers(dest="card_cmd")
    p_new = card_sub.add_parser("new")
    p_new.add_argument("--blocks", required=True)
    p_new.add_argument("--kind", required=True)
    p_new.add_argument("--title")
    p_new.add_argument("--default")
    p_close = card_sub.add_parser("close")
    p_close.add_argument("card")
    sub.add_parser("check")
    args = parser.parse_args(argv)
    root, state = context(args)
    if args.cmd == "next":
        return cmd_next(state)
    if args.cmd == "list":
        return cmd_list(state, args.json)
    if args.cmd == "add":
        return cmd_add(state, args.title, args.tier, args.deps)
    if args.cmd == "set":
        return cmd_set(state, root, args.id, args.state, args.branch, args.receipt)
    if args.cmd == "card" and args.card_cmd == "new":
        return cmd_card_new(state, args.blocks, args.kind, args.title, args.default)
    if args.cmd == "card" and args.card_cmd == "close":
        return cmd_card_close(state, args.card)
    if args.cmd == "check":
        return cmd_check(state, root)
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    _lib.run_main(main)
