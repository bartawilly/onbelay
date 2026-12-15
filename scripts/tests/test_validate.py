import json
import os
import re
import unittest

from _support import TempCase, write


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class ValidateKit(TempCase):
    def setUp(self):
        super().setUp()
        self.kit = self.kit_copy()

    def validate(self):
        return self.script("validate.py", "kit", self.kit)

    def assertFails(self, needle):
        proc = self.validate()
        self.assertExit(proc, 1)
        self.assertIn(needle, proc.stdout)

    def test_pristine_kit_passes(self):
        self.assertExit(self.validate(), 0)

    def test_skill_name_must_equal_folder(self):
        path = os.path.join(self.kit, "skills", "renamed", "SKILL.md")
        write(path, "---\nname: other\ndescription: \"Use when x.\"\n---\nbody\n")
        self.assertFails("skills/renamed")

    def test_skill_description_needs_use_when(self):
        write(os.path.join(self.kit, "skills", "plain", "SKILL.md"),
              "---\nname: plain\ndescription: \"Does things.\"\n---\nbody\n")
        self.assertFails("lacks 'Use when'")

    def test_agent_needs_effort(self):
        write(os.path.join(self.kit, "agents", "lazy.md"),
              "---\nname: lazy\ndescription: \"Use when x.\"\ntools: Read\nmodel: haiku\n---\nbody\n")
        self.assertFails("agents/lazy: missing effort")

    def test_agent_tools_key_optional_but_not_empty(self):
        body = "---\nname: open\ndescription: \"Use when x.\"\n%smodel: haiku\neffort: low\n---\nbody\n"
        write(os.path.join(self.kit, "agents", "open.md"), body % "")
        proc = self.script("validate.py", "kit", self.kit)
        self.assertNotIn("agents/open", proc.stdout.replace("ok   agents/open frontmatter", ""))
        write(os.path.join(self.kit, "agents", "open.md"), body % "tools:\n")
        self.assertFails("agents/open: missing tools")

    def test_manifest_version_must_match_kit(self):
        write(os.path.join(self.kit, ".codex-plugin", "plugin.json"),
              json.dumps({"name": "onbelay", "version": "9.9.9"}))
        self.assertFails(".codex-plugin/plugin.json")

    def test_python_must_parse_as_3_8(self):
        write(os.path.join(self.kit, "scripts", "tests", "newer.py"), "match x:\n    case 1:\n        pass\n")
        self.assertFails("python 3.8 syntax")

    def test_json_must_parse(self):
        write(os.path.join(self.kit, "broken.json"), "{nope")
        self.assertFails("json parses")

    def test_question_card_sections(self):
        path = os.path.join(self.kit, "templates", "question-card.md")
        write(path, "---\nid: Q-0001\nkind: money\nblocks: L-001\nasked: x\ndefault: none\nkey: k\n---\n## Question\n")
        self.assertFails("templates/question-card.md")

    def test_state_template_first_line(self):
        write(os.path.join(self.kit, "templates", "STATE.md"), "# State\nupdated: x\nhead: y\n")
        self.assertFails("templates/STATE.md")

    def test_config_in_kit_must_match_schema(self):
        write(os.path.join(self.kit, "examples", "bad", "onbelay.config.json"),
              json.dumps({"version": 1, "colour": "blue"}))
        self.assertFails("unknown key")

    def test_pack_regex_must_compile(self):
        path = os.path.join(self.kit, "scripts", "packs", "process.json")
        pack = json.loads(read(path))
        pack["deny"].append("(unclosed")
        write(path, json.dumps(pack))
        self.assertFails("packs/process")

    def test_every_script_needs_a_test_module(self):
        os.remove(os.path.join(self.kit, "scripts", "tests", "test_rename.py"))
        self.assertFails("no test module for rename")

    def test_hook_must_run_an_existing_script(self):
        os.remove(os.path.join(self.kit, "scripts", "session-start.py"))
        self.assertFails("hooks/claude/hooks.json")


