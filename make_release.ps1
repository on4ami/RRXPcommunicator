<#
  RRXP communicator - build the FINAL SANITIZED release package.

      .\make_release.bat              check, sanitize, build, package (incl. source)
      .\make_release.bat -NoBuild     use the EXEs already in dist\ (must be current)
      .\make_release.bat -NoSource    program package only
      .\make_release.bat -NoInstaller no RRXP_communicator_Setup_<version>.exe

  Output:  release\RRXP_communicator_<version>.zip  (+ folder of the same name)
           with MANIFEST.txt and SHA256SUMS.txt
           release\RRXP_communicator_Setup_<version>.exe  (single installer,
           make_installer.ps1; skipped with a warning when Inno Setup is missing)

  The package never contains your own rrxp_communicator.ini, logins, sound-card
  choice, bookmarks, receiver lists, logs, backups or build folders: the INI is
  rrxp_communicator.default.ini (backend omnirig, callsign N0CALL, cluster ON0DXK off, TMate2 off).
  The script stops on any check that fails - nothing half-finished is zipped.
#>
param([switch]$NoBuild, [switch]$NoSource, [switch]$NoInstaller)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
function Info($m) { Write-Host "[release] $m" -ForegroundColor Cyan }
function Warn($m) { Write-Host "[release] WARNING: $m" -ForegroundColor Yellow }
function Fail($m) { Write-Host "[release] ERROR: $m" -ForegroundColor Red; exit 1 }
function Invoke-PythonCommand {
    $venv = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (Test-Path $venv) { & $venv @args; return }
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 @args; return }
    $real = Get-Command python -All -ErrorAction SilentlyContinue |
            Where-Object { $_.Source -notlike "*\WindowsApps\*" } | Select-Object -First 1
    if ($real) { & $real.Source @args; return }
    Fail "no Python found - run build_windows.bat once (creates .venv)"
}
# ---------------------------------------------------------------- 1. checks
$m = Select-String -Path "rrxp_version.py" -Pattern '__version__\s*=\s*"([^"]+)"'
if (-not $m) { Fail "no __version__ in rrxp_version.py" }
$ver = $m.Matches[0].Groups[1].Value
if ($ver -notmatch '^\d+\.\d+\.\d+$') { Fail "invalid semantic version '$ver'" }
Info "version $ver"

$top = Select-String -Path "CHANGELOG.txt" -Pattern '^\s*(\d+\.\d+\.\d+)\s' | Select-Object -First 1
if (-not $top -or $top.Matches[0].Groups[1].Value -ne $ver) {
    Fail "CHANGELOG.txt starts with '$($top.Matches[0].Groups[1].Value)', expected $ver - add the release entry first"
}

$required = @("rrxp_communicator.py", "rrxp_gui.py", "rrxp_gui.html", "rrxp_version.py", "dxcluster_client.py",
              "rrxp_credentials.py", "rrxp_wsjtx_log.py", "rrxp_rotator.py", "rrxp_ini_upgrade.py",
              "tmate2_display.py", "tmate2_display_driver.py", "rc28_controller.py", "rrxp_communicator.spec", "rrxp_gui.spec",
              "test_rrxp_regressions.py", "PACKAGE_CONTENTS.txt", "rrxp_communicator.example.ini",
              "tests\test_cat_frontend.py", "tests\test_tracked_vfo_userscript.py", "tests\test_ini_upgrade.py",
              "build_windows.bat", "build_windows.ps1", "build_gui.bat", "build_gui.ps1",
              "install.bat", "install_rrxp.ps1", "install_gui.bat", "install_gui_shortcut.ps1",
              "make_installer.bat", "make_installer.ps1", "rrxp_setup.iss",
              "rrxp_communicator.ico", "rrxp_communicator.default.ini", "userscripts\rrxp_sdr_sync.user.js",
              "README.txt", "README_GUI.txt", "README_HRD_IP.txt", "CHANGELOG.txt",
              "RELEASE_NOTES_$ver.md")
$missing = $required | Where-Object { -not (Test-Path $_) }
if ($missing) { Fail "missing: $($missing -join ', ')" }

# Major 1.2 release must contain the integrated Icom LAN engine and GUI fields.
$html = Get-Content "rrxp_gui.html" -Raw
if ($html -notmatch "'icomtcp'" -or $html -notmatch 'icomtcp_password') {
    Fail "rrxp_gui.html lacks the $ver Icom LAN settings"
}
$engine = Get-Content "rrxp_communicator.py" -Raw
if ($engine -notmatch 'class IcomIPInterface' -or $engine -notmatch 'class IcomTcpBackend') {
    Fail "rrxp_communicator.py lacks the integrated Icom LAN backend"
}
if ($engine -match '(?m)^\s*(from|import)\s+icomtcp\b') {
    Fail "rrxp_communicator.py still depends on separate icomtcp.py"
}
if ($engine -notmatch 'class N1MMUdpService' -or $engine -notmatch 'parse_n1mm_radio_info') {
    Fail "rrxp_communicator.py lacks the N1MM+ RadioInfo UDP service"
}
$defaultIni = Get-Content "rrxp_communicator.default.ini" -Raw
if ($defaultIni -notmatch '(?m)^\[n1mm\][ \t]*\r?$' -or $defaultIni -notmatch '(?m)^port\s*=\s*12060\s*$') {
    Fail "rrxp_communicator.default.ini lacks [n1mm] UDP port 12060"
}

