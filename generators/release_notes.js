// RRXP_communicator_1.2.0_Release_Notes.docx (English)
// node release_notes.js [version] [date] [output.docx]
const fs = require('fs');
const { Document, Packer, Paragraph, TextRun, PageBreak } = require('docx');
const L = require('./lib');
const VER = process.argv[2] || "1.2.0";
const DATE = process.argv[3] || "10 October 2026";
const OUT = process.argv[4] || `RRXP_communicator_${VER}_Release_Notes.docx`;
const c = [];

c.push(new Paragraph({ style: "Title", children: [new TextRun(`RRXP communicator ${VER}`)] }));
c.push(new Paragraph({ spacing: { after: 180 }, children: [new TextRun({ text: "Release notes", size: 30, color: "404040" })] }));
c.push(L.p(`**Release date:** ${DATE}   **Platform:** Windows 10/11, 64-bit`));
c.push(...L.note("In short", "Release 1.2.0 is the major integration release for IC-7300 MK2 LAN control, a KiwiSDR/Web-888 CW feedback fix, and N1MM+ RadioInfo communication over UDP port 12060. Code, GUI, configuration, tests, documentation and packaging use the same 1.2.0 version."));
c.push(new Paragraph({ children: [new PageBreak()] }));

c.push(L.h1("1. Release highlights"));
c.push(...L.table(["Feature", "Summary"], [
  ["IC-7300 MK2 LAN", "Integrated Icom LAN session transport and CI-V control; no separate `icomtcp.py` runtime file."],
  ["KiwiSDR CW sync", "Suppresses the exact recent legacy 500 Hz/configured-pitch browser echo when CW offset is disabled."],
  ["N1MM+", "Receives RadioInfo XML on UDP 12060 and can synchronize frequency, mode, radio focus, split and TX frequency."],
  ["Security", "Localhost defaults, sender-IP allowlist, password redaction and sanitized share packaging."],
  ["Release engineering", "Updated documentation, generators, regression suite, build metadata and package validation."],
], [2400, 6626]));

c.push(L.h1("2. IC-7300 MK2 LAN control"));
c.push(L.p("The former standalone Icom LAN transport is integrated into `rrxp_communicator.py` as `IcomIPInterface` and `IcomTcpBackend`. The public backend name stays `icomtcp` for compatibility. The actual control session uses UDP framing around normal CI-V packets."));
c.push(...L.bullets([
  "Login with 16-byte username/password fields and a four-byte session token.",
  "Mandatory keepalive, configurable timeout and local interface.",
  "Frequency/mode polling and writes; DATA on/off support.",
  "Second-VFO read/write using CI-V command 0x25 where supported.",
  "Clean socket shutdown and startup failure reporting.",
]));
c.push(...L.code([
  "[rig]", "backend = icomtcp", "icomtcp_host = 192.0.2.10", "icomtcp_port = 50001",
  "icomtcp_user = <radio-user>", "icomtcp_password = <radio-password>",
  "icomtcp_timeout = 3.0", "icomtcp_heartbeat = 0.5", "icomtcp_local_ip =",
  "civ_address = 0x94", "civ_controller = 0xE0", "civ_cmd25 = yes",
]));
c.push(...L.note("Transport naming", "`icomtcp` is the historical configuration name. The supplied IC-7300 MK2 session envelope is UDP-based; do not create a TCP firewall rule for port 50001 unless the radio documentation separately requires it."));

c.push(L.h1("3. KiwiSDR CW synchronization fix"));
c.push(L.p("With `[sdr] cw_offset = no`, `/freq` reports the carrier. Some browser clients immediately echoed a CW display frequency displaced by 500 Hz or the configured pitch, causing RRXP to retune the rig repeatedly."));
c.push(...L.table(["Case", "Result in 1.2.0"], [
  ["Recent exact 500 Hz echo from the same client", "Ignored."],
  ["Recent exact configured-pitch echo", "Ignored."],
  ["Real tune, non-CW request or expired echo window", "Accepted."],
  ["CW offset enabled", "Existing conversion is unchanged."],
], [4200, 4826]));
c.push(L.p("The `/config` response now distinguishes the frequency reference (`carrier` or `cw_tone`) and reports the master CW-offset setting."));

