"""Shared fixture for the diff gates; the per-script test modules import from here."""
import os

from _support import TempCase, git, write

DEMO_CONFIG = {
    "version": 1,
    "tiers": {"floor": [{"glob": "migrations/**", "tier": "DEEP"}, {"glob": "docs/**", "tier": "LIGHT"},
                        {"glob": "ui/*.html", "tier": "UI"}]},
    "docs": {"map": [{"code": "split.py", "docs": ["docs/money.md"]},
                     {"code": "src/**/*.py", "docs": ["docs/api.md", "docs/ops.md"]}]},
}


class DiffCase(TempCase):
    """A repo on main with the demo config, then a feature branch to change."""

    def setUp(self):
        super().setUp()
        self.proj = self.repo(config=DEMO_CONFIG, files={"split.py": "x = 1\n", "docs/money.md": "m\n"})
        git(self.proj, "checkout", "-q", "-b", "feat/y", env=self.env)

    def change(self, rel, text="changed\n", message="change"):
        write(os.path.join(self.proj, rel), text)
        return self.commit(self.proj, message)

    def body(self, text):
        return write(os.path.join(self.tmp, "body.md"), text)

    def gate(self, script, *args):
        return self.script(script, *args, cwd=self.proj)
