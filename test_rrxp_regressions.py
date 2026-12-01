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


if __name__ == "__main__":
    unittest.main()
