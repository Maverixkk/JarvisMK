from __future__ import annotations

import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
_cache = {"on": None}


class NoAI(RuntimeError):
    pass


def _read() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def on() -> bool:
    try:
        m = CFG.stat().st_mtime_ns
    except OSError:
        m = None
    if _cache["on"] is None or _cache.get("mtime") != m:
        if m is not None or _cache["on"] is None:
            _cache["on"] = bool(_read().get("no_ai", _cache["on"] or False))
        _cache["mtime"] = m
    return _cache["on"]


def set_on(value: bool) -> str:
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        d = None
    if d is not None:
        d["no_ai"] = bool(value)
        CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    _cache["on"] = bool(value)
    print(f"[No AI] {'on: the AI is not used for anything' if value else 'off: the AI is back'}")
    plain = ("Keyless mode on. I'll only do my instant commands, and I won't use the AI for anything. Say turn off "
             "keyless mode when you want it back." if value else "Keyless mode off. The AI is back.")
    try:
        import local_ai
        if value and local_ai.on():
            return "Keyless mode on. I'll use my instant commands and the AI on this PC, nothing online."
    except Exception:
        pass
    try:
        import attitude
        return attitude.no_ai_line("no_ai_on" if value else "no_ai_off", plain)
    except Exception:
        return plain


def line() -> str:
    return LINE


LINE = "I can't do that without the AI. My instant commands still work."

_ACCOUNTS = [
    ("smart lights", re.compile(r"\b(?:lights?|lamps?|bulbs?|led strip|leds)\b", re.I),
     lambda: _try(lambda: __import__("actions.smart_home", fromlist=["x"]).connected())),
    ("Google", re.compile(r"\b(?:calendar|schedule|events?|meetings?|appointments?|e-?mails?|gmail|inbox)\b", re.I),
     lambda: (BASE / "config" / "google_token.json").exists()),
    ("your school app", re.compile(r"\b(?:homework|assignments?|grades?|school|classes|due (?:today|tomorrow))\b", re.I),
     lambda: _try(lambda: __import__("school_feed").connected())),
    ("YouTube Music", re.compile(r"\byoutube music\b|\byt music\b", re.I),
     lambda: (BASE / "config" / "ytmusic_auth.json").exists()),
    ("Steam", re.compile(r"\bsteam\b[^.]*\b(?:friends?|online|install)\b|\b(?:friends?|who'?s) (?:is )?online\b", re.I),
     lambda: bool(_read().get("steam_api_key"))),
]


def _try(f) -> bool:
    try:
        return bool(f())
    except Exception:
        return False


def needs_account(text: str) -> str | None:
    for name, rx, ok in _ACCOUNTS:
        if rx.search(text or "") and not ok():
            return name
    return None


def account_line(name: str) -> str:
    return (f"That needs {name} connected first. I've opened Connect accounts: add it there and I can do it "
            f"without the AI.")

ON_RE = re.compile(r"\W*(?:(?:jarvis|please|ok(?:ay)?)\W+)*(?:(?:turn on|switch on|enable|start|go (?:in)?to|use|enter)\s+"
                   r"(?:the\s+)?(?:no[ -]?ai(?: mode)?|key[ -]?less mode)|(?:no[ -]?ai(?: mode)?|key[ -]?less mode)(?: on)?|(?:stop|don'?t|do not) us(?:e|ing) (?:the|your) ai"
                   r"(?: (?:at all|for anything))?|turn (?:the|your) ai off|turn off (?:the|your) ai)\W*", re.I)
OFF_RE = re.compile(r"\W*(?:(?:jarvis|please|ok(?:ay)?)\W+)*(?:(?:turn off|switch off|disable|stop|exit|leave|end|get "
                    r"out of)\s+(?:the\s+)?(?:no[ -]?ai(?: mode)?|key[ -]?less mode)|(?:no[ -]?ai(?: mode)?|key[ -]?less mode) off|(?:use|turn on) (?:the|your) ai"
                    r"(?: again)?|(?:bring|turn) (?:the|your) ai back(?: on)?|ai (?:mode )?(?:back )?on)\W*", re.I)


def no_ai_mode(action: str = "status", **_) -> str:
    a = (action or "status").lower().strip()
    if a in ("on", "start", "enable"):
        return set_on(True)
    if a in ("off", "stop", "disable"):
        return set_on(False)
    return "Keyless mode is " + ("on." if on() else "off.")


TOOLS = {"no_ai_mode": no_ai_mode}

DECLARATIONS = [{
    "name": "no_ai_mode",
    "description": ("Keyless mode (once called No AI mode): you stop using the AI entirely (only your instant commands work) until they say "
                    "'turn off keyless mode'. on | status. (Turning it off is an instant phrase: you can't be reached "
                    "while it's on.)"),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "on | off | status"}}, "required": ["action"]},
}]
