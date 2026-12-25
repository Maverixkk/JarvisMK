from __future__ import annotations

import time

from PyQt6.QtCore import QEvent, QObject, QPointF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                             QVBoxLayout, QWidget)

import holiday
import ui as _ui
import ui_snow
import ui_mk as _g

API_FILE = _ui.API_FILE

BG, PANEL, PANEL2, BORDER = "#070b10", "#0d131a", "#111a23", "#1b2633"
TEXT, DIM, FAINT = "#e6edf3", "#8b98a5", "#56616d"
CYAN, MINT, BLUE, AMBER, RED = "#4fd1ff", "#3dffb0", "#2f8cff", "#ffb547", "#ff5d6c"
EDGE = "#243447"
LIT_BG, LIT_LINE = "#0f2433", "#1f5a78"
YOU_BG = "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #153b57, stop:1 #102c42)"
YOU_LINE = "#1f4d70"

STATE_RGB = {"RECORDING": (61, 255, 176), "LISTENING": (79, 209, 255), "THINKING": (47, 140, 255),
             "PROCESSING": (47, 140, 255), "SPEAKING": (95, 212, 255), "MUTED": (200, 80, 90)}
STATE_TEXT = {"RECORDING": "Listening…", "LISTENING": "Standing by", "THINKING": "Thinking…",
              "PROCESSING": "Working…", "SPEAKING": "Speaking", "MUTED": "Microphone muted"}


def _level(state: str) -> float:
    try:
        import voice_io
        return voice_io.mic_level if state == "RECORDING" else voice_io.out_level if state == "SPEAKING" else 0.0
    except Exception:
        return 0.0


def _state_rgb(state: str):
    try:
        return _g._orb_rgb(state)
    except Exception:
        return STATE_RGB.get(state, STATE_RGB["LISTENING"])