class ValidateConfig(TempCase):
    def test_good_config_passes(self):
        path = write(os.path.join(self.tmp, "onbelay.config.json"),
                     json.dumps({"version": 1, "tiers": {"floor": [{"glob": "db/**", "tier": "DEEP"}]}}))
        self.assertExit(self.script("validate.py", "config", path), 0)

    def test_found_from_cwd(self):
        write(os.path.join(self.tmp, "onbelay.config.json"), json.dumps({"version": 1}))
        sub = os.path.join(self.tmp, "a", "b")
        os.makedirs(sub)
        self.assertExit(self.script("validate.py", "config", cwd=sub), 0)

    def test_unknown_key_fails(self):
        path = write(os.path.join(self.tmp, "c.json"), json.dumps({"version": 1, "extra": True}))
        proc = self.script("validate.py", "config", path)
        self.assertExit(proc, 1)
        self.assertIn("$.extra: unknown key", proc.stdout)

    def test_missing_version_and_bad_tier_fail(self):
        path = write(os.path.join(self.tmp, "c.json"),
                     json.dumps({"tiers": {"floor": [{"glob": "x", "tier": "HUGE"}]}}))
        proc = self.script("validate.py", "config", path)
        self.assertExit(proc, 1)
        self.assertIn("missing version", proc.stdout)
        self.assertIn("HUGE", proc.stdout)

    def test_no_config_fails(self):
        self.assertExit(self.script("validate.py", "config"), 1)

    def test_unknown_key_names_the_allowed_keys(self):
        cfg = {"version": 1, "protect": {"hosts": {"prod": ["db-main"]}}}
        path = write(os.path.join(self.tmp, "c.json"), json.dumps(cfg))
        proc = self.script("validate.py", "config", path)
        self.assertExit(proc, 1)
        self.assertIn("$.protect.hosts.prod: unknown key", proc.stdout)
        self.assertIn("staging, production", proc.stdout)

    def test_misspelt_key_gets_a_suggestion(self):
        path = write(os.path.join(self.tmp, "c.json"), json.dumps({"version": 1, "tier": {}}))
        proc = self.script("validate.py", "config", path)
        self.assertExit(proc, 1)
        self.assertIn("tiers", proc.stdout)

    def test_json_comment_gets_a_fix_hint(self):
        path = write(os.path.join(self.tmp, "c.json"),
                     '{\n  "version": 1,\n  // staging hosts\n  "commands": {}\n}\n')
        proc = self.script("validate.py", "config", path)
        self.assertExit(proc, 1)
        self.assertIn("line 3", proc.stdout)
        self.assertIn("comment", proc.stdout)

    def test_trailing_comma_gets_a_fix_hint(self):
        path = write(os.path.join(self.tmp, "c.json"), '{\n  "version": 1,\n}\n')
        proc = self.script("validate.py", "config", path)
        self.assertExit(proc, 1)
        self.assertIn("comma", proc.stdout)

    def test_globs_matching_no_file_warn_but_pass(self):
        cfg = {"version": 1,
               "tiers": {"floor": [{"glob": "app/api/", "tier": "DEEP"}, {"glob": "app/payments", "tier": "DEEP"},
                                   {"glob": "lib/auth/*", "tier": "DEEP"}]},
               "docs": {"map": [{"code": "nowhere/**", "docs": ["docs/x.md"]}]}}
        proj = self.repo(config=cfg, files={"app/api/pay/route.ts": "x\n", "app/payments/a.ts": "x\n",
                                            "lib/auth/providers/google.ts": "x\n"})
        proc = self.script("validate.py", "config", cwd=proj)
        self.assertExit(proc, 0)
        self.assertNotIn("app/api/ matches", proc.stdout)
        self.assertIn("app/payments", proc.stdout)
        self.assertIn("app/payments/**", proc.stdout)
        self.assertIn("lib/auth/*", proc.stdout)
        self.assertIn("nowhere/**", proc.stdout)
        self.assertIn("PASS", proc.stdout)

    def test_glob_check_skipped_outside_git(self):
        path = write(os.path.join(self.tmp, "onbelay.config.json"),
                     json.dumps({"version": 1, "tiers": {"floor": [{"glob": "nothing/**", "tier": "DEEP"}]}}))
        proc = self.script("validate.py", "config", path)
        self.assertExit(proc, 0)
        self.assertNotIn("nothing/**", proc.stdout)


class ValidateFacts(TempCase):
    def setUp(self):
        super().setUp()
        self.kit = self.kit_copy()
        self.readme = os.path.join(self.kit, "README.md")

    def facts(self, *extra):
        return self.script("validate.py", "facts", "--root", self.kit, *extra)

    def blank_readme(self):
        write(self.readme, "# x\n\n<!-- facts:inside -->\nold\n<!-- /facts -->\n\n"
                           "<!-- facts:enforced -->\n<!-- /facts -->\n\n<!-- facts:matrix -->\n<!-- /facts -->\n")

    def test_no_readme_skips(self):
        if os.path.exists(self.readme):
            os.remove(self.readme)
        proc = self.facts()
        self.assertExit(proc, 0)
        self.assertIn("skip", proc.stdout)

    def test_drift_fails_then_write_fixes_it(self):
        self.blank_readme()
        proc = self.facts()
        self.assertExit(proc, 1)
        self.assertIn("drift in facts:inside", proc.stdout)
        self.assertExit(self.facts("--write"), 0)
        self.assertExit(self.facts(), 0)
        text = read(self.readme)
        self.assertIn("| Skills (`skills/*/SKILL.md`) |", text)

    def test_numbers_follow_the_tree(self):
        self.blank_readme()
        self.assertExit(self.facts("--write"), 0)
        write(os.path.join(self.kit, "skills", "extra", "SKILL.md"),
              "---\nname: extra\ndescription: \"Use when x.\"\n---\nbody\n")
        self.assertExit(self.facts(), 1)

    def test_missing_marker_fails(self):
        write(self.readme, "# x\n<!-- facts:inside -->\n<!-- /facts -->\n")
        proc = self.facts("--write")
        self.assertExit(proc, 1)
        self.assertIn("facts:matrix marker missing", proc.stdout)


if __name__ == "__main__":
    unittest.main()
