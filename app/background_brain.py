"""BACKGROUND BRAIN — background_brain.py (brain.py is his memory vault, a different thing) (Nov 15, asked for by the owner): Jarvis keeps an eye on the PC by himself and decides what's
worth doing, without waiting to be talked to. It's built ON Self-Awareness (what he knows about himself) — this is
him using that on his own.

How it works
  1. SENSES (free, every 15 s): what's in front, what's open, what's playing, a game, fullscreen, how long since the
     mouse/keyboard moved, windows that stopped responding, problems (no internet, extension off, PC locked…), and
     what he did on his own lately (self_aware's diary).
  2. A CHEAP FILTER (free): only real changes count as events (an app closed or froze, a film started, he came back
     from being away, a problem appeared, a game ended…). Nothing new = nothing sent anywhere. At most one look
     every 90 s, plus a calm check-in once an hour while you're at the PC.
  3. THE DECISION (costs a little): the events + the situation go to the fastest Claude model, which answers with
     JSON: usually "nothing"; sometimes an action and why, or one line to say.
  4. ACTIONS, sorted by size:
       small (does it alone, then mentions it only if it matters): reopen an app, keep the screen awake, set the
         volume, pause / play media
       big (closing an app, changing one of his settings): "Ask first" ON (the default) -> he asks you once, and
         "yes" does it; "Ask first" OFF -> he does it and tells you what and why.
     Anything else isn't his to do from the background. Settings still go through Self-Awareness's rules (a reason,
     never one you changed in the last 60 days, never the suggest-only ones).
  5. MONEY: every decision's cost is counted (config/brain_spend.json). Over the daily cap ($1 unless changed) he
     stops thinking in the background until tomorrow. If the key stops working, he pauses for an hour and tries
     again. Either way he simply works the way he did before — nothing breaks.

STEP 2 (Nov 15, "he IS the background"): while it's on, the parts stop deciding by themselves and report to him:
  * AUTO-LOCK: no timer of its own any more — when the lock time is reached it tells him, and HE decides whether to
    lock (a film, a game, it's 2am and you're away…). He's asked again every 10 more idle minutes.
  * EVERYTHING HE'D SAY ON HIS OWN (suggestions, warnings, heads-ups, offers) comes to him first: say it now, wait,
    or skip it. Things you set up yourself (timers, reminders, scheduled jobs, answers to what you asked) always go
    straight through.
  * MORE SENSES: new notifications (Discord messages and the like) and new errors in his own log.
  * BACKUP: off, over the cap, or the AI not answering -> every part goes straight back to its old rule (a held line
    is said, a pending lock is decided by the old auto-lock rule). Nothing is ever lost or stuck: a line nobody
    decided about within 5 minutes is said anyway.

Off by default (tray -> Settings -> Experimental mode -> Background thinking). Friend builds: there too, off, with
the cost warning (it spends from the key that's set up).
Config keys (config/api_keys.json): background_brain, brain_ask_first, brain_daily_cap.
"""
from __future__ import annotations

import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
SPEND = BASE / "config" / "brain_spend.json"
LOG = BASE / "config" / "brain_log.jsonl"

RUN = [None]       # main: _execute_tool(name, args)
SAY = [None]       # main: notice(text, question=False, note="", key=...)
BUSY = [lambda: False]

DEFAULT_CAP = 1.00
MIN_GAP = 90                     # seconds between looks (events wait and go together)
HEARTBEAT = 3600                 # a calm check-in this often while you're at the PC
PRICES = {"haiku": (2.0, 10.0), "sonnet": (3.0, 15.0)}    # $ per million tokens in/out — on the HIGH side on
#                                 purpose (so the cap is never under-counted); anything else: (5, 25)
SMALL = {"open_app", "volume", "media_now", "keep_awake", "lock_pc"}
BIG = {"close_app", "jarvis_settings"}

