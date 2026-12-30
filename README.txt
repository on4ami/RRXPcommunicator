RRXP communicator 1.4.41
========================
Multi-user patch release for at least 25 simultaneous web users. The default
CAT capacity is 32, with burst-safe connection handling and configurable
central ws/wss frontend access.

Bridge between the rig (OmniRig / Ham Radio Deluxe IP server / HRD virtual
port / Kenwood / Yaesu / Icom serial / Icom LAN / Hamlib rigctld), the ELAD TMate2, the Icom RC-28, SDR web
pages (WebSDR, KiwiSDR, Web-888, OpenWebRX, UberSDR, RRXP receiver),
rigctld clients (WSJT-X, fldigi) and a DX cluster.

Two programs:
  rrxp_gui.exe            control panel with built-in browser (contains the
                          engine) - recommended. See README_GUI.txt
  rrxp_communicator.exe   console program (same engine, log in a window)
Do not run both at the same time: they use the same ports.

PORTS (all 127.0.0.1 by default - no firewall rule needed)
  8765  HTTP for the browser script, /install page
  4531  CAT WebSocket /proxy + HTTP /cat/status + SSE /spots
         (minimum 25, default 32 CAT users; /spots does not consume a slot)
        /spots        bands of [dxcluster] rrxp_bands (RRXP receiver)
        /spots?all=1  all bands (GUI DX spots page)
  4532  rigctld server (WSJT-X, fldigi ...)
  12060 N1MM+ RadioInfo XML via UDP (optional; localhost by default)
  12060 also OpsLog RadioInfo via UDP (backend = opslog)
  4534  outgoing to OpsLog Share CAT (backend = opslog)
  7809  outgoing to Ham Radio Deluxe (backend = hrdip)
  7373  outgoing to the DX cluster

INSTALL ON A TARGET PC (no Python needed)
  Easiest (1.4.29): run RRXP_communicator_Setup_<version>.exe and click
  through. It installs the GUI and the console program in
  %LOCALAPPDATA%\RRXP_communicator (no administrator rights needed), adds a
  Start menu group and a desktop shortcut, keeps an existing
  rrxp_communicator.ini, installs the Edge WebView2 runtime only when missing
  and can add the firewall rule (option, asks for administrator rights).
  Running GUI / engine are closed first. On an upgrade your INI settings stay;
  only missing settings are added (also at every GUI start), and [wsrigctl]
  allowed_origins always has http://bev.rrxp.be:2305 https://k9ay.rrxp.be
  https://beverages.rrxp.be (old INI kept as rrxp_communicator.ini.before-<v>).
  Uninstall: Settings > Apps > "RRXP communicator" (your INI is kept). Then go on with step 4 below.

  Or by hand from the zip:
  1. Unzip RRXP_communicator_<version>.zip to a temporary folder
  2. install.bat          console program, INI, shortcuts
       install.bat -Target D:\RRXP     other folder
       install.bat -Firewall           (as administrator) only for LAN access
       install.bat -Uninstall
  3. install_gui.bat      rrxp_gui.exe + "RRXP communicator GUI" shortcuts
  4. Start "RRXP communicator GUI" -> Settings:
       rig backend (default omnirig, Rig 1)
       DX cluster: your own callsign, enabled = yes
       TMate2: off when you have none
       External browser, Website logins
     -> Save & restart engine
       New releases can later be downloaded and installed from the GUI's
       Dashboard. The GUI asks before installing and preserves personal settings.
       To update a console installation in another folder, select that folder in
       the Dashboard update controls.
  5. Browser script for Edge/Firefox (Tampermonkey): open
     http://127.0.0.1:8765/install and click Install (version 6.3)
  An existing INI is never overwritten (new defaults: rrxp_communicator.ini.new).
  The scripts return to the prompt when done (no pause).

INI (rrxp_communicator.ini in the install folder)
  [rig]        backend = omnirig | hrdip | hrd | kenwood | yaesu | icom | icomtcp | rigctld |
                         opslog (through the logger OpsLog)
               iaru_bandplan = off | 1 | 2 | 3 | all: ignore requests to tune the rig
               outside the amateur bands of that IARU region, all = the three regions (default off)
               iaru_margin_khz = 50: kHz still allowed outside the band edges
               sdr_hold_on_tx = yes | no: SDR / RRXP pages keep their frequency while the
               rig transmits, for FT8 split "Fake It" (default no; not with hrd / hrdip)
               antenna_auto = yes | no: use the antenna lists below (default yes)
               antenna_per_band = 1, 60m=4, 6m=4: antenna input of a Yaesu per band,
               backend omnirig only (1 = all other bands; 4+rx = also the RX antenna;
               empty = off, default); antenna_per_band_b = same | off | list for VFO B
  [tmate2]     enabled, step_hz, main_reverse / e1_reverse / e2_reverse
  [rc28]       Icom RC-28: enabled, tx / f1 / f2 button actions, reverse,
               acceleration, fine_divisor (see ICOM RC-28 below)
  [sdr]        cw_pitch, cw_offset
               keep_alive = yes | no: KiwiSDR / Web-888 pages do not time out on
               inactivity while the page is open and the engine runs (default no)
  [rigctld]    rigctld server 4532, allow_ptt (default no)
  [wsrigctl]   CAT WebSocket /proxy + /cat/status + /spots on 4531,
               host, max_clients = 32 (minimum 25), allowed_origins
  [n1mm]       N1MM+ RadioInfo UDP 12060, selected radio/focus, frequency,
               mode, split and sender-IP controls
  [dxcluster]  enabled, host (dxc.ng7m.com), port 7373, callsign (N0CALL),
               command = Set DX Filter Not Skimmer AND Freq<=30000
               rrxp_bands = 160,80,40  (bands sent to the RRXP receiver)
               all_bands = no          (yes = all bands to the RRXP receiver)
  [gui]        audio_output, external_browser, receiver list addresses
  [browser_auth]  website logins (DPAPI encrypted) - personal, never share

