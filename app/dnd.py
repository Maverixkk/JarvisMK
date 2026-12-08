"""'Silence notifications for an hour': turns off Windows notification banners (and quietens Jarvis's own
spoken pop-ups), then turns them back on automatically when the time's up.

Windows toasts are switched off via the user's own notification setting (reversible registry flag), so nothing
pops up while it's on. Jarvis still answers you — he just won't speak up on his own until it's over.
"""
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
_until = 0.0
_revert_timer = None
_lock = threading.Lock()
_TOAST_KEY = r"Software\Microsoft\Windows\CurrentVersion\PushNotifications"


def quiet() -> bool:
    return time.time() < _until


def _set_toasts(enabled: bool):
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _TOAST_KEY) as k:
            winreg.SetValueEx(k, "ToastEnabled", 0, winreg.REG_DWORD, 1 if enabled else 0)
    except Exception as e:
        print(f"[DND] couldn't toggle Windows notifications: {e}")


def _parse_minutes(text: str) -> float:
    t = " ".join((text or "").lower().split())
    total = 0.0
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b", t):
        n = float(m.group(1))
        total += n * 60 if m.group(2)[0] == "h" else n
    if total <= 0:
        if re.search(r"an hour|1 hour", t):
            total = 60
        elif re.search(r"half an hour", t):
            total = 30
        else:
            total = 60                                   # default: an hour
    return total


def on(minutes: float) -> str:
    global _until, _revert_timer
    with _lock:
        _until = time.time() + minutes * 60
        _set_toasts(False)
        if _revert_timer is not None:
            _revert_timer.cancel()
        _revert_timer = threading.Timer(minutes * 60, off)
        _revert_timer.daemon = True
        _revert_timer.start()
    human = f"{int(minutes)} minutes" if minutes < 60 else ("an hour" if minutes == 60 else f"{minutes / 60:.0f} hours")
    return f"Notifications silenced for {human}, sir. I'll keep quiet too."


def off(*_):
    global _until, _revert_timer
    with _lock:
        _until = 0.0
        _set_toasts(True)
        if _revert_timer is not None:
            _revert_timer.cancel()
            _revert_timer = None


def silence(action: str = "on", duration: str = "", **_) -> str:
    act = (action or "on").lower()
    if act in ("off", "stop", "unsilence", "resume", "end"):
        if not quiet():
            return "Notifications are already on, sir."
        off()
        return "Notifications back on, sir."
    return on(_parse_minutes(duration))


TOOLS = {"silence_notifications": silence}
DECLARATIONS = [{
    "name": "silence_notifications",
    "description": ("Mute Windows notification pop-ups (and Jarvis's own spoken alerts) for a while, then turn them "
                    "back on automatically. 'silence notifications for an hour', 'mute notifications for 30 minutes', "
                    "'do not disturb'. action 'on' (default) with duration; 'off' to end it early."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "on | off"},
        "duration": {"type": "string", "description": "how long, e.g. 'an hour', '30 minutes'"}}, "required": []},
}]
