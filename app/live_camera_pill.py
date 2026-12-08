"""The small panel in the corner of the main screen while LIVE CAMERA MODE is on (Dec 4, b337): the live picture,
a red dot, how long it's been on, Hold and Stop. It shows the whole time the camera is on and never takes the
keyboard from what you're doing."""
from __future__ import annotations

import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

SURF, LINE, SHADE = "#1f1f1d", "#2e2e2b", "#262624"
TEXT, DIM, FAINT, RED = "#e9e7e2", "#a3a098", "#6f6d67", "#e24b4a"
FONT = "Segoe UI"
W, H = 240, 135


class _Dot(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(10, 10)
        self.live = True

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(RED if self.live else FAINT))
        p.drawEllipse(QPointF(5, 5), 4, 4)
        p.end()


class CameraPill(QWidget):
    hold = pyqtSignal()
    back = pyqtSignal()
    stop = pyqtSignal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Live camera")
        v = QVBoxLayout(self)
        v.setContentsMargins(1, 1, 1, 8)
        v.setSpacing(8)
        self.view = QLabel()
        self.view.setFixedSize(W, H)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setStyleSheet(f"background: {SHADE}; color: {FAINT}; font: 8.5pt '{FONT}'; "
                                f"border-top-left-radius: 11px; border-top-right-radius: 11px;")
        self.view.setText("Starting the camera")
        v.addWidget(self.view)
        h = QHBoxLayout()
        h.setContentsMargins(12, 0, 8, 0)
        h.setSpacing(8)
        self.dot = _Dot()
        self.state = QLabel("Watching")
        self.state.setStyleSheet(f"color: {TEXT}; font: 9pt '{FONT}'; background: transparent;")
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
        h.addWidget(self.state, 1)
        h.addWidget(self.pause_btn)
        h.addWidget(self.stop_btn)
        v.addLayout(h)
        self._paused = False
        self._since = time.time()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.setFixedWidth(W + 2)

    def set_paused(self, paused: bool):
        self._paused = paused
        self.pause_btn.setText("Back" if paused else "Hold")
        self.dot.live = not paused
        self.dot.update()
        self._tick()

    def _tick(self):
        try:
            import live_camera
            pic = live_camera.preview()
        except Exception:
            pic = None
        if pic:
            w, h, rgb = pic
            img = QImage(rgb, w, h, w * 3, QImage.Format.Format_RGB888).copy()
            self.view.setPixmap(QPixmap.fromImage(img).scaled(W, H, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                              Qt.TransformationMode.SmoothTransformation))
        s = int(time.time() - self._since)
        self.state.setText(("On hold" if self._paused else "Watching") + f" · {s // 60:02d}:{s % 60:02d}")

    def show_on(self, screen_rect=None):
        """Bottom right of the main screen, out of the way."""
        self._since = time.time()
        self.view.clear()
        self.view.setText("Starting the camera")
        self.adjustSize()
        try:
            g = screen_rect or QGuiApplication.primaryScreen().availableGeometry()
            self.move(g.x() + g.width() - self.width() - 16, g.y() + g.height() - self.height() - 16)
        except Exception:
            pass
        self._timer.start(200)
        self.show()

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor(SURF))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.end()
