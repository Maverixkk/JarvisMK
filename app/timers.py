import json
import re
import threading
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent / "config" / "timers.json"

_ui = None
_notice = None
_timers = []
_seq = 0
_lock = threading.Lock()

_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
        "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45,
        "forty five": 45, "fifty": 50, "sixty": 60, "half": 0.5, "couple": 2}


def setup(ui, notice):
    global _ui, _notice
    _ui, _notice = ui, notice
    _restore()


def _save_state():
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps([{"label": e["label"], "end": e["end"], "total": e.get("total", 0),
                                      "kind": e.get("kind", "timer"), "id": e.get("id", ""),
                                      "paused_left": e.get("paused_left")} for e in _timers], indent=2),
                         encoding="utf-8")
    except Exception as e:
        print(f"[Timers] couldn't save: {e}")


def _new_id() -> str:
    global _seq
    _seq += 1
    return f"t{int(time.time() * 1000) % 10**9}-{_seq}"


def _ring(entry: dict):
    if not _ui:
        return
    left = entry.get("paused_left")
    d = {"id": entry["id"], "label": entry["label"], "total": entry.get("total") or 0,
         "end": entry["end"], "paused_left": left, "up": False}
    try:
        if hasattr(_ui, "ring_set"):
            _ui.ring_set(d)
            return
        secs = left if left is not None else max(0.0, entry["end"] - time.time())
        try:
            _ui.start_timer(secs, entry["label"], total=entry.get("total") or secs)
        except TypeError:
            _ui.start_timer(secs, entry["label"])
    except Exception as e:
        print(f"[Timers] ring failed: {e}")


def _unring(entry: dict):
    if _ui and hasattr(_ui, "ring_remove"):
        try:
            _ui.ring_remove(entry.get("id", ""))
        except Exception:
            pass


def _arm(entry: dict, secs: float):
    fire = {"sleep": _fire_sleep, "power": _fire_power}.get(entry.get("kind"), _fire)

    def go():
        with _lock:
            if entry not in _timers or entry["timer"] is not me:
                return
            left = entry["end"] - time.time()
            if left > 0.05:
                _arm(entry, left)
                return
        fire(entry)
    me = threading.Timer(min(max(0.0, secs), 20.0), go)
    me.daemon = True
    entry["timer"] = me
    me.start()


def _start(entry: dict, secs: float, fire=None):
    entry.setdefault("id", _new_id())
    entry.setdefault("paused_left", None)
    entry["timer"] = None
    with _lock:
        _timers.append(entry)
        _save_state()
    if entry["paused_left"] is None:
        _arm(entry, secs)
    _ring(entry)


def _restore():
    try:
        saved = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else []
    except Exception:
        saved = []
    with _lock:
        if _timers:
            return
    now = time.time()
    missed = []
    for d in saved:
        entry = {"label": d.get("label", ""), "end": float(d.get("end", 0)), "total": float(d.get("total") or 0),
                 "kind": d.get("kind", "timer"), "timer": None, "id": d.get("id") or _new_id(),
                 "paused_left": d.get("paused_left")}
        if entry["paused_left"] is not None:
            _start(entry, float(entry["paused_left"]))
            continue
        left = entry["end"] - now
        if entry["kind"] == "power" and left <= 0.5:
            continue
        if left > 0.5:
            _start(entry, left)
            print(f"[Timers] ⏱ brought back {entry['label'] or 'a timer'}: {_human(left)} left")
        elif left > -15 * 60:
            missed.append(entry)
    with _lock:
        _save_state()
    for e in missed:
        if e["kind"] == "sleep":
            threading.Thread(target=_fade_and_pause, daemon=True).start()
            continue
        name = f"Your {e['label']} timer" if e["label"] else "Your timer"
        ago = _human(now - e["end"])
        if _notice:
            threading.Timer(4.0, lambda n=name, a=ago: _notice(f"{n} went off {a} ago, sir, while I was restarting.")).start()


