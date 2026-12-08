"""LOADING TOUCHES (Nov 17, asked for: "if you need to have a skeleton loading design when it takes a while and
after 2 seconds have it smoothly pop up a small text that says 'Taking longer then expected' and add little
touches like those around the entire app").

  Skeleton(rows)            a placeholder page: soft grey bars with a slow shimmer, shown while something builds;
                            after 2 s a small "Taking longer than expected" fades in under them.
  paint_loading(p, rect, t0, label)
                            the Memory maps while they read memories: a mini memory growing dot by dot.
  fade_in(widget)           a page that's just been switched to fades in (~0.17 s).
  slow_note(seconds)        the text to add once something has taken "too long" ("" before that).
Colours are the Calm Graphite ones.
"""
from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter
from PyQt6.QtWidgets import QWidget

BG, SURF, SURF2, LINE = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
DIM, FAINT = "#a3a098", "#6f6d67"
FONT = "Segoe UI"
SHIMMER = "#242422"
try:                                             # b372: the Classic window's navy (Window style)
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
    """One placeholder bar with a light band sweeping across it (once every 1.4 s)."""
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
    """'Taking longer than expected', fading and rising in over 0.4 s once `after` seconds have passed. pill = on a
    small rounded chip (so it reads clearly over the placeholder bars)."""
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
    """A placeholder page for something that's still being built (Settings the first time)."""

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
        _shimmer(p, QRectF(x, y, 120, 22), t, QColor(SURF2), glint)          # the title
        y += 44
        for s in range(self.sections):
            _shimmer(p, QRectF(x + 2, y, 70, 10), t, QColor(SURF2), glint)  # a section label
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


# Nov 17 (owner: "make the loading for the memory as if its building a mini memory like a dot makes a line then
# makes another dot"): a small memory grows while his memories load. One dot, a line reaches out from it, a new dot
# pops in at its end, then the next line grows from one of the dots, and so on, outward in every direction; when it's
# grown, a couple of extra links join it up, it holds for a moment, fades, and starts again with a new shape.
_MINI = {}
STEP = 0.42             # seconds per new dot (the line takes the first 60%, the dot pops in over the rest)


def _mini(seed: int = 0):
    """One mini memory. It grows out from the middle in EVERY direction (owner, Nov 17: "the loading thing shouldnt
    go only 1 direction"): each new dot is aimed at the next spot around the circle (the golden angle, so they
    spread evenly), and its line comes from the dot nearest it that's closer to the middle. A new shape each round."""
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
        extra = []                                      # the joining links at the end: nearby dots not yet linked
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
    """Onto a view while it loads: a mini memory growing dot by dot, the label, and the 2-second notice."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    n = 11
    grow = (n - 1) * STEP
    join = 0.5
    hold, fade = 0.8, 0.45
    cycle = grow + join + hold + fade
    el = time.time() - (started or time.time())
    # a new shape each round, and a different first one every time (owner, Nov 17: "dont make it the same every
    # time"): the round number plus a number taken from when this load started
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
    shown = []                                           # (index, how far it's popped in 0..1)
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
    if t > grow:                                         # the joining links
        for m, (i, k) in enumerate(extra):
            kk = _ease((t - grow - m * 0.12) / 0.3)
            if kk <= 0:
                continue
            a, b = P(i), P(k)
            p.setPen(QPen(QColor(line.red(), line.green(), line.blue(), int(60 * alpha)), 1.0))
            p.drawLine(a, QPointF(a.x() + (b.x() - a.x()) * kk, a.y() + (b.y() - a.y()) * kk))
    p.setPen(Qt.PenStyle.NoPen)
    for i, k in shown:
        pop = 1.0 + 0.45 * math.sin(math.pi * min(1.0, k)) * (1 - k) * 2 if k < 1 else 1.0   # a small overshoot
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
    """A sheet of the page colour laid over a page that's just appeared, fading out (so the page fades in). Far
    cheaper than an opacity effect on a whole page: only this one plain rectangle is redrawn each frame."""

    def __init__(self, page: QWidget, ms: int, colour: str):
        super().__init__(page)
        self.ms, self.col, self.t0 = ms, QColor(colour), time.time()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(page.rect())
        self._t = QTimer(self)
        self._t.setInterval(16)
        self._t.timeout.connect(self._step)
        self.show()
        self.raise_()
        self._t.start()

    def _k(self) -> float:
        return _ease((time.time() - self.t0) * 1000 / self.ms)

    def _step(self):
        if self._k() >= 1.0:
            self._t.stop()
            self.hide()
            self.deleteLater()
        else:
            self.update()

    def paintEvent(self, _):
        c = QColor(self.col)
        c.setAlphaF(max(0.0, 1.0 - self._k()))
        p = QPainter(self)
        p.fillRect(self.rect(), c)
        p.end()


def fade_in(w: QWidget, ms: int = 170, colour: str = BG):
    """A page that's just been switched to fades in over ~0.17 s."""
    try:
        old = getattr(w, "_veil", None)
        if old is not None:
            try:
                old.deleteLater()
            except RuntimeError:
                pass
        w._veil = _Veil(w, ms, colour)
    except Exception as e:
        print(f"[UI] fade: {e}")
