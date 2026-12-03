# RRXP Communicator 1.4.4

Release date: 2026-12-03

## Tidier dashboard

- The **Audio output** card is no longer on the dashboard. It is still on the Settings page.
- The **2nd VFO / Tune 2nd** field under the rig frequency is removed. To tune VFO B, click the VFO B box to make it
  active and use **Tune**.
- The Rig card has three rows: **Tune**, **Mode** and **Band**. The mode, VFO and backend indicators are in the card header.
- The **Open SDR on the 2nd VFO** buttons are now in the **Quick open** card.
- Start, Stop and Restart are on one line with the engine status on the right.

## Updating from 1.4.3

Installed 1.4.2 and 1.4.3 GUIs show an update notice on the dashboard at start. Click **Download and verify**, then
**Install and restart**. Your INI, bookmarks and receiver lists are kept.

## Compatibility

No INI or protocol changes; unchanged from 1.4.3.

## Build

`rrxp_version.py`: `1.4.4`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
