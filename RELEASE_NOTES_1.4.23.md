# RRXP Communicator 1.4.23

Release date: 2026-12-16

## New default bookmarks

- The Browser tab now starts with **K9AY** (https://k9ay.rrxp.be), **Beverages** (https://beverages.rrxp.be) and
  **WebSDR Twente**. K9AY and Beverages are RRXP pages (CAT WebSocket), so no sync script is injected.
- **RRXP receiver** (bev.rrxp.be:2305), **Web-888 OO7P** and **Web-888 local** are no longer defaults.
- An existing `rrxp_gui_bookmarks.json` is updated **once**: K9AY and Beverages are added at the top and the three
  old defaults are removed when their name and URL are unchanged. Own bookmarks stay. What was done is kept in
  `rrxp_gui_bookmarks_seen.json`, so a bookmark you delete or add back later stays the way you left it.
- The receiver list (Receivers tab) is not changed.

## Windows 7

Same change in 1.4.23-win7.1.

## Build

`rrxp_version.py`: `1.4.23`, 2026-12-16. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
