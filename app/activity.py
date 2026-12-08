"""What you did today (and on earlier days): which apps you used and for how long, what you were doing in
them, songs you played, games, plus the searches/pages from your browser history and the notifications
you got — so Jarvis can answer "what have I been doing today?", "how long was I on Discord?", "what was
that song earlier?", "what was I doing around 3?".

Built from the awareness snapshot every 5 s (no extra Windows calls). Time only counts while you're at the
PC (any key/mouse input in the last 5 minutes — or a game/video running). Kept 30 days in
config/activity/. Nothing leaves the PC except the answer to your question.

Also: recent_files — the files you opened lately (from Windows' own Recent list).
"""
import ctypes
import datetime
import json
import os
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
DIR = BASE / "config" / "activity"
TICK = 5
IDLE_AFTER = 300
KEEP_DAYS = 30
_lock = threading.Lock()
_day: dict = {}
_started = False


def _today() -> str:
    return datetime.date.today().isoformat()


def _path(day: str) -> Path:
    return DIR / f"{day}.json"


def _load(day: str) -> dict:
    try:
        return json.loads(_path(day).read_text(encoding="utf-8"))
    except Exception:
        return {"day": day, "apps": {}, "sessions": [], "songs": [], "games": {}, "away": 0}


def _save():
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        with _lock:
            data = json.dumps(_day, ensure_ascii=False)
            day = _day.get("day")
        tmp = _path(day).with_suffix(".tmp")
        tmp.write_text(data, encoding="utf-8")
        tmp.replace(_path(day))
    except Exception as e:
        print(f"[Activity] couldn't save: {e}")


