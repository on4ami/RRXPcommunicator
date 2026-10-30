RRXP communicator - Ham Radio Deluxe IP server backend (hrdip)
==============================================================

backend = hrdip connects RRXP communicator to the built-in IP server of
Ham Radio Deluxe Rig Control (TCP 7809) - the same link DM-780 uses.
HRD keeps the COM port of the radio; no virtual COM port is needed.

Read and written via HRD:
  * VFO A frequency   (TMate2 main dial, SDR pages, rigctld, WebSocket, cluster click)
  * VFO B frequency   (TMate2 E1)  - 'get/set frequencies'
  * Mode              (TMate2 F1-F4 / push) - HRD mode dropdown ('Main Mode' on FTDX-9000)

Requirements: HRD 5 or newer, HRD Rig Control connected to the radio before
RRXP starts (RRXP waits 15 s, later it reconnects every 2 s).

INI [rig]
  backend             = hrdip
  hrdip_addr          = 127.0.0.1:7809
  hrdip_timeout       = 2.0
  hrdip_radio         =          radio name / context id (several radios in HRD)
  hrdip_mode_dropdown = auto     or the exact name, e.g. Main Mode
  hrdip_mode_write    = yes
  hrdip_vfo_b         = yes
  hrdip_modes         =          e.g. data-u=PKT-U, data-l=PKT-L, rtty=FSK

Command line
  --backend hrdip  --hrdip-addr HOST:PORT  --hrdip-radio NAME
  --hrdip-mode-dropdown "Main Mode"  --[no-]hrdip-mode-write  --[no-]hrdip-vfo-b

Expected log (with --debug)
  hrdip (1.1.3): connected to HRD 127.0.0.1:7809, radio FTDX-9000, context [32]
  hrdip: mode dropdown = 'Main Mode' (Main Mode: CW)
  hrdip 'get dropdown-text {Main Mode}' -> 'Main Mode: CW'

Firewall: only when HRD runs on another PC - allow inbound TCP 7809 there:
  New-NetFirewallRule -DisplayName "HRD IP server 7809" -Direction Inbound `
      -Protocol TCP -LocalPort 7809 -Action Allow -Profile Private

Troubleshooting
  "cannot connect to HRD IP server"   HRD Rig Control not running / not connected
  "bad frame from HRD"                HRD older than version 5
  "no mode dropdown found"            set hrdip_mode_dropdown to a name from the
                                      'HRD dropdowns = ...' log line
  "no HRD ... entry for mode ..."     set hrdip_modes
