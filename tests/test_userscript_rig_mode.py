"""Remote SDR pages follow the rig frequency AND mode before they may tune the rig (1.4.33).

The userscript runs in Node (skipped when Node is missing) against a page that behaves
like KiwiSDR: tune() with a mode name it does not know falls back to AM.
"""
import json
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for _name, _attr in (("tmate2_display_driver", "TMate2Display"), ("serial", "Serial")):
    if _name not in sys.modules:             # hardware modules are not needed here
        _mod = types.ModuleType(_name)
        setattr(_mod, _attr, object)
        sys.modules[_name] = _mod
SCRIPT = ROOT / "userscripts" / "rrxp_sdr_sync.user.js"

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const o = JSON.parse(process.argv[2]);
let now = 1e6, timers = [], id = 0;
const add = (fn, ms, every) => { timers.push({ id: ++id, fn, at: now + Math.max(1, ms || 0), every }); return id; };
const del = (i) => { timers = timers.filter(t => t.id !== i); };
function run(ms) {
    const end = now + ms;
    for (;;) {
        const t = timers.filter(x => x.at <= end).sort((a, b) => a.at - b.at)[0];
        if (!t) break;
        now = t.at;
        if (t.every) t.at = now + t.every; else del(t.id);
        t.fn();
    }
    now = end;
}
const posts = [];
const KNOWN = ['am', 'sam', 'usb', 'lsb', 'cw', 'cwn', 'nbfm'];
const page = {
    kiwi: {}, zoom: 5, freq_car_Hz: o.sdrFreq * 1000, cur_mode: o.sdrMode, lost: o.lose || 0, tunes: 0,
    tune(f, m) {
        page.tunes++;
        if (page.tunes <= page.lost) { page.freq_car_Hz = f * 1000; return; }   // mode lost while connecting
        page.freq_car_Hz = f * 1000;
        if (m && !o.fixedMode) page.cur_mode = KNOWN.includes(m) ? m : 'am';
    },
};
if (o.second) page.__RRXP_VFO = '2';
const rig = { freq_khz: o.rigFreq, mode: o.rigMode };
class FakeDate extends Date { static now() { return now; } }
const ctx = {
    unsafeWindow: page, console: { log() {} }, Date: FakeDate, URLSearchParams,
    location: { href: 'http://kiwi:8073/', host: 'kiwi:8073', hostname: 'kiwi', search: '' },
    document: { title: 'Kiwi', querySelector: () => null },
    setTimeout: (f, ms) => add(f, ms), clearTimeout: del,
    setInterval: (f, ms) => add(f, ms, ms), clearInterval: del,
    GM_getValue: (k, d) => d, GM_setValue() {}, GM_registerMenuCommand() {},
    GM_xmlhttpRequest(r) {
        if (r.method === 'POST') { posts.push(JSON.parse(r.data)); r.onload({ responseText: '{}' }); return; }
        r.onload({ responseText: /\/freq/.test(r.url) ? JSON.stringify(rig) : '{}' });
    },
};
vm.runInNewContext(fs.readFileSync(process.argv[3], 'utf8'), ctx);
run(o.startMs || 6000);
const start = { mode: page.cur_mode, freq: page.freq_car_Hz / 1000, posts: posts.slice() };
if (o.rigThen) { rig.mode = o.rigThen; run(1000); }
const follow = page.cur_mode;
if (o.click) { page.cur_mode = o.click; run(1000); }
console.log(JSON.stringify({ start, follow, posts }));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js not installed")
class RigModeOnRemoteSdr(unittest.TestCase):
    def page(self, **opt):
        base = {"rigFreq": 14074.0, "rigMode": "usb", "sdrFreq": 14074.0, "sdrMode": "am"}
        base.update(opt)
        r = subprocess.run(["node", "-", json.dumps(base), str(SCRIPT)], input=HARNESS, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_digital_modes_become_usb_or_lsb(self):
        for rig, sdr in (("data-u", "usb"), ("digi-u", "usb"), ("pkt-u", "usb"), ("rtty-u", "usb"), ("rtty-r", "usb"),
                         ("data-l", "lsb"), ("digi-l", "lsb"), ("pkt-l", "lsb"), ("rtty-l", "lsb"), ("rtty", "lsb")):
            for second in (False, True):
                with self.subTest(rig=rig, second=second):
                    out = self.page(rigMode=rig, second=second)
                    self.assertEqual(out["start"]["mode"], sdr)
                    self.assertEqual(out["posts"], [])

    def test_mode_lost_during_start_is_written_again(self):
        out = self.page(sdrFreq=7000.0, lose=2, startMs=9000)
        self.assertEqual((out["start"]["freq"], out["start"]["mode"]), (14074.0, "usb"))
        self.assertEqual(out["posts"], [])

    def test_sdr_may_change_the_mode_after_the_start(self):
        out = self.page(click="lsb")
        self.assertEqual(out["start"]["posts"], [])
        self.assertEqual(out["posts"], [{"freq_khz": 14074, "mode": "lsb"}])

    def test_rig_mode_change_is_followed(self):
        self.assertEqual(self.page(rigThen="data-l")["follow"], "lsb")

    def test_sdr_without_that_mode_does_not_block_or_change_the_rig(self):
        out = self.page(fixedMode=True, startMs=20000)
        self.assertEqual(out["posts"], [])


class ServerAndAddress(unittest.TestCase):
    def test_freq2_reports_an_sdr_mode(self):
        import rrxp_communicator as rc
        old = rc.get_state().get("mode")
        try:
            for rig, sdr in (("data-u", "usb"), ("rtty-r", "usb"), ("data-l", "lsb"), ("rtty", "lsb"), ("fm", "nbfm")):
                rc.set_state(mode=rig)
                self.assertEqual(rc.freq2_payload()["mode"], sdr)
        finally:
            rc.set_state(mode=old)

    def test_receiver_address_opens_in_the_right_sideband(self):
        import rrxp_gui as gui
        for typ, part in (("KiwiSDR", "f=7074{}"), ("WebSDR", "tune=7074{}"), ("UberSDR", "mode={}")):
            for rig, sdr in (("data-u", "usb"), ("rtty-r", "usb"), ("data-l", "lsb"), ("rtty", "lsb")):
                self.assertIn(part.format(sdr), gui.tune_url("http://sdr:8073/", typ, 7074, rig))


if __name__ == "__main__":
    unittest.main()
