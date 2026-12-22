# RRXP Communicator 1.4.33

Release date: 2026-12-22

## 2nd VFO with OpsLog

- With `backend = opslog` the 2nd VFO stayed empty while split was off. It is now read in both cases.
- It appears once OpsLog has reported a 2nd VFO that differs from the active one. A server that only repeats the
  active VFO is not shown as a 2nd VFO.

## Windows 7

Same change in 1.4.33-win7.1.

## Build

`rrxp_version.py`: `1.4.33`, 2026-12-22. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
