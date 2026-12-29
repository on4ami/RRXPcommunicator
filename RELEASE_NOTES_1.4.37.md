# RRXP Communicator 1.4.37

Release date: 2026-12-29

## Zoom with Ctrl+Shift+mouse wheel in the built-in browser

- **Ctrl + Shift + mouse wheel** zooms a browser window in and out, in the same steps as Ctrl + / Ctrl -.
- **Ctrl + mouse wheel** alone no longer zooms; it scrolls the page like the wheel without Ctrl.
- **Ctrl +**, **Ctrl -** and **Ctrl 0** are unchanged, and the zoom level is still remembered per site.
- How: WebView2's own wheel zoom (`IsZoomControlEnabled`) is turned off, and a small script in every page sends
  Ctrl+Shift+wheel steps to the GUI. Inside an embedded frame (iframe) of a page Ctrl+Shift+wheel does not zoom;
  use Ctrl + / Ctrl - there.

## Windows 7

Same change in 1.4.37-win7.1.

## Build

`rrxp_version.py`: `1.4.37`, 2026-12-29. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
