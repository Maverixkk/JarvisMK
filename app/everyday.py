"""Everyday things that never need the AI (Nov 30: "daily life things that jarvis should be able to do without even
thinking about calling in ai like setting a timer").

All of these answer on the PC the moment they're heard, and still work in No AI mode:
  timers (more)   add time, pause / resume, cancel one, named timers ("pizza timer for 10 minutes")
  alarms          "wake me up at 7", "alarm for 6:30 every weekday"; rings with a card (Snooze / Stop) and a chime
  reminders       "remind me in 20 minutes to get the laundry" (reminders.py keeps them; this only reads the words)
  stopwatch       start / lap / stop / resume / reset, shown as a ring that counts up
  dates           "what's tomorrow's date", "what day is the 14th", "how many days until Christmas"
  maths           "15% of 80", "340 split 4 ways", "12 times 7", "square root of 144"
  conversions     "64 ounces in liters", "5 foot 10 in cm", "20 c in f"
  weather         "is it going to rain", "do I need a jacket" (Open-Meteo, free, no key) with a small card
  lists           "add milk to my shopping list", "what's on it", "take eggs off", with a list card
  random          coin, dice, "random number between 1 and 50", "pick one: pizza or tacos"
  calendar        "what's on my calendar tomorrow" (Google Calendar, when it's connected)
  PC              lock, sleep, "shut down the PC in 30 minutes" (asks first, never from the phone), Do Not Disturb

Every one also has a tool the AI can pick for any other wording (DECLARATIONS at the bottom).
"""
import ast
import datetime
import json
import math
import operator
import random
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config"
ALARMS = CFG / "alarms.json"
LISTS = CFG / "lists.json"
STOPWATCH = CFG / "stopwatch.json"
CHIME = CFG / "alarm_chime.wav"

_ui = None
_notice = None
REMOTE = [lambda: False]          # set by main.py: True while the request came from the phone
_lock = threading.Lock()
_started = False


# ── small helpers ─────────────────────────────────────────────────────────────────────────────────────
def _say(line: str):
    """Said when it happens (alarms, laps…), never held back by background thinking."""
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


_LAST_PICK = {}


def _turn(kind: str, options: list) -> str:
    """Lines that repeat take turns: never the same one twice in a row."""
    pool = [o for o in options if o != _LAST_PICK.get(kind)] or options
    pick = random.choice(pool)
    _LAST_PICK[kind] = pick
    return pick


def _ui_do(name: str, *args):
    if _ui is None or not hasattr(_ui, name):
        return False
    try:
        getattr(_ui, name)(*args)
        return True
    except Exception as e:
        print(f"[Everyday] {name}: {e}")
        return False


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write(p: Path, data):
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[Everyday] couldn't save {p.name}: {e}")


_ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
         "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
         "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


def _digits(t: str) -> str:
    """'twenty five minutes' -> '25 minutes', 'a hundred' -> '100' (only for numbers; words stay words)."""
    t = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", t)
    w, out, i = t.split(), [], 0
    while i < len(w):
        x = w[i]
        if x in _TENS:
            n = _TENS[x]
            if i + 1 < len(w) and w[i + 1] in _ONES and 0 < _ONES[w[i + 1]] < 10:
                n += _ONES[w[i + 1]]
                i += 1
            out.append(str(n))
        elif x in _ONES:
            out.append(str(_ONES[x]))
        else:
            out.append(x)
        i += 1
    s = " ".join(out)
    s = re.sub(r"\b(?:a|one|1) hundred\b", "100", s)
    s = re.sub(r"\b(\d+) hundred(?: and)? (\d{1,2})\b", lambda m: str(int(m.group(1)) * 100 + int(m.group(2))), s)
    s = re.sub(r"\b(\d+) hundred\b", lambda m: str(int(m.group(1)) * 100), s)
    s = re.sub(r"\b(?:a|one|1) thousand\b", "1000", s)
    s = re.sub(r"\b(\d+) thousand\b", lambda m: str(int(m.group(1)) * 1000), s)
    return s


def _num_fmt(v: float, money: bool = False) -> str:
    if money:
        return f"${v:,.2f}"
    if abs(v) >= 1e15:
        return f"{v:.3g}"
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v)):,}"
    if abs(v) < 0.01:
        return f"{v:.3g}"
    return f"{v:,.4f}".rstrip("0").rstrip(".") if abs(v) < 100 else f"{v:,.2f}".rstrip("0").rstrip(".")


