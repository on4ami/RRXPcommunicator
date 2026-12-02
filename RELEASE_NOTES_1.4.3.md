# RRXP Communicator 1.4.3

Release date: 2026-12-02

## WinKeyer without choosing the COM port every time

The built-in browser (Edge WebView2) does not keep a Web Serial permission between starts. Because of that, the
RRXPV2 page (for example https://k9ay.rrxp.be) asked for the WinKeyer COM port again every time.

From 1.4.3 on, RRXP communicator can open the WinKeyer itself:

- New INI section `[winkeyer]`, also on the Settings page (card **WinKeyer**):
  - `port` = the WinKeyer COM port, for example `COM5`. Empty = off (the browser asks for the port, as before).
  - `allowed_origins` = pages that may use the WinKeyer (default `https://*.rrxp.be`, every rrxp.be site; `https://*.domain` wildcards work for any domain). The `[wsrigctl]`
    `allowed_origins` are always allowed too.
- The communicator offers the port as a WebSocket on the CAT port: `ws://127.0.0.1:4531/winkeyer`
  (raw WinKeyer bytes both ways, one page at a time, baud 1200 or 9600).
- `rrxp_gui.exe` adds a small script to every built-in browser window before the page loads. It gives the page a
  virtual serial port connected to that WebSocket, so the page's **Connect** button works without a port picker.

After setting the port: **Save + restart engine**, then reopen the page in the built-in browser.

Only the built-in browser gets the virtual port. In an external Chrome/Edge nothing changes.

## Build

`rrxp_version.py`: `1.4.3`, 2026-12-02. Rebuild with `build_windows.ps1`.
