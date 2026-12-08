"""Things Jarvis says ON HIS OWN (not answers to you): when they're said, and how (Nov 30, b310).

Owner, Nov 30:
- On a call ("i could be on a call or smth"): he doesn't speak up on his own. A question shows the Yes / No / mic
  pop-up with the question written on it; anything else shows as a small card. When YOU talk to him, he answers
  out loud as before (at the quieter call volume, call_watch.py).
- In a game: things that can wait (a remark, a suggestion, a price drop) wait until you tab out or stop touching
  the keys and mouse for a bit. Timers, alarms, reminders and anything you asked for still come on time.
- Small things that land close together are said as one line instead of one interruption each.

Anything going wrong in here = said straight away, like before.
"""
import re
import time

# kinds that always come on time (timers, alarms, reminders, "say this out loud" from the phone, screen control
# finishing something you asked for). Keys are the module that asked (main._caller_key) or the key passed in.
URGENT_KEYS = ("timers", "reminders", "everyday", "screen_control", "scheduled", "update")
URGENT_NOTES = ("said out loud on request",)
# kinds that show their own card or ring on screen, so a silent extra card isn't needed for them
OWN_CARD_KEYS = ("timers", "reminders", "everyday")

GROUP_QUIET = 12.0      # a small thing waits this long for others to join it…
GROUP_MAX = 60.0        # …but never longer than this in total
GAME_IDLE = 15.0        # in a game: no keys / mouse for this long counts as a pause
GAME_HOLD_MAX = 45 * 60 # never hold something for more than this, even mid-game


def urgent(key: str, note: str = "") -> bool:
    k = (key or "").split(":")[0].lower()
    return k in URGENT_KEYS or (note or "") in URGENT_NOTES


def own_card(key: str) -> bool:
    return (key or "").split(":")[0].lower() in OWN_CARD_KEYS


def on_call() -> str:
    try:
        import call_watch
        return call_watch.on_call() or ""
    except Exception:
        return ""


def _foreground_exe() -> str:
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        import psutil
        return psutil.Process(pid.value).exe() or ""
    except Exception:
        return ""


def game_in_front() -> str:
    """The game you're playing right now ('' = none): the window in front belongs to a Steam / Epic game."""
    exe = _foreground_exe()
    if not exe:
        return ""
    try:
        import immersive
        return immersive.Watcher._game_name(exe) or ""
    except Exception:
        return ""


def playing_now() -> str:
    """A game is in front AND you're using it (a pause = no keys / mouse for GAME_IDLE seconds)."""
    g = game_in_front()
    if not g:
        return ""
    try:
        import immersive
        if immersive.idle_seconds() >= GAME_IDLE:
            return ""
    except Exception:
        pass
    return g


def join(lines: list) -> str:
    """Several small things -> one line: 'A. Also, B. And one more: C.'"""
    lines = [l.strip() for l in lines if l and l.strip()]
    if len(lines) <= 1:
        return lines[0] if lines else ""
    out = [lines[0] if re.search(r"[.!?]$", lines[0]) else lines[0] + "."]
    for i, l in enumerate(lines[1:], 1):
        l = l if re.search(r"[.!?]$", l) else l + "."
        out.append(("Also, " if i == 1 else "And one more: ") + l)
    return " ".join(out)


class Pending:
    """Small things waiting to be said together (and, in a game, until a pause)."""

    def __init__(self):
        self.items = []          # (text, note, key, added_at)

    def add(self, text, note, key):
        self.items.append((text, note, key, time.time()))

    def ready(self, now=None, playing=None) -> bool:
        if not self.items:
            return False
        now = now or time.time()
        first, last = self.items[0][3], self.items[-1][3]
        if now - first >= GAME_HOLD_MAX:
            return True
        if (playing_now() if playing is None else playing):
            return False
        return now - last >= GROUP_QUIET or now - first >= GROUP_MAX

    def take(self):
        items, self.items = self.items, []
        text = join([i[0] for i in items])
        notes = "; ".join(sorted({i[1] for i in items if i[1]}))
        keys = [i[2] for i in items]
        return text, notes, keys