def _clock_text(dt: datetime.datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _date_text(d: datetime.date) -> str:
    return f"{d.strftime('%A, %B')} {d.day}"


def _seconds(text: str) -> float:
    import timers
    t = _digits(text or "")
    secs, _lab = timers.parse_duration(f"timer for {t}")
    return secs


_TIME_WORDS = r"(?:\d+(?:\.\d+)?|an?|half|quarter|of|and|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)"


def _only_time(text: str) -> bool:
    return bool(text.strip()) and not re.sub(r"\b" + _TIME_WORDS + r"\b|[\s-]", "", _digits(text))


# ── timers: the rest of what people say to a timer ────────────────────────────────────────────────────
_LBL = r"(?P<l>[a-z]+(?: [a-z]+){0,2}?)"
_NOT_LABEL = {"a", "an", "the", "my", "that", "this", "all", "every", "each", "sleep", "new", "another", "one",
              "minute", "minutes", "hour", "hours", "second", "seconds", "min", "mins"}


def _ok_label(l: str) -> bool:
    words = (l or "").split()
    return bool(words) and len(words) <= 3 and not any(w in _NOT_LABEL or w.isdigit() for w in words)


def _timer_voice(t: str, raw: str):
    import timers
    m = re.fullmatch(r"(?:add|put|throw)(?: on)? (?P<d>.+?)(?: more)? (?:to|on|onto) (?:the |my |that )?(?:" + _LBL +
                     r" )?timer", t) or \
        re.fullmatch(r"(?:add|give me|give it) (?P<d>.+?) more(?: (?:on|to) (?:the |my |that )?(?:" + _LBL + r" )?timer)?", t)
    if m and _only_time(m.group("d")):
        lab = m.groupdict().get("l") or ""
        return _r(timers.add_time(_digits(m.group("d")), lab), "timer", {"action": "add", "duration": m.group("d"), "label": lab})
    m = re.fullmatch(r"(?:pause|hold|freeze) (?:the |my |that )?(?:" + _LBL + r" )?timer", t)
    if m:
        return _r(timers.pause(m.group("l") or ""), "timer", {"action": "pause", "label": m.group("l") or ""})
    m = re.fullmatch(r"(?:resume|unpause|un pause|continue|start) (?:the |my |that )?(?:" + _LBL + r" )?timer(?: again)?|"
                     r"(?:resume|unpause|continue) (?:the |my )?timer", t)
    if m and (not t.startswith("start") or t.endswith("again")):
        lab = m.groupdict().get("l") or ""
        return _r(timers.resume(lab), "timer", {"action": "resume", "label": lab})
    m = re.fullmatch(r"(?:cancel|stop|clear|end|kill|delete|turn off|get rid of) (?:the |my |that )?" + _LBL + r" timer", t)
    if m and _ok_label(m.group("l")):
        return _r(timers.cancel_one(m.group("l")), "timer", {"action": "cancel", "label": m.group("l")})
    # named timers: "set a pizza timer for 10 minutes", "10 minute pizza timer", "timer for 10 minutes for pizza"
    if "sleep" in t:
        return None
    cands = []
    m = re.fullmatch(r"(?:set|start|make|put on)? ?(?:me )?(?:a |an )?" + _LBL + r" timer (?:for |of )?(?P<d>.+?)(?: please| now)?", t)
    if m:
        cands.append((m.group("d"), m.group("l")))
    m = re.fullmatch(r"(?:set|start|make|put on)? ?(?:me )?(?:a |an )?timer (?:for |of )?(?P<d>.+?) (?:for|called|named|labeled) "
                     r"(?:the |my )?" + _LBL + r"(?: please| now)?", t)
    if m:
        cands.append((m.group("d"), m.group("l")))
    m = re.fullmatch(r"(?:set|start|make|put on)? ?(?:me )?(?:a |an )?(?P<x>.+?)(?: long)? timer(?: please| now)?", t)
    if m:                                                # "10 minute pasta timer": try 1-3 label words from the end
        w = m.group("x").split()
        cands += [(" ".join(w[:-k]), " ".join(w[-k:])) for k in (1, 2, 3) if len(w) > k]
    for d, lab in cands:
        if _only_time(d) and _ok_label(lab) and _seconds(d) > 0:
            return _r(timers.set_timer(duration=_digits(d), label=lab), "timer", {"action": "set", "duration": d, "label": lab})
    return None


def _r(text: str, tool: str, args: dict, spoken: str | None = "same"):
    return (text, text if spoken == "same" else spoken, tool, args)


# ── alarms ────────────────────────────────────────────────────────────────────────────────────────────
_ringing = {}                     # the alarm ringing now: {"item", "since"}
_due = {}                         # the last card up (alarm or reminder): {"kind", "item"}
_REPEAT_WORDS = (("weekdays", r"\b(?:every )?week ?days?\b|\bmonday (?:to|through|thru) friday\b|\bschool days?\b"),
                 ("weekends", r"\b(?:every )?week ?ends?\b"),
                 ("daily", r"\bevery (?:day|morning|night)\b|\bdaily\b|\beach (?:day|morning)\b"))


def _ampm(t: str, ap: str) -> str:
    """Put am / pm right after the time ('7:30 tomorrow' -> '7:30 am tomorrow'), where parse_when reads it."""
    return re.sub(r"\b(\d{1,2}(?::\d{2})?)\b(?! ?(?:am|pm|minutes?|mins?|hours?|hrs?|seconds?|secs?)\b)",
                  lambda m: f"{m.group(1)} {ap}", t, count=1)


def _alarm_when(text: str, wake: bool = False):
    """(timestamp, 'HH:MM' or '') from '7', '6:30 am', 'tomorrow at 7', 'in 20 minutes', '7 30'."""
    import reminders
    t = _digits(" ".join((text or "").lower().split()))
    t = re.sub(r"\b(\d{1,2}) (\d{2})\b", r"\1:\2", t)                     # "7 30" -> "7:30"
    t = re.sub(r"\b(\d{1,2})(\d{2}) ?(am|pm)\b", r"\1:\2 \3", t)          # "730 am"
    t = re.sub(r"\bo'?clock\b|\boclock\b", "", t)
    t = re.sub(r"\ba\.?m\.?\b", "am", re.sub(r"\bp\.?m\.?\b", "pm", t))
    if re.search(r"\bin the morning\b", t):
        t = _ampm(re.sub(r"\bin the morning\b", "", t), "am")
    elif re.search(r"\b(?:in the evening|at night|in the afternoon)\b", t):
        t = _ampm(re.sub(r"\b(?:in the evening|at night|in the afternoon)\b", "", t), "pm")
    for name, pat in _REPEAT_WORDS:
        t = re.sub(pat, " ", t)
    t = " ".join(t.split())
    if not t.startswith(("in ", "for in ", "at in ")) and not re.search(r"\b(?:am|pm)\b", t):
        mh = re.search(r"\b(\d{1,2})(?::\d{2})?\b", t)
        h = int(mh.group(1)) if mh else 0
        if (wake and 1 <= h <= 11) or ("tomorrow" in t and 4 <= h <= 11):
            t = _ampm(t, "am")                           # "wake me up at 7" / an alarm "for 7:30 tomorrow": the morning
    if re.match(r"(?:for |at )?in ", t) or t.startswith("in "):
        ts = reminders.parse_when(re.sub(r"^(?:for |at )", "", t))
        return ts, ""
    if not re.search(r"\d|\bnoon\b|\bmidnight\b", t):
        return None, ""
    ts = reminders.parse_when(t if re.search(r"\bat\b", t) else "at " + re.sub(r"^for ", "", t))
    if not ts:
        return None, ""
    return ts, datetime.datetime.fromtimestamp(ts).strftime("%H:%M")


def _repeat_of(text: str) -> str:
    for name, pat in _REPEAT_WORDS:
        if re.search(pat, text or ""):
            return name
    return ""


def _next_for(hhmm: str, repeat: str, after: float) -> float:
    h, m = (int(x) for x in hhmm.split(":"))
    d = datetime.datetime.fromtimestamp(after)
    c = d.replace(hour=h, minute=m, second=0, microsecond=0)
    for _ in range(8):
        if c.timestamp() > after and (repeat == "daily" or (repeat == "weekdays" and c.weekday() < 5) or
                                      (repeat == "weekends" and c.weekday() >= 5) or not repeat):
            return c.timestamp()
        c += datetime.timedelta(days=1)
    return after + 86400


def _alarm_said(item: dict) -> str:
    dt = datetime.datetime.fromtimestamp(item["at"])
    now = datetime.datetime.now()
    rep = {"daily": " every day", "weekdays": " on weekdays", "weekends": " on weekends"}.get(item.get("repeat", ""), "")
    if rep:
        return _clock_text(dt) + rep
    if dt.date() == now.date():
        return _clock_text(dt) + " today"
    if dt.date() == now.date() + datetime.timedelta(days=1):
        return _clock_text(dt) + " tomorrow"
    return f"{_clock_text(dt)} on {dt.strftime('%A')}"


def alarm_set(when: str = "", label: str = "", repeat: str = "", wake: bool = False) -> str:
    ts, hhmm = _alarm_when(when, wake)
    if not ts:
        return "What time should the alarm be, sir?"
    repeat = repeat if repeat in ("daily", "weekdays", "weekends") else _repeat_of((when or "").lower())
    if repeat and hhmm:
        ts = _next_for(hhmm, repeat, time.time())
    item = {"id": f"a{int(time.time() * 1000) % 10**9}", "at": ts, "label": (label or "").strip()[:40],
            "repeat": repeat, "time": hhmm}
    with _lock:
        items = _read(ALARMS, [])
        for x in items:                                  # the same alarm twice: say so, don't double up
            if abs(x.get("at", 0) - ts) < 30 and x.get("repeat", "") == repeat:
                return f"You already have an alarm for {_alarm_said(x)}, sir."
        items.append(item)
        _write(ALARMS, items)
    left = ts - time.time()
    tail = ""
    if not repeat and left > 3600:
        hrs = left / 3600
        tail = f" That's {_num_fmt(round(hrs * 2) / 2)} hours from now."
    lab = item["label"]
    if lab and len(lab.split()) <= 2:                    # "School alarm set for 6:45 AM on weekdays"
        return f"{lab[:1].upper() + lab[1:]} alarm set for {_alarm_said(item)}, sir.{tail}"
    return f"Alarm set for {_alarm_said(item)}" + (f", to {lab}" if lab else "") + f", sir.{tail}"


def alarm_list() -> str:
    items = sorted(_read(ALARMS, []), key=lambda x: x.get("at", 0))
    if not items:
        return "No alarms set, sir."
    return ("Alarms: " if len(items) > 1 else "One alarm: ") + "; ".join(
        _alarm_said(x) + (f" ({x['label']})" if x.get("label") else "") for x in items[:8]) + "."


def alarm_cancel(which: str = "") -> str:
    with _lock:
        items = _read(ALARMS, [])
        if not items:
            return "You've no alarms set, sir."
        q = (which or "").lower().strip()
        if not q or q in ("all", "every", "everything", "all of them", "my", "the"):
            if not q and len(items) > 1:
                pass                                     # "cancel my alarm" with several: take the next one
            else:
                _write(ALARMS, [])
                return "Alarm cancelled, sir." if len(items) == 1 else f"All {len(items)} alarms cancelled, sir."
        pick = None
        if q:
            ts, hhmm = _alarm_when(q)
            for x in sorted(items, key=lambda x: x.get("at", 0)):
                if (hhmm and x.get("time") == hhmm) or (x.get("label") and x["label"].lower() in q) or \
                        (ts and abs(x.get("at", 0) - ts) < 60):
                    pick = x
                    break
            if pick is None:
                return "I couldn't find that alarm, sir. " + alarm_list()
        else:
            pick = min(items, key=lambda x: x.get("at", 0))
        items = [x for x in items if x is not pick]
        _write(ALARMS, items)
    return f"Cancelled your {_alarm_said(pick)} alarm, sir."


def _chime(loop: bool = True):
    """A soft two-note bell, looped with a pause between, until Stop (no beeps, no guitar)."""
    try:
        import winsound
        if not CHIME.exists():
            _make_chime()
        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | (winsound.SND_LOOP if loop else 0)
        winsound.PlaySound(str(CHIME), flags)
    except Exception as e:
        print(f"[Everyday] chime: {e}")


def _chime_off():
    try:
        import winsound
        winsound.PlaySound(None, 0)
    except Exception:
        pass


def _make_chime():
    import struct
    import wave
    rate = 22050
    frames = bytearray()

    def note(freq, length, vol):
        n = int(rate * length)
        for i in range(n):
            tt = i / rate
            env = min(1.0, i / (rate * 0.012)) * math.exp(-3.2 * tt)
            v = vol * env * (math.sin(2 * math.pi * freq * tt) + 0.25 * math.sin(4 * math.pi * freq * tt))
            frames.extend(struct.pack("<h", int(max(-1, min(1, v)) * 32767)))

    note(880.0, 0.55, 0.26)
    note(659.25, 0.9, 0.26)
    frames.extend(b"\x00\x00" * int(rate * 1.6))
    CHIME.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(CHIME), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))


def _ring_alarm(item: dict):
    global _ringing, _due
    _ringing = {"item": item, "since": time.time()}
    _due = {"kind": "alarm", "item": item, "at": time.time()}
    big = _clock_text(datetime.datetime.fromtimestamp(item.get("at") or time.time()))
    _ui_do("show_card", {"kind": "alarm", "id": "alarm", "title": "Alarm", "big": big, "sub": item.get("label", ""),
                         "buttons": [("Snooze 10 min", "snooze"), ("Stop", "stop")]}, _card_action)
    _say(f"It's {big}, sir." + (f" {item['label'][:1].upper() + item['label'][1:]}." if item.get("label") else ""))
    threading.Timer(2.5, lambda: _ringing and _chime(True)).start()


def alarm_stop() -> str:
    global _ringing, _due
    if not _ringing:
        return "No alarm is ringing, sir."
    _ringing = {}
    _due = {}
    _chime_off()
    _ui_do("hide_card", "alarm")
    return _turn("alarm_off", ["Alarm off, sir.", "Alarm off. Good morning, sir.", "Done, sir. Alarm off."])


def alarm_snooze(minutes: float = 10) -> str:
    global _ringing, _due
    if not _ringing:
        return "No alarm is ringing, sir."
    item = dict(_ringing["item"])
    _ringing = {}
    _due = {}
    _chime_off()
    _ui_do("hide_card", "alarm")
    minutes = max(1.0, min(60.0, float(minutes or 10)))
    snooze = {"id": f"s{int(time.time() * 1000) % 10**9}", "at": time.time() + minutes * 60,
              "label": item.get("label", ""), "repeat": "", "time": "", "snooze": True}
    with _lock:
        items = _read(ALARMS, [])
        items.append(snooze)
        _write(ALARMS, items)
    return f"Snoozed for {int(minutes)} minutes, sir."


def _alarm_loop():
    global _ringing
    while True:
        try:
            now = time.time()
            fire = None
            with _lock:                                  # one rings at a time; the next waits until it's stopped
                items = _read(ALARMS, [])
                keep, changed = [], False
                for x in sorted(items, key=lambda a: a.get("at", 0)):
                    if x.get("at", 0) <= now:
                        missed = now - x["at"] >= 15 * 60    # (missed by more than 15 min while off: not rung)
                        if missed or (fire is None and not _ringing):
                            if not missed:
                                fire = x
                            changed = True
                            if x.get("repeat") and x.get("time"):
                                keep.append(dict(x, at=_next_for(x["time"], x["repeat"], now + 60)))
                            continue
                    keep.append(x)
                if changed:
                    _write(ALARMS, keep)
            if fire:
                _ring_alarm(fire)
            if _ringing and now - _ringing["since"] > 10 * 60:   # rang ten minutes: stop, and say so once
                big = _clock_text(datetime.datetime.fromtimestamp(_ringing["item"].get("at") or now))
                alarm_stop()
                _say(f"Your {big} alarm rang for ten minutes, so I turned it off, sir.")
        except Exception as e:
            print(f"[Alarms] ⚠️ {e}")
        time.sleep(3)