def _num(tok: str) -> float | None:
    tok = tok.strip().lower()
    if tok in _NUM:
        return _NUM[tok]
    try:
        return float(tok)
    except ValueError:
        return None


def parse_duration(text: str) -> tuple[float, str]:
    t = " ".join((text or "").lower().split())
    if "timer" not in t and not re.search(r"\bset (?:a |an )?(?:count ?down|alarm)\b", t):
        return 0.0, ""
    for a, b in (("half an hour", "30 minutes"), ("half hour", "30 minutes"), ("quarter of an hour", "15 minutes"),
                 ("quarter hour", "15 minutes"), ("an hour and a half", "90 minutes"),
                 ("hour and a half", "90 minutes"), ("an hour", "60 minutes"), ("a hour", "60 minutes")):
        t = t.replace(a, b)
    total, used = 0.0, []
    for m in re.finditer(r"(\d+)\s*(?:hours?|hrs?|h)\s*(?:and\s+)?(\d+)\b(?!\s*(?:seconds?|secs?|s)\b)\s*(?:minutes?|mins?|m)?\b", t):
        total += int(m.group(1)) * 3600 + int(m.group(2)) * 60
        used.append(m.span())
    def taken(span):
        return any(span[0] < u[1] and u[0] < span[1] for u in used)
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", t):
        if taken(m.span()):
            continue
        n = float(m.group(1)); unit = m.group(2)
        total += n * 3600 if unit[0] == "h" else n * 60 if unit[0] == "m" else n
        used.append(m.span())
    if total <= 0:
        return 0.0, ""
    label = ""
    lm = re.search(r"\b([a-z][a-z ]*?)\s+timer\b", t)
    if lm:
        stop = {"set", "a", "an", "the", "for", "start", "new", "me", "my", "another", "min", "mins", "minute",
                "minutes", "hour", "hours", "hr", "hrs", "sec", "secs", "second", "seconds", "and", "of"}
        words = [w for w in lm.group(1).split() if w not in stop and not w.isdigit()]
        label = " ".join(words).title()
    return total, label


def seconds(duration: str) -> float:
    t = " ".join((duration or "").lower().split())
    try:
        import everyday
        t = everyday._digits(t)
    except Exception:
        pass
    unit = r"(hour|hr|minute|min|second|sec)"
    t = re.sub(r"\b(?:a )?couple(?: of)?\b", "2", t)
    t = re.sub(rf"\b(\d+) and (?:a )?half {unit}s?\b", r"\1.5 \2s", t)
    t = re.sub(rf"\b(\d+|an?) {unit}s? and a half\b",
               lambda m: f"{1 if m.group(1)[0] == 'a' else m.group(1)}.5 {m.group(2)}s", t)
    t = re.sub(rf"(?<!half )(?<!of )\ban? {unit}\b", r"1 \1", t)
    return parse_duration(f"timer for {t}")[0]


def _say(line: str):
    if not _notice:
        return
    try:
        _notice(line, asked=True)
    except TypeError:
        try:
            _notice(line)
        except Exception:
            pass
    except Exception:
        pass


def _fire(entry):
    with _lock:
        if entry not in _timers:
            return
        _timers.remove(entry)
        _save_state()
    name = f"Your {entry['label']} timer" if entry["label"] else "Your timer"
    _say(f"{name}'s up, sir.")


def _fire_power(entry):
    with _lock:
        if entry in _timers:
            _timers.remove(entry)
            _save_state()


def _human(sec: float) -> str:
    sec = int(sec + 0.5)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    parts = []
    if h:
        parts.append(f"{h} hour" + ("s" if h != 1 else ""))
    if m:
        parts.append(f"{m} minute" + ("s" if m != 1 else ""))
    if s and not h:
        parts.append(f"{s} second" + ("s" if s != 1 else ""))
    return " and ".join(parts) or "a moment"


