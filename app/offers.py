import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "muted.json"
_lock = threading.Lock()
RECENT: list = []

EXEMPT = {"timers", "reminders", "scheduled", "pc_files", "direct_control", "quick_commands",
          "voice_io", "main", "update", "phone_link", "system_lock", "session_guard", "tasks", "verify"}

LABELS = {
    "routines": "offering your usual apps",
    "watchdog:cpu": "warnings when an app hogs your PC during a game",
    "watchdog:disk": "drive-space warnings",
    "watchdog:download": "download-finished alerts",
    "watchdog": "PC warnings",
    "homework": "homework reminders",
    "gaming:shop": "Fortnite shop alerts",
    "gaming:bedtime": "bedtime warnings",
    "gaming:squad": "asking to tell the squad you're on",
    "gaming": "Fortnite heads-ups",
    "birthdays": "birthday reminders",
    "weather_watch": "weather alerts",
    "getknow": "the daily get-to-know-you question",
    "assistant": "welcome-back and graphics-card remarks",
    "briefing": "the nightly briefing",
    "immersive:feed": "offering to pick a video when you're scrolling",
    "immersive:game": "remarks when a game starts",
    "immersive": "game and scrolling remarks",
    "daily:video": "new-video offers",
    "daily:installed": "new-app announcements",
    "browser:sitetime": "time-on-a-site nudges",
    "browser:watch": "watched-page alerts",
    "browser_bridge": "browser heads-ups",
    "gcal": "calendar reminders",
    "steam_sales": "Steam sale alerts",
    "learned_routine": "offering to save routines",
}
_WORDS = {
    "learned_routine": r"save (?:it |that |them )?as a routine|make (?:it |that |them )?(?:a routine|one command)",
    "weather_watch": r"weather|rain|cold",
    "birthdays": r"birthday",
    "homework": r"homework|assignment|study mode|due",
    "gaming:shop": r"shop|item shop|skins?",
    "gaming:bedtime": r"bed ?time|kick me off|stop playing",
    "gaming:squad": r"squad|tell the squad",
    "routines": r"like usual|usual apps|routine",
    "watchdog:cpu": r"cpu|hogging|processor|close it",
    "watchdog:disk": r"drive|disk|space|storage",
    "getknow": r"get to know|quick question|questions? about me",
    "assistant": r"welcome back|graphics card|gpu",
    "briefing": r"briefing",
    "immersive:feed": r"scrolling|suggest (?:a|something to) watch|pick (?:a|something)",
    "immersive:game": r"game remarks?|when (?:a|my) game starts",
    "daily:video": r"new videos?|uploads?",
    "daily:installed": r"installed|new apps?",
    "browser:sitetime": r"time on|hours? on|minutes on|how long i'?ve been",
    "gcal": r"calendar|events?",
    "steam_sales": r"steam sales?|wishlist|on sale",
}


def _load() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    STORE.parent.mkdir(exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(STORE)


def label(key: str) -> str:
    if key.startswith("routines:"):
        return f"offering your usual apps when {key.split(':', 1)[1]} opens"
    return LABELS.get(key) or LABELS.get(key.split(":")[0]) or key.replace("_", " ")


def say(notice, text: str, key: str, **kw):
    try:
        return notice(text, key=key, **kw)
    except TypeError:
        if is_muted(key):
            return None
        return notice(text, **kw) if kw else notice(text)


def is_muted(key: str) -> bool:
    if not key or key.split(":")[0] in EXEMPT:
        return False
    d = _load()
    return key in d or key.split(":")[0] in d


def heard(key: str, text: str):
    RECENT.append({"key": key or "main", "text": text, "at": time.time()})
    del RECENT[:-20]


def last(within: float = 900):
    for r in reversed(RECENT):
        if time.time() - r["at"] > within:
            return None
        if r["key"].split(":")[0] not in EXEMPT:
            return r
    return None


def mute(key: str, said: str = "") -> str:
    if not key:
        return "Nothing to switch off."
    if key.split(":")[0] in EXEMPT:
        return ("That was something you asked for yourself, so there's nothing to switch off; cancel that "
                "timer or reminder instead.")
    with _lock:
        d = _load()
        d[key] = {"label": label(key), "at": time.strftime("%Y-%m-%d %H:%M"), "said": said[:160]}
        _save(d)
    print(f"[Offers] 🔇 muted {key!r}")
    try:
        import self_aware
        self_aware.record(f"stopped {label(key)} for good (you told me to)")
    except Exception:
        pass
    return f"Very good. No more {label(key)}."


def unmute(key: str) -> str:
    with _lock:
        d = _load()
        gone = [k for k in list(d) if k == key or k.split(":")[0] == key or key.split(":")[0] == k]
        for k in gone:
            d.pop(k, None)
        _save(d)
    return f"Very well, {label(key)} are back on." if gone else f"{label(key).capitalize()} weren't switched off."


def listing() -> str:
    d = _load()
    if not d:
        return "You haven't told me to stop anything."
    return "Switched off at your request: " + "; ".join(v.get("label") or k for k, v in d.items()) + "."


def find(what: str) -> str:
    w = (what or "").lower().strip()
    if not w or re.fullmatch(r"(?:that|this|it|the last (?:one|thing)|what you just (?:said|asked))", w):
        r = last()
        return r["key"] if r else ""
    for r in reversed(RECENT):
        if r["key"].split(":")[0] in EXEMPT:
            continue
        words = [x for x in re.findall(r"[a-z0-9]+", w) if len(x) > 3]
        if words and any(x in r["text"].lower() for x in words):
            return r["key"]
    for key, rx in _WORDS.items():
        if re.search(rx, w):
            return key
    for k, v in _load().items():
        if any(x in (v.get("label") or "").lower() for x in re.findall(r"[a-z]{4,}", w)):
            return k
    return ""


def stop_asking(action: str = "stop", what: str = "", **_) -> str:
    a = (action or "stop").lower()
    if a in ("list", "status"):
        return listing()
    key = find(what)
    if a in ("allow", "unmute", "resume", "start", "again"):
        return unmute(key) if key else "I couldn't tell which one to switch back on. " + listing()
    if not key:
        kinds = ", ".join(sorted({LABELS[k] for k in LABELS if ":" in k or k in _WORDS}))
        return ("NOTHING SWITCHED OFF: I couldn't match that to anything I say on my own. Things that can be "
                f"switched off: {kinds}. If they meant something else (how you talk, a setting), change that with "
                "the matching tool or a memory rule, and if there's no way to turn it off, say so plainly — never "
                "claim it's stopped.")
    return mute(key, what)


TOOLS = {"stop_asking": stop_asking}
DECLARATIONS = [{
    "name": "stop_asking",
    "description": ("Really stop something you say or offer ON YOUR OWN (in code, permanently, not just a memory "
                    "line): 'don't ask me that again', 'stop telling me about the weather', 'stop offering my usual "
                    "apps', 'no more bedtime warnings'. action 'stop' (what = 'that' for the last thing you said on "
                    "your own, or what it's about); 'allow' = switch it back on ('you can ask about birthdays "
                    "again'); 'list' = what's been switched off. Use THIS whenever they tell you to stop asking/"
                    "telling/offering something — saying 'understood' without it means you'll do it again."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "stop | allow | list"},
        "what": {"type": "string", "description": "'that' (the last thing you said on your own) or what it's about"}},
        "required": ["action"]},
}]
