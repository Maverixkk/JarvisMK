import json
import socket
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
LOG = BASE / "config" / "self_log.json"
BUSY = [lambda: False]
_lock = threading.Lock()
_cache = {}


def record(what: str, detail: str = ""):
    item = {"at": time.time(), "what": what[:120], "detail": (detail or "")[:200]}
    with _lock:
        try:
            items = json.loads(LOG.read_text(encoding="utf-8"))
        except Exception:
            items = []
        items.append(item)
        try:
            LOG.parent.mkdir(exist_ok=True)
            tmp = LOG.with_suffix(".tmp")
            tmp.write_text(json.dumps(items[-300:]), encoding="utf-8")
            tmp.replace(LOG)
        except OSError:
            pass


def recent(hours: float = 3, n: int = 10) -> list:
    try:
        items = json.loads(LOG.read_text(encoding="utf-8"))
    except Exception:
        return []
    cut = time.time() - hours * 3600
    return [i for i in items if i.get("at", 0) >= cut][-n:]


def _clock(t: float) -> str:
    return time.strftime("%I:%M %p", time.localtime(t)).lstrip("0")


def last(what_part: str):
    for i in reversed(recent(24, 300)):
        if what_part in i.get("what", ""):
            return i
    return None


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(key: str, value):
    d = json.loads(CFG.read_text(encoding="utf-8"))
    d[key] = value
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")


def _b(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "on", "yes", "enable", "enabled")


def _cfg_bool(key, default=True):
    return lambda: _cfg().get(key, default) is not False if default else bool(_cfg().get(key, False))


def _mod(name, getter, setter=None):
    def g():
        m = __import__(name)
        return getter(m)

    def s(v):
        m = __import__(name)
        return setter(m, v)
    return g, (s if setter else None)


def _talk_get():
    import voice_io
    return voice_io.talk_mode()


def _talk_set(v):
    import voice_io
    v = str(v).lower().strip()
    v = {"silent": "quiet"}.get(v, v)
    if v not in ("minimal", "quiet", "regular", "talkative"):
        raise ValueError("talk_mode is minimal | silent | regular | talkative")
    return voice_io.set_talk_mode(v)


def _autolock_set(v):
    s = str(v).lower().strip()
    mins = 0 if s in ("off", "false", "no", "0", "never") else int(float(s))
    if mins < 0 or mins > 600:
        raise ValueError("auto-lock is 0 (off) to 600 minutes")
    _write("auto_lock_min", mins)


def _boot_get():
    import startup
    return startup.start_with_windows()


def _boot_set(v):
    import startup
    startup.set_start_with_windows(_b(v))


def _cc_get():
    import control_center
    return bool(control_center.load().get("on", True))


def _cc_set(v):
    import control_center
    control_center.set_on(_b(v))


def _nv_get():
    import night_voice
    return night_voice.enabled()


def _nv_set(v):
    import night_voice
    night_voice.set_on(_b(v))


def _ei_get():
    import easy_interrupt
    return easy_interrupt.enabled()


def _ei_set(v):
    import easy_interrupt
    easy_interrupt.set_on(_b(v))


def _sc_get():
    import speaker_check
    return speaker_check.enabled()


def _sc_set(v):
    import speaker_check
    r = speaker_check.set_on(_b(v))
    if r.startswith("NOT ON"):
        raise ValueError(r)


def _holiday_get():
    import holiday
    return holiday.touches_on()


def _holiday_set(v):
    import holiday
    no = holiday.set_touches(_b(v))
    if no:
        raise ValueError("that was only for Christmas")


