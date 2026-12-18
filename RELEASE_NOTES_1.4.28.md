# RRXP Communicator 1.4.28

Release date: 2026-12-18

## Dashboard: all running services and the RRXP direction

- **Services** now lists what the engine really runs, with its port or device: Browser script / API,
  rigctld, CAT WebSocket, WinKeyer bridge, the rotator (Hamlib rotctld TCP and PstRotator UDP, with
  the number of RRXP pages connected), N1MM+, DX cluster, TMate2 and the Icom RC-28. Services that are
  off are not listed; one whose port is already in use shows as `-`.
- **RRXP direction**: for each K9AY / Beverages page open in the built-in browser, the receive
  direction it listens on, e.g. `beverages.rrxp.be  135° SE`. It follows rotator commands and clicks
  on the page's compass.
- The direction is shown also when the rotator is off: `[rotator] enabled` now only switches the
  rotctld / PstRotator listeners.

## Windows 7

Same change in 1.4.28-win7.1.

## Build

`rrxp_version.py`: `1.4.28`, 2026-12-18. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
