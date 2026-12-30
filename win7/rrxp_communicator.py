#!/usr/bin/env python3
# RRXP communicator - main program. Version: see rrxp_version.py / CHANGELOG.txt
"""RRXP communicator - rig <-> TMate2 <-> KiwiSDR/WebSDR <-> rigctld/WebSocket.

Settings come from the INI file (rrxp_communicator.ini). Any setting can be
overridden on the command line; options that are not given keep the INI value.
Run with --help for the list, or --show-config to print the effective settings.

Rig backends ([rig] backend = ...)
---------------------------------
  hrd      HRD Rig Control virtual port (Kenwood emulation, e.g. COM17).
           8-digit FA field, no writable mode, mode read from HRD's IF; reply.
  kenwood  Direct COM port, Kenwood CAT (TS-2000, TS-480, TS-590, TS-890 ...).
           FA/FB/MD commands, 11-digit frequency, writable mode.
  yaesu    Direct COM port, Yaesu "new" ASCII CAT (FTDX9000, FTDX10/101,
           FT-991(A), FT-710, FT-891, FT-2000, FT-950 ...). FA/FB/MD0x.
           Frequency width (8 or 9 digits) is auto-detected.
           NOT for the old 5-byte binary CAT (FT-817/857/897).
  icom     Direct COM port, Icom CI-V (IC-7300, IC-7610, IC-705, IC-9700 ...).
           Binary frames, configurable CI-V address. Transceive is supported.
  icomtcp  Icom LAN control backend (including IC-7300MK2), integrated here.
           The radio service uses UDP session framing around CI-V; control/CAT
           only, while receiver audio continues through the SDR browser.
  omnirig  OmniRig COM server (Rig1 or Rig2). OmniRig owns the COM port and
           the rig definition; needs:  py -m pip install pywin32
  rigctld  Hamlib rigctld over TCP (any of Hamlib's ~300 rig models, e.g.
           FT-817/857/897). RRXP communicator can start rigctld.exe itself.
  hrdip    Ham Radio Deluxe Rig Control built-in IP server (TCP 7809), the
           same link DM-780 and WSJT-X use. HRD keeps the COM port; frequency,
           VFO B and mode (HRD dropdown, e.g. 'Main Mode') are read and written.
  opslog   The logger OpsLog holds the radio itself. Two-way through OpsLog's
           Share CAT server (TCP 4534); receive only through its N1MM
           RadioInfo XML (UDP 12060).

All backends feed the same shared state, so the TMate2, the userscripts
(HTTP 8765), rigctld (TCP 4532), WebSocket rigctl and DX spot stream
(both on port 4531, for http://bev.rrxp.be:2305/) work identically with every rig.
N1MM Logger+ RadioInfo XML can optionally tune the shared rig state over UDP
port 12060.

Threads (each owns exactly one resource):
  * rig_worker  : ONLY thread that talks to the rig backend.
  * tmate_loop  : ONLY thread on the TMate2 USB HID device.
  * rc28_loop   : ONLY thread on the Icom RC-28 USB HID encoder.
  * HTTP server : /freq /set /events /config for the Tampermonkey userscripts,
                  /install for the one-click browser-script install.
  * rigctld TCP : hamlib rigctld protocol.
  * Port 4531   : rigctl text protocol over WebSocket and HTTP SSE /spots.
  * N1MM+ UDP   : RadioInfo XML receiver (default 127.0.0.1:12060).

Safety: rigctl/WS servers bind to 127.0.0.1, the WebSocket only accepts the
origins listed in [wsrigctl] allowed_origins, the CAT web endpoint is sized for
at least 25 simultaneous users (32 by default), and PTT is refused unless
[rigctld] allow_ptt = yes.

Deps:  py -m pip install pyserial hidapi bitstruct   (+ pywin32 for omnirig)
"""
from __future__ import annotations

import argparse
import base64
import configparser
import hashlib
import json
import logging
import queue
import re
import socket
import socketserver
import struct
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse, parse_qs

import serial

from tmate2_display_driver import TMate2Display
from rc28_controller import RC28, RC28Controller, ACTIONS as RC28_ACTIONS
from dxcluster_client import DXClusterClient

from rrxp_version import __version__, VERSION_DATE

# Windows 7 edition: Python 3.8.x is the last release for Windows 7 SP1.
# argparse.BooleanOptionalAction only exists from Python 3.9 - use it when
# present, otherwise this equivalent backport (--opt / --no-opt).
try:
    BooleanOptionalAction = argparse.BooleanOptionalAction  # novermin
except AttributeError:                                    # Python 3.8
    class BooleanOptionalAction(argparse.Action):
        def __init__(self, option_strings, dest, default=None, type=None,
                     choices=None, required=False, help=None, metavar=None):
            _opts = []
            for opt in option_strings:
                _opts.append(opt)
                if opt.startswith("--"):
                    _opts.append("--no-" + opt[2:])
            super().__init__(option_strings=_opts, dest=dest, nargs=0, default=default,
                             type=type, choices=choices, required=required,
                             help=help, metavar=metavar)

        def __call__(self, parser, namespace, values, option_string=None):
            if option_string in self.option_strings:
                setattr(namespace, self.dest, not option_string.startswith("--no-"))

        def format_usage(self):
            return " | ".join(self.option_strings)
import rrxp_wsjtx_log as wsjtx_log
import rrxp_rotator
APP_NAME = "RRXP communicator"
LOG = logging.getLogger("rrxp")
RLOG = logging.getLogger("rigctl")

# Internal mode names used everywhere in the bridge:
#   lsb usb cw cw-r am fm rtty rtty-r data-u data-l
MODE_CYCLE = ("lsb", "usb", "cw", "data-u")
# RC-28 mode_cycle also steps through CW-R (OmniRig CW_L, Kenwood/Yaesu MD7, Icom 0x07)
RC28_MODE_CYCLE = ("lsb", "usb", "cw", "cw-r", "data-u")
KEY_MODES = {"f1": "lsb", "f2": "usb", "f3": "cw", "f4": "data-u"}
STEP_SIZES = (1, 10, 50, 100, 500, 1000, 5000)

# --------------------------------------------------------------------------- #
# Shared state
# --------------------------------------------------------------------------- #
_state = {"freq_khz": None, "freq_b_khz": None, "mode": "usb", "tx": False, "ts": 0.0}
_state_lock = threading.RLock()
_commands: "queue.Queue[dict]" = queue.Queue()
_events: list[dict] = []
# Services the engine really runs, for the GUI Dashboard (1.4.28): key ->
# {"name", "detail", "up"}. Order of SERVICE_ORDER, unknown keys last.
SERVICE_ORDER = ("http", "rigctld", "wsrigctl", "winkeyer", "rotctld", "pstrotator",
                 "opslog", "n1mm", "dxcluster", "tmate2", "rc28")
_services: dict = {}
_services_lock = threading.Lock()


def service_state(key: str, name: str, detail="", up: bool = True) -> None:
    with _services_lock:
        _services[key] = {"key": key, "name": name, "detail": str(detail), "up": bool(up)}


def services_payload() -> dict:
    """GET /services: what runs, plus the receive direction of each RRXP page."""
    with _services_lock:
        items = sorted(_services.values(), key=lambda x: (
            SERVICE_ORDER.index(x["key"]) if x["key"] in SERVICE_ORDER else 99, x["key"]))
        items = [dict(x) for x in items]
    pages = rrxp_rotator.HUB.page_directions()
    for x in items:
        if x["key"] in ("rotctld", "pstrotator") and x["up"]:
            x["detail"] += f" - {len(pages)} RRXP page(s)"
    return {"services": items, "rrxp_directions": pages, "rotator": rrxp_rotator.HUB.status()}
_event_lock = threading.Lock()
_seq = 0
ACTIVE_VFO = "A"
# TX VFO as reported by the rig ("A"/"B"), None = unknown (1.1.18)
TX_VFO_RIG = None
RX_VFO_RIG = None        # receive VFO reported by the rig (1.4.6), None = unknown

# Mode mapping (1.1.20). Some rigs / rig definitions report or expect a mode
# wrongly (e.g. CW and CW-R swapped). [modemap]:
#   read_<mode the rig reports> = <mode RRXP uses>
#   write_<mode RRXP wants>     = <mode sent to the rig>
MODE_NAMES = ("lsb", "usb", "cw", "cw-r", "am", "fm", "rtty", "rtty-r", "data-u", "data-l")
MODE_READ_MAP: dict = {}
MODE_WRITE_MAP: dict = {}


def load_mode_map(cfg) -> None:
    global MODE_READ_MAP, MODE_WRITE_MAP
    MODE_READ_MAP, MODE_WRITE_MAP = {}, {}
    if not cfg.has_section("modemap"):
        return
    for key, val in cfg["modemap"].items():
        k, v = key.strip().lower(), (val or "").strip().lower()
        if not v:
            continue
        for prefix, target in (("read_", MODE_READ_MAP), ("write_", MODE_WRITE_MAP)):
            if not k.startswith(prefix):
                continue
            src = k[len(prefix):]
            if src in MODE_NAMES and v in MODE_NAMES:
                if src != v:
                    target[src] = v
            else:
                LOG.warning("[modemap] %s = %s ignored (modes: %s)", key, val, " ".join(MODE_NAMES))
    fmt = lambda d: ", ".join(f"{a.upper()}->{b.upper()}" for a, b in d.items()) or "-"
    if MODE_READ_MAP or MODE_WRITE_MAP:
        LOG.info("mode map: rig->RRXP %s | RRXP->rig %s", fmt(MODE_READ_MAP), fmt(MODE_WRITE_MAP))


def map_read_mode(mode):
    return MODE_READ_MAP.get(mode, mode) if isinstance(mode, str) else mode


def map_write_mode(mode):
    return MODE_WRITE_MAP.get(mode, mode) if isinstance(mode, str) else mode

# Filled in by main() from the backend: can the rig's mode be written?
MODE_WRITABLE = False
ACCEPT_CLIENT_MODE = True

_step_index = 1
_step_flash_until = 0.0
STEP_FLASH_S = 1.2


def current_step_hz() -> int:
    return STEP_SIZES[_step_index]


def bump_step(direction: int) -> int:
    global _step_index, _step_flash_until
    _step_index = max(0, min(len(STEP_SIZES) - 1, _step_index + direction))
    _step_flash_until = time.monotonic() + STEP_FLASH_S
    return current_step_hz()


def step_label(hz: int) -> str:
    val = f"{hz/1000:g}K" if hz >= 1000 else str(hz)
    return f"STEP {val}"


def set_state(freq_khz=None, mode=None, tx=None, freq_b_khz=None, operator=False):
    """operator: tuned on a page or dial, not reported by the rig (see SdrView)."""
    with _state_lock:
        if isinstance(tx, bool) and SDR_HOLD_TX:
            _sdr_view.note_tx(tx)
        if isinstance(freq_khz, (int, float)) and freq_khz > 0:
            _state["freq_khz"] = round(freq_khz, 3)
            if SDR_HOLD_TX:
                _sdr_view.note("freq_khz", _state["freq_khz"], mode or _state["mode"], operator)
        if isinstance(freq_b_khz, (int, float)) and freq_b_khz > 0:
            _state["freq_b_khz"] = round(freq_b_khz, 3)
            if SDR_HOLD_TX:
                _sdr_view.note("freq_b_khz", _state["freq_b_khz"], mode or _state["mode"], operator)
        if isinstance(mode, str):
            _state["mode"] = mode.lower()
        if isinstance(tx, bool):
            _state["tx"] = tx
        _state["ts"] = time.time()


def get_state() -> dict:
    with _state_lock:
        return dict(_state)


# --------------------------------------------------------------------------- #
# Frequency for the SDR receivers (1.4.34): [rig] sdr_hold_on_tx = yes | no
# FT8 programs (WSJT-X split "Fake It") move the rig just before PTT and back just
# after it. When on, SDR and RRXP pages keep the receive frequency meanwhile. The
# rig, the Dashboard, TMate2 and programs on the rigctld port keep the real one.
# --------------------------------------------------------------------------- #
SDR_HOLD_TX = False
SDR_TX_PRE_S = 1.5       # a change of the rig in a DATA mode waits this long: TX may follow
SDR_FAKE_IT_S = 15.0     # ... and this long when it looks like "Fake It" (FT8 sends 13 s, listens 17 s)
SDR_FAKE_IT_HZ = (500, 1000, 1500)       # WSJT-X moves the rig by a multiple of 500 Hz
SDR_TX_POST_S = 2.5      # wait at most this long after TX for the rig to move back
SDR_TX_STALE_S = 20.0    # no TX report for this long = not transmitting (lost link)
SDR_DELAY_MODES = ("data-u", "data-l")
SDR_RIG_SOURCES = ("rigctl", "n1mm")     # may pass on the move itself: treated like the rig
_sdr_clock = time.monotonic


class SdrView:
    """What the SDR pages see of freq_khz / freq_b_khz. Call with _state_lock held.

    The TX report can come seconds late or not at all (OmniRig on a busy CAT line),
    so a "Fake It" move is also recognised by its size and held without it (1.4.36).
    """

    def __init__(self):
        # [(time seen, time to show, kHz)], newest last
        self.hist: dict = {"freq_khz": [], "freq_b_khz": []}
        self.frozen: dict = {}
        self.tx, self.tx_ts, self.tx_end = False, None, 0.0

    def _shown(self, key: str, now: float, seen_before: float = float("inf")):
        h = self.hist[key]
        return next((khz for seen, show, khz in reversed(h) if show <= now and seen <= seen_before),
                    h[0][2] if h else None)

    def _update(self, now: float) -> None:
        if self.tx and now - self.tx_ts > SDR_TX_STALE_S:
            self.tx, self.tx_end = False, self.tx_ts
        if self.tx:
            return
        for key, khz in list(self.frozen.items()):
            last = self.hist[key][-1]
            if now - self.tx_end >= SDR_TX_POST_S or abs(last[2] - khz) < 0.0005:
                del self.frozen[key]
                # moved before the end of TX and still waiting: maybe the TX report was wrong
                wait = last[0] < self.tx_end and last[1] > now
                self.hist[key][:] = [(last[0], last[0], khz), last] if wait else [(last[0], last[0], last[2])]

    def note(self, key: str, khz: float, mode, operator: bool) -> None:
        now, h = _sdr_clock(), self.hist[key]
        self._update(now)
        if operator or not h:                # tuned on a page: show it at once
            h[:] = [(now, now, khz)]
            if key in self.frozen:
                self.frozen[key] = khz
            return
        if abs(h[-1][2] - khz) < 0.0005:
            return
        shown = self.frozen[key] if key in self.frozen else self._shown(key, now)
        if abs(shown - khz) < 0.0005:        # moved back: forget what was waiting
            h[:] = [(now, now, khz)]
            return
        delay = 0.0
        if mode in SDR_DELAY_MODES:
            move = abs(khz - shown) * 1000.0
            delay = SDR_FAKE_IT_S if any(abs(move - x) <= 5 for x in SDR_FAKE_IT_HZ) else SDR_TX_PRE_S
        h.append((now, now + delay, khz))
        while len(h) > 1 and h[1][1] <= now and h[1][0] <= now - SDR_TX_PRE_S:
            h.pop(0)

    def note_tx(self, on: bool) -> None:
        now = _sdr_clock()
        self._update(now)
        if on and not self.tx:
            for key, h in self.hist.items():
                if h and key not in self.frozen:
                    self.frozen[key] = self._shown(key, now, now - SDR_TX_PRE_S)
        elif self.tx and not on:
            self.tx_end = now
        self.tx, self.tx_ts = on, now

    def value(self, key: str):
        now = _sdr_clock()
        self._update(now)
        return self.frozen[key] if key in self.frozen else self._shown(key, now)


_sdr_view = SdrView()


def sdr_state() -> dict:
    """get_state() as the SDR and RRXP pages see it (sdr_hold_on_tx)."""
    with _state_lock:
        st = dict(_state)
        if SDR_HOLD_TX:
            for key in ("freq_khz", "freq_b_khz"):
                khz = _sdr_view.value(key)
                if khz is not None:
                    st[key] = khz
        return st


def is_sdr_echo(hz: int, source: str, key: str) -> bool:
    """A page repeats the held frequency while the rig is elsewhere: must not move the rig."""
    if not SDR_HOLD_TX or not source.startswith(("http", "ws-cat")):
        return False
    shown, real = sdr_state().get(key), get_state().get(key)
    return shown is not None and shown != real and abs(hz / 1000.0 - shown) <= 0.010


def browser_event(evt_type: str, **kw):
    global _seq
    with _event_lock:
        _seq += 1
        _events.append({"id": _seq, "type": evt_type, "ts": time.time(), **kw})
        del _events[:-200]

_dx_spot_clients = set()
_dx_spot_clients_lock = threading.Lock()
DXCLUSTER_CORS_ORIGIN = "http://bev.rrxp.be:2305"
# Bands sent to the RRXP receiver (/spots without ?all=1). Empty = all bands.
# The GUI asks /spots?all=1 and always gets every spot.
RRXP_SPOT_BANDS: set = {"160", "80", "40"}
_BAND_EDGES = ((1800, 2000, "160"), (3500, 4000, "80"), (5250, 5450, "60"), (7000, 7300, "40"),
               (10100, 10150, "30"), (14000, 14350, "20"), (18068, 18168, "17"), (21000, 21450, "15"),
               (24890, 24990, "12"), (28000, 29700, "10"), (50000, 54000, "6"), (144000, 148000, "2"))


def spot_band(payload: dict) -> str:
    """Band of a spot ('40'), from its Band field or its frequency (kHz)."""
    b = str(payload.get("Band") or "").strip().lower().rstrip("m")
    if b:
        return b
    try:
        khz = float(str(payload.get("Frequency")).replace(",", "."))
    except (TypeError, ValueError):
        return ""
    if khz > 1e6:
        khz /= 1000.0
    return next((name for lo, hi, name in _BAND_EDGES if lo <= khz <= hi), "")


# --------------------------------------------------------------------------- #
# Antenna per band (1.4.38): [rig] antenna_per_band = 1, 60m=4, 6m=4 (VFO A),
# antenna_per_band_b = same | off | a list of its own (VFO B).
# {"A": {band: antenna}, "B": ...}; band "" = every other amateur band, "4+rx" = also the RX antenna
ANTENNAS: dict = {}


def parse_antennas(text) -> dict:
    """'1, 60m=4, 6m=4+rx' -> {"": "1", "60": "4", "6": "4+rx"}. Any mistake raises ValueError."""
    text = (text or "").strip().lower()
    if text in ("", "off", "no", "none"):
        return {}
    known, out = {name for _lo, _hi, name in _BAND_EDGES}, {}
    for item in re.split(r"[,;\s]+", re.sub(r"\s*([=:+])\s*", r"\1", text).replace(":", "=").strip(" ,;")):
        band, eq, ant = item.rpartition("=")
        band = band.rstrip("m")
        if band == "default":
            band = ""
        elif eq and band not in known:
            raise ValueError(f"unknown band in '{item}'")
        if not re.fullmatch(r"[1-4](\+rx)?", ant):
            raise ValueError(f"antenna must be 1-4 or 1+rx - 4+rx in '{item}'")
        if band in out:
            raise ValueError(f"'{item}' is set twice")
        out[band] = ant
    return out


def antennas_from_ini(text_a, text_b) -> dict:
    """Both VFOs; VFO B empty or 'same' = the list of VFO A. A VFO without a list is left out."""
    a = parse_antennas(text_a)
    b = a if (text_b or "").strip().lower() in ("", "same") else parse_antennas(text_b)
    return {v: m for v, m in (("A", a), ("B", b)) if m}


def antenna_band(khz) -> str:
    """Amateur band of a frequency ('60'), '' outside the bands."""
    return next((name for lo, hi, name in _BAND_EDGES if khz and lo <= khz <= hi), "")


# What the rig reports, for the Dashboard: {"A": {"ant": 4, "rx": False, "pending": False}, "B": ...}
RIG_ANTENNAS: dict = {}


def set_rig_antennas(ants: dict) -> None:
    global RIG_ANTENNAS
    RIG_ANTENNAS = ants


def new_spot_queue(all_bands: bool) -> "queue.Queue":
    q = queue.Queue(maxsize=200 if all_bands else 100)
    q.all_bands = all_bands
    return q


def wants_all_bands(raw_path: str) -> bool:
    v = parse_qs(urlparse(raw_path).query).get("all", [""])[0].lower()
    return v in ("1", "yes", "true")


def publish_dx_spot(spot):
    payload = spot.to_dict()
    for_rrxp = not RRXP_SPOT_BANDS or spot_band(payload) in RRXP_SPOT_BANDS
    with _dx_spot_clients_lock:
        clients = tuple(_dx_spot_clients)
    for q in clients:
        if not for_rrxp and not getattr(q, "all_bands", False):
            continue
        if q.full():
            try: q.get_nowait()
            except queue.Empty: pass
        try: q.put_nowait(payload)
        except queue.Full: pass
    LOG.info("DX spot %s %s kHz %s by %s%s", payload["DXCall"],
             payload["Frequency"], payload["Mode"], payload["Spotter"],
             "" if for_rrxp else " (GUI only, not sent to RRXP)")


def opposite_vfo() -> str:
    return "B" if ACTIVE_VFO == "A" else "A"


def normalize_client_frequency_hz(hz: int, source: str) -> int:
    """Correct the legacy RRXP cluster-click scale without touching valid Hz.

    The external rrx-dxc.js may turn 7066 kHz into 70660000000 instead of
    7066000 Hz. Only values above 10 GHz are candidates. Division by 10000 is
    accepted only when the result is within RRXP's supported tuning envelope.
    """
    hz = int(hz)
    if hz >= 10_000_000_000:
        candidate = int(round(hz / 10_000.0))
        if 100_000 <= candidate <= 1_500_000_000:
            LOG.warning("%s frequency normalized: %d Hz -> %d Hz", source, hz, candidate)
            return candidate
    return hz


# --------------------------------------------------------------------------- #
# IARU band plan filter (1.4.31): [rig] iaru_bandplan = off | 1 | 2 | 3 | all
# When on, a request from a page or program to tune the rig outside the amateur
# bands of that IARU region, plus iaru_margin_khz on each edge, is ignored. The operator's own dials (rig, TMate2,
# RC-28) are never limited, and the rig's frequency is always shown as it is.
# --------------------------------------------------------------------------- #
IARU_REGION = 0                # 0 = off, 1 / 2 / 3, or "all" = the three regions together
IARU_MARGIN_HZ = 50_000        # still allowed below and above each band ([rig] iaru_margin_khz)
# Band limits in Hz (dial frequency), limits included. HF: the IARU band plans of
# regions 1 (2020), 2 and 3 (R3-004); VHF and up: IARU R1 VHF Handbook, R3-004 and
# the regional allocations in the IARU amateur services spectrum overview.
_IARU_COMMON = ((135_700, 137_800), (472_000, 479_000), (5_351_500, 5_366_500),
                (10_100_000, 10_150_000), (14_000_000, 14_350_000), (18_068_000, 18_168_000),
                (21_000_000, 21_450_000), (24_890_000, 24_990_000), (28_000_000, 29_700_000),
                (50_000_000, 54_000_000), (1_240_000_000, 1_300_000_000),
                (2_300_000_000, 2_450_000_000))
IARU_BANDS = {
    1: _IARU_COMMON + ((1_810_000, 2_000_000), (3_500_000, 3_800_000), (7_000_000, 7_200_000),
                       (70_000_000, 70_500_000), (144_000_000, 146_000_000),
                       (430_000_000, 440_000_000), (3_400_000_000, 3_475_000_000),
                       (5_650_000_000, 5_850_000_000)),
    2: _IARU_COMMON + ((1_800_000, 2_000_000), (3_500_000, 4_000_000), (7_000_000, 7_300_000),
                       (144_000_000, 148_000_000), (220_000_000, 225_000_000),
                       (420_000_000, 450_000_000), (902_000_000, 928_000_000),
                       (3_300_000_000, 3_500_000_000), (5_650_000_000, 5_925_000_000)),
    3: _IARU_COMMON + ((1_800_000, 2_000_000), (3_500_000, 3_900_000), (7_000_000, 7_200_000),
                       (144_000_000, 148_000_000), (430_000_000, 440_000_000),
                       (3_300_000_000, 3_500_000_000), (5_650_000_000, 5_925_000_000)),
}
BANDPLAN_MODE_SKIP_S = 1.0     # rigctl: F and M come as two commands
IARU_BANDS["all"] = IARU_BANDS[1] + IARU_BANDS[2] + IARU_BANDS[3]
_bandplan_ignoring: set = set()    # sources whose last request was ignored (log once)


def iaru_plan_name(region) -> str:
    return "band plans of all IARU regions" if region == "all" else f"IARU region {region} band plan"


def parse_iaru_region(value):
    """'off' -> 0, '1' / '2' / '3' -> region, 'all' -> all regions; anything else is off with a warning."""
    v = str(value or "").strip().lower()
    if v in ("", "off", "no", "false", "0"):
        return 0
    if v in ("1", "2", "3"):
        return int(v)
    if v == "all":
        return v
    LOG.warning("[rig] iaru_bandplan = %s unknown - using off (choices: off 1 2 3 all)", value)
    return 0


def parse_iaru_margin(value) -> int:
    """[rig] iaru_margin_khz -> Hz; invalid or negative = 50 kHz with a warning."""
    try:
        khz = float(str(value).strip().replace(",", ".") or 50)
        if 0 <= khz <= 1000:
            return int(round(khz * 1000))
    except ValueError:
        pass
    LOG.warning("[rig] iaru_margin_khz = %s invalid - using 50 (0-1000)", value)
    return 50_000


def in_iaru_band(hz: int, region, margin_hz: int = 0) -> bool:
    return any(lo - margin_hz <= hz <= hi + margin_hz for lo, hi in IARU_BANDS[region])


def bandplan_ignores(hz: int, source: str, cur_khz=None) -> bool:
    """True when a client request must be ignored: outside the IARU bands and not
    the frequency the rig is on already (cur_khz)."""
    if not IARU_REGION:
        return False
    if in_iaru_band(hz, IARU_REGION, IARU_MARGIN_HZ) or (
            cur_khz is not None and abs(hz / 1000.0 - cur_khz) <= 0.010):
        _bandplan_ignoring.discard(source)
        return False
    # one INFO line per excursion: a tuning SDR posts many frequencies
    first = source not in _bandplan_ignoring
    _bandplan_ignoring.add(source)
    LOG.log(logging.INFO if first else logging.DEBUG,
            "%s: %.3f kHz ignored - outside the %s",
            source, hz / 1000.0, iaru_plan_name(IARU_REGION))
    return True


# Name of the program that is master while the backend can only receive ("OpsLog"
# without its CAT link, 1.4.32); "" = normal. Requests to tune are then ignored: the
# program would not follow, and the pages would show a frequency the rig is not on.
FOLLOW_ONLY = ""
_follow_ignoring: set = set()      # sources already named in the log


def follow_only_ignores(source: str) -> bool:
    if not FOLLOW_ONLY:
        return False
    if source not in _follow_ignoring:
        _follow_ignoring.add(source)
        LOG.info("%s: request ignored - no CAT link to %s, only following it", source, FOLLOW_ONLY)
    return True


def ignored_reason() -> str:
    return "follow_only" if FOLLOW_ONLY else "outside_bandplan"


def request_active_freq(hz: int, source: str) -> Optional[bool]:
    """Queue a VFO write unless it is just an echo of the current value (False)
    or ignored: outside the IARU band plan or following OpsLog (None)."""
    hz = normalize_client_frequency_hz(hz, source)
    cur = get_state().get("freq_khz")
    if FOLLOW_ONLY and cur is not None and abs(hz / 1000.0 - cur) <= 0.010:
        return False
    if follow_only_ignores(source):
        return None
    if bandplan_ignores(hz, source, cur):
        return None
    if cur is not None and abs(hz / 1000.0 - cur) <= 0.010:   # <=10 Hz: echo
        return False
    if is_sdr_echo(hz, source, "freq_khz"):
        return False
    prev_hz = int(round(cur * 1000)) if cur else None
    set_state(freq_khz=hz / 1000.0, operator=source not in SDR_RIG_SOURCES)
    _commands.put({"action": "active_freq", "hz": int(hz), "prev_hz": prev_hz})
    LOG.debug("%s -> set %s %d Hz", source, ACTIVE_VFO, hz)
    return True


# --------------------------------------------------------------------------- #
# Second VFO for web clients (1.1.17): GET /vfos, GET /freq2, POST /set2
# "2nd VFO" = the VFO that is not ACTIVE_VFO (B when A is active).
# --------------------------------------------------------------------------- #
def set_tx_vfo(vfo) -> None:
    global TX_VFO_RIG
    if vfo != TX_VFO_RIG:
        TX_VFO_RIG = vfo
        LOG.info("rig TX VFO = %s%s", vfo, " (split)" if vfo != ACTIVE_VFO else "")


def set_rx_vfo(vfo) -> None:
    global RX_VFO_RIG
    if vfo != RX_VFO_RIG:
        RX_VFO_RIG = vfo
        LOG.info("rig RX VFO = %s", vfo)


