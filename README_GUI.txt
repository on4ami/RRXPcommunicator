RRXP communicator GUI 1.4.41  (rrxp_gui.exe)
============================================
Control panel with built-in web browser for RRXP communicator 1.4.41.
rrxp_gui.exe contains the complete engine: rrxp_communicator.exe is not
needed to use the GUI (it stays available for console use).
Do not run both at the same time: they use the same ports.

Requirements: Windows 10/11 (Edge WebView2 runtime is built in).
The Map page and the public receiver lists need internet access.

PAGES
  Dashboard  Start / Stop / Restart the engine, audio output (sound card),
             live frequency + mode, mode/band/VFO buttons, tune by kHz,
             service status, quick-open bookmarks
  DX spots   Live DX-cluster spots (see below). The navigation button shows
             the number of new spots.
  Receivers  WebSDR, KiwiSDR, Web-888, OpenWebRX, UberSDR and other
             receivers, grouped by type and sorted by location
  Map        Zoomable world map with all receivers as coloured pins
  Settings   Audio output, external browser, website logins, rig backend,
             TMate2, Icom RC-28, CW pitch, DX cluster, servers, public receiver list
             addresses; raw INI editor
  Browser    Bookmarks and "open any address" in the built-in browser
  Log        Live engine log, filter, follow, copy, save to file
  Tools      Port check, /spots test, effective settings, COM ports, docs,
             folders (program, INI, map tile cache)

OPSLOG (new in 1.4.32)
For a station where the logger OpsLog holds the radio. The communicator needs
no COM port or OmniRig: it reads and tunes the rig through OpsLog.
  1. OpsLog: Settings > CAT > Share CAT, protocol "Hamlib NET rigctl",
     sharing port 4534 (4532 and 4533 are used by RRXP itself).
  2. RRXP: Settings > Rig connection > Backend = opslog, Save & restart engine.
Frequency, mode and split go both ways; the transmit state is followed. The
Dashboard shows "OpsLog  CAT 4534, two-way".
Optional, receive only: OpsLog > Connections > Outbound > Add, service type
"N1MM RadioInfo (freq + mode)", 127.0.0.1, port 12060. It is used while the CAT
link is not there; requests to tune are then ignored and the log says so.
OpsLog only sends this when something changes. The N1MM+ receiver is switched
off when it uses the same port.
If OpsLog shares its CAT on 4532, set the OpsLog CAT address to 127.0.0.1:4532:
RRXP's own rigctld server is then off and WSJT-X connects to OpsLog.

KEEP KIWISDR ACTIVE (new in 1.4.35)
Settings > SDR / CW, default no. Many KiwiSDR and Web-888 receivers disconnect
when you do not tune for a while. With yes, the page stays connected as long as
it is open and the engine runs. Save settings and restart the engine.
Time limits per day set by the receiver owner still apply. Public receivers have
few places: close the page when you stop listening.
With Tampermonkey: install browser script 6.7.

HOLD THE SDR FREQUENCY WHILE THE RIG TRANSMITS (new in 1.4.34)
Settings > Rig connection, default no. For FT8 programs that move the rig during
TX (WSJT-X: split "Fake It"): the SDR and RRXP pages stay on the receive
frequency. The Dashboard and TMate2 still show the real rig frequency.
In the DATA modes a move of exactly 500, 1000 or 1500 Hz (Fake It) is held for
15 s, also when the TX state is missing. Otherwise the pages follow the rig dial 1.5 s later, because the program
moves the rig just before TX starts. Tuning on a page itself is not delayed.
At every transmission the Log page shows "rig->TX on ..., SDR and RRXP pages on ...".
A warning "no TX state from ..." means the rig or OmniRig rig file does not report TX.
Not with the HRD backends (hrd, hrdip): they do not give the TX state.

IGNORE FREQUENCIES OUTSIDE THE IARU BAND PLAN (new in 1.4.31)
Settings > Rig connection: choose your IARU region (1 = Europe, Africa, Middle
East; 2 = Americas; 3 = Asia, Pacific) or all, Save settings and restart the engine.
SDR / RRXP pages, DX spots, the Dashboard and programs (WSJT-X, N1MM+, loggers)
can then no longer tune the rig outside the amateur bands; the request and its
mode are ignored and the Log page shows it. The dials of the rig, TMate2 and
RC-28 are not limited. off (default) = no limit.
50 kHz below and above each band is still allowed; change it with "Allowed
outside the band edges (kHz)", 0 = exact limits.
all = the bands of the three regions together, e.g. 40 m 7000-7300 and
80 m 3500-4000 kHz as in region 2.
Region 1 HF: 1810-2000, 3500-3800, 5351.5-5366.5, 7000-7200, 10100-10150,
14000-14350, 18068-18168, 21000-21450, 24890-24990, 28000-29700 kHz.

