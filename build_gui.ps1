<#
  RRXP communicator GUI - build script (version from rrxp_version.py)
  Run in the source folder, after build_windows.bat:
      .\build_gui.bat            (or build_gui.bat -Clean)
  Builds dist\rrxp_gui.exe and adds it to release\RRXP_communicator_<version>\ and the zip.
#>
param([switch]$Clean)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
function Info($m) { Write-Host "[gui-build] $m" -ForegroundColor Cyan }
function Fail($m) { Write-Host "[gui-build] ERROR: $m" -ForegroundColor Red; exit 1 }

foreach ($f in @("rrxp_gui.py", "rrxp_gui.html", "rrxp_gui.spec", "requirements-gui.txt",
                 "requirements-build.txt", "rrxp_communicator.py", "rrxp_version.py",
                 "rrxp_communicator.ico", "rrxp_ini_upgrade.py", "rrxp_communicator.default.ini")) {
    if (-not (Test-Path $f)) { Fail "missing file: $f (copy the GUI files into the source folder)" }
}
$Version = (Select-String -Path "rrxp_version.py" -Pattern '__version__\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
Info "version $Version"

$VPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if ($Clean -or -not (Test-Path $VPy)) {
    $py = $null
    foreach ($c in @("py", "python")) {
        if (Get-Command $c -ErrorAction SilentlyContinue) {
            $a0 = @(); if ($c -eq "py") { $a0 = @("-3") }
            & $c @a0 -c "import sys;sys.exit(0 if sys.version_info>=(3,11) else 1)" 2>$null
            if ($LASTEXITCODE -eq 0) { $py = @($c) + $a0; break }
        }
    }
    if (-not $py) { Fail "Python 3.11+ not found (python.org, 'Add python.exe to PATH')" }
    if ($Clean) { Remove-Item -Recurse -Force .venv -ErrorAction SilentlyContinue }
    $exe = $py[0]; $rest = @(); if ($py.Count -gt 1) { $rest = $py[1..($py.Count-1)] }
    & $exe @rest -m venv .venv
}
Info "installing requirements (pywebview, PyInstaller ...)"
& $VPy -m pip install -q --disable-pip-version-check -r requirements-gui.txt
if ($LASTEXITCODE -ne 0) { Fail "pip install failed" }

$ref = "tmate2_reference"
New-Item -ItemType Directory -Force -Path $ref | Out-Null
foreach ($f in @("format.py", "names.py", "layout.py")) {
    if (-not (Test-Path "$ref\$f")) {
        Info "downloading $ref\$f"
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri "https://raw.githubusercontent.com/microenh/Tmate2/main/$f" -OutFile "$ref\$f"
    }
}

& $VPy -m py_compile rrxp_gui.py
if ($LASTEXITCODE -ne 0) { Fail "syntax error in rrxp_gui.py" }
Info "running PyInstaller"
& $VPy -m PyInstaller --noconfirm --clean rrxp_gui.spec
if ($LASTEXITCODE -ne 0 -or -not (Test-Path "dist\rrxp_gui.exe")) { Fail "PyInstaller failed" }

$rel = "release\RRXP_communicator_$Version"
if (Test-Path $rel) {
    Copy-Item -Force "dist\rrxp_gui.exe" $rel
    foreach ($f in @("README_GUI.txt", "install_gui.bat", "install_gui_shortcut.ps1", "CHANGELOG.txt")) {
        if (Test-Path $f) { Copy-Item -Force $f $rel }
    }
    $zip = "release\RRXP_communicator_$Version.zip"
    Remove-Item -Force $zip -ErrorAction SilentlyContinue
    Compress-Archive -Path $rel -DestinationPath $zip
    Info "added to $rel and $zip"
} else {
    Write-Host "[gui-build] release folder not found - run build_windows.bat first for the full package" -ForegroundColor Yellow
}
Info "done: dist\rrxp_gui.exe ($Version)"
