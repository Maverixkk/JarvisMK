"""Autocomplete for the typing bar: given what you've typed so far, the most likely full command.

Learns from what you actually say/type to Jarvis (most-used and most-recent first), then falls back to his
built-in commands and protocols. History lives only on this PC: config/command_history.json.
"""
import json
import threading
import time
from pathlib import Path

HIST = Path(__file__).resolve().parent / "config" / "command_history.json"
_lock = threading.Lock()
_cache = None

BUILTIN = [
    "restart yourself", "steel door protocol", "barn door protocol", "intruder protocol", "coding session",
    "pc check", "send me a screenshot", "check for viruses", "what's on my screen",
    "nuke ", "end task on ", "force close ",
    "play my liked songs", "pause my music", "skip this song", "turn the volume up", "turn the volume down",
    "open spotify", "open discord", "open steam", "open chrome", "open youtube",
    "launch ", "close ", "find my ",
    "set my discord to do not disturb", "set my discord to online", "set my discord to invisible",
    "don't let anyone call me for an hour", "let my calls through",
    "react with the lights", "stop the light show", "turn on the lights", "turn off the lights",
    "auto-lock off", "auto-lock on", "any wishlist games on sale",
    "show me your memory", "what's the weather", "what's on my calendar today",
    "reconnect my airpods", "disconnect my airpods", "switch your mic to ",
    "remind me to ", "take a screenshot", "clip that", "lock my pc",
]
try:                                             # Nov 23: the coding session is the owner's only (edition.py)
    import edition as _edition
    if _edition.public():
        BUILTIN = [b for b in BUILTIN if b != "coding session"]
except Exception:
    pass



def _load() -> dict:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(HIST.read_text(encoding="utf-8"))
        except Exception:
            _cache = {}
        try:                                             # a login typed by accident earlier: drop it for good
            from redact import redact
            bad = [k for k, v in _cache.items() if redact(k) != k or redact(str(v)) != str(v)]
            for k in bad:
                _cache.pop(k, None)
            if bad:
                HIST.write_text(json.dumps(_cache), encoding="utf-8")
        except Exception:
            pass
    return _cache


def remember(text: str):
    """Note a command you gave him (spoken, typed or from your phone)."""
    try:
        import incognito
        if incognito.on():
            return                                        # (Dec 1: incognito: no command history)
    except Exception:
        pass
    t = " ".join((text or "").split()).strip(" .!?")
    if not (3 <= len(t) <= 80) or t.startswith("[") or "\n" in t:
        return
    from redact import redact
    if redact(t) != t:                                   # a login / password: never kept
        return
    key = t.lower()
    with _lock:
        h = _load()
        n, _last, orig = h.get(key, [0, 0, t])
        h[key] = [n + 1, time.time(), t]
        if len(h) > 400:                                  # keep the 300 most useful
            for k, _ in sorted(h.items(), key=lambda kv: (kv[1][0], kv[1][1]))[:len(h) - 300]:
                h.pop(k, None)
        try:
            HIST.write_text(json.dumps(h), encoding="utf-8")
        except Exception:
            pass


def suggest(prefix: str) -> str:
    """The best full command starting with `prefix` (case-insensitive), or '' if none."""
    p = (prefix or "").lower()
    if len(p.strip()) < 2:
        return ""
    now = time.time()
    with _lock:
        h = dict(_load())
    best, score = "", -1.0
    for key, (n, last, orig) in h.items():
        if key.startswith(p) and len(key) > len(p):
            s = n + 3.0 / (1 + (now - last) / 86400)          # how often + how recently (days)
            if s > score:
                best, score = orig.lower(), s
    if best:
        return best
    for b in BUILTIN:
        if b.startswith(p) and len(b) > len(p):
            return b
    return ""
