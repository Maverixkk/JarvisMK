"""FOLLOW-UPS — so loose words keep working after the first try (Nov 3, asked).

1. HE REMEMBERS WHAT WORKED. When a tool had to use the closest thing ("rainy night" -> the Spotify playlist
   "Rainy Night Jazz"), that pick waits here. If the next thing you say isn't "nah / not that", or you say nothing
   for a few minutes, it's saved as a shortcut ("rainy night = Rainy Night Jazz"). Next time that name goes
   straight there.

2. "NAH, NOT THAT." Right after a pick, "nah not that" / "wrong one" / "a different one" / "the other one" puts on
   the next-best match at once (no asking) and says its name. Nothing gets saved for the one you turned down.

3. "AGAIN" / "SAME AS YESTERDAY". Every action he takes is logged (config/action_log.json, last 400, on this PC
   only). A bare "do that again" / "again" / "one more time" redoes the last safe action instantly. Anything
   longer that points back in time ("same as last night", "like yesterday but louder", "the usual") hands him
   the matching past actions, so he repeats them with the change you asked for.
"""
import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
LOG = BASE / "config" / "action_log.json"
KEEP = 400
CONFIRM_AFTER = 180            # seconds of no "not that" = it was right
_lock = threading.Lock()
_pick: dict = {}               # the last close-enough pick, until the next thing you say
_timer = [None]

# ── 1 + 2: picks ─────────────────────────────────────────────────────────────────────────────────────────────────
_REJECT = re.compile(
    r"^\W*(?:(?:no+|nah+|nope|naw|uh+|um+|hmm+)[\s,.!]*)*(?:"
    r"not (?:that|this|it|that one|this one|the right one)|wrong(?: one| playlist| game| site| song)?|"
    r"that'?s (?:not it|wrong|not (?:it|the one|what i (?:meant|wanted|asked for)))|"
    r"(?:a |play a |try a |put on a |open a )?different one|(?:play |try |put on )?(?:the )?other one|"
    r"(?:try |play |put on )?something else|another one|not what i (?:meant|wanted|asked for)"
    r")(?:[\s,.!]+(?:please|jarvis|sir|bro|man|dude))*\W*$", re.I)
_PLAIN_NO = re.compile(r"^\W*(?:no+|nah+|nope|naw|wrong)\W*$", re.I)
# "I've played that game so much" / "I have played this for years" right after a pick = next one (Nov 6)
_PLAYED_IT = re.compile(r"^\W*(?:(?:jarvis|no+|nah+|bro|dude|look|okay|ok)[\s,.!]+)*(?:i'?ve|i have|i already|"
                        r"i'?ve already|i have already)\s+(?:already\s+)?play(?:ed)?\s+(?:that|this|it)\b", re.I)


def pick(asked: str, chosen: str, alternates: list | None = None, redo=None, domain: str = "",
         shortcut: bool = True, taught: bool = False):
    """A tool used the closest thing to what they said. alternates = the next-best names, in order; redo(name)
    puts one of them on and returns what to say. shortcut=False: don't save it as a name (a misheard site).
    taught=True: it came from a saved shortcut already (saved again only if they turn it down)."""
    asked = _phrase(asked)
    if not asked or not chosen:
        return
    with _lock:
        _pick.clear()
        alts = alternates if callable(alternates) else [a for a in (alternates or []) if a and a != chosen]
        _pick.update(asked=asked, chosen=chosen, alternates=alts,
                     redo=redo, domain=domain, shortcut=shortcut, taught=taught, at=time.time(), tried=[chosen])
        _arm()
    print(f"[FollowUp] picked {chosen!r} for {asked!r}")


def _phrase(asked: str) -> str:
    p = re.sub(r"[^\w\s'&.-]", " ", (asked or "").lower())
    p = re.sub(r"^\s*(?:my|the|a|some)\s+", "", p)
    p = re.sub(r"\s+(?:playlist|music|songs|mix|game|app|site|website)\s*$", "", p)
    return re.sub(r"\s+", " ", p).strip()


def _arm():
    t = _timer[0]
    if t:
        t.cancel()
    t = threading.Timer(CONFIRM_AFTER, confirm)
    t.daemon = True
    _timer[0] = t
    t.start()


