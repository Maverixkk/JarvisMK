import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
LOG = BASE / "config" / "action_log.json"
KEEP = 400
CONFIRM_AFTER = 180
_lock = threading.Lock()
_pick: dict = {}
_timer = [None]

_REJECT = re.compile(
    r"^\W*(?:(?:no+|nah+|nope|naw|uh+|um+|hmm+)[\s,.!]*)*(?:"
    r"not (?:that|this|it|that one|this one|the right one)|wrong(?: one| playlist| game| site| song)?|"
    r"that'?s (?:not it|wrong|not (?:it|the one|what i (?:meant|wanted|asked for)))|"
    r"(?:a |play a |try a |put on a |open a )?different one|(?:play |try |put on )?(?:the )?other one|"
    r"(?:try |play |put on )?something else|another one|not what i (?:meant|wanted|asked for)"
    r")(?:[\s,.!]+(?:please|jarvis|sir|bro|man|dude))*\W*$", re.I)
_PLAIN_NO = re.compile(r"^\W*(?:no+|nah+|nope|naw|wrong)\W*$", re.I)
_PLAYED_IT = re.compile(r"^\W*(?:(?:jarvis|no+|nah+|bro|dude|look|okay|ok)[\s,.!]+)*(?:i'?ve|i have|i already|"
                        r"i'?ve already|i have already)\s+(?:already\s+)?play(?:ed)?\s+(?:that|this|it)\b", re.I)


def pick(asked: str, chosen: str, alternates: list | None = None, redo=None, domain: str = "",
         shortcut: bool = True, taught: bool = False):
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
    with _lock:
        p = dict(_pick)
        _pick.clear()
        if _timer[0]:
            _timer[0].cancel()
            _timer[0] = None
    if not p or not p.get("shortcut") or p.get("turned_down"):
        return
    if p.get("taught") and p["chosen"] == p["tried"][0]:
        return
    if p["asked"].lower() == p["chosen"].lower():
        return
    if p.get("domain") == "roblox":
        try:
            from actions import roblox_games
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
    with _lock:
        live = bool(_pick) and time.time() - _pick.get("at", 0) < 15 * 60
    if not live:
        return False
    if is_reject(text) or _PLAIN_NO.match(text or "") or _PLAYED_IT.match(text or ""):
        return True
    if _CORRECTION.search(text or ""):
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
    with _lock:
        p = _pick
        if not p:
            return None
        if callable(p.get("alternates")):
            try:
                p["alternates"] = [a for a in p["alternates"]() if a and a not in p["tried"]]
            except Exception as e:
                print(f"[FollowUp] no alternates: {e}")
                p["alternates"] = []
        alts = p.get("alternates") or []
        redo = p.get("redo")
        if not alts or not redo:
            _pick.clear()
            if _timer[0]:
                _timer[0].cancel()
            return None
        nxt = alts.pop(0)
        p["turned_down"] = True
    try:
        said = redo(nxt)
    except Exception as e:
        print(f"[FollowUp] retry failed: {e}")
        return None
    if said and re.search(r"\b(?:didn'?t|couldn'?t|failed|nothing on|not found)\b", said, re.I):
        return said
    with _lock:
        p["chosen"], p["at"] = nxt, time.time()
        p.setdefault("tried", []).append(nxt)
        p.pop("turned_down", None)
        _arm()
    print(f"[FollowUp] turned down — now {nxt!r}")
    return said or f"Put on {nxt} instead."


def current() -> dict:
    return dict(_pick)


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
    try:
        import incognito
        if incognito.on():
            return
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
    if _BARE_AGAIN.match(heard):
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
    rows = _read()
    for r in reversed(rows):
        if time.time() - r.get("at", 0) > max_age:
            return None
        names = {a["tool"] for a in r["acts"]}
        if names & NEVER or not names <= SAFE:
            return None
        return r
    return None


def _when(ts: float) -> str:
    d = datetime.datetime.fromtimestamp(ts)
    today = datetime.date.today()
    day = "today" if d.date() == today else "yesterday" if d.date() == today - datetime.timedelta(days=1) else \
        d.strftime("%a %b %d")
    return f"{day} {d.strftime('%I:%M %p').lstrip('0')}"


def recall_note(text: str) -> str:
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
