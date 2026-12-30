# RRXP Communicator 1.4.39

Release date: 2026-12-30

## Quick open in the external browser

On the Dashboard, in the Quick open card:

- **Ctrl + left-click** opens the link in the external browser on **VFO A**
- **Ctrl + right-click** opens the link in the external browser on **VFO B**

Clicks without Ctrl are unchanged (built-in browser). The external browser is the one chosen in
Settings > External browser.

Following the rig in the external browser needs the RRXP sync script in Tampermonkey. The script follows the active
VFO; for the other VFO the address gets `?rrxp_vfo=2`. As with a click without Ctrl, the choice is made at the moment
you click. The website logins and sound card choice of the built-in browser do not apply there, and the K9AY and
Beverages pages always follow the active VFO.

## Windows 7

Same change in 1.4.39-win7.1.

## Build

`rrxp_version.py`: `1.4.39`, 2026-12-30. Rebuild with `completeBuild.ps1` or `make_release.ps1`.
