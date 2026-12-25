import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "reminders.json"
_ui = None
_notice = None
_lock = threading.Lock()
_started = False


def setup(ui, notice):
    global _ui, _notice
    _ui, _notice = ui, notice


def _load() -> list:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(items: list):
    try:
        FILE.write_text(json.dumps(items), encoding="utf-8")
    except Exception:
        pass


_DOT_TIME = re.compile(r"(?i)\b(at\s+)(\d{1,2})\.([0-5]\d)\b(?!\.\d)|\b(\d{1,2})\.([0-5]\d)(?=\s*(?:am|pm|a\.m\.|p\.m\.))")


def _dot_times(t: str) -> str:
    return _DOT_TIME.sub(lambda m: f"{m.group(1)}{m.group(2)}:{m.group(3)}" if m.group(1)
                         else f"{m.group(4)}:{m.group(5)}", t or "")


_WDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|" \
       r"nov(?:ember)?|dec(?:ember)?)"
_DAY = re.compile(
    r"\b(?:(?P<lead>on|next|this|by)\s+)?(?:"
    r"(?P<wd>" + "|".join(_WDAYS) + r")\b(?!')|"
    + _MON + r"\b\.?\s+(?P<d1>\d{1,2})(?:st|nd|rd|th)?\b(?!:)(?:,?\s+(?P<y1>20\d\d)\b)?|"
    r"(?P<d2>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MON.replace("(jan", "(?P<m2>jan", 1) + r"\b(?:,?\s+(?P<y2>20\d\d)\b)?|"
    r"(?P<iso>20\d\d-\d{1,2}-\d{1,2})|(?P<us>\d{1,2}/\d{1,2}(?:/(?:20)?\d\d)?)\b|"
    r"the\s+(?P<nth>\d{1,2})(?:st|nd|rd|th)\b)", re.I)
_IN_DAYS = re.compile(r"\bin\s+(\d+|an?|one|two|three|four|five|six|seven)\s+(days?|weeks?)\b", re.I)
_CLOCK_AFTER = re.compile(r"\s*,?\s*(?:at\s+)?(?:\d{1,2}(?![\d/])|noon|midnight|(?:in the )?(?:morning|afternoon|evening|night)\b)", re.I)
_CLOCK_BEFORE = re.compile(r"(?:\bat\s+\d{1,2}(?::\d{2})?|\b\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)|\d:\d{2}|\bnoon|\bmidnight|"
                           r"\b(?:morning|afternoon|evening|night))\s*,?\s*$", re.I)
_CLOCK_ANY = re.compile(r"\bat\s+\d|\d\s*(?:am|pm|a\.m\.|p\.m\.)|\d:\d{2}|\b(?:noon|midnight|tonight|tomorrow)\b|"
                        r"\bin\s+\d+(?:\.\d+)?\s*(?:h|m|s)", re.I)


_AMOUNT = r"(?:\d+(?:\.\d+)?|half an?|(?:a )?quarter of an|(?:a )?couple(?: of)?|an?|one|two|three|four|five|six|seven|eight|nine|" \
          r"ten|eleven|twelve|fifteen|(?:twenty|thirty|forty|fifty)(?:[ -]five)?|ninety)"
_UNIT = r"(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)"
_IN = re.compile(rf"\bin\s+(?:about\s+)?({_AMOUNT}(?:\s+and\s+a\s+half)?\s*{_UNIT}\b"
                 rf"(?:\s+and\s+a\s+half\b|(?:\s+and)?\s+{_AMOUNT}\s*{_UNIT}\b)?)", re.I)


def _which_day(m, today: datetime.date) -> datetime.date | None:
    if m.group("wd"):
        i = _WDAYS.index(m.group("wd").lower())
        ahead = (i - today.weekday()) % 7
        if (m.group("lead") or "").lower() == "next":
            ahead = ahead + 7 if i > today.weekday() else ahead or 7
        return today + datetime.timedelta(days=ahead)
    year = None
    if m.group("iso"):
        year, mon, day = map(int, m.group("iso").split("-"))
    elif m.group("us"):
        mon, day, *y = map(int, m.group("us").split("/"))
        year = (y[0] + 2000 if y[0] < 100 else y[0]) if y else None
        if mon > 12 >= day:
            mon, day = day, mon
    elif m.group("nth"):
        day, mon, year = int(m.group("nth")), today.month, today.year
        for _ in range(12):
            try:
                if datetime.date(year, mon, day) >= today:
                    break
            except ValueError:
                pass
            year, mon = (year, mon + 1) if mon < 12 else (year + 1, 1)
    else:
        name = m.group("m2") or next(g for g in m.groups()[2:4] if g and g[:1].isalpha())
        mon = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec").index(name[:3].lower()) + 1
        day = int(m.group("d1") or m.group("d2"))
        y = m.group("y1") or m.group("y2")
        year = int(y) if y else None
    try:
        d = datetime.date(year or today.year, mon, day)
        if year is None and d < today:
            d = datetime.date(today.year + 1, mon, day)
        return d
    except ValueError:
        return None


def _find_day(t: str):
    today = datetime.date.today()

    def counts(m, alone=True):
        return (not t[:m.start()].strip() or _CLOCK_AFTER.match(t, m.end()) or _CLOCK_BEFORE.search(t[:m.start()])
                or (alone and not _CLOCK_ANY.search(t)))
    m = _IN_DAYS.search(t)
    if m and counts(m):
        n = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}.get(
            m.group(1).lower()) or int(re.sub(r"\D", "", m.group(1)) or 0)
        return today + datetime.timedelta(days=min(n * (7 if m.group(2).lower().startswith("week") else 1), 3650)), *m.span()
    for m in _DAY.finditer(t):
        if counts(m, alone=bool(m.group("lead"))):
            d = _which_day(m, today)
            if d:
                return d, *m.span()
    return None


def _dated(found, t: str) -> float | None:
    day, a, b = found
    now = datetime.datetime.now()
    rest = f"{t[:a]} | {t[b:]}"
    m = re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?(?![\d:])", rest) or \
        re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", rest) or \
        re.search(r"\b(\d{1,2}):(\d{2})()", rest) or re.search(r"\|\s*,?\s*(\d{1,2})()()(?![\d:/])", rest)
    part = re.search(r"\b(morning|noon|afternoon|evening|tonight|night|midnight)\b", rest)
    part = part.group(1) if part else ""
    if m and int(m.group(1)) < 24 and int(m.group(2) or 0) < 60:
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
        if not ap and 1 <= h <= 12 and part not in ("noon", "midnight"):
            ap = "am" if part == "morning" else "pm" if part else "am" if 8 <= h <= 11 else "pm"
        if ap and h <= 12:
            h = h % 12 + (12 if ap == "pm" else 0)
    elif _IN_DAYS.search(t) and not part:
        h, mi = now.hour, now.minute
    else:
        h, mi = {"noon": 12, "afternoon": 15, "evening": 18, "tonight": 20, "night": 20, "midnight": 0}.get(part, 9), 0
    at = datetime.datetime.combine(day, datetime.time(h, mi))
    if at <= now:
        if day == now.date() and re.search(r"day\b", t[a:b]):
            at += datetime.timedelta(days=7)
        elif day == now.date() and h < 12 and m and not m.group(3) and not part:
            at += datetime.timedelta(hours=12)
        if at <= now:
            return None
    return at.timestamp()


