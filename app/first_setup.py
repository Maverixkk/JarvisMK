from __future__ import annotations

import json
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "first_setup.json"
CFG = BASE / "config" / "api_keys.json"
LINE = "Good to meet you. I'm Jarvis, and I'm at your service."


def done() -> bool:
    return FILE.exists()


def mark(how: str, **extra):
    try:
        FILE.parent.mkdir(exist_ok=True)
        FILE.write_text(json.dumps({"setup": how, "at": time.strftime("%Y-%m-%d %H:%M"), **extra}), encoding="utf-8")
    except Exception as e:
        print(f"[Setup] {e}")


def init():
    if done():
        return
    try:
        import edition
        if not edition.public():
            mark("owner's copy: not shown")
            return
    except Exception:
        pass
    cfg = BASE / "config"
    if any((cfg / n).exists() for n in ("whats_new_seen.json", "conversation.json", "command_history.json",
                                        "tour.json")):
        mark("already in use when first setup was added: not shown")


def needed() -> bool:
    init()
    return not done()


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(key: str, value):
    d = _cfg()
    d[key] = value
    CFG.parent.mkdir(exist_ok=True)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")


def window_style() -> str:
    return "nov3" if _cfg().get("window_style") == "nov3" else "new"


def make(parent, colors: dict, on_end):
    from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import QBrush, QColor, QConicalGradient, QFont, QPainter, QPainterPath, QPen, QRadialGradient
    from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QStackedWidget,
                                 QVBoxLayout, QWidget)
    import settings as S

    C = colors
    font = C.get("font", "Segoe UI")

    def lab(text, color, size, weight=None, wrap=True):
        l = QLabel(text)
        f = QFont(font, size)
        if weight is not None:
            f.setWeight(weight)
        l.setFont(f)
        l.setWordWrap(wrap)
        l.setStyleSheet(f"color: {color}; background: transparent; border: none;")
        return l

    def head(title, line):
        box = QVBoxLayout()
        box.setSpacing(4)
        box.addWidget(lab(title, C["text"], 14, QFont.Weight.DemiBold))
        if line:
            box.addWidget(lab(line, C["dim"], 9))
        return box

    def small_head(text):
        h = lab(text.upper(), C["faint"], 8, QFont.Weight.DemiBold, wrap=False)
        h.setStyleSheet(h.styleSheet() + "letter-spacing: 1px; padding-top: 6px;")
        return h

    class Option(QFrame):
        clicked = pyqtSignal()

        def __init__(self, title, line, art=None, side=False):
            super().__init__()
            self.setObjectName("fsopt")
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.on = False
            self.hover = False
            outer = QHBoxLayout(self) if side else QVBoxLayout(self)
            outer.setContentsMargins(14, 10 if side else 12, 14, 10 if side else 12)
            outer.setSpacing(12 if side else 3)
            self.art = art
            if art is not None:
                outer.addWidget(art)
                if not side:
                    outer.addSpacing(6)
            words = QVBoxLayout()
            words.setSpacing(3)
            self.t = lab(title, C["text"], 10, QFont.Weight.DemiBold)
            words.addWidget(self.t)
            self.l = lab(line, C["dim"], 8)
            words.addWidget(self.l)
            if side:
                words.addStretch()
                words.insertStretch(0)
            outer.addLayout(words, 1)
            self.paint()

        def set_on(self, on):
            self.on = bool(on)
            if self.art is not None:
                self.art.picked = self.on
                self.art.update()
            self.paint()

        def paint(self):
            line = C["acc"] if self.on else (C["faint"] if self.hover else C["line"])
            fill = C["surf2"] if self.on else C["surf"]
            self.setStyleSheet(f"QFrame#fsopt {{ background: {fill}; border: 1px solid {line}; border-radius: 10px; }}")

        def enterEvent(self, e):
            self.hover = True
            self.paint()

        def leaveEvent(self, e):
            self.hover = False
            self.paint()

        def mouseReleaseEvent(self, e):
            if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
                self.clicked.emit()

    class LookArt(QWidget):
        def __init__(self, key):
            super().__init__()
            self.key = key
            self.picked = False
            self.setFixedHeight(96)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        def paintEvent(self, _):
            import theme
            P = theme.NEW if self.key == "new" else theme.OLD
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            p.setPen(QPen(QColor(P["line"]), 1))
            p.setBrush(QColor(P["bg"]))
            p.drawRoundedRect(r, 8, 8)
            p.setPen(QColor(P["text"]))
            p.setFont(QFont(font, 7, QFont.Weight.DemiBold))
            p.drawText(QRectF(10, 6, 80, 14), Qt.AlignmentFlag.AlignVCenter, "JARVIS" if self.key == "nov3" else "Jarvis")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(P["surf2"]))
            for i in range(2):
                p.drawRoundedRect(QRectF(r.right() - 22 - 16 * i, 9, 11, 8), 2, 2)
            p.setPen(QPen(QColor(P["line"]), 1))
            p.drawLine(QPointF(1, 24), QPointF(r.right(), 24))
            H = r.height()
            c = QPointF(36, 24 + (H - 24) / 2)
            if self.key == "nov3":
                g = QRadialGradient(c, 24)
                acc = QColor(P["acc"])
                g.setColorAt(0, QColor(acc.red(), acc.green(), acc.blue(), 200))
                g.setColorAt(0.45, QColor(acc.red(), acc.green(), acc.blue(), 70))
                g.setColorAt(1, QColor(acc.red(), acc.green(), acc.blue(), 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(c, 24, 24)
                p.setPen(QPen(QColor(P["acc"]), 1.2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(c, 13, 13)
            else:
                import math
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(P["acc"]))
                for i in range(18):
                    a = i / 18 * 2 * math.pi
                    p.drawEllipse(QPointF(c.x() + 13 * math.cos(a), c.y() + 13 * math.sin(a)), 1.3, 1.3)
            x = 74
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(P["dim"]))
            for i, wd in enumerate((0.62, 0.48)):
                p.drawRoundedRect(QRectF(x, 38 + 9 * i, (r.width() - x - 10) * wd, 4), 2, 2)
            p.setBrush(QColor(P["surf2"]))
            p.drawRoundedRect(QRectF(r.right() - 74, H - 44, 64, 12), 6, 6)
            p.setPen(QPen(QColor(P["line"]), 1))
            p.setBrush(QColor(P["surf"]))
            p.drawRoundedRect(QRectF(x, H - 24, r.width() - x - 10, 16), 7, 7)
            p.end()

    class MiniLook(QFrame):
        def __init__(self, key):
            super().__init__()
            self.picked = False
            self.setFixedHeight(140)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            classic = key == "nov3"
            if classic:
                bg, panel, panel2, border = "#070b10", "#0d131a", "#111a23", "#1b2633"
                text, dim, faint, acc = "#e6edf3", "#8b98a5", "#56616d", "#4fd1ff"
            else:
                bg, panel, panel2, border = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
                text, dim, faint, acc = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6"
            self.setObjectName("mini")
            self.setStyleSheet(f"QFrame#mini {{ background: {bg}; border: 1px solid {border}; border-radius: 8px; }}"
                               f"QLabel {{ background: transparent; border: none; }}")

            def t(s, col, size, bold=False):
                l = QLabel(s)
                f = QFont(font, size)
                if bold:
                    f.setWeight(QFont.Weight.Bold if classic else QFont.Weight.DemiBold)
                l.setFont(f)
                l.setStyleSheet(f"color: {col}; background: transparent; border: none;")
                return l

            def pill(s, on=False):
                l = t(s, acc if on else text, 5)
                l.setStyleSheet(f"color: {acc if on else text}; background: {panel}; border: 1px solid "
                                f"{acc if on else border}; border-radius: 4px; padding: 0px 4px;")
                return l

            def bubble(s, you):
                l = t(s, text, 6)
                l.setWordWrap(True)
                if classic:
                    you_bg = "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #153b57, stop:1 #102c42)"
                    l.setStyleSheet(f"color: {text}; background: {you_bg if you else panel2}; border: 1px solid "
                                    f"{'#1f4d70' if you else border}; border-radius: 5px; padding: 1px 6px;")
                elif you:
                    l.setStyleSheet(f"color: {text}; background: {panel2}; border: none; border-radius: 6px; "
                                    f"padding: 2px 7px;")
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                if you:
                    row.addStretch()
                row.addWidget(l)
                if not you:
                    row.addStretch()
                return row

            def box(widget_or_layout, fill=panel, m=5):
                f = QFrame()
                f.setObjectName("mpanel")
                f.setStyleSheet(f"QFrame#mpanel {{ background: {fill}; border: 1px solid {border}; border-radius: 6px; }}")
                lay = QVBoxLayout(f)
                lay.setContentsMargins(m + 1, m, m + 1, m)
                lay.setSpacing(3)
                if isinstance(widget_or_layout, QWidget):
                    lay.addWidget(widget_or_layout)
                else:
                    lay.addLayout(widget_or_layout)
                return f

            def switch(on):
                s = QLabel()
                s.setFixedSize(16, 9)
                s.setStyleSheet(f"background: {acc if on else panel2}; "
                                f""
                                f"border: none; border-radius: 4px;")
                return s

            v = QVBoxLayout(self)
            v.setContentsMargins(8, 6, 8, 7)
            v.setSpacing(5)
            hd = QHBoxLayout()
            hd.setSpacing(4)
            name = QHBoxLayout()
            name.setSpacing(5)
            if classic:
                dot = QLabel()
                dot.setFixedSize(5, 5)
                dot.setStyleSheet(f"background: {acc}; border: none; border-radius: 2px;")
                name.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
                for s, col in (("JARVIS", text), ("MK", acc)):
                    tl = t(s, col, 7, True)
                    tf = tl.font()
                    tf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.9)
                    tl.setFont(tf)
                    name.addWidget(tl)
                name.addSpacing(3)
                name.addWidget(t("Standing by", dim, 5), 0, Qt.AlignmentFlag.AlignVCenter)
            else:
                name.addWidget(t("Jarvis", text, 7, True))
                name.addWidget(t("Standing by", faint, 6))
            hd.addLayout(name)
            hd.addStretch()
            if classic:
                for s, on in (("Memory", True), ("Settings", False)):
                    l = t(s, acc if on else dim, 5)
                    l.setStyleSheet(f"color: {acc if on else dim}; background: transparent; border: none; "
                                    f"border-bottom: 1px solid {acc if on else 'transparent'}; padding: 0px 2px 1px 2px;")
                    hd.addWidget(l)
            else:
                for s in ("Memory", "Settings"):
                    hd.addWidget(t(s, dim, 6))
            v.addLayout(hd)
            ln = QFrame()
            ln.setFixedHeight(1)
            ln.setStyleSheet(f"background: {border}; border: none;")
            v.addWidget(ln)
            body = QHBoxLayout()
            body.setSpacing(6)
            left = QVBoxLayout()
            left.setSpacing(4)
            if classic:
                try:
                    from ui_mk_nov3 import ParticleSphere as Ball
                except Exception:
                    from ui_mk import ParticleSphere as Ball
                try:
                    ball = Ball(None, n=380, grid=True, min_h=34, dot_scale=0.55)
                except TypeError:
                    ball = Ball(None)
                    ball.setMinimumHeight(34)
                ball.setFixedHeight(26)
            chat = QVBoxLayout()
            chat.setSpacing(3)
            if classic:
                chat.addWidget(ball)
            chat.addStretch()
            chat.addLayout(bubble("What's on today?", True))
            chat.addLayout(bubble("Dentist at 3 PM.", False))
            left.addLayout(chat, 1) if not classic else left.addWidget(box(chat, panel, 3), 1)
            if classic:
                cap = QFrame()
                cap.setObjectName("mcap")
                cap.setStyleSheet(f"QFrame#mcap {{ background: {panel}; border: 1px solid {border}; "
                                  f"border-radius: 7px; }}")
                bar = QHBoxLayout(cap)
                bar.setContentsMargins(5, 1, 3, 1)
                bar.setSpacing(4)
                bar.addWidget(t("+", text, 6))
                bar.addWidget(t("Type to Jarvis…", faint, 6), 1)
                send = t("Send", acc, 5)
                send.setStyleSheet(f"color: {acc}; background: #0f2433; border: 1px solid #1f5a78; "
                                   f"border-radius: 4px; padding: 0px 4px;")
                bar.addWidget(send)
                left.addWidget(cap)
            else:
                bar = QHBoxLayout()
                bar.setSpacing(4)
                inp = t("Message Jarvis", faint, 6)
                inp.setStyleSheet(f"color: {faint}; background: {panel}; border: 1px solid {border}; "
                                  f"border-radius: 6px; padding: 2px 6px;")
                bar.addWidget(inp, 1)
                bar.addWidget(t("Send", faint, 6))
                left.addLayout(bar)
            body.addLayout(left, 3)
            side = QVBoxLayout()
            side.setSpacing(3)
            side.addWidget(t("QUICK SWITCHES" if classic else "Switches", faint, 5 if classic else 6, classic))
            for s, on in (("Wake word", True), ("Suggestions", True), ("Mic boost", False)):
                r = QHBoxLayout()
                r.setSpacing(4)
                r.addWidget(switch(on))
                r.addWidget(t(s, text, 6))
                r.addStretch()
                side.addLayout(r)
            side.addStretch()
            if classic:
                body.addWidget(box(side, panel), 2)
            else:
                sep = QFrame()
                sep.setFixedWidth(1)
                sep.setStyleSheet(f"background: {border}; border: none;")
                body.addWidget(sep)
                body.addLayout(side, 2)
            v.addLayout(body, 1)

    def real_pop(key):
        holder = QWidget()
        holder.setFixedSize(84, 72)
        holder.setStyleSheet("background: transparent;")
        h = QHBoxLayout(holder)
        h.setContentsMargins(0, 0, 0, 0)
        if key == "sphere":
            from ui_mk import SpherePop as Pop
        else:
            from ui import ReactorDot as Pop
        w = Pop()
        w.setParent(holder, Qt.WindowType.Widget)
        w._place = lambda: None
        w._stay_on_top = lambda: None
        w.enabled = True
        h.addStretch()
        h.addWidget(w)
        h.addStretch()
        holder.pop = w
        return holder

    class PopArt(QWidget):
        def __init__(self, key):
            super().__init__()
            self.key = key
            self.picked = False
            self.setFixedSize(84, 46)
            self.t0 = time.time()
            self.tmr = QTimer(self)
            self.tmr.timeout.connect(self.update)
            self.tmr.start(40)

        def paintEvent(self, _):
            import math
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            t = time.time() - self.t0
            c = QPointF(self.width() / 2, self.height() / 2)
            working = int(t / 2.4) % 2 == 1
            col = QColor("#2f8cff") if working else QColor("#3dffb0")
            if self.key == "halo":
                blue = QColor(C["acc"])
                box = QRectF(c.x() - 38, c.y() - 11, 76, 22)
                p.setPen(QPen(QColor(C["line"]), 1))
                p.setBrush(QColor(C["bg"]))
                p.drawRoundedRect(box, 8, 8)
                edge = QConicalGradient(c, -(t * (300 if working else 95)) % 360)
                clear = QColor(blue)
                clear.setAlpha(0)
                for at, q in ((0.0, blue), (0.25, clear), (0.75, clear), (1.0, blue)):
                    edge.setColorAt(at, q)
                p.setPen(QPen(QBrush(edge), 1.6))
                p.drawRoundedRect(box, 8, 8)
                o = QPointF(box.left() + 13, c.y())
                g = QRadialGradient(o, 6 + math.sin(t * 5))
                g.setColorAt(0, blue)
                g.setColorAt(1, clear)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(o, 7, 7)
                p.setBrush(QColor(C["dim"]))
                for k, wide in enumerate((12, 18, 9)):
                    if working or t % 2.4 > 0.3 + k * 0.5:
                        p.drawRoundedRect(QRectF(box.left() + 25 + (0, 15, 36)[k], c.y() - 1.5, wide, 3), 1.5, 1.5)
            elif self.key == "sphere":
                for i in range(40):
                    a = i * 2.399 + t * (1.6 if working else 0.5)
                    rr = 18 * math.sqrt((i + 0.5) / 40)
                    q = QColor(col)
                    q.setAlpha(110 + int(100 * ((i % 5) / 5)))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(q)
                    p.drawEllipse(QPointF(c.x() + rr * math.cos(a), c.y() + rr * 0.9 * math.sin(a)), 1.5, 1.5)
            else:
                g = QRadialGradient(c, 12)
                g.setColorAt(0, QColor(255, 255, 255, 230))
                g.setColorAt(0.5, QColor(col.red(), col.green(), col.blue(), 180))
                g.setColorAt(1, QColor(col.red(), col.green(), col.blue(), 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(c, 12, 12)
                pen = QPen(col, 2)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                spin = (t * (220 if working else 60)) % 360
                for k in range(3):
                    p.drawArc(QRectF(c.x() - 20, c.y() - 20, 40, 40), int((spin + 120 * k) * 16), 70 * 16)
            p.end()

    def button(text, primary):
        b = QPushButton(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFixedHeight(34)
        if primary:
            b.setStyleSheet(f"QPushButton {{ background: {C['acc']}; color: {C['bg']}; border: none; border-radius: 8px; "
                            f"padding: 0 18px; font: 600 10pt '{font}'; }}"
                            f"QPushButton:hover {{ background: {C.get('acc_hover', C['acc'])}; }}")
        else:
            b.setStyleSheet(f"QPushButton {{ background: transparent; color: {C['dim']}; border: none; "
                            f"border-radius: 8px; padding: 0 12px; font: 10pt '{font}'; }}"
                            f"QPushButton:hover {{ color: {C['text']}; background: {C['surf']}; }}")
        return b

    class Setup(QFrame):
        def __init__(self):
            super().__init__(parent)
            self.setObjectName("firstsetup")
            self.setStyleSheet(f"QFrame#firstsetup {{ background: {C['bg']}; border: none; border-radius: 10px; }}")
            self.start_style = window_style()
            self.ended = False
            self.demo_on = False
            outer = QVBoxLayout(self)
            outer.setContentsMargins(30, 22, 30, 20)
            outer.setSpacing(0)
            top = QHBoxLayout()
            self.dots = lab("", C["faint"], 8, wrap=False)
            self.dots.setTextFormat(Qt.TextFormat.RichText)
            top.addWidget(self.dots)
            top.addStretch()
            skip = QPushButton("Skip setup")
            skip.setCursor(Qt.CursorShape.PointingHandCursor)
            skip.setStyleSheet(f"QPushButton {{ background: transparent; color: {C['faint']}; border: none; "
                               f"padding: 4px 2px; font: 9pt '{font}'; }} QPushButton:hover {{ color: {C['text']}; }}")
            skip.clicked.connect(lambda: self.finish("skipped"))
            top.addWidget(skip)
            outer.addLayout(top)
            outer.addSpacing(10)
            self.pages = QStackedWidget()
            self.pages.setStyleSheet("background: transparent;")
            outer.addWidget(self.pages, 1)
            bot = QHBoxLayout()
            bot.setContentsMargins(0, 14, 0, 0)
            self.b_back = button("Back", False)
            self.b_back.clicked.connect(lambda: self.go(-1))
            self.b_next = button("Next", True)
            self.b_next.clicked.connect(lambda: self.go(1))
            bot.addWidget(self.b_back)
            bot.addStretch()
            bot.addWidget(self.b_next)
            outer.addLayout(bot)
            self.names = []
            self.look_page = None
            for name, build in (("Voice", self.page_voice), ("Look", self.page_look),
                                ("Capabilities", self.page_caps), ("Accounts", self.page_accounts)):
                try:
                    pg = build()
                except Exception as e:
                    print(f"[Setup] the {name} step couldn't be made: {e}")
                    continue
                if name not in ("Capabilities", "Accounts"):
                    sc = QScrollArea()
                    sc.setWidgetResizable(True)
                    sc.setFrameShape(QFrame.Shape.NoFrame)
                    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                    sc.setStyleSheet(
                        f"QScrollArea {{ background: transparent; border: none; }}"
                        f"QScrollArea > QWidget > QWidget {{ background: transparent; }}"
                        f"QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}"
                        f"QScrollBar::handle:vertical {{ background: {C['surf2']}; border-radius: 3px; }}"
                        f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}")
                    sc.setWidget(pg)
                    pg = sc
                self.pages.addWidget(pg)
                self.names.append(name)
                if name == "Look":
                    self.look_page = pg
            self.demo = QTimer(self)
            self.demo.timeout.connect(self.demo_tick)
            self.setGeometry(parent.rect())
            self.show()
            self.raise_()
            self.go(0)
            self.follow = QTimer(self)
            self.follow.timeout.connect(lambda: self.geometry() != parent.rect() and self.setGeometry(parent.rect()))
            self.follow.start(300)

        def page_voice(self):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(10)
            v.addLayout(head("Pick his voice", "Click one to hear it. You can change it later in Settings."))
            v.addSpacing(6)
            import voice_io as VI
            self.voice_opts = {}
            usable = VI._kokoro_usable()
            lines = {"microsoft": "Clear and quick. Ready straight away.",
                     "kokoro_deep": "Deeper and calmer." + ("" if usable else " A one-time download (about 350 MB).")}
            row = QHBoxLayout()
            row.setSpacing(10)
            for k, name in VI.REGULAR_VOICES:
                o = Option("Default" if k == "microsoft" else name, lines.get(k, ""))
                o.clicked.connect(lambda k=k: self.pick_voice(k))
                row.addWidget(o)
                self.voice_opts[k] = o
            v.addLayout(row)
            self.voice_note = lab("", C["faint"], 8)
            v.addWidget(self.voice_note)
            v.addStretch()
            cur = VI.regular_voice()
            for k, o in self.voice_opts.items():
                o.set_on(k == cur)
            return w

        def pick_voice(self, k):
            import voice_io as VI
            for kk, o in self.voice_opts.items():
                o.set_on(kk == k)
            try:
                msg = VI.set_regular_voice(k)
            except Exception as e:
                msg = f"Couldn't change it: {e}"
            self.voice_note.setText(msg or "")

            def say():
                try:
                    VI.stop_speaking()
                except Exception:
                    pass
                try:
                    if k == "kokoro_deep" and not VI._kokoro_usable():
                        return
                    VI.speak(LINE, force=True)
                except Exception as e:
                    print(f"[Setup] voice sample: {e}")
            threading.Thread(target=say, daemon=True, name="setup-voice").start()

        def page_look(self):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(8)
            v.addLayout(head("Choose his look", "Pick what feels right. Both can be changed later in Settings."))
            v.addWidget(small_head("Window style"))
            row = QHBoxLayout()
            row.setSpacing(10)
            self.look_opts = {}
            for k, name in (("new", "Graphite (Recommended)"), ("nov3", "Classic")):
                try:
                    art = MiniLook(k)
                except Exception as e:
                    print(f"[Setup] the {name} preview couldn't be made: {e}")
                    art = LookArt(k)
                o = Option(name, "", art)
                o.l.hide()
                o.clicked.connect(lambda k=k: self.pick_look(k))
                row.addWidget(o)
                self.look_opts[k] = o
            v.addLayout(row)
            self.look_note = lab("", C["faint"], 8)
            self.look_note.hide()
            v.addWidget(self.look_note)
            v.addWidget(small_head("Pop-up when you say “Jarvis”"))
            row2 = QHBoxLayout()
            row2.setSpacing(10)
            self.pop_opts = {}
            self.tile_pops = []
            for k, name in (("halo", "Halo"), ("sphere", "Sphere"), ("reactor", "Arc reactor")):
                try:
                    art = PopArt(k) if k == "halo" else real_pop(k)
                    if k != "halo":
                        self.tile_pops.append(art.pop)
                except Exception as e:
                    print(f"[Setup] the real {name} pop-up couldn't be shown: {e}")
                    art = PopArt(k)
                o = Option(name, "", art, side=True)
                o.l.hide()
                o.clicked.connect(lambda k=k: self.pick_pop(k))
                row2.addWidget(o)
                self.pop_opts[k] = o
            v.addLayout(row2)
            self.pop_note = lab("", C["faint"], 8)
            v.addWidget(self.pop_note)
            v.addStretch()
            for k, o in self.look_opts.items():
                o.set_on(k == self.start_style)
            cur = S._get("popup_style", "sphere")
            for k, o in self.pop_opts.items():
                o.set_on(k == cur)
            return w

        def pick_look(self, k):
            if k == "nov3" and window_style() != "nov3":
                try:
                    import classic_warn
                    if not classic_warn.ask(self):
                        return
                except Exception as e:
                    print(f"[Setup] classic warning: {e}")
            for kk, o in self.look_opts.items():
                o.set_on(kk == k)
            try:
                _save("window_style", k)
            except Exception as e:
                self.look_note.setText(f"Couldn't change it: {e}")
                return
            self.look_note.setText("" if k == self.start_style else
                                   "He'll switch to it when you finish setup (it takes a few seconds).")
            self.look_note.setVisible(bool(self.look_note.text()))

        def pick_pop(self, k):
            for kk, o in self.pop_opts.items():
                o.set_on(kk == k)
            try:
                hook = S.HOOKS.get("popup_style")
                hook(k) if hook else _save("dot_style", k)
            except Exception as e:
                print(f"[Setup] pop-up style: {e}")
            self.demo_t0 = time.time()
            self.demo_tick()

        def page_caps(self):
            page = Caps()
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(6)
            v.addLayout(head("What he's allowed to do", "You're in control. Turn off anything you'd rather he "
                                                        "didn't do. This is also in Settings."))
            v.addWidget(page, 1)
            return w

        def page_accounts(self):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(10)
            v.addLayout(head("Connect your accounts", "Optional. Connect what you use and he can do more with it. "
                                                     "You can skip this and come back from Settings."))
            try:
                import connect_accounts as CA
                self.accounts = CA.Window(embedded=True)
                v.addWidget(self.accounts, 1)
                return w
            except Exception as e:
                print(f"[Setup] Connect accounts couldn't be shown here: {e}")
                self.accounts = None
            card = QFrame()
            card.setObjectName("fscard")
            card.setStyleSheet(f"QFrame#fscard {{ background: {C['surf']}; border: 1px solid {C['line']}; "
                               f"border-radius: 10px; }}")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(16, 12, 16, 14)
            cv.setSpacing(7)
            for t, what in (("Smart lights", "Govee, Philips Hue, LIFX, Smart Life"),
                            ("Google", "Calendar and Gmail"),
                            ("Spotify", "Play and control your music"),
                            ("Steam", "Your games"),
                            ("Your phone", "Talk to him and get alerts away from your PC")):
                r = QHBoxLayout()
                r.addWidget(lab(t, C["text"], 9, wrap=False))
                r.addStretch()
                r.addWidget(lab(what, C["faint"], 8, wrap=False))
                cv.addLayout(r)
            v.addWidget(card)
            row = QHBoxLayout()
            go = button("Open Connect accounts", False)
            go.setStyleSheet(go.styleSheet() + f"QPushButton {{ border: 1px solid {C['line']}; color: {C['text']}; }}")
            go.clicked.connect(self.open_accounts)
            row.addWidget(go)
            row.addStretch()
            v.addLayout(row)
            self.acc_note = lab("Nothing has to be connected. He works without any of these, and you can connect "
                                "them later from Settings.", C["faint"], 8)
            v.addWidget(self.acc_note)
            v.addStretch()
            return w

        def open_accounts(self):
            try:
                hook = S.HOOKS.get("connect")
                msg = hook() if hook else None
            except Exception as e:
                msg = f"Couldn't open it: {e}"
            self.acc_note.setText(msg if isinstance(msg, str) and msg else
                                  "It opened in its own window. Come back here when you're done.")

        def save_accounts(self):
            if getattr(self, "accounts", None) is not None:
                try:
                    self.accounts._save_fields()
                except Exception as e:
                    print(f"[Setup] saving accounts: {e}")

        def go(self, step):
            if step:
                self.save_accounts()
            n = self.pages.count()
            i = 0 if step == 0 else self.pages.currentIndex() + step
            if i >= n:
                return self.finish("finished")
            i = max(0, i)
            self.pages.setCurrentIndex(i)
            self.b_back.setVisible(i > 0)
            self.b_next.setText("Finish" if i == n - 1 else "Next")
            self.dots.setText(f"<span style='color:{C['faint']}'>&nbsp;&nbsp;·&nbsp;&nbsp;</span>".join(
                f"<span style='color:{C['text'] if j == i else C['faint']}'>{nm}</span>"
                for j, nm in enumerate(self.names)))
            self.set_demo(self.look_page is not None and self.pages.currentWidget() is self.look_page)

        def set_demo(self, on):
            if on == self.demo_on:
                return
            self.demo_on = on
            if on:
                self.demo_t0 = time.time()
                self.demo.start(300)
                self.demo_tick()
            else:
                self.demo.stop()
                self.pop_state("LISTENING")
                if hasattr(self, "pop_note"):
                    self.pop_note.setText("")

        def demo_tick(self):
            if not self.demo_on:
                return
            working = int((time.time() - getattr(self, "demo_t0", time.time())) / 2.4) % 2 == 1
            state = "THINKING" if working else "RECORDING"
            if state != getattr(self, "_demo_state", None):
                self._demo_state = state
                self.pop_state(state)
                self.pop_note.setText("Look at the top of your screen: " +
                                      ("working on something." if working else "listening to you."))

        def pop_state(self, state):
            for w in getattr(self, "tile_pops", []):
                try:
                    w.set_state(state)
                except Exception as e:
                    print(f"[Setup] pop-up in the box: {e}")
            try:
                hook = S.HOOKS.get("popup_demo")
                if hook:
                    hook(state)
            except Exception as e:
                print(f"[Setup] pop-up preview: {e}")

        def finish(self, how):
            if self.ended:
                return
            self.ended = True
            self.save_accounts()
            self.set_demo(False)
            self.demo.stop()
            self.follow.stop()
            restart = window_style() != self.start_style
            mark(how, voice=_cfg().get("regular_voice", "microsoft"), look=window_style(),
                 popup=_cfg().get("dot_style", "sphere"))
            print(f"[Setup] {how}{' (new look: restarting)' if restart else ''}")
            self.hide()
            self.deleteLater()
            try:
                on_end(restart)
            except Exception as e:
                print(f"[Setup] {e}")

    class Caps(S.SettingsWindow):
        def __init__(self):
            super().__init__(embedded=True)

        def _build_page(self):
            body = QWidget()
            body.setObjectName("sbody")
            body.setStyleSheet(f"QWidget#sbody {{ background: {self.C['bg']}; }}")
            self.lay = QVBoxLayout(body)
            self.lay.setContentsMargins(0, 0, 6, 6)
            self.lay.setSpacing(8)
            self.toggles = {}
            self._capabilities_section()
            self.lay.addStretch()
            self.scroll.setWidget(body)
            try:
                S._no_wheel(self.scroll, body)
            except Exception:
                pass

        def _head(self, text):
            pass

    return Setup()
