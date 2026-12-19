<#
  RRXP communicator - build the single Windows installer

      .\make_installer.bat              build the EXEs when needed, then the setup
      .\make_installer.bat -Rebuild     always rebuild both EXEs first
      .\make_installer.bat -NoBuild     use the EXEs in dist\ as they are (must be current)

  Output:  release\RRXP_communicator_Setup_<version>.exe  (+ SHA256 printed)

  Needs Inno Setup 6.3+ (ISCC.exe). When it is missing the script installs it
  with winget (JRSoftware.InnoSetup). The Edge WebView2 bootstrapper (about 2 MB)
  is downloaded once to installer\ and put in the setup; it only runs on PCs
  without the WebView2 runtime.
#>
param([switch]$Rebuild, [switch]$NoBuild)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
function Info($m) { Write-Host "[installer] $m" -ForegroundColor Cyan }
function Warn($m) { Write-Host "[installer] WARNING: $m" -ForegroundColor Yellow }
function Fail($m) { Write-Host "[installer] ERROR: $m" -ForegroundColor Red; exit 1 }

# ---------------------------------------------------------------- version
$m = Select-String -Path "rrxp_version.py" -Pattern '__version__\s*=\s*"([^"]+)"'
if (-not $m) { Fail "no __version__ in rrxp_version.py" }
$ver = $m.Matches[0].Groups[1].Value
if ($ver -notmatch '^\d+\.\d+\.\d+$') { Fail "invalid version '$ver' (the installer is for the main edition, not win7)" }
Info "version $ver"

# ---------------------------------------------------------------- EXEs in dist\
function ExeState($name, $sources) {
    $p = "dist\$name"
    if (-not (Test-Path $p)) { return "missing" }
    $pv = (Get-Item $p).VersionInfo.ProductVersion
    if ($pv -notlike "$ver*") { return "version '$pv'" }
    $t = (Get-Item $p).LastWriteTime
    $newer = $sources | Where-Object { (Test-Path $_) -and (Get-Item $_).LastWriteTime -gt $t }
    if ($newer) { return "older than $($newer -join ', ')" }
    return "ok"
}
$engineSrc = @("rrxp_communicator.py", "rrxp_version.py", "dxcluster_client.py", "rrxp_credentials.py",
               "rrxp_wsjtx_log.py", "rrxp_rotator.py", "tmate2_display.py", "tmate2_display_driver.py",
               "rc28_controller.py")
$guiSrc = $engineSrc + @("rrxp_gui.py", "rrxp_gui.html", "rrxp_ini_upgrade.py", "rrxp_communicator.default.ini")
$builds = @(
    @{ Exe = "rrxp_communicator.exe"; Bat = "build_windows.bat"; Src = $engineSrc },
    @{ Exe = "rrxp_gui.exe";          Bat = "build_gui.bat";     Src = $guiSrc }
)
foreach ($b in $builds) {
    $state = ExeState $b.Exe $b.Src
    if ($Rebuild -or $state -ne "ok") {
        if ($NoBuild) { Fail "dist\$($b.Exe) is $state - build again (without -NoBuild)" }
        Info "building $($b.Exe) ($(if ($Rebuild) { 'rebuild' } else { $state }))"
        & cmd /c "`"$(Join-Path $PSScriptRoot $b.Bat)`""
        if ($LASTEXITCODE -ne 0) { Fail "$($b.Bat) failed" }
        $state = ExeState $b.Exe $b.Src
        if ($state -ne "ok") { Fail "dist\$($b.Exe) is $state after the build" }
    }
    Info "dist\$($b.Exe) ok"
}
foreach ($f in @("rrxp_setup.iss", "rrxp_communicator.default.ini", "rrxp_communicator.ico",
                 "README.txt", "README_GUI.txt", "README_HRD_IP.txt", "CHANGELOG.txt",
                 "userscripts\rrxp_sdr_sync.user.js")) {
    if (-not (Test-Path $f)) { Fail "missing file: $f" }
}
if (-not (Test-Path "RELEASE_NOTES_$ver.md")) { Warn "RELEASE_NOTES_$ver.md not found - not included" }

# ---------------------------------------------------------------- Inno Setup
function Find-Iscc {
    $c = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    foreach ($d in @("${env:ProgramFiles(x86)}\Inno Setup 6", "$env:ProgramFiles\Inno Setup 6",
                     "$env:LOCALAPPDATA\Programs\Inno Setup 6")) {
        if ($d -and (Test-Path "$d\ISCC.exe")) { return "$d\ISCC.exe" }
    }
    foreach ($k in @("HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1",
                     "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1",
                     "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1")) {
        $loc = (Get-ItemProperty $k -ErrorAction SilentlyContinue).InstallLocation
        if ($loc -and (Test-Path (Join-Path $loc "ISCC.exe"))) { return (Join-Path $loc "ISCC.exe") }
    }
    return $null
}
$iscc = Find-Iscc
if (-not $iscc) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Fail "Inno Setup 6 not found - install it from https://jrsoftware.org/isdl.php and run again"
    }
    Info "Inno Setup 6 not found - installing it with winget"
    & winget install --id JRSoftware.InnoSetup -e --accept-package-agreements --accept-source-agreements
    $iscc = Find-Iscc
    if (-not $iscc) { Fail "Inno Setup still not found - install it from https://jrsoftware.org/isdl.php" }
}
Info "using $iscc"

# ---------------------------------------------------------------- WebView2 bootstrapper
$wv = "installer\MicrosoftEdgeWebview2Setup.exe"
if (-not (Test-Path $wv)) {
    New-Item -ItemType Directory -Force -Path "installer" | Out-Null
    Info "downloading the Edge WebView2 bootstrapper"
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri "https://go.microsoft.com/fwlink/p/?LinkId=2124703" -OutFile $wv
        $sig = Get-AuthenticodeSignature $wv
        if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "O=Microsoft Corporation") {
            Remove-Item -Force $wv; throw "signature check failed ($($sig.Status))"
        }
    } catch {
        Remove-Item -Force $wv -ErrorAction SilentlyContinue
        Warn "WebView2 bootstrapper not available ($_) - setup is built without it"
    }
}

# ---------------------------------------------------------------- compile
New-Item -ItemType Directory -Force -Path "release" | Out-Null
$out = "release\RRXP_communicator_Setup_$ver.exe"
Remove-Item -Force $out -ErrorAction SilentlyContinue
& $iscc /Q "/DAppVersion=$ver" "/Orelease" "rrxp_setup.iss"
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $out)) { Fail "ISCC failed" }
$h = (Get-FileHash $out -Algorithm SHA256).Hash.ToLower()
Info "done: $out"
Info "size: $([math]::Round((Get-Item $out).Length / 1MB, 1)) MB   SHA256: $h"
