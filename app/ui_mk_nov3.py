"""The "Classic" window look (Settings > Window style > Classic; config window_style = "nov3").

Navy and glowing cyan, the turning particle sphere, round chat bubbles and bordered panels: the way JarvisMK's window
looked on Nov 3, tidied up (b372, Dec 7).

b372: Classic hadn't changed since Nov 3, so it was missing everything added since (formatted replies, file cards,
queued messages, the thinking line, Deep think, Tools, Code mode, Settings and Report a bug inside the window, the tour,
What's New, first setup, timer and alarm cards, incognito...). It is now the SAME window as Graphite (ui_mk.MKWindow,
so it gets every feature, now and later) with its own layout: _build_look, the header, the sphere stage, the chat
panel, the bubbles and the side cards are made here. The shared pieces (ui_mk, ui_extras, Memory, Train voice,
What's New...) come up in Classic's colours when this look is picked (theme.CLASSIC).
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QPointF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                             QVBoxLayout, QWidget)

import ui as _ui
import ui_mk as _g                      # Graphite: the window's behaviour, shared by both looks

API_FILE = _ui.API_FILE

# palette (the same values as theme.CLASSIC)
BG, PANEL, PANEL2, BORDER = "#070b10", "#0d131a", "#111a23", "#1b2633"
TEXT, DIM, FAINT = "#e6edf3", "#8b98a5", "#56616d"
CYAN, MINT, BLUE, AMBER, RED = "#4fd1ff", "#3dffb0", "#2f8cff", "#ffb547", "#ff5d6c"
EDGE = "#243447"                        # a border under the mouse
LIT_BG, LIT_LINE = "#0f2433", "#1f5a78"   # a lit (picked / on) button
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
    """The sphere's colour for a state (grey while incognito, like the pop-up)."""
    try:
        return _g._orb_rgb(state)
    except Exception:
        return STATE_RGB.get(state, STATE_RGB["LISTENING"])


