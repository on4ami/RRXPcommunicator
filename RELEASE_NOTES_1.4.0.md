# RRXP Communicator 1.4.0

Release date: 2026-11-29

## QSO logging like WSJT-X (RRXPV2 WinKeyer)

- New endpoint `POST http://127.0.0.1:4531/wsjtx-log`, keyed by Origin: only origins listed in
  `[wsrigctl] allowed_origins` are served; all others receive 403. Request body limit: 8 KB.
- The RRXPV2 web app (WinKeyer panel, button/key **F12 Log**) posts the QSO as JSON: call, frequency,
  mode, report/exchange sent and received, start and end time, own call, locator and power.
- The communicator sends it, exactly like WSJT-X, as two UDP datagrams to the logbook:
  type 5 *QSO Logged* and type 12 *Logged ADIF* (schema 2, magic `0xADBCCBDA`, id `RRXPV2`).
- Logbook host and port come from the RRXPV2 profile ("On this PC"); default `127.0.0.1:2237`.
  Works with logbooks that listen to WSJT-X: Log4OM, HRD Logbook, N1MM Logger+, JTAlert, GridTracker, Logger32.
- Reply: `{"ok":true,"sent":2,"to":"host:port"}`; 400 for invalid input (e.g. bad call), 502 when the UDP send fails.
- New module `rrxp_wsjtx_log.py`.

## Compatibility

`/proxy`, `rrxp-cat-v1`, `/cat/status`, `/spots`, `/credentials`, VFO B, 25-user capacity and radio backends are
unchanged from 1.3.0. The RRXPV2 site origin must be in `allowed_origins` (as for `/credentials`).

## Build

`rrxp_version.py` is the single version source (`1.4.0`, 2026-11-29). `rrxp_wsjtx_log.py` is included in
`build_windows.ps1`, `make_release.ps1`, `make_share.ps1` and `rrxp_communicator.spec`. Rebuild with `build_windows.ps1`.
