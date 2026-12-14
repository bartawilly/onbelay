import hashlib
import os
import unittest

from _support import TempCase, write

# Assembled so this file never holds the new name itself (rename refuses a tree that does).
NEW = "zz" + "-kit"
NEW_UPPER = "ZZ" + "_KIT"


def snapshot(root):
    out = {}
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            path = os.path.join(base, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, root)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def grep(root, needle):
    hits = []
    for rel in snapshot(root):
        if needle in rel:
            hits.append(rel)
            continue
        with open(os.path.join(root, rel), "rb") as fh:
            if needle.encode() in fh.read():
                hits.append(rel)
    return hits


class Rename(TempCase):
    def setUp(self):
        super().setUp()
        self.kit = self.kit_copy()

    def rename(self, *args):
        return self.script("rename.py", *args, "--root", self.kit)

    def test_round_trip_is_byte_identical(self):
        before = snapshot(self.kit)
        self.assertExit(self.rename(NEW), 0)
        self.assertEqual(grep(self.kit, "onbelay"), [])
        self.assertEqual(grep(self.kit, "ONBELAY"), [])
        self.assertIn("kit.json", grep(self.kit, NEW))
        self.assertTrue(grep(self.kit, NEW_UPPER))
        self.assertExit(self.rename("onbelay"), 0)
        self.assertEqual(snapshot(self.kit), before)

    def test_renamed_kit_still_validates(self):
        self.assertExit(self.rename(NEW), 0)
        self.assertExit(self.script("validate.py", "kit", self.kit), 0)

    def test_dry_run_writes_nothing(self):
        before = snapshot(self.kit)
        proc = self.rename(NEW, "--dry-run")
        self.assertExit(proc, 0)
        self.assertIn("would edit kit.json", proc.stdout)
        self.assertEqual(snapshot(self.kit), before)

    def test_refuses_when_new_name_is_present(self):
        write(os.path.join(self.kit, "docs", "note.md"), "see %s\n" % NEW)
        before = snapshot(self.kit)
        proc = self.rename(NEW)
        self.assertExit(proc, 1)
        self.assertIn("docs/note.md", proc.stdout)
        self.assertEqual(snapshot(self.kit), before)

    def test_bad_name_is_usage(self):
        self.assertExit(self.rename("Bad_Name"), 2)


if __name__ == "__main__":
    unittest.main()
