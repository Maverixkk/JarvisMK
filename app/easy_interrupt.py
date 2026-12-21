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
        return f"I couldn't change the setting ({e})."
    d["easy_interrupt"] = bool(on)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    _cache.update(on=bool(on), at=time.time())
    return ("Easy interrupt on: just start talking while I'm speaking and I'll stop." if on else
            "Easy interrupt off: say 'Jarvis' to stop me.")


def is_nothing(text: str) -> bool:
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
    return r


TOOLS = {"easy_interrupt": easy_interrupt}
DECLARATIONS = [{
    "name": "easy_interrupt",
    "description": ("The 'Easy interrupt' switch: when on, they can talk over you while you're answering (no "
                    "'Jarvis' needed) and you stop; if it was nothing, you say 'Anyway,' and carry on. action "
                    "on | off | status."),
    "parameters": {"type": "object", "properties": {"action": {"type": "string", "description": "on | off | status"}},
                   "required": ["action"]},
}]
