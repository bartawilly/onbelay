"""keep-going: one fixture per Stop-hook step and per END path."""
import datetime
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
        self.assertIn("AWAY-BRIEF.md", out["systemMessage"])
        self.assertFalse(self.armed())
        last = self.brief().rstrip("\n").splitlines()[-1]
        self.assertTrue(last.startswith("Stopped after "), last)
        self.assertIn(why, last)

    def arm_ago(self, minutes, *args):
        self.assertExit(self.kg("arm", *args), 0)
        when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes, seconds=10)
        self.patch_away(armed_at=when.strftime("%Y-%m-%dT%H:%M:%SZ"))

    def sections(self, text):
        out, name = {}, None
        for line in text.rstrip("\n").splitlines()[:-1]:  # the last line says how it ended
            if line.startswith("## "):
                name = line[3:]
                out[name] = []
            elif name and line.strip():
                out[name].append(line)
        return out

    # arm / disarm / brief

    def test_arm_uses_flags_then_config(self):
        self.assertExit(self.kg("arm", "--max-continues", "3"), 0)
        data = self.away()
        self.assertEqual(data["max_continues"], 3)
        self.assertEqual(data["max_minutes"], 120)
        self.assertIsNone(data["session_id"])
        self.assertExit(self.kg("disarm"), 0)
        self.assertFalse(self.armed())

    def test_arm_says_the_caps_aloud(self):
        proc = self.kg("arm")
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout, "Working alone for up to 2 hours or 25 steps, whichever comes first. "
                                      "Say 'I'm back' or 'stop' any time.\n")
        for args, said in ((("--max-minutes", "30", "--max-continues", "1"), "up to 30 minutes or 1 step,"),
                           (("--max-minutes", "90"), "up to 1 hour 30 minutes or 25 steps,"),
                           (("--max-minutes", "1", "--max-continues", "2"), "up to 1 minute or 2 steps,")):
            self.assertIn(said, self.kg("arm", *args).stdout)
        path = os.path.join(self.proj, "onbelay.config.json")
        write(path, json.dumps({"version": 1, "away": {"max_minutes": 60, "max_continues": 5}}))
        self.assertIn("up to 1 hour or 5 steps,", self.kg("arm").stdout)

    def test_brief_prints_sections_in_order_with_plain_headings(self):
        proc = self.kg("brief")
        self.assertExit(proc, 0)
        headings = [line for line in proc.stdout.splitlines() if line.startswith("#")]
        self.assertEqual(headings, ["# While you were away", "## Done", "## Needs you",
                                    "## Found, not started", "## Not started"])
        self.assertEqual(proc.stdout.rstrip("\n").splitlines()[-1], "Not working alone right now.")

    def test_brief_after_the_run_keeps_how_it_ended(self):
        self.arm_ago(5, "--max-continues", "1")
        self.stop()
        self.assertEnded(self.stop(), "reached the limit of 1 step")
        saved = self.brief().rstrip("\n").splitlines()[-1]
        self.assertEqual(self.kg("brief").stdout.rstrip("\n").splitlines()[-1], saved)
        self.arm_ago(7)
        self.kg("disarm")
        self.assertEqual(self.kg("brief").stdout.rstrip("\n").splitlines()[-1],
                         "Stopped after 7 minutes: you said you were back or asked me to stop.")

    def test_refusal_follows_build_found_work(self):
        self.kg("arm")
        self.assertIn("is not built", self.stop()["reason"])
        write(os.path.join(self.proj, "onbelay.config.json"),
              json.dumps({"version": 1, "away": {"build_found_work": True}}))
        reason = self.stop()["reason"]
        self.assertNotIn("is not built", reason)
        self.assertIn("this project builds found work too", reason)

    def test_brief_while_armed_says_so(self):
        self.arm_ago(12)
        self.stop()
        last = self.kg("brief").stdout.rstrip("\n").splitlines()[-1]
        self.assertEqual(last, "Still working alone: 12 minutes so far, step 1 of 25.")

    def test_disarm_writes_the_summary_with_the_real_reason(self):
        self.arm_ago(30)
        proc = self.kg("disarm")
        self.assertExit(proc, 0)
        self.assertIn("after 30 minutes", proc.stdout)
        self.assertFalse(self.armed())
        self.assertEqual(self.brief().rstrip("\n").splitlines()[-1],
                         "Stopped after 30 minutes: you said you were back or asked me to stop.")
        os.remove(os.path.join(self.state, "AWAY-BRIEF.md"))
        proc = self.kg("disarm")
        self.assertExit(proc, 0)
        self.assertFalse(os.path.exists(os.path.join(self.state, "AWAY-BRIEF.md")))
        write(os.path.join(self.state, "away.json"), "{broken")
        self.assertExit(self.kg("disarm"), 0)
        self.assertFalse(self.armed())

    def test_brief_puts_every_item_in_one_section_in_plain_words(self):
        sha = git(self.proj, "rev-parse", "HEAD", env=self.env)
        write(os.path.join(self.state, "ledger.md"), LEDGER + (
            "- [ready] L-003 Third | tier:UI | deps:L-004 | branch:- | card:- | receipt:-\n"
            "- [ready] L-004 Fourth | tier:UI | deps:- | branch:- | card:- | receipt:-\n"
            "- [ready] L-005 Fifth | tier:UI | deps:- | branch:feat/five | card:- | receipt:-\n"))
        led = lambda *a: self.assertExit(self.script("ledger.py", *a, cwd=self.proj), 0)  # noqa: E731
        led("set", "L-005", "--receipt", sha)
        led("card", "new", "--blocks", "L-001", "--kind", "money", "--title", "What fee applies?")
        led("card", "new", "--blocks", "L-002", "--kind", "scope", "--title", "Keep the old page?",
            "--default", "A")
        led("set", "L-002", "--receipt", sha)
        led("card", "new", "--blocks", "-", "--kind", "permission", "--title", "May I run the migration?")
        led("add", "Fix token expiry", "--tier", "DEEP", "--suggested")
        text = self.kg("brief").stdout
        got = self.sections(text)
        short = sha[:7]
        self.assertEqual(got["Done"], [
            "- Second: branch feat/two, commit %s, built on my best guess, waiting on your answer "
            "before it merges (L-002, Q-0002)" % short,
            "- Fifth: branch feat/five, commit %s (L-005)" % short])
        self.assertEqual(got["Needs you"], [
            "- What fee applies? (Q-0001). Holds up: First (L-001).",
            "- Keep the old page? (Q-0002). Holds up: merging Second (L-002), built on my best guess (option A).",
            "- May I run the migration? (Q-0003). Holds up: nothing on the list."])
        self.assertEqual(got["Found, not started"], [
            "Say \"do <title>\" to start one.",
            "- Fix token expiry (L-006)"])
        self.assertEqual(got["Not started"], [
            "- First: waiting on your answer (L-001, Q-0001)",
            "- Third: waits for Fourth (L-003)",
            "- Fourth: not reached (L-004)"])
        body = "\n".join(text.splitlines()).lower()
        for word in ("ledger", "card", "receipt", "held", "blocked", "[ready]"):
            self.assertNotIn(word, body)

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
        self.assertEnded(out, "nothing left I can build without you")
        text = self.brief()
        self.assertIn("- First: commit %s (L-001)" % sha[:7], text)
        self.assertIn("- Second: branch feat/two, commit %s (L-002)" % sha[:7], text)
        self.assertIn("Stopped after less than a minute: nothing left I can build without you.", text)

    def test_end_when_only_suggestions_are_left(self):
        sha = git(self.proj, "rev-parse", "HEAD", env=self.env)
        self.kg("arm")
        for ident in ("L-001", "L-002"):
            self.script("ledger.py", "set", ident, "--receipt", sha, cwd=self.proj)
        self.script("ledger.py", "add", "Fix token expiry", "--tier", "DEEP", "--suggested", cwd=self.proj)
        self.assertEnded(self.stop(), "nothing left I can build without you")
        self.assertEqual(self.sections(self.brief())["Found, not started"],
                         ["Say \"do <title>\" to start one.", "- Fix token expiry (L-003)"])

    def test_end_at_max_continues(self):
        self.kg("arm", "--max-continues", "2")
        self.assertEqual(self.stop()["decision"], "block")
        self.assertEqual(self.stop()["decision"], "block")
        self.assertEnded(self.stop(), "reached the limit of 2 steps")

    def test_end_at_max_minutes(self):
        self.arm_ago(31, "--max-minutes", "30")
        out = self.stop()
        self.assertEnded(out, "reached the limit of 30 minutes")
        self.assertIn("Stopped after 31 minutes: ", self.brief())

    def test_end_when_spend_reached(self):
        self.kg("arm")
        self.set_spend_cmd("echo 12.5")
        self.patch_away(max_spend=10)
        self.assertEnded(self.stop(), "spending reached 12.5, the limit is 10")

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
        self.assertEnded(self.stop(), "I could not read the spending")

    # step 6
    def test_step6_two_strikes_without_change_end(self):
        self.kg("arm")
        self.assertEqual(self.stop(active=False)["decision"], "block")
        self.assertEqual(self.stop(active=True)["decision"], "block")
        self.assertEqual(self.away()["strikes"], 1)
        self.assertEnded(self.stop(active=True), "I was no longer getting anywhere")

    def test_step6_adding_suggestions_is_not_progress(self):
        self.kg("arm")
        self.assertEqual(self.stop(active=False)["decision"], "block")
        self.script("ledger.py", "add", "Found one", "--tier", "LIGHT", "--suggested", cwd=self.proj)
        self.assertEqual(self.stop(active=True)["decision"], "block")
        self.assertEqual(self.away()["strikes"], 1)
        self.script("ledger.py", "add", "Found two", "--tier", "LIGHT", "--suggested", cwd=self.proj)
        self.assertEnded(self.stop(active=True), "I was no longer getting anywhere")

    def test_step6_promoting_a_suggestion_is_progress(self):
        self.script("ledger.py", "add", "Found one", "--tier", "LIGHT", "--suggested", cwd=self.proj)
        self.kg("arm")
        self.stop(active=False)
        self.stop(active=True)
        self.script("ledger.py", "set", "L-003", "--state", "ready", cwd=self.proj)
        self.assertEqual(self.stop(active=True)["decision"], "block")
        self.assertEqual(self.away()["strikes"], 0)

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
        reason = out["reason"]
        self.assertIn("still working alone (step 1 of 25)", reason)
        self.assertIn("Next job: First (L-001", reason)
        self.assertIn("ledger.py set L-001 --receipt SHA", reason)
        self.assertIn("ledger.py card new", reason)
        self.assertIn("--suggested", reason)
        self.assertIn("not built", reason)
        data = self.away()
        self.assertEqual(data["continues"], 1)
        self.assertTrue(data["last_fp"])

    def test_brief_lists_open_questions(self):
        self.kg("arm")
        self.script("ledger.py", "card", "new", "--blocks", "L-001", "--kind", "money", cwd=self.proj)
        self.script("ledger.py", "card", "new", "--blocks", "L-002", "--kind", "scope", cwd=self.proj)
        out = self.stop()
        self.assertEnded(out, "nothing left I can build without you")
        got = self.sections(self.brief())
        self.assertEqual(got["Needs you"], [
            "- money question for L-001 (Q-0001). Holds up: First (L-001).",
            "- scope question for L-002 (Q-0002). Holds up: Second (L-002)."])
        self.assertEqual(got["Not started"], [
            "- First: waiting on your answer (L-001, Q-0001)",
            "- Second: waiting on your answer (L-002, Q-0002)"])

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
