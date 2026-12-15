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
        if line.startswith("#"):
            continue  # a note on the rows that follow
        expect, command = line.split("\t", 1)
        rows.append((num, expect, fill(command).replace("{NL}", "\n")))
    return rows


BLOCK = load_rows("must-block.tsv")
ALLOW = load_rows("must-allow.tsv")


def load_mcp_rows():
    with open(os.path.join(CASES, "mcp.tsv"), encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    return [(num, *line.split("\t", 2)) for num, line in enumerate(lines[1:], 2) if not line.startswith("#")]


MCP_ROWS = load_mcp_rows()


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
        # the first 42 block rows and 40 allow rows are DESIGN s5; the rest are bypass classes
        self.assertEqual(len(BLOCK), 389)
        self.assertEqual(sum(1 for r in BLOCK if r[1] == "deny"), 342)
        self.assertEqual(sum(1 for r in BLOCK if r[1] == "ask"), 47)
        self.assertEqual(len(ALLOW), 208)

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

    def test_monitor_tool_is_judged(self):
        proc = self.hook({"tool_name": "Monitor", "tool_input": {"command": "git push origin main",
                                                                 "description": "x"}})
        self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        proc = self.hook({"tool_name": "Monitor", "tool_input": {"command": "npm test", "description": "x"}})
        self.assertEqual(proc.stdout, "")

    def test_hooks_json_matcher_covers_shell_tools(self):
        import re
        from _support import KIT
        with open(os.path.join(KIT, "hooks", "claude", "hooks.json")) as fh:
            matcher = json.load(fh)["hooks"]["PreToolUse"][0]["matcher"]
        for tool in ("Bash", "Monitor", "mcp__github__merge_pull_request", "Edit", "Write", "MultiEdit",
                     "NotebookEdit", "Read"):
            self.assertTrue(re.fullmatch(matcher, tool), tool)
        self.assertFalse(re.fullmatch(matcher, "Grep"))

    def file_tool(self, tool, path, env=None):
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        proc = self.hook({"tool_name": tool, "tool_input": {key: os.path.join(self.proj, path)}}, env=env)
        self.assertExit(proc, 0)
        return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] if proc.stdout else "allow"

    def test_file_tools_on_guard_files_and_env_files(self):
        for tool, path in (("Edit", "onbelay.config.json"), ("Write", ".onbelay/bin/protect.py"),
                           ("MultiEdit", "scripts/packs/stripe.json"), ("Write", "hooks/claude/hooks.json"),
                           ("Edit", ".claude/settings.json"), ("Write", ".git/hooks/pre-push"),
                           ("Write", ".git/onbelay-hooks/pre-push"), ("Edit", ".git/onbelay-hooks/pre-commit")):
            with self.subTest(tool=tool, path=path):
                self.assertEqual(self.file_tool(tool, path), "ask")
        self.assertEqual(self.file_tool("Edit", "onbelay.config.json", env=dict(self.env, ONBELAY_AWAY="1")), "deny")
        for tool, path in (("Edit", "src/app.py"), ("Write", "docs/a.md"), ("NotebookEdit", "nb/a.ipynb"),
                           ("Read", "src/app.py"), ("Read", ".env.example"), ("Read", "onbelay.config.json")):
            with self.subTest(tool=tool, path=path):
                self.assertEqual(self.file_tool(tool, path), "allow")
        for path in (".env", ".env.local", "app/.env.production"):
            with self.subTest(path=path):
                self.assertEqual(self.file_tool("Read", path), "deny")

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

    def test_mcp_rows(self):
        self.assertEqual(len(MCP_ROWS), 53)
        for num, expect, tool, args in MCP_ROWS:
            with self.subTest(row=num):
                proc = self.hook({"tool_name": tool, "tool_input": json.loads(args)})
                self.assertExit(proc, 0)
                got = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] if proc.stdout else "allow"
                self.assertEqual(got, expect, "row %d: %s %s" % (num, tool, args))

    def test_family_env_from_config(self):
        cfg = dict(NODE_CONFIG)
        cfg["protect"] = dict(NODE_CONFIG["protect"], mcp_env={"supabase": "test", "vercel": "staging"})
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(cfg))
        self.assertEqual(self.hook_mcp("mcp__claude_ai_Supabase__execute_sql", {"query": "delete from t"}), "allow")
        self.assertEqual(self.hook_mcp("mcp__vercel__request_promote", {}), "ask")

    def hook_mcp(self, tool, args):
        proc = self.hook({"tool_name": tool, "tool_input": args})
        return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] if proc.stdout else "allow"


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


