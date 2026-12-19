# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the RRXP communicator GUI (rrxp_gui.exe, windowed).
# The GUI EXE also contains the engine (rrxp_gui.exe --engine ...).
# Version comes from rrxp_version.py (same as rrxp_communicator.exe).
# Build:  .\build_gui.bat
from pathlib import Path
import re

root = Path(SPECPATH)
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"',
                    (root / "rrxp_version.py").read_text(encoding="utf-8")).group(1)
_n = [int(x) for x in re.findall(r"\d+", VERSION)[:3]] + [0, 0, 0, 0]
_vt = tuple(_n[:4])
vfile = root / "build" / "gui_version_info.txt"
vfile.parent.mkdir(exist_ok=True)
vfile.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={_vt}, prodvers={_vt}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'RRXP'),
      StringStruct('FileDescription', 'RRXP communicator GUI (Windows 7 edition)'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'rrxp_gui'),
      StringStruct('OriginalFilename', 'rrxp_gui.exe'),
      StringStruct('ProductName', 'RRXP communicator'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""", encoding="utf-8")

ICON = root / "rrxp_communicator.ico"
if not ICON.is_file():
    raise SystemExit(f"[spec] program icon not found: {ICON}")
print(f"[spec] RRXP communicator GUI {VERSION}, icon: {ICON}")

datas = [(str(root / "rrxp_gui.html"), "."),
         (str(root / "rrxp_communicator.default.ini"), ".")]
for folder in ("tmate2_reference", "userscripts"):
    if (root / folder).is_dir():
        datas.append((str(root / folder), folder))
    else:
        print(f"[spec] WARNING: folder '{folder}' not found - not bundled")

a = Analysis(
    [str(root / "rrxp_gui.py")],
    pathex=[str(root)],
    datas=datas,
    hiddenimports=["rrxp_communicator", "rrxp_version", "dxcluster_client",
                   "rrxp_credentials", "rrxp_wsjtx_log", "rrxp_rotator", "rrxp_ini_upgrade",
                   "tmate2_display", "tmate2_display_driver", "rc28_controller",
                   "hid", "bitstruct", "serial", "serial.tools.list_ports",
                   "pythoncom", "pywintypes", "win32com", "win32com.client",
                   "webview", "webview.platforms.edgechromium", "clr"],
    excludes=["tkinter", "matplotlib", "numpy", "PIL"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
          name="rrxp_gui", debug=False, strip=False, upx=False,
          console=False,                 # windowed; the engine log is shown in the GUI
          version=str(vfile), icon=str(ICON))
