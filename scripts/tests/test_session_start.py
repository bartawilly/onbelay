import json
import os
import unittest

from _support import TempCase, write

STATE = """# STATE
updated: 2026-01-12T15:00Z
head: feat/x @ 0123456789abcdef0123456789abcdef01234567

## Now

- L-001 building the balance colours

## Checks

- [ ] 2020-01-01T09:00Z CI on PR 12 -> read failures
- [x] 2020-01-01T09:00Z already handled -> nothing
- [ ] 2099-01-01T09:00Z review on PR 13 -> fold findings

## Next

- L-002

## Agents

- none
"""

LEDGER = "# Ledger\n- [ready] L-001 First | tier:UI | deps:- | branch:- | card:- | receipt:-\n"


class SessionStart(TempCase):
    def setUp(self):
        super().setUp()
        self.proj = self.repo(config={"version": 1})
        self.state = os.path.join(self.proj, ".onbelay")

    def text(self):
        proc = self.script("session-start.py", "--text", cwd=self.proj)
        self.assertExit(proc, 0)
        return proc.stdout

    def hook(self, cwd):
        proc = self.script("session-start.py", "--hook",
                           stdin=json.dumps({"session_id": "s", "cwd": cwd, "hook_event_name": "SessionStart"}),
                           cwd=self.tmp)
        self.assertExit(proc, 0)
        return proc.stdout

    def test_overdue_listed_ticked_and_future_not(self):
        write(os.path.join(self.state, "STATE.md"), STATE)
        out = self.text()
        self.assertIn("OVERDUE 2020-01-01T09:00Z CI on PR 12", out)
        self.assertNotIn("OVERDUE 2020-01-01T09:00Z already handled", out)
        self.assertNotIn("OVERDUE 2099", out)

    def test_injects_state_next_and_cards(self):
        write(os.path.join(self.state, "STATE.md"), STATE)
        write(os.path.join(self.state, "ledger.md"), LEDGER)
        self.script("ledger.py", "card", "new", "--blocks", "-", "--kind", "scope", cwd=self.proj)
        out = self.text()
        self.assertIn("L-001 building the balance colours", out)
        self.assertIn("Next item: L-001 [UI] First", out)
        self.assertIn("Q-0001 scope", out)

    def test_pause_resume_round_trip_fits_the_cap(self):
        big = STATE + "\n".join("- filler line %d for a long state file" % i for i in range(200))
        write(os.path.join(self.state, "STATE.md"), big)
        write(os.path.join(self.state, "ledger.md"), LEDGER)
        for _ in range(8):
            self.script("ledger.py", "card", "new", "--blocks", "-", "--kind", "money", cwd=self.proj)
        out = self.hook(self.proj)
        ctx = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(ctx["hookEventName"], "SessionStart")
        text = ctx["additionalContext"]
        self.assertLessEqual(len(text.encode("utf-8")), 1536)
        self.assertIn("OVERDUE", text)
        self.assertIn("Next item: L-001", text)
        self.assertIn("and 3 more", text)
        self.assertIn("trimmed", text)

    def test_no_root_is_silent(self):
        bare = os.path.join(self.tmp, "bare")
        os.makedirs(bare)
        self.assertEqual(self.hook(bare), "")

    def test_empty_project_is_silent(self):
        self.assertEqual(self.hook(self.proj), "")

    def broken(self, text):
        write(os.path.join(self.proj, "onbelay.config.json"), text)
        return json.loads(self.hook(self.proj))["hookSpecificOutput"]["additionalContext"]

    def test_broken_config_hint_printed_once(self):
        text = self.broken(json.dumps({"version": 1, "protect": {"hosts": {"prod": ["db"]}}}))
        self.assertEqual(text.count("$.protect.hosts.prod"), 1)
        self.assertIn("staging, production", text)
        self.assertIn("onbelay.config.json", text)

    def test_json_comment_hint_survives_a_full_state(self):
        big = STATE + "\n".join("- filler line %d for a long state file" % i for i in range(200))
        write(os.path.join(self.state, "STATE.md"), big)
        text = self.broken('{\n  "version": 1, // note\n  "commands": {}\n}\n')
        self.assertLessEqual(len(text.encode("utf-8")), 1536)
        self.assertIn("comment", text)
        self.assertIn("line 2", text)

    def test_valid_config_adds_nothing(self):
        write(os.path.join(self.state, "STATE.md"), STATE)
        self.assertNotIn("onbelay.config.json", self.text())


if __name__ == "__main__":
    unittest.main()
