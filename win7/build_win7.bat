@echo off
rem RRXP communicator - Windows 7 edition build (needs Python 3.8.10 32-bit). Options: -Clean -NoGui -NoZip
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_win7.ps1" %*
exit /b %errorlevel%
