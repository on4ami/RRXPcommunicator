# RRXP Communicator 1.4.2

Release date: 2026-12-01

## QSO logging: QTH of the other station

- `POST /wsjtx-log` accepts a new field `qth`. It is sent as `<qth>` in the ADIF record (WSJT-X type 12) and in the
  N1MM Logger+ contactinfo XML. The WSJT-X type 5 message has no QTH field, so it is unchanged.
- `name` and `grid` (locator) were already supported; the RRXPV2 WinKeyer panel now has fields for name, QTH and
  locator, which can also be filled in by right-clicking a word in the CW decoder.

## In-app updates

- The GUI checks GitHub for a newer stable release in the background and shows
  an update notice on the Dashboard.
- Downloaded release ZIPs are checked against GitHub's published SHA-256 asset
  digest before installation.
- Installation starts only after confirmation and preserves the user's INI,
  bookmarks, and receiver lists.
- The GUI and console executables can be updated together. A separate console
  installation folder can be selected and remembered.

## Compatibility

Unchanged from 1.4.1; requests without `qth` behave as before.

## Build

`rrxp_version.py`: `1.4.2`, 2026-12-01. Rebuild with `build_windows.ps1`.