# documents must mention this version
foreach ($f in @("README.txt", "README_GUI.txt")) {
    if ((Get-Content $f -Raw) -notmatch [regex]::Escape($ver)) { Warn "$f does not mention $ver" }
}
$us = Select-String -Path "userscripts\rrxp_sdr_sync.user.js" -Pattern '@version\s+(\S+)' | Select-Object -First 1
Info "browser script $($us.Matches[0].Groups[1].Value)"
Info "running regression tests"
Invoke-PythonCommand -m unittest -v test_rrxp_regressions.py
if ($LASTEXITCODE -ne 0) { Fail "regression tests failed" }

# ---------------------------------------------------------------- 2. sanitize source
if (Test-Path "sanitize_source.py") {
    Invoke-PythonCommand sanitize_source.py
    if ($LASTEXITCODE -ne 0) { Fail "sanitize_source.py failed" }
} else { Warn "sanitize_source.py not found - personal defaults in the code are not removed" }

# ---------------------------------------------------------------- 3. build
if (-not $NoBuild) {
    Info "building console program";  & cmd /c "build_windows.bat";  if ($LASTEXITCODE -ne 0) { Fail "build_windows.bat failed" }
    Info "building GUI";              & cmd /c "build_gui.bat";      if ($LASTEXITCODE -ne 0) { Fail "build_gui.bat failed" }
}
function Newest($n) {
    @($n, "dist\$n") | Where-Object { Test-Path $_ } |
        Sort-Object { (Get-Item $_).LastWriteTime } -Descending | Select-Object -First 1
}
$exes = @{}
foreach ($e in @("rrxp_communicator.exe", "rrxp_gui.exe")) {
    $src = Newest $e
    if (-not $src) { Fail "$e not found - build first" }
    $pv = (Get-Item $src).VersionInfo.ProductVersion
    if ($pv -notlike "$ver*") { Fail "$src is version '$pv', expected $ver - build again (without -NoBuild)" }
    if ((Get-Item $src).LastWriteTime -lt (Get-Item "rrxp_gui.py").LastWriteTime -and $e -eq "rrxp_gui.exe") {
        Fail "$src is older than rrxp_gui.py - build again" }
    $exes[$e] = $src
}

# ---------------------------------------------------------------- 4. assemble
$name = "RRXP_communicator_$ver"
$out = Join-Path "release" $name
$zip = "$out.zip"
Remove-Item -Recurse -Force $out, $zip -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path "$out\userscripts" | Out-Null
foreach ($e in $exes.Keys) { Copy-Item $exes[$e] $out }
foreach ($f in @("install.bat", "install_rrxp.ps1", "install_gui.bat", "install_gui_shortcut.ps1",
                 "rrxp_communicator.ico", "README.txt", "README_GUI.txt", "README_HRD_IP.txt", "CHANGELOG.txt",
                 "RELEASE_NOTES_$ver.md")) { Copy-Item $f $out }
Copy-Item "userscripts\rrxp_sdr_sync.user.js" "$out\userscripts"
Copy-Item "rrxp_communicator.default.ini" "$out\rrxp_communicator.ini"
Set-Content -Path "$out\VERSION.txt" -Value "RRXP communicator $ver" -Encoding ASCII

if (-not $NoSource) {
    $s = "$out\source"
    New-Item -ItemType Directory -Force -Path $s | Out-Null
    New-Item -ItemType Directory -Force -Path "$s\tests" | Out-Null
    foreach ($f in @("rrxp_communicator.py", "rrxp_gui.py", "rrxp_gui.html", "rrxp_version.py", "dxcluster_client.py",
                     "rrxp_credentials.py", "rrxp_wsjtx_log.py", "rrxp_rotator.py", "rrxp_ini_upgrade.py",
                     "tmate2_display.py", "tmate2_display_driver.py", "rc28_controller.py", "rrxp_communicator.spec", "rrxp_gui.spec",
                     "test_rrxp_regressions.py", "PACKAGE_CONTENTS.txt", "rrxp_communicator.example.ini",
                     "requirements.txt", "requirements-build.txt", "requirements-gui.txt",
                     "build_windows.bat", "build_windows.ps1", "build_gui.bat", "build_gui.ps1",
                     "install.bat", "install_rrxp.ps1", "install_gui.bat", "install_gui_shortcut.ps1",
                     "make_share.bat", "make_share.ps1", "make_release.bat", "make_release.ps1", "sanitize_source.py",
                     "make_installer.bat", "make_installer.ps1", "rrxp_setup.iss",
                     "rrxp_communicator.ico", "rrxp_communicator.default.ini", "README.txt", "README_GUI.txt",
                     "README_HRD_IP.txt", "CHANGELOG.txt", "RELEASE_NOTES_1.4.0.md", "RELEASE_NOTES_1.4.1.md",
                     "RELEASE_NOTES_$ver.md", ".gitignore")) { if (Test-Path $f) { Copy-Item $f $s } }
    Copy-Item "rrxp_communicator.default.ini" "$s\rrxp_communicator.ini"
    Copy-Item "tests\test_cat_frontend.py", "tests\test_tracked_vfo_userscript.py", "tests\test_updater_env.py", "tests\test_api_bridge.py", "tests\test_ini_upgrade.py" "$s\tests"
    foreach ($d in @("userscripts", "docs_gen", "tmate2_reference")) {
        if (Test-Path $d) { Copy-Item -Recurse $d $s }
    }
    # never ship generated or personal material from copied folders
    Get-ChildItem $s -Recurse -Force -Include "__pycache__", "node_modules" -Directory | Remove-Item -Recurse -Force
}

