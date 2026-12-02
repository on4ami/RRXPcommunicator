"""RRXP communicator: WSJT-X-compatibele UDP-berichten om een QSO te laten loggen door een logboekprogramma.

Zoals WSJT-X zelf worden per QSO twee datagrammen gestuurd (big-endian, Qt QDataStream, schema 2):
  * type 5  "QSO Logged"  – losse velden (call, frequentie, mode, rapporten, tijden …)
  * type 12 "Logged ADIF" – hetzelfde QSO als ADIF-record
Logboeken die naar WSJT-X luisteren (Log4OM, HRD Logbook, N1MM Logger+, DXKeeper via JTAlert,
GridTracker, Logger32, …) gebruiken het ene of het andere. Standaardpoort van WSJT-X: 2237.

Daarnaast kan het QSO, zoals WSJT-X bij "N1MM Logger+ Broadcasts", als N1MM-XML (<contactinfo>) gestuurd
worden. Dat formaat verwacht bv. HRD Logbook op poort 2333 ("UDP5/ADIF-XML") en N1MM Logger+ zelf.
"""
from __future__ import annotations

import datetime as dt
import re
import socket
import struct
import uuid
from xml.sax.saxutils import escape

MAGIC = 0xADBCCBDA
SCHEMA = 2
QSO_LOGGED = 5
LOGGED_ADIF = 12
DEFAULT_ID = "RRXPV2"

_BANDS = [  # (van MHz, tot MHz, ADIF-band)
    (1.8, 2.0, "160m"), (3.5, 4.0, "80m"), (5.06, 5.45, "60m"), (7.0, 7.3, "40m"), (10.1, 10.15, "30m"),
    (14.0, 14.35, "20m"), (18.068, 18.168, "17m"), (21.0, 21.45, "15m"), (24.89, 24.99, "12m"),
    (28.0, 29.7, "10m"), (50.0, 54.0, "6m"), (144.0, 148.0, "2m"), (0.1357, 0.1378, "2190m"), (0.472, 0.479, "630m"),
]
FORMATS = ("wsjtx", "n1mm", "both")
_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]{1,253}$")


def band_of(freq_hz: int) -> str:
    mhz = freq_hz / 1e6
    for lo, hi, name in _BANDS:
        if lo <= mhz <= hi:
            return name
    return ""


def _s(v) -> bytes:
    """QString/utf8 als QByteArray: quint32 lengte + bytes."""
    b = str(v or "").encode("utf-8")
    return struct.pack(">I", len(b)) + b


def _dt(t: dt.datetime) -> bytes:
    """QDateTime: qint64 juliaanse dag, quint32 ms sinds middernacht, quint8 timespec (1 = UTC)."""
    t = t.astimezone(dt.timezone.utc)
    jd = t.date().toordinal() + 1721425            # 1970-01-01 → 2440588
    ms = ((t.hour * 60 + t.minute) * 60 + t.second) * 1000 + t.microsecond // 1000
    return struct.pack(">qIB", jd, ms, 1)


def _head(kind: int, ident: str) -> bytes:
    return struct.pack(">III", MAGIC, SCHEMA, kind) + _s(ident)


def _ts(ms) -> dt.datetime:
    return dt.datetime.fromtimestamp(float(ms) / 1000.0, tz=dt.timezone.utc)


def parse(d: dict) -> dict:
    """Aanvraag van de webapp controleren en opschonen. ValueError bij ongeldige invoer."""
    if not isinstance(d, dict):
        raise ValueError("bad body")
    host = str(d.get("host") or "127.0.0.1").strip()
    port = int(d.get("port") or 2237)
    if not _HOST_RE.match(host) or not 1 <= port <= 65535:
        raise ValueError("bad host/port")
    call = str(d.get("call") or "").strip().upper()
    if not re.match(r"^[A-Z0-9/]{3,15}$", call):
        raise ValueError("bad call")
    freq = int(d.get("freq_hz") or 0)
    if not 0 <= freq < 10**11:
        raise ValueError("bad freq")
    now = dt.datetime.now(dt.timezone.utc)
    off = _ts(d["time_off"]) if d.get("time_off") else now
    on = _ts(d["time_on"]) if d.get("time_on") else off
    if on > off:
        on = off
    txt = lambda k, n=60: str(d.get(k) or "").strip()[:n]   # noqa: E731
    fmt = str(d.get("format") or "wsjtx").lower()
    if fmt not in FORMATS:
        raise ValueError("bad format")
    return {
        "host": host, "port": port, "format": fmt, "id": txt("id", 32) or DEFAULT_ID, "call": call, "grid": txt("grid", 8).upper(),
        "freq_hz": freq, "mode": (txt("mode", 12) or "CW").upper(), "rst_sent": txt("rst_sent", 12), "rst_rcvd": txt("rst_rcvd", 12),
        "power": txt("power", 12), "comments": txt("comments", 200), "name": txt("name"), "qth": txt("qth"), "time_on": on, "time_off": off,
        "operator": txt("operator", 15).upper(), "my_call": txt("my_call", 15).upper(), "my_grid": txt("my_grid", 8).upper(),
        "exch_sent": txt("exch_sent", 40), "exch_rcvd": txt("exch_rcvd", 40),
    }


def qso_logged(q: dict) -> bytes:
    """Type 5 – QSO Logged."""
    return (_head(QSO_LOGGED, q["id"]) + _dt(q["time_off"]) + _s(q["call"]) + _s(q["grid"])
            + struct.pack(">Q", q["freq_hz"]) + _s(q["mode"]) + _s(q["rst_sent"]) + _s(q["rst_rcvd"])
            + _s(q["power"]) + _s(q["comments"]) + _s(q["name"]) + _dt(q["time_on"]) + _s(q["operator"])
            + _s(q["my_call"]) + _s(q["my_grid"]) + _s(q["exch_sent"]) + _s(q["exch_rcvd"]) + _s(""))