_lock = threading.Lock()
_events: list = []
_held: list = []                 # lines his parts wanted to say, waiting for his decision
_pending_lock = {"idle": 0.0, "at": 0.0}     # auto-lock time reached, waiting for his decision
LOCK = [None]                    # session_guard: lock_now(reason)
OLD_LOCK_RULE = [None]           # session_guard: the old rule (lock unless a film / game is on)
SAY_EXEMPT = {"timers", "reminders", "scheduled", "claude_handoff", "pc_files", "direct_control", "quick_commands",
              "voice_io", "main", "update", "phone_link", "system_lock", "session_guard", "tasks", "verify",
              "research", "brain", "background_brain"}     # (things you asked for: never held)
_state = {"prev": None, "last_call": 0.0, "last_beat": 0.0, "paused_until": 0.0, "started": False}


# ── settings ────────────────────────────────────────────────────────────────────────────────────────────────────
def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(key: str, value):
    d = json.loads(CFG.read_text(encoding="utf-8"))      # (never writes over a config it can't read)
    d[key] = value
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")


def enabled() -> bool:
    try:
        import no_ai
        if no_ai.on():
            return False                                # (Nov 18: No AI mode: no background thinking either)
    except Exception:
        pass
    return bool(_cfg().get("background_brain", False))


def ask_first() -> bool:
    return _cfg().get("brain_ask_first", True) is not False


def cap() -> float:
    try:
        own = max(0.05, float(_cfg().get("brain_daily_cap", DEFAULT_CAP)))
    except Exception:
        own = DEFAULT_CAP
    try:                                                  # (Nov 16: inside an AI budget it gets a fair share)
        import budget
        return budget.background_cap(own)
    except Exception:
        return own


def _power_normal() -> bool:
    try:
        import power
        return power.mode() == "normal"
    except Exception:
        return True


def in_charge() -> bool:
    """Is he making the calls right now? (on, under the cap, the AI answering, not in performance / sleep mode)"""
    return enabled() and _power_normal() and not over_budget() and time.time() >= _state["paused_until"]


def hold_line(text: str, question: bool = False, note: str = "", key: str = "") -> bool:
    """A part wants to say something on its own. True = he'll decide (held); False = say it the old way."""
    base = (key or "").split(":")[0]
    if base in SAY_EXEMPT or key in SAY_EXEMPT or not in_charge():
        return False
    with _lock:
        _held.append({"id": int(time.time() * 1000) % 10_000_000, "text": text, "question": question,
                      "note": note, "key": key, "at": time.time(), "later_until": 0.0, "laters": 0})
    return True


def lock_time(idle_s: float) -> bool:
    """Auto-lock's time is up. True = he'll decide; False = use the old rule."""
    if not in_charge():
        return False
    _pending_lock.update(idle=idle_s, at=time.time())
    return True


def _say_held(h: dict):
    _say(h["text"], question=h["question"], note=h["note"], key=h["key"] or "brain")


def _release_all(why: str):
    """Backup: everything waiting on him goes back to the old way at once."""
    with _lock:
        held, _held[:] = list(_held), []
    for h in held:
        _say_held(h)
    if _pending_lock["at"]:
        _pending_lock.update(idle=0.0, at=0.0)
        try:
            if OLD_LOCK_RULE[0]:
                OLD_LOCK_RULE[0]()
        except Exception as e:
            print(f"[Brain] old lock rule: {e}")
    if held:
        print(f"[Brain] ↩ {len(held)} line(s) said the old way ({why})")


def set_on(on: bool) -> str:
    _write("background_brain", bool(on))
    _record("background thinking " + ("switched on" if on else "switched off"))
    if not on:
        _release_all("switched off")
    if on:
        start()
        return (f"Background thinking is on. I'll keep an eye on things and spend at most ${cap():.2f} a day doing "
                f"it.")
    return "Background thinking is off. I'll only act when you talk to me."


def set_ask_first(on: bool) -> str:
    _write("brain_ask_first", bool(on))
    return ("I'll ask before doing anything big on my own." if on else
            "I won't ask any more: I'll do big things myself and tell you what I did and why.")


# ── money ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _today() -> str:
    return datetime.date.today().isoformat()


