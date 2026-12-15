#!/usr/bin/env python3
"""tier: the risk tier a change must take, and the model class that tier uses.

Usage:
  tier.py floor [--base REF | --files-from F]                 print the floor tier of the change
  tier.py check [--base REF | --files-from F] [--body-file F | --event F] [--strict]
                     fail when the body's `Tier:` line is below the floor (--strict: or absent)
  tier.py model TIER                                          print CLASS EFFORT ALIAS
Options: --root DIR. Order: LIGHT < UI < STANDARD < DEEP. Each file takes its highest matching
floor glob, else tiers.default; the change takes the highest of its files. With --base the
tiers come from the config committed at REF (defaults when it has none), not the working tree,
so a change cannot lower its own floor. --strict waives only a missing `Tier:` line, and only
for a pull request opened by a dependency bot (the --event author is dependabot[bot],
renovate[bot] or github-actions[bot]) or one that touches nothing but lockfiles and
.github/dependabot.yml; a `Tier:` below the floor fails for everyone. Exit 0, 1, 2.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

TIER_LINE = re.compile(r"(?im)^\s*Tier:\s*\**\s*([A-Za-z]+)")
BOTS = ("dependabot[bot]", "renovate[bot]", "github-actions[bot]")
LOCKFILES = ("package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock",
             "bun.lockb", "Gemfile.lock", "poetry.lock", "Pipfile.lock", "uv.lock", "pdm.lock",
             "Cargo.lock", "go.sum", "composer.lock", "mix.lock", "pubspec.lock", "packages.lock.json",
             "flake.lock")


def strict_waiver(args, files):
    """Why a missing `Tier:` line is fine for this change, or ''."""
    author = _lib.event_author(args.event) if getattr(args, "event", None) else ""
    if author in BOTS:
        return "opened by %s" % author
    if files and all(f == ".github/dependabot.yml" or f.rsplit("/", 1)[-1] in LOCKFILES for f in files):
        return "lockfile-only change"
    return ""


def main(argv):
    parser = argparse.ArgumentParser(prog="tier.py")
    parser.add_argument("--root")
    sub = parser.add_subparsers(dest="cmd")
    p_floor = sub.add_parser("floor")
    _lib.add_diff_args(p_floor)
    p_check = sub.add_parser("check")
    _lib.add_diff_args(p_check)
    _lib.add_body_args(p_check)
    p_check.add_argument("--strict", action="store_true")
    p_model = sub.add_parser("model")
    p_model.add_argument("tier")
    args = parser.parse_args(argv)
    root = _lib.find_root(args.root) or os.getcwd()
    config = _lib.gate_config(args, root)
    if args.cmd == "model":
        tier = args.tier.upper()
        if tier not in _lib.TIERS:
            raise _lib.UsageError("tier must be one of %s" % ", ".join(_lib.TIERS))
        model = config["models"][tier]
        print("%s %s %s" % (model["class"], model["effort"], config["model_aliases"].get(model["class"], "-")))
        return 0
    if args.cmd not in ("floor", "check"):
        parser.print_usage(sys.stderr)
        return 2
    files = _lib.changed_files(args, root, config)
    floor = _lib.change_floor(config, files)
    if args.cmd == "floor":
        print(floor)
        return 0
    match = TIER_LINE.search(_lib.read_body(args, root, config))
    if not match:
        waiver = strict_waiver(args, files) if args.strict else ""
        if waiver:
            print("tier check: PASS (no Tier line, waived: %s; floor %s)" % (waiver, floor))
            return 0
        if args.strict:
            print("tier check: FAIL no `Tier:` line; the floor is %s" % floor)
            return 1
        print("tier check: PASS (no Tier line; floor %s)" % floor)
        return 0
    claimed = match.group(1).upper()
    if claimed not in _lib.TIERS:
        print("tier check: FAIL `Tier: %s` is not one of %s" % (claimed, ", ".join(_lib.TIERS)))
        return 1
    if _lib.tier_rank(claimed) < _lib.tier_rank(floor):
        culprits = [f for f in files if _lib.file_tier(config, f) == floor]
        print("tier check: FAIL Tier %s is below the floor %s set by %s" % (claimed, floor, ", ".join(culprits[:5])))
        return 1
    print("tier check: PASS Tier %s, floor %s" % (claimed, floor))
    return 0


if __name__ == "__main__":
    _lib.run_main(main)
