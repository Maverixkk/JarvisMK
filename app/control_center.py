"""CONTROL CENTER (Nov 14, asked for by voice through Jarvis): a little circle on the edge of the screen. Hover it and
your chosen instant tasks (up to five) fan out round it; click one and it's done at once — the same as saying it,
without having to say it. A click doesn't talk back unless something went wrong or it needs an answer.

  * Pick the tasks: right-click the button -> "Edit tasks…", or say "add night mode to my quick actions",
    "take clip that out of quick actions", "what's in my quick actions?" (the old name, "control center", still
    works: renamed Quick actions Nov 16).
  * Drag the circle up or down the edge to move it; drag it across to the other side of the screen.
  * Always on screen, over games and full-screen videos too (Nov 14: "it goes away when an application is
    fullscreened or just open at all" -> always show it). "hide / show the control center" switches it.
Saved in config/control_center.json: {"on", "side", "y", "slots": [{"label", "command"}]}.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "control_center.json"
MAX = 5
_lock = threading.Lock()
OPEN_EDITOR = [False]          # "edit my control center" said out loud: the window opens it on the UI side


# ── the saved setup ──────────────────────────────────────────────────────────────────────────────────────────
def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    d.setdefault("on", True)
    d.setdefault("side", "right")
    d.setdefault("y", 0.42)
    d["slots"] = [s for s in (d.get("slots") or []) if isinstance(s, dict) and s.get("command")][:MAX]
    return d


def save(d: dict):
    STORE.parent.mkdir(exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(STORE)


def label_for(command: str) -> str:
    c = re.sub(r"\s+", " ", (command or "").strip().rstrip(".!?"))
    c = re.sub(r"^(?:jarvis,?\s+|please\s+|can you\s+)", "", c, flags=re.I)
    c = c[:1].upper() + c[1:]
    return c if len(c) <= 22 else c[:21].rstrip() + "…"


def _clean_cmd(command: str) -> str:
    c = re.sub(r"\s+", " ", (command or "").strip().strip("\"'“”")).rstrip(".")
    return re.sub(r"^(?:jarvis,?\s+)", "", c, flags=re.I)


def add(command: str, label: str = "") -> str:
    cmd = _clean_cmd(command)
    if not cmd:
        return "Which task, sir? Say it the way you'd ask me, e.g. 'night mode' or 'open Spotify'."
    with _lock:
        d = load()
        if any(s["command"].lower() == cmd.lower() for s in d["slots"]):
            return f"{label_for(cmd)} is already in your Quick actions."
        if len(d["slots"]) >= MAX:
            names = ", ".join(s["label"] for s in d["slots"])
            return f"It's full: {names}. Take one out first."
        d["slots"].append({"label": (label or label_for(cmd))[:24], "command": cmd})
        d["on"] = True
        save(d)
    return f"{label or label_for(cmd)} added to your Quick actions."


def _find(which: str, slots: list):
    w = (which or "").strip().lower().rstrip(".")
    m = re.fullmatch(r"(?:number |the )?(\d|one|two|three|four|five|first|second|third|fourth|fifth|last)(?: one)?", w)
    if m:
        n = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "first": 1, "second": 2, "third": 3,
             "fourth": 4, "fifth": 5}.get(m.group(1)) or (len(slots) if m.group(1) == "last" else int(m.group(1)))
        return n - 1 if 1 <= n <= len(slots) else None
    for i, s in enumerate(slots):
        if w in (s["command"].lower(), s["label"].lower().rstrip("…")):
            return i
    hits = [i for i, s in enumerate(slots) if w and (w in s["command"].lower() or w in s["label"].lower())]
    return hits[0] if len(hits) == 1 else None


def remove(which: str) -> str:
    with _lock:
        d = load()
        i = _find(which, d["slots"])
        if i is None:
            have = ", ".join(s["label"] for s in d["slots"]) or "nothing yet"
            return f"I can't find that in your Quick actions (it has: {have})."
        gone = d["slots"].pop(i)
        save(d)
    return f"{gone['label']} taken out of your Quick actions."


def listing() -> str:
    d = load()
    if not d["slots"]:
        return "Your Quick actions are empty. Say 'add night mode to my quick actions', or right-click the button."
    return "In your Quick actions: " + ", ".join(s["label"] for s in d["slots"]) + "."


def set_on(on: bool) -> str:
    with _lock:
        d = load()
        d["on"] = bool(on)
        save(d)
    return "Quick actions on: the button's on the edge of your screen." if on else "Quick actions hidden."


def set_side(side: str) -> str:
    side = "left" if str(side).lower().startswith("l") else "right"
    with _lock:
        d = load()
        d["side"], d["on"] = side, True
        save(d)
    return f"Quick actions are on the {side} now."


def set_slots(commands: list) -> str:
    with _lock:
        d = load()
        old = {s["command"].lower(): s.get("label") for s in d["slots"]}
        new = []
        for c in commands:
            c = _clean_cmd(c)
            if c and c.lower() not in {s["command"].lower() for s in new}:
                new.append({"label": old.get(c.lower()) or label_for(c), "command": c})
        d["slots"] = new[:MAX]
        save(d)
    return listing()


def control_center(action: str = "list", task: str = "", label: str = "", side: str = "", **_) -> str:
    a = (action or "list").lower()
    if a in ("add", "put", "pin"):
        return add(task, label)
    if a in ("remove", "take_out", "delete", "unpin"):
        return remove(task)
    if a in ("clear", "empty"):
        return set_slots([])
    if a in ("show", "on"):
        return set_on(True)
    if a in ("hide", "off"):
        return set_on(False)
    if a == "side":
        return set_side(side or task)
    if a in ("edit", "open"):
        OPEN_EDITOR[0] = True
        return "Here are your Quick actions."
    return listing()


TOOLS = {"control_center": control_center}
DECLARATIONS = [{
    "name": "control_center",
    "description": (
        "Quick actions (called the Control Center before Nov 16): a round button on the edge of their screen; "
        "hovering it shows up to 5 tasks they "
        "picked, and clicking one does it at once (the task is a command exactly as they'd say it to you, e.g. "
        "'night mode', 'open Spotify', 'clip that', 'pause the music'). action 'add' (task = the command, label = "
        "an optional short name) = 'put night mode in my quick actions'; 'remove' (task = which one: its name or "
        "1-5) = 'take clip that out'; 'list'; 'clear'; 'show' / 'hide'; 'side' (side = left|right) = 'move the "
        "quick actions to the left'; 'edit' = open the editor window."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "add | remove | list | clear | show | hide | side | edit"},
        "task": {"type": "string", "description": "add: the command as they'd say it; remove: name or number"},
        "label": {"type": "string", "description": "optional short name to show"},
        "side": {"type": "string", "description": "left | right"}}, "required": ["action"]},
}]


# ── icons: a small hand-drawn line icon picked from what the task does (or the app's own icon) ────────────────
_KINDS = [
    ("moon", r"\bnight|sleep|bed ?time|dark mode"),
    ("film", r"\bmovie|film|netflix|cinema"),
    ("camera", r"\bclip|record|screenshot|capture"),
    ("game", r"\bfortnite|game|steam|roblox|minecraft|epic|xbox|play(?:ing)? (?:a )?game"),
    ("chat", r"\bdiscord|squad|message|text |dm\b|chat"),
    ("next", r"\bskip|next (?:song|track)|next\b"),
    ("pause", r"\bpause|resume|stop the music|play pause"),
    ("music", r"\bspotify|music|song|playlist|album|lofi"),
    ("video", r"\byoutube|video"),
    ("mute", r"\bmute|unmute|silence"),
    ("volume", r"\bvolume|louder|quieter|turn (?:it|the sound) (?:up|down)"),
    ("headphones", r"\bheadphones|airpods|headset|speakers"),
    ("mic", r"\bmic\b|microphone"),
    ("lock", r"\block\b|lock (?:the|my) (?:pc|computer)"),
    ("sun", r"\bmorning|bright|light mode|day mode"),
    ("cloud", r"\bweather|rain|forecast"),
    ("timer", r"\btimer|alarm|remind|countdown"),
    ("folder", r"\bfolder|downloads|documents|files\b|desktop"),
    ("study", r"\bstudy|homework|quiz|focus"),
    ("power", r"\bperformance|battery|power"),
]


def kind_for(command: str) -> str:
    c = (command or "").lower()
    for k, rx in _KINDS:
        if re.search(rx, c):
            return k
    return "bolt"


def app_for(command: str) -> str:
    m = re.fullmatch(r"(?:open|launch|start|run)\s+(?:up\s+)?(?:the\s+)?(.+?)(?:\s+app)?", (command or "").strip(),
                     re.I)
    return m.group(1).strip() if m else ""


_lnk_cache: dict = {}


def find_shortcut(app: str) -> str:
    """The Start-menu shortcut for an app (for its real icon), or ''."""
    if not app or os.name != "nt":
        return ""
    key = app.lower()
    if key in _lnk_cache:
        return _lnk_cache[key]
    best = ""
    roots = [Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
             Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
             Path.home() / "Desktop"]
    want = re.sub(r"[^a-z0-9]", "", key)
    for r in roots:
        try:
            for f in r.rglob("*.lnk"):
                stem = re.sub(r"[^a-z0-9]", "", f.stem.lower())
                if stem == want:
                    best = str(f)
                    break
                if not best and want and stem.startswith(want) and not re.search(r"uninstall|help|readme", f.stem, re.I):
                    best = str(f)
        except Exception:
            continue
        if best and re.sub(r"[^a-z0-9]", "", Path(best).stem.lower()) == want:
            break
    _lnk_cache[key] = best
    return best


def _fullscreen_in_front(own: int = 0) -> bool:
    """Is a full-screen game or video in front on its screen? (Then the circle keeps out of the way.)"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        if not h or h == own:
            return False
        cls = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, cls, 64)
        if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):          # the desktop / taskbar
            return False
        r = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        mon = u.MonitorFromWindow(h, 2)
        if own and u.MonitorFromWindow(own, 2) != mon:                 # (full screen on another monitor: fine)
            return False
        if not u.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return False
        m = mi.rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    except Exception:
        return False


