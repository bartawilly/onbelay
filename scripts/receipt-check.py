#!/usr/bin/env python3
"""receipt-check: every commit id in a report or PR body must exist in this repository.

Usage: receipt-check.py [--root DIR] [--head] FILE...
       receipt-check.py [--root DIR] --event F         (GitHub event JSON: pull_request.body)

A commit id is 7 to 40 lowercase hex characters holding at least one letter and one digit;
each must pass `git cat-file -e`. --head also requires line 1 to read `HEAD: <40-hex>`.
Exit 0 all resolve, 1 any invented or missing, 2 usage.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

HEX = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{7,40}(?![0-9A-Za-z])")
HEAD_LINE = re.compile(r"^HEAD: ([0-9a-f]{40})\s*$")


def ids_in(text):
    out = []
    for match in HEX.finditer(text):
        token = match.group(0)
        if re.search(r"[a-f]", token) and re.search(r"[0-9]", token) and token not in out:
            out.append(token)
    return out


def check_text(name, text, cwd, need_head):
    problems = []
    if need_head:
        first = text.splitlines()[0] if text.splitlines() else ""
        if not HEAD_LINE.match(first):
            problems.append("%s: line 1 must be `HEAD: <40-hex sha>`" % name)
    for token in ids_in(text):
        rc, _ = _lib.git(["cat-file", "-e", token], cwd=cwd)
        if rc != 0:
            problems.append("%s: %s does not resolve" % (name, token))
    return problems


def main(argv):
    parser = argparse.ArgumentParser(prog="receipt-check.py")
    parser.add_argument("--root")
    parser.add_argument("--head", action="store_true")
    parser.add_argument("--event")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args(argv)
    if not args.files and not args.event:
        raise _lib.UsageError("give FILE... or --event F")
    cwd = args.root or os.getcwd()
    rc, _ = _lib.git(["rev-parse", "--git-dir"], cwd=cwd)
    if rc != 0:
        raise _lib.UsageError("not inside a git repository: %s" % cwd)
    problems, count = [], 0
    if args.event:
        body = _lib.event_body(args.event)
        count += len(ids_in(body))
        problems += check_text("PR body", body, cwd, args.head)
    for path in args.files:
        try:
            text = _lib.read_text(path)
        except OSError as exc:
            raise _lib.UsageError("cannot read %s: %s" % (path, exc))
        count += len(ids_in(text))
        problems += check_text(path, text, cwd, args.head)
    for line in problems:
        print("FAIL " + line)
    print("receipt-check: %s (%d ids)" % ("FAIL" if problems else "PASS", count))
    return 1 if problems else 0


if __name__ == "__main__":
    _lib.run_main(main)
