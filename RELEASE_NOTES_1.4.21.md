# RRXP Communicator 1.4.21

Release date: 2026-12-09

## Mode from an RRXP page reaches the rig again

- **Symptom:** changing the mode on an RRXP page (RRXPV2, k9ay.rrxp.be, ...) did nothing on the rig; after a moment
  the page jumped back to the rig's mode. Band and frequency changes from the page did work, and mode changes on the
  rig or in RRXP communicator did show up on the page.
- **Cause:** with **Settings > Rig connection > SDR pages may change mode** (`accept_client_mode`) set to *no*, the
  CAT WebSocket answered `set_mode ... RPRT 0` but never wrote the mode. The next rig poll then sent the old mode
  back to the page.
- **Fix:** an RRXP page on the CAT WebSocket is the operator's own choice and now always changes the mode, like the
  dashboard mode buttons. `accept_client_mode` still applies to SDR pages (userscripts) and rigctld programs; when it
  ignores a mode request, that is now written to the debug log.

## Windows 7

Same change in 1.4.21-win7.1.

## Build

`rrxp_version.py`: `1.4.21`, 2026-12-09. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
