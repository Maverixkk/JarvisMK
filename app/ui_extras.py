import datetime
import math
import time

from PyQt6.QtCore import QEasingCurve, QParallelAnimationGroup, QPoint, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, QVariantAnimation, \
    pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                             QSizePolicy, QVBoxLayout, QWidget)

BG, SURF, SURF2, LINE = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
TEXT, DIM, FAINT = "#e9e7e2", "#a3a098", "#6f6d67"
ACC, RED, LIVE = "#6a98d6", "#e0675c", "#3b8cff"
CODE = "#5fb98a"
WARN = "#d9b44a"
FONT = "Segoe UI"
ICONS = "Segoe MDL2 Assets"
HOVER, EDGE, MID, LIT = "#34342f", "#3a3a36", "#c9c6bf", "#8fbcff"
ON_LIVE, LIVE_HI = "#ffffff", "#5aa0ff"
try:
    import theme as _theme
    if not _theme.is_new():
        _C = _theme.CLASSIC
        BG, SURF, SURF2, LINE = _C["bg"], _C["surf"], _C["surf2"], _C["line"]
        TEXT, DIM, FAINT = _C["text"], _C["dim"], _C["faint"]
        ACC, RED, LIVE = _C["acc"], _C["red"], _C["live"]
        HOVER, EDGE, MID, LIT = _C["hover"], _C["edge"], _C["mid"], _C["acc_hi"]
        ON_LIVE, LIVE_HI = _C["on_acc"], _C["acc_hi"]
except Exception as _e:
    print(f"[UI] extras colours: {_e}")


def fade_in(w: QWidget, ms: int = 260):
    eff = QGraphicsOpacityEffect(w)
    eff.setOpacity(0.0)
    w.setGraphicsEffect(eff)
    a = QPropertyAnimation(eff, b"opacity", w)
    a.setDuration(ms)
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(QEasingCurve.Type.OutCubic)
    a.finished.connect(lambda: w.graphicsEffect() is eff and w.setGraphicsEffect(None))
    a.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)


def _lbl(text, color, pt, weight=QFont.Weight.Normal, wrap=True):
    l = QLabel(text)
    l.setFont(QFont(FONT, pt, weight))
    l.setStyleSheet(f"color: {color}; background: transparent; border: none;")
    l.setWordWrap(wrap)
    return l


def _shape(k: int, th: float):
    c, s = math.cos(th), math.sin(th)
    if k == 0:
        return c, s
    if k == 1:
        r = 0.42 + 0.58 * abs(math.cos(1.5 * th))
        return r * c, r * s
    if k == 2:
        d = 1 + s * s
        return 1.15 * c / d, 1.6 * s * c / d
    if k == 3:
        seg = 2 * math.pi / 3
        a = (th + math.pi / 2) % seg - seg / 2
        r = 0.62 / max(0.5, math.cos(a))
        return r * c, r * s
    seg = math.pi / 2
    a = (th + math.pi / 4) % seg - seg / 2
    r = 0.74 / max(0.72, math.cos(a))
    return r * c, r * s


class _Dots(QWidget):
    N = 8
    M = 10
    ORDER = [0, 1, 0, 2, 0, 3, 0, 4]
    HOLD, MORPH = 1.3, 1.5

    def __init__(self):
        super().__init__()
        self.setFixedSize(30, 30)
        self.t0 = time.time()
        self.sph = []
        for i in range(self.M):
            k = i + 0.5
            phi = math.acos(1 - 2 * k / self.M)
            th = math.pi * (1 + 5 ** 0.5) * k
            self.sph.append((math.cos(th) * math.sin(phi), math.sin(th) * math.sin(phi), math.cos(phi)))

    @staticmethod
    def _rgb():
        import sys as _sys
        m = _sys.modules.get("ui_mk")
        try:
            return m._orb_rgb("THINKING") if m else (47, 140, 255)
        except Exception:
            return (47, 140, 255)

    def paintEvent(self, ev):
        from PyQt6.QtGui import QBrush, QRadialGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = time.time() - self.t0
        r_, g_, b_ = self._rgb()
        cx, cy = self.width() / 2, self.height() / 2
        R = 9.0 * (1 + 0.05 * math.sin(t * 1.7))
        step = self.HOLD + self.MORPH
        n = int(t // step)
        into = t - n * step
        a_k = self.ORDER[n % len(self.ORDER)]
        b_k = self.ORDER[(n + 1) % len(self.ORDER)]
        m = 0.0 if into < self.HOLD else (into - self.HOLD) / self.MORPH
        m = m * m * m * (m * (6 * m - 15) + 10)
        spin = t * 2.1
        head = (t * 1.25) % 1.0
        rot_c, rot_s = math.cos(spin * 0.35), math.sin(spin * 0.35)
        ct, st_ = math.cos(0.35), math.sin(0.35)
        white = QColor(235, 246, 255)
        rimc = QColor(r_, g_, b_)
        for i in range(self.N):
            th = 2 * math.pi * i / self.N
            ax, ay = _shape(a_k, th)
            bx, by = _shape(b_k, th)
            x, y = ax + (bx - ax) * m, ay + (by - ay) * m
            x, y = x * rot_c - y * rot_s, x * rot_s + y * rot_c
            frac = ((i / self.N) - head) % 1.0
            fade = (1 - frac) ** 1.6
            ox, oy = cx + R * x, cy + R * y
            ro = 1.9 + 0.9 * fade
            yaw = t * 3.2 + i * 0.9
            ca, sa = math.cos(yaw), math.sin(yaw)
            pts = []
            for sx, sy, sz in self.sph:
                px_, py_ = sx * ca - sy * sa, sx * sa + sy * ca
                y2, z2 = py_ * ct - sz * st_, py_ * st_ + sz * ct
                pts.append(((y2 + 1) / 2, ox + px_ * ro, oy - z2 * ro, abs(y2)))
            pts.sort()
            for depth, px, py, edge in pts:
                c = QColor(rimc if edge < 0.45 else white)
                c.setAlphaF(max(0.0, min(1.0, (0.4 + 0.6 * depth) * (0.45 + 0.55 * fade))))
                pen = QPen(c, 0.55 + 0.45 * depth)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawPoint(QPointF(px, py))
        p.end()


class ThinkingRow(QWidget):

    def __init__(self):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(20, 4, 20, 2)
        h.setSpacing(8)
        self.dots = _Dots()
        self.text = _lbl("Thinking", DIM, 9, wrap=False)
        self.text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        h.addWidget(self.dots, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.text, 1, Qt.AlignmentFlag.AlignVCenter)
        self.setFixedHeight(30)
        self._t = QTimer(self)
        self._t.setInterval(16)
        self._t.timeout.connect(self._tick)
        self._words = "Thinking"
        self._since = 0.0
        self.hide()

    def _tick(self):
        self.dots.update()
        k = (time.time() * 0.7) % 1.6
        w = self._words
        n = max(1, len(w))
        at = int(k / 1.6 * (n + 8)) - 4
        parts = []
        for i, ch in enumerate(w):
            d = abs(i - at)
            col = TEXT if d <= 1 else (MID if d <= 3 else DIM)
            parts.append(f"<span style='color:{col}'>{ch.replace('&', '&amp;').replace('<', '&lt;')}</span>")
        secs = time.time() - self._since
        tail = f"<span style='color:{FAINT}'>&nbsp;&nbsp;{int(secs)}s</span>" if secs >= 5 else ""
        self.text.setText("".join(parts) + tail)

    def say(self, words: str | None):
        if words is None:
            self.stop()
            return
        w = (words or "Thinking").strip().rstrip(".")
        self._words = w[:90]
        if not self.isVisible():
            self.start()

    H = 30

    def _cancel_anim(self):
        a = getattr(self, "_anim", None)
        if a is not None:
            self._anim = None
            a.stop()
        self._leaving = False
        self.setGraphicsEffect(None)
        self.setFixedHeight(self.H)

    def start(self):
        leaving = getattr(self, "_anim", None) is not None and getattr(self, "_leaving", False)
        self._cancel_anim()
        if not self.isVisible() or leaving:
            self._since = time.time()
        if not self.isVisible():
            self.show()
            fade_in(self, 220)
        self._t.start()

    def stop(self):
        self._cancel_anim()
        self._t.stop()
        self._words = "Thinking"
        self.hide()

    def fade_out(self, ms: int = 240):
        if not self.isVisible() or getattr(self, "_leaving", False) and getattr(self, "_anim", None):
            return
        self._cancel_anim()
        eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(eff)
        self.setMinimumHeight(0)
        g = QParallelAnimationGroup(self)
        for prop, target, a0, a1 in ((b"opacity", eff, 1.0, 0.0), (b"maximumHeight", self, self.H, 0)):
            a = QPropertyAnimation(target, prop, g)
            a.setDuration(ms)
            a.setStartValue(a0)
            a.setEndValue(a1)
            a.setEasingCurve(QEasingCurve.Type.InOutCubic)
            g.addAnimation(a)
        self._leaving = True

        def done():
            if self._anim is g:
                self._anim = None
                self._leaving = False
                self.stop()
        g.finished.connect(done)
        self._anim = g
        g.start()


def draw_symbol(p, button, name, color):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(button.width()/2, button.height()/2)
    p.setBrush(Qt.BrushStyle.NoBrush)
    pen = QPen(QColor(color), 1.8 if name == "send" else 1.55)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    path = QPainterPath()
    def line(x, y, *points):
        path.moveTo(x, y)
        for i in range(0, len(points), 2):
            path.lineTo(points[i], points[i+1])
    if name == "eye":
        path.moveTo(-8.5, 0)
        path.cubicTo(-4, -7.6, 4, -7.6, 8.5, 0)
        path.cubicTo(4, 7.6, -4, 7.6, -8.5, 0)
        path.closeSubpath()
        path.addEllipse(QPointF(), 2.4, 2.4)
    elif name == "private":
        line(-7,-7,7,7)
        path.moveTo(-2,-5.4)
        path.cubicTo(2,-6.6,6,-4.3,8.5,0)
        path.quadTo(8,1,6.5,2.5)
        path.moveTo(-5.5,-3.4)
        path.quadTo(-7,-2.4,-8.5,0)
        path.cubicTo(-5,5.7,-1,6.5,3.4,5)
    elif name == "code":
        line(-5,-4,-9,0,-5,4)
        line(5,-4,9,0,5,4)
        line(1.8,-6,-1.8,6)
    elif name == "mic":
        path.addRoundedRect(QRectF(-3,-8,6,10),3,3)
        path.moveTo(-6,-1)
        path.cubicTo(-6,7,6,7,6,-1)
        line(0,5,0,8)
    elif name == "think":
        path.moveTo(-2.7,4)
        path.cubicTo(-2.7,1,-6,1,-6,-2.2)
        path.cubicTo(-6,-10,6,-10,6,-2.2)
        path.cubicTo(6,1,2.7,1,2.7,4)
        path.closeSubpath()
        line(-2,7,2,7)
    elif name in ("up","down"):
        s = 1 if name == "up" else -1
        line(-5.5,2.5*s,0,-3*s,5.5,2.5*s)
    elif name == "send":
        line(-5,-1,0,-6,5,-1)
        line(0,-5.5,0,6)
    elif name == "plus":
        line(-6,0,6,0)
        line(0,-6,0,6)
    p.drawPath(path)
    p.restore()


class _IconBtn(QPushButton):
    def __init__(self, tip: str, w=36, h=36, checkable=False):
        super().__init__("")
        self.setToolTip(tip)
        self.setFixedSize(w, h)
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 8px; }}"
                           f"QPushButton:hover {{ background: {SURF}; }}")
        self._hover = False

    def enterEvent(self, ev):
        self._hover = True
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self._hover = False
        self.update()
        super().leaveEvent(ev)


