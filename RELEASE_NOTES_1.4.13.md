# RRXP Communicator 1.4.13

Release date: 2026-12-03

## Engine keeps running after an in-app update

The in-app update stops the engine, installs the new version and starts the GUI again, but the new GUI was started
without `--autostart`. The engine stayed stopped, so everything on port 8765 (the Browser-script install page,
`/freq` for the browser sync script) gave "unable to connect".

The GUI now restarts with `--autostart` when the engine was running before the update.

## Browser-script install page always opens

**Tools & help > Browser-script install page** now starts the engine first when it is not running, waits until its
web server answers, and then opens the page. If the engine cannot start (for example a port in use), the reason is
shown instead of a browser error.

## Build

`rrxp_version.py`: `1.4.13`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
