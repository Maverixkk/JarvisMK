import re
import time

URGENT_KEYS = ("timers", "reminders", "everyday", "screen_control", "scheduled", "update")
URGENT_NOTES = ("said out loud on request",)
OWN_CARD_KEYS = ("timers", "reminders", "everyday")

GROUP_QUIET = 12.0
GROUP_MAX = 60.0
GAME_IDLE = 15.0
GAME_HOLD_MAX = 45 * 60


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
    exe = _foreground_exe()
    if not exe:
        return ""
    try:
        import immersive
        return immersive.Watcher._game_name(exe) or ""
    except Exception:
        return ""


def playing_now() -> str:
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
    lines = [l.strip() for l in lines if l and l.strip()]
    if len(lines) <= 1:
        return lines[0] if lines else ""
    out = [lines[0] if re.search(r"[.!?]$", lines[0]) else lines[0] + "."]
    for i, l in enumerate(lines[1:], 1):
        l = l if re.search(r"[.!?]$", l) else l + "."
        out.append(("Also, " if i == 1 else "And one more: ") + l)
    return " ".join(out)


class Pending:

    def __init__(self):
        self.items = []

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
