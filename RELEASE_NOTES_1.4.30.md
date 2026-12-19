# RRXP Communicator 1.4.30

Release date: 2026-12-19

## Quieter rotator log

- A logger that polls the rotator by opening a new Hamlib rotctld connection every few seconds filled
  the log with `rotctld client ...` / `rotctld client closed ...` lines (thousands per hour).
- Now only the first connection from each host is logged; every connect and close is still in the
  debug log (Dashboard > debug logging).
- Heading and direction lines are unchanged in meaning and shorter:
  `rotctld -> 197 deg`, `beverages.rrxp.be listens at 180 deg (rx180)`.

## Windows 7

Same change in 1.4.30-win7.1.

## Build

`rrxp_version.py`: `1.4.30`, 2026-12-19. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
