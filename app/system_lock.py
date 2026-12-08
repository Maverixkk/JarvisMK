"""SYSTEM LOCK — the "that's not me" lockdown.

When you get an unlock alert on your phone and reply "that's not me":
  1. the PC locks straight away (same as Windows+L),
  2. every app is closed behind the lock (the steel-door way: apps are asked to close, nothing with
     unsaved work is force-killed),
  3. a full-screen SYSTEM LOCK screen goes up on every monitor, with a passcode box. It's waiting there for
     whoever unlocks Windows next.

The passcode is your Jarvis PIN. Right code -> "DISARMED", the screen drops and your phone gets a DM.
3 wrong codes -> the PC locks again and your phone is told. You can also disarm from your phone ("disarm",
asks for your PIN on the keypad).

While it's armed, Jarvis ignores everything said or typed at the PC (only your phone can talk to him), and it
stays armed through a Jarvis restart or a reboot until the right code is entered.

While it's up, the PC is actually held (not just covered):
  - the taskbar is hidden, and the keys that get round a full-screen window do nothing — Windows key,
    Alt+Tab, Alt+Esc, Ctrl+Esc, Alt+F4, Alt+Space, Ctrl+Shift+Esc (Task Manager);
  - Jarvis's tray icon is hidden and "Quit Jarvis" is refused;
  - a small backup program (lock_guard.py) starts Jarvis straight back up — lock screen and all — if he's
    killed, and Jarvis restarts the backup if that's killed. Both stop the moment the right code is entered.
Ctrl+Alt+Del can't be blocked by any app (Windows keeps it for itself) — from there someone could still lock,
sign out or open Task Manager, but killing Jarvis just brings the lock screen back.
It's a second wall on top of your Windows PIN, not a replacement for it.
"""
import ctypes
import re
import threading
import time

_bridge = None

# what the lock screen says to whoever's at the keyboard (one picked each time it goes up)
INTRUDER_LINES = [
    "Unauthorised access detected. This system is under my protection.",
    "I'm afraid you're not who I was expecting. This PC is locked.",
    "Intruder detected. The owner has been notified — I'd step away from the keyboard.",
    "Good evening. You appear to be in the wrong chair. Access denied.",
    "This workstation is protected by J.A.R.V.I.S. Every keystroke is being reported.",
    "Security protocol engaged. Nothing on this machine is available to you.",
]
WRONG_LINES = [
    "That isn't it. I'd reconsider.",
    "Incorrect. The owner has been informed.",
    "Wrong again. I'm keeping count.",
]
_screens = []                 # the overlay windows (one per monitor)
_wrong = 0
MAX_WRONG = 3

_NOT_ME_CORE = (r"(?:(?:no+|nope)[,\s]+)?(?:that'?s not me|that is not me|that was ?n'?t me|that was not me|wasn'?t me|"
                r"not me|it'?s not me|it is not me|it wasn'?t me|system lock|engage system lock|lock it down)")
_NOT_ME = re.compile(rf"^(hey\s+)?(jarvis[,\s]+)?{_NOT_ME_CORE}([\s,.!]+{_NOT_ME_CORE})*[\s.!?]*$", re.I)
# "it's me" while the lock is on = you want to disarm (still asks for your PIN)
_ITS_ME = re.compile(r"^(no+[,\s]+|nah[,\s]+|relax[,\s]+|jarvis[,\s]+)*(it'?s|it is|that was|that'?s|that is|"
                     r"this is) (just )?me( jarvis)?([\s,.!]+(it'?s|it is) (just )?me)*[\s.!]*$", re.I)
_DISARM = re.compile(r"^(jarvis[,\s]+)?disarm( the)?( system lock)?[\s.!]*$", re.I)


def _cfg() -> dict:
    import pinpad
    return pinpad._cfg()


def _save(d: dict):
    import pinpad
    pinpad._save(d)


def armed() -> bool:
    return bool(_cfg().get("system_lock_armed"))


def is_not_me(text: str) -> bool:
    return bool(_NOT_ME.match((text or "").strip()))


def is_disarm(text: str) -> bool:
    return bool(_DISARM.match((text or "").strip()))


def is_its_me(text: str) -> bool:
    return bool(_ITS_ME.match((text or "").strip()))


