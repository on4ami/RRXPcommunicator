; RRXP communicator - single Windows installer (Inno Setup 6.3 or newer)
;
; Build with make_installer.bat (it finds ISCC, passes the version and
; downloads the WebView2 bootstrapper). By hand:
;     ISCC.exe /DAppVersion=1.4.29 /Orelease rrxp_setup.iss
;
; Output: release\RRXP_communicator_Setup_<version>.exe
;
; What the setup does on the target PC (no administrator rights needed):
;   * installs rrxp_gui.exe + rrxp_communicator.exe, docs and the browser
;     script to %LOCALAPPDATA%\RRXP_communicator (same folder as install.bat
;     and the in-app updater, so existing installs are simply upgraded)
;   * keeps an existing rrxp_communicator.ini (never overwritten, never removed);
;     only missing sections / keys and the required [wsrigctl] allowed_origins
;     entries are added (rrxp_gui.exe --upgrade-ini, rrxp_ini_upgrade.py)
;   * Start menu group + optional desktop shortcut, removes the old
;     install.bat / install_gui.bat shortcuts
;   * installs the Edge WebView2 runtime only when it is missing
;   * optional Windows firewall rule (asks for administrator rights only then)
;   * stops a running GUI / engine before copying, uninstall via
;     Settings > Apps

#ifndef AppVersion
  #error Pass the version: ISCC /DAppVersion=x.y.z rrxp_setup.iss (or use make_installer.bat)
#endif

#define AppName       "RRXP communicator"
#define AppPublisher  "ON4AMI"
#define AppURL        "https://github.com/on4ami/RRXPcommunicator"
#define GuiExe        "rrxp_gui.exe"
#define EngineExe     "rrxp_communicator.exe"
#define WebView2Setup "installer\MicrosoftEdgeWebview2Setup.exe"

