"""Regression (1.4.22): Ctrl+F5 / Ctrl+Shift+R hard refresh in the built-in browser windows."""
import ast
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "rrxp_gui.py").read_text(encoding="utf-8-sig")
NAMES = {"_HARD_RELOAD_F5", "_HARD_RELOAD_R", "hard_reload_key", "zoom_key_direction",
         "_ZOOM_IN_KEYS", "_ZOOM_OUT_KEYS", "_ZOOM_RESET_KEYS"}


def _load():
    tree = ast.parse(SRC)
    body = [n for n in tree.body
            if (isinstance(n, ast.FunctionDef) and n.name in NAMES)
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in NAMES for t in n.targets))]
    ns = {}
    exec(compile(ast.Module(body=body, type_ignores=[]), "rrxp_gui.py", "exec"), ns)
    return ns


H = _load()


class HardReloadTests(unittest.TestCase):
    def test_keys(self):
        k = H["hard_reload_key"]
        self.assertTrue(k(116, True))                     # Ctrl+F5
        self.assertTrue(k(116, True, shift=True))         # Ctrl+Shift+F5
        self.assertTrue(k(82, True, shift=True))          # Ctrl+Shift+R

    def test_page_keeps_its_keys(self):
        k = H["hard_reload_key"]
        self.assertFalse(k(116, False))                   # plain F5 -> page (contest F-keys)
        self.assertFalse(k(116, False, shift=True))       # Shift+F5
        self.assertFalse(k(82, True))                     # Ctrl+R alone
        self.assertFalse(k(82, False, shift=True))        # Shift+R = capital R
        self.assertFalse(k(82, True, shift=True, alt=True))   # AltGr combos
        self.assertFalse(k(116, True, alt=True))

    def test_no_clash_with_zoom(self):
        d = H["zoom_key_direction"]
        self.assertIsNone(d(116, True))
        self.assertIsNone(d(82, True))

    def test_wired(self):
        self.assertIn("hard_reload_key(int(e.KeyCode)", SRC)
        self.assertIn('"Page.reload", \'{"ignoreCache":true}\'', SRC)
        self.assertIn("def hard_reload_browsers(self)", SRC)
        html = (Path(__file__).resolve().parent.parent / "rrxp_gui.html").read_text(encoding="utf-8-sig")
        self.assertIn("API.hard_reload_browsers()", html)


if __name__ == "__main__":
    unittest.main()
