import json
import os
import unittest

from _support import write
from _diffcase import DiffCase


class Tier(DiffCase):
    def floor(self):
        proc = self.gate("tier.py", "floor", "--base", "main")
        self.assertExit(proc, 0)
        return proc.stdout.strip()

    def check(self, body, *extra):
        return self.gate("tier.py", "check", "--base", "main", "--body-file", self.body(body), *extra)

    def test_floor_takes_highest_match(self):
        self.change("docs/a.md")
        self.assertEqual(self.floor(), "LIGHT")
        self.change("ui/page.html")
        self.assertEqual(self.floor(), "UI")
        self.change("migrations/002.sql")
        self.assertEqual(self.floor(), "DEEP")

    def test_unmatched_file_takes_default(self):
        self.change("app.py")
        self.assertEqual(self.floor(), "STANDARD")

    def test_single_star_is_one_segment(self):
        self.change("ui/deep/page.html")
        self.assertEqual(self.floor(), "STANDARD")

    def test_check_below_floor_fails(self):
        self.change("migrations/002.sql")
        proc = self.check("Tier: LIGHT\n")
        self.assertExit(proc, 1)
        self.assertIn("migrations/002.sql", proc.stdout)
        self.assertExit(self.check("Tier: DEEP\n"), 0)

    def test_raising_is_allowed(self):
        self.change("docs/a.md")
        self.assertExit(self.check("Tier: STANDARD\n"), 0)

    def test_strict_needs_a_tier_line(self):
        self.change("docs/a.md")
        self.assertExit(self.check("no tier here\n"), 0)
        self.assertExit(self.check("no tier here\n", "--strict"), 1)

    def test_unknown_tier_fails(self):
        self.change("docs/a.md")
        self.assertExit(self.check("Tier: HUGE\n"), 1)

    def test_event_body(self):
        self.change("migrations/002.sql")
        event = write(os.path.join(self.tmp, "e.json"), json.dumps({"pull_request": {"body": "Tier: UI"}}))
        self.assertExit(self.gate("tier.py", "check", "--base", "main", "--event", event, "--strict"), 1)

    def test_null_event_body(self):
        self.change("docs/a.md")
        event = write(os.path.join(self.tmp, "e.json"), json.dumps({"pull_request": {"body": None}}))
        self.assertExit(self.gate("tier.py", "check", "--base", "main", "--event", event), 0)
        self.assertExit(self.gate("tier.py", "check", "--base", "main", "--event", event, "--strict"), 1)

    def test_model(self):
        proc = self.gate("tier.py", "model", "DEEP")
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout.strip(), "strong high opus")
        self.assertEqual(self.gate("tier.py", "model", "LIGHT").stdout.strip(), "fast medium haiku")
        self.assertExit(self.gate("tier.py", "model", "HUGE"), 2)


if __name__ == "__main__":
    unittest.main()
