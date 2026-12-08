"""The small bar at the top of the main screen while CO-WORK MODE is on (Nov 16): you can always see that he's
listening without "Jarvis", put him on hold, or stop it. It never takes the keyboard from what you're doing."""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

BG, SURF, LINE = "#161615", "#1f1f1d", "#2e2e2b"
TEXT, DIM, FAINT, ACC = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6"
FONT = "Segoe UI"


class _Dot(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(10, 10)
        self.live = True

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACC if self.live else FAINT))
        p.drawEllipse(QPointF(5, 5), 4, 4)
        p.end()


class CoworkPill(QWidget):
    hold = pyqtSignal()
    back = pyqtSignal()
    stop = pyqtSignal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Co-work mode")
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 6, 6, 6)
        h.setSpacing(8)
        self.dot = _Dot()
        title = QLabel("Co-work")
        title.setStyleSheet(f"color: {TEXT}; font: 600 9pt '{FONT}'; background: transparent;")
        self.state = QLabel("listening")
        self.state.setStyleSheet(f"color: {DIM}; font: 9pt '{FONT}'; background: transparent;")
        btn = (f"QPushButton {{ background: transparent; color: {DIM}; border: 1px solid {LINE}; border-radius: 9px; "
               f"padding: 0 10px; font: 8.5pt '{FONT}'; }}"
               f"QPushButton:hover {{ color: {TEXT}; border-color: #3a3a36; }}")
        self.pause_btn = QPushButton("Hold")
        self.stop_btn = QPushButton("Stop")
        for b in (self.pause_btn, self.stop_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(22)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setStyleSheet(btn)
        self.pause_btn.clicked.connect(lambda: self.back.emit() if self._paused else self.hold.emit())
        self.stop_btn.clicked.connect(self.stop.emit)
        h.addWidget(self.dot)
        h.addWidget(title)
        h.addWidget(self.state)
        h.addSpacing(4)
        h.addWidget(self.pause_btn)
        h.addWidget(self.stop_btn)
        self._paused = False
        self.setFixedHeight(34)

    def set_paused(self, paused: bool):
        self._paused = paused
        self.state.setText("on hold" if paused else "listening")
        self.pause_btn.setText("Back" if paused else "Hold")
        self.dot.live = not paused
        self.dot.update()
        self.adjustSize()

    def show_on(self, screen_rect=None):
        """Top middle of the main screen (where you work), just below the edge."""
        self.adjustSize()
        try:
            g = screen_rect or QGuiApplication.primaryScreen().availableGeometry()
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 10)
        except Exception:
            pass
        self.show()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor(SURF))
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.end()
