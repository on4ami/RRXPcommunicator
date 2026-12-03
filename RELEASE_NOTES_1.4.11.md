# RRXP Communicator 1.4.11

Release date: 2026-12-03

## Rig first when an SDR page opens

Opening an SDR page could tune the rig to the page's own start frequency (for example 3650 kHz), instead of
tuning the SDR to the rig.

The browser sync script (`rrxp_sdr_sync.user.js`, now version 6.4) now works "rig first":

1. When the SDR page is detected, the first rig frequency and mode are applied to the SDR.
2. For 1.5 s the SDR is held on the rig frequency (a page that sets its own start frequency after loading is
   put back on the rig).
3. Only then does SDR -> rig start, with the dial at that moment as the starting point. Only changes after that
   are sent to the rig.

Without an answer from the rig, SDR -> rig starts after 5 s without sending the page's start frequency.

This applies to WebSDR, KiwiSDR / Web-888, OpenWebRX and UberSDR pages. In the built-in browser the new script
is used automatically; in Tampermonkey, reinstall it from Tools & help > Browser-script install page.

## RRXPV2 pages

The RRXPV2 web SDR (for example k9ay.rrxp.be) has its own CAT link to RRXP communicator ("Follow RRXP
Communicator" / "also send to rig"). The same fix for that page is a change in the RRXPV2 frontend, not in
RRXP communicator.

## Build

`rrxp_version.py`: `1.4.11`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
