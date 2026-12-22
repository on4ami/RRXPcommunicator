"""[sdr] keep_alive (1.4.35): KiwiSDR pages do not time out on inactivity."""
import configparser
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_userscript_rig_mode import HARNESS, ROOT, SCRIPT    # noqa: E402  (also stubs the hardware modules)
import rrxp_communicator as rc    # noqa: E402

# The same page, with the KiwiSDR msg_send() and an engine that can be stopped
KEEP_ALIVE = HARNESS.split("vm.runInNewContext", 1)[0].replace(
    "GM_xmlhttpRequest(r) {", "GM_xmlhttpRequest(r) {\n        if (engineDown) { r.onerror(); return; }", 1) + r"""
const sent = [];
var engineDown = false;
if (!o.noMsgSend) page.msg_send = (s) => sent.push([now, s]);
if (o.keepAlive) rig.sdr_keep_alive = true;
vm.runInNewContext(fs.readFileSync(process.argv[3], 'utf8'), ctx);
run(10 * 60000);
const alive = sent.slice();
engineDown = true;
run(10 * 60000);
console.log(JSON.stringify({ alive, after: sent.length - alive.length, posts, freq: page.freq_car_Hz }));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js not installed")
class KeepAliveOnThePage(unittest.TestCase):
    def page(self, **opt):
        base = {"rigFreq": 14074.0, "rigMode": "usb", "sdrFreq": 14074.0, "sdrMode": "usb"}
        base.update(opt)
        r = subprocess.run(["node", "-", json.dumps(base), str(SCRIPT)], input=KEEP_ALIVE, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_on_answers_the_inactivity_check_until_the_engine_stops(self):
        for second in (False, True):
            with self.subTest(second=second):
                out = self.page(keepAlive=True, second=second)
                self.assertEqual({s for _, s in out["alive"]}, {"SET inactivity_ack"})
                times = [t for t, _ in out["alive"]]
                self.assertGreater(times[-1] - times[0], 9 * 60000)
                self.assertLess(max(b - a for a, b in zip(times, times[1:])), 45000)
                self.assertEqual((out["after"], out["posts"], out["freq"]), (0, [], 14074000))

    def test_off_sends_nothing(self):
        self.assertEqual(self.page()["alive"], [])

    def test_page_without_msg_send(self):
        self.assertEqual(self.page(keepAlive=True, noMsgSend=True)["posts"], [])


class KeepAliveSetting(unittest.TestCase):
    def setUp(self):
        old = {k: getattr(rc, k) for k in ("SDR_KEEP_ALIVE", "CW_PITCH_HZ", "CW_OFFSET_EN", "CW_PITCH_DEFAULT",
                                           "CW_OFFSET_MASTER", "PITCH_MIN_HZ", "PITCH_MAX_HZ", "PITCH_STEP_HZ")}
        self.addCleanup(lambda: [setattr(rc, k, v) for k, v in old.items()])

    def flag(self, text):
        cfg = configparser.ConfigParser()
        cfg.read_string(text)
        rc.apply_sdr_config(cfg)
        return rc.with_keep_alive({}).get("sdr_keep_alive")

    def test_setting(self):
        self.assertTrue(self.flag("[sdr]\nkeep_alive = yes\n"))
        self.assertIsNone(self.flag("[sdr]\nkeep_alive = no\n"))
        self.assertIsNone(self.flag("[sdr]\n"))

    def test_shipped_ini_is_off(self):
        self.assertIsNone(self.flag((ROOT / "rrxp_communicator.default.ini").read_text(encoding="utf-8-sig")))


if __name__ == "__main__":
    unittest.main()
