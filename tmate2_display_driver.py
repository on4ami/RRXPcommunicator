# Part of RRXP communicator - version: see rrxp_version.py
"""TMate2 display adapter with HRD S-meter to LCD bar mapping.

This wraps the existing documented-mapping `tmate2_display.py` driver. The
TMate2 LCD exposes named SMETER_BAR1 through SMETER_BAR9 segments. HRD reports
SM values from 0 through 30, with 2 counts per S-unit and S9 at 18.
"""
from __future__ import annotations

import importlib
import math
import logging

LOG = logging.getLogger(__name__)

try:
    _driver_module = importlib.import_module("tmate2_display")
    _ConcreteDisplay = _driver_module.TMate2Display
except (ImportError, AttributeError) as exc:
    raise ImportError(
        "tmate2_display.py with class TMate2Display is required next to this "
        "file. Copy the documented-mapping driver from the previous package, "
        "or adjust the module/class names in tmate2_display_driver.py."
    ) from exc


class TMate2Display:
    """Compatibility facade adding set_smeter_bars(raw_hrd_value)."""

    def __init__(self, config):
        vid = int(config.get("vid", "0x1721"), 0)
        pid = int(config.get("pid", "0x0614"), 0)
        rgb = tuple(
            int(part.strip())
            for part in config.get("backlight", "211,211,211").split(",")
        )
        contrast = config.getint("contrast", 40)
        try:
            self._display = _ConcreteDisplay(
                vid=vid, pid=pid, backlight=rgb, contrast=contrast
            )
        except TypeError:
            try:
                self._display = _ConcreteDisplay(vid, pid)
            except TypeError:
                self._display = _ConcreteDisplay()

        # Constants may be exported by the module, by the display instance, or
        # represented as strings by a high-level segment API.
        self._bar_segments = [self._resolve_bar_segment(i) for i in range(1, 10)]
        self._last_bar_count = None

    def __getattr__(self, name):
        return getattr(self._display, name)

    def _resolve_bar_segment(self, number):
        names = (
            f"OPENTMATE2_SMETER_BAR{number}",
            f"SMETER_BAR{number}",
            f"S_METER_BAR{number}",
        )
        for owner in (_driver_module, self._display, type(self._display)):
            for name in names:
                if hasattr(owner, name):
                    return getattr(owner, name)
        # A driver accepting named segments can resolve this string itself.
        return f"SMETER_BAR{number}"

    @staticmethod
    def hrd_value_to_bar_count(value):
        """Map HRD SM 0..30 to 0..9 cumulative TMate2 bars.

        Each HRD count is half an S-unit. Two counts illuminate one additional
        bar, so 18 (S9) lights all nine. Values 19..30 remain full scale.
        `ceil` makes a half-S reading visible instead of rounding it down.
        """
        value = max(0, min(30, int(value)))
        return min(9, math.ceil(value / 2))

    def _set_segment(self, segment, enabled):
        for method_name in ("set_segment", "write_segment", "segment"):
            method = getattr(self._display, method_name, None)
            if callable(method):
                method(segment, bool(enabled))
                return
        raise RuntimeError(
            "TMate2 driver needs set_segment(segment, enabled), "
            "write_segment(), or segment() for S-meter bars"
        )

    def set_smeter_bars(self, raw_hrd_value):
        count = self.hrd_value_to_bar_count(raw_hrd_value)
        if count == self._last_bar_count:
            return
        # Cumulative bargraph: BAR1..BARn on, all higher bars off.
        for index, segment in enumerate(self._bar_segments, start=1):
            self._set_segment(segment, index <= count)
        self._last_bar_count = count

    def update(
        self,
        *,
        freq_hz,
        mode,
        smeter,
        smeter_text=None,
        tx=False,
    ):
        print("TMate2 UPDATE() CALLED")
        print("TMate2 S-METER DISABLED")
        
        # Frequency
        method = getattr(self._display, "set_frequency", None)
        if callable(method):
            method(freq_hz)

        # Mode
        method = getattr(self._display, "set_mode", None)
        if callable(method):
            try:
                method(mode)
            except Exception:
                pass

        # TX
        method = getattr(self._display, "set_tx", None)
        if callable(method):
            try:
                method(tx)
            except Exception:
                pass

        # S-meter - optional
        #try:
        #    self.set_smeter_bars(smeter)
        #except Exception:
        #    pass

        # Small display - optional
        small = getattr(self._display, "set_small_display", None)
        if callable(small):
            try:
                small(int(smeter))
            except Exception:
                pass

        flush = getattr(self._display, "flush", None)

        if callable(flush):
            flush()
        else:
            write = getattr(self._display, "write", None)

            if callable(write):
                write(force=True)

    def close(self):
        close = getattr(self._display, "close", None)
        if callable(close):
            close()


def create_display(config):
    return TMate2Display(config)
