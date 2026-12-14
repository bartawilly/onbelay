import json
import os
import unittest

from _support import write
from _diffcase import DiffCase


class DocFreshness(DiffCase):
    def run_gate(self, *args):
        return self.gate("doc-freshness.py", "--base", "main", *args)

    def test_code_without_doc_fails(self):
        self.change("split.py", "x = 2\n")
        proc = self.run_gate()
        self.assertExit(proc, 1)
        self.assertIn("docs/money.md", proc.stdout)

    def test_code_with_doc_passes(self):
        self.change("split.py", "x = 2\n")
        self.change("docs/money.md", "m2\n")
        self.assertExit(self.run_gate(), 0)

    def test_one_of_several_docs_is_enough(self):
        self.change("src/a/b.py", "y\n")
        self.assertExit(self.run_gate(), 1)
        self.change("docs/ops.md", "ops\n")
        self.assertExit(self.run_gate(), 0)

    def test_unmapped_change_passes(self):
        self.change("other.py", "z\n")
        self.assertExit(self.run_gate(), 0)

    def test_waiver_in_body_needs_a_reason(self):
        self.change("split.py", "x = 2\n")
        self.assertExit(self.run_gate("--body-file", self.body("Doc-Impact: none\n")), 1)
        self.assertExit(self.run_gate("--body-file", self.body("Doc-Impact: none - rename only\n")), 0)
        self.assertExit(self.run_gate("--body-file", self.body("Doc-Impact: none \u2014 comment only\n")), 0)

    def test_waiver_in_commit_message(self):
        self.change("split.py", "x = 2\n", message="tidy\n\nDoc-Impact: none -- whitespace")
        self.assertExit(self.run_gate(), 0)

    def test_event_body(self):
        self.change("split.py", "x = 2\n")
        event = write(os.path.join(self.tmp, "event.json"),
                      json.dumps({"pull_request": {"body": "Doc-Impact: none - typo"}}))
        self.assertExit(self.run_gate("--event", event), 0)

    def test_null_event_body_is_no_waiver(self):
        self.change("split.py", "x = 2\n")
        event = write(os.path.join(self.tmp, "event.json"), json.dumps({"pull_request": {"body": None}}))
        self.assertExit(self.run_gate("--event", event), 1)

    def test_files_from(self):
        listing = write(os.path.join(self.tmp, "files.txt"), "split.py\n")
        self.assertExit(self.gate("doc-freshness.py", "--files-from", listing,
                                  "--body-file", self.body("x\n")), 1)

    def test_no_map_is_a_no_op(self):
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps({"version": 1}))
        self.change("split.py", "x = 3\n")
        self.assertExit(self.run_gate(), 0)


if __name__ == "__main__":
    unittest.main()