def _dm(text: str):
    try:
        import phone_link
        phone_link.send_to_phone(action="message", text=text)
    except Exception as e:
        print(f"[SystemLock] couldn't DM: {e}")


_voice_lock = threading.Lock()
_line = [""]                  # the line on the screen right now (so what he says matches what they read)


def _say(text: str):
    """Say it out loud through the speakers, in the background, one line at a time."""
    def run():
        with _voice_lock:
            try:
                import voice_io
                # (Nov 23: "by J.A.R.V.I.S. Every keystroke" was said as "by Jarvis Every keystroke", one run-on
                # sentence: the name's last dot also ended the sentence, so it stays when a new sentence follows)
                spoken = re.sub(r"J\.A\.R\.V\.I\.S\.(?=\s+[A-Z])", "Jarvis.", text).replace("J.A.R.V.I.S.", "Jarvis")
                voice_io.speak(spoken, force=True)   # (even in quiet mode)
            except Exception as e:
                print(f"[SystemLock] couldn't speak: {e}")
    threading.Thread(target=run, daemon=True, name="lock-voice").start()


def _clock() -> str:
    return time.strftime("%I:%M %p").lstrip("0")


# ── engage / disarm ───────────────────────────────────────────────────────────
def engage() -> str:
    """Lock now, show the SYSTEM LOCK screen, close everything behind the lock. Returns a report."""
    global _wrong
    _wrong = 0
    import pinpad
    if not pinpad.has_pin():
        try:
            ctypes.windll.user32.LockWorkStation()
        except Exception:
            pass
        return ("PC locked with Windows+L, sir. System Lock itself needs a Jarvis PIN to disarm it, and none is set "
                "yet: add one in my window (Connect accounts → Phone PIN) and it'll work next time.")
    _save({"system_lock_armed": True})
    show()                                               # up before anyone can get back in
    try:
        ctypes.windll.user32.LockWorkStation()           # 1. Windows+L
    except Exception as e:
        print(f"[SystemLock] lock failed: {e}")
    closed = ""
    try:
        from actions import pc_files
        closed = pc_files.steel_door_protocol(lock=False)  # 2. close everything (behind the lock)
    except Exception as e:
        closed = f"couldn't close the apps ({e})"
    try:
        ctypes.windll.user32.LockWorkStation()           # in case anything woke the screen while closing
    except Exception:
        pass
    print(f"[SystemLock] 🔒 ENGAGED — {closed}")
    n = re.search(r"\d+", closed or "")
    if n:
        return f"Locked down, sir — they're not getting in. {n.group(0)} app{'s' if n.group(0) != '1' else ''} closed."
    return "Locked down, sir — they're not getting in." if not (closed or "").startswith("couldn't") else f"Locked, sir — {closed}."


def disarm(by: str = "the PC") -> str:
    global _wrong
    _wrong = 0
    _save({"system_lock_armed": False})
    hide()
    print(f"[SystemLock] ✅ disarmed from {by}")
    return "Unlocked, sir."


def on_unlocked():
    """session_guard calls this when the PC is unlocked while System Lock is armed."""
    show()
    if _screens:                                         # (if it has to go up fresh, putting it up says it)
        _say(_line[0] or INTRUDER_LINES[0])              # whoever's at the keyboard hears him
    _dm(f"Someone just got past your Windows PIN at {_clock()}, sir. They've met me instead — they're not getting in.")


# ── holding the PC: taskbar, keys, tray, backup ───────────────────────────────
tray_hooks = []               # ui.py adds a callable(on: bool) that hides / shows the tray icon
_keys = {"tid": 0, "thread": None}
_guard = {"proc": None, "checked": 0.0}


def _taskbar(show: bool):
    try:
        u = ctypes.windll.user32
        hwnds = []
        h = u.FindWindowW("Shell_TrayWnd", None)
        if h:
            hwnds.append(h)
        h = 0
        for _ in range(16):                                  # the taskbars on the other monitors
            h = u.FindWindowExW(None, h, "Shell_SecondaryTrayWnd", None)
            if not h:
                break
            hwnds.append(h)
        for h in hwnds:
            if bool(u.IsWindowVisible(h)) != show:
                u.ShowWindow(h, 5 if show else 0)            # SW_SHOW / SW_HIDE
    except Exception as e:
        print(f"[SystemLock] taskbar: {e}")