def set_timer(duration: str = "", label: str = "", **_) -> str:
    secs, lab = parse_duration(f"timer for {duration}" if duration and "timer" not in duration.lower() else duration)
    secs = seconds(duration) or secs
    if secs <= 0:
        return "How long should the timer be, sir?"
    label = (label or lab or "").strip()
    label = label[:1].upper() + label[1:] if label else ""
    entry = {"label": label, "end": time.time() + secs, "total": secs, "kind": "timer", "timer": None}
    _start(entry, secs)
    return f"{_human(secs).capitalize()}" + (f" for {label.lower()}" if label else "") + ", starting now, sir."


def power_ring(secs: float, label: str = "Shut down"):
    entry = {"label": label, "end": time.time() + secs, "total": secs, "kind": "power", "timer": None}
    _start(entry, secs)


def drop_power_ring() -> bool:
    with _lock:
        gone = [e for e in _timers if e.get("kind") == "power"]
        for e in gone:
            if e["timer"]:
                e["timer"].cancel()
            _timers.remove(e)
        _save_state()
    for e in gone:
        _unring(e)
    return bool(gone)


def _find(label: str = "") -> tuple[list, str]:
    with _lock:
        live = [e for e in _timers if e.get("kind") == "timer"]
    if not live:
        return [], "You've no timers running, sir."
    q = re.sub(r"\b(the|my|that|timer|one)\b", " ", (label or "").lower()).strip()
    if q:
        hits = [e for e in live if q in (e["label"] or "").lower() or (e["label"] or "").lower() in q and e["label"]]
        if hits:
            return hits[:1], ""
        return [], f"I don't have a {q} timer, sir."
    return live[-1:], ""


def add_time(duration: str = "", label: str = "", **_) -> str:
    secs = seconds(duration)
    if secs <= 0:
        return "How much time should I add, sir?"
    hits, why = _find(label)
    if not hits:
        return why
    e = hits[0]
    with _lock:
        e["total"] = (e.get("total") or 0) + secs
        if e.get("paused_left") is not None:
            e["paused_left"] += secs
        else:
            e["end"] += secs
            if e["timer"]:
                e["timer"].cancel()
            _arm(e, e["end"] - time.time())
        _save_state()
    _ring(e)
    left = e["paused_left"] if e.get("paused_left") is not None else e["end"] - time.time()
    return f"Added {_human(secs)}" + (f" to {e['label'].lower()}" if e["label"] else "") + \
        f", sir. {_human(left).capitalize()} left."


def pause(label: str = "", **_) -> str:
    hits, why = _find(label)
    if not hits:
        return why
    e = hits[0]
    if e.get("paused_left") is not None:
        return "It's already paused, sir."
    with _lock:
        if e["timer"]:
            e["timer"].cancel()
            e["timer"] = None
        e["paused_left"] = max(0.0, e["end"] - time.time())
        _save_state()
    _ring(e)
    return (f"{e['label']} timer" if e["label"] else "Timer") + f" paused with {_human(e['paused_left'])} left, sir."


def resume(label: str = "", **_) -> str:
    hits, why = _find(label)
    if not hits:
        return why
    e = hits[0]
    if e.get("paused_left") is None:
        return "It's still running, sir."
    with _lock:
        left = e["paused_left"]
        e["paused_left"] = None
        e["end"] = time.time() + left
        _arm(e, left)
        _save_state()
    _ring(e)
    return (f"{e['label']} timer" if e["label"] else "Timer") + f" running again, {_human(left)} left, sir."


def cancel_one(label: str = "", **_) -> str:
    hits, why = _find(label)
    if not hits:
        return why
    e = hits[0]
    with _lock:
        if e["timer"]:
            e["timer"].cancel()
        if e in _timers:
            _timers.remove(e)
        _save_state()
    _unring(e)
    return (f"{e['label']} timer" if e["label"] else "Timer") + " cancelled, sir."


