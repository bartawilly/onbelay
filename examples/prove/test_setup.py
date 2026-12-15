"""Tests for skills/setup/apply.py against a stub kit, so they do not depend on the real scripts.

Run: python3 -m unittest discover -s examples/prove -p 'test_*.py'
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(os.path.dirname(HERE))
APPLY = os.path.join(KIT, "skills", "setup", "apply.py")

BLOCK = "## Working rules\nKeep going; park questions as cards.\n"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def read(path):
    with open(path) as fh:
        return fh.read()


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def snapshot(root):
    """Map of relative path -> sha256 (or link target) for every file outside .git."""
    out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x != ".git"]
        for f in files:
            p = os.path.join(d, f)
            if os.path.islink(p):
                out[os.path.relpath(p, root)] = "link:" + os.readlink(p)
                continue
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root)] = hashlib.sha256(fh.read()).hexdigest()
    return out


HOOK = """#!/bin/sh
echo "$0 $*" >> "%(log)s"
cat >> "%(log)s"
exit %(code)s
"""


def hook(path, log, code=0):
    write(path, HOOK % {"log": log, "code": code})
    os.chmod(path, 0o755)


def make_stub_kit(path, block=BLOCK):
    write(os.path.join(path, "kit.json"), json.dumps({"name": "onbelay", "version": "0.1.0"}))
    write(os.path.join(path, "templates", "agents-block.md"), block)
    for name in ("protect.py", "ledger.py", "_lib.py", "memory-lint.py", "validate.py"):
        write(os.path.join(path, "scripts", name), "print('stub')\n")
    write(os.path.join(path, "scripts", "packs", "stripe.json"), "{}\n")
    write(os.path.join(path, "scripts", "config.schema.json"), "{}\n")
    write(os.path.join(path, "scripts", "tests", "test_x.py"), "# not shipped\n")
    write(os.path.join(path, "ci", "gates.yml"), "name: onbelay gates\non: pull_request\n")


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.kit = os.path.join(self.tmp, "kit")
        self.proj = os.path.join(self.tmp, "proj")
        os.makedirs(self.proj)
        make_stub_kit(self.kit)
        self.global_config = os.path.join(self.tmp, "global.gitconfig")
        write(self.global_config, "")
        self.env = {"PATH": os.environ.get("PATH", ""), "HOME": self.tmp, "ONBELAY_KIT": self.kit,
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": self.global_config,
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_apply(self, *args, expect=0):
        p = subprocess.run([sys.executable, APPLY] + list(args) + ["--root", self.proj],
                           capture_output=True, text=True, env=self.env)
        self.assertEqual(p.returncode, expect, p.stdout + p.stderr)
        return p.stdout

    def git_run(self, *args, stdin=None):
        return subprocess.run(["git", "-C", self.proj] + list(args), capture_output=True, text=True,
                              env=self.env, input=stdin)

    def git(self, *args):
        return self.git_run(*args).stdout.strip()

    def p(self, *parts):
        return os.path.join(self.proj, *parts)

    def test_node_project_gets_config_block_and_bin(self):
        write(self.p("package.json"), json.dumps({"scripts": {"test": "vitest", "lint": "eslint ."}}))
        self.run_apply("apply")
        cfg = json.loads(read(self.p("onbelay.config.json")))
        self.assertEqual(cfg["version"], 1)
        self.assertEqual(cfg["commands"], {"test": "npm test", "lint": "npm run lint"})
        agents = read(self.p("AGENTS.md"))
        self.assertIn("<!-- onbelay:begin -->", agents)
        self.assertIn("Keep going; park questions as cards.", agents)
        self.assertIn("@AGENTS.md", read(self.p("CLAUDE.md")))
        self.assertTrue(os.path.exists(self.p(".onbelay", "bin", "protect.py")))
        self.assertTrue(os.path.exists(self.p(".onbelay", "bin", "packs", "stripe.json")))
        self.assertFalse(os.path.exists(self.p(".onbelay", "bin", "tests")))
        self.assertIn("## Always", read(self.p(".onbelay", "memory", "INDEX.md")))
        self.assertIn("ledger.md", read(self.p(".onbelay", ".gitignore")))
        self.assertTrue(os.path.exists(self.p(".onbelay", "ledger.md")))

    def test_pnpm_lockfile_picks_pnpm(self):
        write(self.p("package.json"), json.dumps({"scripts": {"test": "x", "build": "y"}}))
        write(self.p("pnpm-lock.yaml"), "")
        self.run_apply("apply")
        cfg = json.loads(read(self.p("onbelay.config.json")))
        self.assertEqual(cfg["commands"], {"test": "pnpm test", "build": "pnpm run build"})

    def test_python_go_and_unknown_stacks(self):
        write(self.p("pyproject.toml"), "[tool.pytest.ini_options]\n")
        self.run_apply("apply")
        self.assertEqual(json.loads(read(self.p("onbelay.config.json")))["commands"],
                         {"test": "python3 -m pytest"})
        for f in os.listdir(self.proj):
            shutil.rmtree(self.p(f)) if os.path.isdir(self.p(f)) else os.remove(self.p(f))
        write(self.p("go.mod"), "module x\n")
        self.run_apply("apply")
        self.assertEqual(json.loads(read(self.p("onbelay.config.json")))["commands"]["test"], "go test ./...")
        for f in os.listdir(self.proj):
            shutil.rmtree(self.p(f)) if os.path.isdir(self.p(f)) else os.remove(self.p(f))
        out = self.run_apply("apply")
        self.assertEqual(json.loads(read(self.p("onbelay.config.json"))), {"version": 1, "commands": {}})
        self.assertIn("no stack detected", out)

    def test_apply_twice_changes_nothing(self):
        write(self.p("package.json"), json.dumps({"scripts": {"test": "x"}}))
        self.run_apply("apply")
        first = snapshot(self.proj)
        out = self.run_apply("apply")
        self.assertEqual(snapshot(self.proj), first)
        self.assertIn("no changes", out)

    def test_existing_config_is_kept(self):
        write(self.p("onbelay.config.json"), '{"version":1,"commands":{"test":"make t"}}\n')
        write(self.p("package.json"), json.dumps({"scripts": {"test": "x"}}))
        self.run_apply("apply")
        self.assertEqual(read(self.p("onbelay.config.json")), '{"version":1,"commands":{"test":"make t"}}\n')

    def test_remove_restores_existing_files_and_keeps_state(self):
        write(self.p("AGENTS.md"), "# Team rules\nNo tabs.")  # no trailing newline on purpose
        write(self.p("CLAUDE.md"), "Be brief.\n")
        write(self.p("src", "a.txt"), "x\n")
        before = snapshot(self.proj)
        self.run_apply("apply")
        self.assertIn("No tabs.", read(self.p("AGENTS.md")))
        write(self.p(".onbelay", "ledger.md"), "# Ledger\n- [ready] L-001 x | tier:LIGHT | deps:- | branch:- | card:- | receipt:-\n")
        out = self.run_apply("remove")
        after = snapshot(self.proj)
        for path, digest in before.items():
            self.assertEqual(after.get(path), digest, path)
        left = sorted(set(after) - set(before))
        self.assertEqual(left, [".onbelay/.gitignore", ".onbelay/ledger.md", ".onbelay/memory/INDEX.md",
                                "onbelay.config.json"])
        self.assertIn("kept", out)

    def test_remove_deletes_files_apply_created(self):
        self.run_apply("apply")
        self.run_apply("remove")
        self.assertFalse(os.path.exists(self.p("AGENTS.md")))
        self.assertFalse(os.path.exists(self.p("CLAUDE.md")))
        self.assertFalse(os.path.exists(self.p(".onbelay", "bin")))
        self.assertFalse(os.path.exists(self.p(".onbelay", "installed.json")))

    def test_template_change_replaces_block_in_place(self):
        write(self.p("AGENTS.md"), "top\n")
        self.run_apply("apply")
        make_stub_kit(self.kit, block="## Working rules v2\n")
        self.run_apply("apply")
        text = read(self.p("AGENTS.md"))
        self.assertEqual(text.count("<!-- onbelay:begin -->"), 1)
        self.assertIn("v2", text)
        self.assertNotIn("park questions", text)
        self.assertTrue(text.startswith("top\n"))

    def test_template_with_its_own_markers_is_not_double_wrapped(self):
        make_stub_kit(self.kit, block="<!-- onbelay:begin -->\nrules\n<!-- onbelay:end -->\n")
        self.run_apply("apply")
        self.assertEqual(read(self.p("AGENTS.md")).count("onbelay:begin"), 1)

    def test_git_hooks_set_and_unset(self):
        subprocess.run(["git", "init", "-q", self.proj], check=True)
        self.run_apply("apply", "--git-hooks")
        self.assertEqual(self.git("config", "--local", "core.hooksPath"), ".onbelay/hooks")
        for hook in ("pre-commit", "pre-push"):
            path = self.p(".onbelay", "hooks", hook)
            self.assertTrue(os.access(path, os.X_OK), hook)
            self.assertIn(".onbelay/bin/", read(path))
        self.run_apply("remove")
        self.assertEqual(self.git("config", "--local", "core.hooksPath"), "")

    # ---------- symlinked CLAUDE.md (one file, one block) ----------

    def linked_round_trip(self, make_links):
        make_links()
        before = snapshot(self.proj)
        self.run_apply("apply")
        text = read(self.p("AGENTS.md"))
        self.assertEqual(text.count("<!-- onbelay:begin -->"), 1, text)
        self.assertIn("park questions", text)
        self.assertNotIn("@AGENTS.md", text)
        applied = snapshot(self.proj)
        self.assertIn("no changes", self.run_apply("apply"))
        self.assertEqual(snapshot(self.proj), applied)
        self.run_apply("remove")
        after = snapshot(self.proj)
        for path, digest in before.items():
            self.assertEqual(after.get(path), digest, path)

    def test_claude_symlink_to_agents_gets_the_block_once(self):
        def links():
            write(self.p("AGENTS.md"), "# Team rules\n")
            os.symlink("AGENTS.md", self.p("CLAUDE.md"))
        self.linked_round_trip(links)
        self.assertEqual(os.readlink(self.p("CLAUDE.md")), "AGENTS.md")

    def test_agents_symlink_to_claude_gets_the_block_once(self):
        def links():
            write(self.p("CLAUDE.md"), "# Team rules\n")
            os.symlink("CLAUDE.md", self.p("AGENTS.md"))
        self.linked_round_trip(links)
        self.assertEqual(os.readlink(self.p("AGENTS.md")), "CLAUDE.md")

    def test_hardlinked_pair_gets_the_block_once(self):
        def links():
            write(self.p("AGENTS.md"), "# Team rules\n")
            os.link(self.p("AGENTS.md"), self.p("CLAUDE.md"))
        self.linked_round_trip(links)
        self.assertTrue(os.path.samefile(self.p("AGENTS.md"), self.p("CLAUDE.md")))

    def test_dangling_claude_link_to_agents(self):
        self.linked_round_trip(lambda: os.symlink("AGENTS.md", self.p("CLAUDE.md")))
        self.assertFalse(os.path.exists(self.p("AGENTS.md")))
        self.assertEqual(os.readlink(self.p("CLAUDE.md")), "AGENTS.md")

    def test_dangling_agents_link_to_claude(self):
        self.linked_round_trip(lambda: os.symlink("CLAUDE.md", self.p("AGENTS.md")))
        self.assertFalse(os.path.exists(self.p("CLAUDE.md")))
        self.assertEqual(os.readlink(self.p("AGENTS.md")), "CLAUDE.md")

    # ---------- CRLF files ----------

    def test_crlf_files_keep_crlf_and_remove_is_byte_identical(self):
        originals = {"AGENTS.md": b"# Team rules\r\nNo tabs.\r\n", "CLAUDE.md": b"Be brief.\r\nNo emoji."}
        for name, data in originals.items():
            write_bytes(self.p(name), data)
        self.run_apply("apply")
        for name in originals:
            data = read_bytes(self.p(name))
            self.assertIn(b"<!-- onbelay:begin -->\r\n", data, name)
            self.assertNotRegex(data, re.compile(b"(?<!\r)\n"), name)
        self.assertIn("no changes", self.run_apply("apply"))
        self.run_apply("remove")
        for name, data in originals.items():
            self.assertEqual(read_bytes(self.p(name)), data, name)

    def test_lf_files_stay_lf(self):
        write_bytes(self.p("AGENTS.md"), b"# Team rules\n")
        self.run_apply("apply")
        self.assertNotIn(b"\r", read_bytes(self.p("AGENTS.md")))

    # ---------- existing git hooks are chained, never switched off ----------

    def init_repo(self):
        subprocess.run(["git", "init", "-q", self.proj], check=True, env=self.env)
        write(self.p("README.md"), "x\n")
        return read_bytes(self.p(".git", "config"))

    def commit_ok(self):
        write(self.p("README.md"), read(self.p("README.md")) + "x\n")
        self.git("add", "-A")
        return self.git_run("commit", "-q", "-m", "c").returncode == 0

    def test_existing_pre_commit_hook_is_chained(self):
        config = self.init_repo()
        log = os.path.join(self.tmp, "hook.log")
        theirs = self.p(".git", "hooks", "pre-commit")
        hook(theirs, log, code=1)
        self.run_apply("apply", "--git-hooks")
        self.assertEqual(self.git("config", "--local", "core.hooksPath"), ".onbelay/hooks")
        self.assertFalse(self.commit_ok(), "their failing pre-commit must still stop the commit")
        self.assertIn("pre-commit", read(log))
        hook(theirs, log, code=0)
        self.assertTrue(self.commit_ok())
        self.assertIn("no changes", self.run_apply("apply", "--git-hooks"))
        self.run_apply("remove")
        self.assertEqual(read_bytes(self.p(".git", "config")), config)
        self.assertTrue(os.access(theirs, os.X_OK))

    def test_existing_pre_push_hook_gets_args_and_stdin(self):
        self.init_repo()
        log = os.path.join(self.tmp, "hook.log")
        hook(self.p(".git", "hooks", "pre-push"), log, code=1)
        self.run_apply("apply", "--git-hooks")
        line = "refs/heads/x abc refs/heads/x def"
        p = subprocess.run(["sh", self.p(".onbelay", "hooks", "pre-push"), "origin", "url"], cwd=self.proj,
                           input=line + "\n", capture_output=True, text=True, env=self.env)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("pre-push origin url", read(log))
        self.assertIn(line, read(log))

    def test_local_hooks_path_is_chained_and_restored(self):
        self.init_repo()
        self.git("config", "--local", "core.hooksPath", ".husky")
        config = read_bytes(self.p(".git", "config"))
        log = os.path.join(self.tmp, "hook.log")
        hook(self.p(".husky", "pre-commit"), log, code=1)
        out = self.run_apply("apply", "--git-hooks")
        self.assertIn(".husky", out)
        self.assertEqual(self.git("config", "--local", "core.hooksPath"), ".onbelay/hooks")
        self.assertFalse(self.commit_ok())
        self.assertIn("pre-commit", read(log))
        self.run_apply("remove")
        self.assertEqual(self.git("config", "--local", "core.hooksPath"), ".husky")
        self.assertEqual(read_bytes(self.p(".git", "config")), config)

    def test_restore_state_is_per_clone(self):
        # installed.json is tracked, so another clone's apply may rewrite it; git config is not.
        self.init_repo()
        self.git("config", "--local", "core.hooksPath", ".husky")
        config = read_bytes(self.p(".git", "config"))
        self.run_apply("apply", "--git-hooks")
        rec = self.p(".onbelay", "installed.json")
        data = json.loads(read(rec))
        for key in [k for k in data if k.startswith("hooks")]:
            del data[key]
        write(rec, json.dumps(data))
        self.run_apply("remove")
        self.assertEqual(read_bytes(self.p(".git", "config")), config)

    def test_global_hooks_path_is_chained_and_restored(self):
        config = self.init_repo()
        shared = os.path.join(self.tmp, "shared-hooks")
        log = os.path.join(self.tmp, "hook.log")
        hook(os.path.join(shared, "pre-commit"), log, code=1)
        write(self.global_config, "[core]\n\thooksPath = %s\n" % shared)
        global_before = read_bytes(self.global_config)
        self.run_apply("apply", "--git-hooks")
        self.assertFalse(self.commit_ok())
        self.assertIn(shared, read(log))
        self.run_apply("remove")
        self.assertEqual(read_bytes(self.global_config), global_before)
        self.assertEqual(read_bytes(self.p(".git", "config")), config)
        self.assertEqual(self.git("config", "core.hooksPath"), shared)

    def test_hooks_that_cannot_be_chained_are_refused(self):
        config = self.init_repo()
        log = os.path.join(self.tmp, "hook.log")
        hook(self.p(".git", "hooks", "commit-msg"), log)
        out = self.run_apply("apply", "--git-hooks", expect=1)
        self.assertIn("commit-msg", out)
        self.assertEqual(read_bytes(self.p(".git", "config")), config)
        self.run_apply("remove")
        self.assertEqual(read_bytes(self.p(".git", "config")), config)

    def test_git_hooks_outside_a_repo_fails(self):
        out = self.run_apply("apply", "--git-hooks", expect=1)
        self.assertIn("not a git repository", out)

    def test_ci_workflow_added_and_removed_unless_edited(self):
        self.run_apply("apply", "--ci")
        wf = self.p(".github", "workflows", "onbelay-gates.yml")
        self.assertEqual(read(wf), read(os.path.join(self.kit, "ci", "gates.yml")))
        self.run_apply("remove")
        self.assertFalse(os.path.exists(wf))
        self.run_apply("apply", "--ci")
        write(wf, read(wf) + "# local edit\n")
        out = self.run_apply("apply", "--ci")
        self.assertIn("# local edit", read(wf))
        self.assertIn("edited", out)
        out = self.run_apply("remove")
        self.assertTrue(os.path.exists(wf))
        self.assertIn("edited", out)

    def test_missing_kit_is_a_usage_error(self):
        env = {"PATH": os.environ.get("PATH", ""), "HOME": self.tmp}
        lone = os.path.join(self.tmp, "lone", "setup")
        os.makedirs(lone)
        shutil.copy(APPLY, lone)
        p = subprocess.run([sys.executable, os.path.join(lone, "apply.py"), "apply", "--root", self.proj],
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 2)
        self.assertIn("ONBELAY_KIT", p.stdout + p.stderr)

    def test_unknown_command_is_usage(self):
        self.run_apply("frob", expect=2)


if __name__ == "__main__":
    unittest.main()