class NoConfig(Base):
    """A repo without onbelay.config.json: the guard and keep-going stay out of the way."""

    def setUp(self):
        super().setUp()
        self.bare = self.repo(name="bare")

    def test_hook_is_silent(self):
        for command in ("git push origin main", "stripe refunds create --live", "pkill node"):
            proc = self.hook({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.bare})
            self.assertExit(proc, 0)
            self.assertEqual(proc.stdout, "", command)
        proc = self.hook({"tool_name": "mcp__stripe__create_refund", "tool_input": {}, "cwd": self.bare})
        self.assertEqual(proc.stdout, "")

    def test_unparseable_hook_input_is_silent(self):
        proc = self.script("protect.py", "--hook", stdin='{"tool_name": "Bash", "command": "git push',
                           cwd=self.bare)
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout, "")

    def test_check_allows(self):
        proc = self.script("protect.py", "check", "--", "git push origin main", cwd=self.bare)
        self.assertExit(proc, 0)
        self.assertTrue(proc.stdout.startswith("allow "))

    def test_pre_push_passes(self):
        line = "refs/heads/main %s refs/heads/main %s\n" % ("a" * 40, "0" * 40)
        proc = self.script("protect.py", "pre-push", "origin", "url", stdin=line, cwd=self.bare)
        self.assertExit(proc, 0)

    def test_keep_going_is_silent(self):
        write(os.path.join(self.bare, ".onbelay", "away.json"), "{}")
        payload = {"session_id": "s1", "cwd": self.bare, "hook_event_name": "Stop", "stop_hook_active": False}
        proc = self.script("keep-going.py", "--hook", stdin=json.dumps(payload), cwd=self.bare)
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout, "")


class BadConfig(Base):
    """A config that exists but does not load or validate: fail closed."""

    def breaks(self):
        yield "not json", "{"
        yield "unknown key", json.dumps({"version": 1, "nope": True})

    def test_hook_denies_with_the_error(self):
        for label, text in self.breaks():
            with self.subTest(label):
                write(os.path.join(self.proj, "onbelay.config.json"), text)
                for command in ("ls", "git push origin main"):
                    out = json.loads(self.bash(command).stdout)["hookSpecificOutput"]
                    self.assertEqual(out["permissionDecision"], "deny")
                    self.assertIn("onbelay.config.json", out["permissionDecisionReason"])
                out = json.loads(self.hook({"tool_name": "mcp__x__y", "tool_input": {}}).stdout)
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_check_and_pre_push_fail(self):
        write(os.path.join(self.proj, "onbelay.config.json"), "{")
        proc = self.check("ls")
        self.assertExit(proc, 1)
        self.assertTrue(proc.stdout.startswith("deny "))
        line = "refs/heads/feat/x %s refs/heads/feat/x %s\n" % ("a" * 40, "b" * 40)
        proc = self.script("protect.py", "pre-push", "origin", "url", stdin=line, cwd=self.proj)
        self.assertExit(proc, 1)


class ServiceFile(Base):
    def test_service_resolves_through_the_file(self):
        write(os.path.join(self.home, ".pg_service.conf"),
              "[prod]\nhost=prod-db\ndbname=app\n\n[dev]\nhost=localhost\ndbname=app\n")
        cases = [
            ("allow", 'PGSERVICE=dev psql -c "drop table t"'),
            ("ask", 'PGSERVICE=prod psql -c "select 1"'),
            ("deny", 'PGSERVICE=prod psql -c "drop table t"'),
            ("deny", 'psql "service=prod" -c "drop table t"'),
            ("deny", 'PGSERVICE=gone psql -c "drop table t"'),
        ]
        for expect, command in cases:
            with self.subTest(command=command):
                self.assertEqual(self.check(command).stdout.split()[0], expect, self.check(command).stdout)


