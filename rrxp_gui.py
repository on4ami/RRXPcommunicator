#!/usr/bin/env python3
# Part of RRXP communicator - version: see rrxp_version.py / CHANGELOG.txt
"""RRXP communicator GUI - control panel + built-in web browser.

One program, two roles:
  rrxp_gui.exe                 control panel (pywebview / Edge WebView2)
  rrxp_gui.exe --engine [...]  RRXP communicator engine (started by the GUI;
                               all rrxp_communicator options are accepted)

Deps:  py -m pip install pywebview   (+ engine deps: pyserial hidapi bitstruct pywin32)
Windows 10/11 have the Edge WebView2 runtime built in.
"""
from __future__ import annotations

import base64
import http.client
import html as htmlmod
import hashlib
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from collections import deque
from pathlib import Path, PurePosixPath
from typing import Optional

from rrxp_version import __version__, VERSION_DATE
from rrxp_ini_upgrade import upgrade_ini_file

GUI_NAME = "RRXP communicator"
GITHUB_RELEASE_API = "https://api.github.com/repos/on4ami/RRXPcommunicator/releases/latest"
UPDATE_SETTINGS_PATH = (Path(os.environ.get("LOCALAPPDATA") or
                             (Path.home() / "AppData" / "Local")) /
                       "RRXP_communicator" / "update_settings.json")
UPDATE_ARCHIVE_NAME = "RRXP_communicator_{version}.zip"
UPDATE_ROOT_FILES = {
    "rrxp_gui.exe", "rrxp_communicator.exe", "README_GUI.txt", "README.txt",
    "CHANGELOG.txt", "VERSION.txt", "rrxp_communicator.ico",
}
UPDATE_USER_SCRIPT = "userscripts/rrxp_sdr_sync.user.js"
_UPDATE_APPLIER = r"""param([int]$ParentPid, [string]$GuiTarget, [string]$ConsoleTarget, [switch]$Autostart)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$stage = Split-Path -Parent $PSCommandPath
$payload = Join-Path $stage 'payload'
$changes = New-Object System.Collections.ArrayList

function Replace-ManagedPath([string]$Source, [string]$Destination) {
    if (-not (Test-Path -LiteralPath $Source)) { return }
    $parent = Split-Path -Parent $Destination
    New-Item -ItemType Directory -Force -Path $parent | Out-Null
    $new = "$Destination.rrxp-update-new"
    $backup = "$Destination.rrxp-update-backup"
    $hadOld = $false
    if ((Test-Path -LiteralPath $new) -or (Test-Path -LiteralPath $backup)) {
        throw "An unfinished update file already exists beside $Destination"
    }
    try {
        $isDirectory = Test-Path -LiteralPath $Source -PathType Container
        if ($isDirectory) { Copy-Item -LiteralPath $Source -Destination $new -Recurse }
        else { Copy-Item -LiteralPath $Source -Destination $new }
        $hadOld = Test-Path -LiteralPath $Destination
        if ($hadOld) { Move-Item -LiteralPath $Destination -Destination $backup }
        Move-Item -LiteralPath $new -Destination $Destination
    } catch {
        if (Test-Path -LiteralPath $new) {
            Remove-Item -LiteralPath $new -Recurse -Force
        }
        if ($hadOld -and (Test-Path -LiteralPath $backup)) {
            Move-Item -LiteralPath $backup -Destination $Destination
        }
        throw
    }
    $null = $changes.Add([pscustomobject]@{
        Destination = $Destination; Backup = $backup; HadOld = $hadOld
    })
}

function Wait-Gone([scriptblock]$Find, [int]$Seconds) {
    # wait until no process matches, then force-close what is left (1.4.7)
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (-not @(& $Find)) { return }
        Start-Sleep -Milliseconds 500
    }
    foreach ($p in @(& $Find)) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 1
}

try {
    Wait-Process -Id $ParentPid -Timeout 20 -ErrorAction SilentlyContinue
    Stop-Process -Id $ParentPid -Force -ErrorAction SilentlyContinue
    # the onefile launcher, the engine (rrxp_gui.exe --engine) and browser windows of the
    # old GUI must be gone too, or the new GUI hangs on the shared WebView2 profile
    $guiExe = [IO.Path]::GetFullPath((Join-Path $GuiTarget 'rrxp_gui.exe'))
    Wait-Gone { Get-CimInstance Win32_Process -Filter "Name='rrxp_gui.exe'" |
        Where-Object { $_.ExecutablePath -and [IO.Path]::GetFullPath($_.ExecutablePath) -ieq $guiExe } } 15
    Wait-Gone { Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine -like '*RRXP communicator*webview*' } } 15
    if ($ConsoleTarget) {
        $consoleExe = Join-Path $ConsoleTarget 'rrxp_communicator.exe'
        do {
            $running = Get-CimInstance Win32_Process -Filter "Name='rrxp_communicator.exe'" |
                Where-Object { $_.ExecutablePath -and
                    [IO.Path]::GetFullPath($_.ExecutablePath) -ieq [IO.Path]::GetFullPath($consoleExe) }
            if ($running) { Start-Sleep -Seconds 1 }
        } while ($running)
    }
    Replace-ManagedPath (Join-Path $payload 'rrxp_gui.exe') (Join-Path $GuiTarget 'rrxp_gui.exe')
    if ($ConsoleTarget) {
        Replace-ManagedPath (Join-Path $payload 'rrxp_communicator.exe') (Join-Path $ConsoleTarget 'rrxp_communicator.exe')
    }
    $roots = @($GuiTarget)
    if ($ConsoleTarget -and
        -not [String]::Equals([IO.Path]::GetFullPath($GuiTarget),
                              [IO.Path]::GetFullPath($ConsoleTarget),
                              [StringComparison]::OrdinalIgnoreCase)) {
        $roots += $ConsoleTarget
    }
    foreach ($root in $roots) {
        foreach ($name in @('README_GUI.txt', 'README.txt', 'CHANGELOG.txt', 'VERSION.txt',
                            'rrxp_communicator.ico', 'userscripts\rrxp_sdr_sync.user.js')) {
            $source = Join-Path $payload $name
            $destination = Join-Path $root $name
            Replace-ManagedPath $source $destination
        }
    }
    # The helper inherited the old onefile process' PyInstaller variables; without
    # clearing them the new rrxp_gui.exe looks for python3xx.dll in the old,
    # already deleted _MEI folder ("Failed to load Python DLL").
    Get-ChildItem Env: | Where-Object { $_.Name -like '_PYI_*' -or $_.Name -like '_MEIPASS*' } |
        ForEach-Object { Remove-Item -LiteralPath "Env:$($_.Name)" -ErrorAction SilentlyContinue }
    $env:PYINSTALLER_RESET_ENVIRONMENT = '1'
    # engine was running before the update: start it again in the new GUI (1.4.13)
    if ($Autostart) {
        Start-Process -FilePath (Join-Path $GuiTarget 'rrxp_gui.exe') -WorkingDirectory $GuiTarget -ArgumentList '--autostart'
    } else {
        Start-Process -FilePath (Join-Path $GuiTarget 'rrxp_gui.exe') -WorkingDirectory $GuiTarget
    }
    foreach ($change in $changes) {
        if ($change.HadOld -and (Test-Path -LiteralPath $change.Backup)) {
            Remove-Item -LiteralPath $change.Backup -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    Start-Sleep -Seconds 2
    Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
} catch {
    for ($i = $changes.Count - 1; $i -ge 0; $i--) {
        $change = $changes[$i]
        if (Test-Path -LiteralPath $change.Destination) {
            Remove-Item -LiteralPath $change.Destination -Recurse -Force
        }
        if ($change.HadOld -and (Test-Path -LiteralPath $change.Backup)) {
            Move-Item -LiteralPath $change.Backup -Destination $change.Destination
        }
    }
    [void][System.Windows.Forms.MessageBox]::Show(
        "The update could not be completed. Your settings were not changed.`n`n$($_.Exception.Message)",
        'RRXP communicator update', 'OK', 'Error')
    exit 1
}
"""


def _clean_child_env() -> dict:
    """Environment for a program that must start as a NEW PyInstaller app.

    A onefile exe passes its own _PYI_* / _MEIPASS2 variables to child processes.
    A new rrxp_gui.exe started from them would reuse the old (deleted) _MEI
    folder and fail with "Failed to load Python DLL" (seen in the 1.4.3 -> 1.4.4
    in-app update).
    """
    env = {k: v for k, v in os.environ.items()
           if not (k.upper().startswith("_PYI_") or k.upper().startswith("_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _version_parts(version: str) -> Optional[tuple[int, int, int]]:
    match = re.fullmatch(r"[vV]?(\d+)\.(\d+)\.(\d+)", str(version).strip())
    return tuple(map(int, match.groups())) if match else None


def _is_newer_version(latest: str, current: str) -> bool:
    latest_parts = _version_parts(latest)
    current_parts = _version_parts(current)
    return latest_parts is not None and current_parts is not None and latest_parts > current_parts


def _update_asset(release: dict, version: str) -> Optional[dict]:
    expected_name = UPDATE_ARCHIVE_NAME.format(version=version)
    assets = release.get("assets", [])
    for asset in assets if isinstance(assets, list) else []:
        if not isinstance(asset, dict) or asset.get("name") != expected_name:
            continue
        url = asset.get("browser_download_url", "")
        if not isinstance(url, str):
            return None
        parsed = urllib.parse.urlparse(url)
        digest = asset.get("digest", "")
        size = asset.get("size")
        if (parsed.scheme != "https" or parsed.netloc.lower() != "github.com" or
                parsed.query or parsed.fragment or
                not parsed.path.startswith("/on4ami/RRXPcommunicator/releases/download/") or
                not isinstance(size, int) or size <= 0 or
                not isinstance(digest, str) or
                not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)):
            return None
        return {"url": url, "size": size, "sha256": digest.split(":", 1)[1].lower()}
    return None


def _powershell_executable() -> Optional[str]:
    executable = shutil.which("powershell.exe")
    if executable:
        return executable
    windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    fallback = windows / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return str(fallback) if fallback.is_file() else None


# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def bundle_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", app_dir()))


INI_PATH = app_dir() / "rrxp_communicator.ini"
BOOKMARKS_PATH = app_dir() / "rrxp_gui_bookmarks.json"
BOOKMARKS_SEEN_PATH = app_dir() / "rrxp_gui_bookmarks_seen.json"  # defaults already merged in
WINDOW_GEOMETRY_PATH = app_dir() / "rrxp_gui_windows.json"
RECEIVERS_PATH = app_dir() / "rrxp_gui_receivers.json"          # own receivers + recently opened
PUBLIC_CACHE_PATH = app_dir() / "rrxp_gui_public_receivers.json"  # downloaded public lists
OLD_CACHE_PATH = app_dir() / "rrxp_gui_kiwisdr_cache.json"      # 1.1.8 cache (read once)

# Public receiver lists. Each URL can be replaced in [gui] (key = "ini").
SOURCES = {
    "kiwisdr": {"label": "KiwiSDR / Web-888 list (rx.linkfanel.net)",
                "url": "http://rx.linkfanel.net/kiwisdr_com.js", "ini": "receiver_list_url"},
    "rxtx": {"label": "rx-tx.info (WebSDR, OpenWebRX, KiwiSDR) - HF only",
             "url": "https://rx-tx.info/map-sdr-points", "ini": "rxtx_list_url"},
    "ubersdr": {"label": "UberSDR instances (instances.ubersdr.org)",
                "url": "https://instances.ubersdr.org/", "ini": "ubersdr_list_url"},
}

# K9AY and Beverages are RRXP pages: they talk to the communicator over the CAT
# WebSocket themselves, so no sync script is injected (inject False).
DEFAULT_BOOKMARKS = [
    {"name": "K9AY", "url": "https://k9ay.rrxp.be", "inject": False},
    {"name": "Beverages", "url": "https://beverages.rrxp.be", "inject": False},
    {"name": "WebSDR Twente", "url": "http://websdr.ewi.utwente.nl:8901/", "inject": True},
]
# Defaults up to 1.4.22 that are no longer defaults (1.4.23).
RETIRED_DEFAULT_BOOKMARKS = [
    {"name": "RRXP receiver", "url": "http://bev.rrxp.be:2305/"},
    {"name": "Web-888 OO7P", "url": "https://web888.oo7p.be/"},
    {"name": "Web-888 local", "url": "http://localhost:8073"},
]
# Default URLs a bookmarks file from 1.4.22 or older already had on offer.
LEGACY_DEFAULT_BOOKMARK_URLS = [b["url"] for b in RETIRED_DEFAULT_BOOKMARKS] + [
    "http://websdr.ewi.utwente.nl:8901/"]
RX_TYPES = ["WebSDR", "KiwiSDR", "Web-888", "OpenWebRX", "UberSDR", "Other"]
SYNC_TYPES = ("WebSDR", "KiwiSDR", "Web-888", "OpenWebRX", "UberSDR")
DEFAULT_RECEIVERS = [
    {"type": "Other", "name": "RRXP receiver", "url": "http://bev.rrxp.be:2305/", "loc": "", "lat": None, "lon": None},
    {"type": "Web-888", "name": "Web-888 OO7P", "url": "https://web888.oo7p.be/", "loc": "", "lat": None, "lon": None},
    {"type": "Web-888", "name": "Web-888 local", "url": "http://localhost:8073", "loc": "", "lat": None, "lon": None},
    {"type": "WebSDR", "name": "WebSDR Twente", "url": "http://websdr.ewi.utwente.nl:8901/",
     "loc": "Enschede, NL (JO32KF)", "lat": 52.2292, "lon": 6.875},
]


def _bookmark_url_key(url) -> str:
    return str(url or "").strip().rstrip("/").lower()


def migrate_bookmarks(items, seen):
    """Bring a saved bookmark list up to the current defaults, once.

    Every default the list never had on offer is added (at the top, in the
    default order), and a retired default is removed when its name and URL are
    still unchanged. `seen` (rrxp_gui_bookmarks_seen.json) remembers what was
    done, so a default the user deletes or a retired one they add back stays
    the way they left it. A file from 1.4.22 or older has no `seen` yet.
    Returns (items, seen, changed)."""
    if not isinstance(seen, dict):
        seen = {}
    done = [str(u) for u in seen.get("defaults", LEGACY_DEFAULT_BOOKMARK_URLS)]
    retired_done = [str(u) for u in seen.get("retired", [])]
    done_keys = {_bookmark_url_key(u) for u in done}
    retired_keys = {_bookmark_url_key(u) for u in retired_done}
    have = {_bookmark_url_key(b.get("url")) for b in items if isinstance(b, dict)}
    out = list(items)
    changed = False
    for r in RETIRED_DEFAULT_BOOKMARKS:
        key = _bookmark_url_key(r["url"])
        if key in retired_keys:
            continue
        keep = [b for b in out if not (isinstance(b, dict) and _bookmark_url_key(b.get("url")) == key
                                       and str(b.get("name", "")).strip() == r["name"])]
        out = keep
        retired_done.append(r["url"])
        retired_keys.add(key)
        changed = True
    new = []
    for d in DEFAULT_BOOKMARKS:
        key = _bookmark_url_key(d["url"])
        if key in done_keys:
            continue
        if key not in have:
            new.append(dict(d))
        done.append(d["url"])
        done_keys.add(key)
        changed = True
    return new + out, {"defaults": done, "retired": retired_done}, changed


# --------------------------------------------------------------------------- #
# Window geometry persistence and monitor-boundary validation
# --------------------------------------------------------------------------- #
def _monitor_work_areas() -> list[tuple[int, int, int, int]]:
    """Return Windows monitor work areas as (left, top, right, bottom).

    The work area excludes the taskbar. A portable fallback is returned when
    the Win32 monitor APIs are unavailable.
    """
    try:
        import ctypes
        from ctypes import wintypes

        class RECT(ctypes.Structure):
            _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                        ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT),
                        ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]

        areas = []
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
            ctypes.POINTER(RECT), wintypes.LPARAM)

        def collect(hmon, _hdc, _rect, _data):
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(info)
            if ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                r = info.rcWork
                areas.append((int(r.left), int(r.top), int(r.right), int(r.bottom)))
            return True

        cb = callback_type(collect)
        ctypes.windll.user32.EnumDisplayMonitors(0, None, cb, 0)
        if areas:
            return areas
    except Exception:
        pass
    return [(0, 0, 1920, 1080)]


def _visible_area(rect, area) -> int:
    x, y, w, h = rect
    l, t, r, b = area
    return max(0, min(x + w, r) - max(x, l)) * max(0, min(y + h, b) - max(y, t))


def validate_window_geometry(geometry: dict | None, default=(100, 80, 1400, 900),
                             min_size=(640, 420), margin=32) -> dict:
    """Clamp saved geometry to a current monitor's working area.

    If the old monitor no longer exists, use the nearest current monitor.
    At least *margin* pixels of the title-bar region remain accessible.
    """
    g = geometry if isinstance(geometry, dict) else {}
    try:
        x = int(g.get("x", default[0])); y = int(g.get("y", default[1]))
        w = int(g.get("width", default[2])); h = int(g.get("height", default[3]))
    except (TypeError, ValueError):
        x, y, w, h = default

    areas = _monitor_work_areas()
    w = max(min_size[0], w); h = max(min_size[1], h)

    # Prefer the monitor with the largest overlap. If there is no overlap,
    # choose the work area nearest to the saved window centre.
    rect = (x, y, w, h)
    area = max(areas, key=lambda a: _visible_area(rect, a))
    if _visible_area(rect, area) == 0:
        cx, cy = x + w / 2, y + h / 2
        area = min(areas, key=lambda a: (
            (cx - min(max(cx, a[0]), a[2])) ** 2 +
            (cy - min(max(cy, a[1]), a[3])) ** 2))

    l, t, r, b = area
    aw, ah = max(1, r - l), max(1, b - t)
    w = min(w, aw); h = min(h, ah)
    x = min(max(x, l - w + margin), r - margin)
    y = min(max(y, t), b - margin)
    return {"x": int(x), "y": int(y), "width": int(w), "height": int(h)}


# --------------------------------------------------------------------------- #
# Zoom in the built-in browser windows (1.4.20)
# --------------------------------------------------------------------------- #
# pywebview turns the WebView2 browser accelerator keys off (outside --devtools),
# and that also blocks Ctrl+/Ctrl-. The keys are handled here instead, and the
# zoom level is remembered per site.
# Mouse wheel (1.4.37): Ctrl+Shift+wheel zooms; plain Ctrl+wheel no longer does
# (IsZoomControlEnabled off). ZOOM_WHEEL_JS posts each wheel step as a message
# that pywebview's own message handler ignores (unknown DOM node id).
ZOOM_LEVELS = (0.25, 0.33, 0.5, 0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75,
               2.0, 2.5, 3.0, 4.0, 5.0)
