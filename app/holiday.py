from __future__ import annotations

import datetime
import json
import os
import re
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
STATE = BASE / "config" / "holiday.json"
RED, GREEN = (255, 66, 78), (52, 222, 122)
YEAR = 2026
LAST = datetime.date(YEAR, 12, 25)
KEYS = ("holiday_touches", "holiday_keep", "santa", "santa_keep")

_seen = {"at": 0.0}
_asked = [0.0]
_greeted = [None]
_SAID = re.compile(r"\b(?:merry|happy) christmas\b", re.I)


def _today() -> datetime.date:
    return datetime.date.today()


def _read(path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _note(**what):
    d = _read(STATE)
    d.update(what)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    os.replace(tmp, STATE)
    forget()


def _save(**what):
    d = json.loads(CFG.read_text(encoding="utf-8"))
    d.update(what)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    forget()


def forget():
    _seen["at"] = 0.0


def _now() -> dict:
    at = time.monotonic()
    if not _seen["at"] or at - _seen["at"] > 5:
        d, c, st = _today(), _read(CFG), _read(STATE)
        mine, early = bool(st.get("present")), st.get("early") is True
        season = (d.month, d.day) in ((12, 24), (12, 25)) and (d.year == YEAR or mine)
        if season:
            touches = c.get("holiday_touches", True) is not False
            santa = c.get("santa", True) is not False
        else:
            touches, santa = mine and c.get("holiday_keep") is True, mine and c.get("santa_keep") is True
        _seen.update(at=at, season=season, mine=mine, touches=touches, santa=santa,
                     early=early and season, day=d.day == 25 or not season or early)
    return _seen


def owned() -> bool:
    return _now()["mine"]


def available() -> bool:
    n = _now()
    return n["season"] or n["mine"]


def touches_on() -> bool:
    return _now()["touches"]


def santa_on() -> bool:
    return _now()["santa"]


def set_touches(on: bool) -> str:
    if not available():
        return "NOT CHANGED: that was only for Christmas."
    _save(**{"holiday_touches" if _now()["season"] else "holiday_keep": bool(on)})
    return ""


def set_santa(on: bool) -> str:
    if not available():
        return "NOT CHANGED: that was only for Christmas."
    if on:
        import attitude
        if attitude.picked():
            attitude.set_mode("")
    _save(**{"santa" if _now()["season"] else "santa_keep": bool(on)})
    return ""


def on() -> bool:
    n = _now()
    return n["touches"] and n["day"]


def snowing() -> bool:
    return _now()["touches"]


def santa() -> bool:
    n = _now()
    return n["santa"] and n["day"]


def present() -> bool:
    n = _now()
    return datetime.date(YEAR, 12, 24) <= _today() <= LAST and (not n["mine"] or n["early"])


def present_due() -> bool:
    return present() and not owned() and touches_on() and (not _asked[0] or time.monotonic() - _asked[0] > 3 * 3600)


def put_away():
    _asked[0] = time.monotonic()


def open_present() -> bool:
    if not present():
        return False
    _note(present=_today().isoformat())
    return True


def clean():
    if _today() <= LAST or owned():
        return
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
        if any(k in d for k in KEYS):
            CFG.write_text(json.dumps({k: v for k, v in d.items() if k not in KEYS}, indent=4), encoding="utf-8")
            forget()
    except Exception:
        pass


def orb(state: str = "") -> bool:
    if state == "MUTED" or not on():
        return False
    m = sys.modules.get("ui_mk")
    return not (m and (m.INCOG[0] or m._tint["on"]))


def stripes(np, pts):
    return np.sin(3 * np.arctan2(pts[:, 1], pts[:, 0]) + 3.2 * pts[:, 2]) > 0


def soft(rgb, much: float = 0.18):
    return tuple(int(c + (255 - c) * much) for c in rgb)


def _to_greet() -> bool:
    if not (on() or santa()):
        return False
    d = _today()
    early = _now()["early"] and d.day == 24
    if d.month != 12 or not (d.day == 25 or early) or _greeted[0] == d:
        return False
    return early or _read(STATE).get("hello") != d.year


def first_words(text: str) -> str:
    if not text or not _to_greet():
        return ""
    import attitude
    said = _SAID.search(text)
    if not said and attitude._SERIOUS.search(text):
        return ""
    _greeted[0] = _today()
    try:
        if _greeted[0].day == 25:
            _note(hello=_greeted[0].year)
    except OSError:
        pass
    return "" if said else "Ho ho ho! Merry Christmas!" if santa() else "Merry Christmas, sir."


def hello(line: str) -> str:
    clean()
    if not _to_greet():
        return line
    if _SAID.search(line or ""):
        return f"Ho ho ho! {line}" if santa() and not re.search(r"\bho ho", line, re.I) else line
    rest = re.sub(r"^\s*(?:good (?:morning|afternoon|evening)|jarvis online|back online)(?:,? sir)?[.,!]\s*", "",
                  line or "", flags=re.I)
    return (("Ho ho ho! Merry Christmas! " if santa() else "Merry Christmas, sir. ") + rest[:1].upper() + rest[1:]).strip()


_WISH = re.compile(r"\W*(?:(?:hey|hi|and|ok|okay|well)\W+)?(?:jarvis\W+)?(?:(?:have (?:a|yourself a)|i wish you a)\s+)?"
                   r"(?P<w>merry christmas|happy christmas|merry xmas|happy holidays|merry christmas eve|"
                   r"happy christmas eve)(?:\W+(?:to you|too|jarvis|buddy|man|bro|sir|my friend|everyone))*\W*", re.I)


def wish_back(text: str) -> str | None:
    m = _WISH.fullmatch(text or "")
    if not m or _today().month != 12:
        return None
    if santa():
        return "Ho ho ho! Merry Christmas to you too, my friend!"
    return "Happy holidays to you too, sir." if "holidays" in m.group("w").lower() else "Merry Christmas to you too, sir."
