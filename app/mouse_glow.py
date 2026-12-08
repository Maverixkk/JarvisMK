"""THE JARVIS GLOW (Nov 20, the owner, with a screenshot of Claude using his computer: "the one for jarvis doesnt look
like this… make it whenever he uses mouse tools it uses the blue claude glow/jarvis glow and says he controlling for
however long he is").

Whenever Jarvis moves or clicks the mouse (pressing a button on screen, screen control, the click / scroll / drag
tools, the game updater's clicks…), the screen he's working on gets a soft blue glow round its edges (Claude's look,
in blue) and a dark pill at the top: "Jarvis is using your computer | Esc to stop" (its own design, not Claude's). It stays while he keeps
using the mouse; when he's finished the glow goes at once and the pill says "Done" for a second. Screen control holds it for the whole job.

How it knows: every mouse move or click goes through Windows' SetCursorPos / mouse_event (pyautogui does too), so
those two are wrapped once at start: each call lights the glow. Nothing else moves the mouse in Jarvis.
The glow and the pill let clicks through, never take focus, and are left out of screenshots (Windows' "exclude from
capture"), so they never get in the way of what he's looking at or clicking.
Moving your own mouse doesn't stop anything (asked: "i dont want him stopping cause i put my hand on my mouse").
Esc while the glow is up stops him, whatever he's doing (screen control, or the request that's using the mouse):
the pill says "Esc to stop", so that has to be true every time it shows. His own Esc key presses don't count.
"""
from __future__ import annotations

import ctypes
import threading
import time

BLUE = "#3b8cff"
IDLE_HIDE = 1.2                  # seconds after his last mouse use before it goes (and says Done)
MIN_SHOW = 1.5                   # (a single quick click still shows long enough to see)
DONE_FOR = 1.0                   # how long the pill says "Done" / "Stopped" once he's finished

_state = {"visible": False, "last": 0.0, "shown_at": 0.0, "hold": 0, "rect": None, "own_esc": 0.0, "watching": False,
          "end": "", "sticky": False}
BUSY = [lambda: False]           # main.py: is he still working on a request? (the glow stays for all of it)
ON_ESC = [None]                  # main.py: Esc while the glow is up stops what he's doing (the pill says so)
_lock = threading.Lock()
_UI = [None]


# ── which screen ────────────────────────────────────────────────────────────────────────────────────────────────
def _monitor_of(x: int, y: int):
    try:
        from actions import direct_control as dc
        for m in dc.monitors():
            l, t, r, b = m["rect"]
            if l <= x < r and t <= y < b:
                return (l, t, r - l, b - t)
    except Exception:
        pass
    return None