def spend() -> dict:
    try:
        d = json.loads(SPEND.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    if d.get("day") != _today():
        d = {"day": _today(), "usd": 0.0, "calls": 0, "acted": 0, "month": d.get("month", {})}
    return d


def _add_spend(usd: float, acted: int = 0):
    d = spend()
    d["usd"] = round(d.get("usd", 0) + usd, 5)
    d["calls"] = d.get("calls", 0) + 1
    d["acted"] = d.get("acted", 0) + acted
    m = d.setdefault("month", {})
    key = _today()[:7]
    m[key] = round(m.get(key, 0) + usd, 5)
    for k in sorted(m)[:-3]:                              # (keep three months)
        m.pop(k, None)
    try:
        SPEND.write_text(json.dumps(d, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[Brain] couldn't save spend: {e}")


def _cost(model: str, usage) -> float:
    try:                                                  # (Nov 16: the real price list lives in budget.py)
        import budget
        return budget.cost(model, usage)
    except Exception:
        pass
    m = (model or "").lower()
    pin, pout = next((v for k, v in PRICES.items() if k in m), (5.0, 25.0))
    i = (getattr(usage, "input_tokens", 0) or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0) * 1.25 \
        + (getattr(usage, "cache_read_input_tokens", 0) or 0) * 0.1
    o = getattr(usage, "output_tokens", 0) or 0
    return (i * pin + o * pout) / 1_000_000


def over_budget() -> bool:
    c = cap()
    return c <= 0 or spend().get("usd", 0) >= c


# ── diary ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _record(what: str, detail: str = ""):
    try:
        import self_aware
        self_aware.record(what, detail)
    except Exception:
        pass


def _log(entry: dict):
    entry = {"at": time.time(), **entry}
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        lines = LOG.read_text(encoding="utf-8").splitlines()
        if len(lines) > 400:
            LOG.write_text("\n".join(lines[-300:]) + "\n", encoding="utf-8")
    except Exception:
        pass


def recent_log(n: int = 10) -> list:
    try:
        rows = [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines() if x.strip()]
    except Exception:
        return []
    return rows[-n:]


# ── 1. senses ───────────────────────────────────────────────────────────────────────────────────────────────────
def _sense() -> dict:
    s = {"apps": set(), "frozen": set(), "front": "", "playing": False, "fullscreen": False, "game": "",
         "idle": 0.0, "problems": [], "music": "", "notes": [], "errors": []}
    try:
        import awareness
        snap = awareness.snapshot()
        for w in snap.get("windows") or []:
            lab = awareness._app_label(w.get("proc", ""), w.get("title", ""))
            if lab and lab != "JarvisMK":
                s["apps"].add(lab)
                if "(Not Responding)" in (w.get("title") or ""):
                    s["frozen"].add(lab)
        t, p = snap.get("focused") or ("", "")
        s["front"] = awareness._app_label(p, t) if (t or p) else ""
        s["game"] = snap.get("game") or ""
        s["music"] = snap.get("playing") or ""
    except Exception:
        pass
    try:
        import session_guard as sg
        s["idle"] = sg._idle_seconds()
        s["playing"] = sg._media_playing()
        s["fullscreen"] = sg._fullscreen()
    except Exception:
        pass
    try:
        import self_aware
        s["problems"] = self_aware.problems()
    except Exception:
        pass
    try:                                                  # new notifications (Discord messages and the like)
        import notifications
        s["notes"] = [(n["t"], n["app"], n["title"], n.get("body", "")) for n in notifications.recent(5, 8)]
    except Exception:
        s["notes"] = []
    s["errors"] = _new_errors()
    return s


_err_pos = [None]


def _new_errors() -> list[str]:
    """New error lines in his own log since the last look (the last line of each traceback)."""
    f = BASE / "jarvis_errors.txt"
    try:
        size = f.stat().st_size
    except Exception:
        return []
    if _err_pos[0] is None or size < _err_pos[0]:
        _err_pos[0] = size
        return []
    if size == _err_pos[0]:
        return []
    with open(f, "rb") as fh:
        fh.seek(max(_err_pos[0], size - 20000))
        chunk = fh.read().decode("utf-8", "replace")
    _err_pos[0] = size
    lines = [ln.strip() for ln in chunk.splitlines() if re.match(r"^[A-Za-z_.]*(Error|Exception)\b.*:", ln.strip())]
    return list(dict.fromkeys(lines))[-3:]


# ── 2. the cheap filter ─────────────────────────────────────────────────────────────────────────────────────────
def _changes(prev: dict | None, now: dict) -> list[str]:
    """What's different enough to be worth a look. Free: no AI."""
    if prev is None:
        return []
    ev = []
    for a in sorted(now["frozen"] - prev["frozen"]):
        ev.append(f"{a} stopped responding")
    gone = {a for a in prev["apps"] - now["apps"] if not _NOISE.search(a)}
    for a in sorted(gone)[:4]:
        crashed = a in prev["frozen"]
        ev.append(f"{a} closed" + (" (it had stopped responding)" if crashed else ""))
    if now["game"] != prev["game"]:
        ev.append(f"game started: {now['game']}" if now["game"] else f"game ended: {prev['game']}")
    if now["playing"] != prev["playing"]:
        ev.append("something started playing (video / audio)" if now["playing"] else "playback stopped")
    if now["fullscreen"] != prev["fullscreen"] and not _NOISE.search(now["front"] or ""):
        ev.append(f"{now['front'] or 'a window'} went fullscreen" if now["fullscreen"] else "left fullscreen")
    if prev["idle"] < 600 <= now["idle"]:
        ev.append("they've been away from the mouse and keyboard for 10 minutes")
    if prev["idle"] >= 600 and now["idle"] < 30:
        ev.append(f"they're back after about {int(prev['idle'] // 60)} minutes away")
    for p in now["problems"]:
        if p not in prev["problems"]:
            ev.append(f"problem: {p}")
    for p in prev["problems"]:
        if p not in now["problems"]:
            ev.append(f"fixed: {p}")
    seen = {n[0] for n in prev.get("notes", [])}
    for t, app, title, body in now.get("notes", []):
        if t not in seen:
            ev.append(f"notification from {app}: {title} — {body[:100]}")
    for e in now.get("errors", []):
        ev.append(f"error in your own log: {e[:160]}")
    return ev


# Nov 15, from his first evening with it on (67 looks): most looks were for nothing — Snipping Tool / the NVIDIA
# overlay / File Explorer coming and going, windows going in and out of fullscreen, apps he closed himself.
# Those tools are ignored; fullscreen changes and plain closes wait for a quieter moment (5 min between looks).
_NOISE = re.compile(r"snipping ?tool|nvidia (?:overlay|share)|file explorer|^explorer$|winrar|7-?zip|searchapp|"
                    r"^search$|task manager|^settings$|steamwebhelper|crash ?handler", re.I)
_LOW = ("notification from", "left fullscreen")


def _is_low(e: str) -> bool:
    return e.startswith(_LOW) or e.endswith(" went fullscreen") or (e.endswith(" closed") and "responding" not in e)


def _situation(s: dict) -> str:
    bits = [f"time: {datetime.datetime.now():%A %H:%M}",
            f"in front: {s['front'] or 'nothing'}" + (" (fullscreen)" if s["fullscreen"] else ""),
            "open: " + (", ".join(sorted(s["apps"]))[:500] or "nothing")]
    if s["game"]:
        bits.append(f"game: {s['game']}")
    if s["music"]:
        bits.append(f"Spotify: {s['music']}")
    bits.append("media playing: " + ("yes" if s["playing"] else "no"))
    bits.append(f"away from keyboard: {int(s['idle'] // 60)} min" if s["idle"] >= 60 else "at the keyboard")
    if s["problems"]:
        bits.append("problems: " + "; ".join(s["problems"]))
    return "\n".join(bits)


# ── 3. the decision ─────────────────────────────────────────────────────────────────────────────────────────────
SYSTEM = """You are the background mind of JARVIS, a voice assistant living on ONE person's Windows PC. Nobody is
talking to you right now: you're glancing at what changed and deciding if anything is worth doing.

YOUR PURPOSE: make this PC the best it can be for HIM. Not busy work. Most of the time the right answer is to do
nothing — he hates being interrupted for no reason, and he's in charge. Act when it clearly helps him (an app he was
using crashed, a frozen app is blocking him, something is about to go wrong) and stay out of the way otherwise.
These are recommendations to weigh, not rules: use judgement.

WHAT YOU CAN DO (only these):
  small — you may do these yourself:
    open_app {"app_name": "..."}                 reopen an app that CRASHED (only works if Windows reported the crash)
    volume {"action": "set", "level": 0-100}     e.g. turn down something blaring when he's away
    media_now {"action": "pause"|"play", "app": "..."}
    keep_awake {}                                keep the screen from sleeping (a film, a long download)
    lock_pc {}                                   ONLY when asked about AUTO-LOCK TIME: lock the PC
  big — these change things he may care about:
    close_app {"app_name": "..."}                e.g. an app frozen for minutes
    jarvis_settings {"action": "set", "name": "...", "value": ..., "why": "..."}   one of your own settings
You can also just say ONE short line (a heads-up worth hearing), or nothing.

NEVER: close or reopen something he closed himself on purpose (an app closing on its own is different from him
closing it — if you can't tell, do nothing), act during a game or film unless something is broken, repeat an action
you already took recently (see YOUR RECENT DECISIONS), or say something just to be chatty. The browser extension
disconnecting when the browser closes is normal, not a sign of a crash.

YOU ARE THE ONE DECIDING for his parts: when YOUR PARTS WANT TO SAY something (offers, warnings, heads-ups), decide
for each: "say" (worth hearing now), "later" (good, but not now: a game, a film, he's away, it's late — give
minutes), or "skip" (not worth it). Never reword them. When AUTO-LOCK TIME comes, you decide whether to lock.
Notifications are for awareness: almost never act on one (he'll read his own messages).

Reply with JSON only:
{"think": "<one short line: what you notice>", "actions": [{"tool": "...", "args": {...}, "why": "<short>"}],
 "notices": [{"id": 123, "do": "say"|"later"|"skip", "minutes": 30}],
 "say": "<one short line to say out loud, or empty>"}
"actions" is usually []. "say" is usually "". "notices" only for the ids you were given. Speak to him as "sir", British, dry; no slang, no emojis."""


def _call(prompt: str):
    """One decision. Returns (parsed dict or None, cost)."""
    import claude_client as cc
    model = cc.fast_model()
    resp = cc.anthropic_client().messages.create(
        model=model, max_tokens=600, system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        extra_body=cc.least_thinking(model))
    usd = _cost(model, getattr(resp, "usage", None))
    return cc._parse_json(cc.text_of(resp)), usd


def _think(events: list[str], s: dict, beat: bool = False):
    past = [f"- {datetime.datetime.fromtimestamp(r['at']):%H:%M} {r.get('summary', '')}" for r in recent_log(8)]
    diary = []
    try:
        import self_aware
        diary = [f"- {r.get('what', '')}: {str(r.get('detail', ''))[:80]}" for r in self_aware.recent(2, 6)]
    except Exception:
        pass
    with _lock:
        ready = [h for h in _held if h["later_until"] <= time.time()]
    asks = ""
    if _pending_lock["at"]:
        asks += (f"\n\nAUTO-LOCK TIME: no mouse or keyboard for {int(_pending_lock['idle'] // 60)} min (his auto-lock "
                 f"setting). Decide: lock_pc, or leave it unlocked (a film, a game, music he's listening to from the "
                 f"sofa, a download…). If you leave it, you'll be asked again in 10 minutes.")
    if ready:
        asks += ("\n\nYOUR PARTS WANT TO SAY (decide each: say / later / skip):\n" +
                 "\n".join(f"- id {h['id']} [{h['key'] or 'misc'}] " + ("(a question) " if h["question"] else "") +
                            f"\"{h['text'][:200]}\"" for h in ready))
    prompt = ("WHAT JUST CHANGED:\n" + ("\n".join(f"- {e}" for e in events) if events else
                                         ("- nothing new" if asks else
                                          "- nothing in particular (a routine hourly check-in)")) + asks +
              "\n\nRIGHT NOW:\n" + _situation(s) +
              "\n\nYOUR RECENT DECISIONS:\n" + ("\n".join(past) or "- none today") +
              "\n\nWHAT YOU DID ON YOUR OWN LATELY:\n" + ("\n".join(diary) or "- nothing") +
              f"\n\nASK FIRST: {'ON — big actions get asked about' if ask_first() else 'OFF — you may do big ones'}")
    try:
        out, usd = _call(prompt)
    except Exception as e:
        msg = str(e)
        _state["paused_until"] = time.time() + 3600          # (no key / no credit / offline: try again in an hour)
        print(f"[Brain] ⚠ couldn't think ({msg[:120]}) — back to normal for an hour")
        _log({"summary": "couldn't think (the AI didn't answer) — paused for an hour", "error": msg[:200]})
        _release_all("the AI didn't answer")
        return None
    acted = _act(out or {}, events)
    _decide_held(out or {}, ready)
    if _pending_lock["at"]:                              # (he looked and chose not to lock: ask again in 10 min)
        _pending_lock.update(idle=0.0, at=0.0)
        if not any(a.get("tool") == "lock_pc" for a in (out or {}).get("actions") or []):
            _record("background thinking: left the PC unlocked at auto-lock time", str((out or {}).get("think", ""))[:150])
    _add_spend(usd, acted)
    think = str((out or {}).get("think", ""))[:160]
    _log({"summary": (think or "looked, nothing to do") + (f" -> {acted} action(s)" if acted else ""),
          "events": events, "usd": round(usd, 5), "out": out})
    return out


# ── 4. acting ───────────────────────────────────────────────────────────────────────────────────────────────────
def _plain(tool: str, args: dict) -> str:
    a = args.get("app_name") or args.get("app") or ""
    return {"open_app": f"reopen {a}", "close_app": f"close {a}", "keep_awake": "keep the screen awake",
            "lock_pc": "lock the PC (auto-lock time)",
            "volume": f"set the volume to {args.get('level')}%",
            "media_now": f"{args.get('action', 'pause')} {a or 'the media'}".strip(),
            "jarvis_settings": f"change my {args.get('name', 'setting')} to {args.get('value')}"}.get(tool, tool)


def _run(tool: str, args: dict) -> str:
    if tool == "keep_awake":
        import self_aware
        return self_aware.wake()
    if tool == "lock_pc":
        if not _pending_lock["at"] or not LOCK[0]:
            return "NOT DONE: you only lock at auto-lock time"
        return LOCK[0](args.get("why") or "background thinking")
    if tool == "jarvis_settings":
        import self_aware
        return self_aware.set_setting(args.get("name", ""), args.get("value"), asked=False,
                                      why=args.get("why", "") or "background thinking")
    if not RUN[0]:
        return "NOT DONE: not connected"
    return str(RUN[0](tool, dict(args)))


def _say(text: str, question: bool = False, note: str = "", key: str = "brain"):
    if SAY[0] and text:
        try:
            SAY[0](text, question=question, note=note, key=key)
        except TypeError:
            SAY[0](text)


def windows_says_crashed(app: str, minutes: int = 10) -> bool:
    """Nov 21 (owner: "just do 3"): he only reopens an app by himself when Windows reported that it crashed or hung
    (Application log: 1000 "Application Error", 1002 "Application Hang") in the last few minutes. Closing it
    yourself writes nothing there, so it stays closed. Can't read the log: treated as no crash."""
    words = [w for w in re.findall(r"[a-z0-9]+", (app or "").lower()) if len(w) >= 3]
    if not words:
        return False
    try:
        import subprocess
        ps = ("Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000,1002; StartTime=(Get-Date).AddMinutes(-"
              f"{int(minutes)})}} -ErrorAction SilentlyContinue | ForEach-Object {{ $_.Message.Split([char]10)[0] }}")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text = r.stdout or ""
    except Exception as e:
        print(f"[Brain] couldn't read Windows' crash list: {e}")
        return False
    exes = re.findall(r"(?:Faulting application name:|The program)\s+([^\s,]+?)\.exe", text, re.I)
    for exe in exes:
        e = re.sub(r"[^a-z0-9]", "", exe.lower())
        if len(e) >= 3 and any(w in e or e in "".join(words) for w in words):
            return True
    return False


def _act(out: dict, events: list) -> int:
    done = 0
    refused = False
    for a in (out.get("actions") or [])[:2]:
        tool = str(a.get("tool", ""))
        args = a.get("args") or {}
        why = str(a.get("why", ""))[:140]
        if tool == "jarvis_settings":
            args = {**args, "action": "set", "why": args.get("why") or why}
        if tool == "lock_pc":
            args = {"why": why}
        if tool not in SMALL | BIG:
            print(f"[Brain] ✋ not mine to do from the background: {tool}")
            continue
        if tool == "volume" and str(args.get("action", "set")) != "set":
            continue
        if tool == "open_app" and not windows_says_crashed(str(args.get("app_name", ""))):
            a_ = args.get("app_name", "")             # Nov 21 (owner, after he closed Opera GX and it came back):
            print(f"[Brain] ✋ not reopening {a_}: Windows didn't report a crash, so you probably closed it")
            _record(f"background thinking: didn't reopen {a_} (no crash reported by Windows)", why)
            refused = True
            continue
        big = tool in BIG
        if big and ask_first():
            _say(f"Shall I {_plain(tool, args)}, sir? {why}".strip(), question=True,
                 note=f"background-brain offer: if they say yes, call {tool} with {json.dumps(args)}")
            _record(f"background thinking: asked whether to {_plain(tool, args)}", why)
            continue
        try:
            res = _run(tool, args)
        except Exception as e:
            res = f"NOT DONE: {e}"
        ok = not str(res).upper().startswith(("NOT", "COULDN", "ERROR"))
        _record(f"background thinking: {_plain(tool, args)}" + ("" if ok else " (didn't work)"), why)
        if ok:
            done += 1
            if big:                                      # (asking is off: he says what he did and why)
                _say(f"I've gone ahead and {_past(tool, args)}, sir — {why}".rstrip(" —"))
    line = str(out.get("say") or "").strip()
    if refused and re.search(r"reopen|re-open|restart|bring\w* .*back|opening", line, re.I):
        line = ""                                        # (its "Reopening Opera GX." didn't happen)
    if line:
        _say(line[:220])
    return done


def _decide_held(out: dict, ready: list):
    calls = {}
    for d in out.get("notices") or []:
        try:
            calls[int(d.get("id"))] = d
        except Exception:
            pass
    for h in ready:
        d = calls.get(h["id"], {"do": "say"})               # (not mentioned: say it — never lose a line)
        do = str(d.get("do", "say")).lower()
        with _lock:
            if h not in _held:
                continue
            if do == "later" and h["laters"] < 4:
                h["laters"] += 1
                h["later_until"] = time.time() + 60 * max(5, min(120, int(d.get("minutes", 30) or 30)))
                continue
            _held.remove(h)
        if do == "skip":
            _record("background thinking: decided not to say", f"[{h['key']}] {h['text'][:120]}")
            _log({"summary": f"skipped a line from {h['key'] or 'a part'}: {h['text'][:80]}"})
        else:
            _say_held(h)


def _past(tool: str, args: dict) -> str:
    a = args.get("app_name") or args.get("app") or "it"
    return {"close_app": f"closed {a}", "jarvis_settings": f"changed my {args.get('name', 'setting')} to "
            f"{args.get('value')}"}.get(tool, _plain(tool, args))


# ── the loop ────────────────────────────────────────────────────────────────────────────────────────────────────
def tick(now: float | None = None, sensed: dict | None = None):
    """One look (every 15 s). Public so tests can drive it."""
    now = now or time.time()
    if not enabled() or not _power_normal():            # (off, or performance / sleep mode: not even looking)
        _state["prev"] = None
        _events.clear()
        if _held or _pending_lock["at"]:
            _release_all("switched off")
        return None
    s = sensed if sensed is not None else _sense()
    ev = _changes(_state["prev"], s)
    _state["prev"] = s
    with _lock:
        _events.extend(ev)
        del _events[:-12]
    if now < _state["paused_until"] or over_budget():
        _release_all("over the daily cap" if over_budget() else "the AI isn't answering")
        return None
    with _lock:                                          # (a line nobody decided about in 5 min: said anyway)
        stale = [h for h in _held if not h["later_until"] and time.time() - h["at"] > 300]
        for h in stale:
            _held.remove(h)
    for h in stale:
        _say_held(h)
    try:
        if BUSY[0]():                                    # (he's talking to you: wait)
            return None
    except Exception:
        pass
    ready = [h for h in _held if h["later_until"] <= time.time()]
    urgent = bool(ready) or bool(_pending_lock["at"]) or \
        any(e.startswith("problem:") or "stopped responding" in e for e in _events)
    low = bool(_events) and all(_is_low(e) for e in _events)
    beat = not (_events or ready or _pending_lock["at"]) and s["idle"] < 300 and \
        now - max(_state["last_beat"], _state["last_call"]) >= HEARTBEAT
    if not (_events or ready or _pending_lock["at"] or beat):
        return None
    gap = 15 if urgent else (300 if low else MIN_GAP)
    if now - _state["last_call"] < gap:
        return None
    with _lock:
        evs, _events[:] = list(_events), []
    _state["last_call"] = now
    if beat:
        _state["last_beat"] = now
    return _think(evs, s, beat=beat)


def _loop():
    while True:
        try:
            tick()
        except Exception as e:
            print(f"[Brain] ⚠ {e}")
        time.sleep(15)


def start():
    if _state["started"]:
        return
    _state["started"] = True
    threading.Thread(target=_loop, daemon=True, name="background-brain").start()


# ── what he can tell you about it ───────────────────────────────────────────────────────────────────────────────
def status() -> str:
    d = spend()
    on = enabled()
    lines = [f"Background thinking: {'ON' if on else 'off'}" + (f"; ask first: {'on' if ask_first() else 'off'}"
                                                                   if on else ""),
             f"Today: {d.get('calls', 0)} look(s), {d.get('acted', 0)} action(s), about ${d.get('usd', 0):.2f} of "
             f"${cap():.2f}" + (" (cap reached: paused until tomorrow)" if over_budget() else "")]
    m = d.get("month", {}).get(_today()[:7])
    if m:
        lines.append(f"This month so far: about ${m:.2f}")
    if time.time() < _state["paused_until"]:
        lines.append("Paused for now: the AI didn't answer last time (key, credit or internet) — I'll retry soon.")
    if on and in_charge():
        lines.append("In charge of: auto-lock and what I say on my own (timers, reminders and what you ask for go "
                     "straight through)." + (f" Waiting to say: {len(_held)}." if _held else ""))
    elif on:
        lines.append("Not in charge right now: every part is using its old rules.")
    r = recent_log(5)
    if r:
        lines.append("Lately: " + " | ".join(f"{datetime.datetime.fromtimestamp(x['at']):%H:%M} {x.get('summary', '')}"
                                             for x in r))
    return "\n".join(lines)


def context_line() -> str:
    if not enabled():
        return ""
    d = spend()
    return (f"(Background thinking is on: {d.get('calls', 0)} looks today, ~${d.get('usd', 0):.2f} of "
            f"${cap():.2f}. Ask first: {'on' if ask_first() else 'off'}.)")


def background_brain(action: str = "status", **_) -> str:
    a = (action or "status").lower()
    if a in ("on", "start", "enable"):
        return set_on(True)
    if a in ("off", "stop", "disable"):
        return set_on(False)
    if a in ("ask_on", "ask"):
        return set_ask_first(True)
    if a in ("ask_off", "dont_ask", "no_ask"):
        return set_ask_first(False)
    return status()


DECLARATIONS = [{
    "name": "background_brain",
    "description": ("Background thinking (experimental): when on, you watch the PC by yourself and act on small "
                    "things (reopen a crashed app, keep the screen awake…), asking first on big ones unless they "
                    "turned asking off. Costs a little per look, capped per day. "
                    "action: status (on/off, today's cost, what you did lately) | on | off | ask_on | ask_off."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "status | on | off | ask_on | ask_off"}}},
}]
TOOLS = {"background_brain": background_brain}
