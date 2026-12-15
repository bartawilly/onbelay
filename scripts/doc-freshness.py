#!/usr/bin/env python3
"""doc-freshness: a mapped code change must carry a change to one of its docs.

Usage: doc-freshness.py [--root DIR] [--base REF | --files-from F] [--body-file F | --event F]

docs.map in the config pairs code globs with doc paths. When a changed file matches a code
glob, at least one of that entry's docs must be in the change, unless the PR body (or, without
one, the commit messages) says `Doc-Impact: none - <reason>` (any dash). No map: nothing to do.
With --base the map comes from the config committed at REF, so a change cannot drop its own
entry. Exit 0 pass, 1 stale, 2 usage.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

WAIVER = re.compile(r"(?im)^\s*Doc-Impact:\s*none\s*(?:-{1,2}|\u2014|\u2013)\s*(\S.*)$")


def main(argv):
    parser = argparse.ArgumentParser(prog="doc-freshness.py")
    parser.add_argument("--root")
    _lib.add_diff_args(parser)
    _lib.add_body_args(parser)
    args = parser.parse_args(argv)
    root = _lib.find_root(args.root) or os.getcwd()
    config = _lib.gate_config(args, root)
    mapping = config["docs"].get("map", [])
    if not mapping:
        print("doc-freshness: no docs.map, nothing to check")
        return 0
    files = set(_lib.changed_files(args, root, config))
    stale = []
    for entry in mapping:
        hits = sorted(f for f in files if _lib.glob_match(entry["code"], f))
        if hits and not any(doc in files for doc in entry["docs"]):
            stale.append((entry, hits))
    if not stale:
        print("doc-freshness: PASS (%d changed files)" % len(files))
        return 0
    waiver = WAIVER.search(_lib.read_body(args, root, config))
    if waiver:
        print("doc-freshness: PASS by Doc-Impact waiver: %s" % waiver.group(1).strip())
        return 0
    for entry, hits in stale:
        print("FAIL %s changed but none of %s did" % (", ".join(hits), ", ".join(entry["docs"])))
    print("doc-freshness: FAIL (update the doc, or write `Doc-Impact: none - <reason>` in the PR body)")
    return 1


if __name__ == "__main__":
    _lib.run_main(main)
