@echo off
setlocal EnableExtensions
rem ==========================================================================
rem  RRXP communicator - Windows 7 edition - installer for the target PC
rem  Pure batch + VBScript: works on a stock Windows 7 (PowerShell 2.0).
rem
rem    install_win7.bat                    install to %LOCALAPPDATA%\RRXP_communicator
rem    install_win7.bat D:\RRXP            other folder
rem    install_win7.bat D:\RRXP firewall   + inbound firewall rule (as administrator,
rem                                        only when other PCs must connect)
rem    install_win7.bat uninstall          remove program folder and shortcuts
rem
rem  An existing rrxp_communicator.ini is never overwritten (new defaults are
rem  saved as rrxp_communicator.ini.new).
rem ==========================================================================
cd /d "%~dp0"
set "TARGET=%LOCALAPPDATA%\RRXP_communicator"
if "%LOCALAPPDATA%"=="" set "TARGET=%USERPROFILE%\RRXP_communicator"
set "FIREWALL="
if /i "%~1"=="uninstall" goto :uninstall
if not "%~1"=="" set "TARGET=%~1"
if /i "%~2"=="firewall" set "FIREWALL=1"

set "PROGRAMS=%APPDATA%\Microsoft\Windows\Start Menu\Programs"
set "DESKTOP=%USERPROFILE%\Desktop"

if not exist "rrxp_communicator.exe" (
    echo [install] ERROR: rrxp_communicator.exe not found next to this script
    exit /b 1
)
echo [install] installing to %TARGET%
taskkill /im rrxp_communicator.exe /f >nul 2>&1
taskkill /im rrxp_gui.exe /f >nul 2>&1
if not exist "%TARGET%" mkdir "%TARGET%"
if errorlevel 1 ( echo [install] ERROR: cannot create %TARGET% & exit /b 1 )

copy /y "rrxp_communicator.exe" "%TARGET%\" >nul
if exist "rrxp_gui.exe" copy /y "rrxp_gui.exe" "%TARGET%\" >nul
for %%F in (rrxp_communicator.ico VERSION.txt README_WIN7.txt CHANGELOG_WIN7.txt README.txt README_GUI.txt README_HRD_IP.txt CHANGELOG.txt) do (
    if exist "%%F" copy /y "%%F" "%TARGET%\" >nul
)
if exist "userscripts" xcopy /e /i /y /q "userscripts" "%TARGET%\userscripts" >nul

if exist "%TARGET%\rrxp_communicator.ini" (
    copy /y "rrxp_communicator.default.ini" "%TARGET%\rrxp_communicator.ini.new" >nul
    echo [install] kept your rrxp_communicator.ini - new defaults in rrxp_communicator.ini.new
) else (
    copy /y "rrxp_communicator.default.ini" "%TARGET%\rrxp_communicator.ini" >nul
)

cscript //nologo "%~dp0make_shortcut.vbs" "%PROGRAMS%\RRXP communicator.lnk" "%TARGET%\rrxp_communicator.exe" "%TARGET%" "RRXP communicator (Windows 7 edition)"
cscript //nologo "%~dp0make_shortcut.vbs" "%DESKTOP%\RRXP communicator.lnk" "%TARGET%\rrxp_communicator.exe" "%TARGET%" "RRXP communicator (Windows 7 edition)"
if exist "%TARGET%\rrxp_gui.exe" (
    cscript //nologo "%~dp0make_shortcut.vbs" "%PROGRAMS%\RRXP communicator GUI.lnk" "%TARGET%\rrxp_gui.exe" "%TARGET%" "RRXP communicator control panel"
    cscript //nologo "%~dp0make_shortcut.vbs" "%DESKTOP%\RRXP communicator GUI.lnk" "%TARGET%\rrxp_gui.exe" "%TARGET%" "RRXP communicator control panel"
)
echo [install] shortcuts created

if defined FIREWALL (
    netsh advfirewall firewall delete rule name="RRXP communicator" >nul 2>&1
    netsh advfirewall firewall add rule name="RRXP communicator" dir=in action=allow program="%TARGET%\rrxp_communicator.exe" profile=private >nul
    if errorlevel 1 (
        echo [install] firewall rule NOT added - run this script as administrator
    ) else (
        echo [install] firewall rule added ^(Private profile^)
    )
)

echo [install] done. Version check:
"%TARGET%\rrxp_communicator.exe" --version
if errorlevel 1 (
    echo.
    echo [install] The program did not start. On Windows 7 SP1 install these updates first:
    echo           KB2533623 ^(DLL loading^) and KB2999226 ^(Universal C Runtime^)
)
exit /b 0

:uninstall
if not "%~2"=="" set "TARGET=%~2"
taskkill /im rrxp_communicator.exe /f >nul 2>&1
taskkill /im rrxp_gui.exe /f >nul 2>&1
del /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\RRXP communicator.lnk" >nul 2>&1
del /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\RRXP communicator GUI.lnk" >nul 2>&1
del /q "%USERPROFILE%\Desktop\RRXP communicator.lnk" >nul 2>&1
del /q "%USERPROFILE%\Desktop\RRXP communicator GUI.lnk" >nul 2>&1
if exist "%TARGET%" rmdir /s /q "%TARGET%"
echo [install] removed %TARGET% and shortcuts
exit /b 0
