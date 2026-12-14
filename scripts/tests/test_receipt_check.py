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
        self.assertExit(self.check(self.report("fixed in %s\n" % self.head[:9])), 0)

    def test_invented_id_in_prose_fails(self):
        self.assertExit(self.check(self.report("built at %s and %s\n" % (self.head, "deadbee1"))), 1)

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