def reminder_due(item: dict):
    """Called by reminders.py when one is due: a card with Done / Snooze, and one soft chime."""
    global _due
    if _ringing:
        return                                           # (an alarm card is up; the reminder is still said)
    _due = {"kind": "reminder", "item": item, "at": time.time()}
    _ui_do("show_card", {"kind": "reminder", "id": "reminder", "title": "Reminder",
                         "big": (item.get("message") or "You asked me to remind you").strip()[:120],
                         "sub": "", "buttons": [("Snooze 10 min", "snooze"), ("Done", "done")]}, _card_action)
    _chime(False)


def _card_action(action: str, value=None):
    """A click on one of the cards (runs off the window's thread)."""
    def go():
        global _due
        try:
            if action == "stop":
                alarm_stop()
            elif action == "snooze":
                if _ringing:
                    alarm_snooze(10)
                elif _due.get("kind") == "reminder":
                    import reminders
                    reminders.snooze(_due["item"], 10)
                    _due = {}
                    _ui_do("hide_card", "reminder")
            elif action in ("done", "closed"):
                if not _ringing:
                    _due = {}
                if action == "done":
                    _ui_do("hide_card", "reminder")
            elif action == "tick" and value:
                name, item = value
                lists_remove(name, item, card=False)
        except Exception as e:
            print(f"[Everyday] card: {e}")
    threading.Thread(target=go, daemon=True).start()


def _alarm_voice(t: str, raw: str):
    # while one is ringing / a reminder card is up: "stop", "snooze", "I'm up", "done"
    if _due and not _ringing and time.time() - _due.get("at", 0) > 300:
        _due.clear()                                     # (a reminder card from a while ago no longer catches words)
    if _ringing or _due:
        if _ringing and re.fullmatch(r"(?:(?:ok|okay|alright|yes|yeah)\s+)?(?:stop|stop it|stop the alarm|turn it off|"
                                     r"turn (?:the )?alarm off|turn off (?:the )?alarm|alarm off|i'?m up|im up|i'?m awake|"
                                     r"shut up|that'?s enough|enough|dismiss|dismiss it|thanks|thank you)"
                                     r"(?: (?:sir|jarvis|please|now))*", t):
            return _r(alarm_stop(), "alarm", {"action": "stop"})
        if not _ringing and _due.get("kind") == "reminder" and re.fullmatch(
                r"(?:(?:ok|okay)\s+)?(?:done|got it|dismiss(?: it)?|dismiss (?:the )?reminder|(?:the )?reminder'?s? done)"
                r"(?: (?:sir|jarvis|thanks|thank you))*", t):
            _card_action("done")
            return ("Reminder done.", None, "reminder", {"action": "done"})
        m = re.fullmatch(r"(?:snooze|snooze it|snooze (?:the )?(?:alarm|reminder)|five more minutes|5 more minutes|"
                         r"ten more minutes|10 more minutes|later|remind me (?:again )?(?:in a bit|later))"
                         r"(?: for (?P<d>.+))?", t)
        if m:
            mins = 10.0
            if m.group("d") and _seconds(m.group("d")):
                mins = _seconds(m.group("d")) / 60
            elif re.search(r"\b(?:five|5) more\b", t):
                mins = 5.0
            if _ringing:
                return _r(alarm_snooze(mins), "alarm", {"action": "snooze", "minutes": mins})
            if _due.get("kind") == "reminder":
                import reminders
                r = reminders.snooze(_due["item"], mins)
                _card_action("done")
                return _r(r, "reminder", {"action": "snooze"})
    m = re.fullmatch(r"(?:(?:can you |please |could you )?(?:set|make|put|create|add)(?: me)? (?:an? |my |another )?alarm|"
                     r"alarm|(?:can you |please )?wake me(?: up)?)\s+(?P<w>.+?)(?: to (?P<l>.+))?(?: please)?", t)
    if m:
        wake = t.startswith(("wake", "can you wake", "please wake"))
        w = m.group("w")
        if m.group("l") and _alarm_when(m.group("l"))[0] and not _alarm_when(w)[0]:
            return None
        ts, _hh = _alarm_when(w, wake)
        if ts:
            lab = (m.group("l") or "").strip()
            r = alarm_set(w, lab, wake=wake)
            return _r(r, "alarm", {"action": "set", "time": w, "label": lab})
        return None
    if re.fullmatch(r"(?:what|which) alarms? (?:do i have|have i got|are set|is set)(?: (?:set|on))?|(?:list|show|read)(?: me)? "
                    r"(?:my |all my |the )?alarms|do i have (?:an? |any )?alarms?(?: set)?(?: for tomorrow| tomorrow)?|"
                    r"(?:what time is|when is) my alarm(?: set for)?|is my alarm (?:set|on)", t):
        return _r(alarm_list(), "alarm", {"action": "list"})
    m = re.fullmatch(r"(?:cancel|delete|remove|turn off|clear|get rid of|switch off|disable) (?:my |the |all (?:my |the )?|"
                     r"all of my )?(?P<all>alarms|alarm)(?: (?:for|at) (?P<w>.+))?", t) or \
        re.fullmatch(r"(?:cancel|delete|remove|turn off|switch off|disable) (?:my |the )?(?P<w>.+?) alarm(?P<all>)", t)
    if m:
        w = (m.group("w") or "").strip()
        if not w and (m.group("all") == "alarms" or re.search(r"\ball\b", t)):
            w = "all"
        return _r(alarm_cancel(w), "alarm", {"action": "cancel", "which": w})
    return None


# ── reminders: the words (reminders.py does the rest) ─────────────────────────────────────────────────
_TIME_CUE = re.compile(r"\bin \d+(?:\.\d+)? ?(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b|\bat \d{1,2}(?::\d{2})?\b|"
                       r"\b\d{1,2}(?::\d{2})? ?(?:am|pm)\b|\b(?:tonight|noon|midnight)\b")


def _reminder_voice(t: str, raw: str):
    import reminders
    m = re.fullmatch(r"(?:(?:can you |please |could you )?remind me|set (?:a |an )?reminder)(?: to| about| that)? (?P<rest>.+)|"
                     r"(?P<pre>in .+?) remind me(?: to| about| that)? (?P<rest2>.+)", t)
    if m:
        rest = _digits(m.group("rest") or f"{m.group('rest2')} {m.group('pre')}")
        rest = re.sub(r"\ban hour\b", "in 1 hour", rest) if re.search(r"\bin an hour\b", rest) else rest
        rest = rest.replace("in in 1 hour", "in 1 hour").replace("half an hour", "30 minutes")
        rest = re.sub(r"\b(\d{1,2}) (\d{2}) ?(am|pm)\b", r"\1:\2 \3", rest)
        if not _TIME_CUE.search(rest):
            return None                                  # "remind me to buy 2 eggs" (no time) -> the AI asks when
        ts = reminders.parse_when(rest)
        msg = reminders._clean_message(rest)
        if raw:                                          # the note as they said it ("call Sam", not "call sam")
            rr = " ".join(re.sub(r"[^\w\s:'-]", " ", raw).split())
            rr = re.sub(r"(?i)^(?:(?:hey )?jarvis\s+)?", "", rr)
            mm = re.fullmatch(r"(?i)(?:(?:can you |please |could you )?remind me|set (?:a |an )?reminder)(?: to| about| that)? (.+)|"
                              r"(in .+?) remind me(?: to| about| that)? (.+)", rr)
            if mm:
                r2 = mm.group(1) or f"{mm.group(3)} {mm.group(2)}"
                m2 = reminders._clean_message(_digits(r2))
                if m2.lower() == msg.lower():
                    msg = m2
        if not ts or not msg or len(msg.split()) > 25:
            return None
        r = reminders.reminder(when=rest, message=msg)
        return _r(r, "reminder", {"when": rest, "message": msg})
    if re.fullmatch(r"(?:what|which) reminders (?:do i have|have i got|are (?:set|there))|(?:list|show|read)(?: me)? "
                    r"(?:my |all my |the )?reminders|what are my reminders|do i have any reminders", t):
        return _r(reminders.reminder(action="list"), "reminder", {"action": "list"})
    m = re.fullmatch(r"(?:cancel|delete|remove|clear|forget) (?:all (?:of )?(?:my |the )?reminders|(?:my |the )?reminders)", t)
    if m:
        return _r(reminders.reminder(action="cancel", message="all"), "reminder", {"action": "cancel", "message": "all"})
    m = re.fullmatch(r"(?:cancel|delete|remove|forget) (?:my |the |that )?reminder (?:to|about|for) (?P<q>.+)", t)
    if m:
        return _r(reminders.reminder(action="cancel", message=m.group("q")), "reminder",
                  {"action": "cancel", "message": m.group("q")})
    return None


# ── stopwatch ─────────────────────────────────────────────────────────────────────────────────────────
def _sw() -> dict:
    return _read(STOPWATCH, {})


def _sw_elapsed(s: dict) -> float:
    if not s:
        return 0.0
    if s.get("paused") is not None:
        return float(s["paused"])
    return time.time() - float(s.get("start", time.time()))


def _sw_ring(s: dict):
    if not s:
        _ui_do("ring_remove", "stopwatch")
        return
    _ui_do("ring_set", {"id": "stopwatch", "label": "Stopwatch", "up": True,
                        "start": float(s.get("start", time.time())), "paused_elapsed": s.get("paused")})


def _span(sec: float) -> str:
    sec = int(sec + 0.5)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    parts = []
    if h:
        parts.append(f"{h} hour" + ("s" if h != 1 else ""))
    if m:
        parts.append(f"{m} minute" + ("s" if m != 1 else ""))
    if s or not parts:
        parts.append(f"{s} second" + ("s" if s != 1 else ""))
    return " and ".join(parts) if len(parts) < 3 else f"{parts[0]}, {parts[1]} and {parts[2]}"


