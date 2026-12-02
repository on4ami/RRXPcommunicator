"""Bewaart het RRXPV2-paswoord per origin, versleuteld met Windows DPAPI (gebruiker-gebonden).

Op niet-Windows systemen: bestand met chmod 600 (base64, NIET versleuteld) - enkel bedoeld als terugvaloptie.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import threading

_lock = threading.Lock()


def _path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    d = os.path.join(base, "rrxp_communicator")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "credentials.json")


def _protect(data: bytes) -> bytes:
    if sys.platform != "win32":
        return data
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src, out = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(src), "rrxp", None, None, None, 0, ctypes.byref(out)):
        raise OSError("CryptProtectData mislukt")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def _unprotect(data: bytes) -> bytes:
    if sys.platform != "win32":
        return data
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src, out = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("CryptUnprotectData mislukt")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def _load() -> dict:
    try:
        with open(_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    p = _path()
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def get(origin: str) -> dict | None:
    with _lock:
        e = _load().get(origin)
    if not e:
        return None
    try:
        return {"username": e["username"], "password": _unprotect(base64.b64decode(e["password"])).decode("utf-8")}
    except (OSError, ValueError, KeyError):
        return None


def put(origin: str, username: str, password: str) -> None:
    with _lock:
        d = _load()
        d[origin] = {"username": username, "password": base64.b64encode(_protect(password.encode("utf-8"))).decode()}
        _save(d)


def delete(origin: str) -> None:
    with _lock:
        d = _load()
        d.pop(origin, None)
        _save(d)
