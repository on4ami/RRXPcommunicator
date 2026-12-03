# RRXP Communicator 1.4.7

Release date: 2026-12-03

## VFO frames follow the rig

- **Green frame** = the VFO the rig receives on (RX).
- **Red frame** = the VFO the rig transmits on (TX).
- RX and TX on the same VFO: green frame with a red outer ring.
- Before, the green frame followed the ACTIVE VFO (the one RRXP communicator tunes), so with RX on VFO B that VFO
  had no frame. The green ACTIVE badge still shows the active VFO.

## In-app update in one click

- **Download and install** now does everything: download, SHA-256 check, installation and restart. No more
  confirmation dialogs.
- The restart no longer hangs. The old GUI stops its engine and always exits. The update helper waits for the old
  GUI, its engine and its WebView2 browser processes, closes them if they do not stop within 20 seconds, and only
  then starts the new GUI.

**Updating from 1.4.6:** that update still runs the 1.4.6 code, so you may get the old confirmation questions, and the
restart may hang once more. If it hangs, close RRXP communicator in Task Manager and start it again. From 1.4.7 on,
updates use the new one-click path.

## Compatibility

No INI or protocol changes.

## Build

`rrxp_version.py`: `1.4.7`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
