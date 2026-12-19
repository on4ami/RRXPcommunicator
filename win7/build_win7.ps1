<#
  RRXP communicator - Windows 7 edition - build script

  Run on the BUILD PC (Windows 10/11 is fine), from this win7 folder:
      .\build_win7.bat                 (bypasses ExecutionPolicy)
      .\build_win7.bat -Clean          fresh .venv38, build and dist
      .\build_win7.bat -NoGui          console program only
      .\build_win7.bat -NoZip

  Needs Python 3.8.10 32-bit (python-3.8.10.exe from python.org, "Windows
  installer (32-bit)"). It can be installed next to a newer Python; it is
  found through the py launcher (py -3.8-32) or the usual install folders.

  Result:
      dist\rrxp_communicator.exe        console engine (32-bit, Windows 7 SP1+)
      dist\rrxp_gui.exe                 control panel (needs WebView2 Runtime 109 on Win7)
      release\RRXP_communicator_<v>\    + .zip, ready to copy to the Windows 7 PC
#>
param([switch]$Clean, [switch]$NoGui, [switch]$NoZip)
$ErrorActionPreference = "Stop"
<# Windows 7 / PowerShell 2.0 compatibility (from Patrick's build on Win7):
   $PSScriptRoot only exists from PowerShell 3.0 #>
if (-not $PSScriptRoot) {
    $PSScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
}
Set-Location -Path $PSScriptRoot
function Info($m) { Write-Host "[build-win7] $m" -ForegroundColor Cyan }
function Fail($m) { Write-Host "[build-win7] ERROR: $m" -ForegroundColor Red; exit 1 }

$sources = @("rrxp_communicator.py", "rrxp_version.py", "dxcluster_client.py",
             "rrxp_credentials.py", "rrxp_wsjtx_log.py", "rrxp_rotator.py", "rrxp_ini_upgrade.py",
             "tmate2_display.py", "tmate2_display_driver.py", "rc28_controller.py", "rrxp_communicator.default.ini",
             "rrxp_communicator.spec", "requirements-win7.txt", "rrxp_communicator.ico")
if (-not $NoGui) { $sources += @("rrxp_gui.py", "rrxp_gui.html", "rrxp_gui.spec") }
foreach ($f in $sources) { if (-not (Test-Path $f)) { Fail "missing source file: $f" } }

$Version = (Select-String -Path "rrxp_version.py" -Pattern '__version__\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
Info "RRXP communicator $Version"

# ---- 1. Python 3.8 32-bit -------------------------------------------------------
$probe = "import sys,struct;print('%d.%d-%d' % (sys.version_info[0],sys.version_info[1],struct.calcsize('P')*8));sys.exit(0 if sys.version_info[:2]==(3,8) and struct.calcsize('P')==4 else 3)"
$cands = @(@("py", "-3.8-32"),
           @("$env:LOCALAPPDATA\Programs\Python\Python38-32\python.exe"),
           @("${env:ProgramFiles(x86)}\Python38-32\python.exe"),
           @("C:\Python38-32\python.exe"), @("C:\Python38\python.exe"))
$Py = $null
foreach ($c in $cands) {
    if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
    $rest = @(); if ($c.Count -gt 1) { $rest = $c[1..($c.Count-1)] }
    $out = & $c[0] @rest -c $probe 2>$null
    if ($LASTEXITCODE -eq 0) { $Py = $c; Info "Python $out found: $($c -join ' ')"; break }
}
if (-not $Py) {
    Fail ("Python 3.8 32-bit not found. Install python-3.8.10.exe (Windows installer 32-bit) " +
          "from https://www.python.org/downloads/release/python-3810/ - tick 'py launcher'. " +
          "It can live next to your Python 3.13.")
}

# ---- 2. virtual environment -----------------------------------------------------
if ($Clean) {
    Info "clean: removing .venv38 build dist"
    Remove-Item -Recurse -Force .venv38, build, dist -ErrorAction SilentlyContinue
}
$VPy = Join-Path $PSScriptRoot ".venv38\Scripts\python.exe"
if (-not (Test-Path $VPy)) {
    Info "creating .venv38"
    $rest = @(); if ($Py.Count -gt 1) { $rest = $Py[1..($Py.Count-1)] }
    & $Py[0] @rest -m venv .venv38
    if ($LASTEXITCODE -ne 0) { Fail "venv creation failed" }
}
Info "installing pinned requirements (requirements-win7.txt)"
& $VPy -m pip install --disable-pip-version-check -q "pip<25"
& $VPy -m pip install --disable-pip-version-check -q -r requirements-win7.txt
if ($LASTEXITCODE -ne 0) { Fail "pip install failed (internet / proxy?)" }

# ---- 3. TMate2 reference files --------------------------------------------------
$ref = Join-Path $PSScriptRoot "tmate2_reference"
New-Item -ItemType Directory -Force -Path $ref | Out-Null
foreach ($f in @("format.py", "names.py", "layout.py")) {
    $t = Join-Path $ref $f
    if (-not (Test-Path $t)) {
        $up = Join-Path (Split-Path $PSScriptRoot -Parent) "tmate2_reference\$f"
        if (Test-Path $up) { Copy-Item $up $t; continue }
        Info "downloading tmate2_reference\$f"
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -UseBasicParsing -Uri "https://raw.githubusercontent.com/microenh/Tmate2/main/$f" -OutFile $t
        } catch { Fail "cannot download $f - copy format.py, names.py, layout.py into $ref" }
    }
}

# ---- 4. checks + PyInstaller ----------------------------------------------------
Info "syntax check with Python 3.8"
$pyfiles = @("rrxp_communicator.py", "rrxp_version.py", "dxcluster_client.py", "rrxp_credentials.py", "rrxp_wsjtx_log.py", "rrxp_rotator.py", "rrxp_ini_upgrade.py", "tmate2_display.py", "tmate2_display_driver.py", "rc28_controller.py")
if (-not $NoGui) { $pyfiles += "rrxp_gui.py" }
& $VPy -m py_compile @pyfiles
if ($LASTEXITCODE -ne 0) { Fail "syntax error in the sources" }
Info "running tests"
if (Test-Path "tests") {
    & $VPy -m unittest discover -s tests -q
    if ($LASTEXITCODE -ne 0) { Fail "tests failed" }
}
if (Test-Path "test_rrxp_regressions.py") {
    & $VPy -m unittest -q test_rrxp_regressions
    if ($LASTEXITCODE -ne 0) { Fail "regression tests failed" }
}

Info "PyInstaller: rrxp_communicator.exe"
& $VPy -m PyInstaller --noconfirm --clean rrxp_communicator.spec
if ($LASTEXITCODE -ne 0 -or -not (Test-Path "dist\rrxp_communicator.exe")) { Fail "PyInstaller failed" }
$exeVer = (& "dist\rrxp_communicator.exe" --version) 2>&1
Info "built: $exeVer"
if ("$exeVer" -notmatch [regex]::Escape($Version)) { Fail "EXE reports '$exeVer', expected $Version" }

if (-not $NoGui) {
    Info "PyInstaller: rrxp_gui.exe"
    & $VPy -m PyInstaller --noconfirm --clean rrxp_gui.spec
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path "dist\rrxp_gui.exe")) { Fail "PyInstaller (GUI) failed" }
}