def stopwatch(action: str = "start", **_) -> str:
    a = (action or "start").lower()
    with _lock:
        s = _sw()
        if a in ("start", "begin", "go"):
            if s and s.get("paused") is None:
                return f"It's already running, sir: {_span(_sw_elapsed(s))}."
            if s and s.get("paused") is not None:
                s["start"] = time.time() - float(s["paused"])
                s["paused"] = None
                _write(STOPWATCH, s)
                _sw_ring(s)
                return "Stopwatch running again, sir."
            s = {"start": time.time(), "paused": None, "laps": []}
            _write(STOPWATCH, s)
            _sw_ring(s)
            return _turn("sw_start", ["Stopwatch started, sir.", "Stopwatch running, sir.", "Timing from now, sir."])
        if not s:
            return "The stopwatch isn't running, sir."
        if a in ("stop", "pause", "halt"):
            if s.get("paused") is not None:
                return f"It's stopped at {_span(s['paused'])}, sir."
            s["paused"] = _sw_elapsed(s)
            _write(STOPWATCH, s)
            _sw_ring(s)
            return f"Stopped at {_span(s['paused'])}, sir."
        if a in ("resume", "continue", "unpause"):
            if s.get("paused") is None:
                return "It's still running, sir."
            s["start"] = time.time() - float(s["paused"])
            s["paused"] = None
            _write(STOPWATCH, s)
            _sw_ring(s)
            return "Stopwatch running again, sir."
        if a in ("reset", "clear", "cancel", "end", "close"):
            total = _sw_elapsed(s)
            _write(STOPWATCH, {})
            _sw_ring({})
            return f"Stopwatch cleared at {_span(total)}, sir."
        if a in ("lap", "split"):
            now = _sw_elapsed(s)
            laps = s.setdefault("laps", [])
            lap = now - (sum(laps) if laps else 0)
            laps.append(lap)
            _write(STOPWATCH, s)
            return f"Lap {len(laps)}: {_span(lap)}, sir."
        return f"{_span(_sw_elapsed(s))}" + (" (stopped)" if s.get("paused") is not None else "") + ", sir."


def _stopwatch_voice(t: str, raw: str):
    if not re.search(r"\bstop ?watch\b|\blap\b|\bsplit\b|\bhow long has it been\b|\bhow long has (?:it|that) been running\b", t):
        return None
    t = t.replace("stop watch", "stopwatch")
    acts = (("start", r"(?:start|begin|run|set)(?: up)?(?: a| the| my)? stopwatch(?: now)?|stopwatch (?:start|go|on)"),
            ("stop", r"(?:stop|pause|halt|end)(?: the| my)? stopwatch|stopwatch (?:stop|pause)"),
            ("resume", r"(?:resume|continue|unpause|restart)(?: the| my)? stopwatch|start (?:the |my )?stopwatch again"),
            ("reset", r"(?:reset|clear|cancel|close|get rid of|turn off)(?: the| my)? stopwatch"),
            ("lap", r"lap|split|(?:take a |mark a |new )?lap(?: time)?|(?:take a |mark a )split"),
            ("status", r"(?:how long|what'?s|what is)(?: (?:has|is))?(?: the| my)? stopwatch(?: been(?: running)?| at| say| time)?"
                       r"|stopwatch(?: time| status)?|how long has (?:it|that) been(?: running)?"))
    for a, pat in acts:
        if re.fullmatch(pat, t):
            if a in ("lap", "status") and not _sw():
                if t.startswith("how long has"):
                    return None
                if a == "lap":
                    return None
            if a == "resume" and t.startswith("restart") and not _sw():
                a = "start"
            return _r(stopwatch(a), "stopwatch", {"action": a})
    return None


# ── dates ─────────────────────────────────────────────────────────────────────────────────────────────
_MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                        "september", "october", "november", "december"], 1)}
_MONTHS.update({m[:3]: i for m, i in list(_MONTHS.items())})
_MONTHS["sept"] = 9


def _dates_voice(t: str, raw: str):
    today = datetime.date.today()
    if re.fullmatch(r"what(?:'s| is|s)? (?:the date )?tomorrow(?:'s date)?|what(?:'s| is|s)? tomorrow'?s date|what day is "
                    r"(?:it )?tomorrow|what(?:'s| is|s)? the date tomorrow|what date is (?:it )?tomorrow", t):
        return _r(f"Tomorrow is {_date_text(today + datetime.timedelta(days=1))}.", "clock", {"day": "tomorrow"})
    if re.fullmatch(r"what day (?:was|is it|was it) yesterday|what(?:'s| was) yesterday'?s date|what was the date yesterday", t):
        return _r(f"Yesterday was {_date_text(today - datetime.timedelta(days=1))}.", "clock", {"day": "yesterday"})
    m = re.fullmatch(r"what day (?:of the week )?(?:is|was|will be|does|did) (?:the )?(?P<n>\d{1,2})(?:st|nd|rd|th)?"
                     r"(?: (?:of )?(?:this|the|next) month)?(?: (?:fall|land) on| fall| land)?", t)
    if m:
        n = int(m.group("n"))
        y, mo = today.year, today.month
        if "next month" in t or n < today.day and "was" not in t and "did" not in t:
            mo += 1
            if mo > 12:
                y, mo = y + 1, 1
        try:
            d = datetime.date(y, mo, n)
        except ValueError:
            return None
        verb = "was" if d < today else "is"
        return _r(f"The {_ordinal(n)} {verb} a {d.strftime('%A')}.", "clock", {"day": d.isoformat()})
    m = re.fullmatch(r"what day (?:of the week )?(?:is|was|will be|does|did) (?P<q>.+?)(?: (?:fall|land) on| fall| land)?"
                     r"(?: this year| next year)?", t)
    if m:
        q = m.group("q").strip()
        d = None
        mm = re.fullmatch(r"(?:the )?(?P<a>[a-z]+) (?P<b>\d{1,2})(?:st|nd|rd|th)?|(?:the )?(?P<c>\d{1,2})(?:st|nd|rd|th)? "
                          r"(?:of )?(?P<e>[a-z]+)", q)
        if mm:
            mon = _MONTHS.get(mm.group("a") or mm.group("e") or "")
            day = int(mm.group("b") or mm.group("c"))
            if mon:
                try:
                    d = datetime.date(today.year, mon, day)
                    if d < today and "was" not in t and "did" not in t:
                        d = d.replace(year=today.year + 1)
                except ValueError:
                    return None
        else:
            try:
                import quick_tools
                d = quick_tools._holiday(re.sub(r"^(?:the )?", "", q), today.year)
                if d and d < today and "was" not in t:
                    d = quick_tools._holiday(re.sub(r"^(?:the )?", "", q), today.year + 1)
            except Exception:
                d = None
        if d:
            verb = "was" if d < today else ("is" if d == today else "is")
            return _r(f"{_date_text(d).split(', ')[1]} {verb} a {d.strftime('%A')}" +
                      ("" if d.year == today.year else f", {d.year}") + ".", "clock", {"day": d.isoformat()})
        return None
    m = re.fullmatch(r"(?:how many (?:more )?days? (?:is it |are there |left )?(?:until|till|til|to|before)|how long (?:is it )?"
                     r"(?:until|till|til|before)|days (?:until|till|left until)) (?P<q>.+)", t)
    if m and not re.search(r"\b(?:timer|alarm|reminder|stopwatch|it'?s done|that'?s done|he|she|they|you)\b", m.group("q")):
        try:
            import quick_tools
            r = quick_tools.days_until(m.group("q"))
        except Exception:
            return None
        if r and (re.search(r"\d", r) or r.startswith("That's today")):
            return _r(r, "days_until", {"date": m.group("q")})
    return None


