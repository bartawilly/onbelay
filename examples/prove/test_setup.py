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
    """Stub gate scripts; the real _lib.py and schema, which apply.py uses to check answers."""
    write(os.path.join(path, "kit.json"), json.dumps({"name": "onbelay", "version": "0.1.0"}))
    write(os.path.join(path, "templates", "agents-block.md"), block)
    for name in ("protect.py", "ledger.py", "memory-lint.py", "validate.py"):
        write(os.path.join(path, "scripts", name), "print('stub %s')\n" % name)
    write(os.path.join(path, "scripts", "packs", "stripe.json"), "{}\n")
    for name in ("_lib.py", "config.schema.json"):
        write(os.path.join(path, "scripts", name), read(os.path.join(KIT, "scripts", name)))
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

    def hooks_dir(self):
        return os.path.realpath(self.p(".git", "onbelay-hooks"))

    def test_git_hooks_set_and_unset(self):
        subprocess.run(["git", "init", "-q", self.proj], check=True)
        self.run_apply("apply", "--git-hooks")
        value = self.git("config", "--local", "core.hooksPath")
        self.assertTrue(os.path.isabs(value), value)
        self.assertEqual(os.path.realpath(value), self.hooks_dir())
        for hook in ("pre-commit", "pre-push"):
            path = os.path.join(self.hooks_dir(), hook)
            self.assertTrue(os.access(path, os.X_OK), hook)
            self.assertIn(".onbelay/bin", read(path))
        self.assertFalse(os.path.exists(self.p(".onbelay", "hooks")))
        self.assertNotIn("onbelay-hooks", read(self.p(".onbelay", "installed.json")))
        self.run_apply("remove")
        self.assertEqual(self.git("config", "--local", "core.hooksPath"), "")
        self.assertFalse(os.path.exists(self.hooks_dir()))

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
        self.assertEqual(os.path.realpath(self.git("config", "--local", "core.hooksPath")), self.hooks_dir())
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
        p = subprocess.run(["sh", os.path.join(self.hooks_dir(), "pre-push"), "origin", "url"], cwd=self.proj,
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
        self.assertEqual(os.path.realpath(self.git("config", "--local", "core.hooksPath")), self.hooks_dir())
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

    # ---------- hooks live in the git common dir, so worktrees and checkouts keep them ----------

    def test_worktrees_run_the_chained_hook(self):
        self.init_repo()
        log = os.path.join(self.tmp, "hook.log")
        hook(self.p(".git", "hooks", "pre-commit"), log)
        self.assertTrue(self.commit_ok())  # a commit from before setup
        self.run_apply("apply", "--git-hooks")
        self.git("add", "onbelay.config.json", "AGENTS.md", "CLAUDE.md")
        self.git("commit", "-q", "-m", "setup without .onbelay/bin")
        for name, start, ours in (("wt-old", "HEAD~1", False), ("wt-new", "HEAD", True)):
            wt = os.path.join(self.tmp, name)
            self.git("worktree", "add", "-q", "-b", name, wt, start)
            write(os.path.join(wt, "lane.txt"), name + "\n")
            subprocess.run(["git", "-C", wt, "add", "-A"], check=True, env=self.env)
            open(log, "w").close()
            p = subprocess.run(["git", "-C", wt, "commit", "-q", "-m", name], capture_output=True,
                               text=True, env=self.env)
            self.assertEqual(p.returncode, 0, name + p.stdout + p.stderr)
            self.assertIn("pre-commit", read(log), name)
            self.assertEqual("stub memory-lint.py" in p.stdout + p.stderr, ours, name + p.stdout + p.stderr)

    def test_old_in_tree_hooks_path_moves_to_the_common_dir(self):
        config = self.init_repo()
        write(self.p(".onbelay", "hooks", "pre-commit"), "#!/bin/sh\nexit 0\n")
        self.git("config", "--local", "core.hooksPath", ".onbelay/hooks")
        self.git("config", "--local", "onbelay.hooksInstalled", "true")
        out = self.run_apply("apply")
        self.assertEqual(os.path.realpath(self.git("config", "--local", "core.hooksPath")), self.hooks_dir())
        self.assertEqual(self.git("config", "--local", "--get", "onbelay.previousHooksPath"), "")
        self.assertFalse(os.path.exists(self.p(".onbelay", "hooks")))
        self.assertIn("onbelay-hooks", out)
        self.run_apply("remove")
        self.assertEqual(read_bytes(self.p(".git", "config")), config)

    def test_git_hooks_refused_below_the_repo_root(self):
        outer = self.proj
        subprocess.run(["git", "init", "-q", outer], check=True, env=self.env)
        config = read_bytes(os.path.join(outer, ".git", "config"))
        self.proj = os.path.join(outer, "pkg")
        os.makedirs(self.proj)
        out = self.run_apply("apply", "--git-hooks", expect=1)
        self.assertIn("root", out)
        self.assertEqual(read_bytes(os.path.join(outer, ".git", "config")), config)

    # ---------- branches ----------

    def config(self):
        return json.loads(read(self.p("onbelay.config.json")))

    def test_master_repo_records_its_branches(self):
        subprocess.run(["git", "init", "-q", "-b", "master", self.proj], check=True, env=self.env)
        write(self.p("README.md"), "x\n")
        self.commit_ok()
        self.git("branch", "develop")
        self.git("checkout", "-q", "-b", "feat/x")
        self.run_apply("apply")
        cfg = self.config()
        self.assertEqual(cfg["base_branch"], "master")
        for name in ("master", "main", "release/*", "develop"):
            self.assertIn(name, cfg["protected_branches"])

    def test_origin_head_names_the_base(self):
        work = os.path.join(self.tmp, "work")
        subprocess.run(["git", "init", "-q", "-b", "trunk", work], check=True, env=self.env)
        write(os.path.join(work, "a.txt"), "a\n")
        subprocess.run(["git", "-C", work, "add", "-A"], check=True, env=self.env)
        subprocess.run(["git", "-C", work, "commit", "-q", "-m", "a"], check=True, env=self.env)
        shutil.rmtree(self.proj)
        subprocess.run(["git", "clone", "-q", work, self.proj], check=True, env=self.env)
        self.git("checkout", "-q", "-b", "lane/x")
        self.run_apply("apply")
        cfg = self.config()
        self.assertEqual(cfg["base_branch"], "trunk")
        self.assertIn("trunk", cfg["protected_branches"])
        self.assertNotIn("develop", cfg["protected_branches"])

    def test_unborn_repo_takes_the_current_branch(self):
        subprocess.run(["git", "init", "-q", "-b", "work", self.proj], check=True, env=self.env)
        self.run_apply("apply")
        self.assertEqual(self.config()["base_branch"], "work")

    def test_existing_config_gets_a_branch_note_not_an_edit(self):
        subprocess.run(["git", "init", "-q", "-b", "master", self.proj], check=True, env=self.env)
        write(self.p("README.md"), "x\n")
        self.commit_ok()
        write(self.p("onbelay.config.json"), '{"version": 1}\n')
        out = self.run_apply("apply")
        self.assertEqual(read(self.p("onbelay.config.json")), '{"version": 1}\n')
        self.assertIn('"base_branch": "master"', out)

    # ---------- answers are checked before anything is written ----------

    def answers(self, data):
        path = os.path.join(self.tmp, "answers.json")
        write(path, data if isinstance(data, str) else json.dumps(data))
        return path

    def test_bad_answers_write_nothing(self):
        subprocess.run(["git", "init", "-q", self.proj], check=True, env=self.env)
        config = read_bytes(self.p(".git", "config"))
        before = snapshot(self.proj)
        bad = self.answers({"protect": {"hosts": {"prod": ["db-main"]}}})
        out = self.run_apply("apply", "--git-hooks", "--answers", bad, expect=1)
        self.assertIn("$.protect.hosts.prod", out)
        self.assertIn("staging, production", out)
        self.assertEqual(snapshot(self.proj), before)
        self.assertEqual(read_bytes(self.p(".git", "config")), config)
        out = self.run_apply("apply", "--answers", self.answers('{"version": 1, // x\n}'), expect=1)
        self.assertIn("comment", out)
        self.assertEqual(snapshot(self.proj), before)

    def test_answers_merge_and_print_the_tier_preview(self):
        self.init_repo()
        write(self.p("app", "api", "pay", "route.ts"), "x\n")
        write(self.p("lib", "auth", "providers", "google.ts"), "x\n")
        self.git("add", "-A")
        floor = [{"glob": "app/api/", "tier": "DEEP"}, {"glob": "lib/auth/*", "tier": "DEEP"}]
        hosts = {"staging": ["stg-db"], "production": ["prod-db"]}
        out = self.run_apply("apply", "--answers", self.answers({"tiers": {"floor": floor},
                                                                 "protect": {"hosts": hosts}}))
        cfg = self.config()
        self.assertEqual(cfg["tiers"]["floor"], floor)
        self.assertEqual(cfg["protect"]["hosts"], hosts)
        self.assertRegex(out, r"app/api/ .*app/api/pay/route\.ts.*DEEP")
        self.assertRegex(out, r"lib/auth/\* .*no file")
        self.assertIn("lib/auth/**", out)
        later = self.answers({"commands": {"test": "make t"}})
        self.run_apply("apply", "--answers", later)
        cfg = self.config()
        self.assertEqual(cfg["commands"], {"test": "make t"})
        self.assertEqual(cfg["tiers"]["floor"], floor)

    def test_existing_broken_config_is_refused(self):
        write(self.p("onbelay.config.json"), '{\n  "version": 1,\n  "protect": {"hosts": {"prod": []}}\n}\n')
        before = snapshot(self.proj)
        out = self.run_apply("apply", expect=1)
        self.assertIn("$.protect.hosts.prod", out)
        self.assertEqual(snapshot(self.proj), before)
        fixed = self.answers({"protect": {"hosts": {"staging": []}}})
        self.run_apply("apply", "--answers", fixed, expect=1)

    def test_dry_run_writes_nothing(self):
        self.init_repo()
        hook(self.p(".git", "hooks", "pre-commit"), os.path.join(self.tmp, "hook.log"))
        write(self.p("package.json"), json.dumps({"scripts": {"test": "x"}}))
        config = read_bytes(self.p(".git", "config"))
        before = snapshot(self.proj)
        out = self.run_apply("apply", "--dry-run", "--git-hooks", "--ci")
        self.assertEqual(snapshot(self.proj), before)
        self.assertEqual(read_bytes(self.p(".git", "config")), config)
        self.assertFalse(os.path.exists(self.hooks_dir()))
        self.assertIn("would create onbelay.config.json", out)
        self.assertIn('"test": "npm test"', out)
        self.assertIn("core.hooksPath", out)

    # ---------- where setup installs ----------

    def run_in(self, cwd, *args, expect=0):
        p = subprocess.run([sys.executable, APPLY] + list(args), cwd=cwd, capture_output=True, text=True,
                           env=self.env)
        self.assertEqual(p.returncode, expect, p.stdout + p.stderr)
        return p.stdout

    def test_project_inside_an_outer_repo_is_refused_without_root(self):
        outer = os.path.join(self.tmp, "home-dir")
        subprocess.run(["git", "init", "-q", outer], check=True, env=self.env)
        proj = os.path.join(outer, "projects", "app")
        os.makedirs(proj)
        out = self.run_in(proj, "apply", expect=1)
        self.assertIn("--root", out)
        self.assertEqual(sorted(os.listdir(outer)), [".git", "projects"])
        self.assertEqual(os.listdir(proj), [])
        self.run_in(proj, "apply", "--root", proj)
        self.assertTrue(os.path.exists(os.path.join(proj, "onbelay.config.json")))

    def test_package_below_a_configured_root_gets_a_warning(self):
        write(self.p("onbelay.config.json"), '{"version": 1}\n')
        pkg = self.p("packages", "web")
        os.makedirs(pkg)
        p = subprocess.run([sys.executable, APPLY, "apply", "--root", pkg], capture_output=True, text=True,
                           env=self.env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("shadows", p.stdout)

    def test_more_stacks(self):
        cases = [
            ({"Gemfile": "gem 'rails'\n", "spec/a_spec.rb": ""}, {"test": "bundle exec rspec"}),
            ({"Gemfile": "gem \"rails\"\n", "package.json": json.dumps({"scripts": {"build": "b"}})},
             {"test": "bin/rails test", "build": "npm run build"}),
            ({"manage.py": "", "requirements.txt": "django\n"}, {"test": "python3 manage.py test"}),
            ({"manage.py": "", "requirements.txt": "django\npytest-django\n"}, {"test": "python3 -m pytest"}),
            ({"Pipfile": "[packages]\n"}, {"test": "python3 -m unittest"}),
        ]
        for files, want in cases:
            for f in os.listdir(self.proj):
                shutil.rmtree(self.p(f)) if os.path.isdir(self.p(f)) else os.remove(self.p(f))
            for rel, text in files.items():
                write(self.p(rel), text)
            self.run_apply("apply")
            self.assertEqual(self.config()["commands"], want, files)

    # ---------- files setup cannot edit ----------

    def test_claude_link_elsewhere_is_skipped(self):
        os.symlink("../shared/CLAUDE.md", self.p("CLAUDE.md"))
        out = self.run_apply("apply")
        self.assertIn("CLAUDE.md", out)
        self.assertEqual(os.readlink(self.p("CLAUDE.md")), "../shared/CLAUDE.md")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "shared")))
        self.assertIn("park questions", read(self.p("AGENTS.md")))
        self.assertTrue(os.path.exists(self.p("onbelay.config.json")))
        self.run_apply("remove")
        self.assertEqual(os.readlink(self.p("CLAUDE.md")), "../shared/CLAUDE.md")

    def test_non_utf8_claude_is_skipped(self):
        write_bytes(self.p("CLAUDE.md"), b"# Regeln\n\xe4\xf6\xfc\n")
        out = self.run_apply("apply")
        self.assertIn("CLAUDE.md", out)
        self.assertEqual(read_bytes(self.p("CLAUDE.md")), b"# Regeln\n\xe4\xf6\xfc\n")
        self.assertTrue(os.path.exists(self.p("onbelay.config.json")))
        self.run_apply("remove")
        self.assertEqual(read_bytes(self.p("CLAUDE.md")), b"# Regeln\n\xe4\xf6\xfc\n")

    def test_non_utf8_agents_is_refused_before_writing(self):
        write_bytes(self.p("AGENTS.md"), b"\xff\xfe rules\n")
        before = snapshot(self.proj)
        out = self.run_apply("apply", expect=1)
        self.assertIn("AGENTS.md", out)
        self.assertEqual(snapshot(self.proj), before)

    def test_remove_without_record_leaves_no_empty_file(self):
        self.run_apply("apply")
        os.remove(self.p(".onbelay", "installed.json"))
        self.run_apply("remove")
        self.assertFalse(os.path.exists(self.p("AGENTS.md")))
        self.assertFalse(os.path.exists(self.p("CLAUDE.md")))

    def test_empty_agents_from_before_is_kept(self):
        write(self.p("AGENTS.md"), "")
        self.run_apply("apply")
        self.run_apply("remove")
        self.assertEqual(read(self.p("AGENTS.md")), "")

    def test_ci_summary_says_what_to_commit(self):
        out = self.run_apply("apply", "--ci")
        self.assertIn(".onbelay/bin", out)
        self.assertIn("commit", out)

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