_ZOOM_IN_KEYS = (187, 107)      # Keys.Oemplus ('=' / '+'), Keys.Add (numpad +)
_ZOOM_OUT_KEYS = (189, 109)     # Keys.OemMinus, Keys.Subtract (numpad -)
_ZOOM_RESET_KEYS = (48, 96)     # Keys.D0, Keys.NumPad0


def valid_zoom(value, default=1.0) -> float:
    """A saved zoom factor, limited to the range WebView2 accepts here."""
    try:
        z = float(value)
    except (TypeError, ValueError):
        return default
    if z != z:                  # NaN
        return default
    return round(min(max(z, ZOOM_LEVELS[0]), ZOOM_LEVELS[-1]), 3)


def next_zoom(current, direction: int) -> float:
    """Next browser zoom level: direction +1 = in, -1 = out, 0 = 100 %."""
    if not direction:
        return 1.0
    cur = valid_zoom(current)
    if direction > 0:
        return next((z for z in ZOOM_LEVELS if z > cur + 0.005), ZOOM_LEVELS[-1])
    return next((z for z in reversed(ZOOM_LEVELS) if z < cur - 0.005), ZOOM_LEVELS[0])


ZOOM_WHEEL_NODE = "__rrxp_zoom__"
ZOOM_WHEEL_JS = r"""
(function () {
  if (window.__rrxpZoomWheel) return;
  window.__rrxpZoomWheel = true;
  var wv = window.chrome && window.chrome.webview;
  if (!wv || !wv.postMessage) return;
  var last = 0;
  window.addEventListener("wheel", function (e) {
    if (!e.ctrlKey || !e.shiftKey || e.altKey) return;
    e.preventDefault();
    e.stopPropagation();
    var d = e.deltaY || e.deltaX;        // Shift can turn the wheel into deltaX
    var now = Date.now();
    if (!d || now - last < 60) return;   // one step per notch, also on a touchpad
    last = now;
    wv.postMessage(["pywebviewEventHandler", JSON.stringify({
      event: {type: "rrxp-zoom"}, nodeId: "%NODE%" + (d < 0 ? "in" : "out")}), "0"]);
  }, {passive: false, capture: true});
})();
""".replace("%NODE%", ZOOM_WHEEL_NODE)


def zoom_message_direction(message_json: str):
    """+1 / -1 for a Ctrl+Shift+wheel message from ZOOM_WHEEL_JS, else None."""
    try:
        msg = json.loads(message_json)
        if not isinstance(msg, list) or len(msg) != 3 or msg[0] != "pywebviewEventHandler":
            return None
        node = json.loads(msg[1]).get("nodeId", "")
    except Exception:
        return None
    if node == ZOOM_WHEEL_NODE + "in":
        return 1
    if node == ZOOM_WHEEL_NODE + "out":
        return -1
    return None


def zoom_key_direction(keycode: int, ctrl: bool, alt: bool = False):
    """Ctrl + / Ctrl - / Ctrl 0 (also on the numeric keypad) -> +1 / -1 / 0.
    Ctrl+Alt (= AltGr) is left alone. None = not a zoom key."""
    if not ctrl or alt:
        return None
    if keycode in _ZOOM_IN_KEYS:
        return 1
    if keycode in _ZOOM_OUT_KEYS:
        return -1
    if keycode in _ZOOM_RESET_KEYS:
        return 0
    return None


# Hard refresh (1.4.22): Ctrl+F5 and Ctrl+Shift+R reload the page without the
# cache, like Edge/Chrome. Plain F5 is not taken: it stays with the page
# (contest F-keys), the same as the other browser shortcuts.
_HARD_RELOAD_F5 = 116           # Keys.F5
_HARD_RELOAD_R = 82             # Keys.R


def hard_reload_key(keycode: int, ctrl: bool, shift: bool = False, alt: bool = False) -> bool:
    """True for Ctrl+F5 (with or without Shift) and Ctrl+Shift+R.
    Ctrl+Alt (= AltGr) and plain F5 are left alone."""
    if not ctrl or alt:
        return False
    if keycode == _HARD_RELOAD_F5:
        return True
    return keycode == _HARD_RELOAD_R and shift


def _read_window_geometries() -> dict:
    try:
        data = json.loads(WINDOW_GEOMETRY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_window_geometries(data: dict) -> None:
    tmp = WINDOW_GEOMETRY_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, WINDOW_GEOMETRY_PATH)

# --------------------------------------------------------------------------- #
# Engine role: run rrxp_communicator.main() in this process
# --------------------------------------------------------------------------- #
def run_engine(argv: list[str]) -> int:
    """'quit' on stdin (or stdin EOF) raises KeyboardInterrupt in the main
    thread, so rrxp_communicator's own shutdown code runs normally."""
    import _thread

    def watch_stdin():
        try:
            for line in sys.stdin:
                if line.strip().lower() in ("quit", "stop", "exit"):
                    break
        except Exception:
            pass
        _thread.interrupt_main()

    if sys.stdin is not None and not sys.stdin.isatty():
        threading.Thread(target=watch_stdin, daemon=True).start()
    sys.argv = ["rrxp_communicator"] + argv
    import rrxp_communicator
    try:
        return int(rrxp_communicator.main() or 0)
    except KeyboardInterrupt:
        return 0


# --------------------------------------------------------------------------- #
# INI handling that keeps comments and layout
# --------------------------------------------------------------------------- #
_SEC_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_KEY_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*[=:]\s*(.*?)\s*$")


def ini_read_values(text: str) -> dict:
    out: dict = {}
    sec = None
    for line in text.splitlines():
        if line.lstrip().startswith(("#", ";")):
            continue
        m = _SEC_RE.match(line)
        if m:
            sec = m.group(1).strip().lower()
            out.setdefault(sec, {})
            continue
        m = _KEY_RE.match(line)
        if m and sec:
            out[sec][m.group(1).lower()] = re.split(r"\s+[#;]", m.group(2), 1)[0].strip()
    return out


AUTOSTART_DEFAULT_DELAY = 30


# RRXPv2 look (1.4.41): page background, text colour of the "Connecting" page
THEMES = {"classic": ("#F4F6F9", "#555"), "dark": ("#111111", "#ddd"), "light": ("#eef0f3", "#1e2329")}


def gui_theme(gui: dict) -> str:
    """[gui] theme: classic (default), dark or light (as in RRXPv2)."""
    val = str(gui.get("theme") or "").strip().lower()
    return val if val in THEMES else "classic"


def themed_ui(ui: str, theme: str) -> str:
    """The page starts in its theme, so there is no flash of the classic look."""
    if theme == "classic":
        return ui
    return ui.replace('<html lang="en">', f'<html lang="en" data-theme="{theme}">', 1)


def autostart_settings(gui: dict) -> tuple:
    """(enabled, delay seconds) from the [gui] section (1.4.26).

    autostart = seconds after launch (0 = at once), off/no = never.
    Without it the 1.4.24 keys auto_start / auto_start_delay are read;
    nothing set = on, 30 s."""
    val = str(gui.get("autostart") or "").strip()
    if not val:
        if re.fullmatch(r"(no|false|0|off)", str(gui.get("auto_start") or "yes").strip(), re.I):
            return False, AUTOSTART_DEFAULT_DELAY
        val = str(gui.get("auto_start_delay") or "").strip()
    if re.fullmatch(r"(no|false|off|never|disabled?)", val, re.I):
        return False, AUTOSTART_DEFAULT_DELAY
    if re.fullmatch(r"(yes|true|on)", val, re.I) or not val:
        return True, AUTOSTART_DEFAULT_DELAY
    try:
        delay = int(float(val.lower().rstrip("s").strip()))
    except ValueError:
        delay = AUTOSTART_DEFAULT_DELAY
    return True, max(0, min(delay, 600))


def ini_update(text: str, values: dict) -> str:
    """Set {section: {key: value}}; existing lines edited in place (comments
    kept), missing keys added at the end of their section, missing sections
    appended. Value "\\x00DEL" removes the key."""
    lines = text.splitlines()
    todo = {s.lower(): {k.lower(): str(v) for k, v in kv.items()} for s, kv in values.items()}
    sec = None
    sec_end: dict = {}
    for i, line in enumerate(lines):
        m = _SEC_RE.match(line)
        if m:
            sec = m.group(1).strip().lower()
            sec_end[sec] = i
            continue
        if sec is None:
            continue
        if line.strip():
            sec_end[sec] = i
        if line.lstrip().startswith(("#", ";")):
            continue
        m = _KEY_RE.match(line)
        if m and sec in todo and m.group(1).lower() in todo[sec] and todo[sec][m.group(1).lower()] == "\x00DEL":
            todo[sec].pop(m.group(1).lower())
            lines[i] = "\x00DEL"
            continue
        if m and sec in todo and m.group(1).lower() in todo[sec]:
            lines[i] = f"{m.group(1)} = {todo[sec].pop(m.group(1).lower())}".rstrip()
    inserts = []
    for s, kv in todo.items():
        if not kv:
            continue
        new = [f"{k} = {v}".rstrip() for k, v in kv.items() if v != "\x00DEL"]
        if not new:
            continue
        if s in sec_end:
            inserts.append((sec_end[s] + 1, new))
        else:
            lines += ["", f"[{s}]"] + new
    for pos, new in sorted(inserts, reverse=True):
        lines[pos:pos] = new
    lines = [ln for ln in lines if ln != "\x00DEL"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# Userscript injection for the built-in browser (Tampermonkey replacement)
# --------------------------------------------------------------------------- #
GM_SHIM = r"""
(function(){
 if (window.__rrxpInjected) return; window.__rrxpInjected = true;
 var GM_info = {script:{name:'rrxp_sdr_sync (built-in)',version:'%VER%'}, scriptHandler:'RRXP GUI'};
 var unsafeWindow = window;
 function GM_getValue(k,d){try{var v=localStorage.getItem('rrxp_gm_'+k);return v===null?d:JSON.parse(v);}catch(e){return d;}}
 function GM_setValue(k,v){try{localStorage.setItem('rrxp_gm_'+k,JSON.stringify(v));}catch(e){}}
 function GM_deleteValue(k){try{localStorage.removeItem('rrxp_gm_'+k);}catch(e){}}
 function GM_addStyle(css){var s=document.createElement('style');s.textContent=css;(document.head||document.documentElement).appendChild(s);return s;}
 function GM_registerMenuCommand(){return 0;}
 function GM_log(){console.log.apply(console,arguments);}
 function GM_notification(t){console.log('[RRXP]',t&&t.text||t);}
 function GM_xmlhttpRequest(o){
   var ctl=new AbortController(), init={method:o.method||'GET',headers:o.headers||{},signal:ctl.signal};
   if(o.data!==undefined) init.body=o.data;
   var t=o.timeout?setTimeout(function(){ctl.abort(); o.ontimeout&&o.ontimeout({});},o.timeout):null;
   fetch(o.url,init).then(function(r){return r.text().then(function(txt){
       if(t)clearTimeout(t);
       var resp={status:r.status,statusText:r.statusText,responseText:txt,finalUrl:r.url,
                 responseHeaders:Array.from(r.headers.entries()).map(function(h){return h[0]+': '+h[1];}).join('\r\n')};
       if(o.responseType==='json'){try{resp.response=JSON.parse(txt);}catch(e){resp.response=null;}} else resp.response=txt;
       o.onload&&o.onload(resp);});})
    .catch(function(e){if(t)clearTimeout(t); if(e&&e.name==='AbortError')return; o.onerror&&o.onerror({error:String(e)});});
   return {abort:function(){ctl.abort();}};
 }
 var GM={getValue:function(k,d){return Promise.resolve(GM_getValue(k,d));},
         setValue:function(k,v){GM_setValue(k,v);return Promise.resolve();},
         xmlHttpRequest:GM_xmlhttpRequest, addStyle:GM_addStyle, info:GM_info};
 try {
%SCRIPT%
 } catch(e) { console.error('[RRXP] userscript error', e); }
})();
"""


# --------------------------------------------------------------------------- #
# WinKeyer bridge for the built-in browser (1.4.3)
# --------------------------------------------------------------------------- #
# WebView2 does not keep a Web Serial permission between starts, so the RRXPV2
# page asked for the WinKeyer COM port every time. With [winkeyer] port set,
# this script (added before the page's own scripts) gives navigator.serial a
# virtual port that talks to ws://127.0.0.1:<wsrigctl port>/winkeyer, where the
# communicator opens the real COM port. No picker, nothing to remember.
WINKEYER_JS = r"""
(function(){
 /* RRXP communicator 1.4.3: virtual Web Serial port for the WinKeyer.
    RRXP communicator opens the COM port from [winkeyer] port itself, so the
    page never needs the browser's COM-port picker (WebView2 forgets that choice). */
 try {
 if (window.__rrxpWinKeyer || !navigator.serial) return;
 window.__rrxpWinKeyer = true;
 var CFG = %CFG%;
 function allowed(o){ o = String(o || '').toLowerCase(); return CFG.origins.some(function(p){
   p = String(p || '').toLowerCase().replace(/\/+$/, ''); var i = p.indexOf('://*.');
   if (i < 0) return o === p;
   var pre = p.slice(0, i + 3), dom = p.slice(i + 5);
   if (o.indexOf(pre) !== 0) return false;
   var rest = o.slice(pre.length);
   return rest === dom || rest.slice(-(dom.length + 1)) === '.' + dom; }); }
 if (CFG.origins && CFG.origins.length && !allowed(location.origin)) return;
 var INFO = {usbVendorId: 0x5252, usbProductId: 0x574B};
 var S = navigator.serial;
 var realGet = S.getPorts ? S.getPorts.bind(S) : function(){ return Promise.resolve([]); };
 function err(name, msg){ try { return new DOMException(msg, name); } catch (e) { var x = new Error(msg); x.name = name; return x; } }
 function VPort(){ this.readable = null; this.writable = null; this._ws = null; this._ctl = null; }
 VPort.prototype.getInfo = function(){ return {usbVendorId: INFO.usbVendorId, usbProductId: INFO.usbProductId}; };
 VPort.prototype.getSignals = function(){ return Promise.resolve({dataCarrierDetect:false, clearToSend:true, ringIndicator:false, dataSetReady:true}); };
 VPort.prototype.setSignals = function(){ return Promise.resolve(); };
 VPort.prototype.forget = function(){ return Promise.resolve(); };
 VPort.prototype.addEventListener = function(){}; VPort.prototype.removeEventListener = function(){};
 VPort.prototype._newReadable = function(){
   var self = this;
   self.readable = new ReadableStream({
     start: function(c){ self._ctl = c; },
     cancel: function(){ self._ctl = null; if (self._ws) setTimeout(function(){ if (self._ws && !self._ctl) self._newReadable(); }, 0); }
   });
 };
 VPort.prototype._lost = function(reason){
   var c = this._ctl; this._ctl = null; this._ws = null; this.readable = null; this.writable = null;
   if (c) { try { c.error(err('NetworkError', reason || 'WinKeyer connection to RRXP communicator lost')); } catch (e) {} }
 };
 VPort.prototype.open = function(opts){
   var self = this; opts = opts || {};
   if (self._ws) return Promise.reject(err('InvalidStateError', 'The port is already open.'));
   return new Promise(function(resolve, reject){
     var url = CFG.url + '?baud=' + encodeURIComponent(opts.baudRate || 1200) + '&stop=' + encodeURIComponent(opts.stopBits || 2);
     var ws, done = false;
     try { ws = new WebSocket(url); } catch (e) { reject(err('NetworkError', String(e))); return; }
     ws.binaryType = 'arraybuffer';
     var timer = setTimeout(function(){ if (!done) { done = true; try { ws.close(); } catch (e) {}
       reject(err('NetworkError', 'RRXP communicator does not answer for the WinKeyer (' + CFG.port + ') - is the engine running?')); } }, 5000);
     ws.onmessage = function(ev){
       if (!done) {
         var hello = {}; try { hello = JSON.parse(ev.data); } catch (e) {}
         done = true; clearTimeout(timer);
         if (!hello.ok) { try { ws.close(); } catch (e) {} reject(err('NetworkError', 'RRXP communicator: ' + (hello.error || 'WinKeyer port not available'))); return; }
         self._ws = ws; self._newReadable();
         self.writable = new WritableStream({ write: function(chunk){
           if (!self._ws || self._ws.readyState !== 1) throw err('NetworkError', 'WinKeyer connection to RRXP communicator lost');
           self._ws.send(chunk instanceof ArrayBuffer ? chunk : new Uint8Array(chunk.buffer || chunk, chunk.byteOffset || 0, chunk.byteLength));
         }});
         console.log('[RRXP] WinKeyer via RRXP communicator on ' + (hello.port || CFG.port));
         resolve();
         return;
       }
       if (typeof ev.data !== 'string' && self._ctl) { try { self._ctl.enqueue(new Uint8Array(ev.data)); } catch (e) {} }
     };
     ws.onerror = function(){ if (!done) { done = true; clearTimeout(timer);
       reject(err('NetworkError', 'RRXP communicator WinKeyer bridge not reachable (' + CFG.url + ') - engine running, port in use, or origin not in [winkeyer] allowed_origins?')); } };
     ws.onclose = function(){ if (!done) { done = true; clearTimeout(timer);
         reject(err('NetworkError', 'RRXP communicator refused the WinKeyer connection')); return; }
       if (self._ws === ws) self._lost(); };
   });
 };
 VPort.prototype.close = function(){
   var ws = this._ws, c = this._ctl; this._ws = null; this._ctl = null; this.readable = null; this.writable = null;
   if (c) { try { c.close(); } catch (e) {} }
   if (ws) { try { ws.close(1000); } catch (e) {} }
   return Promise.resolve();
 };
 var vport = new VPort();
 S.requestPort = function(){ return Promise.resolve(vport); };
 S.getPorts = function(){ return realGet().then(function(list){ return [vport].concat(list || []); }, function(){ return [vport]; }); };
 } catch (e) { console.error('[RRXP] WinKeyer bridge script error', e); }
})();
"""


# --------------------------------------------------------------------------- #
# Audio output selection for the built-in browser
# --------------------------------------------------------------------------- #
_MMDEV_RENDER = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render"
_PKEY_DESC = "{a45c254e-df1c-4efd-8020-67d146a850e0},2"       # "Speakers"
_PKEY_IFACE = "{b3f8fa53-0004-438e-9003-51a46e139bfc},6"      # "Realtek(R) Audio"


def list_audio_outputs() -> list[str]:
    try:
        import winreg
    except ImportError:
        return []
    names = set()
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _MMDEV_RENDER, 0,
                              winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0))
    except OSError:
        return []
    with root:
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, sub) as dk:
                    if winreg.QueryValueEx(dk, "DeviceState")[0] != 1:      # 1 = active
                        continue
                with winreg.OpenKey(root, sub + r"\Properties") as pk:
                    desc = winreg.QueryValueEx(pk, _PKEY_DESC)[0]
                    try:
                        iface = winreg.QueryValueEx(pk, _PKEY_IFACE)[0]
                    except OSError:
                        iface = ""
                names.add(f"{desc} ({iface})" if iface else desc)
            except OSError:
                continue
    return sorted(names, key=str.lower)


