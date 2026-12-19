cd "D:\RRXPcommunicator"

#powershell -ExecutionPolicy Bypass -File .\completeBuild.ps1

.\build_windows.bat
.\build_gui.bat
.\install.bat
.\install_gui.bat
.\make_share.bat
.\make_installer.bat
