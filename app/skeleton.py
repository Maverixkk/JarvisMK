from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter
from PyQt6.QtWidgets import QWidget

BG, SURF, SURF2, LINE = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
DIM, FAINT = "#a3a098", "#6f6d67"
FONT = "Segoe UI"
SHIMMER = "#242422"
try:
    import theme as _theme
    if not _theme.is_new():
        _C = _theme.CLASSIC
        BG, SURF, SURF2, LINE = _C["bg"], _C["surf"], _C["surf2"], _C["line"]
        DIM, FAINT, SHIMMER = _C["dim"], _C["faint"], _C["hover"]
except Exception:
    pass
SLOW_AFTER = 2.0
SLOW_TEXT = "Taking longer than expected"


def slow_note(started: float, after: float = SLOW_AFTER) -> str:
    return SLOW_TEXT if started and time.time() - started >= after else ""


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _shimmer(p: QPainter, r: QRectF, t: float, base: QColor, glint: QColor):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(base)
    p.drawRoundedRect(r, 6, 6)
    k = (t % 1.4) / 1.4
    x = r.left() - r.width() * 0.4 + k * r.width() * 1.8
    g = QLinearGradient(QPointF(x - 80, 0), QPointF(x + 80, 0))
    g.setColorAt(0.0, QColor(0, 0, 0, 0))
    g.setColorAt(0.5, glint)
    g.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.setBrush(g)
    p.drawRoundedRect(r, 6, 6)


def _notice(p: QPainter, rect: QRectF, started: float, after: float = SLOW_AFTER, pill: bool = False):
    k = _ease((time.time() - started - after) / 0.4) if started else 0.0
    if k <= 0:
        return
    p.save()
    p.setOpacity(k)
    f = QFont(FONT, 8)
    p.setFont(f)
    r = rect.translated(0, 6 * (1 - k))
    if pill:
        from PyQt6.QtGui import QFontMetricsF
        tw = QFontMetricsF(f).horizontalAdvance(SLOW_TEXT) + 28
        chip = QRectF(r.center().x() - tw / 2, r.top() - 4, tw, 26)
        p.setPen(QColor(LINE))
        p.setBrush(QColor(SURF2))
        p.drawRoundedRect(chip, 13, 13)
        r = chip
        p.setPen(QColor(DIM))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, SLOW_TEXT)
    else:
        p.setPen(QColor(FAINT))
        p.drawText(r, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, SLOW_TEXT)
    p.restore()


class Skeleton(QWidget):

    def __init__(self, sections: int = 3, rows: int = 4, after: float = SLOW_AFTER):
        super().__init__()
        self.sections, self.rows, self.after = sections, rows, after
        self.started = time.time()
        self._t = QTimer(self)
        self._t.setInterval(33)
        self._t.timeout.connect(self.update)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def showEvent(self, e):
        self.started = time.time()
        self._t.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self._t.stop()
        super().hideEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(BG))
        t = time.time() - self.started
        base, glint = QColor(SURF), QColor(255, 255, 255, 10)
        x, w, y = 22.0, max(80.0, self.width() - 44.0), 20.0
        _shimmer(p, QRectF(x, y, 120, 22), t, QColor(SURF2), glint)
        y += 44
        for s in range(self.sections):
            _shimmer(p, QRectF(x + 2, y, 70, 10), t, QColor(SURF2), glint)
            y += 22
            card = QRectF(x, y, w, self.rows * 52 + 8)
            p.setPen(QColor(LINE))
            p.setBrush(base)
            p.drawRoundedRect(card, 10, 10)
            for r in range(self.rows):
                ry = y + 14 + r * 52
                _shimmer(p, QRectF(x + 16, ry, w * 0.38, 12), t, QColor(SURF2), glint)
                _shimmer(p, QRectF(x + 16, ry + 18, w * 0.55, 9), t, QColor(SHIMMER), glint)
                _shimmer(p, QRectF(x + w - 54, ry + 4, 36, 18), t, QColor(SURF2), glint)
            y += card.height() + 24
            if y > self.height():
                break
        _notice(p, QRectF(0, self.height() - 52, self.width(), 20), self.started, self.after, pill=True)
        p.end()


_MINI = {}
STEP = 0.42


def _mini(seed: int = 0):
    m = _MINI.get(seed)
    if m is None:
        import random
        r = random.Random(1000 + seed)
        base = r.uniform(0, math.tau)
        pts, par = [(0.0, 0.0)], [-1]
        for i in range(1, 11):
            a = base + i * 2.39996 + r.uniform(-0.25, 0.25)
            rad = (30 if i <= 4 else 54 if i <= 8 else 70) + r.uniform(-5, 5)
            x, y = rad * math.cos(a), rad * math.sin(a)
            inner = [k for k in range(len(pts)) if math.hypot(*pts[k]) < rad - 8]
            pi = min(inner, key=lambda k: math.hypot(x - pts[k][0], y - pts[k][1]))
            pts.append((x, y))
            par.append(pi)
        extra = []
        for i in range(1, len(pts)):
            for k in range(i + 1, len(pts)):
                if par[k] != i and par[i] != k and math.hypot(pts[i][0] - pts[k][0], pts[i][1] - pts[k][1]) < 40:
                    extra.append((i, k))
        r.shuffle(extra)
        m = _MINI[seed] = (pts, par, extra[:3])
        if len(_MINI) > 8:
            _MINI.pop(next(iter(_MINI)))
    return m