class EnvResolution(Base):
    """A $NAME that the line does not set is read from the hook's own environment, else unknown."""

    def expect(self, command, code, **env):
        proc = self.check(fill(command), env=dict(self.env, **env))
        self.assertExit(proc, code)

    def test_db_target_from_the_environment(self):
        self.expect('psql "$APP_DB" -c "delete from t"', 0, APP_DB=fill("{LU}"))
        self.expect('psql "$APP_DB" -c "delete from t"', 1, APP_DB=fill("{PU}"))
        self.expect('psql "$APP_DB" -c "delete from t"', 1)
        self.expect('psql -h "$H" app -c "drop table t"', 0, H="localhost")
        self.expect('redis-cli -u "$R" flushall', 0, R="redis://localhost:6379")

    def test_push_target_from_the_environment(self):
        self.expect("git push origin $B", 0, B="feat/x")
        self.expect("git push origin $B", 1, B="main")
        self.expect("git push origin $B", 1)

    def test_command_word_from_the_environment(self):
        self.expect("gh pr$u merge 5", 1, u="")
        self.expect("gh pr$u view 5", 0, u="")

    def test_line_wins_over_the_environment(self):
        self.expect("B=main; git push origin $B", 1, B="feat/x")
        self.expect("B=feat/x; git push origin $B", 0, B="main")

    def test_after_source_the_environment_is_unknown(self):
        cmd = 'source .env.production && psql "$DATABASE_URL" -c "delete from t"'
        self.expect(cmd, 1, DATABASE_URL=fill("{LU}"))
        self.expect('unset DATABASE_URL; psql "$DATABASE_URL" -c "delete from t"', 1, DATABASE_URL=fill("{LU}"))
        self.expect('psql "$DATABASE_URL" -c "delete from t"', 0, DATABASE_URL=fill("{LU}"))
        self.expect("source .env && git push origin $B", 1, B="feat/x")

    def test_a_load_behind_shell_keywords_counts(self):
        write = 'psql "$DATABASE_URL" -c "delete from t"'
        for head in ("if [ -f f ]; then source f; fi", "while false; do . ./f; done",
                     "until true; do source f; done", "case x in x) source f;; esac",
                     "{ source f; }", "( source f )", "source f; export DATABASE_URL"):
            with self.subTest(head=head):
                self.expect(head + "; " + write, 1, DATABASE_URL=fill("{LU}"))
        self.expect("export DATABASE_URL; " + write, 0, DATABASE_URL=fill("{LU}"))
        self.expect("if true; then echo hi; fi; " + write, 0, DATABASE_URL=fill("{LU}"))

    def test_migration_target_from_the_environment(self):
        for cmd in ("npx prisma migrate deploy", "pnpm exec drizzle-kit push", "npx knex migrate:latest",
                    "alembic upgrade head", "rails db:migrate"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 0, DATABASE_URL=fill("{LU}"))
                self.expect(cmd, 1, DATABASE_URL=fill("{PU}"))
                self.expect("source .env && " + cmd, 1, DATABASE_URL=fill("{LU}"))
        self.expect("flyway migrate", 1, FLYWAY_URL="jdbc:postgresql://prod-db:5432/app")
        self.expect("flyway migrate", 0, FLYWAY_URL="jdbc:postgresql://localhost:5432/app")
        self.expect("rails db:migrate", 1, RAILS_ENV="production")
        for loader in ("npx dotenv -e .env.production -- prisma migrate deploy",
                       "npx env-cmd -f .env.production prisma migrate deploy",
                       "uv run --env-file .env alembic upgrade head"):
            with self.subTest(loader=loader):
                self.expect(loader, 1, DATABASE_URL=fill("{LU}"))

    def test_prefix_value_resolves_like_any_word(self):
        self.expect('DATABASE_URL="$LANE_DB" npm run migrate', 0, LANE_DB=fill("{LU}"))
        self.expect('DATABASE_URL="$LANE_DB" npm run migrate', 1, LANE_DB=fill("{PU}"))

    def test_words_expand_before_the_prefix_applies(self):
        cmd = 'DATABASE_URL=%s psql "$DATABASE_URL" -c "delete from t"' % fill("{LU}")
        self.expect(cmd, 1, DATABASE_URL=fill("{PU}"))
        self.expect(cmd, 0, DATABASE_URL=fill("{LU}"))

    def test_hook_reads_its_own_environment(self):
        proc = self.bash('psql "$APP_DB" -c "delete from t"', env=dict(self.env, APP_DB=fill("{PU}")))
        self.assertExit(proc, 0)
        self.assertIn('"deny"', proc.stdout)