class BrainButton(_IconBtn):

    def __init__(self):
        super().__init__("Deep think", checkable=True)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        if on:
            fill = QColor(LIVE)
            fill.setAlphaF(0.24 if self._hover else 0.17)
            p.setBrush(fill)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 8, 8)
        elif self._hover:
            p.setBrush(QColor(SURF))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 8, 8)
        col = QColor(LIT if on else (TEXT if self._hover else DIM))
        draw_symbol(p, self, "think", col)
        p.end()


class ToolsButton(_IconBtn):

    def __init__(self):
        super().__init__("Tools")
        self.lit = False

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._hover or self.lit:
            p.setBrush(QColor(SURF2 if self.lit else SURF))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 8, 8)
        draw_symbol(p, self, "down" if self.lit else "up", TEXT if self._hover or self.lit else DIM)
        p.end()


class CodeButton(_IconBtn):

    def __init__(self):
        super().__init__("Code mode", 32, 28, checkable=True)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        if on or self._hover:
            p.setBrush(QColor(SURF2 if on else SURF))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 6, 6)
        draw_symbol(p, self, "code", TEXT if on or self._hover else DIM)
        p.end()


class _Tile(QPushButton):
    def __init__(self, key, label, glyph, tip, on):
        super().__init__("")
        self.key, self.label, self.glyph, self.on = key, label, glyph, on
        self.setToolTip(tip)
        self.setFixedSize(82, 58)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")
        self._hover = False

    def enterEvent(self, ev):
        self._hover = True
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self._hover = False
        self.update()
        super().leaveEvent(ev)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        if self.on:
            c = QColor(LIVE)
            c.setAlphaF(0.16)
            p.setBrush(c)
            p.setPen(QPen(QColor(LIVE), 1.2))
            p.drawRoundedRect(r, 6, 6)
        elif self._hover:
            p.setBrush(QColor(HOVER))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, 6, 6)
        p.setPen(QColor(LIT if self.on else TEXT))
        p.setFont(QFont(ICONS, 13))
        p.drawText(QRectF(0, 6, self.width(), 24), Qt.AlignmentFlag.AlignCenter, self.glyph)
        p.setPen(QColor(TEXT if (self.on or self._hover) else DIM))
        p.setFont(QFont(FONT, 8))
        p.drawText(QRectF(3, 33, self.width() - 6, 20),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, self.label)
        p.end()


def _eat_opener_click(popup, ev):
    btn = getattr(popup, "_opener", None)
    try:
        gp = ev.globalPosition().toPoint()
        if btn is not None and not popup.rect().contains(popup.mapFromGlobal(gp)) and \
                btn.rect().contains(btn.mapFromGlobal(gp)):
            popup.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, True)
            if not isinstance(btn, ToolsButton):
                btn._popup_closed_at = time.monotonic()
    except RuntimeError:
        pass


def opener_just_closed(btn) -> bool:
    return time.monotonic() - getattr(btn, "_popup_closed_at", 0.0) < 0.4


