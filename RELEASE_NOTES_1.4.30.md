# RRXP Communicator 1.4.30

Release date: 2026-12-19

## Quieter rotator log

- A logger that polls the rotator by opening a new Hamlib rotctld connection every few seconds filled
  the log with `rotctld client ...` / `rotctld client closed ...` lines (thousands per hour).
- Now only the first connection from each host is logged; every connect and close is still in the
  debug log (Dashboard > debug logging).
- Heading and direction lines are unchanged in meaning and shorter:
  `rotctld -> 197 deg`, `beverages.rrxp.be listens at 180 deg (rx180)`.

## 80 m FT8 spots no longer switch the rig to CW

- DX-cluster spots without a mode in the comment were labelled CW below 3600 kHz on 80 m, so an FT8
  spot on 3573 kHz showed as CW and grabbing it with "set mode" put the rig in CW.
- Spots now follow the IARU Region 1 band plan, like the RRXP pages: the FT8/FT4 frequencies and
  1838-1843, 3570-3600 and 7040-7060 kHz are DIG; 1800-1838, 3500-3570 and 7000-7040 kHz stay CW.
  A mode in the spot comment still wins.

## Windows 7

Same changes in 1.4.30-win7.1.

## Build

`rrxp_version.py`: `1.4.30`, 2026-12-19. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