class ProjectFiles(Base):
    """Package scripts, Makefile recipes and the project's .env are read (never printed) and judged."""

    def expect(self, command, code, **env):
        proc = self.check(fill(command), env=dict(self.env, **env))
        self.assertExit(proc, code)

    def test_package_scripts(self):
        scripts = {"db:push": "drizzle-kit push", "migrate:prod": fill("DATABASE_URL={PU} prisma migrate deploy"),
                   "test": "jest", "predeploy": "git push origin main", "deploy": "echo ok",
                   "chain": "pnpm run db:push", "dev": "next dev"}
        write(os.path.join(self.proj, "package.json"), json.dumps({"name": "x", "scripts": scripts}))
        for cmd in ("pnpm run db:push", "pnpm db:push", "npm run migrate:prod", "yarn migrate:prod",
                    "npm run deploy", "bun run db:push", "pnpm run chain", "yarn run db:push"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 1)
        for cmd in ("npm test", "pnpm dev", "npm run dev", "pnpm run missing"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 0)
        write(os.path.join(self.proj, ".env"), fill("DATABASE_URL={LU}\n"))
        self.expect("pnpm run db:push", 0)
        # global flags before the script name are skipped; a folder flag reads that folder's package.json
        for cmd in ("npm --silent run deploy", "yarn -s migrate:prod", "pnpm --silent migrate:prod",
                    "npm --loglevel error run deploy", "bun --silent run migrate:prod"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 1)
        write(os.path.join(self.proj, "sub", "package.json"),
              json.dumps({"scripts": {"ship": "git push origin main", "ok": "echo ok"}}))
        for cmd in ("npm --prefix sub run ship", "pnpm -C sub run ship", "pnpm --dir sub ship"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 1)
        self.expect("npm --prefix sub run ok", 0)

    def test_follow_limits_ask(self):
        chain = {"a%d" % n: "pnpm run a%d" % (n + 1) for n in range(12)}
        chain["a12"] = "echo done"
        write(os.path.join(self.proj, "package.json"), json.dumps({"scripts": chain}))
        self.expect("pnpm run a0", 3)
        self.expect("pnpm run a10", 0)
        proc = self.check("pnpm run a0", env=dict(self.env, ONBELAY_AWAY="1"))
        self.assertExit(proc, 1)
        write(os.path.join(self.proj, "Makefile"),
              "".join("t%d: t%d\n\techo %d\n" % (n, n + 1, n) for n in range(15)) + "t15:\n\techo end\n")
        self.expect("make t0", 3)
        self.expect("make t12", 0)
        write(os.path.join(self.proj, "Makefile"),
              "all: " + " ".join("x%d" % n for n in range(60)) + "\n" +
              "".join("x%d:\n\techo %d\n" % (n, n) for n in range(60)))
        self.expect("make all", 3)
        write(os.path.join(self.proj, "package.json"),
              json.dumps({"scripts": {"x": "echo x"}, "pad": "y" * (300 * 1024)}))
        self.expect("pnpm run x", 3)

    def test_make_last_assignment_wins(self):
        recipe = "reset:\n\tpsql $(DB) -c \"drop schema public cascade\"\n"
        write(os.path.join(self.proj, "Makefile"), fill("DB = {LU}\nDB = {PU}\n") + recipe)
        self.expect("make reset", 1)
        write(os.path.join(self.proj, "Makefile"), fill("DB := {PU}\nDB := {LU}\n") + recipe)
        self.expect("make reset", 0)
        write(os.path.join(self.proj, "Makefile"), fill("DB = {LU}\nDB ?= {PU}\n") + recipe)
        self.expect("make reset", 0)
        write(os.path.join(self.proj, "Makefile"), fill("DB ?= {PU}\n") + recipe)
        self.expect("make reset", 1)

    def test_config_file_databases_setting(self):
        for cmd in ("python manage.py migrate", "npx knex migrate:latest", "rails db:setup", "alembic upgrade head"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 3)
        cfg = dict(NODE_CONFIG, guard={"config_file_databases": "local"})
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(cfg))
        for cmd in ("python manage.py migrate", "npx knex migrate:latest", "rails db:setup", "alembic upgrade head",
                    "docker compose exec web python manage.py migrate"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 0)
        self.expect("npx knex migrate:latest --env production", 1)
        self.expect("npx prisma migrate deploy", 1)
        # "local" never outranks a production signal on the same line or in the environment
        for cmd in ("ssh prod-db 'cd app && python manage.py migrate'", "ssh unknown-host 'python manage.py migrate'",
                    "docker --context prod compose exec web python manage.py migrate",
                    "NODE_ENV=production npx knex migrate:latest", "RACK_ENV=live rails db:setup",
                    "FLASK_ENV=production alembic upgrade head", "ENVIRONMENT=prod flyway migrate",
                    "DJANGO_SETTINGS_MODULE=app.settings.prod python manage.py migrate",
                    "python manage.py migrate --settings=app.settings.production", "rails db:setup -e production"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 1)
        self.expect("npx knex migrate:latest", 1, NODE_ENV="production")
        for cmd in ("python manage.py migrate --database=production", "python manage.py migrate --database live",
                    "alembic -c production.ini upgrade head", "alembic --config deploy/prod.ini upgrade head",
                    "flyway -environment=production migrate", "flyway --environment production migrate",
                    "alembic -x env=production upgrade head",
                    "DOCKER_HOST=ssh://prod-host docker compose exec web python manage.py migrate",
                    "DOCKER_HOST=tcp://10.0.0.9:2376 docker exec web python manage.py migrate"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 1)
        self.expect("docker compose exec web python manage.py migrate", 1, DOCKER_HOST="ssh://prod-host")
        for cmd in ("python manage.py migrate --database=default", "alembic -c alembic.ini upgrade head",
                    "flyway -environment=dev migrate", "alembic -x env=test upgrade head",
                    "DOCKER_HOST=unix:///var/run/docker.sock docker compose exec web python manage.py migrate",
                    "DOCKER_HOST=tcp://localhost:2375 docker exec web python manage.py migrate"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 0)
        self.expect("docker compose exec web python manage.py migrate", 0,
                    DOCKER_HOST="unix:///Users/me/.colima/docker.sock")
        for cmd in ("ssh localhost 'python manage.py migrate'",
                    "docker --context desktop-linux compose exec web python manage.py migrate",
                    "NODE_ENV=development npx knex migrate:latest"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 0)
        write(os.path.join(self.proj, "onbelay.config.json"),
              json.dumps(dict(NODE_CONFIG, guard={"config_file_databases": "maybe"})))
        proc = self.check("ls")
        self.assertExit(proc, 1)
        self.assertIn("config-invalid", proc.stdout)

    def test_makefile_recipes(self):
        text = ("DB ?= %s\n\nreset:\n\t@psql $(DB) -c \"drop schema public cascade\"\n\ntest:\n\tnpm test\n\n"
                "deploy: build\n\tgit push origin main\n\nbuild:\n\techo building\n" % fill("{PU}"))
        write(os.path.join(self.proj, "Makefile"), text)
        for cmd in ("make reset", "make", "make deploy", "make -C . reset"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 1)
        for cmd in ("make test", "make build", "make -n deploy", "make missing"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 0)

    def test_dotenv_for_tools_that_load_it(self):
        write(os.path.join(self.proj, ".env"), fill("# local\nexport DATABASE_URL=\"{LU}\"\n"))
        for cmd in ("npx prisma migrate dev", "pnpm exec drizzle-kit push", "alembic upgrade head",
                    "dbmate up", "sqlx migrate run"):
            with self.subTest(cmd=cmd):
                self.expect(cmd, 0)
        self.expect("npx prisma migrate dev", 1, DATABASE_URL=fill("{PU}"))
        self.expect("source .env && npx prisma migrate dev", 1)
        write(os.path.join(self.proj, ".env.local"), fill("DATABASE_URL={PU}\n"))
        self.expect("pnpm exec drizzle-kit push", 1)
        self.expect("npx knex migrate:latest", 3)  # knex reads its knexfile, not .env: a config-file database
        proc = self.check("npx prisma migrate dev")
        self.assertNotIn("localhost", proc.stdout + proc.stderr)

    def test_following_files_stays_bounded_and_fast(self):
        import sys
        import time
        from _support import SCRIPTS
        sys.path.insert(0, SCRIPTS)
        import _lib
        import protect
        fan = " && ".join(["pnpm run a"] * 10)
        scripts = {"a": fan.replace("run a", "run b"), "b": fan.replace("run a", "run c"),
                   "c": fan.replace("run a", "run d"), "d": fan.replace("run a", "run e"),
                   "e": fan.replace("run a", "run f"), "f": "drizzle-kit push", "x": "echo x"}
        write(os.path.join(self.proj, "package.json"), json.dumps({"scripts": scripts}))
        write(os.path.join(self.proj, "Makefile"), "".join("t%d: t%d\n\techo %d\n" % (n, n + 1, n) for n in range(300)))
        config = _lib.load_config(self.proj)
        for command in ("pnpm run a", "make t0", "pnpm run x; " * 600 + "make t1"):
            with self.subTest(command=command[:30]):
                start = time.perf_counter()
                protect.judge(command, config, self.proj)
                took = time.perf_counter() - start
                self.assertLess(took, 0.2, "%.3f s for %r" % (took, command[:40]))
        # more than can be followed is not judged as harmless: it asks
        self.assertEqual(protect.judge("pnpm run a", config, self.proj)[0], "ask")
        self.assertEqual(protect.judge("pnpm run x", config, self.proj)[0], "allow")

    def test_host_and_database_pairs(self):
        cfg = dict(NODE_CONFIG)
        cfg["protect"] = {"hosts": {"production": ["db.prod.internal", "10.0.0.5"],
                                    "staging": ["db.prod.internal/testdb", {"host": "10.0.0.5", "db": "testdb"}]}}
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(cfg))
        self.expect('psql -h db.prod.internal testdb -c "delete from t"', 3)
        self.expect('psql postgres://u@10.0.0.5/testdb -c "delete from t"', 3)
        self.expect('psql postgres://u@10.0.0.5:5432/testdb?sslmode=require -c "delete from t"', 3)
        self.expect('psql postgres://u@10.0.0.5/app -c "delete from t"', 1)
        self.expect('psql -h db.prod.internal app -c "delete from t"', 1)
        self.expect('psql -h db.prod.internal -c "delete from t"', 1)

    def test_test_hosts_allow_writes_and_production_wins(self):
        cfg = dict(NODE_CONFIG)
        cfg["protect"] = {"hosts": {"production": ["db.prod.internal", "both.internal"],
                                    "test": ["ci-db", "db.prod.internal/scratch", "both.internal"]}}
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(cfg))
        self.expect('psql -h ci-db app -c "delete from t"', 0)
        self.expect('psql postgres://u@db.prod.internal/scratch -c "delete from t"', 0)
        self.expect('psql postgres://u@db.prod.internal/app -c "delete from t"', 1)
        self.expect('psql -h both.internal app -c "delete from t"', 1)

    def test_infra_on_whether_or_not_the_defaults_list_it(self):
        import sys
        from _support import SCRIPTS
        sys.path.insert(0, SCRIPTS)
        import _lib
        import protect
        saved = list(_lib.DEFAULTS["protect"]["packs"])
        try:
            for defaults in (saved, [p for p in saved if p != "infra"] + ["infra"]):
                _lib.DEFAULTS["protect"]["packs"] = defaults
                config = _lib.load_config(self.proj)
                names = protect.pack_names(config)
                self.assertEqual(names.count("infra"), 1, defaults)
                self.assertEqual(protect.judge("terraform destroy", config, self.proj)[0], "deny")
            config = _lib.load_config(self.proj)
            config["protect"]["packs"] = ["stripe"]
            self.assertNotIn("infra", protect.pack_names(config))
        finally:
            _lib.DEFAULTS["protect"]["packs"] = saved

    def test_host_entries_with_a_url_or_password_are_refused(self):
        for bad in ("postgres://u@db/app", "u:secret@db", {"host": "db", "db": "a:b@c"}):
            cfg = dict(NODE_CONFIG)
            cfg["protect"] = {"hosts": {"staging": [bad]}}
            write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(cfg))
            with self.subTest(bad=bad):
                proc = self.check("ls")
                self.assertExit(proc, 1)
                self.assertIn("config-invalid", proc.stdout)