def vfo_payload() -> dict:
    st = get_state()
    act, other = st.get("freq_khz"), st.get("freq_b_khz")
    return {"active": ACTIVE_VFO, "secondary": opposite_vfo(),
            "a_khz": act if ACTIVE_VFO == "A" else other,
            "b_khz": other if ACTIVE_VFO == "A" else act,
            "secondary_khz": other, "mode": st.get("mode"),
            "tx_vfo": TX_VFO_RIG or ACTIVE_VFO, "tx_known": TX_VFO_RIG is not None,
            "rx_vfo": RX_VFO_RIG or ACTIVE_VFO, "rx_known": RX_VFO_RIG is not None,
            "antennas": RIG_ANTENNAS}


def freq2_payload() -> dict:
    # SDR mode name like /freq (1.4.33): the raw "data-u" put a KiwiSDR 2nd VFO window in AM
    st = sdr_state()
    return {"freq_khz": st.get("freq_b_khz"), "mode": sdr_mode(st.get("mode")), "vfo": opposite_vfo()}


def request_opposite_freq(hz: int, source: str) -> Optional[bool]:
    """Queue an absolute write to the 2nd VFO unless it is an echo (False) or
    ignored: outside the IARU band plan or following OpsLog (None)."""
    hz = normalize_client_frequency_hz(hz, source)
    cur = get_state().get("freq_b_khz")
    if FOLLOW_ONLY and cur is not None and abs(hz / 1000.0 - cur) <= 0.010:
        return False
    if follow_only_ignores(source):
        return None
    if bandplan_ignores(hz, source, cur):
        return None
    if cur is not None and abs(hz / 1000.0 - cur) <= 0.010:
        return False
    if is_sdr_echo(hz, source, "freq_b_khz"):
        return False
    set_state(freq_b_khz=hz / 1000.0, operator=source not in SDR_RIG_SOURCES)
    _commands.put({"action": "opp_freq", "hz": int(hz)})
    LOG.debug("%s -> set %s %d Hz", source, opposite_vfo(), hz)
    return True


MODE_CONFIRM_S = 6.0      # after a mode write: wait this long at most for the rig to report it (1.4.15)


def request_mode(mode: str, source: str) -> bool:
    """Queue a rig mode change from a client (TMate2, N1MM+, HTTP, rigctl).

    Skipped when it would not change what the SDR hears (e.g. rig in DATA-U
    and an SDR echoing "usb"), so SDR echoes never knock the rig out of a
    data mode. Returns True if a rig write was queued.
    """
    mode = (mode or "").lower()
    if not mode:
        return False
    cur = get_state().get("mode") or "usb"
    if mode == cur or follow_only_ignores(source):
        return False
    # CW/CW-R and RTTY/RTTY-R are distinct rig modes even when they share
    # an SDR demodulator. Never suppress those transitions as SDR echoes.
    # Only an SDR echo is suppressed: SDR pages (userscripts, rigctld SDR programs) only know
    # USB/LSB/CW/AM/FM. A data/RTTY mode, or a request from an RRXP page (ws-cat) is always
    # a real request (1.4.15: RTTY -> DATA-U from RRXPV2 was dropped).
    if (source not in ("tmate2", "rc28", "n1mm", "gui") and not source.startswith("ws-cat")
            and mode not in ("data-u", "data-l", "rtty", "rtty-r")):
        # An SDR never asks for RTTY, so a request for RTTY(-R) is always meant (1.4.15: DATA-U ->
        # RTTY-R was dropped as an "SDR echo" because both are heard in USB).
        reverse_pair = (
            {mode, cur} == {"cw", "cw-r"}
            or {mode, cur} == {"rtty", "rtty-r"}
            or mode in ("rtty", "rtty-r")
        )
        if not reverse_pair and sdr_mode(mode) == sdr_mode(cur):
            return False
    set_state(mode=mode)
    if MODE_WRITABLE:
        _commands.put({"action": "set_mode", "mode": mode})
        LOG.info("%s -> mode %s", source, mode.upper())
        return True
    LOG.info("%s -> mode %s (SDR only; rig mode is read-only on this backend)",
             source, mode.upper())
    return False


# --------------------------------------------------------------------------- #
# CW pitch (sidetone) offset - applied only at the HTTP (userscript) boundary
# --------------------------------------------------------------------------- #
CW_PITCH_HZ = 700
CW_OFFSET_EN = True
CW_OFFSET_MASTER = True        # INI / command-line setting; userscripts can't override "off"
CW_PITCH_DEFAULT = 700
PITCH_MIN_HZ = 0
PITCH_MAX_HZ = 1500
PITCH_STEP_HZ = 25
_pitch_flash_until = 0.0
PITCH_FLASH_S = 1.2
CW_FEEDBACK_WINDOW_S = 2.0
LEGACY_CW_BROWSER_OFFSET_HZ = 500


def cw_offset_hz(mode: str) -> int:
    if not CW_OFFSET_EN:
        return 0
    if (mode or "").lower() in ("cw", "cwu", "cw-r", "cwr"):
        return CW_PITCH_HZ
    return 0


def is_disabled_cw_feedback(request_khz: float, mode: str,
                            last_report: Optional[dict],
                            now: Optional[float] = None) -> bool:
    """Recognize a browser echo which still applies a legacy CW offset.

    KiwiSDR/Web-888 clients historically posted the displayed CW passband
    centre (commonly carrier - 500 Hz) after RRXP reported the carrier.  If CW
    offset is disabled, accepting that value retunes the rig and starts a
    feedback loop.  Only suppress an exact, recent echo of a frequency RRXP
    sent to the same browser client; normal tuning requests remain writable.
    """
    if CW_OFFSET_EN or (mode or "").lower() not in ("cw", "cwu", "cw-r", "cwr"):
        return False
    if not last_report or last_report.get("mode") != "cw":
        return False
    when = float(last_report.get("ts") or 0.0)
    if (time.monotonic() if now is None else now) - when > CW_FEEDBACK_WINDOW_S:
        return False
    try:
        delta_hz = int(round((float(request_khz) - float(last_report["freq_khz"])) * 1000.0))
    except (KeyError, TypeError, ValueError):
        return False
    offsets = {LEGACY_CW_BROWSER_OFFSET_HZ, abs(int(CW_PITCH_HZ))}
    offsets.discard(0)
    return abs(delta_hz) in offsets


def bump_pitch(delta_steps: int) -> int:
    global CW_PITCH_HZ, _pitch_flash_until
    val = CW_PITCH_HZ + delta_steps * PITCH_STEP_HZ
    val = int(round(val / PITCH_STEP_HZ)) * PITCH_STEP_HZ
    CW_PITCH_HZ = max(PITCH_MIN_HZ, min(PITCH_MAX_HZ, val))
    _pitch_flash_until = time.monotonic() + PITCH_FLASH_S
    return CW_PITCH_HZ


def reset_pitch() -> int:
    global CW_PITCH_HZ, _pitch_flash_until
    CW_PITCH_HZ = max(PITCH_MIN_HZ, min(PITCH_MAX_HZ, CW_PITCH_DEFAULT))
    _pitch_flash_until = time.monotonic() + PITCH_FLASH_S
    return CW_PITCH_HZ


def pitch_label(hz: int) -> str:
    return f"PIT {hz:+d}" if hz else "PIT 0"


SDR_KEEP_ALIVE = False   # [sdr] keep_alive (1.4.35): KiwiSDR pages answer the inactivity check themselves


def with_keep_alive(out: dict) -> dict:
    """/freq and /freq2: tell the browser script to keep the KiwiSDR session active.
    Part of the rig poll, so it ends by itself when the engine stops."""
    if SDR_KEEP_ALIVE:
        out["sdr_keep_alive"] = True
    return out


def apply_sdr_config(cfg: configparser.ConfigParser) -> None:
    global CW_PITCH_HZ, CW_OFFSET_EN, CW_PITCH_DEFAULT, CW_OFFSET_MASTER
    global PITCH_MIN_HZ, PITCH_MAX_HZ, PITCH_STEP_HZ, SDR_KEEP_ALIVE
    PITCH_MIN_HZ = cfg.getint("sdr", "pitch_min", fallback=0)
    PITCH_MAX_HZ = cfg.getint("sdr", "pitch_max", fallback=1500)
    PITCH_STEP_HZ = max(1, cfg.getint("sdr", "pitch_step", fallback=25))
    CW_PITCH_DEFAULT = cfg.getint("sdr", "cw_pitch", fallback=700)
    CW_PITCH_HZ = max(PITCH_MIN_HZ, min(PITCH_MAX_HZ, CW_PITCH_DEFAULT))
    CW_OFFSET_EN = cfg.getboolean("sdr", "cw_offset", fallback=True)
    CW_OFFSET_MASTER = CW_OFFSET_EN
    LOG.info("CW pitch = %d Hz (offset %s), E2 range %+d..%+d step %d",
             CW_PITCH_HZ, "on" if CW_OFFSET_EN else "off",
             PITCH_MIN_HZ, PITCH_MAX_HZ, PITCH_STEP_HZ)
    SDR_KEEP_ALIVE = cfg.getboolean("sdr", "keep_alive", fallback=False)
    if SDR_KEEP_ALIVE:
        LOG.info("KiwiSDR / Web-888 pages are kept active (no inactivity timeout)")


SDR_MODE_MAP = {
    "lsb": "lsb", "usb": "usb", "am": "am", "cw": "cw",
    "cw-r": "cw", "cwr": "cw", "cwu": "cw",
    # rtty = RTTY-LSB (Yaesu MD06, Kenwood FSK, Icom RTTY), rtty-r = RTTY-USB (1.4.15: was swapped)
    "data-u": "usb", "digu": "usb", "pkt-u": "usb", "rtty-r": "usb",
    "data-l": "lsb", "digl": "lsb", "pkt-l": "lsb", "rtty": "lsb",
    "fm": "nbfm", "nbfm": "nbfm", "tune": "cw", "none": "usb",
}


def sdr_mode(mode: str) -> str:
    return SDR_MODE_MAP.get((mode or "").lower(), "usb")


# SDR/userscript mode names -> internal names
SDR_TO_INTERNAL = {"usb": "usb", "lsb": "lsb", "cw": "cw", "cwn": "cw",
                   "cwu": "cw", "cw-r": "cw-r", "cwr": "cw-r", "cwl": "cw-r", "am": "am", "amn": "am",
                   "sam": "am", "nbfm": "fm", "fm": "fm", "nfm": "fm"}

# Hamlib mode names <-> internal names (used by the rigctld backend and servers)
TO_HAMLIB = {
    "usb": "USB", "lsb": "LSB", "cw": "CW", "cw-r": "CWR", "cwr": "CWR",
    "am": "AM", "fm": "FM", "nbfm": "FM",
    "data-u": "PKTUSB", "data-l": "PKTLSB",
    "rtty": "RTTY", "rtty-r": "RTTYR", "tune": "CW", "none": "USB",
}
FROM_HAMLIB = {
    "USB": "usb", "LSB": "lsb", "CW": "cw", "CWR": "cw-r", "AM": "am",
    "SAM": "am", "FM": "fm", "WFM": "fm", "PKTUSB": "data-u",
    "PKTLSB": "data-l", "RTTY": "rtty", "RTTYR": "rtty-r",
    "PKTFM": "fm", "FMN": "fm", "AMN": "am",
}


# =========================================================================== #
# Rig backends
#
# Common interface (called ONLY from rig_worker):
#   open()                          connect (runs inside the worker thread)
#   poll(skip_a, skip_b)            send the next status request(s)
#   read() -> list[tuple]           ("A", hz) / ("B", hz) / ("mode", name)
#   set_freq(vfo, hz)
#   set_mode(name) -> bool
#   close()
#   mode_writable (bool), name (str)
# =========================================================================== #
class BackendError(RuntimeError):
    pass


class IcomIPInterface:
    """Control-only UDP transport for an Icom network transceiver.

    This is the integrated form of ``icomtcp.py``.  The public backend keeps the
    historical ``icomtcp`` name, while the radio's LAN control service itself
    uses UDP session framing around normal CI-V packets.
    """

    def __init__(self, radio_ip: str, control_port: int = 50001, *,
                 timeout: float = 3.0, radio_addr: int = 0x94,
                 controller_addr: int = 0xE0, local_ip: str = ""):
        self.radio_ip = str(radio_ip).strip()
        self.control_port = int(control_port)
        self.timeout = float(timeout)
        self.local_ip = str(local_ip or "").strip()
        self.sock: Optional[socket.socket] = None
        self.session_token: Optional[bytes] = None
        self.is_connected = False
        self._next_heartbeat = 0.0
        self.PREAMBLE = b"\xFE\xFE"
        self.RADIO_ADDR = bytes([int(radio_addr) & 0xFF])
        self.CTRL_ADDR = bytes([int(controller_addr) & 0xFF])
        self.EOP = b"\xFD"

    @staticmethod
    def _credential(value: str) -> bytes:
        raw = str(value).encode("utf-8")
        if len(raw) > 16:
            raise ValueError("Icom LAN username/password must be at most 16 UTF-8 bytes")
        return raw.ljust(16, b"\x00")

    def open(self) -> None:
        if self.sock is not None:
            return
        if not self.radio_ip:
            raise ValueError("Icom LAN radio address is empty")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if self.local_ip:
            sock.bind((self.local_ip, 0))
        sock.settimeout(self.timeout)
        # A connected UDP socket filters unrelated datagrams and reports ICMP
        # errors where the operating system supports that behaviour.
        sock.connect((self.radio_ip, self.control_port))
        self.sock = sock

    def connect_and_authenticate(self, username: str, password: str) -> None:
        """Open the UDP socket and establish the Icom control session."""
        self.open()
        assert self.sock is not None
        auth = b"\x00\x01" + self._credential(username) + self._credential(password)
        try:
            self.sock.send(auth)
            data = self.sock.recv(4096)
            if len(data) < 4:
                raise ConnectionError("Icom LAN authentication returned a short reply")
        except socket.timeout as exc:
            self.close()
            raise ConnectionError(
                f"no Icom LAN login reply from {self.radio_ip}:{self.control_port}") from exc
        except Exception:
            self.close()
            raise
        self.session_token = bytes(data[:4])
        self.is_connected = True
        self._next_heartbeat = time.monotonic()
        LOG.info("icomtcp: authenticated to %s:%d", self.radio_ip, self.control_port)

    def close(self) -> None:
        self.is_connected = False
        self.session_token = None
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None

    def keepalive_if_due(self, interval: float = 0.5) -> None:
        """Send the mandatory session heartbeat when its deadline is reached."""
        if not self.is_connected or self.sock is None or self.session_token is None:
            return
        now = time.monotonic()
        if now < self._next_heartbeat:
            return
        self.sock.send(self.session_token + b"\x05\x00\x00\x00")
        self._next_heartbeat = now + max(0.1, float(interval))

    def build_civ_frame(self, command: bytes, data: bytes = b"") -> bytes:
        return (self.PREAMBLE + self.RADIO_ADDR + self.CTRL_ADDR
                + bytes(command) + bytes(data) + self.EOP)

    def build_network_frame(self, command: bytes, data: bytes = b"") -> bytes:
        if self.session_token is None:
            raise ConnectionError("Icom LAN session is not authenticated")
        civ = self.build_civ_frame(command, data)
        if len(civ) > 255:
            raise ValueError("CI-V frame is too long for the Icom LAN envelope")
        return self.session_token + b"\x06\x00" + bytes([len(civ)]) + civ

    def send_civ_command(self, command: bytes, data: bytes = b"") -> None:
        if not self.is_connected or self.sock is None:
            raise ConnectionError("Icom LAN radio is not connected")
        # Direct transport callers also get a safe default heartbeat. The
        # backend pre-calls this method with its configured interval.
        self.keepalive_if_due()
        self.sock.send(self.build_network_frame(command, data))

    @staticmethod
    def _extract_civ_frames(packet: bytes) -> list[bytes]:
        frames: list[bytes] = []
        pos = 0
        while True:
            start = packet.find(b"\xFE\xFE", pos)
            if start < 0:
                break
            end = packet.find(b"\xFD", start + 2)
            if end < 0:
                break
            frames.append(bytes(packet[start:end + 1]))
            pos = end + 1
        return frames

    def receive_civ_frames(self, *, timeout: float = 0.0,
                           max_packets: int = 32) -> list[bytes]:
        """Return all currently available CI-V frames without blocking by default."""
        if not self.is_connected or self.sock is None:
            return []
        frames: list[bytes] = []
        previous = self.sock.gettimeout()
        self.sock.settimeout(max(0.0, float(timeout)))
        try:
            for _ in range(max(1, int(max_packets))):
                try:
                    packet = self.sock.recv(65535)
                except (BlockingIOError, socket.timeout):
                    break
                if not packet:
                    break
                frames.extend(self._extract_civ_frames(packet))
        finally:
            self.sock.settimeout(previous)
        return frames

    def query_frequency(self) -> None:
        self.send_civ_command(b"\x03")

    def query_mode(self) -> None:
        self.send_civ_command(b"\x04")

    def query_vfo_frequency(self, vfo: str) -> None:
        self.send_civ_command(b"\x25", b"\x00" if vfo.upper() == "A" else b"\x01")

    @staticmethod
    def frequency_to_bcd(freq_hz: int, nbytes: int = 5) -> bytes:
        value = max(0, int(freq_hz))
        text = f"{value:0{nbytes * 2}d}"[-nbytes * 2:]
        return bytes((int(text[i - 2]) << 4) | int(text[i - 1])
                     for i in range(len(text), 0, -2))

    def set_frequency(self, freq_hz: int, vfo: Optional[str] = None) -> None:
        bcd = self.frequency_to_bcd(freq_hz)
        if vfo is None:
            self.send_civ_command(b"\x05", bcd)
        else:
            selector = b"\x00" if vfo.upper() == "A" else b"\x01"
            self.send_civ_command(b"\x25", selector + bcd)

    def set_mode(self, mode_code: int) -> None:
        self.send_civ_command(b"\x06", bytes([int(mode_code) & 0xFF]))


class SerialBackend:
    """Shared serial-port handling for the direct COM backends."""
    name = "serial"
    mode_writable = True

    def __init__(self, sec: configparser.SectionProxy, defaults: dict):
        self.port = sec.get("port", defaults.get("port", "COM1"))
        self.baud = sec.getint("baudrate", defaults.get("baudrate", 9600))
        self.stopbits = {1: serial.STOPBITS_ONE, 2: serial.STOPBITS_TWO}.get(
            sec.getint("stopbits", defaults.get("stopbits", 1)), serial.STOPBITS_ONE)
        self.parity = {"N": serial.PARITY_NONE, "E": serial.PARITY_EVEN,
                       "O": serial.PARITY_ODD}.get(
            sec.get("parity", "N").upper()[:1], serial.PARITY_NONE)
        self.databits = sec.getint("databits", 8)
        self.rtscts = sec.getboolean("rtscts", False)
        self.dtr = sec.getboolean("dtr", defaults.get("dtr", True))
        self.rts = sec.getboolean("rts", defaults.get("rts", True))
        self.ser: Optional[serial.Serial] = None
        self._rx = bytearray()

    def open(self):
        self.ser = serial.Serial(
            port=self.port, baudrate=self.baud, bytesize=self.databits,
            parity=self.parity, stopbits=self.stopbits, timeout=0.05,
            write_timeout=0.5, rtscts=self.rtscts)
        if not self.rtscts:
            try:
                self.ser.dtr = self.dtr
                self.ser.rts = self.rts
            except Exception:
                pass
        LOG.info("%s: opened %s at %d baud", self.name, self.port, self.baud)

    def close(self):
        if self.ser is not None and self.ser.is_open:
            self.ser.close()

    def _write(self, data: bytes):
        self.ser.write(data)
        self.ser.flush()

    def _read_available(self):
        try:
            n = self.ser.in_waiting
        except Exception:
            n = 0
        chunk = self.ser.read(n or 1)
        if chunk:
            self._rx.extend(chunk)
        if len(self._rx) > 4096:
            self._rx.clear()


class KenwoodBackend(SerialBackend):
    """Kenwood ASCII CAT.  dialect 'hrd' = HRD virtual port quirks."""

    MD_TO_MODE = {1: "lsb", 2: "usb", 3: "cw", 4: "fm", 5: "am",
                  6: "rtty", 7: "cw-r", 9: "rtty-r"}
    MODE_TO_MD = {"lsb": 1, "usb": 2, "cw": 3, "fm": 4, "am": 5, "rtty": 6,
                  "cw-r": 7, "rtty-r": 9, "data-u": 2, "data-l": 1}
    FREQ_RE = re.compile(r"^F([AB])(\d{1,11})$")

    def __init__(self, sec, dialect: str = "kenwood"):
        self.dialect = dialect
        if dialect == "hrd":
            defaults = {"port": "COM17", "baudrate": 57600, "stopbits": 2}
            self.name = "hrd"
            self.mode_writable = False
            self.freq_digits = 8
        else:
            defaults = {"port": "COM1", "baudrate": 9600, "stopbits": 1}
            self.name = "kenwood"
            self.mode_writable = True
            self.freq_digits = 11
        super().__init__(sec, defaults)
        fd = sec.get("freq_digits", "auto").strip().lower()
        self._fixed_digits = fd not in ("", "auto")
        if self._fixed_digits:
            self.freq_digits = int(fd)
        # Poll rotation. HRD reports mode inside IF;, a real Kenwood via MD;.
        self._rotation = (["FA", "IF", "FA", "FB"] if dialect == "hrd"
                          else ["FA", "MD", "FA", "FB", "FT"])
        self._rot = 0

    def _cmd(self, text: str):
        self._write((text + ";").encode("ascii"))

    def poll(self, skip_a: bool, skip_b: bool):
        cmd = self._rotation[self._rot % len(self._rotation)]
        self._rot += 1
        if SDR_HOLD_TX and self.dialect != "hrd":
            self._cmd("IF")
        if (cmd == "FA" and skip_a) or (cmd == "FB" and skip_b):
            return
        self._cmd(cmd)

    def read(self):
        self._read_available()
        out = []
        while b";" in self._rx:
            frame, _, rest = self._rx.partition(b";")
            self._rx = bytearray(rest)
            s = frame.decode("ascii", errors="ignore").strip()
            if not s:
                continue
            if len(s) == 3 and s[:2] == "FT" and s[2] in "01":
                out.append(("txvfo", "AB"[int(s[2])]))
                continue
            m = self.FREQ_RE.fullmatch(s)
            if m:
                if not self._fixed_digits:
                    self.freq_digits = len(m.group(2))
                out.append((m.group(1), int(m.group(2))))
                continue
            if s.startswith("MD") and len(s) >= 3 and s[2].isdigit():
                name = self.MD_TO_MODE.get(int(s[2]))
                if name:
                    out.append(("mode", name))
                continue
            if s.startswith("IF") and len(s) == 37 and s[28] in "01" and self.dialect != "hrd":
                out.append(("tx", s[28] == "1"))       # IF; P8: 0 = RX, 1 = TX
                continue
            if s.startswith("IF") and "+" in s and self.dialect == "hrd":
                # HRD: IF00107011123+000000<MODE>00000
                p = s.find("+")
                if p + 7 < len(s) and s[p + 7].isdigit():
                    name = self.MD_TO_MODE.get(int(s[p + 7]))
                    if name:
                        out.append(("mode", name))
        return out

    def set_freq(self, vfo: str, hz: int):
        w = self.freq_digits
        hz = max(0, min(10 ** w - 1, int(hz)))
        self._cmd(f"F{'A' if vfo.upper() == 'A' else 'B'}{hz:0{w}d}")

    def set_mode(self, mode: str) -> bool:
        md = self.MODE_TO_MD.get(mode.lower())
        if md is None:
            return False
        self._cmd(f"MD{md}")
        return self.mode_writable


class YaesuBackend(SerialBackend):
    """Yaesu new-style ASCII CAT (FTDX9000/10/101, FT-991, FT-710, ...)."""
    name = "yaesu"
    mode_writable = True

    CODE_TO_MODE = {"1": "lsb", "2": "usb", "3": "cw", "4": "fm", "5": "am",
                    "6": "rtty", "7": "cw-r", "8": "data-l", "9": "rtty-r",
                    "A": "fm", "B": "fm", "C": "data-u", "D": "am", "E": "data-u",
                    "F": "fm"}
    MODE_TO_CODE = {"lsb": "1", "usb": "2", "cw": "3", "fm": "4", "am": "5",
                    "rtty": "6", "cw-r": "7", "data-l": "8", "rtty-r": "9",
                    "data-u": "C"}
    FREQ_RE = re.compile(r"^F([AB])(\d{8,11})$")

    def __init__(self, sec):
        super().__init__(sec, {"port": "COM1", "baudrate": 38400, "stopbits": 1})
        fd = sec.get("freq_digits", "auto").strip().lower()
        self._fixed_digits = fd not in ("", "auto")
        self.freq_digits = int(fd) if self._fixed_digits else 9
        self._rotation = ["FA", "MD0", "FA", "FB", "FT"]
        self._rot = 0

    def _cmd(self, text: str):
        self._write((text + ";").encode("ascii"))

    def poll(self, skip_a: bool, skip_b: bool):
        cmd = self._rotation[self._rot % len(self._rotation)]
        self._rot += 1
        if SDR_HOLD_TX:
            self._cmd("TX")
        if (cmd == "FA" and skip_a) or (cmd == "FB" and skip_b):
            return
        self._cmd(cmd)

    def read(self):
        self._read_available()
        out = []
        while b";" in self._rx:
            frame, _, rest = self._rx.partition(b";")
            self._rx = bytearray(rest)
            s = frame.decode("ascii", errors="ignore").strip()
            if len(s) == 3 and s[:2] == "FT" and s[2] in "01":
                out.append(("txvfo", "AB"[int(s[2])]))
                continue
            m = self.FREQ_RE.fullmatch(s)
            if m:
                if not self._fixed_digits:
                    self.freq_digits = len(m.group(2))
                out.append((m.group(1), int(m.group(2))))
                continue
            if len(s) == 3 and s[:2] == "TX" and s[2] in "012":
                out.append(("tx", s[2] != "0"))        # 1 = CAT TX, 2 = PTT / rig TX
                continue
            if s.startswith("MD") and len(s) >= 4:
                name = self.CODE_TO_MODE.get(s[3].upper())
                if name:
                    out.append(("mode", name))
        return out

    def set_freq(self, vfo: str, hz: int):
        w = self.freq_digits
        hz = max(0, min(10 ** w - 1, int(hz)))
        self._cmd(f"F{'A' if vfo.upper() == 'A' else 'B'}{hz:0{w}d}")

    def set_mode(self, mode: str) -> bool:
        code = self.MODE_TO_CODE.get(mode.lower())
        if code is None:
            return False
        self._cmd(f"MD0{code}")
        return True


class IcomBackend(SerialBackend):
    """Icom CI-V (binary).  Frames: FE FE <to> <from> <cmd> [data] FD."""
    name = "icom"
    mode_writable = True

    CIV_TO_MODE = {0x00: "lsb", 0x01: "usb", 0x02: "am", 0x03: "cw",
                   0x04: "rtty", 0x05: "fm", 0x06: "fm", 0x07: "cw-r",
                   0x08: "rtty-r", 0x11: "am", 0x12: "am"}
    MODE_TO_CIV = {"lsb": 0x00, "usb": 0x01, "am": 0x02, "cw": 0x03,
                   "rtty": 0x04, "fm": 0x05, "cw-r": 0x07, "rtty-r": 0x08,
                   "data-u": 0x01, "data-l": 0x00}

    def __init__(self, sec):
        super().__init__(sec, {"port": "COM1", "baudrate": 19200, "stopbits": 1,
                               "dtr": False, "rts": False})
        self.addr = int(sec.get("civ_address", "0x94"), 0)       # IC-7300
        self.ctrl = int(sec.get("civ_controller", "0xE0"), 0)
        self.use_vfo_b_cmd = sec.getboolean("civ_cmd25", True)   # 0x25 sel/unsel
        self._rotation = ["f", "m", "f", "b"]
        self._rot = 0

    # ---- helpers ------------------------------------------------------------
    @staticmethod
    def _bcd_le(hz: int, nbytes: int = 5) -> bytes:
        s = f"{int(hz):0{nbytes * 2}d}"[-nbytes * 2:]
        return bytes(int(s[i - 2]) << 4 | int(s[i - 1])
                     for i in range(len(s), 0, -2))

    @staticmethod
    def _from_bcd_le(data: bytes) -> int:
        val, mul = 0, 1
        for b in data:
            val += ((b & 0x0F) + 10 * (b >> 4)) * mul
            mul *= 100
        return val

    def _frame(self, payload: bytes):
        self._write(bytes([0xFE, 0xFE, self.addr, self.ctrl]) + payload + b"\xFD")

    # ---- interface ----------------------------------------------------------
    def poll(self, skip_a: bool, skip_b: bool):
        cmd = self._rotation[self._rot % len(self._rotation)]
        self._rot += 1
        if SDR_HOLD_TX:
            self._frame(b"\x1C\x00")
        if cmd == "f" and not skip_a:
            self._frame(b"\x03")
        elif cmd == "m":
            self._frame(b"\x04")
        elif cmd == "b" and not skip_b and self.use_vfo_b_cmd:
            self._frame(b"\x25\x01")

    def read(self):
        self._read_available()
        out = []
        while True:
            start = self._rx.find(b"\xFE\xFE")
            if start < 0:
                self._rx.clear()
                break
            end = self._rx.find(b"\xFD", start + 2)
            if end < 0:
                if start:
                    del self._rx[:start]
                break
            frame = bytes(self._rx[start + 2:end])
            del self._rx[:end + 1]
            if len(frame) < 3:
                continue
            to, frm, cmd, data = frame[0], frame[1], frame[2], frame[3:]
            if frm != self.addr or to not in (self.ctrl, 0x00):
                continue                          # our own echo / other radios
            if cmd in (0x00, 0x03) and len(data) >= 5:
                out.append(("A", self._from_bcd_le(data[:5])))
            elif cmd == 0x25 and len(data) >= 6:
                out.append(("A" if data[0] == 0 else "B",
                            self._from_bcd_le(data[1:6])))
            elif cmd == 0x1C and len(data) >= 2 and data[0] == 0:
                out.append(("tx", data[1] != 0))
            elif cmd in (0x01, 0x04) and len(data) >= 1:
                name = self.CIV_TO_MODE.get(data[0])
                if name:
                    out.append(("mode", name))
            elif cmd == 0xFA and self.use_vfo_b_cmd:
                pass                              # NG; kept quiet
        return out

    def set_freq(self, vfo: str, hz: int):
        if vfo.upper() == ACTIVE_VFO:
            self._frame(b"\x05" + self._bcd_le(hz))
        elif self.use_vfo_b_cmd:
            self._frame(b"\x25\x01" + self._bcd_le(hz))

    def set_mode(self, mode: str) -> bool:
        code = self.MODE_TO_CIV.get(mode.lower())
        if code is None:
            return False
        self._frame(bytes([0x06, code]))
        if mode.lower() in ("data-u", "data-l"):
            self._frame(b"\x1A\x06\x01\x01")       # DATA1 on, filter 1
        elif mode.lower() in ("usb", "lsb"):
            self._frame(b"\x1A\x06\x00\x00")       # DATA off
        return True


