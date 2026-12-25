import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "scheduled.json"
LATE_OK = 10 * 60
_lock = threading.Lock()

_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
        "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45,
        "fifty": 50, "sixty": 60, "ninety": 90, "half an": 0.5, "half a": 0.5, "a couple of": 2, "a couple": 2,
        "a few": 3}
_N = r"(\d+(?:\.\d+)?|half an?|a couple(?: of)?|a few|an?|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|" \
     r"twenty|thirty|forty five|forty|fifty|sixty|ninety)"
_U = r"(seconds?|secs?|minutes?|mins?|hours?|hrs?|hr)"
_AT = r"(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?|am|pm)?"
_NOT = re.compile(r"\b(?:remind|reminder|timer|alarm|wake me|countdown)\b|^\W*(?:what|what's|whats|when|where|who|why|how|"
                  r"is|are|will|would|does|do|did|can|could|should)\b", re.I)


def _secs(n: str, unit: str) -> float:
    v = float(n) if re.fullmatch(r"\d+(?:\.\d+)?", n) else _NUM.get(n, 0)
    u = unit.lower()
    return v * (3600 if u.startswith("h") else 60 if u.startswith("m") else 1)


def _clock(h: str, m: str | None, ap: str | None, now: datetime.datetime) -> datetime.datetime | None:
    h, m = int(h), int(m or 0)
    if h > 23 or m > 59:
        return None
    ap = (ap or "").replace(".", "").lower()
    cands = []
    if ap:
        if h > 12:
            return None
        cands = [h % 12 + (12 if ap == "pm" else 0)]
    elif h > 12 or h == 0:
        cands = [h]
    else:
        cands = [h % 12, h % 12 + 12]
    best = None
    for hh in cands:
        t = now.replace(hour=hh, minute=m, second=0, microsecond=0)
        if t <= now:
            t += datetime.timedelta(days=1)
        best = t if best is None or t < best else best
    return best


def _tidy(cmd: str) -> str:
    cmd = re.sub(r"^\W*(?:(?:hey |ok |okay )?jarvis\W+)?(?:please |can you |could you |i want you to |go ahead and )*", "",
                 cmd.strip(), flags=re.I)
    cmd = re.sub(r"\W*(?:please|for me)?\W*$", "", cmd, flags=re.I).strip()
    if re.fullmatch(r"restart|reboot|relaunch|reload", cmd, re.I):
        return "restart yourself"
    return cmd


INSTANT = re.compile(r"^(?:restart|reboot|shut|turn|switch|open|close|launch|start|play|pause|stop|resume|lock|sleep|"
                     r"press|click|hit|"
                     r"put|mute|unmute|quit|kill|exit|log off|skip|disconnect|connect|go quiet|enable|disable|"
                     r"(?:talkative|regular|normal|minimal|quiet) mode)\b", re.I)


def split(text: str, now: datetime.datetime | None = None):
    now = now or datetime.datetime.now()
    t = (text or "").strip().rstrip(".!")
    lead = r"(?:(?:hey |ok |okay )?jarvis\W+)?"
    cmd = when = said = None
    m = re.fullmatch(r"(.+?)\s+in\s+" + _N + r"\s*" + _U, t, re.I)
    if m:
        cmd, n, u = m.groups()
    else:
        m = re.fullmatch(lead + r"in\s+" + _N + r"\s*" + _U + r"\W*(.+)", t, re.I)
        if m:
            n, u, cmd = m.groups()
    if m:
        secs = _secs(n.lower(), u)
        if secs <= 0:
            return None
        when = now + datetime.timedelta(seconds=secs)
        said = "in half an hour" if n.lower().startswith("half") else f"in {n.lower()} {u.lower()}"
    else:
        m = re.fullmatch(r"(.+?)\s+at\s+" + _AT + r"(?:\s+(?:today|tonight))?", t, re.I)
        if m:
            cmd, h, mi, ap = m.groups()
        else:
            m = re.fullmatch(lead + r"at\s+" + _AT + r"(?:\s+(?:today|tonight|this evening))?\W*(.+)", t, re.I)
            if not m:
                return None
            h, mi, ap, cmd = m.groups()
        when = _clock(h, mi, ap, now)
        if when is None:
            return None
        said = "at " + _when_text(when.timestamp())
    cmd = _tidy(cmd)
    if len(cmd) < 3 or _NOT.search(cmd):
        return None
    return cmd, when, said


def speakable(cmd: str) -> str:
    swap = {"yourself": "myself", "your": "my", "my": "your", "me": "you", "you": "me", "myself": "yourself"}
    return re.sub(r"\b(yourself|myself|your|my|me|you)\b", lambda m: swap[m.group(1).lower()], cmd, flags=re.I)