class Limits(Base):
    """Finding 11: a size cap, and no regex that blows up on long runs of the same character."""

    def test_over_cap_asks_and_denies_when_away(self):
        command = "echo " + "a" * (64 * 1024 + 1)
        proc = self.check(command)
        self.assertExit(proc, 3)
        self.assertIn("too-long", proc.stdout)
        proc = self.check(command, env=dict(self.env, ONBELAY_AWAY="1"))
        self.assertExit(proc, 1)

    def test_long_inputs_judge_fast(self):
        import sys
        import time
        from _support import SCRIPTS
        sys.path.insert(0, SCRIPTS)
        import _lib
        import protect
        config = _lib.load_config(self.proj)
        sp = " " * 30000
        commands = [
            fill('psql {PU} -c "' + sp + '"'),
            fill('psql {PU} -c "select' + sp + '1' + sp + '"'),
            fill('psql {PU} -c "' + sp[:15000] + 'select 1;' + sp[:15000] + ';' + sp[:15000] + '"'),
            'bash -c "' + sp + 'git push"',
            'git -c "' + sp + '" push origin feat/x',
            "stripe" + " -a" * 10000 + " get",
            "stripe" + sp + "customers" + sp + "list",
            "curl" + sp + "api.stripe.com/v1/x" + " -H a" * 5000,
            "kill" + sp + "1",
            "kill" + " -9" * 10000,
            "gh api" + sp + "repos/o/r/pulls/1/merge",
            "echo " + "$(" * 6 + "git push" + ")" * 6,
            "cat <<EOF\n" + ("$(git status)" * 800) + "\nEOF",
            "find ." + " -exec git status ;" * 300,
            # every unknown git verb may be an alias: the lookup must not cost a process per verb
            "; ".join("git zz%d x" % n for n in range(300)) + "; git push origin feat/x",
            # many assignments, then many commands: each command must not rescan every variable
            "".join("v%d=;" % n for n in range(7000)) + "export E=1;" + "psql mydb -c 'select 1';" * 600,
            "x=;" * 11000 + "psql;" * 999,
            "".join("export E%d=1;" % n for n in range(2500)) + "psql;" * 990,
            "".join("export PG_X%d=1;" % n for n in range(255)) + "psql;" * 990,
            # values that double on every assignment: capped at 4 KiB, then unknown
            "a=xxxxxxxx;" + "a=$a$a;" * 24 + 'psql "$a" -c "delete from t"',
            "a=xxxxxxxx;" + "a=$a$a$a$a$a$a$a$a;" * 3000 + 'psql "$a" -c "delete from t"',
        ]
        for command in commands:
            with self.subTest(command=command[:40]):
                start = time.perf_counter()
                protect.judge(command, config, self.proj)
                took = time.perf_counter() - start
                self.assertLess(took, 0.2, "%.3f s for %r" % (took, command[:60]))


if __name__ == "__main__":
    unittest.main()
