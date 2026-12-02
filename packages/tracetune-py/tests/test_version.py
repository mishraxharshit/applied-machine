import re
import unittest
from pathlib import Path

import tracetune

ROOT = Path(__file__).resolve().parents[3]


class VersionTests(unittest.TestCase):
    def test_version_looks_like_a_release_number(self):
        self.assertRegex(tracetune.__version__, r"^\d+\.\d+\.\d+$")

    def test_changelog_top_release_matches_the_version(self):
        changelog = ROOT / "CHANGELOG.md"
        if not changelog.exists():
            self.skipTest("CHANGELOG.md is not part of this checkout")
        m = re.search(r"^## \[(\d+\.\d+\.\d+)\]", changelog.read_text(encoding="utf-8"), re.M)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), tracetune.__version__)


if __name__ == "__main__":
    unittest.main()
