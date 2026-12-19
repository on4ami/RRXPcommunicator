"""Rotator for the K9AY / Beverages pages (1.4.27): rotctld TCP, PstRotator UDP,
the /rotator WebSocket and the page script that picks the closest direction."""
from __future__ import annotations

import ast
import base64
import configparser
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import types
import unittest
import importlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    import serial  # noqa: F401
except ImportError:
    serial = types.ModuleType("serial")
    serial.Serial = object
    serial.PARITY_NONE = "N"
    serial.PARITY_EVEN = "E"
    serial.PARITY_ODD = "O"
    sys.modules["serial"] = serial
for name, attr in (("tmate2_display_driver", "TMate2Display"), ("dxcluster_client", "DXClusterClient")):
    if name not in sys.modules:
        mod = types.ModuleType(name)
        setattr(mod, attr, object)
        sys.modules[name] = mod

import rrxp_rotator as rot  # noqa: E402

rrxp = importlib.import_module("rrxp_communicator")


def free_port(kind=socket.SOCK_STREAM) -> int:
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def cfg_for(**rotator) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser()
    cfg.read_dict({"rotator": {"enabled": "yes", **{k: str(v) for k, v in rotator.items()}}})
    return cfg


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.hub = rot.RotatorHub()
        self.p = rot.RotctlProtocol(self.hub)

    def test_set_and_get(self):
        self.assertEqual(self.p.execute("P 135.0 0.0"), ("RPRT 0\n", False))
        self.assertEqual(self.hub.target, 135.0)
        self.assertEqual(self.p.execute("p")[0], "135.000000\n0.000000\n")
        self.assertEqual(self.p.execute("\\set_pos 370 0")[0], "RPRT 0\n")
        self.assertEqual(self.hub.target, 10.0)
        self.assertEqual(self.p.execute("P -90 0")[0], "RPRT 0\n")
        self.assertEqual(self.hub.target, 270.0)

    def test_position_is_what_the_page_chose(self):
        self.p.execute("P 100 0")
        self.hub.report(90, "rx090", "k9ay.rrxp.be")
        self.assertEqual(self.p.execute("p")[0], "90.000000\n0.000000\n")
        self.assertIn("Azimuth: 90.000000", self.p.execute("+\\get_pos")[0])

    def test_misc_commands(self):
        self.assertEqual(self.p.execute("S")[0], "RPRT 0\n")
        self.assertEqual(self.p.execute("P")[0], "RPRT -1\n")
        self.assertEqual(self.p.execute("P abc 0")[0], "RPRT -1\n")
        self.assertEqual(self.p.execute("X")[0], "RPRT -4\n")
        self.assertTrue(self.p.execute("q")[1])
        self.assertTrue(self.p.execute("\\dump_state")[0].startswith("1\n"))

    def test_pst_parse(self):
        self.assertEqual(rot.pst_parse("<PST><AZIMUTH>225</AZIMUTH></PST>"), ("az", 225.0))
        self.assertEqual(rot.pst_parse("<PST><AZIMUTH>45.5</AZIMUTH></PST>"), ("az", 45.5))
        self.assertEqual(rot.pst_parse("<PST>AZ?</PST>"), ("query", None))
        self.assertEqual(rot.pst_parse("<PST><STOP>1</STOP></PST>"), (None, None))

    def test_rig_port_conflict(self):
        cfg = cfg_for(rotctld_port=4533)
        cfg.read_dict({"rig": {"backend": "rigctld", "rigctld_addr": "127.0.0.1:4533"}})
        self.assertTrue(rot._rig_uses_port(cfg, 4533))
        cfg["rig"]["backend"] = "omnirig"
        self.assertFalse(rot._rig_uses_port(cfg, 4533))


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.hub = rot.RotatorHub()
        self.tcp, self.udp, self.reply = free_port(), free_port(socket.SOCK_DGRAM), free_port(socket.SOCK_DGRAM)
        self.servers = rot.start_rotator_servers(
            cfg_for(rotctld_port=self.tcp, pstrotator_port=self.udp, pstrotator_reply_port=self.reply),
            self.hub)
        self.assertEqual(len(self.servers), 2)

    def tearDown(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()

    def test_rotctld_tcp(self):
        with socket.create_connection(("127.0.0.1", self.tcp), timeout=3) as c:
            c.sendall(b"P 200 0\np\n")
            data = b""
            while data.count(b"\n") < 3:
                data += c.recv(256)
        self.assertEqual(data, b"RPRT 0\n200.000000\n0.000000\n")
        self.assertEqual(self.hub.target, 200.0)

    def test_pstrotator_udp(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx, \
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx:
            rx.bind(("127.0.0.1", self.reply))
            rx.settimeout(3)
            tx.sendto(b"<PST><AZIMUTH>315</AZIMUTH></PST>", ("127.0.0.1", self.udp))
            deadline = time.time() + 3
            while self.hub.target != 315.0 and time.time() < deadline:
                time.sleep(0.02)
            self.assertEqual(self.hub.target, 315.0)
            tx.sendto(b"<PST>AZ?</PST>", ("127.0.0.1", self.udp))
            self.assertEqual(rx.recv(64), b"AZ:315\r")

    def test_repeated_connections_logged_once(self):
        rot._RotctldHandler._seen_hosts.clear()
        with self.assertLogs("rotator", level="DEBUG") as cm:
            for _ in range(5):
                with socket.create_connection(("127.0.0.1", self.tcp), timeout=3) as c:
                    c.sendall(b"p\n")
                    c.recv(64)
            time.sleep(0.2)
        info = [r for r in cm.records if r.levelname == "INFO" and "rotctld client" in r.getMessage()]
        self.assertEqual(len(info), 1)

    def test_disabled(self):
        cfg = cfg_for(rotctld_port=free_port())
        cfg["rotator"]["enabled"] = "no"
        self.assertEqual(rot.start_rotator_servers(cfg, self.hub), [])


def ws_connect(port: int, path: str, origin: str) -> socket.socket:
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
               f"Origin: {origin}\r\n\r\n").encode())
    head = b""
    while b"\r\n\r\n" not in head:
        head += s.recv(1)
    if b" 101 " not in head.split(b"\r\n")[0]:
        raise ConnectionError(head.decode())
    return s


