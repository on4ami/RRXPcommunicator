"""Regression (1.4.8): pywebview must only see the Api methods, never its data
attributes such as main_window (walking the .NET form hung the GUI)."""
import ast
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "rrxp_gui.py").read_text(encoding="utf-8-sig")


def _load_dir():
    tree = ast.parse(SRC)
    api = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Api")
    fn = next(n for n in api.body if isinstance(n, ast.FunctionDef) and n.name == "__dir__")
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "rrxp_gui.py", "exec"), ns)
    return ns["__dir__"]


class ApiBridgeTests(unittest.TestCase):
    def test_dir_lists_only_public_methods(self):
        class Fake:
            __dir__ = _load_dir()

            def __init__(self):
                self.main_window = object()
                self.engine = object()
                self._private = 1

            def status(self):
                return {}

            def _helper(self):
                return None

        names = dir(Fake())
        self.assertIn("status", names)
        for hidden in ("main_window", "engine", "_private", "_helper"):
            self.assertNotIn(hidden, names)


if __name__ == "__main__":
    unittest.main()
