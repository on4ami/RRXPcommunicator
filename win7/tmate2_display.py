#!/usr/bin/env python3
# Part of RRXP communicator - version: see rrxp_version.py
"""TMate2 display driver using the documented microenh/Tmate2 mappings.

The protocol mapping files (format.py, names.py, layout.py) are looked up in:
  1. the tmate2_reference folder bundled inside the EXE (PyInstaller),
  2. tmate2_reference next to the EXE / this script,
and downloaded from https://github.com/microenh/Tmate2 into (2) only if absent.

Dependencies:
    py -m pip install hidapi bitstruct

Examples:
    py tmate2_display.py --freq 14200000 --mode USB
    py tmate2_display.py --freq 14200000 --mode USB --smeter 9 --rgb 0,180,216
    py tmate2_display.py --demo
"""
from __future__ import annotations

import argparse
import importlib.util
import logging
import sys
import time
import urllib.request
from pathlib import Path
from typing import Iterable

import bitstruct
import hid

LOG = logging.getLogger(__name__)

VID = 0x1721
PID = 0x0614
_WARNED_MODES: set = set()
REPORT_BYTES = 45  # report ID + 44-byte documented output payload
REF_BASE = "https://raw.githubusercontent.com/microenh/Tmate2/main/"
REF_FILES = ("format.py", "names.py", "layout.py")