# ---------------------------------------------------------------- 5. sanitization checks
$bad = @()
$bad += Get-ChildItem $out -Recurse -Force -File | Where-Object {
    $_.Name -match '\.(bak|new|presanitize|pre1116|tmp|log|pyc)$' -or
    $_.Name -match '^rrxp_gui_.*\.json$' -or $_.Name -match '^rrxp_log_' -or $_.Name -like '*.ini.*' } |
    ForEach-Object { "file not allowed: $($_.FullName)" }
$bad += Get-ChildItem $out -Recurse -Force -Directory | Where-Object { $_.Name -in @(".venv", "build", "dist", "release", "tilecache", ".git") } |
    ForEach-Object { "folder not allowed: $($_.FullName)" }
foreach ($ini in Get-ChildItem $out -Recurse -File -Filter *.ini) {
    $t = Get-Content $ini.FullName -Raw
    if ($t -match '(?m)^\s*\[browser_auth\]')                      { $bad += "$($ini.Name): [browser_auth] section" }
    if ($t -match '(?m)^[ \t]*site\d+[ \t]*=')                           { $bad += "$($ini.Name): login line" }
    if ($t -match '(?m)^[ \t]*audio_output[ \t]*=[ \t]*\S')                 { $bad += "$($ini.Name): sound card set" }
    if ($t -match '(?m)^[ \t]*external_browser[ \t]*=[ \t]*\S')             { $bad += "$($ini.Name): external browser set" }
    if ($t -match '(?m)^[ \t]*callsign[ \t]*=[ \t]*(?!N0CALL[ \t]*\r?$)\S')       { $bad += "$($ini.Name): callsign is not N0CALL" }
}
$text = Get-ChildItem $out -Recurse -File -Include *.ini, *.txt, *.py, *.js, *.html, *.ps1, *.bat, *.json
$bad += $text | Select-String -Pattern 'dpapi:[A-Za-z0-9+/=]{40,}' -List | ForEach-Object { "encrypted password in $($_.Path)" }
$bad += $text | Select-String -Pattern '[A-Za-z]:\\Users\\(?!%|<|\.\.\.)[A-Za-z0-9._-]+\\' -List | ForEach-Object { "personal Windows path in $($_.Path):$($_.LineNumber)" }
$bad += $text | Select-String -Pattern '(?<![\d.])192\.168\.\d{1,3}\.\d{1,3}(?![\d.])' -List | ForEach-Object { "private LAN address in $($_.Path):$($_.LineNumber)" }
$bad = @($bad | Where-Object { $_ })
if ($bad.Count) { $bad | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }; Fail "package is not clean - nothing zipped" }
Info "sanitization checks passed"

# ---------------------------------------------------------------- 6. manifest, checksums, zip
Push-Location $out
$files = Get-ChildItem -Recurse -File | Where-Object { $_.Name -notin @("MANIFEST.txt", "SHA256SUMS.txt") } | Sort-Object FullName
$rel = { param($f) $f.FullName.Substring((Get-Location).Path.Length + 1) }
$files | ForEach-Object { "{0,10}  {1}" -f $_.Length, (& $rel $_) } | Set-Content "MANIFEST.txt" -Encoding UTF8
$files | ForEach-Object { "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), (& $rel $_) } |
    Set-Content "SHA256SUMS.txt" -Encoding ASCII
Pop-Location
Compress-Archive -Path $out -DestinationPath $zip
$h = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
Info "done: $zip"
Info "files: $($files.Count)   size: $([math]::Round((Get-Item $zip).Length / 1MB, 1)) MB"
Info "SHA256: $h"

# ---------------------------------------------------------------- 7. single installer
if (-not $NoInstaller) {
    Info "building the single installer"
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "make_installer.ps1") -NoBuild
    if ($LASTEXITCODE -ne 0) { Warn "installer not built - run make_installer.bat after fixing the error above" }
}