def parse_when(text: str) -> float | None:
    t = _dot_times(" ".join((text or "").lower().split()))
    now = datetime.datetime.now()
    found = _find_day(t)
    if found:
        return _dated(found, t)
    m = _IN.search(t)
    if m:
        import timers
        secs = timers.seconds(m.group(1))
        if secs > 0:
            return time.time() + secs
    day = now.date()
    if "tomorrow" in t:
        day = day + datetime.timedelta(days=1)
    m = (re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?(?![\d:])", t)
         or re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", t)
         or re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?(?![\d:])", t))
    hour = minute = None
    bare = False
    if m:
        hour = int(m.group(1)); minute = int(m.group(2) or 0)
        ap = (m.group(3) or "").replace(".", "")
        if ap == "pm" and hour < 12:
            hour += 12
        elif ap == "am" and hour == 12:
            hour = 0
        elif not ap and 1 <= hour <= 11 and re.search(r"\bin the (?:morning|afternoon|evening)\b|\bat night\b", t):
            hour += 0 if "in the morning" in t else 12
        elif not ap and 1 <= hour <= 11 and not re.search(r"\b(?:tonight|noon|midnight)\b", t):
            bare = True
    if "tonight" in t and (hour is None or hour < 18):
        hour = hour + 12 if hour and hour < 12 else (hour or 20)
    if "noon" in t:
        hour, minute = 12, 0
    if "midnight" in t:
        hour, minute = 0, 0
    if hour is None:
        part = re.search(r"\b(?:tomorrow|this)\s+(morning|afternoon|evening|night)\b", t)
        if not part:
            return None
        hour = {"morning": 9, "afternoon": 15, "evening": 18, "night": 20}[part.group(1)]
    hour = min(23, hour); minute = min(59, minute or 0)
    if bare:
        if "tomorrow" in t:
            hours = {12 if hour == 12 else hour if hour >= 8 else hour + 12}
        else:
            hours = {hour % 12, hour % 12 + 12}
        cands = []
        for hh in hours:
            c = datetime.datetime.combine(day, datetime.time(hh, minute))
            if c <= now and re.search(r"\btoday\b", t):
                continue
            if c <= now:
                c += datetime.timedelta(days=1)
            cands.append(c)
        return min(cands).timestamp() if cands else None
    target = datetime.datetime.combine(day, datetime.time(hour, minute))
    if target <= now:
        if re.search(r"\btoday\b|\bthis (?:morning|afternoon|evening)\b", t):
            return None
        target += datetime.timedelta(days=1)
    return target.timestamp()


def _clean_message(text: str, days: bool = True) -> str:
    t = _dot_times((text or "").strip())
    found = _find_day(t) if days else None
    if found:
        t = f"{t[:found[1]]} {t[found[2]:]}"
        t = re.sub(r"(?i)^\s*(?:morning|afternoon|evening|night)\b", "", t)
    t = re.sub(r"(?i)((?:\bat\s+)?\b\d{1,2}(?::\d{2})?)\s+(?:in the (?:morning|afternoon|evening)|at night)\b", r"\1 pm", t)
    t = re.sub(r"(?i)\b(tomorrow|this)\s+(?:morning|afternoon|evening|night)\b(?!')", "", t)
    t = re.sub(r"(?i)^remind me\s+", "", t)
    t = _IN.sub("", t)
    t = re.sub(r"(?i)\b(?:at\s+)\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?(?![\d:])|\b\d{1,2}(?::\d{2})?\s*"
               r"(?:am|pm|a\.m\.|p\.m\.)(?!\w)", "", t)
    t = re.sub(r"(?i)\b(?:at\s+)?(tomorrow|tonight|today|noon|midnight)\b(?!')", "", t)
    t = re.sub(r"(?i)^(to|that|about)\s+", "", t.strip(" ,.-"))
    return " ".join(t.split()).strip(" ,.-")


def _say_time(ts: float) -> str:
    dt = datetime.datetime.fromtimestamp(ts)
    now = datetime.datetime.now()
    try:
        clock = dt.strftime("%-I:%M %p").lower()
    except ValueError:
        clock = dt.strftime("%I:%M %p").lstrip("0").lower()
    if dt.date() == now.date():
        return f"at {clock}"
    if dt.date() == (now.date() + datetime.timedelta(days=1)):
        return f"tomorrow at {clock}"
    return f"on {dt.strftime('%b %d')} at {clock}"


def snooze(item: dict, minutes: float = 10) -> str:
    with _lock:
        items = _load()
        items.append({"at": time.time() + minutes * 60, "message": item.get("message", ""), "set": time.time()})
        _save(items)
    return f"I'll remind you again in {int(minutes)} minute{'' if int(minutes) == 1 else 's'}, sir."


def _fire(item):
    msg = item.get("message") or "your reminder"
    line = f"Reminder, sir: {msg}." if msg != "your reminder" else "You asked me to remind you, sir."
    try:
        import everyday
        everyday.reminder_due(item)
    except Exception as e:
        print(f"[Reminders] card: {e}")
    if _notice:
        try:
            _notice(line, asked=True)
        except TypeError:
            try:
                _notice(line)
            except Exception:
                pass
        except Exception:
            pass
    try:
        import phone_link
        if phone_link.configured():
            phone_link.send_to_phone(action="message", text=line)
    except Exception:
        pass


def _loop():
    while True:
        try:
            now = time.time()
            with _lock:
                items = _load()
                due = [i for i in items if i.get("at", 0) <= now]
                if due:
                    rest = [i for i in items if i.get("at", 0) > now]
                    _save(rest)
            for i in due:
                _fire(i)
        except Exception as e:
            print(f"[Reminders] ⚠️ {e}")
        time.sleep(15)


def reminder(parameters: dict | None = None, when: str = "", message: str = "", action: str = "set", **_) -> str:
    p = parameters or {}
    when = when or p.get("when") or p.get("time") or ""
    message = message or p.get("message") or ""
    action = (p.get("action") or action or "set").lower()
    raw = " ".join(x for x in (when, message) if x)

    if action in ("list", "what"):
        items = sorted(_load(), key=lambda i: i.get("at", 0))
        if not items:
            return "No reminders set, sir."
        return "Reminders: " + "; ".join(f"{i.get('message', '(no note)')} {_say_time(i['at'])}" for i in items[:8]) + "."
    if action in ("cancel", "clear", "delete", "forget"):
        plain = lambda x: " ".join(re.sub(r"[^a-z0-9 ]", "", (x or "").lower()).split())
        with _lock:
            items = _load()
            if not items:
                return "You've no reminders to cancel, sir."
            q = plain(message or when)
            if not q or q in ("all", "everything"):
                _save([])
                return "All reminders cleared, sir."
            keep, gone = [], None
            for i in items:
                if gone is None and q in plain(i.get("message", "")):
                    gone = i
                else:
                    keep.append(i)
            if gone:
                _save(keep)
                return f"Cancelled the reminder to {gone.get('message')}, sir."
        return "I couldn't find that one, sir."

    at = parse_when(when)
    ts = at or (parse_when(raw) if not when or _CLOCK_ANY.search(message) else None)
    if not ts:
        return "When should I remind you, sir? A time like '8pm' or 'in 2 hours'."
    msg = _clean_message(message or raw, days=not (at and message))
    with _lock:
        items = _load()
        items.append({"at": ts, "message": msg, "set": time.time()})
        _save(items)
    return ("I'll remind you " + _say_time(ts) + (f" to {msg}" if msg else "") + ", sir.")


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, daemon=True, name="reminders").start()
    print("[Reminders] on")


TOOLS = {"reminder": reminder}
DECLARATIONS = [{
    "name": "reminder",
    "description": ("Remind the user at a clock time or after a delay — it speaks up on the PC AND DMs their phone, "
                    "and survives a restart. 'remind me at 8 to submit the form', 'remind me in 2 hours to…', "
                    "'remind me tomorrow at 9 to…'. when = the time ('8pm', 'in 2 hours', 'tomorrow 9am'); message = "
                    "what to remind them. action 'list' shows reminders, 'cancel' removes one (message = which). For "
                    "a short minutes-from-now countdown with a ring, use the timer tool instead."),
    "parameters": {"type": "object", "properties": {
        "when": {"type": "string", "description": "e.g. '8pm', 'in 2 hours', 'tomorrow at 9'"},
        "message": {"type": "string", "description": "what to remind them to do"},
        "action": {"type": "string", "description": "set (default) | list | cancel"}},
        "required": []},
}]
