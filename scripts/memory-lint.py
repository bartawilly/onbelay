#!/usr/bin/env python3
"""memory-lint: keep .onbelay/memory/ a small index of pointers to well-formed entries.

Usage: memory-lint.py [--root DIR] [MEMORY_DIR]

INDEX.md has `## Always` and `## On demand`, lines `- [SLUG](SLUG.md) HOOK`, each <= 120 chars,
the file <= 80 lines, <= 15 always entries. Each entry: frontmatter name (= slug), description,
type rule|fact|reference, load always|on-demand (matching its section), status active|retired,
supersedes; active entries are indexed, retired ones are not, a superseded entry is retired.
Volatile state (open checks, "currently", "in progress") belongs in STATE.md. No memory folder:
nothing to check. Exit 0 pass, 1 fail.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

LINE = re.compile(r"^- \[([a-z0-9][a-z0-9-]*)\]\(([a-z0-9][a-z0-9-]*)\.md\) \S.*$")
SECTIONS = {"Always": "always", "On demand": "on-demand"}
TYPES = ("rule", "fact", "reference")
LOADS = ("always", "on-demand")
STATUSES = ("active", "retired")
VOLATILE = re.compile(r"(?i)^\s*- \[ \]|\b(currently|right now|as of today|in progress|this session|waiting (for|on))\b")
MAX_LINE, MAX_LINES, MAX_ALWAYS = 120, 80, 15


def lint(folder):
    errors = []
    index = os.path.join(folder, "INDEX.md")
    if not os.path.isfile(index):
        return ["INDEX.md missing"]
    lines = _lib.read_text(index).splitlines()
    if len(lines) > MAX_LINES:
        errors.append("INDEX.md: %d lines over %d" % (len(lines), MAX_LINES))
    section, seen_sections, indexed = None, [], {}
    for num, line in enumerate(lines, 1):
        if len(line) > MAX_LINE:
            errors.append("INDEX.md:%d: %d chars over %d" % (num, len(line), MAX_LINE))
        if line.startswith("## "):
            section = line[3:].strip()
            if section not in SECTIONS:
                errors.append("INDEX.md:%d: unknown section %r" % (num, section))
            seen_sections.append(section)
            continue
        if not line.startswith("- "):
            continue
        match = LINE.match(line)
        if not match or match.group(1) != match.group(2):
            errors.append("INDEX.md:%d: not `- [SLUG](SLUG.md) HOOK`" % num)
            continue
        if section not in SECTIONS:
            errors.append("INDEX.md:%d: entry outside ## Always / ## On demand" % num)
            continue
        slug = match.group(1)
        if slug in indexed:
            errors.append("INDEX.md:%d: %s listed twice" % (num, slug))
        indexed[slug] = SECTIONS[section]
    for name in SECTIONS:
        if name not in seen_sections:
            errors.append("INDEX.md: no ## %s section" % name)
    always = [s for s, load in indexed.items() if load == "always"]
    if len(always) > MAX_ALWAYS:
        errors.append("INDEX.md: %d always entries over %d" % (len(always), MAX_ALWAYS))
    entries = {}
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".md") or name == "INDEX.md":
            continue
        slug = name[:-3]
        meta, body = _lib.parse_frontmatter(_lib.read_text(os.path.join(folder, name)))
        entries[slug] = meta
        where = name
        if meta.get("name") != slug:
            errors.append("%s: name must be %s" % (where, slug))
        if not meta.get("description"):
            errors.append("%s: no description" % where)
        if meta.get("type") not in TYPES:
            errors.append("%s: type must be one of %s" % (where, "|".join(TYPES)))
        if meta.get("load") not in LOADS:
            errors.append("%s: load must be one of %s" % (where, "|".join(LOADS)))
        if meta.get("status") not in STATUSES:
            errors.append("%s: status must be one of %s" % (where, "|".join(STATUSES)))
        if "supersedes" not in meta:
            errors.append("%s: no supersedes key (leave it empty if none)" % where)
        for num, line in enumerate(body.splitlines(), 1):
            if VOLATILE.search(line):
                errors.append("%s: body line %d looks like volatile state; it belongs in STATE.md" % (where, num))
                break
        if meta.get("status") == "active" and slug not in indexed:
            errors.append("%s: active but not in INDEX.md" % where)
        if meta.get("status") == "retired" and slug in indexed:
            errors.append("%s: retired but still in INDEX.md" % where)
        if slug in indexed and meta.get("load") in LOADS and meta.get("load") != indexed[slug]:
            errors.append("%s: load %s but listed under the other section" % (where, meta.get("load")))
    for slug in indexed:
        if slug not in entries:
            errors.append("INDEX.md: %s.md does not exist" % slug)
    for slug, meta in entries.items():
        old = meta.get("supersedes")
        for target in (old if isinstance(old, list) else [old] if old else []):
            if target in entries and entries[target].get("status") != "retired":
                errors.append("%s.md supersedes %s, which is not retired" % (slug, target))
    return errors


def main(argv):
    parser = argparse.ArgumentParser(prog="memory-lint.py")
    parser.add_argument("--root")
    parser.add_argument("folder", nargs="?")
    args = parser.parse_args(argv)
    folder = args.folder
    if not folder:
        root = _lib.find_root(args.root) or os.getcwd()
        folder = os.path.join(root, _lib.STATE_DIRNAME, "memory")
    if not os.path.isdir(folder):
        print("memory-lint: no memory folder, nothing to check")
        return 0
    errors = lint(folder)
    for err in errors:
        print("FAIL " + err)
    print("memory-lint: %s" % ("FAIL" if errors else "PASS"))
    return 1 if errors else 0


if __name__ == "__main__":
    _lib.run_main(main)
