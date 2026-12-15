#!/usr/bin/env python3
"""validate: check the kit, a project config, or the README's generated facts.

Usage:
  validate.py kit [PATH]          names match folders, versions match kit.json, template headings,
                                  Python parses as 3.8, JSON parses, packs and hooks are sound
  validate.py config [PATH]       onbelay.config.json against scripts/config.schema.json
  validate.py facts [--write] [--root DIR]
                                  README text between <!-- facts:NAME --> and <!-- /facts -->
                                  equals the generated text (NAME = inside, enforced, matrix)
Exit 0 pass, 1 fail, 2 usage.
"""
import argparse
import ast
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

SCRIPT_NAMES = ["protect", "doc-freshness", "tier", "receipt-check", "budget-check", "memory-lint",
                "ledger", "keep-going", "session-start", "validate", "lane", "rename"]
MANIFESTS = [".claude-plugin/plugin.json", ".codex-plugin/plugin.json", ".cursor-plugin/plugin.json"]
CARD_KEYS = ["id", "kind", "blocks", "asked", "default", "key"]
STATE_SECTIONS = ["Now", "Checks", "Next", "Agents"]
MEMORY_KEYS = ["name", "description", "type", "load", "status", "supersedes"]
AGENT_KEYS = ["name", "description", "model", "effort"]  # an agent without a tools key gets every tool
PACK_KEYS = ["name", "version", "triggers", "match", "env", "read", "secrets", "deny", "mcp_read"]
LEVELS = ["ci", "git-hook", "agent-hook", "prose"]
SKIP_DIRS = {".git", "__pycache__", "node_modules"}
FACT_NAMES = ["inside", "enforced", "matrix"]


class Report:
    def __init__(self):
        self.failed = 0

    def ok(self, what):
        print("ok   %s" % what)

    def skip(self, what, why):
        print("skip %s: %s" % (what, why))

    def fail(self, what, why):
        print("FAIL %s: %s" % (what, why))
        self.failed += 1


def walk(root, exts):
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            if os.path.splitext(name)[1] in exts:
                yield os.path.join(base, name)


def rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


def h2_sections(text):
    return [m.group(1).strip() for m in re.finditer(r"(?m)^## (.+)$", text)]


def in_order(found, wanted):
    pos = -1
    for name in wanted:
        if name not in found:
            return False
        idx = found.index(name)
        if idx < pos:
            return False
        pos = idx
    return True


def check_python(root, rep):
    bad = []
    count = 0
    for path in walk(root, {".py"}):
        count += 1
        try:
            ast.parse(_lib.read_text(path), filename=path, feature_version=(3, 8))
        except SyntaxError as exc:
            bad.append("%s:%s %s" % (rel(root, path), exc.lineno, exc.msg))
    if bad:
        rep.fail("python 3.8 syntax", "; ".join(bad))
    else:
        rep.ok("python 3.8 syntax (%d files)" % count)


def check_json(root, rep):
    bad = []
    count = 0
    for path in walk(root, {".json"}):
        count += 1
        try:
            _lib.read_json(path)
        except ValueError as exc:
            bad.append("%s: %s" % (rel(root, path), exc))
    if bad:
        rep.fail("json parses", "; ".join(bad))
    else:
        rep.ok("json parses (%d files)" % count)


def check_kit_json(root, rep):
    path = os.path.join(root, "kit.json")
    if not os.path.isfile(path):
        rep.fail("kit.json", "missing")
        return None
    kit = _lib.read_json(path)
    missing = [k for k in ("name", "version", "owner", "url", "description", "caps") if k not in kit]
    if missing:
        rep.fail("kit.json", "missing " + ", ".join(missing))
    elif not re.match(r"^\d+\.\d+\.\d+$", str(kit["version"])):
        rep.fail("kit.json", "version is not MAJOR.MINOR.PATCH")
    else:
        rep.ok("kit.json (%s %s)" % (kit["name"], kit["version"]))
    return kit


def check_manifests(root, kit, rep):
    if not kit:
        return
    found = False
    for relpath in MANIFESTS:
        path = os.path.join(root, relpath)
        if not os.path.isfile(path):
            continue
        found = True
        data = _lib.read_json(path)
        wrong = [k for k in ("name", "version") if data.get(k) != kit.get(k)]
        if wrong:
            rep.fail(relpath, "%s differ from kit.json" % ", ".join(wrong))
        else:
            rep.ok("%s matches kit.json" % relpath)
    market = os.path.join(root, ".claude-plugin", "marketplace.json")
    if os.path.isfile(market):
        found = True
        data = _lib.read_json(market)
        names = [p.get("name") for p in data.get("plugins", [])]
        versions = [p.get("version") for p in data.get("plugins", []) if "version" in p]
        if data.get("name") != kit["name"] or kit["name"] not in names:
            rep.fail(".claude-plugin/marketplace.json", "name differs from kit.json")
        elif any(v != kit["version"] for v in versions):
            rep.fail(".claude-plugin/marketplace.json", "plugin version differs from kit.json")
        else:
            rep.ok(".claude-plugin/marketplace.json matches kit.json")
    if not found:
        rep.skip("manifests", "none present")


