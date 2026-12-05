# RRXP Communicator 1.4.17

Release date: 2026-12-05

## RTTY and PKT on both sidebands

The dashboard Mode row now has four digital buttons, named as on the radio:

| Button | Rig mode | FTDX-9000 CAT |
|--------|----------|---------------|
| RTTY-L | RTTY on LSB (FSK) | `MD06;` |
| RTTY-U | RTTY on USB (FSK-R) | `MD09;` |
| PKT-L  | packet / digital on LSB | `MD08;` |
| PKT-U  | packet / digital on USB (FT8 ...) | `MD0C;` |

The VFO boxes show the same names when the rig reports these modes. Reading them needs `omnirig_mode_query`
(auto on Yaesu rig types, since 1.4.15): OmniRig itself only reports "DIG", the rig's `MD0;` answer tells RTTY and
PKT apart.

## PKT-L via OmniRig

OmniRig can only write "DIG". The FTDX-9000V5_safe rig file sends `MD0D;` for DIG_L, which is not a mode on the
FTDX-9000 (D is AM-N on newer Yaesu rigs). PKT-L and PKT-U are now sent straight to the rig as `MD08;` / `MD0C;`
when the MD0; query is on. The copy of the rig file in the repository (`omnirig/FTDX-9000V5_safe.ini`) is corrected
to `MD08;`; the rig file installed in OmniRig is not changed.

## Build

`rrxp_version.py`: `1.4.17`, 2026-12-05. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
