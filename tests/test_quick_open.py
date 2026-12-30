#!/usr/bin/env python3
"""Dashboard Quick open: click = built-in browser, Ctrl+click = external browser (1.4.39)."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = [p for p in (ROOT / "rrxp_gui.html", ROOT / "win7" / "rrxp_gui.html") if p.exists()]

HARNESS = """
const calls=[];let actVfo='A';
const bms=[{url:'http://sdr.example:8901/',name:'S',inject:true}];
const needEngine=()=>true;
const API={open_external:u=>calls.push(['ext',u]),open_browser:(u,n,i,s)=>calls.push(['int',u,s])};
%s
for(actVfo of ['A','B'])for(const ctrlKey of [false,true])for(const v of ['A','B'])quickOpen({ctrlKey},0,v);
const urls=['sdr.example:8073','https://x/?tune=7066lsb','http://x/#freq=7000,mod=lsb'].map(u=>extVfoUrl(u,true));
console.log(JSON.stringify({calls,urls}));
"""


class QuickOpenTests(unittest.TestCase):
    def test_buttons_are_wired(self):
        for p in PAGES:
            with self.subTest(page=str(p.relative_to(ROOT))):
                html = p.read_text(encoding="utf-8-sig")
                self.assertIn("""onclick="quickOpen(event,${i},'A')\"""", html)
                self.assertIn("""oncontextmenu="event.preventDefault();quickOpen(event,${i},'B')\"""", html)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_click_targets(self):
        u = "http://sdr.example:8901/"
        ext2 = u + "?rrxp_vfo=2"
        for p in PAGES:
            with self.subTest(page=str(p.relative_to(ROOT))):
                html = p.read_text(encoding="utf-8-sig")
                js = html[html.index("function openVfo("):]
                js = js[:re.search(r"^function openBm\(.*$", js, re.M).end()]
                out = json.loads(subprocess.run(["node", "-e", HARNESS % js], check=True,
                                                capture_output=True, text=True).stdout)
                self.assertEqual(out["calls"], [
                    # VFO A active: left, right, Ctrl+left, Ctrl+right
                    ["int", u, False], ["int", u, True], ["ext", u], ["ext", ext2],
                    # VFO B active: VFO A is now the 2nd VFO
                    ["int", u, True], ["int", u, False], ["ext", ext2], ["ext", u]])
                self.assertEqual(out["urls"], ["http://sdr.example:8073?rrxp_vfo=2",
                                               "https://x/?tune=7066lsb&rrxp_vfo=2",
                                               "http://x/?rrxp_vfo=2#freq=7000,mod=lsb"])


if __name__ == "__main__":
    unittest.main()
