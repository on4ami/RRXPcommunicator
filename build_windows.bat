@echo off
rem RRXP communicator - build. Arguments are passed on, e.g. build_windows.bat -Clean
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1" %*
if errorlevel 1 (echo. & echo BUILD FAILED & pause & exit /b 1)
