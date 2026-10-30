@echo off
rem RRXP communicator GUI - build. Run after build_windows.bat. Option: -Clean
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_gui.ps1" %*
if errorlevel 1 (echo. & echo GUI BUILD FAILED & pause & exit /b 1)
