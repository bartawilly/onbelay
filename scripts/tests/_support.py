"""Shared fixtures for the script tests: run a script by subprocess in a scrubbed environment."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(TESTS)
KIT = os.path.dirname(SCRIPTS)
CASES = os.path.join(TESTS, "cases")
PY = sys.executable

# Placeholder keys are assembled here so no key-shaped literal sits in any file.
_BODY = "Ab12Cd34Ef56Gh78Ij90Kl12"
PLACEHOLDERS = {
    "{LK}": "sk" + "_live_" + _BODY,
    "{RK}": "rk" + "_live_" + _BODY,
    "{TK}": "sk" + "_test_" + _BODY,
    "{PU}": "postgres://u@prod-db/app",
    "{SU}": "postgres://u@stg-db/app",
    "{LU}": "postgres://u@localhost/app",
}

NODE_CONFIG = {"version": 1, "commands": {"test": "npm test"},
               "protect": {"hosts": {"staging": ["stg-db"], "production": ["prod-db"]}}}


def fill(text):
    for key, val in PLACEHOLDERS.items():
        text = text.replace(key, val)
    return text


def clean_env(home, **extra):
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": home,
        "LANG": "C",
        "LC_ALL": "C",
        "TZ": "UTC",
        "PYTHONDONTWRITEBYTECODE": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    env.update(extra)
    return env


def run(script, args=(), stdin=None, cwd=None, env=None):
    return subprocess.run([PY, "-B", os.path.join(SCRIPTS, script)] + list(args),
                          input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, cwd=cwd, env=env)


def git(cwd, *args, env=None):
    proc = subprocess.run(["git"] + list(args), cwd=cwd, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True, env=env)
    if proc.returncode != 0:
        raise AssertionError("git %s: %s" % (" ".join(args), proc.stderr))
    return proc.stdout.strip()


def write(path, text):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


class TempCase(unittest.TestCase):
    """A temp dir with a HOME inside it and a scrubbed env; repo() makes a git repo with a config."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="onbelay-test-")
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.env = clean_env(self.home)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def repo(self, name="proj", config=None, branch="main", files=None):
        path = os.path.join(self.tmp, name)
        os.makedirs(path)
        git(path, "init", "-q", env=self.env)
        git(path, "symbolic-ref", "HEAD", "refs/heads/" + branch, env=self.env)
        if config is not None:
            write(os.path.join(path, "onbelay.config.json"), json.dumps(config))
        for rel, text in (files or {}).items():
            write(os.path.join(path, rel), text)
        write(os.path.join(path, "README.md"), "x\n")
        git(path, "add", "-A", env=self.env)
        git(path, "commit", "-q", "-m", "init", env=self.env)
        return path

    def commit(self, path, message="change"):
        git(path, "add", "-A", env=self.env)
        git(path, "commit", "-q", "-m", message, env=self.env)
        return git(path, "rev-parse", "HEAD", env=self.env)

    def script(self, script, *args, stdin=None, cwd=None, env=None):
        return run(script, args, stdin=stdin, cwd=cwd or self.tmp, env=env or self.env)

    def assertExit(self, proc, code):
        self.assertEqual(proc.returncode, code, "exit %d, wanted %d\nstdout:\n%s\nstderr:\n%s" % (
            proc.returncode, code, proc.stdout, proc.stderr))

    def kit_copy(self):
        dest = os.path.join(self.tmp, "kit")
        shutil.copytree(KIT, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", "*.db"))
        return dest
