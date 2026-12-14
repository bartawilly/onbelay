"""protect: every must-block and must-allow row, hook JSON, away mode, MCP, pre-push, fail-closed input."""
import json
import os
import unittest

from _support import CASES, NODE_CONFIG, TempCase, fill, git, write


def load_rows(name):
    with open(os.path.join(CASES, name), encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    rows = []
    for num, line in enumerate(lines[1:], 2):
        expect, command = line.split("\t", 1)
        rows.append((num, expect, fill(command)))
    return rows


BLOCK = load_rows("must-block.tsv")
ALLOW = load_rows("must-allow.tsv")


class Base(TempCase):
    def setUp(self):
        super().setUp()
        self.proj = self.repo(config=NODE_CONFIG)
        git(self.proj, "checkout", "-q", "-b", "feat/x", env=self.env)

    def check(self, command, env=None):
        return self.script("protect.py", "check", "--", command, cwd=self.proj, env=env)

    def hook(self, payload, env=None):
        payload.setdefault("session_id", "s1")
        payload.setdefault("cwd", self.proj)
        payload.setdefault("hook_event_name", "PreToolUse")
        return self.script("protect.py", "--hook", stdin=json.dumps(payload), cwd=self.proj, env=env)

    def bash(self, command, env=None):
        return self.hook({"tool_name": "Bash", "tool_input": {"command": command}}, env=env)


class Rows(Base):
    def test_row_counts(self):
        self.assertEqual(len(BLOCK), 42)
        self.assertEqual(sum(1 for r in BLOCK if r[1] == "deny"), 40)
        self.assertEqual(sum(1 for r in BLOCK if r[1] == "ask"), 2)
        self.assertEqual(len(ALLOW), 40)

    def test_must_block(self):
        for num, expect, command in BLOCK:
            with self.subTest(row=num):
                proc = self.check(command)
                code = {"deny": 1, "ask": 3}[expect]
                self.assertEqual(proc.returncode, code, "row %d: %s" % (num, proc.stdout + proc.stderr))
                self.assertTrue(proc.stdout.startswith(expect + " "), "row %d: %s" % (num, proc.stdout))

    def test_must_allow(self):
        for num, _, command in ALLOW:
            with self.subTest(row=num):
                proc = self.check(command)
                self.assertEqual(proc.returncode, 0, "row %d: %s" % (num, proc.stdout + proc.stderr))
                self.assertTrue(proc.stdout.startswith("allow "))

    def test_ask_rows_deny_when_away(self):
        env = dict(self.env, ONBELAY_AWAY="1")
        for num, expect, command in BLOCK:
            if expect != "ask":
                continue
            with self.subTest(row=num):
                proc = self.check(command, env=env)
                self.assertEqual(proc.returncode, 1, "row %d: %s" % (num, proc.stdout))


class Hook(Base):
    def test_deny_json(self):
        proc = self.bash(fill("psql {PU} -c \"delete from t\""))
        self.assertExit(proc, 0)
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("database-url", out["permissionDecisionReason"])

    def test_ask_json(self):
        proc = self.bash(fill("psql {SU} -c \"drop table t\""))
        self.assertExit(proc, 0)
        self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_allow_is_silent(self):
        for command in ("npm test", "git status", "grep -rn stripe src/"):
            proc = self.bash(command)
            self.assertExit(proc, 0)
            self.assertEqual(proc.stdout, "")

    def test_reason_redacts_keys(self):
        proc = self.bash(fill("stripe x y --api-key {LK}"))
        reason = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertNotIn(fill("{LK}"), reason)

    def test_other_tools_are_silent(self):
        proc = self.hook({"tool_name": "Edit", "tool_input": {"file_path": "x"}})
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout, "")

    def test_unparseable_input_with_trigger_denies(self):
        proc = self.script("protect.py", "--hook", stdin='{"tool_name": "Bash", "command": "git push',
                           cwd=self.proj)
        self.assertExit(proc, 0)
        self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_unparseable_input_without_trigger_is_silent(self):
        proc = self.script("protect.py", "--hook", stdin='{"tool_name": "Bash", "command": "ls',
                           cwd=self.proj)
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout, "")

    def test_no_root_uses_defaults(self):
        bare = os.path.join(self.tmp, "bare")
        os.makedirs(bare)
        proc = self.hook({"tool_name": "Bash", "tool_input": {"command": "stripe refunds create --live"},
                          "cwd": bare})
        self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_works_from_a_copied_bin(self):
        import shutil
        from _support import SCRIPTS, PY
        import subprocess
        bindir = os.path.join(self.proj, ".onbelay", "bin")
        shutil.copytree(SCRIPTS, bindir, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        payload = {"session_id": "s", "cwd": self.proj, "tool_name": "Bash",
                   "tool_input": {"command": "git push origin main"}}
        proc = subprocess.run([PY, "-B", os.path.join(bindir, "protect.py"), "--hook"],
                              input=json.dumps(payload), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, cwd=self.proj, env=self.env)
        self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")


class Away(Base):
    def away(self):
        write(os.path.join(self.proj, ".onbelay", "away.json"), "{}")

    def open_cards(self):
        folder = os.path.join(self.proj, ".onbelay", "questions", "open")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def test_ask_becomes_deny_and_a_card(self):
        self.away()
        proc = self.bash(fill("psql {SU} -c \"drop table t\""))
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        cards = self.open_cards()
        self.assertEqual(len(cards), 1)
        self.assertIn(cards[0][:6], out["permissionDecisionReason"])
        self.assertIn("next", out["permissionDecisionReason"])
        with open(os.path.join(self.proj, ".onbelay", "questions", "open", cards[0])) as fh:
            text = fh.read()
        self.assertIn("kind: guard", text)
        self.assertIn("default: none", text)

    def test_cards_are_deduped_by_key(self):
        self.away()
        for _ in range(2):
            self.bash(fill("psql {SU} -c \"drop table t\""))
        self.bash("stripe customers list --live")
        self.assertEqual(len(self.open_cards()), 2)

    def test_card_never_holds_a_key(self):
        self.away()
        self.bash(fill("stripe customers list --api-key {LK} --live"))
        folder = os.path.join(self.proj, ".onbelay", "questions", "open")
        for name in self.open_cards():
            with open(os.path.join(folder, name)) as fh:
                self.assertNotIn(fill("{LK}"), fh.read())

    def test_not_away_asks(self):
        proc = self.bash(fill("psql {SU} -c \"drop table t\""))
        self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertEqual(self.open_cards(), [])

    def test_env_flag_also_means_away(self):
        proc = self.bash("stripe customers list --live", env=dict(self.env, ONBELAY_AWAY="1"))
        self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")


class Mcp(Base):
    def mcp(self, tool):
        proc = self.hook({"tool_name": tool, "tool_input": {}})
        self.assertExit(proc, 0)
        return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] if proc.stdout else "allow"

    def test_production_by_default(self):
        self.assertEqual(self.mcp("mcp__stripe__create_refund"), "deny")
        self.assertEqual(self.mcp("mcp__stripe__list_customers"), "ask")
        self.assertEqual(self.mcp("mcp__github__merge_pull_request"), "deny")

    def test_mcp_env_from_config(self):
        cfg = dict(NODE_CONFIG)
        cfg["protect"] = dict(NODE_CONFIG["protect"], mcp_env={"stripe": "test"})
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(cfg))
        self.assertEqual(self.mcp("mcp__stripe__create_refund"), "allow")

    def test_unmatched_tool_passes(self):
        self.assertEqual(self.mcp("mcp__weather__get_forecast"), "allow")


