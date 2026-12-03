# RRXP Communicator 1.4.10

Release date: 2026-12-03

## Quick open: left-click = VFO A, right-click = VFO B

The dashboard's Quick open card now has a single row of bookmark buttons:

- **left-click** opens the SDR page tracking **VFO A**
- **right-click** opens the SDR page tracking **VFO B**

The separate "Open SDR on the 2nd VFO" row is gone. The choice is made at the moment you click: if VFO B is
the active VFO, a left-click opens the page as the 2nd-VFO window (tracking VFO A) and a right-click as the
normal window (tracking VFO B).

The Bookmarks page keeps its Open / 2nd VFO / External buttons.

## Browser-script install page

The "Browser-script install page" button moved from Quick open to **Tools & help > Documents & folders**
(it replaces the "Tampermonkey script install page" button there, same page).

## Build

`rrxp_version.py`: `1.4.10`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
