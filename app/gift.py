from __future__ import annotations

import math
import random
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPainterPathStroker, QPen,
                         QRadialGradient)
from PyQt6.QtWidgets import QPushButton, QWidget

import holiday
import ui_snow

CLICKS = 7
SHAKE, OPEN_AT, LIST_AT = 0.55, 0.55, 1.35
RED, IVORY, GOLD, GREEN = "#cf3440", "#f6f1ec", "#f2c86b", "#2fae6b"
INSIDE = (("snow", "Snow", "It falls in Jarvis's window."),
          ("orb", "Red and green pop-up", "For when you talk to him."),
          ("cane", "Candy cane switch", "Turns it all on or off. It's in Settings, under Look."))


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _back(x: float) -> float:
    x = max(0.0, min(1.0, x)) - 1
    return 1 + 2.4 * x ** 3 + 1.4 * x ** 2


class Gift(QWidget):
    def __init__(self, parent: QWidget, on_close=None, clock=time.monotonic):
        super().__init__(parent)
        self.now, self.on_close = clock, on_close
        c = {"bg": "#161615", "surf": "#1f1f1d", "surf2": "#282826", "line": "#2e2e2b", "text": "#e9e7e2",
             "dim": "#a3a098", "acc": "#6a98d6", "acc_hi": "#82abe0"}
        try:
            import theme
            if not theme.is_new():
                c = theme.CLASSIC
        except Exception:
            pass
        self.C = c
        self.t0 = self.now()
        self.clicks, self.hit, self.fill_from = 0, -9.0, 0.0
        self.full = None
        self.closing = None
        self.bits, self.last, self.burst = [], self.t0, False
        self.rnd = random.Random()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.x_btn = QPushButton("✕", self)
        self.x_btn.setFixedSize(30, 30)
        self.x_btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {c['dim']}; border: none; "
                                 f"font: 13pt 'Segoe UI'; }} QPushButton:hover {{ color: {c['text']}; }}")
        self.x_btn.clicked.connect(self.close_card)
        self.ok = QPushButton("Got it", self)
        self.ok.setFixedSize(110, 34)
        self.ok.setStyleSheet(f"QPushButton {{ background: {c['acc']}; color: {c['bg']}; border: none; border-radius: 8px; "
                              f"font: 600 10pt 'Segoe UI'; }} QPushButton:hover {{ background: {c['acc_hi']}; }}")
        self.ok.clicked.connect(self.close_card)
        self.ok.hide()
        for b in (self.x_btn, self.ok):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tm = QTimer(self)
        self.tm.setInterval(16)
        self.tm.timeout.connect(self.step)
        self.place()
        self.show()
        self.raise_()
        self.setFocus()
        self.tm.start()

    def place(self):
        self.setGeometry(self.parentWidget().rect())
        w, h = min(420, self.width() - 30), min(480, self.height() - 30)
        self.box = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        self.x_btn.move(int(self.box.x()) + 12, int(self.box.y()) + 11)
        self.ok.move(int(self.box.center().x()) - 55, int(self.box.bottom()) - 50)

    def _middle(self) -> QPointF:
        return QPointF(self.box.center().x(), self.box.y() + 262)

    def _since(self) -> float:
        return -1.0 if self.full is None else self.now() - self.full

    def poke(self):
        if self.full is not None or self.closing is not None:
            return
        self.fill_from, self.hit = self._fill(), self.now()
        if self.clicks + 1 >= CLICKS and not holiday.open_present():
            return self.close_card()
        self.clicks += 1
        self._puff()
        if self.clicks >= CLICKS:
            self.full = self.now()
            self.x_btn.hide()
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def _over(self, pos) -> bool:
        d = pos - self._middle()
        return self.full is None and math.hypot(d.x(), d.y()) < 132

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self._over(e.position()):
            self.poke()
        elif not self.box.contains(e.position()) and (self.full is None or self.ok.isVisible()):
            self.close_card()

    mouseDoubleClickEvent = mousePressEvent

    def mouseMoveEvent(self, e):
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._over(e.position()) else Qt.CursorShape.ArrowCursor)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and (self.full is None or self.ok.isVisible()):
            self.close_card()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and not e.isAutoRepeat():
            self.close_card() if self.ok.isVisible() else self.poke()

    def close_card(self, *_):
        if self.closing is None:
            self.closing = self.now()
            holiday.put_away()

    def _fill(self) -> float:
        k = _ease((self.now() - self.hit) / 0.34)
        return self.fill_from + (self.clicks / CLICKS - self.fill_from) * k

    def _puff(self):
        c = self._middle()
        for _ in range(9 + self.clicks):
            a = self.rnd.uniform(-2.9, -0.25)
            v = self.rnd.uniform(50, 150)
            self.bits.append({"x": c.x() + self.rnd.uniform(-52, 52), "y": c.y() - 26, "vx": math.cos(a) * v,
                              "vy": math.sin(a) * v, "g": 230, "r": self.rnd.uniform(1.2, 2.8), "a": 0, "s": 0,
                              "life": self.rnd.uniform(0.5, 0.9), "age": 0.0, "col": "#e4edf8", "kind": "dot"})

    def _confetti(self):
        c = self._middle()
        for i in range(120):
            a, v = self.rnd.gauss(-math.pi / 2, 0.62), self.rnd.uniform(170, 560)
            kind = ("star", "strip", "strip", "dot")[i % 4]
            self.bits.append({"x": c.x() + self.rnd.uniform(-36, 36), "y": c.y() - 20, "vx": math.cos(a) * v,
                              "vy": math.sin(a) * v, "g": 430 if kind != "star" else 190,
                              "r": self.rnd.uniform(3.4, 6.0) if kind != "dot" else self.rnd.uniform(1.6, 3.2),
                              "a": self.rnd.random() * 6.28, "s": self.rnd.uniform(-7, 7),
                              "life": self.rnd.uniform(1.3, 2.6), "age": 0.0, "kind": kind,
                              "col": self.rnd.choice((RED, GREEN, IVORY, GOLD)) if kind != "star" else "#e4f0ff"})

    def step(self):
        now = self.now()
        dt, self.last = min(0.05, now - self.last), now
        for b in self.bits:
            b["age"] += dt
            b["vy"] += b["g"] * dt
            b["vx"] *= 1 - 1.4 * dt
            b["vy"] *= 1 - 1.1 * dt
            b["x"] += b["vx"] * dt
            b["y"] += b["vy"] * dt
            b["a"] += b["s"] * dt
        self.bits = [b for b in self.bits if b["age"] < b["life"]]
        s = self._since()
        if s >= OPEN_AT and not self.burst:
            self.burst = True
            self._confetti()
        if s >= LIST_AT + 1.0 and not self.ok.isVisible() and self.closing is None:
            self.ok.show()
        if self.closing is not None and now - self.closing >= 0.26:
            self.tm.stop()
            self.hide()
            self.deleteLater()
            if self.on_close:
                self.on_close()
            return
        moving = self.bits or self.closing is not None or now - self.t0 < 0.6 or now - self.hit < 1.2 or 0 <= s < 3.2
        self.tm.setInterval(16 if moving else 33 if self.full is None else 200)
        self.update()

    def hideEvent(self, e):
        self.tm.stop()
        super().hideEvent(e)

    def showEvent(self, e):
        self.last = self.now()
        self.tm.start()
        super().showEvent(e)

    def paintEvent(self, _):
        now, s = self.now(), self._since()
        k = _ease((now - self.t0) / 0.32)
        if self.closing is not None:
            k = 1 - _ease((now - self.closing) / 0.26)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, int(150 * k)))
        p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        p.setOpacity(k)
        p.translate(0, 24 * (1 - k))
        p.setPen(QPen(QColor(self.C["line"]), 1))
        p.setBrush(QColor(self.C["surf"]))
        p.drawRoundedRect(self.box, 14, 14)
        out = _ease((s - OPEN_AT) / 0.4)
        if out < 1:
            p.setOpacity(k * (1 - out))
            y = self.box.y()
            self._text(p, "You have a present", y + 46, 17, self.C["text"], True)
            self._text(p, "Click it until it opens." if not self.clicks else "Keep going." if self.clicks < CLICKS - 1
                       else "One more." if self.full is None else "", y + 82, 10, self.C["dim"])
            self._ring(p, 1 + 0.22 * out)
        p.setOpacity(k)
        self._bits(p, back=True)
        self._present(p, s)
        self._bits(p, back=False)
        if s > LIST_AT:
            self._list(p, s - LIST_AT, k)
        p.end()

    def _text(self, p, text, y, size, col, bold=False, x=None):
        f = QFont("Segoe UI", size)
        f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        p.setFont(f)
        p.setPen(QColor(col))
        if x is None:
            p.drawText(QRectF(self.box.x(), y - 20, self.box.width(), 40), Qt.AlignmentFlag.AlignCenter, text)
        else:
            p.drawText(QRectF(x, y - 20, self.box.right() - x - 14, 40),
                       int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), text)
        p.setPen(Qt.PenStyle.NoPen)

    def _ring(self, p, grow):
        c, r = self._middle(), 118 * grow
        area = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(self.C["line"]), 17))
        p.drawEllipse(area)
        p.setPen(QPen(QColor(self.C["bg"]), 13))
        p.drawEllipse(area)
        f = self._fill()
        p.setPen(Qt.PenStyle.NoPen)
        if f <= 0.002:
            return
        line = QPainterPath()
        line.arcMoveTo(area, 90)
        line.arcTo(area, 90, -359.9 * min(1.0, f))
        st = QPainterPathStroker()
        st.setWidth(13)
        st.setCapStyle(Qt.PenCapStyle.RoundCap)
        tube = st.createStroke(line).simplified()
        tube.setFillRule(Qt.FillRule.WindingFill)
        p.save()
        p.setClipPath(tube)
        p.fillRect(area.adjusted(-10, -10, 10, 10), QColor(IVORY))
        p.setBrush(QColor("#d8343f"))
        n = 30
        for i in range(n + 1):
            a = -math.pi / 2 + (i - 0.5) * 2 * math.pi / n
            if (i - 1) / n > f + 0.03:
                break
            stripe = QPainterPath()
            for j, (rad, turn) in enumerate(((r - 8, 0), (r + 8, 0.12), (r + 8, 0.23), (r - 8, 0.11))):
                q = QPointF(c.x() + math.cos(a + turn) * rad, c.y() + math.sin(a + turn) * rad)
                stripe.moveTo(q) if j == 0 else stripe.lineTo(q)
            stripe.closeSubpath()
            p.drawPath(stripe)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 70), 2.4))
        p.drawEllipse(area.adjusted(3.4, 3.4, -3.4, -3.4))
        p.restore()

    def _present(self, p, s):
        now, c = self.now(), self._middle()
        since = now - self.hit
        calm = max(0.0, 1 - since * 1.2) if self.clicks else 0.0
        turn = (9 + 1.2 * self.clicks) * math.exp(-5.2 * since) * math.sin(since * 34) if self.clicks else 0.0
        hop = 13 * math.exp(-5 * since) * abs(math.sin(since * 17)) if self.clicks else 0.0
        lift = 7 * math.exp(-5.5 * since) * abs(math.sin(since * 25)) if self.clicks else 0.0
        idle = (now - self.t0 - 1.2) % 2.8
        if self.full is None and calm <= 0 and now - self.t0 > 1.2 and idle < 0.6:
            turn = 3.2 * math.sin(idle * 31) * math.sin(math.pi * idle / 0.6)
        if 0 <= s < SHAKE:
            turn = (4 + 9 * s / SHAKE) * math.sin(s * 62)
            hop = 5 * abs(math.sin(s * 40))
            lift = 3 + 7 * s / SHAKE * abs(math.sin(s * 47))
        up = _ease((s - LIST_AT + 0.35) / 0.55) if s > 0 else 0.0
        size = 1.18 * _back((now - self.t0 - 0.05) / 0.45) * (1 - 0.42 * up)
        at = QPointF(c.x(), c.y() + 58 + (self.box.y() + 118 - c.y() - 58) * up)
        p.save()
        if s < OPEN_AT:
            p.setBrush(QColor(0, 0, 0, int(70 - 2.5 * hop)))
            p.drawEllipse(QPointF(at.x(), at.y() + 1), 60 * size - hop, 6)
        p.translate(at.x(), at.y() - hop)
        p.rotate(turn)
        p.scale(size, size)
        opened = s >= OPEN_AT
        glow = _ease((s - OPEN_AT) / 0.15) if opened else 0.0
        if opened:
            wide = 118 - 48 * up
            g = QRadialGradient(QPointF(0, -74), wide)
            fade = 1 - 0.55 * _ease((s - OPEN_AT) / 1.4)
            for at_, much in ((0.0, 1.0), (0.35, 0.55), (0.7, 0.14), (1.0, 0.0)):
                g.setColorAt(at_, QColor(255, 226, 150, int(200 * glow * fade * much)))
            p.setBrush(g)
            p.drawEllipse(QPointF(0, -74), wide, wide)
        self._body(p, opened)
        if not opened:
            p.translate(0, -lift)
            p.rotate(turn * 0.25)
            self._lid(p)
        else:
            t = s - OPEN_AT
            a = 1 - _ease((t - 0.35) / 0.4)
            if a > 0:
                p.setOpacity(p.opacity() * a)
                p.translate(70 * t, -430 * t + 420 * t * t)
                p.translate(0, -76)
                p.rotate(230 * t)
                p.translate(0, 76)
                self._lid(p)
        p.restore()

    @staticmethod
    def _body(p, opened):
        r = QRectF(-50, -70, 100, 70)
        shape = QPainterPath()
        shape.addRoundedRect(r, 5, 5)
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, QColor("#d63c48"))
        g.setColorAt(1, QColor("#aa2632"))
        p.fillPath(shape, g)
        p.save()
        p.setClipPath(shape)
        for x, y in ((-36, -48), (-24, -20), (30, -50), (38, -22), (-38, -4), (24, -4)):
            ui_snow.crystal(p, QPointF(x, y), 4.6, 0.3, QColor(255, 255, 255, 60))
        p.setPen(Qt.PenStyle.NoPen)
        p.fillRect(QRectF(-10, -70, 20, 70), QColor(IVORY))
        p.fillRect(QRectF(4, -70, 6, 70), QColor(0, 0, 0, 22))
        p.fillRect(QRectF(-50, -70, 100, 9), QColor(0, 0, 0, 45))
        p.restore()
        if opened:
            p.setBrush(QColor("#5d141b"))
            p.drawRoundedRect(QRectF(-50, -73, 100, 8), 3, 3)

    @staticmethod
    def _lid(p):
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(-57, -90, 114, 24)
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, QColor("#e44b56"))
        g.setColorAt(1, QColor("#bb2d39"))
        p.setBrush(g)
        p.drawRoundedRect(r, 5, 5)
        p.fillRect(QRectF(-11, -90, 22, 24), QColor(IVORY))
        p.fillRect(QRectF(5, -90, 6, 24), QColor(0, 0, 0, 22))
        for side in (-1, 1):
            loop = QPainterPath(QPointF(0, -92))
            loop.cubicTo(QPointF(side * 12, -122), QPointF(side * 46, -126), QPointF(side * 40, -104))
            loop.cubicTo(QPointF(side * 36, -92), QPointF(side * 14, -91), QPointF(0, -92))
            p.setBrush(QColor(IVORY if side < 0 else "#e6dfd8"))
            p.drawPath(loop)
            hole = QPainterPath(QPointF(side * 9, -97))
            hole.cubicTo(QPointF(side * 16, -112), QPointF(side * 33, -115), QPointF(side * 31, -105))
            hole.cubicTo(QPointF(side * 29, -98), QPointF(side * 18, -96), QPointF(side * 9, -97))
            p.setBrush(QColor("#b9aca2"))
            p.drawPath(hole)
        p.setBrush(QColor("#fffaf5"))
        p.drawRoundedRect(QRectF(-8, -101, 16, 13), 5, 5)
        snow = QPainterPath(QPointF(-57, -86))
        snow.cubicTo(QPointF(-57, -94), QPointF(-50, -93), QPointF(-44, -92.5))
        snow.cubicTo(QPointF(-36, -95), QPointF(-30, -92), QPointF(-24, -90))
        snow.cubicTo(QPointF(-32, -87), QPointF(-36, -84), QPointF(-42, -87))
        snow.cubicTo(QPointF(-48, -82), QPointF(-53, -84), QPointF(-57, -86))
        p.setBrush(QColor("#e4edf8"))
        p.drawPath(snow)
        p.save()
        p.scale(-0.8, 1)
        p.translate(14, 0)
        p.drawPath(snow)
        p.restore()

    def _bits(self, p, back):
        base = p.opacity()
        for b in self.bits:
            if (b["kind"] == "star") != back:
                continue
            p.setOpacity(base * min(1.0, 2.2 * (1 - b["age"] / b["life"])))
            c = QPointF(b["x"], b["y"])
            if b["kind"] == "star":
                ui_snow.crystal(p, c, b["r"], b["a"], QColor(b["col"]))
                continue
            p.setBrush(QColor(b["col"]))
            if b["kind"] == "dot":
                p.drawEllipse(c, b["r"], b["r"])
                continue
            p.save()
            p.translate(c)
            p.rotate(math.degrees(b["a"]))
            p.scale(1, 0.35 + 0.65 * abs(math.cos(b["a"] * 1.7)))
            p.drawRoundedRect(QRectF(-b["r"], -b["r"] * 0.45, b["r"] * 2, b["r"] * 0.9), 1, 1)
            p.restore()
        p.setOpacity(base)

    def _list(self, p, t, k):
        x, y = self.box.x() + 40, self.box.y()
        p.setOpacity(k * _ease(t / 0.35))
        self._text(p, "Merry Christmas", y + 158, 17, self.C["text"], True)
        for i, (icon, name, what) in enumerate(INSIDE):
            e = _ease((t - 0.18 - 0.16 * i) / 0.4)
            if e <= 0:
                continue
            p.setOpacity(k * e)
            top = y + 215 + 58 * i + 14 * (1 - e)
            self._icon(p, icon, QPointF(x + 18, top))
            self._text(p, name, top - 9, 10, self.C["text"], True, x + 50)
            self._text(p, what, top + 10, 8, self.C["dim"], False, x + 50)
        p.setOpacity(k * _ease((t - 0.75) / 0.4))
        self._text(p, "It's yours to keep after Christmas.", y + 390, 9, self.C["dim"])
        p.setOpacity(k)

    def _icon(self, p, kind, c):
        p.setBrush(QColor(self.C["surf2"]))
        p.drawEllipse(c, 18, 18)
        if kind == "snow":
            ui_snow.crystal(p, c, 10, 0.0, QColor("#e4f0ff"))
        elif kind == "orb":
            for i in range(34):
                a, r = i * 2.4, 10.5 * math.sqrt((i + 0.5) / 34)
                p.setBrush(QColor(*(holiday.RED if math.sin(3 * a + r) > 0 else holiday.GREEN)))
                p.drawEllipse(QPointF(c.x() + r * math.cos(a), c.y() + r * math.sin(a)), 1.15, 1.15)
        else:
            pill = QPainterPath()
            pill.addRoundedRect(QRectF(c.x() - 12, c.y() - 6.5, 24, 13), 6.5, 6.5)
            p.save()
            p.setClipPath(pill)
            p.fillPath(pill, QColor(IVORY))
            p.setPen(QPen(QColor("#d8343f"), 3.2))
            for i in range(-3, 4):
                p.drawLine(QPointF(c.x() + i * 7.6 - 5, c.y() + 9), QPointF(c.x() + i * 7.6 + 5, c.y() - 9))
            p.restore()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(QPointF(c.x() + 5.5, c.y()), 5, 5)
