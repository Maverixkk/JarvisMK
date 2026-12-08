"""INCOGNITO (Dec 1, owner: "make an incognito mode and all places where its blue change to gray and have the incognito
mode like a little icon that suits him like how claude has the ghost").

While it's on, nothing from the conversation is kept: no memory saves (brain_learn, the learner, "remember that"),
no Daily note lines, no conversation carry-over to the next start, no learned shortcuts, no command history or
"do that again" log. He still answers and does everything as normal. The window, the pop-up orb and the words under
it turn grey instead of blue (ui_mk.apply_incognito), and the header shows his dotted ghost.

Never saved to the settings file: it's always off when Jarvis starts, so it can't be left on by accident and quietly
stop him learning for days.
"""
import threading

_on = [False]
_lock = threading.Lock()
listeners: list = []          # called with (on: bool) from any thread (the window hooks in through a Qt signal)


def on() -> bool:
    return _on[0]


def set_on(on_: bool) -> str:
    on_ = bool(on_)
    with _lock:
        changed = _on[0] != on_
        _on[0] = on_
    if changed:
        print(f"[Incognito] {'on: nothing from here on is kept' if on_ else 'off: remembering again'}")
        for fn in list(listeners):
            try:
                fn(on_)
            except Exception as e:
                print(f"[Incognito] ⚠️ {e}")
    if on_:
        return ("Incognito on. Nothing from here on is remembered until it's off." if changed else
                "Incognito is already on.")
    return "Incognito off. I'll remember things again." if changed else "Incognito is already off."


def incognito_mode(action: str = "status", **_) -> str:
    a = (action or "status").lower()
    if a in ("on", "enable", "start"):
        return set_on(True)
    if a in ("off", "disable", "stop"):
        return set_on(False)
    if a == "toggle":
        return set_on(not on())
    return "Incognito is on: nothing is being remembered." if on() else "Incognito is off."


TOOLS = {"incognito_mode": incognito_mode}
DECLARATIONS = [{
    "name": "incognito_mode",
    "description": ("Incognito mode (like a private window): while on, nothing from the conversation is remembered "
                    "or saved (no memory, no daily log, no learned shortcuts); everything else works as normal and "
                    "the window turns grey. Use for any wording: 'go incognito', 'private mode', 'don't remember any of "
                    "this', 'off the record', 'stop incognito', 'are you remembering this?'. Always off after a "
                    "restart. action on | off | toggle | status."),
    "parameters": {"type": "object", "properties": {"action": {"type": "string", "description": "on | off | toggle | status"}},
                   "required": ["action"]},
}]
