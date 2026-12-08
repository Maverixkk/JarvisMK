"""LEARNED INSTANT PHRASES (Nov 16, asked for: "why is he picking the tool every time when its obvious what i want").

Anything not on the instant-phrase list goes to Claude, who has to work out which tool to use: 2-4 seconds even for
"put on my gaming playlist". This learns the obvious ones by itself:

  * after Claude answers something with exactly ONE tool call, from a safe list, that worked, the phrase and that
    exact call are noted;
  * the SECOND time the same phrase leads to the same call (same arguments), it becomes instant: from then on it runs
    straight away on the PC (no AI), like the built-in instant phrases;
  * if the same phrase ever got a DIFFERENT call, it's marked as "depends" and never shortcut (e.g. "play something
    good", where the choice changes);
  * phrases that lean on the conversation ("it", "that", "again", "the other one") are never learned;
  * if a shortcut fails, it's dropped and the request goes to Claude as usual.
"forget that shortcut" drops the last one used; "what shortcuts have you learned" lists them; "forget all your
shortcuts" clears them. Kept in config/learned_instant.json.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "learned_instant.json"
PROMOTE_AT = 2                  # the same phrase -> the same call this many times = instant
MAX_WORDS = 14

# only tools that do the same harmless thing every time for the same words (no messages, deleting, power, money,
# memory, the mouse, the screen, anything that reads the world and answers from it)
LEARNABLE = {"spotify", "youtube_music", "open_app", "open_target", "roblox_game", "steam", "volume", "app_volume",
             "media", "brightness", "smart_home", "timer", "window", "snap_window", "bluetooth", "audio_device",
             "theme", "dnd", "cowork", "jarvis_power", "youtube_video", "wallpaper", "dot_style"}
_CONTEXT = re.compile(r"\b(?:it|its|it's|that|this|these|those|them|him|her|again|same|other|another|last|previous|"
                      r"next one|one more|back|instead|also|too|then|here|there|what|which|who|why|how|when|where)\b",
                      re.I)
_LEAD = re.compile(r"^(?:(?:hey|yo|ok|okay|jarvis|please|can you|could you|would you|will you|just|now)\s+)+")
_TAIL = re.compile(r"(?:\s+(?:please|for me|now|jarvis|real quick|thanks|thank you))+$")

_lock = threading.Lock()
_last_used = [None]             # the phrase of the last shortcut run (for "forget that shortcut")


def norm(text: str) -> str:
    t = (text or "").lower().split("\n")[0]
    t = re.sub(r"[^\w\s'-]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = _LEAD.sub("", t)
    t = _TAIL.sub("", t)
    return t.strip()


def _read() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write(d: dict):
    try:
        FILE.parent.mkdir(exist_ok=True)
        FILE.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print(f"[Instant] couldn't save: {e}")


def _same_args(a: dict, b: dict) -> bool:
    return json.dumps(a or {}, sort_keys=True) == json.dumps(b or {}, sort_keys=True)


def learnable_phrase(t: str) -> bool:
    words = t.split()
    return 2 <= len(words) <= MAX_WORDS and not _CONTEXT.search(t)


def observe(heard: str, tools: list, route: str):
    """After an exchange: Claude handled it with exactly one safe tool call that worked -> one step closer to
    instant."""
    if route != "claude":
        return
    try:
        import incognito
        if incognito.on():
            return                                        # (Dec 1: incognito: no learned shortcuts)
    except Exception:
        pass
    t = norm(heard)
    if not learnable_phrase(t):
        return
    calls = [x for x in (tools or []) if (x.get("tool") or "") not in ("instant", "brain_search")]
    if len(calls) != 1:
        return
    c = calls[0]
    name, args = c.get("tool") or "", c.get("args") or {}
    if name not in LEARNABLE or c.get("failed"):
        return
    with _lock:
        d = _read()
        e = d.get(t)
        if e and e.get("depends"):
            return
        if e and (e.get("tool") != name or not _same_args(e.get("args"), args)):
            d[t] = {"depends": True, "at": time.time()}      # same words, different call: never shortcut it
            print(f"[Instant] {t!r} doesn't always mean the same thing — won't shortcut it")
        else:
            n = (e.get("n", 0) if e else 0) + 1
            d[t] = {"tool": name, "args": args, "n": n, "at": time.time(), "on": n >= PROMOTE_AT}
            if n == PROMOTE_AT:
                print(f"[Instant] ⚡ learned: {t!r} -> {name} {args}")
        _write(d)


def lookup(text: str) -> tuple[str, dict] | None:
    t = norm(text)
    if not t:
        return None
    e = _read().get(t)
    if e and e.get("on") and not e.get("depends") and e.get("tool") in LEARNABLE:
        _last_used[0] = t
        return e["tool"], dict(e.get("args") or {})
    return None


# ── No AI mode (Nov 21, owner: "since my AI mode figured it out for me, like it figured it out and wrote it down,
#    then the no AI mode could use that information"): what worked before is used even if it's only been said once,
#    and close wording counts ("play search playlist" = "play my search playlist"). Normal mode is unchanged.
_PLAY = re.compile(r"^(?:play|put on|throw on|start playing|start|shuffle|listen to)\b\s*")
# Nov 23: "queue X" used to count as "play X", so in No AI mode it started X right away instead of adding it to the
# queue. It's its own kind of ask now; a song that worked with "play" is queued with the same search instead.
_QUEUE = re.compile(r"^(?:queue up|queue|add)\b\s*")
_TO_QUEUE = re.compile(r"\s*\b(?:to|in|on|onto) (?:the |my )?queue\b\s*|\s*\bnext\b\s*$")
_FILLER = {"my", "the", "a", "an", "some", "me", "please", "playlist", "playlists", "music", "songs", "for"}


def _shape(t: str) -> tuple[str, str]:
    """(what kind of ask, the words that matter): "put on my search playlist" -> ("play", "search")."""
    q = _QUEUE.match(t)
    if q and (t.startswith("queue") or _TO_QUEUE.search(t)):      # ("add X to the queue"; plain "add" isn't one)
        rest = _TO_QUEUE.sub(" ", t[q.end():]).strip()
        return "queue", " ".join(w for w in rest.split() if w not in _FILLER)
    m = _PLAY.match(t)
    verb = "play" if m else (t.split()[0] if t.split() else "")
    rest = t[m.end():] if m else " ".join(t.split()[1:])
    core = " ".join(w for w in rest.split() if w not in _FILLER)
    return verb, core


def lookup_no_ai(text: str) -> tuple[str, dict] | None:
    """No AI mode: the same as lookup(), plus phrases the AI handled only once, plus close wording (same kind of
    ask, same words that matter, or a near spelling of them)."""
    import difflib
    t = norm(text)
    if not t:
        return None
    d = _read()
    usable = {k: v for k, v in d.items() if v.get("tool") in LEARNABLE and not v.get("depends") and v.get("n", 0) >= 1}
    e = usable.get(t)
    if e:
        _last_used[0] = t
        return e["tool"], dict(e.get("args") or {})
    verb, core = _shape(t)
    if not core:
        return None
    best, best_r = None, 0.0
    for k, v in usable.items():
        kv, kc = _shape(k)
        if kv != verb or not kc:
            continue
        r = 1.0 if kc == core else (difflib.SequenceMatcher(None, kc, core).ratio()
                                    if len(kc.split()) == len(core.split()) and min(len(kc), len(core)) >= 4 else 0.0)
        if r > best_r:
            best, best_r = k, r
    if not best and verb == "queue":                     # a song that worked with "play": queue it the same way
        pick, pick_r = None, 0.0
        for k, v in usable.items():
            kv, kc = _shape(k)
            if kv != "play" or not kc:
                continue
            r = 1.0 if kc == core else (difflib.SequenceMatcher(None, kc, core).ratio()
                                        if len(kc.split()) == len(core.split()) and min(len(kc), len(core)) >= 4 else 0.0)
            if r > pick_r:
                pick, pick_r = k, r
        if not pick or pick_r < 0.85:
            return None
        v = usable[pick]
        a = dict(v.get("args") or {})
        _last_used[0] = pick
        if v.get("tool") in ("spotify", "youtube_music") and str(a.get("action") or "play").lower() == "play" and \
                str(a.get("kind") or "track").lower() not in ("playlist", "my_playlist", "album", "artist"):
            a["action"] = "queue"
            print(f"[Instant] {t!r}: queueing what {pick!r} played")
        return v["tool"], a                              # (a playlist can't be queued: it plays, as it always did)
    if best and best_r >= 0.85:
        _last_used[0] = best
        print(f"[Instant] {t!r} is close to {best!r}: doing what worked then")
        return usable[best]["tool"], dict(usable[best].get("args") or {})
    return None


def drop(text: str = "", why: str = "") -> bool:
    t = norm(text) if text else _last_used[0]
    if not t:
        return False
    with _lock:
        d = _read()
        if t not in d:
            return False
        d[t] = {"depends": True, "at": time.time()}          # (so it isn't learned straight back)
        _write(d)
    print(f"[Instant] dropped {t!r}" + (f" ({why})" if why else ""))
    return True


def listing() -> str:
    on = [(k, v) for k, v in _read().items() if v.get("on") and not v.get("depends")]
    if not on:
        return "I haven't learned any shortcuts yet."
    on.sort(key=lambda kv: -kv[1].get("at", 0))
    return (f"{len(on)} learned shortcut{'s' if len(on) != 1 else ''}: "
            + "; ".join(f"\"{k}\"" for k, _ in on[:12]) + ("…" if len(on) > 12 else "") + ".")


def clear() -> str:
    with _lock:
        _write({})
    return "Forgot all my learned shortcuts."


def instant_shortcuts(action: str = "list", phrase: str = "", **_) -> str:
    a = (action or "list").lower().strip()
    if a in ("forget", "drop", "remove"):
        return "Forgotten." if drop(phrase) else "I don't have a shortcut for that."
    if a in ("clear", "forget_all", "reset"):
        return clear()
    return listing()


TOOLS = {"instant_shortcuts": instant_shortcuts}

DECLARATIONS = [{
    "name": "instant_shortcuts",
    "description": ("The phrases you've learned to do instantly (no AI) because the user said them the same way and "
                    "they meant the same single action twice. list; forget (phrase, or empty = the last one used); "
                    "clear = forget them all."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "list | forget | clear"},
        "phrase": {"type": "string", "description": "forget: the phrase (empty = the last shortcut used)"}},
        "required": ["action"]},
}]
