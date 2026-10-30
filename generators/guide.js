// RRXP_communicator_Installation_Guide.docx (English)
// node guide.js [version] [date] [output.docx]
const fs = require('fs');
const { Document, Packer, Paragraph, TextRun, PageBreak } = require('docx');
const L = require('./lib');
const VER = process.argv[2] || "1.2.0";
const DATE = process.argv[3] || "10 October 2026";
const OUT = process.argv[4] || "RRXP_communicator_Installation_Guide.docx";
const c = [];

c.push(new Paragraph({ style: "Title", children: [new TextRun("RRXP communicator")] }));
c.push(new Paragraph({ spacing: { after: 180 }, children: [new TextRun({ text: "Installation and configuration guide", size: 30, color: "404040" })] }));
c.push(...L.note(`Major release ${VER}`, `Updated ${DATE}. Includes IC-7300 MK2 LAN control, the KiwiSDR CW synchronization fix and N1MM+ RadioInfo over UDP port 12060.`));
c.push(L.p("**Platform:** Windows 10/11, 64-bit. Prebuilt Windows executables require no Python; source builds require Python 3.11 or newer."));
c.push(new Paragraph({ children: [new PageBreak()] }));

c.push(L.h1("Contents"));
c.push(...L.table(["Section", "Topic"], [
  ["1", "Purpose and architecture"], ["2", "What's new in 1.2.0"],
  ["3", "Installation and upgrade"], ["4", "Rig backends"],
  ["5", "IC-7300 MK2 LAN configuration"], ["6", "KiwiSDR CW synchronization fix"],
  ["7", "N1MM+ RadioInfo UDP 12060"], ["8", "TMate2, web receivers and client programs"],
  ["9", "Verification and troubleshooting"], ["10", "Build, packaging and security"],
], [1300, 7726]));

c.push(L.h1("1. Purpose and architecture"));
c.push(L.p("RRXP communicator owns one connection to the transceiver and publishes a shared frequency/mode/VFO state to its controllers and client applications. This avoids COM-port conflicts and gives the GUI, TMate2, SDR pages, rigctl clients and N1MM+ one consistent view of the radio."));
c.push(...L.table(["Component", "Interface and role"], [
  ["Transceiver", "OmniRig, HRD-IP, HRD virtual COM, Hamlib rigctld, direct Kenwood/Yaesu/Icom serial CAT, or IC-7300 MK2 LAN (`icomtcp`)."],
  ["GUI and browser", "Dashboard, both VFOs, audio routing, bookmarks, receivers, map, settings, logs and diagnostics."],
  ["SDR pages", "WebSDR, KiwiSDR, Web-888, OpenWebRX and UberSDR through the built-in browser or Tampermonkey script."],
  ["Client programs", "WSJT-X/JTDX/fldigi over rigctld 4532; RRXP Receiver over WebSocket 4531; N1MM+ RadioInfo over UDP 12060."],
  ["DX information", "DX-cluster client and SSE spot stream."],
], [2600, 6426]));

c.push(L.h2("1.1 Network ports"));
c.push(...L.table(["Port", "Protocol", "Direction / service", "Default exposure"], [
  ["4531", "TCP", "WebSocket rigctl and HTTP SSE `/spots`", "127.0.0.1"],
  ["4532", "TCP", "RRXP rigctld server", "127.0.0.1"],
  ["8765", "TCP", "Browser-script API and `/install`", "127.0.0.1"],
  ["12060", "UDP", "N1MM+ RadioInfo input", "127.0.0.1"],
  ["50001", "UDP", "Icom LAN control in the supplied IC-7300 MK2 setup", "Outgoing"],
  ["7809", "TCP", "HRD-IP backend", "Outgoing"],
  ["7373", "TCP", "DX cluster", "Outgoing"],
], [1100, 1250, 4100, 2576]));

