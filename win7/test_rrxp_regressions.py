"""Focused regression tests for Icom LAN, N1MM+ UDP and CW browser feedback."""
from __future__ import annotations

import configparser
import contextlib
import importlib
import io
import json
import socket
import sys
import threading
import types
import unittest
import urllib.error
import urllib.request
from unittest import mock

# Lightweight stubs keep these focused tests independent of optional hardware
# packages while importing the production communicator unchanged.
tmate = types.ModuleType("tmate2_display_driver")
tmate.TMate2Display = object
sys.modules.setdefault("tmate2_display_driver", tmate)

dxc = types.ModuleType("dxcluster_client")
dxc.DXClusterClient = object
sys.modules.setdefault("dxcluster_client", dxc)

version = types.ModuleType("rrxp_version")
version.__version__ = "test"
version.VERSION_DATE = "test"
sys.modules.setdefault("rrxp_version", version)

serial = types.ModuleType("serial")
serial.STOPBITS_ONE = 1
serial.STOPBITS_TWO = 2
serial.PARITY_NONE = "N"
serial.PARITY_EVEN = "E"
serial.PARITY_ODD = "O"
serial.Serial = object
sys.modules.setdefault("serial", serial)

rrxp = importlib.import_module("rrxp_communicator")


class IcomTcpTests(unittest.TestCase):
    def _backend(self):
        cfg = configparser.ConfigParser()
        cfg.read_dict({"rig": {
            "backend": "icomtcp",
            "icomtcp_host": "192.0.2.10",
            "icomtcp_user": "operator",
            "icomtcp_password": "secret",
            "civ_address": "0x94",
        }})
        backend, _ = rrxp.make_backend(cfg)
        return backend

    def test_frequency_bcd_round_trip(self):
        for hz in (1_810_000, 10_109_473, 14_100_000, 50_313_000):
            encoded = rrxp.IcomIPInterface.frequency_to_bcd(hz)
            self.assertEqual(rrxp.IcomBackend._from_bcd_le(encoded), hz)

    def test_network_envelope_contains_civ_frame(self):
        radio = rrxp.IcomIPInterface("192.0.2.10", radio_addr=0x94)
        radio.session_token = b"TOKN"
        packet = radio.build_network_frame(b"\x03")
        self.assertEqual(packet[:7], b"TOKN\x06\x00\x06")
        self.assertEqual(packet[7:], b"\xFE\xFE\x94\xE0\x03\xFD")

    def test_udp_login_query_and_receive(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        server.bind(("127.0.0.1", 0))
        server.settimeout(2.0)
        received = []
        civ = b"\xFE\xFE\xE0\x94\x03" + rrxp.IcomIPInterface.frequency_to_bcd(14_100_000) + b"\xFD"

        def radio_side():
            auth, peer = server.recvfrom(4096)
            received.append(auth)
            server.sendto(b"TOKNlogin-ok", peer)
            for _ in range(2):                 # keepalive, then CI-V query
                packet, peer = server.recvfrom(4096)
                received.append(packet)
            server.sendto(b"TOKN\x06\x00" + bytes([len(civ)]) + civ, peer)

        thread = threading.Thread(target=radio_side)
        thread.start()
        radio = rrxp.IcomIPInterface("127.0.0.1", server.getsockname()[1], timeout=1.0)
        try:
            radio.connect_and_authenticate("operator", "secret")
            radio.query_frequency()
            frames = radio.receive_civ_frames(timeout=1.0)
        finally:
            radio.close()
            thread.join(2.0)
            server.close()
        self.assertTrue(received[0].startswith(b"\x00\x01operator"))
        self.assertIn(b"TOKN\x05\x00\x00\x00", received)
        self.assertEqual(frames, [civ])

    def test_backend_decodes_frequency_mode_and_vfo_b(self):
        backend = self._backend()
        hz_a, hz_b = 10_109_473, 10_113_404
        frames = [
            b"\xFE\xFE\xE0\x94\x03" + rrxp.IcomIPInterface.frequency_to_bcd(hz_a) + b"\xFD",
            b"\xFE\xFE\xE0\x94\x04\x03\xFD",
            b"\xFE\xFE\xE0\x94\x25\x01" + rrxp.IcomIPInterface.frequency_to_bcd(hz_b) + b"\xFD",
        ]

        class FakeRadio:
            def receive_civ_frames(self):
                return frames

        backend.radio = FakeRadio()
        self.assertEqual(backend.read(), [("A", hz_a), ("mode", "cw"), ("B", hz_b)])

    def test_backend_routes_writes(self):
        backend = self._backend()
        calls = []

        class FakeRadio:
            def set_frequency(self, hz, vfo=None):
                calls.append(("frequency", hz, vfo))

            def set_mode(self, code):
                calls.append(("mode", code))

            def send_civ_command(self, command, data=b""):
                calls.append(("civ", command, data))

        backend.radio = FakeRadio()
        old_vfo = rrxp.ACTIVE_VFO
        try:
            rrxp.ACTIVE_VFO = "A"
            backend.set_freq("A", 14_100_000)
            backend.set_freq("B", 14_200_000)
            self.assertTrue(backend.set_mode("cw"))
        finally:
            rrxp.ACTIVE_VFO = old_vfo
        self.assertEqual(calls, [
            ("frequency", 14_100_000, None),
            ("frequency", 14_200_000, "B"),
            ("mode", 0x03),
        ])

    def test_effective_config_redacts_password(self):
        cfg = configparser.ConfigParser()
        cfg.read_dict({"rig": {"backend": "icomtcp",
                                "icomtcp_password": "do-not-print"}})
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            rrxp.show_config(cfg, None)
        shown = output.getvalue()
        self.assertIn("icomtcp_password = ***", shown)
        self.assertNotIn("do-not-print", shown)


class N1MMUdpTests(unittest.TestCase):
    RADIO_INFO = b"""<?xml version="1.0"?>
<RadioInfo>
  <app>N1MM</app><StationName>CONTEST-PC</StationName>
  <RadioNr>1</RadioNr><Freq>1402500</Freq><TXFreq>1403000</TXFreq>
  <Mode>PSK31</Mode><FocusRadioNr>1</FocusRadioNr><ActiveRadioNr>1</ActiveRadioNr>
  <IsSplit>True</IsSplit><IsTransmitting>False</IsTransmitting>
  <IsConnected>True</IsConnected><RadioName>TEST-RIG</RadioName>
</RadioInfo>"""

    @staticmethod
    def _service(**values):
        cfg = configparser.ConfigParser()
        data = {"host": "127.0.0.1", "port": "0", "radio_nr": "0",
                "control_frequency": "yes", "control_mode": "yes",
                "track_split": "yes", "track_tx": "no",
                "allowed_senders": "127.0.0.1", "log_packets": "no"}
        data.update({k: str(v) for k, v in values.items()})
        cfg.read_dict({"n1mm": data})
        return rrxp.N1MMUdpService(cfg["n1mm"], threading.Event())

    def test_parse_radio_info_and_10_hz_units(self):
        info = rrxp.parse_n1mm_radio_info(self.RADIO_INFO)
        self.assertIsNotNone(info)
        self.assertEqual(info["freq_hz"], 14_025_000)
        self.assertEqual(info["tx_freq_hz"], 14_030_000)
        self.assertEqual(info["mode"], "data-u")
        self.assertTrue(info["is_split"])
        self.assertFalse(info["is_transmitting"])
        utf16 = self.RADIO_INFO.decode("utf-8").encode("utf-16")
        self.assertEqual(rrxp.parse_n1mm_radio_info(utf16)["freq_hz"], 14_025_000)

    def test_non_radio_info_and_invalid_xml_are_ignored(self):
        self.assertIsNone(rrxp.parse_n1mm_radio_info(b"<contactinfo><call>W1AW</call></contactinfo>"))
        self.assertIsNone(rrxp.parse_n1mm_radio_info(b"not XML"))

    def test_focus_filter_frequency_mode_and_split(self):
        service = self._service()
        old_tx_vfo = rrxp.TX_VFO_RIG
        try:
            with mock.patch.object(rrxp, "request_active_freq", return_value=True) as freq, \
                 mock.patch.object(rrxp, "request_mode", return_value=True) as mode, \
                 mock.patch.object(rrxp, "set_state") as state, \
                 mock.patch.object(rrxp, "set_tx_vfo") as txvfo:
                self.assertTrue(service.handle_packet(self.RADIO_INFO, "127.0.0.1"))
                freq.assert_called_once_with(14_025_000, "n1mm")
                mode.assert_called_once_with("data-u", "n1mm")
                state.assert_called_once_with(freq_b_khz=14_030.0)
                txvfo.assert_called_once_with(rrxp.opposite_vfo())
        finally:
            rrxp.TX_VFO_RIG = old_tx_vfo

    def test_fixed_radio_and_sender_allowlist(self):
        service = self._service(radio_nr=2)
        self.assertFalse(service.handle_packet(self.RADIO_INFO, "127.0.0.1"))
        service = self._service(allowed_senders="192.0.2.15")
        self.assertFalse(service.handle_packet(self.RADIO_INFO, "127.0.0.1"))

    def test_so2v_uses_active_packet_only_for_tx_frequency(self):
        packet = self.RADIO_INFO.replace(b"<FocusRadioNr>1</FocusRadioNr>",
                                         b"<FocusRadioNr>2</FocusRadioNr>")
        service = self._service()
        with mock.patch.object(rrxp, "request_active_freq") as freq, \
             mock.patch.object(rrxp, "request_mode") as mode, \
             mock.patch.object(rrxp, "set_state") as state, \
             mock.patch.object(rrxp, "set_tx_vfo") as txvfo:
            self.assertTrue(service.handle_packet(packet, "127.0.0.1"))
            freq.assert_not_called()
            mode.assert_not_called()
            state.assert_called_once_with(freq_b_khz=14_030.0)
            txvfo.assert_called_once_with(rrxp.opposite_vfo())

    def test_udp_listener_queues_frequency(self):
        service = self._service(control_mode="no", track_split="no")
        with rrxp._state_lock:
            rrxp._state["freq_khz"] = None
        while not rrxp._commands.empty():
            rrxp._commands.get_nowait()
        service.start()
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sender.sendto(self.RADIO_INFO, ("127.0.0.1", service.port))
            command = rrxp._commands.get(timeout=2.0)
            self.assertEqual(command["action"], "active_freq")
            self.assertEqual(command["hz"], 14_025_000)
        finally:
            service.stop.set()
            service.close()
            sender.close()


class CwFeedbackTests(unittest.TestCase):
    def setUp(self):
        self.old_enabled = rrxp.CW_OFFSET_EN
        self.old_pitch = rrxp.CW_PITCH_HZ
        rrxp.CW_OFFSET_EN = False
        rrxp.CW_PITCH_HZ = 650
        self.report = {"freq_khz": 10_109.473, "mode": "cw", "ts": 100.0}

    def tearDown(self):
        rrxp.CW_OFFSET_EN = self.old_enabled
        rrxp.CW_PITCH_HZ = self.old_pitch

    def test_log_reproduction_500_hz_echo_is_ignored(self):
        self.assertTrue(rrxp.is_disabled_cw_feedback(
            10_108.973, "cw", self.report, now=100.5))

    def test_configured_pitch_echo_is_ignored(self):
        self.assertTrue(rrxp.is_disabled_cw_feedback(
            10_108.823, "cw", self.report, now=100.5))

    def test_real_tune_or_old_request_is_not_ignored(self):
        self.assertFalse(rrxp.is_disabled_cw_feedback(
            10_109.073, "cw", self.report, now=100.5))
        self.assertFalse(rrxp.is_disabled_cw_feedback(
            10_108.973, "cw", self.report, now=103.0))
        self.assertFalse(rrxp.is_disabled_cw_feedback(
            10_108.973, "usb", self.report, now=100.5))

    def test_enabled_offset_keeps_existing_conversion(self):
        rrxp.CW_OFFSET_EN = True
        self.assertFalse(rrxp.is_disabled_cw_feedback(
            10_108.973, "cw", self.report, now=100.5))
        self.assertEqual(rrxp.cw_offset_hz("cw"), 650)

    def test_http_round_trip_suppresses_log_pattern_but_allows_real_tune(self):
        while not rrxp._commands.empty():
            rrxp._commands.get_nowait()
        rrxp.set_state(freq_khz=10_109.473, mode="cw")
        rrxp._Handler._freq_reads.clear()
        server = rrxp.ThreadingHTTPServer(("127.0.0.1", 0), rrxp._Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        headers = {"Origin": "http://kiwi.invalid", "User-Agent": "rrxp-test"}
        try:
            with urllib.request.urlopen(urllib.request.Request(base + "/freq", headers=headers)) as reply:
                self.assertEqual(json.load(reply)["freq_khz"], 10_109.473)
            body = json.dumps({"freq_khz": 10_108.973, "mode": "cw"}).encode()
            req = urllib.request.Request(base + "/set", data=body, headers={
                **headers, "Content-Type": "application/json"})
            with urllib.request.urlopen(req) as reply:
                json.load(reply)
            self.assertTrue(rrxp._commands.empty())
            self.assertEqual(rrxp.get_state()["freq_khz"], 10_109.473)

            body = json.dumps({"freq_khz": 10_109.073, "mode": "cw"}).encode()
            req = urllib.request.Request(base + "/set", data=body, headers={
                **headers, "Content-Type": "application/json"})
            with urllib.request.urlopen(req) as reply:
                json.load(reply)
            command = rrxp._commands.get_nowait()
            self.assertEqual(command["hz"], 10_109_073)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2.0)


class WsjtxLogTests(unittest.TestCase):
    QSO = {"host": "127.0.0.1", "call": "pa3xyz", "freq_hz": 7023500, "rst_sent": "599", "rst_rcvd": "579",
           "name": "JAN", "time_on": 1795950000000, "time_off": 1795950120000, "my_call": "ON4AMI",
           "my_grid": "JO21", "power": "100 W"}

    @staticmethod
    def _reader(buf):
        import struct
        pos = [0]

        def u(fmt):
            v = struct.unpack_from(fmt, buf, pos[0])
            pos[0] += struct.calcsize(fmt)
            return v

        def s():
            (n,) = u(">I")
            v = buf[pos[0]:pos[0] + n].decode("utf-8")
            pos[0] += n
            return v
        return u, s, pos

    def test_qso_logged_type5(self):
        import rrxp_wsjtx_log as w
        q = w.parse({**self.QSO, "port": 2237})
        buf = w.qso_logged(q)
        u, s, pos = self._reader(buf)
        self.assertEqual(u(">III"), (0xADBCCBDA, 2, 5))
        self.assertEqual(s(), "RRXPV2")
        jd, ms, spec = u(">qIB")                       # time off
        self.assertEqual((jd, ms, spec), (2461374, 11 * 3600000 + 120000, 1))
        self.assertEqual(s(), "PA3XYZ")
        s()                                            # grid
        self.assertEqual(u(">Q")[0], 7023500)
        self.assertEqual([s() for _ in range(6)], ["CW", "599", "579", "100 W", "", "JAN"])
        self.assertEqual(u(">qIB"), (2461374, 11 * 3600000, 1))   # time on
        self.assertEqual([s() for _ in range(6)], ["", "ON4AMI", "JO21", "", "", ""])
        self.assertEqual(pos[0], len(buf))

    def test_logged_adif_type12(self):
        import rrxp_wsjtx_log as w
        q = w.parse({**self.QSO, "port": 2237})
        u, s, _ = self._reader(w.logged_adif(q))
        self.assertEqual(u(">III"), (0xADBCCBDA, 2, 12))
        s()
        adif = s()
        for part in ("<call:6>PA3XYZ", "<band:3>40m", "<freq:8>7.023500", "<rst_rcvd:3>579",
                     "<qso_date:8>20261129", "<time_on:6>110000", "<station_callsign:6>ON4AMI", "<eor>"):
            self.assertIn(part, adif)

    def test_n1mm_contactinfo(self):
        import xml.dom.minidom
        import rrxp_wsjtx_log as w
        q = w.parse({**self.QSO, "port": 2333, "format": "n1mm"})
        doc = xml.dom.minidom.parseString(w.contactinfo(q))

        def tag(name):
            node = doc.getElementsByTagName(name)[0].firstChild
            return node.data if node else ""
        self.assertEqual((tag("call"), tag("band"), tag("rxfreq"), tag("mode"), tag("mycall")),
                         ("PA3XYZ", "7", "702350", "CW", "ON4AMI"))
        self.assertEqual((tag("snt"), tag("rcv"), tag("timestamp")), ("599", "579", "2026-11-29 11:00:00"))

    def test_name_qth_locator(self):
        import rrxp_wsjtx_log as w
        q = w.parse({**self.QSO, "port": 2333, "qth": "Tallinn", "grid": "ko29", "format": "n1mm"})
        adif = w.adif_record(q)
        for part in ("<name:3>JAN", "<qth:7>Tallinn", "<gridsquare:4>KO29"):
            self.assertIn(part, adif)
        xml = w.contactinfo(q).decode()
        for part in ("<qth>Tallinn</qth>", "<name>JAN</name>", "<gridsquare>KO29</gridsquare>"):
            self.assertIn(part, xml)

    def test_parse_rejects_bad_input(self):
        import rrxp_wsjtx_log as w
        for bad in ({"call": "X"}, {"call": "PA3XYZ", "port": 70000}, {"call": "PA3XYZ", "host": "a b"}):
            with self.assertRaises(ValueError):
                w.parse(bad)

    def test_endpoint_sends_udp(self):
        rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rx.bind(("127.0.0.1", 0))
        rx.settimeout(2)
        port = rx.getsockname()[1]
        handler = rrxp._WsRigctlHandler
        old = handler.allowed_origins
        handler.allowed_origins = {"https://sdr.example"}
        server = rrxp._ThreadingTCP(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}/wsjtx-log"

        def post(origin, body):
            req = urllib.request.Request(base, data=json.dumps(body).encode(), method="POST",
                                         headers={"Origin": origin, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req) as reply:
                    return reply.status, json.load(reply)
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read() or b"{}")
        try:
            self.assertEqual(post("https://evil.example", {**self.QSO, "port": port})[0], 403)
            status, reply = post("https://sdr.example", {**self.QSO, "port": port})
            self.assertEqual((status, reply["sent"]), (200, 2))
            first, second = rx.recv(4096), rx.recv(4096)
            self.assertEqual(first[8:12], b"\x00\x00\x00\x05")
            self.assertEqual(second[8:12], b"\x00\x00\x00\x0c")
            self.assertEqual(post("https://sdr.example", {"call": "X", "port": port})[0], 400)
        finally:
            handler.allowed_origins = old
            server.shutdown()
            server.server_close()
            thread.join(2.0)
            rx.close()


class WinKeyerBridgeTests(unittest.TestCase):
    class FakeSerial:
        def __init__(self, port, baud, stopbits):
            self.args = (port, baud, stopbits)
            self.written = bytearray()
            self.rx = []
            self.closed = threading.Event()
            self.lock = threading.Lock()

        def read(self, n):
            import time
            with self.lock:
                if self.rx:
                    return self.rx.pop(0)
            if self.closed.is_set():
                raise OSError("closed")
            time.sleep(0.01)
            return b""

        def write(self, data):
            self.written += data
            if data == b"\x00\x02":                      # host open -> version byte
                with self.lock:
                    self.rx.append(b"\x1f")

        def close(self):
            self.closed.set()

    @staticmethod
    def _connect(port, origin, path="/winkeyer?baud=1200&stop=2"):
        import base64
        import os
        sock = socket.create_connection(("127.0.0.1", port), timeout=3)
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
                      f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                      f"Sec-WebSocket-Version: 13\r\nOrigin: {origin}\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(1)
            if not chunk:
                break
            head += chunk
        return sock, head.split(b"\r\n", 1)[0]

    @staticmethod
    def _send(sock, payload, opcode=0x2):
        import struct
        mask = b"\x01\x02\x03\x04"
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        sock.sendall(struct.pack(">BB", 0x80 | opcode, 0x80 | len(payload)) + mask + data)

    @staticmethod
    def _recv(sock):
        b1, b2 = sock.recv(1)[0], sock.recv(1)[0]
        n = b2 & 0x7F
        data = b""
        while len(data) < n:
            data += sock.recv(n - len(data))
        return b1 & 0x0F, data

    def test_bridge_round_trip_and_origin_check(self):
        handler = rrxp._WsRigctlHandler
        saved = (handler.allowed_origins, handler.winkeyer_origins, handler.winkeyer_port,
                 handler.winkeyer_opener)
        made = []

        def opener(port, baud, stopbits):
            made.append(self.FakeSerial(port, baud, stopbits))
            return made[-1]
        handler.allowed_origins = {"http://bev.example:2305"}
        handler.winkeyer_origins = {"https://*.example"}
        handler.winkeyer_port = "COM7"
        handler.winkeyer_opener = opener
        server = rrxp._ThreadingTCP(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            sock, status = self._connect(port, "https://evil.invalid")   # *.example would match
            self.assertIn(b"403", status)
            sock.close()

            sock, status = self._connect(port, "https://k9ay.example")
            self.assertIn(b"101", status)
            op, hello = self._recv(sock)
            self.assertEqual((op, json.loads(hello)["ok"], json.loads(hello)["port"]), (1, True, "COM7"))
            self.assertEqual(made[0].args, ("COM7", 1200, 2))

            second, status2 = self._connect(port, "https://k9ay.example")
            self.assertIn(b"409", status2)                # one page at a time
            second.close()

            self._send(sock, b"\x00\x02")
            op, data = self._recv(sock)
            self.assertEqual((op, data), (2, b"\x1f"))
            self.assertEqual(bytes(made[0].written), b"\x00\x02")
            self._send(sock, b"\x03\xe8", 0x8)
            self._recv(sock)
            sock.close()
            self.assertTrue(made[0].closed.wait(2))
            for _ in range(50):                           # lock released after close
                if handler._wk_lock.acquire(blocking=False):
                    handler._wk_lock.release()
                    break
                threading.Event().wait(0.02)
            else:
                self.fail("WinKeyer lock not released")
        finally:
            (handler.allowed_origins, handler.winkeyer_origins, handler.winkeyer_port,
             handler.winkeyer_opener) = saved
            server.shutdown()
            server.server_close()
            thread.join(2.0)

    def test_origin_wildcard(self):
        pats = {"https://*.rrxp.be", "http://bev.rrxp.be:2305"}
        ok = rrxp.origin_allowed
        self.assertTrue(ok("https://k9ay.rrxp.be", pats))
        self.assertTrue(ok("https://a.b.rrxp.be/", pats))
        self.assertTrue(ok("https://rrxp.be", pats))
        self.assertTrue(ok("http://bev.rrxp.be:2305", pats))
        self.assertFalse(ok("http://k9ay.rrxp.be", pats))          # scheme must match
        self.assertFalse(ok("https://k9ay.rrxp.be:8443", pats))    # port must match
        self.assertFalse(ok("https://evilrrxp.be", pats))
        self.assertFalse(ok("https://rrxp.be.evil.com", pats))
        self.assertFalse(ok("", pats))

    def test_bridge_off_without_port(self):
        handler = rrxp._WsRigctlHandler
        saved = handler.winkeyer_port
        handler.winkeyer_port = ""
        server = rrxp._ThreadingTCP(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            sock, status = self._connect(server.server_address[1], "https://k9ay.example")
            self.assertIn(b"404", status)
            sock.close()
        finally:
            handler.winkeyer_port = saved
            server.shutdown()
            server.server_close()
            thread.join(2.0)


class RxVfoTests(unittest.TestCase):
    """1.4.6: the receive VFO from OmniRig (Vfo = PM_VFOAA/AB/BA/BB) is shown in the GUI."""

    def _poll(self, vfo_value):
        b = object.__new__(rrxp.OmniRigBackend)
        b.rig = types.SimpleNamespace(Status=b.ST_ONLINE, StatusStr="On-line")
        b._last_status = b.ST_ONLINE
        b._online_since = 0.0
        b.mode_map = {}
        b.tx_source = "off"
        b._pending = []
        b._fr_on = False
        b._fr_rx = None
        raw = {"FreqA": 7020958, "FreqB": 3649969, "Freq": 0, "Mode": 0,
               "Split": 0, "Vfo": vfo_value, "Tx": 0}
        b._prop = lambda name: raw[name]
        b._debug_raw = lambda raw: None
        b.poll(False, False)
        return [e for e in b.read() if e[0] == "rxvfo"]

    def test_rx_vfo_from_omnirig(self):
        b = rrxp.OmniRigBackend
        self.assertEqual(self._poll(b.PM_VFOBA), [("rxvfo", "B")])
        self.assertEqual(self._poll(b.PM_VFOBB), [("rxvfo", "B")])
        self.assertEqual(self._poll(b.PM_VFOAB), [("rxvfo", "A")])
        self.assertEqual(self._poll(b.PM_VFOB), [("rxvfo", "B")])
        self.assertEqual(self._poll(0), [])

    def test_fr_reply_dual_receive(self):
        b = object.__new__(rrxp.OmniRigBackend)
        b.rig_no = 1
        b._fr_rx = None
        b._fr_logged = None
        for reply, rx in (("FR0;", "A"), ("FR2;", "AB"), ("FR3;", "B"), ("FR1;", "A")):
            b._on_custom_reply(1, "FR;", reply)
            self.assertEqual(b._fr_rx, rx)
        b._on_custom_reply(2, "FR;", "FR3;")       # other rig: ignored
        self.assertEqual(b._fr_rx, "A")
        b._on_custom_reply(1, "IF;", "IF0010;")    # other command: ignored
        self.assertEqual(b._fr_rx, "A")

    def test_vfo_payload_reports_rx(self):
        old = rrxp.RX_VFO_RIG
        try:
            rrxp.set_rx_vfo(None)
            self.assertFalse(rrxp.vfo_payload()["rx_known"])
            rrxp.set_rx_vfo("B")
            p = rrxp.vfo_payload()
            self.assertEqual((p["rx_vfo"], p["rx_known"]), ("B", True))
        finally:
            rrxp.set_rx_vfo(old)


class OmniRigRttyModeTests(unittest.TestCase):
    """1.4.15: OmniRig reports RTTY as DIG_U/DIG_L; the Yaesu MD0; reply tells RTTY and PKT apart."""

    def _backend(self):
        b = object.__new__(rrxp.OmniRigBackend)
        b.rig_no = 1
        b.sent = []
        b.rig = types.SimpleNamespace(Status=b.ST_ONLINE, StatusStr="On-line",
                                      SendCustomCommand=lambda c, n, e: b.sent.append(c))
        b._last_status = b.ST_ONLINE
        b._online_since = 0.0
        b.tx_source = "off"
        b._pending = []
        b._fr_on = False
        b._fr_rx = None
        b._md_on = True
        b._md_next = 0.0
        b._md_mode = None
        b._md_ts = 0.0
        b._md_logged = None
        b._mode_raw = None
        b._mode_raw_ts = 0.0
        b.mode_map = {b.PM_SSB_U: "usb", b.PM_DIG_U: "data-u", b.PM_DIG_L: "data-l"}
        b.to_pm = {"usb": b.PM_SSB_U, "data-u": b.PM_DIG_U, "data-l": b.PM_DIG_L,
                   "rtty": b.PM_DIG_L, "rtty-r": b.PM_DIG_U}
        b.raw = {"FreqA": 14080000, "FreqB": 0, "Freq": 0, "Mode": b.PM_DIG_U, "Split": 0, "Vfo": 0, "Tx": 0}
        b._prop = lambda name: b.raw[name]
        b._debug_raw = lambda raw: None
        return b

    def _modes(self, b):
        b.poll(False, True)
        return [e[1] for e in b.read() if e[0] == "mode"]

    def test_rtty_usb_and_lsb_from_md_reply(self):
        b = self._backend()
        self.assertEqual(self._modes(b), [])            # DIG: wait for the rig's answer
        self.assertIn("MD0;", b.sent)
        b._on_custom_reply(1, "MD0;", "MD09;")          # RTTY-USB
        self.assertEqual(self._modes(b), ["rtty-r"])
        b.raw["Mode"] = b.PM_DIG_L
        self.assertEqual(self._modes(b), [])
        b._on_custom_reply(1, "MD0;", "MD06;")          # RTTY-LSB
        self.assertEqual(self._modes(b), ["rtty"])
        b.raw["Mode"] = b.PM_DIG_U
        self._modes(b)
        b._on_custom_reply(1, "MD0;", "MD0C;")          # PKT-USB stays data-u
        self.assertEqual(self._modes(b), ["data-u"])
        b.raw["Mode"] = b.PM_SSB_U                      # not DIG: OmniRig's mode, no waiting
        self.assertEqual(self._modes(b), ["usb"])

    def test_set_rtty_mode_sends_md(self):
        b = self._backend()
        self.assertTrue(b.set_mode("rtty-r"))
        self.assertTrue(b.set_mode("rtty"))
        self.assertEqual(b.sent, ["MD09;", "MD06;"])
        b._md_on = False                                 # no MD support: falls back to DIG
        b.rig.Mode = 0
        self.assertTrue(b.set_mode("rtty-r"))
        self.assertEqual(b.rig.Mode, b.PM_DIG_U)

    def test_set_pkt_mode_sends_md(self):
        # 1.4.17: PKT-L / PKT-U straight to the rig (FTDX-9000: 8 = PKT-L, C = PKT-U)
        b = self._backend()
        self.assertTrue(b.set_mode("data-l"))
        self.assertTrue(b.set_mode("data-u"))
        self.assertEqual(b.sent, ["MD08;", "MD0C;"])

    def test_rtty_request_not_dropped_as_sdr_echo(self):
        old_state, old_w = dict(rrxp._state), rrxp.MODE_WRITABLE
        try:
            rrxp.MODE_WRITABLE = False
            for cur, req in (("data-u", "rtty-r"), ("usb", "rtty-r"), ("data-l", "rtty"), ("lsb", "rtty")):
                rrxp.set_state(mode=cur)
                rrxp.request_mode(req, "rigctl")
                self.assertEqual(rrxp.get_state()["mode"], req, f"{cur} -> {req}")
            for cur, req, src in (("rtty-r", "data-u", "ws-cat-1"), ("rtty", "data-l", "rigctld"),
                                  ("data-u", "usb", "ws-cat-1")):   # RRXPV2: RTTY -> DIGI, DIGI -> USB
                rrxp.set_state(mode=cur)
                rrxp.request_mode(req, src)
                self.assertEqual(rrxp.get_state()["mode"], req, f"{src}: {cur} -> {req}")
            rrxp.set_state(mode="rtty-r")
            rrxp.request_mode("usb", "http")         # SDR echo in USB while the rig is in RTTY-USB: ignored
            self.assertEqual(rrxp.get_state()["mode"], "rtty-r")
            self.assertEqual((rrxp.sdr_mode("rtty-r"), rrxp.sdr_mode("rtty")), ("usb", "lsb"))
        finally:
            rrxp._state.clear(); rrxp._state.update(old_state); rrxp.MODE_WRITABLE = old_w

    def test_md_reply_other_rig_ignored(self):
        b = self._backend()
        b._on_custom_reply(2, "MD0;", "MD09;")
        self.assertIsNone(b._md_mode)



class DashboardModeButtonTests(unittest.TestCase):
    """1.4.16: dashboard RTTY and PKT buttons reach the rig."""

    def setUp(self):
        while not rrxp._commands.empty():
            rrxp._commands.get_nowait()

    def test_pkt_from_usb_is_not_an_sdr_echo(self):
        rrxp.set_state(freq_khz=14_074.0, mode="usb")
        with mock.patch.object(rrxp, "MODE_WRITABLE", True):
            self.assertTrue(rrxp.request_mode("data-u", "gui"))
        self.assertEqual(rrxp._commands.get_nowait()["mode"], "data-u")

    def test_sdr_usb_echo_still_ignored_in_data_mode(self):
        rrxp.set_state(freq_khz=14_074.0, mode="data-u")
        with mock.patch.object(rrxp, "MODE_WRITABLE", True):
            self.assertFalse(rrxp.request_mode("usb", "http"))

    def test_gui_buttons_present(self):
        from pathlib import Path
        html = (Path(rrxp.__file__).resolve().parent / "rrxp_gui.html").read_text(encoding="utf-8")
        for m in ("rtty", "rtty-r", "data-l", "data-u"):
            self.assertIn(f"mode('{m}')", html)


class RC28Tests(unittest.TestCase):
    """Icom RC-28 (1.4.19): dial tunes from the last target, INI actions, step cycle."""

    def setUp(self):
        while not rrxp._commands.empty():
            rrxp._commands.get_nowait()
        rrxp._rc28_target.update(hz=None, until=0.0)
        rrxp.set_state(freq_khz=7074.0)

    def _drain(self):
        out = []
        while not rrxp._commands.empty():
            out.append(rrxp._commands.get_nowait())
        return out

    def test_fast_turns_build_on_last_target(self):
        rrxp.rc28_tune(10)
        rrxp.rc28_tune(10)
        rrxp.rc28_tune(-5)
        hz = [c["hz"] for c in self._drain() if c["action"] == "active_freq"]
        self.assertEqual(hz, [7_074_010, 7_074_020, 7_074_015])
        self.assertEqual(rrxp.get_state()["freq_khz"], 7074.015)

    def test_second_vfo_delta(self):
        rrxp.rc28_tune_b(50)
        self.assertEqual(self._drain(), [{"action": "opp_delta", "delta": 50, "step": 1}])

    def test_cycle_step_wraps(self):
        old = rrxp._step_index
        try:
            rrxp._step_index = len(rrxp.STEP_SIZES) - 1
            self.assertEqual(rrxp.cycle_step(), rrxp.STEP_SIZES[0])
        finally:
            rrxp._step_index = old

    def test_ini_actions_and_unknown_fallback(self):
        cfg = configparser.ConfigParser()
        cfg.read_dict({"rc28": {"tx": "usb", "f1": "bogus", "reverse": "yes"}})
        with self.assertLogs(rrxp.LOG, "WARNING"):
            ctrl = rrxp.make_rc28_controller(cfg)
        self.assertEqual(ctrl.actions, {"tx": "usb", "f1": "step_cycle", "f2": "vfo_b"})
        self.assertEqual(ctrl.sign, -1)

    def test_rc28_mode_cycle_includes_cw_r(self):
        old = rrxp.MODE_WRITABLE
        try:
            rrxp.MODE_WRITABLE = True
            seen = []
            rrxp.set_state(mode="usb")
            for _ in range(5):
                rrxp.rc28_hooks()["cycle_mode"]()
                seen.append(rrxp.get_state()["mode"])
            self.assertEqual(seen, ["cw", "cw-r", "data-u", "lsb", "usb"])
            modes = [c["mode"] for c in self._drain() if c["action"] == "set_mode"]
            self.assertEqual(modes, seen)
        finally:
            rrxp.MODE_WRITABLE = old
            self._drain()

    def test_omnirig_cw_and_cw_r(self):
        self.assertEqual(rrxp.OmniRigBackend.PM_CW_U, 0x00800000)
        self.assertEqual(rrxp.OmniRigBackend.PM_CW_L, 0x01000000)

    def test_rc28_mode_request_reaches_rig(self):
        old = rrxp.MODE_WRITABLE
        try:
            rrxp.MODE_WRITABLE = True
            rrxp.set_state(mode="data-u")
            self.assertTrue(rrxp.request_mode("usb", "rc28"))
        finally:
            rrxp.MODE_WRITABLE = old
            self._drain()


class RrxpPageModeTests(unittest.TestCase):
    """1.4.21: mode from an RRXP page (CAT WebSocket) reached the rig only with
    accept_client_mode = yes; with 'no' the page got RPRT 0 and nothing happened."""

    def _drain(self):
        out = []
        while True:
            try:
                out.append(rrxp._commands.get_nowait())
            except Exception:
                return out

    def _run(self, source, accept):
        old = (rrxp.MODE_WRITABLE, rrxp.ACCEPT_CLIENT_MODE)
        try:
            rrxp.MODE_WRITABLE, rrxp.ACCEPT_CLIENT_MODE = True, accept
            self._drain()
            rrxp.set_state(mode="cw-r")
            self.assertEqual(rrxp.Rigctl(False, source).execute(";M LSB 0"),
                             "set_mode: LSB 0;RPRT 0\n")
            return [c["mode"] for c in self._drain() if c["action"] == "set_mode"]
        finally:
            rrxp.MODE_WRITABLE, rrxp.ACCEPT_CLIENT_MODE = old
            rrxp.set_state(mode="usb")

    def test_rrxp_page_mode_reaches_rig_even_with_client_mode_off(self):
        self.assertEqual(self._run("ws-cat-1", False), ["lsb"])

    def test_rigctld_client_still_respects_client_mode_off(self):
        self.assertEqual(self._run("rigctld", False), [])
        self.assertEqual(self._run("rigctld", True), ["lsb"])


if __name__ == "__main__":
    unittest.main()