class IcomTcpBackend:
    """Icom CI-V over the radio's UDP LAN control service (IC-7300MK2)."""
    name = "icomtcp"
    mode_writable = True
    CIV_TO_MODE = IcomBackend.CIV_TO_MODE
    MODE_TO_CIV = IcomBackend.MODE_TO_CIV

    def __init__(self, sec):
        self.host = (sec.get("icomtcp_host", "") or sec.get("radio_ip", "")).strip()
        self.port = sec.getint("icomtcp_port", fallback=50001)
        self.user = sec.get("icomtcp_user", fallback=sec.get("username", fallback=""))
        self.password = sec.get("icomtcp_password", fallback=sec.get("password", fallback=""))
        self.timeout = sec.getfloat("icomtcp_timeout", fallback=3.0)
        self.heartbeat = sec.getfloat("icomtcp_heartbeat", fallback=0.5)
        self.local_ip = sec.get("icomtcp_local_ip", fallback="").strip()
        self.addr = int(sec.get("civ_address", "0x94"), 0)
        self.ctrl = int(sec.get("civ_controller", "0xE0"), 0)
        self.use_vfo_b_cmd = sec.getboolean("civ_cmd25", True)
        self.radio: Optional[IcomIPInterface] = None
        self._rotation = ["f", "m", "f", "b"]
        self._rot = 0

    def open(self):
        if not self.host:
            raise BackendError("[rig] icomtcp_host is required for backend=icomtcp")
        if not self.user:
            raise BackendError("[rig] icomtcp_user is required for backend=icomtcp")
        self.radio = IcomIPInterface(
            self.host, self.port, timeout=self.timeout, radio_addr=self.addr,
            controller_addr=self.ctrl, local_ip=self.local_ip)
        self.radio.connect_and_authenticate(self.user, self.password)
        LOG.info("icomtcp: IC-7300MK2 LAN control at %s:%d, CI-V 0x%02X",
                 self.host, self.port, self.addr)

    def close(self):
        if self.radio is not None:
            self.radio.close()

    def poll(self, skip_a: bool, skip_b: bool):
        if self.radio is None:
            raise BackendError("icomtcp is not connected")
        self.radio.keepalive_if_due(self.heartbeat)
        if SDR_HOLD_TX:
            self.radio.send_civ_command(b"\x1C", b"\x00")
        cmd = self._rotation[self._rot % len(self._rotation)]
        self._rot += 1
        if cmd == "f" and not skip_a:
            self.radio.query_frequency()
        elif cmd == "m":
            self.radio.query_mode()
        elif cmd == "b" and not skip_b and self.use_vfo_b_cmd:
            self.radio.query_vfo_frequency("B")

    def read(self):
        if self.radio is None:
            return []
        out = []
        for raw in self.radio.receive_civ_frames():
            frame = raw[2:-1] if raw.startswith(b"\xFE\xFE") and raw.endswith(b"\xFD") else b""
            if len(frame) < 3:
                continue
            to, frm, cmd, data = frame[0], frame[1], frame[2], frame[3:]
            if frm != self.addr or to not in (self.ctrl, 0x00):
                continue
            if cmd in (0x00, 0x03) and len(data) >= 5:
                out.append(("A", IcomBackend._from_bcd_le(data[:5])))
            elif cmd == 0x25 and len(data) >= 6:
                out.append(("A" if data[0] == 0 else "B",
                            IcomBackend._from_bcd_le(data[1:6])))
            elif cmd == 0x1C and len(data) >= 2 and data[0] == 0:
                out.append(("tx", data[1] != 0))
            elif cmd in (0x01, 0x04) and data:
                name = self.CIV_TO_MODE.get(data[0])
                if name:
                    out.append(("mode", name))
        return out

    def set_freq(self, vfo: str, hz: int):
        if self.radio is None:
            raise BackendError("icomtcp is not connected")
        if vfo.upper() == ACTIVE_VFO:
            self.radio.set_frequency(hz)
        elif self.use_vfo_b_cmd:
            self.radio.set_frequency(hz, vfo)

    def set_mode(self, mode: str) -> bool:
        if self.radio is None:
            raise BackendError("icomtcp is not connected")
        code = self.MODE_TO_CIV.get(mode.lower())
        if code is None:
            return False
        self.radio.set_mode(code)
        if mode.lower() in ("data-u", "data-l"):
            self.radio.send_civ_command(b"\x1A", b"\x06\x01\x01")
        elif mode.lower() in ("usb", "lsb"):
            self.radio.send_civ_command(b"\x1A", b"\x06\x00\x00")
        return True


class OmniRigBackend:
    """OmniRig COM server. OmniRig owns the port and the rig definition."""
    name = "omnirig"
    mode_writable = True

    PM_FREQ, PM_FREQA, PM_FREQB = 0x02, 0x04, 0x08
    PM_CW_U, PM_CW_L = 0x00800000, 0x01000000
    PM_SSB_U, PM_SSB_L = 0x02000000, 0x04000000
    PM_DIG_U, PM_DIG_L = 0x08000000, 0x10000000
    PM_AM, PM_FM = 0x20000000, 0x40000000
    ST_ONLINE = 4
    PM_VFOAA, PM_VFOAB, PM_VFOBA, PM_VFOBB = 0x80, 0x100, 0x200, 0x400
    PM_VFOA, PM_VFOB = 0x800, 0x1000
    PM_SPLITON, PM_SPLITOFF = 0x8000, 0x10000

    def __init__(self, sec):
        self.rig_no = sec.getint("omnirig_rig", 1)
        self.tx_source = (sec.get("omnirig_tx_vfo", "auto") or "auto").strip().lower()
        # Receive VFO via the Yaesu "FR;" command (1.4.9). OmniRig's Vfo value cannot
        # say "both receivers on" (FTDX-9000 FR2 = dual receive), so ask the rig.
        self.rx_query = (sec.get("omnirig_rx_query", "auto") or "auto").strip().lower()
        # Mode via the Yaesu "MD0;" command (1.4.15). OmniRig only knows DIG_U/DIG_L, so RTTY-USB/LSB
        # and PKT-USB/LSB both arrive as data-u/data-l; the rig itself tells them apart.
        self.mode_query = (sec.get("omnirig_mode_query", "auto") or "auto").strip().lower()
        self._md_on = False
        self._md_next = 0.0
        self._md_mode = None             # internal mode from the last MD0x; reply
        self._md_ts = 0.0                # when that reply arrived
        self._md_logged = None
        self._mode_raw = None            # last OmniRig Mode value
        self._mode_raw_ts = 0.0          # when it changed
        self._fr_on = False
        self._fr_next = 0.0
        self._fr_rx = None               # "A", "B", "AB" from FR, None = unknown
        self._fr_logged = None
        self._tx_how = False             # not logged yet
        self.mode_map = {self.PM_CW_U: "cw", self.PM_CW_L: "cw-r",
                         self.PM_SSB_U: "usb", self.PM_SSB_L: "lsb",
                         self.PM_DIG_U: "data-u", self.PM_DIG_L: "data-l",
                         self.PM_AM: "am", self.PM_FM: "fm"}
        self.to_pm = {"cw": self.PM_CW_U, "cw-r": self.PM_CW_L,
                      "usb": self.PM_SSB_U, "lsb": self.PM_SSB_L,
                      "data-u": self.PM_DIG_U, "data-l": self.PM_DIG_L,
                      "am": self.PM_AM, "fm": self.PM_FM,
                      "rtty": self.PM_DIG_L, "rtty-r": self.PM_DIG_U}
        self.rig = None
        self._omni = None
        self._pending: list = []
        self._wp = 0
        self._last_status = None

    def open(self):
        import pythoncom                      # pywin32
        import win32com.client
        pythoncom.CoInitialize()
        self._omni = win32com.client.Dispatch("OmniRig.OmniRigX")
        self.rig = self._omni.Rig1 if self.rig_no == 1 else self._omni.Rig2
        try:
            self._wp = int(self.rig.WriteableParams)
        except Exception:
            self._wp = 0
        try:
            LOG.info("omnirig: Rig%d = %s (%s), WriteableParams=0x%08X",
                     self.rig_no, self.rig.RigType, self.rig.StatusStr, self._wp)
        except Exception:
            LOG.info("omnirig: Rig%d connected", self.rig_no)
        self._setup_fr_query()
        self._setup_md_query()
        self._setup_antennas()
        self._setup_tx_query()

    # ---- receive VFO from the rig (Yaesu FR; - 1.4.9) ----------------------------
    # FTDX-9000 CAT: FR0 main RX / sub off, FR1 main mute / sub off,
    #                FR2 main RX + sub RX (dual receive), FR3 main mute / sub RX.
    FR_RX = {"0": "A", "1": "A", "2": "AB", "3": "B"}

    def _setup_fr_query(self):
        mode = self.rx_query
        if mode == "auto":
            try:
                rig_type = str(self.rig.RigType).upper()
            except Exception:
                rig_type = ""
            mode = "fr" if "9000" in rig_type else "off"
        if mode != "fr":
            return
        try:
            self._ensure_events()
            self._fr_on = True
            LOG.info("omnirig: receive VFO read with FR; (omnirig_rx_query = %s)", self.rx_query)
        except Exception as exc:
            LOG.warning("omnirig: FR; query not available (%s) - RX VFO from OmniRig Vfo", exc)

    def _ensure_events(self):
        """OmniRig OnCustomReply events (FR; and MD0; replies), set up once."""
        if getattr(self, "_omni_events", None) is not None:
            return
        import win32com.client
        backend = self

        class _Events:
            def OnCustomReply(self, RigNumber, Command, Reply):
                backend._on_custom_reply(RigNumber, Command, Reply)

        self._omni_events = win32com.client.WithEvents(self._omni, _Events)

    # ---- mode from the rig (Yaesu MD0; - 1.4.15) -------------------------------
    # Yaesu new CAT (FTDX-9000/10/101/3000/5000, FT-2000, FT-950, FT-991, FT-891, FT-710):
    # MD0x; x = 1 LSB, 2 USB, 3 CW, 4 FM, 5 AM, 6 RTTY-LSB, 7 CW-R, 8 PKT-LSB, 9 RTTY-USB,
    #           A PKT-FM, B FM-N, C PKT-USB, D AM-N.  Internal: rtty = RTTY-LSB, rtty-r = RTTY-USB.
    MD_TO_MODE = {"1": "lsb", "2": "usb", "3": "cw", "4": "fm", "5": "am", "6": "rtty",
                  "7": "cw-r", "8": "data-l", "9": "rtty-r", "A": "fm", "B": "fm",
                  "C": "data-u", "D": "am"}
    # RTTY and PKT go straight to the rig: OmniRig only knows DIG, and rig files differ in
    # what they send for it (FTDX-9000V5_safe sent MD0D; for DIG_L, not a valid FTDX-9000 mode)
    MODE_TO_MD = {"rtty": "6", "rtty-r": "9", "data-l": "8", "data-u": "C"}
    MD_RIGS = ("FTDX", "FT-DX", "FT DX", "FT-2000", "FT2000", "FT-950", "FT950", "FT-991", "FT991",
               "FT-891", "FT891", "FT-710", "FT710", "FT-5000", "FT5000", "FT-3000", "FT3000")

    def _setup_md_query(self):
        mode = self.mode_query
        if mode == "auto":
            try:
                rig_type = str(self.rig.RigType).upper()
            except Exception:
                rig_type = ""
            mode = "md" if any(x in rig_type for x in self.MD_RIGS) else "off"
        if mode != "md":
            return
        try:
            self._ensure_events()
            self._md_on = True
            LOG.info("omnirig: RTTY/PKT told apart with MD0; (omnirig_mode_query = %s)", self.mode_query)
        except Exception as exc:
            LOG.warning("omnirig: MD0; query not available (%s) - RTTY shows as DATA", exc)

    # ---- TX state from the rig (Yaesu TX;, 1.4.36) -----------------------------
    # OmniRig's own Tx missed most FT8 transmissions on an FTDX-9000: other programs'
    # meter answers on the CAT line (TX2;RM07170;) make its rig file reject the answer.
    TX_REPLY = re.compile(r"TX([012]);")
    _tx_on = _tx_answered = False
    _tx_next = _tx_sent = 0.0

    def _setup_tx_query(self):
        try:
            rig_type = str(self.rig.RigType).upper()
        except Exception:
            rig_type = ""
        if not (SDR_HOLD_TX or self._ant) or not any(x in rig_type for x in self.MD_RIGS):
            return
        try:
            self._ensure_events()
            self._tx_on = True
            LOG.info("omnirig: TX state read with TX; (%s)",
                     "sdr_hold_on_tx" if SDR_HOLD_TX else "only before an antenna change")
        except Exception as exc:
            LOG.warning("omnirig: TX; query not available (%s) - TX state from OmniRig Tx", exc)

    def _poll_tx_state(self):
        """Ask TX; every 0.4 s, but never a second time while the answer is pending (max 2 s)."""
        now = time.monotonic()
        if not SDR_HOLD_TX and not any(s["want"] or s["manual"] for s in self._ant.values()):
            return
        if not self._tx_on or now < self._tx_next or (self._tx_sent and now - self._tx_sent < 2.0):
            return
        self._tx_next, self._tx_sent = now + 0.4, now
        try:
            self.rig.SendCustomCommand("TX;", 4, ";")
        except Exception as exc:
            self._tx_on = self._tx_answered = False
            LOG.warning("omnirig: TX; query stopped (%s) - TX state from OmniRig Tx", exc)

    # ---- antenna per band (Yaesu AN, 1.4.38) -----------------------------------
    # Set ANxy; x = 0 main band (VFO A), 1 sub band (VFO B), y = 1-4 antenna 1-4, 5 RX antenna.
    # Answer of an FTDX-9000D: ANxyr; r = 1 RX antenna on (AN040; also in the FTDX-5000 / FT-2000 CAT books).
    # The FTDX-9000 CAT book has ANxy; instead, y = 5-8 antenna 1-4 with the RX antenna on, or 5 = RX antenna.
    # Done once when a VFO comes on another band, so an antenna chosen by hand on the rig stays until the
    # next band change. Never while the rig transmits.
    # The rig is read first: an RX antenna that is on (chosen by hand) is put back on afterwards.
    # The books do not say whether y = 5 switches on or toggles: it is only sent after an answer that
    # shows it is needed, never repeated blindly.
    AN_REPLY = re.compile(r"AN([01])([1-8])([01]?);")
    AN_RIGS = ("9000", "101", "2000", "950", "5000", "3000", "1200")    # Yaesu rigs with the AN command
    ANT_READ_S, ANT_UNREAD_MAX = 3.0, 5      # read for the Dashboard; stop when the rig never answers
    ANT_MANUAL_S = 15.0
    ANT_SETTLE_S = 1.0       # a misread frequency lasts one OmniRig poll: wait before switching
    ANT_TRIES, ANT_RETRY_S = 6, 2.0
    ANT_TX_WAIT_S = 3.0      # no answer to TX; for this long: rely on OmniRig's Tx
    _ant: dict = {}
    _ant_odd = None
    _tx_last, _tx_last_ts = False, 0.0

    def _setup_antennas(self):
        """Yaesu rigs with an antenna command: read the antennas, and set them per band when asked."""
        self._ant = {}
        try:
            rig_type = str(self.rig.RigType).upper()
        except Exception:
            rig_type = ""
        if not (any(x in rig_type for x in self.MD_RIGS) and any(x in rig_type for x in self.AN_RIGS)):
            if ANTENNAS:
                LOG.warning("antenna_per_band: OmniRig rig type '%s' is not a Yaesu with an antenna command - "
                            "antennas are not switched", rig_type)
            return
        try:
            self._ensure_events()
        except Exception as exc:
            LOG.warning("omnirig: no answers from OmniRig (%s) - antennas are not read or switched", exc)
            return
        sub = "9000" in rig_type or "101" in rig_type                  # rigs with a sub band antenna
        # main / rx_on = last answer of the rig (None = not known); rx_ours = RX antenna put on by "+rx"
        self._ant = {v: {"band": "", "since": 0.0, "applied": "", "want": None, "next": 0.0, "rx_ours": False,
                         "asked": False, "answer": None, "main": None, "rx_on": None, "long": False,
                         "read_next": 0.0, "unread": 0, "answers": 0, "manual": None}
                     for v in ("AB" if sub else "A")}

    def _transmitting(self, now: float, since: float) -> bool:
        """True while the rig transmits, or while that is still being asked."""
        if (getattr(self, "_raw_last", None) or {}).get("Tx") == self.PM_TX:
            return True
        if not self._tx_on:
            return False
        if now - self._tx_last_ts < 1.5:
            return self._tx_last
        return now - since < self.ANT_TX_WAIT_S

    def follow_antennas(self, khz: dict) -> None:
        """khz = {"A": kHz, "B": kHz}, the accepted VFO frequencies. Called by the rig worker."""
        if self._last_status != self.ST_ONLINE:
            if RIG_ANTENNAS:
                set_rig_antennas({})
                for s in self._ant.values():
                    s["main"] = s["rx_on"] = None
            return
        now = time.monotonic()
        for vfo, s in self._ant.items():
            self._follow_band(vfo, s, khz.get(vfo), now)
            if not s["want"]:
                self._manual_rx_antenna(vfo, s, now)
            if not s["want"] and not s["manual"] and now >= s["read_next"] and s["unread"] < self.ANT_UNREAD_MAX:
                s["read_next"], s["unread"] = now + self.ANT_READ_S, s["unread"] + 1
                if s["unread"] == self.ANT_UNREAD_MAX and s["rx_on"] is None:
                    LOG.info("omnirig: the rig does not answer the antenna question (AN) for VFO %s", vfo)
                self._send_antenna(vfo)
        set_rig_antennas({v: {"ant": s["main"], "rx": s["rx_on"],
                              "pending": bool(s["want"] or s["manual"])}
                          for v, s in self._ant.items()
                          if s["rx_on"] is not None or s["unread"] >= self.ANT_UNREAD_MAX})

    def _send_antenna(self, vfo: str, y: str = "") -> None:
        """Select y (1-4, 5 = RX antenna) when given, then ask what is selected."""
        p1 = "0" if vfo == "A" else "1"
        if y in ("1", "2", "3", "4"):
            self._ant[vfo]["main"] = int(y)
        try:
            if y:
                self.rig.SendCustomCommand(f"AN{p1}{y};", 0, "")
            self.rig.SendCustomCommand(f"AN{p1};", 6, ";")
        except Exception as exc:
            LOG.warning("omnirig: antenna command failed: %s", exc)

    def request_rx_antenna(self, vfo: str, on: bool) -> None:
        """RX antenna button on the Dashboard: a choice by hand, kept over band changes."""
        s = self._ant.get(vfo)
        if s:
            now = time.monotonic()
            s["manual"] = {"on": on, "start": now, "next": now, "left": 5, "sent": "", "seen": None}

    def _manual_rx_antenna(self, vfo: str, s: dict, now: float) -> None:
        m = s["manual"]
        if not m:
            return
        name = "on" if m["on"] else "off"
        if s["rx_on"] == m["on"]:
            LOG.info("omnirig: RX antenna %s for VFO %s", name, vfo)
            s["rx_ours"], s["manual"] = False, None
            return
        if now - m["start"] > self.ANT_MANUAL_S:
            LOG.warning("omnirig: RX antenna %s for VFO %s not done (rig transmits or does not confirm)", name, vfo)
            s["manual"] = None
            return
        if now < m["next"] or not m["left"] or self._transmitting(now, m["start"]):
            return
        if m["seen"] == s["answers"]:                        # last question not answered: only ask again
            y = ""
        elif m["on"]:
            y = "5"
        elif not s["main"]:     # RX antenna on, main antenna never seen: do not guess where the TX goes
            LOG.warning("omnirig: main antenna of VFO %s not known - switch the RX antenna off on the rig", vfo)
            s["manual"] = None
            return
        else:                   # select the main antenna again; when the RX antenna stays on, 5 toggles it
            y = "5" if m["sent"] in ("1", "2", "3", "4") else str(s["main"])
        m["sent"] = y or m["sent"]
        m["left"], m["next"], m["seen"] = m["left"] - 1, now + self.ANT_RETRY_S, s["answers"]
        self._send_antenna(vfo, y)

    def _follow_band(self, vfo: str, s: dict, khz, now: float) -> None:
        band = antenna_band(khz)
        if band != s["band"]:
            s["band"], s["since"] = band, now
            s["main"], s["read_next"] = None, now            # the rig may recall another antenna
        bands = ANTENNAS.get(vfo)
        if bands and band and band != s["applied"] and now - s["since"] >= self.ANT_SETTLE_S:
            want = bands.get(band, bands.get(""))
            # rx: None = not read yet; cmd: "" = only read; main_sent: ANx1-4 sent for this change
            s.update(applied=band, want=want, next=now, left=self.ANT_TRIES, cmd="", rx=None,
                     main_sent=False, asked=False, silent=0, answer=None)
            if want:
                LOG.info("omnirig: VFO %s on %s m -> antenna %s", vfo, band, want.upper())
        if not s["want"] or band != s["applied"]:
            return
        if s["answer"] is not None:
            if self._antenna_step(vfo, s):
                s["want"] = None
                return
            s["next"] = now
        if now < s["next"] or self._transmitting(now, s["next"]):
            return
        if s["asked"]:                                       # the last question was not answered
            s["silent"] += 1
            if s["cmd"] == "5":
                s["cmd"] = ""                                # maybe done: ask, do not toggle it back
            elif s["silent"] >= 2 and not s["cmd"]:          # set the antenna without knowing the old one
                s["cmd"] = s["want"][0]
                if s["rx"] is None:
                    s["rx"] = s["want"].endswith("+rx")
        if not s["left"]:
            LOG.warning("omnirig: the rig did not confirm antenna %s for VFO %s (%s m) - check it on the rig",
                        s["want"].upper(), vfo, band)
            s["want"] = None
            return
        s["left"], s["next"], s["asked"] = s["left"] - 1, now + self.ANT_RETRY_S, True
        s["main_sent"] = s["main_sent"] or bool(s["cmd"])
        self._send_antenna(vfo, s["cmd"])

    def _antenna_step(self, vfo: str, s: dict) -> bool:
        """Use the rig's answer: True when the antenna is right, otherwise s["cmd"] is the next command."""
        y, s["answer"] = s["answer"], None
        want, want_rx = s["want"][0], s["want"].endswith("+rx")
        rx_on = y > 4
        if s["rx"] is None:                 # state before the change; "ours" = put on for the last band
            s["rx"] = want_rx or (rx_on and not s["rx_ours"])
        if y == 5 and not s["long"]:
            # may mean "RX antenna" whatever the main antenna is: only trusted after ANx1-4 was sent
            main_ok = s["main_sent"] and (s["cmd"] == "5" or want == "1")
        else:
            main_ok = str(y - 4 if rx_on else y) == want
        if main_ok and rx_on == s["rx"]:
            s["rx_ours"] = want_rx
            LOG.info("omnirig: rig confirms antenna %s for VFO %s%s", want, vfo, ", RX antenna on" if rx_on else "")
            return True
        # RX antenna to be switched on, or still on after the main antenna was selected again
        s["cmd"] = "5" if main_ok and (s["rx"] or s["cmd"] in ("1", "2", "3", "4")) else want
        return False

    def _on_antenna_reply(self, text: str) -> None:
        found = self.AN_REPLY.findall(text)
        if not found and text != self._ant_odd:
            self._ant_odd = text
            LOG.info("omnirig: antenna answer not understood: %s", text)
        for p1, y, rx in found:
            s = self._ant.get("A" if p1 == "0" else "B")
            if not s:
                continue
            y = int(y)
            if rx and y <= 4:                                # ANxyr; -> the same as y = 1-8
                y, s["long"] = y + 4 * int(rx), True
            s["rx_on"], s["unread"], s["answers"] = y > 4, 0, s["answers"] + 1
            s["long"] = s["long"] or y > 5                   # this rig answers 5-8, so 5 = ANT 1 + RX
            if y != 5:
                s["main"] = y - 4 if y > 4 else y
            elif s["long"]:
                s["main"] = 1
            # else 5 may only mean "RX antenna": keep the main antenna that was seen or sent before
            if s["want"] and s["asked"]:
                s["answer"], s["asked"], s["silent"] = y, False, 0

    def _send_md_query(self):
        try:
            self.rig.SendCustomCommand("MD0;", 5, ";")
        except Exception as exc:
            self._md_on = False
            LOG.warning("omnirig: MD0; query stopped (%s)", exc)

    def _poll_md(self, raw_mode: int):
        if not self._md_on:
            return
        now = time.monotonic()
        if raw_mode != self._mode_raw:
            # perf_counter: time.monotonic() ticks in ~16 ms steps on Windows with Python 3.8,
            # so a mode change and an older MD0; reply could get the same time stamp
            self._mode_raw, self._mode_raw_ts = raw_mode, time.perf_counter()
            self._md_next = 0.0                       # mode changed: ask the rig right away
        if now >= self._md_next:
            # quicker while the mode is DIG (RTTY or PKT?), otherwise just a slow check
            self._md_next = now + (0.5 if raw_mode in (self.PM_DIG_U, self.PM_DIG_L, 0, 1) else 2.0)
            self._send_md_query()

    def _md_mode_for(self, raw_mode: int, name):
        """Mode to report: OmniRig's DIG_U/DIG_L refined by the rig's MD0; reply (RTTY or PKT).
        Returns None while waiting for a reply newer than the last OmniRig mode change."""
        if not self._md_on:
            return name
        unknown = raw_mode in (0, 1)                  # not reported / PM_UNKNOWN: use the rig's answer
        if raw_mode not in (self.PM_DIG_U, self.PM_DIG_L) and not unknown:
            return name
        if self._md_ts < self._mode_raw_ts:
            return None                               # wait for the rig (max ~0.5 s)
        md = self._md_mode
        if unknown:
            return md or name
        return md if md in ("rtty", "rtty-r", "data-u", "data-l") else name

    @staticmethod
    def _as_text(value) -> str:
        if isinstance(value, str):
            return value
        try:
            return bytes(value).decode("ascii", "replace")
        except Exception:
            return str(value)

    def _on_custom_reply(self, rig_number, command, reply):
        if int(rig_number) != self.rig_no:
            return
        cmd = self._as_text(command)
        if cmd.startswith("TX"):
            self._tx_sent = 0.0
            m = self.TX_REPLY.search(self._as_text(reply))
            if m:
                self._tx_answered = True
                self._tx_last, self._tx_last_ts = m.group(1) != "0", time.monotonic()
                if SDR_HOLD_TX:
                    self._pending.append(("tx", self._tx_last))    # 1 = CAT TX, 2 = PTT / rig TX
            return
        if cmd.startswith("AN"):
            self._on_antenna_reply(self._as_text(reply))
            return
        if cmd.startswith("MD0"):
            text = self._as_text(reply).strip()
            mode = self.MD_TO_MODE.get(text[3:4].upper()) if text.startswith("MD0") else None
            if mode:
                self._md_mode, self._md_ts = mode, time.perf_counter()
                if text[:4] != self._md_logged:
                    self._md_logged = text[:4]
                    LOG.info("omnirig: rig answers %s -> mode %s", text, mode.upper())
            return
        if not cmd.startswith("FR"):
            return
        text = self._as_text(reply).strip()
        rx = self.FR_RX.get(text[2:3]) if text.startswith("FR") else None
        if rx:
            self._fr_rx = rx
            if text[:3] != self._fr_logged:
                self._fr_logged = text[:3]
                LOG.info("omnirig: rig answers %s -> receiving on VFO %s", text, "A+B" if rx == "AB" else rx)

    def _poll_fr(self):
        if (getattr(self, "_md_on", False) or self._tx_on) and not self._fr_on:
            try:
                import pythoncom
                pythoncom.PumpWaitingMessages()       # deliver MD0; replies
            except Exception:
                pass
        if not self._fr_on:
            return
        try:
            import pythoncom
            pythoncom.PumpWaitingMessages()
            now = time.monotonic()
            if now >= self._fr_next:
                self._fr_next = now + 1.0
                self.rig.SendCustomCommand("FR;", 4, ";")
        except Exception as exc:
            self._fr_on = False
            LOG.warning("omnirig: FR; query stopped (%s)", exc)

    def close(self):
        self._fr_on = False
        self._md_on = False
        self._tx_on = False
        self._omni_events = None
        self.rig = None
        self._omni = None

    def _prop(self, name) -> int:
        try:
            return int(getattr(self.rig, name))
        except Exception:
            return 0

    # OmniRig parameter constants (OmniRig type library) - for debug output
    PM_NAMES = {0x1: "UNKNOWN", 0x80: "VFOAA", 0x100: "VFOAB", 0x200: "VFOBA",
                0x400: "VFOBB", 0x800: "VFOA", 0x1000: "VFOB", 0x2000: "VFOEQUAL",
                0x4000: "VFOSWAP", 0x8000: "SPLITON", 0x10000: "SPLITOFF",
                0x200000: "RX", 0x400000: "TX",
                0x00800000: "CW_U", 0x01000000: "CW_L", 0x02000000: "SSB_U",
                0x04000000: "SSB_L", 0x08000000: "DIG_U", 0x10000000: "DIG_L",
                0x20000000: "AM", 0x40000000: "FM"}
    PM_RX, PM_TX = 0x200000, 0x400000
    RAW_PROPS = ("FreqA", "FreqB", "Freq", "Mode", "Split", "Vfo", "Tx")

    def _pm_name(self, v: int) -> str:
        if v == 0:
            return "0 = not reported"
        return self.PM_NAMES.get(v, "?")

    def _debug_raw(self, raw: dict) -> None:
        """Debug: every OmniRig value that changed since the last poll (1.1.21)."""
        last = getattr(self, "_raw_last", None)
        self._raw_last = dict(raw)
        if not LOG.isEnabledFor(logging.DEBUG):
            return
        if last is None:
            LOG.debug("omnirig raw: " + ", ".join(
                f"{k}={v}" if k.startswith("Freq") else f"{k}=0x{v:08X} ({self._pm_name(v)})"
                for k, v in raw.items()))
            return
        for k, v in raw.items():
            if last.get(k) == v:
                continue
            if k.startswith("Freq"):
                LOG.debug("omnirig %s: %d -> %d Hz", k, last.get(k) or 0, v)
            else:
                LOG.debug("omnirig %s: 0x%08X -> 0x%08X (%s)", k, last.get(k) or 0, v,
                          self._pm_name(v))

    def poll(self, skip_a: bool, skip_b: bool):
        try:
            status = int(self.rig.Status)
        except Exception:
            status = None
        if status != self._last_status:
            self._last_status = status
            self._online_since = time.monotonic() if status == self.ST_ONLINE else None
            try:
                LOG.info("omnirig: status %s", self.rig.StatusStr)
            except Exception:
                pass
        if status is not None and status != self.ST_ONLINE:
            return
        raw = {n: self._prop(n) for n in self.RAW_PROPS}
        self._debug_raw(raw)
        if SDR_HOLD_TX and not self._tx_answered and raw["Tx"] in (self.PM_RX, self.PM_TX):
            self._pending.append(("tx", raw["Tx"] == self.PM_TX))
        if not skip_a:
            hz = (raw["FreqA"] if ACTIVE_VFO == "A" else raw["FreqB"]) or raw["Freq"]
            if hz > 0:
                self._pending.append((ACTIVE_VFO, hz))
        if not skip_b:
            hz = raw["FreqB"] if opposite_vfo() == "B" else raw["FreqA"]
            if hz > 0:
                self._pending.append((opposite_vfo(), hz))
            elif not getattr(self, "_b_warned", False) and raw["FreqA"]:
                self._b_warned = True
                LOG.info("omnirig: rig definition reports no frequency for VFO %s "
                         "(FreqB = 0) - 2nd VFO not available", opposite_vfo())
        name = self.mode_map.get(raw["Mode"])
        md_on = getattr(self, "_md_on", False)
        if md_on:
            known = name is not None
            self._poll_md(raw["Mode"])
            name = self._md_mode_for(raw["Mode"], name)
        if name:
            self._pending.append(("mode", name))
        elif md_on and (known or raw["Mode"] in (0, 1)):
            pass                                      # waiting for the rig's MD0; answer (next poll)
        elif raw["Mode"] and raw["Mode"] not in getattr(self, "_bad_modes", set()):
            self._bad_modes = getattr(self, "_bad_modes", set()) | {raw["Mode"]}
            LOG.warning("omnirig: unknown Mode value 0x%08X (%s) - not used",
                        raw["Mode"], self._pm_name(raw["Mode"]))
        self._poll_tx_state()
        self._poll_fr()
        rx = self._fr_rx or {self.PM_VFOAA: "A", self.PM_VFOAB: "A", self.PM_VFOBA: "B",
                             self.PM_VFOBB: "B", self.PM_VFOA: "A", self.PM_VFOB: "B"}.get(raw["Vfo"])
        if rx:
            self._pending.append(("rxvfo", rx))
        self._poll_tx(raw)

    def read(self):
        out, self._pending = self._pending, []
        return out

    def set_freq(self, vfo: str, hz: int):
        order = (["FreqA", "Freq"] if vfo.upper() == "A" else ["FreqB"])
        for prop in order:
            try:
                setattr(self.rig, prop, int(hz))
                return
            except Exception as exc:
                LOG.debug("omnirig: write %s failed: %s", prop, exc)
        LOG.warning("omnirig: cannot write VFO %s frequency", vfo)

    def set_mode(self, mode: str) -> bool:
        if self._md_on:
            # an MD0; answer from before this write is stale: wait for a fresh one
            self._mode_raw_ts, self._md_next = time.perf_counter(), 0.0
        md = self.MODE_TO_MD.get(mode.lower()) if self._md_on else None
        if md:
            # OmniRig can only write DIG (= PKT): RTTY-LSB/-USB go straight to the rig (1.4.15)
            try:
                self.rig.SendCustomCommand(f"MD0{md};", 0, "")
                self._md_next = 0.0
                return True
            except Exception as exc:
                LOG.warning("omnirig: MD0%s; write failed (%s) - using DIG", md, exc)
        pm = self.to_pm.get(mode.lower())
        if pm is None:
            return False
        try:
            self.rig.Mode = pm
            return True
        except Exception as exc:
            LOG.warning("omnirig: mode write failed: %s", exc)
            return False

    # ---- TX VFO from OmniRig (1.1.20, logging 1.1.21) --------------------------
    # OmniRig returns parameter constants, not 0/1: Split = PM_SPLITON (0x8000)
    # or PM_SPLITOFF (0x10000), Vfo = PM_VFOAA/AB/BA/BB; 0 or PM_UNKNOWN (1) =
    # not reported by the rig definition. Split on = TX on VFO B.
    def _poll_tx(self, raw=None):
        src = self.tx_source
        if src == "off":
            return
        raw = raw or {"Split": self._prop("Split"), "Vfo": self._prop("Vfo")}
        tx = how = None
        if src in ("auto", "split"):
            s = raw["Split"]
            if s == self.PM_SPLITON:
                tx, how = "B", "Split"
            elif s == self.PM_SPLITOFF:
                tx, how = "A", "Split"
        if tx is None and src in ("auto", "vfo"):
            v = raw["Vfo"]
            tx = {self.PM_VFOAA: "A", self.PM_VFOAB: "B",
                  self.PM_VFOBA: "A", self.PM_VFOBB: "B"}.get(v)
            if tx:
                how = "Vfo"
        if how:
            if how != self._tx_how:
                self._tx_how = how
                LOG.info("omnirig: TX VFO from OmniRig %s (Split=0x%X, Vfo=0x%X; split on = VFO B)",
                         how, raw["Split"], raw["Vfo"])
            self._pending.append(("txvfo", tx))
            return
        since = getattr(self, "_online_since", None)
        if self._tx_how is not None and since is not None and time.monotonic() - since > 5.0:
            self._tx_how = None
            LOG.info("omnirig: no Split/Vfo state from the rig definition after 5 s "
                     "(Split=0x%X %s, Vfo=0x%X %s) - TX VFO not known. Check the rig "
                     "file status command for split (e.g. FT;) or set TX VFO = A/B",
                     raw["Split"], self._pm_name(raw["Split"]), raw["Vfo"], self._pm_name(raw["Vfo"]))

