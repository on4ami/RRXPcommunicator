"""Virtual rotator for the RRXP receive antennas (1.4.27).

A logger or rotator program (N1MM, Log4OM, DXLog, a station web app, ...) can
"turn a rotator" called RRXP communicator. RRXP communicator pretends to be

  * Hamlib rotctld   on TCP  127.0.0.1:4533 (P / p / S / K / _ / dump_state)
  * PstRotator       on UDP  127.0.0.1:12000 (<PST><AZIMUTH>123</AZIMUTH></PST>,
                     <PST>AZ?</PST> answered with "AZ:123" to port + 1)

and passes the heading to the RRXP pages (k9ay.rrxp.be, beverages.rrxp.be)
open in the built-in browser. Those pages connect to
ws://127.0.0.1:<wsrigctl port>/rotator and pick the receive direction that is
closest to the heading (Beverages: 8 directions every 45 deg, K9AY: 4 every
90 deg). The page reports the direction it chose; rotctld "p" and
PstRotator "AZ?" answer with that direction, so the logger shows where the
antenna really listens.

Python 3.8 compatible (Windows 7 edition uses the same file).
"""
from __future__ import annotations

import configparser
import json
import logging
import os
import re
import socket
import socketserver
import threading
import time
from typing import Optional, Tuple

LOG = logging.getLogger("rotator")

ROTATOR_WS_PATH = "/rotator"
DEFAULT_ROTCTLD_PORT = 4533
DEFAULT_PST_PORT = 12000


def norm_az(value) -> float:
    """Heading in degrees, 0 <= az < 360. Raises ValueError for junk."""
    az = float(str(value).strip().replace(",", "."))
    if az != az or az in (float("inf"), float("-inf")):
        raise ValueError("not a number")
    return az % 360.0


class RotatorHub:
    """Shared state: the heading asked for and the direction the page chose."""

    def __init__(self):
        self._cond = threading.Condition()
        self.target: Optional[float] = None
        self.seq = 0
        self.source = ""
        self.pos: Optional[float] = None
        self.pos_rx = ""
        self.pos_page = ""
        self.pos_ts = 0.0
        self.clients = 0
        self.pages: dict = {}           # connection id -> direction that page listens on
        self._conn = 0

    def set_target(self, az, source: str = "") -> float:
        az = norm_az(az)
        with self._cond:
            self.target = az
            self.seq += 1
            self.source = source
            self._cond.notify_all()
        LOG.info("%s -> %.0f deg", source or "?", az)
        return az

    def wait_change(self, seq: int, timeout: float) -> Tuple[int, Optional[float]]:
        with self._cond:
            if self.seq == seq:
                self._cond.wait(timeout)
            return self.seq, self.target

    def report(self, az, rx: str = "", page: str = "", conn: Optional[int] = None,
               name: str = "") -> None:
        try:
            az = norm_az(az)
        except (TypeError, ValueError):
            return
        with self._cond:
            changed = self.pos != az or self.pos_rx != rx
            self.pos, self.pos_rx, self.pos_page, self.pos_ts = az, rx, page, time.time()
            if conn is not None and conn in self.pages:
                self.pages[conn].update(az=az, rx=rx, name=name, page=page or self.pages[conn]["page"],
                                        ts=self.pos_ts)
        if changed:
            LOG.info("%s listens at %.0f deg%s", page or "RRXP page", az,
                     f" ({rx})" if rx else "")

    def position(self) -> float:
        """Direction the page chose; before any report the heading asked for."""
        with self._cond:
            if self.pos is not None:
                return self.pos
            return self.target if self.target is not None else 0.0

    def open_page(self, page: str) -> int:
        with self._cond:
            self._conn += 1
            self.clients += 1
            self.pages[self._conn] = {"page": page, "az": None, "rx": "", "name": "", "ts": 0.0}
            return self._conn

    def close_page(self, conn: int) -> None:
        with self._cond:
            self.clients -= 1
            self.pages.pop(conn, None)

    def page_directions(self) -> list:
        """One entry per RRXP page open in the built-in browser:
        {"page": "beverages.rrxp.be", "az": 135.0, "rx": "rx135", "name": "..."}"""
        with self._cond:
            return [dict(p) for _, p in sorted(self.pages.items())]

    def status(self) -> dict:
        with self._cond:
            return {"target": self.target, "position": self.pos, "rx": self.pos_rx,
                    "page": self.pos_page, "source": self.source, "pages": self.clients}


