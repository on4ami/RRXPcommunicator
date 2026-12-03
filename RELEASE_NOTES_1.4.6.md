# RRXP Communicator 1.4.6

Release date: 2026-12-03

## RX and TX per VFO on the dashboard

- The Rig card shows an **RX** badge (blue) and a **TX** badge (red) on the VFO they are assigned to. The green
  **ACTIVE** badge still marks the VFO that RRXP communicator tunes.
- The receive VFO now comes from the rig. With OmniRig this is the `Vfo` value (VfoAA/AB/BA/BB), for example from
  `FR;FT;` in the FTDX-9000 rig file. With RX on VFO B the RX badge is on VFO B. When the rig file does not report it,
  the RX badge follows the active VFO, as before.
- `GET /vfos` also returns `rx_vfo` and `rx_known`.

## Mode per VFO

- Each VFO box shows its mode. The receive VFO's mode is highlighted. The other VFO shows the last mode seen while it
  was the receive VFO (dimmed).
- The Mode row shows which VFO the mode buttons change (the receive VFO).

## Compatibility

No INI changes. Other backends than OmniRig report no RX VFO yet; there the RX badge follows the active VFO.

## Build

`rrxp_version.py`: `1.4.6`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