def _wave_names() -> list[str]:
    import ctypes
    from ctypes import wintypes

    class CAPS(ctypes.Structure):
        _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD), ("vDriverVersion", wintypes.UINT),
                    ("szPname", wintypes.WCHAR * 32), ("dwFormats", wintypes.DWORD),
                    ("wChannels", wintypes.WORD), ("wReserved1", wintypes.WORD),
                    ("dwSupport", wintypes.DWORD)]
    w = ctypes.windll.winmm
    out = []
    for i in range(w.waveOutGetNumDevs()):
        c = CAPS()
        if w.waveOutGetDevCapsW(i, ctypes.byref(c), ctypes.sizeof(c)) == 0:
            out.append(c.szPname)
    return out


def find_wave_device(label: str):
    """WinMM names are cut to 31 characters: match on the longest prefix."""
    if not label:
        return 0xFFFFFFFF, "system default"                     # WAVE_MAPPER
    names = _wave_names()
    L = label.lower()
    best = None
    for i, n in enumerate(names):
        nl = n.lower().strip()
        if nl and (L.startswith(nl) or nl.startswith(L) or nl in L):
            if best is None or len(n) > len(names[best]):
                best = i
    if best is None:
        return None, ", ".join(names) or "none"
    return best, names[best]


def play_tone(dev: int, freq: float = 700.0, secs: float = 0.6, rate: int = 48000):
    import ctypes
    import struct as st
    from ctypes import wintypes

    class FMT(ctypes.Structure):
        _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD),
                    ("nSamplesPerSec", wintypes.DWORD), ("nAvgBytesPerSec", wintypes.DWORD),
                    ("nBlockAlign", wintypes.WORD), ("wBitsPerSample", wintypes.WORD),
                    ("cbSize", wintypes.WORD)]

    class HDR(ctypes.Structure):
        pass
    HDR._fields_ = [("lpData", ctypes.c_char_p), ("dwBufferLength", wintypes.DWORD),
                    ("dwBytesRecorded", wintypes.DWORD), ("dwUser", ctypes.c_size_t),
                    ("dwFlags", wintypes.DWORD), ("dwLoops", wintypes.DWORD),
                    ("lpNext", ctypes.POINTER(HDR)), ("reserved", ctypes.c_size_t)]
    n = int(rate * secs)
    fade = int(rate * 0.01)
    pcm = b"".join(st.pack("<hh", v, v) for v in (
        int(9000 * math.sin(2 * math.pi * freq * i / rate) * min(1, i / fade, (n - i) / fade))
        for i in range(n)))
    w = ctypes.windll.winmm
    fmt = FMT(1, 2, rate, rate * 4, 4, 16, 0)
    h = wintypes.HANDLE()
    if w.waveOutOpen(ctypes.byref(h), wintypes.UINT(dev), ctypes.byref(fmt), 0, 0, 0) != 0:
        return
    buf = ctypes.create_string_buffer(pcm, len(pcm))
    hdr = HDR(ctypes.cast(buf, ctypes.c_char_p), len(pcm), 0, 0, 0, 0, None, 0)
    w.waveOutPrepareHeader(h, ctypes.byref(hdr), ctypes.sizeof(hdr))
    w.waveOutWrite(h, ctypes.byref(hdr), ctypes.sizeof(hdr))
    t0 = time.time()
    while not (hdr.dwFlags & 1) and time.time() - t0 < secs + 3:   # WHDR_DONE
        time.sleep(0.05)
    w.waveOutReset(h)
    w.waveOutUnprepareHeader(h, ctypes.byref(hdr), ctypes.sizeof(hdr))
    w.waveOutClose(h)


# --------------------------------------------------------------------------- #
# Rotator for the K9AY / Beverages pages (1.4.27)
# --------------------------------------------------------------------------- #
# A logger or rotator program turns "RRXP communicator" (Hamlib rotctld TCP or
# PstRotator UDP, see rrxp_rotator.py). This script, added before the RRXP
# page's own scripts, gets each heading from ws://127.0.0.1:<wsrigctl port>/rotator
# and selects the page's receive direction closest to it, exactly as a click on
# the page's compass does ({cmd:"tune", ch:0, rx:"rx135"} on the page's own
# connection). The directions (receivers with id + direction) are read from the
# page's own config answers, so this follows the site's setup: Beverages 8
# directions, K9AY 4. The chosen direction is reported back for rotctld "p".
ROTATOR_JS = r"""
(function(){
 /* RRXP communicator 1.4.27: rotator headings -> RRXP receive direction */
 try {
 if (window.__rrxpRotator || !window.WebSocket) return;
 window.__rrxpRotator = true;
 var CFG = %CFG%;
 function allowed(o){ o = String(o || '').toLowerCase(); return CFG.origins.some(function(p){
   p = String(p || '').toLowerCase().replace(/\/+$/, ''); var i = p.indexOf('://*.');
   if (i < 0) return o === p;
   var pre = p.slice(0, i + 3), dom = p.slice(i + 5);
   if (o.indexOf(pre) !== 0) return false;
   var rest = o.slice(pre.length);
   return rest === dom || rest.slice(-(dom.length + 1)) === '.' + dom; }); }
 if (CFG.origins && CFG.origins.length && !allowed(location.origin)) return;
 var NW = window.WebSocket, send0 = NW.prototype.send;
 var LOCAL = /^wss?:\/\/(127\.0\.0\.1|localhost|\[::1\])[:\/]/i;
 var ctl = null, rxs = [], enabled = null, pending = null, cur = '', reported = '', cws = null;
 var st = window.__rrxpRotatorState = {directions: 0, current: '', last: null, connected: false};
 function say(type, o){ o = o || {}; o.type = type; o.page = location.host;
   try { if (cws && cws.readyState === 1) send0.call(cws, JSON.stringify(o)); } catch (e) {} }
 function dirOf(id){ for (var i = 0; i < rxs.length; i++) if (rxs[i].id === id) return +rxs[i].direction;
   var m = /(\d+)$/.exec(id || ''); return m ? +m[1] % 360 : null; }
 function report(id){ if (!id) return; cur = id; st.current = id;
   if (id === reported && cws && cws.__told) return;
   var az = dirOf(id); if (az === null) return;
   var nm = ''; for (var i = 0; i < rxs.length; i++) if (rxs[i].id === id) nm = String(rxs[i].beverage || '');
   say('pos', {az: az, rx: id, name: nm}); reported = id; if (cws) cws.__told = true; }
 function list(){ var r = rxs;
   if (enabled && enabled.length) { var f = rxs.filter(function(x){ return enabled.indexOf(x.id) >= 0; }); if (f.length) r = f; }
   return r; }
 function nearest(az){ var best = null, bd = 1e9;
   list().forEach(function(x){ var d = Math.abs((+x.direction - az) % 360); d = Math.min(d, 360 - d);
     if (d < bd) { bd = d; best = x; } }); return best; }
 function apply(az){
   if (!isFinite(az)) return; st.last = az;
   if (!rxs.length || !ctl || ctl.readyState !== 1) { pending = az; return; }
   pending = null;
   var r = nearest(((az % 360) + 360) % 360); if (!r) return;
   try { send0.call(ctl, JSON.stringify({cmd: 'tune', ch: 0, rx: r.id})); } catch (e) { pending = az; return; }
   reported = ''; report(r.id); }
 function learn(o){
   if (!o || typeof o !== 'object') return;
   if (Array.isArray(o.receivers)) {
     var r = o.receivers.filter(function(x){ return x && typeof x.id === 'string' && x.direction !== null && x.direction !== '' && isFinite(+x.direction); });
     if (r.length) { rxs = r; st.directions = r.length; if (cur) { reported = ''; report(cur); } }
   }
   var en = Array.isArray(o.enabled_rx) ? o.enabled_rx : o.enabled;
   if (Array.isArray(en) && en.length && en.every(function(x){ return typeof x === 'string'; })) enabled = en;
   var ch = o.channels || o.chans || o.ch;
   if (Array.isArray(ch) && ch[0] && typeof ch[0].rx === 'string') report(ch[0].rx);
   else if (o.type === 'state' && typeof o.rx === 'string') report(o.rx);
   if (pending !== null) apply(pending);
 }
 function onCtl(ev){ var d = ev.data; if (typeof d !== 'string') return;
   if (d.indexOf('receivers') < 0 && d.indexOf('"rx"') < 0 && d.indexOf('enabled_rx') < 0) return;
   try { learn(JSON.parse(d)); } catch (e) {} }
 NW.prototype.send = function(d){
   try {
     if (this !== ctl && this !== cws && typeof d === 'string' && d.charAt(0) === '{' && d.indexOf('"cmd"') > 0 && !LOCAL.test(this.url || '')) {
       ctl = this; this.addEventListener('message', onCtl);
       var self = this; setTimeout(function(){ if (pending !== null && ctl === self) apply(pending); }, 0);
     }
     if (this === ctl && typeof d === 'string' && d.indexOf('"tune"') > 0 && d.indexOf('"rx"') > 0) {
       var m = JSON.parse(d); if (m && m.cmd === 'tune' && m.ch === 0 && m.rx) setTimeout(function(){ report(m.rx); }, 0);
     }
   } catch (e) {}
   return send0.apply(this, arguments); };
 if (window.fetch) { var f0 = window.fetch; window.fetch = function(){
   var p = f0.apply(this, arguments);
   try { p.then(function(r){ try { if ((r.headers.get('content-type') || '').indexOf('json') >= 0) r.clone().json().then(learn, function(){}); } catch (e) {} }, function(){}); } catch (e) {}
   return p; }; }
 function connect(){
   var ws; try { ws = new NW(CFG.url); } catch (e) { setTimeout(connect, 5000); return; }
   cws = ws;
   ws.onopen = function(){ st.connected = true; if (cur) { reported = ''; report(cur); } };
   ws.onmessage = function(ev){ var m; try { m = JSON.parse(ev.data); } catch (e) { return; }
     if (m && m.type === 'az') apply(+m.az); };
   ws.onclose = function(){ st.connected = false; if (cws === ws) cws = null; setTimeout(connect, 5000); };
   ws.onerror = function(){};
 }
 connect();
 } catch (e) { try { console.warn('RRXP rotator script', e); } catch (x) {} }
})();
"""


AUDIO_JS = r"""
(function(label){
 if (window.__rrxpAudio) { window.__rrxpAudio.set(label); return; }
 var want = label || '', KEY = 'rrxp_sink', ctxs = new Set();
 var st = window.__rrxpAudioState = {want: want, sinkId: null, devices: [], contexts: 0,
          applied: 0, media: 0, errors: [], frame: (window.top === window ? 'top' : 'frame'),
          early: !document.body};
 function err(m){ st.errors.push(String(m)); if (st.errors.length > 8) st.errors.shift(); }
 function log(){ try{ console.log.apply(console, ['[RRXP audio]'].concat([].slice.call(arguments))); }catch(e){} }
 function cached(){ try { var c = JSON.parse(localStorage.getItem(KEY) || 'null');
                          return c && c.label === want ? c.id : null; } catch(e) { return null; } }
 var sinkId = want ? cached() : '';
 st.sinkId = sinkId;
 async function outputs(){
   if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) { err('no mediaDevices'); return []; }
   var o = (await navigator.mediaDevices.enumerateDevices()).filter(function(x){ return x.kind === 'audiooutput'; });
   if (!o.some(function(x){ return x.label; })) {
     try { var s = await navigator.mediaDevices.getUserMedia({audio: true});
           s.getTracks().forEach(function(t){ t.stop(); });
           o = (await navigator.mediaDevices.enumerateDevices()).filter(function(x){ return x.kind === 'audiooutput'; });
     } catch(e) { err('permission: ' + (e && e.name)); }
   }
   st.devices = o.map(function(x){ return x.label || '(no label)'; });
   return o;
 }
 async function resolve(lbl){
   if (!lbl) return '';
   var o = await outputs(), L = lbl.toLowerCase();
   var m = o.find(function(x){ return x.label.toLowerCase() === L; }) ||
           o.find(function(x){ var l = x.label.toLowerCase(); return l && (l.indexOf(L) >= 0 || L.indexOf(l) >= 0); });
   if (!m) { err('device not found: ' + lbl); return null; }
   return m.deviceId;
 }
 function apply(t){
   if (sinkId === null || !t || !t.setSinkId) return;
   var cur = (t.sinkId && typeof t.sinkId === 'object') ? '' : (t.sinkId || '');
   if (t.__rrxpSink === sinkId && cur === sinkId) return;
   t.__rrxpSink = sinkId;
   t.setSinkId(sinkId).then(function(){ st.applied++; log('output ->', want || 'default'); })
     .catch(function(e){ t.__rrxpSink = undefined; err('setSinkId: ' + (e && e.name)); });
 }
 function applyAll(){ ctxs.forEach(apply); document.querySelectorAll('audio,video').forEach(apply); }
 var AC = window.AudioContext || window.webkitAudioContext;
 if (AC && !AC.__rrxp) {
   var Wrapped = function(o){
     var opts = Object.assign({}, o || {}), c;
     if (sinkId && !opts.sinkId) opts.sinkId = sinkId;
     try { c = new AC(opts); } catch(e) { err('ctor: ' + (e && e.name)); c = new AC(o); }
     ctxs.add(c); st.contexts++; apply(c); return c;
   };
   Wrapped.prototype = AC.prototype; Wrapped.__rrxp = true;
   ['createBufferSource','createScriptProcessor','createGain','createBiquadFilter',
    'createMediaElementSource','createOscillator','createAnalyser','resume'].forEach(function(n){
     var f = AC.prototype[n]; if (!f) return;
     AC.prototype[n] = function(){ if (!ctxs.has(this)) { ctxs.add(this); st.contexts++; apply(this); }
                                   return f.apply(this, arguments); };
   });
   window.AudioContext = Wrapped;
   if (window.webkitAudioContext) window.webkitAudioContext = Wrapped;
 }
 function watch(){
   new MutationObserver(function(){ document.querySelectorAll('audio,video').forEach(function(m){
       if (!m.__rrxpSeen) { m.__rrxpSeen = 1; st.media++; } apply(m); }); })
     .observe(document.documentElement, {childList: true, subtree: true});
 }
 if (document.documentElement) watch(); else document.addEventListener('DOMContentLoaded', watch);
 window.__rrxpAudio = { set: async function(l){
     want = st.want = l || '';
     var id = await resolve(want);
     if (id === null) return;
     sinkId = st.sinkId = id;
     try { localStorage.setItem(KEY, JSON.stringify({label: want, id: id})); } catch(e) {}
     ctxs.forEach(function(c){ c.__rrxpSink = undefined; });
     document.querySelectorAll('audio,video').forEach(function(m){ m.__rrxpSink = undefined; });
     applyAll(); } };
 window.__rrxpAudio.set(want);
})(%LABEL%);
"""


# --------------------------------------------------------------------------- #
# Website logins for the built-in browser (HTTP basic authentication)
# --------------------------------------------------------------------------- #
AUTH_SECTION = "browser_auth"


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    src = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    dst = BLOB()
    crypt = ctypes.windll.crypt32
    if protect:
        ok = crypt.CryptProtectData(ctypes.byref(src), "RRXP", None, None, None, 0x01, ctypes.byref(dst))
    else:
        ok = crypt.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0x01, ctypes.byref(dst))
    if not ok:
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)


def encode_password(pw: str) -> str:
    try:
        return "dpapi:" + base64.b64encode(_dpapi(pw.encode("utf-8"), True)).decode()
    except Exception:                                   # not Windows
        return "b64:" + base64.b64encode(pw.encode("utf-8")).decode()


def decode_password(v: str) -> str:
    v = (v or "").strip()
    try:
        if v.startswith("dpapi:"):
            return _dpapi(base64.b64decode(v[6:]), False).decode("utf-8")
        if v.startswith("b64:"):
            return base64.b64decode(v[4:]).decode("utf-8")
    except Exception:
        return ""
    return v                                            # plain text


def site_key(url: str) -> str:
    """scheme://host:port in lower case, default ports filled in."""
    from urllib.parse import urlsplit
    u = urlsplit(url if re.match(r"^https?://", url or "", re.I) else "http://" + (url or ""))
    try:
        port = u.port
    except ValueError:
        port = None
    port = port or (443 if u.scheme.lower() == "https" else 80)
    return f"{u.scheme.lower()}://{(u.hostname or '').lower()}:{port}"


def origin(url: str) -> str:
    """scheme://host[:port] as Chromium expects it (default port omitted)."""
    from urllib.parse import urlsplit
    u = urlsplit(url if re.match(r"^https?://", url or "", re.I) else "http://" + (url or ""))
    sch = u.scheme.lower()
    try:
        p = u.port
    except ValueError:
        p = None
    port = f":{p}" if p and p != (443 if sch == "https" else 80) else ""
    return f"{sch}://{(u.hostname or '').lower()}{port}"


def read_logins(text: str) -> list[dict]:
    out = []
    for key, val in ini_read_values(text).get(AUTH_SECTION, {}).items():
        parts = [x.strip() for x in val.split("|")]
        if len(parts) >= 2 and parts[0]:
            out.append({"key": key, "url": parts[0], "user": parts[1],
                        "password": decode_password("|".join(parts[2:]))})
    return out


# --------------------------------------------------------------------------- #
# SDR receivers: types, public lists and tune links
# --------------------------------------------------------------------------- #
def locator_to_latlon(loc: str):
    """Maidenhead locator (4, 6 or 8 characters) -> centre (lat, lon)."""
    s = (loc or "").strip().upper()
    if not re.match(r"^[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2})?)?$", s):
        return None
    lon = (ord(s[0]) - 65) * 20 - 180 + int(s[2]) * 2
    lat = (ord(s[1]) - 65) * 10 - 90 + int(s[3])
    dlon, dlat = 2.0, 1.0
    if len(s) >= 6:
        dlon, dlat = 2 / 24, 1 / 24
        lon += (ord(s[4]) - 65) * dlon
        lat += (ord(s[5]) - 65) * dlat
    if len(s) == 8:
        dlon, dlat = dlon / 10, dlat / 10
        lon += int(s[6]) * dlon
        lat += int(s[7]) * dlat
    return round(lat + dlat / 2, 4), round(lon + dlon / 2, 4)


def rx_type_from(hw: str, url: str = "") -> str:
    t = f"{hw} {url}".lower()
    if "ubersdr" in t:
        return "UberSDR"
    if "openwebrx" in t or "owrx" in t:
        return "OpenWebRX"
    if "web-888" in t or "web888" in t:
        return "Web-888"
    if "kiwi" in t or ":8073" in t:
        return "KiwiSDR"
    if ":8901" in t or "websdr" in t:
        return "WebSDR"
    return "Other"


def _num(v):
    try:
        f = float(str(v).strip())
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _valid_pos(lat, lon):
    if lat is None or lon is None:
        return None, None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None, None
    return round(lat, 5), round(lon, 5)