def confirm():
    """It was right (they moved on, or said nothing): save the name, once."""
    with _lock:
        p = dict(_pick)
        _pick.clear()
        if _timer[0]:
            _timer[0].cancel()
            _timer[0] = None
    if not p or not p.get("shortcut"):
        return
    if p.get("taught") and p["chosen"] == p["tried"][0]:
        return                                            # already saved, still right
    if p["asked"].lower() == p["chosen"].lower():
        return
    if p.get("domain") == "roblox":
        try:                                              # Dec 2: "a PC game = a Roblox game with a similar name" got saved
            from actions import roblox_games              # this way; a game on this PC is never a Roblox nickname
            if roblox_games.pc_app(p["asked"]):
                print(f"[FollowUp] {p['asked']!r} is installed on this PC: not saved as a Roblox name")
                return
        except Exception:
            pass
    try:
        import brain
        r = brain.learn("shortcut", f"{p['asked']} = {p['chosen']}", replaces=f"{p['asked']} = ")
        print(f"[FollowUp] 🧠 remembered: {p['asked']} = {p['chosen']} ({r[:40]})")
    except Exception as e:
        print(f"[FollowUp] couldn't save the shortcut: {e}")


def is_reject(text: str) -> bool:
    return bool(_REJECT.match(text or ""))


def on_heard(text: str) -> bool:
    """Call with everything they say, before acting on it. True = they turned the last pick down (then call
    retry()). Anything else means the pick was right, so it's saved now."""
    with _lock:
        live = bool(_pick) and time.time() - _pick.get("at", 0) < 15 * 60
    if not live:
        return False
    if is_reject(text) or _PLAIN_NO.match(text or "") or _PLAYED_IT.match(text or ""):
        return True
    if _CORRECTION.search(text or ""):
        # Nov 15 (a "X not Y" correction got SAVED as "X = Y", the wrong pick): a correction isn't a
        # thumbs-up. Nothing is saved; the AI handles what they actually meant.
        with _lock:
            _pick.clear()
            if _timer[0]:
                _timer[0].cancel()
                _timer[0] = None
        print("[FollowUp] that sounded like a correction: nothing saved")
        return False
    confirm()
    return False


_CORRECTION = re.compile(r"\b(?:not|isn'?t|wasn'?t|wrong|meant|instead|closed it|close (?:it|that)|"
                         r"that'?s not|i said)\b", re.I)


def retry() -> str | None:
    """Put on the next-best match. None = nothing else to try (then the AI takes 'not that' from here)."""
    with _lock:
        p = _pick
        if not p:
            return None
        if callable(p.get("alternates")):                 # worked out only when they turn the first one down
            try:
                p["alternates"] = [a for a in p["alternates"]() if a and a not in p["tried"]]
            except Exception as e:
                print(f"[FollowUp] no alternates: {e}")
                p["alternates"] = []
        alts = p.get("alternates") or []
        redo = p.get("redo")
        if not alts or not redo:
            _pick.clear()                                 # turned down, nothing else lined up: don't save it
            if _timer[0]:
                _timer[0].cancel()
            return None
        nxt = alts.pop(0)
    try:
        said = redo(nxt)
    except Exception as e:
        print(f"[FollowUp] retry failed: {e}")
        return None
    if said and re.search(r"\b(?:didn'?t|couldn'?t|failed|nothing on|not found)\b", said, re.I):
        return said
    with _lock:
        p["chosen"], p["at"] = nxt, time.time()
        p["tried"].append(nxt)
        _arm()
    print(f"[FollowUp] turned down — now {nxt!r}")
    return said or f"Put on {nxt} instead."


def current() -> dict:
    return dict(_pick)


# ── 3: what he did, for "again" / "same as yesterday" ──────────────────────────────────────────────────────────────
# Redone instantly on a bare "again": only things that are harmless to repeat.
SAFE = {"spotify", "open_app", "open_target", "roblox_game", "youtube_video", "volume", "app_volume", "smart_home",
        "timer", "set_volume", "brightness", "steam", "play_music", "wallpaper", "window", "snap_window", "bluetooth",
        "clip_that", "identify_song", "take_screenshot", "weekly_recap", "clock", "dot_style", "web_search"}
NEVER = {"discord_message", "send_to_phone", "close_app", "nuke", "steel_door_protocol", "barn_door_protocol",
         "intruder_protocol", "shutdown_jarvis", "restart_jarvis", "run_installer", "delete_file", "pc_files",
         "brain_learn", "memory_note", "feature_request", "contacts", "pronounce", "remember", "instant", "keyboard",
         "mic_input", "app_control"}
