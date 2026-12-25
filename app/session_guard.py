import ctypes
import re
import threading
import time
try:
    from ctypes import wintypes
except Exception:
    wintypes = None

_CFG = None
_started = False


def _cfg() -> dict:
    global _CFG
    import json
    from pathlib import Path
    try:
        _CFG = json.loads((Path(__file__).resolve().parent / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        _CFG = _CFG or {}
    return _CFG


def _flag(key: str, default):
    v = _cfg().get(key, default)
    return v


_desk_setup = False


def _setup_desk():
    global _desk_setup
    if _desk_setup:
        return
    u = ctypes.windll.user32
    u.OpenInputDesktop.restype = wintypes.HANDLE
    u.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    u.CloseDesktop.argtypes = [wintypes.HANDLE]
    u.GetUserObjectInformationW.restype = wintypes.BOOL
    u.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID,
                                            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    _desk_setup = True


def is_locked() -> bool:
    _setup_desk()
    user32 = ctypes.windll.user32
    MAXIMUM_ALLOWED = 0x02000000
    UOI_NAME = 2
    hdesk = user32.OpenInputDesktop(0, False, MAXIMUM_ALLOWED)
    if not hdesk:
        return True
    try:
        need = wintypes.DWORD(0)
        user32.GetUserObjectInformationW(hdesk, UOI_NAME, None, 0, ctypes.byref(need))
        buf = ctypes.create_unicode_buffer(max(need.value, 2) // 2 + 1)
        if user32.GetUserObjectInformationW(hdesk, UOI_NAME, buf, need.value, ctypes.byref(need)):
            return buf.value.strip().lower() != "default"
        return False
    finally:
        user32.CloseDesktop(hdesk)


def _signed_in_unlocked():
    try:
        wts = ctypes.WinDLL("wtsapi32")
        wts.WTSQuerySessionInformationW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                                                    ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
        wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        buf, n = ctypes.c_void_p(), wintypes.DWORD()
        if not wts.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(buf), ctypes.byref(n)):
            return None
        try:
            flag = int.from_bytes(ctypes.string_at(buf, n.value)[16:20], "little") if n.value >= 20 else -1
        finally:
            wts.WTSFreeMemory(buf)
        return {0: False, 1: True}.get(flag)
    except Exception:
        return None


def pc_locked() -> bool:
    return is_locked() and _signed_in_unlocked() is not True


def _idle_seconds() -> float:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(li)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return max(0.0, ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0)


_WATCH = re.compile(r"youtube|netflix|twitch|prime video|disney\+|hulu|crunchyroll|vlc|media player|plex|kick|movie",
                    re.I)


def _media_playing() -> bool:
    try:
        import media_now
        return any((r.get("status") or "") == "Playing" for r in media_now._run())
    except Exception:
        return False


def _fullscreen() -> bool:
    try:
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        if not h or h == u.GetShellWindow() or h == u.GetDesktopWindow():
            return False
        r = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))

        class MI(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]
        mi = MI()
        mi.cbSize = ctypes.sizeof(MI)
        u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(mi))
        m = mi.rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    except Exception:
        return False


def _sound_playing() -> bool:
    try:
        import comtypes
        comtypes.CoInitialize()
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        dev = AudioUtilities.GetSpeakers()
        dev = getattr(dev, "_dev", dev)
        meter = dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None).QueryInterface(IAudioMeterInformation)
        hits = 0
        for _ in range(5):
            if meter.GetPeakValue() > 0.01:
                hits += 1
            time.sleep(0.25)
        return hits >= 3
    except Exception:
        return False


def _busy_watching() -> bool:
    try:
        import awareness
        snap = awareness.snapshot()
        if snap.get("game"):
            return True
        title = ((snap.get("focused") or ("", ""))[0] or "")
        if _WATCH.search(title):
            return True
    except Exception:
        pass
    return _media_playing() or _fullscreen() or _sound_playing()


def _dm(text: str) -> bool:
    try:
        import phone_link
        if phone_link.configured():
            r = phone_link.send_to_phone(action="message", text=text)
            return str(r).startswith("Sent")
    except Exception as e:
        print(f"[Guard] couldn't DM: {e}")
    return False


LAST_ALERT = [0.0]


def _alert(text: str) -> bool:
    sent = _dm(text)
    if sent:
        LAST_ALERT[0] = time.time()
        try:
            import self_aware
            self_aware.record("sent their phone a sign-in / unlock alert", text)
        except Exception:
            pass
    return sent


