"""OmniRig rig files: a stray CAT answer must never be read as the VFO frequency (0.103 MHz)."""
import configparser
import unittest
from pathlib import Path

RIG_DIR = Path(__file__).resolve().parent.parent / "omnirig"


def load(path):
    ini = configparser.ConfigParser(delimiters=("=",), comment_prefixes=(";",), interpolation=None)
    ini.read(path, encoding="ascii")
    return ini


def read_value(section, reply):
    """What OmniRig (RigObj.pas) stores for a reply: Validate mask first, then Value1."""
    mask = section.get("Validate", "").strip("()")
    if mask and (len(mask) != len(reply) or any(m not in (".", r) for m, r in zip(mask, reply))):
        return None
    start, length = (int(x) for x in section["Value1"].split("|")[:2])
    text = reply[start:start + length]
    return int(text) if len(text) == length and text.isdigit() else None


class RigFileTests(unittest.TestCase):
    def test_tx_answers(self):
        for path in sorted(RIG_DIR.glob("*.ini")):
            with self.subTest(file=path.name):
                flags = [v for k, v in load(path)["STATUS6"].items() if k.startswith("flag")]
                self.assertEqual(sorted(flags), ["(..0.)|pmRX", "(..1.)|pmTX", "(..2.)|pmTX"])

    def test_vfo_answers(self):
        files = sorted(RIG_DIR.glob("*.ini"))
        self.assertTrue(files)
        for path in files:
            ini = load(path)
            for name, cmd in (("STATUS2", "FA"), ("STATUS3", "FB")):
                with self.subTest(file=path.name, command=cmd):
                    sec = ini[name]
                    self.assertEqual(sec["Command"], f"({cmd};)")
                    self.assertEqual(read_value(sec, f"{cmd}03573000;"), 3573000)
                    # IF; answer: memory channel 001 + 03573000 -> was 00103573 = 0.103 MHz
                    self.assertIsNone(read_value(sec, "IF00103573000+000000C00000;"))
                    self.assertIsNone(read_value(sec, "RM08032;"))


if __name__ == "__main__":
    unittest.main()
