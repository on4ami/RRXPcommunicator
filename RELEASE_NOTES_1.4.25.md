# RRXP Communicator 1.4.25

Release date: 2026-12-16

## K9AY and Beverages allowed in the shipped INI

- `[wsrigctl] allowed_origins` in the shipped `rrxp_communicator.default.ini` / `.example.ini` now also lists
  `https://k9ay.rrxp.be` and `https://beverages.rrxp.be`, the default bookmarks since 1.4.23.
- A fresh install can use CAT, saved logins and the WSJT-X log on those pages without editing the INI.
- Your own `rrxp_communicator.ini` is not changed. If you installed before, add both addresses to
  `allowed_origins` under `[wsrigctl]` yourself (Settings in the GUI, or the INI). Write them out in full:
  `https://*.rrxp.be` covers the CAT connection, but not saved logins and the WSJT-X log.

## New defaults in the shipped INI

- `[rig] backend = omnirig`
- `[dxcluster]` `on0dxk.dyndns.org` port `8000`, **off** by default: fill in your callsign in Settings, then turn it on
- `[tmate2] enabled = no`
- Only for new installs; your own `rrxp_communicator.ini` is not changed.

## Windows 7

Same change in 1.4.25-win7.1 (`https://beverages.rrxp.be` added, K9AY was already listed; same new defaults).

## Build

`rrxp_version.py`: `1.4.25`, 2026-12-16. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
