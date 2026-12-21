from __future__ import annotations

import ctypes
import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (QColor, QConicalGradient, QCursor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPixmap, QRadialGradient)
from PyQt6.QtWidgets import QApplication, QWidget

import ui_mk as mk


def _mix(a: QColor, b: QColor, k: float) -> QColor:
    k = 0.0 if k < 0 else 1.0 if k > 1 else k
    return QColor(*(round(x + (y - x) * k) for x, y in zip(a.getRgb(), b.getRgb())))


def _ease(x: float) -> float:
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return 1 - (1 - x) ** 3


class _Spring:

    def __init__(self, v=0.0, speed=16.0):
        self.v = self.to = float(v)
        self.vel, self.speed = 0.0, speed

    def step(self, dt: float):
        w, d = self.speed, self.v - self.to
        e = math.exp(-w * dt)
        c = self.vel + w * d
        self.v = self.to + (d + c * dt) * e
        self.vel = (self.vel - w * c * dt) * e
        return self.v

    def jump(self, v: float):
        self.v = self.to = float(v)
        self.vel = 0.0

    def still(self) -> bool:
        return abs(self.v - self.to) < 0.2 and abs(self.vel) < 2


class _Word:
    __slots__ = ("t", "w", "born", "lit", "pix")

    def __init__(self, t, w, born):
        self.t, self.w, self.born, self.lit, self.pix = t, w, born, 0.0, None


