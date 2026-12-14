# RRXP Communicator 1.4.22

Release date: 2026-12-14

## Hard refresh in the built-in browser

- **Ctrl+F5** and **Ctrl+Shift+R** reload the page in a browser window and **ignore the cache**, like a hard refresh
  in Edge/Chrome. Use it when a site (e.g. an RRXP page) was updated but the window still shows the old page or script.
- New button on the **Browser** tab: **Hard refresh open windows** does the same for every open browser window
  (main and 2nd-VFO windows).
- Plain **F5** is not taken: it keeps going to the page (contest F-keys), like the other browser shortcuts.
- How: WebView2 DevTools call `Page.reload` with `ignoreCache`; if that is not available, a normal reload is done and
  the log says so.

## Windows 7

Same change in 1.4.22-win7.1.

## Build

`rrxp_version.py`: `1.4.22`, 2026-12-14. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
