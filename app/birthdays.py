"""BIRTHDAYS (Nov 12): "Sam's birthday is March 3rd".

He reminds you the day before ("Sam's birthday is tomorrow"), and on the day asks if you'd like him to send a happy
birthday message on Discord ("yes" sends it). "When is Sam's birthday", "whose birthday is next", "list the
birthdays", "forget Sam's birthday". Saved in config/birthdays.json.
"""
import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "birthdays.json"
_lock = threading.Lock()
ASK = [None]          # set by main: notice(text, question=True)
TELL = [None]         # set by main: notice(text)
ASK_YES = [None]      # set by main: what "yes" does next
REMIND_FROM = 10      # (not before 10 am)

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9
ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
       "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15,
       "sixteenth": 16, "seventeenth": 17, "eighteenth": 18, "nineteenth": 19, "twentieth": 20, "thirtieth": 30,
       "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
       "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
       "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30}


def _load() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    STORE.parent.mkdir(exist_ok=True)
    STORE.write_text(json.dumps(d, indent=1), encoding="utf-8")


def _day_num(s: str):
    s = s.strip().lower()
    m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?", s)
    if m:
        return int(m.group(1))
    parts = s.replace("-", " ").split()
    if parts and all(p in ORD for p in parts):
        return sum(ORD[p] for p in parts)              # "twenty third" -> 23
    return None


def parse_date(s: str):
    """'March 3rd' / 'the 3rd of March' / '3/3' / 'march third' / 'mar 3' -> (month, day) or None."""
    s = re.sub(r"\b(?:on|the|of|is)\b", " ", (s or "").lower()).replace(",", " ").strip().rstrip(".")
    s = re.sub(r"\s+", " ", s)
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-]\d{2,4})?", s)          # 3/3 (US: month/day)
    if m:
        md = (int(m.group(1)), int(m.group(2)))
    else:
        m = re.fullmatch(r"([a-z]+)\s+(.+)", s)
        if m and m.group(1) in MONTHS and _day_num(m.group(2)):
            md = (MONTHS[m.group(1)], _day_num(m.group(2)))
        else:
            m = re.fullmatch(r"(.+?)\s+([a-z]+)", s)
            if not (m and m.group(2) in MONTHS and _day_num(m.group(1))):
                return None
            md = (MONTHS[m.group(2)], _day_num(m.group(1)))
    mo, d = md
    try:
        datetime.date(2024, mo, d)                     # (a leap year, so Feb 29 is fine)
    except ValueError:
        return None
    return md


def _when(mo: int, d: int) -> str:
    return datetime.date(2024, mo, d).strftime("%B ") + str(d)


def _next_date(mo: int, d: int, today: datetime.date) -> datetime.date:
    for y in (today.year, today.year + 1):
        try:
            dt = datetime.date(y, mo, d)
        except ValueError:
            dt = datetime.date(y, 2, 28)               # (Feb 29 in a normal year)
        if dt >= today:
            return dt
    return today


def set_birthday(name: str, date: str) -> str:
    name = re.sub(r"'s$", "", (name or "").strip()).strip()
    md = parse_date(date)
    if not name or not md:
        return "Whose birthday, and when? Say something like 'Sam's birthday is March 3rd'."
    with _lock:
        d = _load()
        d[name.lower()] = {"name": name, "m": md[0], "d": md[1], "told": []}
        _save(d)
    days = (_next_date(*md, datetime.date.today()) - datetime.date.today()).days
    soon = " That's today!" if days == 0 else " That's tomorrow." if days == 1 else \
        f" That's in {days} days." if days < 31 else ""
    return f"{name}, {_when(*md)}. I'll mention it the day before.{soon}"


def _find(name: str):
    d = _load()
    n = re.sub(r"'s$", "", (name or "").strip().lower())
    if n in d:
        return d[n]
    hits = [v for k, v in d.items() if n and (n in k or k in n)]
    return hits[0] if len(hits) == 1 else None