class ToolsPopup(QFrame):
    picked = pyqtSignal(str)

    def __init__(self, menu, selected: str | None, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        box = QFrame(self)
        box.setObjectName("tp")
        box.setStyleSheet(f"QFrame#tp {{ background: {SURF2}; border: 1px solid {EDGE}; border-radius: 10px; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        v = QVBoxLayout(box)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(0)
        g = QGridLayout()
        g.setSpacing(0)
        for i, (k, l, gl, tip) in enumerate(menu):
            t = _Tile(k, l, gl, tip, k == selected)
            t.clicked.connect(lambda _=False, k=k: self._pick(k))
            g.addWidget(t, i // 4, i % 4)
        v.addLayout(g)
        self.closed = None

    def _pick(self, key):
        self.picked.emit(key)
        self.close()

    def closeEvent(self, ev):
        if self.closed:
            try:
                self.closed()
            except Exception:
                pass
        super().closeEvent(ev)

    def mousePressEvent(self, ev):
        _eat_opener_click(self, ev)
        super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev):
        self.mousePressEvent(ev)

    def show_over(self, btn: QWidget):
        self._opener = btn
        self.adjustSize()
        g = btn.mapToGlobal(btn.rect().topRight())
        self.move(max(0, g.x() - self.width() + 6), max(0, g.y() - self.height() - 6))
        self.show()


class WheelColumn(QWidget):
    changed = pyqtSignal(int)
    ROW = 34

    def __init__(self, items: list[str], index: int = 0, width: int = 80, align=Qt.AlignmentFlag.AlignCenter):
        super().__init__()
        self.items = items
        self.pos = float(index)
        self.target = float(index)
        self.setFixedSize(width, self.ROW * 5)
        self.align = align
        self._drag = None
        self._anim = QTimer(self)
        self._anim.setInterval(16)
        self._anim.timeout.connect(self._step)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def index(self) -> int:
        return int(round(self.target))

    def set_index(self, i: int):
        i = max(0, min(len(self.items) - 1, int(i)))
        self.target = float(i)
        self._anim.start()

    def _step(self):
        d = self.target - self.pos
        if abs(d) < 0.01:
            self.pos = self.target
            self._anim.stop()
            self.changed.emit(self.index())
        else:
            self.pos += d * 0.28
        self.update()

    def wheelEvent(self, ev):
        steps = -ev.angleDelta().y() / 120
        self.set_index(round(self.target + (1 if steps > 0 else -1) * max(1, round(abs(steps)))))

    def mousePressEvent(self, ev):
        self._drag = (ev.position().y(), self.pos, ev.position().y())
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, ev):
        if self._drag:
            y0, p0, _ = self._drag
            self.pos = max(-0.4, min(len(self.items) - 0.6, p0 - (ev.position().y() - y0) / self.ROW))
            self.target = self.pos
            self.update()

    def mouseReleaseEvent(self, ev):
        if self._drag:
            y0, _p0, _ = self._drag
            self._drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            if abs(ev.position().y() - y0) < 4:
                off = (ev.position().y() - self.height() / 2) / self.ROW
                self.set_index(round(self.pos + off))
            else:
                self.set_index(round(self.pos))

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        mid = self.height() / 2
        first = int(math.floor(self.pos)) - 3
        for i in range(first, first + 8):
            if i < 0 or i >= len(self.items):
                continue
            off = i - self.pos
            y = mid + off * self.ROW
            if y < -self.ROW or y > self.height() + self.ROW:
                continue
            k = min(1.0, abs(off) / 2.6)
            c = QColor(TEXT)
            c.setAlphaF(max(0.12, 1 - k * 0.9))
            p.setPen(c)
            f = QFont(FONT, 13 if abs(off) < 0.5 else 12)
            p.setFont(f)
            squash = math.cos(min(1.2, abs(off) * 0.42))
            p.save()
            p.translate(0, y)
            p.scale(1.0, squash)
            p.drawText(QRectF(6, -self.ROW / 2, self.width() - 12, self.ROW), self.align | Qt.AlignmentFlag.AlignVCenter,
                       self.items[i])
            p.restore()
        p.end()


class SchedulePicker(QFrame):
    chosen = pyqtSignal(object)

    def __init__(self, parent=None, start: datetime.datetime | None = None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        now = datetime.datetime.now()
        start = start or (now + datetime.timedelta(minutes=60))
        start = start.replace(minute=(start.minute // 5) * 5, second=0, microsecond=0)
        self.today = now.date()
        days = []
        for d in range(0, 90):
            day = self.today + datetime.timedelta(days=d)
            days.append("Today" if d == 0 else "Tomorrow" if d == 1 else day.strftime("%a %b ") + str(day.day))
        box = QFrame(self)
        box.setObjectName("sp")
        box.setStyleSheet(f"QFrame#sp {{ background: {SURF2}; border: 1px solid {EDGE}; border-radius: 12px; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        v = QVBoxLayout(box)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)
        v.addWidget(_lbl("Schedule", TEXT, 11, QFont.Weight.DemiBold, wrap=False))
        v.addWidget(_lbl("What you type or say next will be done at this time.", DIM, 9))
        wheels = QWidget()
        wl = QHBoxLayout(wheels)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(0)
        self.day = WheelColumn(days, (start.date() - self.today).days, 140, Qt.AlignmentFlag.AlignRight)
        h12 = start.hour % 12 or 12
        self.hour = WheelColumn([str(h) for h in range(1, 13)], h12 - 1, 52)
        self.minute = WheelColumn([f"{m:02d}" for m in range(60)], start.minute, 52)
        self.ampm = WheelColumn(["AM", "PM"], 1 if start.hour >= 12 else 0, 56)
        for w in (self.day, self.hour, self.minute, self.ampm):
            wl.addWidget(w)
            w.changed.connect(lambda _i: self._check())
        holder = _Band()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(wheels)
        v.addWidget(holder)
        self.note = _lbl("", WARN, 8)
        v.addWidget(self.note)
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("Cancel")
        setb = QPushButton("Set time")
        for b, prim in ((cancel, False), (setb, True)):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(30)
            b.setStyleSheet(f"QPushButton {{ background: {LIVE if prim else 'transparent'}; color: {ON_LIVE if prim else DIM}; "
                            f"border: {'none' if prim else '1px solid ' + LINE}; border-radius: 7px; padding: 0 14px; "
                            f"font: 9pt '{FONT}'; }}"
                            f"QPushButton:hover {{ background: {LIVE_HI if prim else SURF}; color: {ON_LIVE if prim else TEXT}; }}")
            row.addWidget(b)
        cancel.clicked.connect(self.close)
        setb.clicked.connect(self._set)
        v.addLayout(row)

    def when(self) -> datetime.datetime:
        day = self.today + datetime.timedelta(days=self.day.index())
        h = int(self.hour.items[self.hour.index()]) % 12 + (12 if self.ampm.index() == 1 else 0)
        return datetime.datetime.combine(day, datetime.time(h, self.minute.index()))

    def _check(self):
        past = self.when() <= datetime.datetime.now()
        self.note.setText("That time has already passed." if past else "")
        return not past

    def _set(self):
        if not self._check():
            return
        self.chosen.emit(self.when())
        self.close()

    def mousePressEvent(self, ev):
        _eat_opener_click(self, ev)
        super().mousePressEvent(ev)

    def show_over(self, btn: QWidget):
        self._opener = btn
        self.adjustSize()
        g = btn.mapToGlobal(btn.rect().topRight())
        self.move(max(0, g.x() - self.width() + 6), max(0, g.y() - self.height() - 6))
        self.show()


class _Band(QWidget):

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = WheelColumn.ROW
        p.setBrush(QColor(HOVER))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(0, self.height() / 2 - h / 2, self.width(), h), 7, 7)
        p.end()


def when_text(when: datetime.datetime) -> str:
    today = datetime.date.today()
    d = when.date()
    day = "Today" if d == today else "Tomorrow" if d == today + datetime.timedelta(days=1) else \
        when.strftime("%a %b ") + str(when.day)
    return f"{day}, {when.strftime('%I:%M %p').lstrip('0')}"


class QuestionCard(QFrame):
    answered = pyqtSignal(int, str)

    def __init__(self):
        super().__init__()
        self.setObjectName("qc")
        self.setStyleSheet(f"QFrame#qc {{ background: {SURF}; border: 1px solid {LINE}; border-radius: 10px; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        self.q = _lbl("", TEXT, 10)
        self.q.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.q)
        self.opts = QVBoxLayout()
        self.opts.setSpacing(4)
        v.addLayout(self.opts)
        v.addWidget(_lbl("Or type or say your own answer.", FAINT, 8))
        self.qid = 0
        self._texts: list[str] = []
        self.hide()

    def ask(self, qid: int, question: str, options: list):
        self.qid = qid
        self.q.setText(question)
        while self.opts.count():
            w = self.opts.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._texts = [str(o) for o in options or []]
        for i, o in enumerate(self._texts):
            b = QPushButton(f"{i + 1}   {o}".replace("&", "&&"))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ text-align: left; background: {SURF2 if i == 0 else 'transparent'}; "
                            f"color: {TEXT}; border: 1px solid {LINE}; border-radius: 7px; padding: 7px 10px; "
                            f"font: 9.5pt '{FONT}'; }}"
                            f"QPushButton:hover {{ background: {HOVER}; border-color: {FAINT}; }}")
            b.clicked.connect(lambda _=False, o=o: self.answered.emit(self.qid, o))
            self.opts.addWidget(b)
        self.show()

    def option(self, n: int) -> str | None:
        return self._texts[n - 1] if 1 <= n <= len(self._texts) else None


class CautionBar(QWidget):

    def __init__(self):
        super().__init__()
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(68, 4, 20, 0)
        self.v.setSpacing(0)
        self.l = _lbl("", "#bfa35e", 8, wrap=False)
        self.v.addWidget(self.l)
        self.hide()

    def set_lines(self, lines: list):
        self.l.setText("  ·  ".join(lines or []))
        self.setVisible(bool(lines))


class ModeChip(QFrame):
    removed = pyqtSignal()

    def __init__(self, glyph: str, text: str, color: str = LIVE):
        super().__init__()
        self.setObjectName("mc")
        c = QColor(color)
        self.setStyleSheet(f"QFrame#mc {{ background: rgba({c.red()},{c.green()},{c.blue()},38); "
                           f"border: 1px solid rgba({c.red()},{c.green()},{c.blue()},120); border-radius: 13px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 3, 4, 3)
        h.setSpacing(6)
        if glyph:
            ic = QLabel(glyph)
            ic.setFont(QFont(ICONS, 9))
            ic.setStyleSheet(f"color: {color}; background: transparent; border: none;")
            h.addWidget(ic)
        h.addWidget(_lbl(text, TEXT, 9, wrap=False))
        x = QPushButton("✕")
        x.setToolTip("Remove")
        x.setFixedSize(20, 20)
        x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.setStyleSheet(f"QPushButton {{ background: transparent; color: {DIM}; border: none; border-radius: 10px; "
                        f"font: 8pt '{FONT}'; }} QPushButton:hover {{ background: {SURF2}; color: {TEXT}; }}")
        x.clicked.connect(self.removed.emit)
        h.addWidget(x)
        self.setFixedHeight(28)


import html as _h
import os as _os
import re as _re
import subprocess as _sp


def _small_btn(text: str):
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setStyleSheet(f"QPushButton {{ background: transparent; color: {DIM}; border: none; border-radius: 6px; "
                    f"padding: 3px 8px; font: 8pt '{FONT}'; }} QPushButton:hover {{ background: {SURF2}; color: {TEXT}; }}")
    return b


def _show_in_folder(path: str):
    try:
        _sp.Popen(["explorer", "/select,", _os.path.normpath(path)])
    except Exception as e:
        print(f"[UI] show in folder: {e}")


def _open_file(path: str):
    if _os.path.splitext(path)[1].lower() not in (".docx", ".pptx", ".xlsx", ".pdf", ".png", ".jpg", ".html", ".txt",
                                                    ".csv", ".md"):
        return _show_in_folder(path)
    try:
        _os.startfile(path)
    except Exception as e:
        print(f"[UI] open: {e}")


class _Viewer(QWidget):
    _open = []

    def __init__(self, png, title: str):
        super().__init__(None, Qt.WindowType.Window)
        from PyQt6.QtGui import QPixmap
        from PyQt6.QtWidgets import QScrollArea
        self.setWindowTitle(title or "Jarvis")
        self.setStyleSheet(f"background: {BG};")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setStyleSheet(f"QScrollArea {{ background: {BG}; border: none; }}")
        l = QLabel()
        if isinstance(png, (bytes, bytearray)):
            pm = QPixmap()
            pm.loadFromData(bytes(png))
            if pm.width() > 1370 or pm.height() > 870:
                pm = pm.scaled(1370, 870, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        else:
            pm = QPixmap(png)
        l.setPixmap(pm)
        l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sc.setWidget(l)
        sc.setWidgetResizable(True)
        v.addWidget(sc)
        self.resize(min(1400, pm.width() + 30), min(900, pm.height() + 30))
        _Viewer._open.append(self)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close()

    def closeEvent(self, e):
        if self in _Viewer._open:
            _Viewer._open.remove(self)
        super().closeEvent(e)


class _Pic(QLabel):

    def __init__(self, png: str, max_w: int = 560):
        super().__init__()
        from PyQt6.QtGui import QPixmap
        pm = QPixmap(png)
        if pm.width() > max_w:
            pm = pm.scaledToWidth(max_w, Qt.TransformationMode.SmoothTransformation)
        if pm.height() > 420:
            pm = pm.copy(0, 0, pm.width(), 420)
        self._pm = pm
        self.setFixedSize(pm.size())
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Open full size")
        self.clicked = None

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), 8, 8)
        p.setClipPath(path)
        p.drawPixmap(0, 0, self._pm)
        p.setClipping(False)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 8, 8)
        p.end()

    def mousePressEvent(self, e):
        if self.clicked:
            self.clicked()


class PictureCard(QWidget):

    def __init__(self, title: str, png: str, html_path: str = ""):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 6)
        v.setSpacing(4)
        pic = _Pic(png)
        pic.clicked = lambda: _Viewer(png, title).show()
        v.addWidget(pic, 0, Qt.AlignmentFlag.AlignLeft)
        row = QHBoxLayout()
        row.setSpacing(2)
        row.addWidget(_lbl(title, FAINT, 8, wrap=False))
        row.addSpacing(6)
        full = _small_btn("Full size")
        full.clicked.connect(lambda: _Viewer(png, title).show())
        row.addWidget(full)
        if html_path:
            live = _small_btn("Open page")
            live.setToolTip("Open the working page in your browser")
            live.clicked.connect(lambda: _open_file(html_path))
            row.addWidget(live)
        row.addStretch()
        v.addLayout(row)


def _sheet_rows(path: str, max_rows: int = 8, max_cols: int = 6):
    ext = _os.path.splitext(path)[1].lower()
    try:
        if ext == ".csv":
            import csv
            with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
                grid = [r for r, _ in zip(csv.reader(f), range(400))]
            title = ""
        elif ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True)
            ws = wb.active
            title = ws.title if len(wb.sheetnames) > 1 else ""
            grid = [list(r) for r in ws.iter_rows(max_row=400, max_col=60, values_only=True)]
            wb.close()
        else:
            return None
    except Exception as e:
        print(f"[UI] sheet preview: {e}")
        return None
    while grid and all(v in (None, "") for v in grid[-1]):
        grid.pop()
    if not grid:
        return None
    ncol = max((i + 1 for r in grid for i, v in enumerate(r) if v not in (None, "")), default=0)
    if not ncol:
        return None
    cells = {}
    for ri, r in enumerate(grid):
        for ci, v in enumerate(r[:ncol]):
            cells[(ri, ci)] = v

    def col_n(letters):
        n = 0
        for ch in letters.upper():
            n = n * 26 + ord(ch) - 64
        return n - 1

    def value(ri, ci, depth=0):
        v = cells.get((ri, ci))
        if isinstance(v, str) and v.startswith("=") and depth < 20:
            return _formula(v[1:], depth)
        return v

    def rng(a, b, depth):
        import re as _re
        (c1, r1), (c2, r2) = [(_re.match(r"([A-Za-z]+)(\d+)", x).groups()) for x in (a, b)]
        out = []
        for ri in range(min(int(r1), int(r2)) - 1, max(int(r1), int(r2))):
            for ci in range(min(col_n(c1), col_n(c2)), max(col_n(c1), col_n(c2)) + 1):
                x = value(ri, ci, depth + 1)
                if isinstance(x, (int, float)) and not isinstance(x, bool):
                    out.append(x)
        return out

    def _formula(f, depth):
        import ast
        import re as _re
        fns = {"SUM": sum, "AVERAGE": lambda xs: sum(xs) / len(xs) if xs else 0, "MIN": lambda xs: min(xs, default=0),
               "MAX": lambda xs: max(xs, default=0), "COUNT": len}

        def call(m):
            name, args = m.group(1).upper(), m.group(2)
            xs = []
            for part in args.split(","):
                part = part.strip().replace("$", "")
                if ":" in part:
                    xs += rng(*part.split(":"), depth)
                elif part:
                    xs.append(float(_formula(part, depth + 1)))
            return repr(float(fns[name](xs)))
        try:
            s = _re.sub(r"\b(SUM|AVERAGE|MIN|MAX|COUNT)\(([^()]*)\)", call, f, flags=_re.I)

            def ref(m):
                x = value(int(m.group(2)) - 1, col_n(m.group(1)), depth + 1)
                return repr(float(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) else "0.0"
            s = _re.sub(r"\$?\b([A-Za-z]{1,3})\$?(\d+)\b", ref, s)
            node = ast.parse(s, mode="eval")
            ok = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div,
                  ast.USub, ast.UAdd)
            if not all(isinstance(n, ok) for n in ast.walk(node)) or any(
                    isinstance(n, ast.Constant) and not isinstance(n.value, (int, float)) for n in ast.walk(node)):
                return "=" + f
            return eval(compile(node, "<cell>", "eval"), {"__builtins__": {}}, {})
        except Exception:
            return "=" + f

    def show(v):
        if v is None:
            return ""
        if isinstance(v, float):
            return f"{v:,.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v):,}"
        if isinstance(v, int) and not isinstance(v, bool):
            return f"{v:,}" if abs(v) >= 10000 else str(v)
        if hasattr(v, "strftime"):
            return v.strftime("%b %d, %Y") if not getattr(v, "hour", 0) else v.strftime("%b %d, %Y %H:%M")
        return str(v)

    rows = [[show(value(ri, ci)) for ci in range(min(ncol, max_cols))] for ri in range(min(len(grid), max_rows))]
    return title, rows, max(0, len(grid) - max_rows), max(0, ncol - max_cols)