c.push(L.h1("2. What's new in release 1.2.0"));
c.push(...L.table(["Area", "Release 1.2.0"], [
  ["Icom LAN", "The supplied `icomtcp.py` transport is integrated into `rrxp_communicator.py`; no separate runtime module is required."],
  ["IC-7300 MK2", "LAN login/session token, heartbeat, CI-V polling/writes, mode control and command 0x25 for the second VFO."],
  ["CW synchronization", "A recent KiwiSDR/Web-888 CW echo at the legacy 500 Hz or configured-pitch displacement is ignored when CW offset is disabled."],
  ["N1MM+", "RadioInfo XML input on UDP 12060 with 10-Hz frequency conversion, mode mapping, radio focus selection and split handling."],
  ["Configuration", "New Icom LAN and `[n1mm]` settings in the INI and GUI, with password redaction and sender-IP filtering."],
  ["Release engineering", "Version metadata, documentation, tests, build scripts and share/full packages aligned on 1.2.0."],
], [2300, 6726]));
c.push(...L.note("Historical references", "Version 1.1.21 is still mentioned only where it identifies the earlier OmniRig/FTDX-9000 split and debug-logging improvement. It no longer describes the current release."));

c.push(L.h1("3. Installation and upgrade"));
c.push(L.h2("3.1 Install a packaged release"));
c.push(...L.steps([
  `Extract \`RRXP_communicator_${VER}_N1MM_share_safe.zip\` or the complete-source archive. Do not run programs directly from the zip.`,
  "Run `install.bat`. By default it installs under `%LOCALAPPDATA%\\RRXP_communicator` and creates shortcuts.",
  "Run `install_gui.bat` to install the GUI executable and its shortcuts.",
  "Start **RRXP communicator GUI**, open **Settings**, select the rig backend and configure optional services.",
  "Click **Save & restart engine** and review the Log page.",
]));
c.push(...L.note("Existing configuration", "An existing `rrxp_communicator.ini` is not overwritten. New defaults are written to `.new`; merge new sections such as `[n1mm]` into an older installation manually or through the GUI."));

c.push(L.h2("3.2 Upgrade from 1.1.21"));
c.push(...L.bullets([
  "Stop the GUI, console engine, OmniRig/HRD utilities that own the radio, and obsolete wsrigctld/rigctld processes on RRXP's ports.",
  "Install release 1.2.0; keep the existing INI and add the new Icom LAN or N1MM settings as required.",
  "If you use the FTDX-9000 OmniRig split fix, retain `FTDX-9000V2.ini` in OmniRig's `Rigs` folder.",
  "Update the browser script through `http://127.0.0.1:8765/install` and disable competing legacy synchronization scripts.",
  "Confirm **1.2.0** in the GUI title/status and first engine log line.",
]));

c.push(L.h1("4. Rig backends"));
c.push(...L.table(["Backend", "Use when", "Key settings"], [
  ["omnirig", "OmniRig owns the COM port", "`omnirig_rig`, `omnirig_tx_vfo`"],
  ["hrdip", "HRD Rig Control is running", "`hrdip_addr`, mode dropdown, VFO B, split button"],
  ["hrd", "HRD virtual Kenwood COM", "COM port, 57600, 2 stop bits; mode read-only"],
  ["rigctld", "External Hamlib controls the rig", "Use 4533, not RRXP server 4532"],
  ["kenwood / yaesu / icom", "Direct USB/serial CAT", "COM port, baud, stop bits; CI-V address for Icom"],
  ["icomtcp", "IC-7300 MK2 or compatible Icom LAN control", "Host/port/user/password, CI-V address/controller"],
], [1700, 3500, 3826]));

c.push(L.h2("4.1 OmniRig and the 1.1.21 split fix"));
c.push(L.p("Release 1.1.21 added the `FTDX-9000V2.ini` status command that reads `FT;` independently. That historical fix remains compatible with 1.2.0. With debug logging, RRXP shows changes in FreqA/FreqB/Freq, Mode, Split, Vfo and Tx."));
c.push(...L.code(["[rig]", "backend = omnirig", "omnirig_rig = 1", "omnirig_tx_vfo = auto"]));

