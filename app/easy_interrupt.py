"""EASY INTERRUPT (Nov 14) — a switch next to Suggestions, OFF by default ("this might be risky so make it a
setting… call it easy interrupt so I can just speak over him, no 'Jarvis', but don't make it any sound that works,
it has to be a voice, and if he thinks he hears smth and it turns out to be nothing make him say anyways, then
continue").

While he's answering you, start talking and he stops:
  * Only a VOICE counts: a third of a second of steady talking that the voice detector is sure about (a cough, a
    clap, the keyboard, the fan don't), and not his own voice coming back through your speakers (what's heard is
    compared with the sentence he's saying).
  * What you say is the new request: he drops what he was saying and does that instead.
  * Turned out to be nothing (no words, or just "mhm" / "yeah"): "Anyway," and he says the sentence he was on
    again, then carries on.
Saved as "easy_interrupt" in config/api_keys.json (like the other switches).
"""
import json
import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
_BACKCHANNEL = re.compile(r"^\W*(?:(?:m+h+m+|mm+|uh[- ]?huh|yeah|yep|yes|ok(?:ay)?|right|sure|cool|nice|wow|oh|ah|"
                          r"huh|hmm+|uh+|um+|ha(?:ha)*|lol|true|alright|got it|i see)\W*)+$", re.I)


_cache = {"on": False, "at": 0.0}


def enabled() -> bool:
    """(Asked several times a second while he talks: read from a 2-second cache.)"""
    if time.time() - _cache["at"] > 2:
        try:
            _cache["on"] = bool(json.loads(CFG.read_text(encoding="utf-8")).get("easy_interrupt", False))
        except Exception:
            pass
        _cache["at"] = time.time()
    return _cache["on"]


def set_on(on: bool) -> str:
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception as e:
        return f"I couldn't change the setting ({e})."      # (never write the settings over with an empty copy)
    d["easy_interrupt"] = bool(on)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    _cache.update(on=bool(on), at=time.time())
    return ("Easy interrupt on: just start talking while I'm speaking and I'll stop." if on else
            "Easy interrupt off: say 'Jarvis' to stop me.")


def is_nothing(text: str) -> bool:
    """What he heard over himself was nothing to act on (so: 'Anyway,' and carry on)."""
    # Dec 1: the speech model writes sounds as tags ("(coughs)", "[BLANK_AUDIO]", "*music*", "♪") — not words.
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]|\*[^*]*\*|[♪♫]", " ", text or "").strip()
    if not t or len(re.findall(r"[a-z]", t.lower())) < 2:
        return True
    try:
        import voice_io
        if t.lower().strip(" .!?,") in voice_io._NOISE:
            return True
    except Exception:
        pass
    return bool(_BACKCHANNEL.match(t))


def is_echo(heard: str, saying: str) -> bool:
    """Is that just his own voice coming back through the speakers? (most of the words are from his sentence)"""
    hw = re.findall(r"[a-z']+", (heard or "").lower())
    sw = set(re.findall(r"[a-z']+", (saying or "").lower()))
    if len(hw) < 2 or not sw:
        return False
    return sum(1 for w in hw if w in sw) / len(hw) >= 0.6


def easy_interrupt(action: str = "status", **_) -> str:
    a = (action or "status").lower()
    if a in ("on", "enable"):
        r = set_on(True)
    elif a in ("off", "disable"):
        r = set_on(False)
    else:
        return "Easy interrupt is " + ("on: start talking and I stop." if enabled() else "off: say 'Jarvis' to stop me.")
    return r                                         # (the switch catches up on its own: ui sync_wake_switch)


TOOLS = {"easy_interrupt": easy_interrupt}
DECLARATIONS = [{
    "name": "easy_interrupt",
    "description": ("The 'Easy interrupt' switch: when on, they can talk over you while you're answering (no "
                    "'Jarvis' needed) and you stop; if it was nothing, you say 'Anyway,' and carry on. action "
                    "on | off | status."),
    "parameters": {"type": "object", "properties": {"action": {"type": "string", "description": "on | off | status"}},
                   "required": ["action"]},
}]
