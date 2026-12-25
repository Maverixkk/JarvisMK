import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "dnd.json"
_until = 0.0
_before = 1
_revert_timer = None
_lock = threading.Lock()
_TOAST_KEY = r"Software\Microsoft\Windows\CurrentVersion\PushNotifications"


def quiet() -> bool:
    return time.time() < _until


def _toasts() -> int:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _TOAST_KEY) as k:
            return int(winreg.QueryValueEx(k, "ToastEnabled")[0])
    except Exception:
        return 1


def _remember():
    try:
        STATE.write_text(json.dumps({"until": _until, "before": _before}), encoding="utf-8")
    except Exception as e:
        print(f"[DND] couldn't save: {e}")


def _set_toasts(enabled: bool):
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _TOAST_KEY) as k:
            winreg.SetValueEx(k, "ToastEnabled", 0, winreg.REG_DWORD, 1 if enabled else 0)
    except Exception as e:
        print(f"[DND] couldn't toggle Windows notifications: {e}")


def _parse_minutes(text: str) -> float:
    import timers
    t = (text or "").strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", t) and float(t) > 0:
        return float(t)
    return timers.seconds(t) / 60 or 60


def on(minutes: float) -> str:
    global _until, _before
    with _lock:
        if not _until:
            _before = _toasts()
        _until = time.time() + minutes * 60
        _remember()
        _set_toasts(False)
        _watch()
    import timers
    human = "an hour" if minutes == 60 else timers._human(minutes * 60)
    return f"Notifications silenced for {human}, sir. I'll keep quiet too."


def _watch():
    global _revert_timer
    if _revert_timer is not None:
        _revert_timer.cancel()

    def go():
        if not _until or _revert_timer is not me:
            return
        if _until - time.time() > 0.05:
            with _lock:
                _watch()
        else:
            off()
    me = _revert_timer = threading.Timer(min(30.0, max(0.0, _until - time.time())), go)
    me.daemon = True
    me.start()


def start():
    global _until, _before
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        until, before = float(d.get("until") or 0), int(d.get("before", 1))
    except Exception:
        return
    if not until or _until:
        return
    with _lock:
        _until, _before = until, before
    if until > time.time():
        with _lock:
            _set_toasts(False)
            _watch()
    else:
        off()


def closing():
    if _until and _before:
        _set_toasts(True)


def off(*_):
    global _until, _revert_timer
    with _lock:
        if not _until:
            return
        _until = 0.0
        _remember()
        if _before:
            _set_toasts(True)
        if _revert_timer is not None:
            _revert_timer.cancel()
            _revert_timer = None


def silence(action: str = "on", duration: str = "", **_) -> str:
    act = (action or "on").lower()
    if act in ("off", "stop", "unsilence", "resume", "end"):
        if not quiet() and _toasts():
            return "Notifications are already on, sir."
        off()
        if not _toasts():
            _set_toasts(True)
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
