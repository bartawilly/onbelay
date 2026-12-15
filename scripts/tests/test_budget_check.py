import json
import os
import unittest

from _support import TempCase, git, write


def skill(name, desc, body="body\n"):
    return "---\nname: %s\ndescription: \"%s\"\n---\n%s" % (name, desc, body)


class BudgetCheck(TempCase):
    def make_kit(self, skills=2, desc="Short. Use when testing.", body="body\n", block="rules\n", caps=None):
        root = os.path.join(self.tmp, "kit")
        kit = {"name": "onbelay", "version": "0.1.0",
               "caps": caps or {"skills": 10, "agents": 5, "scripts": 12, "always_loaded_bytes": 8192}}
        write(os.path.join(root, "kit.json"), json.dumps(kit))
        for idx in range(skills):
            write(os.path.join(root, "skills", "s%d" % idx, "SKILL.md"), skill("s%d" % idx, desc, body))
        write(os.path.join(root, "agents", "a.md"), skill("a", desc))
        write(os.path.join(root, "templates", "agents-block.md"), block)
        write(os.path.join(root, "scripts", "x.py"), "")
        return root

    def check(self, root, *extra):
        return self.script("budget-check.py", "--root", root, *extra)

    def test_base_caps_hold_when_the_change_raises_them(self):
        root = self.make_kit(skills=10)
        git(root, "init", "-q", env=self.env)
        git(root, "symbolic-ref", "HEAD", "refs/heads/main", env=self.env)
        self.commit(root, "base")
        git(root, "checkout", "-q", "-b", "feat/more", env=self.env)
        self.make_kit(skills=11, caps={"skills": 11, "agents": 5, "scripts": 12, "always_loaded_bytes": 8192})
        self.commit(root, "raise the cap")
        self.assertExit(self.check(root), 0)
        proc = self.check(root, "--base", "main")
        self.assertExit(proc, 1)
        self.assertIn("skills: 11 over the cap of 10", proc.stdout)
        self.assertExit(self.check(root, "--base", "no-such-ref"), 2)

    def test_pristine_passes(self):
        proc = self.check(self.make_kit())
        self.assertExit(proc, 0)
        self.assertIn("budget-check: PASS", proc.stdout)

    def test_description_of_300_chars_passes_and_301_fails(self):
        self.assertExit(self.check(self.make_kit(desc="Use when " + "x" * 291)), 0)
        proc = self.check(self.make_kit(desc="Use when " + "x" * 292))
        self.assertExit(proc, 1)
        self.assertIn("description 301 chars", proc.stdout)

    def test_large_skill_fails(self):
        proc = self.check(self.make_kit(body="y" * 8200))
        self.assertExit(proc, 1)
        self.assertIn("bytes over 8192", proc.stdout)

    def test_skill_count_over_cap_fails(self):
        proc = self.check(self.make_kit(skills=11))
        self.assertExit(proc, 1)
        self.assertIn("skills: 11 over the cap of 10", proc.stdout)

    def test_always_loaded_over_cap_fails(self):
        proc = self.check(self.make_kit(block="z" * 7000))
        self.assertExit(proc, 1)
        self.assertIn("always-loaded", proc.stdout)

    def test_always_loaded_counts_block_descriptions_and_injection(self):
        desc = "Use when x."
        proc = self.check(self.make_kit(skills=1, desc=desc, block="b" * 100), "--json")
        self.assertExit(proc, 0)
        data = json.loads(proc.stdout)
        self.assertEqual(data["always_loaded"], 100 + 2 * len(desc) + 1536)

    def test_missing_description_fails(self):
        root = self.make_kit()
        write(os.path.join(root, "agents", "b.md"), "---\nname: b\n---\nbody\n")
        self.assertExit(self.check(root), 1)


if __name__ == "__main__":
    unittest.main()
