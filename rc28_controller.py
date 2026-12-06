# Part of RRXP communicator - version: see rrxp_version.py
"""Icom RC-28 remote encoder (USB HID, VID 0x0C26 / PID 0x001E).

The RC-28 is a tuning knob with three buttons (TRANSMIT, F-1, F-2) and four
LEDs (TX, F-1, F-2, LINK). It is a plain HID device: no driver is needed.

Protocol (same as wfview and Icom RS-BA1 use it):
  input report   byte 1 = knob counts since the last report
                 byte 3 = knob direction: 0x01 clockwise, 0x02 counter-clockwise
                 byte 5 = buttons, active low: bit0 TRANSMIT, bit1 F-1, bit2 F-2
                 byte 0 = 0x02: firmware version reply (text from byte 1)
  output report  [0x00, 0x01, leds]   leds active low: bit0 TX, bit1 F-1,
                 bit2 F-2, bit3 LINK (bit cleared = LED on)
                 [63, 0x02, 0x00]     ask the firmware version

This module only talks to the device and turns reports into events; the
communicator decides what a knob turn or a button press does (rc28_loop).
Only one thread may use an RC28 object.
"""
from __future__ import annotations

import logging
import time
from typing import List, Optional

LOG = logging.getLogger(__name__)

VID = 0x0C26
PID = 0x001E

BUTTON_BITS = {"tx": 0x01, "f1": 0x02, "f2": 0x04}
LED_BITS = {"tx": 0x01, "f1": 0x02, "f2": 0x04, "link": 0x08}
ALL_LEDS_OFF = 0x0F

# Button actions that can be set in [rc28] tx / f1 / f2
ACTIONS = ("none", "lock", "vfo_b", "fine", "step_up", "step_down", "step_cycle",
           "mode_cycle", "lsb", "usb", "cw", "cw-r", "am", "fm", "rtty", "rtty-r",
           "data-u", "data-l")
TOGGLE_ACTIONS = ("lock", "vfo_b", "fine")


def decode_report(r) -> List[dict]:
    """Turn one RC-28 input report into events.

    Returns knob events {"type": "encoder", "delta": n} (n > 0 clockwise),
    {"type": "buttons", "pressed": mask} with the buttons currently held,
    or {"type": "firmware", "text": ...}.
    """
    if not r:
        return []
    r = list(r)
    if r[0] == 0x02:
        text = bytes(b for b in r[1:] if 0x20 <= b < 0x7F).decode("ascii", "replace")
        return [{"type": "firmware", "text": text.split(" ")[0] if text else ""}]
    if len(r) < 6:
        return []
    events: List[dict] = []
    count = r[1] & 0x7F
    if count and r[3] in (0x01, 0x02):
        events.append({"type": "encoder", "delta": count if r[3] == 0x01 else -count})
    events.append({"type": "buttons", "pressed": (~r[5]) & 0x07})
    return events


def led_byte(on: dict) -> int:
    """LED states {"tx": bool, ...} -> output byte (active low)."""
    val = ALL_LEDS_OFF
    for name, bit in LED_BITS.items():
        if on.get(name):
            val &= ~bit
    return val & 0xFF