def html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", htmlmod.unescape(html)).strip()


def parse_public_list(text: str) -> list[dict]:
    """KiwiSDR public list as used by rx.linkfanel.net (kiwisdr_com.js):
    'var kiwisdr_com = [ {"name":..,"sdr_hw":..,"url":..,"gps":"(lat, lon)",
    "loc":..,"users":..,"users_max":..,"antenna":..,"offline":..}, ... ];'
    Tolerant: trailing commas, missing fields, single broken entries."""
    i, j = text.find("["), text.rfind("]")
    if i < 0 or j <= i:
        raise ValueError("no list found in the downloaded data")
    body = re.sub(r",\s*([\]}])", r"\1", text[i:j + 1])
    try:
        items = json.loads(body)
    except ValueError:
        items = []
        for m in re.finditer(r"\{[^{}]*\}", body):
            try:
                items.append(json.loads(re.sub(r",\s*}", "}", m.group(0))))
            except ValueError:
                continue
    out, seen = [], set()
    for d in items:
        if not isinstance(d, dict):
            continue
        url = (d.get("url") or "").strip()
        if not url or str(d.get("offline", "")).lower() in ("yes", "true", "1"):
            continue
        if site_key(url) in seen:
            continue
        lat = lon = None
        nums = re.findall(r"-?\d+(?:\.\d+)?", str(d.get("gps", "")))
        if len(nums) >= 2:
            lat, lon = float(nums[0]), float(nums[1])
        elif d.get("lat") is not None and d.get("lon") is not None:
            lat, lon = _num(d["lat"]), _num(d["lon"])
        lat, lon = _valid_pos(lat, lon)
        seen.add(site_key(url))
        out.append({
            "type": rx_type_from(str(d.get("sdr_hw", "")) + " " + str(d.get("name", "")), url),
            "name": htmlmod.unescape(str(d.get("name", "")))[:120] or url,
            "url": url,
            "loc": htmlmod.unescape(str(d.get("loc", "")))[:80],
            "lat": lat, "lon": lon,
            "users": f"{d.get('users', '')}/{d.get('users_max', '')}".strip("/"),
            "antenna": htmlmod.unescape(str(d.get("antenna", "")))[:100],
            "hf": True, "source": "kiwisdr",
        })
    return out


# ---- rx-tx.info ---------------------------------------------------------------
_RXTX_TYPES = r"WebSDR|OpenWebRX\+?|KiwiSDR|Web-888|UberSDR|PhantomSDR\+?|NovaSDR|SpyServer"
_RXTX_ROW = re.compile(
    r"(?P<url>https?://[^\s<>\"']+)\s+"
    r"(?P<loc>[A-Ra-r]{2}\d{2}(?:[A-Xa-x]{2})?)\s*:\s*"
    r"\(\s*(?P<lat>-?\d+(?:\.\d+)?)\s*,\s*(?P<lon>-?\d+(?:\.\d+)?)\s*\)\s*"
    r"(?:(?P<cc>[A-Z]{2})\s*:\s*(?P<city>.*?)\s+)?"
    r"(?P<type>" + _RXTX_TYPES + r")\b")
_VHF_ONLY = re.compile(r"\b(2m|70\s?cm|23\s?cm|pmr|ads-?b|uhf|vhf|dab|airband|aero|ism|lora|"
                       r"145[.,]\d|433|446|1090)\b", re.I)
_HF_HINT = re.compile(r"\b(hf|0\s*-\s*3\d\s*mhz|0-30|kiwi|shortwave|80m|40m|20m|160m|10m|11m|cb)\b", re.I)


def rxtx_find_option(html: str, option_text: str):
    """Exposed Drupal filter: (param name, value) of the select option whose
    text is option_text (e.g. 'HF' in the Band filter), or None."""
    for m in re.finditer(r"(?is)<select\b([^>]*)>(.*?)</select>", html):
        nm = re.search(r'\bname\s*=\s*"([^"]+)"', m.group(1))
        if not nm:
            continue
        for o in re.finditer(r'(?is)<option\b[^>]*\bvalue\s*=\s*"([^"]*)"[^>]*>\s*([^<]*?)\s*</option>', m.group(2)):
            if htmlmod.unescape(o.group(2)).strip().upper() == option_text.upper():
                return nm.group(1), o.group(1)
    for m in re.finditer(r'(?is)<input\b[^>]*type\s*=\s*"checkbox"[^>]*>', html):
        tag = m.group(0)
        nm = re.search(r'\bname\s*=\s*"([^"]+)"', tag)
        val = re.search(r'\bvalue\s*=\s*"([^"]+)"', tag)
        tail = html_to_text(html[m.end():m.end() + 200])[:20]
        if nm and val and re.match(rf"^{re.escape(option_text)}\b", tail, re.I):
            return nm.group(1), val.group(1)
    return None