def check_skills(root, rep):
    paths = _lib.list_glob(root, os.path.join("skills", "*", "SKILL.md"))
    if not paths:
        rep.skip("skills", "none present")
        return
    for path in paths:
        name = os.path.basename(os.path.dirname(path))
        meta, _ = _lib.parse_frontmatter(_lib.read_text(path))
        if meta.get("name") != name:
            rep.fail("skills/%s" % name, "frontmatter name %r is not the folder name" % meta.get("name"))
        elif "Use when" not in str(meta.get("description") or ""):
            rep.fail("skills/%s" % name, "description lacks 'Use when'")
        else:
            rep.ok("skills/%s frontmatter" % name)


def check_agents(root, rep):
    paths = _lib.list_glob(root, os.path.join("agents", "*.md"))
    if not paths:
        rep.skip("agents", "none present")
        return
    for path in paths:
        name = os.path.splitext(os.path.basename(path))[0]
        meta, _ = _lib.parse_frontmatter(_lib.read_text(path))
        missing = [k for k in AGENT_KEYS if not meta.get(k)]
        if "tools" in meta and not meta["tools"]:
            missing.append("tools (empty; drop the key to allow every tool)")
        if missing:
            rep.fail("agents/%s" % name, "missing " + ", ".join(missing))
        elif meta["name"] != name:
            rep.fail("agents/%s" % name, "frontmatter name %r is not the file name" % meta["name"])
        elif "Use when" not in str(meta["description"]):
            rep.fail("agents/%s" % name, "description lacks 'Use when'")
        else:
            rep.ok("agents/%s frontmatter" % name)


def check_templates(root, rep):
    tdir = os.path.join(root, "templates")
    if not os.path.isdir(tdir):
        rep.skip("templates", "none present")
        return
    card = os.path.join(tdir, "question-card.md")
    if os.path.isfile(card):
        text = _lib.read_text(card)
        meta, body = _lib.parse_frontmatter(text)
        missing = [k for k in CARD_KEYS if k not in meta]
        if missing:
            rep.fail("templates/question-card.md", "frontmatter lacks " + ", ".join(missing))
        elif not in_order(h2_sections(body), _lib.CARD_SECTIONS):
            rep.fail("templates/question-card.md", "sections must be, in order: " + ", ".join(_lib.CARD_SECTIONS))
        else:
            rep.ok("templates/question-card.md headings")
    state = os.path.join(tdir, "STATE.md")
    if os.path.isfile(state):
        text = _lib.read_text(state)
        lines = text.splitlines()
        if not lines or lines[0].strip() != "# STATE":
            rep.fail("templates/STATE.md", "line 1 must be '# STATE'")
        elif not re.search(r"(?m)^updated:", text) or not re.search(r"(?m)^head:", text):
            rep.fail("templates/STATE.md", "needs updated: and head: lines")
        elif not in_order(h2_sections(text), STATE_SECTIONS):
            rep.fail("templates/STATE.md", "sections must be, in order: " + ", ".join(STATE_SECTIONS))
        else:
            rep.ok("templates/STATE.md headings")
    entry = os.path.join(tdir, "memory-entry.md")
    if os.path.isfile(entry):
        meta, _ = _lib.parse_frontmatter(_lib.read_text(entry))
        missing = [k for k in MEMORY_KEYS if k not in meta]
        if missing:
            rep.fail("templates/memory-entry.md", "frontmatter lacks " + ", ".join(missing))
        else:
            rep.ok("templates/memory-entry.md frontmatter")


def check_configs(root, rep):
    schema = _lib.read_json(_lib.schema_path())
    found = False
    for path in walk(root, {".json"}):
        if os.path.basename(path) != _lib.CONFIG_NAME:
            continue
        found = True
        errors = _lib.validate_schema(_lib.read_json(path), schema)
        if errors:
            rep.fail(rel(root, path), "; ".join(errors))
        else:
            rep.ok("%s matches the schema" % rel(root, path))
    if not found:
        rep.skip("configs", "no %s in the kit" % _lib.CONFIG_NAME)


def check_packs(root, rep):
    paths = _lib.list_glob(root, os.path.join("scripts", "packs", "*.json"))
    if not paths:
        rep.fail("packs", "scripts/packs/*.json missing")
        return
    for path in paths:
        name = os.path.splitext(os.path.basename(path))[0]
        problem = pack_problem(_lib.read_json(path), name)
        if problem:
            rep.fail("packs/%s" % name, problem)
        else:
            rep.ok("packs/%s" % name)