class ParticleSphere(QWidget):
    N = 1100

    def __init__(self, parent=None, lattice: bool = False, n: int | None = None, grid: bool = True,
                 min_h: int = 220, dot_scale: float = 1.0, pop: bool = False):
        super().__init__(parent)
        self.pop = pop
        import numpy as np
        self.np = np
        if n:
            self.N = n
        self.grid, self.alpha, self.dot_scale = grid, 1.0, dot_scale
        self.setMinimumHeight(min_h)
        rng = np.random.default_rng(7)
        if lattice:
            i = np.arange(self.N) + 0.5
            phi = np.arccos(1 - 2 * i / self.N)
            th = np.pi * (1 + 5 ** 0.5) * i
            self.pts = np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], axis=1)
        else:
            v = rng.normal(size=(self.N, 3))
            v /= np.linalg.norm(v, axis=1, keepdims=True)
            depth = np.where(rng.random(self.N) < 0.8, 0.94 + 0.08 * rng.random(self.N),
                             0.55 + 0.4 * rng.random(self.N))
            self.pts = v * depth[:, None]
        self.dirs = rng.normal(size=(4, 3))
        self.dirs /= np.linalg.norm(self.dirs, axis=1, keepdims=True)
        self.twinkle = rng.random(self.N) * 6.28
        self.state = "LISTENING"
        self.p = {"radius": 1.0, "amp": 0.05, "spin": 0.18, "twist": 0.0, "bright": 0.85}
        self.yaw = 0.0
        self.lv = 0.0
        self._last = time.time()
        self.clock = 0.0
        self._grid = None
        self.col = list(STATE_RGB["LISTENING"])
        self.paused = False
        self.adaptive = False
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._tick)
        self._tmr.start(33)

    def _rate(self) -> int:
        if not self.adaptive:
            return 33
        if self.state in ("RECORDING", "THINKING", "PROCESSING", "SPEAKING"):
            return 33
        try:
            return 50 if self.window().isActiveWindow() else 100
        except Exception:
            return 50

    def _target(self, st, lv):
        if st == "RECORDING":
            return {"radius": 1.0 + 0.04 * lv, "amp": 0.05 + 0.13 * lv, "spin": 0.3, "twist": 0.0, "bright": 1.0}
        if st in ("THINKING", "PROCESSING"):
            return {"radius": 0.93, "amp": 0.06, "spin": 1.6, "twist": 1.2, "bright": 1.0}
        if st == "SPEAKING":
            return {"radius": 1.0 + 0.09 * lv, "amp": 0.05 + 0.08 * lv, "spin": 0.45, "twist": 0.0, "bright": 1.0}
        if st == "MUTED":
            return {"radius": 0.9, "amp": 0.02, "spin": 0.05, "twist": 0.0, "bright": 0.4}
        return {"radius": 0.97, "amp": 0.045, "spin": 0.16, "twist": 0.0, "bright": 0.8}

    def _tick(self):
        if not self.isVisible():
            return
        if self.paused:
            from PyQt6.QtWidgets import QApplication
            if QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
                self._last = time.time()
                return
            self.paused = False
        if self.adaptive:
            try:
                if self.window().isMinimized():
                    return
            except Exception:
                pass
            want = self._rate()
            if self._tmr.interval() != want:
                self._tmr.setInterval(want)
        now = time.time()
        dt = min(0.1, now - self._last)
        self._last = now
        self.clock += dt
        self.lv = self.lv * 0.75 + _level(self.state) * 0.25
        tg = self._target(self.state, self.lv)
        k = min(1.0, dt * 4)
        for key in self.p:
            self.p[key] += (tg[key] - self.p[key]) * k
        want = _state_rgb(self.state)
        self.col = [c + (w - c) * min(1.0, dt * 4) for c, w in zip(self.col, want)]
        self.yaw += self.p["spin"] * dt
        self.update()

    def resizeEvent(self, e):
        self._grid = None
        super().resizeEvent(e)

    def _grid_pixmap(self):
        from PyQt6.QtGui import QPixmap
        w, h = self.width(), self.height()
        px = QPixmap(w, h)
        px.fill(QColor(PANEL))
        g = QPainter(px)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        g.setPen(Qt.PenStyle.NoPen)
        step = 11
        fade = 46.0
        for y in range(step // 2, h, step):
            for x in range(step // 2, w, step):
                big = (x // step) % 6 == 0 and (y // step) % 6 == 0
                k = min(1.0, min(x, y, w - x, h - y) / fade)
                g.setBrush(QColor(79, 209, 255, int((55 if big else 22) * k)))
                r = 1.7 if big else 0.9
                g.drawEllipse(QPointF(x, y), r, r)
        g.end()
        return px

    def paintEvent(self, _):
        np = self.np
        from PyQt6.QtGui import QPolygonF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.grid:
            if self._grid is None or self._grid.size() != self.size():
                self._grid = self._grid_pixmap()
            p.drawPixmap(0, 0, self._grid)
        if self.adaptive:
            ui_snow.fall(self, p, self.rect())
        A = max(0.0, min(1.0, self.alpha))
        t = self.clock
        P = self.p
        w, h = self.width(), self.height()
        R = min(w, h) * 0.40 * P["radius"]
        cx, cy = w / 2, h / 2
        pts = self.pts
        n = sum(np.sin(pts @ d * (3 + j) + t * (0.9 + 0.35 * j)) for j, d in enumerate(self.dirs)) / 2.2
        r = 1 + P["amp"] * n
        ang = self.yaw + P["twist"] * pts[:, 2] * np.sin(t * 1.3)
        ca, sa = np.cos(ang), np.sin(ang)
        x = pts[:, 0] * ca - pts[:, 1] * sa
        y = pts[:, 0] * sa + pts[:, 1] * ca
        z = pts[:, 2]
        tilt = 0.35
        y2 = y * np.cos(tilt) - z * np.sin(tilt)
        z2 = y * np.sin(tilt) + z * np.cos(tilt)
        sx = cx + x * r * R
        sy = cy - z2 * r * R
        depth = (y2 + 1) / 2
        rim = 1 - np.abs(y2) ** 0.6
        tw = 0.75 + 0.25 * np.sin(self.twinkle + t * 2.3)
        alpha = (0.18 + 0.82 * depth) * tw * P["bright"]
        if self.pop:
            alpha = np.minimum(1.0, (0.30 + 0.70 * depth) * tw * P["bright"] * 1.25)
        size = 0.7 + 1.7 * depth + 0.9 * rim * depth
        cr, cg, cb = (int(c) for c in self.col)
        if self.pop:
            sh = QRadialGradient(QPointF(cx, cy), R * 1.22)
            sh.setColorAt(0.0, QColor(4, 10, 18, int(150 * A)))
            sh.setColorAt(0.7, QColor(4, 10, 18, int(95 * A)))
            sh.setColorAt(1.0, QColor(4, 10, 18, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(sh))
            p.drawEllipse(QPointF(cx, cy), R * 1.22, R * 1.22)
        glow = QRadialGradient(QPointF(cx, cy), R * 1.35)
        glow.setColorAt(0.0, QColor(cr, cg, cb, min(255, int((26 + 40 * self.lv) * A * (1.6 if not self.grid else 1)
                                                             * (1.6 if self.pop else 1)))))
        glow.setColorAt(1.0, QColor(cr, cg, cb, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(QPointF(cx, cy), R * 1.35, R * 1.35)
        bucket = np.clip((alpha * 5).astype(int), 0, 4) * 3 + np.clip((size / 1.2).astype(int), 0, 2)
        cyanish = rim > 0.55
        red = holiday.stripes(np, pts) if holiday.orb(self.state) else None
        for b in np.unique(bucket):
            for edge in (False, True):
                sel = (bucket == b) & (cyanish == edge)
                if not sel.any():
                    continue
                a = int(255 * min(1.0, (b // 3 + 0.5) / 5) * A)
                sz = (0.9 + 1.0 * (b % 3)) * self.dot_scale
                if edge:
                    c = QColor(cr, cg, cb, a)
                else:
                    c = QColor(225, 245, 255, int(a * 0.85))
                if red is None:
                    colours = ((c, sel),)
                else:
                    colours = [(QColor(*(rgb if edge else holiday.soft(rgb)), a), part)
                               for rgb, part in (((cr, cg, cb), sel & ~red), (holiday.RED, sel & red))]
                for c, part in colours:
                    pen = QPen(c, sz)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    p.setPen(pen)
                    p.drawPoints(QPolygonF([QPointF(float(xx), float(yy)) for xx, yy in zip(sx[part], sy[part])]))
        p.end()


def _label(text="", color=TEXT, size=10, bold=False, wrap=True):
    l = QLabel(text)
    f = QFont("Segoe UI", size)
    f.setBold(bold)
    l.setFont(f)
    l.setWordWrap(wrap)
    l.setStyleSheet(f"color: {color}; background: transparent; border: none;")
    l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return l


def _pill_css(radius: int = 10, pad: str = "6px 12px", hover: str = CYAN) -> str:
    return (f"QPushButton {{ background: {PANEL}; color: {DIM}; border: 1px solid {BORDER}; "
            f"border-radius: {radius}px; padding: {pad}; font: 9pt 'Segoe UI'; }}"
            f"QPushButton:hover {{ color: {TEXT}; border-color: {EDGE}; }}"
            f"QPushButton:checked {{ color: {hover}; background: {LIT_BG}; border-color: {LIT_LINE}; }}"
            f"QPushButton:disabled {{ color: {FAINT}; }}")


def _icon_css() -> str:
    return (f"QPushButton {{ background: transparent; border: none; border-radius: 8px; }}"
            f"QPushButton:hover {{ background: {PANEL2}; }}"
            f"QPushButton:checked {{ background: {LIT_BG}; }}")


class Card(QFrame):
    def __init__(self, title: str = "", inner: QWidget | None = None):
        super().__init__()
        self.setObjectName("card")
        self.setStyleSheet(f"QFrame#card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px; }}")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 12, 14, 12)
        self.lay.setSpacing(6)
        if title:
            self.lay.addWidget(_caps(title))
        if inner is not None:
            self.lay.addWidget(inner)


def _caps(title: str) -> QLabel:
    t = QLabel(title.upper())
    f = QFont("Segoe UI", 8, QFont.Weight.Bold)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.0)
    t.setFont(f)
    t.setStyleSheet(f"color: {FAINT}; background: transparent; border: none;")
    return t


class _StatusDot(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(14, 14)
        self.rgb = STATE_RGB["LISTENING"]

    def set_state(self, state: str):
        self.rgb = _state_rgb(state)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r, g, b = self.rgb
        glow = QRadialGradient(c, 7)
        glow.setColorAt(0.0, QColor(r, g, b, 150))
        glow.setColorAt(1.0, QColor(r, g, b, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(c, 7, 7)
        p.setBrush(QColor(r, g, b))
        p.drawEllipse(c, 3, 3)
        p.end()


class Bubble(QWidget):
    def __init__(self, who: str, text: str, used: tuple | None = None):
        super().__init__()
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 3, 0, 3)
        col.setSpacing(3)
        if who == "you" and used:
            tag = QHBoxLayout()
            tag.setContentsMargins(0, 0, 6, 0)
            tag.setSpacing(5)
            tag.addStretch()
            glyph, name = used
            if glyph:
                ic = QLabel(glyph)
                ic.setFont(QFont("Segoe MDL2 Assets", 8))
                ic.setStyleSheet(f"color: {CYAN}; background: transparent;")
                tag.addWidget(ic)
            tag.addWidget(_label(f"Used {name}", CYAN, 8, wrap=False))
            col.addLayout(tag)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        col.addLayout(row)
        if who == "sys":
            l = _label(text, FAINT, 8)
            l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(l)
            return
        err = who == "err"
        l = _label(text, RED if err else TEXT, 10)
        maxw = 460 if who == "you" else 560
        l.setMaximumWidth(maxw)
        rich = None
        if who == "jarvis":
            try:
                import ui_extras as _ux
                rich = _ux.md_html(text)
            except Exception:
                rich = None
        if rich:
            l.setTextFormat(Qt.TextFormat.RichText)
            l.setText(rich)
            l.setMinimumWidth(min(maxw, max(200, _g._text_w(l, max(text.splitlines() or [""], key=len)) + 30)))
        elif _g._text_w(l, text) + 30 <= maxw:
            l.setWordWrap(False)
        else:
            l.setMinimumWidth(maxw)
        l.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        bg = {"you": YOU_BG, "jarvis": PANEL2, "err": "#2a1116"}[who]
        bd = {"you": YOU_LINE, "jarvis": BORDER, "err": "#5a2028"}[who]
        l.setStyleSheet(f"color: {RED if err else TEXT}; background: {bg}; border: 1px solid {bd}; "
                        f"border-radius: 12px; padding: 8px 12px;")
        if who == "you":
            row.addStretch()
            row.addWidget(l)
        else:
            row.addWidget(l)
            row.addStretch()


class Queued(_g.QueuedMessage):
    def __init__(self, text: str, on_now):
        super().__init__(text, on_now)
        self.lbl.setStyleSheet(f"color: {DIM}; background: transparent; border: 1px dashed {EDGE}; "
                               f"border-radius: 12px; padding: 7px 12px;")
        self.now_btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {CYAN}; border: none; "
                                   f"border-radius: 6px; padding: 3px 8px; font: 8pt 'Segoe UI'; }}"
                                   f"QPushButton:hover {{ background: {PANEL2}; }}")

    def sent(self):
        super().sent()
        self.lbl.setStyleSheet(f"color: {TEXT}; background: {YOU_BG}; border: 1px solid {YOU_LINE}; "
                               f"border-radius: 12px; padding: 8px 12px;")


class _Input(_g._PasteLineEdit):
    MIN_H = 40


def open_train(show: bool = True):
    return _g.open_train(show)


def open_memory(show: bool = True):
    return _g.open_memory(show)


_MENU_CSS = _ui.TRAY_MENU_CSS
for _a, _b in (("#1f1f1d", PANEL), ("#e9e7e2", TEXT), ("#2e2e2b", BORDER), ("#282826", PANEL2),
               ("#6f6d67", FAINT), ("#6a98d6", CYAN)):
    _MENU_CSS = _MENU_CSS.replace(_a, _b)


class _FocusLight(QObject):
    def __init__(self, cb):
        super().__init__()
        self.cb = cb

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.FocusIn:
            self.cb(True)
        elif ev.type() == QEvent.Type.FocusOut:
            self.cb(False)
        return False

class _Tab(QPushButton):
    @staticmethod
    def css() -> str:
        return (f"QPushButton {{ background: transparent; color: {DIM}; border: none; border-radius: 0; "
                f"padding: 6px 11px 7px 11px; font: 9pt 'Segoe UI'; }}"
                f"QPushButton:hover {{ color: {TEXT}; }}"
                f"QPushButton:checked {{ color: {CYAN}; }}")


class _Underline(QWidget):
    def __init__(self, btn: QPushButton):
        super().__init__(btn)
        self.btn = btn
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        btn.toggled.connect(lambda _on: self.update())
        btn.installEventFilter(self)

    def eventFilter(self, obj, ev):
        from PyQt6.QtCore import QEvent
        if ev.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.setGeometry(0, self.btn.height() - 3, self.btn.width(), 3)
        return False

    def paintEvent(self, _):
        if not self.btn.isChecked():
            return
        from PyQt6.QtGui import QLinearGradient
        p = QPainter(self)
        w = self.width()
        g = QLinearGradient(0, 0, w, 0)
        c = QColor(CYAN)
        for at, a in ((0.0, 0), (0.25, 255), (0.75, 255), (1.0, 0)):
            c.setAlpha(a)
            g.setColorAt(at, QColor(c))
        p.fillRect(8, 1, w - 16, 2, QBrush(g))
        p.end()


class MKWindow(_g.MKWindow):

    HEAD_H = 58

    def _build_look(self):
        central = ui_snow.Page()
        central.setObjectName("mkroot")
        central.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        central.setStyleSheet(
            f"QWidget#mkroot {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 14px; }}"
            f"QToolTip {{ background: {PANEL2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px 6px; "
            f"font: 9pt 'Segoe UI'; }}" + _MENU_CSS)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._header())
        self._line = _g.StateLine()
        root.addWidget(self._line)
        self._notice = _g.NoticeStrip()
        root.addWidget(self._notice)
        try:
            import ai_providers as _ap
            self._notice_bridge = _g._NoticeBridge()
            self._notice_bridge.sig.connect(self._notice.say)
            _ap.NOTICE[0] = self._notice_bridge.sig.emit
            self._notice.say(_ap.notice_now())
        except Exception as e:
            print(f"[UI] AI notice: {e}")
        body_w = QWidget()
        body = QHBoxLayout(body_w)
        body.setContentsMargins(14, 12, 14, 0)
        body.setSpacing(12)
        self._left = QStackedWidget()
        chat_w = QWidget()
        chat_w.setLayout(self._chat_column())
        self._left.addWidget(chat_w)
        self._settings_page = None
        body.addWidget(self._left, stretch=1)
        body.addWidget(self._right_side())
        self._stack = QStackedWidget()
        self._stack.addWidget(body_w)
        self._memory = None
        self._train = None
        root.addWidget(self._stack, stretch=1)
        frow = QHBoxLayout()
        frow.setContentsMargins(0, 0, 2, 2)
        frow.addStretch()
        from PyQt6.QtWidgets import QSizeGrip
        grip = QSizeGrip(central)
        grip.setStyleSheet("background: transparent;")
        frow.addWidget(grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        root.addLayout(frow)

    def _header(self):
        graphite = _g.MKWindow._header(self)
        w = QFrame()
        w.setFixedHeight(self.HEAD_H)
        w.setStyleSheet("background: transparent; border: none;")
        h = QHBoxLayout(w)
        h.setContentsMargins(16, 0, 10, 0)
        h.setSpacing(0)
        self._dot = _StatusDot()
        h.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addSpacing(6)
        for text, col in (("JARVIS", TEXT), ("MK", CYAN)):
            t = QLabel(text)
            f = QFont("Segoe UI", 12, QFont.Weight.Bold)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.2)
            t.setFont(f)
            t.setStyleSheet(f"color: {col}; background: transparent;")
            h.addWidget(t, 0, Qt.AlignmentFlag.AlignVCenter)
            h.addSpacing(3)
        h.addSpacing(12)
        bar = QFrame()
        bar.setFixedSize(1, 16)
        bar.setStyleSheet(f"background: {BORDER}; border: none;")
        h.addWidget(bar, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addSpacing(12)
        self._status.setFont(QFont("Segoe UI", 9))
        h.addWidget(self._status, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addSpacing(6)
        h.addWidget(self._slow, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addStretch()
        self._upd_btn.setStyleSheet(_pill_css(10, "5px 12px").replace(f"color: {DIM}", f"color: {CYAN}", 1))
        h.addWidget(self._upd_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addSpacing(8)
        self._time.setStyleSheet(f"color: {FAINT}; background: transparent; border: none;")
        self._time.setFont(QFont("Segoe UI", 9))
        h.addWidget(self._time, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addSpacing(10)
        for b in (self._train_btn, self._mem_btn, self._set_btn):
            b.setStyleSheet(_Tab.css())
            b.setFixedHeight(self.HEAD_H - 14)
            _Underline(b)
            h.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        self._nav = None
        h.addSpacing(4)
        close = QPushButton("✕")
        close.setToolTip("Hide (Jarvis keeps running in the tray)")
        close.setFixedSize(32, 30)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.close)
        close.setStyleSheet(f"QPushButton {{ background: transparent; color: {FAINT}; border: none; border-radius: 8px; "
                            f"font: 9pt 'Segoe UI'; }} QPushButton:hover {{ background: {PANEL2}; color: {TEXT}; }}")
        h.addWidget(close, 0, Qt.AlignmentFlag.AlignVCenter)
        for lbl in (self._status, self._time, self._slow):
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._ghost_btn.setStyleSheet(_icon_css())
        self._code_btn.setStyleSheet(_icon_css())
        self._fresh_btn.setStyleSheet(_pill_css(9, "4px 10px"))
        self._stop_btn.setStyleSheet(_pill_css(9, "4px 12px") +
                                     f"QPushButton:hover {{ color: {RED}; border-color: #5a2028; }}")
        graphite.deleteLater()
        try:
            import notif_badge as _nb
            self._set_badge = _nb.Badge(self._mem_btn, dx=2, dy=-2)
            from PyQt6.QtCore import QTimer as _QT
            _QT.singleShot(1500, self.refresh_report_badges)
        except Exception as e:
            print(f"[UI] report badge: {e}")
        return w

    def _stage(self):
        top = QWidget()
        tb = QHBoxLayout(top)
        tb.setContentsMargins(4, 0, 2, 0)
        tb.setSpacing(4)
        tb.addWidget(self._ghost_btn)
        tb.addWidget(self._code_btn)
        tb.addSpacing(2)
        tb.addWidget(self._code_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        tb.addWidget(self._fresh_btn)
        tb.addStretch()
        tb.addWidget(self._stop_btn)
        tb.addWidget(self._mute_btn)
        self._sphere = ParticleSphere(min_h=110)
        self._sphere.adaptive = True
        self._sphere.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self._sphere.setMaximumHeight(250)
        return top, self._sphere

    @staticmethod
    def _chat_page(hint: str):
        inner = ui_snow.Page()
        inner.setStyleSheet(f"background: {PANEL};")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(14, 4, 14, 10)
        lay.setSpacing(2)
        lay.addStretch()
        empty = _label(hint, FAINT, 9)
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(empty)
        return inner, lay, empty

    def _chat_column(self):
        import ui_extras as _ux
        v = QVBoxLayout()
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        box = ui_snow.Pane()
        box.setObjectName("chatbox")
        box.setStyleSheet(f"QFrame#chatbox {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 16px; }}")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(8, 8, 2, 6)
        bl.setSpacing(0)
        top, sphere = self._stage()
        bl.addWidget(top)
        bl.addWidget(sphere, 3)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(
            f"QScrollArea {{ background: transparent; border: none; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 2px; }}"
            f"QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 30px; }}"
            f"QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}")
        inner, self._chat, self._empty = self._chat_page('Say "Jarvis", or type below.')
        self._pages = {"main": (inner, self._chat, self._empty)}
        self._chat_key = "main"
        self._scroll.setWidget(inner)
        bl.addWidget(self._scroll, 5)
        self._thinking_row = _ux.ThinkingRow()
        self._thinking_row.layout().setContentsMargins(0, 4, 0, 2)
        self._chat.addWidget(self._thinking_row)
        self._row_quiet = False
        self._qcard = _ux.QuestionCard()
        self._qcard.answered.connect(self._question_answered)
        self._qwrap = QWidget()
        ql = QHBoxLayout(self._qwrap)
        ql.setContentsMargins(12, 4, 12, 2)
        ql.addWidget(self._qcard)
        self._qwrap.hide()
        self._pending_files = []
        self._chips = QWidget()
        self._chips_row = QHBoxLayout(self._chips)
        self._chips_row.setContentsMargins(12, 6, 12, 0)
        self._chips_row.setSpacing(6)
        self._chips.hide()
        self._mode_chips = QWidget()
        self._mode_row = QHBoxLayout(self._mode_chips)
        self._mode_row.setContentsMargins(12, 6, 12, 0)
        self._mode_row.setSpacing(6)
        self._mode_chips.hide()
        self._caution = _ux.CautionBar()
        for wdg in (self._qwrap, self._chips, self._mode_chips, self._caution):
            bl.addWidget(wdg)
        v.addWidget(box, stretch=1)
        bar = ui_snow.Pane()
        bar.setObjectName("composer")
        self._bar_css = (lambda on: f"QFrame#composer {{ background: {PANEL}; border: 1px solid "
                                    f"{LIT_LINE if on else BORDER}; border-radius: 16px; }}")
        bar.setStyleSheet(self._bar_css(False))
        bar_lay = QVBoxLayout(bar)
        bar_lay.setContentsMargins(6, 5, 6, 5)
        bar_lay.setSpacing(0)
        row = QHBoxLayout()
        row.setSpacing(4)
        bar_lay.addLayout(row)
        attach = _g._PlusButton()
        attach.setToolTip("Attach a file (or paste / drop one in the box)")
        attach.setFixedSize(36, 36)
        attach.setCursor(Qt.CursorShape.PointingHandCursor)
        attach.clicked.connect(self._attach)
        attach.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 12px; }}"
                             f"QPushButton:hover {{ background: {PANEL2}; }}")
        self._input = _Input()
        self._input.files_added.connect(self._add_files)
        self._input.setPlaceholderText("Type to Jarvis…")
        self._input.returnPressed.connect(self._send)
        self._input.setStyleSheet(f"QPlainTextEdit {{ background: transparent; color: {TEXT}; border: none; "
                                  f"padding: 0 6px; font: 10pt 'Segoe UI'; "
                                  f"selection-background-color: {CYAN}; selection-color: {BG}; }}")
        pad = self._input.pad()
        self._input.setStyleSheet(self._input.styleSheet().replace("padding: 0 6px;", f"padding: {pad}px 6px;")
                                  + f"QScrollBar:vertical {{ background: transparent; width: 6px; margin: 4px 1px; }}"
                                  f"QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; }}"
                                  f"QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}")
        self._focus_watch = _FocusLight(lambda on: bar.setStyleSheet(self._bar_css(on)))
        self._input.installEventFilter(self._focus_watch)
        self._send_btn = QPushButton("Send")
        self._send_btn.setToolTip("Send (Enter)")
        self._send_btn.setFixedHeight(36)
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.clicked.connect(self._send)
        self._input.edited.connect(self._paint_send)
        self._tools_btn = _ux.ToolsButton()
        self._tools_btn.clicked.connect(self._open_tools)
        self._brain_btn = _ux.BrainButton()
        self._brain_btn.clicked.connect(self._toggle_deep)
        self._tools_btn.setFixedSize(28, 36)
        self._brain_btn.setFixedSize(28, 36)
        self._mic_btn = _ux.MicButton()
        self._mic_btn.setFixedSize(32, 32)
        self._mic_btn.clicked.connect(self._mic_clicked)
        self._dict_base = ""
        self._input.set_corner(self._mic_btn)
        row.addWidget(attach, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self._input, stretch=1)
        row.addWidget(self._tools_btn, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self._brain_btn, 0, Qt.AlignmentFlag.AlignBottom)
        row.addSpacing(2)
        row.addWidget(self._send_btn, 0, Qt.AlignmentFlag.AlignBottom)
        self._listen_setup(bar_lay, _g._PlusButton(), attach)
        self._bar = bar
        self._paint_send("")
        bw = QWidget()
        bwl = QVBoxLayout(bw)
        bwl.setContentsMargins(0, 0, 0, 10)
        bwl.addWidget(bar)
        v.addWidget(bw)
        return v

    def _listen_back(self) -> str:
        return PANEL

    def _listen_css(self, on: bool):
        pass

    def _right_side(self):
        side = _g.MKWindow._right_side(self)
        self._side_switch.setStyleSheet(_icon_css())
        try:
            self._side_title.setText(self._side_title.text().upper())
            self._side_title.setFont(_caps("x").font())
            self._side_title.setStyleSheet(f"color: {FAINT}; background: transparent; border: none;")
        except Exception:
            pass
        card = ui_snow.Pane()
        card.setObjectName("side")
        card.setStyleSheet(f"QFrame#side {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 16px; }}")
        card.setFixedWidth(side.width() + 2 if side.width() > 50 else 292)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(1, 4, 1, 4)
        cl.addWidget(side)
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 10)
        wl.addWidget(card)
        return wrap

    def _paint_side(self, code: bool):
        super()._paint_side(code)
        try:
            self._side_title.setText(self._side_title.text().upper())
        except Exception:
            pass

    def _sidebar(self):
        sc = _g.MKWindow._sidebar(self)
        inner = sc.widget()
        v = inner.layout()
        v.setContentsMargins(18, 14, 16, 14)
        v.setSpacing(18)
        names = {"Now": "Right now", "Switches": "Quick switches", "Open": "Open", "Learned": "Learned lately"}
        for i in range(v.count()):
            sec = v.itemAt(i).widget()
            if not isinstance(sec, _g.Section):
                continue
            head = sec.lay.itemAt(0).widget()
            cap = _caps(names.get(head.text(), head.text()))
            head.setText(cap.text())
            head.setFont(cap.font())
            head.setStyleSheet(f"color: {FAINT}; background: transparent; border: none;")
            cap.deleteLater()
        self._talk_slider.setStyleSheet(
            f"QSlider {{ background: transparent; border: none; }}"
            f"QSlider::groove:horizontal {{ height: 3px; background: {BORDER}; border: none; border-radius: 1px; "
            f"margin: 0 6px; }}"
            f"QSlider::sub-page:horizontal {{ height: 3px; background: {CYAN}; border-radius: 1px; margin: 0 6px; }}"
            f"QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -5px -6px; border-radius: 6px; "
            f"background: {TEXT}; border: 2px solid {CYAN}; }}")
        return sc

    def _paint_style_btns(self, cur):
        for k, b in self._style_btns.items():
            on = k == cur
            b.setStyleSheet(f"QPushButton {{ background: {LIT_BG if on else 'transparent'}; color: {CYAN if on else DIM}; "
                            f"border: 1px solid {LIT_LINE if on else BORDER}; border-radius: 8px; padding: 3px 10px; "
                            f"font: 8pt 'Segoe UI'; }} QPushButton:hover {{ color: {TEXT}; }}")

    def _style_mute(self):
        on = self._muted
        self._mute_btn.setText("Unmute" if on else "Mute")
        if on:
            self._mute_btn.setStyleSheet(
                f"QPushButton {{ background: #2a1116; color: {RED}; border: 1px solid #5a2028; border-radius: 9px; "
                f"padding: 4px 12px; font: 9pt 'Segoe UI'; }}")
        else:
            self._mute_btn.setStyleSheet(_pill_css(9, "4px 12px"))

    def _paint_send(self, text: str):
        ready = bool((text or "").strip()) or bool(getattr(self, "_pending_files", None))
        self._send_btn.setEnabled(ready)
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor if ready else Qt.CursorShape.ArrowCursor)
        self._send_btn.setStyleSheet(
            f"QPushButton {{ background: {LIT_BG if ready else 'transparent'}; color: {CYAN if ready else FAINT}; "
            f"border: 1px solid {LIT_LINE if ready else 'transparent'}; border-radius: 12px; padding: 0 16px; "
            f"font: 600 10pt 'Segoe UI'; }} QPushButton:hover {{ border-color: {CYAN}; }}")

    def _apply_state(self, state: str):
        super()._apply_state(state)
        st = self._state
        self._sphere.state = st
        self._dot.set_state(st)
        self._status.setStyleSheet(f"color: {MINT if st == 'RECORDING' else RED if st == 'MUTED' else DIM}; "
                                   f"background: transparent; border: none;")

    def set_incognito_ui(self, on: bool):
        super().set_incognito_ui(on)
        self._dot.set_state(self._state)

    def _message(self, who: str, text: str, used: tuple | None = None):
        return Bubble(who, text, used)

    def _queued_msg(self, text: str, on_now):
        return Queued(text, on_now)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() < self.HEAD_H:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._sphere.paused = True
            e.accept()

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self._sphere.paused = False