SETTINGS = {
    "wake_word": ("listening for 'Jarvis' (off = the talk key / typing only)", _cfg_bool("wake_word_on"),
                  lambda v: _write("wake_word_on", _b(v))),
    "suggestions": ("speaking up on his own (offers, heads-ups, remarks)", _cfg_bool("proactive"),
                    lambda v: _write("proactive", _b(v))),
    "talk_mode": ("how much he talks: minimal (straight to the point) | quiet (= Silent: never speaks) | regular | talkative", _talk_get, _talk_set),
    "easy_interrupt": ("talking over him stops him, no 'Jarvis' needed", _ei_get, _ei_set),
    "auto_lock_min": ("locks the PC after this many idle minutes (0 = off); never during a film, game or sound",
                      lambda: int(_cfg().get("auto_lock_min", 30) or 0), _autolock_set),
    "unlock_alerts": ("phone message when the PC is unlocked", _cfg_bool("unlock_alerts"),
                      lambda v: _write("unlock_alerts", _b(v))),
    "message_readback": ("reads a Discord message back and waits for a yes before sending",
                         _cfg_bool("discord_confirm_send"), lambda v: _write("discord_confirm_send", _b(v))),
    "clip_recorder": ("records the last minutes of games for 'clip that'", _cfg_bool("clip_recorder"),
                      lambda v: _write("clip_recorder", _b(v))),
    "status_dot": ("the pop-up when you say 'Jarvis'", _cfg_bool("status_dot"), lambda v: _write("status_dot", _b(v))),
    "popup_style": ("the pop-up's look: halo | sphere | reactor", lambda: _cfg().get("dot_style", "sphere"),
                    lambda v: _write("dot_style", "halo" if "halo" in str(v).lower() else "reactor" if "react" in str(v).lower() else "sphere")),
    "control_center": ("the round Quick actions button on screen", _cc_get, _cc_set),
    "holiday_touches": ("snow on December 24 and 25, a red and green pop-up and a merry Christmas on the 25th", _holiday_get,
                        _holiday_set),
    "night_voice": ("talks quieter as your bedtime gets close", _nv_get, _nv_set),
    "start_with_windows": ("starts when the PC starts", _boot_get, _boot_set),
    "speaker_check": ("only obeys your voice (hidden; only when asked)", _sc_get, _sc_set),
    "sentence_pause_ms": ("quiet between spoken sentences, in ms (default 200)",
                          lambda: int(_cfg().get("sentence_pause_ms", 200)),
                          lambda v: _write("sentence_pause_ms", max(0, min(int(float(v)), 2000)))),
    "question_pause_ms": ("quiet after a spoken question, in ms (default 380)",
                          lambda: int(_cfg().get("question_pause_ms", 380)),
                          lambda v: _write("question_pause_ms", max(0, min(int(float(v)), 2000)))),
}
ONLY_SUGGEST = {"wake_word", "start_with_windows", "unlock_alerts", "message_readback", "speaker_check"}
WHO = BASE / "config" / "setting_owner.json"
_snap = {}


