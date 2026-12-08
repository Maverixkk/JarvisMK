"""FIRST SETUP — make him yours before the first message (Dec 7, b371).

Owner: "a few steps before you add your key, you can pick your voice for him, you have the 2 options kokoro deep, and
then the default, and I want him to say smth Jarvis like when you click on the voice, only 1 line and the same line
for both, then once you pick a voice it asks you about a few settings… the window style and when you change it it
changes as you click the options so they can see the look difference, and in the same setting thingy it should have
the pop up style and a preview of that cycling through the listening and working modes… then I want it to show you
the capabilities setting and you can customize that before continuing so you feel in control and then lastly it has
the connect accounts screen". And: "that's all while you're setting him up, not in the show me around tutorial, it's
in the part before you even get to the menu".

So on a brand-new install, his window opens on these steps first, then his key screen (the last step), then the tour
offer. Steps: Voice -> Look (window style + pop-up) -> Capabilities -> Accounts. Back / Next on every step, and
"Skip setup" keeps the usual settings. Everything here is the same switch Settings uses, so it can all be changed
later in Settings.
  * Voice: clicking a voice picks it and he says one line in it.
  * Look: the window style shows as a small picture of each look (the window itself only changes after a restart, so
    finishing setup restarts him if the look changed). The pop-up is the real one: while this step is open it shows
    at the top of the screen, switching between listening and working.
  * Capabilities: the Settings section itself.
  * Accounts: the real Connect accounts screen, right in the step (saved when you move on).
  (v2/v3, same night: the window styles are small menus built in each look's own design, named only (Graphite is
  "(Recommended)"), and the pop-up
  boxes hold the real Sphere and Arc reactor, switching listening / working with the one at the top of the screen.)
config/first_setup.json remembers it's done, so it shows once. Existing installs and the owner's copy never get it.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "first_setup.json"
CFG = BASE / "config" / "api_keys.json"
LINE = "Good to meet you. I'm Jarvis, and I'm at your service."      # (the same line for both voices)


def done() -> bool:
    return FILE.exists()


def mark(how: str, **extra):
    try:
        FILE.parent.mkdir(exist_ok=True)
        FILE.write_text(json.dumps({"setup": how, "at": time.strftime("%Y-%m-%d %H:%M"), **extra}), encoding="utf-8")
    except Exception as e:
        print(f"[Setup] {e}")


def init():
    """Once, as the window is made: only a brand-new install gets it. The owner's copy, and any copy that has been
    used before (an update), are marked done so it never springs on anyone."""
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


# ── the screens (Qt) ──────────────────────────────────────────────────────────────────────────────────────────
def make(parent, colors: dict, on_end):
    """parent: the window's central widget. on_end(restart: bool): setup finished or skipped; restart = the window
    style changed, so the window has to be made again."""
    from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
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

    # a box you click to pick (a voice, a look, a pop-up); `art` is an optional picture above the words
    class Option(QFrame):
        clicked = pyqtSignal()

        def __init__(self, title, line, art=None, side=False):
            super().__init__()
            self.setObjectName("fsopt")
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.on = False
            self.hover = False
            outer = QHBoxLayout(self) if side else QVBoxLayout(self)   # side: the picture left, words right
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

    # a small painted picture of each window look, in that look's own colours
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
            # header: name + two small buttons
            p.setPen(QColor(P["text"]))
            p.setFont(QFont(font, 7, QFont.Weight.DemiBold))
            p.drawText(QRectF(10, 6, 80, 14), Qt.AlignmentFlag.AlignVCenter, "JARVIS" if self.key == "nov3" else "Jarvis")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(P["surf2"]))
            for i in range(2):
                p.drawRoundedRect(QRectF(r.right() - 22 - 16 * i, 9, 11, 8), 2, 2)
            p.setPen(QPen(QColor(P["line"]), 1))
            p.drawLine(QPointF(1, 24), QPointF(r.right(), 24))
            # the orb: graphite = a calm ring of dots; classic = a glowing cyan core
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
            # chat: his reply (plain text) and yours (a bubble)
            x = 74
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(P["dim"]))
            for i, wd in enumerate((0.62, 0.48)):
                p.drawRoundedRect(QRectF(x, 38 + 9 * i, (r.width() - x - 10) * wd, 4), 2, 2)
            p.setBrush(QColor(P["surf2"]))
            p.drawRoundedRect(QRectF(r.right() - 74, H - 44, 64, 12), 6, 6)
            # the message bar
            p.setPen(QPen(QColor(P["line"]), 1))
            p.setBrush(QColor(P["surf"]))
            p.drawRoundedRect(QRectF(x, H - 24, r.width() - x - 10, 16), 7, 7)
            p.end()

    # b371 v3 (owner: "the previews for the menus shouldn't be the menu, it should be like a new menu with the same
    # design"): a small menu made just for the preview, out of real widgets in that look's own colours, type and
    # shapes (ui_mk's graphite: plain header, grey bubbles, the side switches; ui_mk_nov3's classic: JARVIS MK, pill
    # buttons, navy panels, the particle sphere, round bubbles). Clicks go to the box around it.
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
                s.setStyleSheet(f"background: {(acc if not classic else '#3dffb0') if on else panel2}; "
                                f"border: none; border-radius: 4px;")
                return s

            v = QVBoxLayout(self)
            v.setContentsMargins(8, 6, 8, 7)
            v.setSpacing(5)
            # header
            hd = QHBoxLayout()
            hd.setSpacing(4)
            name = QVBoxLayout() if classic else QHBoxLayout()
            name.setSpacing(0 if classic else 5)
            title = t("JARVIS MK" if classic else "Jarvis", text, 8 if classic else 7, True)
            if classic:                                   # (b372: Classic's spaced-out title)
                tf = title.font()
                tf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
                title.setFont(tf)
            name.addWidget(title)
            if classic:                                   # (b372: a glowing dot by the status)
                st = QHBoxLayout()
                st.setSpacing(3)
                dot = QLabel()
                dot.setFixedSize(5, 5)
                dot.setStyleSheet(f"background: {acc}; border: none; border-radius: 2px;")
                st.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
                st.addWidget(t("Standing by", dim, 5))
                st.addStretch()
                name.addLayout(st)
            else:
                name.addWidget(t("Standing by", faint, 6))
            hd.addLayout(name)
            hd.addStretch()
            if classic:                                   # (b372: the pages as one segmented pill, the open one lit)
                seg = QFrame()
                seg.setObjectName("mseg")
                seg.setStyleSheet(f"QFrame#mseg {{ background: {panel}; border: 1px solid {border}; "
                                  f"border-radius: 5px; }}")
                sl = QHBoxLayout(seg)
                sl.setContentsMargins(2, 1, 2, 1)
                sl.setSpacing(1)
                for s, on in (("Memory", True), ("Settings", False)):
                    l = t(s, acc if on else dim, 5)
                    l.setStyleSheet(f"color: {acc if on else dim}; background: {'#0f2433' if on else 'transparent'}; "
                                    f"border: none; border-radius: 3px; padding: 0px 4px;")
                    sl.addWidget(l)
                hd.addWidget(seg)
            else:
                for s in ("Memory", "Settings"):
                    hd.addWidget(t(s, dim, 6))
            v.addLayout(hd)
            ln = QFrame()
            ln.setFixedHeight(1)
            if classic:                                   # (b372: Classic's state line, glowing at the start)
                ln.setStyleSheet(f"background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {border}, "
                                 f"stop:0.05 {acc}, stop:0.22 {acc}, stop:0.24 {border}, stop:1 {border}); border: none;")
            else:
                ln.setStyleSheet(f"background: {border}; border: none;")
            v.addWidget(ln)
            body = QHBoxLayout()
            body.setSpacing(6)
            left = QVBoxLayout()
            left.setSpacing(4)
            if classic:                                   # (the classic look's centrepiece: the particle sphere)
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
                left.addWidget(box(ball, panel, 3))
            chat = QVBoxLayout()
            chat.setSpacing(3)
            chat.addStretch()
            chat.addLayout(bubble("What's on today?", True))
            chat.addLayout(bubble("Dentist at 3 PM.", False))
            left.addLayout(chat, 1) if not classic else left.addWidget(box(chat, panel, 3), 1)
            bar = QHBoxLayout()
            bar.setSpacing(4)
            if classic:                                   # (b372: the + is a pill of its own)
                plus = pill("+")
                bar.addWidget(plus)
            inp = t("Type to Jarvis…" if classic else "Message Jarvis", faint, 6)
            inp.setStyleSheet(f"color: {faint}; background: {panel}; border: 1px solid {border}; "
                              f"border-radius: {7 if classic else 6}px; padding: 2px 6px;")
            bar.addWidget(inp, 1)
            send = pill("Send") if classic else t("Send", faint, 6)
            if classic:                                   # (lit: cyan on deep blue, like the real Send)
                send.setStyleSheet(f"color: {acc}; background: #0f2433; border: 1px solid #1f5a78; "
                                   f"border-radius: 4px; padding: 0px 4px;")
            bar.addWidget(send)
            left.addLayout(bar)
            body.addLayout(left, 3)
            # the side panel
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

    # b371 v2 (owner: the drawn orbs "look nothing like the stuff at all"): the REAL pop-ups, in the box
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
        w.setParent(holder, Qt.WindowType.Widget)        # (a widget in the box, not its own window up top)
        w._place = lambda: None
        w._stay_on_top = lambda: None
        w.enabled = True
        h.addStretch()
        h.addWidget(w)
        h.addStretch()
        holder.pop = w
        return holder

    # a small drawing of each pop-up (only if the real one can't be made)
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
            working = int(t / 2.4) % 2 == 1                  # (the same rhythm as the real one above)
            col = QColor("#2f8cff") if working else QColor("#3dffb0")
            if self.key == "sphere":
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
            # top: the steps as small dots, and "Skip setup"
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
            # bottom: Back / Next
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
                except Exception as e:                   # (a step that can't be made is left out, never stuck)
                    print(f"[Setup] the {name} step couldn't be made: {e}")
                    continue
                if name not in ("Capabilities", "Accounts"):   # (a small window scrolls; those two scroll already)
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
            self.follow = QTimer(self)                   # (keeps covering the window if it's resized)
            self.follow.timeout.connect(lambda: self.geometry() != parent.rect() and self.setGeometry(parent.rect()))
            self.follow.start(300)

        # ── the steps ──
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
                        return                           # (still downloading: the note says so)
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
                o.l.hide()                               # (v3, owner: no descriptions under the looks)
                o.clicked.connect(lambda k=k: self.pick_look(k))
                row.addWidget(o)
                self.look_opts[k] = o
            v.addLayout(row)
            self.look_note = lab("", C["faint"], 8)
            self.look_note.hide()                        # (only when there's something to say)
            v.addWidget(self.look_note)
            v.addWidget(small_head("Pop-up when you say “Jarvis”"))
            row2 = QHBoxLayout()
            row2.setSpacing(10)
            self.pop_opts = {}
            self.tile_pops = []
            for k, name in (("sphere", "Sphere"), ("reactor", "Arc reactor")):
                try:
                    art = real_pop(k)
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
            try:                                         # b371 v2 (owner: "it's supposed to be the same window as
                import connect_accounts as CA            #  connect accounts, just there"): the real screen, here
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

        # ── moving between steps ──
        def save_accounts(self):
            """What was typed into the Connect accounts step is kept (like its own "Save and close")."""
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
            """The real pop-up, at the top of the screen, switching between listening and working."""
            if on == self.demo_on:
                return
            self.demo_on = on
            if on:
                self.demo_t0 = time.time()
                self.demo.start(300)
                self.demo_tick()
            else:
                self.demo.stop()
                self.pop_state("LISTENING")              # (hides it)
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
            for w in getattr(self, "tile_pops", []):    # (the ones in the boxes do the same, in step)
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
        """Settings' own Capabilities section, alone (same switches, same questions before the risky ones)."""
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

        def _head(self, text):                           # (the step has its own title)
            pass

    return Setup()
