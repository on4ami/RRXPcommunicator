// RRXP_communicator_1.2.3_Release_Notes.docx (English)
// node release_notes.js [version] [date] [output.docx]
const fs = require('fs');
const { Document, Packer, Paragraph, TextRun, PageBreak } = require('docx');
const L = require('./lib');
const VER = process.argv[2] || "1.2.3";
const DATE = process.argv[3] || "16 October 2026";
const OUT = process.argv[4] || `RRXP_communicator_${VER}_Release_Notes.docx`;
const c = [];

c.push(new Paragraph({ style: "Title", children: [new TextRun(`RRXP communicator ${VER}`)] }));
c.push(new Paragraph({ spacing: { after: 180 }, children: [new TextRun({ text: "Release notes", size: 30, color: "404040" })] }));
c.push(L.p(`**Release date:** ${DATE}   **Platform:** Windows 10/11, 64-bit`));
c.push(...L.note("In short", "Release 1.2.3 scales the CAT web frontend to at least 25 simultaneous users. The enforced minimum is 25, the default capacity is 32, the supported maximum is 256, and the TCP backlog is 128 for reconnect bursts. A central ws/wss endpoint can now be configured by the frontend."));
c.push(new Paragraph({ children: [new PageBreak()] }));

c.push(L.h1("1. Release highlights"));
c.push(...L.table(["Area", "Release 1.2.3"], [
  ["Guaranteed capacity", "At least 25 simultaneous CAT WebSocket users; 32 slots by default."],
  ["Burst resilience", "TCP listen backlog increased from 5 to 128 so a group of browsers can reconnect together."],
  ["Central deployment", "CAT bind address in the GUI and configurable `ws://` / `wss://` frontend endpoint."],
  ["Diagnostics", "`/cat/status` includes active/configured clients, minimum 25, backlog 128 and occupied slots."],
  ["Load validation", "32-client connection burst and 500 frequency/mode poll cycles across 25 concurrent users."],
], [2400, 6626]));

c.push(L.h1("2. Capacity model"));
c.push(L.p("Each browser page owns one `cat_worker.js` worker and one CAT WebSocket slot. Connections keep independent request queues but share one authoritative rig frequency, mode and VFO state."));
c.push(...L.code([
  "[wsrigctl]", "enabled = yes", "host = 0.0.0.0", "port = 4531",
  "max_clients = 32", "allowed_origins = https://receiver.example", "log_traffic = no",
]));
c.push(...L.table(["Item", "Value / behaviour"], [
  ["Minimum", "25 simultaneous CAT users. Lower configured values are raised to 25."],
  ["Default", "32 simultaneous CAT users, leaving seven slots above the requirement."],
  ["Maximum", "256. Higher configured values are limited to 256."],
  ["Backlog", "128 pending TCP connects during a connection/reconnection burst."],
  ["At capacity", "The next upgrade receives HTTP 503 and `Retry-After: 2`; the supplied worker retries."],
  ["DX spots", "SSE clients on `/spots` do not consume CAT slots."],
], [2450, 6576]));
c.push(...L.note("Shared-rig semantics", "All users control the same rig. Reads scale independently; concurrent writes use last accepted command wins. Release 1.2.3 does not create an independent radio per user."));

c.push(L.h1("3. Central web frontend configuration"));
c.push(L.p("The local endpoint remains `ws://127.0.0.1:4531/proxy`. For users on other PCs, the page can target a central RRXP instance without editing `cat_worker.js`."));
c.push(...L.table(["Frontend source", "Example"], [
  ["Global", "`window.RRXP_CAT_WS_URL = 'wss://rrxp.example/proxy'` before `rrx.js` starts."],
  ["Query parameter", "`https://receiver.example/?catws=wss://rrxp.example/proxy`."],
  ["Local storage", "Key `rrxp_cat_ws_url` with a complete ws/wss URL."],
  ["Fallback", "`ws://127.0.0.1:4531/proxy`."],
], [2500, 6526]));
c.push(...L.bullets([
  "Set `[wsrigctl] host = 0.0.0.0` or a specific LAN address only for a deliberate multi-user deployment.",
  "Set `allowed_origins` to the exact scheme/host/port of the web frontend.",
  "An HTTPS page requires WSS; terminate TLS and authentication at a reverse proxy.",
  "Restrict TCP 4531 to the trusted LAN or proxy. Never publish the raw listener directly to the internet.",
]));
c.push(...L.note("Authentication", "Origin filtering protects browser use but is not user authentication. Use an authenticated reverse proxy when users are not all on a trusted LAN."));

c.push(L.h1("4. Engine and GUI changes"));
c.push(...L.table(["File / area", "Change"], [
  ["rrxp_communicator.py", "Capacity constants 25/32/256, normalization, backlog 128 and expanded status JSON."],
  ["rrxp_gui.html", "Bind address and Maximum CAT users fields, with the 25-256 range shown."],
  ["rrx.js", "Central endpoint resolution from global, `catws` query parameter or local storage."],
  ["cat_worker.js", "Retains resilient reconnect and independent queue behavior for 25+ users."],
  ["CLI", "`--ws-max-clients` now documents minimum 25, default 32 and maximum 256."],
], [2700, 6326]));

c.push(L.h1("5. Upgrade from 1.2.2"));
c.push(...L.steps([
  "Stop the GUI/engine and replace the 1.2.2 source, GUI and frontend files with 1.2.3.",
  "Keep the existing INI. Set `[wsrigctl] max_clients = 32`; a value below 25 is automatically raised.",
  "For central users, set the bind address, exact Origin, firewall and frontend `catws` URL.",
  "Restart and confirm release 1.2.3 in the first log line.",
  "Open `/cat/status` and confirm `minimum_supported_clients: 25`, `max_clients: 32` and `listen_backlog: 128`.",
]));

c.push(L.h1("6. Verification"));
c.push(...L.table(["Check", "Verified result"], [
  ["Burst connect", "32 WebSocket clients connected concurrently and negotiated `rrxp-cat-v1`."],
  ["25-user load", "25 clients completed 20 batched frequency/mode polls each: 500 cycles total."],
  ["Cross-client state", "Frequency and mode writes from one connection were visible to other connections."],
  ["Overflow", "The 33rd simultaneous client received HTTP 503 and `Retry-After: 2`."],
  ["Restrictions", "Wrong path 404, wrong Origin 403 and unmasked frame rejection remain covered."],
  ["Suite", "4 CAT regression/load tests passed on 16 October 2026."],
], [2800, 6226]));

c.push(L.h1("7. Compatibility and limitations"));
c.push(...L.bullets([
  "The `/proxy` WebSocket protocol, `rrxp-cat-v1`, rigctl command format and `/spots` behavior are unchanged from 1.2.2.",
  "Radio backends, N1MM+, TMate2, browser HTTP API and rigctld remain compatible.",
  "The automated load test uses local loopback and simulated shared state; validate the intended network, reverse proxy and hardware before production use.",
  "No new Windows EXE was built in this Linux environment; use the normal Windows build workflow.",
]));

const doc = new Document({
  creator: "RRXP", title: `RRXP communicator ${VER} - Release notes`,
  description: "Release notes for RRXP communicator 1.2.3",
  styles: L.styles, numbering: L.numbering,
  sections: [{ properties: { page: L.page }, ...L.headerFooter(`RRXP communicator ${VER} | Release notes`), children: c }],
});
Packer.toBuffer(doc).then(b => fs.writeFileSync(OUT, b));
