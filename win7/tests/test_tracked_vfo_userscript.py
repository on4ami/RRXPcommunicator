#!/usr/bin/env python3
"""Regression checks for RRXP browser-script tracked-VFO routing."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "userscripts" / "rrxp_sdr_sync.user.js"


class TrackedVfoUserscriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = SCRIPT.read_text(encoding="utf-8")

    def test_packaged_script_is_v65(self):
        self.assertRegex(self.js, r"(?m)^// @version\s+6\.5\s*$")

    def test_rig_first_before_sdr_to_rig(self):
        # 6.4: the page's start frequency is never sent to the rig; SDR -> rig waits
        # for the first rig answer (or a timeout) and then takes the dial as baseline.
        self.assertIn("rigFirst = true; syncStartTs = Date.now();", self.js)
        # 6.5: the rig frequency is written again until the SDR shows it, never NaN to the rig
        self.assertIn("rigPushes >= RIG_FIRST_TRIES", self.js)
        self.assertIn("if (!okNum(freqKhz)) { warnOnce('nan-send'", self.js)
        watch = self.js[self.js.index("function watchSdr()"):self.js.index("function pollRig()")]
        self.assertLess(watch.index("if (rigFirst)"), watch.index("sendToRig("))
        self.assertIn("lastSetFreq = s.freq; lastSetMode = s.mode;    // baseline", watch)

    def test_second_vfo_is_detected_from_gui_or_url(self):
        self.assertIn("unsafeWindow.__RRXP_VFO === '2'", self.js)
        self.assertRegex(self.js, r"rrxp_vfo=2")

    def test_tracked_vfo_selects_matching_endpoints(self):
        self.assertIn("SECOND ? '/freq2' : '/freq'", self.js)
        self.assertIn("SECOND ? '/set2' : '/set'", self.js)

    def test_second_vfo_write_never_sends_mode(self):
        self.assertIn(
            "pendingSend = SECOND ? { freq_khz: freqKhz } : { freq_khz: freqKhz, mode: mode };",
            self.js,
        )

    def test_normal_mode_keeps_bidirectional_frequency_and_mode_payload(self):
        match = re.search(r"pendingSend = SECOND \? (.+?) : (.+?);", self.js)
        self.assertIsNotNone(match)
        self.assertIn("freq_khz", match.group(2))
        self.assertIn("mode", match.group(2))


if __name__ == "__main__":
    unittest.main()