class SheetTable(QFrame):

    def __init__(self, title: str, rows: list, more_rows: int = 0, more_cols: int = 0):
        super().__init__()
        self.setObjectName("st")
        self.setStyleSheet(f"QFrame#st {{ background: {BG}; border: 1px solid {LINE}; border-radius: 6px; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 2)
        v.setSpacing(0)
        g = QGridLayout()
        g.setContentsMargins(10, 4, 10, 4)
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(5)

        def num(t):
            return bool(t) and t.replace(",", "").replace(".", "", 1).lstrip("-").isdigit()
        numcols = {ci for ci in range(len(rows[0]) if rows else 0)
                   if any(num(r[ci]) for r in rows[1:] if ci < len(r))
                   and all(num(r[ci]) or not r[ci] or ri == len(rows) - 1 for ri, r in enumerate(rows[1:], 1)
                           if ci < len(r))}
        for ri, row in enumerate(rows):
            for ci, t in enumerate(row):
                short = t if len(t) <= 22 else t[:21] + "\u2026"
                l = _lbl(_h.escape(short), TEXT if ri == 0 else DIM, 8,
                         QFont.Weight.DemiBold if ri == 0 else QFont.Weight.Normal, wrap=False)
                l.setTextFormat(Qt.TextFormat.PlainText)
                l.setText(short)
                if short != t:
                    l.setToolTip(t)
                if (ri and num(t)) or (ri == 0 and ci in numcols):
                    l.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                g.addWidget(l, ri, ci)
        g.setColumnStretch(len(rows[0]) if rows else 0, 1)
        v.addLayout(g)
        extra = []
        if more_rows:
            extra.append(f"{more_rows} more row{'s' if more_rows != 1 else ''}")
        if more_cols:
            extra.append(f"{more_cols} more column{'s' if more_cols != 1 else ''}")
        if title or extra:
            foot = _lbl(" \u00b7 ".join(([title] if title else []) + extra), FAINT, 8, wrap=False)
            foot.setContentsMargins(10, 2, 10, 4)
            v.addWidget(foot)


_KIND = {".docx": ("\ue8a5", "Word document"), ".pptx": ("\ue786", "PowerPoint"), ".xlsx": ("\ue80a", "Excel sheet"),
         ".csv": ("\ue80a", "Spreadsheet (CSV)"), ".pdf": ("\uea90", "PDF"), ".html": ("\ue774", "Web page")}


class FileCard(QFrame):

    def __init__(self, path: str = "", title: str = "", url: str = "", kind: str = ""):
        super().__init__()
        self.setObjectName("fc")
        self.setStyleSheet(f"QFrame#fc {{ background: {SURF}; border: 1px solid {LINE}; border-radius: 8px; }}")
        self.setMaximumWidth(460)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        h = QHBoxLayout()
        h.setContentsMargins(12, 9, 8, 9)
        h.setSpacing(10)
        outer.addLayout(h)
        ext = _os.path.splitext(path)[1].lower()
        if path and ext in (".xlsx", ".csv"):
            prev = _sheet_rows(path)
            if prev:
                self.setMaximumWidth(560)
                tbl = SheetTable(*prev)
                wrap = QHBoxLayout()
                wrap.setContentsMargins(10, 0, 10, 10)
                wrap.addWidget(tbl)
                outer.addLayout(wrap)
        glyph, what = _KIND.get(ext, ("\ue753" if url else "\ue7c3", kind or ("Google Drive" if url else "File")))
        ic = QLabel(glyph)
        ic.setFont(QFont(ICONS, 14))
        ic.setStyleSheet(f"color: {DIM}; background: transparent; border: none;")
        h.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(1)
        name = title or _os.path.basename(path) or url
        col.addWidget(_lbl(name, TEXT, 9, wrap=False))
        size = ""
        try:
            if path:
                n = _os.path.getsize(path)
                size = f"  ·  {n / 1024:.0f} KB" if n < 1024 * 1024 else f"  ·  {n / 1048576:.1f} MB"
        except Exception:
            pass
        col.addWidget(_lbl(what + size, FAINT, 8, wrap=False))
        h.addLayout(col, 1)
        op = _small_btn("Open")
        if url:
            import webbrowser
            op.clicked.connect(lambda: webbrowser.open(url))
        else:
            op.clicked.connect(lambda: _open_file(path))
        h.addWidget(op)
        if path:
            fo = _small_btn("Show in folder")
            fo.clicked.connect(lambda: _show_in_folder(path))
            h.addWidget(fo)


class ChangesCard(QFrame):
    PLUS, MINUS = "#7fb685", "#d27a70"

    def __init__(self, files: list):
        super().__init__()
        self.setObjectName("cc")
        self.setStyleSheet(f"QFrame#cc {{ background: {SURF}; border: 1px solid {LINE}; border-radius: 8px; }}")
        self.setMaximumWidth(460)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(4)
        v.addWidget(_lbl(f"Changed {len(files)} file{'s' if len(files) != 1 else ''}", TEXT, 9, QFont.Weight.DemiBold,
                         wrap=False))
        ta = tr = 0
        for f in files[:12]:
            path, add, rem = f["path"], int(f.get("added", 0)), int(f.get("removed", 0))
            ta, tr = ta + add, tr + rem
            b = QPushButton()
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(path)
            b.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 6px; "
                            f"text-align: left; padding: 4px 6px; }} QPushButton:hover {{ background: {SURF2}; }}")
            bl = QHBoxLayout(b)
            bl.setContentsMargins(6, 2, 6, 2)
            bl.addWidget(_lbl("&lt;/&gt;&nbsp;&nbsp;" + _h.escape(f.get("name") or _os.path.basename(path)),
                              TEXT if not f.get("new") else self.PLUS, 9, wrap=False), 1)
            bl.addWidget(_lbl(self._nums(add, rem), DIM, 9, wrap=False))
            b.setFixedHeight(28)
            b.clicked.connect(lambda _=False, p=path: _show_in_folder(p))
            v.addWidget(b)
        if len(files) > 12:
            v.addWidget(_lbl(f"and {len(files) - 12} more", FAINT, 8))
        tot = QHBoxLayout()
        tot.setContentsMargins(6, 2, 6, 0)
        tot.addWidget(_lbl("Total", DIM, 9, wrap=False), 1)
        tot.addWidget(_lbl(self._nums(ta, tr), DIM, 9, wrap=False))
        v.addLayout(tot)

    def _nums(self, a, r):
        out = f"<span style='color:{self.PLUS}'>+{a}</span>"
        if r:
            out += f"&nbsp;<span style='color:{self.MINUS}'>−{r}</span>"
        return out