class WriteBar(QWidget):
    W, H, PAD = 760, 46, 18
    MIN_W, TEXT_X = 152, 52
    IN_S, OUT_S = 0.26, 0.20
    ANS_W, ANS_MIN, LINE, MOST = 540, 300, 22, 308

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool |
                            Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.resize(self.W + 2 * self.PAD, self.H + 2 * self.PAD)
        self.font_, self.small = QFont(mk.W_FONT), QFont(mk.W_FONT)
        self.font_.setPixelSize(15)
        self.small.setPixelSize(12)
        self.fm, self.sm = QFontMetricsF(self.font_), QFontMetricsF(self.small)
        self.gap = self.fm.horizontalAdvance(" ")
        self.id, self.mode = 0, "off"
        self.words: list[_Word] = []
        self.note = self.hint = ""
        self.wide, self.slide = _Spring(self.MIN_W, 15), _Spring(0, 15)
        self.tall, self.roll = _Spring(self.H, 13), _Spring(0, 18)
        self.up = self.above = True
        self.lines: list[str] = []
        self.buttons: list[list] = []
        self.ask, self.until, self.stay = None, 0.0, False
        self.lv = 0.0
        self.shown, self.dir = 0.0, 0
        self.since = self.last = self.leave = 0.0
        self.anchor = None
        self._tmr = QTimer(self)
        self._tmr.setTimerType(Qt.TimerType.PreciseTimer)
        self._tmr.timeout.connect(self._tick)

    def tell(self, d: dict):
        op, n = d.get("op"), int(d.get("id") or 0)
        if op == "open":
            self._open(n)
        elif n != self.id or self.mode == "off":
            return
        elif op == "where":
            self._place(d.get("rect"))
        elif op == "words" and self.mode in ("listen", "think"):
            self._set(d.get("text") or "")
        elif op == "hint":
            self.hint = d.get("text") or ""
            if self.mode == "think":
                self.words = []
        elif op == "think" and self.mode == "listen":
            self._mode("think")
        elif op == "final":
            self._set((d.get("text") or "").replace("\n", " "), d.get("lit") or ())
            self._mode("write")
        elif op == "note":
            self.note = d.get("text") or ""
            self._mode("note")
            self.leave = time.perf_counter() + 2.6
        elif op == "done":
            self.leave = time.perf_counter() + 0.55
        elif op == "answer":
            self._answer(d)
        elif op == "close":
            self.leave = time.perf_counter()

    def _mode(self, m: str):
        self.mode, self.since = m, time.perf_counter()

    def _open(self, n: int):
        again = self.mode == "answer" and self.dir > 0 and self.shown > 0
        self.id, self.words, self.note, self.hint, self.leave = n, [], "", "", 0.0
        self.ask, self.stay = None, again
        self._mode("listen")
        self._clicks(False)
        self.slide.jump(0)
        self.lv, self.dir = 0.0, 1
        if again:
            self.wide.to, self.tall.to = self.MIN_W, self.H
        else:
            self.wide.jump(self.MIN_W)
            self.shown = 0.0
            self._small()
            self._place(None)
        self.last = time.perf_counter()
        self.show()
        self.raise_()
        self._tmr.start(16)

    def _place(self, rect):
        if self.stay:
            return
        screen, spot = None, None
        if rect and rect[2] > rect[0]:
            cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
            for s in QApplication.screens():
                g, r = s.geometry(), s.devicePixelRatio()
                x, y = g.x() + (cx - g.x()) / r, g.y() + (cy - g.y()) / r
                if g.contains(int(x), int(y)):
                    top, bottom = g.y() + (rect[1] - g.y()) / r, g.y() + (rect[3] - g.y()) / r
                    screen = s
                    if bottom - top < g.height() * 0.4:
                        spot = (x, top, bottom)
                    break
        if screen is None:
            screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        a = screen.availableGeometry()
        if spot:
            x, top, bottom = spot
            self.above = top - self.H - 14 > a.y()
            y = top - self.H - 10 if self.above else bottom + 10
        else:
            self.above = True
            x, y = a.x() + a.width() / 2, a.y() + a.height() - self.H - 70
        x = min(max(x, a.x() + self.W / 2 + 8), a.x() + a.width() - self.W / 2 - 8)
        y = min(max(y, a.y() + 6), a.y() + a.height() - self.H - 6)
        self.area = a
        self.move(round(x - self.width() / 2), round(y - self.PAD))

    def _clicks(self, on: bool):
        w = self.windowHandle()
        if w is not None:
            w.setFlag(Qt.WindowType.WindowTransparentForInput, not on)

    def _small(self):
        self.tall.jump(self.H)
        self.lines, self.buttons, self.stay = [], [], False
        h = self.H + 2 * self.PAD
        if self.height() != h:
            y = self.y() + (self.height() - h if self.up else 0)
            self.setGeometry(self.x(), y, self.width(), h)

    def _wrap(self, text: str, room: float) -> list[str]:
        out = []
        for para in text.replace("\t", "    ").strip().split("\n"):
            line = ""
            for w in para.split(" "):
                while self.fm.horizontalAdvance(w) > room:
                    n = len(w)
                    while n > 1 and self.fm.horizontalAdvance(w[:n]) > room:
                        n -= 1 + n // 12
                    if line:
                        out.append(line)
                        line = ""
                    out.append(w[:max(1, n)])
                    w = w[max(1, n):]
                more = f"{line} {w}" if line else w
                if self.fm.horizontalAdvance(more) > room:
                    out.append(line)
                    line = w
                else:
                    line = more
            out.append(line)
        return out

    def _answer(self, d: dict):
        now, text = time.perf_counter(), d.get("text") or ""
        if self.mode == "answer" and self.shown > 0:
            self.lines, self.buttons, self.stay = [], [], False
            opened = True
        else:
            self._small()
            opened = False
        self.ask = d.get("ask")
        self._set(d.get("asked") or "Here's the new version")
        self.hint = ""
        self.lines = self._wrap(text, self.ANS_W - self.TEXT_X - 24)
        x = 0.0
        for name, what in ([("Put it there", "replace")] if d.get("put") else []) + [("Copy", "copy")] + \
                ([("Ask more", "more")] if d.get("asked") and d.get("more", True) else []):
            w = self.sm.horizontalAdvance(name) + 24
            self.buttons.append([name, what, x, w, 0.0])
            x += w + 8
        head = sum(w.w + self.gap for w in self.words)
        widest = max([self.fm.horizontalAdvance(ln) for ln in self.lines] + [x, min(head + 24, self.ANS_W)])
        self.wide.to = min(self.ANS_W, max(self.ANS_MIN, self.TEXT_X + widest + 26))
        self.slide.to = 0.0
        self.roll.jump(0)
        self.full = len(self.lines) * self.LINE
        a, bar = self.area, self.y() + (self.height() - self.PAD - self.H if self.up else self.PAD)
        rest = self.H + 14 + 28 + 14
        over, under = bar + self.H - a.y() - 6, a.y() + a.height() - 6 - bar
        want = min(self.MOST, self.full) + rest
        if not opened:
            self.up = over >= want or over >= under if self.above else not (under >= want or under >= over)
        self.see = min(self.full, self.MOST, (over if self.up else under) - rest)
        self.tall.to = self.see + rest
        h = round(max(self.tall.to, self.tall.v)) + 2 * self.PAD
        self.setGeometry(self.x(), round(bar + self.H + self.PAD - h if self.up else bar - self.PAD), self.width(), h)
        self._mode("answer")
        self.leave, self.dir = 0.0, 1
        self.until = now + 14 + 0.45 * len(text.split())
        self._clicks(True)
        self.repaint()

    def _box(self) -> QRectF:
        w, h = self.wide.v, self.tall.v
        top = self.height() - self.PAD - h if self.up else self.PAD
        return QRectF((self.width() - w) / 2, top, w, h)

    def _spots(self) -> list:
        b = self._box()
        out = [("away", QRectF(b.right() - 36, b.top() + 9, 28, 28), None)]
        return out + [(q[1], QRectF(b.left() + self.TEXT_X + q[2], b.bottom() - 42, q[3], 28), q) for q in self.buttons]

    def _over(self):
        pos = QPointF(self.mapFromGlobal(QCursor.pos()))
        return pos, next((s for s in self._spots() if s[1].contains(pos)), None)

    def mousePressEvent(self, e):
        e.accept()
        if self.mode != "answer" or self.dir < 0 or e.button() != Qt.MouseButton.LeftButton:
            return
        hit = next((s for s in self._spots() if s[1].contains(e.position())), None)
        if hit is None:
            return
        what, _r, q = hit
        if what == "away":
            self.leave = time.perf_counter()
        elif self.ask is not None:
            if what == "copy":
                self.ask.copy()
                q[0] = "Copied"
                q[3] = max(q[3], self.sm.horizontalAdvance("Copied") + 24)
            elif what == "more":
                self.ask.more(" ".join(w.t for w in self.words))
            else:
                self.leave = time.perf_counter()
                self.ask.replace()

    def wheelEvent(self, e):
        if self.mode == "answer":
            self.roll.to = max(0.0, min(self.full - self.see, self.roll.to - e.angleDelta().y() * 0.55))
        e.accept()

    def _answering(self, now: float, dt: float):
        pos, hit = self._over()
        if self._box().contains(pos):
            self.until = max(self.until, now + 5)
        for q in self.buttons:
            q[4] += ((1.0 if hit and hit[2] is q else 0.0) - q[4]) * (1 - math.exp(-dt * 16))
        shape = Qt.CursorShape.PointingHandCursor if hit else Qt.CursorShape.ArrowCursor
        if self.cursor().shape() != shape:
            self.setCursor(shape)
        if not self.leave and (now > self.until or ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000):
            self.leave = now
        busy = now - self.since < 1.2 + 0.03 * len(self.lines) or hit or self.leave or not self.roll.still()
        if self._tmr.interval() != (16 if busy else 33):
            self._tmr.start(16 if busy else 33)

    def _set(self, text: str, lit=()):
        now, new = time.perf_counter(), text.split()
        old, out = self.words, []
        same = 0
        while same < min(len(old), len(new)) and old[same].t == new[same]:
            out.append(old[same])
            same += 1
        late = now
        for i in range(same, len(new)):
            was = old[i] if i < len(old) else None
            keep = was is not None and was.t.lower().strip(".,!?;:") == new[i].lower().strip(".,!?;:")
            w = _Word(new[i], self.fm.horizontalAdvance(new[i]), was.born if keep else late)
            if not keep:
                late += 0.045
            out.append(w)
        for i in lit:
            if i < len(out):
                out[i].lit = now
        self.words = out[-60:]
        full = sum(w.w + self.gap for w in self.words)
        room = self.W - self.TEXT_X - 20
        self.wide.to = min(self.W, max(self.MIN_W, self.TEXT_X + full + 20))
        self.slide.to = max(0.0, full - room)

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.1, max(0.001, now - self.last))
        self.last = now
        if self.leave and now >= self.leave:
            self.dir = -1
        self.shown = max(0.0, min(1.0, self.shown + self.dir * dt / (self.IN_S if self.dir > 0 else self.OUT_S)))
        if self.dir < 0 and self.shown <= 0:
            self._tmr.stop()
            self.mode, self.ask = "off", None
            self.hide()
            self._clicks(False)
            self._small()
            return
        raw = self._loud()
        self.lv += (raw - self.lv) * (1 - math.exp(-dt * (22 if raw > self.lv else 7)))
        if self.mode == "answer":
            self._answering(now, dt)
        elif self._tmr.interval() != 16:
            self._tmr.start(16)
        if self.mode == "note":
            self.wide.to = self.TEXT_X + self.fm.horizontalAdvance(self.note) + 24
        elif self.hint and not self.words:
            self.wide.to = max(self.MIN_W, self.TEXT_X + self.fm.horizontalAdvance(self.hint) + 24)
        for s in (self.wide, self.slide, self.tall, self.roll):
            s.step(dt)
        if self.stay and self.tall.still():
            self._small()
        self.update()

    def _loud(self) -> float:
        return min(1.0, mk._level("RECORDING") * 1.6) if self.mode == "listen" else 0.0

    def _light(self) -> str:
        return "fast" if self.mode == "think" else "slow" if self.mode in ("listen", "write") else ""

    def _c(self, name: str) -> QColor:
        h = getattr(mk, name)
        return QColor(mk._grey_of(h) if mk.INCOG[0] else h)

    def _pix(self, w: _Word) -> QPixmap:
        if w.pix is None:
            r = self.devicePixelRatioF()
            pm = QPixmap(max(1, int((w.w + 4) * r)), int((self.fm.height() + 4) * r))
            pm.setDevicePixelRatio(r)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            p.setFont(self.font_)
            p.setPen(self._c("W_TEXT"))
            p.drawText(QPointF(1, 1 + self.fm.ascent()), w.t)
            p.end()
            w.pix = pm
        return w.pix

    def _orb(self, p: QPainter, c: QPointF, now: float):
        live, warm = self._c("W_LIVE"), self._c("W_ACC_HI")
        busy = self.mode == "think"
        turn = now * (5.2 if busy else 1.5)
        r = 7.6 + 4.0 * self.lv + (0.7 * math.sin(now * 7) if busy else 0.35 * math.sin(now * 2.2))
        off = 1.9 + 2.6 * self.lv + (1.4 if busy else 0)
        p.setPen(Qt.PenStyle.NoPen)
        for i, col in enumerate((live, warm, live)):
            a = turn + i * 2.094
            o = QPointF(c.x() + math.cos(a) * off, c.y() + math.sin(a * (1 if i else 1.0)) * off * 0.85)
            g = QRadialGradient(o, r)
            inner, outer = QColor(col), QColor(col)
            inner.setAlpha(225 if i == 1 else 185)
            outer.setAlpha(0)
            g.setColorAt(0.0, inner)
            g.setColorAt(0.45, inner)
            g.setColorAt(1.0, outer)
            p.setBrush(g)
            p.drawEllipse(o, r, r)
        core = QColor(255, 255, 255, int(120 + 90 * self.lv))
        p.setBrush(core)
        p.drawEllipse(c, 1.7 + 1.3 * self.lv, 1.7 + 1.3 * self.lv)

    def paintEvent(self, _ev):
        k = _ease(self.shown)
        if k <= 0:
            return
        now = time.perf_counter()
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setOpacity(k)
        w, h = self.wide.v, self.tall.v
        mid = self._box().top() + self.H / 2
        cx, cy = self.width() / 2, mid + (1 - k) * 7
        s = 0.94 + 0.06 * k
        p.translate(cx, cy)
        p.scale(s, s)
        box = QRectF(-w / 2, -self.H / 2, w, h)
        rad = 14.0
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(6, 0, -1):
            p.setPen(QPen(QColor(0, 0, 0, 17 * (7 - i) // 6), i * 2.4))
            p.drawRoundedRect(box.translated(0, 2), rad, rad)
        p.setPen(QPen(self._c("W_LINE"), 1.0))
        p.setBrush(self._c("W_SURF"))
        p.drawRoundedRect(box, rad, rad)

        light = self._light()
        if light:
            fast = light == "fast"
            g = QConicalGradient(box.center(), -(now * (300 if fast else 95)) % 360)
            live, none = self._c("W_LIVE"), self._c("W_LIVE")
            live.setAlpha(255 if fast else int(130 + 125 * self.lv))
            none.setAlpha(0)
            g.setColorAt(0.0, live)
            g.setColorAt(0.20, none)
            g.setColorAt(0.80, none)
            g.setColorAt(1.0, live)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(g, 1.5))
            p.drawRoundedRect(box, rad, rad)

        self._orb(p, QPointF(box.left() + 27, 0), now)

        if self.mode == "answer":
            self._opened(p, box, now, k)
        left, right = box.left() + self.TEXT_X, box.right() - (42 if self.mode == "answer" else 16)
        clip = QPainterPath()
        clip.addRect(QRectF(left - 2, box.top(), right - left + 4, self.H))
        p.setClipPath(clip, Qt.ClipOperation.IntersectClip)
        y = -self.fm.height() / 2 - 1
        if self.mode == "note" or not self.words:
            text = self.note if self.mode == "note" else self.hint if self.hint else "Listening" if self.mode == "listen" else "One moment"
            p.setFont(self.font_)
            p.setPen(self._c("W_DIM"))
            p.drawText(QPointF(left, y + 1 + self.fm.ascent()), text)
        else:
            self._words(p, left, right, y, now, k)
        p.end()

    def _opened(self, p, box, now, k):
        t = now - self.since
        text, dim, live = self._c("W_TEXT"), self._c("W_DIM"), self._c("W_LIVE")
        x, top = box.left() + self.TEXT_X, box.top() + self.H - 2
        see = min(self.see, box.bottom() - 48 - top)
        p.save()
        p.setClipRect(QRectF(x - 2, top, box.right() - x - 8, max(0.0, see + 2)))
        p.setFont(self.font_)
        p.setPen(text)
        for i in range(int(self.roll.v // self.LINE), len(self.lines)):
            y = top + i * self.LINE - self.roll.v
            if y > top + see:
                break
            a = _ease((t - 0.10 - 0.035 * min(i, 14)) / 0.30)
            if a > 0:
                p.setOpacity(k * a)
                p.drawText(QPointF(x, y + self.fm.ascent() + (1 - a) * 6), self.lines[i])
        p.setOpacity(k)
        more = self.full - self.see
        if more > 1:
            for at, much in ((top, self.roll.v), (top + see - 20, more - self.roll.v)):
                fade = QLinearGradient(0, at, 0, at + 22)
                solid, clear = self._c("W_SURF"), self._c("W_SURF")
                solid.setAlpha(int(255 * max(0.0, min(1.0, much / 20))))
                clear.setAlpha(0)
                fade.setColorAt(0, solid if at == top else clear)
                fade.setColorAt(1, clear if at == top else solid)
                p.fillRect(QRectF(x - 2, at, box.right() - x - 14, 22), fade)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._c("W_HOVER"))
            long = max(24.0, see * self.see / self.full)
            p.drawRoundedRect(QRectF(box.right() - 13, top + (see - long) * self.roll.v / more, 4, long), 2, 2)
        p.restore()
        a = _ease((t - 0.22) / 0.30)
        if a <= 0:
            return
        p.save()
        p.setOpacity(k * a)
        p.setFont(self.small)
        for name, _what, bx, w, lit in self.buttons:
            r = QRectF(x + bx, box.bottom() - 42, w, 28)
            p.setPen(QPen(_mix(self._c("W_LINE"), live, 0.55 * lit), 1.0))
            p.setBrush(_mix(self._c("W_BG"), self._c("W_HOVER"), lit))
            p.drawRoundedRect(r, 8, 8)
            p.setPen(text)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, name)
        c = QPointF(box.right() - 22, box.top() + self.H / 2)
        p.setPen(QPen(dim, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for s in (1, -1):
            p.drawLine(QPointF(c.x() - 4, c.y() - 4 * s), QPointF(c.x() + 4, c.y() + 4 * s))
        p.restore()

    def _words(self, p, left, right, y, now, k):
        x = left - self.slide.v
        dim = 0.55 if self.mode == "listen" else 0.55 + 0.45 * _ease((now - self.since) / 0.3) if self.mode == "write" else 0.55
        sweep = None
        if self.mode == "think":
            sweep = left - 90 + ((now - self.since) * 420) % (right - left + 180)
        live = self._c("W_LIVE")
        for w in self.words:
            if x > right:
                break
            if x + w.w > left - 4:
                a = _ease((now - w.born) / 0.28)
                see = a * dim
                if sweep is not None:
                    see = min(1.0, see + 0.45 * max(0.0, 1 - abs(x + w.w / 2 - sweep) / 75))
                lit = max(0.0, 1 - (now - w.lit) / 0.9) if w.lit else 0.0
                if lit > 0:
                    g = QColor(live)
                    g.setAlpha(int(70 * lit))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(g)
                    p.drawRoundedRect(QRectF(x - 3, y + 1, w.w + 6, self.fm.height() + 2), 5, 5)
                edge = max(0.0, min(1.0, (x + w.w - left + 4) / 40)) if self.slide.v > 1 else 1.0
                p.setOpacity(k * see * edge)
                p.drawPixmap(QPointF(x - 1, y + (1 - a) * 5), self._pix(w))
                p.setOpacity(k)
            x += w.w + self.gap
        if self.slide.v > 1:
            fade = QLinearGradient(left - 2, 0, left + 34, 0)
            solid, clear = self._c("W_SURF"), self._c("W_SURF")
            clear.setAlpha(0)
            fade.setColorAt(0, solid)
            fade.setColorAt(1, clear)
            p.fillRect(QRectF(left - 2, y - 4, 36, self.fm.height() + 10), fade)
