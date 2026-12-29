"""Regression (1.4.20): Ctrl +/-/0 zoom in the built-in browser windows."""
import ast
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "rrxp_gui.py").read_text(encoding="utf-8-sig")
NAMES = {"ZOOM_LEVELS", "_ZOOM_IN_KEYS", "_ZOOM_OUT_KEYS", "_ZOOM_RESET_KEYS",
         "valid_zoom", "next_zoom", "zoom_key_direction",
         "ZOOM_WHEEL_NODE", "ZOOM_WHEEL_JS", "zoom_message_direction"}


def _load():
    tree = ast.parse(SRC)
    body = [n for n in tree.body
            if (isinstance(n, ast.FunctionDef) and n.name in NAMES)
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in NAMES for t in n.targets))]
    ns = {"json": __import__("json")}
    exec(compile(ast.Module(body=body, type_ignores=[]), "rrxp_gui.py", "exec"), ns)
    return ns


Z = _load()


class BrowserZoomTests(unittest.TestCase):
    def test_keys(self):
        d = Z["zoom_key_direction"]
        self.assertEqual(d(187, True), 1)      # Ctrl + (= / + key)
        self.assertEqual(d(107, True), 1)      # Ctrl numpad +
        self.assertEqual(d(189, True), -1)     # Ctrl -
        self.assertEqual(d(109, True), -1)     # Ctrl numpad -
        self.assertEqual(d(48, True), 0)       # Ctrl 0
        self.assertEqual(d(96, True), 0)       # Ctrl numpad 0
        self.assertIsNone(d(187, False))       # no Ctrl
        self.assertIsNone(d(187, True, True))  # AltGr
        self.assertIsNone(d(70, True))         # Ctrl F

    def test_steps(self):
        n = Z["next_zoom"]
        self.assertEqual(n(1.0, 1), 1.1)
        self.assertEqual(n(1.0, -1), 0.9)
        self.assertEqual(n(1.17, 1), 1.25)     # from a Ctrl+wheel value
        self.assertEqual(n(1.17, -1), 1.1)
        self.assertEqual(n(5.0, 1), 5.0)
        self.assertEqual(n(0.25, -1), 0.25)
        self.assertEqual(n(2.0, 0), 1.0)

    def test_saved_value(self):
        v = Z["valid_zoom"]
        self.assertEqual(v(None), 1.0)
        self.assertEqual(v("x"), 1.0)
        self.assertEqual(v(float("nan")), 1.0)
        self.assertEqual(v(9), 5.0)
        self.assertEqual(v(1.25), 1.25)

    def test_wheel_messages(self):
        import json
        d = Z["zoom_message_direction"]
        node = Z["ZOOM_WHEEL_NODE"]

        def msg(n):
            return json.dumps(["pywebviewEventHandler",
                               json.dumps({"event": {"type": "rrxp-zoom"}, "nodeId": n}), "0"])
        self.assertEqual(d(msg(node + "in")), 1)
        self.assertEqual(d(msg(node + "out")), -1)
        self.assertIsNone(d(msg("someNode")))
        self.assertIsNone(d('"FilesDropped"'))
        self.assertIsNone(d("not json"))
        self.assertIsNone(d(json.dumps(["other", "{}", "0"])))

    def test_wheel_script_needs_ctrl_and_shift(self):
        js = Z["ZOOM_WHEEL_JS"]
        self.assertIn("!e.ctrlKey || !e.shiftKey || e.altKey", js)
        self.assertIn(Z["ZOOM_WHEEL_NODE"], js)
        self.assertNotIn("%NODE%", js)

    def test_wired_into_browser_windows(self):
        self.assertIn("zoom_key=self._browser_zoom_key(url)", SRC)
        self.assertIn("control.ZoomFactorChanged += on_zoom", SRC)
        self.assertIn("core.Settings.IsZoomControlEnabled = False", SRC)
        self.assertIn("core.AddScriptToExecuteOnDocumentCreatedAsync(ZOOM_WHEEL_JS)", SRC)


if __name__ == "__main__":
    unittest.main()
