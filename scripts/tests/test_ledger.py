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

    # suggested: work the agent found itself; it waits for a yes

    def set_config(self, cfg):
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(cfg))

    def test_add_suggested_is_stored_and_never_next(self):
        proc = self.ledger("add", "Fix token expiry", "--tier", "DEEP", "--suggested")
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout.strip(), "L-004")
        with open(self.ledger_file) as fh:
            self.assertIn("- [suggested] L-004 Fix token expiry | tier:DEEP | deps:- | branch:- | card:- | receipt:-\n",
                          fh.read())
        self.assertEqual(self.ledger("next").stdout.split("\t")[0], "L-001")
        sha = self.head()
        for ident in ("L-001", "L-002", "L-003"):
            self.assertExit(self.ledger("set", ident, "--receipt", sha), 0)
        proc = self.ledger("next")
        self.assertExit(proc, 3)
        self.assertEqual(proc.stdout, "")

    def test_add_state_flag(self):
        self.assertExit(self.ledger("add", "Found one", "--tier", "UI", "--state", "suggested"), 0)
        self.assertExit(self.ledger("add", "Asked one", "--tier", "UI", "--state", "ready"), 0)
        rows = self.rows()
        self.assertEqual(rows["L-004"]["state"], "suggested")
        self.assertEqual(rows["L-005"]["state"], "ready")
        for bad in ("blocked", "held", "done", "weird"):
            self.assertExit(self.ledger("add", "x", "--tier", "UI", "--state", bad), 2)
        self.assertExit(self.ledger("add", "x", "--tier", "UI", "--state", "ready", "--suggested"), 2)
        self.assertNotIn("L-006", self.rows())

    def test_set_ready_promotes_a_suggestion(self):
        self.ledger("add", "Found one", "--tier", "LIGHT", "--suggested")
        sha = self.head()
        for ident in ("L-001", "L-002", "L-003"):
            self.ledger("set", ident, "--receipt", sha)
        self.assertExit(self.ledger("next"), 3)
        self.assertExit(self.ledger("set", "L-004", "--state", "ready"), 0)
        self.assertEqual(self.ledger("next").stdout, "L-004\tLIGHT\tFound one\n")

    def test_a_suggestion_cannot_be_built_or_carded_before_a_yes(self):
        self.ledger("add", "Found one", "--tier", "LIGHT", "--suggested")
        proc = self.ledger("set", "L-004", "--receipt", self.head())
        self.assertExit(proc, 1)
        self.assertIn("--state ready", proc.stdout)
        self.assertEqual(self.rows()["L-004"]["receipt"], None)
        for args in (("--state", "done", "--receipt", self.head()), ("--state", "ready", "--receipt", self.head()),
                     ("--state", "held"), ("--state", "blocked"), ("--state", "done")):
            proc = self.ledger("set", "L-004", *args)
            self.assertExit(proc, 1)
            self.assertIn("--state ready", proc.stdout)
            self.assertEqual((self.rows()["L-004"]["state"], self.rows()["L-004"]["receipt"]), ("suggested", None))
        self.assertExit(self.ledger("set", "L-004", "--branch", "lane/found"), 0)
        for default in ("A", "none"):
            proc = self.ledger("card", "new", "--blocks", "L-004", "--kind", "scope", "--default", default)
            self.assertExit(proc, 2)
            self.assertIn("--state ready", proc.stderr)
        self.assertEqual(self.rows()["L-004"]["state"], "suggested")
        self.assertFalse(os.path.isdir(os.path.join(self.proj, ".onbelay", "questions", "open"))
                         and os.listdir(os.path.join(self.proj, ".onbelay", "questions", "open")))

    def test_list_puts_suggestions_under_their_own_heading(self):
        plain = self.ledger("list")
        self.assertExit(plain, 0)
        self.assertEqual(plain.stdout, "".join(line + "\n" for line in LEDGER.splitlines()[1:]))
        self.ledger("add", "Found one", "--tier", "LIGHT", "--suggested")
        self.ledger("add", "Asked later", "--tier", "UI")
        out = self.ledger("list").stdout.splitlines()
        heading = [i for i, line in enumerate(out) if line.startswith("Found, not started")]
        self.assertEqual(len(heading), 1, out)
        cut = heading[0]
        self.assertTrue(any("L-005" in line for line in out[:cut]))
        self.assertTrue(all("[suggested]" not in line for line in out[:cut]))
        self.assertEqual([line for line in out[cut + 1:] if line.startswith("- [")],
                         ["- [suggested] L-004 Found one | tier:LIGHT | deps:- | branch:- | card:- | receipt:-"])
        self.assertEqual(self.rows()["L-004"]["state"], "suggested")

    def test_empty_list_says_so(self):
        os.remove(self.ledger_file)
        proc = self.ledger("list")
        self.assertExit(proc, 0)
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1)
        self.assertEqual(self.ledger("list", "--json").stdout.strip(), "[]")

    def test_check_accepts_suggested_but_not_built(self):
        self.ledger("add", "Found one", "--tier", "LIGHT", "--suggested")
        self.assertExit(self.ledger("check"), 0)
        with open(self.ledger_file, "a") as fh:
            fh.write("- [suggested] L-005 Built anyway | tier:UI | deps:- | branch:- | card:- | receipt:%s\n"
                     % self.head())
        proc = self.ledger("check")
        self.assertExit(proc, 1)
        self.assertIn("L-005: suggested", proc.stdout)

    def test_build_found_work_true_stores_ready(self):
        self.set_config({"version": 1, "away": {"build_found_work": True}})
        self.assertExit(self.ledger("add", "Found one", "--tier", "LIGHT", "--suggested"), 0)
        self.assertEqual(self.rows()["L-004"]["state"], "ready")

    def test_build_found_work_false_or_unset_keeps_suggested(self):
        self.set_config({"version": 1, "away": {"build_found_work": False}})
        self.ledger("add", "One", "--tier", "LIGHT", "--suggested")
        self.set_config({"version": 1})
        self.ledger("add", "Two", "--tier", "LIGHT", "--suggested")
        rows = self.rows()
        self.assertEqual((rows["L-004"]["state"], rows["L-005"]["state"]), ("suggested", "suggested"))

    def test_a_broken_config_never_means_build_everything(self):
        for text in ("{", json.dumps({"version": 1, "away": {"build_found_work": "yes"}})):
            write(os.path.join(self.proj, "onbelay.config.json"), text)
            proc = self.ledger("add", "Found", "--tier", "LIGHT", "--suggested")
            self.assertExit(proc, 0)
            self.assertIn("suggested", proc.stderr)
        states = set(r["state"] for i, r in self.rows().items() if i in ("L-004", "L-005"))
        self.assertEqual(states, {"suggested"})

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