# ── maths ─────────────────────────────────────────────────────────────────────────────────────────────
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(b) > 64 or abs(a) > 1e6):
            raise ValueError("too big")
        return _OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _eval(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sqrt" and len(node.args) == 1:
        return math.sqrt(_eval(node.args[0]))
    raise ValueError("not maths")


_N = r"(\d+(?:\.\d+)?)"


def calc(text: str):
    """The answer line for a maths question, or None if it isn't one. Works on what they said, with symbols."""
    t = (text or "").lower().strip().strip("?.! ")
    t = re.sub(r"^(?:hey )?(?:jarvis|jervis)[, ]+", "", t)
    t = re.sub(r"^(?:(?:can you |could you |please |quickly )?(?:calculate|compute|work out|figure out|do the math (?:on|for)|"
               r"solve|add up|tell me)|what(?:'s| is|s)|how much is|how much does|quick math[,:]?)\s+", "", t)
    t = re.sub(r"\s*(?:equals?|equal to|come to|make|is what|=)\s*$", "", t)
    money = "$" in t or bool(re.search(r"\bdollars?\b|\btip\b|\bbucks\b", t))
    t = t.replace(",", "").replace("$", "")
    t = re.sub(r"\b(?:dollars?|bucks)\b", "", t)
    t = _digits(t)
    t = " ".join(t.split())
    m = re.fullmatch(_N + r" ?(?:%|percent) of " + _N, t)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        return f"{_num_fmt(a)}% of {_num_fmt(b, money)} is {_num_fmt(a / 100 * b, money)}."
    m = re.fullmatch(_N + r" ?(?:%|percent) off(?: of)? " + _N, t) or re.fullmatch(_N + r" with " + _N + r" ?(?:%|percent) off", t)
    if m:
        if "with" in t:
            b, a = float(m.group(1)), float(m.group(2))
        else:
            a, b = float(m.group(1)), float(m.group(2))
        return f"{_num_fmt(b, money)} with {_num_fmt(a)}% off is {_num_fmt(b * (1 - a / 100), money)}."
    m = re.fullmatch(r"(?:an? |the )?" + _N + r" ?(?:%|percent) tip on (?:an? |the )?" + _N + r"(?: bill| check)?", t) or \
        re.fullmatch(r"(?:the )?tip on (?:an? |the )?" + _N + r"(?: bill| check)? at " + _N + r" ?(?:%|percent)", t)
    if m:
        if t.startswith(("tip", "the tip")):
            b, a = float(m.group(1)), float(m.group(2))
        else:
            a, b = float(m.group(1)), float(m.group(2))
        tip = b * a / 100
        return f"A {_num_fmt(a)}% tip on {_num_fmt(b, True)} is {_num_fmt(tip, True)}, so {_num_fmt(b + tip, True)} in total."
    m = re.fullmatch(r"(?:split )?" + _N + r" (?:split |divided )?(?:between |among |by )?" + _N + r" (?:ways|people)", t)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        if b == 0:
            return None
        return f"{_num_fmt(a, money)} split {_num_fmt(b)} ways is {_num_fmt(a / b, money or a / b != int(a / b))} each."
    cue = bool(re.search(r"\b(?:plus|minus|times|multiplied by|divided by|over|squared|cubed|square root|power|percent)\b|"
                         r"\d ?[x×] ?\d|\d ?[*÷^%] ?|\d \+ |\d\+\d|\d - \d|\d / \d", t))
    if not cue:
        return None
    e = re.sub(r"\bsquare root of " + _N, r"sqrt(\1)", t)
    e = re.sub(r"\b(?:multiplied by|times)\b|(?<=\d) ?[x×] ?(?=\d)", " * ", e)
    e = re.sub(r"\bdivided by\b|\bover\b|÷", " / ", e)
    e = re.sub(r"\bplus\b", " + ", e)
    e = re.sub(r"\bminus\b", " - ", e)
    e = re.sub(r"\bto the power of\b|\^|\bto the\b", " ** ", e)
    e = re.sub(r"\bsquared\b", " ** 2", e)
    e = re.sub(r"\bcubed\b", " ** 3", e)
    e = re.sub(_N + r" ?(?:%|percent)", r"(\1 / 100)", e)
    e = re.sub(r"(\d+(?:\.\d+)?)(?:st|nd|rd|th) power", r"\1", e)
    e = " ".join(e.split())
    if not re.fullmatch(r"[\d\s.+\-*/()]*(?:sqrt\([\d.]+\)[\d\s.+\-*/()]*)*", e) or not re.search(r"\d", e):
        return None
    try:
        v = _eval(ast.parse(e, mode="eval"))
    except ZeroDivisionError:
        return "That's dividing by zero, sir. There's no answer to that one."
    except Exception:
        return None
    if isinstance(v, complex) or math.isnan(v) or math.isinf(v):
        return None
    r = _num_fmt(v, money and abs(v - round(v, 2)) < 1e-9)
    return _turn("calc", [f"That's {r}.", f"{r}.", f"It comes to {r}."])


def _math_voice(t: str, raw: str):
    r = calc(raw or t)
    if r is None and raw:
        r = calc(t)
    if r:
        return _r(r, "calculate", {"expression": raw or t})
    return None


# ── conversions ───────────────────────────────────────────────────────────────────────────────────────
_UNITS = {
    "length": {"millimeter": .001, "mm": .001, "centimeter": .01, "cm": .01, "meter": 1, "metre": 1, "m": 1,
               "kilometer": 1000, "kilometre": 1000, "km": 1000, "inch": .0254, "in": .0254, "foot": .3048, "feet": .3048,
               "ft": .3048, "yard": .9144, "yd": .9144, "mile": 1609.344, "mi": 1609.344},
    "mass": {"milligram": 1e-6, "mg": 1e-6, "gram": .001, "g": .001, "kilogram": 1, "kilo": 1, "kg": 1,
             "ounce": .028349523125, "oz": .028349523125, "pound": .45359237, "lb": .45359237, "lbs": .45359237,
             "stone": 6.35029318, "ton": 907.18474, "tonne": 1000},
    "volume": {"milliliter": .001, "millilitre": .001, "ml": .001, "liter": 1, "litre": 1, "l": 1,
               "teaspoon": .00492892, "tsp": .00492892, "tablespoon": .0147868, "tbsp": .0147868, "cup": .236588,
               "fluid ounce": .0295735, "fl oz": .0295735, "pint": .473176, "quart": .946353, "gallon": 3.78541},
    "speed": {"mph": .44704, "miles per hour": .44704, "mile per hour": .44704, "kph": .277778, "kmh": .277778,
              "km h": .277778, "kilometers per hour": .277778, "kilometer per hour": .277778, "meters per second": 1,
              "meter per second": 1, "knot": .514444},
    "data": {"byte": 1, "kilobyte": 1e3, "kb": 1e3, "megabyte": 1e6, "mb": 1e6, "gigabyte": 1e9, "gb": 1e9,
             "terabyte": 1e12, "tb": 1e12},
    "time": {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600, "day": 86400, "week": 604800,
             "year": 31557600},
}
_TEMP = {"c": "c", "celsius": "c", "centigrade": "c", "f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}
_SAY = {"mm": "millimeters", "cm": "centimeters", "m": "meters", "km": "kilometers", "in": "inches", "ft": "feet",
        "yd": "yards", "mi": "miles", "mg": "milligrams", "g": "grams", "kg": "kilograms", "oz": "ounces",
        "lb": "pounds", "lbs": "pounds", "ml": "milliliters", "l": "liters", "tsp": "teaspoons", "tbsp": "tablespoons",
        "fl oz": "fluid ounces", "kph": "km/h", "kmh": "km/h", "km h": "km/h", "kb": "KB", "mb": "MB", "gb": "GB",
        "tb": "TB", "sec": "seconds", "min": "minutes", "hr": "hours", "foot": "feet", "inch": "inches"}


def _unit(u: str):
    u = " ".join((u or "").lower().replace(".", "").replace("/", " ").split())
    u = re.sub(r"^(?:degrees? |°)", "", u)
    u = re.sub(r"^(?:a |an |the )", "", u)
    if u in _TEMP:
        return "temp", _TEMP[u], u
    cands = [u]
    if u.endswith("es"):
        cands.append(u[:-2])
    if u.endswith("s"):
        cands.append(u[:-1])
    cands.append(u.replace("inches", "inch").replace("feet", "foot"))
    for c in cands:
        for kind, table in _UNITS.items():
            if c in table:
                return kind, c, u
    return None


def _plural(name: str, v: float) -> str:
    word = _SAY.get(name, name)
    if word in ("km/h", "KB", "MB", "GB", "TB", "mph"):
        return word
    if abs(v - 1) < 1e-9:
        return {"feet": "foot", "inches": "inch"}.get(word, word[:-1] if word.endswith("s") and word not in ("lbs",) else word)
    if word.endswith(("s", "h")) and word not in ("inch",):
        return word if word.endswith("s") else word + "es"
    return {"foot": "feet", "inch": "inches"}.get(word, word + "s")


def convert(n: float, a: str, b: str):
    ua, ub = _unit(a), _unit(b)
    if not ua or not ub:
        return None
    if ua[0] == "temp" or ub[0] == "temp":
        if ua[0] != ub[0]:
            return None
        c = {"c": lambda x: x, "f": lambda x: (x - 32) * 5 / 9, "k": lambda x: x - 273.15}[ua[1]](n)
        v = {"c": lambda x: x, "f": lambda x: x * 9 / 5 + 32, "k": lambda x: x + 273.15}[ub[1]](c)
        sym = {"c": "°C", "f": "°F", "k": " K"}
        return f"{_num_fmt(round(n, 1))}{sym[ua[1]]} is {_num_fmt(round(v, 1))}{sym[ub[1]]}."
    ka, kb = ua[0], ub[0]
    na, nb = ua[1], ub[1]
    if ka == "mass" and kb == "volume" and na in ("ounce", "oz"):          # "64 ounces in liters" = fluid ounces
        ka, na = "volume", "fl oz"
    if kb == "mass" and ka == "volume" and nb in ("ounce", "oz"):
        kb, nb = "volume", "fl oz"
    if ka != kb:
        return None
    v = n * _UNITS[ka][na] / _UNITS[kb][nb]
    shown = round(v, 2) if abs(v) >= 1 else float(f"{v:.3g}")
    return f"{_num_fmt(n)} {_plural(na, n)} is {_num_fmt(shown)} {_plural(nb, shown)}."


def _convert_voice(t: str, raw: str):
    t = _digits(t.replace("°", " degrees "))
    t = re.sub(r"\bper\b", "per", t)
    m = re.fullmatch(r"(?:convert |what(?:'s| is|s) |how much is |how many )?(?P<f>\d+) ?(?:foot|feet|ft|')(?: and)? ?(?P<i>\d+)"
                     r"(?: ?(?:inches|inch|in|\"))? (?:in|to|into|as) (?P<b>[a-z ]+)", t)
    if m:
        n = int(m.group("f")) * 12 + int(m.group("i"))
        r = convert(n, "inch", m.group("b"))
        if r:
            r = re.sub(r"^\d+ inches", f"{m.group('f')} foot {m.group('i')}", r)
            return _r(r, "calculate", {"expression": t})
    m = re.fullmatch(r"(?:convert |what(?:'s| is|s) |how much is |how many |how tall is )?(?P<n>\d+(?:\.\d+)?) ?(?P<a>[a-z ]+?) "
                     r"(?:in|to|into|as|in to) (?:feet and inches|foot and inches|feet|foot)", t)
    if m and _unit(m.group("a")) and _unit(m.group("a"))[0] == "length" and _unit(m.group("a"))[1] not in ("foot", "feet", "ft"):
        inches = convert(float(m.group("n")), m.group("a"), "inch")
        if inches:
            total = float(m.group("n")) * _UNITS["length"][_unit(m.group("a"))[1]] / .0254
            f, i = int(total // 12), int(round(total % 12))
            if i == 12:
                f, i = f + 1, 0
            return _r(f"{_num_fmt(float(m.group('n')))} {_plural(_unit(m.group('a'))[1], 2)} is {f} foot {i}.", "calculate",
                      {"expression": t})
    m = re.fullmatch(r"(?:convert |what(?:'s| is|s) |how much is |how many |what is )?(?P<n>-?\d+(?:\.\d+)?) ?(?P<a>[a-z ]+?) "
                     r"(?:in|to|into|as|in to) (?P<b>[a-z ]+?)(?: please)?", t)
    if m:
        r = convert(float(m.group("n")), m.group("a"), m.group("b"))
        if r:
            return _r(r, "calculate", {"expression": t})
    m = re.fullmatch(r"how many (?P<b>[a-z ]+?) (?:are |is )?(?:there )?in (?:a |an |one )?(?P<n>\d+(?:\.\d+)?)? ?(?P<a>[a-z ]+)", t)
    if m:
        r = convert(float(m.group("n") or 1), m.group("a"), m.group("b"))
        if r:
            return _r(r, "calculate", {"expression": t})
    return None


# ── lists ─────────────────────────────────────────────────────────────────────────────────────────────
_LIST_ALIAS = {"grocery": "shopping", "groceries": "shopping", "shopping": "shopping", "food": "shopping",
               "to do": "to-do", "todo": "to-do", "to-do": "to-do", "things to do": "to-do", "chore": "chores",
               "chores": "chores", "packing": "packing", "gift": "gift", "gifts": "gift", "christmas": "christmas",
               "christmas gift": "christmas", "birthday": "birthday", "movie": "movies", "movies": "movies",
               "watch": "watch", "reading": "reading", "book": "reading", "books": "reading", "idea": "ideas",
               "ideas": "ideas", "bucket": "bucket", "costco": "costco", "target": "target", "walmart": "walmart",
               "hardware": "hardware", "school supplies": "school supplies", "supplies": "supplies"}
_LAST_LIST = ["shopping"]


def _list_key(name: str, existing: dict | None = None) -> str | None:
    n = " ".join(re.sub(r"\b(?:my|the|our|a)\b", " ", (name or "")).split())
    if not n:
        return _LAST_LIST[0]
    if n in _LIST_ALIAS:
        return _LIST_ALIAS[n]
    if existing and n in existing:
        return n
    return None                                         # an unknown name ("performance list") isn't one of these


def _pretty(name: str) -> str:
    return {"to-do": "To-do list", "shopping": "Shopping list"}.get(name, name[:1].upper() + name[1:] + " list")


def _items_from(text: str) -> list[str]:
    t = (text or "").strip(" .!?")
    if "," in t:
        parts = [p for p in re.split(r"\s*,\s*", t) if p]
        last = re.split(r"\s+(?:and|&)\s+", parts[-1])
        parts = parts[:-1] + last
    else:
        parts = [t]
    out = []
    for p in parts:
        p = re.sub(r"^(?:and|some|a|an|the|more)\s+", "", p.strip(" .!?"))
        if p and len(p) <= 60:
            out.append(p)
    return out


def lists_add(name: str, items: list[str]) -> str:
    with _lock:
        data = _read(LISTS, {})
        key = _list_key(name, data) or (name or "shopping").strip().lower()
        cur = data.setdefault(key, [])
        added = []
        for it in items:
            if it.lower() not in (x.lower() for x in cur):
                cur.append(it)
                added.append(it)
        _write(LISTS, data)
    _LAST_LIST[0] = key
    _list_card(key, quiet=True)
    if not added:
        return f"{items[0][:1].upper() + items[0][1:]} is already on it, sir." if len(items) == 1 else "Those are already on it, sir."
    words = added[0] if len(added) == 1 else ", ".join(added[:-1]) + " and " + added[-1]
    return f"Added {words} to your {_pretty(key).lower()}, sir."


def lists_remove(name: str, item: str, card: bool = True) -> str:
    with _lock:
        data = _read(LISTS, {})
        key = _list_key(name, data) or (name or "").strip().lower()
        cur = data.get(key, [])
        q = (item or "").lower().strip()
        hit = next((x for x in cur if x.lower() == q), None) or next((x for x in cur if q and q in x.lower()), None)
        if not hit:
            return f"{(item or 'That')[:1].upper() + (item or 'that')[1:]} isn't on your {_pretty(key).lower()}, sir."
        cur.remove(hit)
        data[key] = cur
        _write(LISTS, data)
    _LAST_LIST[0] = key
    if card:
        _list_card(key, quiet=True)
    return f"Took {hit} off, sir." + (" That's everything." if not cur else "")


def lists_show(name: str = "") -> str:
    data = _read(LISTS, {})
    key = _list_key(name, data) or (name or "shopping").strip().lower()
    _LAST_LIST[0] = key
    cur = data.get(key, [])
    _list_card(key)
    if not cur:
        return f"Your {_pretty(key).lower()} is empty, sir."
    words = cur[0] if len(cur) == 1 else ", ".join(cur[:-1]) + " and " + cur[-1]
    return f"{len(cur)} thing{'s' if len(cur) != 1 else ''} on your {_pretty(key).lower()}: {words}."


def lists_clear(name: str = "") -> str:
    with _lock:
        data = _read(LISTS, {})
        key = _list_key(name, data) or (name or "shopping").strip().lower()
        n = len(data.get(key, []))
        data[key] = []
        _write(LISTS, data)
    _ui_do("hide_card", "list")
    return f"Cleared your {_pretty(key).lower()}, sir." if n else f"Your {_pretty(key).lower()} was already empty, sir."


def lists_all() -> str:
    data = {k: v for k, v in _read(LISTS, {}).items()}
    if not data:
        return "You don't have any lists yet, sir."
    return "Your lists: " + "; ".join(f"{_pretty(k).lower()} ({len(v)})" for k, v in data.items()) + "."


def _list_card(key: str, quiet: bool = False):
    data = _read(LISTS, {})
    _ui_do("show_card", {"kind": "list", "id": "list", "name": key, "title": _pretty(key),
                         "items": list(data.get(key, [])), "quiet": quiet}, _card_action)


def _list_voice(t: str, raw: str):
    if not re.search(r"\blists?\b|\bfrom the store\b", t):
        return None
    data = _read(LISTS, {})
    rt = " ".join(re.sub(r"[^\w\s,'&-]", " ", (raw or t).lower()).split())   # (commas kept: they split the items)
    rt = re.sub(r"^(?:hey )?(?:jarvis|jervis)[, ]+", "", rt)
    L = r"(?:my |the |our |a )?(?P<n>[a-z][a-z -]{0,24}?)?\s*list"
    m = re.fullmatch(r"(?:can you |please |could you )?(?:add|put|stick|throw|write)(?: down)? (?P<i>.+?) (?:to|on|onto|in) " + L +
                     r"(?: please)?", rt) or \
        re.fullmatch(r"(?:can you |please )?add to " + L + r"[, ]+(?P<i>.+)", rt)
    if m:
        key = _list_key(m.group("n") or "", data)
        items = _items_from(m.group("i"))
        if key is None or not items:
            return None
        return _r(lists_add(key, items), "lists", {"action": "add", "list_name": key, "items": ", ".join(items)})
    m = re.fullmatch(r"(?:can you |please )?(?:take|cross|scratch|strike|tick|check|knock)(?: off)? (?P<i>.+?) (?:off|from|off of) "
                     + L + r"(?: please)?|(?:remove|delete) (?P<i2>.+?) from " + L.replace("?P<n>", "?P<n2>"), rt)
    if m:
        key = _list_key(m.group("n") or m.groupdict().get("n2") or "", data)
        item = (m.group("i") or m.group("i2") or "").strip()
        if key is None or not item:
            return None
        return _r(lists_remove(key, item), "lists", {"action": "remove", "list_name": key, "item": item})
    m = re.fullmatch(r"what(?:'s| is|s) on " + L + r"|(?:read|show|open|pull up|bring up)(?: me)? " + L.replace("?P<n>", "?P<n2>") +
                     r"|what do (?:i|we) need from the store", t)
    if m:
        key = _list_key(m.group("n") or m.groupdict().get("n2") or "", data)
        if key is None:
            return None
        return _r(lists_show(key), "lists", {"action": "show", "list_name": key})
    m = re.fullmatch(r"(?:clear|empty|wipe|reset|delete everything (?:on|from)) " + L + r"(?: out)?", t)
    if m:
        key = _list_key(m.group("n") or "", data)
        if key is None:
            return None
        n = len(data.get(key, []))
        if not n:
            return _r(f"Your {_pretty(key).lower()} is already empty, sir.", "lists", {"action": "clear", "list_name": key})
        from actions import quick_commands
        quick_commands.ask_yes(lambda k=key: lists_clear(k))           # (ask before throwing anything away)
        q = f"Clear all {n} things off your {_pretty(key).lower()}, sir?" if n > 1 else \
            f"Clear your {_pretty(key).lower()}, sir? It has {data[key][0]} on it."
        return (q, q, "lists", {"action": "clear_ask", "list_name": key})
    if re.fullmatch(r"what lists do (?:i|we) have|(?:show|list|read)(?: me)? (?:all )?(?:my |our )?lists", t):
        return _r(lists_all(), "lists", {"action": "all"})
    return None


# ── random ────────────────────────────────────────────────────────────────────────────────────────────
def random_pick(action: str = "coin", options: str = "", low: int = 1, high: int = 100, dice: int = 1, sides: int = 6,
                **_) -> str:
    a = (action or "coin").lower()
    if a in ("coin", "flip", "coin_flip"):
        side = random.choice(["Heads", "Tails"])
        return _turn("coin", [f"{side}.", f"It's {side.lower()}, sir.", f"{side}, sir.", f"{side} it is."]).replace(
            "Heads", side).replace("Tails", side).replace("heads", side.lower()).replace("tails", side.lower())
    if a in ("dice", "die", "roll"):
        dice = max(1, min(10, int(dice or 1)))
        sides = max(2, min(1000, int(sides or 6)))
        rolls = [random.randint(1, sides) for _ in range(dice)]
        if dice == 1:
            return f"You rolled a {rolls[0]}" + (f" on the d{sides}" if sides != 6 else "") + "."
        return f"{', '.join(map(str, rolls[:-1]))} and {rolls[-1]}. That's {sum(rolls)}."
    if a in ("number", "random_number"):
        lo, hi = sorted((int(low if low is not None else 1), int(high if high is not None else 100)))
        return f"{random.randint(lo, hi)}."
    opts = [o.strip() for o in re.split(r"\s*,\s*|\s+or\s+", options or "") if o.strip()]
    if len(opts) < 2:
        return "Give me at least two to pick from, sir."
    pick = random.choice(opts)
    return _turn("pick", [f"{pick[:1].upper() + pick[1:]}.", f"I'd go with {pick}, sir.", f"{pick[:1].upper() + pick[1:]}, sir."])


def _random_voice(t: str, raw: str):
    if re.fullmatch(r"(?:can you |please )?(?:flip|toss) (?:a |the |me a )?coin(?: for me)?|heads or tails|coin (?:flip|toss)|"
                    r"(?:do a )?coin (?:flip|toss)", t):
        return _r(random_pick("coin"), "random_pick", {"action": "coin"})
    d = _digits(t)
    m = re.fullmatch(r"(?:can you |please )?roll (?:a |an |the |me a |some )?(?:(?P<n>\d+) )?(?:dice|die|d ?(?P<s>\d+)s?|"
                     r"(?P<s2>\d+) sided (?:dice|die))(?: for me)?", d)
    if m:
        n = int(m.group("n") or (2 if " dice" in d and not m.group("n") and "a dice" not in d and "the dice" in d else 1))
        s = int(m.group("s") or m.group("s2") or 6)
        return _r(random_pick("dice", dice=n, sides=s), "random_pick", {"action": "dice", "dice": n, "sides": s})
    m = re.fullmatch(r"(?:pick|give me|choose|say|generate)? ?(?:me )?(?:a )?random number(?: (?:between|from) (?P<a>-?\d+) (?:and|to) "
                     r"(?P<b>-?\d+))?|(?:pick|choose|think of) a number(?: (?:between|from) (?P<c>-?\d+) (?:and|to) (?P<e>-?\d+))?", d)
    if m:
        lo = int(m.group("a") or m.group("c") or 1)
        hi = int(m.group("b") or m.group("e") or (10 if "think of" in d else 100))
        return _r(random_pick("number", low=lo, high=hi), "random_pick", {"action": "number", "low": lo, "high": hi})
    rt = " ".join(re.sub(r"[^\w\s,'-]", " ", (raw or t).lower()).split())
    m = re.fullmatch(r"(?:jarvis[, ]+)?(?:pick|choose|decide)(?: (?:one|for me))?(?: between| from)?[,: ]+(?P<o>.+? or .+)", rt) or \
        re.fullmatch(r"(?:jarvis[, ]+)?(?P<o>.+? or .+?)[,]? (?:pick one|you pick|choose one|you choose|pick for me)", rt)
    if m:
        opts = [o for o in re.split(r"\s*,\s*|\s+or\s+", m.group("o")) if o.strip()]
        if 2 <= len(opts) <= 8 and all(len(o.split()) <= 6 for o in opts):
            return _r(random_pick("pick", options=", ".join(opts)), "random_pick", {"action": "pick", "options": ", ".join(opts)})
    return None


# ── weather ───────────────────────────────────────────────────────────────────────────────────────────
_WX_CACHE = {"at": 0.0, "data": None}


def _forecast():
    if _WX_CACHE["data"] and time.time() - _WX_CACHE["at"] < 600:
        return _WX_CACHE["data"]
    import requests
    from actions import weather_report as wr
    cfg = wr._cfg()
    home = cfg.get("home_coords") or {}
    if home.get("lat") is None:
        return None
    unit = (cfg.get("temperature_unit") or "fahrenheit").lower()
    f = unit.startswith("f")
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=6, params={
        "latitude": home["lat"], "longitude": home["lon"], "timezone": "auto", "forecast_days": 3,
        "temperature_unit": "fahrenheit" if f else "celsius", "wind_speed_unit": "mph" if f else "kmh",
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"}).json()
    data = {"r": r, "f": f, "name": home.get("name") or cfg.get("home_city") or "Home"}
    _WX_CACHE.update(at=time.time(), data=data)
    return data


def _weather_voice(t: str, raw: str):
    day = "tomorrow" if re.search(r"\btomorrow\b", t) else "today"
    t2 = re.sub(r"\b(?:today|tomorrow|right now|now|outside|out there|out|later|tonight|this (?:morning|afternoon|evening))\b",
                " ", t)
    t2 = " ".join(t2.split())
    kind = None
    if re.fullmatch(r"(?:what(?:'s| is|s)|how(?:'s| is|s)|what will|what'?ll)(?: the)? weather(?: be)?(?: like)?(?: for)?|"
                    r"(?:the )?weather(?: report| forecast)?|what(?:'s| is|s) it like|(?:what(?:'s| is|s) the )?forecast|"
                    r"how(?:'s| is) it looking", t2):
        kind = "all"
    elif re.fullmatch(r"(?:is it|will it|is it going to|is it gonna|it gonna|gonna|going to|does it look like it'?s going to|"
                      r"should it|could it)(?: be)? (?P<w>rain|raining|snow|snowing|storm|storming)(?: at all)?", t2):
        kind = "snow" if "snow" in t2 else "rain"
    elif re.fullmatch(r"(?:do|will|should) i (?:need|bring|take|wear|grab) (?:an? |my )?(?:jacket|coat|hoodie|sweater)", t2):
        kind = "jacket"
    elif re.fullmatch(r"(?:do|will|should) i (?:need|bring|take|grab) (?:an? |my )?umbrella", t2):
        kind = "rain"
    elif re.fullmatch(r"how (?:cold|hot|warm|chilly) is it|what(?:'s| is|s) the temp(?:erature)?|how many degrees is it|"
                      r"is it (?:cold|hot|warm|chilly|freezing)", t2):
        kind = "temp"
    if not kind:
        return None
    try:
        data = _forecast()
    except Exception as e:
        return _r(f"I couldn't reach the weather service just now, sir.", "weather_report", {})
    if not data:
        return None                                       # no home set: the AI asks where
    from actions import weather_report as wr
    r, f = data["r"], data["f"]
    cur, d = r.get("current") or {}, r.get("daily") or {}
    i = 1 if day == "tomorrow" else 0
    try:
        hi, lo = round(d["temperature_2m_max"][i]), round(d["temperature_2m_min"][i])
        rain = int(d["precipitation_probability_max"][i] or 0)
        code = d["weather_code"][i]
    except Exception:
        return None
    now_t, feels = round(cur.get("temperature_2m", 0)), round(cur.get("apparent_temperature", 0))
    cond_now = wr.WMO.get(cur.get("weather_code"), "mixed")
    cond_day = wr.WMO.get(code, "mixed")
    deg = "°"
    if kind == "all":
        if day == "today":
            s = (f"It's {now_t}{deg} and {cond_now}, sir. High of {hi}, low of {lo}" +
                 (f", {rain}% chance of rain." if rain >= 10 else "."))
        else:
            s = f"Tomorrow: {cond_day}, high of {hi}, low of {lo}" + (f", {rain}% chance of rain." if rain >= 10 else ".")
    elif kind == "rain":
        when = "tomorrow" if day == "tomorrow" else "today"
        if rain >= 60:
            s = f"Likely, sir. {rain}% chance of rain {when}."
        elif rain >= 25:
            s = f"Possibly, sir. {rain}% chance {when}."
        else:
            s = f"Shouldn't, sir. {rain}% chance {when}."
        if "umbrella" in t:
            s = ("Yes, sir. " if rain >= 40 else "No need, sir. ") + f"{rain}% chance of rain {when}."
    elif kind == "snow":
        snowy = code in (71, 73, 75, 77, 85, 86)
        when = "tomorrow" if day == "tomorrow" else "today"
        s = (f"Looks like it, sir: {cond_day} {when}." if snowy else
             f"No snow in the forecast {when}, sir. {cond_day[:1].upper() + cond_day[1:]}, low of {lo}.")
    elif kind == "jacket":
        cold = (feels if day == "today" else lo) < (55 if f else 13)
        if day == "today":
            s = ("Yes, sir. " if cold else "You should be fine without one, sir. ") + f"It's {now_t}{deg}, feels like {feels}."
        else:
            s = ("Yes, sir. " if cold else "Probably not, sir. ") + f"Tomorrow's low is {lo}{deg}, high {hi}."
    else:
        s = f"It's {now_t}{deg} out, sir" + (f", feels like {feels}." if abs(feels - now_t) >= 3 else ".")
    _ui_do("show_card", {"kind": "weather", "id": "weather", "title": data["name"],
                         "big": f"{now_t}{deg}" if day == "today" else f"{hi}{deg}",
                         "sub": (cond_now if day == "today" else f"Tomorrow, {cond_day}").capitalize(),
                         "line": f"H {hi}{deg}   L {lo}{deg}   Rain {rain}%"}, None)
    return _r(s, "weather_report", {"time": day})


# ── calendar ──────────────────────────────────────────────────────────────────────────────────────────
_DAYS = r"today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|this week"


def _calendar_voice(t: str, raw: str):
    if not re.search(r"\b(?:calendar|schedule|agenda|meetings?|events?|plans|anything (?:on|planned|scheduled))\b", t):
        return None
    m = re.fullmatch(r"what(?:'s| is|s) (?:on )?(?:my )?(?:calendar|schedule|agenda)(?: look like)?(?: for| on)?(?: (?P<d>" + _DAYS + r"))?|"
                     r"what(?:'s| is|s| do i have) on (?:my )?(?:calendar|schedule|agenda)(?: for| on)?(?: (?P<d2>" + _DAYS + r"))?|"
                     r"(?:read|show|check)(?: me)? (?:my )?(?:calendar|schedule|agenda)(?: for| on)?(?: (?P<d3>" + _DAYS + r"))?|"
                     r"do i have (?:anything|any (?:meetings|events|plans)) (?:on |planned |scheduled )?(?:for |on )?"
                     r"(?P<d4>" + _DAYS + r")|what (?:meetings|events|plans) do i have(?: (?P<d5>" + _DAYS + r"))?", t)
    nxt = re.fullmatch(r"what(?:'s| is|s) (?:my )?next (?:meeting|event|thing on my calendar)|what(?:'s| is|s) next on my "
                       r"(?:calendar|schedule)|when(?:'s| is) my next (?:meeting|event)", t)
    if not m and not nxt:
        return None
    try:
        from actions import gcal
        if not gcal.connected():
            return None                                  # (not connected: the AI says how to connect it)
        if nxt:
            return _r(gcal.calendar("next"), "calendar", {"action": "next"})
        day = next((g for g in m.groups() if g), "today")
        return _r(gcal.calendar("list", day), "calendar", {"action": "list", "day": day})
    except Exception as e:
        print(f"[Everyday] calendar: {e}")
        return None


# ── the PC: lock, sleep, shut down later, Do Not Disturb ──────────────────────────────────────────────
_PC = r"(?:my |the |this )?(?:pc|computer|laptop|desktop|machine)"


def _pc_voice(t: str, raw: str):
    from actions import direct_control
    if re.fullmatch(r"(?:can you |please )?lock (?:my |the )?(?:pc|computer|laptop|desktop|screen|windows)(?: up| now)?(?: please)?|"
                    r"lock (?:it|everything) up|lock up (?:my |the )?(?:pc|computer)", t):
        return _r("Locked." if direct_control.power("lock") == "Locked." else "Windows refused to lock.", "power",
                  {"action": "lock"}, spoken=None)
    if re.fullmatch(r"(?:can you |please )?(?:put|send) " + _PC + r" to sleep(?: now)?(?: please)?|(?:sleep|hibernate) " + _PC +
                    r"|" + _PC.replace("(?:my |the |this )?", "") + r" (?:go to )?sleep(?: now)?", t):
        return _r(direct_control.power("sleep"), "power", {"action": "sleep"}, spoken=None)
    m = re.fullmatch(r"(?:can you |please )?(?P<v>shut down|shutdown|shut off|turn off|power off|power down|restart|reboot) " + _PC +
                     r"(?: (?:in|after) (?P<d>.+?))?(?: please)?", t)
    if m:
        restart = m.group("v") in ("restart", "reboot")
        if REMOTE[0]():
            return _r("Sir, you told me never to do that from your phone.", "power", {"action": "refused_phone"})
        secs = _seconds(m.group("d")) if m.group("d") else 10
        if m.group("d") and secs <= 0:
            return None
        secs = int(max(10, min(secs, 86400)))
        what = "Restart" if restart else "Shut down"

        def go(secs=secs, restart=restart, what=what):
            r = direct_control.power("restart" if restart else "shutdown", delay_seconds=secs)
            if secs >= 60:
                try:
                    import timers
                    timers.power_ring(secs, what)
                except Exception:
                    pass
                return f"{what} in {_span(secs)}, sir. Say cancel shutdown to stop it."
            return r
        from actions import quick_commands
        quick_commands.ask_yes(go)
        when = f" in {_span(secs)}" if m.group("d") else ""
        q = f"{what} the PC{when}, sir?"
        return (q, q, "power", {"action": "ask"})
    if re.fullmatch(r"(?:cancel|abort|stop|undo)(?: the| my)? (?:shut ?down|shut off|restart|reboot)|don'?t (?:shut down|restart|"
                    r"turn off) (?:the |my )?(?:pc|computer)|never ?mind (?:the )?(?:shut ?down|restart)", t):
        import timers
        timers.drop_power_ring()
        direct_control.power("cancel")
        return _r("Shutdown cancelled, sir.", "power", {"action": "cancel"})
    return None


def _dnd_voice(t: str, raw: str):
    if "discord" in t:
        return None
    import dnd
    m = re.fullmatch(r"(?:can you |please )?(?:turn on|switch on|enable|start|put on|go into|go on|set)?\s*(?:me (?:on|to) )?(?:do not "
                     r"disturb|dnd)(?: mode)?(?: on)?(?: for (?P<d>.+?))?(?: please)?|"
                     r"(?:silence|mute|turn off|pause|block) (?:my |all |all my |the )?notifications(?: for (?P<d2>.+?))?(?: please)?|"
                     r"no (?:more )?notifications(?: for (?P<d3>.+))?", t)
    if m and t.strip() != "dnd":
        d = m.group("d") or m.group("d2") or m.group("d3") or ""
        if d and not _seconds(d):
            return None
        r = dnd.silence("on", d)
        return _r(r, "silence_notifications", {"action": "on", "duration": d})
    if re.fullmatch(r"(?:turn off|switch off|disable|end|stop|cancel|exit|leave|come out of) (?:do not disturb|dnd)"
                    r"(?: mode)?|(?:do not disturb|dnd) off|(?:unsilence|unmute|turn on|turn back on) (?:my )?notifications"
                    r"(?: back on| again)?|notifications back on|turn (?:my )?notifications back on", t):
        return _r(dnd.silence("off"), "silence_notifications", {"action": "off"})
    return None


# ── the instant router (quick_commands calls this) ────────────────────────────────────────────────────
_ORDER = (_alarm_voice, _timer_voice, _reminder_voice, _stopwatch_voice, _dates_voice, _convert_voice, _math_voice,
          _list_voice, _random_voice, _weather_voice, _calendar_voice, _pc_voice, _dnd_voice)


def instant(t: str, raw: str = ""):
    """(log_text, spoken_or_None, tool, args) if this is one of the everyday asks, else None. Never raises."""
    if not t:
        return None
    for fn in _ORDER:
        try:
            r = fn(t, raw or "")
        except Exception as e:
            print(f"[Everyday] {fn.__name__}: {e}")
            r = None
        if r:
            return r
    return None


# ── start-up ──────────────────────────────────────────────────────────────────────────────────────────
def setup(ui, notice):
    global _ui, _notice, _started
    _ui, _notice = ui, notice
    try:
        s = _sw()
        if s:
            _sw_ring(s)                                  # the stopwatch survives a restart
    except Exception as e:
        print(f"[Everyday] stopwatch: {e}")
    if not _started:
        _started = True
        threading.Thread(target=_alarm_loop, daemon=True, name="alarms").start()
        print("[Everyday] alarms on")


# ── tools for the AI (any wording) ────────────────────────────────────────────────────────────────────
def alarm(action: str = "set", time: str = "", label: str = "", repeat: str = "", minutes: float = 10, **_) -> str:
    a = (action or "set").lower()
    if a in ("list", "status", "what"):
        return alarm_list()
    if a in ("cancel", "delete", "remove", "clear"):
        return alarm_cancel(time or label)
    if a in ("stop", "dismiss", "off"):
        return alarm_stop()
    if a == "snooze":
        return alarm_snooze(minutes or 10)
    return alarm_set(time, label, repeat, wake="morning" in (time or "").lower())


def calculate(expression: str = "", **_) -> str:
    e = expression or ""
    r = _convert_voice(" ".join(re.sub(r"[^\w\s.%'-]", " ", e.lower()).split()), e)
    if r:
        return r[0]
    r = calc(e if re.match(r"(?i)\s*(?:what|calculate|how much)", e) else "calculate " + e)
    return r or "I couldn't work that one out, sir."


def lists(action: str = "show", list_name: str = "", items: str = "", item: str = "", **_) -> str:
    a = (action or "show").lower()
    name = list_name or ""
    if a in ("add", "put"):
        its = _items_from(items or item)
        return lists_add(name or "shopping", its) if its else "What should I add, sir?"
    if a in ("remove", "delete", "tick", "cross_off"):
        return lists_remove(name, item or items)
    if a in ("clear", "empty"):
        return lists_clear(name)
    if a in ("all", "lists"):
        return lists_all()
    return lists_show(name)


TOOLS = {"alarm": alarm, "stopwatch": stopwatch, "calculate": calculate, "lists": lists, "random_pick": random_pick}
DECLARATIONS = [
    {"name": "alarm",
     "description": ("Alarms that ring on the PC with a chime and a card (Snooze / Stop), and survive a restart. "
                     "action 'set' (default) with time ('7am', '6:30', 'tomorrow at 7', 'in 8 hours'), optional label "
                     "and repeat ('daily', 'weekdays', 'weekends'); 'list'; 'cancel' (time or label = which, 'all' for "
                     "all); 'stop' / 'snooze' (minutes) the one ringing. For a countdown use timer; for a note at a "
                     "time use reminder."),
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "description": "set | list | cancel | stop | snooze"},
         "time": {"type": "string", "description": "when, e.g. '7am', '6:30 tomorrow', 'in 8 hours'"},
         "label": {"type": "string", "description": "optional, e.g. 'gym'"},
         "repeat": {"type": "string", "description": "'' | daily | weekdays | weekends"},
         "minutes": {"type": "number", "description": "snooze length (default 10)"}}, "required": []}},
    {"name": "stopwatch",
     "description": "A stopwatch shown on screen as a ring that counts up. action start | stop | resume | lap | reset | status.",
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "description": "start | stop | resume | lap | reset | status"}}, "required": []}},
    {"name": "calculate",
     "description": ("Exact maths and unit conversions on the PC: percentages, tips, splitting a bill, + - x /, powers, "
                     "square roots; length, weight, volume, speed, temperature, data, time units. expression = what "
                     "they asked, e.g. '15% of 80', '64 oz in liters', '340 split 4 ways'."),
     "parameters": {"type": "object", "properties": {
         "expression": {"type": "string", "description": "the sum or conversion, in words or symbols"}},
         "required": ["expression"]}},
    {"name": "lists",
     "description": ("The user's own lists kept on the PC (shopping, to-do, packing, gifts…), shown in a card where items "
                     "can be ticked off. action add (items = comma-separated) | remove (item) | show | clear | all; "
                     "list_name defaults to shopping. Clearing a whole list: confirm with the user first."),
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "description": "add | remove | show | clear | all"},
         "list_name": {"type": "string", "description": "e.g. shopping, to-do, packing"},
         "items": {"type": "string", "description": "for add: 'milk, eggs, bread'"},
         "item": {"type": "string", "description": "for remove: one item"}}, "required": []}},
    {"name": "random_pick",
     "description": ("Fair random choices: action coin (flip a coin) | dice (dice = how many, sides) | number (low, high) "
                     "| pick (options = 'pizza, tacos, sushi'). Use it rather than choosing yourself."),
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "description": "coin | dice | number | pick"},
         "options": {"type": "string"}, "low": {"type": "integer"}, "high": {"type": "integer"},
         "dice": {"type": "integer"}, "sides": {"type": "integer"}}, "required": []}},
]
