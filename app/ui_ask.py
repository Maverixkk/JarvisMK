from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QApplication, QWidget

import ui_mk as mk

_FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool |
          Qt.WindowType.WindowDoesNotAcceptFocus)


def _c(name: str) -> QColor:
    h = getattr(mk, name)
    return QColor(mk._grey_of(h) if mk.INCOG[0] else h)


def _ease(x: float) -> float:
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return 1 - (1 - x) ** 3


def spot(point):
    for s in QApplication.screens():
        g, r = s.geometry(), s.devicePixelRatio()
        x, y = g.x() + (point[0] - g.x()) / r, g.y() + (point[1] - g.y()) / r
        if g.contains(int(x), int(y)):
            return s, x, y
    s = QApplication.primaryScreen()
    return s, s.geometry().center().x(), s.geometry().center().y()


class _Float(QWidget):
    PAD = 14

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(_FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.k, self.dir, self.last = 0.0, 0, 0.0
        self.t = QTimer(self)
        self.t.setTimerType(Qt.TimerType.PreciseTimer)
        self.t.timeout.connect(self._tick)

    def come(self):
        self.dir, self.last = 1, time.perf_counter()
        self.setWindowOpacity(max(0.01, self.k))
        self.show()
        self.raise_()
        self.t.start(16)

    def go(self):
        if self.isVisible():
            self.dir = -1
            self.t.start(16)

    def _tick(self):
        now = time.perf_counter()
        dt, self.last = min(0.05, now - self.last), now
        self.k = max(0.0, min(1.0, self.k + self.dir * dt / (0.16 if self.dir > 0 else 0.12)))
        self.setWindowOpacity(max(0.01, _ease(self.k)))
        if self.dir < 0 and self.k <= 0:
            self.t.stop()
            self.hide()
            self.gone()
        else:
            self.live(now)

    def live(self, now):
        self.update()

    def gone(self):
        pass

    def _box(self, p: QPainter, box: QRectF, rad: float, edge: QColor):
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(5, 0, -1):
            p.setPen(QPen(QColor(0, 0, 0, 15 * (6 - i) // 5), i * 2.2))
            p.drawRoundedRect(box.translated(0, 2), rad, rad)
        p.setPen(QPen(edge, 1.0))
        p.setBrush(_c("W_SURF"))
        p.drawRoundedRect(box, rad, rad)


class Pill(_Float):
    H = 32

    def __init__(self, pressed):
        super().__init__()
        self.pressed = pressed
        self.font_ = QFont(mk.W_FONT)
        self.font_.setPixelSize(13)
        self.fm = QFontMetricsF(self.font_)
        self.over = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(round(34 + self.fm.horizontalAdvance("Ask Jarvis") + 14) + 2 * self.PAD, self.H + 2 * self.PAD)

    def offer(self, point):
        s, x, y = spot(point)
        a = s.availableGeometry()
        left = min(max(a.x() + 6, x + 10), a.right() - self.width() + 2 * self.PAD - 6)
        top = y + 16 if y + 16 + self.H < a.bottom() - 6 else y - self.H - 16
        self.move(round(left - self.PAD), round(top - self.PAD))
        self.k = 0.0
        self.come()
        self._where()

    def _where(self):
        import ctypes
        from ctypes import wintypes
        import ask_here
        r = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(int(self.winId())), ctypes.byref(r))
        ask_here.RECT[0] = (r.left, r.top, r.right, r.bottom)

    def live(self, now):
        self.over += ((1.0 if self.underMouse() else 0.0) - self.over) * 0.25
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.dir > 0:
            self.go()
            self.pressed()
        e.accept()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        now, k = time.perf_counter(), _ease(self.k)
        p.translate(0, (1 - k) * 5)
        box = QRectF(self.PAD, self.PAD, self.width() - 2 * self.PAD, self.H)
        line, live = _c("W_LINE"), _c("W_LIVE")
        edge = QColor(*(round(a + (b - a) * (0.25 + 0.6 * self.over)) for a, b in zip(line.getRgb(), live.getRgb())))
        self._box(p, box, self.H / 2, edge)
        c = QPointF(box.left() + 18, box.center().y())
        p.setPen(Qt.PenStyle.NoPen)
        for i, col in enumerate((live, _c("W_ACC_HI"), live)):
            a = now * 1.7 + i * 2.094
            o = QPointF(c.x() + math.cos(a) * 1.7, c.y() + math.sin(a) * 1.5)
            g = QRadialGradient(o, 6.2 + self.over)
            inner, outer = QColor(col), QColor(col)
            inner.setAlpha(200)
            outer.setAlpha(0)
            g.setColorAt(0.0, inner)
            g.setColorAt(0.45, inner)
            g.setColorAt(1.0, outer)
            p.setBrush(g)
            p.drawEllipse(o, 7, 7)
        p.setBrush(QColor(255, 255, 255, 170))
        p.drawEllipse(c, 1.6, 1.6)
        p.setFont(self.font_)
        p.setPen(_c("W_TEXT"))
        p.drawText(QPointF(box.left() + 33, box.center().y() + self.fm.ascent() / 2 - 1.5), "Ask Jarvis")
        p.end()


class AskUI:

    def __init__(self):
        self.pill = None

    def tell(self, d: dict):
        op = d.get("op")
        if op == "offer":
            if self.pill is None:
                import ask_here
                self.pill = Pill(ask_here.begin)
            self.pill.offer(d["point"])
        elif op == "hide":
            if self.pill is not None:
                self.pill.go()
