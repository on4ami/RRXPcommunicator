# RRXP Communicator 1.4.9

Release date: 2026-12-03

## RX VFO and dual receive on the FTDX-9000

With RX on VFO B (dual receive) the dashboard still showed RX only on VFO A. The rig answered `FR2;`, but the
OmniRig rig file only knows FR0 (VFO A) and FR3 (VFO B), and OmniRig's `Vfo` value cannot say "both receivers on".

RRXP communicator now asks the rig itself with `FR;` through OmniRig (once per second). From the FTDX-9000 CAT
reference:

| FR | Main (VFO A) | Sub (VFO B) | Dashboard |
|----|--------------|-------------|-----------|
| 0  | RX           | off         | RX on A   |
| 1  | mute         | off         | RX on A   |
| 2  | RX           | RX          | RX on A and B (dual receive) |
| 3  | mute         | RX          | RX on B   |

With dual receive both VFOs get a green frame and an RX badge.

New `[rig]` option, also on the Settings page:

    omnirig_rx_query = auto     ; auto = FR; on an FTDX-9000 rig type, fr = always, off = OmniRig Vfo only

The mode the rig reports is shown in the box of the receiving VFO (VFO A when both receive).

## Compatibility

No changes for other rigs (auto only uses FR; when the OmniRig rig type contains "9000").

## Build

`rrxp_version.py`: `1.4.9`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