class RigctldBackend:
    """Hamlib rigctld over TCP (client).

    Talks Hamlib's extended protocol ("+f", "+F 7030000", "+m", "+M CW 0" ...)
    so every reply ends with an "RPRT n" line. Works with any rig Hamlib
    supports. Optionally starts rigctld.exe itself ([rig] rigctld_start).

    Other VFO:
      rigctld_vfo_mode = no  (default) -> "i"/"I" (split TX frequency)
      rigctld_vfo_mode = yes           -> "f VFOB"/"F VFOB ..."; only when
                                          rigctld is started with --vfo
    """
    name = "rigctld"
    mode_writable = True

    def __init__(self, sec):
        addr = (sec.get("rigctld_addr", "127.0.0.1:4533") or "").strip()
        host, _, port = addr.rpartition(":")
        if not host:                                   # "4533" or "host" only
            host, port = ("127.0.0.1", addr) if addr.isdigit() else (addr or "127.0.0.1", "4533")
        self.host = host.strip("[]") or "127.0.0.1"
        self.port = int(port or 4533)
        self.vfo_mode = sec.getboolean("rigctld_vfo_mode", False)
        self.start_cmd = (sec.get("rigctld_start", "") or "").strip()
        self.timeout = sec.getfloat("rigctld_timeout", 2.0)
        self.sock: Optional[socket.socket] = None
        self._buf = b""
        self._pending: list = []
        self._proc = None
        self._rotation = ["f", "m", "f", "b"]
        self._rot = 0
        self._b_ok = True
        self._ptt_ok = True
        self._next_connect = 0.0
        self._down_logged = False

    # ---- connection ---------------------------------------------------------
    def _start_rigctld(self):
        import shlex
        import subprocess
        args = [a.strip('"') for a in shlex.split(self.start_cmd, posix=False)]
        if not any(a in ("-t", "--port") or a.startswith("--port=") for a in args):
            args += ["-t", str(self.port)]             # listen where we connect
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(args, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL,
                                          creationflags=flags)
        except OSError as exc:
            raise BackendError(f"cannot start rigctld ({args[0]}): {exc}")
        LOG.info("rigctld: started %s (pid %d)", " ".join(args), self._proc.pid)

    def _connect(self):
        s = socket.create_connection((self.host, self.port), timeout=self.timeout)
        s.settimeout(self.timeout)
        try:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.sock, self._buf = s, b""
        self._down_logged = False
        LOG.info("rigctld: connected to %s:%d", self.host, self.port)

    def _drop(self, why: str):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self._next_connect = time.monotonic() + 2.0
        if not self._down_logged:
            LOG.warning("rigctld: connection lost (%s) - retrying every 2 s", why)
            self._down_logged = True

    def open(self):
        if self.start_cmd:
            self._start_rigctld()
        deadline = time.monotonic() + 15.0
        while True:
            try:
                self._connect()
                return
            except OSError as exc:
                if self._proc is not None and self._proc.poll() is not None:
                    raise BackendError(
                        f"rigctld exited with code {self._proc.returncode} - "
                        "check rigctld_start (model -m, port -r, speed -s)")
                if time.monotonic() > deadline:
                    raise BackendError(
                        f"cannot connect to rigctld at {self.host}:{self.port} ({exc})")
                time.sleep(0.3)

    def close(self):
        if self.sock is not None:
            try:
                self.sock.sendall(b"q\n")
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except Exception:
                self._proc.kill()
            LOG.info("rigctld: stopped")

    # ---- protocol -----------------------------------------------------------
    def _cmd(self, text: str) -> tuple[dict, int]:
        """Send one extended command; return ({key: value}, RPRT code)."""
        if self.sock is None:
            if time.monotonic() < self._next_connect:
                raise BackendError("not connected")
            try:
                self._connect()
            except OSError as exc:
                self._drop(str(exc))
                raise BackendError("not connected")
        try:
            self.sock.sendall(("+" + text + "\n").encode("ascii"))
            fields: dict = {}
            deadline = time.monotonic() + self.timeout
            while True:
                while b"\n" not in self._buf:
                    if time.monotonic() > deadline:
                        raise socket.timeout("no reply")
                    chunk = self.sock.recv(4096)
                    if not chunk:
                        raise ConnectionError("closed by rigctld")
                    self._buf += chunk
                line, _, self._buf = self._buf.partition(b"\n")
                s = line.decode("ascii", "ignore").strip()
                if s.startswith("RPRT"):
                    try:
                        return fields, int(s.split()[1])
                    except (IndexError, ValueError):
                        return fields, -1
                if ": " in s:
                    k, v = s.split(": ", 1)
                    fields[k.strip()] = v.strip()
        except (OSError, ConnectionError) as exc:
            self._drop(str(exc))
            raise BackendError(str(exc))

    def _vfo(self, vfo: str) -> str:
        return f" VFO{vfo.upper()}" if self.vfo_mode else ""

    @staticmethod
    def _hz(fields: dict, *keys) -> Optional[int]:
        for k in keys:
            if k in fields:
                try:
                    return int(float(fields[k]))
                except ValueError:
                    pass
        return None

    # ---- interface ----------------------------------------------------------
    def poll(self, skip_a: bool, skip_b: bool):
        cmd = self._rotation[self._rot % len(self._rotation)]
        self._rot += 1
        try:
            if SDR_HOLD_TX and self._ptt_ok:
                f, rc = self._cmd("t" + self._vfo(ACTIVE_VFO))
                if rc == 0 and f.get("PTT", "").isdigit():
                    self._pending.append(("tx", f["PTT"] != "0"))
                elif rc != 0:
                    self._ptt_ok = False
            if cmd == "f" and not skip_a:
                f, rc = self._cmd("f" + self._vfo(ACTIVE_VFO))
                hz = self._hz(f, "Frequency")
                if rc == 0 and hz:
                    self._pending.append((ACTIVE_VFO, hz))
            elif cmd == "m":
                f, rc = self._cmd("m" + self._vfo(ACTIVE_VFO))
                name = FROM_HAMLIB.get(f.get("Mode", "").upper())
                if rc == 0 and name:
                    self._pending.append(("mode", name))
            elif cmd == "b" and not skip_b and self._b_ok:
                other = opposite_vfo()
                if self.vfo_mode:
                    f, rc = self._cmd("f" + self._vfo(other))
                    hz = self._hz(f, "Frequency")
                else:
                    f, rc = self._cmd("i")
                    hz = self._hz(f, "TX Frequency", "TX Freq", "Frequency")
                if rc == 0 and hz:
                    self._pending.append((other, hz))
                elif rc not in (0,):
                    self._b_ok = False
                    LOG.info("rigctld: other VFO not readable on this rig (RPRT %d) "
                             "- E1 / VFO B polling disabled", rc)
        except BackendError:
            pass                                       # reconnect handled in _cmd

    def read(self):
        out, self._pending = self._pending, []
        return out

    def set_freq(self, vfo: str, hz: int):
        hz = max(0, int(hz))
        if vfo.upper() == ACTIVE_VFO:
            _, rc = self._cmd(f"F{self._vfo(vfo)} {hz}")
        elif self.vfo_mode:
            _, rc = self._cmd(f"F{self._vfo(vfo)} {hz}")
        else:
            _, rc = self._cmd(f"I {hz}")
        if rc != 0:
            LOG.warning("rigctld: set VFO %s %d Hz refused (RPRT %d)", vfo, hz, rc)

    def set_mode(self, mode: str) -> bool:
        hm = TO_HAMLIB.get(mode.lower())
        if hm is None:
            return False
        _, rc = self._cmd(f"M{self._vfo(ACTIVE_VFO)} {hm} 0")   # 0 = rig default width
        if rc != 0:
            LOG.warning("rigctld: mode %s refused (RPRT %d)", hm, rc)
            return False
        return True


class HrdIpBackend:
    """Ham Radio Deluxe Rig Control built-in IP server (TCP 7809, HRD v5/v6).

    Same link DM-780 and WSJT-X ("Ham Radio Deluxe" rig) use. HRD keeps the
    COM port; RRXP communicator only talks TCP. Each message is a 16-byte
    header (size, 0x1234ABCD, 0xABCD1234, 0) followed by a NUL-terminated
    UTF-16LE text command such as "[1] get frequency".

    Commands used:
      get context / get radios / get radio / get dropdowns
      get frequencies             -> "14070000-14074000"   (VFO A-B)
      get frequency               -> "14070000"
      set frequency-hz 14070000
      set frequencies-hz A B      (VFO B write)
      get dropdown-text {Main Mode} -> "Main Mode: USB"
      get dropdown-list {Main Mode} -> "LSB,USB,CW,..."
      set dropdown Main~Mode USB 1
    """
    name = "hrdip"
    mode_writable = True
    MAGIC_1, MAGIC_2 = 0x1234ABCD, 0xABCD1234
    HEADER = struct.Struct("<IIII")

    def __init__(self, sec):
        addr = (sec.get("hrdip_addr", "127.0.0.1:7809") or "").strip()
        host, _, port = addr.rpartition(":")
        if not host:
            host, port = ("127.0.0.1", addr) if addr.isdigit() else (addr or "127.0.0.1", "7809")
        self.host = host.strip("[]") or "127.0.0.1"
        self.port = int(port or 7809)
        self.timeout = sec.getfloat("hrdip_timeout", 2.0)
        self.radio_wanted = (sec.get("hrdip_radio", "") or "").strip()
        self.mode_dd_cfg = (sec.get("hrdip_mode_dropdown", "auto") or "auto").strip()
        self.mode_dd = "Main Mode" if self.mode_dd_cfg.lower() == "auto" else self.mode_dd_cfg
        self._mode_dd_resolved = False
        self._mode_empty = 0
        self.vfo_b_enabled = sec.getboolean("hrdip_vfo_b", True)
        self.mode_writable = sec.getboolean("hrdip_mode_write", True)
        # Optional fixed internal -> HRD mode names, e.g. "data-u=PKT-U, data-l=PKT-L"
        self.mode_override = {}
        for item in (sec.get("hrdip_modes", "") or "").split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                if k.strip() and v.strip():
                    self.mode_override[k.strip().lower()] = v.strip()
        self.sock: Optional[socket.socket] = None
        self._buf = b""
        self._ctx = ""
        self._pending: list = []
        self._rotation = ["f", "m", "f", "b"]
        self._rot = 0
        self._freqs_ok = True          # "get frequencies" supported
        self._mode_items: Optional[list] = None
        self._last = {"A": None, "B": None}
        self._next_connect = 0.0
        self._down_logged = False

    # ---- framing ------------------------------------------------------------
    def _send_frame(self, text: str):
        payload = (text + "\0").encode("utf-16-le")
        head = self.HEADER.pack(self.HEADER.size + len(payload),
                                self.MAGIC_1, self.MAGIC_2, 0)
        self.sock.sendall(head + payload)

    def _recv_exact(self, n: int, deadline: float) -> bytes:
        while len(self._buf) < n:
            if time.monotonic() > deadline:
                raise socket.timeout("no reply from HRD")
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("closed by HRD")
            self._buf += chunk
        data, self._buf = self._buf[:n], self._buf[n:]
        return data

    def _recv_frame(self) -> str:
        deadline = time.monotonic() + self.timeout
        size, m1, m2, _ = self.HEADER.unpack(self._recv_exact(self.HEADER.size, deadline))
        if m1 != self.MAGIC_1 or m2 != self.MAGIC_2 or not (16 <= size <= 1 << 20):
            raise ConnectionError("bad frame from HRD (HRD 5 or newer required)")
        body = self._recv_exact(size - self.HEADER.size, deadline)
        return body.decode("utf-16-le", "ignore").split("\0", 1)[0].strip()

    # ---- connection ---------------------------------------------------------
    def _connect(self):
        s = socket.create_connection((self.host, self.port), timeout=self.timeout)
        s.settimeout(self.timeout)
        try:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.sock, self._buf, self._ctx = s, b"", ""
        self._mode_items = None
        self._send_frame("get context")
        ctx = self._recv_frame()
        if ctx.isdigit():
            self._ctx = f"[{ctx}] "
        if self.radio_wanted:
            self._select_radio()
        try:
            radio = self._raw("get radio")
        except (OSError, ConnectionError):
            radio = "?"
        self._down_logged = False
        LOG.info("hrdip (%s): connected to HRD %s:%d, radio %s, context %s",
                 __version__, self.host, self.port, radio or "?", self._ctx.strip() or "-")
        if not self._mode_dd_resolved:
            self._resolve_mode_dropdown()

    def _resolve_mode_dropdown(self):
        """Find the HRD dropdown that holds the mode.

        The name depends on HRD's rig definition: the FTDX-9000 uses
        'Main Mode', other rigs 'Mode', 'Mode A' ... An explicit
        hrdip_mode_dropdown is tried first; if it fails, auto search follows.
        """
        try:
            reply = self._raw("get dropdowns")
        except (OSError, ConnectionError):
            reply = ""
        names = [x.strip() for x in reply.split(",") if x.strip()] \
            if not self._is_error(reply) else []
        LOG.info("hrdip: HRD dropdowns = %s", ", ".join(names) or "(none reported)")
        want = self.mode_dd_cfg.lower()
        cands: list = []
        if want != "auto":
            cands = [n for n in names if n.lower() == want] or [self.mode_dd_cfg]
        vfo = ACTIVE_VFO.lower()
        mode_names = [n for n in names if "mode" in n.lower()
                      and not any(x in n.lower() for x in ("data", "split", "dsp", "nb", "agc"))]

        def rank(n):
            l = n.lower().replace("-", " ").replace("_", " ")
            return (0 if l in ("mode", "main mode", "mode main") else
                    1 if l.endswith(" " + vfo) or l.startswith(vfo + " ") or l == "mode" + vfo else
                    2 if l.startswith("mode") else 3, len(l))

        for n in sorted(mode_names, key=rank) + \
                ["Main Mode", "Mode", "Mode A", "Mode-A", "Mode Main", "VFO-A Mode"]:
            if n not in cands:
                cands.append(n)
        for name in cands:
            try:
                text = self._raw(f"get dropdown-text {{{name}}}")
            except (OSError, ConnectionError):
                break
            if text and not self._is_error(text) and self.hrd_to_mode(text.split(":", 1)[-1]):
                self.mode_dd = name
                self._mode_dd_resolved = True
                self._mode_items = None
                LOG.info("hrdip: mode dropdown = '%s' (%s)", name, text)
                return
        self._mode_dd_resolved = False
        LOG.warning("hrdip: no mode dropdown found (tried %s) - set [rig] "
                    "hrdip_mode_dropdown to one of the dropdown names above",
                    ", ".join(cands) or "-")

    def _select_radio(self):
        """[rig] hrdip_radio: pick a radio by name or context id from 'get radios'."""
        reply = self._raw("get radios")                 # "1:FTDX9000,2:IC-7300"
        want = self.radio_wanted.lower()
        for entry in reply.split(","):
            cid, _, rname = entry.partition(":")
            if cid.strip() == want or want in rname.strip().lower():
                self._ctx = f"[{cid.strip()}] "
                return
        LOG.warning("hrdip: radio '%s' not in HRD radio list (%s) - using current radio",
                    self.radio_wanted, reply or "empty")

    def _raw(self, text: str) -> str:
        self._send_frame(self._ctx + text)
        reply = self._recv_frame()
        LOG.debug("hrdip %r -> %r", text, reply)
        return reply

    def _drop(self, why: str):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self._next_connect = time.monotonic() + 2.0
        if not self._down_logged:
            LOG.warning("hrdip: connection lost (%s) - retrying every 2 s", why)
            self._down_logged = True

    def _cmd(self, text: str) -> str:
        if self.sock is None:
            if time.monotonic() < self._next_connect:
                raise BackendError("not connected")
            try:
                self._connect()
            except (OSError, ConnectionError) as exc:
                self._drop(str(exc))
                raise BackendError("not connected")
        try:
            return self._raw(text)
        except (OSError, ConnectionError) as exc:
            self._drop(str(exc))
            raise BackendError(str(exc))

    def open(self):
        deadline = time.monotonic() + 15.0
        while True:
            try:
                self._connect()
                return
            except (OSError, ConnectionError) as exc:
                if self.sock is not None:
                    try:
                        self.sock.close()
                    except OSError:
                        pass
                    self.sock = None
                if time.monotonic() > deadline:
                    raise BackendError(
                        f"cannot connect to HRD IP server at {self.host}:{self.port} ({exc}) "
                        "- is HRD Rig Control running and connected to the radio?")
                time.sleep(0.5)

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    # ---- helpers ------------------------------------------------------------
    @staticmethod
    def _is_error(reply: str) -> bool:
        r = reply.lower()
        return r.startswith(("error", "unknown", "invalid")) or "not supported" in r

    @staticmethod
    def _int(text: str) -> Optional[int]:
        try:
            v = int(float(text.strip()))
            return v if v > 0 else None
        except (ValueError, AttributeError):
            return None

    @staticmethod
    def hrd_to_mode(text: str) -> Optional[str]:
        t = (text or "").upper().replace(" ", "").replace("_", "-")
        if not t:
            return None
        if t.startswith("CW"):
            return "cw-r" if any(x in t for x in ("-R", "CWR", "-L", "LSB")) else "cw"
        if any(x in t for x in ("PKT-U", "PKTU", "DATA-U", "DATAU", "USB-D", "DIG-U",
                                "DIGU", "PKTUSB", "DATA-USB", "D-U")):
            return "data-u"
        if any(x in t for x in ("PKT-L", "PKTL", "DATA-L", "DATAL", "LSB-D", "DIG-L",
                                "DIGL", "PKTLSB", "DATA-LSB", "D-L")):
            return "data-l"
        if t.startswith(("RTTY", "FSK")):
            return "rtty-r" if any(x in t for x in ("-U", "-R", "RTTYR", "FSKR")) else "rtty"
        if "FM" in t:
            return "fm"
        if "AM" in t:
            return "am"
        if t.startswith("USB"):
            return "usb"
        if t.startswith("LSB"):
            return "lsb"
        return None

    def _mode_list(self) -> list:
        if self._mode_items is None:
            reply = self._cmd(f"get dropdown-list {{{self.mode_dd}}}")
            self._mode_items = [x.strip() for x in reply.split(",") if x.strip()] \
                if not self._is_error(reply) else []
            LOG.info("hrdip: %s dropdown = %s", self.mode_dd,
                     ", ".join(self._mode_items) or "(not available)")
        return self._mode_items

    # ---- interface ----------------------------------------------------------
    def poll(self, skip_a: bool, skip_b: bool):
        self._poll_split()          # TX VFO from HRD Split (1.1.19)
        cmd = self._rotation[self._rot % len(self._rotation)]
        self._rot += 1
        try:
            if cmd == "f" and not skip_a:
                self._read_freqs(skip_a, skip_b)
            elif cmd == "b" and not skip_b and self.vfo_b_enabled:
                self._read_freqs(skip_a, skip_b)
            elif cmd == "m":
                if not self._mode_dd_resolved and self._mode_empty == 0:
                    self._resolve_mode_dropdown()
                reply = self._cmd(f"get dropdown-text {{{self.mode_dd}}}")
                name = self.hrd_to_mode(reply.split(":", 1)[-1])
                if name:
                    self._mode_empty = 0
                    self._pending.append(("mode", name))
                else:
                    self._mode_empty += 1
                    if self._mode_empty in (3, 30) or self._mode_empty % 150 == 0:
                        LOG.warning("hrdip: '%s' returns %r - searching mode dropdown again",
                                    self.mode_dd, reply)
                        self._resolve_mode_dropdown()
        except BackendError:
            pass                                     # reconnect handled in _cmd

    def _read_freqs(self, skip_a: bool, skip_b: bool):
        a = b = None
        if self._freqs_ok:
            reply = self._cmd("get frequencies")     # "14070000-14074000"
            parts = re.findall(r"\d+(?:\.\d+)?", reply)
            if parts and not self._is_error(reply):
                a = self._int(parts[0])
                b = self._int(parts[1]) if len(parts) > 1 else None
            else:
                self._freqs_ok = False
                LOG.info("hrdip: 'get frequencies' not supported (%r) - VFO B disabled", reply)
        if a is None:
            a = self._int(self._cmd("get frequency"))
        for vfo, hz in (("A", a), ("B", b)):
            if hz:
                self._last[vfo] = hz
                skip = skip_a if vfo == ACTIVE_VFO else skip_b
                if not skip:
                    self._pending.append((vfo, hz))

    def read(self):
        out, self._pending = self._pending, []
        return out

    def set_freq(self, vfo: str, hz: int):
        hz = max(0, int(hz))
        vfo = vfo.upper()
        if vfo == "A":
            reply = self._cmd(f"set frequency-hz {hz}")
        elif self._freqs_ok and self._last["A"]:
            reply = self._cmd(f"set frequencies-hz {self._last['A']} {hz}")
        else:
            LOG.warning("hrdip: VFO B write not available on this radio")
            return
        if self._is_error(reply):
            LOG.warning("hrdip: set VFO %s %d Hz refused: %s", vfo, hz, reply)
        else:
            self._last[vfo] = hz

    def set_mode(self, mode: str) -> bool:
        mode = mode.lower()
        if not self._mode_dd_resolved:
            self._resolve_mode_dropdown()
        items = self._mode_list()
        item = self.mode_override.get(mode)
        if item is None:
            exact = [x for x in items if x.upper() == mode.upper()]
            item = exact[0] if exact else next(
                (x for x in items if self.hrd_to_mode(x) == mode), None)
        if item is None:
            LOG.warning("hrdip: no HRD %s entry for mode %s (list: %s)",
                        self.mode_dd, mode.upper(), ", ".join(items) or "-")
            return False
        idx = items.index(item) if item in items else 0
        reply = self._cmd(f"set dropdown {self.mode_dd.replace(' ', '~')} "
                          f"{item.replace(' ', '~')} {idx}")
        if self._is_error(reply):
            LOG.warning("hrdip: mode %s refused: %s", item, reply)
            return False
        return True

    # ---- TX VFO from HRD's Split button (1.1.19) --------------------------------
    # Split on = TX on VFO B, split off = TX on VFO A. [rig] hrdip_split_button:
    # auto = look it up in "get buttons", a name = use that button, empty = off.
    _SPLIT_NAMES = ("Split", "SPLIT", "Spl_On", "Spl On", "Split TX", "SPL")

    def _find_split_button(self) -> str:
        cfg = (getattr(self, "split_button_cfg", "auto") or "").strip()
        if not cfg:
            return ""
        if cfg.lower() != "auto":
            return cfg
        try:
            reply = self._raw("get buttons")
        except Exception as exc:
            LOG.warning("hrdip: 'get buttons' failed (%s) - TX VFO not read", exc)
            return ""
        buttons = [x.strip() for x in str(reply or "").split(",") if x.strip()]
        LOG.info("HRD buttons = %s", ", ".join(buttons) or "-")
        low = {x.lower(): x for x in buttons}
        for n in self._SPLIT_NAMES:
            if n.lower() in low:
                return low[n.lower()]
        match = next((x for x in buttons if "split" in x.lower()), "")
        if not match:
            LOG.warning("hrdip: no Split button found - set [rig] hrdip_split_button "
                        "to one of the names in 'HRD buttons = ...'")
        return match

    def _poll_split(self) -> None:
        now = time.monotonic()
        if now < getattr(self, "_split_next", 0.0):
            return
        self._split_next = now + getattr(self, "split_interval", 1.0)
        if getattr(self, "split_button", None) is None:
            self.split_button = self._find_split_button()
            if self.split_button:
                LOG.info("hrdip: TX VFO from button '%s' (on = VFO B)", self.split_button)
        if not self.split_button:
            return
        try:
            reply = str(self._raw(f"get button-select {self.split_button}") or "").strip()
        except Exception as exc:
            LOG.debug("hrdip: split read failed: %s", exc)
            return
        if reply in ("1", "0"):
            set_tx_vfo("B" if reply == "1" else "A")
        else:
            LOG.debug("hrdip: unexpected split reply %r", reply)


