"""[rig] sdr_hold_on_tx (1.4.34): SDR pages keep their frequency while the rig transmits."""
from __future__ import annotations

import configparser
import importlib.util
import json
import sys
import threading
import types
import unittest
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


def _sec(**kw):
    cfg = configparser.ConfigParser()
    cfg["rig"] = kw
    return cfg["rig"]


class Cases:
    def setUp(self):
        self.r = r = self.mod
        self.t = 1000.0
        r._sdr_clock = lambda: self.t
        r._sdr_view = r.SdrView()
        r.SDR_HOLD_TX, r.ACTIVE_VFO, r.IARU_REGION, r.FOLLOW_ONLY = True, "A", 0, ""
        r.CW_OFFSET_EN = False
        r.set_state(freq_khz=14074.0, freq_b_khz=14080.0, mode="data-u", tx=False)
        self.t += 10
        self.commands()

    def tearDown(self):
        self.r.SDR_HOLD_TX = False
        self.r._state["tx"] = False

    def commands(self):
        out = []
        while not self.r._commands.empty():
            out.append(self.r._commands.get_nowait())
        return out

    def sdr(self):
        return self.r.sdr_state()["freq_khz"]

    def test_fake_it_cycle(self):
        for move_to_tx, mode in ((0.0, "data-u"), (0.4, "data-u"), (1.4, "data-u"), (0.4, "usb")):
            with self.subTest(move_to_tx=move_to_tx, mode=mode):
                self.setUp()
                r = self.r
                r.set_state(mode=mode)
                r.set_state(freq_khz=14073.5)              # WSJT-X moves the rig ...
                if mode == "data-u":
                    self.assertEqual(self.sdr(), 14074.0)
                self.t += move_to_tx
                if mode == "data-u":
                    self.assertEqual(self.sdr(), 14074.0)
                r.set_state(tx=True)                       # ... and keys it
                for _ in range(13):
                    self.assertEqual(self.sdr(), 14074.0)
                    self.assertEqual(r.get_state()["freq_khz"], 14073.5)
                    self.t += 1
                    r.set_state(tx=True, freq_khz=14073.5)
                r.set_state(tx=False)
                self.t += 1.0
                self.assertEqual(self.sdr(), 14074.0)
                r.set_state(freq_khz=14074.0)              # moved back
                for _ in range(10):
                    self.assertEqual(self.sdr(), 14074.0)
                    self.t += 0.5

    def test_move_seen_after_tx_report(self):
        self.r.set_state(tx=True)
        self.t += 0.7
        self.r.set_state(freq_khz=14073.5)
        self.assertEqual(self.sdr(), 14074.0)

    def fake_it(self, periods, tx_report, tx=13.4, step=0.2, slot=30.0, start_shifted=False):
        """FT8, every other slot: what the pages show, sampled every step. tx_report(sec in TX) -> bool | None."""
        out, t0 = [], self.t
        while self.t - t0 < periods * slot:
            s = (self.t - t0 + (5.0 if start_shifted else 0.0)) % slot
            sending = s < tx
            rep = tx_report(s) if sending else False
            if rep is not None:
                self.r.set_state(tx=rep)
            self.r.set_state(freq_khz=3573.5 if sending else 3573.0)
            out.append((self.t - t0, self.sdr()))
            self.t += step
        return out

    def test_log_20261222_tx_late_or_missed(self):
        # FTDX-9000 through OmniRig: TX seen 5 s late, once for a moment, or never
        for name, rep in (("late", lambda s: s > 5.9), ("never", lambda s: False), ("no report", lambda s: None),
                          ("flicker", lambda s: 5.9 < s < 7.0), ("good", lambda s: s > 0.5)):
            with self.subTest(tx=name):
                self.setUp()
                self.r.set_state(freq_khz=3573.0, operator=True)
                self.t += 20
                self.assertEqual({khz for _, khz in self.fake_it(4, rep)}, {3573.0})

    def test_engine_started_during_tx_recovers(self):
        for name, rep in (("never", lambda s: False), ("good", lambda s: True)):
            with self.subTest(tx=name):
                self.r._sdr_view = self.r.SdrView()
                self.r._state["tx"] = False
                seen = self.fake_it(4, rep, start_shifted=True)
                self.assertEqual({khz for t, khz in seen if t > 25}, {3573.0})

    def test_fake_it_step_with_the_dial_is_followed_after_15_s(self):
        self.r.set_state(freq_khz=14075.0)
        self.t += 14.9
        self.assertEqual(self.sdr(), 14074.0)
        self.t += 0.2
        self.assertEqual(self.sdr(), 14075.0)

    def test_released_after_tx_when_rig_stays(self):
        self.r.set_state(tx=True)
        self.r.set_state(freq_khz=14090.0)
        self.t += 5
        self.r.set_state(tx=False)
        self.t += 2.4
        self.assertEqual(self.sdr(), 14074.0)
        self.t += 0.2
        self.assertEqual(self.sdr(), 14090.0)

    def test_band_change_between_two_tx_without_readers(self):
        r = self.r
        r.set_state(tx=True)
        r.set_state(freq_khz=14073.5)
        self.t += 13
        r.set_state(tx=False)
        r.set_state(freq_khz=7074.0)
        self.t += 60
        r.set_state(tx=True)
        self.assertEqual(self.sdr(), 7074.0)

    def test_dial_delay_only_in_data_modes(self):
        self.r.set_state(freq_khz=14076.0)
        self.assertEqual(self.sdr(), 14074.0)
        self.t += 1.6
        self.assertEqual(self.sdr(), 14076.0)
        self.r.set_state(mode="usb")
        self.r.set_state(freq_khz=14200.0)
        self.assertEqual(self.sdr(), 14200.0)

    def test_lost_tx_report_does_not_hold_forever(self):
        self.r.set_state(tx=True)
        self.r.set_state(freq_khz=14073.5)
        self.t += 21
        self.assertEqual(self.sdr(), 14073.5)

    def test_page_tune_shows_at_once_and_echo_is_ignored(self):
        r = self.r
        self.assertTrue(r.request_active_freq(14_076_000, "http"))
        self.assertEqual(self.sdr(), 14076.0)
        self.commands()
        self.t += 5
        r.set_state(tx=True)
        r.set_state(freq_khz=14075.5)
        self.assertFalse(r.request_active_freq(14_076_000, "ws-cat-1"))   # page repeats what it shows
        self.assertEqual(self.commands(), [])
        self.assertEqual(r.get_state()["freq_khz"], 14075.5)
        self.assertTrue(r.request_active_freq(14_080_000, "http"))        # operator really tunes
        self.assertEqual(self.sdr(), 14080.0)

    def test_wsjtx_through_our_rigctld(self):
        r = self.r
        tcp, page = r.Rigctl(), r.Rigctl(source="ws-cat-1")
        tcp.execute("F 14073500")
        self.t += 0.3
        r.set_state(tx=True)
        self.assertEqual(tcp.execute("f"), "14073500\n")     # WSJT-X must read back what it set
        self.assertEqual(page.execute("f"), "14074000\n")
        r.set_state(freq_b_khz=14081.0)
        self.assertEqual(page.execute("f VFOB"), "14080000\n")
        self.assertEqual(tcp.execute("f VFOB"), "14081000\n")

    def test_http(self):
        r = self.r
        srv = ThreadingHTTPServer(("127.0.0.1", 0), r._Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def get(path):
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}{path}", timeout=5) as x:
                return json.loads(x.read())
        r.set_state(tx=True)
        r.set_state(freq_khz=14073.5, freq_b_khz=14081.0)
        self.assertEqual(get("/freq")["freq_khz"], 14074.0)
        self.assertEqual(get("/freq2")["freq_khz"], 14080.0)
        self.assertEqual(get("/vfos")["a_khz"], 14073.5)     # Dashboard: the real rig
        r.SDR_HOLD_TX = False
        self.assertEqual(get("/freq")["freq_khz"], 14073.5)

    # ---- TX state of the backends ----------------------------------------------
    def serial_backend(self, cls, reply, *a):
        stub = types.SimpleNamespace(STOPBITS_ONE=1, STOPBITS_TWO=2, PARITY_NONE="N", PARITY_EVEN="E", PARITY_ODD="O")
        with mock.patch.dict(sys.modules, serial=stub), mock.patch.object(self.r, "serial", stub, create=True):
            b = cls(_sec(), *a)
        b.sent = []
        b._write = b.sent.append
        b._read_available = lambda: None
        b._rx = bytearray(reply)
        return b

    def test_serial_backends(self):
        r = self.r
        kw = "IF" + "00014074000" + " " * 5 + "+0000" + "00" + "0" + "00" + "{}" + "2" + "0000000" + ";"
        self.assertEqual(len(kw.format(1)), 38)
        for cls, reply, args, query in (
                (r.YaesuBackend, "TX{};", (), b"TX;"), (r.KenwoodBackend, kw, ("kenwood",), b"IF;"),
                (r.IcomBackend, "", (), b"\xFE\xFE\x94\xE0\x1C\x00\xFD")):
            for on in (0, 1):
                with self.subTest(backend=cls.__name__, tx=on):
                    raw = reply.format(on).encode() or bytes([0xFE, 0xFE, 0xE0, 0x94, 0x1C, 0, on, 0xFD])
                    b = self.serial_backend(cls, raw, *args)
                    self.assertEqual(b.read(), [("tx", bool(on))])
                    b.poll(False, False)
                    self.assertIn(query, b.sent)
                    b.sent.clear()
                    r.SDR_HOLD_TX = False                 # option off: nothing extra on the CAT line
                    b.poll(False, False)
                    self.assertNotIn(query, b.sent)
                    r.SDR_HOLD_TX = True

    def test_omnirig(self):
        r = self.r
        for tx, want in ((0x400000, [("tx", True)]), (0x200000, [("tx", False)]), (0, [])):
            b = r.OmniRigBackend(_sec())
            b.rig = types.SimpleNamespace(Status=b.ST_ONLINE, StatusStr="On-line", FreqA=14074000, FreqB=14080000,
                                          Freq=14074000, Mode=b.PM_DIG_U, Split=0, Vfo=0, Tx=tx)
            b.poll(False, False)
            self.assertEqual([e for e in b.read() if e[0] == "tx"], want)

    def test_omnirig_asks_a_yaesu_itself(self):
        r = self.r
        b = r.OmniRigBackend(_sec())
        sent = []
        b._ensure_events = lambda: None
        b.rig = types.SimpleNamespace(Status=b.ST_ONLINE, StatusStr="On-line", FreqA=3573500, FreqB=0, Freq=0,
                                      Mode=b.PM_DIG_U, Split=0, Vfo=0, Tx=b.PM_RX, RigType="FTDX-9000V6_safe",
                                      SendCustomCommand=lambda *a: sent.append(a))
        tx = lambda: [e for e in b.read() if e[0] == "tx"]
        b._setup_tx_query()
        b.poll(False, False)
        self.assertEqual(sent, [("TX;", 4, ";")])
        self.assertEqual(tx(), [("tx", False)])          # no answer yet: OmniRig's own state
        b.poll(False, False)
        self.assertEqual(len(sent), 1)                   # one question at a time
        tx()
        for reply, want in (("TX2;RM07170;", True), ("RM08131;TX1;", True), ("TX0;RM09036;", False)):
            b._on_custom_reply(b.rig_no, "TX;", reply)
            b.poll(False, False)
            self.assertEqual(tx(), [("tx", want)], reply)
        b._on_custom_reply(b.rig_no, "TX;", "RM07170;")   # not an answer
        self.assertEqual(tx(), [])

    def test_rigctld(self):
        b = self.r.RigctldBackend(_sec())
        b._cmd = lambda c: ({"PTT": "1"}, 0) if c == "t" else ({"Frequency": "14074000"}, 0)
        b.poll(False, False)
        self.assertEqual(b.read(), [("tx", True), ("A", 14074000)])

    def test_worker_passes_tx_on(self):
        r = self.r

        class Rig:
            name, mode_writable, n = "fake", False, 0

            def open(self): pass
            def close(self): pass
            def poll(self, a, b): self.n += 1
            def read(self): return [("tx", self.n > 1), ("A", 14073500 if self.n > 1 else 14074000)]
        stop, ready = threading.Event(), threading.Event()
        th = threading.Thread(target=r.rig_worker, args=(Rig(), stop, ready, {}), daemon=True)
        th.start()
        try:
            for _ in range(300):
                if r.get_state()["freq_khz"] == 14073.5:
                    break
                stop.wait(0.01)
            self.assertTrue(r.get_state()["tx"])
            self.assertEqual(self.sdr(), 14074.0)
        finally:
            stop.set()
            th.join(5)


class MainEdition(Cases, unittest.TestCase):
    mod = _load(ROOT / "rrxp_communicator.py", "rrxp_hold_main")


class Win7Edition(Cases, unittest.TestCase):
    mod = _load(ROOT / "win7" / "rrxp_communicator.py", "rrxp_hold_win7")


if __name__ == "__main__":
    unittest.main()