def _cursor():
    class P(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
    p = P()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


# ── lighting it (any thread) ────────────────────────────────────────────────────────────────────────────────────
def touch(x: int | None = None, y: int | None = None):
    """He just used the mouse (at x, y if known)."""
    now = time.time()
    try:
        if x is None:
            x, y = _cursor()
        rect = _monitor_of(int(x), int(y))
    except Exception:
        rect = None
    try:
        if BUSY[0]():
            _state["sticky"] = True                     # (stays up until this request is finished)
    except Exception:
        pass
    with _lock:
        _state["last"] = now
        changed = rect is not None and rect != _state["rect"]
        if changed:
            _state["rect"] = rect
        show = not _state["visible"] or changed
        if show:
            _state["visible"] = True
            _state["shown_at"] = now
    if show:
        _emit("show", _state["rect"])
        _watch_esc()


def _watch_esc():
    """While the glow is up, Esc stops him: the pill promises it, for every mouse use, not only screen control."""
    with _lock:
        if _state["watching"]:
            return
        _state["watching"] = True

    def run():
        try:
            u = ctypes.windll.user32
            u.GetAsyncKeyState(0x1B)
            while _state["visible"]:
                time.sleep(0.03)
                if u.GetAsyncKeyState(0x1B) & 0x8000 and time.time() - _state["own_esc"] > 0.6:
                    print("[Glow] Esc pressed: stopping")
                    _state["end"] = "stopped"
                    if ON_ESC[0]:
                        try:
                            ON_ESC[0]()
                        except Exception as e:
                            print(f"[Glow] stop: {e}")
                    while u.GetAsyncKeyState(0x1B) & 0x8000 and _state["visible"]:
                        time.sleep(0.05)                 # (one press = one stop)
        finally:
            _state["watching"] = False
    threading.Thread(target=run, daemon=True, name="glow-esc").start()


def hold(rect=None):
    """Keep it on (screen control, for the whole job) until release()."""
    with _lock:
        _state["hold"] += 1
        if rect:
            _state["rect"] = tuple(rect)
        _state["last"] = time.time()
        _state["visible"] = True
        _state["shown_at"] = time.time()
    _emit("show", _state["rect"])
    _watch_esc()


def move(rect):
    """Screen control switched to another screen: the glow goes with it (the hold stays as it is)."""
    if not rect:
        return
    with _lock:
        if tuple(rect) == _state["rect"]:
            return
        _state["rect"] = tuple(rect)
        _state["last"] = time.time()
    if _state["visible"]:
        _emit("show", _state["rect"])


def release():
    with _lock:
        _state["hold"] = max(0, _state["hold"] - 1)
        _state["last"] = time.time()


def mark_stopped():
    """He was stopped (Esc, "stop", the Stop button): the pill says "Stopped" instead of "Done"."""
    if _state["visible"]:
        _state["end"] = "stopped"


def visible() -> bool:
    return bool(_state["visible"])


def _emit(kind, rect):
    b = _UI[0]
    if b is not None:
        try:
            b.sig.emit(kind, list(rect) if rect else [])
        except Exception:
            pass


# ── the hooks (once, at start) ──────────────────────────────────────────────────────────────────────────────────
def install_hooks():
    try:
        u = ctypes.windll.user32
    except Exception:
        return
    if getattr(u.SetCursorPos, "_glow", False):
        return
    o_set, o_mouse = u.SetCursorPos, u.mouse_event

    def SetCursorPos(x, y):
        try:
            touch(int(x), int(y))
        except Exception:
            pass
        return o_set(x, y)

    def mouse_event(flags, dx=0, dy=0, data=0, extra=0):
        try:
            touch()
        except Exception:
            pass
        return o_mouse(flags, dx, dy, data, extra)
    o_key = u.keybd_event

    def keybd_event(vk, scan=0, flags=0, extra=0):
        if int(vk) == 0x1B:
            _state["own_esc"] = time.time()               # (his own Esc key press never stops him)
        return o_key(vk, scan, flags, extra)
    SetCursorPos._glow = mouse_event._glow = keybd_event._glow = True
    u.SetCursorPos, u.mouse_event, u.keybd_event = SetCursorPos, mouse_event, keybd_event
    print("[Glow] on: the blue glow shows whenever Jarvis uses the mouse")


# ── the look (GUI thread) ───────────────────────────────────────────────────────────────────────────────────────
def install_ui():
    """Once, on the GUI thread (ui.py)."""
    from PyQt6.QtCore import QObject, QTimer, pyqtSignal

    class _Bridge(QObject):
        sig = pyqtSignal(str, list)
    br = _Bridge()
    view = _View()
    br.sig.connect(view.handle)
    br._view = view
    t = QTimer()
    t.setInterval(150)
    t.timeout.connect(view.tick)
    t.start()
    br._timer = t
    _UI[0] = br


def _no_capture(w):
    try:
        ctypes.windll.user32.SetWindowDisplayAffinity(int(w.winId()), 0x11)    # WDA_EXCLUDEFROMCAPTURE
    except Exception:
        pass


def screen_for(app, rect):
    """The Qt screen that matches a physical rect (mixed scaling: matched by physical size and place)."""
    if not rect:
        return app.primaryScreen()
    l, t, w, h = rect
    best, score = app.primaryScreen(), None
    for s in app.screens():
        g, r = s.geometry(), s.devicePixelRatio()
        d = abs(round(g.width() * r) - w) + abs(round(g.height() * r) - h) + \
            abs(round(g.x() * r) - l) / 4 + abs(round(g.y() * r) - t) / 4
        if score is None or d < score:
            best, score = s, d
    return best


class _View:
    """Up while he uses the mouse; the moment he's finished the glow is gone (no fade) and the pill says "Done" (or
    "Stopped" after Esc) for a second, then goes too (Nov 20: "take the fading out when he stops, just make it go
    away and have him say like done or completed")."""
    def __init__(self):
        self.glow = self.pill = None
        self.done_until = 0.0
        self.scr = None

    def handle(self, kind, rect):
        try:
            if kind == "show":
                self.show(rect)
        except Exception as e:
            print(f"[Glow] {e}")

    def _place_pill(self):
        if self.scr is not None:
            g = self.scr.geometry()
            self.pill.move(g.x() + (g.width() - self.pill.width()) // 2, g.y() + 16)   # (top middle)

    def show(self, rect):
        from PyQt6.QtWidgets import QApplication
        self.scr = screen_for(QApplication.instance(), tuple(rect) if rect else None)
        if self.glow is None:
            self.glow, self.pill = make_glow(), make_pill()
        self.done_until = 0.0
        _state["end"] = ""
        self.pill.set_mode("busy")
        self.glow.setGeometry(self.scr.geometry())
        self._place_pill()
        for w in (self.glow, self.pill):
            w.show()
            w.raise_()
            _no_capture(w)

    def tick(self):
        if self.pill is None or not self.pill.isVisible():
            return
        now = time.time()
        if self.done_until:                                      # showing "Done" / "Stopped"
            if now >= self.done_until:
                self.pill.hide()
                self.done_until = 0.0
                with _lock:
                    _state["visible"] = False
                    _state["rect"] = None
            return
        ended = _state.get("end") or ""
        if _state.get("sticky") and not ended:
            try:
                busy = BUSY[0]()
            except Exception:
                busy = False
            if busy:
                return                                   # (looking at the screen between clicks: still up)
            _state["sticky"] = False
            _state["last"] = min(_state["last"], now - IDLE_HIDE)   # (request over: done now)
        idle = now - _state["last"] > IDLE_HIDE and now - _state["shown_at"] > MIN_SHOW
        if not ended and (_state["hold"] > 0 or not idle):
            return
        _state["sticky"] = False
        self.glow.hide()                                         # gone at once, no fade
        self.pill.set_mode("stopped" if ended == "stopped" else "done")
        self._place_pill()
        self.done_until = now + DONE_FOR


def _flags(click_through: bool = True):
    from PyQt6.QtCore import Qt
    f = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool |
         Qt.WindowType.WindowDoesNotAcceptFocus)
    if click_through:
        f |= Qt.WindowType.WindowTransparentForInput
    return f


def make_glow():
    """A soft blue glow round the screen's edges, strongest at the edge (Claude's, in blue)."""
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import QColor, QLinearGradient, QPainter
    from PyQt6.QtWidgets import QWidget

    DEPTH = 95

    class Glow(QWidget):
        def paintEvent(self, _):
            p = QPainter(self)
            w, h, d = self.width(), self.height(), DEPTH

            def lin(x1, y1, x2, y2):
                g = QLinearGradient(QPointF(x1, y1), QPointF(x2, y2))
                for at, a in ((0.0, 125), (0.18, 75), (0.45, 28), (0.75, 7), (1.0, 0)):
                    c = QColor(BLUE)
                    c.setAlpha(a)
                    g.setColorAt(at, c)
                return g
            p.setPen(Qt.PenStyle.NoPen)
            # full-length strips: where two meet, the corner glows a little brighter (like Claude's)
            p.fillRect(QRectF(0, 0, w, d), lin(0, 0, 0, d))                           # top
            p.fillRect(QRectF(0, h - d, w, d), lin(0, h, 0, h - d))                   # bottom
            p.fillRect(QRectF(0, 0, d, h), lin(0, 0, d, 0))                           # left
            p.fillRect(QRectF(w - d, 0, d, h), lin(w, 0, w - d, 0))                   # right
            p.end()

    w = Glow()
    w.setWindowFlags(_flags())
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    return w


def make_pill(text: str = "Jarvis is using your computer"):
    """The pill at the top of the screen: Calm Graphite, a blue dot, and how to stop him (Nov 20: "the new design
    doesnt have the 'esc to stop' thingy and i dont want the pill to be so similar to claude nor in that spot").
    set_mode("busy" | "done" | "stopped")."""
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
    from PyQt6.QtWidgets import QWidget

    f_main = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
    f_key = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
    f_dim = QFont("Segoe UI", 9)
    fm = QFontMetrics(f_main)
    w_main = fm.horizontalAdvance(text)
    w_key = QFontMetrics(f_key).horizontalAdvance("Esc") + 14
    w_dim = QFontMetrics(f_dim).horizontalAdvance("to stop")
    H = 38
    X_TEXT = 34
    X_SEP = X_TEXT + w_main + 16
    X_KEY = X_SEP + 15
    X_DIM = X_KEY + w_key + 7
    W_BUSY = X_DIM + w_dim + 18
    WORDS = {"done": "Done", "stopped": "Stopped"}

    class Pill(QWidget):
        mode = "busy"

        def set_mode(self, mode):
            self.mode = mode
            self.setFixedSize(int(W_BUSY if mode == "busy" else X_TEXT + fm.horizontalAdvance(WORDS[mode]) + 20), H)
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            bg = QColor("#1f1f1d")
            bg.setAlpha(242)
            p.setPen(QPen(QColor("#2e2e2b"), 1))
            p.setBrush(bg)
            p.drawRoundedRect(r, 12, 12)
            cy = self.height() / 2
            if self.mode == "busy":
                ring = QColor(BLUE)                          # the blue dot, with a faint ring
                ring.setAlpha(60)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(ring)
                p.drawEllipse(QRectF(13, cy - 7, 14, 14))
                p.setBrush(QColor(BLUE))
                p.drawEllipse(QRectF(16.5, cy - 3.5, 7, 7))
                p.setPen(QColor("#e9e7e2"))
                p.setFont(f_main)
                p.drawText(QRectF(X_TEXT, 0, w_main + 4, self.height()), Qt.AlignmentFlag.AlignVCenter, text)
                p.setPen(QPen(QColor("#2e2e2b"), 1))
                p.drawLine(int(X_SEP), int(cy - 9), int(X_SEP), int(cy + 9))
                p.setPen(QPen(QColor("#6f6d67"), 1))             # the Esc key
                p.setBrush(QColor("#282826"))
                p.drawRoundedRect(QRectF(X_KEY, cy - 10, w_key, 20), 5, 5)
                p.setPen(QColor("#e9e7e2"))
                p.setFont(f_key)
                p.drawText(QRectF(X_KEY, cy - 10, w_key, 20), Qt.AlignmentFlag.AlignCenter, "Esc")
                p.setPen(QColor("#a3a098"))
                p.setFont(f_dim)
                p.drawText(QRectF(X_DIM, 0, w_dim + 4, self.height()), Qt.AlignmentFlag.AlignVCenter, "to stop")
            else:
                col = QColor(BLUE) if self.mode == "done" else QColor("#a3a098")
                pen = QPen(col, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                if self.mode == "done":                       # a tick
                    path = QPainterPath(QPointF(14.5, cy + 0.5))
                    path.lineTo(QPointF(18.5, cy + 4.5))
                    path.lineTo(QPointF(25.5, cy - 4.5))
                    p.drawPath(path)
                else:                                         # a small square: stopped
                    p.drawRoundedRect(QRectF(15.5, cy - 4.5, 9, 9), 2, 2)
                p.setPen(QColor("#e9e7e2"))
                p.setFont(f_main)
                p.drawText(QRectF(X_TEXT, 0, self.width() - X_TEXT, self.height()), Qt.AlignmentFlag.AlignVCenter,
                           WORDS[self.mode])
            p.end()

    w = Pill()
    w.setWindowFlags(_flags())
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    w.set_mode("busy")
    return w