HUB = RotatorHub()


# --------------------------------------------------------------------------- #
# Hamlib rotctld (TCP)
# --------------------------------------------------------------------------- #
_LONG = {
    "set_pos": "P", "get_pos": "p", "stop": "S", "park": "K", "move": "M",
    "get_info": "_", "dump_state": "dump_state", "dump_caps": "1", "reset": "R",
    "quit": "q", "exit": "q",
}


class RotctlProtocol:
    """Hamlib rotctld text protocol, enough for loggers and rotator panels."""

    def __init__(self, hub: RotatorHub = HUB, source: str = "rotctld"):
        self.hub = hub
        self.source = source

    def execute(self, line: str) -> Tuple[str, bool]:
        """Answer for one command line, and whether the client asked to quit."""
        line = line.strip()
        if not line:
            return "", False
        ext = ""
        if line[0] in "+;|,":                       # extended response
            ext, line = line[0], line[1:].lstrip()
        parts = line.split()
        cmd, args = parts[0], parts[1:]
        if cmd.startswith("\\"):
            cmd = _LONG.get(cmd[1:].lower(), cmd)
        name = {"P": "set_pos", "p": "get_pos", "S": "stop", "K": "park", "M": "move",
                "_": "get_info", "1": "dump_caps", "R": "reset"}.get(cmd, cmd.lstrip("\\"))
        if cmd in ("q", "Q"):
            return "", True
        if cmd == "P":
            if not args:
                return self._rprt(ext, name, -1), False
            try:
                self.hub.set_target(args[0], self.source)
            except ValueError:
                return self._rprt(ext, name, -1), False
            return self._rprt(ext, name, 0), False
        if cmd == "p":
            az = self.hub.position()
            if ext:
                return (f"get_pos:\nAzimuth: {az:.6f}\nElevation: 0.000000\nRPRT 0\n"), False
            return f"{az:.6f}\n0.000000\n", False
        if cmd in ("S", "K", "M", "R"):
            return self._rprt(ext, name, 0), False
        if cmd == "_":
            return ("get_info:\nInfo: RRXP communicator\nRPRT 0\n" if ext
                    else "RRXP communicator\n"), False
        if cmd == "dump_state":
            # Protocol version 1: min_az, max_az, min_el, max_el.
            return "1\n0.000000\n360.000000\n0.000000\n0.000000\n", False
        if cmd == "1":
            return ("Model name:\tRRXP communicator\nMfg name:\tRRXP\n"
                    "Min Azimuth:\t0.00\nMax Azimuth:\t360.00\n"
                    "Min Elevation:\t0.00\nMax Elevation:\t0.00\n"), False
        return self._rprt(ext, name, -4), False      # not implemented

    @staticmethod
    def _rprt(ext: str, name: str, code: int) -> str:
        return (f"{name}:\nRPRT {code}\n" if ext else f"RPRT {code}\n")


