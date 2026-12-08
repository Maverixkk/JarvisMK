"""FRAMELESS SMALL WINDOWS (Nov 15): in the new look, Settings and Connect accounts drop the Windows title bar (the
icon, "Jarvis — …", minimise / maximise / close) and get the same quiet header as the main window: the title on the
left, an optional ✕ on the right, a thin line under it. Drag the header to move the window.

    outer = framed.wrap(window, "Settings", colors, closable=True)   # -> the layout to build the window into
"""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QGuiApplication
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class _Header(QWidget):
    def __init__(self, win):
        super().__init__()
        self._win, self._drag = win, None
        self.setFixedHeight(46)
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self._win.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self._win.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None


def wrap(win: QWidget, title: str, c: dict, closable: bool = True) -> QVBoxLayout:
    """Make win frameless with a header like the main window's. c: colours with bg, line, text, faint, surf."""
    # Nov 15: no see-through window any more — a see-through (layered) window repaints ALL of itself on every small
    # change, which flickered the whole Settings window when a switch was flipped. Solid window; Windows 11 rounds
    # the corners and draws the thin border itself.
    win.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
    win.setObjectName("framedwin")
    win.setStyleSheet((win.styleSheet() or "") + f" QWidget#framedwin {{ background: {c['bg']}; }}")
    _round_corners(win, c.get("line", "#2e2e2b"))
    root = QVBoxLayout(win)
    root.setContentsMargins(0, 0, 0, 0)
    shell = QFrame()
    shell.setObjectName("fshell")
    shell.setStyleSheet(f"QFrame#fshell {{ background: {c['bg']}; border: none; }}")
    root.addWidget(shell)
    v = QVBoxLayout(shell)
    v.setContentsMargins(1, 0, 1, 10)
    v.setSpacing(0)
    head = _Header(win)
    head.setStyleSheet("background: transparent; border: none;")
    h = QHBoxLayout(head)
    h.setContentsMargins(18, 0, 10, 0)
    t = QLabel(title)
    f = QFont("Segoe UI", 11)
    f.setWeight(QFont.Weight.DemiBold)
    t.setFont(f)
    t.setStyleSheet(f"color: {c['text']}; background: transparent; border: none; font: 600 11pt 'Segoe UI';")
    t.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)    # (dragging works on the title too)
    h.addWidget(t)
    h.addStretch()
    if closable:
        x = QPushButton("✕")
        x.setToolTip("Close")
        x.setFixedSize(30, 28)
        x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.clicked.connect(win.close)
        x.setStyleSheet(f"QPushButton {{ background: transparent; color: {c['faint']}; border: none; "
                        f"border-radius: 6px; font: 9pt 'Segoe UI'; }}"
                        f"QPushButton:hover {{ background: {c['surf']}; color: {c['text']}; }}")
        h.addWidget(x)
    v.addWidget(head)
    rule = QFrame()
    rule.setFixedHeight(1)
    rule.setStyleSheet(f"background: {c['line']}; border: none;")
    v.addWidget(rule)
    body = QWidget()
    body.setObjectName("fbody")
    body.setStyleSheet("QWidget#fbody { background: transparent; }")
    v.addWidget(body, 1)
    inner = QVBoxLayout(body)
    inner.setContentsMargins(0, 0, 0, 0)
    return inner


def _round_corners(win: QWidget, line: str):
    """Windows 11: round corners + a thin border in the line colour (Windows 10: square corners, no harm)."""
    try:
        import ctypes
        hwnd = int(win.winId())
        dwm = ctypes.windll.dwmapi
        pref = ctypes.c_int(2)                                       # DWMWCP_ROUND
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        r, g, b = int(line[1:3], 16), int(line[3:5], 16), int(line[5:7], 16)
        col = ctypes.c_uint(r | (g << 8) | (b << 16))                # COLORREF 0x00BBGGRR
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(col), ctypes.sizeof(col))
    except Exception:
        pass


def fit(win: QWidget, w: int, h: int):
    """Size the window, never taller than the screen, and put it in the middle."""
    try:
        g = QGuiApplication.primaryScreen().availableGeometry()
        h = min(h, int(g.height() * 0.92))
        win.resize(w, h)
        win.move(g.x() + (g.width() - w) // 2, g.y() + (g.height() - h) // 2)
    except Exception:
        win.resize(w, h)
