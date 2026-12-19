# RRXP Communicator 1.4.29

Release date: 2026-12-19

## One installer

`RRXP_communicator_Setup_1.4.29.exe` installs everything in one go, instead of unzipping and running
`install.bat` and `install_gui.bat`:

- GUI (`rrxp_gui.exe`) and console program (`rrxp_communicator.exe`), documentation and the browser script
  in `%LOCALAPPDATA%\RRXP_communicator`. No administrator rights needed. This is the same folder as
  before, so an existing installation is upgraded and the in-app updater keeps working.
- An existing `rrxp_communicator.ini` is never overwritten, and stays when you uninstall.
- Start menu group (GUI, console, Installation Guide, uninstall) and an optional desktop shortcut. The
  shortcuts made by the old `install.bat` / `install_gui.bat` are removed.
- The Edge WebView2 runtime is installed only when it is missing.
- Optional: Windows firewall rule for other PCs on the network (asks for administrator rights only
  then).
- A running GUI or engine is closed before the files are copied.
- Uninstall via Settings > Apps > RRXP communicator.
- Dutch and English.

The zip with `install.bat` stays available. The program itself is unchanged from 1.4.28.

Windows shows a SmartScreen warning for the setup because it is not code-signed: click
"More info" > "Run anyway".

## Build

`make_installer.bat` builds `release\RRXP_communicator_Setup_<version>.exe` from `rrxp_setup.iss`
(Inno Setup 6.3+, installed with winget when missing). It builds the EXEs first when they are missing
or older than the source. `make_release.bat` now builds it too (`-NoInstaller` to skip).

## Windows 7

No change: the setup needs Windows 10/11. The Win7 edition keeps `install_win7.bat`.
