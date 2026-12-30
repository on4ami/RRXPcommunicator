#!/usr/bin/env python3
"""Settings: Save & restart engine returns to the Dashboard, Save settings does not (1.4.40)."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = [p for p in (ROOT / "rrxp_gui.html", ROOT / "win7" / "rrxp_gui.html") if p.exists()]

HARNESS = """
let calls=[],value='new',fail=false;
const values={rig:{host:'old'}},F=[{s:'rig',f:[['host']]}];
const $=()=>({value,parentElement:{style:{display:''}}});
const collectModeMap=()=>{},collectAnt=()=>{},toast=()=>{},loadForms=async()=>{};
const showPage=p=>calls.push('page '+p),eng=async a=>calls.push('engine '+a);
const API={save_values:async()=>{if(fail)throw new Error('disk');calls.push('save');return {msg:''};}};
%s
(async()=>{const out={};
for(const [name,v,restart,f] of [['restart','new',true,false],['unchanged','old',true,false],
    ['save','new',undefined,false],['failed','new',true,true]]){
  calls=[];value=v;fail=f;try{await saveForms(restart);}catch(e){}out[name]=calls;}
console.log(JSON.stringify(out));})();
"""


class SaveRestartTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_page_after_save(self):
        for p in PAGES:
            with self.subTest(page=str(p.relative_to(ROOT))):
                html = p.read_text(encoding="utf-8-sig")
                js = html[html.index("async function saveForms("):html.index("function toggleRaw(")]
                out = json.loads(subprocess.run(["node", "-e", HARNESS % js], check=True,
                                                capture_output=True, text=True).stdout)
                self.assertEqual(out, {
                    "restart": ["save", "page dash", "engine restart"],
                    "unchanged": ["page dash", "engine restart"],
                    "save": ["save"],
                    "failed": []})


if __name__ == "__main__":
    unittest.main()