class WorkNote(QWidget):

    def __init__(self, rid):
        super().__init__()
        self.rid = rid
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 3, 0, 3)
        v.setSpacing(2)
        self.head = QPushButton()
        self.head.setCheckable(True)
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {FAINT}; "
                                f"font: 8pt '{FONT}'; text-align: left; padding: 0; }}"
                                f"QPushButton:hover, QPushButton:checked {{ color: {DIM}; }}")
        self.head.toggled.connect(lambda on: self.body.setVisible(on))
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        top.addWidget(self.head, 0, Qt.AlignmentFlag.AlignVCenter)
        self.thumbs = QHBoxLayout()
        self.thumbs.setSpacing(4)
        top.addLayout(self.thumbs)
        top.addStretch()
        v.addLayout(top)
        self.body = QWidget()
        self.lines = QVBoxLayout(self.body)
        self.lines.setContentsMargins(12, 2, 0, 2)
        self.lines.setSpacing(2)
        self.body.hide()
        v.addWidget(self.body)
        self.n = 0
        self.n_pics = 0

    def set_steps(self, summary: str, steps: list, pics: list | None = None):
        self.head.setText(summary + "  \u203a")
        for s in steps[self.n:]:
            self.lines.addWidget(_lbl(s, DIM, 8))
        self.n = len(steps)
        pics = pics or []
        if len(pics) != self.n_pics:
            while self.thumbs.count():
                w = self.thumbs.takeAt(0).widget()
                if w:
                    w.hide()
                    w.deleteLater()
            for i, data in enumerate(pics[-4:]):
                t = _Thumb(data, f"What he saw ({i + 1} of {min(len(pics), 4)})" if len(pics) > 1 else "What he saw")
                self.thumbs.addWidget(t, 0, Qt.AlignmentFlag.AlignVCenter)
            self.n_pics = len(pics)


