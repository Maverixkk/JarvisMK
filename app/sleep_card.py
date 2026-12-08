"""SLEEP MODE CARD (Nov 16, asked for: "sleep mode should be on until you turn it off not until you open him, like
you open the app and it says sleep mode or smth and theres a button to turn it off").

While he's asleep, opening him (a click on the tray icon, Show HUD) no longer wakes him: it shows this card, which
says he's in sleep mode and has the button that turns it off. "Keep sleeping" (or Esc) just puts the card away.
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

BG, SURF, LINE = "#161615", "#1f1f1d", "#2e2e2b"
TEXT, DIM, FAINT, ACC = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6"
FONT = "Segoe UI"


class SleepCard(QWidget):
    wake = pyqtSignal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                         Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Jarvis is asleep")
        self.setFixedSize(372, 164)
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(0)
        title = QLabel("Sleep mode")
        title.setStyleSheet(f"color: {TEXT}; font: 600 13pt '{FONT}'; background: transparent;")
        self.since = QLabel("")
        self.since.setStyleSheet(f"color: {FAINT}; font: 8.5pt '{FONT}'; background: transparent;")
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.since)
        v.addLayout(top)
        v.addSpacing(8)
        body = QLabel("Jarvis isn't listening or doing anything in the background. He stays like this until "
                      "you turn it off.")
        body.setWordWrap(True)
        body.setStyleSheet(f"color: {DIM}; font: 9.5pt '{FONT}'; background: transparent;")
        v.addWidget(body)
        v.addStretch()
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        keep = QPushButton("Keep sleeping")
        keep.setCursor(Qt.CursorShape.PointingHandCursor)
        keep.setFixedHeight(34)
        keep.setStyleSheet(f"QPushButton {{ background: transparent; color: {DIM}; border: 1px solid {LINE}; "
                           f"border-radius: 8px; padding: 0 14px; font: 9.5pt '{FONT}'; }}"
                           f"QPushButton:hover {{ color: {TEXT}; border-color: #3a3a36; }}")
        keep.clicked.connect(self.hide)
        self.off = QPushButton("Turn off sleep mode")
        self.off.setCursor(Qt.CursorShape.PointingHandCursor)
        self.off.setFixedHeight(34)
        self.off.setStyleSheet(f"QPushButton {{ background: {ACC}; color: {BG}; border: none; border-radius: 8px; "
                               f"padding: 0 16px; font: 600 9.5pt '{FONT}'; }}"
                               f"QPushButton:hover {{ background: #82abe0; }}")
        self.off.clicked.connect(self._off)
        row.addWidget(keep)
        row.addWidget(self.off)
        v.addLayout(row)
        try:
            import motion
            motion.spring_in(self)
        except Exception:
            pass

    def _off(self):
        self.hide()
        self.wake.emit()

    def show_near(self, anchor=None, since: float | None = None):
        """Show it (in the middle of where the window was, or of the screen) with how long he's been asleep."""
        if since:
            self.since.setText("since " + time.strftime("%I:%M %p", time.localtime(since)).lstrip("0"))
        else:
            self.since.setText("")
        try:
            if anchor is not None and anchor.width() > 0:
                c = anchor.center()
            else:
                c = QGuiApplication.primaryScreen().availableGeometry().center()
            self.move(c.x() - self.width() // 2, c.y() - self.height() // 2)
        except Exception:
            pass
        self.show()
        self.raise_()
        self.activateWindow()
        self.off.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.hide()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._off()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor(SURF))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        p.end()
