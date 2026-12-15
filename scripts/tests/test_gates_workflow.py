"""ci/gates.yml run as CI would: the base branch's scripts and rules judge a PR that tries to
loosen them. The steps' shell is taken from the workflow file, so the test follows its edits."""
import json
import os
import re
import shutil
import subprocess
import unittest

from _support import KIT, SCRIPTS, TempCase, git, write

GATES = os.path.join(KIT, "ci", "gates.yml")
BASE_CONFIG = {"version": 1, "tiers": {"floor": [{"glob": "migrations/**", "tier": "DEEP"}]},
               "docs": {"map": [{"code": "split.py", "docs": ["docs/money.md"]}]}}


def steps(path):
    """name -> shell text for each step of the workflow (the subset of YAML this file uses)."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    out, name = {}, None
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^\s*- name: (.+)$", line)
        if m:
            name = m.group(1).strip()
        m = re.match(r"^(\s*)run: (.*)$", line)
        if m and name:
            if m.group(2).strip() == "|":
                block, indent = [], None
                i += 1
                while i < len(lines) and (not lines[i].strip() or indent is None or
                                          lines[i].startswith(" " * indent)):
                    if indent is None and lines[i].strip():
                        indent = len(lines[i]) - len(lines[i].lstrip())
                    block.append(lines[i][indent or 0:])
                    i += 1
                out[name] = "\n".join(block) + "\n"
                continue
            out[name] = m.group(2) + "\n"
        i += 1
    return out


class GatesWorkflow(TempCase):
    def setUp(self):
        super().setUp()
        self.steps = steps(GATES)
        origin = os.path.join(self.tmp, "origin.git")
        git(self.tmp, "init", "-q", "--bare", origin, env=self.env)
        self.work = self.repo(config=BASE_CONFIG, files={"split.py": "x = 1\n", "docs/money.md": "m\n"})
        shutil.copytree(SCRIPTS, os.path.join(self.work, ".onbelay", "bin"),
                        ignore=shutil.ignore_patterns("tests", "__pycache__", "*.pyc"))
        self.commit(self.work, "adopt the gates")
        git(self.work, "remote", "add", "origin", origin, env=self.env)
        git(self.work, "push", "-q", "origin", "main", env=self.env)
        git(self.work, "checkout", "-q", "-b", "feat/loosen", env=self.env)
        self.runner = os.path.join(self.tmp, "runner")
        os.makedirs(self.runner)
        self.genv = os.path.join(self.tmp, "github_env")
        write(self.genv, "")

    def ci_env(self, body, login="someone"):
        pr = {"body": body, "user": {"login": login}}
        event = write(os.path.join(self.tmp, "event.json"), json.dumps({"pull_request": pr}))
        env = dict(self.env, BASE_REF="main", RUNNER_TEMP=self.runner, GITHUB_ENV=self.genv,
                   GITHUB_EVENT_PATH=event)
        with open(self.genv) as fh:
            for line in fh.read().splitlines():
                key, _, val = line.partition("=")
                env[key] = val
        return env

    def run_step(self, title, body="", login="someone"):
        proc = subprocess.run(["bash", "-e", "-c", self.steps[title]], cwd=self.work, env=self.ci_env(body, login),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        return proc

    def step_named(self, word):
        return next(name for name in self.steps if word in name)

    def test_workflow_never_uses_pull_request_target(self):
        with open(GATES) as fh:
            text = fh.read()
        self.assertNotRegex(text, r"(?m)^\s*pull_request_target\s*:")
        for name, shell in self.steps.items():
            if "base branch" not in name:
                self.assertNotIn(".onbelay/bin", shell, name)

    def test_pr_that_loosens_rules_and_scripts_is_judged_by_the_base(self):
        weak = dict(BASE_CONFIG, tiers={"floor": []}, docs={"map": []})
        write(os.path.join(self.work, "onbelay.config.json"), json.dumps(weak))
        write(os.path.join(self.work, ".onbelay", "bin", "tier.py"), "import sys\nsys.exit(0)\n")
        write(os.path.join(self.work, ".onbelay", "bin", "doc-freshness.py"), "import sys\nsys.exit(0)\n")
        write(os.path.join(self.work, "migrations", "002.sql"), "drop table x;\n")
        write(os.path.join(self.work, "split.py"), "x = 2\n")
        self.commit(self.work, "loosen")
        setup = self.run_step(self.step_named("base branch"))
        self.assertEqual(setup.returncode, 0, setup.stdout + setup.stderr)
        tier = self.run_step(self.step_named("Tier"), "Tier: LIGHT\n")
        self.assertEqual(tier.returncode, 1, tier.stdout + tier.stderr)
        self.assertIn("migrations/002.sql", tier.stdout)
        self.assertEqual(self.run_step(self.step_named("Tier"), "Tier: DEEP\n").returncode, 0)
        docs = self.run_step(self.step_named("docs"), "Tier: DEEP\n")
        self.assertEqual(docs.returncode, 1, docs.stdout + docs.stderr)
        self.assertIn("docs/money.md", docs.stdout)

    def test_dependabot_pr_needs_no_tier_line(self):
        write(os.path.join(self.work, "migrations", "002.sql"), "alter table x;\n")
        self.commit(self.work, "bump")
        self.assertEqual(self.run_step(self.step_named("base branch")).returncode, 0)
        tier = self.step_named("Tier")
        self.assertEqual(self.run_step(tier, "Bumps x.", "dependabot[bot]").returncode, 0)
        self.assertEqual(self.run_step(tier, "Bumps x.", "someone").returncode, 1)

    def test_first_adoption_uses_the_pr_copy(self):
        bare = os.path.join(self.tmp, "bare.git")
        git(self.tmp, "init", "-q", "--bare", bare, env=self.env)
        self.work = self.repo(name="fresh")
        git(self.work, "remote", "add", "origin", bare, env=self.env)
        git(self.work, "push", "-q", "origin", "main", env=self.env)
        git(self.work, "checkout", "-q", "-b", "feat/adopt", env=self.env)
        write(os.path.join(self.work, "onbelay.config.json"), json.dumps(BASE_CONFIG))
        shutil.copytree(SCRIPTS, os.path.join(self.work, ".onbelay", "bin"),
                        ignore=shutil.ignore_patterns("tests", "__pycache__", "*.pyc"))
        self.commit(self.work, "adopt")
        setup = self.run_step(self.step_named("base branch"))
        self.assertEqual(setup.returncode, 0, setup.stdout + setup.stderr)
        self.assertIn("PR's copy", setup.stdout)
        self.assertEqual(self.run_step(self.step_named("schema")).returncode, 0)


if __name__ == "__main__":
    unittest.main()
