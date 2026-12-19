"""RRXP communicator - bring an existing rrxp_communicator.ini up to date (1.4.29).

Used by rrxp_gui.exe at every start and by the setup (rrxp_gui.exe --upgrade-ini).
The user's own settings are never changed:
  * sections missing from the INI are copied from the shipped default INI
    (with their comments), missing keys are added to their section
  * values the user set stay as they are, also when they differ from the default
  * REQUIRED_TOKENS: list values that must at least contain these entries;
    missing entries are appended, the user's own entries stay
Before the first change a copy is kept as rrxp_communicator.ini.before-<version>.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_SEC_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_KEY_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*[=:]\s*(.*?)\s*$")

# section -> key -> entries the value (space / comma separated list) must contain
REQUIRED_TOKENS = {
    "wsrigctl": {
        "allowed_origins": ["http://bev.rrxp.be:2305", "https://k9ay.rrxp.be",
                            "https://beverages.rrxp.be"],
    },
}

# never add these when the INI still uses the older form the program reads instead
SKIP_SECTION_IF = {"rig": "hrd"}            # INI with only [hrd] = [rig] backend hrd
SKIP_KEY_IF = {("gui", "autostart"): ("auto_start", "auto_start_delay")}   # 1.4.24 keys


def _is_comment(line: str) -> bool:
    return line.lstrip().startswith(("#", ";"))


def _parse_default(lines: list[str]) -> list[tuple[str, list[str], list[tuple[str, list[str]]]]]:
    """[(section, all lines of the section incl. header, [(key, comment lines + key line)])]"""
    out = []
    cur = None
    pending: list[str] = []
    for line in lines:
        m = _SEC_RE.match(line)
        if m:
            cur = (m.group(1).strip().lower(), [line], [])
            out.append(cur)
            pending = []
            continue
        if cur is None:
            continue
        cur[1].append(line)
        if not line.strip():
            pending = []
        elif _is_comment(line):
            pending.append(line)
        else:
            k = _KEY_RE.match(line)
            if k:
                cur[2].append((k.group(1).lower(), pending + [line]))
            pending = []
    for _, block, _ in out:              # no trailing blank lines in a copied section
        while len(block) > 1 and not block[-1].strip():
            block.pop()
    return out


def _index_user(lines: list[str]):
    """section -> (header index, index of the last non-blank line, {key: line index})"""
    info: dict = {}
    sec = None
    for i, line in enumerate(lines):
        m = _SEC_RE.match(line)
        if m:
            sec = m.group(1).strip().lower()
            if sec not in info:          # a duplicated section: keep the first
                info[sec] = [i, i, {}]
            else:
                sec = None
            continue
        if sec is None or not line.strip():
            continue
        info[sec][1] = i
        if _is_comment(line):
            continue
        k = _KEY_RE.match(line)
        if k:
            info[sec][2].setdefault(k.group(1).lower(), i)
    return info


def _tokens(value: str) -> list[str]:
    return [t for t in value.replace(",", " ").split() if t]


def _norm(token: str) -> str:
    # the engine compares origins exactly, apart from a trailing "/"
    return token.strip().rstrip("/")


def upgrade_ini_text(text: str, default_text: str,
                     required: dict | None = None) -> tuple[str, list[str]]:
    """Return (new text, list of changes). Line endings of `text` are kept."""
    required = REQUIRED_TOKENS if required is None else required
    nl = "\r\n" if "\r\n" in text else "\n"
    ends_nl = text.endswith(("\n", "\r"))
    lines = text.splitlines()
    changes: list[str] = []

    info = _index_user(lines)
    inserts: list[tuple[int, list[str]]] = []
    appended: list[str] = []
    for sec, block, keys in _parse_default(default_text.splitlines()):
        if sec not in info:
            if SKIP_SECTION_IF.get(sec) in info:
                continue
            appended += [""] + block
            changes.append(f"[{sec}] added")
            continue
        new = []
        for key, key_lines in keys:
            if key not in info[sec][2]:
                if any(k in info[sec][2] for k in SKIP_KEY_IF.get((sec, key), ())):
                    continue
                new += key_lines
                info[sec][2][key] = -1
                changes.append(f"[{sec}] {key} added")
        if new:
            inserts.append((info[sec][1] + 1, new))
    for pos, new in sorted(inserts, key=lambda x: x[0], reverse=True):
        lines[pos:pos] = new
    if appended:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += appended

    # required list entries, on the merged text
    info = _index_user(lines)
    for sec, kv in required.items():
        for key, wanted in kv.items():
            if sec not in info:
                lines += ["", f"[{sec}]", f"{key} = {' '.join(wanted)}"]
                info = _index_user(lines)
                changes.append(f"[{sec}] {key} added")
                continue
            idx = info[sec][2].get(key)
            if idx is None:
                lines.insert(info[sec][1] + 1, f"{key} = {' '.join(wanted)}")
                info = _index_user(lines)
                changes.append(f"[{sec}] {key} added")
                continue
            m = _KEY_RE.match(lines[idx])
            value = m.group(2)
            comment = ""
            c = re.search(r"\s[#;]", value)    # inline comment stays at the end
            if c:
                value, comment = value[:c.start()].rstrip(), value[c.start():]
            have = {_norm(t) for t in _tokens(value)}
            missing = [w for w in wanted if _norm(w) not in have]
            if missing:
                value = " ".join(_tokens(value) + missing)
                lines[idx] = f"{m.group(1)} = {value}{comment}"
                changes.append(f"[{sec}] {key}: added {' '.join(missing)}")

    out = nl.join(lines)
    if ends_nl or appended:
        out += nl
    return (out, changes) if changes else (text, [])


def upgrade_ini_file(ini: Path, default: Path, version: str = "") -> list[str]:
    """Upgrade `ini` in place from `default`; returns the changes (empty = nothing to do).
    A missing INI is left alone (a fresh install copies the default)."""
    if not ini.is_file() or not default.is_file():
        return []
    raw = ini.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    new, changes = upgrade_ini_text(text, default.read_text(encoding="utf-8-sig"))
    if not changes:
        return []
    backup = ini.with_name(f"{ini.name}.before-{version or 'upgrade'}")
    if not backup.exists():
        backup.write_bytes(raw)
    tmp = ini.with_name(ini.name + ".tmp")
    tmp.write_bytes((b"\xef\xbb\xbf" if bom else b"") + new.encode("utf-8"))
    tmp.replace(ini)
    return changes


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("usage: rrxp_ini_upgrade.py rrxp_communicator.ini rrxp_communicator.default.ini")
        raise SystemExit(2)
    for c in upgrade_ini_file(Path(sys.argv[1]), Path(sys.argv[2])) or ["INI is up to date"]:
        print(c)
