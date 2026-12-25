from __future__ import annotations

import functools
import math
import random
import time

import numpy as np
from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QRegion
from PyQt6.QtWidgets import QFrame, QLabel, QPushButton, QStyle, QStyleOption, QWidget

import holiday

PER_FLAKE = 6000
MOST = 110


class _Field:

    def __init__(self, win: QWidget):
        self.win, self.parts, self.flakes = win, [], []
        self.area = QRect()
        self.on, self.last = False, time.monotonic()
        self.t = QTimer(win)
        self.t.timeout.connect(self.tick)
        for pages in self._pages():
            pages.currentChanged.connect(lambda _i: self.tick())
        self.t.start(50)

    def _pages(self) -> list:
        return [x for x in (getattr(self.win, "_stack", None), getattr(self.win, "_left", None)) if x is not None]

    def _live(self) -> list:
        out = []
        for w in list(self.parts):
            try:
                if w.isVisible() and w.window() is self.win:
                    out.append(w)
            except RuntimeError:
                self.parts.remove(w)
        return out

    def _wanted(self) -> bool:
        if not holiday.snowing() or not self.win.isVisible() or self.win.isMinimized():
            return False
        if any(x.currentIndex() != 0 for x in self._pages()):
            return False
        try:
            import power
            return power.mode() == "normal"
        except Exception:
            return True

    def _flake(self, anywhere: bool) -> dict:
        a, near = self.area, random.random() ** 1.6
        f = {"x": a.x() + random.random() * a.width(),
                "y": a.y() + (random.random() * a.height() if anywhere else -4),
                "r": 1.6 + 2.9 * near, "v": 14 + 22 * near, "a": 80 + 95 * near,
                "star": near > 0.3 and random.random() < 0.55, "turn": random.random() * 6.28,
                "spin": random.uniform(-0.35, 0.35), "sway": 5 + 9 * random.random(), "w": 0.35 + 0.5 * random.random(), "ph": random.random() * 6.28}
        f["at"] = self._at(f)
        return f

    def tick(self):
        now = time.monotonic()
        dt, self.last = min(0.15, now - self.last), now
        want = self._wanted()
        if want != self.on:
            self.on, self.flakes = want, []
            for w in self._live():
                w.update()
        self.t.setInterval(3000 if not want else 60 if self.win.isActiveWindow() else 110)
        parts = self._live() if want else []
        if not parts:
            return
        area = QRect()
        for w in parts:
            seen = w.visibleRegion().boundingRect()
            if not seen.isEmpty():
                area = area.united(QRect(w.mapTo(self.win, seen.topLeft()), seen.size()))
        if area.isEmpty():
            return
        if area != self.area:
            self.area, self.flakes = area, []
        n = max(8, min(MOST, area.width() * area.height() // PER_FLAKE))
        dirty = QRegion()
        while len(self.flakes) < n:
            self.flakes.append(self._flake(True))
        for i, f in enumerate(self.flakes):
            dirty = dirty.united(self._box(f))
            f["y"] += f["v"] * dt
            f["ph"] += f["w"] * dt
            f["turn"] += f["spin"] * dt
            f["at"] = self._at(f)
            if f["y"] > area.bottom() + 4:
                f = self.flakes[i] = self._flake(False)
            dirty = dirty.united(self._box(f))
        for w in (x for x in parts if isinstance(x, (Page, Pane))):
            w.update(dirty.translated(-w.mapTo(self.win, QPoint(0, 0))))

    @staticmethod
    def _at(f) -> QPointF:
        return QPointF(f["x"] + f["sway"] * math.sin(f["ph"]), f["y"])

    @staticmethod
    def _box(f) -> QRect:
        r = int(f["r"] * 1.25 + 3)
        return QRect(int(f["at"].x()) - r, int(f["at"].y()) - r, 2 * r + 1, 2 * r + 1)

    def paint(self, w: QWidget, p: QPainter, clip: QRect):
        if not self.on:
            return
        off, a, z = QPointF(w.mapTo(self.win, QPoint(0, 0))), self.area, w.devicePixelRatioF()
        see = QRectF(clip.adjusted(-5, -5, 5, 5)).translated(off)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for f in self.flakes:
            c = f["at"]
            if not see.contains(c):
                continue
            k = max(0.0, min(1.0, (f["y"] - a.top()) / 40, (a.bottom() - f["y"]) / 70))
            pic = _flake_pic(f["star"], round(f["r"] * 4), round(f["turn"] * TURNS / (math.pi / 3)) % TURNS if f["star"] else 0, z)
            half = pic.width() / z / 2
            p.setOpacity(k * min(1.0, f["a"] * (1.25 if f["star"] else 1.0) / 255))
            p.drawPixmap(QPointF(c.x() - off.x() - half, c.y() - off.y() - half), pic)
        p.setOpacity(1.0)


TURNS = 24


@functools.lru_cache(maxsize=900)
def _flake_pic(star: bool, quarter: int, turn: int, z: float) -> QPixmap:
    r = quarter / 4
    n = math.ceil((r * 1.25 + 2) * z) * 2
    pic = QPixmap(n, n)
    pic.setDevicePixelRatio(z)
    pic.fill(Qt.GlobalColor.transparent)
    p = QPainter(pic)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    c = QPointF(n / z / 2, n / z / 2)
    if star:
        crystal(p, c, r * 1.25, turn * math.pi / 3 / TURNS, QColor(226, 240, 255))
    else:
        soft = QRadialGradient(c, r)
        for at, much in ((0.0, 255), (0.45, 191), (1.0, 0)):
            soft.setColorAt(at, QColor(226, 240, 255, much))
        p.setBrush(soft)
        p.drawEllipse(c, r, r)
    p.end()
    return pic


def crystal(p: QPainter, c: QPointF, r: float, turn: float, col: QColor):
    pen = QPen(col, 0.9)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    for i in range(6):
        a = turn + i * math.pi / 3
        x, y = math.cos(a), math.sin(a)
        p.drawLine(c, QPointF(c.x() + x * r, c.y() + y * r))
        if r > 3.2:
            for s in (-0.9, 0.9):
                bx, by = c.x() + x * r * 0.55, c.y() + y * r * 0.55
                p.drawLine(QPointF(bx, by), QPointF(bx + math.cos(a + s) * r * 0.34, by + math.sin(a + s) * r * 0.34))
    p.setPen(Qt.PenStyle.NoPen)


def _field(w: QWidget) -> _Field | None:
    win = w.window()
    if win is w:
        return None
    f = getattr(win, "_snow", None)
    if f is None:
        f = win._snow = _Field(win)
    if w not in f.parts:
        f.parts.append(w)
    return f


def fall(w: QWidget, p: QPainter, clip: QRect):
    f = _field(w)
    if f:
        f.paint(w, p, clip)


FINE = 4


def _waves(n, s, rnd, sizes):
    x = np.arange(n) / s
    out = sum(np.sin(x * 6.283 / (w * rnd.uniform(0.85, 1.15)) + rnd.random() * 6.283) for w in sizes) / len(sizes)
    return 0.5 + 0.5 * out


def _cap(p, at, ink, open_, s, z, high, drip, rnd, letter=None, over=0.9, strong=1.0):
    rows, wide = ink.shape
    pad = int((high + 2) * s)
    far = rows * 2
    top = np.where(ink.any(axis=0) & open_, ink.argmax(axis=0), far).astype(float)
    r = int(2.2 * s)
    near = np.pad(top, r, constant_values=far)
    peak = np.lib.stride_tricks.sliding_window_view(near, 2 * r + 1).min(axis=1)
    lies = np.flatnonzero((top < far) & (top - peak < 1.5 * s))
    if not len(lies):
        return
    cuts = [i + 1 for i in range(len(lies) - 1)
            if (letter is not None and letter[lies[i + 1]] != letter[lies[i]]) or lies[i + 1] - lies[i] > 2.4 * s or abs(top[lies[i + 1]] - top[lies[i]]) > 1.7 * s]
    H, W = rows + pad, wide + 2 * pad
    alpha, dark = np.zeros((H, W)), np.zeros((H, W))
    yy = np.arange(H)[:, None]
    body = np.zeros((H, W), bool)
    body[pad:, pad:pad + wide] = ink
    for g in np.split(lies, cuts):
        hang = over * s
        xs = np.arange(int(g[0] - hang), int(g[-1] + hang) + 1)
        n = len(xs)
        ground = np.interp(xs, g, top[g])
        k = max(3, int(1.8 * s)) | 1
        ground = np.convolve(np.pad(ground, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
        end = np.minimum(xs - xs[0], xs[-1] - xs) / min(n / 2, 2.6 * s)
        round_ = np.sqrt(np.clip(1 - (1 - np.clip(end, 0, 1)) ** 2, 0, 1))
        full = min(1.0, 0.62 + n / (16 * s))
        up = ground - high * s * full * round_ * (0.72 + 0.4 * _waves(n, s, rnd, (9, 5.2)))
        run = _waves(n, s, rnd, (3.1, 5.3, 8)) ** 1.7
        low = ground + s * (0.35 + drip * (0.18 + 0.95 * run)) * (0.35 + 0.65 * round_)
        lip = ground + 0.5 * s * round_
        c = xs + pad
        ok = (c >= 0) & (c < W)
        c, up, low, lip = c[ok], up[ok] + pad, low[ok] + pad, lip[ok] + pad
        here = (yy >= up) & ((yy <= lip) | ((yy <= low) & body[:, c]))
        depth = np.clip((yy - up) / np.maximum(1, low - up), 0, 1)
        alpha[:, c] = np.maximum(alpha[:, c], here)
        dark[:, c] = np.where(here, depth, dark[:, c])
    under = np.zeros_like(alpha)
    d = max(1, int(0.7 * s))
    under[d:] = alpha[:-d]
    under = np.where(body & (alpha == 0), under, 0) * 0.45
    shade = np.clip((dark - 0.45) / 0.55, 0, 1) ** 1.3
    rgb = np.stack([255 - 88 * shade, 255 - 58 * shade, 255 - 24 * shade], -1)
    rgb = np.where((alpha > 0)[..., None], rgb, np.array([14, 26, 44.0]))
    a = np.maximum(alpha, under) * strong
    h2, w2 = H // FINE * FINE, W // FINE * FINE
    small = lambda m: m[:h2, :w2].reshape(h2 // FINE, FINE, w2 // FINE, FINE, -1).mean(axis=(1, 3))
    a2, c2 = small(a), small(rgb * a[..., None])
    px = np.dstack([c2[..., 2], c2[..., 1], c2[..., 0], a2[..., 0] * 255]).round().astype(np.uint8)
    im = QImage(px.tobytes(), px.shape[1], px.shape[0], px.shape[1] * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()
    im.setDevicePixelRatio(z)
    p.drawImage(QPointF(at.x() - pad / s, at.y() - pad / s), im)


class Drift(QWidget):

    def __init__(self, row: QWidget, switch: QWidget | None = None, last: bool = False):
        super().__init__(row)
        self.row, self.switch, self.last, self.pic = row, switch, last, None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.wait = QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.timeout.connect(self._settle)
        row.installEventFilter(self)
        for l in row.findChildren(QLabel):
            l.installEventFilter(self)
        self.resize(row.size())
        self.wait.start(0)

    def eventFilter(self, w, ev):
        if ev.type() in (ev.Type.Resize, ev.Type.Move, ev.Type.Show, ev.Type.Hide):
            if w is self.row:
                self.resize(w.size())
            self.wait.start(0 if self.pic is None else 120)
        return False

    def _settle(self):
        w, h = self.width(), self.height()
        if w < 40 or h < 20 or not self.row.isVisible():
            return
        z = self.devicePixelRatioF()
        pic = QPixmap(int(w * z), int(h * z))
        pic.setDevicePixelRatio(z)
        pic.fill(Qt.GlobalColor.transparent)
        p = QPainter(pic)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        rnd = random.Random(11 if self.last else 7)
        if self.last:
            card = QPainterPath()
            card.addRoundedRect(QRectF(0, -20, w, h + 20), 9, 9)
            p.setClipPath(card)
        self._pile(p, w, h, rnd)
        p.setClipping(False)
        for _i in range(6):
            c = QPointF(w * rnd.uniform(0.62, 0.9), h * rnd.uniform(0.15, 0.72))
            crystal(p, c, rnd.uniform(2.2, 3.8), rnd.random() * 6.28, QColor(226, 240, 255, rnd.randint(45, 95)))
        dry = np.zeros(int(w * z) + 64, bool)
        labels = [l for l in self.row.findChildren(QLabel) if l.isVisible() and l.text().strip()]
        for l in sorted(labels, key=lambda l: l.mapTo(self.row, QPoint(0, 0)).y()):
            self._on_text(p, l, z, dry, rnd)
        if self.switch is not None:
            self._on_switch(p, QPointF(self.switch.mapTo(self.row, QPoint(0, 0))), z, rnd)
        p.end()
        self.pic = pic
        self.raise_()
        self.update()

    @staticmethod
    def _pile(p, w, h, rnd):
        for deep, a in ((9.0, 70), (6.0, 235)):
            y = h - deep * 0.7
            path = QPainterPath(QPointF(0, h))
            path.lineTo(0, y)
            x = 0.0
            while x < w:
                step = rnd.uniform(28, 64)
                nx, ny = min(w, x + step), h - deep * rnd.uniform(0.25, 1.4)
                k = (nx - x) * 0.4
                path.cubicTo(QPointF(x + k, y), QPointF(nx - k, ny), QPointF(nx, ny))
                x, y = nx, ny
            path.lineTo(w, h)
            path.closeSubpath()
            snow = QLinearGradient(0, h - deep * 1.4, 0, h)
            snow.setColorAt(0, QColor(255, 255, 255, a))
            snow.setColorAt(1, QColor(190, 211, 238, a))
            p.setBrush(snow)
            p.drawPath(path)

    def _on_text(self, p, l, z, dry, rnd):
        at, s = l.mapTo(self.row, QPoint(0, 0)), FINE * z
        wide = min(l.width(), l.fontMetrics().horizontalAdvance(l.text()) + 6)
        im = QImage(int(wide * s), int(l.height() * s), QImage.Format.Format_ARGB32_Premultiplied)
        im.setDevicePixelRatio(s)
        im.fill(0)
        l.render(im, flags=QWidget.RenderFlag.DrawChildren)
        ink = np.frombuffer(im.constBits().asstring(im.sizeInBytes()), np.uint8)
        ink = ink.reshape(im.height(), im.bytesPerLine() // 4, 4)[:, :im.width(), 3] > 110
        cols = np.flatnonzero(ink.any(axis=0))
        if not len(cols):
            return
        open_ = ~dry[int(at.x() * z) + np.arange(ink.shape[1]) // FINE]
        fm, text = l.fontMetrics(), l.text()
        size, letter = fm.height(), None
        if fm.horizontalAdvance(text) <= l.width() + 1:
            edges = np.array([fm.horizontalAdvance(text[:i]) for i in range(1, len(text) + 1)]) * s
            letter = np.searchsorted(edges, np.arange(ink.shape[1]) + 0.3 * s, side="right")
            solid = np.array([c.isalnum() for c in text] + [False])
            open_ &= solid[np.minimum(letter, len(text))]
        big = size > 15
        if big:
            _cap(p, QPointF(at), ink, open_, s, z, 0.13 * size, 0.04 * size, rnd, letter, 0.3, 0.8)
        x = int(at.x() * z)
        dry[max(0, x + cols[0] // FINE - 1):x + cols[-1] // FINE + 2] = True

    @staticmethod
    def _on_switch(p, at, z, rnd):
        s, wide, high = FINE * z, 36, 18
        y, x = np.mgrid[0:int(high * s), 0:int(wide * s)] / s
        over = np.maximum(0, np.maximum(9 - x, x - (wide - 9)))
        ink = over ** 2 + (y - 9) ** 2 <= 81
        _cap(p, at + QPointF(1, 2), ink, np.ones(ink.shape[1], bool), s, z, 3.4, 3.2, rnd)

    def paintEvent(self, _):
        if self.pic is not None:
            p = QPainter(self)
            p.drawPixmap(0, 0, self.pic)
            p.end()


class Pane(QFrame):

    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QPainter(self)
        try:
            fall(self, p, ev.rect())
        except Exception as e:
            print(f"[Snow] {e}")
        p.end()


class Cane(QPushButton):
    lit = False

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        out = QPainterPath()
        out.addRoundedRect(box, 6, 6)
        p.setClipPath(out)
        p.setOpacity(1.0 if self.lit or self.underMouse() else 0.6)
        p.fillRect(box, QColor("#f3ece8"))
        p.setPen(QPen(QColor("#cf2f3c"), 4.6))
        x = box.left() - box.height()
        while x < box.right() + 10:
            p.drawLine(QPointF(x, box.bottom() + 3), QPointF(x + box.height() + 6, box.top() - 3))
            x += 12
        p.setClipping(False)
        p.setOpacity(1.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#a3202c" if self.lit else "#201c1c"))
        p.drawRoundedRect(box.adjusted(2.6, 2.6, -2.6, -2.6), 4, 4)
        p.setPen(QColor("#ffffff" if self.lit or self.underMouse() else "#d9c9c6"))
        p.setFont(self.font())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class Page(QWidget):

    def paintEvent(self, ev):
        p = QPainter(self)
        o = QStyleOption()
        o.initFrom(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, o, p, self)
        try:
            fall(self, p, ev.rect())
        except Exception as e:
            print(f"[Snow] {e}")
        p.end()

    def moveEvent(self, ev):
        super().moveEvent(ev)
        f = getattr(self.window(), "_snow", None)
        if f and f.on:
            self.update()
