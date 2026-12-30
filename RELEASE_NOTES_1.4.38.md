# RRXP Communicator 1.4.38

Release date: 2026-12-30

## Antenna per band (Yaesu through OmniRig)

- New option in Settings > Rig connection > **Antenna per band** (`[rig] antenna_per_band`), default off.
- Example: `1, 60m=4, 6m=4` = antenna 4 on 60 m and 6 m, antenna 1 on all other amateur bands.
  Without a number for the other bands, only the listed bands are switched.
- The antenna is set when the engine starts and when a VFO comes on another band, about 1 s after the change.
  Never while the rig transmits: the rig is asked for its TX state first.
- FTDX-9000 and FTDX-101: VFO A and VFO B each get the antenna of their own band. Other Yaesu rigs: VFO A only.
- An antenna chosen by hand on the rig stays until the next band change.
- The log shows each change and whether the rig confirmed it (3 tries).
- Not yet tested on a real rig.

## Windows 7

Same change in 1.4.38-win7.1.

## Build

`rrxp_version.py`: `1.4.38`, 2026-12-30. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
