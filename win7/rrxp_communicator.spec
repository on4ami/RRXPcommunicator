# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for RRXP communicator - one-file EXE.
# Build:  .\build_windows.ps1        (or: pyinstaller --noconfirm --clean rrxp_communicator.spec)
# The version is read from rrxp_version.py and written into the EXE file properties.
from pathlib import Path
import re

root = Path(SPECPATH)

# ---- version from rrxp_version.py -------------------------------------------
_vtext = (root / "rrxp_version.py").read_text(encoding="utf-8")
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', _vtext).group(1)
_nums = [int(x) for x in re.findall(r"\d+", VERSION)[:3]]
_nums += [0] * (4 - len(_nums))
_vt = tuple(_nums[:4])

version_file = root / "build" / "file_version_info.txt"
version_file.parent.mkdir(exist_ok=True)
version_file.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={_vt}, prodvers={_vt}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'RRXP'),
      StringStruct('FileDescription', 'RRXP communicator - rig / TMate2 / SDR bridge (Windows 7 edition)'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'rrxp_communicator'),
      StringStruct('OriginalFilename', 'rrxp_communicator.exe'),
      StringStruct('ProductName', 'RRXP communicator'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""", encoding="utf-8")

# ---- bundled data -------------------------------------------------------------
datas = []
for folder in ("tmate2_reference", "userscripts"):
    if (root / folder).is_dir():
        datas.append((str(root / folder), folder))
    else:
        print(f"[spec] WARNING: folder '{folder}' not found - not bundled")

# ---- program icon: rrxp_communicator.ico in the source folder ---------------------
ICON = root / "rrxp_communicator.ico"
if not ICON.is_file():
    raise SystemExit(f"[spec] program icon not found: {ICON}")
print(f"[spec] icon: {ICON}")

hiddenimports = [
    "rrxp_version", "rrxp_credentials", "rrxp_wsjtx_log", "rrxp_rotator", "dxcluster_client",
    "tmate2_display", "tmate2_display_driver", "rc28_controller",   # tmate2_display is loaded via importlib
    "hid", "bitstruct", "serial", "serial.tools.list_ports",
    "pythoncom", "pywintypes", "win32com", "win32com.client",   # backend = omnirig
]

a = Analysis(
    [str(root / "rrxp_communicator.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "PIL"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="rrxp_communicator",
    debug=False,
    strip=False,
    upx=False,
    console=True,
    version=str(version_file),
    icon=str(ICON),
)
