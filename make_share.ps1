<#
  RRXP communicator - build a zip to share with other users.

      .\make_share.bat            program package (no Python needed on the other PC)
      .\make_share.bat -Source    also add the source files (to build it yourself)

  Output: release\RRXP_communicator_<version>_share.zip
  The package gets rrxp_communicator.default.ini (backend omnirig, no personal
  data) as rrxp_communicator.ini - never your own INI. Not included: logins,
  sound-card choice, callsign, bookmarks, receivers, downloaded lists, logs, .bak.
#>
param([switch]$Source)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
function Info($m) { Write-Host "[share] $m" -ForegroundColor Cyan }
function Fail($m) { Write-Host "[share] ERROR: $m" -ForegroundColor Red; exit 1 }

$m = Select-String -Path "rrxp_version.py" -Pattern '__version__\s*=\s*"([^"]+)"'
if (-not $m) { Fail "no __version__ in rrxp_version.py" }
$ver = $m.Matches[0].Groups[1].Value
if ($ver -notmatch '^\d+\.\d+\.\d+$') { Fail "invalid semantic version '$ver'" }
if (-not (Test-Path "rrxp_communicator.default.ini")) { Fail "rrxp_communicator.default.ini missing" }
if (-not (Test-Path "RELEASE_NOTES_$ver.md")) { Fail "RELEASE_NOTES_$ver.md missing" }
$top = Select-String -Path "CHANGELOG.txt" -Pattern '^\s*(\d+\.\d+\.\d+)\s' | Select-Object -First 1
if (-not $top -or $top.Matches[0].Groups[1].Value -ne $ver) { Fail "CHANGELOG version does not match $ver" }
$engine = Get-Content "rrxp_communicator.py" -Raw
if ($engine -notmatch 'class N1MMUdpService' -or $engine -notmatch 'parse_n1mm_radio_info') {
    Fail "rrxp_communicator.py lacks N1MM+ RadioInfo UDP support"
}
$defaultIni = Get-Content "rrxp_communicator.default.ini" -Raw
if ($defaultIni -notmatch '(?m)^\[n1mm\][ \t]*\r?$' -or $defaultIni -notmatch '(?m)^port\s*=\s*12060\s*$') {
    Fail "rrxp_communicator.default.ini lacks [n1mm] UDP port 12060"
}
$name = "RRXP_communicator_${ver}_share"
$out = Join-Path "release" $name
$zip = "$out.zip"
Remove-Item -Recurse -Force $out, $zip -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $out | Out-Null
Info "version $ver -> $out"

# ---- programs: newest of folder / dist\, must be the current version ----------
function Newest($n) {
    @($n, "dist\$n") | Where-Object { Test-Path $_ } |
        Sort-Object { (Get-Item $_).LastWriteTime } -Descending | Select-Object -First 1
}
foreach ($exe in @("rrxp_communicator.exe", "rrxp_gui.exe")) {
    $src = Newest $exe
    if (-not $src) { Fail "$exe not found - run build_windows.bat and build_gui.bat first" }
    $pv = (Get-Item $src).VersionInfo.ProductVersion
    if ($pv -and $pv -ne $ver) { Fail "$src is version $pv, expected $ver - rebuild first" }
    Copy-Item $src $out
    Info "added $src ($pv)"
}

# ---- install scripts, icon, documents, browser script ------------------------
$files = @("install.bat", "install_rrxp.ps1", "install_gui.bat", "install_gui_shortcut.ps1",
           "rrxp_communicator.ico", "README.txt", "README_GUI.txt", "README_HRD_IP.txt",
           "CHANGELOG.txt", "RELEASE_NOTES_$ver.md")
foreach ($f in $files) {
    if (Test-Path $f) { Copy-Item $f $out } else { Write-Host "[share] WARNING: $f missing" -ForegroundColor Yellow }
}
if (Test-Path "userscripts\rrxp_sdr_sync.user.js") {
    New-Item -ItemType Directory -Force -Path "$out\userscripts" | Out-Null
    Copy-Item "userscripts\rrxp_sdr_sync.user.js" "$out\userscripts"
} else { Fail "userscripts\rrxp_sdr_sync.user.js missing" }
Set-Content -Path "$out\VERSION.txt" -Value "RRXP communicator $ver" -Encoding ASCII

