# RRXP Communicator 1.4.5

Release date: 2026-12-03

## In-app update fix

Updating from the dashboard (1.4.3 -> 1.4.4) installed the new files, but the automatic restart failed with:

    Failed to load Python DLL '...\AppData\Local\Temp\_MEIxxxx\python313.dll'

The update helper inherited the PyInstaller settings of the old GUI, so the new `rrxp_gui.exe` looked for its
files in the old, already deleted temporary folder. The helper and the restarted GUI now start with a clean
environment, so the restart works.

**If you saw this error:** click OK and start RRXP communicator again from its shortcut. The update itself was
installed.

The update from 1.4.4 to 1.4.5 still runs the 1.4.4 helper, so you may see the error once more. Click OK and start
RRXP communicator again. Updates from 1.4.5 on restart normally.

## Also in this version

Everything from 1.4.4 (tidier dashboard). No INI or protocol changes.

## Build

`rrxp_version.py`: `1.4.5`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