def paint_loading(p: QPainter, rect: QRectF, started: float, label: str = "Reading his memory…"):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    n = 11
    grow = (n - 1) * STEP
    join = 0.5
    hold, fade = 0.8, 0.45
    cycle = grow + join + hold + fade
    el = time.time() - (started or time.time())
    pts, par, extra = _mini(int((started or 0) * 997) % 100003 + int(el // cycle))
    t = el % cycle
    alpha = 1.0 - _ease((t - grow - join - hold) / fade) if t > grow + join + hold else 1.0
    c = rect.center()
    cx, cy = c.x(), c.y() - 30
    P = lambda i: QPointF(cx + pts[i][0], cy + pts[i][1])
    line = QColor(110, 190, 255)
    dot = QColor(150, 215, 255)
    from PyQt6.QtGui import QPen
    p.setBrush(Qt.BrushStyle.NoBrush)
    shown = []
    for i in range(n):
        if i == 0:
            shown.append((0, _ease(t / 0.25)))
            continue
        t0 = (i - 1) * STEP
        if t < t0:
            break
        k_line = _ease((t - t0) / (STEP * 0.6))
        a, b = P(par[i]), P(i)
        p.setPen(QPen(QColor(line.red(), line.green(), line.blue(), int(110 * alpha)), 1.3))
        p.drawLine(a, QPointF(a.x() + (b.x() - a.x()) * k_line, a.y() + (b.y() - a.y()) * k_line))
        k_dot = (t - t0 - STEP * 0.6) / (STEP * 0.4)
        if k_dot > 0:
            shown.append((i, min(1.0, k_dot)))
    if t > grow:
        for m, (i, k) in enumerate(extra):
            kk = _ease((t - grow - m * 0.12) / 0.3)
            if kk <= 0:
                continue
            a, b = P(i), P(k)
            p.setPen(QPen(QColor(line.red(), line.green(), line.blue(), int(60 * alpha)), 1.0))
            p.drawLine(a, QPointF(a.x() + (b.x() - a.x()) * kk, a.y() + (b.y() - a.y()) * kk))
    p.setPen(Qt.PenStyle.NoPen)
    for i, k in shown:
        pop = 1.0 + 0.45 * math.sin(math.pi * min(1.0, k)) * (1 - k) * 2 if k < 1 else 1.0
        r = (4.2 if i == 0 else 3.2) * _ease(k) * pop
        if r <= 0.1:
            continue
        glow = QColor(dot.red(), dot.green(), dot.blue(), int(40 * alpha))
        p.setBrush(glow)
        p.drawEllipse(P(i), r * 2.2, r * 2.2)
        p.setBrush(QColor(dot.red(), dot.green(), dot.blue(), int(235 * alpha)))
        p.drawEllipse(P(i), r, r)
    p.setPen(QColor(DIM))
    p.setFont(QFont(FONT, 9))
    p.drawText(QRectF(rect.left(), cy + 94, rect.width(), 20), Qt.AlignmentFlag.AlignHCenter, label)
    _notice(p, QRectF(rect.left(), cy + 116, rect.width(), 20), started)
    p.restore()


class _Veil(QWidget):
    STEP = 0.024
    OUT = 0.35

    def __init__(self, page: QWidget, ms: int, colour: str, old=None, new=None):
        super().__init__(page)
        self.ms, self.col, self.old, self.new = ms, QColor(colour), old, new
        self.k, self.last, self.born = 0.0, None, time.perf_counter()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        if new is not None:
            self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setGeometry(page.rect())
        self._t = QTimer(self)
        self._t.setTimerType(Qt.TimerType.PreciseTimer)
        self._t.setInterval(15)
        self._t.timeout.connect(self._step)
        self.show()
        self.raise_()
        self._t.start()

    def _k(self) -> float:
        return self.k

    def _step(self):
        now = time.perf_counter()
        if self.last is not None:
            self.k += min(now - self.last, self.STEP) * 1000 / self.ms
            self.last = now
        if self.k >= 1.0 or now - self.born > 1.5:
            self._t.stop()
            self.hide()
            self.deleteLater()
        else:
            self.update()

    def paintEvent(self, _):
        if self.last is None:
            self.last = time.perf_counter()
        p = QPainter(self)
        if self.new is None:
            c = QColor(self.col)
            c.setAlphaF(max(0.0, 1.0 - _ease(self.k)))
            p.fillRect(self.rect(), c)
        else:
            p.fillRect(self.rect(), self.col)
            if self.k < self.OUT:
                p.setOpacity(1.0 - self.k / self.OUT)
                p.drawPixmap(0, 0, self.old)
            else:
                x = min(1.0, (self.k - self.OUT) / (1.0 - self.OUT))
                p.setOpacity(x * x * (3 - 2 * x))
                p.drawPixmap(0, 0, self.new)
        p.end()


def _drop(w: QWidget):
    old = getattr(w, "_veil", None)
    w._veil = None
    if old is not None:
        try:
            old.hide()
            old.deleteLater()
        except RuntimeError:
            pass


def fade_in(w: QWidget, ms: int = 115, colour: str = BG):
    try:
        _drop(w)
        w._veil = _Veil(w, ms, colour)
    except Exception as e:
        print(f"[UI] fade: {e}")


def swap(stack, page: QWidget, ms: int = 190, colour: str = BG):
    if stack.currentWidget() is page:
        return
    try:
        top, seen = stack.window(), stack.isVisible()

        def look():
            return top.grab(QRect(stack.mapTo(top, QPoint(0, 0)), stack.size()))
        old = look() if seen else None
        stack.setCurrentWidget(page)
        _drop(page)
        if seen:
            page._veil = _Veil(page, ms, colour, old, look())
    except Exception as e:
        stack.setCurrentWidget(page)
        print(f"[UI] page change: {e}")