class _Thumb(QLabel):
    H = 30

    def __init__(self, data: bytes, title: str = "What he saw"):
        super().__init__()
        from PyQt6.QtGui import QPixmap
        full = QPixmap()
        full.loadFromData(bytes(data))
        self._data, self._title = bytes(data), title
        dpr = 2.0
        w = max(1, round(self.H * full.width() / max(1, full.height())))
        w = min(w, 64)
        pm = full.scaled(int(w * dpr), int(self.H * dpr), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                         Qt.TransformationMode.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        self._pm = pm
        self.setFixedSize(w, self.H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(title + " (click to view)")
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(r, 5, 5)
        p.setClipPath(path)
        p.drawPixmap(0, 0, self._pm)
        p.setClipping(False)
        p.setPen(QPen(QColor(DIM if self._hover else LINE), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 5, 5)
        p.end()

    def mousePressEvent(self, e):
        _Viewer(self._data, self._title).show()


def md_html(text: str) -> str | None:
    if not _re.search(r"^\s*\|.*\|\s*$|\*\*[^*]+\*\*|^\s*[-*•]\s+|^#{1,3}\s|```", text or "", _re.M):
        return None
    out, table, code = [], [], None

    def inl(t):
        t = _h.escape(t)
        t = _re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
        return _re.sub(r"`([^`]+)`", rf"<span style=\"font-family:Consolas; background:{SURF2}\">&nbsp;\1&nbsp;</span>", t)

    def flush_table():
        if not table:
            return
        rows = [r for r in table if not all(_re.fullmatch(r":?-{2,}:?", c.strip()) for c in r if c.strip())]
        html = (f"<table cellspacing='0' cellpadding='6' style='border-collapse:collapse; margin:4px 0;'>")
        for i, r in enumerate(rows):
            cells = "".join(
                f"<td style='border-bottom:1px solid {LINE}; color:{TEXT if i else DIM};"
                f"{' font-weight:600;' if i == 0 else ''}'>{inl(c.strip())}</td>" for c in r)
            html += f"<tr>{cells}</tr>"
        out.append(html + "</table>")
        table.clear()

    for line in (text or "").splitlines():
        if line.strip().startswith("```"):
            if code is None:
                flush_table()
                code = []
            else:
                out.append(f"<pre style=\"font-family:Consolas; background:{SURF}; padding:6px;\">"
                           f"{_h.escape(chr(10).join(code))}</pre>")
                code = None
            continue
        if code is not None:
            code.append(line)
            continue
        s = line.strip()
        if s.startswith("|") and s.endswith("|"):
            table.append(s.strip("|").split("|"))
            continue
        flush_table()
        m = _re.match(r"(#{1,3})\s+(.*)", s)
        if m:
            out.append(f"<p style='margin:6px 0 2px 0; font-weight:600;'>{inl(m.group(2))}</p>")
        elif _re.match(r"[-*•]\s+", s):
            out.append(f"<p style='margin:1px 0 1px 10px;'>•&nbsp;&nbsp;{inl(_re.sub(r'^[-*•]\s+', '', s))}</p>")
        elif s:
            out.append(f"<p style='margin:2px 0;'>{inl(s)}</p>")
    flush_table()
    if code is not None:
        out.append(f"<pre style=\"font-family:Consolas; background:{SURF}; padding:6px;\">{_h.escape(chr(10).join(code))}</pre>")
    return "".join(out)


class SoundWave(QWidget):
    STEP, SPEED, RUN, H = 5, 62.5, 1500, 30

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.H)
        self.setAutoFillBackground(True)
        self.strip = QLabel(self)
        self.strip.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.ends = [QLabel(self), QLabel(self)]
        self.back = QColor(SURF)
        self._glide = QPropertyAnimation(self.strip, b"pos", self)
        self._glide.setDuration(int(1000 * self.RUN / self.SPEED))
        self._glide.finished.connect(self._again)
        self._t = QTimer(self)
        self._t.setInterval(40)
        self._t.timeout.connect(self._tick)
        self.on = False
        self._clear()

    def _clear(self):
        self.now, self.ref, self.done, self.quiet, self.pm = 0.0, 0.14, 0, False, None

    def set_back(self, color: str):
        self.back = QColor(color)

    def start(self):
        self._clear()
        self.on = True
        self._fresh()
        self._t.start()

    def stop(self):
        self.on = False
        self._t.stop()
        self._glide.stop()

    def level(self) -> float:
        try:
            import voice_io
            return float(getattr(voice_io, "mic_level", 0.0) or 0.0)
        except Exception:
            return 0.0

    def _fresh(self, keep=None):
        w = max(1, self.width())
        pal = self.palette()
        pal.setColor(self.backgroundRole(), self.back)
        self.setPalette(pal)
        r = self.devicePixelRatioF()
        pm = QPixmap(int((w + self.RUN) * r), int(self.H * r))
        pm.setDevicePixelRatio(r)
        pm.fill(self.back)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for c in range((w + self.RUN) // self.STEP + 1):
            self._bar(p, c, 0.0)
        if keep is not None:
            p.drawPixmap(0, 0, keep)
        p.end()
        self.pm = pm
        self.done = w // self.STEP
        self.strip.setFixedSize(w + self.RUN, self.H)
        self.strip.setPixmap(pm)
        for lab, left in zip(self.ends, (True, False)):
            n = 26
            e = QPixmap(int(n * r), int(self.H * r))
            e.setDevicePixelRatio(r)
            e.fill(Qt.GlobalColor.transparent)
            q = QPainter(e)
            g = QLinearGradient(0, 0, n, 0)
            clear = QColor(self.back)
            clear.setAlpha(0)
            g.setColorAt(0 if left else 1, self.back)
            g.setColorAt(1 if left else 0, clear)
            q.fillRect(0, 0, n, self.H, g)
            q.end()
            lab.setPixmap(e)
            lab.setGeometry(0 if left else w - n, 0, n, self.H)
            lab.raise_()
        self._glide.stop()
        self._glide.setStartValue(QPoint(0, 0))
        self._glide.setEndValue(QPoint(-self.RUN, 0))
        self._glide.start()

    def _again(self):
        if self.on and self.pm is not None:
            r = self.pm.devicePixelRatio()
            self._fresh(self.pm.copy(int(self.RUN * r), 0, int(self.width() * r), int(self.H * r)))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.on:
            self._fresh()

    def _bar(self, p, c: int, v: float):
        x, lo, hi = c * self.STEP + self.STEP / 2, QColor(FAINT), QColor(MID)
        k = min(1.0, v * 2.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*(round(a + (b - a) * k) for a, b in
                            zip((lo.red(), lo.green(), lo.blue()), (hi.red(), hi.green(), hi.blue())))))
        bw, h = 2.0 + 0.4 * v, 2.0 + 17.0 * v
        p.drawRoundedRect(QRectF(x - bw / 2, (self.H - h) / 2, bw, h), bw / 2, bw / 2)

    def _tick(self):
        raw = 0.0 if self.quiet else min(1.0, max(0.0, self.level()))
        self.ref = max(0.14, raw, self.ref * 0.995)
        self.now = max(self.now, max(0.0, min(1.0, (raw / self.ref - 0.1) / 0.9)) ** 0.8)
        due = (self.width() - self.strip.x()) // self.STEP
        if due <= self.done or self.pm is None:
            return
        if self.now > 0.02:
            self.strip.setPixmap(QPixmap())
            p = QPainter(self.pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            for c in range(max(self.done, due - 8), due):
                self._bar(p, c, self.now)
            p.end()
            self.strip.setPixmap(self.pm)
        self.done, self.now = due, 0.0


class _ListenBtn(_IconBtn):
    def __init__(self, kind: str, tip: str):
        super().__init__(tip, 30, 30)
        self.kind = kind

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        send, on = self.kind == "send", self.isEnabled()
        c = QColor((LIT if self._hover else ACC) if send else (TEXT if self._hover else MID))
        if not on:
            c.setAlphaF(0.4)
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 8, 8)
        cx, cy = self.width() / 2, self.height() / 2
        if send:
            draw_symbol(p, self, "send", BG)
        else:
            p.setBrush(QColor(BG))
            p.drawRoundedRect(QRectF(cx - 5, cy - 5, 10, 10), 2.5, 2.5)
        p.end()


class ListenRow(QWidget):
    H = 38

    def __init__(self, plus: QPushButton):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(4, 2, 4, 4)
        h.setSpacing(8)
        self.plus, self.wave = plus, SoundWave()
        self.stop_btn = _ListenBtn("stop", "Stop (Esc)")
        self.send_btn = _ListenBtn("send", "Send (Enter)")
        for wdg in (plus, self.wave, self.stop_btn, self.send_btn):
            h.addWidget(wdg, 1 if wdg is self.wave else 0, Qt.AlignmentFlag.AlignVCenter)
        self.setFixedHeight(0)
        self.hide()
        self._a = QVariantAnimation(self)
        self._a.setDuration(150)
        self._a.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._a.valueChanged.connect(self._size)
        self._a.finished.connect(lambda: self._size(self._a.endValue()))
        self.moved = lambda: None

    def _size(self, v):
        self.setFixedHeight(max(0, int(v)))
        if v <= 0 and not self._on:
            self.hide()
        self.moved()

    def set_on(self, on: bool):
        self._on = on
        self.stop_btn.setEnabled(True)
        self.send_btn.setEnabled(True)
        if on:
            self.wave.start()
            self.show()
        else:
            self.wave.stop()
        self._a.stop()
        self._a.setStartValue(self.height() if self.isVisible() else 0)
        self._a.setEndValue(self.H if on else 0)
        self._a.start()

    def finishing(self, sending: bool):
        self.wave.quiet = True
        self.stop_btn.setEnabled(False)
        self.send_btn.setEnabled(not sending)


class MicButton(_IconBtn):

    def __init__(self):
        super().__init__("Talk to type", checkable=True)
        self._t = QTimer(self)
        self._t.setInterval(30)
        self._t.timeout.connect(self.update)
        self.lv = 0.0
        self.toggled.connect(lambda on: (self._t.start() if on else self._t.stop(), self.update()))

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        cx, cy = self.width() / 2, self.height() / 2
        if on:
            try:
                import voice_io
                lv = float(getattr(voice_io, "mic_level", 0.0) or 0.0)
            except Exception:
                lv = 0.0
            self.lv = self.lv * 0.75 + min(1.0, lv) * 0.25
            ring = QColor(LIVE)
            ring.setAlphaF(0.16 + 0.3 * self.lv)
            p.setBrush(ring)
            p.setPen(Qt.PenStyle.NoPen)
            r = min(12 + 4 * self.lv, min(self.width(), self.height()) / 2 - 1)
            p.drawEllipse(QPointF(cx, cy), r, r)
        elif self._hover:
            p.setBrush(QColor(SURF))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 8, 8)
        draw_symbol(p, self, "mic", LIT if on else (TEXT if self._hover else DIM))
        p.end()


def _k(n) -> str:
    n = int(n or 0)
    return f"{n / 1000:.1f}K".replace(".0K", "K") if n >= 1000 else str(n)


class _CtxBar(QWidget):

    def __init__(self):
        super().__init__()
        self.setFixedHeight(8)
        self._parts = []

    def set_parts(self, parts, limit):
        self._parts, self._limit = parts, max(1, limit)
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        p.setClipPath(path)
        p.fillRect(QRectF(0, 0, w, h), QColor(SURF2))
        x = 0.0
        for n, col in self._parts:
            seg = w * min(1.0, n / self._limit)
            if seg <= 0:
                continue
            seg = min(seg, w - x)
            p.fillRect(QRectF(x, 0, max(seg - 1.5, 0.8), h), QColor(col))
            x += seg
            if x >= w:
                break
        p.end()


class _LinkRow(QPushButton):

    def __init__(self, glyph: str, text: str = "", right: str = "", tip: str = ""):
        super().__init__()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tip)
        self.setFixedHeight(26)
        self.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 6px; "
                           f"text-align: left; }} QPushButton:hover {{ background: {SURF}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(4, 0, 6, 0)
        h.setSpacing(8)
        self.icon_l = QLabel(glyph)
        self.icon_l.setFont(QFont(ICONS, 9))
        self.icon_l.setFixedWidth(14)
        self.icon_l.setStyleSheet(f"color: {DIM}; background: transparent;")
        self.text_l = _lbl(text, TEXT, 9, wrap=False)
        self.right_l = _lbl(right, FAINT, 8, wrap=False)
        for wdg in (self.icon_l, self.text_l, self.right_l):
            wdg.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        h.addWidget(self.icon_l)
        h.addWidget(self.text_l, 1)
        h.addWidget(self.right_l)

    def set(self, text=None, right=None, tip=None):
        if text is not None:
            fm = self.text_l.fontMetrics()
            self.text_l.setText(fm.elidedText(text, Qt.TextElideMode.ElideMiddle, 190))
        if right is not None:
            self.right_l.setText(right)
        if tip is not None:
            self.setToolTip(tip)


