import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "welcome.json"
OPENER = "Welcome home, sir."
DEADLINE = 0.5
_MARKS = (10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000)


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(STATE)


def _said(key: str) -> bool:
    return key in (_load().get("said") or {})


def _mark(key: str):
    d = _load()
    old = (datetime.date.today() - datetime.timedelta(days=60)).isoformat()
    d["said"] = {k: v for k, v in (d.get("said") or {}).items() if v >= old}
    d["said"][key] = datetime.date.today().isoformat()
    _save(d)


def _grade():
    import grades
    line = grades.peek()
    return line and {"say": f"And congratulations on {line}.", "done": grades.cheer, "fact": ""}


def _downloads():
    f = BASE / "tools" / "reports_app" / "state.json"
    if not f.exists():
        return None
    n = int((json.loads(f.read_text(encoding="utf-8")).get("downloads") or {}).get("setup") or 0)
    top = max((m for m in _MARKS if m <= n), default=0)
    d = _load()
    if "downloads" not in d:
        d["downloads"] = top
        _save(d)
        return None
    if top <= d["downloads"]:
        return None

    def done():
        s = _load()
        s["downloads"] = top
        _save(s)
    return {"say": f"And congratulations. Jarvis just passed {top:,} downloads.", "done": done,
            "fact": f"Jarvis passed {top} downloads"}


def _messages():
    import briefing
    import notifications
    items = [i for i in notifications.recent(4 * 60, 150)
             if i.get("app") in ("Discord", "WhatsApp", "Telegram", "Messenger", "Phone Link")]
    since = float(_load().get("messages_at") or 0)
    items = [i for i in items if i["t"] > since]
    if not items:
        return None
    vip, who = briefing._important_people(), []
    for i in items:
        name = re.sub(r"\s*\(.*?\)\s*$", "", i.get("title") or "").strip()
        if name and name not in who and (name.lower() in vip or any(v in name.lower().split() for v in vip)):
            who.append(name)
    if not who:
        return None
    last = max(i["t"] for i in items)
    names = who[0] if len(who) == 1 else f"{who[0]} and {who[1]}" if len(who) == 2 else \
        f"{who[0]}, {who[1]} and {'someone else' if len(who) == 3 else 'a few others'}"

    def done():
        s = _load()
        s["messages_at"] = last
        _save(s)
    return {"say": f"{names} messaged you while you were out.", "done": done, "fact": f"{names} messaged them"}


def _homework():
    import homework
    now = datetime.datetime.now()
    if now.hour < 12:
        return None
    tomorrow = (now.date() + datetime.timedelta(days=1)).isoformat()
    due = [i for i in homework.due_soon(1) if i["due"] == tomorrow]
    if due:
        key = "due:" + tomorrow + ":" + str(len(due))
        if _said(key):
            return None
        say = (f"{homework._label(due[0])} is due tomorrow, whenever you're ready." if len(due) == 1
               else f"{homework._count_word(len(due))} things are due tomorrow, whenever you're ready.")
        return {"say": say, "done": lambda: _mark(key), "fact": "due tomorrow: "
                + "; ".join(homework._label(i) for i in due[:5])}
    did = [x for x in homework._load().get("done_log") or [] if x.get("at") == now.date().isoformat()]
    key = "clear:" + now.date().isoformat()
    if did and now.hour >= 15 and not _said(key):
        return {"say": f"With {did[-1]['title']} done, nothing's due tomorrow. The evening is yours.",
                "done": lambda: _mark(key), "fact": "nothing is due tomorrow"}
    return None


def _game():
    from actions import game_updater as g
    steam = g.steam_folder()
    if not steam:
        return None
    fresh = [x for x in g.steam_games(steam) if x["updated"] and time.time() - x["updated"] < 86400]
    if not fresh:
        return None
    played = set()
    for n in range(14):
        f = BASE / "config" / "activity" / f"{datetime.date.today() - datetime.timedelta(days=n)}.json"
        try:
            played |= {re.sub(r"[^a-z0-9]", "", a.lower()) for a, s in
                       (json.loads(f.read_text(encoding="utf-8")).get("apps") or {}).items() if s >= 600}
        except Exception:
            pass
    for x in sorted(fresh, key=lambda x: -x["updated"]):
        key = f"game:{x['id']}:{x['updated']}"
        if re.sub(r"[^a-z0-9]", "", x["name"].lower()) in played and not _said(key):
            return {"say": f"{x['name']} updated while you were out.", "done": lambda: _mark(key),
                    "fact": f"{x['name']} updated"}
    return None


SOURCES = [("grade", _grade), ("downloads", _downloads), ("homework", _homework), ("messages", _messages),
           ("game", _game)]


def pick() -> dict | None:
    got: dict = {}

    def look(name, fn):
        try:
            got[name] = fn() or None
        except Exception as e:
            print(f"[Welcome] {name}: {type(e).__name__}: {e}")
            got[name] = None
    ts = [threading.Thread(target=look, args=s, daemon=True, name=f"welcome-{s[0]}") for s in SOURCES]
    for t in ts:
        t.start()
    end = time.perf_counter() + DEADLINE
    for t in ts:
        t.join(timeout=max(0.0, end - time.perf_counter()))
    for name, _ in SOURCES:
        if got.get(name):
            return dict(got[name], kind=name)
    return None
