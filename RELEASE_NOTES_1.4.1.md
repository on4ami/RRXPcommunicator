# RRXP Communicator 1.4.1

Release date: 2026-11-29

## QSO logging: N1MM XML format

- `POST /wsjtx-log` accepts a new field `format`:
  - `wsjtx` (default): WSJT-X UDP type 5 *QSO Logged* + type 12 *Logged ADIF* — Log4OM, JTAlert, GridTracker,
    HRD Logbook port 2233 ("UDP9/ADIF").
  - `n1mm`: N1MM Logger+ `<contactinfo>` XML, as WSJT-X sends with "N1MM Logger+ Broadcasts" —
    HRD Logbook port 2333 ("UDP5/ADIF-XML"), N1MM Logger+.
  - `both`: all three datagrams.
- Fix for HRD Logbook: its QSO Forwarding port 2333 only accepts the N1MM XML; the binary WSJT-X messages of 1.4.0
  were silently ignored there.
- The log line shows the format and the number of datagrams sent.

## Compatibility

Unchanged from 1.4.0; requests without `format` behave as before (`wsjtx`). The format is chosen in the RRXPV2 profile
("On this PC").

## Build

`rrxp_version.py`: `1.4.1`, 2026-11-29. Rebuild with `build_windows.ps1`.
