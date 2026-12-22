"""[rig] iaru_bandplan (1.4.31): requests outside the IARU bands never reach the rig."""
from __future__ import annotations

import importlib.util
import json
import sys
import threading
import types
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for _name, _attr in (("tmate2_display_driver", "TMate2Display"), ("serial", "Serial")):
    if _name not in sys.modules:            # optional hardware packages
        _m = types.ModuleType(_name)
        setattr(_m, _attr, object)
        sys.modules[_name] = _m


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


N1MM = ("<RadioInfo><RadioNr>1</RadioNr><FocusRadioNr>1</FocusRadioNr><ActiveRadioNr>1</ActiveRadioNr>"
        "<Freq>{}</Freq><TXFreq>{}</TXFreq><Mode>{}</Mode></RadioInfo>")


class Cases:
    def setUp(self):
        self.r = r = self.mod
        r.IARU_REGION, r.MODE_WRITABLE, r.ACCEPT_CLIENT_MODE, r.ACTIVE_VFO = 1, True, True, "A"
        r.CW_OFFSET_EN, r.IARU_MARGIN_HZ = False, 50_000
        r._bandplan_ignoring.clear()
        r.set_state(freq_khz=7066.0, freq_b_khz=7080.0, mode="lsb")
        self.drain()

    def drain(self):
        out = []
        while not self.r._commands.empty():
            c = self.r._commands.get_nowait()
            out.append((c["action"], c.get("hz", c.get("mode"))))
        return out

    def test_band_limits(self):
        ok = self.r.in_iaru_band
        for region, khz, want in ((1, 1809.9, False), (1, 1810, True), (1, 3800, True), (1, 3800.1, False),
                                  (1, 5357, True), (1, 7200, True), (1, 7200.1, False), (1, 10000, False),
                                  (1, 14350, True), (1, 145500, True), (1, 147000, False),
                                  (2, 7250, True), (2, 3950, True), (3, 3850, True), (3, 3950, False),
                                  (3, 7250, False), ("all", 7300, True), ("all", 7300.1, False),
                                  ("all", 4000, True), ("all", 1800, True), ("all", 70200, True),
                                  ("all", 6000, False)):
            self.assertEqual(ok(int(khz * 1000), region), want, (region, khz))

    def test_margin_on_band_edges(self):
        for margin, khz, want in ((50_000, 6950, True), (50_000, 6949.9, False), (50_000, 7250, True),
                                  (50_000, 7250.1, False), (0, 7200.1, False), (0, 7000, True)):
            self.r.IARU_MARGIN_HZ = margin
            self.assertEqual(not self.r.bandplan_ignores(int(khz * 1000), "http"), want, (margin, khz))

    def test_margin_values(self):
        p = self.r.parse_iaru_margin
        self.assertEqual([p(v) for v in ("50", "0", "", "12,5", "10.0")], [50_000, 0, 50_000, 12_500, 10_000])
        for bad in ("abc", "-5", "nan"):
            with self.assertLogs("rrxp", "WARNING"):
                self.assertEqual(p(bad), 50_000)

    def test_region_values(self):
        p = self.r.parse_iaru_region
        self.assertEqual([p(v) for v in ("off", "", None, "no", "1", " 2 ", "3", "ALL")],
                         [0, 0, 0, 0, 1, 2, 3, "all"])
        with self.assertLogs("rrxp", "WARNING"):
            self.assertEqual(p("9"), 0)

    def test_off_changes_nothing(self):
        self.r.IARU_REGION = 0
        self.assertTrue(self.r.request_active_freq(6_000_000, "http"))
        self.assertEqual(self.drain(), [("active_freq", 6_000_000)])

    def test_both_vfos(self):
        self.assertIsNone(self.r.request_active_freq(6_000_000, "http"))
        self.assertIsNone(self.r.request_opposite_freq(6_000_000, "http2"))
        self.assertEqual(self.drain(), [])
        st = self.r.get_state()
        self.assertEqual((st["freq_khz"], st["freq_b_khz"]), (7066.0, 7080.0))
        self.assertTrue(self.r.request_active_freq(7_100_000, "http"))

    def test_all_regions_with_margin_and_log(self):
        self.r.IARU_REGION = "all"
        self.assertTrue(self.r.request_active_freq(7_350_000, "http"))
        with self.assertLogs("rrxp", "INFO") as cm:
            self.assertIsNone(self.r.request_active_freq(7_350_100, "http"))
        self.assertIn("all IARU regions", cm.output[0])

    def test_legacy_cluster_scale_is_normalized_first(self):
        self.assertTrue(self.r.request_active_freq(70_740_000_000, "ws-cat-1"))
        self.assertEqual(self.drain(), [("active_freq", 7_074_000)])

    def test_rigctl_mode_of_ignored_frequency(self):
        c = self.r.Rigctl(False, "ws-cat-1")
        self.assertEqual(c.execute("F 6000000"), "RPRT 0\n")
        c.execute("M AM 0")
        self.assertEqual(self.drain(), [])
        c.execute("F 14200000")            # accepted: the mode counts again
        c.execute("M USB 0")
        self.assertEqual(self.drain(), [("active_freq", 14_200_000), ("set_mode", "usb")])

    def test_mode_button_works_with_rig_outside_the_bands(self):
        # the operator turned the rig itself to a broadcast station
        self.r.set_state(freq_khz=6000.0)
        c = self.r.Rigctl(False, "ws-cat-1")
        c.execute("F 6000000")             # echo of the rig
        c.execute("M AM 0")
        self.assertEqual(self.drain(), [("set_mode", "am")])

    def test_logged_once_per_excursion(self):
        with self.assertLogs("rrxp", "INFO") as cm:
            for hz in (6_000_000, 6_001_000, 7_100_000, 6_002_000):
                self.r.request_active_freq(hz, "http")
        self.assertEqual(len([x for x in cm.output if "ignored" in x]), 2)

    def test_dials_are_not_limited(self):
        self.r.rc28_tune(200_000)
        self.assertEqual(self.drain(), [("active_freq", 7_266_000)])

    def test_n1mm(self):
        sec = {"radio_nr": "0"}
        import configparser
        cfg = configparser.ConfigParser()
        cfg["n1mm"] = sec
        s = self.r.N1MMUdpService(cfg["n1mm"], threading.Event())
        s.handle_packet(N1MM.format(600000, 600000, "AM").encode())
        self.assertEqual(self.drain(), [])
        self.assertEqual(self.r.get_state()["mode"], "lsb")
        s.handle_packet(N1MM.format(1420000, 1420000, "USB").encode())
        self.assertEqual(self.drain(), [("active_freq", 14_200_000), ("set_mode", "usb")])

    def test_http(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), self.r._Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def post(path, d):
                q = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}",
                                           data=json.dumps(d).encode())
                with urllib.request.urlopen(q, timeout=5) as a:
                    return json.loads(a.read())
            self.assertEqual(post("/set", {"freq_khz": 6000, "mode": "am"})["ignored"], "outside_bandplan")
            self.assertEqual(post("/set2", {"freq_khz": 6000})["ignored"], "outside_bandplan")
            self.assertEqual(self.drain(), [])
            self.assertNotIn("ignored", post("/set", {"freq_khz": 14200, "mode": "usb"}))
            self.assertEqual(self.drain(), [("active_freq", 14_200_000), ("set_mode", "usb")])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_setting_present(self):
        base = Path(self.r.__file__).parent
        for n in ("rrxp_communicator.default.ini", "rrxp_communicator.example.ini"):
            self.assertIn("\niaru_bandplan = off\n", (base / n).read_text(encoding="utf-8-sig"))
            self.assertIn("\niaru_margin_khz = 50\n", (base / n).read_text(encoding="utf-8-sig"))
        self.assertIn("'iaru_bandplan'", (base / "rrxp_gui.html").read_text(encoding="utf-8-sig"))


class MainEdition(Cases, unittest.TestCase):
    mod = _load(ROOT / "rrxp_communicator.py", "_bp_main")


class Win7Edition(Cases, unittest.TestCase):
    mod = _load(ROOT / "win7" / "rrxp_communicator.py", "_bp_win7")


if __name__ == "__main__":
    unittest.main()
