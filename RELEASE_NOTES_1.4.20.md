# RRXP Communicator 1.4.20

Release date: 2026-12-08

## Zoom in the built-in browser

- **Ctrl +** / **Ctrl -** (also the numeric keypad + and -) zoom a browser window in and out in steps
  (25 % ... 500 %, the same steps as Edge/Chrome); **Ctrl 0** goes back to 100 %.
- **Ctrl + mouse wheel** keeps working.
- The zoom level is remembered **per site** (in `rrxp_gui_windows.json`, beside the window positions) and is used
  again the next time that site is opened, also in the 2nd-VFO window.
- Why the keys did nothing before: pywebview turns the WebView2 browser shortcut keys off, and that includes the zoom
  keys. Those shortcuts stay off (F5, Ctrl+F, Ctrl+P keep going to the page); only the zoom keys are handled by
  RRXP communicator itself.

## Windows 7

Same change in 1.4.20-win7.1.

## Build

`rrxp_version.py`: `1.4.20`, 2026-12-08. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
