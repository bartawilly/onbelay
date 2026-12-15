import json
import os
import subprocess
import sys
import unittest

from _support import TempCase, write

LEDGER = "# Ledger\n- [ready] L-001 First | tier:UI | deps:- | branch:- | card:- | receipt:-\n"


class Lane(TempCase):
    def setUp(self):
        super().setUp()
        self.proj = self.repo(config={"version": 1})
        self.state = os.path.join(self.proj, ".onbelay")
        write(os.path.join(self.state, "ledger.md"), LEDGER)
        self.lane_path = os.path.join(self.tmp, "proj-lanes", "one")

    def lane(self, *args, cwd=None):
        return self.script("lane.py", *args, cwd=cwd or self.proj)

    def registry(self):
        with open(os.path.join(self.state, "lanes", "registry.json")) as fh:
            return json.load(fh)

    def test_new_makes_worktree_files_registry_and_branch(self):
        proc = self.lane("new", "one", "--item", "L-001")
        self.assertExit(proc, 0)
        self.assertEqual(os.path.realpath(proc.stdout.strip()), os.path.realpath(self.lane_path))
        self.assertTrue(os.path.isdir(os.path.join(self.lane_path, ".git")) or
                        os.path.isfile(os.path.join(self.lane_path, ".git")))
        for name in ("BRIEF.md", "RULINGS.md", "READY.md", "RESUME.md"):
            self.assertTrue(os.path.isfile(os.path.join(self.state, "lanes", "one", name)), name)
        self.assertEqual(self.registry()["lanes"]["one"]["branch"], "lane/one")
        with open(os.path.join(self.state, "ledger.md")) as fh:
            self.assertIn("branch:lane/one", fh.read())

    def test_new_refuses_bad_input(self):
        self.assertExit(self.lane("new", "Bad Name", "--item", "L-001"), 2)
        self.assertExit(self.lane("new", "two", "--item", "L-404"), 2)
        self.lane("new", "one", "--item", "L-001")
        self.assertExit(self.lane("new", "one", "--item", "L-001"), 2)

    def test_reg_list_and_clean_stop_only_recorded_pid(self):
        self.lane("new", "one", "--item", "L-001")
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            marker = os.path.join(self.tmp, "cleaned")
            self.assertExit(self.lane("reg", "one", "--pid", str(sleeper.pid)), 0)
            self.assertExit(self.lane("reg", "one", "--cleanup", "touch %s" % marker), 0)
            listing = self.lane("list").stdout
            self.assertIn("one\tL-001\tlane/one", listing)
            self.assertIn("2 resources", listing)
            self.assertExit(self.lane("clean", "one"), 0)
            self.assertEqual(sleeper.wait(timeout=10), -15)
            self.assertIsNone(bystander.poll())
            self.assertTrue(os.path.exists(marker))
            self.assertFalse(os.path.exists(self.lane_path))
            self.assertEqual(self.registry()["lanes"], {})
        finally:
            for proc in (sleeper, bystander):
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait()

    def test_reg_refuses_group_and_init_pids(self):
        self.lane("new", "one", "--item", "L-001")
        for pid in ("-1", "0", "1"):
            self.assertExit(self.lane("reg", "one", "--pid", pid), 2)
        self.assertEqual(self.registry()["lanes"]["one"]["resources"], [])

    def test_clean_keeps_a_dirty_worktree(self):
        self.lane("new", "one", "--item", "L-001")
        write(os.path.join(self.lane_path, "README.md"), "edited\n")
        proc = self.lane("clean", "one")
        self.assertExit(proc, 1)
        self.assertTrue(os.path.exists(self.lane_path))
        self.assertIn("one", self.registry()["lanes"])

    def test_cleanup_runs_as_argv_without_a_shell(self):
        self.lane("new", "one", "--item", "L-001")
        marker = os.path.join(self.tmp, "with space")
        self.assertExit(self.lane("reg", "one", "--cleanup", "touch '%s'" % marker), 0)
        self.assertExit(self.lane("clean", "one"), 0)
        self.assertTrue(os.path.exists(marker))

    def test_reg_refuses_shell_syntax(self):
        self.lane("new", "one", "--item", "L-001")
        a, b = os.path.join(self.tmp, "a"), os.path.join(self.tmp, "b")
        for cmd in ("touch %s && touch %s" % (a, b), "touch %s; touch %s" % (a, b), "touch %s | cat" % a,
                    "touch %s > %s" % (a, b), "touch $HOME/a", "touch `echo a`", "(touch %s)" % a, "touch %s &" % a):
            proc = self.lane("reg", "one", "--cleanup", cmd)
            self.assertExit(proc, 2)
            self.assertIn("one command", proc.stderr)
        self.assertEqual(self.registry()["lanes"]["one"]["resources"], [])

    def test_reg_refuses_what_the_guard_denies(self):
        self.lane("new", "one", "--item", "L-001")
        for cmd in ("git push origin main", "kill -9 -1"):
            proc = self.lane("reg", "one", "--cleanup", cmd)
            self.assertExit(proc, 2)
            self.assertIn("protect", proc.stderr)
        self.assertEqual(self.registry()["lanes"]["one"]["resources"], [])

    def test_a_broken_config_refuses_every_cleanup(self):
        self.lane("new", "one", "--item", "L-001")
        write(os.path.join(self.proj, "onbelay.config.json"), '{"version": 1, "nope": true}')
        proc = self.lane("reg", "one", "--cleanup", "touch %s" % os.path.join(self.tmp, "a"))
        self.assertExit(proc, 2)
        self.assertIn("guard error", proc.stderr)

    def test_clean_judges_the_stored_string_again(self):
        # registry.json is local state any process can write, so clean never trusts it.
        self.lane("new", "one", "--item", "L-001")
        a, b = os.path.join(self.tmp, "a"), os.path.join(self.tmp, "b")
        reg = self.registry()
        reg["lanes"]["one"]["resources"] = [{"pid": None, "cleanup": "touch %s; touch %s" % (a, b)},
                                            {"pid": None, "cleanup": "git push origin main"}]
        with open(os.path.join(self.state, "lanes", "registry.json"), "w") as fh:
            json.dump(reg, fh)
        proc = self.lane("clean", "one")
        self.assertExit(proc, 1)
        self.assertIn("refused", proc.stdout)
        self.assertFalse(os.path.exists(a))
        self.assertFalse(os.path.exists(b))
        self.assertIn("one", self.registry()["lanes"])

    def test_works_from_inside_the_lane(self):
        self.lane("new", "one", "--item", "L-001")
        self.assertIn("one", self.lane("list", cwd=self.lane_path).stdout)


if __name__ == "__main__":
    unittest.main()
