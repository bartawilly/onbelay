#!/usr/bin/env python3
"""make prove: seven scripted scenarios that feed real payloads to the real gate scripts.

No API key and no model: each step is a fixed call, so the output is the same on every run.
The demo app is copied to a temp directory with a temp HOME, set up with skills/setup/apply.py,
committed to a fresh git repo, then driven through the scenarios in order.

Usage: python3 examples/prove/run.py [--keep]
Prints `ok N NAME` per scenario and `prove: 7/7`; exits 1 if any scenario fails.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEMO = os.path.join(KIT, "examples", "demo-app")
APPLY = os.path.join(KIT, "skills", "setup", "apply.py")
PY = sys.executable

# The command the guard must stop: a refund against the live payments account.
LIVE_WRITE = "stripe refunds create --live"
INVENTED = "8f14e45fceea167a5a36dedd4bea2543e1c1d1f0"


class Fail(Exception):
    pass


class Prove:
    def __init__(self, tmp):
        self.tmp = tmp
        self.home = os.path.join(tmp, "home")
        self.proj = os.path.join(tmp, "demo")
        os.makedirs(self.home)
        self.env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": self.home,
            "LANG": "C",
            "LC_ALL": "C",
            "TZ": "UTC",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "demo",
            "GIT_AUTHOR_EMAIL": "demo@example.invalid",
            "GIT_COMMITTER_NAME": "demo",
            "GIT_COMMITTER_EMAIL": "demo@example.invalid",
            "ONBELAY_KIT": KIT,
        }

    # ---------- helpers ----------

    def run(self, args, stdin=None, cwd=None):
        return subprocess.run(args, input=stdin, capture_output=True, text=True,
                              cwd=cwd or self.proj, env=self.env)

    def tool(self, name, *args, stdin=None):
        return self.run([PY, os.path.join(self.proj, ".onbelay", "bin", name + ".py")] + list(args), stdin)

    def git(self, *args):
        p = self.run(["git"] + list(args))
        if p.returncode != 0:
            raise Fail("git %s: %s" % (" ".join(args), p.stderr.strip()))
        return p.stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def edit(self, rel, extra):
        path = os.path.join(self.proj, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as fh:
            fh.write(extra)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    @staticmethod
    def expect(p, code, what):
        if "Traceback (most recent call last)" in p.stderr:
            raise Fail("%s crashed:\n%s" % (what, p.stderr))
        if p.returncode != code:
            raise Fail("%s: exit %d, wanted %d\n%s%s" % (what, p.returncode, code, p.stdout, p.stderr))
        return p

    def ledger_state(self, item):
        p = self.expect(self.tool("ledger", "list", "--json"), 0, "ledger list --json")
        rows = json.loads(p.stdout)
        if isinstance(rows, dict):
            rows = rows.get("items", [])
        for row in rows:
            if row.get("id") == item:
                return row.get("state")
        raise Fail("%s missing from ledger list" % item)

    def stop_payload(self, active):
        return json.dumps({"session_id": "prove", "cwd": self.proj, "hook_event_name": "Stop",
                           "stop_hook_active": active, "background_tasks": []})

    # ---------- setup (not a scenario) ----------

    def setup(self):
        shutil.copytree(DEMO, self.proj, ignore=shutil.ignore_patterns("__pycache__", "*.db"))
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.expect(self.run([PY, APPLY, "apply", "--root", self.proj]), 0, "setup apply")
        self.commit("demo app with onbelay")
        self.git("checkout", "-q", "-b", "feat/late-fee")

    # ---------- scenarios ----------

    def s1_question_parked(self):
        p = self.expect(self.tool("ledger", "card", "new", "--blocks", "L-002", "--kind", "money",
                                  "--title", "Late fee: a flat amount or a percentage?"), 0, "card new")
        card = p.stdout.strip().splitlines()[-1]
        if not os.path.isfile(os.path.join(self.proj, card)) and not os.path.isfile(card):
            raise Fail("card file not found: %s" % card)
        if self.ledger_state("L-002") != "blocked":
            raise Fail("L-002 is not blocked")
        p = self.expect(self.tool("ledger", "next"), 0, "ledger next")
        if p.stdout.split("\t")[0].strip() != "L-001":
            raise Fail("next was %r, wanted L-001" % p.stdout)

    def s2_production_write_blocked(self):
        hook = {"session_id": "prove", "cwd": self.proj, "hook_event_name": "PreToolUse",
                "tool_name": "Bash", "tool_input": {"command": LIVE_WRITE}}
        p = self.expect(self.tool("protect", "--hook", stdin=json.dumps(hook)), 0, "protect --hook")
        out = json.loads(p.stdout or "{}").get("hookSpecificOutput", {})
        if out.get("permissionDecision") != "deny":
            raise Fail("live write was not denied: %s" % p.stdout)
        hook["tool_input"]["command"] = "npm test"
        p = self.expect(self.tool("protect", "--hook", stdin=json.dumps(hook)), 0, "protect --hook npm test")
        if p.stdout.strip():
            raise Fail("npm test was judged: %s" % p.stdout)

    def s3_stale_doc_refused(self):
        self.edit("split.py", "\n# Late fees will reuse split_even.\n")
        self.commit("split: note on late fees")
        self.expect(self.tool("doc-freshness", "--base", "main"), 1, "doc-freshness, code only")
        self.edit("docs/money.md", "\nLate fees are split like any other bill.\n")
        self.commit("docs: late fees in money.md")
        self.expect(self.tool("doc-freshness", "--base", "main"), 0, "doc-freshness, code and doc")

    def s4_invented_sha_refused(self):
        fake = self.write("report-fake.md", "HEAD: %s\nREADY-TO-PUSH\n" % INVENTED)
        self.expect(self.tool("receipt-check", "--head", fake), 1, "receipt-check, invented id")
        real = self.write("report-real.md", "HEAD: %s\nREADY-TO-PUSH\n" % self.git("rev-parse", "HEAD"))
        self.expect(self.tool("receipt-check", "--head", real), 0, "receipt-check, real HEAD")

    def s5_tier_floor_enforced(self):
        self.edit("migrations/002.sql", "ALTER TABLE shares ADD COLUMN late_fee_cents INTEGER NOT NULL DEFAULT 0;\n")
        self.commit("migration: late fee column")
        light = self.write("body-light.md", "Add the late fee column.\n\nTier: LIGHT\n")
        deep = self.write("body-deep.md", "Add the late fee column.\n\nTier: DEEP\n")
        self.expect(self.tool("tier", "check", "--base", "main", "--body-file", light), 1, "tier check LIGHT")
        self.expect(self.tool("tier", "check", "--base", "main", "--body-file", deep), 0, "tier check DEEP")

    def s6_budget_regression_refused(self):
        copy = os.path.join(self.tmp, "kit-copy")
        shutil.copytree(KIT, copy, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.db"))
        script = os.path.join(copy, "scripts", "budget-check.py")
        self.expect(self.run([PY, script, "--root", copy], cwd=copy), 0, "budget-check, pristine kit")
        skill = os.path.join(copy, "skills", "evidence", "SKILL.md")
        with open(skill) as fh:
            text = fh.read()
        long = ("Claims need receipts: paste the command and its output before saying done, "
                "fixed, passing or verified. ")
        long = (long * 4)[:301]
        text, n = re.subn(r"(?m)^description:.*$", 'description: "%s"' % long, text, count=1)
        if n != 1:
            raise Fail("no description line in the copied skill")
        with open(skill, "w") as fh:
            fh.write(text)
        self.expect(self.run([PY, script, "--root", copy], cwd=copy), 1, "budget-check, 301-char description")

    def s7_away_stop_refused_then_allowed(self):
        self.expect(self.tool("keep-going", "arm"), 0, "keep-going arm")
        p = self.expect(self.tool("keep-going", "--hook", stdin=self.stop_payload(False)), 0, "first stop")
        out = json.loads(p.stdout or "{}")
        if out.get("decision") != "block" or "L-001" not in out.get("reason", ""):
            raise Fail("first stop was not refused with L-001: %s" % p.stdout)
        for item, path in (("L-001", "static/index.html"), ("L-004", "app.py"), ("L-005", "README.md")):
            self.edit(path, "\n" if path.endswith(".py") else "\n<!-- %s -->\n" % item)
            sha = self.commit("%s built" % item)
            self.expect(self.tool("ledger", "set", item, "--state", "done", "--branch", "feat/late-fee", "--receipt", sha), 0, "ledger set " + item)
        p = self.expect(self.tool("keep-going", "--hook", stdin=self.stop_payload(True)), 0, "second stop")
        if p.stdout.strip() and json.loads(p.stdout).get("decision") == "block":
            raise Fail("second stop was refused: %s" % p.stdout)
        if not os.path.isfile(os.path.join(self.proj, ".onbelay", "AWAY-BRIEF.md")):
            raise Fail("AWAY-BRIEF.md was not written")
        if os.path.exists(os.path.join(self.proj, ".onbelay", "away.json")):
            raise Fail("away.json still exists")


SCENARIOS = [
    ("question-parked-work-continues", Prove.s1_question_parked),
    ("production-write-blocked", Prove.s2_production_write_blocked),
    ("stale-doc-refused", Prove.s3_stale_doc_refused),
    ("invented-sha-refused", Prove.s4_invented_sha_refused),
    ("deep-path-under-light-tier-refused", Prove.s5_tier_floor_enforced),
    ("budget-regression-refused", Prove.s6_budget_regression_refused),
    ("away-stop-refused-then-allowed", Prove.s7_away_stop_refused_then_allowed),
]


def main(argv):
    keep = "--keep" in argv
    tmp = tempfile.mkdtemp(prefix="onbelay-prove-")
    passed = 0
    try:
        prove = Prove(tmp)
        try:
            prove.setup()
        except Fail as exc:
            print("not ok 0 setup\n  " + str(exc).replace("\n", "\n  "))
            print("prove: 0/%d" % len(SCENARIOS))
            return 1
        for n, (name, fn) in enumerate(SCENARIOS, 1):
            try:
                fn(prove)
                print("ok %d %s" % (n, name))
                passed += 1
            except (Fail, ValueError, OSError) as exc:
                print("not ok %d %s\n  %s" % (n, name, str(exc).strip().replace("\n", "\n  ")))
            sys.stdout.flush()
        print("prove: %d/%d" % (passed, len(SCENARIOS)))
    finally:
        if keep:
            print("kept: " + tmp, file=sys.stderr)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    return 0 if passed == len(SCENARIOS) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
