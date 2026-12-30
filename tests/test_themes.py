#!/usr/bin/env python3
"""GUI themes: classic, and dark / light as in RRXPv2 (1.4.41)."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rrxp_gui as gui  # noqa: E402

PAGES = [p for p in (ROOT / "rrxp_gui.html", ROOT / "win7" / "rrxp_gui.html") if p.exists()]


class ThemeTests(unittest.TestCase):
    def test_setting(self):
        for val, want in ((None, "classic"), ("", "classic"), ("Dark", "dark"), (" light ", "light"),
                          ('"><script>', "classic")):
            self.assertEqual(gui.gui_theme({"theme": val}), want)

    def test_page_starts_in_its_theme(self):
        for p in PAGES:
            ui = p.read_text(encoding="utf-8")
            self.assertEqual(gui.themed_ui(ui, "classic"), ui)
            for t in ("dark", "light"):
                self.assertIn(f'<html lang="en" data-theme="{t}">', gui.themed_ui(ui, t))

    def test_set_theme_is_saved(self):
        old = gui.INI_PATH
        with tempfile.TemporaryDirectory() as d:
            gui.INI_PATH = Path(d) / "rrxp_communicator.ini"
            try:
                gui.INI_PATH.write_text("[gui]\n# mine\ntx_vfo = auto\n", encoding="utf-8")
                api = gui.Api()
                self.assertEqual(api.info()["theme"], "classic")
                self.assertTrue(api.set_theme("dark")["ok"])
                self.assertEqual(api.info()["theme"], "dark")
                self.assertIn("# mine", gui.INI_PATH.read_text(encoding="utf-8"))
                r = api.set_theme("pink")
                self.assertFalse(r["ok"])
                self.assertEqual(r["theme"], "dark")
            finally:
                gui.INI_PATH = old

    def test_colours_as_in_rrxpv2(self):
        want = {"dark": ("--page:#111;", "--panel:#1b1b1b;", "--line:#333;", "--ctl:#2a2a2a;", "--greenb:#4caf50;"),
                "light": ("--page:#eef0f3;", "--panel:#fff;", "--line:#d5d9df;", "--ctlb:#b4bac3;", "--link:#0b5cad;")}
        for p in PAGES:
            css = p.read_text(encoding="utf-8-sig")
            for t, colours in want.items():
                block = re.search(r":root\[data-theme=%s\]\{(.*?)\}" % t, css, re.S).group(1)
                for c in colours:
                    self.assertIn(c, block)


if __name__ == "__main__":
    unittest.main()