class OpsLogCat(RigctldBackend):
    """Client of OpsLog's "Share CAT" server (Hamlib NET rigctl).

    Uses the plain short commands every NET rigctl client sends: a get answers
    with its values, one per line (or "RPRT -n"), a set with "RPRT n".
    """
    REPLY_LINES = {"f": 1, "m": 2, "s": 2, "i": 1, "t": 1}
    RETRY_S = 5.0

    def __init__(self, addr: str, timeout: float = 1.5):
        host, _, port = addr.strip().rpartition(":")
        if not host:                                   # "4534" or "host" only
            host, port = ("127.0.0.1", port) if port.isdigit() else (port, "4534")
        self.host = host.strip("[]") or "127.0.0.1"
        self.port = int(port or 4534)
        self.timeout = timeout
        self.vfo_mode = False
        self.sock: Optional[socket.socket] = None
        self._buf = b""
        self._pending: list = []
        self._proc = None
        self._next_connect = 0.0
        self._down_logged = False
        self._rot = 0
        self._unsupported: set = set()

    def _connect(self):
        # short: this runs in the rig worker, which also reads OpsLog's UDP
        s = socket.create_connection((self.host, self.port), timeout=0.5)
        s.settimeout(self.timeout)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock, self._buf = s, b""
        self._unsupported.clear()
        self._down_logged = False

    def _drop(self, why: str):
        if self.sock is not None:
            self.sock.close()
        self.sock = None
        self._next_connect = time.monotonic() + self.RETRY_S
        if not self._down_logged:
            self._down_logged = True
            LOG.warning("OpsLog CAT %s:%d not reachable (%s) - receive only until it answers. In OpsLog: "
                        "Settings > CAT > Share CAT, protocol Hamlib NET rigctl, sharing port %d",
                        self.host, self.port, why, self.port)

    def _line(self, deadline: float) -> str:
        while b"\n" not in self._buf:
            if time.monotonic() > deadline:
                raise socket.timeout("no reply")
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("closed by OpsLog")
            self._buf += chunk
        line, _, self._buf = self._buf.partition(b"\n")
        return line.decode("ascii", "ignore").strip()

    def ask(self, text: str) -> tuple[list, int]:
        """Send one command; return (value lines, RPRT code)."""
        if self.sock is None:
            if time.monotonic() < self._next_connect:
                raise BackendError("no CAT link to OpsLog")
            try:
                self._connect()
            except OSError as exc:
                self._drop(str(exc))
                raise BackendError("no CAT link to OpsLog")
        want = self.REPLY_LINES.get(text[0], 0)
        try:
            self._buf = b""
            self.sock.sendall((text + "\n").encode("ascii"))
            deadline = time.monotonic() + self.timeout
            lines: list = []
            while True:
                line = self._line(deadline)
                if line.startswith("RPRT"):
                    code = int(line.split()[1])
                    if code == 0 and want:             # belongs to the previous command
                        continue
                    return lines, code
                lines.append(line)
                if want and len(lines) == want:
                    return lines, 0
        except (OSError, ValueError, IndexError) as exc:
            self._drop(str(exc))
            raise BackendError(str(exc))

    def _get(self, cmd: str) -> Optional[list]:
        """Values, or None when OpsLog refuses the command (then not asked again)."""
        if cmd in self._unsupported:
            return None
        lines, rc = self.ask(cmd)
        if rc != 0:
            if cmd in "sit":
                self._unsupported.add(cmd)
                LOG.info("OpsLog CAT: command %s not supported (RPRT %d)", cmd, rc)
            return None
        return lines

    def poll(self, skip_a: bool, skip_b: bool):
        """Frequency at every poll; mode, split and TX state in turn. Raises BackendError."""
        self._rot += 1
        if not skip_a or self.sock is None:
            v = self._get("f")
            hz = int(float(v[0])) if v and re.fullmatch(r"\d+(\.\d+)?", v[0]) else 0
            if hz > 0 and not skip_a:
                self._pending.append((ACTIVE_VFO, hz))
        turn = self._rot % 3
        if SDR_HOLD_TX and turn != 2:
            v = self._get("t")
            if v:
                set_state(tx=v[0] not in ("", "0"))
        if turn == 1:
            v = self._get("m")
            mode = FROM_HAMLIB.get(v[0].upper()) if v else None
            if mode:
                self._pending.append(("mode", mode))
        elif turn == 2:
            v = self._get("t")
            if v:
                set_state(tx=v[0] not in ("", "0"))
        else:
            v = self._get("s")
            if v:
                split = v[0] == "1"
                self._pending.append(("txvfo", opposite_vfo() if split else ACTIVE_VFO))
                b = self._get("i") if split and not skip_b else None
                if b and b[0].split(".")[0].isdigit() and int(float(b[0])) > 0:
                    self._pending.append((opposite_vfo(), int(float(b[0]))))

    def set_freq(self, vfo: str, hz: int):
        cmd = "F" if vfo.upper() == ACTIVE_VFO else "I"
        _, rc = self.ask(f"{cmd} {max(0, int(hz))}")
        if rc != 0:
            LOG.warning("OpsLog CAT: set VFO %s %d Hz refused (RPRT %d)", vfo, hz, rc)

    def set_mode(self, mode: str) -> bool:
        hm = TO_HAMLIB.get(mode.lower())
        if hm is None:
            return False
        _, rc = self.ask(f"M {hm} 0")                  # 0 = rig default width
        if rc != 0:
            LOG.warning("OpsLog CAT: mode %s refused (RPRT %d)", hm, rc)
        return rc == 0


