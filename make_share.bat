@echo off
rem RRXP communicator - build a zip to share. Option: -Source (add source files)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_share.ps1" %*
exit /b %errorlevel%