def accelerate(count: int, threshold: int) -> int:
    """Fast spins give larger counts per report: grow them quadratically."""
    n = abs(count)
    if threshold <= 0 or n < threshold:
        return count
    return (n * n // threshold) * (1 if count > 0 else -1)


class RC28:
    """Thin wrapper around a hidapi device for one RC-28."""

    def __init__(self, vid: int = VID, pid: int = PID, path: Optional[bytes] = None):
        self.vid, self.pid, self.path = vid, pid, path
        self.dev = None
        self._held = 0
        self._leds = None
        self.firmware = ""

    @property
    def connected(self) -> bool:
        return self.dev is not None

    def open(self) -> bool:
        import hid   # hidapi
        dev = hid.device()
        try:
            if self.path:
                dev.open_path(self.path)
            else:
                dev.open(self.vid, self.pid)
        except (IOError, OSError, ValueError):
            return False
        try:
            dev.set_nonblocking(1)
        except Exception:
            pass
        self.dev = dev
        self._held = 0
        self._leds = None
        try:
            dev.write([63, 0x02, 0x00])
        except Exception:
            pass
        return True

    def close(self, leds_off: bool = True) -> None:
        dev, self.dev = self.dev, None
        if dev is None:
            return
        if leds_off:
            try:
                dev.write([0x00, 0x01, ALL_LEDS_OFF])
            except Exception:
                pass
        try:
            dev.close()
        except Exception:
            pass

    def set_leds(self, **on) -> None:
        """set_leds(tx=.., f1=.., f2=.., link=..); writes only on a change."""
        if self.dev is None:
            return
        val = led_byte(on)
        if val == self._leds:
            return
        self.dev.write([0x00, 0x01, val])
        self._leds = val

    def poll(self) -> List[dict]:
        """Read all waiting reports. Raises OSError when the device is gone."""
        events: List[dict] = []
        if self.dev is None:
            return events
        for _ in range(64):
            r = self.dev.read(64)
            if not r:
                break
            for e in decode_report(r):
                if e["type"] == "buttons":
                    pressed = e["pressed"]
                    for name, bit in BUTTON_BITS.items():
                        if (pressed ^ self._held) & bit:
                            events.append({"type": "button", "control": name,
                                           "pressed": bool(pressed & bit)})
                    self._held = pressed
                elif e["type"] == "firmware":
                    self.firmware = e["text"]
                    events.append(e)
                else:
                    events.append(e)
        return events


class RC28Controller:
    """Knob/button logic, independent of the hardware (testable).

    hooks: tune(delta_hz), tune_b(delta_hz), step() -> Hz, bump_step(dir),
           cycle_step(), cycle_mode(), set_mode(mode), tx() -> bool,
           step_flash() -> bool
    """

    def __init__(self, hooks: dict, actions: dict, reverse: bool = False,
                 accel_threshold: int = 3, fine_divisor: int = 10):
        self.h = hooks
        self.actions = {k: (actions.get(k) or "none") for k in ("tx", "f1", "f2")}
        self.sign = -1 if reverse else 1
        self.accel = accel_threshold
        self.fine_div = max(1, fine_divisor)
        self.lock = False
        self.vfo_b = False
        self.fine = False
        self._flash_until = {"tx": 0.0, "f1": 0.0, "f2": 0.0}

    def step_hz(self) -> int:
        step = int(self.h["step"]())
        return max(1, step // self.fine_div) if self.fine else step

    def handle(self, e: dict) -> None:
        if e["type"] == "encoder":
            if self.lock:
                return
            n = accelerate(e["delta"] * self.sign, self.accel)
            if self.vfo_b:
                self.h["tune_b"](n * self.step_hz())
            else:
                self.h["tune"](n * self.step_hz())
        elif e["type"] == "button" and e.get("pressed"):
            self.press(e["control"])

    def press(self, control: str) -> None:
        act = self.actions.get(control, "none")
        self._flash_until[control] = time.monotonic() + 0.3
        if act == "lock":
            self.lock = not self.lock
            LOG.info("RC-28 dial %s", "locked" if self.lock else "unlocked")
        elif act == "vfo_b":
            self.vfo_b = not self.vfo_b
            LOG.info("RC-28 dial tunes %s", "the 2nd VFO" if self.vfo_b else "the active VFO")
        elif act == "fine":
            self.fine = not self.fine
            LOG.info("RC-28 fine tuning %s (step %d Hz)", "on" if self.fine else "off",
                     self.step_hz())
        elif act == "step_up":
            self.h["bump_step"](+1)
        elif act == "step_down":
            self.h["bump_step"](-1)
        elif act == "step_cycle":
            self.h["cycle_step"]()
        elif act == "mode_cycle":
            self.h["cycle_mode"]()
        elif act in ACTIONS and act != "none":
            self.h["set_mode"](act)

    def leds(self) -> dict:
        now = time.monotonic()
        out = {"link": True}
        for control in ("tx", "f1", "f2"):
            act = self.actions[control]
            if act in TOGGLE_ACTIONS:
                on = getattr(self, act)
            elif act.startswith("step_"):
                on = bool(self.h["step_flash"]())
            else:
                on = now < self._flash_until[control]
            out[control] = bool(on)
        # The TX LED always lights while the rig reports transmit.
        if self.h["tx"]():
            out["tx"] = True
        return out
