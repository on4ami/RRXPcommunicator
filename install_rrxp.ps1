<#
  RRXP communicator - installer for the target PC (no Python needed)

  Usage (from the release folder, or the source folder after build_windows.bat):
      install.bat                       install to %LOCALAPPDATA%\RRXP_communicator
      install.bat -Target D:\RRXP       other folder
      install.bat -Firewall             (as administrator) only when other PCs connect
      install.bat -Uninstall

  * keeps an existing rrxp_communicator.ini (new one saved as rrxp_communicator.ini.new)
  * creates Start menu + desktop shortcuts
  * takes the NEWEST of rrxp_communicator.exe and dist\rrxp_communicator.exe
#>
param(
    [string]$Target = (Join-Path $env:LOCALAPPDATA "RRXP_communicator"),
    [switch]$Firewall,
    [switch]$Uninstall
)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
function Info($m) { Write-Host "[install] $m" -ForegroundColor Cyan }

$programs  = [Environment]::GetFolderPath("Programs")
$desktopF  = [Environment]::GetFolderPath("Desktop")
$startMenu = Join-Path $programs "RRXP communicator.lnk"
$desktop   = Join-Path $desktopF "RRXP communicator.lnk"
$guideLnk  = Join-Path $programs "RRXP communicator - Installation Guide.lnk"
$guiLinks  = @((Join-Path $programs "RRXP communicator GUI.lnk"), (Join-Path $desktopF "RRXP communicator GUI.lnk"))

if ($Uninstall) {
    Get-Process rrxp_communicator, rrxp_gui -ErrorAction SilentlyContinue | Stop-Process -Force
    Remove-Item -Force -ErrorAction SilentlyContinue (@($startMenu, $desktop, $guideLnk) + $guiLinks)
    Remove-Item -Recurse -Force $Target -ErrorAction SilentlyContinue
    Info "removed $Target and shortcuts"
    exit 0
}

$src = @("rrxp_communicator.exe", "dist\rrxp_communicator.exe") | Where-Object { Test-Path $_ } |
       Sort-Object { (Get-Item $_).LastWriteTime } -Descending | Select-Object -First 1
if (-not $src) { throw "rrxp_communicator.exe not found here or in dist\ - run build_windows.bat first" }
$src = (Resolve-Path $src).Path

# version: VERSION.txt (release folder), rrxp_version.py (source folder) or the EXE itself
$ver = ""
if (Test-Path "VERSION.txt") { $ver = ((Get-Content "VERSION.txt") -join " ").Trim() }
if (-not $ver -and (Test-Path "rrxp_version.py")) {
    $m = Select-String -Path "rrxp_version.py" -Pattern '__version__\s*=\s*"([^"]+)"'
    if ($m) { $ver = "RRXP communicator " + $m.Matches[0].Groups[1].Value }
}
if (-not $ver) { try { $ver = (& $src --version 2>$null | Select-Object -First 1) } catch { } }
if (-not $ver) { $ver = "RRXP communicator" }
Info "installing $ver to $Target (from $src)"

Get-Process rrxp_communicator -ErrorAction SilentlyContinue | ForEach-Object {
    Info "stopping running RRXP communicator (pid $($_.Id))"; $_ | Stop-Process -Force; Start-Sleep 1
}
New-Item -ItemType Directory -Force -Path $Target | Out-Null
Copy-Item -Force $src $Target
foreach ($f in @("README.txt", "README_HRD_IP.txt", "README_GUI.txt", "CHANGELOG.txt", "VERSION.txt",
                 "rrxp_communicator.ico", "RRXP Communicator what is.docx",
                 "RRXP_communicator_Installation_Guide.docx")) {
    if (Test-Path $f) { Copy-Item -Force $f $Target }
}
if (Test-Path "userscripts") { Copy-Item -Recurse -Force "userscripts" $Target }

$ini = Join-Path $Target "rrxp_communicator.ini"
$base = @("rrxp_communicator.ini", "rrxp_communicator.default.ini") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($base) {
    if (Test-Path $ini) {
        Copy-Item -Force $base "$ini.new"
        Info "kept your rrxp_communicator.ini - new defaults in rrxp_communicator.ini.new"
    } else {
        Copy-Item $base $ini
    }
}

$exe = Join-Path $Target "rrxp_communicator.exe"
Unblock-File $exe -ErrorAction SilentlyContinue
$ws = New-Object -ComObject WScript.Shell
foreach ($lnk in @($startMenu, $desktop)) {
    $s = $ws.CreateShortcut($lnk)
    $s.TargetPath = $exe
    $s.WorkingDirectory = $Target
    $s.Description = "RRXP communicator"
    $s.IconLocation = "$exe,0"
    $s.Save()
}
$guide = Join-Path $Target "RRXP_communicator_Installation_Guide.docx"
if (Test-Path $guide) {
    $s = $ws.CreateShortcut($guideLnk); $s.TargetPath = $guide; $s.Save()
}
Info "shortcuts created"

if ($Firewall) {
    $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
               ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $isAdmin) {
        Write-Host "[install] -Firewall needs 'Run as administrator' - skipped" -ForegroundColor Yellow
    } else {
        Remove-NetFirewallRule -DisplayName "RRXP communicator" -ErrorAction SilentlyContinue
        New-NetFirewallRule -DisplayName "RRXP communicator" -Direction Inbound -Action Allow `
            -Program $exe -Profile Private | Out-Null
        Info "firewall rule added (Private profile)"
    }
}

Info "done. Version check:"
& $exe --version
