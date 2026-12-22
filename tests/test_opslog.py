"""[rig] backend = opslog (1.4.32): two-way through OpsLog's Share CAT, receive only via N1MM RadioInfo."""
from __future__ import annotations

import configparser
import importlib.util
import json
import socket
import socketserver
import sys
import threading
import time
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


def packet(freq=1402550, tx=None, mode="CW", extra="") -> bytes:
    """The datagram documented in the OpsLog wiki (Connections > What goes on the wire)."""
    return ('<?xml version="1.0" encoding="utf-8"?><RadioInfo><StationName>N0CALL</StationName>'
            f"<RadioNr>1</RadioNr><Freq>{freq}</Freq><TXFreq>{tx or freq}</TXFreq><Mode>{mode}</Mode>"
            "<OpCall>N0CALL</OpCall><IsRunning>True</IsRunning><FocusEntry>0</FocusEntry><Antenna>0</Antenna>"
            "<Rotors></Rotors><FocusRadioNr>1</FocusRadioNr><IsStereo>False</IsStereo>"
            f"<ActiveRadioNr>1</ActiveRadioNr>{extra}</RadioInfo>").encode()


class FakeOpsLog:
    """Share CAT server: plain NET rigctl, as Hamlib's own rigctld answers it."""

    def __init__(self, port=0):
        self.freq, self.mode, self.split, self.tx_freq, self.ptt, self.got = 14025500, "CW", 0, 14030000, 0, []
        fake, self.socks = self, []

        class H(socketserver.StreamRequestHandler):
            def handle(self):
                fake.socks.append(self.connection)
                try:
                    for raw in self.rfile:
                        self.wfile.write(fake.answer(raw.decode().split()).encode())
                except OSError:
                    pass

        class S(socketserver.ThreadingTCPServer):
            allow_reuse_address = daemon_threads = True

        self.srv = S(("127.0.0.1", port), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, args=(0.02,), daemon=True).start()

    def answer(self, a):
        c = a[0]
        if c in "FMI":
            self.got.append(a)
            if c == "F":
                self.freq = int(float(a[1]))
            elif c == "I":
                self.tx_freq = int(float(a[1]))
            else:
                self.mode = a[1]
            return "RPRT 0\n"
        return {"f": f"{self.freq}\n", "m": f"{self.mode}\n2400\n", "t": f"{self.ptt}\n",
                "s": f"{self.split}\nVFOB\n", "i": f"{self.tx_freq}\n"}.get(c, "RPRT -11\n")

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        for s in self.socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class Cases:
    def setUp(self):
        r = self.r = self.mod
        r.ACTIVE_VFO, r.TX_VFO_RIG, r.MODE_WRITABLE, r.FOLLOW_ONLY = "A", None, False, "OpsLog"
        r.CW_OFFSET_EN, r.IARU_REGION = False, 0
        r._follow_ignoring.clear()
        with r._state_lock:
            r._state.update(freq_khz=None, freq_b_khz=None, mode="usb", tx=False)
        while not r._commands.empty():
            r._commands.get_nowait()

    def tearDown(self):
        self.r.FOLLOW_ONLY = ""

    def backend(self, **kw):
        cfg = configparser.ConfigParser()
        cfg.read_dict({"rig": {"backend": "opslog", "opslog_port": "0", "opslog_cat": "off", **kw}})
        return self.r.make_backend(cfg)[0]

    def wait(self, check, what):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            if check():
                return
            time.sleep(0.02)
        self.fail(f"timeout: {what} - {self.r.get_state()}")

    def test_worker_follows_opslog(self):
        r, rig = self.r, self.backend()
        stop, ready, result = threading.Event(), threading.Event(), {}
        t = threading.Thread(target=r.rig_worker, args=(rig, stop, ready, result, 0.6, 0.02), daemon=True)
        t.start()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.assertTrue(ready.wait(5))                 # starts without any packet
            self.assertNotIn("error", result)
            self.assertIsNone(r.get_state()["freq_khz"])
            to = ("127.0.0.1", rig.port)
            s.sendto(packet(), to)
            self.wait(lambda: r.get_state()["freq_khz"] == 14025.5 and r.get_state()["mode"] == "cw", "follow")
            s.sendto(packet(707400, mode="FT8", extra="<IsTransmitting>True</IsTransmitting>"), to)
            self.wait(lambda: r.get_state()["freq_khz"] == 7074.0 and r.get_state()["mode"] == "data-u"
                      and r.get_state()["tx"], "FT8 + TX")
            s.sendto(packet(707800, tx=715000, mode="SSB"), to)
            self.wait(lambda: r.get_state()["freq_b_khz"] == 7150.0 and r.TX_VFO_RIG == "B", "split")
            self.assertEqual(r.get_state()["mode"], "lsb")
            s.sendto(packet(707800, mode="SSB"), to)
            self.wait(lambda: r.TX_VFO_RIG == "A", "split off")
        finally:
            stop.set()
            t.join(3)
            s.close()

    def test_two_way_link(self):
        r, fake = self.r, FakeOpsLog()
        rig = self.backend(opslog_cat=f"127.0.0.1:{fake.port}")
        rig.cat.RETRY_S = 0.1
        stop, ready, result = threading.Event(), threading.Event(), {}
        t = threading.Thread(target=r.rig_worker, args=(rig, stop, ready, result, 0.1, 0.02), daemon=True)
        t.start()
        try:
            self.assertTrue(ready.wait(5))
            state = r.get_state
            self.wait(lambda: state()["freq_khz"] == 14025.5 and state()["mode"] == "cw", "OpsLog -> RRXP")
            self.assertEqual(r.FOLLOW_ONLY, "")
            r.MODE_WRITABLE = rig.mode_writable
            self.assertTrue(r.request_active_freq(7074000, "ws-cat-1"))         # RRXP -> OpsLog
            self.assertTrue(r.request_mode("data-u", "ws-cat-1"))
            self.wait(lambda: fake.freq == 7074000 and fake.mode == "PKTUSB", "RRXP -> OpsLog")
            time.sleep(0.3)
            self.assertEqual((state()["freq_khz"], state()["mode"]), (7074.0, "data-u"))
            self.assertEqual(len([g for g in fake.got if g[0] == "F"]), 1)      # no echo loop
            fake.freq, fake.mode, fake.ptt = 3573000, "LSB", 1                  # operator turns the dial
            self.wait(lambda: state()["freq_khz"] == 3573.0 and state()["mode"] == "lsb" and state()["tx"], "dial")
            fake.split, fake.tx_freq = 1, 3790000
            self.wait(lambda: r.TX_VFO_RIG == "B" and state()["freq_b_khz"] == 3790.0, "split")
            self.assertTrue(r.request_opposite_freq(3795000, "http2"))
            self.wait(lambda: fake.tx_freq == 3795000, "2nd VFO")
            port = fake.port
            fake.close()                                                        # OpsLog closed
            self.wait(lambda: r.FOLLOW_ONLY == "OpsLog", "link down")
            self.assertIsNone(r.request_active_freq(7030000, "http"))
            fake = FakeOpsLog(port)                                             # and started again
            self.wait(lambda: r.FOLLOW_ONLY == "" and state()["freq_khz"] == 14025.5, "link back")
        finally:
            stop.set()
            t.join(3)
            fake.close()

    def _simplex_b(self, answer):
        """(A, B) events seen over some polls with split off."""
        fake = FakeOpsLog()
        real = fake.answer
        fake.answer = lambda a: answer(fake, a) or real(a)
        rig = self.backend(opslog_cat=f"127.0.0.1:{fake.port}")
        seen = []
        try:
            for step in range(12):
                if step == 6:
                    fake.freq = fake.tx_freq = 7030000          # A tuned to the same frequency as B
                rig.poll(False, False)
                seen += [hz for vfo, hz in rig.read() if vfo == "B"]
        finally:
            rig.close()
            fake.close()
        return seen

    def test_second_vfo_without_split(self):
        # 1.4.32 only asked for the 2nd VFO with split on
        seen = self._simplex_b(lambda s, a: "7030000\n" if a == ["f", "VFOB"] else None)
        self.assertEqual(set(seen), {7030000})
        self.assertGreaterEqual(len(seen), 3)                   # also while A equals B
        seen = self._simplex_b(lambda s, a: f"{s.freq}\n" if a[0] == "f" else None)      # only "i" is real
        self.assertEqual(set(seen), {14030000, 7030000})

    def test_active_vfo_repeated_as_second_is_not_shown(self):
        self.assertEqual(self._simplex_b(lambda s, a: f"{s.freq}\n" if a[0] in "fi" else None), [])

    def test_unsupported_commands_do_not_break_the_link(self):
        fake = FakeOpsLog()
        fake.answer = lambda a, real=fake.answer: "RPRT -11\n" if a[0] in "sit" else real(a)
        rig = self.backend(opslog_cat=f"127.0.0.1:{fake.port}")
        try:
            seen = []
            for _ in range(7):
                rig.poll(False, False)
                seen += rig.read()
            self.assertIn(("A", 14025500), seen)
            self.assertIn(("mode", "cw"), seen)
            self.assertEqual(rig.cat._unsupported, {"s", "t"})
        finally:
            rig.close()
            fake.close()

    def test_opslog_on_4532_switches_own_rigctld_off(self):
        cfg = configparser.ConfigParser()
        cfg.read_dict({"rigctld": {"enabled": "yes", "port": "4532"}})
        self.r.avoid_rigctld_loop(cfg, self.backend(opslog_cat="127.0.0.1:4534"))
        self.assertTrue(cfg.getboolean("rigctld", "enabled"))
        self.r.avoid_rigctld_loop(cfg, self.backend(opslog_cat="4532"))
        self.assertFalse(cfg.getboolean("rigctld", "enabled"))

    def test_without_cat_link_nothing_tunes_the_rig(self):
        r = self.r
        r.set_state(freq_khz=14025.5, freq_b_khz=14030.0, mode="cw")
        rig = r.Rigctl(False, "rigctld")
        self.assertEqual(rig._run("F", ["7030000"]), r.RPRT_OK)
        self.assertEqual(rig._run("M", ["USB", "0"]), r.RPRT_OK)
        self.assertIs(r.request_active_freq(14025500, "http"), False)      # echo
        self.assertIsNone(r.request_active_freq(7030000, "ws-cat-1"))
        self.assertIsNone(r.request_opposite_freq(7030000, "http2"))
        self.assertFalse(r.request_mode("rtty", "gui"))
        r.rc28_tune(100)
        r.rc28_tune_b(100)
        for c in ("main", "e1"):
            r._handle_tmate_event({"type": "encoder", "control": c, "delta": 1})
        self.assertTrue(r._commands.empty())
        st = r.get_state()
        self.assertEqual((st["freq_khz"], st["freq_b_khz"], st["mode"]), (14025.5, 14030.0, "cw"))

    def test_http_reports_follow_only(self):
        r = self.r
        r.set_state(freq_khz=14025.5, mode="cw")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), r._Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            for body in ({"freq_khz": 7030}, {"mode": "usb", "source": "gui"}):
                req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/set", json.dumps(body).encode())
                with urllib.request.urlopen(req, timeout=5) as resp:
                    out = json.loads(resp.read())
                self.assertEqual(out["ignored"], "follow_only")
                self.assertEqual(out["freq_khz"], 14025.5)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_packets_that_are_refused(self):
        rig = self.backend()
        self.assertFalse(rig.handle_packet(packet(), "192.0.2.9"))
        self.assertFalse(rig.handle_packet(b"<PST><FREQUENCY>1402550</FREQUENCY></PST>"))
        self.assertFalse(rig.handle_packet(packet(freq=0)))
        self.assertTrue(rig.handle_packet(packet(mode="ODD")))             # frequency still followed
        self.assertTrue(self.backend(opslog_senders="").handle_packet(packet(), "192.0.2.9"))

    def test_vfo_swap_keeps_opslog_frequency_active(self):
        rig = self.backend()
        rig.sock = types.SimpleNamespace(recvfrom=self._empty)
        rig.handle_packet(packet())
        self.r.ACTIVE_VFO = "B"
        rig.poll(False, False)
        self.assertIn(("B", 14025500), rig.read())

    @staticmethod
    def _empty(_n):
        raise BlockingIOError


class MainEdition(Cases, unittest.TestCase):
    mod = _load(ROOT / "rrxp_communicator.py", "rrxp_opslog_main")


@unittest.skipUnless((ROOT / "win7").is_dir(), "no win7 folder")
class Win7Edition(Cases, unittest.TestCase):
    if (ROOT / "win7").is_dir():
        mod = _load(ROOT / "win7" / "rrxp_communicator.py", "rrxp_opslog_win7")


if __name__ == "__main__":
    unittest.main()
