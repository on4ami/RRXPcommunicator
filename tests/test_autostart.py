"""Regression (1.4.24): the engine starts automatically after launch, after a
countdown (default 30 s) that the user can skip or cancel."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rrxp_gui  # noqa: E402


class FakeEngine:
    def __init__(self):
        self.lines, self.started = [], 0
        self._run = False

    def running(self):
        return self._run

    def add(self, line):
        self.lines.append(line)


def make_api(gui_ini):
    api = rrxp_gui.Api.__new__(rrxp_gui.Api)
    api.engine = FakeEngine()
    api._closing = threading.Event()
    api._autostart_at = None
    api._autostart_lock = threading.Lock()
    api._ini_text = lambda: "[gui]\n" + gui_ini

    def start(debug=False):
        with api._autostart_lock:
            api._autostart_at = None
        api.engine._run = True
        api.engine.started += 1
        return {"ok": True, "msg": "started"}
    api.start = start
    return api


class AutostartSettingsTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(rrxp_gui.autostart_settings({}), (True, 30))

    def test_autostart_key(self):
        s = rrxp_gui.autostart_settings
        self.assertEqual(s({"autostart": "45"}), (True, 45))
        self.assertEqual(s({"autostart": "45 s"}), (True, 45))
        self.assertEqual(s({"autostart": "0"}), (True, 0))
        self.assertEqual(s({"autostart": "off"})[0], False)
        self.assertEqual(s({"autostart": "No"})[0], False)
        self.assertEqual(s({"autostart": "yes"}), (True, 30))
        # the new key wins over the 1.4.24 keys
        self.assertEqual(s({"autostart": "10", "auto_start": "no", "auto_start_delay": "99"}), (True, 10))

    def test_values(self):
        s = rrxp_gui.autostart_settings
        self.assertEqual(s({"auto_start": "no"})[0], False)
        self.assertEqual(s({"auto_start": "Off"})[0], False)
        self.assertEqual(s({"auto_start": "yes", "auto_start_delay": "5"}), (True, 5))
        self.assertEqual(s({"auto_start_delay": "abc"})[1], 30)
        self.assertEqual(s({"auto_start_delay": "-3"})[1], 0)
        self.assertEqual(s({"auto_start_delay": "9999"})[1], 600)


class AutostartFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".ini", delete=False)
        self.tmp.close()
        self._ini = rrxp_gui.INI_PATH
        rrxp_gui.INI_PATH = Path(self.tmp.name)

    def tearDown(self):
        rrxp_gui.INI_PATH = self._ini
        Path(self.tmp.name).unlink()

    def wait_for(self, cond, timeout=3.0):
        end = time.time() + timeout
        while time.time() < end and not cond():
            time.sleep(0.05)
        return cond()

    def test_starts_after_delay(self):
        api = make_api("autostart = 1\n")
        api.begin_autostart()
        self.assertIsNotNone(api._autostart_at)
        time.sleep(0.4)
        self.assertEqual(api.engine.started, 0)
        self.assertTrue(self.wait_for(lambda: api.engine.started == 1))

    def test_cancel(self):
        api = make_api("autostart = 1\n")
        api.begin_autostart()
        api.cancel_autostart()
        time.sleep(1.4)
        self.assertEqual(api.engine.started, 0)
        self.assertIn("[gui] automatic start cancelled", api.engine.lines)

    def test_disabled(self):
        api = make_api("autostart = off\n")
        api.begin_autostart()
        self.assertIsNone(api._autostart_at)

    def test_start_now_starts_once(self):
        api = make_api("autostart = 1\n")
        api.begin_autostart()
        api.autostart_now()
        time.sleep(1.4)
        self.assertEqual(api.engine.started, 1)

    def test_not_after_close(self):
        api = make_api("autostart = 1\n")
        api.begin_autostart()
        api._closing.set()
        time.sleep(1.4)
        self.assertEqual(api.engine.started, 0)


if __name__ == "__main__":
    unittest.main()
