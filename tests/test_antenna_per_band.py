"""[rig] antenna_per_band (1.4.38): Yaesu antenna input per band through OmniRig (AN command)."""
from __future__ import annotations

import importlib.util
import json
import sys
import threading
import types
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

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


RIGS = (("p4", False), ("p4", True), ("long", False), ("long", True), ("short", False))


class FakeRig:
    """FTDX-9000 behind OmniRig: remembers the antenna of each VFO and answers AN; and TX;."""

    def __init__(self, backend, rig_type="FTDX-9000V6_safe"):
        self.b, self.RigType = backend, rig_type
        self.sent, self.ant, self.tx, self.deaf = [], {"0": "2", "1": "2"}, "0", False
        self.rx, self.mute = {"0": False, "1": False}, False
        # answer format, and whether AN05 toggles (the main antenna then leaves the RX antenna alone)
        self.fmt, self.toggle = "p4", False

    def SendCustomCommand(self, cmd, length, end):
        self.sent.append(cmd)
        if cmd == "TX;":
            self.b._on_custom_reply(1, cmd, f"TX{self.tx};")
        elif cmd.startswith("AN") and len(cmd) == 5 and not self.deaf:
            if cmd[3] == "5":
                self.rx[cmd[2]] = not self.rx[cmd[2]] if self.toggle else True
            else:
                self.ant[cmd[2]] = cmd[3]
                self.rx[cmd[2]] = self.rx[cmd[2]] and self.toggle
        elif cmd.startswith("AN") and len(cmd) == 4 and not self.mute:
            y, rx = self.ant[cmd[2]], self.rx[cmd[2]]
            if self.fmt == "p4":                    # FTDX-9000D: AN040; other programs' answers around it
                self.b._on_custom_reply(1, cmd, f"RM07028;AN{cmd[2]}{y}{int(rx)};RM08032;")
                return
            y = y if not rx else "5" if self.fmt == "short" else str(int(y) + 4)     # CAT book editions
            self.b._on_custom_reply(1, cmd, f"AN{cmd[2]}{y};")

    def sets(self):
        return [c for c in self.sent if c.startswith("AN") and len(c) == 5]


