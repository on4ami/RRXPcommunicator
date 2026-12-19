#!/usr/bin/env python3
# Part of RRXP communicator - version: see rrxp_version.py
"""Reconnectable Telnet DX-cluster client for RRXP Communicator.

Each DXSpot always serializes the fields expected by rrx-dxc.js, including
Band and DXLocator. DXLocator is empty when the cluster line has no locator.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import logging
import random
import re
import socket
import threading
from collections.abc import Callable, Iterable
from typing import Optional

LOG = logging.getLogger("rrxp.dxcluster")

_SPOT_RE = re.compile(
    r"^DX\s+de\s+(?P<spotter>[^:\s]+)\s*:\s*"
    r"(?P<frequency>\d+(?:\.\d+)?)\s+"
    r"(?P<dxcall>\S+)"
    r"(?:\s+(?P<tail>.*?))?\s*$",
    re.IGNORECASE,
)
_TIME_RE = re.compile(r"(?<!\d)(?P<time>[0-2]\d[0-5]\d)Z(?![A-Z0-9])", re.I)
_GRID_RE = re.compile(r"(?<![A-Z0-9])(?P<grid>[A-R]{2}\d{2}(?:[A-X]{2})?)(?![A-Z0-9])", re.I)

# Frequencies are in kHz. Labels match the keys used by rrx-dxc.js.
_BANDS = (
    (135.7, 137.8, "2200"), (472.0, 479.0, "630"),
    (1800.0, 2000.0, "160"), (3500.0, 4000.0, "80"),
    (5250.0, 5450.0, "60"), (7000.0, 7300.0, "40"),
    (10100.0, 10150.0, "30"), (14000.0, 14350.0, "20"),
    (18068.0, 18168.0, "17"), (21000.0, 21450.0, "15"),
    (24890.0, 24990.0, "12"), (28000.0, 29700.0, "10"),
    (50000.0, 54000.0, "6"), (70000.0, 70500.0, "4"),
    (144000.0, 148000.0, "2"), (430000.0, 450000.0, "70cm"),
    (1240000.0, 1300000.0, "23cm"),
)
_RRXP_BANDS = {"160", "80", "40"}
_DIGITAL = ("FT8", "FT4", "RTTY", "PSK", "JT65", "JT9", "JS8", "WSPR", "MFSK", "OLIVIA")
# FT8/FT4 dial frequencies + 3 kHz (kHz), same windows as the RRXP pages.
_DIGITAL_WINDOWS = ((1840.0, 1843.0), (3573.0, 3576.0), (3575.0, 3578.0), (7074.0, 7077.0),
                    (7047.5, 7050.5), (10136.0, 10139.0), (10140.0, 10143.0))
# IARU Region 1 segments for the RRXP bands (kHz): CW part and narrow-band digital part.
_BANDPLAN = ((1800.0, 1838.0, "CW"), (1838.0, 1843.0, "DIG"),
             (3500.0, 3570.0, "CW"), (3570.0, 3600.0, "DIG"),
             (7000.0, 7040.0, "CW"), (7040.0, 7060.0, "DIG"))


def frequency_to_band(frequency_khz: float) -> str:
    for low, high, name in _BANDS:
        if low <= frequency_khz <= high:
            return name
    return ""


def guess_mode(frequency_khz: float, comment: str, band: str) -> str:
    text = (comment or "").upper()
    tokens = set(re.findall(r"[A-Z0-9+-]+", text))
    if tokens.intersection(_DIGITAL):
        return "DIG"
    for mode in ("CW", "USB", "LSB", "AM", "FM"):
        if mode in tokens:
            return mode
    if "SSB" in tokens or "PHONE" in tokens:
        return "LSB" if frequency_khz < 10000 else "USB"
    # 1.4.30: no mode in the comment - follow the IARU Region 1 band plan, like the
    # RRXP pages do. The FT8/FT4 calling frequencies are always digital: an 80 m FT8
    # spot (3573 kHz) used to be labelled CW (CW edge was 3600 kHz), so grabbing it
    # with "set mode" put the rig in CW.
    if any(low <= frequency_khz < high for low, high in _DIGITAL_WINDOWS):
        return "DIG"
    for low, high, kind in _BANDPLAN:
        if low <= frequency_khz < high:
            return kind
    return "LSB" if frequency_khz < 10000 else "USB"


@dataclass(frozen=True, slots=True)
class DXSpot:
    Band: str
    DXCall: str
    Frequency: float
    Mode: str
    Spotter: str
    Comment: str = ""
    Time: str = ""
    DXLocator: str = ""
    Timestamp: str = ""

    def to_dict(self) -> dict:
        # Preserve the legacy wire format expected by the external rrx-dxc.js.
        data = asdict(self)
        data["Frequency"] = format(self.Frequency, ".10g")
        return data


def parse_dx_spot(line: str) -> Optional[DXSpot]:
    match = _SPOT_RE.match(line.replace("\x00", "").replace("\r", "").strip())
    if not match:
        return None
    try:
        frequency = float(match.group("frequency"))
    except (TypeError, ValueError):
        return None
    band = frequency_to_band(frequency)
    tail = (match.group("tail") or "").strip()
    time_match = _TIME_RE.search(tail)
    spot_time = time_match.group("time").upper() + "Z" if time_match else ""
    grid_match = _GRID_RE.search(tail)
    locator = grid_match.group("grid").upper() if grid_match else ""
    comment = _TIME_RE.sub("", tail).strip()
    comment = re.sub(r"\s{2,}", " ", comment)
    return DXSpot(
        Band=band,
        DXCall=match.group("dxcall").upper(),
        Frequency=frequency,
        Mode=guess_mode(frequency, comment, band),
        Spotter=match.group("spotter").upper(),
        Comment=comment,
        Time=spot_time,
        DXLocator=locator,
        Timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    )


# Telnet negotiation bytes.
IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")   # bell etc., keep \t \n \r


class _TelnetDecoder:
    def __init__(self):
        self.state = "data"
        self.command = None
        self.reply = bytearray()

    def feed(self, data: bytes) -> bytes:
        out = bytearray()
        for value in data:
            if self.state == "data":
                if value == IAC: self.state = "iac"
                else: out.append(value)
            elif self.state == "iac":
                if value == IAC: out.append(value); self.state = "data"
                elif value in (DO, DONT, WILL, WONT): self.command = value; self.state = "option"
                elif value == SB: self.state = "subneg"
                else: self.state = "data"
            elif self.state == "option":
                self.reply.extend((IAC, WONT if self.command in (DO, DONT) else DONT, value))
                self.command = None; self.state = "data"
            elif self.state == "subneg":
                if value == IAC: self.state = "subneg_iac"
            elif self.state == "subneg_iac":
                self.state = "data" if value == SE else "subneg"
        return bytes(out)

    def take_reply(self) -> bytes:
        result = bytes(self.reply)
        self.reply.clear()
        return result


class DXClusterClient:
    def __init__(self, host: str, port: int, callsign: str,
                 on_spot: Callable[[DXSpot], None], *,
                 commands: Iterable[str] = (), supported_bands_only: bool = False,
                 reconnect_min: float = 5.0, reconnect_max: float = 60.0,
                 connect_timeout: float = 15.0, read_timeout: float = 90.0,
                 on_status: Optional[Callable[[str], None]] = None):
        self.host, self.port = host, int(port)
        self.callsign = callsign.strip().upper()
        self.on_spot, self.on_status = on_spot, on_status
        self.commands = tuple(x.strip() for x in commands if x.strip())
        self.supported_bands_only = supported_bands_only
        self.reconnect_min, self.reconnect_max = reconnect_min, reconnect_max
        self.connect_timeout, self.read_timeout = connect_timeout, read_timeout
        self._stop = threading.Event()
        self._thread = None
        self._socket = None
        self._lock = threading.Lock()

    def _status(self, message: str):
        LOG.info(message)
        if self.on_status:
            try: self.on_status(message)
            except Exception: LOG.exception("DX status callback failed")

    def start(self):
        if self._thread and self._thread.is_alive(): return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="DXClusterClient", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0):
        self._stop.set()
        with self._lock: sock = self._socket
        if sock:
            try: sock.shutdown(socket.SHUT_RDWR)
            except OSError: pass
            try: sock.close()
            except OSError: pass
        if self._thread and self._thread is not threading.current_thread(): self._thread.join(timeout)

    def send_command(self, command: str):
        with self._lock: sock = self._socket
        if not sock: raise ConnectionError("DX cluster is not connected")
        sock.sendall((command.strip() + "\r\n").encode("ascii", "replace"))

    def _run(self):
        delay = self.reconnect_min
        while not self._stop.is_set():
            try: self._session(); delay = self.reconnect_min
            except Exception as exc:
                if not self._stop.is_set(): LOG.warning("DX cluster session ended: %s", exc)
            finally:
                with self._lock: self._socket = None
            if self._stop.is_set(): break
            wait = min(delay, self.reconnect_max) * random.uniform(.85, 1.15)
            self._status(f"reconnecting in {wait:.1f}s")
            if self._stop.wait(wait): break
            delay = min(max(self.reconnect_min, delay * 2), self.reconnect_max)

    def _send_commands(self, sock, why: str):
        for command in self.commands:
            sock.sendall((command + "\r\n").encode("ascii", "replace"))
        self._status(f"{why}, commands sent: " + (" | ".join(self.commands) or "none"))

    def _session(self):
        self._status(f"connecting to {self.host}:{self.port}")
        sock = socket.create_connection((self.host, self.port), self.connect_timeout)
        sock.settimeout(self.read_timeout)
        with self._lock: self._socket = sock
        self._status("connected")
        decoder, buffer = _TelnetDecoder(), ""
        login_sent = commands_sent = False
        echo_left = 0                       # cluster lines logged after the commands
        prompt_re = re.compile(rf"\b{re.escape(self.callsign)}\b[^\n]*>\s*$", re.I)
        try:
            while not self._stop.is_set():
                try: raw = sock.recv(4096)
                except socket.timeout: sock.sendall(b"\r\n"); continue
                if not raw: raise ConnectionError("remote host closed connection")
                decoded = decoder.feed(raw)
                reply = decoder.take_reply()
                if reply: sock.sendall(reply)
                buffer += _CTRL_RE.sub("", decoded.decode("latin-1", "replace"))
                if not login_sent and re.search(r"(?:login|callsign)\s*[:>]?\s*$", buffer, re.I):
                    sock.sendall((self.callsign + "\r\n").encode("ascii")); login_sent = True
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.replace("\r", "").strip()
                    if not line: continue
                    if not login_sent and re.search(r"(?:login|callsign)\s*[:>]?", line, re.I):
                        sock.sendall((self.callsign + "\r\n").encode("ascii")); login_sent = True; continue
                    if login_sent and not commands_sent and prompt_re.search(line):
                        self._send_commands(sock, "cluster prompt seen"); commands_sent = True
                        echo_left = 15 if self.commands else 0
                        continue
                    spot = parse_dx_spot(line)
                    if spot is None:
                        if echo_left > 0:
                            echo_left -= 1
                            LOG.info("cluster: %s", line[:200])
                        else:
                            LOG.debug("cluster: %s", line[:200])
                        continue
                    if login_sent and not commands_sent:
                        # prompt not recognised: send the commands now, once
                        self._send_commands(sock, "first spot before a recognised prompt"); commands_sent = True
                        echo_left = 15 if self.commands else 0
                    if not self.supported_bands_only or spot.Band in _RRXP_BANDS:
                        try: self.on_spot(spot)
                        except Exception: LOG.exception("DX spot callback failed")
                # AR-Cluster sends its prompt ("N0CALL de NC7J ... arc6>") without a
                # line end: detect it in the unfinished data and drop it, so it is
                # not glued in front of the next spot line.
                if login_sent and prompt_re.search(buffer):
                    if not commands_sent:
                        self._send_commands(sock, "cluster prompt seen"); commands_sent = True
                        echo_left = 15 if self.commands else 0
                    buffer = ""
                elif len(buffer) > 8192:
                    buffer = buffer[-1024:]
        finally:
            try: sock.close()
            except OSError: pass
