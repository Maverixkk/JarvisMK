"""CO-WORK MODE (Nov 16, asked for: "a co work mode where it doesnt stop listening and its like working with you so
if i were trying to fix a bug or smth i could talk to it tell it to do smth while it looks at my screen for context
and doesnt stop listening ... just constant back and forth").

While it's on:
  * he listens all the time, no "Jarvis" needed: whatever you say is for him. If the voice check (speaker_check,
    "only my voice") is set up and on, only YOUR voice counts, and he says so when it starts. Otherwise, while you
    talk to someone else (Discord, someone in the room), say "hold on" and he waits until you say "I'm back".
  * he looks at your screens when what you say needs them ("this error", "what do you think of this chart"): every
    screen, each as its own picture so text stays readable (the owner chose "all your screens", Nov 16).
  * replies are short and conversational, like someone sitting next to you.
  * stocks and money: he reads and explains what's on screen and looks things up; he's not a financial advisor, never
    says buy / sell, and never presses anything that trades.
  * it turns itself off after 30 minutes with nothing said to him (the microphone shouldn't stay "live" forever by
    accident), and when he goes to sleep. It doesn't come back on by itself after a restart.
It also wins over performance mode while it's on: everything you say is heard, not just "Jarvis…".
"""
from __future__ import annotations

import re
import threading
import time

IDLE_OFF = 30 * 60              # nothing said to him for this long: co-work turns itself off

_state = {"on": False, "paused": False, "since": 0.0, "last": 0.0, "voice_only": False}
_lock = threading.Lock()
_listeners: list = []           # called with (on: bool) when it starts / stops (the window's pill, the voice gate)

PAUSE = re.compile(r"\W*(?:(?:jarvis|ok|okay|wait)\W+)?(?:hold on|hold up|hang on|one sec(?:ond)?|1 sec(?:ond)?|"
                   r"(?:give me|gimme|wait) (?:a|one) (?:sec(?:ond)?|minute|min|moment)|"
                   r"(?:i'?m|im) (?:(?:talking to|on (?:a|the) call with) (?:someone|somebody|my \w+|\w+)|"
                   r"with (?:someone|somebody|my \w+))(?: (?:else|rn|right now))?|"
                   r"pause co-?work(?: mode)?|stop listening for (?:a (?:sec|second|minute|bit))|"
                   r"(?:don'?t|do not) listen (?:for a (?:sec|second|minute|bit)|right now))\W*", re.I)
RESUME = re.compile(r"\W*(?:(?:jarvis|ok|okay|alright|all right)\W+)*(?:i'?m back|im back|back to (?:it|work)|"
                    r"(?:ok(?:ay)?\W+)?go ahead|(?:you can )?(?:keep|start) listening(?: again)?|resume(?: co-?work)?(?: mode)?|"
                    r"unpause(?: co-?work)?|let'?s (?:keep going|continue))\W*", re.I)
FILLER = re.compile(r"\W*(?:(?:uh|um|umm|er|erm|hmm+|mm+|mhm|ah|oh|yeah|yep|yea|ok|okay|huh|hm|so|like|right|"
                    r"alright|cool|nice|wow|lol|bro)\W*)+", re.I)


def active() -> bool:
    return _state["on"]


def paused() -> bool:
    return _state["on"] and _state["paused"]


def listening() -> bool:
    """On and not paused: everything said is for him."""
    return _state["on"] and not _state["paused"]


def on_change(fn):
    _listeners.append(fn)


def _tell(on: bool):
    for fn in list(_listeners):
        try:
            fn(on)
        except Exception as e:
            print(f"[Co-work] listener: {e}")


def _voice_check_ready() -> bool:
    try:
        import speaker_check
        d = speaker_check._load()
        return bool(d.get("on")) and bool(d.get("profile"))
    except Exception:
        return False


def _sleeping() -> bool:
    try:
        import power
        return power.asleep()
    except Exception:
        return False


def start() -> str:
    if _sleeping():
        return "NOT STARTED: I'm in sleep mode. Turn sleep mode off first."
    with _lock:
        was = _state["on"]
        now = time.time()
        _state.update(on=True, paused=False, last=now, voice_only=_voice_check_ready())
        if not was:
            _state["since"] = now
    if not was:
        print("[Co-work] on" + (" (only your voice)" if _state["voice_only"] else ""))
        _tell(True)
    if _state["voice_only"]:
        return ("Co-work mode on. I'm listening the whole time, and only to your voice, so other people won't set me "
                "off. Say stop co-work when you're done.")
    return ("Co-work mode on. I'm listening the whole time, no need to say my name. When you're talking to someone "
            "else, say hold on, then I'm back when you want me again.")


def stop(why: str = "") -> str:
    with _lock:
        was = _state["on"]
        _state.update(on=False, paused=False)
    if was:
        print(f"[Co-work] off" + (f" ({why})" if why else ""))
        _tell(False)
        return "Co-work mode off." + (f" {why[:1].upper() + why[1:]}." if why else "")
    return "Co-work mode wasn't on."


