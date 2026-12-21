from __future__ import annotations

import ctypes
import threading
import time

BLUE = "#3b8cff"
IDLE_HIDE = 1.2
MIN_SHOW = 1.5
DONE_FOR = 1.0

_state = {"visible": False, "last": 0.0, "shown_at": 0.0, "hold": 0, "rect": None, "own_esc": 0.0, "watching": False,
          "end": "", "sticky": False}
BUSY = [lambda: False]
ON_ESC = [None]
_lock = threading.Lock()
_UI = [None]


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


def touch(x: int | None = None, y: int | None = None):
    now = time.time()
    try:
        if x is None:
            x, y = _cursor()
        rect = _monitor_of(int(x), int(y))
    except Exception:
        rect = None
    try:
        if BUSY[0]():
            _state["sticky"] = True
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
                        time.sleep(0.05)
        finally:
            _state["watching"] = False
    threading.Thread(target=run, daemon=True, name="glow-esc").start()


def hold(rect=None):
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
            _state["own_esc"] = time.time()
        return o_key(vk, scan, flags, extra)
    SetCursorPos._glow = mouse_event._glow = keybd_event._glow = True
    u.SetCursorPos, u.mouse_event, u.keybd_event = SetCursorPos, mouse_event, keybd_event
    print("[Glow] on: the blue glow shows whenever Jarvis uses the mouse")


def install_ui():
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
        ctypes.windll.user32.SetWindowDisplayAffinity(int(w.winId()), 0x11)
    except Exception:
        pass


def screen_for(app, rect):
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
            self.pill.move(g.x() + (g.width() - self.pill.width()) // 2, g.y() + 16)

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
        if self.done_until:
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
                return
            _state["sticky"] = False
            _state["last"] = min(_state["last"], now - IDLE_HIDE)
        idle = now - _state["last"] > IDLE_HIDE and now - _state["shown_at"] > MIN_SHOW
        if not ended and (_state["hold"] > 0 or not idle):
            return
        _state["sticky"] = False
        self.glow.hide()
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
            p.fillRect(QRectF(0, 0, w, d), lin(0, 0, 0, d))
            p.fillRect(QRectF(0, h - d, w, d), lin(0, h, 0, h - d))
            p.fillRect(QRectF(0, 0, d, h), lin(0, 0, d, 0))
            p.fillRect(QRectF(w - d, 0, d, h), lin(w, 0, w - d, 0))
            p.end()

    w = Glow()
    w.setWindowFlags(_flags())
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    return w


def make_pill(text: str = "Jarvis is using your computer"):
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
                ring = QColor(BLUE)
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
                p.setPen(QPen(QColor("#6f6d67"), 1))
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
                if self.mode == "done":
                    path = QPainterPath(QPointF(14.5, cy + 0.5))
                    path.lineTo(QPointF(18.5, cy + 4.5))
                    path.lineTo(QPointF(25.5, cy - 4.5))
                    p.drawPath(path)
                else:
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
