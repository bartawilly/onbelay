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

    def test_works_from_inside_the_lane(self):
        self.lane("new", "one", "--item", "L-001")
        self.assertIn("one", self.lane("list", cwd=self.lane_path).stdout)


if __name__ == "__main__":
    unittest.main()