def _who() -> dict:
    try:
        return json.loads(WHO.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _mark(name: str, by: str, why: str = ""):
    d = _who()
    d[name] = {"by": by, "at": time.time(), "why": why[:160]}
    try:
        WHO.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def watch_owner_changes():
    for n, (_d, g, _s) in SETTINGS.items():
        try:
            v = g()
        except Exception:
            continue
        if n in _snap and _snap[n] != v:
            w = _who().get(n, {})
            if not (w.get("by") == "jarvis" and time.time() - w.get("at", 0) < 90):
                _mark(n, "owner", "changed in the window or tray")
                journal(n, _snap[n], v, "owner", "changed in the window or tray")
        _snap[n] = v


NOT_SETTINGS = ("The phone shutting down / restarting the PC, the spy-command PIN and typing passwords are locked on "
                "purpose — they can't be changed by voice or phone.")


def _show(v) -> str:
    if isinstance(v, bool):
        return "on" if v else "off"
    return str(v)


def get(name: str):
    return SETTINGS[name][1]()


def set_setting(name: str, value, asked: bool = True, why: str = "") -> str:
    n = (name or "").lower().strip().replace(" ", "_").replace("-", "_")
    alias = {"wake": "wake_word", "proactive": "suggestions", "auto_lock": "auto_lock_min", "autolock": "auto_lock_min",
             "readback": "message_readback", "read_backs": "message_readback", "talk": "talk_mode",
             "clips": "clip_recorder", "clipping": "clip_recorder", "dot": "status_dot", "popup": "popup_style"}
    n = alias.get(n, n)
    if n not in SETTINGS:
        return (f"NOT A SETTING: '{name}' isn't one of mine. Mine: {', '.join(SETTINGS)}. {NOT_SETTINGS} If it's a "
                f"feature that doesn't exist, it's NOT BUILT YET.")
    if not asked:
        try:
            import experimental
            import capabilities
            if not experimental.self_changes_on() and not capabilities.full():
                return (f"NOT CHANGED: they turned off 'Changes his own settings' (Settings > Capabilities). Suggest "
                        f"changing {n} in one line with your reason instead.")
        except Exception:
            pass
        if not (why or "").strip():
            return "NOT CHANGED: on your own initiative you need a reason (why) — what does it make better for them?"
        w = _who().get(n, {})
        if w.get("by") == "owner" and time.time() - w.get("at", 0) < 60 * 86400:
            when = time.strftime("%b %d", time.localtime(w["at"]))
            return (f"NOT CHANGED: they set {n} themselves ({when}). Their choice outranks your idea — if you still "
                    f"think it should change, suggest it in one line with your reason and let them decide.")
        if n in ONLY_SUGGEST:
            return (f"NOT CHANGED: {n} is theirs to decide (trust / privacy / how they reach you). Suggest it in one "
                    f"line with your reason instead.")
    before = SETTINGS[n][1]()
    try:
        SETTINGS[n][2](value)
    except Exception as e:
        return f"NOT CHANGED: {e}"
    after = SETTINGS[n][1]()
    _mark(n, "owner" if asked else "jarvis", why or ("they asked" if asked else ""))
    journal(n, before, after, "jarvis (they asked)" if asked else "jarvis (own idea)", why)
    _snap[n] = after
    record(f"changed my setting {n}" + ("" if asked else " on my own"),
           f"{_show(before)} -> {_show(after)}" + (f"; why: {why}" if why else ""))
    tail = "" if asked else " You did this on your own: tell them in one line what you changed and why (they can undo it)."
    return f"{n}: {_show(before)} -> {_show(after)}. ({SETTINGS[n][0]}){tail}"


def _cached(key, secs, fn):
    c = _cache.get(key)
    if c and time.time() - c[0] < secs:
        return c[1]
    try:
        v = fn()
    except Exception:
        v = None
    _cache[key] = (time.time(), v)
    return v


def _online():
    for where in (("1.1.1.1", 53), ("1.1.1.1", 443), ("www.google.com", 443)):
        try:
            socket.create_connection(where, timeout=1.5).close()
            return True
        except OSError:
            continue
    return False


def problems() -> list[str]:
    out = []
    if _cached("net", 60, _online) is False:
        out.append("no internet (anything online will fail)")
    bb = _cached("bb", 30, lambda: __import__("browser_bridge").connected())
    if bb is False:
        out.append("browser extension not connected (can't read pages or videos; listing, switching and closing tabs still work)")
    locked = _cached("lock", 10, lambda: __import__("session_guard").is_locked())
    if locked:
        mine = last("locked the PC")
        out.append("the PC is LOCKED" + (f" (you locked it at {_clock(mine['at'])}: {mine['detail']})" if mine and
                                          time.time() - mine["at"] < 12 * 3600 else "") +
                   " — only they can unlock it (password); you can wake the screen")
    pl = _cached("phone", 120, lambda: __import__("phone_link").configured())
    if pl is False:
        out.append("phone link not set up")
    return out


def doing() -> list[str]:
    out = []
    try:
        if BUSY[0]():
            out.append("handling a request")
    except Exception:
        pass
    try:
        import tasks
        t = tasks.listing()
        if not t.startswith("No tasks"):
            out.append(t)
    except Exception:
        pass
    return out


def status() -> str:
    lines = ["YOUR SETTINGS (change with jarvis_settings action=set):"]
    who = _who()
    for n, (desc, g, _s) in SETTINGS.items():
        try:
            v = _show(g())
        except Exception:
            v = "?"
        w = who.get(n)
        by = f" [set by {'them' if w['by'] == 'owner' else 'you'} {time.strftime('%b %d', time.localtime(w['at']))}]" \
            if w else ""
        lines.append(f"- {n} = {v}  ({desc}){by}" + (" [suggest only]" if n in ONLY_SUGGEST else ""))
    p = problems()
    lines.append("BROKEN RIGHT NOW: " + ("; ".join(p) if p else "nothing"))
    d = doing()
    lines.append("DOING: " + ("; ".join(d) if d else "nothing"))
    r = recent(12, 15)
    lines.append("DONE ON YOUR OWN (last 12 h): " + ("; ".join(f"{_clock(i['at'])} {i['what']}"
                                                              + (f" ({i['detail']})" if i['detail'] else "") for i in r)
                                                     if r else "nothing"))
    lines.append(NOT_SETTINGS)
    return "\n".join(lines)


def context_line() -> str:
    parts = []
    r = recent(3, 8)
    if r:
        parts.append("[What YOU did on your own lately (nobody asked) — own it if they ask; never deny it]\n" +
                     "\n".join(f"- {_clock(i['at'])} {i['what']}" + (f" ({i['detail']})" if i['detail'] else "")
                               for i in r))
    try:
        keyset = ", ".join(f"{n}={_show(SETTINGS[n][1]())}" for n in
                           ("wake_word", "suggestions", "talk_mode", "easy_interrupt", "auto_lock_min",
                            "message_readback"))
    except Exception:
        keyset = ""
    p = problems()
    parts.append(f"[Your own state: {keyset}" + (f". BROKEN NOW: {'; '.join(p)}" if p else "") +
                 ". jarvis_settings shows/changes all your settings]")
    return "\n".join(parts) + "\n"


BASELINE = BASE / "config" / "settings_baseline.json"
JOURNAL = BASE / "config" / "settings_changes.jsonl"
TRACKED_FILES = ("muted.json", "control_center.json", "tracking.json", "routines.json")


def _values() -> dict:
    out = {}
    for n, (_d, g, _s) in SETTINGS.items():
        try:
            out[n] = g()
        except Exception:
            out[n] = None
    return out


def _files() -> dict:
    out = {}
    for f in TRACKED_FILES:
        try:
            out[f] = json.loads((BASE / "config" / f).read_text(encoding="utf-8"))
        except Exception:
            out[f] = None
    return out


def save_baseline(force: bool = False) -> str:
    if BASELINE.exists() and not force:
        return "kept"
    d = {"made": time.strftime("%Y-%m-%d %H:%M"), "values": _values(), "files": _files()}
    BASELINE.write_text(json.dumps(d, indent=1, default=str), encoding="utf-8")
    return "saved"


def journal(name: str, before, after, by: str, why: str = ""):
    try:
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "setting": name, "from": before,
                                "to": after, "by": by, "why": why[:200]}, default=str) + "\n")
    except OSError:
        pass


