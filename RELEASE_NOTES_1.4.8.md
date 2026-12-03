# RRXP Communicator 1.4.8

Release date: 2026-12-03

## Fix: GUI "Not Responding" at start

Some starts of the GUI hung: the window showed "(Not Responding)", the sidebar said "version ?", the VFOs showed
dashes and Quick open was empty.

Cause: pywebview builds the JavaScript bridge by walking every public attribute of the GUI's API object. That
included the main window itself and its .NET form, with thousands of properties. While the window was still being set
up, that walk could block it. The API object now only shows its methods to pywebview.

## Installing when the GUI hangs

The in-app updater cannot run while the GUI hangs. Close RRXP communicator in Task Manager (all `rrxp_gui.exe`
processes), unzip `RRXP_communicator_1.4.8.zip` and copy `rrxp_gui.exe` and `rrxp_communicator.exe` over the
installed ones (or run `install_gui.bat`). Your settings are kept.

## Also in this version

Everything from 1.4.7 (RX/TX frames, one-click update). No INI or protocol changes.

## Build

`rrxp_version.py`: `1.4.8`, 2026-12-03. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
