from __future__ import annotations

import json
import math
import time
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(key: str, value):
    d = json.loads(CFG.read_text(encoding="utf-8"))
    d[key] = value
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")


def self_changes_on() -> bool:
    return _cfg().get("self_changes", True) is not False


def set_self_changes(on: bool) -> str:
    _write("self_changes", bool(on))
    return ("He can change his own settings again (with a reason, never yours from the last 60 days)." if on else
            "He won't change his own settings any more; he'll suggest it instead.")


BG, SURF, SURF2, LINE = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
TEXT, DIM, FAINT = "#e9e7e2", "#a3a098", "#6f6d67"
ACC, RED = "#6a98d6", "#e0675c"
FONT = "Segoe UI"
try:
    import theme as _theme
    if not _theme.is_new():
        BG, SURF, SURF2, LINE = "#0b0f14", "#111821", "#1f2a36", "#1f2a36"
        TEXT, DIM, FAINT = "#e6edf3", "#8b98a5", "#56616d"
        ACC, RED = "#4fd1ff", "#f87171"
except Exception:
    pass

try:
    from PyQt6.QtCore import Qt, QRectF, QSize, pyqtSignal, QObject, QTimer, QVariantAnimation, QEasingCurve
    from PyQt6.QtGui import QColor, QPainter, QFont, QLinearGradient, QPainterPath, QPen
    from PyQt6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget
    _QT = True
except Exception:
    _QT = False


def _rows():
    def sc_get():
        import speaker_check
        return speaker_check.selected()

    def sc_set(on):
        import speaker_check
        return speaker_check.set_on(on)

    def bg_get():
        return _cfg().get("background_brain") is True

    def bg_set(on):
        import background_brain
        return background_brain.set_on(on)

    def ask_get():
        import background_brain
        return background_brain.ask_first()

    def ask_set(on):
        import background_brain
        return background_brain.set_ask_first(on)

    def ah_get():
        return bool(_cfg().get("act_ahead", False))

    def ah_set(on):
        _write("act_ahead", bool(on))
        return ("Act ahead on: when what you say makes your next step obvious, he does it and tells you." if on
                else "Act ahead off: he only does what you ask.")

    def att_rows():
        try:
            import attitude as A
        except Exception:
            return []
        out = []
        for k, v in A.MODES.items():
            out.append((f"attitude_{k}", f"Attitude: {v['name']}", v["what"],
                        (lambda k=k: A.current() == k),
                        (lambda on, k=k: A.set_mode(k if on else ""))))
        return out

    return att_rows() + [
        ("background", "Background thinking",
         "He runs auto-lock, what he says on his own and small fixes himself. Costs up to $1 a day on your AI "
         "key.", bg_get, bg_set),
        ("brain_ask_first", "Ask first",
         "He asks before anything big.", ask_get, ask_set),
        ("speaker_check", "Speaker check",
         "Only obeys your voice.",
         sc_get, sc_set),
        ("act_ahead", "Act ahead",
         "He does your obvious next step himself. Say \"fine, I'll use Netflix\" and he opens it.",
         ah_get, ah_set),
    ]