def _block_keys():
    """Low-level keyboard hook on its own thread: swallow the keys that get round the lock screen."""
    if _keys["thread"] is not None:
        return
    import ctypes.wintypes as w

    def run():
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        LRESULT = ctypes.c_ssize_t

        class KB(ctypes.Structure):
            _fields_ = [("vk", w.DWORD), ("scan", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                        ("extra", ctypes.c_size_t)]

        PROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)
        u.CallNextHookEx.argtypes = [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]
        u.CallNextHookEx.restype = LRESULT
        u.SetWindowsHookExW.argtypes = [ctypes.c_int, PROC, w.HINSTANCE, w.DWORD]
        u.SetWindowsHookExW.restype = w.HHOOK
        u.UnhookWindowsHookEx.argtypes = [w.HHOOK]
        k.GetModuleHandleW.restype = w.HMODULE
        down = lambda vk: bool(u.GetAsyncKeyState(vk) & 0x8000)

        def proc(code, wp, lp):
            if code == 0:
                vk = ctypes.cast(lp, ctypes.POINTER(KB)).contents.vk
                alt = bool(ctypes.cast(lp, ctypes.POINTER(KB)).contents.flags & 0x20)
                ctrl = down(0x11)
                if (vk in (0x5B, 0x5C)                                   # Windows keys
                        or (alt and vk in (0x09, 0x1B, 0x73, 0x20))     # Alt+Tab / Esc / F4 / Space
                        or (ctrl and vk == 0x1B)):                      # Ctrl+Esc, Ctrl+Shift+Esc
                    return 1
            return u.CallNextHookEx(None, code, wp, lp)

        cb = PROC(proc)
        _keys["cb"] = cb                                     # (keep it alive)
        _keys["tid"] = k.GetCurrentThreadId()
        hook = u.SetWindowsHookExW(13, cb, k.GetModuleHandleW(None), 0)    # WH_KEYBOARD_LL
        u.SetTimer(None, 0, 5000, None)                      # re-hook every 5s (Windows drops slow hooks)
        msg = w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0113:                        # WM_TIMER
                if hook:
                    u.UnhookWindowsHookEx(hook)
                hook = u.SetWindowsHookExW(13, cb, k.GetModuleHandleW(None), 0)
        if hook:
            u.UnhookWindowsHookEx(hook)

    _keys["thread"] = threading.Thread(target=run, daemon=True, name="lock-keys")
    _keys["thread"].start()


def _unblock_keys():
    tid = _keys.get("tid")
    if tid and _keys["thread"] is not None:
        try:
            ctypes.windll.user32.PostThreadMessageW(tid, 0x0012, 0, 0)    # WM_QUIT
        except Exception:
            pass
    _keys["tid"] = 0
    _keys["thread"] = None                               # (a new lock can start a fresh hook straight away)


def _guard_alive() -> bool:
    p = _guard["proc"]
    if p is not None and p.poll() is None:
        return True
    try:
        import psutil
        pid = _guard.get("pid")
        if pid and psutil.pid_exists(pid) and "lock_guard.py" in " ".join(psutil.Process(pid).cmdline()):
            return True
        for q in psutil.process_iter(["name", "cmdline"]):
            if "python" in (q.info["name"] or "").lower() and "lock_guard.py" in " ".join(q.info["cmdline"] or []):
                _guard["pid"] = q.pid                    # (one started by an earlier Jarvis)
                return True
    except Exception:
        pass
    return False


def _start_guard():
    """The backup that restarts Jarvis if he's killed while locked (quits itself once disarmed)."""
    _guard["checked"] = time.time()
    if not armed() or _guard_alive():
        return
    import subprocess
    import sys
    from pathlib import Path
    base = Path(__file__).resolve().parent
    py = Path(sys.executable)
    if py.name.lower() == "python.exe" and py.with_name("pythonw.exe").exists():
        py = py.with_name("pythonw.exe")
    try:
        _guard["proc"] = subprocess.Popen([str(py), str(base / "lock_guard.py")], cwd=str(base),
                                          creationflags=0x00000008 | 0x00000200, close_fds=True)
    except Exception as e:
        print(f"[SystemLock] backup didn't start: {e}")