# ---- default INI (sanitized, backend omnirig) -----------------------------------
Copy-Item "rrxp_communicator.default.ini" "$out\rrxp_communicator.ini"
Info "rrxp_communicator.ini = rrxp_communicator.default.ini (backend omnirig, no personal data)"

if ($Source) {
    $src = Join-Path $out "source"
    New-Item -ItemType Directory -Force -Path $src | Out-Null
    foreach ($f in @("rrxp_communicator.py", "rrxp_gui.py", "rrxp_gui.html", "rrxp_version.py",
                     "dxcluster_client.py", "tmate2_display.py", "tmate2_display_driver.py", "rc28_controller.py",
                     "test_rrxp_regressions.py", "rrxp_communicator.spec", "rrxp_gui.spec",
                     "requirements.txt", "requirements-build.txt", "requirements-gui.txt",
                     "rrxp_communicator.default.ini", "rrxp_communicator.example.ini",
                     "PACKAGE_CONTENTS.txt", "CHANGELOG.txt", "RELEASE_NOTES_$ver.md")) {
        if (Test-Path -LiteralPath $f) { Copy-Item -LiteralPath $f $src }
    }
    Copy-Item "rrxp_communicator.default.ini" "$src\rrxp_communicator.ini"
    foreach ($d in @("userscripts", "omnirig")) {
        if (Test-Path $d) { Copy-Item -Recurse $d $src }
    }
    Info "source added"
}

# ---- install scripts, icon, documents, browser script ------------------------
$files = @("install.bat", "install_rrxp.ps1", "install_gui.bat", "install_gui_shortcut.ps1",
           "rrxp_communicator.ico", "README.txt", "README_GUI.txt", "README_HRD_IP.txt",
           "CHANGELOG.txt", "RELEASE_NOTES_$ver.md")
foreach ($f in $files) {
    if (Test-Path -LiteralPath $f) { Copy-Item -LiteralPath $f $out }
    else { Write-Host "[share] WARNING: $f missing" -ForegroundColor Yellow }
}
if (Test-Path "screenshots") {
    Copy-Item -Recurse "screenshots" "$out\screenshots"
    Info "screenshots added"
} else { Write-Host "[share] WARNING: screenshots\ missing" -ForegroundColor Yellow }

# ---- documents must describe this version ------------------------------------
Add-Type -AssemblyName System.IO.Compression.FileSystem
foreach ($d in Get-ChildItem $out -Filter *.docx) {
    $z = [IO.Compression.ZipFile]::OpenRead($d.FullName)
    try {
        $r = New-Object IO.StreamReader($z.GetEntry("word/document.xml").Open())
        $txt = $r.ReadToEnd() -replace '<[^>]+>', ''
        $r.Close()
    } finally { $z.Dispose() }
    if ($txt -notmatch [regex]::Escape($ver)) {
        Fail "$($d.Name) does not mention version $ver - update or rename the document"
    }
}

# ---- safety check: no personal data in the package ---------------------------
# INI files: no [browser_auth] section, no login line, no stored password,
# no sound card, callsign N0CALL
$hit = @(Get-ChildItem $out -Recurse -File -Include *.ini |
       Select-String -Pattern '^\s*\[browser_auth\]', '^\s*site\d+\s*=', 'dpapi:[A-Za-z0-9+/=]{20,}',
                              '^\s*audio_output\s*=\s*\S', '^\s*callsign\s*=\s*(?!N0CALL\s*$)\S' -List)
# all text files: a real DPAPI blob (documentation only has short examples)
$hit += @(Get-ChildItem $out -Recurse -File -Include *.txt, *.json, *.js, *.py |
        Select-String -Pattern 'dpapi:[A-Za-z0-9+/=]{60,}' -List)
if ($hit.Count) { Fail "personal data found in: $(($hit.Path | Sort-Object -Unique) -join ', ')" }

Compress-Archive -Path $out -DestinationPath $zip
Info "done: $zip"