c.push(L.h1("4. N1MM+ RadioInfo on UDP 12060"));
c.push(L.p("RRXP listens for N1MM Logger+ `RadioInfo` XML on the recommended UDP port 12060. Only RadioInfo is consumed; contact, score, lookup and spot packets are ignored."));
c.push(...L.bullets([
  "Converts N1MM integer frequency fields from 10-Hz units to Hz.",
  "Maps CW/CW-R, USB/LSB, RTTY/FSK and common digital modes to RRXP modes.",
  "Selects N1MM radio 1/2 or follows `FocusRadioNr` with `radio_nr = 0`.",
  "Tracks `IsSplit` and `TXFreq`; in SO2V, TXFreq is trusted only when `RadioNr` matches `ActiveRadioNr`.",
  "Optional `IsTransmitting` tracking is off by default because N1MM does not detect externally initiated PTT/CW.",
  "Accepts UTF-8 or BOM-marked UTF-16 XML and rejects malformed/non-RadioInfo packets.",
]));
c.push(...L.code([
  "[n1mm]", "enabled = yes", "host = 127.0.0.1", "port = 12060", "radio_nr = 0",
  "control_frequency = yes", "control_mode = yes", "track_split = yes", "track_tx = no",
  "allowed_senders = 127.0.0.1", "log_packets = no",
]));
c.push(L.h2("4.1 N1MM+ setup"));
c.push(...L.steps([
  "Open Config > Configure Ports > Broadcast Data.",
  "Enable Radio messages.",
  "Set the destination to `127.0.0.1:12060` when both programs run on one PC.",
  "Restart RRXP and confirm the N1MM+ UDP startup line and dashboard service status.",
]));
c.push(...L.note("Remote N1MM PC", "Set RRXP `host = 0.0.0.0`, list the N1MM PC's exact IP in `allowed_senders`, and restrict the Windows Firewall rule to UDP 12060 from that source. Never expose the listener to the internet."));

c.push(L.h1("5. Configuration and GUI"));
c.push(...L.table(["Area", "Changes"], [
  ["INI", "New Icom LAN fields and a complete `[n1mm]` section in configured, example and sanitized default INIs."],
  ["CLI", "`--n1mm`, host/port/radio, frequency/mode, split/TX, sender allowlist and packet logging switches."],
  ["GUI Settings", "IC-7300 MK2 LAN credentials/CI-V fields and N1MM+ RadioInfo controls."],
  ["Dashboard", "N1MM+ UDP service and port shown with live enabled status."],
  ["Diagnostics", "UDP service listed separately; TCP busy checks no longer incorrectly probe port 12060."],
], [2600, 6426]));

c.push(L.h1("6. Compatibility and upgrade"));
c.push(...L.bullets([
  "Existing rig backends, HTTP endpoints, WebSocket, rigctld and DX-cluster behavior remain compatible.",
  "N1MM is disabled in the share-safe default and enabled only in the configured complete package.",
  "Existing 1.1.21 INIs remain usable; add `[n1mm]` when needed and add IC-7300 MK2 keys only for `backend = icomtcp`.",
  "The 1.1.21 FTDX-9000 OmniRig split fix remains supported and is historical, not the current release version.",
  "Run both installers, update the browser script, then verify version 1.2.0 in the GUI/log.",
]));

c.push(L.h1("7. Verification"));
c.push(...L.table(["Check", "Result"], [
  ["Python compilation", "All source files compile."],
  ["Regression suite", "17 tests: Icom LAN framing/login/read/write, CW feedback behavior, N1MM XML/filter/SO2V/real UDP."],
  ["GUI JavaScript", "Settings and service-status script parses successfully."],
  ["Packaging", "Complete and share-safe archives pass ZIP and SHA-256 manifest checks."],
  ["Hardware note", "Automated tests use simulated endpoints; perform a first-run validation on the actual IC-7300 MK2 and N1MM station."],
], [2800, 6226]));

c.push(L.h1("8. Known limitations"));
c.push(...L.bullets([
  "Icom LAN audio is not handled by the CAT backend; use the SDR/browser audio path.",
  "N1MM input is RadioInfo only and is one-way from N1MM to RRXP. It does not send QSY commands back to N1MM.",
  "`IsTransmitting` represents N1MM-initiated transmissions only.",
  "Mode names outside the built-in map are logged once and ignored while frequency can still be applied.",
  "Windows EXEs must be built on Windows; this source/documentation release does not contain newly built EXEs from the Linux environment.",
]));

c.push(L.h1("9. Documentation delivered"));
c.push(...L.table(["File", "Status"], [
  ["RRXP Communicator what is.docx", "Dutch overview updated to 1.2.0."],
  ["RRXP_communicator_Installation_Guide.docx", "English guide updated for Icom LAN, CW fix and N1MM+."],
  [`RRXP_communicator_${VER}_Release_Notes.docx`, "These release notes."],
  ["whatis.js / guide.js", "Generators default to 1.2.0 and reproduce the updated documents."],
  ["release_notes.js / lib.js", "Release-note generator and shared styling."],
], [3900, 5126]));

const doc = new Document({
  creator: "RRXP", title: `RRXP communicator ${VER} - Release notes`,
  description: "Release notes for RRXP communicator 1.2.0",
  styles: L.styles, numbering: L.numbering,
  sections: [{ properties: { page: L.page }, ...L.headerFooter(`RRXP communicator ${VER} | Release notes`), children: c }],
});
Packer.toBuffer(doc).then(b => fs.writeFileSync(OUT, b));
