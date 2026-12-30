# RRXP Communicator 1.4.38

Release date: 2026-12-30

## Antenna per band (Yaesu through OmniRig)

- New card in Settings > **Antenna per band**, empty = nothing is switched: a table with a row per band and a column for VFO A and VFO B.
  Choices: no change, ANT 1-4, or ANT 1-4 + RX. "All" fills a column; "VFO B the same as VFO A" keeps both equal.
- INI: `[rig] antenna_per_band = 1, 60m=4, 6m=4` = antenna 4 on 60 m and 6 m, antenna 1 on all other amateur bands;
  `antenna_per_band_b = same`, `off` or a list of its own. VFO B is switched on the FTDX-9000 and FTDX-101 only.
- The antenna is set when the engine starts and when a VFO comes on another band, about 1 s after the change.
  Never while the rig transmits: the rig is asked for its TX state first.
- An antenna chosen by hand on the rig stays until the next band change.
- **RX antenna**: switched on by hand it stays on, also after a band change; `ANT n + RX` switches it on for that band
  and off again on the next band.
- The log shows each change and whether the rig confirmed it.
- **Set the antenna automatically per band** switches the automatic selection on or off; the table is kept
  (`[rig] antenna_auto = yes | no`).
- Tried on an FTDX-9000D: at a band change the RX antenna goes off for a moment and comes back on. Other rigs not tested.
  That rig answers `AN040;` (VFO, antenna, RX antenna 0/1), one digit more than its CAT book says; both forms are read.

## Antenna on the Dashboard

- The row **Antenna** shows the antenna in use for VFO A and B as the rig reports it, e.g. `ANT 4 + RX`.
- The button **RX ANT** switches the RX antenna on or off for that VFO, also without the automatic selection.
  Not during TX: it waits up to 15 s for the end of the transmission.
- Shown for Yaesu rigs with an antenna command through OmniRig (FTDX-9000, FTDX-101, FT-2000, FT-950,
  FTDX-5000, FTDX-3000, FTDX-1200). The rig is asked every 3 s.

## Windows 7

Same change in 1.4.38-win7.1.

## Build

`rrxp_version.py`: `1.4.38`, 2026-12-30. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
