"""Watches the PC's lock state and how long you've been idle.

1. Unlock alerts: when the PC goes from locked to unlocked, you get a Discord DM ("Your PC was just unlocked").
   It's sent ONLY to your phone, never shown or spoken on the PC — because it might not be you sitting down.
2. Auto-lock: if you've been idle for a while (default 30 min) and you're not watching something or in a
   game, Jarvis locks the PC for you (same as Windows+L) instead of leaving it sitting unlocked.

Config: unlock_alerts (default on), auto_lock_min (default 30; 0 = off).
"""
import ctypes
import re
import threading
import time
try:
    from ctypes import wintypes                         # Windows only (this whole module is Windows-only at runtime)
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
    u.OpenInputDesktop.restype = wintypes.HANDLE          # 64-bit-safe handle types
    u.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    u.CloseDesktop.argtypes = [wintypes.HANDLE]
    u.GetUserObjectInformationW.restype = wintypes.BOOL
    u.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID,
                                            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    _desk_setup = True


def is_locked() -> bool:
    """True when the PC is locked (the secure desktop / Winlogon is the active input desktop)."""
    _setup_desk()
    user32 = ctypes.windll.user32
    MAXIMUM_ALLOWED = 0x02000000
    UOI_NAME = 2
    hdesk = user32.OpenInputDesktop(0, False, MAXIMUM_ALLOWED)
    if not hdesk:
        return True                                   # couldn't open the input desktop = it's the lock screen
    try:
        need = wintypes.DWORD(0)
        user32.GetUserObjectInformationW(hdesk, UOI_NAME, None, 0, ctypes.byref(need))
        buf = ctypes.create_unicode_buffer(max(need.value, 2) // 2 + 1)
        if user32.GetUserObjectInformationW(hdesk, UOI_NAME, buf, need.value, ctypes.byref(need)):
            return buf.value.strip().lower() != "default"
        return False
    finally:
        user32.CloseDesktop(hdesk)


def _idle_seconds() -> float:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(li)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return max(0.0, (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0)


_WATCH = re.compile(r"youtube|netflix|twitch|prime video|disney\+|hulu|crunchyroll|vlc|media player|plex|kick|movie",
                    re.I)


def _media_playing() -> bool:
    """Windows itself says something is playing (any app or browser tab: Netflix, a site's video player, VLC…)."""
    try:
        import media_now
        return any((r.get("status") or "") == "Playing" for r in media_now._run())
    except Exception:
        return False


def _fullscreen() -> bool:
    """The window in front fills its whole screen (a film or game in fullscreen)."""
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
    """Sound is coming out of the speakers right now (checked a few times over a second, so one beep doesn't count)."""
    try:
        import comtypes
        comtypes.CoInitialize()                         # (this runs on Jarvis's background thread)
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        dev = AudioUtilities.GetSpeakers()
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
    """A film or a game is on — don't auto-lock in the middle of that.
    Nov 15: "I was watching a movie so comfortable but then Jarvis made me idle and I had to get up" — it only
    knew a film by a handful of site names in the window title. Now anything Windows says is playing, a fullscreen
    window, or sound actually coming out counts too."""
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
            return str(r).startswith("Sent")            # "isn't connected right now" etc. = not sent, retry later
    except Exception as e:
        print(f"[Guard] couldn't DM: {e}")
    return False


LAST_ALERT = [0.0]          # when the last sign-in / unlock alert went to the phone


def _alert(text: str) -> bool:
    """Nov 23: a sign-in / unlock DM, remembered. He replied "that was me" to one and the phone side had no record
    of it, so the AI said the alert wasn't real. Now he knows he sent it, and "that was me" gets a plain answer."""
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
    """'9:05 AM' — works on Windows (no %-I there)."""
    return time.strftime("%I:%M %p", time.localtime(t)).lstrip("0")


_LOGIN_FILE = None


def _login_time() -> float:
    """When this Windows session was signed into (falls back to when the PC booted)."""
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
    """Jarvis can't see a lock->unlock if he wasn't running (PC was off / signed out). So when he starts, if
    Windows was signed into in the last few minutes, treat it like an unlock: DM the phone (once per sign-in)."""
    if not _flag("unlock_alerts", True):
        return
    from pathlib import Path
    try:
        login = _login_time()
    except Exception as e:
        print(f"[Guard] couldn't read sign-in time: {e}")
        return
    if time.time() - login > 10 * 60:                   # Jarvis just restarted mid-session — not a new sign-in
        return
    mark = Path(__file__).resolve().parent / "config" / "last_login_alert.txt"
    try:
        if mark.exists() and abs(float(mark.read_text().strip() or 0) - login) < 5:
            return                                      # already told you about this sign-in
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
    for _ in range(12):                                 # right after boot the network / bot may not be up yet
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
    """Lock the PC now (auto-lock, or background thinking deciding at auto-lock time)."""
    try:
        if not ctypes.windll.user32.LockWorkStation():
            return "NOT DONE: Windows didn't lock"
    except Exception as e:
        return f"NOT DONE: {e}"
    print(f"[Guard] 🔒 locked ({reason})")
    try:
        import self_aware                               # (so he knows HE did it: Nov 15)
        self_aware.record("locked the PC", reason[:150])
    except Exception:
        pass
    return "Locked."


def _old_lock_rule():
    """Backup for background thinking: the plain rule (lock unless a film / game / sound is on)."""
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
    was_locked = is_locked()
    auto_locked_at = 0.0                               # so we only auto-lock once per idle stretch
    brain_asked_at = 0.0                               # (background thinking: when he was last asked about it)
    while True:
        try:
            locked = is_locked()
            if locked and not was_locked:
                auto_locked_at = 0.0                   # a fresh lock: arm auto-lock again for next time
            if was_locked and not locked:
                # just unlocked — might not be you, so phone only, nothing on the PC
                try:
                    import system_lock
                    held = system_lock.armed()
                except Exception:
                    held = False
                if held:
                    system_lock.on_unlocked()          # screen back up + "someone just unlocked it" DM
                    print("[Guard] 🔓 PC unlocked while System Lock is armed")
                elif _flag("unlock_alerts", True):
                    when = _clock()
                    sent = _alert(f"Sir, your PC was just unlocked at {when}.")   # (replying "that's not me" still works)
                    print(f"[Guard] 🔓 PC unlocked ({'DM sent' if sent else 'no phone link'})")
            was_locked = locked

            mins = int(_flag("auto_lock_min", 30) or 0)
            if mins and not locked:
                idle = _idle_seconds()
                if idle < mins * 60:
                    brain_asked_at = 0.0
                elif time.time() - auto_locked_at > 60:
                    # Nov 15 (step 2): with background thinking on, the timer doesn't lock — it tells him and HE
                    # decides (asked again every 10 more idle minutes). Not in charge -> the old rule, as before.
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
