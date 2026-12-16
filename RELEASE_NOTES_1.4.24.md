# RRXP Communicator 1.4.24

Release date: 2026-12-16

## Engine starts automatically after launch

- When `rrxp_gui.exe` starts, the Dashboard shows **Engine starts automatically in 30 s** with a countdown.
- **Start now** starts the engine at once; **Cancel** stops the countdown and leaves the engine off. Pressing the
  normal **Start** or **Stop** button also ends the countdown.
- Settings > **Dashboard (GUI)**:
  - **Start the engine automatically after launch** (`[gui] auto_start`, default `yes`)
  - **Automatic start delay (s)** (`[gui] auto_start_delay`, default `30`, `0` = at once, max 600)
- An existing INI without these keys gets the default: on, 30 s.
- After an in-app update the GUI is restarted with `--autostart` and the engine still starts at once, without countdown.
- The Log page shows when the countdown begins, is cancelled, and when the automatic start happened.

## Windows 7

Same change in 1.4.24-win7.1.

## Build

`rrxp_version.py`: `1.4.24`, 2026-12-16. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