def pause() -> str:
    if not _state["on"]:
        return ""
    _state["paused"] = True
    print("[Co-work] paused")
    _tell(True)
    return "Okay, I'll wait. Say I'm back when you want me."


def resume() -> str:
    if not _state["on"]:
        return ""
    _state.update(paused=False, last=time.time())
    print("[Co-work] listening again")
    _tell(True)
    return "I'm here."


def touch():
    _state["last"] = time.time()


def expired() -> bool:
    return _state["on"] and time.time() - _state["last"] > IDLE_OFF


def accept(text: str, audio=None) -> str | None:
    """What you said while co-work is listening: the command, or None when it isn't for him (just "um", or not your
    voice when the voice check is on). "hold on" / "I'm back" are handled by the instant commands."""
    t = " ".join((text or "").split()).strip()
    if not t or FILLER.fullmatch(t):
        return None
    if _state["voice_only"] and audio is not None:
        try:
            import speaker_check
            if speaker_check.check(audio) is False:
                print(f"[Co-work] (not your voice — ignored): {t!r}")
                return None
        except Exception:
            pass
    touch()
    return t


def resume_line(text: str) -> bool:
    """While paused (no "Jarvis" said): is this "I'm back"?"""
    return bool(RESUME.fullmatch(text or ""))


NOTE = ("\n(CO-WORK MODE is on: you're working alongside them and they're talking to you continuously, without saying "
        "your name. Talk like a coworker sitting next to them: ONE or TWO short sentences, said out loud, back and "
        "forth; more only if they ask for detail. When their screens are attached above, answer straight from them "
        "(no need to call screen_process again unless you need a closer look). If they're not attached and you need "
        "to see something, look with screen_process. Trust what you read on a screen: if a number is different "
        "later, the screen changed; never say you made earlier readings up. Games (a Roblox stock market and the "
        "like): give straight calls, it's play money. REAL money (real stocks, crypto, their bank): read and "
        "explain, look things up, but you're not a financial advisor: no buy / sell / hold calls, and never press or "
        "type into anything that buys, sells or moves real money.)")

# Nov 16 (owner: "Yes, send them right away"): when what he says is about the screen, the screens go WITH his words,
# so Claude answers in one go instead of first asking to look (that extra round was ~2.5 s every time).
_SCREENY = re.compile(
    r"\b(?:this|that|these|those|here|there|it'?s|screen|monitor|window|error|bug|crash|warning|code|line|function|"
    r"file|output|chart|graph|candle|price|stock|market|trade|position|short|long|buy|sell|leverage|liquidat\w*|"
    r"net ?worth|cash|balance|profit|loss|look|see|check|read|wrong|broken|working|happening|going on|"
    r"what do you think|what should i|should i|how(?:'s| is| am| are| does| do)|why|which|where)\b", re.I)
_NOT_SCREENY = re.compile(r"^\W*(?:(?:ok(?:ay)?|yeah|yep|yes|no|nah|thanks|thank you|cool|nice|lol|bet|alright|"
                          r"all right|got it|kind of crazy|crazy|sick|damn|wow)\b[\W]*)+$", re.I)


def needs_screen(text: str) -> bool:
    t = " ".join((text or "").split())
    if not t or _NOT_SCREENY.match(t) or len(t.split()) < 2:
        return False
    if re.match(r"\W*(?:open|launch|start|close|play|pause|skip|turn|set|mute|unmute|volume|remind|text|message|"
                r"call|send|stop|hold on|i'?m back)\b", t, re.I):
        return False                                   # (doing something, not asking about the screen)
    return bool(_SCREENY.search(t))


def status() -> str:
    if not _state["on"]:
        return "Co-work mode is off."
    mins = int((time.time() - _state["since"]) // 60)
    return (f"Co-work mode is on ({mins} min)" + (", paused until you say I'm back" if _state["paused"] else "")
            + (", listening only to your voice" if _state["voice_only"] else "") + ".")


def cowork(action: str = "status", **_) -> str:
    a = (action or "status").lower().strip()
    if a in ("on", "start", "begin", "enable"):
        return start()
    if a in ("off", "stop", "end", "disable"):
        return stop()
    if a in ("pause", "hold", "wait"):
        return pause() or "Co-work mode isn't on."
    if a in ("resume", "continue", "back", "unpause"):
        return resume() or "Co-work mode isn't on."
    return status()


TOOLS = {"cowork": cowork}

DECLARATIONS = [{
    "name": "cowork",
    "description": ("Co-work mode: you listen the whole time (no 'Jarvis' needed) and work alongside the user, looking "
                    "at their screens when it helps. on = start it ('let's work together', 'co-work mode'); off = stop; "
                    "pause = they're talking to someone else ('hold on'); resume = 'I'm back'; status."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "on | off | pause | resume | status"}}, "required": ["action"]},
}]