class Cases:
    def setUp(self):
        r = self.r = self.mod
        self.now = 1000.0
        p = mock.patch.object(r.time, "monotonic", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        r.ANTENNAS, r.SDR_HOLD_TX = r.antennas_from_ini("1, 60m=4, 6m=4", "same"), False
        self.addCleanup(setattr, r, "ANTENNAS", {})
        self.make()

    def make(self, rig_type="FTDX-9000V6_safe"):
        b = self.b = object.__new__(self.r.OmniRigBackend)
        b.rig_no, b._pending, b._last_status = 1, [], b.ST_ONLINE
        b._omni_events = object()
        b._raw_last = {"Tx": b.PM_RX}
        self.rig = b.rig = FakeRig(b, rig_type)
        self.r.set_rig_antennas({})
        b._setup_antennas()
        b._setup_tx_query()

    def run_for(self, seconds, a, b=None):
        for _ in range(int(seconds / 0.2)):
            self.now += 0.2
            self.b._poll_tx_state()
            self.b.follow_antennas({"A": a, "B": b})

    def test_parse(self):
        p = self.r.parse_antennas
        want = {"": "1", "60": "4", "6": "4"}
        for text in ("1, 60m=4, 6m=4", "default=1 60=4 6=4", "1; 60m : 4; 6M = 4,"):
            self.assertEqual(p(text), want, text)
        for text in ("", None, "off", "no"):
            self.assertEqual(p(text), {})
        self.assertEqual(p("1, 160m = 2 + RX"), {"": "1", "160": "2+rx"})
        for text in ("5", "rx", "5+rx", "61m=4", "6m=", "60m=0", "1, 2", "6m=4, 6m=1", "x"):
            with self.assertRaises(ValueError, msg=text):
                p(text)

    def test_patricks_bands(self):
        for khz, ant in ((7074, "1"), (5357, "4"), (14074, "1"), (50313, "4"), (3573, "1")):
            self.run_for(3, khz)
            self.assertEqual(self.rig.ant["0"], ant, khz)
        self.assertEqual(self.rig.sets(), ["AN01;", "AN04;", "AN01;", "AN04;", "AN01;"])

    def test_vfo_b_has_its_own_antenna(self):
        self.run_for(3, 14074, 50313)
        self.assertEqual(self.rig.ant, {"0": "1", "1": "4"})

    def test_manual_choice_stays_within_the_band(self):
        self.run_for(3, 14074)
        self.rig.ant["0"] = "3"
        self.run_for(10, 14200)
        self.assertEqual(self.rig.ant["0"], "3")
        self.run_for(3, 7100)
        self.assertEqual(self.rig.ant["0"], "1")

    def test_misread_and_out_of_band_do_nothing(self):
        self.run_for(3, 50313)
        self.rig.sent.clear()
        self.run_for(0.8, 14074)            # one wrong OmniRig poll
        self.run_for(3, 50313)
        self.run_for(5, 103.573)
        self.run_for(3, 50313)
        self.assertEqual(self.rig.sets(), [])

    def test_never_during_tx(self):
        self.run_for(3, 14074)
        self.rig.tx = "2"
        self.run_for(20, 50313)
        self.assertEqual(self.rig.ant["0"], "1")
        self.rig.tx = "0"
        self.run_for(2, 50313)
        self.assertEqual(self.rig.ant["0"], "4")
        self.b._raw_last = {"Tx": self.b.PM_TX}      # OmniRig's own report counts too
        self.run_for(5, 14074)
        self.assertEqual(self.rig.ant["0"], "4")

    def test_retry_then_give_up(self):
        self.rig.deaf = True
        with self.assertLogs(self.r.LOG, "WARNING") as log:
            self.run_for(20, 50313)
        self.assertEqual(self.rig.sets(), ["AN04;"] * 5)
        self.assertIn("did not confirm antenna 4", log.output[0])

    def test_no_answers_still_sets_the_antenna(self):
        self.rig.mute = True
        with self.assertLogs(self.r.LOG, "WARNING"):
            self.run_for(20, 50313)
        self.assertEqual(self.rig.ant["0"], "4")

    def test_rx_antenna_by_hand_stays_on(self):
        for fmt, toggle in RIGS:
            with self.subTest(fmt=fmt, toggle=toggle):
                self.make()
                self.rig.fmt, self.rig.toggle = fmt, toggle
                self.run_for(3, 14074)
                self.rig.rx["0"] = True
                self.run_for(3, 14200)
                for khz, ant in ((50313, "4"), (7074, "1")):
                    self.run_for(4, khz)
                    self.assertEqual((self.rig.ant["0"], self.rig.rx["0"]), (ant, True))
                    self.assertIsNone(self.b._ant["A"]["want"])
                self.rig.rx["0"] = False
                self.run_for(3, 14074)
                self.assertFalse(self.rig.rx["0"])

    def test_rx_antenna_on_the_main_antenna_is_not_trusted(self):
        """Answer 5 can hide ANT 4: antenna 1 must still be sent."""
        self.rig.fmt, self.rig.ant["0"], self.rig.rx["0"] = "short", "4", True
        self.run_for(4, 14074)
        self.assertEqual((self.rig.ant["0"], self.rig.rx["0"]), ("1", True))

    def test_rx_antenna_per_band(self):
        self.r.ANTENNAS = self.r.antennas_from_ini("1, 160m=2+rx", "")
        for fmt, toggle in RIGS:
            self.make()
            self.rig.fmt, self.rig.toggle = fmt, toggle
            for khz, want in ((1840, ("2", True)), (7074, ("1", False)), (1840, ("2", True))):
                self.run_for(4, khz)
                self.assertEqual((self.rig.ant["0"], self.rig.rx["0"]), want)
                self.assertIsNone(self.b._ant["A"]["want"])

    def test_vfo_b_own_list_or_off(self):
        self.r.ANTENNAS = self.r.antennas_from_ini("1, 6m=4", "3")
        self.make()
        self.run_for(4, 14074, 50313)
        self.assertEqual(self.rig.ant, {"0": "1", "1": "3"})
        self.r.ANTENNAS = self.r.antennas_from_ini("1", "off")
        self.make()
        self.run_for(4, 14074, 50313)
        self.assertEqual(self.rig.ant, {"0": "1", "1": "2"})
        self.assertEqual(self.r.antennas_from_ini("", "same"), {})

    def test_other_yaesu_has_no_vfo_b_antenna(self):
        self.make("FTDX-3000")
        self.run_for(4, 14074, 50313)
        self.assertEqual(self.rig.ant, {"0": "1", "1": "2"})

    def test_dashboard_without_automatic_selection(self):
        self.r.ANTENNAS = {}
        for fmt, toggle in RIGS:
            with self.subTest(fmt=fmt, toggle=toggle):
                self.make()
                self.rig.fmt, self.rig.toggle, self.rig.ant = fmt, toggle, {"0": "4", "1": "3"}
                self.run_for(4, 50313, 14074)
                shown = lambda: {v: (x["ant"], x["rx"]) for v, x in self.r.RIG_ANTENNAS.items()}
                self.assertEqual(shown(), {"A": (4, False), "B": (3, False)})
                self.b.request_rx_antenna("A", True)
                self.run_for(5, 50313, 14074)
                self.assertEqual(shown(), {"A": (4, True), "B": (3, False)})
                self.b.request_rx_antenna("A", False)
                self.run_for(5, 50313, 14074)
                self.assertEqual(shown(), {"A": (4, False), "B": (3, False)})
                self.assertEqual(self.rig.ant, {"0": "4", "1": "3"})
                self.assertEqual(self.rig.sets(), ["AN05;", "AN04;"] + ["AN05;"] * toggle)

    def test_rx_button_stays_on_over_band_changes_and_can_undo_the_matrix(self):
        self.r.ANTENNAS = self.r.antennas_from_ini("1, 160m=2+rx, 6m=4", "off")
        for fmt, toggle in RIGS:
            self.make()
            self.rig.fmt, self.rig.toggle = fmt, toggle
            self.run_for(4, 1840)
            self.b.request_rx_antenna("A", False)
            self.run_for(5, 1840)
            self.assertEqual((self.rig.ant["0"], self.rig.rx["0"]), ("2", False))
            self.b.request_rx_antenna("A", True)
            self.run_for(5, 1840)
            self.run_for(5, 50313)
            self.assertEqual((self.rig.ant["0"], self.rig.rx["0"]), ("4", True))

    def test_rx_button_waits_for_the_end_of_tx(self):
        self.run_for(4, 14074)
        self.rig.tx = "1"
        self.b.request_rx_antenna("A", True)
        self.run_for(5, 14074)
        self.assertFalse(self.rig.rx["0"])
        self.rig.tx = "0"
        self.run_for(2, 14074)
        self.assertTrue(self.rig.rx["0"])
        self.rig.tx = "1"
        self.b.request_rx_antenna("A", False)
        with self.assertLogs(self.r.LOG, "WARNING"):
            self.run_for(20, 14074)
        self.rig.tx = "0"
        self.run_for(5, 14074)
        self.assertTrue(self.rig.rx["0"])            # given up, not done later

    def test_rx_off_with_unknown_main_antenna_is_refused(self):
        self.r.ANTENNAS = {}
        self.make()
        self.rig.fmt, self.rig.ant["0"], self.rig.rx["0"] = "short", "3", True
        self.run_for(4, 14074)
        self.assertEqual(self.r.RIG_ANTENNAS["A"]["ant"], None)
        self.b.request_rx_antenna("A", False)
        with self.assertLogs(self.r.LOG, "WARNING"):
            self.run_for(2, 14074)
        self.assertEqual(self.rig.sets(), [])

    def test_rig_without_answers_is_not_asked_forever(self):
        self.r.ANTENNAS = {}
        self.make("FTDX-3000")
        self.rig.mute = True
        self.run_for(60, 14074)
        self.assertEqual(self.rig.sent, ["AN0;"] * self.b.ANT_UNREAD_MAX)
        self.assertEqual(self.r.RIG_ANTENNAS, {"A": {"ant": None, "rx": None, "pending": False}})
        self.make("FTDX10")
        self.assertEqual(self.b._ant, {})

    def test_answers_of_the_real_ftdx9000d(self):
        """Read from Patrick's rig on 2026-12-30: 1.4.38 test b did not understand them."""
        self.r.ANTENNAS = {}
        self.make()
        self.rig.mute = True
        self.b.follow_antennas({"A": 5357, "B": 1840})
        self.b._on_custom_reply(1, b"AN0;", b"RM07028;AN040;RM08032;RM09036;")
        self.b._on_custom_reply(1, b"AN1;", b"AN110;")
        self.b.follow_antennas({"A": 5357, "B": 1840})
        self.assertEqual({v: (x["ant"], x["rx"]) for v, x in self.r.RIG_ANTENNAS.items()},
                         {"A": (4, False), "B": (1, False)})
        with self.assertLogs(self.r.LOG, "INFO") as log:
            self.b._on_custom_reply(1, b"AN0;", b"?;")
        self.assertIn("not understood: ?;", log.output[0])

    def test_lost_answers_do_not_toggle_the_rx_antenna_back(self):
        for band_change in (False, True):
            self.r.ANTENNAS = self.r.antennas_from_ini("1, 160m=1+rx", "off")
            self.make()
            self.rig.toggle = True
            self.run_for(4, 14074)
            n, real = [0], self.rig.SendCustomCommand

            def lossy(cmd, length, end):         # the first question after AN05 gets no answer
                if cmd == "AN05;":
                    n[0] += 1
                self.rig.mute = n[0] == 1 and len(cmd) == 4 and not lossy.lost
                lossy.lost = lossy.lost or self.rig.mute
                real(cmd, length, end)

            lossy.lost = False
            self.rig.SendCustomCommand = lossy
            if not band_change:
                self.b.request_rx_antenna("A", True)
            self.run_for(12, 1840 if band_change else 14074)
            self.assertTrue(lossy.lost)
            self.assertEqual(n[0], 1)
            self.assertTrue(self.rig.rx["0"])

    def test_http(self):
        r = self.r
        srv = ThreadingHTTPServer(("127.0.0.1", 0), r._Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_port}"

        def post(body, **headers):
            try:
                with urllib.request.urlopen(urllib.request.Request(
                        url + "/antenna", json.dumps(body).encode(), headers), timeout=3) as a:
                    return a.status
            except urllib.error.HTTPError as exc:
                exc.close()
                return exc.code

        while not r._commands.empty():
            r._commands.get_nowait()
        self.assertEqual(post({"vfo": "A", "rx": True}), 409)
        self.run_for(4, 50313, 14074)
        with urllib.request.urlopen(url + "/vfos", timeout=3) as a:
            self.assertEqual(json.load(a)["antennas"]["A"], {"ant": 4, "rx": False, "pending": False})
        self.assertEqual(post({"vfo": "A", "rx": True}, Origin="https://evil.example"), 403)
        self.assertEqual(post({"vfo": "C", "rx": True}), 409)
        self.assertEqual(post({"vfo": "A", "rx": "yes"}), 409)
        self.assertTrue(r._commands.empty())
        self.assertEqual(post({"vfo": "B", "rx": True}), 200)
        self.assertEqual(r._commands.get_nowait(), {"action": "rx_antenna", "vfo": "B", "on": True})

    def test_no_extra_cat_traffic_when_idle(self):
        self.run_for(5, 14074, 14080)
        self.rig.sent.clear()
        self.run_for(10, 14075, 14081)
        self.assertEqual(set(self.rig.sent), {"AN0;", "AN1;"})      # only read for the Dashboard, every 3 s
        self.assertLessEqual(len(self.rig.sent), 8)
        self.assertEqual(self.b._pending, [])        # no TX events with sdr_hold_on_tx = no

    def test_offline_and_other_rigs(self):
        self.b._last_status = 3
        self.run_for(5, 50313)
        self.assertEqual(self.rig.sent, [])
        with self.assertLogs(self.r.LOG, "WARNING"):
            self.make("TS-2000")
        self.run_for(5, 50313)
        self.assertEqual(self.rig.sent, [])

    def test_rig_worker_passes_the_accepted_frequencies(self):
        r, stop, seen = self.r, threading.Event(), []

        class Rig:
            name, mode_writable = "omnirig", False
            def open(self): pass
            def close(self): pass
            def poll(self, a, b): pass
            def read(self): return [("A", 14074000), ("B", 50313000)]
            def follow_antennas(self, khz):
                seen.append(khz)
                stop.set()

        mock.patch.stopall()
        with mock.patch.object(r, "ACTIVE_VFO", "A"):
            r.rig_worker(Rig(), stop, threading.Event(), {})
        self.assertEqual(seen[0], {"A": 14074.0, "B": 50313.0})


class MainTests(Cases, unittest.TestCase):
    mod = _load(ROOT / "rrxp_communicator.py", "rrxp_ant_main")


class Win7Tests(Cases, unittest.TestCase):
    mod = _load(ROOT / "win7" / "rrxp_communicator.py", "rrxp_ant_win7")


if __name__ == "__main__":
    unittest.main()