WINKEYER ON THE RRXPV2 PAGE (new in 1.4.3)
The built-in browser forgets the Web Serial (COM port) permission at every
start, so the RRXPV2 page (e.g. https://k9ay.rrxp.be) asked for the WinKeyer
port each time. Settings > WinKeyer > WinKeyer COM port: pick the port and
click Save + restart engine, then reopen the page. RRXP communicator now opens
the WinKeyer itself (ws://127.0.0.1:4531/winkeyer) and the page's Connect
button uses it without a port picker. "Pages allowed to use the WinKeyer"
(default https://*.rrxp.be = every rrxp.be site) must list the page; the CAT allowed origins
are always allowed. (off) = the old behaviour. Only one page at a time can
use the WinKeyer; close other programs that hold the port. Only in the
built-in browser, not in an external Chrome/Edge.

ROTATOR FOR K9AY / BEVERAGES (new in 1.4.27)
A logger or rotator program can turn "RRXP communicator" like a rotator. In
that program add a rotator of type Hamlib rotctld (TCP), host 127.0.0.1,
port 4533, or PstRotator (UDP), 127.0.0.1, port 12000. Open
https://beverages.rrxp.be or https://k9ay.rrxp.be in the built-in browser:
every heading selects the closest receive direction on the page (Beverages
every 45 degrees, K9AY every 90 degrees), exactly like a click on the
compass. The program reads back the direction the page really listens on.
The Dashboard shows the direction each RRXP page listens on (RRXP direction,
new in 1.4.28) and the rotator ports under Services.
Settings > Rotator turns it off or changes the ports (Save + restart engine,
then reopen the page). Only in the built-in browser, not in Chrome/Edge.

ANTENNA PER BAND (new in 1.4.38, Yaesu through OmniRig)
The Dashboard shows the antenna the rig reports for VFO A and B (row "Antenna")
with a button "RX ANT" that switches the RX antenna on or off, also without the
automatic selection. An RX antenna switched on there stays on after a band change.
Settings > Antenna per band: "Set the antenna automatically per band" turns the
automatic selection on or off. Below it is a table with a row per band and a column for VFO A
and VFO B: no change, ANT 1-4, or ANT 1-4 + RX (also the RX antenna). "All" fills a
column; "VFO B the same as VFO A" keeps both equal (VFO B: FTDX-9000 / 101 only).
The antenna is set when the engine starts and when the VFO comes on another band,
about 1 s after the change and never while the rig transmits. An antenna chosen by
hand on the rig stays until the next band change; an RX antenna switched on by hand
stays on. The Log tab shows "VFO A on 60 m -> antenna 4" and whether the rig
confirmed it. INI: [rig] antenna_per_band = 1, 60m=4, 6m=4, antenna_per_band_b = same

ZOOM IN THE BUILT-IN BROWSER (new in 1.4.20)
Ctrl + and Ctrl - (also on the numeric keypad) zoom a browser window in and
out, Ctrl 0 goes back to 100 %. With the mouse: Ctrl + Shift + wheel (since
1.4.37; Ctrl + wheel alone no longer zooms, it scrolls). The zoom level
is remembered per site and used again the next time that site is opened.

HARD REFRESH IN THE BUILT-IN BROWSER (new in 1.4.22)
Ctrl+F5 or Ctrl+Shift+R reloads the page and ignores the cache, so a page or
script that changed on the server is fetched again. The Browser tab button
"Hard refresh open windows" does this for every open browser window. Plain F5
still goes to the page (contest F-keys) and is not used by the browser.

DEFAULT BOOKMARKS (1.4.23)
The Browser tab starts with K9AY (https://k9ay.rrxp.be), Beverages
(https://beverages.rrxp.be) and WebSDR Twente. A bookmark list from an older
version gets K9AY and Beverages added once and loses the old defaults RRXP
receiver, Web-888 OO7P and Web-888 local (only when unchanged). After that the
list is yours: deleted or added bookmarks are not touched again.

AUTOMATIC ENGINE START (1.4.24)
After launch the Dashboard counts down "Engine starts automatically in 30 s"
and then starts the engine. "Start now" starts it at once, "Cancel" leaves it
off. Settings > Dashboard (GUI) > Autostart: the number of seconds (INI
[gui] autostart, default 30, 0 = at once, off = never).

THEMES (1.4.41)
Settings > Appearance > Theme: Classic, RRXPv2 dark or RRXPv2 light. The two
RRXPv2 themes have the colours, buttons and top menu bar of the RRXPv2 pages.
The theme is applied and saved at once (INI [gui] theme = classic, dark or
light). The web pages in the browser windows keep their own theme.

VERSION CHECK
  At startup the GUI checks the latest stable GitHub release in the background.
  The Dashboard lets you download and verify a newer release, then install it
  and restart the GUI. Your INI, bookmarks and receiver lists are preserved.
  The console executable is updated when it is beside the GUI; for a separate
  console installation, select its folder once. Close the console program before
  installing. Internet access is required; updates are never installed without
  your confirmation.

VFO B AND CREDENTIAL STORAGE (new in 1.3.0)
  The RRXPV2 web app can read and write VFO B through the CAT rigctl endpoint.
  Credential endpoints on port 4531 are restricted to origins in
  [wsrigctl] allowed_origins; Windows stores credentials with user-scoped DPAPI.

QSO LOGGING (new in 1.4.0; N1MM format in 1.4.1)
  The RRXPV2 WinKeyer panel can send a logged QSO to POST /wsjtx-log on port
  4531. Configure the logbook host and port in the web-app profile. The
  `format` option supports `wsjtx` (default), `n1mm`, or `both`; use `n1mm` for
  HRD Logbook's UDP5/ADIF-XML input on port 2333.

CAT WEB FRONTEND FOR AT LEAST 25 USERS (new in 1.2.3)
  Settings > CAT WebSocket / RRXP receiver exposes Bind address and Maximum CAT
  users. The service guarantees at least 25 slots and defaults to 32. The TCP
  connection backlog is 128 for simultaneous reconnect bursts.

      ws://127.0.0.1:4531/proxy       subprotocol rrxp-cat-v1
      http://127.0.0.1:4531/cat/status

      [wsrigctl]
      enabled = yes
      host = 0.0.0.0
      port = 4531
      max_clients = 32
      allowed_origins = https://receiver.example

  Every user page starts one cat_worker.js worker. Configure the central endpoint
  with window.RRXP_CAT_WS_URL, ?catws=..., or localStorage rrxp_cat_ws_url.
  The dashboard service row is CAT WebSocket /proxy + /spots. At capacity the
  next client receives HTTP 503 and retries. /spots remains outside CAT slots.

  Remote deployment requires a trusted-LAN firewall rule for TCP 4531 and the
  exact frontend Origin. HTTPS pages require WSS through an authenticated TLS
  reverse proxy. Origin filtering alone is not user authentication.



ICOM LAN CONTROL (new in 1.2.0)
  backend = icomtcp controls an Icom network transceiver such as the
  IC-7300MK2. The historical backend name says TCP, but the radio service uses
  UDP session framing around standard CI-V packets. The transport is integrated
  in rrxp_communicator.py; no separate icomtcp.py is required.
      [rig]
      backend = icomtcp
      icomtcp_host = 192.0.2.10       documentation example; use the radio address
      icomtcp_port = 50001
      icomtcp_user = python_client
      icomtcp_password = your_radio_password
      icomtcp_timeout = 3.0
      icomtcp_heartbeat = 0.5
      civ_address = 0x94
      civ_controller = 0xE0
      civ_cmd25 = yes
  The password is redacted by --show-config and in override logging. LAN control
  is CAT only; receiver audio continues through the SDR/browser route.


N1MM+ RADIOINFO UDP (new in 1.2.0)
  RRXP can receive N1MM Logger+ RadioInfo XML on UDP port 12060. In N1MM+ open
  Config > Configure Ports > Broadcast Data, tick Radio, and set the destination
  to 127.0.0.1:12060. Configure RRXP under Settings > N1MM+ RadioInfo (UDP).
      [n1mm]
      enabled = yes
      host = 127.0.0.1
      port = 12060
      radio_nr = 0                 0 = N1MM receive focus; or 1 / 2
      control_frequency = yes
      control_mode = yes
      track_split = yes
      track_tx = no
      allowed_senders = 127.0.0.1
  N1MM frequency fields use 10-Hz units; RRXP converts them to Hz. Split
  RadioInfo can update the second-VFO display and TX-VFO marker. IsTransmitting
  is disabled by default because N1MM only reports transmissions it initiated,
  not an external microphone PTT or CW paddle.


TX VFO WITH OMNIRIG (new in 1.1.20)
  With backend omnirig the TX VFO comes from OmniRig: Split on = TX on
  VFO B, off = VFO A; when the rig definition has no Split state, Vfo
  (AB = TX B, BA = TX A) is used. Keep Settings > Dashboard > TX VFO on auto.
      [rig]
      omnirig_tx_vfo = auto     auto | split | vfo | off
  Log: "omnirig: TX VFO from OmniRig Split". When the rig definition
  reports neither, the log says so: choose TX VFO A or B by hand.
SOUND CARD FOR 2ND-VFO WINDOWS (new in 1.1.20)
  Dashboard (or Settings) > Audio output > "2nd VFO windows": windows
  opened with 2nd / 2nd VFO (title "RRXP [2nd VFO]") play on that device.
      [gui]
      audio_output_2 =          empty = same as the main windows
MODE MAPPING (new in 1.1.20)
  Settings > Mode mapping: matrix for rigs that report or expect a mode
  wrongly (e.g. CW and CW-R swapped). Left column: mode the rig reports ->
  mode RRXP uses; right column: mode RRXP sets -> mode sent to the rig.
  "Swap CW / CW-R" fills the usual fix. Works for every backend.
      [modemap]
      read_cw = cw-r
      read_cw-r = cw
      write_cw = cw-r
      write_cw-r = cw
TX VFO WITH HAM RADIO DELUXE (new in 1.1.19)
  With backend hrdip the TX VFO comes from HRD's Split button:
  split on = TX on VFO B, split off = TX on VFO A. Keep Settings >
  Dashboard > TX VFO on "auto".
      [rig]
      hrdip_split_button = auto     auto | <button name> | empty = off
  The log shows "HRD buttons = ..." and "hrdip: TX VFO from button 'Split'".
  No Split button found: copy the right name from "HRD buttons = ..." into
  hrdip_split_button. The hrd backend (virtual COM port) is not covered.
TX VFO (new in 1.1.18)
  The VFO that transmits is marked on the dashboard: coloured frame and
  frequency plus a "TX" tag (the green frame stays for the ACTIVE VFO).
  Settings > Dashboard:
    TX VFO          auto | A | B   ([gui] tx_vfo)
                    auto = as reported by the rig. Kenwood and Yaesu CAT
                    report it ("FT;"), so split shows TX on the other VFO
                    (log: "rig TX VFO = B (split)"). Other backends (HRD COM
                    port, Icom, rigctld): the active VFO - choose A or B
                    by hand when you work split.
    TX VFO colour   colour picker  ([gui] tx_vfo_color, default #c62828)
  Hover a VFO to see where the TX VFO comes from.

2ND VFO (new in 1.1.17)
  Dashboard: VFO A and VFO B side by side, the active VFO is marked
  ACTIVE. Click a VFO to make it active. "Tune 2nd" sets the 2nd VFO
  (the one that is not active) without changing the active VFO.
  SDR window on the 2nd VFO:
    Receivers -> "2nd" next to a receiver, Browser -> "2nd VFO" next to a
    bookmark, or the "Open SDR on the 2nd VFO" buttons on the dashboard.
    Title "RRXP [2nd VFO] - ...". The window follows the 2nd VFO and tuning
    on the page moves the 2nd VFO. The mode follows the rig; the 2nd-VFO
    window never changes the rig mode.
  Works for WebSDR, KiwiSDR, Web-888, OpenWebRX and UberSDR. The RRXP
  receiver (bev.rrxp.be) connects itself to port 4531 and always follows
  the active VFO.
  The rig must report its other VFO (log: no "VFO B disabled" / "other VFO
  not readable"). In a normal browser with Tampermonkey: add #rrxp_vfo=2 to
  the address (not for OpenWebRX, which uses the # part itself).
  Engine API (port 8765): GET /vfos, GET /freq2, POST /set2 {"freq_khz": ...}

EXTERNAL BROWSER (new in 1.1.16)
  The "External" buttons (formerly "System") open a page outside the GUI,
  in a normal browser - for example the one where Tampermonkey and the RRXP
  sync script are installed.
  Settings -> "External browser":
    * choose "Windows default browser" or an installed browser (Edge,
      Chrome, Firefox, Brave, Opera, Vivaldi are found automatically), or
    * type the path of any other program in the field below the list
    * Test opens the browser-script install page in that browser
    * Apply saves the choice
      [gui]
      external_browser = C:\Program Files\Mozilla Firefox\firefox.exe
  Empty = Windows default. When the chosen program is missing, the Windows
  default is used and the log says "[gui] external browser not found".

  Dashboard > Quick open (1.4.39): Ctrl + left-click opens the bookmark in the
  external browser on VFO A, Ctrl + right-click on VFO B. For the VFO that is
  not active, ?rrxp_vfo=2 is added to the address. Following the rig there
  needs the sync script in Tampermonkey; website logins and the sound card
  choice of the built-in browser do not apply.

DX SPOTS PAGE
  Live spots from the engine's DX cluster connection (/spots, port 4531),
  newest on top: age, frequency, call, mode, band, locator, spotter, comment.
  * Click a row (or Tune): the rig goes to the spot frequency. With
    "set mode on click": CW -> CW, SSB -> LSB below 10 MHz / USB above
    (60 m USB), FT8/FT4/digital -> DATA-U, RTTY -> RTTY.
  * Filters: search (call, spotter, locator, comment), band, mode
    (CW / SSB / DIG), max age. "Clear" empties the list.
  * The page shows spots on ALL bands. The band filter only applies to the
    RRXP receiver (bev.rrxp.be):
        [dxcluster]
        rrxp_bands = 160,80,40      bands sent to the RRXP receiver
        all_bands  = no             yes = send all bands to the RRXP receiver
  * Filtering on the cluster itself (AR-Cluster, e.g. dxc.ng7m.com):
        command = Set DX Filter Not Skimmer AND Freq<=30000
    The log shows "[dxc] cluster prompt seen, commands sent: ..." and the
    cluster's answer as "cluster: ...".

SDR RECEIVERS
  Types and map colours: WebSDR orange, KiwiSDR blue, Web-888 green,
  OpenWebRX teal, UberSDR pink, other purple (own receivers larger).
  Filters: search, type, HF only (default), only own, only with position.
  Public lists (Receivers -> "Public receiver lists" -> Download):
    KiwiSDR / Web-888   rx.linkfanel.net/kiwisdr_com.js
    rx-tx.info          "Map of SDR Receivers" with the Band = HF filter
    UberSDR             instances.ubersdr.org
  Buttons per receiver: Open (built-in browser), External, Map, star = keep
  as own receiver. "open at rig frequency": KiwiSDR/Web-888 ?f=7074usb,
  WebSDR ?tune=7074usb, UberSDR ?freq=7074000&mode=usb.

RIG SYNC PER RECEIVER TYPE (browser script 6.2)
  KiwiSDR / Web-888   two-way
  WebSDR (PA3FWM)     two-way (frequency; mode when the page shows it)
  OpenWebRX(+)        two-way inside the band of the selected profile
  UberSDR             two-way when the page offers a tuning function;
                      writes are delayed until the dial stops (0.4 s, max.
                      1 per second, 15 s pause on "Rate limit exceeded")
  In the built-in browser the script is injected automatically. In Edge /
  Firefox install it via http://127.0.0.1:8765/install (Tampermonkey) and
  disable older WebSDR/KiwiSDR sync scripts.

MAP
  Map styles: Esri street map (default), Esri satellite, OpenStreetMap.
  Tiles are downloaded by the GUI (identifying User-Agent, max. 2 at a time
  per server) and cached 30 days in %LOCALAPPDATA%\RRXP_communicator\tilecache.

AUDIO OUTPUT (SOUND CARD)
  Dashboard (or Settings) -> "Audio output" -> choose the device -> Apply.
      [gui]
      Leave audio_output empty for the system default.
  * Restart the GUI once after the first selection.
  * "Test tone" plays 0.6 s of 700 Hz directly through Windows.
  * Pages opened with "External" are not routed: use the Windows volume
    mixer for that browser.

WEBSITE LOGINS
  Settings -> "Website logins" -> + Add login -> address, username,
  password -> Save logins.   [browser_auth] site1 = URL | user | dpapi:...
  The GUI answers the site's login request when the site asks for it;
  no login header is sent up front (that broke bev.rrxp.be, Digest).

COMMAND LINE
  rrxp_gui.exe --autostart      start the engine when the GUI opens
  rrxp_gui.exe --devtools       browser developer tools (troubleshooting)
  rrxp_gui.exe --version
  rrxp_gui.exe --audio-select   enable sound-card selection without a saved device
  rrxp_gui.exe --engine [options]   engine only (same options as rrxp_communicator.exe)

BUILD, INSTALL, SHARE (source folder)
  build_windows.bat, build_gui.bat     -> dist\*.exe and release\RRXP_communicator_<v>\
  install.bat, install_gui.bat         install on this PC (newest EXE is taken)
  make_installer.bat                   release\RRXP_communicator_Setup_<v>.exe:
                                       one setup for GUI + console program
  make_share.bat [-Source]             release\RRXP_communicator_<v>_share.zip for
                                       other users: default INI (backend omnirig,
                                       callsign N0CALL), no personal data

NOTES
  * The GUI uses the INI in its install folder
    (%LOCALAPPDATA%\RRXP_communicator\rrxp_communicator.ini).
  * Audio on SDR pages starts after a click in the page (browser rule).
