"""YOUR JARVIS panel — what Jarvis has worked out about how you use your PC, and which features that turns on.

One row per profile (Roblox developer, Gamer, Student…): on or off, WHY (the real signals he found), what it
unlocks, and Auto / On / Off. "Check again" re-runs the detection now. Opened from the Memory screen
("Your Jarvis") or the tray menu.
"""
from __future__ import annotations

import threading

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

import profiles

BG, PANEL, PANEL2, BORDER = "#070b10", "#0d131a", "#111a23", "#1b2633"
TEXT, DIM, FAINT, CYAN, MINT = "#e6edf3", "#8b98a5", "#56616d", "#4fd1ff", "#3dffb0"
NEW_LOOK = False
try:                                                    # (Nov 15: follows tray -> Window style)
    import theme as _theme
    if _theme.is_new():
        NEW_LOOK = True
        BG, PANEL, PANEL2, BORDER = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
        TEXT, DIM, FAINT, CYAN, MINT = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6", "#6a98d6"
except Exception:
    pass


def _lbl(text="", color=TEXT, size=9, bold=False, wrap=True):
    l = QLabel(text)
    l.setWordWrap(wrap)
    l.setStyleSheet(f"color: {color}; font: {'bold ' if bold else ''}{size}pt 'Segoe UI'; background: transparent;")
    return l