def adif_record(q: dict) -> str:
    def f(tag, val):
        val = str(val or "")
        return f"<{tag}:{len(val.encode('utf-8'))}>{val} " if val else ""
    on, off = q["time_on"], q["time_off"]
    pwr = re.sub(r"[^0-9.]", "", q["power"])
    return ("".join([
        f("call", q["call"]), f("gridsquare", q["grid"]), f("mode", q["mode"]),
        f("rst_sent", q["rst_sent"]), f("rst_rcvd", q["rst_rcvd"]),
        f("qso_date", on.strftime("%Y%m%d")), f("time_on", on.strftime("%H%M%S")),
        f("qso_date_off", off.strftime("%Y%m%d")), f("time_off", off.strftime("%H%M%S")),
        f("band", band_of(q["freq_hz"])), f("freq", f"{q['freq_hz'] / 1e6:.6f}" if q["freq_hz"] else ""),
        f("station_callsign", q["my_call"]), f("my_gridsquare", q["my_grid"]), f("operator", q["operator"]),
        f("tx_pwr", pwr), f("name", q["name"]), f("qth", q.get("qth", "")), f("comment", q["comments"]),
        f("stx_string", q["exch_sent"]), f("srx_string", q["exch_rcvd"]),
    ]) + "<eor>")


def logged_adif(q: dict) -> bytes:
    """Type 12 – Logged ADIF."""
    text = f"\n<adif_ver:5>3.1.0\n<programid:{len(q['id'])}>{q['id']}\n<EOH>\n{adif_record(q)}\n"
    return _head(LOGGED_ADIF, q["id"]) + _s(text)


def _n1mm_band(freq_hz: int) -> str:
    """N1MM-band in MHz: 1.8, 3.5, 5, 7, 10, 14, 18, 21, 24, 28, 50, 144 …"""
    b = band_of(freq_hz)
    names = {"160m": "1.8", "80m": "3.5", "60m": "5", "40m": "7", "30m": "10", "20m": "14", "17m": "18",
             "15m": "21", "12m": "24", "10m": "28", "6m": "50", "2m": "144", "630m": "0.472", "2190m": "0.136"}
    return names.get(b, f"{freq_hz / 1e6:.3f}".rstrip("0").rstrip(".") if freq_hz else "")


def contactinfo(q: dict) -> bytes:
    """N1MM Logger+ contactinfo-XML, zoals WSJT-X dat stuurt bij "N1MM Logger+ Broadcasts"."""
    f10 = str(q["freq_hz"] // 10) if q["freq_hz"] else "0"      # N1MM: frequentie in tientallen Hz
    sntnr = q["exch_sent"] if q["exch_sent"].isdigit() else "0"
    rcvnr = q["exch_rcvd"] if q["exch_rcvd"].isdigit() else "0"
    exch1 = "" if q["exch_rcvd"].isdigit() else q["exch_rcvd"]
    fields = [
        ("app", q["id"]), ("contestname", "DX"), ("contestnr", "1"),
        ("timestamp", q["time_on"].strftime("%Y-%m-%d %H:%M:%S")),
        ("mycall", q["my_call"]), ("band", _n1mm_band(q["freq_hz"])), ("rxfreq", f10), ("txfreq", f10),
        ("operator", q["operator"]), ("mode", q["mode"]), ("call", q["call"]),
        ("countryprefix", ""), ("wpxprefix", ""), ("stationprefix", ""), ("continent", ""),
        ("snt", q["rst_sent"]), ("sntnr", sntnr), ("rcv", q["rst_rcvd"]), ("rcvnr", rcvnr),
        ("gridsquare", q["grid"]), ("exchange1", exch1), ("section", ""), ("comment", q["comments"]),
        ("qth", q.get("qth", "")), ("name", q["name"]), ("power", re.sub(r"[^0-9.]", "", q["power"])), ("misctext", ""),
        ("zone", "0"), ("prec", ""), ("ck", "0"), ("ismultiplier1", "0"), ("ismultiplier2", "0"), ("ismultiplier3", "0"),
        ("points", "1"), ("radionr", "1"), ("run1run2", "1"), ("RoverLocation", ""), ("RadioInterfaced", "0"),
        ("NetworkedCompNr", "0"), ("IsOriginal", "True"), ("NetBiosName", ""), ("IsRunQSO", "0"),
        ("StationName", ""), ("ID", uuid.uuid4().hex), ("IsClaimedQso", "True"),
    ]
    body = "".join(f"\t<{k}>{escape(str(v))}</{k}>\n" for k, v in fields)
    return f'<?xml version="1.0" encoding="utf-8"?>\n<contactinfo>\n{body}</contactinfo>\n'.encode("utf-8")


def send(q: dict) -> int:
    """Het QSO naar het logboek sturen in het gekozen formaat; geeft het aantal verstuurde datagrammen.
    wsjtx = type 5 + type 12, n1mm = contactinfo-XML, both = alle drie."""
    fam = socket.AF_INET6 if ":" in q["host"] else socket.AF_INET
    with socket.socket(fam, socket.SOCK_DGRAM) as s:
        if q["host"].endswith(".255") or q["host"] == "255.255.255.255":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        target = (q["host"].strip("[]"), q["port"])
        packets = []
        if q.get("format", "wsjtx") in ("wsjtx", "both"):
            packets += [qso_logged(q), logged_adif(q)]
        if q.get("format") in ("n1mm", "both"):
            packets.append(contactinfo(q))
        for p in packets:
            s.sendto(p, target)
    return len(packets)
