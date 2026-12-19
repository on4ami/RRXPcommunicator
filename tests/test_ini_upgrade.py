"""rrxp_ini_upgrade: missing settings added, user settings never changed (1.4.29)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rrxp_ini_upgrade import upgrade_ini_file, upgrade_ini_text  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = (ROOT / "rrxp_communicator.default.ini").read_text(encoding="utf-8-sig")
NEED = ["http://bev.rrxp.be:2305", "https://k9ay.rrxp.be", "https://beverages.rrxp.be"]


def values(text):
    import configparser
    cfg = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
    cfg.read_string(text)
    return cfg


class IniUpgradeTest(unittest.TestCase):
    def test_default_is_already_complete(self):
        new, changes = upgrade_ini_text(DEFAULT, DEFAULT)
        self.assertEqual(changes, [])
        self.assertEqual(new, DEFAULT)

    def test_old_ini_keeps_values_and_gets_missing_parts(self):
        old = ("[rig]\r\nbackend = hrdip\r\n# mine\r\nrig = 2\r\n\r\n"
               "[wsrigctl]\r\nport = 4999\r\nallowed_origins = http://bev.rrxp.be:2305 https://my.site\r\n")
        new, changes = upgrade_ini_text(old, DEFAULT)
        cfg = values(new)
        self.assertEqual(cfg["rig"]["backend"], "hrdip")
        self.assertEqual(cfg["rig"]["rig"], "2")
        self.assertEqual(cfg["wsrigctl"]["port"], "4999")
        origins = cfg["wsrigctl"]["allowed_origins"].split()
        self.assertEqual(origins[:2], ["http://bev.rrxp.be:2305", "https://my.site"])
        for o in NEED:
            self.assertIn(o, origins)
        self.assertEqual(origins.count("http://bev.rrxp.be:2305"), 1)
        for sec in values(DEFAULT).sections():          # every default section and key exists now
            self.assertTrue(cfg.has_section(sec), sec)
            for key in values(DEFAULT)[sec]:
                self.assertIn(key, cfg[sec], f"[{sec}] {key}")
        self.assertIn("# mine", new)
        self.assertNotIn("\n", new.replace("\r\n", ""))  # CRLF kept
        self.assertTrue(changes)
        again, more = upgrade_ini_text(new, DEFAULT)      # idempotent
        self.assertEqual(more, [])
        self.assertEqual(again, new)

    def test_missing_origins_key_and_trailing_slash(self):
        old = "[wsrigctl]\nenabled = no\n\n[winkeyer]\nallowed_origins = https://x.example\n"
        cfg = values(upgrade_ini_text(old, DEFAULT)[0])
        self.assertEqual(cfg["wsrigctl"]["enabled"], "no")
        got = [t.rstrip("/") for t in cfg["wsrigctl"]["allowed_origins"].replace(",", " ").split()]
        for o in NEED:
            self.assertIn(o, got)
        self.assertEqual(cfg["winkeyer"]["allowed_origins"], "https://x.example")
        old = "[wsrigctl]\nallowed_origins = https://k9ay.rrxp.be/, http://bev.rrxp.be:2305  # mine\n"
        new, changes = upgrade_ini_text(old, "")
        self.assertIn("allowed_origins = https://k9ay.rrxp.be/ http://bev.rrxp.be:2305 "
                      "https://beverages.rrxp.be # mine", new)
        self.assertEqual(changes, ["[wsrigctl] allowed_origins: added https://beverages.rrxp.be"])

    def test_legacy_forms_are_respected(self):
        old = "[hrd]\nport = COM3\n\n[gui]\nauto_start = no\n"
        cfg = values(upgrade_ini_text(old, DEFAULT)[0])
        self.assertFalse(cfg.has_section("rig"))
        self.assertNotIn("autostart", cfg["gui"])
        self.assertEqual(cfg["gui"]["auto_start"], "no")

    def test_file_backup_and_bom(self):
        with tempfile.TemporaryDirectory() as d:
            ini = Path(d) / "rrxp_communicator.ini"
            default = Path(d) / "rrxp_communicator.default.ini"
            default.write_text(DEFAULT, encoding="utf-8")
            old = b"\xef\xbb\xbf[rig]\nbackend = omnirig\n"
            ini.write_bytes(old)
            self.assertTrue(upgrade_ini_file(ini, default, "1.4.29"))
            self.assertEqual((Path(d) / "rrxp_communicator.ini.before-1.4.29").read_bytes(), old)
            self.assertTrue(ini.read_bytes().startswith(b"\xef\xbb\xbf[rig]\nbackend = omnirig\n"))
            self.assertEqual(upgrade_ini_file(ini, default, "1.4.29"), [])
            missing = Path(d) / "none.ini"
            self.assertEqual(upgrade_ini_file(missing, default), [])
            self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