class _Row(QFrame):
    def __init__(self, row: dict, on_pick, on_username=None):
        super().__init__()
        self.setObjectName("prow")
        self.setStyleSheet(f"QFrame#prow {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 11, 16, 11)
        v.setSpacing(4)
        top = QHBoxLayout()
        top.addWidget(_lbl(row["label"], TEXT, 10, True, wrap=False))
        if row["override"] is None and row.get("connected") is not None:
            state = "On — connected" if row["connected"] else "Off — not connected"
        elif row["override"] is None:
            state = ("On" if row["on"] else "Off") + (" — detected" if row["detected"] else
                                                      " — not detected" if row["detected"] is False else " — not checked yet")
        else:
            state = ("On" if row["on"] else "Off") + " — you set this"
        st = _lbl(state, MINT if row["on"] else FAINT, 8, wrap=False)
        top.addWidget(st)
        top.addStretch()
        seg = QFrame()
        seg.setObjectName("pseg")
        seg.setStyleSheet(f"QFrame#pseg {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 9px; }}")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(2)
        cur = "auto" if row["override"] is None else ("on" if row["override"] else "off")
        for key, text in (("auto", "Auto"), ("on", "On"), ("off", "Off")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setChecked(key == cur)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(22)
            b.setStyleSheet(f"QPushButton {{ background: transparent; color: {DIM}; border: none; border-radius: 7px; "
                            f"padding: 0 10px; font: 8pt 'Segoe UI'; }} QPushButton:hover {{ color: {TEXT}; }}"
                            f"QPushButton:checked {{ background: {PANEL2}; color: {CYAN}; }}")
            b.clicked.connect(lambda _=False, k=key, n=row["name"]: on_pick(n, k))
            sl.addWidget(b)
        top.addWidget(seg)
        v.addLayout(top)
        v.addWidget(_lbl("Unlocks: " + row["unlocks"], DIM, 8))
        why = "; ".join(row["reasons"]) if row["reasons"] else ("nothing found yet" if row["detected"] is not None else "")
        if why:
            v.addWidget(_lbl(f"Why: {why}  ({row['score']}/{row['need']} points)", FAINT, 8))
        if on_username is not None:
            h = QHBoxLayout()
            h.addWidget(_lbl("Roblox username (optional — lets him see when you last updated your games):", FAINT, 8))
            self.user = QLineEdit(profiles.setting("roblox_username", "") or "")
            self.user.setPlaceholderText("username")
            self.user.setFixedWidth(160)
            self.user.setStyleSheet(f"QLineEdit {{ background: {BG}; color: {TEXT}; border: 1px solid {BORDER}; "
                                    f"border-radius: 7px; padding: 2px 8px; font: 8pt 'Segoe UI'; }}")
            self.user.returnPressed.connect(lambda: on_username(self.user.text().strip()))
            save = QPushButton("Save")
            save.setCursor(Qt.CursorShape.PointingHandCursor)
            save.setStyleSheet(f"QPushButton {{ background: {PANEL2}; color: {CYAN}; border: 1px solid {BORDER}; "
                               f"border-radius: 7px; padding: 2px 10px; font: 8pt 'Segoe UI'; }}")
            save.clicked.connect(lambda: on_username(self.user.text().strip()))
            h.addWidget(self.user)
            h.addWidget(save)
            h.addStretch()
            v.addLayout(h)


class ProfilesPanel(QWidget):
    _refresh_sig = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Your Jarvis")
        self.setStyleSheet(f"background: {BG};")
        self.resize(720, 760)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(10)
        top = QHBoxLayout()
        title = _lbl("Your Jarvis" if NEW_LOOK else "YOUR JARVIS", TEXT, 13, True, wrap=False)
        if not NEW_LOOK:
            title.setStyleSheet(title.styleSheet() + "letter-spacing: 4px;")
        top.addWidget(title)
        top.addStretch()
        self.status = _lbl("", FAINT, 8, wrap=False)
        top.addWidget(self.status)
        self.again = QPushButton("Check again")
        self.again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.again.setStyleSheet(f"QPushButton {{ background: {PANEL}; color: {CYAN}; border: 1px solid {BORDER}; "
                                 f"border-radius: 9px; padding: 5px 12px; font: 9pt 'Segoe UI'; }}"
                                 f"QPushButton:hover {{ border-color: {CYAN}; }}")
        self.again.clicked.connect(self._check)
        top.addWidget(self.again)
        v.addLayout(top)
        v.addWidget(_lbl("Jarvis looks at what's installed, what you actually use and for how long, and the sites you "
                         "visit — all on this PC — and only switches on the features that fit you. Auto = his call; "
                         "On / Off = yours.", DIM, 9))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(f"QScrollArea {{ border: none; background: transparent; }}"
                                  f"QScrollBar:vertical {{ background: transparent; width: 8px; }}"
                                  f"QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; }}"
                                  f"QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}")
        v.addWidget(self.scroll, stretch=1)
        try:                                             # Nov 16: springy scrolling, stretchy ends, springs open
            import motion
            motion.elastic(self.scroll)
            motion.spring_in(self)
        except Exception as e:
            print(f"[Your Jarvis] motion: {e}")
        self._refresh_sig.connect(self._after_check)
        self._build()

    def _build(self):
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(8)
        rows = profiles.summary()
        rows.sort(key=lambda r: (not r["on"], r["label"]))
        for r in rows:
            lay.addWidget(_Row(r, self._pick, self._username if r["name"] == "roblox_dev" else None))
        lay.addStretch()
        self.scroll.setWidget(holder)
        on = sum(1 for r in rows if r["on"])
        self.status.setText(f"{on} of {len(rows)} on")

    def _pick(self, name: str, key: str):
        profiles.set_override(name, None if key == "auto" else key == "on")
        self._build()

    def _username(self, name: str):
        profiles.set_setting("roblox_username", name)
        self._check()

    def _check(self):
        self.again.setEnabled(False)
        self.again.setText("Checking…")

        def run():
            try:
                profiles.detect()
            finally:
                self._refresh_sig.emit()                 # (back on the window's thread)
        threading.Thread(target=run, daemon=True).start()

    def _after_check(self):
        self._build()
        self.again.setEnabled(True)
        self.again.setText("Check again")


_win = [None]


def open_panel():
    """Show the panel (one window, reused)."""
    if _win[0] is None:
        _win[0] = ProfilesPanel()
    else:
        _win[0]._build()
    _win[0].show()
    _win[0].raise_()
    _win[0].activateWindow()
    return _win[0]