def cancel_timers(**_) -> str:
    with _lock:
        mine = [e for e in _timers if e.get("kind") != "power"]
        if not mine:
            return "You've no timers running, sir."
        for e in mine:
            if e["timer"]:
                e["timer"].cancel()
            _timers.remove(e)
        n = len(mine)
        _save_state()
    if _ui:
        try:
            if hasattr(_ui, "ring_remove"):
                for e in mine:
                    _ui.ring_remove(e["id"])
            else:
                _ui.clear_timers()
        except Exception:
            pass
    return "Timer cancelled, sir." if n == 1 else f"Cleared {n} timers, sir."


def timer_status(**_) -> str:
    with _lock:
        live = [(e["label"], e["paused_left"] if e.get("paused_left") is not None else e["end"] - time.time(),
                 e.get("paused_left") is not None) for e in _timers
                if e.get("paused_left") is not None or e["end"] > time.time()]
    if not live:
        return "No timers running, sir."
    return "; ".join((f"{lab}: " if lab else "") + _human(rem) + " left" + (" (paused)" if p else "")
                     for lab, rem, p in live) + ", sir."


def _fade_and_pause():
    try:
        from actions import spotify_control as sp
        client = sp._client()
        dev = sp._device(client)
        cur = (client.current_playback() or {})
        start_vol = ((cur.get("device") or {}).get("volume_percent"))
        if start_vol is None:
            start_vol = 60
        for v in range(int(start_vol), -1, -max(1, int(start_vol) // 8)):
            client.volume(max(0, v), device_id=dev)
            time.sleep(2)
        client.pause_playback(device_id=dev)
        client.volume(int(start_vol), device_id=dev)
    except Exception as e:
        print(f"[Timers] sleep fade failed: {e}")
        try:
            from actions import spotify_control as sp
            sp.spotify({"action": "pause"})
        except Exception:
            pass


def set_sleep_timer(duration: str = "") -> str:
    secs = seconds(duration)
    if secs <= 0:
        return "How long until the music should stop, sir?"
    entry = {"label": "Sleep", "end": time.time() + secs, "total": secs, "kind": "sleep", "timer": None}
    _start(entry, secs)
    return f"I'll fade the music out and stop it in {_human(secs)}, sir."


def _fire_sleep(e):
    with _lock:
        if e not in _timers:
            return
        _timers.remove(e)
        _save_state()
    _fade_and_pause()
    _say("Music off. Goodnight, sir.")


def timer(action: str = "set", duration: str = "", label: str = "", **_) -> str:
    action = (action or "set").lower()
    if action in ("sleep", "sleep_timer", "stop_music_in"):
        return set_sleep_timer(duration)
    if action in ("cancel", "stop", "clear"):
        return cancel_one(label) if label else cancel_timers()
    if action in ("status", "check", "left", "remaining"):
        return timer_status()
    if action in ("add", "extend", "add_time", "more"):
        return add_time(duration, label)
    if action in ("pause", "hold"):
        return pause(label)
    if action in ("resume", "unpause", "continue", "start_again"):
        return resume(label)
    return set_timer(duration, label)


TOOLS = {"timer": timer}
DECLARATIONS = [{
    "name": "timer",
    "description": ("A visual countdown timer — a ring appears at the top of the screen and pulses green when it's "
                    "up. Several can run at once. action 'set' (default) with duration ('10 minutes', '1 hour 30', "
                    "'90 seconds') and optional label ('pasta', 'study'); 'cancel' stops all timers, or just one "
                    "with label; 'status' says how long is left; 'add' adds duration to a timer (label = which); "
                    "'pause' / 'resume' one (label = which). Use for 'set a timer for X', 'add 5 minutes to the "
                    "pizza timer', 'pause the timer'."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "set | add | pause | resume | sleep (stop music after the time) | cancel | status"},
        "duration": {"type": "string", "description": "how long, e.g. '10 minutes', '1 hour 30'"},
        "label": {"type": "string", "description": "optional name, e.g. 'pasta'"}},
        "required": []},
}]