# ── the circle (Qt) ──────────────────────────────────────────────────────────────────────────────────────────
try:
    from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, QFileInfo, QEasingCurve, QVariantAnimation
    from PyQt6.QtGui import QColor, QPainter, QPen, QPainterPath, QFont, QFontMetrics, QBrush, QCursor, QAction
    from PyQt6.QtWidgets import (QApplication, QWidget, QMenu, QFileIconProvider, QLineEdit, QLabel, QPushButton,
                                 QVBoxLayout, QHBoxLayout, QFrame)
    import motion as _motion            # Nov 16: springs + the rubber band (how iOS moves things)
    _QT = True
except Exception:                       # (tests / no Qt)
    _QT = False

# Nov 15: follows tray -> Window style: the new look (warm graphite, one amber accent, no glows) or the
# previous look (navy and cyan).
INK, DIM, FAINT = "#e9e7e2", "#a3a098", "#6f6d67"
DISC, DISC_HI, EDGE, ACCENT = "#1f1f1d", "#282826", "#3a3a36", "#6a98d6"
FIELD, ICON = "#161615", "#cfccc5"
LINE = "#2e2e2b"                                        # (the thin outline the main window's message box has)
try:                                                    # the previous look keeps the navy and cyan circle
    import theme as _theme
    if not _theme.is_new():
        INK, DIM, FAINT = "#e6edf3", "#8b98a5", "#56616d"
        DISC, DISC_HI, EDGE, ACCENT = "#0d131a", "#16212c", "#223040", "#4fd1ff"
        FIELD, ICON = "#0a1016", "#c9d4de"
        LINE = "#1b2733"
