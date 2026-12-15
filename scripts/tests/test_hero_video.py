"""The README's film is a GitHub upload, so a re-render must come with a re-upload."""
import hashlib
import json
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
RECORD = os.path.join(ROOT, "assets", "video", "uploaded.json")
MP4 = os.path.join(ROOT, "assets", "hero.mp4")
README = os.path.join(ROOT, "README.md")


class HeroVideoUpload(unittest.TestCase):
    def setUp(self):
        with open(RECORD, encoding="utf-8") as fh:
            self.record = json.load(fh)

    def test_uploaded_copy_matches_the_committed_film(self):
        with open(MP4, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(
            digest, self.record["sha256"],
            "assets/hero.mp4 changed since it was uploaded: re-upload it and update "
            "assets/video/uploaded.json and the README's hero-video block")

    def test_readme_plays_the_recorded_upload(self):
        with open(README, encoding="utf-8") as fh:
            text = fh.read()
        start = text.index("<!-- hero-video:begin -->")
        end = text.index("<!-- hero-video:end -->")
        self.assertIn(self.record["url"], text[start:end])


if __name__ == "__main__":
    unittest.main()
