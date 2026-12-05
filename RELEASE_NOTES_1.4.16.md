# RRXP Communicator 1.4.16

Release date: 2026-12-05

## RTTY and PKT on the dashboard

The Mode row on the dashboard now also has:

- **RTTY**: RTTY (FSK, LSB side; on Yaesu via OmniRig sent as `MD06;`, see 1.4.15)
- **PKT**: packet / data on USB (DATA-U, PKT-USB on the FTDX-9000)

Dashboard mode buttons are an explicit choice and now always go to the rig. Before, a mode that sounds the same on
the SDR (for example USB -> PKT, both heard as USB) was dropped as an "SDR echo". Mode requests from SDR pages are
still filtered as before, so an SDR echoing "usb" does not knock the rig out of PKT.

## Build

`rrxp_version.py`: `1.4.16`, 2026-12-05. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
