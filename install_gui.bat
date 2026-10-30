@echo off
rem RRXP communicator GUI - install rrxp_gui.exe + shortcuts. Options: -Target D:\RRXP
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_gui_shortcut.ps1" %*
exit /b %errorlevel%
