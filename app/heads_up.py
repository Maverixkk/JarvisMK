from __future__ import annotations

import datetime
import json
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "heads_up.json"
CHECK = 30
MAX_PER_DAY = 3
LONG_GAME = 3 * 3600
_lock = threading.Lock()
_started = False
_seen = {"game": None, "since": 0.0}


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    except Exception:
        pass


def _said(key: str) -> bool:
    return key in (_load().get("said") or {})


def _count(day: str) -> int:
    return sum(1 for k in (_load().get("said") or {}) if k.endswith(":" + day))


def _mark(key: str):
    with _lock:
        d = _load()
        said = d.setdefault("said", {})
        said[key] = time.time()
        cutoff = time.time() - 14 * 86400
        d["said"] = {k: v for k, v in said.items() if v >= cutoff}
        _save(d)


def _quiet() -> bool:
    try:
        import dnd
        return bool(dnd.quiet())
    except Exception:
        return False


def _game() -> str:
    try:
        import awareness
        return awareness.snapshot().get("game") or ""
    except Exception:
        return ""


def _say_time(now: datetime.datetime) -> str:
    return f"{now.hour % 12 or 12}:{now.minute:02d}"


def _hours_word(h: int) -> str:
    return {3: "Three", 4: "Four", 5: "Five", 6: "Six"}.get(h, str(h))


def check_once(notice, proactive_on, idle_seconds, now: datetime.datetime | None = None,
               game: str | None = None, due: list | None = None, due_week: list | None = None):
    now = now or datetime.datetime.now()
    game = _game() if game is None else game
    prev = _seen["game"]
    if game != prev:
        _seen.update(game=game, since=time.time() if game else 0.0)
    started = bool(game) and prev is not None and game != prev
    if not proactive_on() or _quiet():
        return None
    day = now.date().isoformat()
    if _count(day) >= MAX_PER_DAY:
        return None
    try:
        import homework
        due = homework.due_soon(1) if due is None else due
    except Exception:
        due = due or []
    today_iso = now.date().isoformat()

    key = f"game_due:{day}"
    if started and due and 14 <= now.hour < 23 and not _said(key):
        _mark(key)
        when = "today" if all(i["due"] == today_iso for i in due) else "tomorrow" if \
            all(i["due"] > today_iso for i in due) else "soon"
        if len(due) == 1:
            line = f"{game}? {_name(due[0])} is due {when}, sir."
        else:
            line = f"{game}? {len(due)} things are due {when}, sir."
        try:
            import homework
            if when != "today":
                homework._mark("eve:" + (now.date() + datetime.timedelta(days=1)).isoformat())
        except Exception:
            pass
        notice(line, note="heads-up: a game just started and homework is due soon: "
                          + "; ".join(f"{_name(i)} (due {i['due']})" for i in due[:6]), key="heads_up:game_due")
        return line

    key = f"late:{day}"
    if (now.hour == 0 and now.minute >= 30 or 1 <= now.hour < 4) and now.weekday() < 5 and not _said(key) \
            and idle_seconds() < 120:
        try:
            import homework
            week = homework.due_soon(7) if due_week is None else due_week
        except Exception:
            week = due_week or []
        if week:
            _mark(key)
            line = f"It's {_say_time(now)}, sir. School in the morning."
            notice(line, note="heads-up: it's late on a school night and they're still at the PC",
                   key="heads_up:late")
            return line

    key = f"long_game:{day}"
    if game and _seen["since"] and time.time() - _seen["since"] >= LONG_GAME and not _said(key):
        _mark(key)
        h = int((time.time() - _seen["since"]) // 3600)
        line = f"{_hours_word(h)} hours of {game}, sir."
        notice(line, note=f"heads-up: they've been playing {game} for {h} hours straight", key="heads_up:long_game")
        return line
    return None


def _name(i: dict) -> str:
    t = i.get("title") or "it"
    if i.get("subject") and i["subject"].lower() not in t.lower():
        t = f"{i['subject']}: {t}"
    return t


def start(notice, proactive_on, idle_seconds):
    global _started
    if _started:
        return
    _started = True

    def loop():
        time.sleep(60)
        while True:
            try:
                check_once(notice, proactive_on, idle_seconds)
            except Exception as e:
                print(f"[HeadsUp] ⚠️ {e}")
            time.sleep(CHECK)
    threading.Thread(target=loop, daemon=True, name="heads_up").start()
    print("[HeadsUp] on")
