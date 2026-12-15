import json
import os
import unittest

from _support import TempCase, git, write

INVENTED = "8f14e45fceea167a5a36dedd4bea2543e1c1d1f0"


class ReceiptCheck(TempCase):
    def setUp(self):
        super().setUp()
        self.proj = self.repo(config={"version": 1})
        self.head = git(self.proj, "rev-parse", "HEAD", env=self.env)

    def check(self, *args):
        return self.script("receipt-check.py", *args, cwd=self.proj)

    def report(self, text):
        return write(os.path.join(self.tmp, "report.md"), text)

    def test_real_head_passes(self):
        self.assertExit(self.check("--head", self.report("HEAD: %s\nREADY-TO-PUSH\n" % self.head)), 0)

    def test_invented_head_fails(self):
        proc = self.check("--head", self.report("HEAD: %s\n" % INVENTED))
        self.assertExit(proc, 1)
        self.assertIn(INVENTED, proc.stdout)

    def test_head_line_must_be_first(self):
        self.assertExit(self.check("--head", self.report("Done.\nHEAD: %s\n" % self.head)), 1)

    def test_short_ids_resolve(self):
        proc = self.check(self.report("fixed in commit `%s`\n" % self.head[:9]))
        self.assertExit(proc, 0)
        self.assertIn("(1 ids)", proc.stdout)

    def test_invented_backticked_id_in_commit_context_fails(self):
        proc = self.check(self.report("Built at commit `%s` and `%s`\n" % (self.head, "deadbee1")))
        self.assertExit(proc, 1)
        self.assertIn("deadbee1", proc.stdout)

    def test_head_line_is_judged_anywhere(self):
        self.assertExit(self.check(self.report("Done.\nHEAD: %s\n" % "deadbee1")), 1)
        self.assertExit(self.check(self.report("Done.\nHEAD: `%s`\n" % self.head)), 0)

    def test_ledger_receipt_field(self):
        line = "- [done] L-001 x | tier:LIGHT | deps:- | branch:- | card:- | receipt:%s\n"
        self.assertExit(self.check(self.report(line % "deadbee1")), 1)
        self.assertExit(self.check(self.report(line % self.head)), 0)

    def test_hex_words_outside_a_commit_position_are_not_ids(self):
        text = ("Preview: https://1a2b3c4d.x.pages.dev (build 1a2b3c4d), colour #1d2733ff,\n"
                "built at deadbee1 in prose,\n"
                "a `cafe1234` span with no context word on its line,\n"
                "and commit `https://1a2b3c4d.x.pages.dev` whose span is not an id.\n"
                "receipt: 1a2b3c4d.x.pages.dev\n")
        proc = self.check(self.report(text))
        self.assertExit(proc, 0)
        self.assertIn("(0 ids)", proc.stdout)

    def test_ordinary_backticked_hex_is_not_an_id(self):
        text = "Fixed colour `1d2733ff` on the badge.\nThe preview build `1a2b3c4d` is live.\nmerged `cafe1234` styles\n"
        proc = self.check(self.report(text))
        self.assertExit(proc, 0)
        self.assertIn("(0 ids)", proc.stdout)

    def test_kit_pr_body_slots_are_judged(self):
        # templates/pr-body.md and READY.md: HEAD:, Base:, a reviewer's head SHA, receipts.
        slots = ["HEAD: %s", "- Base: %s (`git merge-base --is-ancestor BASE HEAD`: exit 0)",
                 "- Reviewer: adversarial, clean, head %s", "- L-001 done: receipt %s",
                 "- L-001 on lane (receipt %s)", "Built on commit `%s`."]
        for slot in slots:
            text = "Summary\n" + slot % "deadbee1" + "\n"
            event = write(os.path.join(self.tmp, "e.json"), json.dumps({"pull_request": {"body": text}}))
            proc = self.check("--event", event)
            self.assertExit(proc, 1)
            self.assertIn("(1 ids)", proc.stdout, slot)
            ok = write(os.path.join(self.tmp, "e.json"),
                       json.dumps({"pull_request": {"body": "Summary\n" + slot % self.head + "\n"}}))
            self.assertExit(self.check("--event", ok), 0)

    def test_digits_only(self):
        # A labelled slot is a claim whatever its digits; a backticked number with no letter is not.
        self.assertExit(self.check(self.report("receipt 20261215\n")), 1)
        self.assertExit(self.check(self.report("commit count `20261215`\n")), 0)

    def test_numbers_and_words_are_not_ids(self):
        self.assertExit(self.check(self.report("on 20261214 we saw deadbeef and facade, issue 1234567\n")), 0)

    def test_event_body(self):
        event = write(os.path.join(self.tmp, "e.json"),
                      json.dumps({"pull_request": {"body": "Receipt %s" % INVENTED}}))
        self.assertExit(self.check("--event", event), 1)

    def test_null_event_body_passes(self):
        event = write(os.path.join(self.tmp, "e.json"), json.dumps({"pull_request": {"body": None}}))
        proc = self.check("--event", event)
        self.assertExit(proc, 0)
        self.assertIn("(0 ids)", proc.stdout)

    def test_usage(self):
        self.assertExit(self.check(), 2)


if __name__ == "__main__":
    unittest.main()