class RealKitTest(unittest.TestCase):
    """The real kit on a repo whose default branch is master: the copied gates find their base."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.proj = os.path.join(self.tmp, "proj")
        empty = os.path.join(self.tmp, "global.gitconfig")
        write(empty, "")
        self.env = {"PATH": os.environ.get("PATH", ""), "HOME": self.tmp, "ONBELAY_KIT": KIT,
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": empty, "PYTHONDONTWRITEBYTECODE": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_in(self, args, stdin=None):
        return subprocess.run(args, cwd=self.proj, input=stdin, capture_output=True, text=True, env=self.env)

    def git(self, *args):
        p = self.run_in(["git"] + list(args))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def test_master_repo_gates_run(self):
        subprocess.run(["git", "init", "-q", "-b", "master", self.proj], check=True, env=self.env)
        write(os.path.join(self.proj, "app.py"), "x = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "app")
        p = self.run_in([sys.executable, APPLY, "apply", "--git-hooks", "--root", self.proj])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "setup")
        self.git("checkout", "-q", "-b", "feat/x")
        write(os.path.join(self.proj, "app.py"), "x = 2\n")
        self.git("commit", "-q", "-am", "change")
        bin_dir = os.path.join(self.proj, ".onbelay", "bin")
        p = self.run_in([sys.executable, os.path.join(bin_dir, "tier.py"), "floor"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.strip(), "STANDARD")
        hook_path = os.path.join(self.git("config", "core.hooksPath"), "pre-push")
        head = self.git("rev-parse", "HEAD")
        line = "refs/heads/feat/x %s refs/heads/feat/x %s\n" % (head, "0" * 40)
        p = self.run_in(["sh", hook_path, "origin", "url"], stdin=line)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("tier check", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
