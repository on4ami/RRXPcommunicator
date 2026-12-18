# RRXP Communicator 1.4.26

Release date: 2026-12-18

## One "Autostart" setting

- Settings > **Dashboard (GUI)** > **Autostart**: the number of seconds after launch before the engine starts.
  `30` is the default, `0` starts at once, `off` never starts it automatically.
- INI: `[gui] autostart = 30`. It replaces `auto_start` and `auto_start_delay` from 1.4.24; an INI that still
  has those keys and no `autostart` keeps working.
- The field shows 30 when your INI has no value yet, so the current delay is always visible.
- The Dashboard countdown with **Start now** / **Cancel** is unchanged.

## Windows 7

Same change in 1.4.26-win7.1.

## Build

`rrxp_version.py`: `1.4.26`, 2026-12-18. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