def _pill(text: str):
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setCheckable(True)
    b.setStyleSheet(f"QPushButton {{ background: transparent; color: {FAINT}; border: none; border-radius: 5px; "
                    f"padding: 3px 9px; font: 8pt '{FONT}'; }} QPushButton:hover {{ color: {TEXT}; }}"
                    f"QPushButton:checked {{ background: {SURF2}; color: {TEXT}; }}")
    return b


def _heading(text: str):
    return _lbl(text, FAINT, 8, QFont.Weight.DemiBold, wrap=False)


class CodePanel(QWidget):
    ROWS = [("messages", "Messages", ACC), ("tools", "System tools", DIM), ("system", "System prompt", FAINT),
            ("memory", "Memory files", CODE)]

    def __init__(self):
        super().__init__()
        self.setStyleSheet("background: transparent;")
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 6, 18, 14)
        v.setSpacing(18)

        env = QVBoxLayout()
        env.setSpacing(2)
        env.addWidget(_heading("Environment"))
        self._pc = _LinkRow("\ue7f4", "This computer", "", "Jarvis works on this PC")
        self._pc.setEnabled(False)
        self._folder = _LinkRow("\ue8b7", "No folder yet", "", "")
        self._folder.clicked.connect(self._open_folder)
        self._notes = _LinkRow("\ue70b", "Project notes", "", "What he knows about this project")
        self._notes.clicked.connect(self._open_notes)
        self._lessons = _LinkRow("\ue82d", "Coding lessons", "", "What he's learned that applies to every project")
        self._lessons.clicked.connect(self._open_lessons)
        for r in (self._pc, self._folder, self._notes, self._lessons):
            env.addWidget(r)
        v.addLayout(env)

        ctx = QVBoxLayout()
        ctx.setSpacing(6)
        ctx.addWidget(_heading("Context"))
        top = QHBoxLayout()
        self._used = _lbl("0% used", TEXT, 10, QFont.Weight.DemiBold, wrap=False)
        self._of = _lbl("", DIM, 8, wrap=False)
        top.addWidget(self._used)
        top.addStretch()
        top.addWidget(self._of)
        ctx.addLayout(top)
        self._bar = _CtxBar()
        ctx.addWidget(self._bar)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        self._row_l = {}
        for i, (key, name, col) in enumerate(self.ROWS + [("free", "Free space", SURF2)]):
            dot = QLabel()
            dot.setFixedSize(8, 8)
            dot.setStyleSheet(f"background: {col}; border-radius: 4px;"
                              + (f" border: 1px solid {LINE};" if key == "free" else ""))
            n, pc = _lbl("0", DIM, 8, wrap=False), _lbl("0%", FAINT, 8, wrap=False)
            n.setAlignment(Qt.AlignmentFlag.AlignRight)
            pc.setAlignment(Qt.AlignmentFlag.AlignRight)
            pc.setFixedWidth(34)
            grid.addWidget(dot, i, 0, Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(_lbl(name, DIM, 8, wrap=False), i, 1)
            grid.addWidget(n, i, 2)
            grid.addWidget(pc, i, 3)
            self._row_l[key] = (n, pc)
        grid.setColumnStretch(1, 1)
        ctx.addLayout(grid)
        v.addLayout(ctx)

        comp = QVBoxLayout()
        comp.setSpacing(6)
        comp.addWidget(_heading("Auto-compact at"))
        prow = QHBoxLayout()
        prow.setSpacing(2)
        self._pills = {}
        try:
            import budget
            choices = budget.COMPACT_CHOICES
        except Exception:
            choices = [("auto", "Auto")]
        for key, name in choices:
            b = _pill(name)
            b.clicked.connect(lambda _=False, k=key: self._set_compact(k))
            self._pills[key] = b
            prow.addWidget(b)
        prow.addStretch()
        comp.addLayout(prow)
        tip = _lbl("Lower uses less of your budget. He sums up older messages sooner.", FAINT, 8)
        comp.addWidget(tip)
        crow = QHBoxLayout()
        self._left = _lbl("", DIM, 8, wrap=False)
        crow.addWidget(self._left)
        crow.addStretch()
        self._compact_btn = QPushButton("Compact session")
        self._compact_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._compact_btn.setToolTip("Sum up the older messages now (the newest stay word for word)")
        self._compact_btn.setStyleSheet(
            f"QPushButton {{ background: {SURF2}; color: {TEXT}; border: 1px solid {LINE}; border-radius: 6px; "
            f"padding: 4px 10px; font: 8pt '{FONT}'; }} QPushButton:hover {{ border-color: {DIM}; }}"
            f"QPushButton:disabled {{ color: {FAINT}; }}")
        self._compact_btn.clicked.connect(self._compact)
        crow.addWidget(self._compact_btn)
        comp.addLayout(crow)
        self._status = _lbl("", FAINT, 8)
        self._status.hide()
        comp.addWidget(self._status)
        self._spent = _lbl("", DIM, 8)
        comp.addWidget(self._spent)
        v.addLayout(comp)

        out = QVBoxLayout()
        out.setSpacing(2)
        out.addWidget(_heading("Outputs"))
        self._out_box = QVBoxLayout()
        self._out_box.setSpacing(0)
        out.addLayout(self._out_box)
        self._more = _small_btn("Show more")
        self._more.clicked.connect(self._toggle_more)
        self._more.hide()
        out.addWidget(self._more, 0, Qt.AlignmentFlag.AlignLeft)
        v.addLayout(out)
        v.addStretch()
        self._show_all = False
        self._outs_key = None
        self.refresh()

    def refresh(self):
        try:
            import jarvis_modes as jm
            s = jm.context_stats()
        except Exception as e:
            print(f"[UI] code panel: {e}")
            return
        folder = s.get("folder") or ""
        if folder:
            self._folder.set(_os.path.basename(folder.rstrip("\\/")) or folder, "", folder + "\n(click: open in Explorer)")
            self._folder.icon_l.setStyleSheet(f"color: {CODE}; background: transparent;")
        else:
            self._folder.set("No folder yet", "", "Ask him to connect one: \"work in my Jarvis folder\"")
            self._folder.icon_l.setStyleSheet(f"color: {DIM}; background: transparent;")
        try:
            import code_memory
            n_l = len(code_memory.lessons())
            note = code_memory.project_note(folder, create=False) if folder else None
        except Exception:
            n_l, note = 0, None
        self._note_path = str(note) if note else ""
        self._notes.setVisible(bool(folder))
        self._notes.set("Project notes", "" if note else "none yet")
        self._lessons.set("Coding lessons", str(n_l))

        limit = max(1, int(s.get("compact_at") or 1))
        total = int(s.get("total") or 0)
        pct = min(100, round(100 * total / limit))
        self._used.setText(f"{pct}% used" if total else "Nothing sent yet")
        self._of.setText(f"{_k(total)} / {_k(limit)}")
        self._bar.set_parts([(s.get(k, 0), col) for k, _n, col in self.ROWS], limit)
        for key, _n, _c in self.ROWS + [("free", "", "")]:
            n = max(0, limit - total) if key == "free" else int(s.get(key, 0) or 0)
            a, b = self._row_l[key]
            a.setText(_k(n))
            b.setText(f"{round(100 * n / limit)}%")
        try:
            import budget
            cur = budget.code_compact_choice()
        except Exception:
            cur = "auto"
        for k, b in self._pills.items():
            b.setChecked(k == cur)
        self._left.setText(f"{_k(s.get('left', 0))} until auto-compact")
        busy = bool(s.get("compacting"))
        self._compact_btn.setEnabled(not busy)
        self._compact_btn.setText("Compacting…" if busy else "Compact session")
        self._status.setText(s.get("note") or "")
        self._status.setVisible(bool(s.get("note")))
        bits = [f"Spent ${s.get('spent', 0):.2f} this session"]
        if s.get("compacts"):
            bits.append(f"compacted {s['compacts']}×")
        self._spent.setText(" · ".join(bits))
        self._fill_outputs(s.get("outputs") or [])

    def _fill_outputs(self, outs):
        key = (tuple((o.get("path"), o.get("added"), o.get("removed")) for o in outs), self._show_all)
        if key == self._outs_key:
            return
        self._outs_key = key
        while self._out_box.count():
            it = self._out_box.takeAt(0)
            wdg = it.widget()
            if wdg:
                wdg.hide()
                wdg.deleteLater()
        if not outs:
            self._out_box.addWidget(_lbl("No files changed yet", FAINT, 8))
        shown = outs if self._show_all else outs[:6]
        for o in shown:
            right = ("new" if o.get("new") else f"+{o.get('added', 0)} −{o.get('removed', 0)}")
            r = _LinkRow("\ue8a5", o.get("name") or _os.path.basename(o.get("path", "")), right,
                         (o.get("path") or "") + "\n(click: show in Explorer)")
            r.right_l.setStyleSheet(f"color: {CODE if o.get('new') or o.get('added') else FAINT}; background: transparent;")
            r.clicked.connect(lambda _=False, p=o.get("path", ""): _show_in_folder(p))
            self._out_box.addWidget(r)
        self._more.setVisible(len(outs) > 6)
        self._more.setText("Show less" if self._show_all else f"Show {len(outs) - 6} more")

    def _toggle_more(self):
        self._show_all = not self._show_all
        self.refresh()

    def _set_compact(self, key):
        try:
            import budget
            budget.set_code_compact_at(key)
        except Exception as e:
            print(f"[UI] compact at: {e}")
        self.refresh()

    def _compact(self):
        try:
            import jarvis_modes as jm
            jm.set_compacting(True, "Summing up older messages…")
            jm.request_compact()
        except Exception as e:
            print(f"[UI] compact: {e}")

    def _open_folder(self):
        try:
            import jarvis_modes as jm
            f = jm.code_dir()
            if f and _os.path.isdir(f):
                _sp.Popen(["explorer", _os.path.normpath(f)])
        except Exception as e:
            print(f"[UI] open folder: {e}")

    def _open_notes(self):
        if self._note_path and _os.path.isfile(self._note_path):
            _os.startfile(self._note_path)

    def _open_lessons(self):
        try:
            import brain
            p = _os.path.join(str(brain.vault()), "Coding", "Coding Lessons.md")
            if _os.path.isfile(p):
                _os.startfile(p)
        except Exception as e:
            print(f"[UI] lessons: {e}")


class PanelSwitch(_IconBtn):

    def __init__(self):
        super().__init__("Show quick actions", 26, 26)
        self.on_code = True

    def set_side(self, on_code: bool):
        self.on_code = on_code
        self.setToolTip("Show quick actions" if on_code else "Show the code session")
        self.update()

    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(QFont(ICONS, 9))
        p.setPen(QColor(TEXT if self._hover else DIM))
        p.drawText(QRectF(0, 0, self.width(), self.height()), Qt.AlignmentFlag.AlignCenter,
                   "\ue8a9" if self.on_code else "\ue943")
        p.end()
