# RRXP Communicator 1.4.34

Release date: 2026-12-22

## Hold the SDR frequency while the rig transmits

- New option in Settings > Rig connection (`[rig] sdr_hold_on_tx = yes`), default off.
- FT8 programs with split "Fake It" put the rig on another frequency during TX. With the option on, the SDR pages
  (KiwiSDR, Web-888, WebSDR, OpenWebRX, UberSDR) and the RRXP pages stay on the receive frequency.
- In the DATA modes the pages follow the rig dial 1.5 s later, because the program moves the rig just before TX.
  Tuning on a page itself is not delayed.
- The Dashboard, TMate2 and programs on the rigctld port always get the real rig frequency.
- Works with the backends omnirig, yaesu, kenwood, icom, icomtcp, rigctld and opslog. Not with hrd / hrdip.

## OmniRig rig files

- FTDX-9000V2 and FTDX-9000V5_safe: the answer `TX1;` (keyed by CAT) also counts as TX. The rig files are in the
  `omnirig` folder of the repository, not in the release zip.

## Windows 7

Same changes in 1.4.34-win7.1.

## Build

`rrxp_version.py`: `1.4.34`, 2026-12-22. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
