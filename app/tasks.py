"""TASKS THAT KEEP GOING (Nov 14): "when my download finishes, open Fortnite and tell the squad I'm on".

A task = WHEN something happens, THEN do one or more things (each said exactly the way you'd say it to him). It's
saved in config/tasks.json, so it survives restarts; it's checked every 10 seconds in the background; and when it
fires, the steps run one after another exactly as if you'd just typed them (same tools, same ask-first rules —
nothing extra is allowed). If he's interrupted or restarted halfway, the steps not done yet run when he's back.

What it can wait for (kind / target):
  download_done   a download in your Downloads folder or Steam finishes   (target: part of its name, optional)
  app_opens       an app opens            app_closes   an app closes     (target: the app)
  game_ends       the game you're playing closes (target optional)
  back_at_pc      you come back to the PC after being away 5+ minutes
  time            a clock time today/tomorrow (target "17:30")  — plain "at 5 do X" is the scheduler's job
  idle            you've been away N minutes (target: minutes, default 10)
"what tasks are waiting?" lists them; "cancel the Fortnite task" / "cancel all tasks" removes them.
Tasks expire after 24 hours unless they say otherwise (keep_hours).
"""
import datetime
import json
import re
import threading
import time
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "tasks.json"
KINDS = ("download_done", "app_opens", "app_closes", "game_ends", "back_at_pc", "time", "idle")
RUN = [None]               # set by main: run(command) as if typed
SAY = [None]               # set by main: notice(text)
GUARD = [None]             # set by main: guard(command) -> refusal text or None (no PC power from the phone, etc.)
_lock = threading.Lock()
_state = {"open": None, "game": "", "downloading": set(), "away_since": None, "seen_away": False}


def _load() -> list:
    try:
        return json.loads(STORE.read_text(encoding="utf-8")).get("tasks", [])
    except Exception:
        return []


def _save(ts: list):
    STORE.parent.mkdir(exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"tasks": ts}, indent=1), encoding="utf-8")
    tmp.replace(STORE)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _describe(t: dict) -> str:
    k, tg = t["kind"], t.get("target") or ""
    when = {"download_done": f"when {'the ' + tg + ' ' if tg else 'your '}download finishes",
            "app_opens": f"when {tg} opens", "app_closes": f"when {tg} closes",
            "game_ends": f"when {tg or 'your game'} closes", "back_at_pc": "when you're back at the PC",
            "time": f"at {tg}", "idle": f"after you've been away {tg or 10} minutes"}.get(k, k)
    left = t["then"][t.get("done", 0):]
    return f"{when}: " + ", then ".join(left)


def add(kind: str, then, target: str = "", goal: str = "", keep_hours: float = 24) -> str:
    kind = (kind or "").lower().strip()
    if kind not in KINDS:
        return f"NOT SAVED: I can wait for {', '.join(KINDS)}. Pick the closest or say it can't be done."
    steps = [s.strip() for s in ([then] if isinstance(then, str) else (then or [])) if s and s.strip()]
    if not steps:
        return "NOT SAVED: what should I do when it happens?"
    for s in steps:
        if GUARD[0]:
            refusal = GUARD[0](s)
            if refusal:
                return refusal
    if kind == "time" and not re.fullmatch(r"\d{1,2}:\d{2}", target or ""):
        return "NOT SAVED: time needs target like '17:30'."
    t = {"id": uuid.uuid4().hex[:8], "kind": kind, "target": (target or "").strip(), "then": steps, "done": 0,
         "goal": goal or "", "made": time.time(), "until": time.time() + max(0.5, float(keep_hours or 24)) * 3600,
         "status": "waiting"}
    if kind == "time":
        h, m = map(int, target.split(":"))
        at = datetime.datetime.now().replace(hour=h % 24, minute=m, second=0, microsecond=0)
        if at <= datetime.datetime.now():
            at += datetime.timedelta(days=1)
        t["at"] = at.timestamp()
        t["until"] = max(t["until"], t["at"] + 3600)
    with _lock:
        ts = _load()
        ts.append(t)
        _save(ts)
    print(f"[Tasks] 📌 {_describe(t)}")
    return f"I'll do that {_describe(t)}."


def listing() -> str:
    ts = [t for t in _load() if t.get("status") in ("waiting", "running")]
    if not ts:
        return "No tasks waiting."
    return "Waiting: " + "; ".join(_describe(t) for t in ts) + "."


def cancel(which: str = "") -> str:
    w = (which or "").lower()
    with _lock:
        ts = _load()
        live = [t for t in ts if t.get("status") in ("waiting", "running")]
        if re.search(r"\ball\b|every", w) or (re.search(r"\btasks\b", w) and not re.search(
                r"\b(?!(?:the|my|cancel|tasks|waiting|please|jarvis)\b)[a-z0-9]{3,}\b", w)):   # ("cancel my tasks" = all)
            gone = live
        else:
            words = [x for x in re.findall(r"[a-z0-9]+", w) if len(x) > 2 and x not in   # (Nov 23: "tasks", "one" and
                 ("the", "task", "tasks", "cancel", "one", "that", "this", "waiting", "please", "jarvis")]   # co. matched nothing)
            gone = [t for t in live if words and any(x in _describe(t).lower() for x in words)] or (live[-1:] if not words else [])
        for t in gone:
            t["status"] = "cancelled"
        _save(ts)
    if not gone:
        return "I couldn't find that task. " + listing()
    return "Cancelled: " + "; ".join(_describe(t) for t in gone) + "."