class OpsLogBackend:
    """Work with the logger OpsLog, which holds the radio itself.

    Two links; one is enough to follow OpsLog:
      opslog_cat   TCP to OpsLog's "Share CAT" server (Hamlib NET rigctl):
                   two-way, frequency / mode / split / TX are read and written.
      opslog_port  UDP, OpsLog's outbound "N1MM RadioInfo (freq + mode)":
                   receive only, used while the CAT link is not there.
    Without the CAT link, requests to tune are ignored (FOLLOW_ONLY).
    """
    name = "opslog"
    follow_only = "OpsLog"         # rig_worker / main: start without data

    def __init__(self, sec):
        self.host = (sec.get("opslog_host", "127.0.0.1") or "").strip() or "127.0.0.1"
        self.port = int((sec.get("opslog_port", "12060") or "").strip() or 12060)
        allowed = (sec.get("opslog_senders", "127.0.0.1") or "").replace(",", " ")
        self.allowed_senders = set(allowed.split())       # empty = any sender
        self.sock: Optional[socket.socket] = None
        cat = (sec.get("opslog_cat", "127.0.0.1:4534") or "").strip()
        self.cat = None if cat.lower() in ("", "off", "no") else OpsLogCat(cat)
        self.mode_writable = self.cat is not None
        self._linked = False
        self._last: Optional[dict] = None                 # last freq / tx freq / mode
        self._pending: list = []
        self._warned: set = set()

    def open(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setblocking(False)
        try:
            sock.bind((self.host, self.port))
        except OSError as exc:
            sock.close()
            raise BackendError(f"cannot open UDP {self.host}:{self.port} for OpsLog ({exc})")
        self.sock = sock
        self.port = int(sock.getsockname()[1])
        self._show_state()
        LOG.info("OpsLog RadioInfo UDP on %s:%d (senders %s)", self.host, self.port,
                 ", ".join(sorted(self.allowed_senders)) or "ANY")

    def close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        if self.cat is not None:
            self.cat.close()

    def _show_state(self):
        if self._linked:
            service_state("opslog", "OpsLog", f"CAT {self.cat.port}, two-way", True)
        elif self._last is not None:
            service_state("opslog", "OpsLog", f"UDP {self.port}, receive only", True)
        else:
            service_state("opslog", "OpsLog", "waiting for OpsLog", False)

    def _set_linked(self, up: bool):
        """CAT link up: requests to tune go to OpsLog. Down: they are ignored."""
        global FOLLOW_ONLY
        if up == self._linked:
            return
        self._linked = up
        FOLLOW_ONLY = "" if up else self.follow_only
        _follow_ignoring.clear()
        if up:
            LOG.info("OpsLog CAT connected to %s:%d - two-way", self.cat.host, self.cat.port)
        self._show_state()

    def _warn_once(self, key: str, text: str, *args):
        if key not in self._warned:
            self._warned.add(key)
            LOG.warning(text, *args)

    def handle_packet(self, data: bytes, sender: str = "127.0.0.1") -> bool:
        if self.allowed_senders and sender not in self.allowed_senders:
            self._warn_once("sender " + sender, "OpsLog packet refused from %s (opslog_senders = %s)",
                            sender, " ".join(sorted(self.allowed_senders)))
            return False
        info = parse_n1mm_radio_info(data)
        if info is None:
            self._warn_once("format", "UDP %d: packet from %s is not RadioInfo - in OpsLog choose the "
                            "service type \"N1MM RadioInfo (freq + mode)\"", self.port, sender)
            return False
        nr, focus = info["radio_nr"], info["focus_radio_nr"]
        if nr and focus and nr != focus:
            return False                                  # second radio, not in focus
        hz = info["freq_hz"]
        if not hz or info["is_connected"] is False:
            return False
        if info["mode_raw"] and info["mode"] is None:
            self._warn_once("mode " + info["mode_raw"],
                            "OpsLog mode %r is not mapped - only the frequency is followed", info["mode_raw"])
        tx_hz = info["tx_freq_hz"] or hz
        first = self._last is None
        new = {"hz": hz, "tx_hz": tx_hz, "mode": info["mode"] or (self._last or {}).get("mode")}
        if new != self._last:
            LOG.log(logging.INFO if first else logging.DEBUG, "OpsLog: %.3f kHz, mode %s%s", hz / 1000.0,
                    (info["mode"] or info["mode_raw"] or "?").upper(),
                    f", split TX {tx_hz / 1000.0:.3f} kHz" if abs(tx_hz - hz) > 10 else "")
        self._last = new
        if first:
            self._show_state()
        if info["is_transmitting"] is not None and (not self._linked or "t" in self.cat._unsupported):
            set_state(tx=info["is_transmitting"])
        return True

    def poll(self, skip_a: bool, skip_b: bool):
        while self.sock is not None:
            try:
                data, peer = self.sock.recvfrom(65535)
            except BlockingIOError:
                break
            except ConnectionResetError:                  # Windows: ICMP port unreachable
                continue
            self.handle_packet(data, peer[0])
        if self.cat is not None:
            try:
                self.cat.poll(skip_a, skip_b)
                self._set_linked(True)
            except BackendError:
                self._set_linked(False)
            self._pending = self.cat.read()
            if self._linked:
                return
        if self._last is None:
            return
        # OpsLog only sends on a change: repeat the last state, so a VFO A/B swap
        # in the GUI also shows OpsLog's frequency on the new active VFO
        split = abs(self._last["tx_hz"] - self._last["hz"]) > 10
        self._pending = [(ACTIVE_VFO, self._last["hz"])]
        if self._last["mode"]:
            self._pending.append(("mode", self._last["mode"]))
        if split:
            self._pending.append((opposite_vfo(), self._last["tx_hz"]))
        self._pending.append(("txvfo", opposite_vfo() if split else ACTIVE_VFO))

    def read(self):
        out, self._pending = self._pending, []
        return out

    def set_freq(self, vfo: str, hz: int):
        if self._linked:
            self.cat.set_freq(vfo, hz)

    def set_mode(self, mode: str) -> bool:
        return self._linked and self.cat.set_mode(mode)


def make_backend(cfg: configparser.ConfigParser):
    """Build the backend from [rig] (or legacy [hrd])."""
    if cfg.has_section("rig"):
        sec = cfg["rig"]
    elif cfg.has_section("hrd"):
        sec = cfg["hrd"]
        if "backend" not in sec:
            sec["backend"] = "hrd"
    else:
        raise SystemExit("Missing [rig] section")
    kind = sec.get("backend", "hrd").strip().lower()
    if kind == "hrd":
        return KenwoodBackend(sec, "hrd"), sec
    if kind == "kenwood":
        return KenwoodBackend(sec, "kenwood"), sec
    if kind == "yaesu":
        return YaesuBackend(sec), sec
    if kind == "icom":
        return IcomBackend(sec), sec
    if kind in ("icomtcp", "icom-tcp", "icomlan", "icom-lan"):
        return IcomTcpBackend(sec), sec
    if kind == "omnirig":
        return OmniRigBackend(sec), sec
    if kind == "rigctld":
        return RigctldBackend(sec), sec
    if kind in ("hrdip", "hrd-ip", "hrd_ip"):
        b = HrdIpBackend(sec)
        b.split_button_cfg = sec.get("hrdip_split_button", "auto").strip()
        return b, sec
    if kind == "opslog":
        return OpsLogBackend(sec), sec
    raise SystemExit(f"Unknown backend '{kind}' (hrd|hrdip|kenwood|yaesu|icom|icomtcp|omnirig|rigctld|opslog)")


# --------------------------------------------------------------------------- #
# Rig worker - the only thread that talks to the backend
# --------------------------------------------------------------------------- #
def rig_worker(rig, stop: threading.Event, ready: threading.Event, result: dict,
               hold_s: float = 0.6, poll_interval: float = 0.2,
               confirm_s: float = 8.0, mode_hold_s: float = 2.0):
    # 1) connect + wait for the first frequency (startup check)
    try:
        rig.open()
        follow_only = getattr(rig, "follow_only", "")
        deadline = time.monotonic() + (1.0 if follow_only else 20.0)
        got = False
        while time.monotonic() < deadline and not got and not stop.is_set():
            rig.poll(False, False)
            time.sleep(0.15)
            for ev in rig.read():
                if ev[0] == ACTIVE_VFO:
                    set_state(freq_khz=ev[1] / 1000.0)
                    got = True
                elif ev[0] in ("A", "B"):
                    set_state(freq_b_khz=ev[1] / 1000.0)
                elif ev[0] == "mode":
                    set_state(mode=map_read_mode(ev[1]))
        if not got and not follow_only:
            raise BackendError("no frequency reply from the rig")
        st0 = get_state()
        if not got:
            LOG.info("[startup] %s OK: waiting for the first frequency from %s "
                     "(CAT link, or a frequency change there)", rig.name, follow_only)
        else:
            LOG.info("[startup] %s OK: %.3f kHz, mode %s, VFO %s %s", rig.name,
                     st0["freq_khz"], (st0.get("mode") or "?").upper(), opposite_vfo(),
                     f"{st0['freq_b_khz']:.3f} kHz" if st0.get("freq_b_khz") else "not read yet")
    except Exception as exc:
        result["error"] = exc
        ready.set()
        try:
            rig.close()
        except Exception:
            pass
        return
    ready.set()

    hold_until = 0.0          # after an A write: don't even ask for A
    hold_b_until = 0.0
    mode_hold_until = 0.0     # after a mode write: ignore old-mode readbacks
    mode_wait = None          # mode just written, until the rig reports it (1.4.15)
    mode_wait_until = 0.0     # ... or until this time (rig refused / slow rig definition)
    next_poll = 0.0
    pending_hz = stale_hz = None
    pending_until = 0.0
    follow_antennas = getattr(rig, "follow_antennas", None)
    tx_check = time.monotonic() + 15.0 if SDR_HOLD_TX and rig.name not in ("hrd", "hrdip") else 0.0

    while not stop.is_set():
        # ---- queued writes (coalesced) --------------------------------------
        pending: dict = {}
        while True:
            try:
                c = _commands.get_nowait()
            except queue.Empty:
                break
            a = c["action"]
            if a == "active_freq":
                pending["active_freq"] = c["hz"]
                if "prev_hz" in c and "prev_hz" not in pending:
                    pending["prev_hz"] = c["prev_hz"]
            elif a == "opp_delta":
                pending["opp_delta"] = pending.get("opp_delta", 0) + c["delta"] * c["step"]
            elif a == "set_mode":
                pending["set_mode"] = c["mode"]
            elif a == "rx_antenna":
                if hasattr(rig, "request_rx_antenna"):
                    rig.request_rx_antenna(c["vfo"], c["on"])
            elif a == "opp_freq":
                pending["opp_freq"] = c["hz"]
                pending.pop("opp_delta", None)
        try:
            if "active_freq" in pending:
                hz = pending["active_freq"]
                if pending_hz is None:
                    if pending.get("prev_hz"):
                        stale_hz = pending["prev_hz"]
                    else:
                        cur = get_state().get("freq_khz")
                        stale_hz = int(round(cur * 1000)) if cur else None
                rig.set_freq(ACTIVE_VFO, hz)
                set_state(freq_khz=hz / 1000.0)
                hold_until = time.monotonic() + hold_s
                pending_hz = hz
                pending_until = time.monotonic() + confirm_s
                LOG.debug("wrote %s -> %d Hz", ACTIVE_VFO, hz)
            if pending.get("opp_delta"):
                st = get_state()
                base = st.get("freq_b_khz") or st.get("freq_khz") or 0
                new_b = max(0, int(round(base * 1000)) + pending["opp_delta"])
                rig.set_freq(opposite_vfo(), new_b)
                set_state(freq_b_khz=new_b / 1000.0)
                hold_b_until = time.monotonic() + hold_s
                LOG.debug("wrote %s -> %d Hz", opposite_vfo(), new_b)
            if "opp_freq" in pending:
                rig.set_freq(opposite_vfo(), pending["opp_freq"])
                set_state(freq_b_khz=pending["opp_freq"] / 1000.0)
                hold_b_until = time.monotonic() + hold_s
                LOG.debug("wrote %s -> %d Hz", opposite_vfo(), pending["opp_freq"])
            if "set_mode" in pending and rig.mode_writable:
                if rig.set_mode(map_write_mode(pending["set_mode"])):
                    set_state(mode=pending["set_mode"])
                    mode_hold_until = time.monotonic() + mode_hold_s
                    # OmniRig/HRD can report the old mode for several seconds after a write:
                    # keep the new mode until the rig confirms it (max MODE_CONFIRM_S)
                    mode_wait = pending["set_mode"]
                    mode_wait_until = time.monotonic() + max(mode_hold_s, MODE_CONFIRM_S)
        except Exception as exc:
            LOG.warning("%s write error: %s", rig.name, exc)

        # ---- poll ------------------------------------------------------------
        now = time.monotonic()
        if now >= next_poll:
            try:
                rig.poll(now < hold_until, now < hold_b_until)
            except Exception as exc:
                LOG.warning("%s poll error: %s", rig.name, exc)
            next_poll = now + poll_interval

        # ---- read ------------------------------------------------------------
        try:
            evs = rig.read()
        except Exception as exc:
            LOG.warning("%s read error: %s", rig.name, exc)
            evs = []
        now = time.monotonic()
        for ev in evs:
            if ev[0] == "tx":
                changed = ev[1] != get_state()["tx"]
                set_state(tx=ev[1])
                if changed:
                    LOG.info("rig->%s on %.3f kHz, SDR and RRXP pages on %.3f kHz", "TX" if ev[1] else "RX",
                             get_state().get("freq_khz") or 0, sdr_state().get("freq_khz") or 0)
                continue
            if ev[0] == "txvfo":
                set_tx_vfo(ev[1])
                continue
            if ev[0] == "rxvfo":
                set_rx_vfo(ev[1])
                continue
            if ev[0] == "mode":
                raw_mode = ev[1]
                mapped_mode = map_read_mode(raw_mode)
                LOG.debug("raw rig mode=%s mapped=%s current=%s",
                          raw_mode, mapped_mode, get_state().get("mode"))
                ev = ("mode", mapped_mode)   # [modemap] (1.1.20)
                if mode_wait is not None:
                    if ev[1] == mode_wait or now >= mode_wait_until:
                        if ev[1] != mode_wait:
                            LOG.info("rig did not confirm mode %s within %.0f s - rig reports %s",
                                     mode_wait.upper(), max(mode_hold_s, MODE_CONFIRM_S), ev[1].upper())
                        mode_wait = None           # confirmed (or gave up): rig is master again
                    else:
                        continue                   # old mode, rig not updated yet
                if now < mode_hold_until and ev[1] != get_state()["mode"]:
                    continue                       # old mode, rig not updated yet
                if get_state()["mode"] != ev[1]:
                    set_state(mode=ev[1])
                    LOG.debug("rig->mode %s", ev[1].upper())
                continue
            vfo, hz = ev
            if vfo != ACTIVE_VFO:
                if now >= hold_b_until:
                    new_b = round(hz / 1000.0, 3)
                    if get_state().get("freq_b_khz") != new_b:
                        LOG.debug("rig->%s %.3f kHz", vfo, new_b)
                    set_state(freq_b_khz=new_b)
                continue
            if now < hold_until:
                continue
            accept = True
            if pending_hz is not None:
                if abs(hz - pending_hz) <= 10:
                    pending_hz = stale_hz = None
                elif now >= pending_until:
                    pending_hz = stale_hz = None
                elif stale_hz is not None and abs(hz - stale_hz) <= 10:
                    accept = False
                    LOG.debug("ignored stale readback %d Hz (waiting for %d)",
                              hz, pending_hz)
                else:
                    pending_hz = stale_hz = None
            if accept:
                new = round(hz / 1000.0, 3)
                if get_state()["freq_khz"] != new:
                    set_state(freq_khz=new)
                    LOG.debug("rig->%s %.3f kHz", vfo, new)

        if follow_antennas:
            st = get_state()
            follow_antennas({ACTIVE_VFO: st.get("freq_khz"), opposite_vfo(): st.get("freq_b_khz")})

        if tx_check and now >= tx_check:
            tx_check = 0.0
            if _sdr_view.tx_ts is None:
                LOG.warning("no TX state from %s yet - sdr_hold_on_tx has no effect without it%s", rig.name,
                            " (the OmniRig rig file needs a TX status: pmTX / pmRX)"
                            if rig.name == "omnirig" else "")

        time.sleep(0.01)

    try:
        rig.close()
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# TMate2 HID input decoding
# --------------------------------------------------------------------------- #
KEY_MASKS = {"f1": 0x0001, "f2": 0x0002, "f3": 0x0004, "f4": 0x0008,
             "f5": 0x0010, "f6": 0x0020,
             "main_push": 0x0040, "e2_push": 0x0080, "e1_push": 0x0100}


class TMateInput:
    def __init__(self, hid_device, signs: Optional[dict] = None):
        self.dev = hid_device
        self._prev = {"main": None, "e1": None, "e2": None}
        # +1 = raw counter direction, -1 = inverted ([tmate2] *_reverse)
        self._sign = {"main": 1, "e1": 1, "e2": 1, **(signs or {})}
        self._keys_prev = 0x01FF
        
    @staticmethod
    def _u16(lo, hi):
        return (hi << 8) | lo

    @staticmethod
    def _wrap(cur, prev):
        d = cur - prev
        if d > 32767:
            d -= 65536
        elif d < -32768:
            d += 65536
        return d

    def poll(self) -> list[dict]:
        events: list[dict] = []
        while True:
            try:
                r = self.dev.read(64)
            except Exception:
                break
            if not r or len(r) < 9:
                break
            # On this unit bytes 3-4 are E2 and bytes 5-6 are E1.
            pos = {"main": self._u16(r[1], r[2]),
                   "e2": self._u16(r[3], r[4]),
                   "e1": self._u16(r[5], r[6])}
            for name, p in pos.items():
                pv = self._prev[name]
                self._prev[name] = p
                if pv is None:
                    continue
                d = self._wrap(p, pv) * self._sign[name]
                if d:
                    events.append({"type": "encoder", "control": name, "delta": d})
            keys = self._u16(r[7], r[8])
            newly = (~keys) & self._keys_prev
            for name, mask in KEY_MASKS.items():
                if newly & mask:
                    events.append({"type": "button", "control": name, "pressed": True})
            self._keys_prev = keys
        return events


def tmate_loop(display: TMate2Display, stop: threading.Event, refresh_hz: float,
               signs: Optional[dict] = None):
    try:
        c = getattr(display, "connect", None)
        if callable(c):
            c()
    except Exception as exc:
        LOG.error("TMate2 connect failed: %s", exc)

    hid = getattr(display, "device", None)
    reader = TMateInput(hid, signs) if hid is not None else None
    if reader is None:
        LOG.warning("TMate2 input unavailable; dial control disabled")

    set_main_text = getattr(display, "set_main_text", None)
    next_write = 0.0
    period = 1.0 / max(1.0, refresh_hz)

    while not stop.is_set():
        try:
            if reader is not None:
                for e in reader.poll():
                    LOG.debug("tmate %s", e)
                    _handle_tmate_event(e)

            now = time.monotonic()
            if now >= next_write:
                st = get_state()
                show_pitch = now < _pitch_flash_until and callable(set_main_text)
                show_step = now < _step_flash_until and callable(set_main_text)
                flashing = show_pitch or show_step
                if show_pitch:
                    set_main_text(pitch_label(CW_PITCH_HZ))
                elif show_step:
                    set_main_text(step_label(current_step_hz()))
                else:
                    display.set_frequency(int((st["freq_khz"] or 0) * 1000))
                display.set_mode(st["mode"])
                w = getattr(display, "write", None)
                if callable(w):
                    w(force=True)
                next_write = now + (0.1 if flashing else period)
            time.sleep(0.002)
        except Exception as exc:
            LOG.error("TMate2 loop error: %s", exc)
            time.sleep(0.5)

    close = getattr(display, "close", None)
    if callable(close):
        close()


def _cycle_mode(source: str = "tmate2", cycle: tuple = MODE_CYCLE):
    cur = get_state()["mode"]
    try:
        idx = cycle.index(cur)
    except ValueError:
        idx = -1
    request_mode(cycle[(idx + 1) % len(cycle)], source)


def _handle_tmate_event(e: dict):
    control = e["control"]
    step_hz = current_step_hz()

    if e["type"] == "encoder":
        delta = e["delta"]
        if control in ("main", "e1") and follow_only_ignores("tmate2"):
            return
        if control == "main":
            cur = int((get_state()["freq_khz"] or 0) * 1000)
            _commands.put({"action": "active_freq", "hz": max(0, cur + delta * step_hz)})
        elif control == "e1":
            _commands.put({"action": "opp_delta", "delta": delta, "step": step_hz})
        elif control == "e2":
            LOG.info("CW pitch -> %+d Hz", bump_pitch(delta))

    elif e["type"] == "button" and e.get("pressed"):
        if control in KEY_MODES:
            request_mode(KEY_MODES[control], "tmate2")
        elif control == "f5":
            LOG.info("step -> %d Hz", bump_step(+1))
        elif control == "f6":
            LOG.info("step -> %d Hz", bump_step(-1))
        elif control in ("main_push", "e1_push"):
            _cycle_mode()
        elif control == "e2_push":
            LOG.info("CW pitch reset -> %+d Hz (INI default)", reset_pitch())


# --------------------------------------------------------------------------- #
# Icom RC-28 remote encoder (1.4.19) - see rc28_controller.py
#   knob   tunes the active VFO (or the 2nd VFO, action vfo_b) with the
#          shared step (the same step as the TMate2 main dial)
#   TX/F1/F2  actions from [rc28] tx / f1 / f2
#   LEDs   LINK = connected, TX = rig transmits or the TX button's toggle,
#          F1/F2 = their toggle (lock / vfo_b / fine) or a short flash
# --------------------------------------------------------------------------- #
_rc28_target = {"hz": None, "until": 0.0}


def cycle_step() -> int:
    """Next step size, back to the smallest after the largest."""
    global _step_index, _step_flash_until
    _step_index = (_step_index + 1) % len(STEP_SIZES)
    _step_flash_until = time.monotonic() + STEP_FLASH_S
    return current_step_hz()


def rc28_tune(delta_hz: int) -> None:
    """Move the active VFO by delta_hz. Fast turns build on the last target,
    not on a rig readback that may still show the old frequency."""
    if follow_only_ignores("rc28"):
        return
    now = time.monotonic()
    cur = int(round((get_state().get("freq_khz") or 0) * 1000))
    base = _rc28_target["hz"] if (_rc28_target["hz"] and now < _rc28_target["until"]) else cur
    if not base:
        return
    hz = max(0, base + int(delta_hz))
    _rc28_target.update(hz=hz, until=now + 1.0)
    set_state(freq_khz=hz / 1000.0)
    _commands.put({"action": "active_freq", "hz": hz, "prev_hz": cur or None})


def rc28_tune_b(delta_hz: int) -> None:
    if follow_only_ignores("rc28"):
        return
    _commands.put({"action": "opp_delta", "delta": int(delta_hz), "step": 1})


def rc28_hooks() -> dict:
    return {
        "tune": rc28_tune,
        "tune_b": rc28_tune_b,
        "step": current_step_hz,
        "bump_step": lambda d: LOG.info("RC-28 step -> %d Hz", bump_step(d)),
        "cycle_step": lambda: LOG.info("RC-28 step -> %d Hz", cycle_step()),
        "cycle_mode": lambda: _cycle_mode("rc28", RC28_MODE_CYCLE),
        "set_mode": lambda m: request_mode(m, "rc28"),
        "tx": lambda: bool(get_state().get("tx")),
        "step_flash": lambda: time.monotonic() < _step_flash_until,
    }


def make_rc28_controller(cfg) -> "RC28Controller":
    sec = cfg["rc28"] if cfg.has_section("rc28") else {}
    actions = {}
    for key, default in (("tx", "lock"), ("f1", "step_cycle"), ("f2", "vfo_b")):
        act = (sec.get(key, default) or default).strip().lower()
        if act not in RC28_ACTIONS:
            LOG.warning("[rc28] %s = %s unknown - using %s (choices: %s)",
                        key, act, default, " ".join(RC28_ACTIONS))
            act = default
        actions[key] = act
    reverse = cfg.getboolean("rc28", "reverse", fallback=False)
    accel = cfg.getint("rc28", "acceleration", fallback=3)
    fine = cfg.getint("rc28", "fine_divisor", fallback=10)
    LOG.info("RC-28: TX = %s, F-1 = %s, F-2 = %s%s", actions["tx"], actions["f1"],
             actions["f2"], ", dial reversed" if reverse else "")
    return RC28Controller(rc28_hooks(), actions, reverse=reverse,
                          accel_threshold=accel, fine_divisor=fine)


def rc28_loop(cfg, stop: threading.Event) -> None:
    """ONLY thread on the RC-28. Waits for the device and reconnects after
    it was unplugged, so the RC-28 may be plugged in at any time."""
    ctrl = make_rc28_controller(cfg)
    vid = int(cfg.get("rc28", "vid", fallback="0x0C26"), 0)
    pid = int(cfg.get("rc28", "pid", fallback="0x001E"), 0)
    dev = RC28(vid, pid)
    service_state("rc28", "Icom RC-28", "waiting for USB", False)
    waiting_logged = False
    next_try = 0.0
    while not stop.is_set():
        try:
            if not dev.connected:
                now = time.monotonic()
                if now < next_try:
                    time.sleep(0.1)
                    continue
                next_try = now + 3.0
                if not dev.open():
                    if not waiting_logged:
                        LOG.info("RC-28 not found (USB %04X:%04X) - waiting for it", vid, pid)
                        waiting_logged = True
                    continue
                waiting_logged = False
                LOG.info("RC-28 connected")
                service_state("rc28", "Icom RC-28", "connected", True)
            for e in dev.poll():
                if e["type"] == "firmware":
                    LOG.info("RC-28 firmware %s", e["text"] or "?")
                    continue
                LOG.debug("rc28 %s", e)
                ctrl.handle(e)
            dev.set_leds(**ctrl.leds())
            time.sleep(0.005)
        except ImportError as exc:
            LOG.error("RC-28 support needs hidapi (py -m pip install hidapi): %s", exc)
            return
        except (OSError, IOError, ValueError) as exc:
            LOG.warning("RC-28 disconnected (%s)", exc)
            service_state("rc28", "Icom RC-28", "waiting for USB", False)
            dev.close(leds_off=False)
            next_try = time.monotonic() + 1.0
        except Exception as exc:
            LOG.error("RC-28 loop error: %s", exc)
            time.sleep(0.5)
    dev.close()


# --------------------------------------------------------------------------- #
# One-click userscript install
#   http://127.0.0.1:8765/install                  -> install page
#   http://127.0.0.1:8765/rrxp_sdr_sync.user.js    -> Tampermonkey install
# --------------------------------------------------------------------------- #
USERSCRIPT_NAME = "rrxp_sdr_sync.user.js"


def _bundle_dirs() -> list:
    """Folders that may hold bundled data: the EXE's unpack folder first."""
    import sys
    dirs = []
    if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
        dirs.append(Path(sys._MEIPASS))
    dirs += [_app_dir(), Path.cwd()]
    return dirs


def find_userscript() -> Optional[Path]:
    for d in _bundle_dirs():
        for p in (d / "userscripts" / USERSCRIPT_NAME, d / USERSCRIPT_NAME):
            if p.is_file():
                return p
    return None


def userscript_text(base_url: str) -> Optional[str]:
    """The userscript, adjusted to this bridge (port, update URL)."""
    p = find_userscript()
    if p is None:
        return None
    js = p.read_text(encoding="utf-8")
    script_url = f"{base_url}/{USERSCRIPT_NAME}"
    # Older scripts used BRIDGE, newer ones use BRIDGE_BASE.
    js = re.sub(r"const (BRIDGE(?:_BASE)?)\s*=\s*'[^']*';",
                lambda m: f"const {m.group(1)} = '{base_url}';", js, count=1)
    js = re.sub(r"(//\s*@downloadURL\s+).*", lambda m: m.group(1) + script_url, js, count=1)
    js = re.sub(r"(//\s*@updateURL\s+).*", lambda m: m.group(1) + script_url, js, count=1)
    m = re.search(r"https?://([^/:'\"]+)", base_url)
    host = m.group(1) if m else "127.0.0.1"
    if host not in ("127.0.0.1", "localhost") and f"@connect      {host}" not in js:
        js = js.replace("// @connect      127.0.0.1",
                        f"// @connect      127.0.0.1\n// @connect      {host}", 1)
    return js


def userscript_version(js: str) -> str:
    m = re.search(r"//\s*@version\s+(\S+)", js or "")
    return m.group(1) if m else "?"


INSTALL_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>RRXP communicator - browser script</title>
<style>
 body{{font-family:Segoe UI,Arial,sans-serif;max-width:720px;margin:40px auto;padding:0 16px;color:#222}}
 h1{{color:#1F4E79;margin-bottom:4px}} .sub{{color:#666;margin-top:0}}
 .btn{{display:inline-block;background:#1F4E79;color:#fff;padding:14px 26px;border-radius:6px;
       text-decoration:none;font-size:18px;font-weight:600;margin:18px 0}}
 .btn:hover{{background:#2E6DA4}} ol li{{margin:6px 0}} code{{background:#f2f2f2;padding:1px 5px}}
 .box{{background:#FFF4CE;border-left:5px solid #C09000;padding:10px 14px;margin:18px 0}}
 .ok{{background:#E2F0D9;border-left-color:#548235}}
</style></head><body>
<h1>RRXP communicator</h1>
<p class="sub">Browser script for WebSDR, KiwiSDR and Web-888 &ndash; version {version}</p>
{body}
</body></html>"""

INSTALL_BODY_OK = """
<a class="btn" href="/{name}">Install / update the browser script</a>
<ol>
 <li>You need the <b>Tampermonkey</b> extension
     (<a href="https://www.tampermonkey.net/" target="_blank">tampermonkey.net</a>)
     in Firefox, Chrome or Edge.</li>
 <li>Click the button above. Tampermonkey opens its install page: click <b>Install</b>
     (or <b>Update</b>).</li>
 <li>Disable or remove older OmniRig / WebSDR / KiwiSDR sync scripts in the Tampermonkey dashboard.</li>
 <li>Open a WebSDR or KiwiSDR page. When Tampermonkey asks to allow connections to
     <code>127.0.0.1</code> and the SDR list servers, choose <b>Always allow</b>.</li>
</ol>
<div class="box ok">Tampermonkey checks this address for updates while RRXP communicator is running,
so a new RRXP communicator version brings its matching script automatically.</div>
<p>If the button only shows the script text, Tampermonkey is not installed or disabled.</p>
"""

INSTALL_BODY_MISSING = """
<div class="box">The browser script <code>{name}</code> was not found next to RRXP communicator
(folder <code>userscripts</code>). Reinstall RRXP communicator from the original zip file.</div>
"""


# --------------------------------------------------------------------------- #
# HTTP server for the Tampermonkey userscripts
# --------------------------------------------------------------------------- #
class _Handler(BaseHTTPRequestHandler):
    backend_name = "?"
    base_url = "http://127.0.0.1:8765"
    n1mm_enabled = False
    _freq_reads: dict = {}
    _freq_reads_lock = threading.Lock()

    def log_message(self, *a):
        pass

    def _out(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send(self, body: bytes, ctype: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_install(self, path: str) -> bool:
        if path.endswith(".user.js"):
            js = userscript_text(self.base_url)
            if js is None:
                self._send(b"userscript not found", "text/plain; charset=utf-8", 404)
            else:
                self._send(js.encode("utf-8"), "text/javascript; charset=utf-8")
            return True
        if path in ("/install", "/install/", "/userscript"):
            js = userscript_text(self.base_url)
            body = (INSTALL_BODY_OK if js else INSTALL_BODY_MISSING).format(name=USERSCRIPT_NAME)
            html = INSTALL_PAGE.format(version=userscript_version(js), body=body)
            self._send(html.encode("utf-8"), "text/html; charset=utf-8")
            return True
        return False

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
    def _serve_dx_spots(self):
        q = new_spot_queue(wants_all_bands(self.path))
        with _dx_spot_clients_lock:
            _dx_spot_clients.add(q)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", DXCLUSTER_CORS_ORIGIN)
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            while True:
                try:
                    data = json.dumps(q.get(timeout=20), separators=(",", ":")).encode()
                    self.wfile.write(b"data: " + data + b"\n\n")
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            with _dx_spot_clients_lock:
                _dx_spot_clients.discard(q)

    def _config_out(self):
        self._out({"read_vfo": ACTIVE_VFO.lower(), "write_vfo": ACTIVE_VFO,
                   "active_vfo": ACTIVE_VFO, "cw_offset": CW_OFFSET_EN,
                   "cw_offset_master": CW_OFFSET_MASTER,
                   "cw_pitch": CW_PITCH_HZ, "backend": self.backend_name,
                   "frequency_reference": "cw_tone" if CW_OFFSET_EN else "carrier",
                   "mode_writable": MODE_WRITABLE, "n1mm_enabled": self.n1mm_enabled,
                   "version": __version__})

    def _freq_client_key(self) -> tuple:
        return (self.client_address[0], self.headers.get("Origin", ""),
                self.headers.get("User-Agent", ""))

    def _remember_freq_report(self, freq_khz, mode: str) -> None:
        if not isinstance(freq_khz, (int, float)):
            return
        now = time.monotonic()
        key = self._freq_client_key()
        with self._freq_reads_lock:
            self._freq_reads[key] = {"freq_khz": float(freq_khz), "mode": mode, "ts": now}
            if len(self._freq_reads) > 64:
                old = [k for k, v in self._freq_reads.items()
                       if now - float(v.get("ts") or 0.0) > 10.0]
                for k in old:
                    self._freq_reads.pop(k, None)

    def _last_freq_report(self) -> Optional[dict]:
        with self._freq_reads_lock:
            report = self._freq_reads.get(self._freq_client_key())
            return dict(report) if report else None

    def do_GET(self):
        path = urlparse(self.path).path
        if self._serve_install(path):
            return
        if path in ("/vfos", "/freq2"):
            self._out(vfo_payload() if path == "/vfos" else with_keep_alive(freq2_payload()))
            return
        if path == "/spots":
            self._serve_dx_spots()
            return
        if path.startswith("/events"):
            after = int(parse_qs(urlparse(self.path).query).get("after", ["0"])[0])
            with _event_lock:
                self._out({"events": [e for e in _events if e["id"] > after],
                           "sequence": _seq})
        elif path.startswith("/config"):
            self._config_out()
        elif path == "/services":
            self._out(services_payload())
        else:
            st = sdr_state()
            m_sdr = sdr_mode(st["mode"])
            f = st["freq_khz"]
            if isinstance(f, (int, float)):
                f = round(f + cw_offset_hz(m_sdr) / 1000.0, 3)
            self._remember_freq_report(f, m_sdr)
            self._out(with_keep_alive({"freq_khz": f, "mode": m_sdr}))

    def _serve_set2(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            d = json.loads(self.rfile.read(n) or b"{}")
            khz = float(d["freq_khz"])
            if khz <= 0:
                raise ValueError
        except Exception:
            self.send_response(400)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            return
        ignored = request_opposite_freq(int(round(khz * 1000)), "http2") is None
        out = vfo_payload()
        if ignored:
            out["ignored"] = ignored_reason()
        self._out(out)

    def do_POST(self):
        if urlparse(self.path).path == "/set2":
            self._serve_set2()
            return
        global ACTIVE_VFO, CW_OFFSET_EN
        path = urlparse(self.path).path
        n = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            payload = {}

        if path == "/antenna":
            # RX antenna button of the Dashboard. A web page always sends an Origin: not allowed.
            v, on = payload.get("vfo"), payload.get("rx")
            if self.headers.get("Origin"):
                self._out({"error": "only from the Dashboard"}, 403)
            elif (RIG_ANTENNAS.get(v) or {}).get("rx") is None or not isinstance(on, bool):
                self._out({"error": "no antenna known for this VFO"}, 409)
            else:
                _commands.put({"action": "rx_antenna", "vfo": v, "on": on})
                self._out({"ok": True})
        elif path.startswith("/set"):
            f = payload.get("freq_khz")
            m = payload.get("mode")
            ignored = False
            if isinstance(f, (int, float)) and f > 0:
                use_mode = sdr_mode(m) if isinstance(m, str) \
                    else sdr_mode(get_state()["mode"])
                if is_disabled_cw_feedback(f, use_mode, self._last_freq_report()):
                    LOG.debug("ignored legacy browser CW feedback %.3f kHz (offset disabled)", f)
                else:
                    carrier = f - cw_offset_hz(use_mode) / 1000.0
                    ignored = request_active_freq(int(round(carrier * 1000)), "http") is None
            if FOLLOW_ONLY and isinstance(m, str) and payload.get("source") == "gui":
                ignored = m.lower() != get_state().get("mode")     # Dashboard mode button
            if ignored:
                pass        # the mode belongs to the ignored frequency (e.g. AM broadcast)
            elif isinstance(m, str) and payload.get("source") == "gui":
                # Dashboard mode button (1.4.16): an explicit choice, any rig mode
                # (also RTTY and PKT/DATA-U), never treated as an SDR echo.
                if m.lower() in MODE_NAMES:
                    request_mode(m.lower(), "gui")
            elif isinstance(m, str) and ACCEPT_CLIENT_MODE:
                internal = SDR_TO_INTERNAL.get(m.lower())
                if internal:
                    request_mode(internal, "http")
            out = get_state()
            if ignored:
                out["ignored"] = ignored_reason()
            self._out(out)
        elif path.startswith("/config"):
            wv = payload.get("write_vfo") or payload.get("active_vfo")
            if isinstance(wv, str) and wv.upper() in ("A", "B"):
                ACTIVE_VFO = wv.upper()
            if payload.get("swap"):
                ACTIVE_VFO = opposite_vfo()
            if "cw_offset" in payload:
                # Userscripts may switch the offset off (WebSDR applies its own),
                # but never on when it was disabled in the INI / command line.
                CW_OFFSET_EN = bool(payload["cw_offset"]) and CW_OFFSET_MASTER
                LOG.info("CW pitch offset %s (via /config)",
                         "on" if CW_OFFSET_EN else "off")
            self._config_out()
        else:
            self._out(get_state())


# --------------------------------------------------------------------------- #
# rigctld protocol (TCP 4532) and rigctl-over-WebSocket (4531)
# --------------------------------------------------------------------------- #
PASSBAND = {"USB": 2400, "LSB": 2400, "CW": 500, "CWR": 500, "AM": 6000,
            "FM": 12000, "PKTUSB": 3000, "PKTLSB": 3000, "RTTY": 500,
            "RTTYR": 500}

DUMP_STATE = (
    "0\n2\n2\n"
    "150000.000000 1500000000.000000 0x1ff -1 -1 0x10000003 0x3\n"
    "0 0 0 0 0 0 0\n"
    "0 0 0 0 0 0 0\n"
    "0x1ff 1\n0x1ff 0\n0 0\n"
    "0x1e 2400\n0x2 500\n0x1 8000\n0x1 2400\n"
    "0x20 15000\n0x20 8000\n0x40 230000\n0 0\n"
    "0\n0\n0\n0\n0\n0\n0\n"
    "0x40000020\n0x20\n0\n0\n"
)
RPRT_OK = "RPRT 0\n"
RPRT_EINVAL = "RPRT -1\n"
RPRT_ENAVAIL = "RPRT -11\n"
_QUIT = "\x00QUIT"

LONG_NAMES = {
    "get_freq": "f", "set_freq": "F", "get_mode": "m", "set_mode": "M",
    "get_vfo": "v", "set_vfo": "V", "get_ptt": "t", "set_ptt": "T",
    "get_split_vfo": "s", "set_split_vfo": "S",
}
EXT_HEADER = {"f": "get_freq", "F": "set_freq", "m": "get_mode",
              "M": "set_mode", "v": "get_vfo", "V": "set_vfo",
              "t": "get_ptt", "T": "set_ptt", "s": "get_split_vfo",
              "S": "set_split_vfo"}
EXT_KEYS = {"f": ["Frequency"], "m": ["Mode", "Passband"], "v": ["VFO"],
            "t": ["PTT"], "s": ["Split", "TX VFO"]}
# Optional leading VFO argument (hamlib --vfo style): value = "A" or "B"; None = current VFO
_VFO_TOKENS = {"VFOA": "A", "MAIN": "A", "VFOB": "B", "SUB": "B", "CURRVFO": None, "CURR": None}


class Rigctl:
    """rigctl text commands against the shared state (true carrier, no pitch)."""

    def __init__(self, allow_ptt: bool = False, source: str = "rigctl"):
        self.allow_ptt = allow_ptt
        self.source = source
        self._skip_mode_until = 0.0    # after an ignored F: the M that belongs to it

    def _freq_hz(self, key: str = "freq_khz") -> int:
        # an RRXP page is a receiver: it keeps its frequency during TX (sdr_hold_on_tx)
        st = sdr_state() if self.source.startswith("ws-cat") else get_state()
        return int(round((st.get(key) or 0) * 1000))

    @staticmethod
    def _mode() -> str:
        return TO_HAMLIB.get((get_state().get("mode") or "usb").lower(), "USB")

    def execute(self, line: str) -> str:
        line = line.strip()
        if not line:
            return ""
        ext = False
        sep = "\n"
        if line[0] in "+;|,":
            ext = True
            sep = "\n" if line[0] == "+" else line[0]
            line = line[1:].strip()
        if line.startswith("\\"):
            parts = line[1:].split()
            name = parts[0] if parts else ""
            args = parts[1:]
            if name == "dump_state":
                return DUMP_STATE
            if name == "chk_vfo":
                return "CHKVFO 0\n"
            if name in ("quit", "q"):
                return _QUIT
            if name == "get_powerstat":
                return "1\n"
            if name == "get_lock_mode":
                return "0\n"
            cmd = LONG_NAMES.get(name)
            if cmd is None:
                return RPRT_ENAVAIL
        else:
            parts = line.split()
            cmd, args = parts[0], parts[1:]
            if cmd in ("q", "Q"):
                return _QUIT

        out = self._run(cmd, args)
        if not ext:
            return out
        fields = [EXT_HEADER.get(cmd, cmd) + ":" + (" " + " ".join(args) if args else "")]
        if out.startswith("RPRT"):
            fields.append(out.strip())
        else:
            vals = out.strip().split("\n")
            fields += [f"{k}: {v}" for k, v in zip(EXT_KEYS.get(cmd, []), vals)]
            fields.append("RPRT 0")
        return sep.join(fields) + "\n"

    @staticmethod
    def _split_vfo(args: list[str]) -> tuple[bool, list[str]]:
        """Strip an optional VFO token; True when it addresses the non-active (second) VFO."""
        if args and args[0].upper() in _VFO_TOKENS:
            v = _VFO_TOKENS[args[0].upper()]
            return (v is not None and v != ACTIVE_VFO), args[1:]
        return False, args

    def _run(self, cmd: str, args: list[str]) -> str:
        try:
            other = False
            if cmd in ("f", "F", "m", "M"):
                other, args = self._split_vfo(args)
            if cmd == "f":
                if other:
                    return f"{self._freq_hz('freq_b_khz')}\n"
                return f"{self._freq_hz()}\n"
            if cmd == "F":
                if other:
                    request_opposite_freq(int(float(args[0])), self.source)
                else:
                    ignored = request_active_freq(int(float(args[0])), self.source) is None
                    self._skip_mode_until = time.monotonic() + BANDPLAN_MODE_SKIP_S if ignored else 0.0
                # an ignored frequency also gets RPRT 0: an error would stop WSJT-X
                return RPRT_OK
            if cmd == "m":
                m = self._mode()
                return f"{m}\n{PASSBAND.get(m, 2400)}\n"
            if cmd == "M":
                m = FROM_HAMLIB.get(args[0].upper())
                if m is None:
                    return RPRT_EINVAL
                if time.monotonic() < self._skip_mode_until:
                    RLOG.debug("%s: mode %s ignored (frequency outside the band plan)",
                               self.source, m.upper())
                    return RPRT_OK
                # 1.4.21: an RRXP page (CAT WebSocket, ws-cat-N) is the operator's own
                # choice and always reaches the rig, like the GUI mode buttons.
                # accept_client_mode only gates SDR programs on the rigctld port.
                if ACCEPT_CLIENT_MODE or self.source.startswith("ws-cat"):
                    request_mode(m, self.source)
                else:
                    RLOG.debug("%s: mode %s ignored (accept_client_mode = no)", self.source, m.upper())
                return RPRT_OK
            if cmd == "v":
                return f"VFO{ACTIVE_VFO}\n"
            if cmd in ("V", "S"):
                return RPRT_OK
            if cmd == "t":
                return "0\n"
            if cmd == "T":
                if args and args[0] != "0" and not self.allow_ptt:
                    RLOG.warning("%s: PTT request refused (allow_ptt = no)", self.source)
                    return RPRT_ENAVAIL
                return RPRT_OK
            if cmd == "s":
                return "0\nVFOA\n"
        except (IndexError, ValueError):
            return RPRT_EINVAL
        return RPRT_ENAVAIL

    def execute_block(self, text: str) -> tuple[str, bool]:
        out = []
        for ln in text.replace("\r", "\n").split("\n"):
            r = self.execute(ln)
            if r == _QUIT:
                return "".join(out), True
            out.append(r)
        return "".join(out), False


class _ThreadingTCP(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True
    # socketserver.TCPServer defaults to a backlog of only five. A larger queue
    # is required when 25+ browser tabs reconnect together after a restart or
    # network interruption.
    request_queue_size = 128


class _RigctldTcpHandler(socketserver.StreamRequestHandler):
    rig: Rigctl = None

    def handle(self):
        peer = "%s:%d" % self.client_address
        RLOG.info("rigctld client connected %s", peer)
        try:
            for raw in self.rfile:
                resp, quit_ = self.rig.execute_block(raw.decode("ascii", "ignore"))
                if resp:
                    self.wfile.write(resp.encode("ascii"))
                    self.wfile.flush()
                if quit_:
                    break
        except (ConnectionError, OSError):
            pass
        RLOG.info("rigctld client closed %s", peer)


_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
CAT_WS_PATH = "/proxy"
CAT_STATUS_PATH = "/cat/status"
WINKEYER_WS_PATH = "/winkeyer"


def origin_allowed(origin: str, patterns) -> bool:
    """Exact origin match, or a wildcard subdomain pattern such as
    https://*.rrxp.be (scheme and port must match; the bare domain too)."""
    origin = (origin or "").strip().rstrip("/").lower()
    if not origin:
        return False
    o = urlparse(origin)
    for pat in patterns:
        pat = (pat or "").strip().rstrip("/").lower()
        if not pat:
            continue
        if "*." not in pat:
            if origin == pat:
                return True
            continue
        scheme, _, rest = pat.partition("://")
        if not rest.startswith("*."):
            continue
        hostport = rest[2:]
        domain, _, port = hostport.partition(":")
        host = o.hostname or ""
        if (o.scheme == scheme and (o.port or None) == (int(port) if port.isdigit() else None)
                and (host == domain or host.endswith("." + domain))):
            return True
    return False
WINKEYER_BAUDS = (1200, 9600)
CAT_SUBPROTOCOL = "rrxp-cat-v1"
CAT_MIN_CLIENTS = 25
CAT_DEFAULT_CLIENTS = 32
CAT_MAX_CLIENTS = 256


def normalize_cat_client_limit(value) -> int:
    """Return a supported CAT capacity with a guaranteed 25-user floor."""
    try:
        requested = int(value)
    except (TypeError, ValueError):
        requested = CAT_DEFAULT_CLIENTS
    return max(CAT_MIN_CLIENTS, min(CAT_MAX_CLIENTS, requested))


def _ws_recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("closed")
        buf += chunk
    return buf


def _ws_read_frame(sock):
    b1, b2 = _ws_recv_exact(sock, 2)
    fin, opcode = b1 & 0x80, b1 & 0x0F
    masked, length = b2 & 0x80, b2 & 0x7F
    if length == 126:
        length = struct.unpack(">H", _ws_recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack(">Q", _ws_recv_exact(sock, 8))[0]
    if length > 65536:
        raise ConnectionError("frame too large")
    # RFC 6455 requires every client-to-server frame to be masked. Browser
    # WebSockets always comply; rejecting an unmasked frame avoids accepting a
    # raw TCP stream as a CAT client by accident.
    if not masked:
        raise ValueError("unmasked WebSocket client frame")
    mask = _ws_recv_exact(sock, 4)
    data = bytearray(_ws_recv_exact(sock, length))
    for i in range(length):
        data[i] ^= mask[i % 4]
    return bool(fin), opcode, bytes(data)


def _ws_send(sock, payload: bytes, opcode: int = 0x1):
    n = len(payload)
    if n < 126:
        head = struct.pack(">BB", 0x80 | opcode, n)
    elif n < 65536:
        head = struct.pack(">BBH", 0x80 | opcode, 126, n)
    else:
        head = struct.pack(">BBQ", 0x80 | opcode, 127, n)
    sock.sendall(head + payload)


class _WsRigctlHandler(socketserver.BaseRequestHandler):
    allow_ptt: bool = False
    allowed_origins: set = set()
    log_traffic: bool = False
    max_clients: int = CAT_DEFAULT_CLIENTS
    _clients: set[int] = set()
    _clients_lock = threading.Lock()
    # WinKeyer bridge (1.4.3): the RRXP built-in browser gives the RRXPV2 page a
    # virtual Web Serial port that talks to this WebSocket, so the page never
    # needs the browser's COM-port picker. One client at a time.
    winkeyer_port: str = ""
    winkeyer_origins: set = set()
    winkeyer_opener = None            # tests: callable(port, baud, stopbits) -> serial-like
    rotator_enabled: bool = False     # /rotator WebSocket for the RRXP pages (1.4.27)
    _wk_lock = threading.Lock()

    @classmethod
    def _claim_client_slot(cls) -> Optional[int]:
        with cls._clients_lock:
            for slot in range(1, normalize_cat_client_limit(cls.max_clients) + 1):
                if slot not in cls._clients:
                    cls._clients.add(slot)
                    return slot
        return None

    @classmethod
    def _release_client_slot(cls, slot: Optional[int]) -> None:
        if slot is None:
            return
        with cls._clients_lock:
            cls._clients.discard(slot)

    @classmethod
    def cat_status(cls) -> dict:
        with cls._clients_lock:
            connected = len(cls._clients)
            slots = sorted(cls._clients)
        return {
            "service": "rrxp-cat-websocket",
            "version": __version__,
            "path": CAT_WS_PATH,
            "subprotocol": CAT_SUBPROTOCOL,
            "connected_clients": connected,
            "max_clients": normalize_cat_client_limit(cls.max_clients),
            "minimum_supported_clients": CAT_MIN_CLIENTS,
            "listen_backlog": _ThreadingTCP.request_queue_size,
            "slots": slots,
        }

    def _read_http_request(self):
        """Read one HTTP request and return (method, path, headers)."""
        req = b""
        while b"\r\n\r\n" not in req:
            chunk = self.request.recv(4096)
            if not chunk:
                return None
            req += chunk
            if len(req) > 16384:
                return None
        head, _, self._body = req.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        first = lines[0].split()
        if len(first) < 2:
            return None
        hdr = {}
        for ln in lines[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                hdr[k.strip().lower()] = v.strip()
        return first[0].upper(), first[1], hdr

    def _http_reply(self, status: str, headers: dict[str, str] | None = None,
                    body: bytes = b"") -> None:
        values = dict(headers or {})
        values.setdefault("Content-Length", str(len(body)))
        head = [f"HTTP/1.1 {status}"] + [f"{k}: {v}" for k, v in values.items()]
        self.request.sendall(("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + body)

    def _serve_spots_http(self, method: str, origin: str, all_bands: bool = False) -> None:
        cors = DXCLUSTER_CORS_ORIGIN or "*"
        common = {
            "Access-Control-Allow-Origin": cors,
            "Access-Control-Allow-Methods": "GET, OPTIONS",
            "Access-Control-Allow-Headers": "Cache-Control",
            "Vary": "Origin",
        }
        if method == "OPTIONS":
            self._http_reply("204 No Content", common)
            return
        if method != "GET":
            self._http_reply("405 Method Not Allowed", {
                **common, "Allow": "GET, OPTIONS", "Content-Type": "text/plain; charset=utf-8"
            }, b"Method not allowed\n")
            return

        q = new_spot_queue(all_bands)
        with _dx_spot_clients_lock:
            _dx_spot_clients.add(q)
        headers = {
            **common,
            "Content-Type": "text/event-stream; charset=utf-8",
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
        # SSE responses are intentionally open-ended, so do not send Content-Length.
        head = ["HTTP/1.1 200 OK"] + [f"{k}: {v}" for k, v in headers.items()]
        self.request.sendall(("\r\n".join(head) + "\r\n\r\n: connected\n\n").encode("latin-1"))
        RLOG.info("DX spot client connected, origin %s path /spots%s", origin or "-",
                  " (all bands)" if all_bands else
                  f" (bands {', '.join(sorted(RRXP_SPOT_BANDS, key=lambda b: -int(b) if b.isdigit() else 0)) or 'all'})")
        try:
            while True:
                try:
                    data = json.dumps(q.get(timeout=20), separators=(",", ":")).encode("utf-8")
                    self.request.sendall(b"data: " + data + b"\n\n")
                except queue.Empty:
                    self.request.sendall(b": keepalive\n\n")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            with _dx_spot_clients_lock:
                _dx_spot_clients.discard(q)
            RLOG.info("DX spot client closed")

    def _serve_cat_status(self, method: str, origin: str) -> None:
        cors = origin.rstrip("/") if origin and origin.rstrip("/") in self.allowed_origins else ""
        common = {
            "Access-Control-Allow-Methods": "GET, OPTIONS",
            "Access-Control-Allow-Headers": "Cache-Control",
            "Vary": "Origin",
        }
        if cors:
            common["Access-Control-Allow-Origin"] = cors
        elif origin and self.allowed_origins:
            self._http_reply("403 Forbidden", {"Content-Type": "text/plain; charset=utf-8"},
                             b"Origin not allowed\n")
            return
        if method == "OPTIONS":
            self._http_reply("204 No Content", common)
            return
        if method != "GET":
            self._http_reply("405 Method Not Allowed", {
                **common, "Allow": "GET, OPTIONS", "Content-Type": "text/plain; charset=utf-8"
            }, b"Method not allowed\n")
            return
        body = (json.dumps(self.cat_status(), separators=(",", ":")) + "\n").encode("utf-8")
        self._http_reply("200 OK", {**common, "Content-Type": "application/json; charset=utf-8",
                                    "Cache-Control": "no-store"}, body)

    def _serve_wsjtx_log(self, method: str, hdr: dict[str, str]) -> None:
        """QSO from the RRXPV2 web app (WinKeyer panel, F12 Log) as WSJT-X UDP messages
        (type 5 QSO Logged + type 12 Logged ADIF) to a logbook program. Only for origins in
        allowed_origins; logbook host and port come from the user's profile in the web app."""
        origin = hdr.get("origin", "").rstrip("/")
        allowed = bool(origin) and origin in self.allowed_origins
        cors = {"Access-Control-Allow-Origin": origin if allowed else "null",
                "Access-Control-Allow-Methods": "POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type",
                "Access-Control-Allow-Private-Network": "true", "Vary": "Origin",
                "Content-Type": "application/json"}
        if not allowed:
            self._http_reply("403 Forbidden", cors, b'{"error":"origin not allowed"}')
            return
        if method == "OPTIONS":
            self._http_reply("204 No Content", cors)
            return
        if method != "POST":
            self._http_reply("405 Method Not Allowed", cors, b"{}")
            return
        try:
            n = int(hdr.get("content-length", "0"))
            if n > 8192:
                raise ValueError("too large")
            body = self._body
            while len(body) < n:
                chunk = self.request.recv(n - len(body))
                if not chunk:
                    break
                body += chunk
            q = wsjtx_log.parse(json.loads(body[:n] or b"{}"))
            sent = wsjtx_log.send(q)
            RLOG.info("QSO %s %.3f kHz %s logged via UDP (%s, %d datagrams) to %s:%d",
                      q["call"], q["freq_hz"] / 1000, q["mode"], q["format"], sent, q["host"], q["port"])
            self._http_reply("200 OK", cors, json.dumps(
                {"ok": True, "sent": sent, "to": f"{q['host']}:{q['port']}"}).encode())
        except (ValueError, KeyError, TypeError) as exc:
            self._http_reply("400 Bad Request", cors, json.dumps({"error": str(exc) or "bad request"}).encode())
        except OSError as exc:
            RLOG.warning("WSJT-X UDP log failed: %s", exc)
            self._http_reply("502 Bad Gateway", cors, json.dumps({"error": str(exc)}).encode())

    def _serve_credentials(self, method: str, hdr: dict[str, str]) -> None:
        """Per-origin storage of the RRXPV2 login; only for origins listed in allowed_origins."""
        origin = hdr.get("origin", "").rstrip("/")
        allowed = bool(origin) and origin in self.allowed_origins
        cors = {"Access-Control-Allow-Origin": origin if allowed else "null",
                "Access-Control-Allow-Methods": "GET, PUT, DELETE, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type", "Vary": "Origin",
                "Access-Control-Allow-Private-Network": "true",
                "Content-Type": "application/json"}
        if not allowed:
            self._http_reply("403 Forbidden", cors, b'{"error":"origin not allowed"}')
            return
        if method == "OPTIONS":
            self._http_reply("204 No Content", cors)
            return
        import rrxp_credentials as credentials
        try:
            if method == "GET":
                self._http_reply("200 OK", cors, json.dumps(credentials.get(origin) or {}).encode())
            elif method == "PUT":
                n = int(hdr.get("content-length", "0"))
                if not 0 < n <= 4096:
                    raise ValueError
                body = self._body
                while len(body) < n:
                    chunk = self.request.recv(n - len(body))
                    if not chunk:
                        break
                    body += chunk
                d = json.loads(body[:n] or b"{}")
                u, p = d.get("username"), d.get("password")
                if not (isinstance(u, str) and isinstance(p, str) and u and p):
                    raise ValueError
                credentials.put(origin, u, p)
                self._http_reply("200 OK", cors, b'{"ok":true}')
            elif method == "DELETE":
                credentials.delete(origin)
                self._http_reply("200 OK", cors, b'{"ok":true}')
            else:
                self._http_reply("405 Method Not Allowed", cors, b"{}")
        except (ValueError, OSError):
            self._http_reply("400 Bad Request", cors, b'{"error":"bad request"}')

    @classmethod
    def winkeyer_allowed(cls) -> set:
        """Origins for /winkeyer: [wsrigctl] allowed_origins + [winkeyer] allowed_origins.
        Empty when neither is set (= any origin, like the CAT WebSocket)."""
        return set(cls.allowed_origins) | set(cls.winkeyer_origins)

    @staticmethod
    def _open_winkeyer_serial(port: str, baud: int, stopbits: int):
        ser = serial.serial_for_url(port, do_not_open=True) if "://" in port else serial.Serial()
        if "://" not in port:
            ser.port = port
        ser.baudrate = baud
        ser.bytesize = 8
        ser.parity = serial.PARITY_NONE
        ser.stopbits = serial.STOPBITS_TWO if stopbits == 2 else serial.STOPBITS_ONE
        ser.timeout = 0.05
        ser.write_timeout = 2
        ser.open()
        return ser

    def _serve_winkeyer(self, method: str, raw_path: str, hdr: dict[str, str]) -> None:
        """WebSocket <-> WinKeyer COM port. Binary frames carry the raw WinKeyer
        bytes both ways; the first server frame is a JSON text frame
        {"ok": true, "port": "COM5"} or {"ok": false, "error": "..."}."""
        port = (self.winkeyer_port or "").strip()
        if not port:
            self._http_reply("404 Not Found", {"Content-Type": "text/plain; charset=utf-8"},
                             b"WinKeyer bridge off: set [winkeyer] port in rrxp_communicator.ini\n")
            return
        if not self._wk_lock.acquire(blocking=False):
            self._http_reply("409 Conflict", {"Content-Type": "text/plain; charset=utf-8"},
                             b"WinKeyer already in use by another page\n")
            return
        ser = None
        stop = threading.Event()
        send_lock = threading.Lock()

        def send(payload: bytes, opcode: int) -> None:
            with send_lock:
                _ws_send(self.request, payload, opcode)
        try:
            if not self._handshake(method, raw_path, hdr, self.winkeyer_allowed()):
                RLOG.warning("WinKeyer bridge refused origin %r - add it to [winkeyer] allowed_origins",
                             hdr.get("origin", ""))
                return
            q = parse_qs(urlparse(raw_path).query)
            try:
                baud = int(q.get("baud", ["1200"])[0])
            except ValueError:
                baud = 1200
            baud = baud if baud in WINKEYER_BAUDS else 1200
            stopbits = 1 if q.get("stop", ["2"])[0] == "1" else 2
            opener = type(self).winkeyer_opener or self._open_winkeyer_serial  # class attr: no self binding
            try:
                ser = opener(port, baud, stopbits)
            except Exception as exc:
                RLOG.error("WinKeyer bridge: cannot open %s (%s)", port, exc)
                send(json.dumps({"ok": False, "port": port,
                                 "error": f"cannot open {port}: {exc}"}).encode(), 0x1)
                send(struct.pack(">H", 1011), 0x8)
                return
            RLOG.info("WinKeyer bridge: %s open at %d baud for %s", port, baud,
                      hdr.get("origin", "") or "-")
            send(json.dumps({"ok": True, "port": port, "baud": baud}).encode(), 0x1)

            def pump_serial():
                try:
                    while not stop.is_set():
                        data = ser.read(64)
                        if data:
                            send(bytes(data), 0x2)
                except Exception as exc:
                    if not stop.is_set():
                        RLOG.warning("WinKeyer bridge: %s read error (%s)", port, exc)
                        try:
                            send(struct.pack(">H", 1011), 0x8)
                        except OSError:
                            pass
                        try:
                            self.request.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
            reader = threading.Thread(target=pump_serial, name="winkeyer-rx", daemon=True)
            reader.start()
            while True:
                fin, op, data = _ws_read_frame(self.request)
                if op == 0x8:
                    send(data[:2], 0x8)
                    break
                if op == 0x9:
                    send(data, 0xA)
                    continue
                if op in (0x0, 0x2) and data:
                    ser.write(data)
        except (ConnectionError, OSError, ValueError):
            pass
        except Exception as exc:
            RLOG.warning("WinKeyer bridge error: %s", exc)
        finally:
            stop.set()
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass
                RLOG.info("WinKeyer bridge: %s closed", port)
            self._wk_lock.release()

    def _serve_rotator(self, method: str, raw_path: str, hdr: dict[str, str]) -> None:
        """WebSocket for the RRXP pages: headings from rotctld / PstRotator
        clients go to the page, the page reports the direction it chose (1.4.27).
        Always open (1.4.28): the Dashboard shows the active direction."""
        if not self._handshake(method, raw_path, hdr, self.winkeyer_allowed()):
            return
        send_lock = threading.Lock()

        def send_text(text: str) -> None:
            with send_lock:
                _ws_send(self.request, text.encode("utf-8"), 0x1)

        def recv_frame():
            while True:
                fin, op, data = _ws_read_frame(self.request)
                if op == 0x9:
                    with send_lock:
                        _ws_send(self.request, data, 0xA)
                    continue
                if op == 0x8:
                    with send_lock:
                        try:
                            _ws_send(self.request, data[:2], 0x8)
                        except OSError:
                            pass
                return fin, op, data
        try:
            rrxp_rotator.serve_page(rrxp_rotator.HUB, recv_frame, send_text, hdr.get("origin", ""))
        except (ConnectionError, OSError, ValueError):
            pass

    def _handshake(self, method: str, path: str, hdr: dict[str, str],
                   origins: Optional[set] = None) -> bool:
        origin = hdr.get("origin", "")
        key = hdr.get("sec-websocket-key")
        if method != "GET" or not key or "websocket" not in hdr.get("upgrade", "").lower():
            self.request.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
            return False
        origins = self.allowed_origins if origins is None else origins
        if origins and not origin_allowed(origin, origins):
            RLOG.warning("WS refused origin %r (not in allowed_origins)", origin)
            self.request.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            return False
        accept = base64.b64encode(
            hashlib.sha1((key + _WS_GUID).encode()).digest()).decode()
        resp = ("HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n")
        offered = [p.strip() for p in hdr.get("sec-websocket-protocol", "").split(",") if p.strip()]
        if CAT_SUBPROTOCOL in offered:
            resp += f"Sec-WebSocket-Protocol: {CAT_SUBPROTOCOL}\r\n"
        self.request.sendall((resp + "\r\n").encode())
        return True

    def handle(self):
        slot = None
        try:
            request = self._read_http_request()
            if request is None:
                return
            method, raw_path, hdr = request
            path = urlparse(raw_path).path
            if path == "/spots":
                self._serve_spots_http(method, hdr.get("origin", ""), wants_all_bands(raw_path))
                return
            if path == CAT_STATUS_PATH:
                self._serve_cat_status(method, hdr.get("origin", ""))
                return
            if path == "/credentials":
                self._serve_credentials(method, hdr)
                return
            if path == "/wsjtx-log":
                self._serve_wsjtx_log(method, hdr)
                return
            if path == WINKEYER_WS_PATH:
                self._serve_winkeyer(method, raw_path, hdr)
                return
            if path == rrxp_rotator.ROTATOR_WS_PATH:
                self._serve_rotator(method, raw_path, hdr)
                return
            if path != CAT_WS_PATH:
                self._http_reply("404 Not Found", {"Content-Type": "text/plain; charset=utf-8"},
                                 b"Use /proxy for CAT WebSocket\n")
                return
            slot = self._claim_client_slot()
            if slot is None:
                RLOG.warning("CAT WebSocket refused: %d clients already connected", self.max_clients)
                self._http_reply("503 Service Unavailable", {
                    "Content-Type": "text/plain; charset=utf-8", "Retry-After": "2"
                }, b"CAT client limit reached\n")
                return
            if not self._handshake(method, raw_path, hdr):
                return
            rig = Rigctl(self.allow_ptt, f"ws-cat-{slot}")
            RLOG.info("CAT WebSocket client %d/%d connected, origin %s path %s",
                      slot, self.max_clients, hdr.get("origin", "") or "-", raw_path)
            partial = b""
            while True:
                fin, op, data = _ws_read_frame(self.request)
                if op == 0x8:
                    _ws_send(self.request, data[:2], 0x8)
                    break
                if op == 0x9:
                    _ws_send(self.request, data, 0xA)
                    continue
                if op == 0x2:
                    _ws_send(self.request, struct.pack(">H", 1003), 0x8)
                    break
                if op in (0x0, 0x1):
                    partial += data
                    if not fin:
                        continue
                    text, partial = partial.decode("utf-8", "ignore"), b""
                    if self.log_traffic:
                        RLOG.info("WS <- %r", text)
                    resp, quit_ = rig.execute_block(text)
                    if resp:
                        if self.log_traffic:
                            RLOG.info("WS -> %r", resp)
                        _ws_send(self.request, resp.encode("utf-8"))
                    if quit_:
                        break
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            self._release_client_slot(slot)
            if slot is not None:
                RLOG.info("CAT WebSocket client %d/%d closed", slot, self.max_clients)


# --------------------------------------------------------------------------- #
# N1MM Logger+ RadioInfo receiver (UDP, default port 12060)
# --------------------------------------------------------------------------- #
N1MM_MODE_MAP = {
    "CW": "cw", "CWR": "cw-r", "CW-R": "cw-r",
    "USB": "usb", "LSB": "lsb", "SSB": "usb",
    "AM": "am", "FM": "fm", "NFM": "fm",
    "RTTY": "rtty", "FSK": "rtty", "RTTYR": "rtty-r", "FSK-R": "rtty-r",
    "DATA-U": "data-u", "DATA-L": "data-l", "DIGU": "data-u", "DIGL": "data-l",
    "PKTUSB": "data-u", "PKTLSB": "data-l",
}
N1MM_DIGITAL_MODES = {
    "DIGI", "DIGITAL", "DATA", "FT4", "FT8", "JT9", "JT65", "JS8",
    "PSK31", "PSK63", "PSK125", "PSK250", "QPSK31", "QPSK63",
    "QPSK125", "QPSK250", "GMSK", "DOMINO", "HELL", "FMHELL",
    "HELL80", "MT63", "THOR", "THRB", "THRBX", "OLIVIA", "MFSK8",
    "MFSK16",
}


def _n1mm_bool(value) -> Optional[bool]:
    text = str(value or "").strip().lower()
    if text in ("true", "1", "yes", "on"):
        return True
    if text in ("false", "0", "no", "off"):
        return False
    return None


def _n1mm_int(value, default: int = 0) -> int:
    try:
        return int(str(value or "").strip())
    except (TypeError, ValueError):
        return default


def _n1mm_frequency_hz(value) -> Optional[int]:
    """Convert N1MM's integer-in-10-Hz-units frequency to Hz."""
    try:
        units = float(str(value or "").strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    hz = int(round(units * 10.0))
    return hz if 100_000 <= hz <= 1_500_000_000 else None


def _n1mm_mode(value: str, freq_hz: Optional[int] = None) -> Optional[str]:
    mode = str(value or "").strip().upper().replace(" ", "")
    if not mode:
        return None
    if mode == "SSB" and freq_hz and freq_hz < 10_000_000 and not 5_200_000 <= freq_hz <= 5_500_000:
        return "lsb"                      # loggers may send SSB without the sideband
    if mode in N1MM_MODE_MAP:
        return N1MM_MODE_MAP[mode]
    if mode in N1MM_DIGITAL_MODES or mode.startswith(("PSK", "QPSK", "MFSK", "JT")):
        return "data-u"
    return None


def parse_n1mm_radio_info(data: bytes) -> Optional[dict]:
    """Parse one N1MM+ RadioInfo XML datagram.

    Tag names are case-insensitive and optional. Other N1MM packet types are
    intentionally ignored: RRXP consumes only live radio state.
    """
    try:
        raw = bytes(data)
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        text = raw.decode(encoding, "replace").strip("\x00\r\n \t")
        root = ET.fromstring(text)
    except (TypeError, ValueError, ET.ParseError):
        return None
    root_name = root.tag.rsplit("}", 1)[-1].lower()
    if root_name != "radioinfo":
        return None
    fields = {child.tag.rsplit("}", 1)[-1].lower(): (child.text or "").strip()
              for child in root}
    return {
        "app": fields.get("app", ""),
        "station_name": fields.get("stationname", ""),
        "radio_name": fields.get("radioname", ""),
        "radio_nr": _n1mm_int(fields.get("radionr")),
        "focus_radio_nr": _n1mm_int(fields.get("focusradionr")),
        "active_radio_nr": _n1mm_int(fields.get("activeradionr")),
        "freq_hz": _n1mm_frequency_hz(fields.get("freq")),
        "tx_freq_hz": _n1mm_frequency_hz(fields.get("txfreq")),
        "mode": _n1mm_mode(fields.get("mode", ""), _n1mm_frequency_hz(fields.get("freq"))),
        "mode_raw": fields.get("mode", ""),
        "is_split": _n1mm_bool(fields.get("issplit")),
        "is_transmitting": _n1mm_bool(fields.get("istransmitting")),
        "is_connected": _n1mm_bool(fields.get("isconnected")),
    }


class N1MMUdpService:
    """Receive N1MM+ RadioInfo XML and apply it to RRXP's shared rig state."""

    def __init__(self, sec, stop: threading.Event):
        self.host = sec.get("host", "127.0.0.1").strip() or "127.0.0.1"
        self.port = sec.getint("port", 12060)
        self.radio_nr = sec.getint("radio_nr", 0)  # 0 = N1MM receive focus
        if self.radio_nr not in (0, 1, 2):
            raise ValueError("[n1mm] radio_nr must be 0, 1 or 2")
        self.control_frequency = sec.getboolean("control_frequency", True)
        self.control_mode = sec.getboolean("control_mode", True)
        self.track_split = sec.getboolean("track_split", True)
        self.track_tx = sec.getboolean("track_tx", False)
        self.log_packets = sec.getboolean("log_packets", False)
        allowed = sec.get("allowed_senders", "127.0.0.1").replace(",", " ")
        self.allowed_senders = {x.strip() for x in allowed.split() if x.strip()}
        self.stop = stop
        self.sock: Optional[socket.socket] = None
        self.thread: Optional[threading.Thread] = None
        self._last_signature = None
        self._bad_modes: set[str] = set()

    def start(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.5)
        try:
            sock.bind((self.host, self.port))
        except Exception:
            sock.close()
            raise
        self.sock = sock
        self.port = int(sock.getsockname()[1])
        self.thread = threading.Thread(target=self._run, name="n1mm-udp", daemon=True)
        self.thread.start()
        LOG.info("N1MM+ RadioInfo UDP on %s:%d (radio %s, senders %s)",
                 self.host, self.port, self.radio_nr or "focus",
                 ", ".join(sorted(self.allowed_senders)) or "ANY")

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=2.0)

    def _wanted_radio(self, info: dict) -> int:
        if self.radio_nr:
            return self.radio_nr
        return (info.get("focus_radio_nr") or info.get("active_radio_nr")
                or info.get("radio_nr") or 1)

    def handle_packet(self, data: bytes, sender: str = "127.0.0.1") -> bool:
        if self.allowed_senders and sender not in self.allowed_senders:
            LOG.warning("N1MM+ packet refused from %s (allowed_senders = %s)", sender,
                        ", ".join(sorted(self.allowed_senders)))
            return False
        info = parse_n1mm_radio_info(data)
        if info is None:
            if self.log_packets:
                LOG.debug("N1MM+ ignored non-RadioInfo or invalid XML from %s", sender)
            return False
        packet_radio = info["radio_nr"]
        selected = not packet_radio or packet_radio == self._wanted_radio(info)
        active_radio = info.get("active_radio_nr")
        active_packet = not active_radio or not packet_radio or packet_radio == active_radio
        # In SO2V N1MM only provides a reliable TXFreq in the ActiveRadioNr
        # packet. When radio_nr=0, consume that packet for split/TX state while
        # still taking receive frequency/mode from the FocusRadioNr packet.
        split_only = self.radio_nr == 0 and self.track_split and active_packet
        if not selected and not split_only:
            return False
        if info["is_connected"] is False:
            if self.log_packets:
                LOG.debug("N1MM+ radio %s reports disconnected", info["radio_nr"] or "?")
            return False

        hz, mode = info.get("freq_hz"), info.get("mode")
        if selected:
            ignored = False
            if self.control_frequency and hz:
                ignored = request_active_freq(hz, "n1mm") is None
            elif hz:
                set_state(freq_khz=hz / 1000.0)

            if info.get("mode_raw") and mode is None and info["mode_raw"] not in self._bad_modes:
                self._bad_modes.add(info["mode_raw"])
                LOG.warning("N1MM+ mode %r is not mapped - frequency still accepted", info["mode_raw"])
            if mode and not ignored:
                if self.control_mode and ACCEPT_CLIENT_MODE:
                    request_mode(mode, "n1mm")
                else:
                    set_state(mode=mode)

        split_applied = False
        if self.track_split and active_packet and info.get("is_split") is not None:
            tx_hz = info.get("tx_freq_hz")
            if info["is_split"]:
                if tx_hz and (not hz or abs(tx_hz - hz) > 10):
                    set_state(freq_b_khz=tx_hz / 1000.0)
                set_tx_vfo(opposite_vfo())
            else:
                set_tx_vfo(ACTIVE_VFO)
            split_applied = True
        if self.track_tx and active_packet and info.get("is_transmitting") is not None:
            set_state(tx=info["is_transmitting"])

        signature = (info["radio_nr"], hz, info.get("tx_freq_hz"), mode,
                     info.get("is_split"), info.get("is_transmitting"))
        if self.log_packets or signature != self._last_signature:
            self._last_signature = signature
            LOG.info("N1MM+ radio %s: %s kHz, mode %s%s%s",
                     info["radio_nr"] or "?", f"{hz / 1000:.3f}" if hz else "?",
                     (mode or info.get("mode_raw") or "?").upper(),
                     ", split" if info.get("is_split") else "",
                     ", TX" if info.get("is_transmitting") else "")
        return bool((selected and (hz or mode)) or split_applied)

    def _run(self) -> None:
        while not self.stop.is_set() and self.sock is not None:
            try:
                data, peer = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self.handle_packet(data, peer[0])
            except Exception:
                LOG.exception("N1MM+ packet processing failed")


def start_n1mm_service(cfg: configparser.ConfigParser,
                       stop: threading.Event) -> Optional[N1MMUdpService]:
    if not cfg.getboolean("n1mm", "enabled", fallback=False):
        return None
    if not cfg.has_section("n1mm"):
        cfg.add_section("n1mm")
    service = N1MMUdpService(cfg["n1mm"], stop)
    try:
        service.start()
        return service
    except OSError as exc:
        LOG.error("cannot open N1MM+ UDP %s:%d (%s)", service.host, service.port, exc)
        return None


def start_rigctl_servers(cfg: configparser.ConfigParser) -> list:
    servers = []
    allow_ptt = cfg.getboolean("rigctld", "allow_ptt", fallback=False)

    if cfg.getboolean("rigctld", "enabled", fallback=True):
        host = cfg.get("rigctld", "host", fallback="127.0.0.1")
        port = cfg.getint("rigctld", "port", fallback=4532)
        _RigctldTcpHandler.rig = Rigctl(allow_ptt, "rigctld")
        try:
            srv = _ThreadingTCP((host, port), _RigctldTcpHandler)
            threading.Thread(target=srv.serve_forever, name="rigctld",
                             daemon=True).start()
            servers.append(srv)
            service_state("rigctld", "rigctld (WSJT-X, fldigi)", port, True)
            RLOG.info("rigctld TCP server on %s:%d", host, port)
        except OSError as exc:
            service_state("rigctld", "rigctld (WSJT-X, fldigi)", f"{port} in use", False)
            RLOG.error("cannot open rigctld TCP %s:%d (%s) - close rigctld.exe "
                       "and wsrigctld.exe", host, port, exc)

    if cfg.getboolean("wsrigctl", "enabled", fallback=True):
        host = cfg.get("wsrigctl", "host", fallback="127.0.0.1")
        port = cfg.getint("wsrigctl", "port", fallback=4531)
        origins = cfg.get("wsrigctl", "allowed_origins",
                          fallback="http://bev.rrxp.be:2305")
        _WsRigctlHandler.allow_ptt = allow_ptt
        _WsRigctlHandler.allowed_origins = {
            o.strip().rstrip("/") for o in origins.replace(",", " ").split() if o.strip()}
        _WsRigctlHandler.log_traffic = cfg.getboolean("wsrigctl", "log_traffic",
                                                      fallback=False)
        _WsRigctlHandler.winkeyer_port = cfg.get("winkeyer", "port", fallback="").strip()
        _WsRigctlHandler.winkeyer_origins = {
            o.strip().rstrip("/") for o in cfg.get("winkeyer", "allowed_origins", fallback="")
            .replace(",", " ").split() if o.strip()}
        _WsRigctlHandler.rotator_enabled = cfg.getboolean("rotator", "enabled", fallback=True)
        requested_clients = cfg.getint("wsrigctl", "max_clients",
                                       fallback=CAT_DEFAULT_CLIENTS)
        _WsRigctlHandler.max_clients = normalize_cat_client_limit(requested_clients)
        if requested_clients != _WsRigctlHandler.max_clients:
            RLOG.warning("[wsrigctl] max_clients %d adjusted to supported range %d-%d: %d",
                         requested_clients, CAT_MIN_CLIENTS, CAT_MAX_CLIENTS,
                         _WsRigctlHandler.max_clients)
        with _WsRigctlHandler._clients_lock:
            _WsRigctlHandler._clients.clear()
        try:
            srv = _ThreadingTCP((host, port), _WsRigctlHandler)
            threading.Thread(target=srv.serve_forever, name="ws-rigctl",
                             daemon=True).start()
            servers.append(srv)
            service_state("wsrigctl", "CAT WebSocket /proxy + /spots", port, True)
            if _WsRigctlHandler.winkeyer_port:
                service_state("winkeyer", "WinKeyer bridge", _WsRigctlHandler.winkeyer_port, True)
            RLOG.info("CAT WebSocket %s (%s, max %d clients) + HTTP /spots and %s on %s:%d "
                      "(origins: %s)", CAT_WS_PATH, CAT_SUBPROTOCOL,
                      _WsRigctlHandler.max_clients, CAT_STATUS_PATH, host, port,
                      ", ".join(sorted(_WsRigctlHandler.allowed_origins)) or "ANY")
            if _WsRigctlHandler.winkeyer_port:
                RLOG.info("WinKeyer bridge ws://%s:%d%s -> %s (origins: %s)", host, port,
                          WINKEYER_WS_PATH, _WsRigctlHandler.winkeyer_port,
                          ", ".join(sorted(_WsRigctlHandler.winkeyer_allowed())) or "ANY")
            if _WsRigctlHandler.rotator_enabled:
                RLOG.info("Rotator for the RRXP pages: ws://%s:%d%s", host, port,
                          rrxp_rotator.ROTATOR_WS_PATH)
        except OSError as exc:
            service_state("wsrigctl", "CAT WebSocket /proxy + /spots", f"{port} in use", False)
            RLOG.error("cannot open WebSocket %s:%d (%s) - close wsrigctld.exe",
                       host, port, exc)
    return servers


def avoid_rigctld_loop(cfg: configparser.ConfigParser, rig) -> None:
    """Never let the rigctld backend connect to our own rigctld server."""
    if isinstance(rig, OpsLogBackend):
        rig = rig.cat                  # OpsLog may share CAT on 4532, its default
    if not isinstance(rig, RigctldBackend):
        return
    if not cfg.getboolean("rigctld", "enabled", fallback=True):
        return
    own_port = cfg.getint("rigctld", "port", fallback=4532)
    own_host = cfg.get("rigctld", "host", fallback="127.0.0.1")
    local = {"127.0.0.1", "localhost", "0.0.0.0", "::1", own_host}
    if rig.port == own_port and rig.host in local:
        cfg["rigctld"]["enabled"] = "no"
        if isinstance(rig, OpsLogCat):
            LOG.warning("OpsLog shares CAT on %s:%d - own rigctld server disabled; connect "
                        "WSJT-X to OpsLog, or give OpsLog another sharing port (4534)", rig.host, rig.port)
            return
        LOG.warning("rigctld backend uses %s:%d, the same port as RRXP communicator's "
                    "own rigctld server - own server disabled. To keep both, run "
                    "Hamlib rigctld on another port (e.g. -t 4533).", rig.host, rig.port)


# --------------------------------------------------------------------------- #
# Config / startup
# --------------------------------------------------------------------------- #
DEFAULT_INI_NAMES = ("rrxp_communicator.ini", "hrd_com17_bridge.ini")


def _app_dir() -> Path:
    """Folder of the script, or of the EXE when built with PyInstaller."""
    import sys
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_config(explicit: Optional[str]) -> Optional[Path]:
    if explicit:
        p = Path(explicit)
        if not p.exists():
            raise SystemExit(f"Configuration not found: {p}")
        return p
    for folder in (_app_dir(), Path.cwd()):
        for name in DEFAULT_INI_NAMES:
            p = folder / name
            if p.exists():
                return p
    return None


def load_config(path: Optional[Path]) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
    if path is not None:
        cfg.read(path, encoding="utf-8")
    # Legacy INI with only [hrd]: treat it as [rig] backend = hrd.
    if not cfg.has_section("rig") and cfg.has_section("hrd"):
        cfg.add_section("rig")
        for k, v in cfg["hrd"].items():
            cfg["rig"][k] = v
        cfg["rig"].setdefault("backend", "hrd")
    if not cfg.has_section("rig"):
        cfg.add_section("rig")
    return cfg


def _yn(v: bool) -> str:
    return "yes" if v else "no"


# (option, INI section, INI key, argparse kwargs)
CLI_OPTIONS = [
    # rig connection
    ("--backend", "rig", "backend",
     dict(choices=["hrd", "hrdip", "kenwood", "yaesu", "icom", "icomtcp", "omnirig", "rigctld",
                   "opslog"],
          help="rig connection type")),
    ("--opslog-cat", "rig", "opslog_cat",
     dict(help="backend opslog: HOST:PORT of OpsLog's Share CAT (default 127.0.0.1:4534), off = receive only")),
    ("--opslog-host", "rig", "opslog_host",
     dict(help="backend opslog: UDP bind address (default 127.0.0.1)")),
    ("--opslog-port", "rig", "opslog_port",
     dict(type=int, help="backend opslog: UDP port (default 12060)")),
    ("--opslog-senders", "rig", "opslog_senders",
     dict(help="backend opslog: allowed sender IPs, empty = any (default 127.0.0.1)")),
    ("--port", "rig", "port", dict(help="COM port, e.g. COM5")),
    ("--baud", "rig", "baudrate", dict(type=int, help="serial speed")),
    ("--stopbits", "rig", "stopbits", dict(type=int, choices=[1, 2])),
    ("--parity", "rig", "parity", dict(choices=["N", "E", "O"])),
    ("--dtr", "rig", "dtr", dict(action=BooleanOptionalAction)),
    ("--rts", "rig", "rts", dict(action=BooleanOptionalAction)),
    ("--freq-digits", "rig", "freq_digits", dict(help="auto or 8/9/11")),
    ("--civ-address", "rig", "civ_address", dict(help="Icom CI-V address, e.g. 0x94")),
    ("--icomtcp-host", "rig", "icomtcp_host",
     dict(help="Icom LAN radio address (IC-7300MK2)")),
    ("--icomtcp-port", "rig", "icomtcp_port",
     dict(type=int, help="Icom LAN control port (default 50001)")),
    ("--icomtcp-user", "rig", "icomtcp_user", dict(help="Icom LAN user name")),
    ("--icomtcp-password", "rig", "icomtcp_password", dict(help="Icom LAN password")),
    ("--icomtcp-timeout", "rig", "icomtcp_timeout",
     dict(type=float, help="Icom LAN login/read timeout in seconds")),
    ("--icomtcp-heartbeat", "rig", "icomtcp_heartbeat",
     dict(type=float, help="Icom LAN keep-alive interval in seconds")),
    ("--icomtcp-local-ip", "rig", "icomtcp_local_ip",
     dict(help="optional local interface address for Icom LAN UDP")),
    ("--omnirig-rig", "rig", "omnirig_rig", dict(type=int, choices=[1, 2])),
    ("--omnirig-tx-vfo", "rig", "omnirig_tx_vfo",
     dict(choices=["auto", "split", "vfo", "off"],
          help="TX VFO from OmniRig: Split (on = VFO B), Vfo (AB/BA), auto = both")),
    ("--omnirig-mode-query", "rig", "omnirig_mode_query",
     dict(choices=["auto", "md", "off"],
          help="RTTY vs PKT from a Yaesu with MD0; (OmniRig only knows DIG): auto = Yaesu new CAT, md, off")),
    ("--rigctld-addr", "rig", "rigctld_addr",
     dict(help="Hamlib rigctld to connect to, HOST:PORT (e.g. 127.0.0.1:4533)")),
    ("--rigctld-start", "rig", "rigctld_start",
     dict(help='command line to start rigctld, e.g. "C:\\hamlib\\bin\\rigctld.exe -m 1022 -r COM5 -s 4800"')),
    ("--rigctld-vfo-mode", "rig", "rigctld_vfo_mode",
     dict(action=BooleanOptionalAction,
          help="rigctld runs with --vfo (VFO B via 'f VFOB')")),
    ("--hrdip-addr", "rig", "hrdip_addr",
     dict(help="HRD Rig Control IP server, HOST:PORT (default 127.0.0.1:7809)")),
    ("--hrdip-radio", "rig", "hrdip_radio",
     dict(help="HRD radio name or context id when HRD controls several radios")),
    ("--hrdip-mode-dropdown", "rig", "hrdip_mode_dropdown",
     dict(help="HRD mode dropdown name, or auto (FTDX-9000: 'Main Mode')")),
    ("--hrdip-mode-write", "rig", "hrdip_mode_write",
     dict(action=BooleanOptionalAction,
          help="let RRXP communicator change the mode via HRD")),
    ("--hrdip-vfo-b", "rig", "hrdip_vfo_b",
     dict(action=BooleanOptionalAction,
          help="read/write VFO B (E1) via HRD 'get/set frequencies'")),
    ("--hrdip-split-button", "rig", "hrdip_split_button",
     dict(help="HRD button that shows split (on = TX on VFO B), auto or a name")),
    ("--vfo", "rig", "active_vfo", dict(choices=["A", "B"], type=str.upper)),
    ("--poll-interval", "rig", "poll_interval", dict(type=float)),
    ("--client-mode", "rig", "accept_client_mode",
     dict(action=BooleanOptionalAction,
          help="let SDR pages / rigctl clients change the rig mode")),
    ("--iaru-bandplan", "rig", "iaru_bandplan",
     dict(choices=["off", "1", "2", "3", "all"],
          help="ignore frequencies from pages / programs outside the bands of this IARU region / all regions")),
    ("--iaru-margin", "rig", "iaru_margin_khz",
     dict(type=float, help="kHz still allowed outside the band edges (default 50)")),
    ("--sdr-hold-on-tx", "rig", "sdr_hold_on_tx",
     dict(action=BooleanOptionalAction,
          help="SDR / RRXP pages keep their frequency while the rig transmits (FT8 split Fake It)")),
    ("--antenna-auto", "rig", "antenna_auto",
     dict(action=BooleanOptionalAction,
          help="set the antenna per band automatically (no = the antenna table is kept but not used)")),
    ("--antenna-per-band", "rig", "antenna_per_band",
     dict(help="Yaesu antenna input per band through OmniRig, e.g. \"1, 60m=4, 6m=4\" (1 = all other bands), off")),
    ("--antenna-per-band-b", "rig", "antenna_per_band_b",
     dict(help="the same for VFO B (FTDX-9000 / 101): same (as VFO A), off, or a list of its own")),
    # servers
    ("--http-port", "http", "port", dict(type=int)),
    ("--rigctld", "rigctld", "enabled", dict(action=BooleanOptionalAction)),
    ("--rigctld-port", "rigctld", "port", dict(type=int)),
    ("--allow-ptt", "rigctld", "allow_ptt", dict(action=BooleanOptionalAction)),
    ("--ws", "wsrigctl", "enabled", dict(action=BooleanOptionalAction)),
    ("--ws-port", "wsrigctl", "port", dict(type=int)),
    ("--ws-max-clients", "wsrigctl", "max_clients",
     dict(type=int, help="simultaneous CAT web users (minimum 25, default 32, maximum 256)")),
    ("--allowed-origins", "wsrigctl", "allowed_origins",
     dict(help="space-separated origins for the WebSocket")),
    ("--log-traffic", "wsrigctl", "log_traffic", dict(action=BooleanOptionalAction)),
    ("--n1mm", "n1mm", "enabled", dict(action=BooleanOptionalAction,
                                          help="receive N1MM+ RadioInfo UDP")),
    ("--n1mm-host", "n1mm", "host", dict(help="UDP bind address (default 127.0.0.1)")),
    ("--n1mm-port", "n1mm", "port", dict(type=int, help="UDP port (default 12060)")),
    ("--n1mm-radio", "n1mm", "radio_nr", dict(type=int, choices=[0, 1, 2],
                                                  help="0 = N1MM receive focus, or radio 1/2")),
    ("--n1mm-control-frequency", "n1mm", "control_frequency",
     dict(action=BooleanOptionalAction, help="apply N1MM frequency to RRXP/rig")),
    ("--n1mm-control-mode", "n1mm", "control_mode",
     dict(action=BooleanOptionalAction, help="apply N1MM mode to RRXP/rig")),
    ("--n1mm-track-split", "n1mm", "track_split",
     dict(action=BooleanOptionalAction, help="use IsSplit/TXFreq for the 2nd VFO")),
    ("--n1mm-track-tx", "n1mm", "track_tx",
     dict(action=BooleanOptionalAction, help="use N1MM IsTransmitting (N1MM-initiated TX only)")),
    ("--n1mm-allowed-senders", "n1mm", "allowed_senders",
     dict(help="space-separated sender IP allowlist; empty = any")),
    ("--n1mm-log-packets", "n1mm", "log_packets",
     dict(action=BooleanOptionalAction, help="log every accepted RadioInfo packet")),
    # DX cluster
    ("--dxcluster", "dxcluster", "enabled", dict(action=BooleanOptionalAction)),
    ("--dx-host", "dxcluster", "host", dict()),
    ("--dx-port", "dxcluster", "port", dict(type=int)),
    ("--dx-call", "dxcluster", "callsign", dict()),
    ("--dx-command", "dxcluster", "command", dict()),
    ("--dx-all-bands", "dxcluster", "all_bands",
     dict(action=BooleanOptionalAction, help="send all bands to the RRXP receiver")),
    ("--dx-rrxp-bands", "dxcluster", "rrxp_bands",
     dict(help="bands sent to the RRXP receiver, e.g. 160,80,40 (GUI always gets all)")),
    # TMate2 / SDR
    ("--tmate2", "tmate2", "enabled", dict(action=BooleanOptionalAction)),
    ("--step", "tmate2", "step_hz", dict(type=int, help="main dial step in Hz")),
    ("--main-reverse", "tmate2", "main_reverse",
     dict(action=BooleanOptionalAction, help="invert main dial direction")),
    ("--e1-reverse", "tmate2", "e1_reverse",
     dict(action=BooleanOptionalAction, help="invert E1 direction")),
    ("--e2-reverse", "tmate2", "e2_reverse",
     dict(action=BooleanOptionalAction, help="invert E2 (CW pitch) direction")),
    ("--rc28", "rc28", "enabled", dict(action=BooleanOptionalAction,
                                      help="Icom RC-28 remote encoder")),
    ("--rc28-reverse", "rc28", "reverse",
     dict(action=BooleanOptionalAction, help="invert the RC-28 dial direction")),
    ("--cw-pitch", "sdr", "cw_pitch", dict(type=int)),
    ("--cw-offset", "sdr", "cw_offset", dict(action=BooleanOptionalAction)),
    ("--sdr-keep-alive", "sdr", "keep_alive",
     dict(action=BooleanOptionalAction,
          help="keep KiwiSDR / Web-888 pages active: no inactivity timeout")),
]


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="rrxp_communicator",
        description=f"{APP_NAME} {__version__}: rig (HRD/HRD-IP/Kenwood/Yaesu/Icom/Icom-LAN/OmniRig/rigctld) <-> "
                    "TMate2 <-> SDR bridge. Options not given on the command "
                    "line keep the value from the INI file.")
    ap.add_argument("--config", default=None,
                    help="INI file (default: rrxp_communicator.ini next to the program)")
    ap.add_argument("--version", action="version",
                    version=f"{APP_NAME} {__version__} ({VERSION_DATE})")
    ap.add_argument("--debug", action="store_true", help="verbose logging")
    ap.add_argument("--install-script", action="store_true",
                    help="open the browser-script install page after start-up")
    ap.add_argument("--show-config", action="store_true",
                    help="print the effective settings and exit")
    ap.add_argument("--set", action="append", default=[], metavar="SECTION.KEY=VALUE",
                    help="override any INI value, e.g. --set rig.write_hold=1.0 "
                         "(may be repeated)")
    groups = {"rig": ap.add_argument_group("rig connection"),
              "http": ap.add_argument_group("servers"),
              "rigctld": None, "wsrigctl": None, "n1mm": None,
              "dxcluster": ap.add_argument_group("DX cluster"),
              "tmate2": ap.add_argument_group("TMate2 / RC-28 / SDR"), "sdr": None,
              "rc28": None}
    groups["rigctld"] = groups["wsrigctl"] = groups["n1mm"] = groups["http"]
    groups["sdr"] = groups["rc28"] = groups["tmate2"]
    for opt, section, key, kw in CLI_OPTIONS:
        kw = dict(kw)
        kw.setdefault("help", f"[{section}] {key}")
        if kw.get("action") is None and "choices" not in kw:
            kw.setdefault("metavar", key.upper())
        kw["help"] += f"  (INI [{section}] {key})" if "(INI" not in kw["help"] and not kw["help"].startswith("[") else ""
        groups[section].add_argument(opt, dest=f"o_{section}_{key}",
                                     default=None, **kw)
    return ap


def apply_cli_overrides(cfg: configparser.ConfigParser, args) -> list[str]:
    """Copy every option actually given on the command line into cfg."""
    changed = []
    for _opt, section, key, _kw in CLI_OPTIONS:
        val = getattr(args, f"o_{section}_{key}", None)
        if val is None:
            continue
        if not cfg.has_section(section):
            cfg.add_section(section)
        cfg[section][key] = _yn(val) if isinstance(val, bool) else str(val)
        shown = "***" if "password" in key.lower() else cfg[section][key]
        changed.append(f"{section}.{key}={shown}")
    for item in args.set:
        if "=" not in item or "." not in item.split("=", 1)[0]:
            raise SystemExit(f"--set expects SECTION.KEY=VALUE, got: {item}")
        path, value = item.split("=", 1)
        section, key = path.split(".", 1)
        section, key = section.strip().lower(), key.strip().lower()
        if section == "hrd":
            section = "rig"
        if not cfg.has_section(section):
            cfg.add_section(section)
        cfg[section][key] = value.strip()
        shown = "***" if "password" in key else value.strip()
        changed.append(f"{section}.{key}={shown}")
    return changed


def show_config(cfg: configparser.ConfigParser, source: Optional[Path]) -> None:
    print(f"{APP_NAME} - effective settings "
          f"(INI: {source if source else 'none, built-in defaults'})")
    for section in cfg.sections():
        if section == "hrd":
            continue
        print(f"\n[{section}]")
        for k, v in cfg[section].items():
            print(f"{k} = {'***' if 'password' in k.lower() and v else v}")


def main() -> int:
    global ACTIVE_VFO, _step_index, MODE_WRITABLE, ACCEPT_CLIENT_MODE, IARU_REGION, IARU_MARGIN_HZ
    global FOLLOW_ONLY, SDR_HOLD_TX, ANTENNAS

    args = build_arg_parser().parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    ini_path = find_config(args.config)
    cfg = load_config(ini_path)
    overrides = apply_cli_overrides(cfg, args)
    if args.show_config:
        show_config(cfg, ini_path)
        return 0
    LOG.info("%s %s (%s) starting - INI: %s", APP_NAME, __version__, VERSION_DATE,
             ini_path if ini_path else "none found, using built-in defaults")
    if overrides:
        LOG.info("command-line overrides: %s", ", ".join(overrides))
    rig, rsec = make_backend(cfg)
    if not cfg.has_section("rigctld"):
        cfg.add_section("rigctld")
    avoid_rigctld_loop(cfg, rig)

    ACTIVE_VFO = (rsec.get("active_vfo", "A") or "A").upper()
    if ACTIVE_VFO not in ("A", "B"):
        ACTIVE_VFO = "A"
    MODE_WRITABLE = bool(rig.mode_writable)
    FOLLOW_ONLY = getattr(rig, "follow_only", "")
    if isinstance(rig, OpsLogBackend) and rig.cat is not None:
        rot_port = cfg.getint("rotator", "rotctld_port", fallback=4533)
        if rig.cat.port == rot_port and rig.cat.host in ("127.0.0.1", "localhost", "::1"):
            LOG.error("[rig] opslog_cat uses port %d, which is RRXP communicator's own rotator port - "
                      "choose another sharing port in OpsLog, e.g. 4534", rot_port)
    if (FOLLOW_ONLY and cfg.getboolean("n1mm", "enabled", fallback=False)
            and cfg.getint("n1mm", "port", fallback=12060) == rig.port):
        cfg["n1mm"]["enabled"] = "no"
        LOG.warning("N1MM+ RadioInfo also uses UDP %d - N1MM+ receiver off while following %s",
                    rig.port, FOLLOW_ONLY)
    ACCEPT_CLIENT_MODE = rsec.getboolean("accept_client_mode", True)
    IARU_REGION = parse_iaru_region(rsec.get("iaru_bandplan", "off"))
    IARU_MARGIN_HZ = parse_iaru_margin(rsec.get("iaru_margin_khz", "50"))
    if IARU_REGION:
        LOG.info("[startup] frequencies outside the %s are ignored "
                 "(%g kHz allowed on the band edges)", iaru_plan_name(IARU_REGION), IARU_MARGIN_HZ / 1000.0)
    SDR_HOLD_TX = rsec.getboolean("sdr_hold_on_tx", False)
    if SDR_HOLD_TX:
        LOG.info("[startup] SDR and RRXP pages keep their frequency while the rig transmits")
        if rig.name in ("hrd", "hrdip"):
            LOG.warning("sdr_hold_on_tx: the TX state is not read through HRD (backend %s) - no effect "
                        "unless N1MM+ reports it ([n1mm] track_tx)", rig.name)
    try:
        ANTENNAS = antennas_from_ini(rsec.get("antenna_per_band", ""), rsec.get("antenna_per_band_b", "same"))
    except ValueError as exc:
        ANTENNAS = {}
        LOG.error("[rig] antenna_per_band: %s - antennas are not switched. Example: 1, 60m=4, 6m=4", exc)
    if not rsec.getboolean("antenna_auto", True):
        ANTENNAS = {}
    if ANTENNAS and rig.name != "omnirig":
        LOG.warning("antenna_per_band only works with backend omnirig (now %s) - no effect", rig.name)
    elif ANTENNAS:
        for v, bands in ANTENNAS.items():
            LOG.info("[startup] antenna per band, VFO %s: %s", v, ", ".join(
                f"{b} m = {a}" if b else f"other bands = {a}" for b, a in bands.items()))
    _Handler.backend_name = rig.name
    LOG.info("[startup] backend = %s (mode %s)", rig.name,
             "writable" if MODE_WRITABLE else "read-only")

    stop = threading.Event()
    ready = threading.Event()
    result: dict = {}
    worker = threading.Thread(
        target=rig_worker, name="rig",
        args=(rig, stop, ready, result,
              rsec.getfloat("write_hold", 0.6),
              rsec.getfloat("poll_interval", 0.2),
              rsec.getfloat("write_confirm", 8.0),
              rsec.getfloat("mode_hold", 2.0)),
        daemon=True)
    worker.start()
    ready.wait(timeout=45.0)
    if "error" in result or not ready.is_set():
        LOG.error("[startup] %s FAILED: %s", rig.name,
                  result.get("error", "timeout waiting for the rig"))
        stop.set()
        return 3

    display: Optional[TMate2Display] = None
    if cfg.getboolean("tmate2", "enabled", fallback=True):
        try:
            display = TMate2Display(cfg["tmate2"])
            LOG.info("TMate2 display driver connected")
            service_state("tmate2", "TMate2", "connected", True)
        except Exception:
            LOG.exception("Cannot initialize TMate2 display - continuing without it")
            display = None

    cfg_step = cfg.getint("tmate2", "step_hz", fallback=10)
    _step_index = min(range(len(STEP_SIZES)),
                      key=lambda i: abs(STEP_SIZES[i] - cfg_step))
    refresh_hz = cfg.getfloat("tmate2", "refresh_hz", fallback=10.0)
    apply_sdr_config(cfg)
    load_mode_map(cfg)
    LOG.info("main-dial step = %d Hz (F5 up / F6 down)", current_step_hz())

    enc_signs = {name: -1 if cfg.getboolean("tmate2", f"{name}_reverse", fallback=False) else 1
                 for name in ("main", "e1", "e2")}
    LOG.info("encoder direction: main %s, E1 %s, E2 %s",
             *("reversed" if enc_signs[n] < 0 else "normal" for n in ("main", "e1", "e2")))
    if display is not None:
        threading.Thread(target=tmate_loop, args=(display, stop, refresh_hz, enc_signs),
                         daemon=True).start()

    if cfg.getboolean("rc28", "enabled", fallback=True):
        threading.Thread(target=rc28_loop, args=(cfg, stop), name="rc28",
                         daemon=True).start()

    rig_servers = start_rigctl_servers(cfg)
    rot_servers = rrxp_rotator.start_rotator_servers(cfg)
    rig_servers += rot_servers
    for rs in rot_servers:
        udp = isinstance(rs, socketserver.UDPServer)
        service_state("pstrotator" if udp else "rotctld",
                      "Rotator PstRotator (UDP)" if udp else "Rotator Hamlib rotctld (TCP)",
                      rs.server_address[1], True)
    n1mm_service = start_n1mm_service(cfg, stop)
    _Handler.n1mm_enabled = n1mm_service is not None
    if n1mm_service is not None:
        service_state("n1mm", "N1MM+ RadioInfo UDP", n1mm_service.port, True)

    host = cfg.get("http", "host", fallback="127.0.0.1")
    port = cfg.getint("http", "port", fallback=8765)
    link_host = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    _Handler.base_url = f"http://{link_host}:{port}"
    srv = ThreadingHTTPServer((host, port), _Handler)
    service_state("http", "Browser script / API", port, True)
    dx_client = None
    if cfg.getboolean("dxcluster", "enabled", fallback=False):
        command = cfg.get("dxcluster", "command", fallback="").strip()
        commands = [x.strip() for x in command.split("|") if x.strip()]
        global DXCLUSTER_CORS_ORIGIN, RRXP_SPOT_BANDS
        if cfg.getboolean("dxcluster", "all_bands", fallback=False):
            RRXP_SPOT_BANDS = set()
        else:
            bands = cfg.get("dxcluster", "rrxp_bands", fallback="160,80,40")
            RRXP_SPOT_BANDS = {b.strip().lower().rstrip("m") for b in re.split(r"[,\s]+", bands) if b.strip()}
        LOG.info("DX spots: all bands to the GUI; to the RRXP receiver: %s",
                 ", ".join(sorted(RRXP_SPOT_BANDS, key=lambda b: -int(b) if b.isdigit() else 0)) + " m"
                 if RRXP_SPOT_BANDS else "all bands")
        DXCLUSTER_CORS_ORIGIN = cfg.get("dxcluster", "cors_origin",
            fallback="http://bev.rrxp.be:2305").rstrip("/")
        dx_client = DXClusterClient(
            host=cfg.get("dxcluster", "host", fallback="dxc.nc7j.com"),
            port=cfg.getint("dxcluster", "port", fallback=7373),
            callsign=cfg.get("dxcluster", "callsign", fallback="N0CALL"),
            commands=commands,
            supported_bands_only=False,          # band filter per client, see publish_dx_spot
            reconnect_min=cfg.getfloat("dxcluster", "reconnect_min", fallback=5),
            reconnect_max=cfg.getfloat("dxcluster", "reconnect_max", fallback=60),
            on_spot=publish_dx_spot,
            on_status=lambda x: LOG.info("[dxc] %s", x))
        dx_client.start()
        service_state("dxcluster", "DX cluster",
                      f"{cfg.get('dxcluster', 'host', fallback='dxc.nc7j.com')}:"
                      f"{cfg.getint('dxcluster', 'port', fallback=7373)}", True)
        ws_host = cfg.get("wsrigctl", "host", fallback="127.0.0.1")
        ws_port = cfg.getint("wsrigctl", "port", fallback=4531)
        LOG.info("DX cluster SSE: http://%s:%d/spots", ws_host, ws_port)
    LOG.info(APP_NAME + " running: backend %s | HTTP http://%s:%d | VFO %s",
             rig.name, host, port, ACTIVE_VFO)
    install_url = f"{_Handler.base_url}/install"
    if find_userscript() is not None:
        LOG.info("Browser script (one-click install): %s", install_url)
    else:
        LOG.warning("Browser script %s not found - %s will show a notice",
                    USERSCRIPT_NAME, install_url)
    if args.install_script:
        import webbrowser
        threading.Timer(1.0, webbrowser.open, args=(install_url,)).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        LOG.info("Stopping")
    finally:
        stop.set()
        if dx_client is not None:
            dx_client.stop(timeout=5.0)
        if n1mm_service is not None:
            n1mm_service.close()
        srv.server_close()
        for s in rig_servers:
            s.shutdown()
            s.server_close()
        worker.join(timeout=4.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

