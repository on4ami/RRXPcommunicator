# RRXP Communicator 1.4.33

Release date: 2026-12-22

## Remote SDR pages follow the rig first

- KiwiSDR, Web-888, WebSDR, OpenWebRX and UberSDR pages are first set to the frequency **and the mode** of the rig.
  Only when the page shows both can it tune the rig. A page that cannot receive the frequency or mode is released
  after 6 attempts; its own start setting is never sent to the rig.
- Digital modes are translated for the SDR: DIGI-U / PKT-U and RTTY-U are **USB**, DIGI-L / PKT-L and RTTY-L are **LSB**.

## Fixed

- With the rig in a digital mode, a KiwiSDR in the 2nd VFO window went to AM: it got the mode name `data-u`, which
  KiwiSDR does not know.

## Browser script

Version 6.6. The built-in browser uses it automatically. With Tampermonkey, install it again from
http://127.0.0.1:8765/install.

## Windows 7

Same changes in 1.4.33-win7.1.

## Build

`rrxp_version.py`: `1.4.33`, 2026-12-22. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
