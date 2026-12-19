@echo off
rem RRXP communicator - single installer release\RRXP_communicator_Setup_<version>.exe. Options: -Rebuild  -NoBuild
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_installer.ps1" %*
if errorlevel 1 (echo. & echo INSTALLER BUILD FAILED & pause & exit /b 1)