def _app_dir() -> Path:
    """Folder of the EXE (frozen) or of this script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _candidate_dirs() -> list[Path]:
    dirs = []
    bundle = getattr(sys, "_MEIPASS", None)          # files packed into the EXE
    if bundle:
        dirs.append(Path(bundle) / "tmate2_reference")
    dirs.append(_app_dir() / "tmate2_reference")     # writable, next to the EXE
    return dirs


# Kept for compatibility with code that refers to CACHE_DIR.
CACHE_DIR = _app_dir() / "tmate2_reference"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _find_reference_dir() -> Path:
    for d in _candidate_dirs():
        if all((d / f).is_file() for f in REF_FILES):
            return d
    # Not bundled and not cached: download next to the EXE / script.
    CACHE_DIR.mkdir(exist_ok=True)
    for filename in REF_FILES:
        target = CACHE_DIR / filename
        if target.exists():
            continue
        url = REF_BASE + filename
        print(f"[display] downloading documented mapping: {filename}")
        try:
            urllib.request.urlretrieve(url, target)
        except Exception as exc:
            raise RuntimeError(
                f"Could not download {url}. Download format.py, names.py and "
                f"layout.py manually from microenh/Tmate2 and put them in {CACHE_DIR}"
            ) from exc
    return CACHE_DIR


def ensure_reference_files() -> tuple[object, object, object]:
    """Load the documented mapping modules (bundled, cached or downloaded)."""
    d = _find_reference_dir()
    return (
        _load_module("tmate2_ref_format", d / "format.py"),
        _load_module("tmate2_ref_names", d / "names.py"),
        _load_module("tmate2_ref_layout", d / "layout.py"),
    )


class TMate2Display:
    def __init__(self, refresh_hz: float = 10.0):
        fmt, names, layout = ensure_reference_files()
        self.write_format = fmt.write_format
        self.write_names = tuple(names.write_names)
        self.main_layout = tuple(layout.digit_main_layout)
        self.smeter_layout = tuple(layout.digit_smeter_layout)
        self.fields = dict.fromkeys(self.write_names, 0)
        self.buffer = bytearray(REPORT_BYTES)
        self.device = None
        self.refresh_interval = 1.0 / max(1.0, refresh_hz)
        self._last_write = 0.0
        # Safe documented defaults.
        self._set_if_present("refresh", 1)
        self._set_if_present("enc_speed1", 1)
        self._set_if_present("enc_speed2", 10)
        self._set_if_present("enc_speed3", 100)
        self.set_rgb(0, 180, 216)
        self.set_contrast(8)

    def connect(self):
        if self.device is not None:
            return
        dev = hid.device()
        dev.open(VID, PID)
        dev.set_nonblocking(True)
        self.device = dev
        print("[display] connected to ELAD TMate 2")

    def close(self):
        if self.device is not None:
            try:
                self.device.close()
            finally:
                self.device = None

    def _set_if_present(self, name: str, value) -> bool:
        if name in self.fields:
            self.fields[name] = value
            return True
        return False

    def available_fields(self) -> tuple[str, ...]:
        return self.write_names

    def set_indicator(self, name: str, state: bool = True):
        key = name.strip().lower().replace("-", "_").replace(" ", "_")
        if key not in self.fields:
            raise KeyError(f"Unknown TMate2 display field: {name}")
        self.fields[key] = bool(state)

    def clear_indicators(self, names: Iterable[str]):
        for name in names:
            self._set_if_present(name, False)

    def set_frequency(self, frequency_hz: int):
        value = max(0, min(999_999_999, int(round(frequency_hz))))
        remaining = value
        for position in range(1, 10):
            digit = remaining % 10
            remaining //= 10
            left, right = (0, 0) if digit == 0 and remaining == 0 and position > 1 else self.main_layout[digit + 16]
            self.fields[f"main_{position}l"] = left
            self.fields[f"main_{position}r"] = right
        # Documented decimal/grouping dots used by the reference implementation.
        self._set_if_present("dot2", value >= 1_000)
        self._set_if_present("dot1", value >= 1_000_000)
        self._set_if_present("hz", True)

    def set_main_text(self, text: str):
        text = str(text).upper()[:9]
        for i in range(9):
            position = 9 - i
            if i >= len(text):
                left, right = 0, 0
            else:
                code = ord(text[i])
                left, right = self.main_layout[code - 32] if 32 <= code <= 90 else (0, 0)
            self.fields[f"main_{position}l"] = left
            self.fields[f"main_{position}r"] = right

    def set_mode(self, mode: str):
        mode = (mode or "").strip().lower()
        aliases = {
            "cwr": "cw",
            "cw-r": "cw",
            "sam": "am",
            "dig": "data",
            "digital": "data",
            "data-u": "data",
            "data-l": "data",
            "rtty": "data",
            "rtty-r": "data",
            "fsk": "data",
            "fsk-r": "data",
            # HRD bridge fallback
            "none": "usb",
        }
        mode = aliases.get(mode, mode)
        candidates = ("lsb", "usb", "am", "fm", "cw", "data", "dig")
        for field in candidates:
            self._set_if_present(field, False)
        if not self._set_if_present(mode, True):
            if mode == "data" and self._set_if_present("dig", True):
                return
            if mode not in _WARNED_MODES:
                _WARNED_MODES.add(mode)
                LOG.warning("Unsupported TMate2 mode '%s', using USB", mode)
            self._set_if_present("usb", True)

    def set_smeter_bars(self, bars: int):
        bars = max(0, min(15, int(bars)))
        for index in range(1, 16):
            self._set_if_present(f"smeter_bar{index}", index <= bars)

    def set_smeter_number(self, value: int):
        value = int(value)
        self._set_if_present("smeter_db_minus", value < 0)
        remaining = abs(value)
        for position in range(1, 4):
            digit = remaining % 10
            remaining //= 10
            left, right = (0, 0) if digit == 0 and remaining == 0 and position > 1 else self.smeter_layout[digit + 16]
            self.fields[f"smeter_{position}l"] = left
            self.fields[f"smeter_{position}r"] = right

    def set_rgb(self, red: int, green: int, blue: int):
        # The documented frame uses 4-bit RGB values.
        self._set_if_present("rgb_red", max(0, min(15, round(int(red) * 15 / 255))))
        self._set_if_present("rgb_green", max(0, min(15, round(int(green) * 15 / 255))))
        self._set_if_present("rgb_blue", max(0, min(15, round(int(blue) * 15 / 255))))

    def set_contrast(self, value: int):
        value = max(0, min(15, int(value)))
        for candidate in ("contrast", "lcd_contrast"):
            if self._set_if_present(candidate, value):
                break

    def set_leds(self, green: bool | None = None, red: bool | None = None):
        if green is not None:
            for name in ("green_led", "led_green", "usb_led"):
                if self._set_if_present(name, bool(green)):
                    break
        if red is not None:
            for name in ("red_led", "led_red"):
                if self._set_if_present(name, bool(red)):
                    break

    def build_report(self) -> bytes:
        self.buffer[:] = b"\x00" * REPORT_BYTES
        bitstruct.pack_into_dict(self.write_format, self.write_names, self.buffer, 0, self.fields)
        return bytes(self.buffer)

    def write(self, force: bool = True) -> int:
        if self.device is None:
            self.connect()
        now = time.monotonic()
        if not force and now - self._last_write < self.refresh_interval:
            return 0
        report = self.build_report()
        written = self.device.write(report)
        self._last_write = now
        return written

    def keep_alive(self, seconds: float | None = None):
        started = time.monotonic()
        try:
            while seconds is None or time.monotonic() - started < seconds:
                self.write(force=True)
                time.sleep(self.refresh_interval)
        except KeyboardInterrupt:
            pass


def parse_rgb(text: str) -> tuple[int, int, int]:
    parts = [int(part.strip()) for part in text.split(",")]
    if len(parts) != 3 or any(part < 0 or part > 255 for part in parts):
        raise argparse.ArgumentTypeError("RGB must be R,G,B with values from 0 to 255")
    return tuple(parts)


def main():
    parser = argparse.ArgumentParser(description="ELAD TMate2 documented display driver")
    parser.add_argument("--freq", type=int, default=14_200_000, help="Frequency in Hz")
    parser.add_argument("--mode", default="USB", help="USB, LSB, AM, FM, CW or DATA")
    parser.add_argument("--smeter", type=int, default=0, help="Bar count 0..15")
    parser.add_argument("--rgb", type=parse_rgb, default=(0, 180, 216), help="Backlight R,G,B")
    parser.add_argument("--contrast", type=int, default=8, help="LCD contrast 0..15")
    parser.add_argument("--hz", type=float, default=10.0, help="Display refresh rate")
    parser.add_argument("--seconds", type=float, default=None, help="Stop after N seconds")
    parser.add_argument("--fields", action="store_true", help="Print documented field names")
    parser.add_argument("--demo", action="store_true", help="Cycle frequency and S-meter")
    args = parser.parse_args()

    display = TMate2Display(refresh_hz=args.hz)
    if args.fields:
        print("\n".join(display.available_fields()))
        return
    display.connect()
    display.set_frequency(args.freq)
    display.set_mode(args.mode)
    display.set_smeter_bars(args.smeter)
    display.set_rgb(*args.rgb)
    display.set_contrast(args.contrast)
    display.set_leds(green=True, red=False)
    try:
        if args.demo:
            frequency = args.freq
            direction = 1
            while True:
                display.set_frequency(frequency)
                display.set_smeter_bars((frequency // 100) % 16)
                display.write()
                frequency += direction * 100
                if frequency >= args.freq + 5000 or frequency <= max(0, args.freq - 5000):
                    direction *= -1
                time.sleep(display.refresh_interval)
        else:
            display.keep_alive(args.seconds)
    finally:
        display.close()


if __name__ == "__main__":
    main()