c.push(L.h2("4.2 HRD-IP"));
c.push(...L.code(["[rig]", "backend = hrdip", "hrdip_addr = 127.0.0.1:7809", "hrdip_timeout = 2.0", "hrdip_mode_dropdown = auto", "hrdip_mode_write = yes", "hrdip_vfo_b = yes", "hrdip_split_button = auto"]));

c.push(L.h1("5. IC-7300 MK2 LAN configuration"));
c.push(L.p("The backend is named `icomtcp` for configuration compatibility. The supplied implementation actually uses a UDP session envelope around normal CI-V frames. It controls CAT only; audio remains on the SDR/browser audio path."));
c.push(L.h2("5.1 Radio and network preparation"));
c.push(...L.steps([
  "Connect the PC and radio to the same trusted LAN and assign or reserve a stable radio IP address.",
  "Enable the radio's network remote-control service and create a dedicated radio user/password.",
  "Confirm the control port (the supplied configuration uses 50001) and the radio's CI-V address.",
  "Keep the service on a trusted LAN; do not expose the radio control port to the internet.",
]));
c.push(L.h2("5.2 RRXP configuration"));
c.push(...L.code([
  "[rig]", "backend = icomtcp", "icomtcp_host = 192.0.2.10", "icomtcp_port = 50001",
  "icomtcp_user = <radio-user>", "icomtcp_password = <radio-password>",
  "icomtcp_timeout = 3.0", "icomtcp_heartbeat = 0.5", "icomtcp_local_ip =",
  "civ_address = 0x94", "civ_controller = 0xE0", "civ_cmd25 = yes",
]));
c.push(...L.table(["Key", "Meaning"], [
  ["icomtcp_host / port", "Radio address and network control port."],
  ["icomtcp_user / password", "LAN credentials. Each is limited to 16 UTF-8 bytes by the supplied login frame."],
  ["icomtcp_timeout", "Login/read timeout. Increase only for a slow or routed LAN."],
  ["icomtcp_heartbeat", "Session keepalive interval; default 0.5 seconds."],
  ["icomtcp_local_ip", "Optional local interface to bind; empty lets Windows choose."],
  ["civ_address / controller", "Radio and controller addresses. IC-7300 commonly uses 0x94 and 0xE0."],
  ["civ_cmd25", "Use CI-V command 0x25 for the other VFO on supported radios."],
], [2900, 6126]));
c.push(...L.note("Credentials", "`--show-config` and command-line override logging replace non-empty password values with `***`. Do not include the real password in support logs or share packages."));

c.push(L.h2("5.3 Verification"));
c.push(...L.bullets([
  "Log: `icomtcp: authenticated to <host>:50001`.",
  "Log: `[startup] icomtcp OK: ... kHz, mode ...`.",
  "Tune the active VFO and the second VFO; confirm the radio and dashboard follow.",
  "Change mode between USB, LSB, CW and DATA; confirm mode mapping and DATA on/off commands.",
]));

c.push(L.h1("6. KiwiSDR CW synchronization fix"));
c.push(L.p("When CW offset is disabled, RRXP reports the true carrier to the browser. Some older KiwiSDR/Web-888 code immediately posted the displayed passband centre back at carrier minus 500 Hz (or the configured sidetone pitch). Accepting that value retuned the rig and caused a loop."));
c.push(...L.code(["[sdr]", "cw_pitch = 650", "cw_offset = no"]));
c.push(...L.table(["Input", "1.2.0 behaviour"], [
  ["Recent same-client CW echo at +/-500 Hz", "Ignored as legacy browser feedback."],
  ["Recent same-client CW echo at configured pitch", "Ignored as legacy browser feedback."],
  ["Real tune, expired request, non-CW request", "Processed normally."],
  ["`cw_offset = yes`", "Existing tone-frequency conversion remains active."],
], [3600, 5426]));
c.push(...L.bullets([
  "Use the current browser script and disable older KiwiSDR/OmniRig sync scripts.",
  "Use `/config`: `frequency_reference` is `carrier` when offset is disabled and `cw_tone` when enabled.",
  "If CW and CW-R are swapped by the rig definition, correct both directions under Settings > Mode mapping.",
]));