class _RotctldHandler(socketserver.StreamRequestHandler):
    proto: RotctlProtocol = None
    # Loggers often open a new connection for every poll (every few seconds),
    # so connect / close is only logged at INFO the first time a host is seen
    # (1.4.29); every connection is in the debug log.
    _seen_hosts: set = set()
    _seen_lock = threading.Lock()

    def handle(self):
        peer = "%s:%d" % self.client_address[:2]
        host = self.client_address[0]
        with self._seen_lock:
            first = host not in self._seen_hosts
            self._seen_hosts.add(host)
        if first:
            LOG.info("rotctld client %s connected (further connects from %s only in the debug log)",
                     peer, host)
        else:
            LOG.debug("rotctld client %s", peer)
        try:
            for raw in self.rfile:
                text = raw.decode("ascii", "ignore")
                quit_ = False
                out = []
                for line in re.split(r"[\r\n]+", text):
                    resp, quit_ = self.proto.execute(line)
                    out.append(resp)
                    if quit_:
                        break
                data = "".join(out)
                if data:
                    self.wfile.write(data.encode("ascii"))
                    self.wfile.flush()
                if quit_:
                    break
        except (ConnectionError, OSError):
            pass
        LOG.debug("rotctld client closed %s", peer)


# On Windows SO_REUSEADDR lets a second program bind the same port and steal
# traffic from a real rotctld.exe / PstRotator, so it stays off there.
_REUSE = os.name != "nt"