def _hold(on: bool):
    """Everything that makes the screen an actual lock, not just a window on top."""
    _taskbar(not on)
    if on:
        _block_keys()
        _start_guard()
    else:
        _unblock_keys()
    for f in list(tray_hooks):
        try:
            f(on)
        except Exception:
            pass


# ── the screen (Qt, always on the GUI thread) ─────────────────────────────────
def setup_gui():
    """Call once on the GUI (main) thread, after the QApplication exists."""
    global _bridge
    from PyQt6.QtCore import QObject, pyqtSignal, QTimer

    class _Bridge(QObject):
        show_sig = pyqtSignal()
        hide_sig = pyqtSignal()

    _bridge = _Bridge()
    _bridge.show_sig.connect(_show_now)
    _bridge.hide_sig.connect(_hide_now)
    try:
        import pinpad
        if armed() and not pinpad.has_pin():             # can't be disarmed without a PIN: don't trap anyone
            _save({"system_lock_armed": False})
    except Exception:
        pass
    if armed():                                          # survived a restart / reboot: put it back up
        QTimer.singleShot(1500, _show_now)
    else:
        _taskbar(True)                                   # (if Jarvis died mid-lock, give the taskbar back)


def show():
    if _bridge is not None:
        _bridge.show_sig.emit()


def hide():
    if _bridge is not None:
        _bridge.hide_sig.emit()


def _check_code(code: str) -> bool:
    try:
        import pinpad
        return pinpad._check(code)
    except Exception:
        return False


def _show_now():
    global _screens
    from PyQt6.QtWidgets import QApplication
    if any(s.isVisible() for s in _screens):
        for s in _screens:
            s.raise_()
        if _screens:
            _screens[0].focus_box()
        return
    _hide_now(release=False)
    app = QApplication.instance()
    primary = app.primaryScreen()
    _screens = [_LockScreen(scr, main=(scr is primary)) for scr in app.screens()]
    _screens.sort(key=lambda s: not s.main)              # the main-screen one first
    for s in _screens:
        s.showFullScreen()
    _screens[0].focus_box()
    _hold(True)
    _say(_line[0])


def _hide_now(release: bool = True):
    global _screens
    for s in _screens:
        s.release()
    had = bool(_screens)
    _screens = []
    if release and (had or not armed()):
        _hold(False)


