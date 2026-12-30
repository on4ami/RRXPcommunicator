# RRXP Communicator 1.4.38

Release date: 2026-12-30

## Antenna per band (Yaesu through OmniRig)

- New card in Settings > **Antenna per band**, default off: a table with a row per band and a column for VFO A and VFO B.
  Choices: no change, ANT 1-4, or ANT 1-4 + RX. "All" fills a column; "VFO B the same as VFO A" keeps both equal.
- INI: `[rig] antenna_per_band = 1, 60m=4, 6m=4` = antenna 4 on 60 m and 6 m, antenna 1 on all other amateur bands;
  `antenna_per_band_b = same`, `off` or a list of its own. VFO B is switched on the FTDX-9000 and FTDX-101 only.
- The antenna is set when the engine starts and when a VFO comes on another band, about 1 s after the change.
  Never while the rig transmits: the rig is asked for its TX state first.
- An antenna chosen by hand on the rig stays until the next band change.
- **RX antenna**: switched on by hand it stays on, also after a band change; `ANT n + RX` switches it on for that band
  and off again on the next band.
- The log shows each change and whether the rig confirmed it.
- Not yet tested on a real rig.

## Windows 7

Same change in 1.4.38-win7.1.

## Build

`rrxp_version.py`: `1.4.38`, 2026-12-30. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