class Extra(Base):
    """Cases beyond the TSV rows: wrappers, overlays, heredocs, branches."""

    def verdict(self, command):
        return self.check(command).stdout.split()[0]

    def test_more(self):
        cases = [
            ("deny", "cd x; git push origin release/2"),
            ("allow", "git push origin release/2/x"),
            ("deny", "git push origin --delete main"),
            ("deny", "git push origin HEAD:refs/heads/main"),
            ("deny", "git push origin $BRANCH"),
            ("allow", "git push origin feat/x:feat/y"),
            ("allow", "git -C sub push origin feat/x"),
            ("deny", "git switch main; git push"),
            ("allow", "git push"),
            ("allow", 'git commit -m "$(cat <<\'EOF\'\nfix: push to main (later)\nEOF\n)"'),
            ("deny", "timeout 5 stripe refunds create --live"),
            ("deny", "nohup psql {PU} -c 'drop table t' &"),
            ("deny", "env -i DATABASE_URL={PU} npm run migrate"),
            ("deny", "echo $(stripe refunds create --live)"),
            ("deny", "eval \"git push origin main\""),
            ("deny", "$git_bin push origin main"),
            ("allow", "$CMD push origin main"),
            ("ask", "psql {PU} -c \"select 1\""),
            ("deny", "psql {PU} -c \"select 1\" -c \"drop table t\""),
            ("ask", "pg_dump {PU}"),
            ("allow", "pg_dump {SU}"),
            ("deny", "psql -h db.example.com app"),
            ("deny", "MY_DB={PU} npm run migrate"),
            ("allow", "kill -TERM 123 456"),
            ("deny", "kill -9 `pgrep node`"),
            ("allow", "npm run test -- --grep stripe"),
            ("deny", "for p in $(pgrep x); do kill $p; done; pkill y"),
        ]
        for expect, command in cases:
            with self.subTest(command=command):
                self.assertEqual(self.verdict(fill(command)), expect, self.check(fill(command)).stdout)

    def test_select_count_on_production_asks(self):
        # a production read is never silent
        self.assertEqual(self.verdict(fill("psql {PU} -c \"select count(*) from t\"")), "ask")


class PrePush(Base):
    def push(self, lines, env=None):
        return self.script("protect.py", "pre-push", "origin", "url", stdin=lines, cwd=self.proj, env=env)

    def test_protected_ref_refused(self):
        zero = "0" * 40
        self.assertExit(self.push("refs/heads/feat/x %s refs/heads/main %s\n" % ("a" * 40, zero)), 1)
        self.assertExit(self.push("refs/heads/r %s refs/heads/release/3 %s\n" % ("a" * 40, zero)), 1)

    def test_feature_ref_passes(self):
        self.assertExit(self.push("refs/heads/feat/x %s refs/heads/feat/x %s\n" % ("a" * 40, "b" * 40)), 0)
        self.assertExit(self.push("refs/tags/v1 %s refs/tags/v1 %s\n" % ("a" * 40, "b" * 40)), 0)

    def test_human_override(self):
        env = dict(self.env, ONBELAY_ALLOW_PUSH="1")
        self.assertExit(self.push("refs/heads/main %s refs/heads/main %s\n" % ("a" * 40, "b" * 40), env=env), 0)


if __name__ == "__main__":
    unittest.main()