# ── watching ──────────────────────────────────────────────────────────────────────────────────────────────
def _snapshot() -> dict:
    out = {"open": set(), "game": "", "downloading": set(), "idle": 0.0}
    try:
        import awareness
        s = awareness.snapshot()
        out["open"] = {_norm(a) for a, _ in awareness.open_apps()}
        out["game"] = s.get("game") or ""
        out["downloading"] = {_norm(d.replace(" (downloading)", "")) for d in s.get("downloads", []) if "(downloading)" in d}
    except Exception:
        pass
    try:
        from actions import steam_games as sg
        out["downloading"] |= {_norm(n) for n in (sg.downloading_now() or {}).values()}
    except Exception:
        pass
    try:
        import assistant
        out["idle"] = float(assistant._idle_seconds())
    except Exception:
        pass
    return out


def _hit(t: dict, prev: dict, now: dict) -> bool:
    k, tg = t["kind"], _norm(t.get("target"))
    if k == "time":
        return time.time() >= t.get("at", 0)
    if k == "app_opens":
        return any(tg and tg in a for a in now["open"] - prev["open"])
    if k == "app_closes":
        return any(tg and tg in a for a in prev["open"] - now["open"])
    if k == "game_ends":
        return bool(prev["game"]) and not now["game"] and (not tg or tg in _norm(prev["game"]))
    if k == "download_done":
        finished = prev["downloading"] - now["downloading"]
        return any(not tg or tg in d for d in finished)
    if k == "back_at_pc":
        return prev["idle"] >= 300 and now["idle"] < 30
    if k == "idle":
        return now["idle"] >= float(t.get("target") or 10) * 60
    return False


def _run(t: dict):
    """Do the steps not done yet, one at a time (progress saved after each, so a restart picks up the rest)."""
    try:
        import self_aware
        self_aware.record("ran a waiting task", _describe(t)[:150])
    except Exception:
        pass
    if SAY[0] and t.get("done", 0) == 0:
        try:
            import offers
            offers.say(SAY[0], f"{(t.get('goal') or 'Your task')[:1].upper()}{(t.get('goal') or 'your task')[1:]}: "
                               f"it's happened, so I'm on it.", "tasks")
        except Exception:
            pass
    while True:
        with _lock:
            ts = _load()
            cur = next((x for x in ts if x["id"] == t["id"]), None)
            if not cur or cur.get("status") == "cancelled":
                return
            i = cur.get("done", 0)
            if i >= len(cur["then"]):
                cur["status"] = "done"
                _save(ts)
                print(f"[Tasks] ✅ done: {cur['then']}")
                return
            cur["status"] = "running"
            step = cur["then"][i]
            _save(ts)
        print(f"[Tasks] ▶ step {i + 1}/{len(t['then'])}: {step!r}")
        try:
            if RUN[0]:
                RUN[0](step)                       # (waits until that step has been handled)
        except Exception as e:
            print(f"[Tasks] step failed: {e}")
        with _lock:
            ts = _load()
            cur = next((x for x in ts if x["id"] == t["id"]), None)
            if cur:
                cur["done"] = i + 1
                _save(ts)


def check(prev: dict, now: dict):
    with _lock:
        ts = _load()
        changed = False
        due = []
        for t in ts:
            if t.get("status") == "waiting" and time.time() > t.get("until", 0):
                t["status"] = "expired"
                changed = True
            elif t.get("status") == "running":                # (restarted halfway: carry on)
                due.append(t)
            elif t.get("status") == "waiting" and _hit(t, prev, now):
                t["status"] = "running"
                changed = True
                due.append(t)
        if changed:
            _save([x for x in ts if x.get("status") in ("waiting", "running") or time.time() - x.get("made", 0) < 7 * 86400])
    for t in due:
        _run(t)


_started = [False]


def start():
    if _started[0]:
        return
    _started[0] = True

    def loop():
        time.sleep(15)
        prev = _snapshot()
        while True:
            time.sleep(10)
            try:
                now = _snapshot()
                check(prev, now)
                prev = now
            except Exception as e:
                print(f"[Tasks] ⚠ {e}")
    threading.Thread(target=loop, daemon=True, name="tasks").start()


def task(action: str = "list", kind: str = "", target: str = "", then=None, goal: str = "", which: str = "",
         keep_hours: float = 24, **_) -> str:
    a = (action or "list").lower()
    if a in ("add", "new", "create"):
        return add(kind, then, target, goal, keep_hours)
    if a in ("cancel", "remove", "delete"):
        return cancel(which or target or goal)
    return listing()


TOOLS = {"task": task}
DECLARATIONS = [{
    "name": "task",
    "description": ("A job that waits for something and then does things, and keeps going across restarts: 'when "
                    "my download finishes, open Fortnite and tell the squad I'm on', 'when I close Roblox Studio put "
                    "on my lofi playlist', 'when I'm back at the PC remind me about the dentist'. action 'add': kind = "
                    "download_done | app_opens | app_closes | game_ends | back_at_pc | time (target 'HH:MM') | idle "
                    "(target minutes); target = the app / download name if any; then = list of commands, each "
                    "written exactly as the user would say it to you (they run as if typed, with the usual ask-first "
                    "rules); goal = the whole request in a few words. 'list' = what's waiting; 'cancel' (which = "
                    "words from it, or 'all'). Plain 'at 5pm do X' / 'in 20 minutes do X' is the schedule tool."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "add | list | cancel"},
        "kind": {"type": "string"}, "target": {"type": "string"},
        "then": {"type": "array", "items": {"type": "string"}},
        "goal": {"type": "string"}, "which": {"type": "string"},
        "keep_hours": {"type": "number", "description": "how long to keep waiting (default 24)"}},
        "required": ["action"]},
}]
