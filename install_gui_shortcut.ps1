<#  RRXP communicator GUI - installs rrxp_gui.exe and adds Start menu + desktop shortcuts.
    Works from the release folder or the source folder (takes the NEWEST of
    rrxp_gui.exe and dist\rrxp_gui.exe). Does not need install.bat first.
    Default install folder: %LOCALAPPDATA%\RRXP_communicator  #>
param([string]$Target = (Join-Path $env:LOCALAPPDATA "RRXP_communicator"))
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
function Info($m) { Write-Host "[install] $m" -ForegroundColor Cyan }

$src = @("rrxp_gui.exe", "dist\rrxp_gui.exe") | Where-Object { Test-Path $_ } |
       Sort-Object { (Get-Item $_).LastWriteTime } -Descending | Select-Object -First 1
if (-not $src) { throw "rrxp_gui.exe not found here or in dist\ - run build_gui.bat first" }
$src = (Resolve-Path $src).Path

if (-not (Test-Path $Target)) { New-Item -ItemType Directory -Force -Path $Target | Out-Null; Info "created $Target" }
Get-Process rrxp_gui -ErrorAction SilentlyContinue | ForEach-Object {
    Info "stopping running GUI (pid $($_.Id))"; $_ | Stop-Process -Force
}
Start-Sleep -Milliseconds 500
Copy-Item -Force $src $Target
Info "copied $src"

# first install: INI (an existing INI is never overwritten) and helper files
$ini = Join-Path $Target "rrxp_communicator.ini"
if (-not (Test-Path $ini)) {
    $base = @("rrxp_communicator.ini", "rrxp_communicator.default.ini") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($base) { Copy-Item $base $ini; Info "copied $base as rrxp_communicator.ini" }
}
foreach ($f in @("README_GUI.txt", "README.txt", "CHANGELOG.txt", "VERSION.txt", "rrxp_communicator.ico",
                 "RRXP_communicator_Installation_Guide.docx", "RRXP Communicator what is.docx")) {
    if (Test-Path $f) { Copy-Item -Force $f $Target }
}
if (Test-Path "userscripts") { Copy-Item -Recurse -Force "userscripts" $Target }

$exe = Join-Path $Target "rrxp_gui.exe"
Unblock-File $exe -ErrorAction SilentlyContinue
$ws = New-Object -ComObject WScript.Shell
foreach ($lnk in @((Join-Path ([Environment]::GetFolderPath("Programs")) "RRXP communicator GUI.lnk"),
                   (Join-Path ([Environment]::GetFolderPath("Desktop")) "RRXP communicator GUI.lnk"))) {
    $s = $ws.CreateShortcut($lnk); $s.TargetPath = $exe; $s.WorkingDirectory = $Target
    $s.IconLocation = "$exe,0"; $s.Description = "RRXP communicator control panel"; $s.Save()
}
Info "RRXP communicator GUI installed in $Target, shortcuts created"
$v = (Get-Item $exe).VersionInfo.ProductVersion
if ($v) { Info "rrxp_gui.exe version $v" }
