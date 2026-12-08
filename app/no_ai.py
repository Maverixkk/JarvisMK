"""NO AI MODE (Nov 18, asked for: "make a no ai mode where it doesnt use the ai").

While it's on, Jarvis never calls the AI, for anything:
  * what you say still works if it's one of his instant commands ("play my liked songs", "volume 30", "open
    Discord", the timers, lights, his learned shortcuts…): those never needed the AI;
  * Dec 1 (b320): a lot more works too (noai_more.py): any wording matched by meaning to an instant command, music,
    Google / YouTube searches, Wikipedia / dictionary / exchange rates / world time, small talk, PC info, keys and
    windows. Only the words looked up go to Wikipedia, the dictionary or the exchange-rate site; nothing to an AI;
  * anything else gets one short line back: it needs the AI, and the closest thing that works;
  * nothing in the background uses it either (background thinking, learning from your chats, reviews, the
    head start while you talk): the AI connection itself refuses (claude_client.anthropic_client), so no route
    can slip past, and no money is spent.
On / off: "no AI mode on" / "turn off no AI mode" (instant, so turning it off never needs the AI), Settings
(General), or the AI's no_ai_mode tool (to turn it on). It stays on through a restart until you turn it off.
Config (config/api_keys.json): no_ai (bool).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
_cache = {"on": None}


class NoAI(RuntimeError):
    """Raised by the AI connection while No AI mode is on."""


def _read() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def on() -> bool:
    if _cache["on"] is None:
        _cache["on"] = bool(_read().get("no_ai", False))
    return _cache["on"]


def set_on(value: bool) -> str:
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))      # (never writes over a config it can't read)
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
        import attitude                                  # (Nov 22: in character when an attitude is on)
        return attitude.no_ai_line("no_ai_on" if value else "no_ai_off", plain)
    except Exception:
        return plain


def line() -> str:
    """What he says when something needs the AI. Nov 30 (a friend in No AI mode got "you turned my brain off" to
    everything): plain and clear now, never the attitude's "no brain" lines."""
    return LINE


LINE = "I can't do that without the AI. My instant commands still work."

# Nov 30 ("a lot of these things should redirect him to connect accounts, since you need that for most instant
# commands"): in No AI mode, a request about something that needs an account that isn't connected gets pointed to
# Connect accounts (and the window opens) instead of "I can't do that without the AI".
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
    """Which not-yet-connected account this request needs, or None."""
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