def parse_rxtx(html: str, hf_filtered: bool) -> list[dict]:
    """Rows of rx-tx.info 'Map of SDR Receivers': title, url, QTH locator
    with (lat, lon), country: city and SDR type."""
    chunks = re.split(r"(?i)<(?:tr\b|div\b[^>]*\bviews-row\b)[^>]*>", html)
    texts = [html_to_text(c) for c in chunks] if len(chunks) > 1 else []
    if sum(1 for t in texts if _RXTX_ROW.search(t)) < max(1, (len(chunks) - 1) // 2):
        texts = [html_to_text(html)]          # no row markers: whole page text
    out, seen = [], set()
    for text in texts:
        last = 0
        for m in _RXTX_ROW.finditer(text):
            title = text[last:m.start("url")].strip(" |-")
            last = m.end()
            hdr = re.search(r"SDR type\s+(?:(?:" + _RXTX_TYPES + r")\s+)+", title)
            if hdr:
                title = title[hdr.end():]
            title = re.sub(r"^\d+\s+", "", title)[-140:].strip(" |-")
            url = m.group("url").rstrip(".,;")
            key = site_key(url)
            if key in seen:
                continue
            seen.add(key)
            lat, lon = _valid_pos(_num(m.group("lat")), _num(m.group("lon")))
            city = (m.group("city") or "").strip()
            cc = m.group("cc") or ""
            loc = ", ".join(x for x in (city, cc) if x)
            if m.group("loc"):
                loc = f"{loc} ({m.group('loc')})" if loc else m.group("loc")
            typ = m.group("type").replace("+", "")
            typ = {"OpenWebRX": "OpenWebRX", "KiwiSDR": "KiwiSDR", "WebSDR": "WebSDR",
                   "Web-888": "Web-888", "UberSDR": "UberSDR"}.get(typ, "Other")
            hf = True if hf_filtered else (False if (_VHF_ONLY.search(title) and not _HF_HINT.search(title)) else None)
            out.append({"type": typ, "name": title or url, "url": url, "loc": loc[:80],
                        "lat": lat, "lon": lon, "users": "", "antenna": "",
                        "hf": hf, "source": "rxtx"})
    return out


# ---- UberSDR instance directory ------------------------------------------------
def _json_list(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in ("instances", "data", "items", "results", "receivers", "servers", "list"):
            v = obj.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                inner = _json_list(v)
                if inner:
                    return inner
        vals = list(obj.values())
        if vals and all(isinstance(v, dict) for v in vals):
            return vals
    return []


def _first(d: dict, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, "", [], {}):
            return v
    return None


def parse_ubersdr(obj) -> list[dict]:
    """Instance list of the UberSDR directory. Field names are matched
    tolerantly (public_url/url/host+port, latitude/lat, grid ...)."""
    out, seen = [], set()
    for d in _json_list(obj):
        if not isinstance(d, dict):
            continue
        url = _first(d, "public_url", "publicUrl", "url", "instance_url", "instanceUrl",
                     "web_url", "address", "link", "href")
        if isinstance(url, dict):
            url = _first(url, "url", "href")
        if not (isinstance(url, str) and re.match(r"^https?://", url, re.I)):
            host = _first(d, "host", "hostname", "domain", "public_host")
            if not isinstance(host, str) or not host:
                continue
            tls = bool(_first(d, "tls", "https", "ssl", "secure"))
            port = _first(d, "port", "public_port")
            url = f"{'https' if tls else 'http'}://{host}" + (
                f":{port}" if port and str(port) not in ("80", "443") else "") + "/"
        if _first(d, "online", "is_online", "active") is False or \
                str(d.get("status", "")).lower() in ("offline", "down", "dead"):
            continue
        if site_key(url) in seen:
            continue
        seen.add(site_key(url))
        locd = d.get("location") if isinstance(d.get("location"), dict) else {}
        gps = d.get("gps") if isinstance(d.get("gps"), dict) else {}
        lat = _num(_first(d, "latitude", "lat") or _first(locd, "latitude", "lat") or _first(gps, "lat", "latitude"))
        lon = _num(_first(d, "longitude", "lon", "lng", "long") or _first(locd, "longitude", "lon", "lng")
                   or _first(gps, "lon", "lng", "longitude"))
        grid = _first(d, "grid", "locator", "maidenhead", "qth", "grid_square") or _first(locd, "grid", "locator")
        if (lat is None or lon is None) and isinstance(grid, str):
            ll = locator_to_latlon(grid)
            if ll:
                lat, lon = ll
        lat, lon = _valid_pos(lat, lon)
        locs = d.get("location") if isinstance(d.get("location"), str) else \
            ", ".join(str(x) for x in (_first(d, "city", "town"), _first(d, "country")) if x)
        if isinstance(grid, str) and grid and grid.upper() not in (locs or "").upper():
            locs = f"{locs} ({grid})" if locs else grid
        users = _first(d, "listeners", "users", "current_users", "clients", "user_count")
        umax = _first(d, "max_listeners", "max_users", "users_max", "max_clients")
        name = _first(d, "callsign", "name", "title", "id") or origin(url)
        desc = _first(d, "description", "antenna", "desc", "info")
        out.append({"type": "UberSDR", "name": str(name)[:120], "url": url,
                    "loc": str(locs or "")[:80], "lat": lat, "lon": lon,
                    "users": f"{users}/{umax}" if users is not None and umax else (str(users) if users is not None else ""),
                    "antenna": str(desc or "")[:100], "hf": True, "source": "ubersdr"})
    return out


def ubersdr_candidates(html: str, base: str, scripts: list[str]) -> list[str]:
    """API addresses mentioned in the directory page and its scripts."""
    found = []
    for text in [html] + scripts:
        for m in re.finditer(r"""["'`]((?:https?://[^"'`\s]+)?/?(?:api|data)/[A-Za-z0-9_\-./?=&]*|[A-Za-z0-9_\-./]*instances[A-Za-z0-9_\-.]*\.json)["'`]""", text):
            u = m.group(1)
            if "{" in u or u.endswith("/"):
                continue
            found.append(urllib.parse.urljoin(base, u))
    path = lambda u: urllib.parse.urlsplit(u).path.lower()
    found = sorted(dict.fromkeys(found), key=lambda u: (0 if "instance" in path(u) else 1, len(u)))
    for d in ("/api/instances", "/api/instances/public", "/api/v1/instances", "/instances.json",
              "/api/public", "/api/list"):
        u = urllib.parse.urljoin(base, d)
        if u not in found:
            found.append(u)
    return found[:14]


# ---- open a receiver at the rig frequency -----------------------------------------
def tune_url(url: str, typ: str, khz, mode: str) -> str:
    """Receiver address that opens at the given frequency/mode where the
    receiver software supports it in the address."""
    try:
        khz = float(khz)
    except (TypeError, ValueError):
        return url
    if khz <= 0:
        return url
    m = (mode or "usb").lower()
    # rig modes the SDR pages do not have; everything else unknown opens in USB
    m = {"cw-r": "cw", "data-l": "lsb", "pkt-l": "lsb", "rtty": "lsb", "rtty-l": "lsb"}.get(m, m)
    u = urllib.parse.urlsplit(url)
    q = urllib.parse.parse_qsl(u.query, keep_blank_values=True)
    if typ in ("KiwiSDR", "Web-888"):
        km = {"nbfm": "nbfm", "fm": "nbfm", "cw": "cw", "am": "am", "lsb": "lsb"}.get(m, "usb")
        q = [x for x in q if x[0] != "f"] + [("f", f"{khz:g}{km}")]
    elif typ == "WebSDR":
        wm = {"nbfm": "fm", "fm": "fm", "cw": "cw", "am": "am", "lsb": "lsb"}.get(m, "usb")
        q = [x for x in q if x[0] != "tune"] + [("tune", f"{khz:g}{wm}")]
    elif typ == "UberSDR":
        um = {"nbfm": "nfm", "fm": "nfm", "cw": "cwu", "am": "am", "lsb": "lsb"}.get(m, "usb")
        q = [x for x in q if x[0] not in ("freq", "mode")] + [("freq", str(int(round(khz * 1000)))), ("mode", um)]
    else:
        return url
    path = u.path or "/"
    return urllib.parse.urlunsplit((u.scheme, u.netloc, path, urllib.parse.urlencode(q, safe=":/"), u.fragment))


# --------------------------------------------------------------------------- #
# Map tiles: local tile server with disk cache
# --------------------------------------------------------------------------- #
# OpenStreetMap blocks map apps without an identifying User-Agent and CARTO
# needs an API key, so the map never loads tiles from those servers itself.
# The GUI fetches each tile once (identifying User-Agent, max. 2 parallel
# downloads per server), keeps it 30 days in
#   %LOCALAPPDATA%\RRXP_communicator\tilecache
# and serves it to the map on http://127.0.0.1:<random port>/tiles/... .
# When the map page cannot use that address, it asks map_tile() through the
# GUI API instead (same cache).
TILE_SOURCES = {
    "esri": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
    "sat":  "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    "osm":  "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
}
TILE_MAX_AGE = 30 * 86400            # re-download tiles older than 30 days
TILE_MAX_ZOOM = 19
_TILE_SLOTS = {s: threading.BoundedSemaphore(2) for s in TILE_SOURCES}
_TILE_WARNED: set = set()


def tile_cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(app_dir())
    return Path(base) / "RRXP_communicator" / "tilecache"


def _is_image(data: bytes) -> bool:
    return data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff"


def tile_user_agent() -> str:
    call = ""
    try:
        call = ini_read_values(INI_PATH.read_text(encoding="utf-8")).get("dxcluster", {}).get("callsign", "")
    except Exception:
        pass
    who = f"; operator {call}" if re.match(r"^[A-Za-z0-9/]{3,12}$", call or "") else ""
    return f"RRXP-communicator/{__version__} (amateur radio desktop application{who})"


def get_tile(src: str, z: int, x: int, y: int, log=None) -> bytes | None:
    """Tile from the disk cache or the tile server; None when unavailable."""
    if src not in TILE_SOURCES or not (0 <= z <= TILE_MAX_ZOOM) or not (0 <= x < 2 ** z) or not (0 <= y < 2 ** z):
        return None
    f = tile_cache_dir() / src / str(z) / str(x) / f"{y}.img"
    try:
        if f.is_file() and time.time() - f.stat().st_mtime < TILE_MAX_AGE:
            return f.read_bytes()
    except OSError:
        pass
    url = TILE_SOURCES[src].format(z=z, x=x, y=y)
    try:
        with _TILE_SLOTS[src]:
            req = urllib.request.Request(url, headers={"User-Agent": tile_user_agent(),
                                                       "Accept": "image/png,image/jpeg,image/*"})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = r.read()
        if not _is_image(data):
            raise ValueError("answer is not an image")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{threading.get_ident()}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, f)                        # atomic: no half tiles in the cache
        return data
    except Exception as exc:
        try:
            if f.is_file():
                return f.read_bytes()             # old tile is better than none
        except OSError:
            pass
        if log and src not in _TILE_WARNED:
            _TILE_WARNED.add(src)
            log(f"[gui] map tiles '{src}' not available: {exc}")
        return None


def start_tile_server(log) -> int:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            m = re.match(r"^/tiles/(esri|sat|osm)/(\d{1,2})/(\d+)/(\d+)\.png(?:\?.*)?$", self.path)
            data = get_tile(m.group(1), *(int(v) for v in m.groups()[1:]), log=log) if m else None
            if data is None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg" if data[:3] == b"\xff\xd8\xff" else "image/png")
            self.send_header("Cache-Control", "max-age=86400")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    class Srv(ThreadingHTTPServer):
        daemon_threads = True

    srv = Srv(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, name="tiles", daemon=True).start()
    return srv.server_address[1]


# --------------------------------------------------------------------------- #
# DX spots from the engine (/spots SSE on the WebSocket port)
# --------------------------------------------------------------------------- #
def spot_mode(mode: str, khz: float):
    """Cluster mode -> rig mode for /set (None = leave the mode alone)."""
    m = (mode or "").upper().replace(" ", "")
    if m.startswith("CW"):
        return "cw"
    if m in ("LSB", "USB", "AM", "FM"):
        return m.lower()
    if m in ("SSB", "PHONE", "PH"):
        return "usb" if khz >= 10000 or 5250 <= khz <= 5450 else "lsb"
    if m.startswith("RTTY"):
        return "rtty"
    if m.startswith(("FT8", "FT4", "DIG", "DATA", "PSK", "JT", "JS8", "MSK", "Q65", "WSPR", "OLIVIA")):
        return "data-u"
    return None


def _spot_from(d: dict, seq: int) -> dict | None:
    g = lambda *k: next((d[x] for x in k if d.get(x) not in (None, "")), "")
    try:
        khz = float(str(g("Frequency", "frequency", "freq", "Freq")).replace(",", "."))
    except ValueError:
        return None
    if khz > 1e6:                       # Hz
        khz /= 1000.0
    return {"id": seq, "t": time.time(), "khz": round(khz, 2),
            "call": str(g("DXCall", "dxcall", "call", "Call")).upper(),
            "mode": str(g("Mode", "mode")).upper(), "band": str(g("Band", "band")),
            "spotter": str(g("Spotter", "spotter", "de", "DE")),
            "loc": str(g("DXLocator", "dxlocator", "Locator")),
            "comment": str(g("Comment", "comment", "Info", "info"))[:80]}



# --------------------------------------------------------------------------- #
# External browser (the "External" buttons). [gui] external_browser =
#   empty  -> Windows default browser
#   path   -> that program, e.g. C:\Program Files\Mozilla Firefox\firefox.exe
# --------------------------------------------------------------------------- #
_KNOWN_BROWSERS = [
    ("Microsoft Edge", r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
    ("Microsoft Edge", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
    ("Google Chrome", r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
    ("Google Chrome", r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
    ("Google Chrome", r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ("Mozilla Firefox", r"%ProgramFiles%\Mozilla Firefox\firefox.exe"),
    ("Mozilla Firefox", r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe"),
    ("Brave", r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe"),
    ("Brave", r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
    ("Opera", r"%LOCALAPPDATA%\Programs\Opera\opera.exe"),
    ("Vivaldi", r"%LOCALAPPDATA%\Vivaldi\Application\vivaldi.exe"),
]


def _exe_from_command(cmd: str) -> str:
    """'"C:\\x\\firefox.exe" -osint -url "%1"' -> C:\\x\\firefox.exe"""
    cmd = os.path.expandvars((cmd or "").strip())
    if cmd.startswith('"'):
        return cmd[1:].split('"', 1)[0]
    m = re.match(r"(.+?\.exe)\b", cmd, re.I)
    return m.group(1) if m else cmd.split(" ", 1)[0]


def list_browsers() -> list[dict]:
    """Installed browsers: registry StartMenuInternet + known install paths."""
    found: dict = {}
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in (0, getattr(winreg, "KEY_WOW64_32KEY", 0)):
                try:
                    root = winreg.OpenKey(hive, r"SOFTWARE\Clients\StartMenuInternet", 0,
                                          winreg.KEY_READ | view)
                except OSError:
                    continue
                with root:
                    i = 0
                    while True:
                        try:
                            sub = winreg.EnumKey(root, i)
                        except OSError:
                            break
                        i += 1
                        try:
                            with winreg.OpenKey(root, sub) as k:
                                try:
                                    name = winreg.QueryValueEx(k, "")[0] or sub
                                except OSError:
                                    name = sub
                            with winreg.OpenKey(root, sub + r"\shell\open\command") as c:
                                exe = _exe_from_command(winreg.QueryValueEx(c, "")[0])
                        except OSError:
                            continue
                        if exe and os.path.isfile(exe):
                            found.setdefault(os.path.normcase(exe), {"name": str(name), "path": exe})
    except ImportError:
        pass
    for name, p in _KNOWN_BROWSERS:
        exe = os.path.expandvars(p)
        if "%" not in exe and os.path.isfile(exe):
            found.setdefault(os.path.normcase(exe), {"name": name, "path": exe})
    return sorted(found.values(), key=lambda b: b["name"].lower())

# --------------------------------------------------------------------------- #
# Engine process
# --------------------------------------------------------------------------- #
class Engine:
    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.log: deque = deque(maxlen=5000)
        self.seq = 0
        self.lock = threading.Lock()
        self.started_at = 0.0
        self.last_exit = None

    def add(self, line: str):
        with self.lock:
            self.seq += 1
            self.log.append((self.seq, line.rstrip("\r\n")))

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def command(self, extra: list[str]) -> list[str]:
        if getattr(sys, "frozen", False):
            base = [sys.executable, "--engine"]
        else:
            base = [sys.executable, "-u", str(Path(__file__).resolve()), "--engine"]
        return base + ["--config", str(INI_PATH)] + extra

    def start(self, debug: bool = False) -> str:
        if self.running():
            return "already running"
        cmd = self.command(["--debug"] if debug else [])
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        self.proc = subprocess.Popen(
            cmd, cwd=str(app_dir()), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
            bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
        self.started_at = time.time()
        self.add(f"===== engine started{' (debug)' if debug else ''}")
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()
        return "started"

    def _reader(self, proc):
        for line in proc.stdout:
            self.add(line)
        self.last_exit = proc.wait()
        self.add(f"===== engine stopped (exit code {self.last_exit})")

    def stop(self, timeout: float = 8.0) -> str:
        p = self.proc
        if p is None or p.poll() is not None:
            return "not running"
        try:
            p.stdin.write("quit\n")
            p.stdin.flush()
            p.stdin.close()
        except Exception:
            pass
        try:
            p.wait(timeout)
        except subprocess.TimeoutExpired:
            self.add("===== engine did not stop in time - terminated")
            p.kill()
        return "stopped"

    def lines_since(self, since: int) -> dict:
        with self.lock:
            return {"seq": self.seq, "lines": [l for s, l in self.log if s > since]}


# --------------------------------------------------------------------------- #
# API exposed to the UI (window.pywebview.api)
# --------------------------------------------------------------------------- #
class Api:
    def __dir__(self):
        """Only the API methods (1.4.8).

        pywebview builds the JavaScript bridge by walking dir(api) recursively.
        Data attributes such as main_window (a pywebview Window with its .NET
        form), engine or windows sent it through thousands of .NET objects; with
        the main window still being set up that walk could block the window
        ("Not Responding", "version ?" and an empty dashboard).
        """
        cls = type(self)
        return sorted(n for n in dir(cls) if not n.startswith("_") and callable(getattr(cls, n, None)))

    def __init__(self):
        self.engine = Engine()
        self.windows: dict = {}
        self.win_second: dict = {}         # id(window) -> on the 2nd VFO
        self._warned_version = None
        self._latest_version = None
        self._update_available = False
        self._update_check_started = False
        self._update_asset = None
        self._update_state = "checking"
        self._update_message = "Checking GitHub for updates..."
        self._update_progress = 0
        self._update_stage: Optional[Path] = None
        self._update_lock = threading.Lock()
        self.main_window = None
        self.folder_dialog = None
        self.media_flag = False
        self.secure_origins: list = []
        self.spots: deque = deque(maxlen=500)
        self.spot_seq = 0
        self.spot_state = "waiting for engine"
        self._spot_lock = threading.Lock()
        self._closing = threading.Event()
        self._dl_lock = threading.Lock()
        self.dl_state: dict = {}
        self.tile_port = 0
        self._geometry_lock = threading.Lock()
        self._geometry_timers: dict[str, threading.Timer] = {}
        self._geometry_handlers: dict[int, tuple] = {}
        self._zoom_handlers: dict[int, tuple] = {}
        self._autostart_at: Optional[float] = None   # time.time() at which the engine starts (1.4.24)
        self._autostart_lock = threading.Lock()

    def info(self):
        return {"version": __version__, "date": VERSION_DATE, "ini": str(INI_PATH),
                "folder": str(app_dir()), "ini_exists": INI_PATH.is_file(),
                "theme": self._theme()}

    def _start_update_check(self):
        if self._update_check_started:
            return
        self._update_check_started = True
        threading.Thread(target=self._update_check_loop, name="version-check", daemon=True).start()

    def _update_check_loop(self):
        """Check at start; after a failure (no internet yet at boot, GitHub rate
        limit) try again every 2 minutes for an hour, then hourly (1.4.14).
        Before, one failed check at start meant no update offer until a restart."""
        tries = 0
        while not self._closing.is_set():
            self._check_for_updates()
            if self._update_state != "error":
                return
            tries += 1
            self._closing.wait(120 if tries < 30 else 3600)

    def check_updates_now(self):
        """Tools & help: check again now (1.4.14)."""
        if self._update_state in ("downloading", "ready", "installing"):
            return {"ok": True, "msg": self._update_message}
        self._update_state = "checking"
        self._check_for_updates()
        if self._update_available:
            return {"ok": True, "msg": f"version {self._latest_version} is available - see the Dashboard"}
        return {"ok": self._update_state != "error", "msg": self._update_message}

    def _check_for_updates(self):
        req = urllib.request.Request(
            GITHUB_RELEASE_API,
            headers={"Accept": "application/vnd.github+json",
                     "User-Agent": f"RRXP-communicator/{__version__}",
                     "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                release = json.loads(response.read().decode("utf-8"))
            latest = release.get("tag_name", "") if isinstance(release, dict) else ""
            latest_parts = _version_parts(latest)
            current_parts = _version_parts(__version__)
            if latest_parts is None or current_parts is None:
                raise ValueError(f"GitHub returned an invalid release version: {latest!r}")
            self._latest_version = latest
            self._update_available = latest_parts > current_parts
            if not self._update_available:
                self._update_state = "current"
                self._update_message = "You are using the latest version."
                return
            canonical_version = ".".join(map(str, latest_parts))
            self._update_asset = _update_asset(release, canonical_version)
            if self._update_asset:
                self._update_state = "available"
                self._update_message = "A verified installer is ready to download."
            else:
                self._update_state = "manual"
                self._update_message = "Automatic installation is unavailable for this release. Open the release page to update manually."
            self.engine.add(f"[gui] version {latest} is available (current version: {__version__})")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                self._update_state = "current"
                self._update_message = "No published GitHub release is available yet."
                return
            self._update_state = "error"
            self._update_message = "Could not check for updates. Check your internet connection and try again later."
            self.engine.add(f"[gui] version check failed: {exc}")
        except (OSError, ValueError, UnicodeError) as exc:
            self._update_state = "error"
            self._update_message = "Could not check for updates. Check your internet connection and try again later."
            self.engine.add(f"[gui] version check failed: {exc}")

    def _console_update_target(self) -> Optional[Path]:
        installed_here = app_dir() / "rrxp_communicator.exe"
        if installed_here.is_file():
            return app_dir()
        try:
            settings = json.loads(UPDATE_SETTINGS_PATH.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            self.engine.add(f"[gui] cannot read saved console install location: {exc}")
            return None
        target = settings.get("console_path") if isinstance(settings, dict) else None
        if not isinstance(target, str) or not target.strip():
            return None
        try:
            path = Path(target).expanduser().resolve()
        except OSError as exc:
            self.engine.add(f"[gui] invalid saved console install location: {exc}")
            return None
        return path if (path / "rrxp_communicator.exe").is_file() else None

    def choose_console_update_path(self):
        if self.main_window is None or self.folder_dialog is None:
            return {"ok": False, "msg": "Folder picker is not available."}
        try:
            selected = self.main_window.create_file_dialog(
                self.folder_dialog, directory=str(app_dir()))
        except Exception as exc:
            return {"ok": False, "msg": f"Could not open folder picker: {exc}"}
        if not selected:
            return {"ok": False, "msg": "Folder selection cancelled."}
        try:
            target = Path(selected[0]).resolve()
        except (OSError, TypeError, ValueError) as exc:
            return {"ok": False, "msg": f"Invalid folder: {exc}"}
        if not (target / "rrxp_communicator.exe").is_file():
            return {"ok": False, "msg": "That folder does not contain rrxp_communicator.exe."}
        try:
            UPDATE_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
            temp_path = UPDATE_SETTINGS_PATH.with_suffix(".tmp")
            temp_path.write_text(json.dumps({"console_path": str(target)}, indent=2),
                                 encoding="utf-8")
            temp_path.replace(UPDATE_SETTINGS_PATH)
        except OSError as exc:
            return {"ok": False, "msg": f"Could not save the console install location: {exc}"}
        return {"ok": True, "msg": "Console install location saved for future updates."}

    @staticmethod
    def _extract_update_payload(archive_path: Path, payload_dir: Path, version: str) -> None:
        expected_root = f"RRXP_communicator_{version}"
        required = {"rrxp_gui.exe", "rrxp_communicator.exe"}
        seen = set()
        with zipfile.ZipFile(archive_path) as archive:
            for entry in archive.infolist():
                member = PurePosixPath(entry.filename)
                if member.is_absolute() or any(part in ("", ".", "..") for part in member.parts):
                    raise ValueError("The release archive contains an unsafe path.")
                if not member.parts or member.parts[0] != expected_root or entry.is_dir():
                    continue
                relative = PurePosixPath(*member.parts[1:]).as_posix()
                if relative not in UPDATE_ROOT_FILES and relative != UPDATE_USER_SCRIPT:
                    continue
                key = relative.casefold()
                if key in seen:
                    raise ValueError(f"The release archive contains duplicate file {relative}.")
                seen.add(key)
                destination = payload_dir.joinpath(*PurePosixPath(relative).parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as source, destination.open("wb") as target:
                    shutil.copyfileobj(source, target)
        if not required.issubset(seen):
            raise ValueError("The release archive is missing one or more program executables.")

    def download_update(self, auto_install=True):
        if not self._update_available or not self._update_asset:
            return {"ok": False, "msg": "No verified update is available for automatic installation."}
        if not getattr(sys, "frozen", False):
            return {"ok": False, "msg": "Install the packaged Windows GUI before using in-app updates."}
        with self._update_lock:
            if self._update_state not in ("available", "error"):
                return {"ok": False, "msg": "The update cannot be downloaded in its current state."}
            self._update_state = "downloading"
            self._update_progress = 0
            self._update_message = "Downloading and verifying the official release..."
        self._update_auto = bool(auto_install)
        threading.Thread(target=self._download_update, name="release-download", daemon=True).start()
        return {"ok": True, "msg": "Update download started."}

    def _download_update(self):
        stage = None
        try:
            asset = self._update_asset
            version = ".".join(map(str, _version_parts(self._latest_version)))
            stage = Path(tempfile.mkdtemp(prefix="RRXP_communicator_update_"))
            self._update_stage = stage
            archive_path = stage / UPDATE_ARCHIVE_NAME.format(version=version)
            req = urllib.request.Request(
                asset["url"], headers={"Accept": "application/octet-stream",
                                       "User-Agent": f"RRXP-communicator/{__version__}"})
            digest = hashlib.sha256()
            total = 0
            with urllib.request.urlopen(req, timeout=30) as response, archive_path.open("wb") as output:
                while True:
                    chunk = response.read(256 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > asset["size"]:
                        raise ValueError("The downloaded release is larger than GitHub reported.")
                    digest.update(chunk)
                    output.write(chunk)
                    self._update_progress = min(99, int(total * 100 / asset["size"]))
            if total != asset["size"]:
                raise ValueError("The downloaded release size does not match GitHub's metadata.")
            if digest.hexdigest() != asset["sha256"]:
                raise ValueError("The release checksum does not match GitHub's SHA-256 digest.")
            payload = stage / "payload"
            payload.mkdir()
            self._extract_update_payload(archive_path, payload, version)
            archive_path.unlink()
            self._update_progress = 100
            self._update_state = "ready"
            self._update_message = "Download verified. Install and restart when ready."
            self.engine.add(f"[gui] release {self._latest_version} downloaded and verified")
            if getattr(self, "_update_auto", False):
                # one click = download, verify, install and restart (1.4.7)
                result = self.apply_update()
                if not result.get("ok"):
                    self._update_message = result.get("msg", "Installation could not start.")
                    self.engine.add(f"[gui] automatic installation not started: {self._update_message}")
                return
        except (OSError, ValueError, EOFError, http.client.HTTPException,
                zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError,
                NotImplementedError, zlib.error) as exc:
            self._update_state = "error"
            self._update_message = f"Update download failed: {exc}"
            self.engine.add(f"[gui] update download failed: {exc}")
            if stage is not None:
                shutil.rmtree(stage, ignore_errors=True)
            self._update_stage = None

    def _console_process_running(self, target: Path) -> bool:
        powershell = _powershell_executable()
        if not powershell:
            raise OSError("Windows PowerShell was not found.")
        command = (
            "$ErrorActionPreference='Stop'; try { "
            "$target=[IO.Path]::GetFullPath($env:RRXP_CONSOLE_EXE); "
            "$p=Get-CimInstance Win32_Process -Filter \"Name='rrxp_communicator.exe'\" | "
            "Where-Object { $_.ExecutablePath -and "
            "[IO.Path]::GetFullPath($_.ExecutablePath) -ieq $target }; "
            "if ($p) { 'RUNNING' } else { 'CLEAR' } "
            "} catch { [Console]::Error.WriteLine($_.Exception.Message); exit 2 }")
        env = dict(os.environ, RRXP_CONSOLE_EXE=str(target / "rrxp_communicator.exe"))
        result = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
        if result.returncode != 0:
            raise OSError(result.stderr.strip() or "Could not check whether the console program is running.")
        if result.stdout.strip() not in ("RUNNING", "CLEAR"):
            raise OSError("Could not determine whether the console program is running.")
        return result.stdout.strip() == "RUNNING"

    def apply_update(self):
        if self.main_window is None or not getattr(sys, "frozen", False):
            return {"ok": False, "msg": "In-app installation is only available in the packaged Windows GUI."}
        if self._update_state != "ready" or self._update_stage is None:
            return {"ok": False, "msg": "Download and verify the update before installing it."}
        gui_target = app_dir()
        console_target = self._console_update_target()
        if console_target:
            try:
                if self._console_process_running(console_target):
                    return {"ok": False, "msg": "Close the console version before installing the update, then try again."}
            except (OSError, subprocess.SubprocessError) as exc:
                return {"ok": False, "msg": f"Could not safely check the console process: {exc}"}
        with self._update_lock:
            if self._update_state != "ready":
                return {"ok": False, "msg": "The update cannot be installed in its current state."}
            self._update_state = "installing"
        powershell = _powershell_executable()
        if not powershell:
            self._update_state = "ready"
            return {"ok": False, "msg": "Windows PowerShell was not found; open the release page to update manually."}
        script = self._update_stage / "apply_update.ps1"
        helper = None
        try:
            script.write_text(_UPDATE_APPLIER, encoding="utf-8")
            args = [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-WindowStyle", "Hidden", "-File", str(script),
                    "-ParentPid", str(os.getpid()), "-GuiTarget", str(gui_target),
                    "-ConsoleTarget", str(console_target) if console_target else ""]
            if self.engine.running():
                args.append("-Autostart")
            helper = subprocess.Popen(args, cwd=str(gui_target), env=_clean_child_env(),
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            time.sleep(0.2)
            if helper.poll() is not None:
                self._update_state = "ready"
                self._update_message = "The update helper could not start. Open the release page to update manually."
                return {"ok": False, "msg": self._update_message}
        except OSError as exc:
            self._update_state = "ready"
            return {"ok": False, "msg": f"Could not start the installer: {exc}"}
        self._update_message = "Installing the verified update and restarting RRXP..."
        try:
            self.main_window.destroy()
        except Exception as exc:
            if helper is not None:
                helper.terminate()
            self._update_state = "ready"
            self._update_message = f"Could not close the GUI for installation: {exc}"
            return {"ok": False, "msg": self._update_message}
        # The helper waits for this process. If anything keeps it alive after the
        # window closes (engine, timers, browser windows) the update would hang:
        # stop the engine and leave for sure after a few seconds (1.4.7).
        threading.Thread(target=self._exit_for_update, name="update-exit", daemon=True).start()
        return {"ok": True, "msg": "Update installer started."}

    def _exit_for_update(self):
        try:
            self.engine.stop(timeout=5.0)
        except Exception:
            pass
        time.sleep(4.0)
        os._exit(0)

    # ---- map tiles -----------------------------------------------------------
    def tile_base(self):
        return f"http://127.0.0.1:{self.tile_port}" if self.tile_port else ""

    def map_tile(self, src, z, x, y):
        """Fallback for the map page: tile as data: URL ('' = not available)."""
        try:
            data = get_tile(str(src), int(z), int(x), int(y), log=self.engine.add)
        except (TypeError, ValueError):
            data = None
        if not data:
            return ""
        mime = "image/jpeg" if data[:3] == b"\xff\xd8\xff" else "image/png"
        return f"data:{mime};base64," + base64.b64encode(data).decode()

    def map_note(self, text):
        self.engine.add(f"[gui] map: {str(text)[:200]}")
        return True

    def _ini_text(self) -> str:
        try:
            return INI_PATH.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def _ports(self):
        v = ini_read_values(self._ini_text())
        g = lambda s, k, d: v.get(s, {}).get(k) or d
        return {"http": int(g("http", "port", 8765)), "rigctld": int(g("rigctld", "port", 4532)),
                "ws": int(g("wsrigctl", "port", 4531)),
                "n1mm": int(g("n1mm", "port", 12060))}

    @staticmethod
    def _port_busy(port: int) -> bool:
        with socket.socket() as s:
            s.settimeout(0.3)
            return s.connect_ex(("127.0.0.1", int(port))) == 0

    # ---- engine ------------------------------------------------------------
    def start(self, debug=False):
        if not INI_PATH.is_file():
            return {"ok": False, "msg": f"INI not found: {INI_PATH}"}
        with self._autostart_lock:
            self._autostart_at = None      # a manual start replaces the countdown
        if not self.engine.running():
            # N1MM+ is UDP and deliberately uses SO_REUSEADDR/SO_BROADCAST, so
            # do not test it with the TCP port probe used for RRXP's servers.
            # OpsLog may share its CAT on 4532: the engine then leaves that port to OpsLog.
            rig = ini_read_values(self._ini_text()).get("rig", {})
            opslog = (rig.get("opslog_cat") or "").rpartition(":")[2] if rig.get("backend") == "opslog" else ""
            busy = [f"{n} {p}" for n, p in self._ports().items()
                    if n != "n1mm" and not (n == "rigctld" and str(p) == opslog) and self._port_busy(p)]
            if busy:
                return {"ok": False, "msg": "port in use: " + ", ".join(busy) +
                        " - close rrxp_communicator.exe / wsrigctld.exe / rigctld.exe"}
        return {"ok": True, "msg": self.engine.start(bool(debug))}

    def stop(self):
        self.cancel_autostart(quiet=True)
        return {"ok": True, "msg": self.engine.stop()}

    # ---- automatic start after launch (1.4.24) -----------------------------
    def _autostart_settings(self):
        """[gui] autostart: seconds after launch, off = never (default 30)."""
        return autostart_settings(ini_read_values(self._ini_text()).get("gui", {}))

    def begin_autostart(self):
        """Start the countdown after launch; the engine starts when it reaches 0
        unless the user cancels it, starts the engine himself or closes the GUI."""
        enabled, delay = self._autostart_settings()
        if not enabled or not INI_PATH.is_file() or self.engine.running():
            return
        with self._autostart_lock:
            self._autostart_at = time.time() + delay
        self.engine.add(f"[gui] engine starts automatically in {delay} s "
                        "(Dashboard: Start now / Cancel; Settings > Dashboard (GUI): Autostart)")
        threading.Thread(target=self._autostart_wait, daemon=True).start()

    def _autostart_wait(self):
        while not self._closing.is_set():
            with self._autostart_lock:
                at = self._autostart_at
            if at is None:
                return
            if time.time() >= at:
                break
            time.sleep(0.2)
        with self._autostart_lock:
            due = self._autostart_at is not None
            self._autostart_at = None
        if not due or self._closing.is_set() or self.engine.running():
            return
        res = self.start()
        self.engine.add("[gui] automatic start: " + res.get("msg", ""))

    def cancel_autostart(self, quiet=False):
        with self._autostart_lock:
            was = self._autostart_at is not None
            self._autostart_at = None
        if was and not quiet:
            self.engine.add("[gui] automatic start cancelled")
        return {"ok": True, "msg": "automatic start cancelled" if was else "no automatic start pending"}

    def autostart_now(self):
        self.cancel_autostart(quiet=True)
        return self.start()

    def restart(self, debug=False):
        self.engine.stop()
        time.sleep(0.5)
        return self.start(debug)

    def open_engine_page(self, path="/"):
        """Open a page of the engine's web server (e.g. /install) in the external browser.
        The page only exists while the engine runs: start it first and wait for the
        port (1.4.13; before, the browser showed 'unable to connect')."""
        path = "/" + str(path or "").lstrip("/")
        port = self._ports()["http"]
        started = False
        if not self._port_busy(port):
            if not self.engine.running():
                res = self.start()
                if not res.get("ok"):
                    return {"ok": False, "msg": "engine not started: " + res.get("msg", "")}
                started = True
            deadline = time.time() + 15
            while time.time() < deadline and not self._port_busy(port):
                if not self.engine.running():
                    return {"ok": False, "msg": "the engine stopped - see the Log page"}
                time.sleep(0.3)
            if not self._port_busy(port):
                return {"ok": False, "msg": f"the engine does not answer on port {port} - see the Log page"}
        self.open_external(f"http://127.0.0.1:{port}{path}")
        return {"ok": True, "msg": ("engine started - " if started else "") + f"opened 127.0.0.1:{port}{path}"}

    def _engine_freq(self):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self._ports()['http']}/freq", timeout=0.6) as r:
                return json.loads(r.read().decode())
        except Exception:
            return {}

    def status(self):
        ports = self._ports()
        st = {"running": self.engine.running(), "uptime": 0, "freq_khz": None, "mode": None,
              "backend": None, "vfo": None, "online": False, "ports": ports,
              "exit": self.engine.last_exit, "gui_version": __version__,
              "spots": len(self.spots), "n1mm_enabled": False,
              "update_available": self._update_available,
              "latest_version": self._latest_version,
              "update_state": self._update_state,
              "update_message": self._update_message,
              "update_progress": self._update_progress,
              "update_installable": bool(self._update_asset and getattr(sys, "frozen", False)),
              "autostart_in": None}
        at = self._autostart_at
        if at is not None and not st["running"]:
            st["autostart_in"] = max(0, math.ceil(at - time.time()))
        g = ini_read_values(self._ini_text()).get("gui", {})
        col = (g.get("tx_vfo_color") or "").strip()
        st["tx_color"] = col if re.fullmatch(r"#[0-9a-fA-F]{6}", col) else "#c62828"
        st["tx_vfo_set"] = (g.get("tx_vfo") or "auto").strip().upper()
        if st["running"]:
            st["uptime"] = int(time.time() - self.engine.started_at)
            base = f"http://127.0.0.1:{ports['http']}"
            try:
                with urllib.request.urlopen(base + "/freq", timeout=0.6) as r:
                    j = json.loads(r.read().decode())
                st.update(freq_khz=j.get("freq_khz"), mode=j.get("mode"), online=True)
                with urllib.request.urlopen(base + "/config", timeout=0.6) as r:
                    c = json.loads(r.read().decode())
                ev = c.get("version")
                st.update(backend=c.get("backend"), vfo=c.get("active_vfo"), engine_version=ev,
                          n1mm_enabled=bool(c.get("n1mm_enabled")))
                try:
                    with urllib.request.urlopen(base + "/services", timeout=0.6) as r:
                        sv = json.loads(r.read().decode())
                    st.update(services=sv.get("services"), rrxp_directions=sv.get("rrxp_directions"))
                except Exception:
                    pass
                try:
                    with urllib.request.urlopen(base + "/vfos", timeout=0.6) as r:
                        v = json.loads(r.read().decode())
                    st.update(vfo_a_khz=v.get("a_khz"), vfo_b_khz=v.get("b_khz"),
                              vfo_tx=v.get("tx_vfo"), tx_known=v.get("tx_known"),
                              vfo_rx=v.get("rx_vfo"), rx_known=v.get("rx_known"),
                              antennas=v.get("antennas") or {})
                except Exception:
                    pass
                if ev and ev != __version__ and self._warned_version != ev:
                    self._warned_version = ev
                    self.engine.add(f"[gui] WARNING engine reports version {ev}, GUI is {__version__}")
            except Exception:
                pass
        return st

    def _post(self, path, payload):
        url = f"http://127.0.0.1:{self._ports()['http']}{path}"
        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=1.5) as r:
                data = json.loads(r.read().decode() or "{}")
        except Exception as exc:
            return {"ok": False, "msg": f"engine not reachable: {exc}"}
        if isinstance(data, dict) and data.get("ignored") == "follow_only":
            return {"ok": False, "ignored": True,
                    "msg": "ignored: no CAT link to OpsLog - turn on Share CAT in OpsLog (Settings > CAT)"}
        if isinstance(data, dict) and data.get("ignored") == "outside_bandplan":
            return {"ok": False, "ignored": True,
                    "msg": "ignored: outside the IARU band plan (Settings > Rig connection)"}
        return {"ok": True, "data": data}

    def set_frequency(self, khz):
        try:
            khz = float(str(khz).replace(",", "."))
        except ValueError:
            return {"ok": False, "msg": "invalid frequency"}
        return self._post("/set", {"freq_khz": khz})

    def set_rx_antenna(self, vfo, on):
        """RX antenna on / off for VFO A or B (Yaesu through OmniRig, 1.4.38)."""
        return self._post("/antenna", {"vfo": str(vfo), "rx": bool(on)})

    def set_frequency2(self, khz):
        """Tune the 2nd VFO (the one that is not active)."""
        try:
            khz = float(str(khz).replace(",", "."))
        except ValueError:
            return {"ok": False, "msg": "invalid frequency"}
        r = self._post("/set2", {"freq_khz": khz})
        if not r.get("ok") and not r.get("ignored"):
            r["msg"] = r.get("msg", "") + " (engine 1.1.17 or newer needed)"
        return r

    def _engine_freq2(self):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self._ports()['http']}/freq2", timeout=0.6) as r:
                return json.loads(r.read().decode())
        except Exception:
            return {}

    def set_mode(self, mode):
        return self._post("/set", {"mode": mode, "source": "gui"})

    def set_vfo(self, vfo):
        return self._post("/config", {"write_vfo": vfo})

    def log(self, since=0):
        return self.engine.lines_since(int(since))

    def save_log(self, text):
        p = app_dir() / f"rrxp_log_{time.strftime('%Y%m%d_%H%M%S')}.txt"
        p.write_text(text, encoding="utf-8")
        return str(p)

    # ---- DX spots ----------------------------------------------------------
    def _spot_origin(self) -> str:
        v = ini_read_values(self._ini_text())
        for cand in (v.get("dxcluster", {}).get("cors_origin", ""),
                     v.get("wsrigctl", {}).get("allowed_origins", "")):
            for o in re.split(r"[,\s]+", cand or ""):
                if o.startswith("http"):
                    return o
        return "http://bev.rrxp.be:2305"

    def _add_spot(self, d: dict):
        with self._spot_lock:
            sp = _spot_from(d, self.spot_seq + 1)
            if not sp or not sp["call"]:
                return
            for old in self.spots:                       # same call + frequency: refresh
                if old["call"] == sp["call"] and abs(old["khz"] - sp["khz"]) < 0.6:
                    self.spots.remove(old)
                    break
            self.spot_seq += 1
            self.spots.append(sp)

    def spot_loop(self):
        """Follow the engine's /spots stream while the engine runs."""
        while not self._closing.is_set():
            if not self.engine.running():
                self.spot_state = "engine stopped"
                time.sleep(1.5)
                continue
            port = self._ports()["ws"]
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
                    s.sendall((f"GET /spots?all=1 HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                               f"Origin: {self._spot_origin()}\r\nAccept: text/event-stream\r\n"
                               "Cache-Control: no-cache\r\n\r\n").encode())
                    s.settimeout(90)
                    f = s.makefile("rb")
                    status = f.readline().decode("latin-1", "replace").strip()
                    if " 200" not in status:
                        raise OSError(f"/spots answered '{status}'")
                    while f.readline() not in (b"\r\n", b"\n", b""):
                        pass
                    self.spot_state = "connected"
                    for raw in f:
                        if self._closing.is_set():
                            return
                        line = raw.decode("utf-8", "replace").strip()
                        if line.startswith("data:"):
                            try:
                                d = json.loads(line[5:].strip())
                            except ValueError:
                                continue
                            if isinstance(d, dict):
                                self._add_spot(d)
                            elif isinstance(d, list):
                                for x in d:
                                    if isinstance(x, dict):
                                        self._add_spot(x)
                    raise OSError("stream closed")
            except Exception as exc:
                if self.spot_state == "connected":
                    self.engine.add(f"[gui] DX spot stream interrupted: {exc}")
                self.spot_state = f"reconnecting ({exc})"
                time.sleep(4)

    def get_spots(self):
        with self._spot_lock:
            return {"now": time.time(), "state": self.spot_state,
                    "spots": list(reversed(self.spots))[:400]}

    def clear_spots(self):
        with self._spot_lock:
            self.spots.clear()
        return True

    def grab_spot(self, khz, mode="", set_mode=True):
        r = self.set_frequency(khz)
        if not r.get("ok"):
            return r
        msg = f"tuned to {float(khz):.1f} kHz"
        if set_mode:
            m = spot_mode(mode, float(khz))
            if m:
                rm = self.set_mode(m)
                msg += f", mode {m.upper()}" if rm.get("ok") else f" (mode {m}: {rm.get('msg')})"
        self.engine.add(f"[gui] spot grabbed: {msg}")
        return {"ok": True, "msg": msg}

    # ---- settings ----------------------------------------------------------
    def ini_values(self):
        return ini_read_values(self._ini_text())

    def ini_raw(self):
        return self._ini_text()

    def _backup(self):
        old = self._ini_text()
        if old:
            INI_PATH.with_suffix(".ini.bak").write_text(old, encoding="utf-8")
        return old

    def save_values(self, values):
        INI_PATH.write_text(ini_update(self._backup(), values), encoding="utf-8")
        return {"ok": True, "msg": "saved" + (" - restart the engine to apply" if self.engine.running() else "")}

    def save_raw(self, text):
        self._backup()
        INI_PATH.write_text(text.replace("\r\n", "\n"), encoding="utf-8")
        return {"ok": True, "msg": "saved"}

    def list_com_ports(self):
        try:
            from serial.tools import list_ports
            return [{"port": p.device, "desc": p.description} for p in list_ports.comports()]
        except Exception as exc:
            return [{"port": "", "desc": f"cannot list ports: {exc}"}]

    # ---- browser -----------------------------------------------------------
    def bookmarks(self):
        try:
            items = json.loads(BOOKMARKS_PATH.read_text(encoding="utf-8"))
        except Exception:
            items = None
        if not isinstance(items, list):
            return [dict(b) for b in DEFAULT_BOOKMARKS]
        try:
            seen = json.loads(BOOKMARKS_SEEN_PATH.read_text(encoding="utf-8"))
        except Exception:
            seen = None
        items, seen, changed = migrate_bookmarks(items, seen)
        if changed:
            try:
                BOOKMARKS_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")
                BOOKMARKS_SEEN_PATH.write_text(json.dumps(seen, indent=2), encoding="utf-8")
                self.engine.add("[gui] bookmarks updated to the new default list")
            except Exception as exc:
                self.engine.add(f"[gui] bookmarks update not saved: {exc}")
        return items

    def save_bookmarks(self, items):
        BOOKMARKS_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")
        try:   # everything the user had on offer now counts as seen
            seen = {"defaults": [b["url"] for b in DEFAULT_BOOKMARKS] + LEGACY_DEFAULT_BOOKMARK_URLS,
                    "retired": [b["url"] for b in RETIRED_DEFAULT_BOOKMARKS]}
            BOOKMARKS_SEEN_PATH.write_text(json.dumps(seen, indent=2), encoding="utf-8")
        except Exception:
            pass
        return True

    # ---- receivers + map ---------------------------------------------------
    def _rx_store(self) -> dict:
        try:
            d = json.loads(RECEIVERS_PATH.read_text(encoding="utf-8"))
            d.setdefault("own", [])
            d.setdefault("recent", [])
            return d
        except Exception:
            return {"own": [dict(r, source="own") for r in DEFAULT_RECEIVERS], "recent": []}

    def _rx_save(self, d: dict):
        RECEIVERS_PATH.write_text(json.dumps(d, indent=2), encoding="utf-8")

    def _source_url(self, key: str) -> str:
        return ini_read_values(self._ini_text()).get("gui", {}).get(SOURCES[key]["ini"]) or SOURCES[key]["url"]

    def _cache(self) -> dict:
        try:
            c = json.loads(PUBLIC_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(c, dict):
                return c
        except Exception:
            pass
        try:                                             # 1.1.8 KiwiSDR cache
            old = json.loads(OLD_CACHE_PATH.read_text(encoding="utf-8"))
            items = [dict(i, source="kiwisdr", hf=True) for i in old.get("items", [])]
            return {"kiwisdr": {"items": items, "fetched": old.get("fetched", ""), "source": old.get("source", "")}}
        except Exception:
            return {}

    def receivers(self):
        own = [dict(r, source="own") for r in self._rx_store()["own"]]
        cache = self._cache()
        keys = {site_key(r["url"]) for r in own}
        public, info = [], {}
        for src in ("kiwisdr", "ubersdr", "rxtx"):       # order: best details first
            c = cache.get(src) or {}
            n = 0
            for r in c.get("items", []):
                k = site_key(r.get("url", ""))
                if k in keys:
                    continue
                keys.add(k)
                public.append(r)
                n += 1
            info[src] = {"label": SOURCES[src]["label"], "count": n, "total": len(c.get("items", [])),
                         "fetched": c.get("fetched", ""), "note": c.get("note", ""),
                         "error": c.get("error", "")}
        return {"own": own, "public": public, "types": RX_TYPES, "sources": info}

    def _get(self, url: str, timeout: float = 30) -> str:
        req = urllib.request.Request(url, headers={
            "User-Agent": f"Mozilla/5.0 (RRXP-communicator/{__version__})",
            "Accept": "text/html,application/json,application/javascript,*/*;q=0.8"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            if r.headers.get("Content-Encoding", "").lower() == "gzip":
                import gzip
                data = gzip.decompress(data)
            cs = r.headers.get_content_charset() or "utf-8"
            return data.decode(cs, "replace")

    def _fetch_kiwisdr(self):
        url = self._source_url("kiwisdr")
        items = parse_public_list(self._get(url))
        return items, url, ""

    def _fetch_rxtx(self):
        url = self._source_url("rxtx")
        page = self._get(url, 60)
        opt = rxtx_find_option(page, "HF")
        if opt:
            sep = "&" if "?" in url else "?"
            hf_url = url + sep + urllib.parse.urlencode({opt[0]: opt[1]})
            try:
                hf_items = parse_rxtx(self._get(hf_url, 60), True)
            except Exception as exc:
                hf_items = []
                self.engine.add(f"[gui] rx-tx.info HF filter request failed: {exc}")
            if hf_items:
                return hf_items, hf_url, f"HF filter {opt[0]}={opt[1]}"
        items = parse_rxtx(page, False)
        kept = [i for i in items if i["hf"] is not False]
        return kept, url, (f"HF filter not found on the page: {len(items) - len(kept)} VHF/UHF-only "
                           "receivers removed by name; others kept")

    def _fetch_ubersdr(self):
        base = self._source_url("ubersdr")
        cache = self._cache().get("ubersdr") or {}
        cands = []
        if cache.get("endpoint"):
            cands.append(cache["endpoint"])
        if re.search(r"\.json($|\?)|/api/", base):
            cands.append(base)
        else:
            page = self._get(base)
            scripts = []
            for src in re.findall(r'(?i)<script[^>]+src\s*=\s*"([^"]+)"', page)[:6]:
                full = urllib.parse.urljoin(base, src)
                if urllib.parse.urlsplit(full).netloc == urllib.parse.urlsplit(base).netloc:
                    try:
                        scripts.append(self._get(full, 20))
                    except Exception:
                        pass
            cands += ubersdr_candidates(page, base, scripts)
        tried = []
        for c in dict.fromkeys(cands):
            tried.append(c)
            try:
                items = parse_ubersdr(json.loads(self._get(c, 20)))
            except Exception:
                continue
            if items:
                return items, c, ""
        raise ValueError("no instance list found (tried " + ", ".join(tried[:6]) +
                         ") - set [gui] ubersdr_list_url to the JSON address")

    def refresh_public_receivers(self, sources=None):
        sources = [s for s in (sources or list(SOURCES)) if s in SOURCES]
        if not self._dl_lock.acquire(blocking=False):
            return {"ok": False, "msg": "a download is already running"}
        try:
            cache = self._cache()
            msgs, ok = [], False
            for src in sources:
                self.dl_state = {"running": True, "source": SOURCES[src]["label"]}
                fn = {"kiwisdr": self._fetch_kiwisdr, "rxtx": self._fetch_rxtx,
                      "ubersdr": self._fetch_ubersdr}[src]
                try:
                    items, used, note = fn()
                    if not items:
                        raise ValueError("no receivers found (format changed?)")
                    entry = {"items": items, "source": used, "note": note,
                             "fetched": time.strftime("%Y-%m-%d %H:%M"), "error": ""}
                    if src == "ubersdr":
                        entry["endpoint"] = used
                    cache[src] = entry
                    n = {t: sum(1 for i in items if i["type"] == t) for t in RX_TYPES}
                    detail = ", ".join(f"{t} {c}" for t, c in n.items() if c)
                    self.engine.add(f"[gui] receiver list {src}: {len(items)} from {used} ({detail})"
                                    + (f" - {note}" if note else ""))
                    msgs.append(f"{src}: {len(items)}")
                    ok = True
                except Exception as exc:
                    prev = cache.get(src) or {}
                    prev["error"] = str(exc)[:200]
                    cache[src] = prev
                    self.engine.add(f"[gui] receiver list {src} failed: {exc}"
                                    + (" - previous list kept" if prev.get("items") else ""))
                    msgs.append(f"{src}: failed")
            PUBLIC_CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
            return {"ok": ok, "msg": "receiver lists - " + ", ".join(msgs) + " (details in the Log)"}
        finally:
            self.dl_state = {"running": False}
            self._dl_lock.release()

    def download_state(self):
        return self.dl_state

    def add_receiver(self, r):
        url = (r.get("url") or "").strip()
        if not url:
            return {"ok": False, "msg": "address needed"}
        if not re.match(r"^https?://", url, re.I):
            url = "http://" + url
        lat = lon = None
        pos = (r.get("pos") or "").strip()
        if pos:
            ll = locator_to_latlon(pos)
            if ll is None:
                nums = re.findall(r"-?\d+(?:\.\d+)?", pos.replace(",", " "))
                if len(nums) == 2:
                    ll = (float(nums[0]), float(nums[1]))
            if ll is None or not (-90 <= ll[0] <= 90 and -180 <= ll[1] <= 180):
                return {"ok": False, "msg": "position: give a QTH locator (JO21EG) or 'lat, lon'"}
            lat, lon = ll
        elif r.get("lat") not in (None, "") and r.get("lon") not in (None, ""):
            lat, lon = float(r["lat"]), float(r["lon"])
        typ = r.get("type") if r.get("type") in RX_TYPES else rx_type_from("", url)
        item = {"type": typ, "name": (r.get("name") or "").strip() or origin(url), "url": url,
                "loc": (r.get("loc") or "").strip(), "lat": lat, "lon": lon}
        d = self._rx_store()
        d["own"] = [x for x in d["own"] if site_key(x["url"]) != site_key(url)] + [item]
        self._rx_save(d)
        msg = f"{item['name']} added to own receivers"
        if self.media_flag and url.lower().startswith("http://") and origin(url) not in self.secure_origins:
            msg += " - restart the GUI once for sound-card selection on this site"
        return {"ok": True, "msg": msg}

    def remove_receiver(self, url):
        d = self._rx_store()
        d["own"] = [x for x in d["own"] if site_key(x["url"]) != site_key(url)]
        self._rx_save(d)
        return {"ok": True, "msg": "removed"}

    def open_receiver(self, r, at_rig=True, second=False):
        url = r.get("url", "")
        typ = r.get("type", "Other")
        if r.get("source") not in (None, "own") and url.lower().startswith("http://"):
            d = self._rx_store()
            d["recent"] = ([origin(url)] + [o for o in d["recent"] if o != origin(url)])[:60]
            self._rx_save(d)
        target = url
        if at_rig:
            f = self._engine_freq2() if second else self._engine_freq()
            if f.get("freq_khz"):
                target = tune_url(url, typ, f["freq_khz"], f.get("mode", "usb"))
        return self.open_browser(target, r.get("name") or url, typ in SYNC_TYPES or second, second)

    # ---- website logins (basic auth) ---------------------------------------
    def logins(self):
        return [{"key": l["key"], "url": l["url"], "user": l["user"],
                 "has_password": bool(l["password"])} for l in read_logins(self._ini_text())]

    def save_logins(self, rows):
        text = self._ini_text()
        old = {l["key"]: l for l in read_logins(text)}
        new: dict = {k: "\x00DEL" for k in old}
        n = 0
        for r in rows or []:
            url = (r.get("url") or "").strip()
            user = (r.get("user") or "").strip()
            if not url or not user:
                continue
            if not re.match(r"^https?://", url, re.I):
                url = "http://" + url
            pw = r.get("password") or ""
            if not pw and r.get("key") in old:
                pw = old[r["key"]]["password"]
            if "|" in user or "|" in url:
                return {"ok": False, "msg": "'|' is not allowed in address or username"}
            n += 1
            new[f"site{n}"] = f"{url.rstrip('/')} | {user} | {encode_password(pw)}"
        if text:
            INI_PATH.with_suffix(".ini.bak").write_text(text, encoding="utf-8")
        INI_PATH.write_text(ini_update(text, {AUTH_SECTION: new}), encoding="utf-8")
        self.engine.add(f"[gui] website logins saved ({n})")
        return {"ok": True, "msg": f"{n} login(s) saved - used for new browser windows"}

    def http_origins(self) -> list[str]:
        """http:// sites of bookmarks, logins, own and recently opened
        receivers - declared secure for sound-card selection."""
        store = self._rx_store()
        urls = [b.get("url", "") for b in self.bookmarks()] + \
               [l["url"] for l in read_logins(self._ini_text())] + \
               [r.get("url", "") for r in store["own"]] + list(store["recent"])
        out = []
        for u in urls:
            if not u:
                continue
            o = origin(u)
            if o.startswith("http://") and o not in out:
                out.append(o)
        return out

    def _login_for(self, url):
        key = site_key(url)
        for l in read_logins(self._ini_text()):
            if site_key(l["url"]) == key and l["user"]:
                return l
        return None

    @staticmethod
    def _url_with_login(url, login):
        from urllib.parse import quote, urlsplit, urlunsplit
        u = urlsplit(url)
        host = u.hostname + (f":{u.port}" if u.port else "")
        cred = quote(login["user"], safe="") + ":" + quote(login["password"], safe="")
        return urlunsplit((u.scheme, f"{cred}@{host}", u.path, u.query, u.fragment))

    @staticmethod
    def _webview_control(w):
        form = w.native
        for path in (("browser", "webview"), ("webview",), ("browser", "web_view")):
            obj = form
            for attr in path:
                obj = getattr(obj, attr, None)
                if obj is None:
                    break
            if obj is not None:
                return form, obj
        return form, None

    def _native_setup(self, w, login=None, audio_label="", allow_media=False,
                      winkeyer_js="", zoom_key="", rotator_js="") -> dict:
        """On the window's UI thread: basic-auth answer, microphone permission
        and the audio script injected at document creation in every frame."""
        res = {"core": False, "auth": False, "audio": False, "perm": False, "winkeyer": False,
               "rotator": False}
        try:
            from System import Action                                # pythonnet
            form, control = self._webview_control(w)
            if control is None:
                self.engine.add(f"[gui] WebView2 control not found for {w.title}")
                return res
            core = None
            tries = {"n": 0}

            def on_auth(sender, args):
                try:
                    if not login or site_key(str(args.Uri)) != site_key(login["url"]):
                        return
                    tries["n"] += 1
                    if tries["n"] > 3:
                        if tries["n"] == 4:
                            self.engine.add(f"[gui] login for {site_key(login['url'])} refused - "
                                            "check Settings > Website logins")
                        return
                    args.Response.UserName = login["user"]
                    args.Response.Password = login["password"]
                except Exception as exc:
                    self.engine.add(f"[gui] basic auth handler error: {exc}")

            def on_perm(sender, args):
                try:
                    from Microsoft.Web.WebView2.Core import (CoreWebView2PermissionKind,
                                                             CoreWebView2PermissionState)
                    if args.PermissionKind == CoreWebView2PermissionKind.Microphone:
                        args.State = CoreWebView2PermissionState.Allow
                except Exception as exc:
                    self.engine.add(f"[gui] permission handler error: {exc}")

            def on_request(sender, args):
                try:
                    if login and site_key(str(args.Request.Uri)) == site_key(login["url"]):
                        args.Request.Headers.SetHeader("Authorization", basic)
                except Exception as exc:
                    self.engine.add(f"[gui] request header error: {exc}")

            def on_auth_log(sender, args):
                try:
                    self.engine.add(f"[gui] site asks for a login: {args.Uri}"
                                    + ("" if login and site_key(str(args.Uri)) == site_key(login["url"])
                                       else "  (no saved login for this address - add it in Settings)"))
                except Exception:
                    pass

            if login:
                basic = "Basic " + base64.b64encode(
                    f"{login['user']}:{login['password']}".encode("utf-8")).decode()

            def step(name, fn):
                try:
                    fn()
                    res[name] = True
                except Exception as exc:
                    self.engine.add(f"[gui] WebView2 {name} not available: {exc}")

            def add_header_filter():
                from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext
                core.AddWebResourceRequestedFilter(origin(login["url"]) + "/*",
                                                   CoreWebView2WebResourceContext.All)
                core.WebResourceRequested += on_request

            def setattr_event(obj, name, handler):
                ev = getattr(obj, name)
                ev += handler

            def attach():
                nonlocal core
                core = control.CoreWebView2            # COM: UI thread only
                if core is None:
                    raise RuntimeError("CoreWebView2 not initialised yet")
                res["core"] = True
                if login:
                    # No Authorization header up front: bev.rrxp.be uses Digest and drops
                    # the connection on a Basic header. Answer the server's challenge instead.
                    step("auth", lambda: setattr_event(core, "BasicAuthenticationRequested", on_auth))
                try:
                    core.BasicAuthenticationRequested += on_auth_log
                except Exception:
                    pass
                if allow_media:
                    step("perm", lambda: setattr_event(core, "PermissionRequested", on_perm))
                if audio_label:
                    step("audio", lambda: core.AddScriptToExecuteOnDocumentCreatedAsync(
                        self.audio_js(audio_label)))
                if winkeyer_js:
                    step("winkeyer", lambda: core.AddScriptToExecuteOnDocumentCreatedAsync(winkeyer_js))
                if rotator_js:
                    step("rotator", lambda: core.AddScriptToExecuteOnDocumentCreatedAsync(rotator_js))
                if zoom_key:
                    step("zoom", lambda: self._attach_zoom(w, control, zoom_key, core))

            res["header"] = False
            err = {}

            def guarded():
                try:
                    attach()
                except Exception as exc:
                    err["e"] = exc
            target = control if getattr(control, "InvokeRequired", False) else form
            if getattr(target, "InvokeRequired", False):
                target.Invoke(Action(guarded))
            else:
                guarded()
            if "e" in err:
                raise err["e"]
        except Exception as exc:
            self.engine.add(f"[gui] WebView2 setup failed: {str(exc).splitlines()[0][:200]}")
        return res

    def _audio_diag(self, w):
        last = None
        for delay in (3, 7, 20, 30):
            time.sleep(delay)
            if id(w) not in self.windows:
                return
            try:
                r = w.evaluate_js("JSON.stringify(window.__rrxpAudioState||null)")
            except Exception:
                return
            if r and r != last:
                last = r
                try:
                    d = json.loads(r)
                    self.engine.add(
                        f"[audio] {w.title}: want='{d.get('want')}' sink={'set' if d.get('sinkId') else d.get('sinkId')!r}"
                        f" contexts={d.get('contexts')} media={d.get('media')} applied={d.get('applied')}"
                        f" devices={d.get('devices')} errors={d.get('errors')}")
                except Exception:
                    self.engine.add(f"[audio] {w.title}: {r}")

    # ---- zoom (1.4.20) ----------------------------------------------------------
    @staticmethod
    def _browser_zoom_key(url: str) -> str:
        """One zoom level per site, shared by the main and 2nd-VFO windows."""
        return "zoom:" + hashlib.sha256(origin(url).encode("utf-8")).hexdigest()[:16]

    def _load_zoom(self, key: str) -> float:
        with self._geometry_lock:
            return valid_zoom(_read_window_geometries().get(key))

    def _write_zoom(self, key: str, zoom: float) -> None:
        try:
            with self._geometry_lock:
                data = _read_window_geometries()
                if abs(zoom - 1.0) < 0.001:
                    data.pop(key, None)
                else:
                    data[key] = valid_zoom(zoom)
                _write_window_geometries(data)
                self._geometry_timers.pop(key, None)
        except Exception as exc:
            self.engine.add(f"[gui] zoom level not saved for {key}: {exc}")

    def _schedule_zoom_save(self, key: str, zoom: float, delay=0.8) -> None:
        with self._geometry_lock:
            previous = self._geometry_timers.pop(key, None)
            if previous is not None:
                previous.cancel()
            timer = threading.Timer(delay, self._write_zoom, args=(key, zoom))
            timer.daemon = True
            self._geometry_timers[key] = timer
            timer.start()

    def _attach_zoom(self, w, control, key: str, core=None) -> None:
        """On the UI thread: restore the site's zoom level, handle Ctrl +/-/0 and
        Ctrl+Shift+mouse wheel, and save every change."""
        saved = self._load_zoom(key)
        if abs(saved - 1.0) >= 0.001:
            control.ZoomFactor = saved
            self.engine.add(f"[gui] {w.title}: zoom {round(saved * 100)} %")

        def on_key(_sender, e):
            try:
                if hard_reload_key(int(e.KeyCode), bool(e.Control), bool(e.Shift), bool(e.Alt)):
                    e.Handled = True
                    e.SuppressKeyPress = True
                    self._hard_reload(w, control)
                    return
                d = zoom_key_direction(int(e.KeyCode), bool(e.Control), bool(e.Alt))
                if d is None:
                    return
                control.ZoomFactor = next_zoom(float(control.ZoomFactor), d)
                e.Handled = True
                e.SuppressKeyPress = True
            except Exception as exc:
                self.engine.add(f"[gui] zoom key error: {exc}")

        def on_zoom(_sender, _args):
            try:
                self._schedule_zoom_save(key, float(control.ZoomFactor))
            except Exception as exc:
                self.engine.add(f"[gui] zoom change error: {exc}")

        def on_message(_sender, args):
            try:
                d = zoom_message_direction(str(args.WebMessageAsJson))
                if d is not None:
                    control.ZoomFactor = next_zoom(float(control.ZoomFactor), d)
            except Exception as exc:
                self.engine.add(f"[gui] zoom wheel error: {exc}")

        control.KeyDown += on_key
        control.ZoomFactorChanged += on_zoom
        if core is not None:
            # 1.4.37: Ctrl+wheel no longer zooms; Ctrl+Shift+wheel does (ZOOM_WHEEL_JS).
            core.Settings.IsZoomControlEnabled = False
            core.WebMessageReceived += on_message
            core.AddScriptToExecuteOnDocumentCreatedAsync(ZOOM_WHEEL_JS)
        # Keep the delegates alive for pythonnet.
        self._zoom_handlers[id(w)] = (control, on_key, on_zoom, on_message)

    # ---- hard refresh (1.4.22) --------------------------------------------------
    def _hard_reload(self, w, control) -> None:
        """On the UI thread: reload the page and ignore the cache (= Ctrl+F5 in
        Edge/Chrome). Uses the DevTools call Page.reload(ignoreCache); a plain
        Reload() is the fallback when that is not available."""
        core = control.CoreWebView2
        if core is None:
            return
        try:
            core.CallDevToolsProtocolMethodAsync("Page.reload", '{"ignoreCache":true}')
            self.engine.add(f"[gui] {w.title}: hard refresh (cache ignored)")
        except Exception as exc:
            core.Reload()
            self.engine.add(f"[gui] {w.title}: normal reload, hard refresh not available: {exc}")

    def hard_reload_browsers(self):
        """Browser tab button: hard refresh of every open browser window."""
        n = 0
        for wid, w in list(self.windows.items()):
            if wid not in self.win_second:          # only the browser windows
                continue
            try:
                from System import Action                            # pythonnet
                form, control = self._webview_control(w)
                if control is None:
                    continue
                target = control if getattr(control, "InvokeRequired", False) else form
                fn = Action(lambda w=w, control=control: self._hard_reload(w, control))
                if getattr(target, "InvokeRequired", False):
                    target.Invoke(fn)
                else:
                    fn()
                n += 1
            except Exception as exc:
                self.engine.add(f"[gui] hard refresh failed for {w.title}: {exc}")
        return n

    def _browser_geometry_key(self, url: str, second=False) -> str:
        role = "second" if second else "main"
        digest = hashlib.sha256(origin(url).encode("utf-8")).hexdigest()[:16]
        return f"browser:{role}:{digest}"

    def _load_geometry(self, key: str, default, min_size) -> dict:
        with self._geometry_lock:
            saved = _read_window_geometries().get(key)
        return validate_window_geometry(saved, default=default, min_size=min_size)

    @staticmethod
    def _capture_geometry(w) -> dict | None:
        """Capture WinForms bounds on the UI/event thread."""
        try:
            form = w.native
            if form is None:
                return None
            # 2 = maximized, 1 = minimized in WinForms. Preserve normal bounds.
            state = int(form.WindowState) if getattr(form, "WindowState", None) is not None else 0
            bounds = form.RestoreBounds if state in (1, 2) else form.Bounds
            return {"x": int(bounds.X), "y": int(bounds.Y),
                    "width": int(bounds.Width), "height": int(bounds.Height)}
        except Exception:
            return None

    def _write_geometry(self, key: str, geom: dict, min_size=(640, 420)) -> None:
        try:
            geom = validate_window_geometry(geom, min_size=min_size)
            with self._geometry_lock:
                data = _read_window_geometries()
                data[key] = geom
                _write_window_geometries(data)
                self._geometry_timers.pop(key, None)
        except Exception as exc:
            self.engine.add(f"[gui] window geometry not saved for {key}: {exc}")

    def _schedule_geometry_save(self, key: str, w, min_size=(640, 420), delay=0.6) -> None:
        """Debounce move/resize events; capture now, write after movement stops."""
        geom = self._capture_geometry(w)
        if not geom:
            return
        with self._geometry_lock:
            previous = self._geometry_timers.pop(key, None)
            if previous is not None:
                previous.cancel()
            timer = threading.Timer(delay, self._write_geometry, args=(key, geom, min_size))
            timer.daemon = True
            self._geometry_timers[key] = timer
            timer.start()

    def _save_geometry_now(self, key: str, w, min_size=(640, 420)) -> None:
        """Cancel a pending debounce and synchronously persist current bounds."""
        geom = self._capture_geometry(w)
        with self._geometry_lock:
            timer = self._geometry_timers.pop(key, None)
            if timer is not None:
                timer.cancel()
        if geom:
            self._write_geometry(key, geom, min_size)

    def _attach_geometry_events(self, key: str, w, min_size=(640, 420)) -> bool:
        """Attach native WinForms Move/Resize handlers once the window exists."""
        try:
            form = w.native
            if form is None or id(w) in self._geometry_handlers:
                return form is not None
            def changed(_sender, _args):
                self._schedule_geometry_save(key, w, min_size)
            form.Move += changed
            form.Resize += changed
            # Keep delegates alive for pythonnet and retain them for detach/debug.
            self._geometry_handlers[id(w)] = (form, changed)
            return True
        except Exception as exc:
            self.engine.add(f"[gui] window geometry events not attached for {key}: {exc}")
            return False

    def open_browser(self, url, title="", inject=True, second=False):
        import webview
        url = (url or "").strip()
        if not re.match(r"^https?://", url, re.I):
            url = "http://" + url
        login = self._login_for(url)
        if login is None:
            saved = [origin(l["url"]) for l in read_logins(self._ini_text())]
            self.engine.add(f"[gui] no saved login for {origin(url)}"
                            + (f" (saved: {', '.join(saved)})" if saved else " (no website logins saved)"))
        label = self._audio_label(second)
        state = {"ready": False}
        if label and origin(url).startswith("http://") and origin(url) not in self.secure_origins:
            self.engine.add(f"[gui] {origin(url)} is new since the GUI started: sound-card selection "
                            "works there after a GUI restart")
        geometry_key = self._browser_geometry_key(url, second)
        geom = self._load_geometry(geometry_key, (100, 80, 1400, 900), (640, 420))
        page_bg, page_fg = THEMES[self._theme()]
        w = webview.create_window(f"RRXP{' [2nd VFO]' if second else ''} - {title or url}", html=(
            f"<body style='font-family:Segoe UI;background:{page_bg};color:{page_fg};padding:30px'>"
            "Connecting to " + url.replace("<", "&lt;") + " &hellip;</body>"),
            x=geom["x"], y=geom["y"], width=geom["width"], height=geom["height"],
            min_size=(640, 420))
        self.windows[id(w)] = w
        self.win_second[id(w)] = bool(second)

        def on_browser_closed():
            self._save_geometry_now(geometry_key, w, (640, 420))
            self._geometry_handlers.pop(id(w), None)
            self._zoom_handlers.pop(id(w), None)
            self.windows.pop(id(w), None)
            self.win_second.pop(id(w), None)
        w.events.closed += on_browser_closed

        def on_loaded():
            if not state["ready"]:
                state["ready"] = True
                self._attach_geometry_events(geometry_key, w, (640, 420))
                wk_js = self.winkeyer_js()
                rot_js = self.rotator_js()
                res = self._native_setup(w, login, label, allow_media=bool(label), winkeyer_js=wk_js,
                                         zoom_key=self._browser_zoom_key(url), rotator_js=rot_js)
                if rot_js and not res.get("rotator"):
                    self.engine.add(f"[gui] {w.title}: rotator NOT active (WebView2 script failed)")
                if wk_js:
                    self.engine.add(f"[gui] {w.title}: WinKeyer via RRXP communicator on "
                                    f"{self._winkeyer_port()}"
                                    + ("" if res.get("winkeyer") else " - NOT active (WebView2 script failed)"))
                if label:
                    self.engine.add(f"[gui] {w.title}: audio -> '{label}' "
                                    f"({'early injection' if res['audio'] else 'late injection only'})")
                target = url
                if login:
                    how = [n for n in ("header", "auth") if res.get(n)]
                    if how:
                        self.engine.add(f"[gui] automatic login {login['user']}@{origin(url)} "
                                        f"({' + '.join(how)})")
                    else:
                        self.engine.add(f"[gui] automatic login via address for {origin(url)}")
                        target = self._url_with_login(url, login)
                time.sleep(0.3)
                w.load_url(target)
                return
            self._apply_audio(w)
            if label:
                threading.Thread(target=self._audio_diag, args=(w,), daemon=True).start()
            if inject:
                self._inject(w, second)
        w.events.loaded += on_loaded
        return True

    def _inject(self, w, second=False):
        port = self._ports()["http"]
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/rrxp_sdr_sync.user.js", timeout=2) as r:
                js = r.read().decode("utf-8")
        except Exception as exc:
            self.engine.add(f"[gui] sync script not injected (engine running?): {exc}")
            return
        try:
            w.evaluate_js(("window.__RRXP_VFO='2';" if second else "")
                          + GM_SHIM.replace("%VER%", __version__).replace("%SCRIPT%", js))
            self.engine.add(f"[gui] sync script injected into {w.title}")
        except Exception as exc:
            self.engine.add(f"[gui] injection failed: {exc}")

    # ---- audio output ------------------------------------------------------
    def _audio_label(self, second=False) -> str:
        """Sound card for the main windows, or for the 2nd-VFO windows
        ([gui] audio_output_2, empty = same as the main windows)."""
        g = ini_read_values(self._ini_text()).get("gui", {})
        if second and g.get("audio_output_2", ""):
            return g.get("audio_output_2", "")
        return g.get("audio_output", "")

    def audio_outputs(self):
        return {"devices": list_audio_outputs(), "selected": self._audio_label(), "selected2": self._audio_label_2_raw(),
                "active": self.media_flag}

    def set_audio_output(self, label, which="main"):
        """which = main (all windows) or second (windows on the 2nd VFO, 1.1.20)."""
        label = (label or "").strip()
        second = str(which).lower() in ("second", "2", "2nd")
        key = "audio_output_2" if second else "audio_output"
        text = self._ini_text()
        if text:
            INI_PATH.with_suffix(".ini.bak").write_text(text, encoding="utf-8")
        INI_PATH.write_text(ini_update(text, {"gui": {key: label}}).replace("\r\n", "\n"),
                            encoding="utf-8")
        n = 0
        for wid, w in list(self.windows.items()):
            eff = self._audio_label(self.win_second.get(wid, False))
            try:
                w.evaluate_js(AUDIO_JS.replace("%LABEL%", json.dumps(eff)))
                n += 1
            except Exception:
                pass
        what = "2nd-VFO windows" if second else "audio output"
        shown = label or ("same as main windows" if second else "system default")
        self.engine.add(f"[gui] {what} -> {shown} ({n} browser window(s) updated)")
        msg = f"{what}: {shown}"
        if label and not self.media_flag:
            msg += " - restart the GUI once to activate device selection"
        return {"ok": True, "msg": msg, "restart": bool(label and not self.media_flag)}

    def _audio_label_2_raw(self) -> str:
        return ini_read_values(self._ini_text()).get("gui", {}).get("audio_output_2", "")

    def test_tone(self, label):
        label = (label or "").strip()
        try:
            dev, name = find_wave_device(label)
        except Exception as exc:
            return {"ok": False, "msg": f"test tone: {exc}"}
        if dev is None:
            return {"ok": False, "msg": f"'{label}' not found in Windows playback devices: {name}"}
        threading.Thread(target=play_tone, args=(dev,), daemon=True).start()
        self.engine.add(f"[gui] test tone on {name}")
        return {"ok": True, "msg": f"700 Hz test tone on {name}"}

    def _winkeyer_port(self) -> str:
        return (ini_read_values(self._ini_text()).get("winkeyer", {}).get("port") or "").strip()

    def winkeyer_js(self) -> str:
        port = self._winkeyer_port()
        if not port:
            return ""
        v = ini_read_values(self._ini_text())
        origins = sorted({o.strip().rstrip("/") for o in (
            (v.get("wsrigctl", {}).get("allowed_origins") or "") + " "
            + (v.get("winkeyer", {}).get("allowed_origins") or "")).replace(",", " ").split()})
        cfg = {"url": f"ws://127.0.0.1:{self._ports()['ws']}/winkeyer", "port": port,
               "origins": origins}
        return WINKEYER_JS.replace("%CFG%", json.dumps(cfg))

    def rotator_js(self) -> str:
        """Page script for the RRXP pages (1.4.27): rotator headings in, the active
        direction out (also shown on the Dashboard, 1.4.28, so always injected;
        [rotator] enabled only switches the rotctld / PstRotator listeners).
        Same origins as the WinKeyer."""
        v = ini_read_values(self._ini_text())
        origins = sorted({o.strip().rstrip("/") for o in (
            (v.get("wsrigctl", {}).get("allowed_origins") or "") + " "
            + (v.get("winkeyer", {}).get("allowed_origins") or "")).replace(",", " ").split()})
        cfg = {"url": f"ws://127.0.0.1:{self._ports()['ws']}/rotator", "origins": origins}
        return ROTATOR_JS.replace("%CFG%", json.dumps(cfg))

    def audio_js(self, label):
        return AUDIO_JS.replace("%LABEL%", json.dumps((label or "").strip()))

    def _apply_audio(self, w):
        label = self._audio_label(self.win_second.get(id(w), False))
        if not label:
            return
        try:
            w.evaluate_js(AUDIO_JS.replace("%LABEL%", json.dumps(label)))
        except Exception as exc:
            self.engine.add(f"[gui] audio output not applied to {w.title}: {exc}")

    # ---- external browser ----------------------------------------------------
    def _external_browser(self) -> str:
        return ini_read_values(self._ini_text()).get("gui", {}).get("external_browser", "")

    def browsers(self):
        return {"browsers": list_browsers(), "selected": self._external_browser()}

    def _theme(self):
        return gui_theme(ini_read_values(self._ini_text()).get("gui", {}))

    def set_theme(self, theme):
        if theme not in THEMES:
            return {"ok": False, "msg": f"unknown theme: {theme}", "theme": self._theme()}
        try:
            self.save_values({"gui": {"theme": theme}})
        except OSError as exc:
            return {"ok": False, "msg": f"theme not saved: {exc}", "theme": self._theme()}
        return {"ok": True, "msg": f"theme: {theme}", "theme": theme}

    def set_external_browser(self, path):
        path = (path or "").strip().strip('"')
        if path and not os.path.isfile(path):
            return {"ok": False, "msg": f"not found: {path}"}
        self.save_values({"gui": {"external_browser": path}})
        self.engine.add(f"[gui] external browser -> {path or 'Windows default'}")
        return {"ok": True, "msg": f"external browser: {path or 'Windows default'}"}

    def open_external(self, url):
        exe = self._external_browser()
        if exe and os.path.isfile(exe):
            try:
                subprocess.Popen([exe, url], close_fds=True,
                                 creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
                return True
            except OSError as exc:
                self.engine.add(f"[gui] external browser {exe} failed ({exc}) - using Windows default")
        elif exe:
            self.engine.add(f"[gui] external browser not found: {exe} - using Windows default")
        import webbrowser
        webbrowser.open(url)
        return True

    # ---- tools -------------------------------------------------------------
    def check_ports(self):
        ports = self._ports()
        res = [{"name": n, "port": p, "listening": self._port_busy(p)}
               for n, p in ports.items() if n != "n1mm"]
        ncfg = ini_read_values(self._ini_text()).get("n1mm", {})
        n_on = str(ncfg.get("enabled", "no")).lower() in ("yes", "true", "1", "on")
        actual = self.status().get("n1mm_enabled", False) if self.engine.running() else False
        res.append({"name": "n1mm UDP", "port": ports["n1mm"],
                    "listening": bool(n_on and actual)})
        rig = ini_read_values(self._ini_text()).get("rig", {})
        if rig.get("backend") == "hrdip":
            addr = rig.get("hrdip_addr") or "127.0.0.1:7809"
            host, _, port = addr.rpartition(":")
            try:
                with socket.create_connection((host or "127.0.0.1", int(port or 7809)), timeout=1):
                    ok = True
            except OSError:
                ok = False
            res.append({"name": "HRD IP server", "port": addr, "listening": ok})
        return res

    def show_config(self):
        try:
            out = subprocess.run(self.engine.command(["--show-config"]), capture_output=True,
                                 text=True, timeout=20, cwd=str(app_dir()),
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return out.stdout + out.stderr
        except Exception as exc:
            return f"error: {exc}"

    def test_spots(self):
        port = self._ports()["ws"]
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
                s.sendall(f"GET /spots HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: {self._spot_origin()}\r\n\r\n".encode())
                s.settimeout(2)
                data = s.recv(2048).decode("latin-1", "replace")
            head, _, body = data.partition("\r\n\r\n")
            return head.splitlines()[0] + "\n" + body[:300]
        except Exception as exc:
            return f"no answer on port {port}: {exc}"

    def open_path(self, what):
        target = {"folder": app_dir(), "ini": INI_PATH,
                  "guide": app_dir() / "RRXP_communicator_Installation_Guide.docx",
                  "whatis": app_dir() / "RRXP Communicator what is.docx",
                  "changelog": app_dir() / "CHANGELOG.txt",
                  "readme": app_dir() / "README_GUI.txt",
                  "tiles": tile_cache_dir()}.get(what)
        if target is None or not Path(target).exists():
            return {"ok": False, "msg": f"not found: {target}"}
        os.startfile(str(target))
        return {"ok": True}


# --------------------------------------------------------------------------- #
UI_SOURCE = ""


def load_ui() -> str:
    global UI_SOURCE
    for d in (bundle_dir(), app_dir()):
        p = d / "rrxp_gui.html"
        if p.is_file():
            UI_SOURCE = str(p)
            return p.read_text(encoding="utf-8")
    raise SystemExit("rrxp_gui.html not found next to the program")


def upgrade_ini() -> list[str]:
    """Add settings that are missing from the user's INI (1.4.29): new sections and
    keys from the shipped default INI, required [wsrigctl] allowed_origins entries.
    The user's own values are never changed; see rrxp_ini_upgrade.py."""
    for default in (app_dir() / "rrxp_communicator.default.ini",
                    bundle_dir() / "rrxp_communicator.default.ini"):
        if default.is_file():
            try:
                return upgrade_ini_file(INI_PATH, default, __version__)
            except (OSError, UnicodeError) as exc:
                return [f"failed: {exc}"]
    return []


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--engine":
        return run_engine(sys.argv[2:])
    if "--version" in sys.argv:
        print(f"{GUI_NAME} GUI {__version__} ({VERSION_DATE})")
        return 0
    if "--upgrade-ini" in sys.argv:          # run by the setup after copying the files
        changes = upgrade_ini()
        if sys.stdout:                       # None in the windowed EXE
            print("\n".join(changes) or "INI is up to date")
        return 1 if any(c.startswith("failed:") for c in changes) else 0
    ini_changes = upgrade_ini()
    try:
        import webview
    except ImportError:
        print("pywebview missing:  py -m pip install pywebview")
        return 2
    api = Api()
    for change in ini_changes:
        api.engine.add(f"[gui] INI upgrade: {change}")
    api._start_update_check()
    try:
        api.tile_port = start_tile_server(api.engine.add)
        api.engine.add(f"[gui] map tile server on 127.0.0.1:{api.tile_port}, cache {tile_cache_dir()}")
    except Exception as exc:
        api.tile_port = 0
        api.engine.add(f"[gui] map tile server not started ({exc}) - map uses the GUI API for tiles")
    if api._audio_label() or api._audio_label_2_raw() or "--audio-select" in sys.argv:
        flags = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
        if "--use-fake-ui-for-media-stream" not in flags:
            flags += " --use-fake-ui-for-media-stream"
        api.secure_origins = api.http_origins()
        if api.secure_origins and "--unsafely-treat-insecure-origin-as-secure" not in flags:
            flags += " --unsafely-treat-insecure-origin-as-secure=" + ",".join(api.secure_origins)
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = flags.strip()
        api.media_flag = True
        api.engine.add(f"[gui] sound-card selection active; http sites treated as secure: "
                       f"{', '.join(api.secure_origins) or '-'}")
    ui = load_ui()
    api.engine.add(f"[gui] {GUI_NAME} GUI {__version__} - UI {UI_SOURCE}"
                   + ("" if "map_tile" in ui else "  (OLD UI - rebuild / replace rrxp_gui.html)"))
    theme = api._theme()
    main_geom = api._load_geometry("main", (80, 60, 1280, 820), (980, 640))
    win = webview.create_window(f"{GUI_NAME} {__version__}", html=themed_ui(ui, theme), js_api=api,
                                background_color=THEMES[theme][0],
                                x=main_geom["x"], y=main_geom["y"],
                                width=main_geom["width"], height=main_geom["height"],
                                min_size=(980, 640))
    api.main_window = win
    api.folder_dialog = webview.FOLDER_DIALOG
    threading.Thread(target=api.spot_loop, daemon=True).start()

    def on_closing():
        api._save_geometry_now("main", win, (980, 640))
        api._closing.set()
        if api._update_state == "ready" and api._update_stage is not None:
            shutil.rmtree(api._update_stage, ignore_errors=True)
            api._update_stage = None
        api.engine.stop()
        for w in list(api.windows.values()):
            try:
                w.destroy()
            except Exception:
                pass
    win.events.closing += on_closing
    autostart = "--autostart" in sys.argv

    def on_start():
        api._attach_geometry_events("main", win, (980, 640))
        if api.media_flag:
            time.sleep(1.0)
            api._native_setup(win, allow_media=True)
        if autostart:
            api.start()           # after an update: start at once, no countdown
        else:
            api.begin_autostart()
    # Interne browser NIET in privemodus: anders vergeet WebView2 localStorage bij elke start
    # (WinKeyer-instellingen, logboek-UDP-poort, taal, bewaarde login ... van de RRXP-pagina).
    storage = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "RRXP communicator", "webview")
    try:
        os.makedirs(storage, exist_ok=True)
    except OSError:
        storage = None
    webview.start(on_start, debug="--devtools" in sys.argv, private_mode=False, storage_path=storage)
    api._closing.set()
    api.engine.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