def _load() -> list:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(items: list):
    STORE.parent.mkdir(exist_ok=True)
    STORE.write_text(json.dumps(items, indent=1), encoding="utf-8")


def add(command: str, when: datetime.datetime, source: str = "voice") -> dict:
    item = {"id": int(time.time() * 1000) % 10_000_000, "command": command, "at": when.timestamp(),
            "source": source, "added": time.time()}
    with _lock:
        items = _load()
        items.append(item)
        _save(items)
    return item


def _when_text(at: float) -> str:
    d = datetime.datetime.fromtimestamp(at)
    day = "" if d.date() == datetime.date.today() else " tomorrow" if \
        d.date() == datetime.date.today() + datetime.timedelta(days=1) else d.strftime(" %a %b %d")
    return d.strftime("%I:%M %p").lstrip("0") + day


def listing() -> str:
    items = sorted(_load(), key=lambda x: x["at"])
    if not items:
        return "Nothing is scheduled."
    return "Scheduled: " + "; ".join(f"{x['command']} at {_when_text(x['at'])}" for x in items) + "."


def cancel(match: str = "") -> str:
    m = (match or "").lower().strip()
    with _lock:
        items = _load()
        if m in ("", "all", "everything", "them", "it", "that"):
            keep = [] if m in ("all", "everything", "them") or len(items) <= 1 else items[:-1]
        else:
            words = [w for w in re.findall(r"\w+", m) if len(w) > 2] or re.findall(r"\w+", m)
            keep = [x for x in items if not words or not all(w in x["command"].lower() for w in words)]
        gone = [x for x in items if x not in keep]
        _save(keep)
    if not gone:
        return f"Nothing scheduled matches '{match}'." if items else "Nothing is scheduled."
    return "Cancelled: " + "; ".join(f"{x['command']} ({_when_text(x['at'])})" for x in gone) + "."


def take_due(now: float | None = None) -> tuple[list, list]:
    now = now or time.time()
    with _lock:
        items = _load()
        due = [x for x in items if x["at"] <= now]
        if not due:
            return [], []
        _save([x for x in items if x["at"] > now])
    run = [x for x in due if now - x["at"] <= LATE_OK]
    missed = [x for x in due if now - x["at"] > LATE_OK]
    return run, missed


def schedule_command(action: str = "add", command: str = "", minutes: float | None = None, at: str = "",
                     match: str = "", **_) -> str:
    a = (action or "add").lower()
    if a == "list":
        return listing()
    if a in ("cancel", "remove", "delete"):
        return cancel(match or command)
    cmd = _tidy(command or "")
    if len(cmd) < 3:
        return "What should I do, and when?"
    if minutes:
        when = datetime.datetime.now() + datetime.timedelta(minutes=float(minutes))
    elif at:
        mm = re.fullmatch(r"\s*(?:at\s+)?" + _AT + r"(?:\s+(?:today|tonight))?\s*", at, re.I)
        when = _clock(*mm.groups(), datetime.datetime.now()) if mm else None
        if when is None:
            return f"I couldn't read the time '{at}'. Say it like 5:30 pm."
    else:
        return "When should I do it?"
    if _SCHEDULE_GUARD is not None:
        stop = _SCHEDULE_GUARD(cmd)
        if stop:
            return stop
    add(cmd, when, _SOURCE[0])
    return f"Okay, I'll {speakable(cmd)} at {_when_text(when.timestamp())}."


_SCHEDULE_GUARD = None
_SOURCE = ["voice"]

TOOLS = {"schedule_command": schedule_command}
DECLARATIONS = [{
    "name": "schedule_command",
    "description": ("Do one of their commands LATER, exactly as if they said it then: 'restart in 30 minutes', 'in an "
                    "hour turn on quiet mode', 'shut down my PC at 11', 'open Steam at 5pm', 'after this video close "
                    "Chrome in 20 min'. ANY request you could do now works later too, including pressing a button in "
                    "an app ('press Send in the Claude app'), typing something, or sending a message. Whenever they "
                    "give a time or a condition like that ('at 5:31', 'in an hour', 'if I'm not here'), use this: "
                    "never do it now, and never start an agent_task for it. command = the command in their words "
                    "(without the time). Give minutes from now OR at ('5:30 pm'). action 'list' = what's scheduled; "
                    "'cancel' (match = part of it, or 'all'). NOT for reminders or timers (they have their own tools)."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "add | list | cancel"},
        "command": {"type": "string", "description": "add: what to do, in their words"},
        "minutes": {"type": "number", "description": "add: how many minutes from now"},
        "at": {"type": "string", "description": "add: a clock time like '5:30 pm' (instead of minutes)"},
        "match": {"type": "string", "description": "cancel: part of the command, or 'all'"}},
        "required": ["action"]},
}]
