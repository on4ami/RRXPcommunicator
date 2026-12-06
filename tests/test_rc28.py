"""Icom RC-28 remote encoder: report decoding, LEDs and button/dial logic."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import rc28_controller as rc  # noqa: E402


def report(count=0, direction=0, buttons=0x07):
    r = [0] * 64
    r[1], r[3], r[5] = count, direction, buttons
    return r


class FakeHid:
    def __init__(self, reports):
        self.reports = list(reports)
        self.writes = []

    def read(self, n):
        return self.reports.pop(0) if self.reports else []

    def write(self, data):
        self.writes.append(list(data))
        return len(data)


class DecodeTest(unittest.TestCase):
    def test_knob_directions(self):
        self.assertEqual(rc.decode_report(report(3, 0x01))[0], {"type": "encoder", "delta": 3})
        self.assertEqual(rc.decode_report(report(2, 0x02))[0], {"type": "encoder", "delta": -2})

    def test_buttons_active_low(self):
        self.assertEqual(rc.decode_report(report(buttons=0x06))[-1]["pressed"], 0x01)  # TX
        self.assertEqual(rc.decode_report(report(buttons=0x05))[-1]["pressed"], 0x02)  # F-1
        self.assertEqual(rc.decode_report(report(buttons=0x03))[-1]["pressed"], 0x04)  # F-2
        self.assertEqual(rc.decode_report(report(buttons=0x07))[-1]["pressed"], 0)

    def test_firmware_reply(self):
        e = rc.decode_report([0x02] + list(b"1.07 RC-28") + [0] * 20)
        self.assertEqual(e, [{"type": "firmware", "text": "1.07"}])

    def test_led_byte_active_low(self):
        self.assertEqual(rc.led_byte({}), 0x0F)
        self.assertEqual(rc.led_byte({"link": True}), 0x07)
        self.assertEqual(rc.led_byte({"tx": True, "f1": True, "f2": True, "link": True}), 0x00)

    def test_acceleration(self):
        self.assertEqual(rc.accelerate(2, 3), 2)
        self.assertEqual(rc.accelerate(6, 3), 12)
        self.assertEqual(rc.accelerate(-6, 3), -12)
        self.assertEqual(rc.accelerate(9, 0), 9)


class DeviceTest(unittest.TestCase):
    def test_press_release_edges_and_leds(self):
        dev = rc.RC28()
        dev.dev = FakeHid([report(buttons=0x05), report(buttons=0x05), report(buttons=0x07), report(1, 0x01, 0x07)])
        ev = dev.poll()
        self.assertEqual(ev, [{"type": "button", "control": "f1", "pressed": True},
                              {"type": "button", "control": "f1", "pressed": False},
                              {"type": "encoder", "delta": 1}])
        dev.set_leds(link=True)
        dev.set_leds(link=True)            # unchanged: no second write
        dev.set_leds(link=True, tx=True)
        self.assertEqual(dev.dev.writes, [[0, 1, 0x07], [0, 1, 0x06]])


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.step = 10
        self.tx = False
        hooks = {
            "tune": lambda hz: self.log.append(("tune", hz)),
            "tune_b": lambda hz: self.log.append(("tune_b", hz)),
            "step": lambda: self.step,
            "bump_step": lambda d: self.log.append(("bump", d)),
            "cycle_step": lambda: self.log.append(("cycle_step",)),
            "cycle_mode": lambda: self.log.append(("cycle_mode",)),
            "set_mode": lambda m: self.log.append(("mode", m)),
            "tx": lambda: self.tx,
            "step_flash": lambda: False,
        }
        self.c = rc.RC28Controller(hooks, {"tx": "lock", "f1": "step_cycle", "f2": "vfo_b"})

    def press(self, control):
        self.c.handle({"type": "button", "control": control, "pressed": True})

    def turn(self, n):
        self.c.handle({"type": "encoder", "delta": n})

    def test_dial_tunes_with_step(self):
        self.turn(2)
        self.turn(-1)
        self.assertEqual(self.log, [("tune", 20), ("tune", -10)])

    def test_lock_and_vfo_b(self):
        self.press("tx")
        self.turn(1)
        self.assertEqual(self.log, [])
        self.assertTrue(self.c.leds()["tx"])
        self.press("tx")
        self.press("f2")
        self.turn(1)
        self.assertEqual(self.log, [("tune_b", 10)])
        self.assertTrue(self.c.leds()["f2"])
        self.assertTrue(self.c.leds()["link"])

    def test_release_does_nothing_and_f1_cycles_step(self):
        self.c.handle({"type": "button", "control": "f1", "pressed": False})
        self.press("f1")
        self.assertEqual(self.log, [("cycle_step",)])

    def test_tx_led_follows_rig(self):
        self.assertFalse(self.c.leds()["tx"])
        self.tx = True
        self.assertTrue(self.c.leds()["tx"])

    def test_fine_and_reverse_and_mode(self):
        c = rc.RC28Controller(self.c.h, {"tx": "usb", "f1": "fine", "f2": "mode_cycle"},
                              reverse=True)
        c.handle({"type": "button", "control": "f1", "pressed": True})
        c.handle({"type": "encoder", "delta": 1})
        c.handle({"type": "button", "control": "tx", "pressed": True})
        c.handle({"type": "button", "control": "f2", "pressed": True})
        self.assertEqual(self.log, [("tune", -1), ("mode", "usb"), ("cycle_mode",)])


if __name__ == "__main__":
    unittest.main()