def pack_problem(pack, name=None):
    missing = [k for k in PACK_KEYS if k not in pack]
    if missing:
        return "missing " + ", ".join(missing)
    if name and pack["name"] != name:
        return "name %r is not the file name" % pack["name"]
    regexes = list(pack["match"].get("text", [])) + list(pack["read"]) + list(pack["secrets"]) + list(pack["deny"])
    for rule in pack["env"].get("rules", []):
        if rule.get("is") not in ("local", "test", "staging", "production", "unknown"):
            return "env rule with unknown env %r" % rule.get("is")
        regexes.extend(rule.get("any", []))
    if pack["env"].get("extract") not in (None, "url-host", "git-ref"):
        return "unknown extract %r" % pack["env"].get("extract")
    for rx in regexes:
        try:
            re.compile(rx)
        except re.error as exc:
            return "bad regex %r: %s" % (rx, exc)
    if not pack["triggers"]:
        return "no triggers"
    return None


def check_hooks(root, rep):
    path = os.path.join(root, "hooks", "claude", "hooks.json")
    if not os.path.isfile(path):
        rep.fail("hooks/claude/hooks.json", "missing")
        return
    data = _lib.read_json(path)
    bad = []
    events = data.get("hooks", {})
    for event in ("PreToolUse", "Stop", "SessionStart"):
        if event not in events:
            bad.append("no %s" % event)
    for event, groups in events.items():
        for group in groups:
            for hook in group.get("hooks", []):
                cmd = hook.get("command", "")
                match = re.search(r"scripts/([A-Za-z0-9_-]+\.py)", cmd)
                if not match or not os.path.isfile(os.path.join(root, "scripts", match.group(1))):
                    bad.append("%s runs a missing script: %s" % (event, cmd))
    if bad:
        rep.fail("hooks/claude/hooks.json", "; ".join(bad))
    else:
        rep.ok("hooks/claude/hooks.json")


def check_scripts(root, rep):
    missing, untested = [], []
    for name in SCRIPT_NAMES:
        if not os.path.isfile(os.path.join(root, "scripts", name + ".py")):
            missing.append(name)
        test = os.path.join(root, "scripts", "tests", "test_%s.py" % name.replace("-", "_"))
        if not os.path.isfile(test):
            untested.append(name)
    if missing:
        rep.fail("scripts", "missing " + ", ".join(missing))
    elif untested:
        rep.fail("script tests", "no test module for " + ", ".join(untested))
    else:
        rep.ok("scripts: %d, each with a test module" % len(SCRIPT_NAMES))


def check_lists(root, rep):
    enf = os.path.join(root, "enforcement.json")
    if os.path.isfile(enf):
        rows = _lib.read_json(enf)
        bad = [r for r in rows if not r.get("rule") or r.get("level") not in LEVELS or not r.get("by")]
        if bad:
            rep.fail("enforcement.json", "%d rows lack rule, by or a level in %s" % (len(bad), LEVELS))
        else:
            rep.ok("enforcement.json (%d rules)" % len(rows))
    else:
        rep.skip("enforcement.json", "absent")
    cap = os.path.join(root, "capabilities.json")
    if os.path.isfile(cap):
        rows = _lib.read_json(cap)
        bad = [r for r in rows if not all(k in r for k in ("agent", "support", "loop", "receipt", "date"))]
        if bad:
            rep.fail("capabilities.json", "%d rows lack agent, support, loop, receipt or date" % len(bad))
        else:
            rep.ok("capabilities.json (%d agents)" % len(rows))
    else:
        rep.skip("capabilities.json", "absent")


def cmd_kit(path):
    root = os.path.abspath(path) if path else _lib.kit_root()
    rep = Report()
    kit = check_kit_json(root, rep)
    check_python(root, rep)
    check_json(root, rep)
    check_manifests(root, kit, rep)
    check_skills(root, rep)
    check_agents(root, rep)
    check_templates(root, rep)
    check_configs(root, rep)
    check_packs(root, rep)
    check_hooks(root, rep)
    check_scripts(root, rep)
    check_lists(root, rep)
    print("validate kit: %s" % ("FAIL (%d)" % rep.failed if rep.failed else "PASS"))
    return 1 if rep.failed else 0