[Setup]
; never change AppId: it ties upgrades and the uninstaller together
AppId={{6F1C2E7A-3B8D-4C5E-9A41-52D7B0E8C9F3}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} setup
; per-user install in the folder the in-app updater already uses
PrivilegesRequired=lowest
DefaultDirName={localappdata}\RRXP_communicator
DisableDirPage=auto
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
UsePreviousTasks=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=release
OutputBaseFilename=RRXP_communicator_Setup_{#AppVersion}
SetupIconFile=rrxp_communicator.ico
UninstallDisplayIcon={app}\{#GuiExe}
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
; running programs are stopped in [Code] (the engine is a console program the
; Restart Manager cannot close cleanly)
CloseApplications=no
RestartApplications=no

[Languages]
Name: "nl"; MessagesFile: "compiler:Languages\Dutch.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
nl.DesktopIcon=Snelkoppeling op het bureaublad
en.DesktopIcon=Desktop shortcut
nl.Firewall=Windows-firewall openen voor andere pc's in het netwerk (vraagt beheerdersrechten)
en.Firewall=Open the Windows firewall for other PCs on the network (asks for administrator rights)
nl.ExtraTasks=Extra:
en.ExtraTasks=Extra:
nl.ConsoleLink=RRXP communicator (console)
en.ConsoleLink=RRXP communicator (console)
nl.GuideLink=Installatiehandleiding
en.GuideLink=Installation Guide
nl.WebView2Msg=Microsoft Edge WebView2 Runtime installeren...
en.WebView2Msg=Installing the Microsoft Edge WebView2 Runtime...
nl.FirewallMsg=Firewallregel toevoegen...
en.FirewallMsg=Adding the firewall rule...
nl.IniMsg=Instellingen bijwerken (je eigen waarden blijven)...
en.IniMsg=Updating settings (your own values are kept)...
nl.LaunchGui=RRXP communicator nu starten
en.LaunchGui=Start RRXP communicator now
nl.NoWebView2=De Microsoft Edge WebView2 Runtime is niet gevonden.%n%nInstalleer hem later via https://go.microsoft.com/fwlink/p/?LinkId=2124703, anders opent RRXP communicator niet.
en.NoWebView2=The Microsoft Edge WebView2 Runtime was not found.%n%nInstall it later from https://go.microsoft.com/fwlink/p/?LinkId=2124703, otherwise RRXP communicator will not open.

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "firewall"; Description: "{cm:Firewall}"; GroupDescription: "{cm:ExtraTasks}"; Flags: unchecked

[InstallDelete]
; shortcuts made by the old install.bat / install_gui.bat
Type: files; Name: "{userprograms}\RRXP communicator.lnk"
Type: files; Name: "{userprograms}\RRXP communicator GUI.lnk"
Type: files; Name: "{userprograms}\RRXP communicator - Installation Guide.lnk"
Type: files; Name: "{userdesktop}\RRXP communicator.lnk"
Type: files; Name: "{userdesktop}\RRXP communicator GUI.lnk"

[Files]
Source: "dist\{#GuiExe}";    DestDir: "{app}"; Flags: ignoreversion
Source: "dist\{#EngineExe}"; DestDir: "{app}"; Flags: ignoreversion
; the shipped (sanitized) defaults, only when there is no INI yet; kept on uninstall
Source: "rrxp_communicator.default.ini"; DestDir: "{app}"; DestName: "rrxp_communicator.ini"; Flags: onlyifdoesntexist uninsneveruninstall
; the defaults themselves: an existing INI gets missing sections / keys from it ([Run] --upgrade-ini)
Source: "rrxp_communicator.default.ini"; DestDir: "{app}"; Flags: ignoreversion
Source: "rrxp_communicator.ico";  DestDir: "{app}"; Flags: ignoreversion
Source: "README.txt";             DestDir: "{app}"; Flags: ignoreversion
Source: "README_GUI.txt";         DestDir: "{app}"; Flags: ignoreversion
Source: "README_HRD_IP.txt";      DestDir: "{app}"; Flags: ignoreversion
Source: "CHANGELOG.txt";          DestDir: "{app}"; Flags: ignoreversion
Source: "RELEASE_NOTES_{#AppVersion}.md"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "RRXP_communicator_Installation_Guide.docx"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "RRXP Communicator what is.docx";            DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "userscripts\rrxp_sdr_sync.user.js"; DestDir: "{app}\userscripts"; Flags: ignoreversion
#if FileExists(SourcePath + WebView2Setup)
Source: "{#WebView2Setup}"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsWebView2
#endif

[Icons]
Name: "{group}\{#AppName}";      Filename: "{app}\{#GuiExe}";    WorkingDir: "{app}"; Comment: "RRXP communicator control panel"
Name: "{group}\{cm:ConsoleLink}"; Filename: "{app}\{#EngineExe}"; WorkingDir: "{app}"; Comment: "RRXP communicator engine in a console window"
Name: "{group}\{cm:GuideLink}";  Filename: "{app}\RRXP_communicator_Installation_Guide.docx"; Check: GuideInstalled
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#GuiExe}";   WorkingDir: "{app}"; Tasks: desktopicon

[Run]
#if FileExists(SourcePath + WebView2Setup)
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "{cm:WebView2Msg}"; Flags: waituntilterminated; Check: NeedsWebView2
#endif
Filename: "{cmd}"; Parameters: "/c netsh advfirewall firewall delete rule name=""RRXP communicator"" >nul 2>&1 & netsh advfirewall firewall add rule name=""RRXP communicator"" dir=in action=allow program=""{app}\{#EngineExe}"" profile=private enable=yes & netsh advfirewall firewall add rule name=""RRXP communicator"" dir=in action=allow program=""{app}\{#GuiExe}"" profile=private enable=yes"; StatusMsg: "{cm:FirewallMsg}"; Verb: "runas"; Flags: shellexec runhidden waituntilterminated; Tasks: firewall
; existing INI: add missing settings, the user's own values stay (backup rrxp_communicator.ini.before-<version>)
Filename: "{app}\{#GuiExe}"; Parameters: "--upgrade-ini"; WorkingDir: "{app}"; StatusMsg: "{cm:IniMsg}"; Flags: runhidden waituntilterminated
Filename: "{app}\{#GuiExe}"; WorkingDir: "{app}"; Description: "{cm:LaunchGui}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/c netsh advfirewall firewall delete rule name=""RRXP communicator"""; Verb: "runas"; Flags: shellexec runhidden waituntilterminated; Tasks: firewall; RunOnceId: "DelFirewall"

[UninstallDelete]
; files the program writes next to itself (the INI and logs stay)
Type: files; Name: "{app}\rrxp_communicator.ini.new"

[Code]
const
  WebView2Guid = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function WebView2Version(Root: Integer; const Key: String): String;
begin
  if not RegQueryStringValue(Root, Key + WebView2Guid, 'pv', Result) then
    Result := '';
end;

function WebView2Installed: Boolean;
var
  V: String;
begin
  V := WebView2Version(HKLM64, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\');
  if (V = '') or (V = '0.0.0.0') then
    V := WebView2Version(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\');
  if (V = '') or (V = '0.0.0.0') then
    V := WebView2Version(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\');
  Result := (V <> '') and (V <> '0.0.0.0');
end;

function NeedsWebView2: Boolean;
begin
  Result := not WebView2Installed;
end;

function GuideInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\RRXP_communicator_Installation_Guide.docx'));
end;

procedure StopRrxp;
var
  Code: Integer;
begin
  { the GUI first (it owns the engine child process), then a console engine }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM rrxp_gui.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM rrxp_communicator.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(1000);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRrxp;
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  { [Run] has finished here: still no WebView2 means it was not bundled or failed }
  if (CurStep = ssPostInstall) and NeedsWebView2 and not WizardSilent then
    MsgBox(CustomMessage('NoWebView2'), mbInformation, MB_OK);
end;

function InitializeUninstall: Boolean;
begin
  StopRrxp;
  Result := True;
end;
