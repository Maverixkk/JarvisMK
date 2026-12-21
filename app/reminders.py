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


def parse_when(text: str) -> float | None:
    t = _dot_times(" ".join((text or "").lower().split()))
    now = datetime.datetime.now()
    m = re.search(r"in\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", t)
    if m:
        n = float(m.group(1)); u = m.group(2)
        secs = n * 3600 if u[0] == "h" else n * 60 if u[0] == "m" else n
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
        elif not ap and 1 <= hour <= 11 and not re.search(r"\b(?:tonight|noon|midnight)\b", t):
            bare = True
    if "tonight" in t and (hour is None or hour < 18):
        hour = hour + 12 if hour and hour < 12 else (hour or 20)
    if "noon" in t:
        hour, minute = 12, 0
    if "midnight" in t:
        hour, minute = 0, 0
    if hour is None:
        return None
    hour = min(23, hour); minute = min(59, minute or 0)
    if bare:
        if "tomorrow" in t:
            hours = {12 if hour == 12 else hour if hour >= 8 else hour + 12}
        else:
            hours = {hour % 12, hour % 12 + 12}
        cands = []
        for hh in hours:
            c = datetime.datetime.combine(day, datetime.time(hh, minute))
            if c <= now:
                c += datetime.timedelta(days=1)
            cands.append(c)
        return min(cands).timestamp()
    target = datetime.datetime.combine(day, datetime.time(hour, minute))
    if target <= now:
        target += datetime.timedelta(days=1)
    return target.timestamp()


def _clean_message(text: str) -> str:
    t = _dot_times((text or "").strip())
    t = re.sub(r"(?i)^remind me\s+", "", t)
    t = re.sub(r"(?i)\b(in\s+\d+(?:\.\d+)?\s*(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s))\b", "", t)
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
    return f"I'll remind you again in {int(minutes)} minutes, sir."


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
        items = _load()
        if not items:
            return "You've no reminders to cancel, sir."
        q = re.sub(r"[^a-z0-9 ]", "", (message or when).lower())
        if not q or q in ("all", "everything"):
            _save([])
            return "All reminders cleared, sir."
        keep, gone = [], None
        for i in items:
            if gone is None and q and q in i.get("message", "").lower():
                gone = i
            else:
                keep.append(i)
        if gone:
            _save(keep)
            return f"Cancelled the reminder to {gone.get('message')}, sir."
        return "I couldn't find that one, sir."

    ts = parse_when(when) or parse_when(raw)
    if not ts:
        return "When should I remind you, sir? A time like '8pm' or 'in 2 hours'."
    msg = _clean_message(message or raw)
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