def cmd_config(path):
    if not path:
        root = _lib.find_root()
        if not root:
            print("validate config: FAIL no %s here or above" % _lib.CONFIG_NAME)
            return 1
        path = os.path.join(root, _lib.CONFIG_NAME)
    if not os.path.isfile(path):
        print("validate config: FAIL %s missing" % path)
        return 1
    data, errors = _lib.config_problems(path)
    for err in errors:
        print("FAIL " + err)
    files = _lib.project_files(os.path.dirname(os.path.abspath(path))) if not errors else None
    if files:  # a glob that matches nothing protects nothing; warn, never fail
        for row in _lib.glob_report(_lib.deep_merge(_lib.DEFAULTS, data), files):
            if not row["count"]:
                print("warn " + _lib.glob_line(row))
    print("validate config: %s %s" % ("FAIL" if errors else "PASS", path))
    return 1 if errors else 0


# ---------- facts ----------

LEVEL_LABEL = {"ci": "CI check", "git-hook": "git hook", "agent-hook": "agent hook (Claude Code)",
               "prose": "advised (skill text)"}


def facts_inside(root):
    m = _lib.measure_kit(root)
    t = _lib.thousands
    caps = m["caps"]
    rows = [
        "| Part | Count | Cap | Bytes |",
        "|---|---:|---:|---:|",
        "| Skills (`skills/*/SKILL.md`) | %d | %d | %s |" % (
            len(m["skills"]), caps["skills"], t(sum(s["bytes"] for s in m["skills"]))),
        "| Agents (`agents/*.md`) | %d | %d | %s |" % (
            len(m["agents"]), caps["agents"], t(sum(a["bytes"] for a in m["agents"]))),
        "| Scripts (`scripts/*.py`, shared `_lib.py` not counted) | %d | %d | %s |" % (
            len(m["scripts"]), caps["scripts"], t(m["scripts_bytes"])),
        "| Always loaded (AGENTS block %s + descriptions %s + session-start cap %s) | - | %s | %s |" % (
            t(m["block_bytes"]), t(m["desc_bytes"]), t(m["injection"]),
            t(caps["always_loaded_bytes"]), t(m["always"])),
    ]
    return "\n".join(rows)


def facts_enforced(root):
    path = os.path.join(root, "enforcement.json")
    if not os.path.isfile(path):
        return "(no enforcement.json)"
    rows = _lib.read_json(path)
    rows = sorted(rows, key=lambda r: LEVELS.index(r["level"]) if r.get("level") in LEVELS else 99)
    out = ["| Rule | How | By |", "|---|---|---|"]
    for row in rows:
        out.append("| %s | %s | `%s` |" % (row["rule"], LEVEL_LABEL.get(row["level"], row["level"]), row["by"]))
    return "\n".join(out)


def facts_matrix(root):
    path = os.path.join(root, "capabilities.json")
    if not os.path.isfile(path):
        return "(no capabilities.json)"
    out = ["| Agent | Support | Away loop | Receipt | Date |", "|---|---|---|---|---|"]
    for row in _lib.read_json(path):
        out.append("| %s | %s | %s | %s | %s |" % (
            row["agent"], row["support"], row["loop"], row.get("receipt") or "-", row.get("date") or "-"))
    return "\n".join(out)


GENERATORS = {"inside": facts_inside, "enforced": facts_enforced, "matrix": facts_matrix}


def cmd_facts(root, write):
    root = _lib.kit_root(root)
    readme = os.path.join(root, "README.md")
    if not os.path.isfile(readme):
        print("validate facts: skip (no README.md)")
        return 0
    text = _lib.read_text(readme)
    drift, missing = [], []
    for name in FACT_NAMES:
        rx = re.compile(r"(<!-- facts:%s -->\n)(.*?)(<!-- /facts -->)" % name, re.S)
        match = rx.search(text)
        if not match:
            missing.append(name)
            continue
        want = GENERATORS[name](root) + "\n"
        if match.group(2) != want:
            drift.append(name)
            if write:
                text = text[:match.start(2)] + want + text[match.end(2):]
    if write and drift:
        _lib.write_text(readme, text)
    for name in missing:
        print("FAIL facts:%s marker missing in README.md" % name)
    for name in drift:
        print("%s facts:%s" % ("rewrote" if write else "FAIL drift in", name))
    failed = missing or (drift and not write)
    print("validate facts: %s" % ("FAIL" if failed else "PASS"))
    return 1 if failed else 0


def main(argv):
    parser = argparse.ArgumentParser(prog="validate.py")
    sub = parser.add_subparsers(dest="cmd")
    p_kit = sub.add_parser("kit")
    p_kit.add_argument("path", nargs="?")
    p_cfg = sub.add_parser("config")
    p_cfg.add_argument("path", nargs="?")
    p_facts = sub.add_parser("facts")
    p_facts.add_argument("--write", action="store_true")
    p_facts.add_argument("--root")
    args = parser.parse_args(argv)
    if args.cmd == "kit":
        return cmd_kit(args.path)
    if args.cmd == "config":
        return cmd_config(args.path)
    if args.cmd == "facts":
        return cmd_facts(args.root, args.write)
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    _lib.run_main(main)
