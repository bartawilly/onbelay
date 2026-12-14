import json
import os
import unittest

from _support import TempCase, git, write

LEDGER = """# Ledger
- [ready] L-001 First thing | tier:UI | deps:- | branch:- | card:- | receipt:-
- [ready] L-002 Second thing | tier:DEEP | deps:- | branch:- | card:- | receipt:-
- [ready] L-003 Needs two | tier:UI | deps:L-002 | branch:- | card:- | receipt:-
"""


class Ledger(TempCase):
    def setUp(self):
        super().setUp()
        self.proj = self.repo(config={"version": 1})
        self.ledger_file = os.path.join(self.proj, ".onbelay", "ledger.md")
        write(self.ledger_file, LEDGER)

    def ledger(self, *args, cwd=None):
        return self.script("ledger.py", *args, cwd=cwd or self.proj)

    def rows(self):
        proc = self.ledger("list", "--json")
        self.assertExit(proc, 0)
        return dict((r["id"], r) for r in json.loads(proc.stdout))

    def head(self):
        return git(self.proj, "rev-parse", "HEAD", env=self.env)

    def test_next_returns_first_ready(self):
        proc = self.ledger("next")
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout, "L-001\tUI\tFirst thing\n")

    def test_blocked_item_is_skipped_and_the_other_is_next(self):
        self.assertExit(self.ledger("card", "new", "--blocks", "L-001", "--kind", "money", "--title", "Fee?"), 0)
        self.assertEqual(self.rows()["L-001"]["state"], "blocked")
        self.assertEqual(self.ledger("next").stdout.split("\t")[0], "L-002")

    def test_held_item_is_still_next(self):
        self.assertExit(self.ledger("card", "new", "--blocks", "L-001", "--kind", "scope", "--default", "A"), 0)
        self.assertEqual(self.rows()["L-001"]["state"], "held")
        self.assertEqual(self.ledger("next").stdout.split("\t")[0], "L-001")

    def test_deps_need_a_receipt(self):
        sha = self.head()
        self.ledger("set", "L-001", "--receipt", sha)
        self.ledger("set", "L-002", "--receipt", sha)
        self.assertEqual(self.ledger("next").stdout.split("\t")[0], "L-003")

    def test_none_exits_3(self):
        sha = self.head()
        for ident in ("L-001", "L-002", "L-003"):
            self.assertExit(self.ledger("set", ident, "--receipt", sha), 0)
        proc = self.ledger("next")
        self.assertExit(proc, 3)
        self.assertEqual(proc.stdout, "")

    def test_no_ledger_exits_3(self):
        os.remove(self.ledger_file)
        self.assertExit(self.ledger("next"), 3)

    def test_receipt_must_resolve(self):
        self.assertExit(self.ledger("set", "L-001", "--receipt", "1" * 40), 1)
        self.assertExit(self.ledger("set", "L-001", "--receipt", "abc"), 1)
        self.assertExit(self.ledger("set", "L-001", "--state", "done"), 1)
        self.assertExit(self.ledger("set", "L-001", "--state", "done", "--receipt", self.head()), 0)
        self.assertEqual(self.rows()["L-001"]["state"], "done")

    def test_add_appends_with_next_id(self):
        proc = self.ledger("add", "Third thing", "--tier", "LIGHT", "--deps", "L-001")
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout.strip(), "L-004")
        self.assertEqual(self.rows()["L-004"]["deps"], ["L-001"])
        self.assertExit(self.ledger("add", "Bad | title", "--tier", "LIGHT"), 2)
        self.assertExit(self.ledger("add", "x", "--tier", "HUGE"), 2)
        self.assertExit(self.ledger("add", "x", "--tier", "UI", "--deps", "L-099"), 2)

    def test_add_creates_the_ledger(self):
        os.remove(self.ledger_file)
        self.assertEqual(self.ledger("add", "Only", "--tier", "UI").stdout.strip(), "L-001")

    def test_set_keeps_other_lines(self):
        with open(self.ledger_file) as fh:
            before = fh.read().splitlines()
        self.ledger("set", "L-002", "--branch", "lane/two")
        with open(self.ledger_file) as fh:
            after = fh.read().splitlines()
        self.assertEqual(before[:2], after[:2])
        self.assertEqual(before[3:], after[3:])
        self.assertIn("branch:lane/two", after[2])

    def test_card_file_format(self):
        proc = self.ledger("card", "new", "--blocks", "L-002", "--kind", "money")
        self.assertExit(proc, 0)
        path = os.path.join(self.proj, proc.stdout.strip())
        self.assertTrue(path.endswith(".md") and os.path.isfile(path), path)
        with open(path) as fh:
            text = fh.read()
        for key in ("id: Q-0001", "kind: money", "blocks: L-002", "asked: ", "default: none", "key: "):
            self.assertIn(key, text)
        last = -1
        for section in ("Question", "Blocks", "Example", "Options", "Recommendation", "Default", "Answer", "Applied"):
            pos = text.index("## " + section)
            self.assertGreater(pos, last)
            last = pos
        self.assertEqual(self.rows()["L-002"]["card"], "Q-0001")
        self.assertExit(self.ledger("card", "new", "--blocks", "L-002", "--kind", "weather"), 2)
        self.assertExit(self.ledger("card", "new", "--blocks", "L-009", "--kind", "money"), 2)

    def test_close_blocked_becomes_ready(self):
        self.ledger("card", "new", "--blocks", "L-001", "--kind", "money")
        self.assertExit(self.ledger("card", "close", "Q-0001"), 0)
        self.assertEqual(self.rows()["L-001"]["state"], "ready")
        self.assertTrue(os.listdir(os.path.join(self.proj, ".onbelay", "questions", "closed")))
        self.assertEqual(os.listdir(os.path.join(self.proj, ".onbelay", "questions", "open")), [])

    def test_close_held_built_becomes_done_else_ready(self):
        self.ledger("card", "new", "--blocks", "L-001", "--kind", "scope", "--default", "B")
        self.ledger("card", "new", "--blocks", "L-002", "--kind", "scope", "--default", "A")
        self.ledger("set", "L-001", "--receipt", self.head())
        self.assertEqual(self.rows()["L-001"]["state"], "held")
        self.ledger("card", "close", "Q-0001")
        self.ledger("card", "close", "Q-0002")
        rows = self.rows()
        self.assertEqual(rows["L-001"]["state"], "done")
        self.assertEqual(rows["L-002"]["state"], "ready")

    def test_check(self):
        self.assertExit(self.ledger("check"), 0)
        with open(self.ledger_file, "a") as fh:
            fh.write("- [done] L-004 Fake | tier:UI | deps:L-009 | branch:- | card:- | receipt:%s\n" % ("2" * 40))
            fh.write("- [blocked] L-005 No card | tier:UI | deps:- | branch:- | card:- | receipt:-\n")
            fh.write("- [ready] broken line\n")
        proc = self.ledger("check")
        self.assertExit(proc, 1)
        for needle in ("unknown dep L-009", "does not resolve", "without an open card", "not a ledger line"):
            self.assertIn(needle, proc.stdout)

    def test_state_is_shared_from_a_lane_worktree(self):
        lane = os.path.join(self.tmp, "lane-a")
        git(self.proj, "worktree", "add", "-q", "-b", "lane/a", lane, env=self.env)
        proc = self.ledger("next", cwd=lane)
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout.split("\t")[0], "L-001")
        self.ledger("card", "new", "--blocks", "L-001", "--kind", "money", cwd=lane)
        self.assertEqual(len(os.listdir(os.path.join(self.proj, ".onbelay", "questions", "open"))), 1)
        self.assertFalse(os.path.exists(os.path.join(lane, ".onbelay", "questions")))


if __name__ == "__main__":
    unittest.main()