class ParticleSphere(QWidget):
    """The centrepiece of the window: a slowly turning sphere of ~1,100 glowing particles with a soft,
    wavy edge (cyan at the rim, white inside) over a faint dot grid. Listening = the surface ripples with
    your voice; thinking = it spins up and swirls; speaking = it breathes out with his voice.
    (first_setup.py's Classic preview uses it too.)"""
    N = 1100

    def __init__(self, parent=None, lattice: bool = False, n: int | None = None, grid: bool = True,
                 min_h: int = 220, dot_scale: float = 1.0, pop: bool = False):
        super().__init__(parent)
        self.pop = pop                                          # the on-screen pop-up: a touch brighter + a shadow
        import numpy as np
        self.np = np
        if n:
            self.N = n
        self.grid, self.alpha, self.dot_scale = grid, 1.0, dot_scale
        self.setMinimumHeight(min_h)
        rng = np.random.default_rng(7)
        if lattice:                                             # neat rows (the pop-up look)
            i = np.arange(self.N) + 0.5
            phi = np.arccos(1 - 2 * i / self.N)
            th = np.pi * (1 + 5 ** 0.5) * i
            self.pts = np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], axis=1)
        else:
            v = rng.normal(size=(self.N, 3))                    # scattered randomly, not in neat rows
            v /= np.linalg.norm(v, axis=1, keepdims=True)
            depth = np.where(rng.random(self.N) < 0.8, 0.94 + 0.08 * rng.random(self.N),
                             0.55 + 0.4 * rng.random(self.N))
            self.pts = v * depth[:, None]                       # mostly a shell, some sparkle inside
        self.dirs = rng.normal(size=(4, 3))
        self.dirs /= np.linalg.norm(self.dirs, axis=1, keepdims=True)
        self.twinkle = rng.random(self.N) * 6.28
        self.state = "LISTENING"
        self.p = {"radius": 1.0, "amp": 0.05, "spin": 0.18, "twist": 0.0, "bright": 0.85}
        self.yaw = 0.0
        self.lv = 0.0
        self._last = time.time()
        self._grid = None
        self.col = list(STATE_RGB["LISTENING"])
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._tick)
        self._tmr.start(33)                                   # ~30 fps, only while the window is open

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
        now = time.time()
        dt = min(0.1, now - self._last)
        self._last = now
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
        for y in range(step // 2, h, step):
            for x in range(step // 2, w, step):
                big = (x // step) % 6 == 0 and (y // step) % 6 == 0
                g.setBrush(QColor(79, 209, 255, 55 if big else 22))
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
        A = max(0.0, min(1.0, self.alpha))
        t = time.time()
        P = self.p
        w, h = self.width(), self.height()
        R = min(w, h) * 0.40 * P["radius"]
        cx, cy = w / 2, h / 2
        pts = self.pts
        # wavy, lumpy surface (like the edge in your picture)
        n = sum(np.sin(pts @ d * (3 + j) + t * (0.9 + 0.35 * j)) for j, d in enumerate(self.dirs)) / 2.2
        r = 1 + P["amp"] * n
        # turn: yaw, plus a swirl that twists the poles against the middle while thinking
        ang = self.yaw + P["twist"] * pts[:, 2] * np.sin(t * 1.3)
        ca, sa = np.cos(ang), np.sin(ang)
        x = pts[:, 0] * ca - pts[:, 1] * sa
        y = pts[:, 0] * sa + pts[:, 1] * ca
        z = pts[:, 2]
        tilt = 0.35                                             # look at it slightly from above
        y2 = y * np.cos(tilt) - z * np.sin(tilt)
        z2 = y * np.sin(tilt) + z * np.cos(tilt)
        sx = cx + x * r * R
        sy = cy - z2 * r * R
        depth = (y2 + 1) / 2                                    # 0 = back, 1 = front
        rim = 1 - np.abs(y2) ** 0.6                             # near the silhouette edge
        tw = 0.75 + 0.25 * np.sin(self.twinkle + t * 2.3)
        alpha = (0.18 + 0.82 * depth) * tw * P["bright"]
        if self.pop:                                            # stands out over any background
            alpha = np.minimum(1.0, (0.30 + 0.70 * depth) * tw * P["bright"] * 1.25)
        size = 0.7 + 1.7 * depth + 0.9 * rim * depth
        cr, cg, cb = (int(c) for c in self.col)
        if self.pop:
            # faint soft shadow behind it: invisible on dark screens, keeps it readable on white pages
            sh = QRadialGradient(QPointF(cx, cy), R * 1.22)
            sh.setColorAt(0.0, QColor(4, 10, 18, int(150 * A)))
            sh.setColorAt(0.7, QColor(4, 10, 18, int(95 * A)))
            sh.setColorAt(1.0, QColor(4, 10, 18, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(sh))
            p.drawEllipse(QPointF(cx, cy), R * 1.22, R * 1.22)
        # soft glow behind the sphere
        glow = QRadialGradient(QPointF(cx, cy), R * 1.35)
        glow.setColorAt(0.0, QColor(cr, cg, cb, min(255, int((26 + 40 * self.lv) * A * (1.6 if not self.grid else 1)
                                                             * (1.6 if self.pop else 1)))))
        glow.setColorAt(1.0, QColor(cr, cg, cb, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(QPointF(cx, cy), R * 1.35, R * 1.35)
        # draw in buckets (one pen per bucket = fast)
        bucket = np.clip((alpha * 5).astype(int), 0, 4) * 3 + np.clip((size / 1.2).astype(int), 0, 2)
        cyanish = rim > 0.55
        for b in np.unique(bucket):
            for edge in (False, True):
                sel = (bucket == b) & (cyanish == edge)
                if not sel.any():
                    continue
                a = int(255 * min(1.0, (b // 3 + 0.5) / 5) * A)
                sz = (0.9 + 1.0 * (b % 3)) * self.dot_scale
                if edge:
                    c = QColor(cr, cg, cb, a)                    # rim: the state colour
                else:
                    c = QColor(225, 245, 255, int(a * 0.85))    # inside: white-ish
                pen = QPen(c, sz)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawPoints(QPolygonF([QPointF(float(xx), float(yy)) for xx, yy in zip(sx[sel], sy[sel])]))
        p.end()


# ── window pieces ─────────────────────────────────────────────────────────────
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
    """Classic's bordered pill button (lit = picked: the page that's open, a switch that's on)."""
    return (f"QPushButton {{ background: {PANEL}; color: {DIM}; border: 1px solid {BORDER}; "
            f"border-radius: {radius}px; padding: {pad}; font: 9pt 'Segoe UI'; }}"
            f"QPushButton:hover {{ color: {TEXT}; border-color: {EDGE}; }}"
            f"QPushButton:checked {{ color: {hover}; background: {LIT_BG}; border-color: {LIT_LINE}; }}"
            f"QPushButton:disabled {{ color: {FAINT}; }}")


def _icon_css() -> str:
    """The small icon buttons that sit on a panel (the eye, </>, the side switch)."""
    return (f"QPushButton {{ background: transparent; border: none; border-radius: 8px; }}"
            f"QPushButton:hover {{ background: {PANEL2}; }}"
            f"QPushButton:checked {{ background: {LIT_BG}; }}")


class Card(QFrame):
    """A side panel: a navy card with a small capital title (b372: wraps the side's sections)."""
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
    """A small glowing dot by the status, in the state's colour."""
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
    """One line of the chat in Classic's round bubbles. b372: his replies formatted (bold, lists, tables, code), and
    the tool you picked tagged over your message ("Used My screen")."""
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
            l.setWordWrap(False)                        # fits on one line: never wrap it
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
    """Typed while he's busy: waits faded (dashed) with "Send now"; when its turn comes it becomes your bubble."""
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
    """The typing box (Graphite's: paste / drop files, Shift+Enter, the mic inside), a little taller."""
    MIN_H = 40


def open_train(show: bool = True):
    """From any thread: open (or close) the Train voice screen."""
    return _g.open_train(show)


def open_memory(show: bool = True):
    """From any thread: switch Jarvis's window to his Memory (or back to chat) and bring it up."""
    return _g.open_memory(show)


_MENU_CSS = _ui.TRAY_MENU_CSS
for _a, _b in (("#1f1f1d", PANEL), ("#e9e7e2", TEXT), ("#2e2e2b", BORDER), ("#282826", PANEL2),
               ("#6f6d67", FAINT), ("#6a98d6", CYAN)):
    _MENU_CSS = _MENU_CSS.replace(_a, _b)


class MKWindow(_g.MKWindow):
    """Classic: Graphite's window (every feature) laid out the Classic way."""

    # ── layout ──
    def _build_look(self):
        central = QWidget()
        central.setObjectName("mkroot")
        central.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        central.setStyleSheet(
            f"QWidget#mkroot {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0b1520, stop:0.22 {BG}, "
            f"stop:1 {BG}); border: 1px solid {BORDER}; border-radius: 14px; }}"
            f"QToolTip {{ background: {PANEL2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px 6px; "
            f"font: 9pt 'Segoe UI'; }}" + _MENU_CSS)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 12, 16, 6)
        root.setSpacing(10)
        root.addWidget(self._header())
        self._line = _g.StateLine()                      # listening / thinking / speaking, as a thin line
        root.addWidget(self._line)
        self._notice = _g.NoticeStrip()                  # "a backup AI is answering: replies may be slower"
        self._notice.setStyleSheet(f"QFrame#aiNotice {{ background: {PANEL}; border: 1px solid {BORDER}; "
                                   f"border-radius: 10px; }}")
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
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(12)
        self._left = QStackedWidget()                    # the chat side; Settings / Report a bug show here instead
        chat_w = QWidget()
        chat_w.setLayout(self._chat_column())
        self._left.addWidget(chat_w)
        self._settings_page = None
        body.addWidget(self._left, stretch=1)
        body.addWidget(self._right_side())
        self._stack = QStackedWidget()                   # page 0: chat · Memory / Train voice (built the first time)
        self._stack.addWidget(body_w)
        self._memory = None
        self._train = None
        root.addWidget(self._stack, stretch=1)
        frow = QHBoxLayout()
        frow.setContentsMargins(0, 0, 0, 0)
        frow.addStretch()
        from PyQt6.QtWidgets import QSizeGrip
        grip = QSizeGrip(central)                        # drag the corner to resize
        grip.setStyleSheet("background: transparent;")
        frow.addWidget(grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        root.addLayout(frow)

    def _header(self):
        graphite = _g.MKWindow._header(self)             # makes the buttons, the slow note and the update badge
        w = QFrame()
        w.setStyleSheet("background: transparent; border: none;")
        h = QHBoxLayout(w)
        h.setContentsMargins(2, 0, 0, 0)
        h.setSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(1)
        title = QLabel("JARVIS MK")
        f = QFont("Segoe UI", 15, QFont.Weight.Bold)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        title.setFont(f)
        title.setStyleSheet(f"color: {TEXT}; background: transparent;")
        col.addWidget(title)
        st = QHBoxLayout()
        st.setSpacing(5)
        self._dot = _StatusDot()
        st.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self._status.setFont(QFont("Segoe UI", 9))
        st.addWidget(self._status, 0, Qt.AlignmentFlag.AlignVCenter)
        st.addWidget(self._slow, 0, Qt.AlignmentFlag.AlignVCenter)
        st.addStretch()
        col.addLayout(st)
        h.addLayout(col)
        h.addStretch()
        self._upd_btn.setStyleSheet(_pill_css(10, "5px 12px").replace(f"color: {DIM}", f"color: {CYAN}", 1))
        h.addWidget(self._upd_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self._time.setStyleSheet(f"color: {DIM}; background: transparent; border: none;")
        self._time.setFont(QFont("Segoe UI", 11))
        h.addWidget(self._time, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addSpacing(4)
        # the pages: one segmented pill (the open one lit)
        nav = QFrame()
        nav.setObjectName("nav")
        nav.setStyleSheet(f"QFrame#nav {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px; }}")
        nl = QHBoxLayout(nav)
        nl.setContentsMargins(3, 3, 3, 3)
        nl.setSpacing(2)
        for b in (self._train_btn, self._mem_btn, self._set_btn):
            b.setStyleSheet(f"QPushButton {{ background: transparent; color: {DIM}; border: none; border-radius: 9px; "
                            f"padding: 5px 12px; font: 9pt 'Segoe UI'; }}"
                            f"QPushButton:hover {{ color: {TEXT}; background: {PANEL2}; }}"
                            f"QPushButton:checked {{ color: {CYAN}; background: {LIT_BG}; }}")
            nl.addWidget(b)
        self._nav = nav
        h.addWidget(nav, 0, Qt.AlignmentFlag.AlignVCenter)
        close = QPushButton("—")
        close.setToolTip("Close (Jarvis keeps running in the tray)")
        close.setFixedSize(34, 34)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.close)
        close.setStyleSheet(f"QPushButton {{ background: transparent; color: {DIM}; border: none; border-radius: 10px; "
                            f"font: 11pt 'Segoe UI'; }} QPushButton:hover {{ background: {PANEL2}; color: {TEXT}; }}")
        h.addWidget(close, 0, Qt.AlignmentFlag.AlignVCenter)
        # the stage's buttons (they sit on the sphere's panel: incognito, Code mode / Stop, Mute)
        self._ghost_btn.setStyleSheet(_icon_css())
        self._code_btn.setStyleSheet(_icon_css())
        self._fresh_btn.setStyleSheet(_pill_css(9, "4px 10px"))
        self._stop_btn.setStyleSheet(_pill_css(9, "5px 12px") +
                                     f"QPushButton:hover {{ color: {RED}; border-color: #5a2028; }}")
        graphite.deleteLater()                           # (its title and ✕; everything else moved here)
        return w

    def _stage(self):
        """The sphere, on its panel, with the eye / </> on the left and Stop / Mute on the right."""
        frame = QFrame()
        frame.setObjectName("stage")
        frame.setStyleSheet(f"QFrame#stage {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 14px; }}")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(8, 6, 8, 6)
        fl.setSpacing(0)
        tb = QHBoxLayout()
        tb.setContentsMargins(2, 0, 2, 0)
        tb.setSpacing(4)
        tb.addWidget(self._ghost_btn)
        tb.addWidget(self._code_btn)
        tb.addSpacing(2)
        tb.addWidget(self._code_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        tb.addWidget(self._fresh_btn)
        tb.addStretch()
        tb.addWidget(self._stop_btn)
        tb.addWidget(self._mute_btn)
        fl.addLayout(tb)
        self._sphere = ParticleSphere(min_h=150)
        fl.addWidget(self._sphere, 1)
        return frame

    @staticmethod
    def _chat_page(hint: str):
        inner = QWidget()
        inner.setStyleSheet(f"background: {PANEL};")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(14, 12, 14, 10)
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
        v.addWidget(self._stage(), stretch=4)
        box = QFrame()                                   # the conversation, on its own panel
        box.setObjectName("chatbox")
        box.setStyleSheet(f"QFrame#chatbox {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 14px; }}")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(1, 1, 1, 6)
        bl.setSpacing(0)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(
            f"QScrollArea {{ background: transparent; border: none; border-radius: 13px; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 8px; margin: 8px 2px; }}"
            f"QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 30px; }}"
            f"QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}")
        inner, self._chat, self._empty = self._chat_page('Say "Jarvis", or type below.')
        self._pages = {"main": (inner, self._chat, self._empty)}
        self._chat_key = "main"
        self._scroll.setWidget(inner)
        bl.addWidget(self._scroll, stretch=1)
        # his question (preset answers), the files waiting to go, the picked tool / time, the yellow cautions
        self._thinking_row = _ux.ThinkingRow()
        self._thinking_row.layout().setContentsMargins(0, 4, 0, 2)
        self._chat.addWidget(self._thinking_row)        # (the last line of the conversation; his reply takes its place)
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
        v.addWidget(box, stretch=5)
        # the typing bar
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        attach = _g._PlusButton()
        attach.setToolTip("Attach a file (or paste / drop one in the box)")
        attach.setFixedSize(40, 40)
        attach.setCursor(Qt.CursorShape.PointingHandCursor)
        attach.clicked.connect(self._attach)
        attach.setStyleSheet(f"QPushButton {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px; }}"
                             f"QPushButton:hover {{ border-color: {CYAN}; }}")
        self._input = _Input()
        self._input.files_added.connect(self._add_files)
        self._input.setPlaceholderText("Type to Jarvis…")
        self._input.returnPressed.connect(self._send)
        self._input.setStyleSheet(f"QPlainTextEdit {{ background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER}; "
                                  f"border-radius: 12px; padding: 0 12px; font: 10pt 'Segoe UI'; "
                                  f"selection-background-color: {CYAN}; selection-color: {BG}; }}"
                                  f"QPlainTextEdit:focus {{ border-color: {CYAN}; }}")
        pad = self._input.pad()
        self._input.setStyleSheet(self._input.styleSheet().replace("padding: 0 12px;", f"padding: {pad}px 12px;")
                                  + f"QScrollBar:vertical {{ background: transparent; width: 6px; margin: 4px 1px; }}"
                                  f"QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; }}"
                                  f"QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}")
        self._send_btn = QPushButton("Send")
        self._send_btn.setToolTip("Send (Enter)")
        self._send_btn.setFixedHeight(40)
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.clicked.connect(self._send)
        self._input.edited.connect(self._paint_send)
        self._tools_btn = _ux.ToolsButton()
        self._tools_btn.clicked.connect(self._open_tools)
        self._brain_btn = _ux.BrainButton()
        self._brain_btn.clicked.connect(self._toggle_deep)
        self._tools_btn.setFixedSize(28, 40)
        self._brain_btn.setFixedSize(28, 40)
        self._mic_btn = _ux.MicButton()                  # talk to type
        self._mic_btn.setFixedSize(32, 32)
        self._mic_btn.clicked.connect(self._mic_clicked)
        self._dict_base = ""
        self._input.set_corner(self._mic_btn)
        row.addWidget(attach, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self._input, stretch=1)
        row.addWidget(self._tools_btn, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self._brain_btn, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self._send_btn, 0, Qt.AlignmentFlag.AlignBottom)
        self._bar = bar
        self._paint_send("")
        v.addWidget(bar)
        return v

    def _right_side(self):
        side = _g.MKWindow._right_side(self)
        self._side_switch.setStyleSheet(_icon_css())
        return side

    def _sidebar(self):
        """Graphite's side (Now, Switches, Open, Learned, with their switches and the Talking slider), each part on
        a Classic card."""
        sc = _g.MKWindow._sidebar(self)
        inner = sc.widget()
        v = inner.layout()
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        names = {"Now": "Right now", "Switches": "Quick switches", "Open": "Open", "Learned": "Learned lately"}
        secs = [v.itemAt(i).widget() for i in range(v.count())
                if isinstance(v.itemAt(i).widget(), _g.Section)]
        for sec in secs:
            i = v.indexOf(sec)
            v.removeWidget(sec)
            head = sec.lay.itemAt(0).widget()
            title = names.get(head.text(), head.text())
            head.hide()
            sec.lay.removeWidget(head)
            card = Card(title, sec)
            v.insertWidget(i, card)
            if sec is getattr(self, "_sw_section", None):
                self._sw_section = card                  # (the tour points at the whole card)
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
            b.setStyleSheet(f"QPushButton {{ background: {LIT_BG if on else PANEL2}; color: {CYAN if on else DIM}; "
                            f"border: 1px solid {LIT_LINE if on else BORDER}; border-radius: 8px; padding: 3px 10px; "
                            f"font: 8pt 'Segoe UI'; }} QPushButton:hover {{ color: {TEXT}; }}")

    # ── looks of things that change ──
    def _style_mute(self):
        on = self._muted
        self._mute_btn.setText("Unmute" if on else "Mute")
        if on:
            self._mute_btn.setStyleSheet(
                f"QPushButton {{ background: #2a1116; color: {RED}; border: 1px solid #5a2028; border-radius: 9px; "
                f"padding: 5px 12px; font: 9pt 'Segoe UI'; }}")
        else:
            self._mute_btn.setStyleSheet(_pill_css(9, "5px 12px"))

    def _paint_send(self, text: str):
        ready = bool((text or "").strip()) or bool(getattr(self, "_pending_files", None))
        self._send_btn.setEnabled(ready)
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor if ready else Qt.CursorShape.ArrowCursor)
        self._send_btn.setStyleSheet(
            f"QPushButton {{ background: {LIT_BG if ready else PANEL}; color: {CYAN if ready else FAINT}; "
            f"border: 1px solid {LIT_LINE if ready else BORDER}; border-radius: 12px; padding: 0 16px; "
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

    # drag the window by its header (there's no Windows title bar)
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() < 64:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            e.accept()
