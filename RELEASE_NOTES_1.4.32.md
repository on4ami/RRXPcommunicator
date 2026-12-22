# RRXP Communicator 1.4.32

Release date: 2026-12-22

## Follow OpsLog

- New backend `opslog` (Settings > **Rig connection** > Backend, `[rig] backend = opslog`, `--backend opslog`).
  OpsLog holds the radio; the communicator follows its frequency, mode, split and transmit state, so the SDR and
  RRXP pages follow too. No COM port or OmniRig is needed on the communicator side.
- In OpsLog: Connections > Outbound > Add, service type **N1MM RadioInfo (freq + mode)**, destination IP
  `127.0.0.1`, port `12060`.
- OpsLog only sends when something changes: change the frequency once after the engine starts. Until then the
  Dashboard shows "waiting for OpsLog".
- Receive only: requests to tune from pages, DX spots, the Dashboard, rigctld programs, TMate2 and RC-28 are ignored.
- OpsLog on another PC: `opslog_host = 0.0.0.0` and its IP address in `opslog_senders`.
- The N1MM+ receiver is switched off while it uses the same port.

## Fixed

- A RadioInfo message with mode `SSB` (no sideband) is now LSB below 10 MHz, except on 60 m. It was always USB.

## Windows 7

Same changes in 1.4.32-win7.1.

## Build

`rrxp_version.py`: `1.4.32`, 2026-12-22. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
