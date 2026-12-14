import os
import unittest

from _support import TempCase, write

INDEX = """# Memory index

## Always

- [tests-first](tests-first.md) a fix starts with a failing test

## On demand

- [deploy-notes](deploy-notes.md) where the release steps live
"""


def entry(name, load="always", status="active", supersedes="", body="The rule.\n\n**Why:** reason.\n"):
    return ("---\nname: %s\ndescription: when it applies\ntype: rule\nload: %s\nstatus: %s\n"
            "supersedes: %s\n---\n%s") % (name, load, status, supersedes, body)


class MemoryLint(TempCase):
    def setUp(self):
        super().setUp()
        self.proj = self.repo(config={"version": 1})
        self.mem = os.path.join(self.proj, ".onbelay", "memory")
        write(os.path.join(self.mem, "INDEX.md"), INDEX)
        write(os.path.join(self.mem, "tests-first.md"), entry("tests-first"))
        write(os.path.join(self.mem, "deploy-notes.md"), entry("deploy-notes", load="on-demand"))

    def lint(self):
        return self.script("memory-lint.py", cwd=self.proj)

    def assertFails(self, needle):
        proc = self.lint()
        self.assertExit(proc, 1)
        self.assertIn(needle, proc.stdout)

    def test_clean_passes(self):
        self.assertExit(self.lint(), 0)

    def test_no_folder_passes(self):
        bare = self.repo(name="bare", config={"version": 1})
        self.assertExit(self.script("memory-lint.py", cwd=bare), 0)

    def test_long_index_line(self):
        with open(os.path.join(self.mem, "INDEX.md"), "a") as fh:
            fh.write("- [deploy-notes](deploy-notes.md) " + "x" * 120 + "\n")
        self.assertFails("chars over 120")

    def test_too_many_index_lines(self):
        with open(os.path.join(self.mem, "INDEX.md"), "a") as fh:
            fh.write("\n" * 80)
        self.assertFails("lines over 80")

    def test_too_many_always_entries(self):
        lines = ["## Always", ""]
        for idx in range(16):
            slug = "rule-%d" % idx
            lines.append("- [%s](%s.md) hook" % (slug, slug))
            write(os.path.join(self.mem, slug + ".md"), entry(slug))
        lines += ["", "## On demand", "", "- [deploy-notes](deploy-notes.md) x",
                  "- [tests-first](tests-first.md) x"]
        write(os.path.join(self.mem, "INDEX.md"), "\n".join(lines) + "\n")
        write(os.path.join(self.mem, "tests-first.md"), entry("tests-first", load="on-demand"))
        self.assertFails("16 always entries over 15")

    def test_bad_index_line(self):
        with open(os.path.join(self.mem, "INDEX.md"), "a") as fh:
            fh.write("- see deploy notes\n")
        self.assertFails("not `- [SLUG](SLUG.md) HOOK`")

    def test_name_must_be_slug(self):
        write(os.path.join(self.mem, "tests-first.md"), entry("other"))
        self.assertFails("name must be tests-first")

    def test_bad_type_and_missing_supersedes(self):
        write(os.path.join(self.mem, "tests-first.md"),
              "---\nname: tests-first\ndescription: d\ntype: opinion\nload: always\nstatus: active\n---\nx\n")
        proc = self.lint()
        self.assertExit(proc, 1)
        self.assertIn("type must be", proc.stdout)
        self.assertIn("no supersedes key", proc.stdout)

    def test_load_must_match_section(self):
        write(os.path.join(self.mem, "tests-first.md"), entry("tests-first", load="on-demand"))
        self.assertFails("listed under the other section")

    def test_orphan_active_entry(self):
        write(os.path.join(self.mem, "orphan.md"), entry("orphan"))
        self.assertFails("orphan.md: active but not in INDEX.md")

    def test_retired_entry_must_leave_the_index(self):
        write(os.path.join(self.mem, "deploy-notes.md"), entry("deploy-notes", load="on-demand", status="retired"))
        self.assertFails("retired but still in INDEX.md")

    def test_missing_entry_file(self):
        os.remove(os.path.join(self.mem, "deploy-notes.md"))
        self.assertFails("deploy-notes.md does not exist")

    def test_supersedes_needs_retired_target(self):
        write(os.path.join(self.mem, "tests-first.md"), entry("tests-first", supersedes="deploy-notes"))
        self.assertFails("supersedes deploy-notes, which is not retired")

    def test_volatile_state_refused(self):
        write(os.path.join(self.mem, "tests-first.md"),
              entry("tests-first", body="Currently waiting for CI on the PR.\n"))
        self.assertFails("belongs in STATE.md")


if __name__ == "__main__":
    unittest.main()
