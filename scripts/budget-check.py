#!/usr/bin/env python3
"""budget-check: hold the kit to its size caps.

Usage: budget-check.py [--root DIR] [--base REF] [--json]

Always-loaded = the AGENTS block + every skill and agent description + the
session-start injection (counted at its 1,536-byte cap). Also: each SKILL.md
<= 8,192 bytes, each description <= 300 chars, and the skill, agent and
script counts from kit.json caps. --base REF takes the caps from kit.json as committed at REF
(CI passes the PR's base), so a change cannot raise a cap and pass under it in one step.
Exit 0 within every cap, 1 over any, 2 usage.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402


def main(argv):
    parser = argparse.ArgumentParser(prog="budget-check.py")
    parser.add_argument("--root", help="kit folder (default: nearest ancestor with kit.json)")
    parser.add_argument("--base", help="take the caps from kit.json at this ref")
    parser.add_argument("--json", action="store_true", help="print the measurement as JSON")
    args = parser.parse_args(argv)
    root = _lib.kit_root(args.root)
    m = _lib.measure_kit(root)
    if args.base:
        text = _lib.file_at(root, args.base, "kit.json")
        try:
            base_kit = json.loads(text) if text is not None else {}
        except ValueError as exc:
            raise _lib.UsageError("%s:kit.json: %s" % (args.base, exc))
        m["caps"] = dict(_lib.DEFAULT_CAPS)
        m["caps"].update(base_kit.get("caps") or {})
    bad = _lib.budget_violations(m)
    if args.json:
        out = {
            "caps": m["caps"],
            "skills": len(m["skills"]), "agents": len(m["agents"]), "scripts": len(m["scripts"]),
            "always_loaded": m["always"], "block_bytes": m["block_bytes"],
            "description_bytes": m["desc_bytes"], "injection_bytes": m["injection"],
            "violations": bad,
        }
        print(json.dumps(out, indent=2, sort_keys=True))
        return 1 if bad else 0
    caps = m["caps"]
    t = _lib.thousands
    print("skills: %d / %d" % (len(m["skills"]), caps["skills"]))
    print("agents: %d / %d" % (len(m["agents"]), caps["agents"]))
    print("scripts: %d / %d" % (len(m["scripts"]), caps["scripts"]))
    print("always-loaded: %s / %s bytes (block %s + descriptions %s + injection %s)" % (
        t(m["always"]), t(caps["always_loaded_bytes"]), t(m["block_bytes"]),
        t(m["desc_bytes"]), t(m["injection"])))
    if m["skills"]:
        big = max(m["skills"], key=lambda s: s["bytes"])
        print("largest SKILL.md: %s at %s bytes (cap %s)" % (big["name"], t(big["bytes"]), t(_lib.SKILL_MAX_BYTES)))
    described = m["skills"] + m["agents"]
    if described:
        longest = max(described, key=lambda s: s["desc_chars"])
        print("longest description: %s at %d chars (cap %d)" % (
            longest["name"], longest["desc_chars"], _lib.DESCRIPTION_MAX_CHARS))
    for line in bad:
        print("FAIL " + line)
    print("budget-check: %s" % ("FAIL" if bad else "PASS"))
    return 1 if bad else 0


if __name__ == "__main__":
    _lib.run_main(main)