N1MM+ RADIOINFO
  In N1MM Logger+: Config -> Configure Ports -> Broadcast Data:
    * tick Radio
    * set the destination to 127.0.0.1:12060
  RRXP listens for <RadioInfo> XML. N1MM frequencies are in 10-Hz units and
  are converted before they enter RRXP's normal rig worker. [n1mm] radio_nr=0
  follows N1MM's receive focus; use 1 or 2 for a fixed N1MM radio. The default
  sender allowlist is 127.0.0.1. Use host=0.0.0.0 plus an explicit LAN sender
  address only when N1MM+ runs on another PC.
Every value can be overridden on the command line:
  rrxp_communicator.exe --help | --show-config | --version | --debug

BUILD (source folder, Python 3.11-3.13 64-bit)
  build_windows.bat        -> dist\rrxp_communicator.exe
  build_gui.bat            -> dist\rrxp_gui.exe
  install.bat, install_gui.bat   (take the newest EXE of folder and dist\)
  make_share.bat [-Source] -> release\RRXP_communicator_<v>_share.zip
  make_release.bat         -> release\RRXP_communicator_<v>.zip: checks,
                              sanitizes the source, builds, packages with
                              MANIFEST.txt and SHA256SUMS.txt, then the setup
  make_installer.bat       -> release\RRXP_communicator_Setup_<v>.exe (single
                              installer, rrxp_setup.iss; builds the EXEs when
                              needed, installs Inno Setup 6 via winget)
  Version: rrxp_version.py; history: CHANGELOG.txt
  Documents: docs_gen\guide.js / whatis.js (node, package "docx")

ICOM RC-28 REMOTE ENCODER (new in 1.4.19)
  Plug the RC-28 into a USB port (no driver, no RS-BA1 needed). The engine
  finds it within a few seconds, also when it is plugged in later, and the
  LINK LED lights. Close RS-BA1 Remote Utility or wfview first if they use it.
  Dial      tunes the active VFO with the TMate2 step (Settings > TMate2 >
            Start step); the SDR windows follow. Fast spins take bigger jumps
            ([rc28] acceleration = 0 turns that off).
  Buttons   Settings > Icom RC-28 (INI [rc28] tx / f1 / f2):
              lock        dial lock (LED on while locked)
              vfo_b       dial tunes the 2nd VFO (LED on)
              fine        step / fine_divisor, e.g. 10 Hz -> 1 Hz (LED on)
              step_up / step_down / step_cycle   change the step
              mode_cycle  LSB -> USB -> CW -> CW-R -> DATA-U (OmniRig CW_U / CW_L)
              lsb usb cw cw-r am fm rtty rtty-r data-u data-l   set that mode
              none
            Default: TRANSMIT = lock, F-1 = step_cycle, F-2 = vfo_b.
  TX LED    also lights while the rig reports transmit (OmniRig and backends
            that report TX). The RC-28 never keys the rig.

MORE
  README_GUI.txt                              control panel reference
  README_HRD_IP.txt                           Ham Radio Deluxe IP server
  RELEASE_NOTES.txt                           summary of this release
  RRXP_communicator_Installation_Guide.docx   full guide (EN)
  RRXP Communicator what is.docx              overview (NL)

CAT WEB FRONTEND - 25+ SIMULTANEOUS USERS (new in 1.2.3)
  The RRXP web frontend uses rigctl extended responses over an RFC 6455
  WebSocket. At least 25 independent browser workers can connect concurrently;
  the default capacity is 32 and the supported range is 25-256.

    [wsrigctl]
    enabled = yes
    host = 0.0.0.0                 # central trusted-LAN deployment
    port = 4531
    max_clients = 32
    allowed_origins = https://receiver.example

  Local endpoint ws://127.0.0.1:4531/proxy
  Central        ws://<server>:4531/proxy or wss://... through reverse proxy
  Subprotocol    rrxp-cat-v1
  Status         http://127.0.0.1:4531/cat/status
  Poll block     ;f\n;m\n

  Each user page starts one cat_worker.js worker and occupies one slot. Configure
  a central server with window.RRXP_CAT_WS_URL, query parameter ?catws=..., or
  localStorage key rrxp_cat_ws_url. At capacity the next connection receives
  HTTP 503 and retries. The worker reconnects with bounded backoff and preserves
  pending writes. Browser frames must be masked and unlisted Origins are refused.
  For remote users: restrict TCP 4531 to a trusted LAN. For HTTPS or internet
  deployments use an authenticated TLS reverse proxy; do not expose raw 4531.

CW / CW-R (CW-U / CW-L) TROUBLESHOOTING
  Release 1.2.1 preserves CW <-> CW-R changes even though both use the SDR CW
  demodulator. The RRXP receiver maps CW to CW-U/USB and CWR to CW-L/LSB.
  Start with --debug to view: raw rig mode=... mapped=... current=...
  If a rig definition itself reports the modes reversed, configure both read and
  write directions in [modemap], for example:
    read_cw = cw-r
    read_cw-r = cw
    write_cw = cw-r
    write_cw-r = cw