c.push(L.h1("7. N1MM+ RadioInfo UDP 12060"));
c.push(L.p("N1MM Logger+ sends RadioInfo XML at least every ten seconds and when radio frequency or mode changes. N1MM frequency fields are integers in units of 10 Hz; RRXP converts them before using the normal rig-write queue."));
c.push(L.h2("7.1 Configure N1MM+"));
c.push(...L.steps([
  "In N1MM+, open **Config > Configure Ports > Broadcast Data**.",
  "Enable **Radio** messages.",
  "For the same PC, set the destination to `127.0.0.1:12060`.",
  "For another PC on the LAN, send to the RRXP PC address and apply the security settings in 7.4.",
]));
c.push(L.h2("7.2 Configure RRXP"));
c.push(...L.code([
  "[n1mm]", "enabled = yes", "host = 127.0.0.1", "port = 12060", "radio_nr = 0",
  "control_frequency = yes", "control_mode = yes", "track_split = yes", "track_tx = no",
  "allowed_senders = 127.0.0.1", "log_packets = no",
]));
c.push(...L.table(["Setting", "Effect"], [
  ["radio_nr = 0", "Follow N1MM's receive/keyboard focus (FocusRadioNr)."],
  ["radio_nr = 1 or 2", "Use a fixed N1MM RadioInfo source."],
  ["control_frequency", "Queue N1MM receive frequency through RRXP's active-VFO writer."],
  ["control_mode", "Map N1MM CW/USB/LSB/RTTY/FSK/digital modes and write the rig when permitted."],
  ["track_split", "Use IsSplit and reliable TXFreq from the ActiveRadioNr packet for the other VFO and TX marker."],
  ["track_tx", "Use IsTransmitting. Off by default because N1MM does not see external mic PTT/CW paddle TX."],
  ["allowed_senders", "Space-separated IP allowlist; blank accepts any sender."],
  ["log_packets", "Log every accepted RadioInfo packet instead of state changes only."],
], [2700, 6326]));

c.push(L.h2("7.3 SO2V/SO2R behaviour"));
c.push(L.p("With `radio_nr = 0`, receive frequency and mode follow `FocusRadioNr`. In SO2V, RRXP uses `TXFreq` only from a packet whose `RadioNr` equals `ActiveRadioNr`, because N1MM's inactive packet may report a misleading transmit frequency. Split TXFreq updates the secondary VFO display and TX-VFO marker."));

c.push(L.h2("7.4 Security and remote PC setup"));
c.push(...L.note("Local default", "`host = 127.0.0.1` and `allowed_senders = 127.0.0.1` accept only N1MM+ on the same PC. This is the recommended setup."));
c.push(...L.steps([
  "For a separate N1MM PC, set `host = 0.0.0.0`.",
  "Set `allowed_senders` to that PC's exact IP address (or multiple explicit addresses separated by spaces).",
  "Allow inbound UDP 12060 only from the trusted LAN/source IP in Windows Firewall.",
  "Never forward UDP 12060 from an internet router to RRXP.",
]));
c.push(L.h2("7.5 Verification"));
c.push(...L.bullets([
  "Log: `N1MM+ RadioInfo UDP on 127.0.0.1:12060`.",
  "Dashboard Services shows N1MM+ RadioInfo UDP as up.",
  "Changing band/mode in N1MM changes RRXP and, when controls are enabled, the rig.",
  "With `log_packets = yes`, accepted packets show radio number, frequency, mode, split and TX state.",
  "ContactInfo, score and spot datagrams are ignored; only RadioInfo is consumed.",
]));