_BARE_AGAIN = re.compile(r"^\W*(?:(?:jarvis|please|can you|could you|just)\s+)*(?:do (?:that|it|this) again|again|"
                         r"one more time|same again|repeat that|redo that|do the same(?: thing)?(?: again)?|"
                         r"(?:play|put|open) (?:that|it) (?:again|back on))(?:\s+(?:please|jarvis|sir))*\W*$", re.I)
_BACK = re.compile(r"\b(?:again|same (?:as|like) (?:last time|yesterday|before|earlier|the other day|last night|"
                   r"this morning)|like (?:last time|yesterday|before|earlier|last night|the other day)|the usual|"
                   r"what (?:i|we) (?:had|played|did|listened to|watched|opened) (?:on )?(?:yesterday|last night|"
                   r"last time|earlier|before|this morning|the other day)|(?:yesterday|last night)'?s|"
                   r"from (?:yesterday|last night|earlier|last time))\b", re.I)


def _read() -> list:
    try:
        return json.loads(LOG.read_text(encoding="utf-8"))
    except Exception:
        return []


def log(heard: str, tools: list | None, route: str = "claude"):
    """One entry per exchange that did something (from review recording, so instant and AI actions both land)."""
    try:
        import incognito
        if incognito.on():
            return                                        # (Dec 1: incognito: no "do that again" history)
    except Exception:
        pass
    acts = []
    for t in tools or []:
        name = t.get("tool") or ""
        if not name or t.get("failed") or name in ("instant",):
            continue
        acts.append({"tool": name, "args": t.get("args") or {}, "result": str(t.get("result", ""))[:160]})
    if not acts or not (heard or "").strip():
        return
    if _BARE_AGAIN.match(heard):                            # an "again" isn't a new thing to repeat
        return
    with _lock:
        rows = _read()
        rows.append({"at": time.time(), "heard": heard.strip()[:200], "route": route, "acts": acts})
        try:
            LOG.parent.mkdir(exist_ok=True)
            LOG.write_text(json.dumps(rows[-KEEP:], ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print(f"[FollowUp] couldn't write the action log: {e}")


def is_bare_again(text: str) -> bool:
    return bool(_BARE_AGAIN.match(text or ""))


def last_repeatable(max_age: float = 3 * 3600) -> dict | None:
    """The last thing he did, if every part of it is safe to just do again."""
    rows = _read()
    for r in reversed(rows):
        if time.time() - r.get("at", 0) > max_age:
            return None
        names = {a["tool"] for a in r["acts"]}
        if names & NEVER or not names <= SAFE:
            return None                                     # the last thing wasn't safe: let the AI ask
        return r
    return None


def _when(ts: float) -> str:
    d = datetime.datetime.fromtimestamp(ts)
    today = datetime.date.today()
    day = "today" if d.date() == today else "yesterday" if d.date() == today - datetime.timedelta(days=1) else \
        d.strftime("%a %b %d")
    return f"{day} {d.strftime('%I:%M %p').lstrip('0')}"


def recall_note(text: str) -> str:
    """For a request that points back in time: the past actions that match, for the AI to repeat."""
    if not _BACK.search(text or "") or is_bare_again(text):
        return ""
    rows = _read()
    if not rows:
        return ""
    t = text.lower()
    today = datetime.date.today()
    if "yesterday" in t or "last night" in t:
        lo = datetime.datetime.combine(today - datetime.timedelta(days=1), datetime.time(5 if "yesterday" in t else 17))
        hi = datetime.datetime.combine(today, datetime.time(5))
        pick_rows = [r for r in rows if lo.timestamp() <= r["at"] < hi.timestamp()]
    elif "this morning" in t:
        lo = datetime.datetime.combine(today, datetime.time(4))
        pick_rows = [r for r in rows if r["at"] >= lo.timestamp() and datetime.datetime.fromtimestamp(r["at"]).hour < 12]
    else:
        pick_rows = rows
    pick_rows = pick_rows[-10:]
    if not pick_rows:
        return ""
    lines = []
    for r in pick_rows:
        acts = "; ".join(f"{a['tool']} {json.dumps(a['args'], ensure_ascii=False)[:140]} -> {a['result'][:80]}"
                         for a in r["acts"][:3])
        lines.append(f"- {_when(r['at'])}: they said \"{r['heard'][:90]}\" → {acts}")
    return ("\n(What you did for them before — they're pointing back at it. Repeat the one they mean with the same "
            "tool and arguments, changing only what they asked for (\"but louder\" = same thing, higher volume). "
            "Messages, closing or deleting things still need their yes.\n" + "\n".join(lines) + ")")
