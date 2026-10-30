@echo off
rem RRXP communicator - final sanitized release. Options: -NoBuild  -NoSource
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_release.ps1" %*
exit /b %errorlevel%
