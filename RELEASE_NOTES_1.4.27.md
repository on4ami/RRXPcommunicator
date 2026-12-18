# RRXP Communicator 1.4.27

Release date: 2026-12-18

## Rotator for the K9AY / Beverages pages

A logger or rotator program can now turn **RRXP communicator** like a rotator. The K9AY or Beverages
page in the built-in browser then switches to the receive direction closest to the heading.

- In your program, add a rotator:
  - **Hamlib rotctld (TCP)**: host `127.0.0.1`, port `4533`, or
  - **PstRotator (UDP)**: host `127.0.0.1`, port `12000` (`AZ?` is answered on port `12001`).
- Open https://beverages.rrxp.be or https://k9ay.rrxp.be in the built-in browser. Each heading selects
  the closest direction: Beverages has 8 directions (every 45°), K9AY 4 (every 90°). Only the directions
  enabled on the site are used. The frequency and mode stay as they are.
- The program reads back the direction the page really listens on (rotctld `p`, PstRotator `AZ?`),
  also after you click another direction on the page yourself.
- Settings > **Rotator**: on/off, ports, bind address. INI section `[rotator]`; it is on by default, also
  when your INI has no `[rotator]` section yet.
- If the rig backend is Hamlib rigctld on 127.0.0.1:4533 (its default), the rotctld server stays off;
  set `[rotator] rotctld_port` to another port.
- Only in the built-in browser (rrxp_gui.exe), not in an external Chrome/Edge.

## Windows 7

Same change in 1.4.27-win7.1.

## Build

`rrxp_version.py`: `1.4.27`, 2026-12-18. New module `rrxp_rotator.py` is in the build, spec and release
lists. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