def _make_classes():
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QFont, QColor, QPainter, QPen
    from PyQt6.QtWidgets import QWidget, QLabel, QLineEdit, QVBoxLayout

    class LockScreen(QWidget):
        # Nov 18 ("look at every single ui and check if its got the new ui"): Calm Graphite now (was neon red and
        # green on near-black, in Consolas): graphite, the warm red for the alarm, amber when disarmed.
        RED, GREEN, DIM = "#e0675c", "#6a98d6", "#a3a098"

        def __init__(self, screen, main: bool):
            super().__init__(None)
            self.main = main
            self._done = False
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
            self.setWindowTitle("SYSTEM LOCK")
            self.setStyleSheet("background:#161615;")
            self.setGeometry(screen.geometry())
            self._pulse = 0.0
            lay = QVBoxLayout(self)
            lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.setSpacing(18)
            self.title = QLabel("SYSTEM LOCK")
            self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            f = QFont("Segoe UI", 54 if main else 40)
            f.setWeight(QFont.Weight.DemiBold)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 10)
            self.title.setFont(f)
            self.title.setStyleSheet(f"color:{self.RED};background:transparent;")
            lay.addWidget(self.title)
            import random
            if main:
                _line[0] = random.choice(INTRUDER_LINES)
            self.sub = QLabel(_line[0] if main else "ACCESS RESTRICTED")
            self.sub.setWordWrap(True)
            self.sub.setFixedWidth(min(1500, screen.geometry().width() - 120))
            self.sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.sub.setFont(QFont("Segoe UI", 14))
            self.sub.setStyleSheet(f"color:{self.DIM};background:transparent;letter-spacing:1px;")
            lay.addWidget(self.sub)
            self.box = None
            if main:
                lay.addSpacing(30)
                hint = QLabel("ENTER PASSCODE")
                hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
                hint.setFont(QFont("Segoe UI", 11))
                hint.setStyleSheet("color:#6f6d67;background:transparent;letter-spacing:3px;")
                lay.addWidget(hint)
                self.box = QLineEdit()
                self.box.setEchoMode(QLineEdit.EchoMode.Password)
                self.box.setMaxLength(12)
                self.box.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.box.setPlaceholderText("ENTER PASSCODE")
                self.box.setFixedWidth(360)
                self.box.setFont(QFont("Segoe UI", 22))
                self.box.setStyleSheet(
                    f"QLineEdit{{color:#e9e7e2;background:#1f1f1d;border:1px solid #3a3a36;border-radius:12px;"
                    f"padding:10px;letter-spacing:8px;}} QLineEdit:focus{{border-color:{self.RED};}}")
                self.box.returnPressed.connect(self._submit)
                lay.addWidget(self.box, alignment=Qt.AlignmentFlag.AlignCenter)
                self.msg = QLabel("")
                self.msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.msg.setFont(QFont("Segoe UI", 13))
                self.msg.setStyleSheet(f"color:{self.RED};background:transparent;")
                lay.addWidget(self.msg)
            self._t = QTimer(self)                        # keep it on top + gently pulse the border
            self._t.timeout.connect(self._tick)
            self._t.start(250)

        def focus_box(self):
            self.raise_()
            self.activateWindow()
            if self.box:
                self.box.setFocus()

        def _tick(self):
            if self._done:
                return
            self._pulse = (self._pulse + 0.12) % 2.0
            self.update()
            if not self.isActiveWindow() and self.main:
                self.raise_()
                self.activateWindow()
                if self.box:
                    self.box.setFocus()
            elif not self.main:
                self.raise_()
            if self.main:
                _taskbar(False)                           # Explorer sometimes brings it back
                if time.time() - _guard["checked"] > 3:
                    _start_guard()                        # the backup got killed: start it again

        def paintEvent(self, e):
            p = QPainter(self)
            a = int(40 + 90 * abs(1.0 - self._pulse))
            c = QColor(self.GREEN if self._done else self.RED)
            c.setAlpha(a)
            p.setPen(QPen(c, 4))
            p.drawRect(self.rect().adjusted(2, 2, -2, -2))

        def _submit(self):
            global _wrong
            code = re.sub(r"\D", "", self.box.text())
            self.box.clear()
            if code and _check_code(code):
                self._done = True
                for s in _screens:
                    s.set_disarmed()
                _save({"system_lock_armed": False})
                threading.Thread(target=_dm, args=(f"Unlocked at the PC, {_clock()}.",),
                                 daemon=True).start()
                print("[SystemLock] ✅ DISARMED at the PC")
                _say("Welcome back, sir.")
                QTimer.singleShot(1600, _hide_now)
                return
            _wrong += 1
            left = MAX_WRONG - _wrong
            if left > 0:
                wrong = WRONG_LINES[min(_wrong, len(WRONG_LINES)) - 1]
                self.msg.setText(f"ACCESS DENIED — {wrong} {left} attempt{'s' if left != 1 else ''} left.")
                _say(wrong)
                return
            _wrong = 0
            self.msg.setText("ACCESS DENIED — Nice try. Locking you out.")
            _say("Nice try. Locking you out.")
            threading.Thread(target=_dm, args=(f"Someone tried 3 wrong codes at {_clock()}, sir. "
                                               f"I've thrown them back out to the Windows lock.",), daemon=True).start()
            print("[SystemLock] ❌ 3 wrong codes — re-locking")
            QTimer.singleShot(700, lambda: (ctypes.windll.user32.LockWorkStation(), self.msg.setText("")))

        def set_disarmed(self):
            self._done = True
            self.title.setText("DISARMED")
            self.title.setStyleSheet(f"color:{self.GREEN};background:transparent;")
            self.sub.setText("Welcome back, sir.")
            if self.box:
                self.box.hide()
                self.msg.setText("")
            self.update()

        def release(self):
            self._done = True
            self._t.stop()
            self._closing = True
            self.close()
            self.deleteLater()

        def closeEvent(self, e):
            if getattr(self, "_closing", False):
                e.accept()
            else:
                e.ignore()                                # Alt+F4 does nothing

        def keyPressEvent(self, e):
            if e.key() == Qt.Key.Key_Escape:
                return
            super().keyPressEvent(e)

    return LockScreen


class _Lazy:
    cls = None


def _LockScreen(screen, main):
    if _Lazy.cls is None:
        _Lazy.cls = _make_classes()
    return _Lazy.cls(screen, main)