except Exception:
    pass


def draw_icon(p, kind: str, c, s: float, color):
    """A solid icon centred on c, about s px across (Nov 15: filled shapes, not thin outlines; the owner said the
    hollow line icons looked AI-made). Holes (a camera lens, a keyhole) are real cut-outs, so they show the button."""
    from PyQt6.QtGui import QPainterPathStroker
    p.save()
    p.translate(c)
    k = s / 18.0
    p.scale(k, k)
    pen = QPen(color, 2.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    P = QPointF

    def fill(path):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPath(path)

    def line(*pts):                                   # a thick rounded stroke
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for x, y in zip(pts, pts[1:]):
            p.drawLine(x, y)

    def arc(rect, start, span):
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(rect, int(start * 16), int(span * 16))

    def stroke(path, w=1.8):                          # a line as a shape, for cutting out
        st = QPainterPathStroker()
        st.setWidth(w)
        st.setCapStyle(Qt.PenCapStyle.RoundCap)
        return st.createStroke(path)

    def rr(x, y, w, h, r):
        q = QPainterPath()
        q.addRoundedRect(QRectF(x, y, w, h), r, r)
        return q

    def circ(x, y, r):
        q = QPainterPath()
        q.addEllipse(P(x, y), r, r)
        return q

    def poly(*pts):
        q = QPainterPath(pts[0])
        for pt in pts[1:]:
            q.lineTo(pt)
        q.closeSubpath()
        return q

    if kind == "moon":
        fill(circ(0, 0, 7.5).subtracted(circ(4.5, -3.5, 6.2)))
    elif kind in ("film", "video"):
        fill(rr(-8.5, -6.5, 17, 13, 3.5).subtracted(poly(P(-2.2, -3.4), P(3.8, 0), P(-2.2, 3.4))))
    elif kind == "camera":
        body = rr(-8.5, -4.5, 17, 11.5, 2.5).united(rr(-3.5, -7.5, 7, 4.5, 1.5))
        fill(body.subtracted(circ(0, 1, 3.9)).united(circ(0, 1, 2.1)))
    elif kind == "game":
        pad = rr(-9, -5.5, 18, 11, 5.5)
        cross = QPainterPath(P(-6, 0)); cross.lineTo(P(-2, 0))
        cross.moveTo(P(-4, -2)); cross.lineTo(P(-4, 2))
        fill(pad.subtracted(stroke(cross, 1.7)).subtracted(circ(3.3, -1.2, 1.2)).subtracted(circ(5.6, 1.2, 1.2)))
    elif kind == "chat":
        fill(rr(-8.5, -7.5, 17, 12, 3.5).united(poly(P(-6, 3), P(-6, 8), P(-1, 3))))
    elif kind == "next":
        fill(poly(P(-7, -6.5), P(3, 0), P(-7, 6.5)).united(rr(4.3, -6.5, 3, 13, 1.2)))
    elif kind == "pause":
        fill(rr(-6, -7, 4, 14, 1.3).united(rr(2, -7, 4, 14, 1.3)))
    elif kind == "music":
        fill(poly(P(-3.2, -6.2), P(7, -8.6), P(7, -5), P(-3.2, -2.6)))
        line(P(-2.1, 5), P(-2.1, -5.5))
        line(P(5.9, 3.5), P(5.9, -7))
        fill(QPainterPath(circ(-4.5, 5, 2.9)).united(circ(3.5, 3.5, 2.9)))
    elif kind in ("volume", "mute"):
        fill(poly(P(-8.5, -3.2), P(-4.5, -3.2), P(1, -7.5), P(1, 7.5), P(-4.5, 3.2), P(-8.5, 3.2)))
        if kind == "volume":
            arc(QRectF(0.5, -3.8, 6.5, 7.6), -55, 110)
            arc(QRectF(1.2, -7.5, 9.5, 15), -50, 100)
        else:
            line(P(4, -3), P(9, 3))
            line(P(9, -3), P(4, 3))
    elif kind == "headphones":
        arc(QRectF(-7.2, -7.5, 14.4, 15), 0, 180)
        fill(rr(-9, -0.5, 5.5, 8.5, 2).united(rr(3.5, -0.5, 5.5, 8.5, 2)))
    elif kind == "mic":
        fill(rr(-3.6, -8.5, 7.2, 12, 3.6))
        arc(QRectF(-6.5, -4, 13, 10), 180, 180)
        line(P(0, 6.2), P(0, 8.5))
    elif kind == "lock":
        arc(QRectF(-4.3, -8.8, 8.6, 10.5), 0, 180)
        line(P(-4.3, -3.5), P(-4.3, -1))
        line(P(4.3, -3.5), P(4.3, -1))
        fill(rr(-7, -1.5, 14, 10, 2.2).subtracted(circ(0, 2.6, 1.6)).subtracted(rr(-0.75, 2.5, 1.5, 3.4, 0.6)))
    elif kind == "sun":
        fill(circ(0, 0, 4.3))
        for i in range(8):
            a = i * math.pi / 4
            line(P(6.6 * math.cos(a), 6.6 * math.sin(a)), P(8.4 * math.cos(a), 8.4 * math.sin(a)))
    elif kind == "cloud":
        fill(circ(-3, 1, 4.6).united(circ(2.5, -1.5, 5.4)).united(rr(-8.5, 1, 17, 6, 3)))
    elif kind == "timer":
        hands = QPainterPath(P(0, -2.5)); hands.lineTo(P(0, 1.8)); hands.lineTo(P(3.2, 3.4))
        fill(circ(0, 1.8, 7.3).subtracted(stroke(hands, 1.8)).united(rr(-2.5, -9, 5, 2.2, 1)))
    elif kind == "folder":
        fill(poly(P(-9, 7), P(-9, -6.5), P(-3, -6.5), P(-1, -4), P(9, -4), P(9, 7)))
    elif kind == "study":
        left = QPainterPath(P(-0.8, -4.8))
        left.cubicTo(P(-3, -7), P(-7, -7), P(-9, -6)); left.lineTo(P(-9, 6))
        left.cubicTo(P(-7, 5), P(-3, 5), P(-0.8, 7)); left.closeSubpath()
        right = QPainterPath(P(0.8, -4.8))
        right.cubicTo(P(3, -7), P(7, -7), P(9, -6)); right.lineTo(P(9, 6))
        right.cubicTo(P(7, 5), P(3, 5), P(0.8, 7)); right.closeSubpath()
        fill(left.united(right))
    elif kind == "power":
        arc(QRectF(-7, -6, 14, 14), 120, 300)
        line(P(0, -8.5), P(0, -1))
    elif kind == "plus":
        line(P(-6, 0), P(6, 0))
        line(P(0, -6), P(0, 6))
    else:                                               # bolt
        fill(poly(P(1.8, -9.5), P(-6, 1.8), P(-0.6, 1.8), P(-1.8, 9.5), P(6, -1.8), P(0.6, -1.8)))
    p.restore()


if _QT:
    def _mix(a, b, t):
        t = max(0.0, min(1.0, t))
        return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                      round(a.blue() + (b.blue() - a.blue()) * t))

    class ControlCenter(QWidget):
        """The circle and its fan of tasks. run(command) is called on a click (main sends it like a typed command,
        marked as a button so he doesn't talk back unless something's wrong). game_on() hides it during games."""
        DOT = 34            # the main button (Nov 16: same look as the task buttons, a little smaller)
        BTN = 42            # each task
        R = 88              # how far the tasks fan out
        MARGIN = 6
        W, H = 330, 236

        def __init__(self, run, game_on=lambda: False, on_edit=None):
            super().__init__(None)
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                                Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.setMouseTracking(True)
            self.setFixedSize(self.W, self.H)
            self.run, self.game_on, self.on_edit = run, game_on, on_edit
            self.cfg = load()
            self._mtime = 0.0
            self.open_t = 0.0                  # 0 closed .. 1 open (animated)
            self.hover = -1                    # which task the mouse is on (-1 none, -2 the circle)
            self.flash = {}                    # task index -> time clicked (a short ring after a click)
            self.icons = {}                    # command -> QPixmap of the app's own icon
            self._press = None
            self._dragging = False
            # Nov 16: springs instead of a fixed 190 ms curve. Open / close / open again halfway carries on from where
            # it is at the speed it's going (a timed animation restarted from zero). Each task pops out on its own
            # spring a moment after the one before, with a little bounce.
            self._sp = _motion.Springs(self, self._moved, {"open": 1.0})
            self._sp.add("open", 0.0, 0.36, 0.0)
            self._sp.add("y", 0.0, 0.42, 0.0, scale=40)  # (the circle springing back after a drag past the end)
            self._shown_y = None
            self._close_t = QTimer(self)
            self._close_t.setSingleShot(True)
            self._close_t.timeout.connect(lambda: self._open(False))
            self._tick = QTimer(self)
            self._tick.timeout.connect(self._poll)
            self._tick.start(700)
            self._fx = QTimer(self)
            self._fx.timeout.connect(self._fx_step)
            self._load_icons()
            self._place()
            self._poll(first=True)

        # where it sits
        def _screen(self):
            return QApplication.primaryScreen().availableGeometry()

        def _center(self) -> QPointF:
            """The circle's centre inside this window."""
            x = self.W - self.MARGIN - self.DOT / 2 if self.cfg["side"] == "right" else self.MARGIN + self.DOT / 2
            return QPointF(x, self.H / 2)

        def _place(self, frac=None, loose=False):
            g = self._screen()
            y = g.y() + int((self.cfg.get("y", 0.42) if frac is None else frac) * g.height()) - self.H // 2
            if loose:                                # (dragged past the end: the circle may go to the very edge)
                y = max(g.y() - self.H // 2, min(y, g.bottom() - self.H // 2))
            else:
                y = max(g.y() - self.H // 2 + self.DOT, min(y, g.bottom() - self.H // 2 - self.DOT))
            x = g.right() - self.W + 1 if self.cfg["side"] == "right" else g.x()
            self.move(x, y)

        def _positions(self) -> list:
            n = len(self.cfg["slots"]) or 1          # (an empty one shows a single "+")
            c = self._center()
            base = 180 if self.cfg["side"] == "right" else 0
            step = min(34, 140 / max(1, n - 1)) if n > 1 else 0
            out = []
            for i in range(n):
                k = (i - (n - 1) / 2) * step              # (task 1 at the top)
                a = math.radians(base - k if self.cfg["side"] == "right" else base + k)
                r = self.R * (0.55 + 0.45 * self._ease(i, n))
                out.append(QPointF(c.x() + r * math.cos(a), c.y() + r * math.sin(a)))
            return out

        def _ease(self, i, n):
            """Each task's own spring (0 in, 1 out; a touch over 1 while it bounces)."""
            name = f"t{i}"
            if name not in self._sp.s:
                self._sp.add(name, 1.0 if self.open_t >= 0.999 else 0.0, 0.40, 0.28)
            return self._sp.value(name)

        def _moved(self):
            self.open_t = self._sp.value("open")
            if self._shown_y is not None and not self._dragging:
                g = self._screen()
                self._place(self._sp.value("y") / max(1, g.height()), loose=True)
                if not self._sp.moving("y"):
                    self._shown_y = None
                    self._place()
            self.update()

        # state
        def _poll(self, first=False):
            try:
                m = STORE.stat().st_mtime if STORE.exists() else 0.0
            except OSError:
                m = 0.0
            if m != self._mtime:
                self._mtime = m
                self.cfg = load()
                self._load_icons()
                if not self._dragging:
                    self._place()
                self.update()
            want = bool(self.cfg.get("on", True))
            if want and not self.isVisible():
                self._place()
                self.show()
            elif not want and self.isVisible():
                self._open(False, at_once=True)
                self.hide()
            if self.isVisible() and not first:
                self._keep_on_top()
            if OPEN_EDITOR[0]:
                OPEN_EDITOR[0] = False
                self.edit()

        def _keep_on_top(self):
            """Stay above everything, full-screen windows included (Windows can drop a tool window's 'always on
            top' when another app goes full screen)."""
            if os.name == "nt":
                try:
                    import ctypes
                    ctypes.windll.user32.SetWindowPos(int(self.winId()), -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
                    return
                except Exception:
                    pass
            self.raise_()

        def _load_icons(self):
            for s in self.cfg["slots"]:
                cmd = s["command"]
                if cmd in self.icons:
                    continue
                pm = None
                lnk = find_shortcut(app_for(cmd))
                if lnk:
                    try:
                        ic = QFileIconProvider().icon(QFileInfo(lnk))
                        if not ic.isNull():
                            pm = ic.pixmap(48, 48)
                    except Exception:
                        pm = None
                self.icons[cmd] = pm

        def _open(self, yes: bool, at_once=False):
            target = 1.0 if yes else 0.0
            n = len(self.cfg["slots"]) or 1
            for i in range(n):
                self._ease(i, n)                     # (make sure every task has its spring)
            if at_once:
                for name in list(self._sp.s):
                    if name != "y":
                        self._sp.jump(name, target)
                if not yes:
                    self.hover = -1
                return
            if self._sp.s["open"].target == target and (self._sp.moving("open") or self.open_t == target):
                return
            if yes:                                  # out: quick, each task a moment after the last, a small bounce
                self._sp.to("open", 1.0, 0.36, 0.0)
                for i in range(n):
                    self._sp.to(f"t{i}", 1.0, 0.40, 0.28, delay=0.022 * i)
            else:                                    # back in: quicker, no bounce, the last one first
                self._sp.to("open", 0.0, 0.26, 0.0)
                for i in range(n):
                    self._sp.to(f"t{i}", 0.0, 0.24, 0.0, delay=0.012 * (n - 1 - i))
                self.hover = -1

        # mouse
        def _hit(self, pos) -> int:
            c = self._center()
            if math.hypot(pos.x() - c.x(), pos.y() - c.y()) <= self.DOT / 2 + 3:
                return -2
            if self.open_t > 0.6:
                for i, q in enumerate(self._positions()):
                    if math.hypot(pos.x() - q.x(), pos.y() - q.y()) <= self.BTN / 2 + 2:
                        return i
            return -1

        def enterEvent(self, e):
            self._close_t.stop()
            self._open(True)

        def leaveEvent(self, e):
            if not self._dragging:
                self._close_t.start(260)

        def mouseMoveEvent(self, e):
            pos = e.position()
            if self._press is not None and (e.buttons() & Qt.MouseButton.LeftButton) and self._press[0] == -2:
                if self._dragging or abs(e.globalPosition().y() - self._press[1].y()) > 6 or \
                        abs(e.globalPosition().x() - self._press[1].x()) > 40:
                    self._drag_to(e.globalPosition())
                    return
            h = self._hit(pos)
            if h != self.hover:
                self.hover = h
                self.setCursor(Qt.CursorShape.PointingHandCursor if h >= 0 else Qt.CursorShape.ArrowCursor)
                self.update()

        def mousePressEvent(self, e):
            if e.button() == Qt.MouseButton.LeftButton:
                self._press = (self._hit(e.position()), e.globalPosition())

        def mouseReleaseEvent(self, e):
            press, self._press = self._press, None
            if self._dragging:
                self._dragging = False
                self._save_spot()
                g = self._screen()
                if self._shown_y is not None and abs(self._shown_y - self.cfg["y"]) * g.height() > 0.5:
                    start = self._shown_y * g.height()                   # let go past the end: spring back
                    self._shown_y = self.cfg["y"]
                    self._sp.run("y", start, self.cfg["y"] * g.height(), 0.42, 0.0)
                else:
                    self._shown_y = None
                return
            if e.button() == Qt.MouseButton.RightButton:
                self._menu(e.globalPosition().toPoint())
                return
            if e.button() != Qt.MouseButton.LeftButton or press is None:
                return
            h = self._hit(e.position())
            if h != press[0]:
                return
            if h >= 0:
                if not self.cfg["slots"]:
                    self.edit()
                    return
                self.flash[h] = time.time()
                if not self._fx.isActive():
                    self._fx.start(16)
                cmd = self.cfg["slots"][h]["command"]
                threading.Thread(target=self._run_safe, args=(cmd,), daemon=True).start()
                QTimer.singleShot(420, lambda: self._open(False))
            elif h == -2 and not self.cfg["slots"]:
                self.edit()

        def _run_safe(self, cmd):
            try:
                self.run(cmd)
            except Exception as ex:
                print(f"[Quick actions] {ex}")

        def _drag_to(self, gpos):
            self._dragging = True
            self._open(False, at_once=True)
            g = self._screen()
            side = "right" if gpos.x() > g.x() + g.width() / 2 else "left"
            if side != self.cfg["side"]:
                self.cfg["side"] = side
            # Nov 16: past the top or bottom it follows less and less (the iOS rubber band), and springs back on
            # release. d = 60 px: it can never stretch further than that.
            raw = (gpos.y() - g.y()) / max(1, g.height())
            lo, hi = 0.05, 0.95
            self.cfg["y"] = max(lo, min(hi, raw))
            if raw < lo or raw > hi:
                edge = lo if raw < lo else hi
                shown = edge + _motion.rubber((raw - edge) * g.height(), 60) / max(1, g.height())
            else:
                shown = raw
            self._shown_y = shown
            self._place(shown, loose=True)
            self.update()

        def _save_spot(self):
            with _lock:
                d = load()
                d["side"], d["y"] = self.cfg["side"], round(self.cfg["y"], 3)
                save(d)
            try:
                self._mtime = STORE.stat().st_mtime
            except OSError:
                pass

        def _menu(self, at):
            m = QMenu()
            _motion.spring_menu(m)
            m.setStyleSheet(f"QMenu{{background:{DISC};color:{INK};border:1px solid {EDGE};border-radius:8px;"
                            f"padding:5px;font-size:10pt}} QMenu::item{{padding:6px 18px;border-radius:5px}}"
                            f"QMenu::item:selected{{background:{DISC_HI}}} QMenu::separator{{height:1px;"
                            f"background:{EDGE};margin:4px 8px}}")
            a_edit = m.addAction("Edit tasks…")
            a_side = m.addAction("Move to the " + ("left" if self.cfg["side"] == "right" else "right"))
            m.addSeparator()
            a_hide = m.addAction("Hide")
            got = m.exec(at)
            if got == a_edit:
                self.edit()
            elif got == a_side:
                set_side("left" if self.cfg["side"] == "right" else "right")
                self._poll()
            elif got == a_hide:
                set_on(False)
                self._poll()

        def edit(self):
            if self.on_edit:
                self.on_edit()
                return
            dlg = getattr(self, "_dlg", None)
            if dlg is None or not dlg.isVisible():
                self._dlg = EditPanel(self._poll)
                self._dlg.show()
            self._dlg.raise_()
            self._dlg.activateWindow()

        def _fx_step(self):
            now = time.time()
            self.flash = {i: t for i, t in self.flash.items() if now - t < 0.6}
            if not self.flash:
                self._fx.stop()
            self.update()

        # paint
        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            c = self._center()
            t = max(0.0, min(1.0, self.open_t))
            # an almost-invisible fan behind the tasks, so the mouse can travel between them without it closing
            if t > 0.05:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 1))
                span = self.R + self.BTN / 2 + 8
                if self.cfg["side"] == "right":
                    p.drawPie(QRectF(c.x() - span, c.y() - span, span * 2, span * 2), 90 * 16, 180 * 16)
                else:
                    p.drawPie(QRectF(c.x() - span, c.y() - span, span * 2, span * 2), -90 * 16, 180 * 16)
            # the main button (Nov 16, the owner's pick): in the main window's style, like its "Message Jarvis" box:
            # the panel colour, a thin outline, no amber ring, no glow. Inside, Jarvis's dots redone: fewer, bigger,
            # solid white, turning a little as it opens. (It was a faint see-through circle with tiny dots.)
            hov_main = self.hover == -2
            p.setPen(QPen(QColor(LINE), 1))
            p.setBrush(QColor(DISC_HI if (hov_main or t > 0.5) else DISC))
            p.drawEllipse(c, self.DOT / 2, self.DOT / 2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(INK))
            for i in range(6):
                a = i * math.pi / 3 + t * math.pi / 3
                r = 2.1 if i % 2 == 0 else 1.5
                p.drawEllipse(QPointF(c.x() + 6.6 * math.cos(a), c.y() + 6.6 * math.sin(a)), r, r)
            if t <= 0.01:
                p.end()
                return
            slots = self.cfg["slots"]
            pos = self._positions()
            f = QFont("Segoe UI", 9)
            f.setWeight(QFont.Weight.Medium)
            p.setFont(f)
            fm = QFontMetrics(f)
            for i, q in enumerate(pos):
                e = self._ease(i, len(pos))
                if e <= 0.005:
                    continue
                sc = 0.7 + 0.3 * e                   # (a touch bigger than full size while it bounces: the pop)
                rad = self.BTN / 2 * sc
                hov = i == self.hover
                p.setOpacity(max(0.0, min(1.0, e)))
                bg = QColor(DISC_HI if hov else DISC)
                bg.setAlphaF(0.96)
                p.setBrush(bg)
                p.setPen(QPen(QColor(ACCENT if hov else EDGE), 1.2 if hov else 1))
                p.drawEllipse(q, rad, rad)
                if i in self.flash:                  # clicked: a ring goes out from it
                    k = (time.time() - self.flash[i]) / 0.6
                    ring = QColor(ACCENT)
                    ring.setAlphaF(max(0.0, 0.9 * (1 - k)))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(ring, 2))
                    p.drawEllipse(q, rad + 3 + 8 * k, rad + 3 + 8 * k)
                if not slots:
                    draw_icon(p, "plus", q, 16 * sc, QColor(DIM))
                    label = "Add a task"
                else:
                    s = slots[i]
                    pm = self.icons.get(s["command"])
                    if pm is not None and not pm.isNull():
                        sz = 22 * sc
                        p.drawPixmap(QRectF(q.x() - sz / 2, q.y() - sz / 2, sz, sz), pm, QRectF(pm.rect()))
                    else:
                        draw_icon(p, kind_for(s["command"]), q, 18 * sc, QColor(INK if hov else ICON))
                    label = s["label"]
                if hov and e > 0.9:                  # its name, beside it
                    tw = fm.horizontalAdvance(label) + 20
                    th = 26
                    if self.cfg["side"] == "right":
                        r = QRectF(q.x() - rad - 8 - tw, q.y() - th / 2, tw, th)
                    else:
                        r = QRectF(q.x() + rad + 8, q.y() - th / 2, tw, th)
                    p.setPen(QPen(QColor(EDGE), 1))
                    p.setBrush(QColor(DISC))
                    p.drawRoundedRect(r, 7, 7)
                    p.setPen(QColor(INK))
                    p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)
            p.setOpacity(1)
            p.end()

    class EditPanel(QWidget):
        """Pick the tasks: five lines, each the way you'd say it to Jarvis."""

        def __init__(self, saved=None):
            super().__init__(None)
            self.saved = saved
            self.setWindowTitle("Quick actions")
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                                Qt.WindowType.Tool)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setFixedWidth(380)
            _motion.spring_in(self)                      # (Nov 16: opens on a spring)
            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)
            card = QFrame()
            card.setObjectName("card")
            card.setStyleSheet(f"#card{{background:{DISC};border:1px solid {EDGE};border-radius:12px}}"
                               f"QLabel{{color:{INK};background:transparent}}"
                               f"QLineEdit{{background:{FIELD};color:{INK};border:1px solid {EDGE};border-radius:7px;"
                               f"padding:7px 10px;font-size:10pt;selection-background-color:{ACCENT};selection-color:{FIELD}}}"
                               f"QLineEdit:focus{{border:1px solid {ACCENT}}}"
                               f"QPushButton{{background:{DISC_HI};color:{INK};border:1px solid {EDGE};"
                               f"border-radius:7px;padding:7px 16px;font-size:10pt}}"
                               f"QPushButton:hover{{border:1px solid {DIM}}}"
                               f"QPushButton#save{{background:{ACCENT};color:{FIELD};border:none;font-weight:600}}")
            outer.addWidget(card)
            lay = QVBoxLayout(card)
            lay.setContentsMargins(20, 18, 20, 18)
            lay.setSpacing(8)
            t = QLabel("Quick actions")
            t.setStyleSheet("font-size:12pt;font-weight:600")
            lay.addWidget(t)
            h = QLabel("Up to five tasks. Type each one the way you'd say it to Jarvis.")
            h.setWordWrap(True)
            h.setStyleSheet(f"color:{DIM};font-size:9pt;margin-bottom:6px")
            lay.addWidget(h)
            cur = load()["slots"]
            used = {c["command"].lower() for c in cur}
            hints = [h for h in ["night mode", "open Spotify", "clip that", "pause the music", "what's the weather",
                                 "skip this song", "movie mode", "lock my PC"] if h.lower() not in used]
            self.fields = []
            for i in range(MAX):
                row = QHBoxLayout()
                n = QLabel(str(i + 1))
                n.setFixedWidth(14)
                n.setStyleSheet(f"color:{FAINT};font-size:9pt")
                e = QLineEdit(cur[i]["command"] if i < len(cur) else "")
                e.setPlaceholderText(("e.g. " + hints[i]) if i < len(hints) else "")
                row.addWidget(n)
                row.addWidget(e)
                lay.addLayout(row)
                self.fields.append(e)
            btns = QHBoxLayout()
            btns.setContentsMargins(0, 8, 0, 0)
            btns.addStretch()
            cancel = QPushButton("Cancel")
            cancel.clicked.connect(self.close)
            ok = QPushButton("Save")
            ok.setObjectName("save")
            ok.clicked.connect(self._save)
            btns.addWidget(cancel)
            btns.addWidget(ok)
            lay.addLayout(btns)
            self._drag = None
            g = QApplication.primaryScreen().availableGeometry()
            self.adjustSize()
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + (g.height() - self.height()) // 2)

        def _save(self):
            set_slots([e.text() for e in self.fields])
            if self.saved:
                try:
                    self.saved()
                except Exception:
                    pass
            self.close()

        def keyPressEvent(self, e):
            if e.key() == Qt.Key.Key_Escape:
                self.close()
            elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._save()
            else:
                super().keyPressEvent(e)

        def mousePressEvent(self, e):
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

        def mouseMoveEvent(self, e):
            if self._drag is not None and e.buttons() & Qt.MouseButton.LeftButton:
                self.move(e.globalPosition().toPoint() - self._drag)

        def mouseReleaseEvent(self, e):
            self._drag = None