# ---- 5. release folder + zip ----------------------------------------------------
# release notes of the main version this edition is built from (x.y.z-win7.N -> RELEASE_NOTES_x.y.z.md)
$mainVersion = ($Version -split '-win7')[0]
$notes = "RELEASE_NOTES_$mainVersion.md"
if (-not (Test-Path "..\$notes")) { Fail "..\$notes not found - add the release notes of $mainVersion first" }
$name = "RRXP_communicator_$Version"
$rel  = Join-Path $PSScriptRoot "release\$name"
Remove-Item -Recurse -Force $rel -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $rel | Out-Null
Copy-Item "dist\rrxp_communicator.exe", "rrxp_communicator.ico" $rel
Copy-Item "rrxp_communicator.default.ini" (Join-Path $rel "rrxp_communicator.default.ini")
if (-not $NoGui) { Copy-Item "dist\rrxp_gui.exe" $rel }
foreach ($f in @("install_win7.bat", "make_shortcut.vbs", "README_WIN7.txt", "CHANGELOG_WIN7.txt",
                 "..\README.md", "..\README.txt", "..\README_GUI.txt", "..\README_HRD_IP.txt", "..\CHANGELOG.txt", "..\$notes")) {
    if (Test-Path $f) { Copy-Item $f $rel }
}
if (Test-Path "userscripts") { Copy-Item -Recurse "userscripts" $rel }
Set-Content -Path (Join-Path $rel "VERSION.txt") -Value "RRXP communicator $Version" -Encoding ASCII

if (-not $NoZip) {
    $zip = Join-Path $PSScriptRoot "release\$name.zip"
    Remove-Item -Force $zip -ErrorAction SilentlyContinue
    <# PowerShell 2.0 has no Compress-Archive: zip with the build Python #>
    $zipBase = Join-Path $PSScriptRoot "release\$name"
    & $VPy -c "import shutil, sys; shutil.make_archive(sys.argv[1], 'zip', root_dir=sys.argv[2], base_dir=sys.argv[3])" $zipBase (Join-Path $PSScriptRoot "release") $name
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $zip)) { Fail "zip creation failed" }
    Info "zip: $zip"
}
Info "done: $rel"
