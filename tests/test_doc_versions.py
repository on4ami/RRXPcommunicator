"""The documentation names the current version: Patrick wants every
document to show the right version number. Bump these together with
rrxp_version.py (win7/rrxp_version.py for README_WIN7.txt)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def version(path: Path) -> str:
    return re.search(r'__version__\s*=\s*"([^"]+)"', path.read_text(encoding="utf-8-sig")).group(1)


def first_line(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").splitlines()[0]


class DocVersionTests(unittest.TestCase):
    def test_main_docs(self):
        v = version(ROOT / "rrxp_version.py")
        for name in ("README.txt", "README_GUI.txt", "PACKAGE_CONTENTS.txt", "README.md"):
            with self.subTest(doc=name):
                self.assertRegex(first_line(ROOT / name), r"(?<![\d.])" + re.escape(v) + r"(?![\d.])",
                                 f"{name} line 1 must name version {v}")

    def test_win7_readme(self):
        p = ROOT / "win7" / "README_WIN7.txt"
        if not p.exists():
            self.skipTest("no win7 folder")
        v = version(ROOT / "win7" / "rrxp_version.py")
        self.assertIn(v, first_line(p))
        self.assertIn(f"Windows 7-editie {v})", (ROOT / "README.md").read_text(encoding="utf-8-sig"),
                      f"README.md must name Windows 7 edition {v}")

    def test_win7_build_ships_current_release_notes(self):
        # 1.4.29-win7.1 shipped RELEASE_NOTES_1.4.21.md: the name must follow the version
        p = ROOT / "win7" / "build_win7.ps1"
        if not p.exists():
            self.skipTest("no win7 folder")
        self.assertNotRegex(p.read_text(encoding="utf-8-sig"), r"RELEASE_NOTES_\d",
                            "build_win7.ps1 must take RELEASE_NOTES_<main version>.md, not a fixed one")

    def test_doc_generators_follow_rrxp_version(self):
        for name in ("guide.js", "whatis.js"):
            with self.subTest(gen=name):
                self.assertIn("rrxp_version.py", (ROOT / "docs_gen" / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
