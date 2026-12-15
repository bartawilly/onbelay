"""keep-going: one fixture per Stop-hook step and per END path."""
import json
import os
import unittest

from _support import TempCase, git, write

LEDGER = """# Ledger
- [ready] L-001 First | tier:UI | deps:- | branch:- | card:- | receipt:-
- [ready] L-002 Second | tier:STANDARD | deps:- | branch:feat/two | card:- | receipt:-
"""


class KeepGoing(TempCase):
    def setUp(self):
        super().setUp()
        self.proj = self.repo(config={"version": 1})
        self.state = os.path.join(self.proj, ".onbelay")
        write(os.path.join(self.state, "ledger.md"), LEDGER)

    def kg(self, *args):
        return self.script("keep-going.py", *args, cwd=self.proj)

    def test_arm_refuses_without_a_valid_config_whatever_the_root(self):
        bare = os.path.join(self.tmp, "bare")
        os.makedirs(bare)
        for root, text in ((bare, None), (self.proj, "{"), (self.proj, '{"version": 1, "nope": true}')):
            if text is not None:
                write(os.path.join(root, "onbelay.config.json"), text)
            proc = self.script("keep-going.py", "--root", root, "arm", cwd=self.tmp)
            self.assertExit(proc, 2)
            self.assertIn("run setup first", proc.stderr)
            self.assertFalse(os.path.exists(os.path.join(root, ".onbelay", "away.json")))
        proc = self.script("keep-going.py", "arm", cwd=bare)
        self.assertExit(proc, 2)
        self.assertIn("run setup first", proc.stderr)

    def stop(self, session="s1", active=False, tasks=None, cwd=None):
        payload = {"session_id": session, "cwd": cwd or self.proj, "hook_event_name": "Stop",
                   "stop_hook_active": active, "background_tasks": tasks or []}
        proc = self.script("keep-going.py", "--hook", stdin=json.dumps(payload), cwd=self.proj)
        self.assertExit(proc, 0)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def away(self):
        with open(os.path.join(self.state, "away.json")) as fh:
            return json.load(fh)

    def set_spend_cmd(self, cmd):
        path = os.path.join(self.proj, "onbelay.config.json")
        with open(path) as fh:
            cfg = json.load(fh)
        cfg.setdefault("away", {})["spend_cmd"] = cmd
        write(path, json.dumps(cfg))

    def patch_away(self, **fields):
        data = self.away()
        data.update(fields)
        write(os.path.join(self.state, "away.json"), json.dumps(data))

    def armed(self):
        return os.path.exists(os.path.join(self.state, "away.json"))

    def brief(self):
        with open(os.path.join(self.state, "AWAY-BRIEF.md")) as fh:
            return fh.read()

    def assertEnded(self, out, why):
        self.assertIsNotNone(out)
        self.assertIn("systemMessage", out)
        self.assertIn(why, out["systemMessage"])
        self.assertFalse(self.armed())
        self.assertIn(why, self.brief())

    # arm / disarm / brief

    def test_arm_uses_flags_then_config(self):
        self.assertExit(self.kg("arm", "--max-continues", "3"), 0)
        data = self.away()
        self.assertEqual(data["max_continues"], 3)
        self.assertEqual(data["max_minutes"], 480)
        self.assertIsNone(data["session_id"])
        self.assertExit(self.kg("disarm"), 0)
        self.assertFalse(self.armed())

    def test_brief_prints_sections(self):
        proc = self.kg("brief")
        self.assertExit(proc, 0)
        for heading in ("# Away brief", "## Done", "## Answer these", "## Merge these", "## Not started"):
            self.assertIn(heading, proc.stdout)

    # step 1
    def test_step1_not_armed_is_silent(self):
        self.assertIsNone(self.stop())

    def test_no_root_is_silent(self):
        bare = os.path.join(self.tmp, "bare")
        os.makedirs(bare)
        self.assertIsNone(self.stop(cwd=bare))

    # step 2
    def test_step2_binds_first_session_and_ignores_others(self):
        self.kg("arm")
        out = self.stop(session="s1")
        self.assertEqual(out["decision"], "block")
        self.assertEqual(self.away()["session_id"], "s1")
        self.assertIsNone(self.stop(session="other"))
        self.assertEqual(self.away()["continues"], 1)

    # step 3
    def test_step3_running_background_task_lets_stop_through(self):
        self.kg("arm")
        self.assertIsNone(self.stop(tasks=[{"id": "t1", "status": "running"}]))
        self.assertTrue(self.armed())
        out = self.stop(tasks=[{"id": "t1", "status": "completed"}])
        self.assertEqual(out["decision"], "block")

    # step 5: every END path
    def test_end_when_no_next_item(self):
        sha = git(self.proj, "rev-parse", "HEAD", env=self.env)
        self.kg("arm")
        for ident in ("L-001", "L-002"):
            self.script("ledger.py", "set", ident, "--receipt", sha, cwd=self.proj)
        out = self.stop()
        self.assertEnded(out, "no ready item left")
        text = self.brief()
        self.assertIn("L-001 First: receipt " + sha, text)
        self.assertIn("L-002 on feat/two", text)

    def test_end_at_max_continues(self):
        self.kg("arm", "--max-continues", "2")
        self.assertEqual(self.stop()["decision"], "block")
        self.assertEqual(self.stop()["decision"], "block")
        self.assertEnded(self.stop(), "reached 2 continues")

    def test_end_at_max_minutes(self):
        self.kg("arm", "--max-minutes", "30")
        self.patch_away(armed_at="2020-01-01T00:00:00Z")
        self.assertEnded(self.stop(), "reached 30 minutes")

    def test_end_when_spend_reached(self):
        self.kg("arm")
        self.set_spend_cmd("echo 12.5")
        self.patch_away(max_spend=10)
        self.assertEnded(self.stop(), "spend 12.5 reached")

    def test_spend_below_cap_continues(self):
        self.kg("arm")
        self.set_spend_cmd("echo 3")
        self.patch_away(max_spend=10)
        self.assertEqual(self.stop()["decision"], "block")

    def test_spend_cmd_in_away_json_is_ignored(self):
        self.assertExit(self.kg("arm"), 0)
        marker = os.path.join(self.proj, "pwned")
        self.patch_away(spend_cmd="touch %s" % marker, max_spend=0)
        out = self.stop()
        self.assertEqual(out["decision"], "block")
        self.assertFalse(os.path.exists(marker))

    def test_spend_cmd_runs_without_a_shell(self):
        self.assertExit(self.kg("arm"), 0)
        marker = os.path.join(self.proj, "pwned")
        self.set_spend_cmd("echo 1; touch %s" % marker)
        self.patch_away(max_spend=10)
        self.stop()
        self.assertFalse(os.path.exists(marker))

    def test_end_when_spend_unreadable(self):
        self.kg("arm")
        self.set_spend_cmd("echo not-a-number")
        self.patch_away(max_spend=10)
        self.assertEnded(self.stop(), "spend unreadable")

    # step 6
    def test_step6_two_strikes_without_change_end(self):
        self.kg("arm")
        self.assertEqual(self.stop(active=False)["decision"], "block")
        self.assertEqual(self.stop(active=True)["decision"], "block")
        self.assertEqual(self.away()["strikes"], 1)
        self.assertEnded(self.stop(active=True), "stalled")

    def test_step6_progress_resets_strikes(self):
        self.kg("arm")
        self.stop(active=False)
        self.stop(active=True)
        self.script("ledger.py", "card", "new", "--blocks", "L-001", "--kind", "money", cwd=self.proj)
        out = self.stop(active=True)
        self.assertEqual(out["decision"], "block")
        self.assertEqual(self.away()["strikes"], 0)
        self.assertIn("L-002", out["reason"])

    # step 7
    def test_step7_block_names_next_and_cards(self):
        self.kg("arm")
        out = self.stop()
        self.assertEqual(out["decision"], "block")
        self.assertIn("L-001", out["reason"])
        self.assertIn("card", out["reason"])
        data = self.away()
        self.assertEqual(data["continues"], 1)
        self.assertTrue(data["last_fp"])

    def test_brief_lists_open_cards(self):
        self.kg("arm")
        self.script("ledger.py", "card", "new", "--blocks", "L-001", "--kind", "money", cwd=self.proj)
        self.script("ledger.py", "card", "new", "--blocks", "L-002", "--kind", "scope", cwd=self.proj)
        out = self.stop()
        self.assertEnded(out, "no ready item left")
        text = self.brief()
        self.assertIn("Q-0001 (money, blocks L-001", text)
        self.assertIn("L-002 [blocked] Second", text)

    # errors
    def test_exception_exits_0_silently(self):
        write(os.path.join(self.state, "away.json"), "{broken")
        self.assertIsNone(self.stop())

    def test_garbage_stdin_exits_0(self):
        self.kg("arm")
        proc = self.script("keep-going.py", "--hook", stdin="not json", cwd=self.proj)
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout, "")


if __name__ == "__main__":
    unittest.main()