def ws_send(s, text: str):
    p, mask = text.encode(), os.urandom(4)
    s.sendall(struct.pack(">BB", 0x81, 0x80 | len(p)) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(p)))


def ws_recv(s) -> dict:
    b1, b2 = s.recv(2)
    n = b2 & 0x7F
    if n == 126:
        n = struct.unpack(">H", s.recv(2))[0]
    data = b""
    while len(data) < n:
        data += s.recv(n - len(data))
    return json.loads(data)


class WebSocketTests(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        cfg = configparser.ConfigParser()
        cfg.read_dict({"rigctld": {"enabled": "no"},
                       "wsrigctl": {"port": str(self.port), "allowed_origins": "http://bev.rrxp.be:2305"},
                       "winkeyer": {"allowed_origins": "https://*.rrxp.be"}})
        self.servers = rrxp.start_rigctl_servers(cfg)
        rrxp.rrxp_rotator.HUB.target = None

    def tearDown(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()

    def test_heading_to_page_and_position_back(self):
        hub = rrxp.rrxp_rotator.HUB
        s = ws_connect(self.port, "/rotator", "https://beverages.rrxp.be")
        try:
            hello = ws_recv(s)
            self.assertEqual(hello["type"], "hello")
            hub.set_target(130, "test")
            m = ws_recv(s)
            self.assertEqual((m["type"], m["az"]), ("az", 130.0))
            ws_send(s, json.dumps({"type": "pos", "az": 135, "rx": "rx135"}))
            deadline = time.time() + 3
            while hub.pos != 135.0 and time.time() < deadline:
                time.sleep(0.02)
            self.assertEqual(hub.position(), 135.0)
            self.assertEqual(hub.pos_rx, "rx135")
            dirs = rrxp.services_payload()["rrxp_directions"]
            self.assertEqual([(d["page"], d["az"], d["rx"]) for d in dirs],
                             [("beverages.rrxp.be", 135.0, "rx135")])
        finally:
            s.close()
        deadline = time.time() + 3
        while hub.page_directions() and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(hub.page_directions(), [])

    def test_services_list(self):
        keys = [x["key"] for x in rrxp.services_payload()["services"]]
        self.assertIn("wsrigctl", keys)

    def test_foreign_origin_refused(self):
        with self.assertRaises(ConnectionError):
            ws_connect(self.port, "/rotator", "https://evil.example")


GUI_SRC = (ROOT / "rrxp_gui.py").read_text(encoding="utf-8-sig")


def rotator_js() -> str:
    for n in ast.parse(GUI_SRC).body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "ROTATOR_JS":
            return n.value.value
    raise AssertionError("ROTATOR_JS not found")


NODE_HARNESS = r"""
const sent = {page: [], comm: []}; let comm = null, page = null;
class FakeWS {
  constructor(url){ this.url = url; this.readyState = 1; this.listeners = [];
    if (url.indexOf('127.0.0.1') >= 0) { comm = this; setTimeout(() => this.onopen && this.onopen(), 0); } else page = this; }
  addEventListener(t, f){ if (t === 'message') this.listeners.push(f); }
  send(d){ (this === comm ? sent.comm : sent.page).push(JSON.parse(d)); }
}
global.window = global; global.WebSocket = FakeWS;
global.location = {origin: 'https://beverages.rrxp.be', host: 'beverages.rrxp.be'};
const RECEIVERS = %RX%;
global.fetch = () => Promise.resolve({headers: {get: () => 'application/json'},
  clone(){ return {json: () => Promise.resolve({receivers: RECEIVERS})}; }});
eval(%JS%);
(async () => {
  await fetch('/api/config');
  const ws = new WebSocket('wss://beverages.rrxp.be/ws');
  ws.send(JSON.stringify({cmd: 'ping', t: 1}));
  await new Promise(r => setTimeout(r, 10));
  for (const ev of [{type: 'users', enabled_rx: %EN%}]) ws.listeners.forEach(f => f({data: JSON.stringify(ev)}));
  for (const az of %AZ%) comm.onmessage({data: JSON.stringify({type: 'az', az})});
  ws.listeners.forEach(f => f({data: JSON.stringify({type: 'state', channels: [{rx: 'rx270'}]})}));
  await new Promise(r => setTimeout(r, 10));
  console.log(JSON.stringify(sent));
})();
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PageScriptTests(unittest.TestCase):
    def run_js(self, receivers, azimuths, enabled=None):
        cfg = {"url": "ws://127.0.0.1:4531/rotator", "origins": ["https://*.rrxp.be"]}
        js = rotator_js().replace("%CFG%", json.dumps(cfg))
        src = (NODE_HARNESS.replace("%JS%", json.dumps(js)).replace("%RX%", json.dumps(receivers))
               .replace("%AZ%", json.dumps(azimuths)).replace("%EN%", json.dumps(enabled)))
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(src)
        try:
            out = subprocess.run(["node", f.name], capture_output=True, text=True, timeout=20)
        finally:
            os.unlink(f.name)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    BEV = [{"id": f"rx{d:03d}", "direction": d, "beverage": "B"} for d in range(0, 360, 45)]
    K9 = [{"id": f"rx{d:03d}", "direction": d, "beverage": "K9AY"} for d in range(0, 360, 90)]

    def test_beverages_closest_of_8(self):
        sent = self.run_js(self.BEV, [130, 350, 22, 23])
        self.assertEqual([m["rx"] for m in sent["page"] if m["cmd"] == "tune"],
                         ["rx135", "rx000", "rx000", "rx045"])
        self.assertTrue(all(m == {"cmd": "tune", "ch": 0, "rx": m["rx"]}
                            for m in sent["page"] if m["cmd"] == "tune"))
        pos = [m for m in sent["comm"] if m["type"] == "pos"]
        self.assertEqual((pos[0]["az"], pos[0]["name"]), (135, "B"))
        self.assertEqual(pos[-1]["rx"], "rx270")          # direction from the page state

    def test_k9ay_closest_of_4(self):
        sent = self.run_js(self.K9, [130, 140, 300])
        self.assertEqual([m["rx"] for m in sent["page"] if m["cmd"] == "tune"],
                         ["rx090", "rx180", "rx270"])

    def test_only_enabled_directions(self):
        sent = self.run_js(self.BEV, [100], enabled=["rx000", "rx180"])
        self.assertEqual([m["rx"] for m in sent["page"] if m["cmd"] == "tune"], ["rx180"])


if __name__ == "__main__":
    unittest.main()
