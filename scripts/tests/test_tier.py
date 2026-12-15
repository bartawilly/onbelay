import json
import os
import unittest

from _support import git, write
from _diffcase import DEMO_CONFIG, DiffCase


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

    # The rules come from the base ref, so a change cannot loosen the gate that judges it.
    def test_base_floor_holds_when_the_change_empties_it(self):
        weak = dict(DEMO_CONFIG, tiers={"default": "LIGHT", "floor": []})
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(weak))
        self.change("migrations/002.sql")
        self.assertEqual(self.floor(), "DEEP")
        proc = self.check("Tier: LIGHT\n")
        self.assertExit(proc, 1)
        self.assertIn("migrations/002.sql", proc.stdout)

    def test_files_from_reads_the_tree_config(self):
        weak = dict(DEMO_CONFIG, tiers={"floor": []})
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(weak))
        listing = write(os.path.join(self.tmp, "files.txt"), "migrations/002.sql\n")
        proc = self.gate("tier.py", "floor", "--files-from", listing)
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout.strip(), "STANDARD")

    def test_base_without_config_uses_defaults_not_the_tree(self):
        proj = self.repo(name="bare")
        git(proj, "checkout", "-q", "-b", "feat/z", env=self.env)
        write(os.path.join(proj, "onbelay.config.json"), json.dumps({"version": 1, "tiers": {"default": "LIGHT"}}))
        write(os.path.join(proj, "app.py"), "x\n")
        self.commit(proj)
        body = self.body("Tier: LIGHT\n")
        proc = self.script("tier.py", "check", "--base", "main", "--body-file", body, cwd=proj)
        self.assertExit(proc, 1)
        self.assertIn("floor STANDARD", proc.stdout)

    def test_invalid_base_config_is_a_usage_error(self):
        proj = self.repo(name="broken", config={"version": 1, "tiers": {"default": "HUGE"}})
        git(proj, "checkout", "-q", "-b", "feat/z", env=self.env)
        write(os.path.join(proj, "onbelay.config.json"), json.dumps({"version": 1}))
        write(os.path.join(proj, "app.py"), "x\n")
        self.commit(proj)
        proc = self.script("tier.py", "floor", "--base", "main", cwd=proj)
        self.assertExit(proc, 2)
        self.assertIn("main:", proc.stderr)

    def test_unknown_base_is_a_usage_error(self):
        self.change("app.py")
        self.assertExit(self.gate("tier.py", "floor", "--base", "no-such-ref"), 2)

    # ---------- glob shapes people write for folders ----------

    def tier_of(self, glob, path):
        cfg = {"version": 1, "tiers": {"default": "STANDARD", "floor": [{"glob": glob, "tier": "DEEP"}]}}
        write(os.path.join(self.proj, "onbelay.config.json"), json.dumps(cfg))
        listing = write(os.path.join(self.tmp, "one.txt"), path + "\n")
        proc = self.gate("tier.py", "floor", "--files-from", listing)
        self.assertExit(proc, 0)
        return proc.stdout.strip()

    def test_glob_table(self):
        rows = [
            ("app/api/", "app/api/checkout/route.ts", "DEEP"),
            ("app/auth/", "app/auth/callback/route.ts", "DEEP"),
            ("db/migrate/", "db/migrate/2026_create_users.rb", "DEEP"),
            ("app/api/", "app/apiary/x.ts", "STANDARD"),
            ("app/api/", "app/api", "STANDARD"),
            ("./src/auth/**", "src/auth/x.ts", "DEEP"),
            ("/src/auth/**", "src/auth/x.ts", "DEEP"),
            ("lib/auth/*", "lib/auth/session.ts", "DEEP"),
            ("lib/auth/*", "lib/auth/providers/google.ts", "STANDARD"),
            ("lib/auth/**", "lib/auth/providers/google.ts", "DEEP"),
            ("**/migrations/**", "migrations/0001.sql", "DEEP"),
            ("**/migrations/**", "accounts/migrations/0001_initial.py", "DEEP"),
            ("app/(auth)/**", "app/(auth)/login/page.tsx", "DEEP"),
            ("app/api/orders/[id]/**", "app/api/orders/[id]/route.ts", "DEEP"),
            ("**/*.sql", "schema.sql", "DEEP"),
            ("*.sql", "db/schema.sql", "STANDARD"),
        ]
        for glob, path, want in rows:
            self.assertEqual(self.tier_of(glob, path), want, "%s vs %s" % (glob, path))

    # ---------- --strict and pull requests nobody writes a Tier line for ----------

    def event(self, body, login="someone"):
        data = {"pull_request": {"body": body, "user": {"login": login}}}
        return write(os.path.join(self.tmp, "e.json"), json.dumps(data))

    def strict_event(self, event):
        return self.gate("tier.py", "check", "--base", "main", "--event", event, "--strict")

    def test_strict_exempts_bot_authors(self):
        self.change("migrations/002.sql")
        for bot in ("dependabot[bot]", "renovate[bot]", "github-actions[bot]"):
            proc = self.strict_event(self.event("Bumps x from 1 to 2.", bot))
            self.assertExit(proc, 0)
            self.assertIn(bot, proc.stdout)
        self.assertExit(self.strict_event(self.event("Bumps x.", "dependabot")), 1)
        self.assertExit(self.strict_event(self.event("Bumps x.", "someone")), 1)

    def test_bot_still_fails_a_claim_below_the_floor(self):
        self.change("migrations/002.sql")
        self.assertExit(self.strict_event(self.event("Tier: LIGHT", "renovate[bot]")), 1)

    def test_strict_exempts_lockfile_only_changes(self):
        self.change("package-lock.json")
        self.change("web/pnpm-lock.yaml")
        self.change(".github/dependabot.yml")
        proc = self.strict_event(self.event(""))
        self.assertExit(proc, 0)
        self.assertIn("lockfile", proc.stdout)
        self.change("app.py")
        self.assertExit(self.strict_event(self.event("")), 1)

    def test_model(self):
        proc = self.gate("tier.py", "model", "DEEP")
        self.assertExit(proc, 0)
        self.assertEqual(proc.stdout.strip(), "strong high opus")
        self.assertEqual(self.gate("tier.py", "model", "LIGHT").stdout.strip(), "fast medium haiku")
        self.assertExit(self.gate("tier.py", "model", "HUGE"), 2)


if __name__ == "__main__":
    unittest.main()
