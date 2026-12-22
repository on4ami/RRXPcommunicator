# RRXP Communicator 1.4.32

Release date: 2026-12-22

## OpsLog, two-way

- New backend `opslog` (Settings > **Rig connection** > Backend, `[rig] backend = opslog`, `--backend opslog`) for a
  station where OpsLog holds the radio. The communicator reads and sets frequency, mode and split through OpsLog, so
  RRXP and SDR pages, DX spots, the Dashboard, TMate2 and RC-28 work as usual. No COM port or OmniRig is needed.
- In OpsLog: Settings > CAT > **Share CAT**, protocol **Hamlib NET rigctl**, sharing port **4534** (4532 and 4533 are
  used by the communicator itself). `[rig] opslog_cat = 127.0.0.1:4534`.
- OpsLog may start later than the engine; the link comes up by itself.
- Optional, receive only: OpsLog's outbound connection **N1MM RadioInfo (freq + mode)** to 127.0.0.1:12060. It is used
  while there is no CAT link; requests to tune are then ignored.
- The N1MM+ receiver is switched off while it uses the same UDP port.

## Fixed

- A RadioInfo message with mode `SSB` (no sideband) is now LSB below 10 MHz, except on 60 m. It was always USB.

## Windows 7

Same changes in 1.4.32-win7.1.

## Build

`rrxp_version.py`: `1.4.32`, 2026-12-22. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