def changes() -> str:
    try:
        base = json.loads(BASELINE.read_text(encoding="utf-8"))
    except Exception:
        return "No starting point saved yet."
    now_v, now_f = _values(), _files()
    lines = []
    who = _who()
    for n, v in now_v.items():
        b = base["values"].get(n)
        if b != v:
            w = who.get(n, {})
            lines.append(f"- {n}: {_show(b)} -> {_show(v)}" + (f" (by {'them' if w.get('by') == 'owner' else 'you'}"
                                                                  f"{', ' + w['why'] if w.get('why') else ''})" if w else ""))
    for f, v in now_f.items():
        if base["files"].get(f) != v:
            lines.append(f"- {f} changed")
    return (f"Since {base['made']}:\n" + "\n".join(lines)) if lines else f"Nothing's changed since {base['made']}."


_started_w = [False]


def start():
    if _started_w[0]:
        return
    _started_w[0] = True
    try:
        save_baseline()
    except Exception as e:
        print(f"[Self] couldn't save the settings starting point: {e}")

    def loop():
        while True:
            try:
                watch_owner_changes()
            except Exception:
                pass
            time.sleep(60)
    threading.Thread(target=loop, daemon=True, name="self-aware").start()


def wake() -> str:
    try:
        import ctypes
        u = ctypes.windll.user32
        VK_F15 = 0x7E
        u.keybd_event(VK_F15, 0, 0, 0)
        u.keybd_event(VK_F15, 0, 2, 0)
    except Exception as e:
        return f"I couldn't wake the screen: {e}"
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x00000002 | 0x00000001)
    except Exception:
        pass
    record("woke the screen")
    try:
        import session_guard
        locked = session_guard.is_locked()
    except Exception:
        locked = None
    if locked:
        mine = last("locked the PC")
        who = (f"I locked it at {_clock(mine['at'])} ({mine['detail']})" if mine and time.time() - mine["at"] < 12 * 3600
               else "it's locked")
        return (f"The screen's awake, but the PC is locked — {who}. Unlocking needs your password, so that part's "
                f"yours. If you don't want me locking it, say 'turn auto-lock off'.")
    return "The screen's awake."