class _TCP(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = _REUSE


# --------------------------------------------------------------------------- #
# PstRotator (UDP)
# --------------------------------------------------------------------------- #
_PST_AZ = re.compile(r"<AZIMUTH>\s*([-+]?\d+(?:[.,]\d+)?)\s*</AZIMUTH>", re.I)
_PST_QUERY = re.compile(r"\bAZ\?", re.I)


def pst_parse(text: str):
    """('az', 123.0), ('query', None) or (None, None) for one UDP datagram."""
    m = _PST_AZ.search(text)
    if m:
        return "az", norm_az(m.group(1))
    if _PST_QUERY.search(text):
        return "query", None
    return None, None


class _PstHandler(socketserver.BaseRequestHandler):
    hub: RotatorHub = HUB
    reply_port: int = DEFAULT_PST_PORT + 1

    def handle(self):
        data, sock = self.request
        text = data.decode("ascii", "ignore")
        try:
            kind, az = pst_parse(text)
        except ValueError:
            LOG.warning("PstRotator: bad azimuth in %r", text[:80])
            return
        if kind == "az":
            self.hub.set_target(az, "PstRotator UDP")
        elif kind == "query":
            reply = ("AZ:%d\r" % (int(round(self.hub.position())) % 360)).encode("ascii")
            try:
                sock.sendto(reply, (self.client_address[0], self.reply_port))
            except OSError as exc:
                LOG.warning("PstRotator: cannot answer %s:%d (%s)",
                            self.client_address[0], self.reply_port, exc)


class _UDP(socketserver.ThreadingMixIn, socketserver.UDPServer):
    daemon_threads = True
    allow_reuse_address = _REUSE


# --------------------------------------------------------------------------- #
# Startup
# --------------------------------------------------------------------------- #
def _rig_uses_port(cfg: configparser.ConfigParser, port: int) -> bool:
    """True when the rigctld rig backend talks to Hamlib rigctld on this local port."""
    if not cfg.has_section("rig"):
        return False
    if (cfg.get("rig", "backend", fallback="") or "").strip().lower() != "rigctld":
        return False
    addr = (cfg.get("rig", "rigctld_addr", fallback="127.0.0.1:4533") or "").strip()
    host, _, p = addr.rpartition(":")
    if not host:
        host, p = ("127.0.0.1", addr) if addr.isdigit() else (addr or "127.0.0.1", "4533")
    host = host.strip("[]") or "127.0.0.1"
    try:
        rig_port = int(p or 4533)
    except ValueError:
        return False
    return rig_port == port and host in ("127.0.0.1", "localhost", "0.0.0.0", "::1")


def start_rotator_servers(cfg: configparser.ConfigParser, hub: RotatorHub = HUB) -> list:
    """Start the rotctld TCP and PstRotator UDP listeners from [rotator]."""
    servers = []
    if not cfg.getboolean("rotator", "enabled", fallback=True):
        return servers
    host = cfg.get("rotator", "host", fallback="127.0.0.1").strip() or "127.0.0.1"

    port = cfg.getint("rotator", "rotctld_port", fallback=DEFAULT_ROTCTLD_PORT)
    if port and _rig_uses_port(cfg, port):
        LOG.warning("rotator: rotctld port %d is the Hamlib rigctld port of the rig backend - "
                    "rotctld server off. Set [rotator] rotctld_port to another port.", port)
        port = 0
    if port:
        _RotctldHandler.proto = RotctlProtocol(hub)
        try:
            srv = _TCP((host, port), _RotctldHandler)
            threading.Thread(target=srv.serve_forever, name="rotctld", daemon=True).start()
            servers.append(srv)
            LOG.info("rotator: Hamlib rotctld server on %s:%d", host, port)
        except OSError as exc:
            LOG.error("rotator: cannot open rotctld TCP %s:%d (%s) - is Hamlib rotctld.exe "
                      "already running?", host, port, exc)

    port = cfg.getint("rotator", "pstrotator_port", fallback=DEFAULT_PST_PORT)
    if port:
        _PstHandler.hub = hub
        _PstHandler.reply_port = cfg.getint("rotator", "pstrotator_reply_port", fallback=port + 1)
        try:
            srv = _UDP((host, port), _PstHandler)
            threading.Thread(target=srv.serve_forever, name="pstrotator", daemon=True).start()
            servers.append(srv)
            LOG.info("rotator: PstRotator UDP on %s:%d (answers to port %d)", host, port,
                     _PstHandler.reply_port)
        except OSError as exc:
            LOG.error("rotator: cannot open PstRotator UDP %s:%d (%s) - is PstRotator "
                      "already running?", host, port, exc)
    return servers


# --------------------------------------------------------------------------- #
# WebSocket /rotator (served by the CAT WebSocket server)
# --------------------------------------------------------------------------- #
def serve_page(hub: RotatorHub, recv_frame, send_text, origin: str = "") -> None:
    """Talk to one RRXP page until it disconnects.

    recv_frame() -> (fin, opcode, payload) blocks for the next frame;
    send_text(str) sends one text frame. Server -> page:
      {"type": "hello", "az": 135.0, "seq": 7} on connect (current heading, not applied)
      {"type": "az", "az": 135.0, "seq": 8}   new heading asked for
    Page -> server:
      {"type": "pos", "az": 135, "rx": "rx135"} direction it chose
    """
    stop = threading.Event()
    lock = threading.Lock()

    def send(obj):
        with lock:
            send_text(json.dumps(obj))

    def pump():
        seq, az = hub.wait_change(-1, 0)
        try:
            send({"type": "hello", "az": az, "seq": seq})
            while not stop.is_set():
                new_seq, az = hub.wait_change(seq, 1.0)
                if new_seq != seq:
                    seq = new_seq
                    if az is not None:
                        send({"type": "az", "az": az, "seq": seq})
        except OSError:
            stop.set()

    host = re.sub(r"^https?://", "", origin or "").split("/")[0]
    conn = hub.open_page(host)
    LOG.info("rotator: RRXP page connected (%s)", origin or "no origin")
    t = threading.Thread(target=pump, name="rotator-ws", daemon=True)
    t.start()
    try:
        while not stop.is_set():
            fin, op, data = recv_frame()
            if op == 0x8:
                break
            if op != 0x1 or not data:
                continue
            try:
                msg = json.loads(data.decode("utf-8", "ignore"))
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "pos":
                hub.report(msg.get("az"), str(msg.get("rx") or "")[:32],
                           str(msg.get("page") or host)[:80], conn, str(msg.get("name") or "")[:40])
            elif msg.get("type") == "log":
                LOG.info("rotator page %s: %s", origin or "?", str(msg.get("text"))[:200])
    finally:
        stop.set()
        hub.close_page(conn)
        LOG.info("rotator: RRXP page disconnected (%s)", origin or "no origin")