def _idle_seconds() -> float:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(li)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return max(0.0, (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0)


def _clean_title(app: str, title: str) -> str:
    t = re.sub(r"\s+[-—|]\s+(Opera|Google Chrome|Microsoft Edge|Mozilla Firefox|Brave|Discord|Visual Studio Code)\s*$",
               "", title or "").strip()
    t = re.sub(r"^\(\d+\)\s*", "", t)                      # "(3) YouTube" unread counters
    return t[:120] if t.lower() != (app or "").lower() else ""


# ── tracking controls (Nov 14): pause it, never track an app, forget the last few minutes ─────────────────
CONTROLS = BASE / "config" / "tracking.json"


def _controls() -> dict:
    try:
        return json.loads(CONTROLS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _set_controls(d: dict):
    CONTROLS.parent.mkdir(exist_ok=True)
    CONTROLS.write_text(json.dumps(d, indent=1), encoding="utf-8")


def paused() -> bool:
    return time.time() < float(_controls().get("paused_until") or 0)


def _never(app: str) -> bool:
    a = (app or "").lower()
    return bool(a) and any(n and n in a for n in _controls().get("never", []))


def pause(minutes: float = 60) -> str:
    d = _controls()
    d["paused_until"] = time.time() + max(1, float(minutes or 60)) * 60
    _set_controls(d)
    until = datetime.datetime.fromtimestamp(d["paused_until"])
    return f"Tracking paused until {until:%I:%M %p}".replace(" 0", " ") + ". Nothing you do is noted till then."


def resume() -> str:
    d = _controls()
    d.pop("paused_until", None)
    _set_controls(d)
    return "Tracking's back on."


def never_track(app: str, on: bool = True) -> str:
    a = re.sub(r"\s+", " ", (app or "").strip().lower())
    if not a:
        return "Which app?"
    d = _controls()
    lst = [x for x in d.get("never", []) if x != a]
    if on:
        lst.append(a)
    d["never"] = lst
    _set_controls(d)
    if on:
        forget_app(a)
        return f"I won't track {app} any more, and I've wiped what I had on it."
    return f"{app.capitalize()} gets tracked again."


def forget_app(app: str):
    a = app.lower()
    with _lock:
        for f in DIR.glob("*.json"):
            d = _day if _day.get("day") == f.stem else _load(f.stem)
            d["apps"] = {k: v for k, v in d.get("apps", {}).items() if a not in k.lower()}
            d["sessions"] = [x for x in d.get("sessions", []) if a not in str(x[2]).lower()]
            if d is not _day:
                f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    _save()


def forget_recent(minutes: float = 10) -> str:
    cut = time.time() - max(1, float(minutes or 10)) * 60
    days = {datetime.date.today().isoformat(), datetime.date.fromtimestamp(cut).isoformat()}
    with _lock:
        for day in days:
            d = _day if _day.get("day") == day else _load(day)
            keep = []
            for x in d.get("sessions", []):
                if x[1] < cut:
                    keep.append(x)
                    continue
                gone = x[1] - max(x[0], cut)
                d["apps"][x[2]] = max(0, d.get("apps", {}).get(x[2], 0) - gone)
                if x[0] < cut:                               # (started before: keep the earlier part)
                    keep.append([x[0], cut, x[2], x[3][:1]])
            d["sessions"] = keep
            d["songs"] = [x for x in d.get("songs", []) if x[0] < cut]
            if d is not _day and _path(day).exists():
                _path(day).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    _save()
    return f"Forgotten: everything I noted in the last {int(minutes)} minutes."


def status() -> str:
    d = _controls()
    bits = []
    if paused():
        until = datetime.datetime.fromtimestamp(d["paused_until"])
        bits.append(f"paused until {until:%I:%M %p}".replace(" 0", " "))
    else:
        bits.append("on")
    if d.get("never"):
        bits.append("never tracking: " + ", ".join(d["never"]))
    return "Activity tracking is " + "; ".join(bits) + f". I keep {KEEP_DAYS} days, only on this PC."


def tracking(action: str = "status", minutes: float = 0, app: str = "", **_) -> str:
    a = (action or "status").lower()
    if a == "pause":
        return pause(minutes or 60)
    if a in ("resume", "on"):
        return resume()
    if a in ("never", "exclude", "block"):
        return never_track(app, True)
    if a in ("allow", "include", "unblock"):
        return never_track(app, False)
    if a in ("forget", "delete"):
        return forget_recent(minutes or 10)
    return status()


_read_for = [""]


def _morning_after(now: float):
    """Dec 2: the first time he's at the PC on a new day (a day ends at 5 am, so a late night stays on its day),
    the days that just finished are new evidence: understanding.py reads them. Not a timer: no PC, no reading."""
    key = datetime.date.fromtimestamp(now - 5 * 3600).isoformat()
    if _read_for[0] == key:
        return
    _read_for[0] = key

    def go():
        try:
            import understanding
            understanding.from_diary()
        except Exception as e:
            print(f"[Activity] understanding: {e}")
    threading.Thread(target=go, daemon=True, name="understanding-diary").start()


def _tick():
    global _day
    import awareness
    s = awareness.snapshot()
    if not s.get("at"):
        return
    if paused():                                            # "stop tracking for an hour"
        return
    now = time.time()
    with _lock:
        if _day.get("day") != _today():
            _day = _load(_today())
        title, proc = s["focused"]
        app = awareness._app_label(proc, title) if proc else ""
        busy = bool(s.get("game")) or bool(re.search(r"youtube|netflix|twitch|prime video|disney", title or "", re.I))
        if _idle_seconds() > IDLE_AFTER and not busy:
            _day["away"] = _day.get("away", 0) + TICK
            app = ""
        else:
            _morning_after(now)
        if app and _never(app):                             # "never track Discord"
            app = ""
        if app:
            _day["apps"][app] = _day["apps"].get(app, 0) + TICK
            what = _clean_title(app, title)
            ses = _day["sessions"]
            if ses and ses[-1][2] == app and now - ses[-1][1] < TICK * 3:
                ses[-1][1] = now
                if what and what not in ses[-1][3] and len(ses[-1][3]) < 6:
                    ses[-1][3].append(what)
            else:
                ses.append([now, now, app, [what] if what else []])
                del ses[:-600]
        if s.get("game"):
            _day["games"][s["game"]] = _day["games"].get(s["game"], 0) + TICK
        song = s.get("playing") or ""
        if song and (not _day["songs"] or _day["songs"][-1][1] != song):
            _day["songs"].append([now, song])
            del _day["songs"][:-300]


def _loop():
    n = 0
    while True:
        try:
            _tick()
            n += 1
            if n % 12 == 0:                                 # save every minute
                _save()
            if n % 720 == 1:                                # tidy up old days now and then
                cutoff = (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).isoformat()
                for f in DIR.glob("*.json"):
                    if f.stem < cutoff:
                        f.unlink(missing_ok=True)
        except Exception as e:
            print(f"[Activity] ⚠️ {e}")
        time.sleep(TICK)


def start():
    global _started, _day
    if not _started:
        _started = True
        _day = _load(_today())
        threading.Thread(target=_loop, daemon=True, name="activity").start()


# ── reading it back ───────────────────────────────────────────────────────────
def _dur(sec: float) -> str:
    m = int(sec // 60)
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def _clock(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts).strftime("%I:%M %p").lstrip("0")


def _resolve_day(day: str) -> str:
    d = (day or "today").strip().lower()
    today = datetime.date.today()
    if d in ("", "today", "now"):
        return today.isoformat()
    if d == "yesterday":
        return (today - datetime.timedelta(days=1)).isoformat()
    m = re.match(r"(\d+)\s*days?\s*ago", d)
    if m:
        return (today - datetime.timedelta(days=int(m.group(1)))).isoformat()
    for i in range(1, 8):                                   # "monday", "last friday"
        cand = today - datetime.timedelta(days=i)
        if cand.strftime("%A").lower() in d:
            return cand.isoformat()
    return d


def context_line() -> str:
    """Short 'today so far' for every request."""
    with _lock:
        apps = sorted(_day.get("apps", {}).items(), key=lambda kv: -kv[1])[:5]
    if not apps:
        return ""
    # Nov 23: he read this as what's open now ("<app>'s been running, you've been in <game> for a couple of hours"
    # when both had been closed for hours): it's time totals for the day, so it says so
    return ("[Today so far on the PC: total time each app was in front today, NOT what's open now (that's the "
            "'Right now' line)] " + ", ".join(f"{a} {_dur(s)}" for a, s in apps if s >= 60) + "\n")


def my_activity(day: str = "today", what: str = "summary", around: str = "", **_) -> str:
    key = _resolve_day(day)
    with _lock:
        d = json.loads(json.dumps(_day)) if _day.get("day") == key else None
    if d is None:
        if not _path(key).exists():
            return f"I don't have activity for {key} (I only started keeping track on {min((f.stem for f in DIR.glob('*.json')), default='today')})."
        d = _load(key)
    what = (what or "summary").lower()
    out = []
    apps = sorted(d["apps"].items(), key=lambda kv: -kv[1])
    if what in ("summary", "apps", "time"):
        total = sum(s for _, s in apps)
        out.append(f"Time at the PC on {key}: {_dur(total)}" + (f" (away {_dur(d.get('away', 0))})" if d.get("away", 0) >= 60 else ""))
        out.append("Apps: " + ", ".join(f"{a} {_dur(s)}" for a, s in apps[:12] if s >= 60))
        if d.get("games"):
            out.append("Games: " + ", ".join(f"{g} {_dur(s)}" for g, s in d["games"].items()))
    if what in ("summary", "timeline") or around:
        ses = [s for s in d["sessions"] if s[1] - s[0] >= (20 if what == "timeline" or around else 120)]
        if around:
            m = re.search(r"(\d{1,2})(?::(\d\d))?\s*(am|pm)?", around.lower())
            if m:
                h = int(m.group(1)) % 12 + (12 if (m.group(3) == "pm" or (not m.group(3) and int(m.group(1)) < 8)) else 0)
                base = datetime.datetime.fromisoformat(key).replace(hour=h, minute=int(m.group(2) or 0)).timestamp()
                ses = [s for s in d["sessions"] if s[1] >= base - 1800 and s[0] <= base + 1800]
        lines = [f"{_clock(a)}–{_clock(b)} {app}" + (f": {'; '.join(w[:3])}" if w else "") for a, b, app, w in ses[-40:]]
        if lines:
            out.append("Timeline:\n" + "\n".join(lines))
    if what in ("summary", "songs", "music"):
        songs = d.get("songs", [])
        if songs:
            show = songs[-25:] if what != "summary" else songs[-8:]
            out.append("Songs played: " + "; ".join(f"{_clock(t)} {s}" for t, s in show))
    if what in ("summary", "searches", "browsing"):
        try:
            from actions import browser_history as bh
            start = datetime.datetime.fromisoformat(key).timestamp()
            ago = max(1, (time.time() - start) / 86400 + 0.01)
            se = [r for r in bh.searches(ago, "", 200) if start <= r[0] < start + 86400]
            if se:
                out.append("Searched: " + "; ".join(f"{_clock(t)} {site}: {q}" for t, site, q in se[:20]))
        except Exception:
            pass
    return "\n".join(out) or f"Nothing recorded for {key}."


def recent_files(query: str = "", limit: int = 20, **_) -> str:
    """Files you opened lately (Windows' Recent list)."""
    rec = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Recent"
    if not rec.exists():
        return "Couldn't find Windows' recent files list."
    items = []
    for f in rec.glob("*.lnk"):
        name = f.stem
        if query and query.lower() not in name.lower():
            continue
        try:
            items.append((f.stat().st_mtime, name))
        except OSError:
            pass
    items.sort(reverse=True)
    if not items:
        return "No recent files" + (f" matching '{query}'." if query else ".")
    return "Recently opened (newest first): " + "; ".join(
        f"{name} ({datetime.datetime.fromtimestamp(t).strftime('%b %d %I:%M %p').replace(' 0', ' ')})"
        for t, name in items[:int(limit or 20)])


TOOLS = {"my_activity": my_activity, "recent_files": recent_files}
DECLARATIONS = [
    {"name": "my_activity",
     "description": ("What the user did on the PC on a day: time per app, a timeline of what they were doing "
                     "(window titles), games, songs played, and what they searched. Use for 'what have I been doing "
                     "today', 'how long was I on X', 'what was I doing around 3', 'what was that song earlier', "
                     "'what did I do yesterday'."),
     "parameters": {"type": "object", "properties": {
         "day": {"type": "string", "description": "today (default) | yesterday | 3 days ago | monday | 2026-10-24"},
         "what": {"type": "string", "description": "summary (default) | apps | timeline | songs | searches"},
         "around": {"type": "string", "description": "a time like '3pm' to see what they were doing then"}},
         "required": []}},
    {"name": "recent_files",
     "description": "Files the user opened recently (Windows' Recent list), newest first. Optional name filter.",
     "parameters": {"type": "object", "properties": {
         "query": {"type": "string", "description": "only names containing this"},
         "limit": {"type": "number"}}, "required": []}},
]


def how_ive_changed(**_) -> str:
    import understanding
    return understanding.how_ive_changed()


TOOLS["how_ive_changed"] = how_ive_changed
DECLARATIONS += [{
    "name": "how_ive_changed",
    "description": ("How the user has been CHANGING lately, from their music, YouTube and time on the PC: what's new, "
                    "back again, fading, quiet for a while, and whether they've been up later than before, each with "
                    "dates. Use for 'what have I been into lately', 'how have I changed', 'what did I stop listening "
                    "to', 'have I been staying up later'. Quiet does NOT mean they stopped liking it."),
    "parameters": {"type": "object", "properties": {}, "required": []},
}]


TOOLS["tracking"] = tracking
DECLARATIONS += [{
    "name": "tracking",
    "description": ("Their control over your activity tracking (the 30-day log of apps, songs and games on this PC): "
                    "action 'pause' (minutes, default 60) = 'stop tracking me for an hour'; 'resume'; 'never' (app) = "
                    "'never track Discord' (also wipes what's kept on it); 'allow' (app) = track it again; 'forget' "
                    "(minutes) = 'forget the last 10 minutes'; 'status' = what's on/off."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "pause | resume | never | allow | forget | status"},
        "minutes": {"type": "number"}, "app": {"type": "string"}}, "required": ["action"]},
}]