def when_is(name: str) -> str:
    b = _find(name)
    if not b:
        return f"I don't know {name}'s birthday. Tell me and I'll remember it."
    days = (_next_date(b["m"], b["d"], datetime.date.today()) - datetime.date.today()).days
    return f"{b['name']}'s birthday is {_when(b['m'], b['d'])}" + (", today!" if days == 0 else ", tomorrow." if days == 1
                                                                  else f", in {days} days.")


def listing() -> str:
    d = _load()
    if not d:
        return "I don't know anyone's birthday yet."
    today = datetime.date.today()
    rows = sorted(d.values(), key=lambda b: _next_date(b["m"], b["d"], today))
    return "Birthdays coming up: " + "; ".join(f"{b['name']} {_when(b['m'], b['d'])}" for b in rows[:8]) + "."


def next_up() -> str:
    d = _load()
    if not d:
        return "I don't know anyone's birthday yet."
    today = datetime.date.today()
    b = min(d.values(), key=lambda b: _next_date(b["m"], b["d"], today))
    return when_is(b["name"])


def forget(name: str) -> str:
    b = _find(name)
    if not b:
        return f"I didn't have {name}'s birthday."
    with _lock:
        d = _load()
        d.pop(b["name"].lower(), None)
        _save(d)
    return f"Forgot {b['name']}'s birthday."


def _send_wish(name: str) -> str:
    from actions import discord_pc
    r = discord_pc.discord_message(to=name, message="Happy birthday!", confirmed=True)
    if r.startswith("NOT SENT"):
        return f"I couldn't find {name} in Discord, so nothing was sent."
    return r


def check(now: datetime.datetime | None = None):
    """Day before: a reminder. On the day: offer to send a message. Once each, from 10 am."""
    now = now or datetime.datetime.now()
    if now.hour < REMIND_FROM:
        return
    today = now.date()
    with _lock:
        d = _load()
        todo = []
        for k, b in d.items():
            nxt = _next_date(b["m"], b["d"], today)
            days = (nxt - today).days
            tag = f"{nxt.isoformat()} {'eve' if days == 1 else 'day' if days == 0 else ''}"
            if days in (0, 1) and tag not in b.get("told", []):
                b.setdefault("told", []).append(tag)
                b["told"] = b["told"][-6:]
                todo.append((days, b["name"]))
        if todo:
            _save(d)
    for days, name in todo:
        if days == 1 and TELL[0]:
            TELL[0](f"A reminder, sir: {name}'s birthday is tomorrow.")
        elif days == 0 and ASK[0]:
            if ASK_YES[0]:
                ASK_YES[0](lambda n=name: _send_wish(n))
            ASK[0](f"It's {name}'s birthday today. A happy birthday on Discord from you?")


_started = [False]


def start():
    if _started[0]:
        return
    _started[0] = True

    def loop():
        while True:
            try:
                check()
            except Exception as e:
                print(f"[Birthdays] {e}")
            time.sleep(300)
    threading.Thread(target=loop, daemon=True, name="birthdays").start()


def birthdays(action: str = "list", name: str = "", date: str = "", **_) -> str:
    a = (action or "list").lower()
    if a in ("set", "add", "remember"):
        return set_birthday(name, date)
    if a in ("when", "get"):
        return when_is(name)
    if a == "next":
        return next_up()
    if a in ("forget", "remove", "delete"):
        return forget(name)
    if a == "wish":
        return _send_wish(name)
    return listing()


TOOLS = {"birthdays": birthdays}
DECLARATIONS = [{
    "name": "birthdays",
    "description": ("People's birthdays. action 'set' (name, date like 'March 3rd' or '3/3') = 'Sam's birthday is "
                    "March 3rd' — you then remind them the day before and offer to send a Discord message on the "
                    "day; 'when' (name) = 'when is Sam's birthday'; 'next' = 'whose birthday is next'; 'list'; "
                    "'forget' (name); 'wish' (name) = send them 'Happy birthday!' on Discord now (only when asked)."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "set | when | next | list | forget | wish"},
        "name": {"type": "string"}, "date": {"type": "string"}}, "required": ["action"]},
}]
