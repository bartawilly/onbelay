"""The changed-files list: odd names come through as written, a move lists both of its paths."""
import os
import sys
import unittest
from types import SimpleNamespace

from _support import SCRIPTS, git
from _diffcase import DEMO_CONFIG, DiffCase

sys.path.insert(0, SCRIPTS)
import _lib  # noqa: E402


class ChangedFiles(DiffCase):
    def files(self):
        return _lib.changed_files(SimpleNamespace(base="main", files_from=None), self.proj, DEMO_CONFIG)

    def floor(self):
        proc = self.gate("tier.py", "floor", "--base", "main")
        self.assertExit(proc, 0)
        return proc.stdout.strip()

    def test_non_ascii_name_is_listed_as_written(self):
        self.change("migrations/\u00e9.sql")
        self.assertIn("migrations/\u00e9.sql", self.files())
        self.assertEqual(self.floor(), "DEEP")

    def test_name_with_quote_and_space_is_listed_as_written(self):
        self.change('migrations/a "b" c.sql')
        self.assertIn('migrations/a "b" c.sql', self.files())
        self.assertEqual(self.floor(), "DEEP")

    def test_files_from_takes_git_quoted_names(self):
        # `git ls-files` without -z quotes such names; a list built that way is read as git means it
        listing = self.body('"migrations/\\303\\251.sql"\n"migrations/a \\"b\\" c.sql"\nplain.txt\n')
        files = _lib.changed_files(SimpleNamespace(base=None, files_from=listing), self.proj, DEMO_CONFIG)
        self.assertEqual(files, ["migrations/\u00e9.sql", 'migrations/a "b" c.sql', "plain.txt"])

    def test_move_out_of_a_floored_dir_lists_both_paths(self):
        self.change("migrations/001.sql", "create table t ();\n")
        git(self.proj, "checkout", "-q", "main", env=self.env)
        git(self.proj, "merge", "-q", "feat/y", env=self.env)
        git(self.proj, "checkout", "-q", "-b", "feat/z", env=self.env)
        os.makedirs(os.path.join(self.proj, "notes"))
        git(self.proj, "mv", "migrations/001.sql", "notes/001.sql", env=self.env)
        self.commit(self.proj, "move")
        files = self.files()
        self.assertIn("migrations/001.sql", files)
        self.assertIn("notes/001.sql", files)
        self.assertEqual(self.floor(), "DEEP")

    def test_move_of_mapped_code_still_needs_its_doc(self):
        os.makedirs(os.path.join(self.proj, "lib"))
        git(self.proj, "mv", "split.py", "lib/split_moved.py", env=self.env)
        self.commit(self.proj, "move")
        self.assertIn("split.py", self.files())
        proc = self.gate("doc-freshness.py", "--base", "main", "--body-file", self.body("Moved.\n"))
        self.assertExit(proc, 1)
        self.assertIn("docs/money.md", proc.stdout)


if __name__ == "__main__":
    unittest.main()