c.push(L.h1("8. TMate2, web receivers and client programs"));
c.push(L.h2("8.1 TMate2"));
c.push(...L.table(["Control", "Action"], [
  ["Main dial", "Tune the active VFO using the selected step."], ["F1-F4", "LSB, USB, CW, DATA-U."],
  ["F5/F6", "Change step."], ["E1", "Tune the other VFO where supported."], ["E2", "Adjust CW pitch."],
], [2600, 6426]));
c.push(L.h2("8.2 SDR browser script"));
c.push(...L.steps([
  "Start RRXP and open `http://127.0.0.1:8765/install` in the browser that has Tampermonkey.",
  "Install/update the RRXP script and disable competing legacy sync scripts.",
  "Allow localhost/local-network access when the browser requests it.",
]));
c.push(L.h2("8.3 WSJT-X, JTDX and fldigi"));
c.push(...L.table(["Program", "Configuration"], [
  ["WSJT-X / JTDX", "Rig: Hamlib NET rigctl; Network Server: 127.0.0.1:4532."],
  ["fldigi", "Hamlib NET rigctl at 127.0.0.1:4532."],
], [2600, 6426]));

c.push(L.h1("9. Verification and troubleshooting"));
c.push(L.h2("9.1 Command-line checks"));
c.push(...L.code(["rrxp_communicator.exe --version", "rrxp_communicator.exe --show-config", "rrxp_communicator.exe --help", "rrxp_communicator.exe --debug"]));
c.push(L.h2("9.2 Common issues"));
c.push(...L.table(["Problem", "Resolution"], [
  ["IC-7300 MK2 login timeout", "Check IP, UDP 50001, radio remote service, credentials, routing and firewall."],
  ["Icom login works, no frequency", "Check CI-V radio/controller address and whether command 0x25 is supported."],
  ["KiwiSDR shifts 500 Hz repeatedly", "Set `cw_offset = no`, update the script, remove duplicate sync scripts, confirm 1.2.0."],
  ["N1MM service not in the log", "Enable `[n1mm]`, restart the engine, verify host/port and no startup bind error."],
  ["N1MM packets refused", "Add the sender IP to `allowed_senders`; do not use a hostname."],
  ["N1MM wrong radio", "Use `radio_nr = 0` for focus, or select 1/2 explicitly."],
  ["N1MM TX state misses hand PTT", "Expected; keep `track_tx = no` unless only N1MM-initiated TX matters."],
  ["Port 4531/4532 busy", "Close obsolete wsrigctld/rigctld or move the external Hamlib backend to 4533."],
  ["Which version is running?", "GUI status, first log line, `--version`, or EXE Properties > Details."],
], [3300, 5726]));

c.push(L.h1("10. Build, packaging and security"));
c.push(L.h2("10.1 Source build"));
c.push(...L.steps([
  "Install 64-bit Python 3.11-3.13 from python.org.",
  "Run `build_windows.bat`, then `build_gui.bat`.",
  "Run `make_release.bat` for a complete package or `make_share.bat -Source` for a sanitized share package with source.",
]));
c.push(L.p("`rrxp_version.py` is the single source of the product version. Build and PyInstaller files derive executable and archive versions from it. Packaging checks require the integrated Icom LAN backend, N1MM UDP service, port 12060 configuration, current release notes and passing regressions."));
c.push(L.h2("10.2 Security checklist"));
c.push(...L.bullets([
  "Keep HTTP, rigctld, WebSocket and N1MM listeners on localhost unless LAN access is deliberately required.",
  "For LAN N1MM, use an exact `allowed_senders` list and a restricted firewall rule.",
  "Do not share Icom LAN credentials, `[browser_auth]`, callsigns or audio-device names.",
  "PTT is refused by rigctld unless `[rigctld] allow_ptt = yes`.",
  "Use the share-safe package for distribution; inspect `SHA256SUMS.txt` after extraction.",
]));

c.push(L.h2("10.3 Support information"));
c.push(L.p("Include: version, sanitized INI, debug log, radio model/backend, CI-V address where relevant, whether N1MM runs locally or remotely, and a concise reproduction sequence. Never include the radio or website password."));

const doc = new Document({
  creator: "RRXP", title: `RRXP communicator ${VER} - Installation and configuration guide`,
  description: "Installation and configuration guide for RRXP communicator",
  styles: L.styles, numbering: L.numbering,
  sections: [{ properties: { page: L.page }, ...L.headerFooter(`RRXP communicator ${VER} | Installation and configuration guide`), children: c }],
});
Packer.toBuffer(doc).then(b => fs.writeFileSync(OUT, b));
