# RRXP Communicator 1.4.31

Release date: 2026-12-22

## Ignore frequencies outside the IARU band plan

- New option in Settings > **Rig connection** (`[rig] iaru_bandplan`, command line `--iaru-bandplan`):
  `off` (default), or your IARU region `1` (Europe, Africa, Middle East), `2` (Americas) or `3` (Asia, Pacific).
- With a region chosen, a request to tune the rig (VFO A or B) outside the amateur bands is ignored, together with
  the mode that comes with it. An SDR page tuned to a broadcast station no longer takes the rig along.
- Applies to SDR and RRXP pages, DX spots, Dashboard tuning, rigctld programs (WSJT-X, loggers) and N1MM+.
- The dials of the rig, TMate2 and RC-28 are not limited, and the rig's own frequency is always shown.
- The Log page shows the ignored frequency once per excursion; the GUI shows a message.
- Region 1 HF limits (kHz): 1810-2000, 3500-3800, 5351.5-5366.5, 7000-7200, 10100-10150, 14000-14350,
  18068-18168, 21000-21450, 24890-24990, 28000-29700. LF/MF and VHF/UHF bands are included too.
- An existing INI gets the new key with the value `off`; restart the engine after a change.

## Windows 7

Same change in 1.4.31-win7.1.

## Build

`rrxp_version.py`: `1.4.31`, 2026-12-22. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
