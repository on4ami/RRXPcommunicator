"""DX-cluster spot mode guess (1.4.30): an 80 m FT8 spot must not be labelled CW."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod          # dataclass(slots=True) looks the module up
    spec.loader.exec_module(mod)
    return mod


class GuessModeTest(unittest.TestCase):
    EDITIONS = (ROOT / "dxcluster_client.py", ROOT / "win7" / "dxcluster_client.py")

    def check(self, mod):
        g = mod.guess_mode
        # FT8 / FT4 calling frequencies without a mode in the comment
        self.assertEqual(g(3573.0, "", "80"), "DIG")
        self.assertEqual(g(3574.7, "", "80"), "DIG")
        self.assertEqual(g(3575.5, "", "80"), "DIG")
        self.assertEqual(g(1840.5, "", "160"), "DIG")
        self.assertEqual(g(7074.0, "", "40"), "DIG")
        self.assertEqual(g(7048.0, "", "40"), "DIG")
        # narrow-band digital segment 3570-3600
        self.assertEqual(g(3590.0, "", "80"), "DIG")
        # CW segments stay CW
        self.assertEqual(g(3511.5, "", "80"), "CW")
        self.assertEqual(g(3569.9, "", "80"), "CW")
        self.assertEqual(g(1813.0, "", "160"), "CW")
        self.assertEqual(g(7023.0, "", "40"), "CW")
        # phone
        self.assertEqual(g(3700.0, "", "80"), "LSB")
        self.assertEqual(g(7155.0, "", "40"), "LSB")
        self.assertEqual(g(14235.0, "", "20"), "USB")
        # a mode in the comment always wins
        self.assertEqual(g(3573.0, "CW", "80"), "CW")
        self.assertEqual(g(3520.0, "FT8 -12dB", "80"), "DIG")

    def test_both_editions(self):
        for i, path in enumerate(self.EDITIONS):
            with self.subTest(edition=path.parent.name):
                self.check(_load(path, f"dxc_edition_{i}"))

    def test_parsed_80m_ft8_spot(self):
        mod = _load(self.EDITIONS[0], "dxc_parse")
        spot = mod.parse_dx_spot("DX de W5THT:      3573.0  VP2MAA       -10 dB             0912Z")
        self.assertIsNotNone(spot)
        self.assertEqual(spot.Mode, "DIG")


if __name__ == "__main__":
    unittest.main()