def alert_recent(hours: float = 3) -> bool:
    return time.time() - LAST_ALERT[0] < hours * 3600


def _clock(t: float | None = None) -> str:
    return time.strftime("%I:%M %p", time.localtime(t)).lstrip("0")


_LOGIN_FILE = None


def _login_time() -> float:
    import psutil
    import getpass
    me = getpass.getuser().lower()
    try:
        times = [u.started for u in psutil.users() if (u.name or "").lower().split("\\")[-1] == me and u.started]
        if times:
            return max(times)
    except Exception:
        pass
    return psutil.boot_time()


def _startup_check():
    if not _flag("unlock_alerts", True):
        return
    from pathlib import Path
    try:
        login = _login_time()
    except Exception as e:
        print(f"[Guard] couldn't read sign-in time: {e}")
        return
    if time.time() - login > 10 * 60:
        return
    mark = Path(__file__).resolve().parent / "config" / "last_login_alert.txt"
    try:
        if mark.exists() and abs(float(mark.read_text().strip() or 0) - login) < 5:
            return
    except Exception:
        pass
    try:
        import system_lock
        held = system_lock.armed()
    except Exception:
        held = False
    msg = (f"Sir, your PC was just turned on and signed into at {_clock(login)}. " +
           ("System Lock is still on, so the SYSTEM LOCK screen is holding them." if held
            else "If that wasn't you, reply \"that's not me\"."))
    for _ in range(12):
        if _alert(msg):
            print("[Guard] 🔓 fresh sign-in — DM sent")
            try:
                mark.parent.mkdir(parents=True, exist_ok=True)
                mark.write_text(str(login))
            except Exception:
                pass
            return
        time.sleep(15)
    print("[Guard] fresh sign-in, but couldn't reach the phone")


def lock_now(reason: str = "") -> str:
    try:
        if not ctypes.windll.user32.LockWorkStation():
            return "NOT DONE: Windows didn't lock"
    except Exception as e:
        return f"NOT DONE: {e}"
    print(f"[Guard] 🔒 locked ({reason})")
    try:
        import self_aware
        self_aware.record("locked the PC", reason[:150])
    except Exception:
        pass
    return "Locked."


def _old_lock_rule():
    if not is_locked() and not _busy_watching():
        lock_now("auto-lock (old rule: background thinking wasn't available)")


def _loop():
    try:
        import background_brain
        background_brain.LOCK[0] = lock_now
        background_brain.OLD_LOCK_RULE[0] = _old_lock_rule
    except Exception:
        pass
    threading.Thread(target=_startup_check, daemon=True, name="login-alert").start()
    was_locked = pc_locked()
    auto_locked_at = 0.0
    brain_asked_at = 0.0
    while True:
        try:
            locked = pc_locked()
            if locked and not was_locked:
                auto_locked_at = 0.0
            if was_locked and not locked:
                try:
                    import system_lock
                    held = system_lock.armed()
                except Exception:
                    held = False
                if held:
                    system_lock.on_unlocked()
                    print("[Guard] 🔓 PC unlocked while System Lock is armed")
                elif _flag("unlock_alerts", True):
                    when = _clock()
                    sent = _alert(f"Sir, your PC was just unlocked at {when}.")
                    print(f"[Guard] 🔓 PC unlocked ({'DM sent' if sent else 'no phone link'})")
            was_locked = locked

            mins = int(_flag("auto_lock_min", 30) or 0)
            if mins and not locked:
                idle = _idle_seconds()
                if idle < mins * 60:
                    brain_asked_at = 0.0
                elif time.time() - auto_locked_at > 60:
                    handed = False
                    try:
                        import background_brain
                        if background_brain.in_charge():
                            handed = True
                            if time.time() - brain_asked_at >= 600:
                                brain_asked_at = time.time()
                                background_brain.lock_time(idle)
                    except Exception:
                        handed = False
                    if not handed and not _busy_watching():
                        auto_locked_at = time.time()
                        lock_now(f"auto-lock: {idle / 60:.0f} min with no mouse or keyboard")
        except Exception as e:
            print(f"[Guard] ⚠️ {e}")
        time.sleep(5)


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, daemon=True, name="session-guard").start()
    print("[Guard] watching lock state (unlock alerts) and idle (auto-lock)")