def jarvis_settings(action: str = "status", name: str = "", value=None, asked: bool = True, why: str = "",
                    **_) -> str:
    a = (action or "status").lower()
    if a in ("set", "change", "turn"):
        if value is None:
            return "NOT CHANGED: what value? (on / off / a number / a mode)"
        return set_setting(name, value, asked=asked if isinstance(asked, bool) else _b(asked), why=why)
    if a == "get" and name:
        n = name.lower().replace(" ", "_")
        if n in SETTINGS:
            return f"{n} = {_show(SETTINGS[n][1]())} ({SETTINGS[n][0]})"
        return f"NOT A SETTING: {name}. Mine: {', '.join(SETTINGS)}."
    if a in ("log", "history", "done"):
        r = recent(24, 40)
        return ("On my own, last 24 h:\n" + "\n".join(f"- {_clock(i['at'])} {i['what']}" + (f" ({i['detail']})"
                                                     if i['detail'] else "") for i in r)) if r else "Nothing on my own today."
    if a in ("wake", "wake_screen", "wake_pc"):
        return wake()
    if a in ("changes", "changed", "diff"):
        return changes()
    return status()


TOOLS = {"jarvis_settings": jarvis_settings}
DECLARATIONS = [{
    "name": "jarvis_settings",
    "description": ("YOURSELF — your settings, your state and what you've done on your own. action 'status' = every "
                    "setting and its value, what's broken right now (internet, browser extension, PC locked…), what "
                    "you're doing, and what you did on your own lately: use it before saying you can't do something "
                    "or that you didn't do something. 'set' (name, value) = change one of your own settings: "
                    "wake_word, suggestions, talk_mode (minimal|silent|regular|talkative), easy_interrupt, "
                    "auto_lock_min (0 = off), unlock_alerts, message_readback, clip_recorder, status_dot, popup_style, "
                    "control_center, holiday_touches, night_voice, start_with_windows, speaker_check (only when asked). 'log' = "
                    "everything you did on your own in the last 24 h. Changing something on your OWN initiative "
                    "(asked=false) needs a why, never overrides what they set themselves, and the trust ones are "
                    "suggest-only — the tool tells you. 'wake' = wake the PC's screen ('turn my PC "
                    "on' from the phone when it's asleep / dark) — it says if the PC is locked and who locked it. "
                    "The phone shutting down the PC, the spy PIN and passwords are NOT settings."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "status | set | get | log | wake | changes"},
        "name": {"type": "string"}, "value": {"type": "string", "description": "on | off | a number | a mode"},
        "asked": {"type": "boolean", "description": "set: true = they asked for this change; false = your own idea"},
        "why": {"type": "string", "description": "set: what it makes better for them (required when asked=false)"}},
        "required": ["action"]},
}]
