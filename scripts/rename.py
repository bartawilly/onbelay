#!/usr/bin/env python3
"""rename: change the kit's name everywhere, from the one rename point in kit.json.

Usage: rename.py NEW [--dry-run] [--root KIT]

Replaces the current name in three forms (lower, Title, UPPER with _ for -) in every text file
and in file and folder names, outside .git. It refuses when the new name already appears, and
checks before writing that each change can be reversed exactly, so renaming back restores the
tree byte for byte. Exit 0 done, 1 refused, 2 usage.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

NAME = re.compile(r"^[a-z][a-z0-9-]{1,38}[a-z0-9]$")
SKIP = {".git"}


def forms(name):
    return [name.upper().replace("-", "_"), name[0].upper() + name[1:], name]


def swap(text, old, new):
    for a, b in zip(forms(old), forms(new)):
        text = text.replace(a, b)
    return text


def tree(root):
    for base, dirs, files in os.walk(root, topdown=False):
        dirs[:] = [d for d in dirs if d not in SKIP]
        if any(part in SKIP for part in os.path.relpath(base, root).split(os.sep)):
            continue
        for name in files:
            yield os.path.join(base, name), False
        if base != root:
            yield base, True


def read_maybe(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read()
        return data.decode("utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def main(argv):
    parser = argparse.ArgumentParser(prog="rename.py")
    parser.add_argument("new")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--root")
    args = parser.parse_args(argv)
    root = _lib.kit_root(args.root)
    old = _lib.read_json(os.path.join(root, "kit.json"))["name"]
    new = args.new
    if not NAME.match(new):
        raise _lib.UsageError("name must be lowercase letters, digits and dashes, 3 to 40 chars")
    if new == old:
        print("rename: already %s" % new)
        return 0
    edits, moves, clashes = [], [], []
    for path, is_dir in tree(root):
        base = os.path.basename(path)
        for form in forms(new):
            if form in base:
                clashes.append(os.path.relpath(path, root))
        if any(f in base for f in forms(old)):
            moves.append(path)
        if is_dir:
            continue
        text = read_maybe(path)
        if text is None:
            continue
        if any(form in text for form in forms(new)):
            clashes.append(os.path.relpath(path, root))
            continue
        if any(f in text for f in forms(old)):
            changed = swap(text, old, new)
            if swap(changed, new, old) != text:
                clashes.append(os.path.relpath(path, root) + " (not reversible)")
                continue
            edits.append((path, changed))
    if clashes:
        for item in sorted(set(clashes)):
            print("REFUSED %s already holds %s" % (item, new))
        print("rename: refused")
        return 1
    for path, changed in edits:
        print("%s %s" % ("would edit" if args.dry_run else "edit", os.path.relpath(path, root)))
        if not args.dry_run:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(changed)
    for path in moves:
        target = os.path.join(os.path.dirname(path), swap(os.path.basename(path), old, new))
        print("%s %s -> %s" % ("would move" if args.dry_run else "move", os.path.relpath(path, root),
                               os.path.relpath(target, root)))
        if not args.dry_run:
            os.rename(path, target)
    print("rename: %s -> %s, %d files edited, %d paths moved%s" % (
        old, new, len(edits), len(moves), " (dry run)" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    _lib.run_main(main)
