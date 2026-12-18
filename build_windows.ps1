<#
  RRXP communicator - build script (works on a clean Windows PC)

  Usage (from the source folder):
      .\build_windows.bat                 (recommended, bypasses ExecutionPolicy)
      powershell -ExecutionPolicy Bypass -File .\build_windows.ps1 [-Clean] [-NoZip]

  Steps:
    1. find Python 3.11+ (py launcher or python.exe, not the Store stub)
    2. create .venv and install requirements-build.txt
    3. download TMate2 reference files (format.py, names.py, layout.py) if missing
    4. build dist\rrxp_communicator.exe with PyInstaller (version from rrxp_version.py)
    5. assemble release\RRXP_communicator_<version>\ and a zip
#>
param(
    [switch]$Clean,
    [switch]$NoZip
)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

function Info($m) { Write-Host "[build] $m" -ForegroundColor Cyan }
function Fail($m) { Write-Host "[build] ERROR: $m" -ForegroundColor Red; exit 1 }

# ---- required source files ---------------------------------------------------
$sources = @("rrxp_communicator.py", "rrxp_version.py", "dxcluster_client.py",
             "rrxp_credentials.py", "rrxp_wsjtx_log.py", "rrxp_rotator.py",
             "tmate2_display.py", "tmate2_display_driver.py", "rc28_controller.py", "rrxp_communicator.default.ini",
             "rrxp_communicator.spec", "requirements.txt", "requirements-build.txt",
             "rrxp_communicator.ico")
foreach ($f in $sources) { if (-not (Test-Path $f)) { Fail "missing source file: $f" } }

# ---- version ---------------------------------------------------------------------
$m = Select-String -Path "rrxp_version.py" -Pattern '__version__\s*=\s*"([^"]+)"'
if (-not $m) { Fail "no __version__ in rrxp_version.py" }
$Version = $m.Matches[0].Groups[1].Value
Info "RRXP communicator version $Version"

# ---- 1. Python 3.11+ -------------------------------------------------------------
function Test-Python([string[]]$cmd) {
    try {
        $exe = $cmd[0]; $rest = @(); if ($cmd.Count -gt 1) { $rest = $cmd[1..($cmd.Count-1)] }
        $out = & $exe @rest -c "import sys;print('%d.%d' % sys.version_info[:2]);sys.exit(0 if sys.version_info>=(3,11) else 3)" 2>$null
        if ($LASTEXITCODE -eq 0) { return $out }
    } catch { }
    return $null
}
$Py = $null
foreach ($c in @(@("py", "-3"), @("python"), @("python3"))) {
    if (Get-Command $c[0] -ErrorAction SilentlyContinue) {
        $v = Test-Python $c
        if ($v) { $Py = $c; Info "Python $v found: $($c -join ' ')"; break }
    }
}
if (-not $Py) {
    Fail ("Python 3.11 or newer not found. Install it from https://www.python.org/downloads/ " +
          "(tick 'Add python.exe to PATH'), or: winget install Python.Python.3.13 . " +
          "Disable the Microsoft Store aliases under Settings > Apps > Advanced app settings > App execution aliases.")
}

# ---- 2. virtual environment ------------------------------------------------------
if ($Clean) {
    Info "clean: removing .venv build dist"
    Remove-Item -Recurse -Force .venv, build, dist -ErrorAction SilentlyContinue
}
$VPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VPy)) {
    Info "creating .venv"
    $exe = $Py[0]; $rest = @(); if ($Py.Count -gt 1) { $rest = $Py[1..($Py.Count-1)] }
    & $exe @rest -m venv .venv
    if ($LASTEXITCODE -ne 0) { Fail "venv creation failed" }
}
Info "installing build requirements"
& $VPy -m pip install --upgrade pip --disable-pip-version-check -q
& $VPy -m pip install -r requirements-build.txt --disable-pip-version-check -q
if ($LASTEXITCODE -ne 0) { Fail "pip install failed (internet / proxy?)" }

# ---- 3. TMate2 reference files ---------------------------------------------------
$ref = Join-Path $PSScriptRoot "tmate2_reference"
New-Item -ItemType Directory -Force -Path $ref | Out-Null
foreach ($f in @("format.py", "names.py", "layout.py")) {
    $t = Join-Path $ref $f
    if (-not (Test-Path $t)) {
        Info "downloading tmate2_reference\$f"
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -UseBasicParsing -Uri "https://raw.githubusercontent.com/microenh/Tmate2/main/$f" -OutFile $t
        } catch { Fail "cannot download $f - copy format.py, names.py, layout.py into $ref manually" }
    }
}
if (-not (Test-Path "userscripts\rrxp_sdr_sync.user.js")) {
    Write-Host "[build] WARNING: userscripts\rrxp_sdr_sync.user.js not found - /install page will show a notice" -ForegroundColor Yellow
}

# ---- 4. quick checks + PyInstaller -----------------------------------------------
Info "syntax check"
& $VPy -m py_compile rrxp_communicator.py rrxp_version.py dxcluster_client.py rrxp_credentials.py rrxp_wsjtx_log.py rrxp_rotator.py tmate2_display.py tmate2_display_driver.py rc28_controller.py
if ($LASTEXITCODE -ne 0) { Fail "syntax error in the sources" }

Info "running PyInstaller"
& $VPy -m PyInstaller --noconfirm --clean rrxp_communicator.spec
if ($LASTEXITCODE -ne 0 -or -not (Test-Path "dist\rrxp_communicator.exe")) { Fail "PyInstaller failed" }

$exeVer = (& "dist\rrxp_communicator.exe" --version) 2>&1
Info "built: $exeVer"
if ($exeVer -notmatch [regex]::Escape($Version)) { Fail "EXE reports '$exeVer', expected $Version" }

# ---- 5. release folder + zip ------------------------------------------------------
$name = "RRXP_communicator_$Version"
$rel  = Join-Path $PSScriptRoot "release\$name"
Remove-Item -Recurse -Force $rel -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $rel | Out-Null
Copy-Item "dist\rrxp_communicator.exe", "rrxp_communicator.ico" $rel
Copy-Item "rrxp_communicator.default.ini" (Join-Path $rel "rrxp_communicator.ini")
foreach ($f in @("install_rrxp.ps1", "install.bat", "README.txt", "README_HRD_IP.txt", "CHANGELOG.txt")) {
    if (Test-Path $f) { Copy-Item $f $rel }
}
if (Test-Path "userscripts") { Copy-Item -Recurse "userscripts" $rel }
Set-Content -Path (Join-Path $rel "VERSION.txt") -Value "RRXP communicator $Version" -Encoding ASCII

if (-not $NoZip) {
    $zip = Join-Path $PSScriptRoot "release\$name.zip"
    Remove-Item -Force $zip -ErrorAction SilentlyContinue
    Compress-Archive -Path $rel -DestinationPath $zip
    Info "zip: $zip"
}
Info "done: $rel"
