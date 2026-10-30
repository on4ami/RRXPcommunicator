@echo off
rem RRXP communicator - install on this PC. Options: -Target D:\RRXP  -Firewall  -Uninstall
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_rrxp.ps1" %*
exit /b %errorlevel%
