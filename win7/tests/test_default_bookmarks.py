"""Regression (1.4.23): new default bookmarks (K9AY, Beverages) and the one-time
update of a bookmarks file saved by 1.4.22 or older."""
import ast
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "rrxp_gui.py").read_text(encoding="utf-8-sig")
NAMES = {"DEFAULT_BOOKMARKS", "RETIRED_DEFAULT_BOOKMARKS", "LEGACY_DEFAULT_BOOKMARK_URLS",
         "_bookmark_url_key", "migrate_bookmarks"}


def _load():
    tree = ast.parse(SRC)
    body = [n for n in tree.body
            if (isinstance(n, ast.FunctionDef) and n.name in NAMES)
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in NAMES for t in n.targets))]
    ns = {}
    exec(compile(ast.Module(body=body, type_ignores=[]), "rrxp_gui.py", "exec"), ns)
    return ns


B = _load()
OLD = [
    {"name": "RRXP receiver", "url": "http://bev.rrxp.be:2305/", "inject": False},
    {"name": "Web-888 OO7P", "url": "https://web888.oo7p.be/", "inject": True},
    {"name": "Web-888 local", "url": "http://localhost:8073", "inject": True},
    {"name": "WebSDR Twente", "url": "http://websdr.ewi.utwente.nl:8901/", "inject": True},
]


def names(items):
    return [b["name"] for b in items]


class DefaultBookmarkTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(names(B["DEFAULT_BOOKMARKS"]), ["K9AY", "Beverages", "WebSDR Twente"])
        rrxp = [b for b in B["DEFAULT_BOOKMARKS"] if "rrxp.be" in b["url"]]
        self.assertTrue(rrxp and all(b["inject"] is False for b in rrxp))

    def test_old_file_updated_once(self):
        mig = B["migrate_bookmarks"]
        mine = {"name": "My Kiwi", "url": "http://kiwi.example:8073", "inject": True}
        items, seen, changed = mig(OLD + [mine], None)
        self.assertTrue(changed)
        self.assertEqual(names(items), ["K9AY", "Beverages", "WebSDR Twente", "My Kiwi"])
        # second load: nothing to do
        items2, seen2, changed2 = mig(items, seen)
        self.assertFalse(changed2)
        self.assertEqual(items2, items)
        # user deletes K9AY and re-adds the old RRXP receiver: stays that way
        edited = [b for b in items if b["name"] != "K9AY"] + [OLD[0]]
        items3, _, changed3 = mig(edited, seen)
        self.assertFalse(changed3)
        self.assertEqual(items3, edited)

    def test_renamed_retired_bookmark_kept(self):
        mine = dict(OLD[1], name="OO7P Kiwi")
        items, _, _ = B["migrate_bookmarks"]([mine], None)
        self.assertIn("OO7P Kiwi", names(items))

    def test_no_duplicates(self):
        have = [{"name": "k9ay", "url": "https://K9AY.rrxp.be/", "inject": False}]
        items, _, _ = B["migrate_bookmarks"](have, None)
        self.assertEqual(names(items), ["Beverages", "k9ay"])


if __name__ == "__main__":
    unittest.main()
