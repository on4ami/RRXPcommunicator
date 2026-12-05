# RRXP Communicator 1.4.18

Release date: 2026-12-05

## Mode changes from RRXPV2 stick

- A mode set from RRXPV2 (or another client) often jumped back to the rig's old mode, because OmniRig keeps
  reporting the old mode for a few seconds after a write and `mode_hold` (2 s) was too short. The new mode is now
  kept until the rig reports it, at most 6 s; if the rig does not take it, the rig's mode wins again.
- With OmniRig on a Yaesu (MD0; on), an MD0; answer from before the write no longer counts: the communicator waits
  for a fresh answer.

## RTTY -> PKT no longer ignored

Switching RRXPV2 from RTTY-U to DIGI-U (rig RTTY-USB -> PKT-USB), or from DIGI to USB, was thrown away as an
"SDR echo" because both modes are heard in the same sideband, and RRXPV2 then jumped back. Now:

- a request for a data or RTTY mode is always sent to the rig;
- requests from an RRXP page (`ws-cat`), the GUI, TMate2 and N1MM+ are always sent to the rig;
- only SDR pages (userscripts over HTTP) and rigctld clients asking for USB/LSB/CW/AM/FM can still be treated as an
  echo, so an SDR never knocks the rig out of a data mode.

## RRXPV2

Use together with RRXPV2 branch `feat/rtty-lsb` (or main once merged): RRXPV2 also keeps the new mode until the rig
confirms it, and takes frequency and mode from the rig again after a lost server connection.

## Windows 7

Same change in 1.4.18-win7.1.

## Build

`rrxp_version.py`: `1.4.18`, 2026-12-05. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