if _QT:
    def _label(text, color=TEXT, size=10, bold=False, wrap=True):
        l = QLabel(text)
        f = QFont(FONT, size)
        f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        l.setFont(f)
        l.setWordWrap(wrap)
        l.setStyleSheet(f"color: {color}; background: transparent; border: none;")
        return l

    class Toggle(QAbstractButton):
        def __init__(self, on=False, enabled=True):
            super().__init__()
            self.setCheckable(True)
            self.setChecked(bool(on))
            self.setEnabled(enabled)
            self.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)
            self.setFixedSize(QSize(38, 22))
            self._k = None
            try:
                import motion
                self._k = motion.Springs(self, self.update)
                self._k.add("k", 1.0 if on else 0.0, 0.22, 0.06)
                self.toggled.connect(lambda v: self._k.to("k", 1.0 if v else 0.0))
            except Exception:
                self._k = None
            self._surge, self._t = False, 0.0
            self._tick = QTimer(self)
            self._tick.setInterval(33)
            self._tick.timeout.connect(self._step)

        def nextCheckState(self):
            ask = getattr(self, "ask", None)
            if ask is not None:
                try:
                    ok = bool(ask(not self.isChecked()))
                except Exception:
                    ok = False
                if not ok:
                    return
            super().nextCheckState()

        def checkStateSet(self):
            super().checkStateSet()
            if not hasattr(self, "_tick"):
                return
            if self._k is not None:
                self._k.to("k", 1.0 if self.isChecked() else 0.0)
            self._surge_run()

        def _surge_run(self):
            want = self._surge and self.isChecked()
            if want and not self._tick.isActive():
                self._tick.start()
            elif not want and self._tick.isActive():
                self._tick.stop()
                self.update()

        def _step(self):
            self._t = (self._t + 0.033 / 2.5) % 1.0
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            on, live = self.isChecked(), self.isEnabled()
            k = self._k.value("k") if self._k is not None else (1.0 if on else 0.0)
            c = max(0.0, min(1.0, k))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_mix(QColor(SURF2), QColor(getattr(self, "on_color", None) or ACC), c))
            if not live:
                p.setOpacity(0.45)
            p.drawRoundedRect(QRectF(1, 2, 36, 18), 9, 9)
            p.setBrush(_mix(QColor(DIM if live else FAINT), QColor(BG), c))
            if self._surge and self._tick.isActive() and c > 0.5:
                track = QPainterPath()
                track.addRoundedRect(QRectF(1, 2, 36, 18), 9, 9)
                p.save()
                p.setClipPath(track)
                for off in (0.0,):
                    t = (self._t + off) % 1.0
                    cx = -10 + 58 * t
                    g = QLinearGradient(cx - 9, 0, cx + 9, 0)
                    hi = QColor(255, 255, 255, 0)
                    g.setColorAt(0.0, hi)
                    g.setColorAt(0.5, QColor(225, 238, 255, round(85 * c)))
                    g.setColorAt(1.0, hi)
                    p.fillRect(QRectF(cx - 9, 2, 18, 18), g)
                p.restore()
                p.setPen(QPen(QColor(150, 190, 245, round(90 * c)), 1.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(0.5, 1.5, 37, 19), 9.5, 9.5)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_mix(QColor(DIM if live else FAINT), QColor(BG), c))
            x = 4 + 16 * k
            p.drawEllipse(QRectF(x, 5, 12, 12))
            p.end()

        def showEvent(self, e):
            super().showEvent(e)
            self._surge_run()

        def hideEvent(self, e):
            super().hideEvent(e)
            if self._tick.isActive():
                self._tick.stop()

    class FullAccessStrip(QFrame):
        H = 30

        def __init__(self, deep="#3a67b0", text="#9dbcf0", radius=10):
            super().__init__()
            self.setObjectName("faStrip")
            d = QColor(deep)
            self.setStyleSheet(f"QFrame#faStrip {{ background: rgba({d.red()}, {d.green()}, {d.blue()}, 77); "
                               f"border: none; border-bottom: 1px solid rgba({d.red()}, {d.green()}, {d.blue()}, 120);"
                               f" border-top-left-radius: {radius - 1}px; border-top-right-radius: {radius - 1}px; }}")
            self._txt = QColor(text)
            h = QHBoxLayout(self)
            h.setContentsMargins(14, 0, 14, 0)
            h.setSpacing(8)
            icon = QWidget()
            icon.setFixedSize(14, 16)
            icon.paintEvent = lambda _e, w=icon: self._shield(w)
            h.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
            lab = _label("Full access is on. Jarvis can do anything you ask on this PC.", text, 8, bold=True,
                         wrap=False)
            h.addWidget(lab, 1, Qt.AlignmentFlag.AlignVCenter)
            self.setFixedHeight(0)
            self._anim = QVariantAnimation(self)
            self._anim.setDuration(165)
            self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._anim.valueChanged.connect(lambda v: self.setFixedHeight(int(v)))

        def _shield(self, w):
            p = QPainter(w)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            cx, cy, s = w.width() / 2, w.height() / 2, 6.5
            path = QPainterPath()
            path.moveTo(cx, cy - s)
            path.lineTo(cx + s * 0.9, cy - s * 0.72)
            path.lineTo(cx + s * 0.9, cy - s * 0.05)
            path.cubicTo(cx + s * 0.9, cy + s * 0.55, cx + s * 0.4, cy + s * 0.85, cx, cy + s)
            path.cubicTo(cx - s * 0.4, cy + s * 0.85, cx - s * 0.9, cy + s * 0.55, cx - s * 0.9, cy - s * 0.05)
            path.lineTo(cx - s * 0.9, cy - s * 0.72)
            path.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._txt)
            p.drawPath(path)
            p.end()

        def set_on(self, on: bool, animate: bool = True):
            end = self.H if on else 0
            self._anim.stop()
            if not animate or not self.isVisible():
                self.setFixedHeight(end)
                return
            self._anim.setStartValue(self.height())
            self._anim.setEndValue(end)
            self._anim.start()

    class RimGlow(QWidget):
        STYLE = "armed"

        def __init__(self, card, color=ACC, lap=6.0, radius=10.0, source=None):
            super().__init__(card)
            self._card, self._c, self._lap, self._r = card, QColor(color), lap, radius
            self._src = source
            self._born = 0.0
            self._t, self._on = 0.0, False
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
            self._tick = QTimer(self)
            self._tick.setInterval(33)
            self._tick.timeout.connect(self._step)
            card.installEventFilter(self)
            self.setGeometry(card.rect())
            self.hide()

        def eventFilter(self, obj, e):
            if obj is self._card and e.type() == e.Type.Resize:
                self.setGeometry(self._card.rect())
            return False

        def set_on(self, on: bool):
            if on and not self._on:
                self._born = time.time()
            self._on = bool(on)
            self.setVisible(self._on)
            if self._on:
                self.raise_()
                self._tick.start()
            else:
                self._tick.stop()

        def _step(self):
            if not self.isVisible():
                return
            self._t = (self._t + 0.033 / self._lap) % 1.0
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), self._r - 1, self._r - 1)
            st = self.STYLE
            if st == "armed":
                age = time.time() - self._born
                col = QColor(self._c)
                col.setAlpha(round(235 * min(1.0, age / 0.3)))
                pen = QPen(col, 1.2)
                pen.setDashPattern([5, 4])
                pen.setDashOffset(-age * 6.0)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self._r, self._r)
                p.end()
                return
            L = path.length()
            n = max(160, int(L / 2))
            pts = [path.pointAtPercent(i / n) for i in range(n + 1)]
            age = time.time() - self._born

            def seg(i, col, width=1.4):
                p.setPen(QPen(col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
                p.drawLine(pts[i], pts[i + 1])
            if st == "steady":
                for i in range(n):
                    f = i / n
                    sh = 0.5 + 0.5 * math.sin(2 * math.pi * (f - self._t))
                    col = QColor(self._c)
                    col.setAlpha(round(255 * (0.70 + 0.30 * sh)))
                    seg(i, col)
            elif st == "current":
                base = QColor(self._c)
                base.setAlpha(95)
                for i in range(n):
                    seg(i, base)
                for off, ln in ((0.0, 26), (0.37, 14), (0.61, 20)):
                    head = (self._t * 1.7 + off) % 1.0
                    k = int(head * n)
                    m = max(2, int(ln / L * n))
                    for d in range(m):
                        i = (k - d) % n
                        a = 1.0 - d / m
                        col = QColor(225, 238, 255) if d < 2 else QColor(self._c).lighter(130)
                        col.setAlpha(round(255 * a))
                        seg(i, col, 1.6)
            else:
                fill = min(1.0, age / 0.9)
                src = 0.0
                if self._src is not None:
                    c = self._src.mapTo(self._card, self._src.rect().center())
                    src = min(range(n), key=lambda i: (pts[i].x() - c.x()) ** 2 + (pts[i].y() - c.y()) ** 2) / n
                for i in range(n):
                    f = i / n
                    d = min((f - src) % 1.0, (src - f) % 1.0) * 2
                    if d > fill:
                        continue
                    col = QColor(self._c)
                    col.setAlpha(200)
                    seg(i, col)
                if fill >= 1.0:
                    ph = (age % 2.5) / 2.5
                    for i in range(n):
                        f = i / n
                        d = min((f - src) % 1.0, (src - f) % 1.0) * 2
                        gap = abs(d - ph * 1.15)
                        if gap < 0.06:
                            col = QColor(225, 238, 255)
                            col.setAlpha(round(255 * (1 - gap / 0.06) * (1 - ph * 0.6)))
                            seg(i, col, 1.6)
            p.end()

    def _mix(a, b, t):
        return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                      round(a.blue() + (b.blue() - a.blue()) * t))

    class _Bus(QObject):
        done = pyqtSignal(object, str, bool)

    class ExperimentalWindow(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("Jarvis — Experimental")
            self.setFixedWidth(460)
            self.setStyleSheet(f"QWidget#exp {{ background: {BG}; }}")
            self.setObjectName("exp")
            self.bus = _Bus()
            self.bus.done.connect(self._finished)
            self.lay = QVBoxLayout(self)
            self.lay.setContentsMargins(22, 20, 22, 22)
            self.lay.setSpacing(10)
            self._build()

        def _build(self):
            while self.lay.count():
                it = self.lay.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
            self.lay.addWidget(_label("Experimental", TEXT, 14, bold=True))
            sub = _label("Things that are still being tried out. They might not always get it right.", DIM, 9)
            sub.setStyleSheet(sub.styleSheet() + "margin-bottom: 6px;")
            self.lay.addWidget(sub)
            self.toggles = {}
            if _cfg().get("experimental_mode") is not True:
                self.lay.addWidget(_label("Turn on Experimental mode in Settings first.", TEXT, 10))
                self.adjustSize()
                return
            for key, title, what, get, setter in _rows():
                self.lay.addWidget(self._row(key, title, what, get, setter))
            self.lay.addStretch()
            self.adjustSize()

        def _row(self, key, title, what, get, setter):
            card = QFrame()
            card.setObjectName("row")
            card.setStyleSheet(f"QFrame#row {{ background: {SURF}; border: 1px solid {LINE}; border-radius: 10px; }}")
            h = QHBoxLayout(card)
            h.setContentsMargins(14, 12, 14, 12)
            h.setSpacing(14)
            v = QVBoxLayout()
            v.setSpacing(3)
            top = QHBoxLayout()
            top.setSpacing(8)
            top.addWidget(_label(title, TEXT, 10, bold=True, wrap=False))
            if setter is None:
                tag = _label("Not built yet", FAINT, 8, wrap=False)
                tag.setStyleSheet(f"color: {FAINT}; background: {SURF2}; border-radius: 4px; padding: 1px 6px;")
                top.addWidget(tag)
            top.addStretch()
            v.addLayout(top)
            v.addWidget(_label(what, DIM, 9))
            note = _label("", FAINT, 8)
            note.hide()
            v.addWidget(note)
            h.addLayout(v, 1)
            try:
                on = bool(get())
            except Exception:
                on = False
            t = Toggle(on, enabled=setter is not None)
            t.note = note
            if setter is not None:
                t.toggled.connect(lambda val, k=key, s=setter, tg=t: self._flip(k, s, tg, val))
            h.addWidget(t, 0, Qt.AlignmentFlag.AlignTop)
            self.toggles[key] = t
            return card

        def _flip(self, key, setter, tg, on):
            tg.setEnabled(False)
            tg.note.setText("Working…")
            tg.note.setStyleSheet(f"color: {FAINT}; background: transparent;")
            tg.note.show()

            def go():
                try:
                    msg = setter(on) or ""
                    bad = msg.upper().startswith("NOT")
                except Exception as e:
                    msg, bad = f"Couldn't change it: {e}", True
                self.bus.done.emit(tg, msg, bad)
            threading.Thread(target=go, daemon=True, name=f"experimental-{key}").start()

        def _finished(self, tg, msg, bad):
            tg.setEnabled(True)
            if not bad and tg.isChecked():
                for k, other in self.toggles.items():
                    if k.startswith("attitude_") and other is not tg and other.isChecked():
                        other.blockSignals(True)
                        other.setChecked(False)
                        other.blockSignals(False)
                        other.update()
            if bad:
                tg.blockSignals(True)
                tg.setChecked(not tg.isChecked())
                tg.blockSignals(False)
                tg.update()
            tg.note.setText(msg.split(". ")[0].rstrip(".") + "." if msg else "")
            tg.note.setStyleSheet(f"color: {RED if bad else FAINT}; background: transparent;")
            tg.note.setVisible(bool(msg))
            self.adjustSize()

_win = [None]


def open_panel():
    if _win[0] is None:
        _win[0] = ExperimentalWindow()
    else:
        _win[0]._build()
    _win[0].show()
    _win[0].raise_()
    _win[0].activateWindow()
    return _win[0]
