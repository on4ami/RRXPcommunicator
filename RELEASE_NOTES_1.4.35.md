# RRXP Communicator 1.4.35

Release date: 2026-12-22

## Keep KiwiSDR active

- New option in Settings > SDR / CW (`[sdr] keep_alive = yes`), default off.
- KiwiSDR and Web-888 pages no longer disconnect because of inactivity. This works while the page is open and the
  engine runs, also in the window for the 2nd VFO. The dial of the receiver and the rig are not touched.
- Daily time limits and passwords set by the receiver owner still apply.
- Public receivers have few places: close the page when you stop listening.

## Browser script

Version 6.7. The built-in browser uses it automatically. With Tampermonkey, install it again.

## Windows 7

Same changes in 1.4.35-win7.1.

## Build

`rrxp_version.py`: `1.4.35`, 2026-12-22. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
