"""The VOICEVOX setup card (Nov 22). His words, after the first version opened VOICEVOX's own console downloader and
it showed the terms as boxes: "this should have a ui not code never show code", and "like idk what im even supposed
to do".

A card over the window, like What's New (Calm Graphite):
  1. "Getting VOICEVOX's terms…" while Jarvis asks GitHub what to download.
  2. The terms: a short English summary (labelled as a summary), then the full terms in Japanese, readable.
     Decline / Accept and download. He accepts them himself: Jarvis never does.
  3. A progress bar while it downloads (it keeps going if he closes the card), Cancel.
  4. Ready (the switch turns on) or what went wrong, in plain words.
"""
from __future__ import annotations

import threading
import time

import voicevox_voice as VV

BG, SURF, SURF2, LINE = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
TEXT, DIM, FAINT, ACC, BAD = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6", "#d27a6e"
FONT = "Segoe UI"
JP_FONTS = ["Yu Gothic UI", "Meiryo UI", "Meiryo", "MS Gothic"]

SUMMARY = [
    "Free to use, for yourself or for work.",
    "Speech made with a voice follows that voice's own rules. Most only ask for a credit like "
    "“VOICEVOX:四国めたん”, which Settings already shows. A few voices are "
    "non-commercial only, or ask companies to check with them first.",
    "Not allowed: taking it apart (reverse engineering), using it to harm its makers or anyone else, or anything "
    "indecent.",
    "No guarantees: its makers aren't responsible for problems it causes.",
]

_open = [None]


def _gb(n: int) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{max(1, round(n / 1e6))} MB"


def open_card(parent, on_done=None):
    """Show the card over `parent` (the main window). on_done(ok, msg) runs on the window's thread when the setup
    finishes (also if the card was closed by then)."""
    from PyQt6.QtCore import QEvent, QObject, QRectF, Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import QColor, QFont, QPainter
    from PyQt6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
                                 QTextBrowser, QVBoxLayout, QWidget)

    if _open[0] is not None:
        try:
            _open[0].raise_()
            _open[0].show()
            return _open[0]
        except Exception:
            _open[0] = None

    class Bus(QObject):
        call = pyqtSignal(object)

    class Bar(QWidget):
        """A thin progress bar that glides to each new value (no jumps)."""
        def __init__(self):
            super().__init__()
            self.setFixedHeight(8)
            self.target = 0.0
            self.shown = 0.0

        def set(self, f: float):
            self.target = max(0.0, min(1.0, f))

        def tick(self):
            d = self.target - self.shown
            if abs(d) > 0.0005:
                self.shown += d * 0.18
                self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(SURF2))
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 4, 4)
            w = self.width() * self.shown
            if w > 1:
                p.setBrush(QColor(ACC))
                p.drawRoundedRect(QRectF(0, 0, max(8.0, w), self.height()), 4, 4)
            p.end()

    def label(text, color=DIM, size=10, bold=False, wrap=True):
        l = QLabel(text)
        l.setWordWrap(wrap)
        f = QFont(FONT, size)
        if bold:
            f.setWeight(QFont.Weight.DemiBold)
        l.setFont(f)
        l.setStyleSheet(f"color: {color}; background: transparent;")
        return l

    def button(text, main=False):
        b = QPushButton(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFixedHeight(34)
        if main:
            b.setStyleSheet(f"QPushButton {{ background: {ACC}; color: {BG}; border: none; border-radius: 8px; "
                            f"padding: 0 20px; font: 600 10pt '{FONT}'; }} QPushButton:hover {{ background: #82abe0; }}"
                            f"QPushButton:disabled {{ background: {SURF2}; color: {FAINT}; }}")
        else:
            b.setStyleSheet(f"QPushButton {{ background: transparent; color: {TEXT}; border: 1px solid {LINE}; "
                            f"border-radius: 8px; padding: 0 18px; font: 10pt '{FONT}'; }} "
                            f"QPushButton:hover {{ background: {SURF2}; }}")
        return b

    class Card(QFrame):
        def __init__(self):
            super().__init__(parent)
            self.setObjectName("vvShade")
            self.setStyleSheet("#vvShade { background: rgba(0, 0, 0, 150); border-radius: 10px; }")   # (round like the window: Nov 23)
            self.bus = Bus()
            self.bus.call.connect(self._run)
            self.plan = None
            box = QFrame(self)
            box.setObjectName("vvBox")
            box.setStyleSheet(f"#vvBox {{ background: {SURF}; border: 1px solid {LINE}; border-radius: 14px; }}")
            self.box = box
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(0)
            head = QWidget()
            head.setStyleSheet("background: transparent;")
            hh = QHBoxLayout(head)
            hh.setContentsMargins(14, 12, 14, 10)
            x = QPushButton("✕")
            x.setFixedSize(30, 30)
            x.setCursor(Qt.CursorShape.PointingHandCursor)
            x.setStyleSheet(f"QPushButton {{ background: transparent; color: {DIM}; border: none; font: 13pt '{FONT}'; }}"
                            f"QPushButton:hover {{ color: {TEXT}; }}")
            x.clicked.connect(self.close_card)
            hh.addWidget(x)
            mid = QVBoxLayout()
            mid.setSpacing(0)
            t = label("Japanese voice", TEXT, 14, True, False)
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d = label("VOICEVOX", DIM, 9, False, False)
            d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            mid.addWidget(t)
            mid.addWidget(d)
            hh.addLayout(mid, 1)
            hh.addSpacing(30)
            v.addWidget(head)
            rule = QFrame()
            rule.setFixedHeight(1)
            rule.setStyleSheet(f"background: {LINE};")
            v.addWidget(rule)
            self.pages = QStackedWidget()
            self.pages.setStyleSheet("background: transparent;")
            v.addWidget(self.pages, 1)
            self._build_loading()
            self._build_terms()
            self._build_progress()
            self._build_end()
            self._t0 = time.time()
            self._closing = False
            self._anim = QTimer(self)
            self._anim.setInterval(15)
            self._anim.timeout.connect(self._step)
            self._poll = QTimer(self)
            self._poll.setInterval(16)
            self._poll.timeout.connect(self._update_progress)
            parent.installEventFilter(self)
            self.place()
            self.show()
            self.raise_()
            self.setFocus()
            self._anim.start()
            if VV.progress()["busy"]:                   # (reopened while it's downloading)
                self.pages.setCurrentIndex(2)
                self._poll.start()
            else:
                self._fetch()

        @staticmethod
        def _run(fn):
            try:
                fn()
            except RuntimeError:
                pass                                     # (the card was closed meanwhile)

        # ── pages ──
        def _page(self):
            w = QWidget()
            w.setStyleSheet("background: transparent;")
            l = QVBoxLayout(w)
            l.setContentsMargins(24, 18, 24, 18)
            l.setSpacing(10)
            self.pages.addWidget(w)
            return l

        def _foot(self, l, *buttons):
            f = QHBoxLayout()
            f.setSpacing(10)
            f.addStretch()
            for b in buttons:
                f.addWidget(b)
            l.addLayout(f)

        def _build_loading(self):
            l = self._page()
            l.addStretch()
            self.load_msg = label("Getting VOICEVOX's terms…", DIM, 10)
            self.load_msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l.addWidget(self.load_msg)
            l.addStretch()
            self.load_close = button("Close")
            self.load_close.clicked.connect(self.close_card)
            self.load_retry = button("Try again", True)
            self.load_retry.clicked.connect(self._fetch)
            self._foot(l, self.load_close, self.load_retry)
            self.load_close.hide()
            self.load_retry.hide()

        def _build_terms(self):
            l = self._page()
            l.addWidget(label("VOICEVOX asks you to accept its terms before downloading. Jarvis can't accept them "
                              "for you.", DIM, 10))
            box = QFrame()
            box.setObjectName("vvSum")
            box.setStyleSheet(f"#vvSum {{ background: {SURF2}; border-radius: 10px; }}")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 12, 16, 14)
            bl.setSpacing(6)
            bl.addWidget(label("IN SHORT", ACC, 9, True, False))
            for s in SUMMARY:
                row = QHBoxLayout()
                row.setSpacing(8)
                dot = label("•", DIM, 10, False, False)
                dot.setAlignment(Qt.AlignmentFlag.AlignTop)
                row.addWidget(dot)
                row.addWidget(label(s, TEXT, 10), 1)
                bl.addLayout(row)
            # Nov 22 ("make the summary say its not perfect so you should like read th actual terms … i dont want
            # to be responsible for anything"): the summary says plainly it can be wrong or leave things out
            bl.addWidget(label("This summary is Jarvis's own short version. It may be wrong or leave things out, so "
                               "it isn't a guide to what's allowed. Read the actual terms below before you accept: "
                               "those are what you agree to.", DIM, 9))
            l.addWidget(box)
            l.addSpacing(4)
            l.addWidget(label("THE TERMS (JAPANESE)", ACC, 9, True, False))
            self.terms_view = QTextBrowser()
            self.terms_view.setOpenExternalLinks(True)
            f = QFont(FONT, 10)
            f.setFamilies([FONT] + JP_FONTS)
            self.terms_view.setFont(f)
            self.terms_view.setStyleSheet(
                f"QTextBrowser {{ background: {BG}; color: {TEXT}; border: 1px solid {LINE}; border-radius: 10px; "
                f"padding: 8px 10px; selection-background-color: {ACC}; }}"
                f"QScrollBar:vertical {{ width: 6px; background: transparent; }} QScrollBar::handle:vertical "
                f"{{ background: {LINE}; border-radius: 3px; min-height: 30px; }} QScrollBar::add-line, "
                f"QScrollBar::sub-line {{ height: 0; }}")
            l.addWidget(self.terms_view, 1)
            self.size_msg = label("", FAINT, 9)
            l.addWidget(self.size_msg)
            dec = button("Decline")
            dec.clicked.connect(self.close_card)
            self.accept_b = button("Accept and download", True)
            self.accept_b.clicked.connect(self._accept)
            self._foot(l, dec, self.accept_b)

        def _build_progress(self):
            l = self._page()
            l.addStretch()
            self.p_step = label("Starting…", TEXT, 11, True)
            l.addWidget(self.p_step)
            l.addSpacing(4)
            self.bar = Bar()
            l.addWidget(self.bar)
            self.p_size = label("", DIM, 9, False, False)
            l.addWidget(self.p_size)
            l.addSpacing(10)
            l.addWidget(label("You can close this; the download keeps going. The switch turns on when it's ready.",
                              FAINT, 9))
            l.addStretch()
            self.cancel_b = button("Cancel")
            self.cancel_b.clicked.connect(self._cancel)
            self._foot(l, self.cancel_b)

        def _build_end(self):
            l = self._page()
            l.addStretch()
            self.end_title = label("", TEXT, 12, True)
            self.end_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l.addWidget(self.end_title)
            self.end_msg = label("", DIM, 10)
            self.end_msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l.addWidget(self.end_msg)
            l.addStretch()
            c = button("Close", True)
            c.clicked.connect(self.close_card)
            self._foot(l, c)

        # ── steps ──
        def _fetch(self):
            self.pages.setCurrentIndex(0)
            self.load_msg.setText("Getting VOICEVOX's terms…")
            self.load_msg.setStyleSheet(f"color: {DIM}; background: transparent;")
            self.load_close.hide()
            self.load_retry.hide()

            def work():
                try:
                    plan = VV.get_plan()
                    self._safe(lambda: self._show_terms(plan))
                except Exception as e:
                    err = str(e) or type(e).__name__
                    self._safe(lambda: self._fetch_failed(err))
            threading.Thread(target=work, daemon=True, name="voicevox-terms").start()

        def _safe(self, fn):
            try:
                self.bus.call.emit(fn)
            except RuntimeError:
                pass

        def _fetch_failed(self, err):
            self.load_msg.setText(f"Couldn't reach VOICEVOX's download page: {_plain(err).rstrip('.')}.")
            self.load_msg.setStyleSheet(f"color: {BAD}; background: transparent;")
            self.load_close.show()
            self.load_retry.show()

        def _show_terms(self, plan):
            self.plan = plan
            parts = []
            for title, text in plan["terms"]:
                parts.append(text.strip())
            self.terms_view.setMarkdown("\n\n---\n\n".join(parts))
            if plan["total"]:
                self.size_msg.setText(f"Download: about {_gb(plan['total'])}.")
            else:
                self.size_msg.setText("Everything is already downloaded; accepting just finishes the setup.")
            self.pages.setCurrentIndex(1)
            self.terms_view.verticalScrollBar().setValue(0)

        def _accept(self):
            if not self.plan:
                return

            def finished(ok, msg):
                self._safe(lambda: self._finished(ok, msg))
                if on_done:
                    try:
                        on_done(ok, msg)
                    except Exception:
                        pass
            if VV.install(self.plan, finished):
                self.pages.setCurrentIndex(2)
                self._poll.start()

        def _cancel(self):
            VV.cancel()
            self.cancel_b.setEnabled(False)
            self.cancel_b.setText("Stopping…")

        def _update_progress(self):
            p = VV.progress()
            if p["busy"]:
                self.p_step.setText(p["step"])
                if p["total"]:
                    self.bar.set(p["got"] / p["total"])
                    self.p_size.setText(f"{_gb(p['got'])} of {_gb(p['total'])}")
            self.bar.tick()

        def _finished(self, ok, msg):
            self._poll.stop()
            self.bar.set(1.0 if ok else self.bar.target)
            if ok:
                self.end_title.setText("VOICEVOX is ready")
                self.end_msg.setText("The Japanese voice switch is on. VOICEVOX:四国めたん")
                self.end_title.setStyleSheet(f"color: {TEXT}; background: transparent;")
            else:
                stopped = msg.startswith("Stopped")
                self.end_title.setText("Download stopped" if stopped else "VOICEVOX couldn't be set up")
                self.end_msg.setText(_plain(msg))
                self.end_title.setStyleSheet(f"color: {TEXT if stopped else BAD}; background: transparent;")
            self.pages.setCurrentIndex(3)

        # ── showing and closing ──
        def place(self):
            self.setGeometry(parent.rect())
            pw, ph = parent.width(), parent.height()
            bw = min(580, pw - 40)
            bh = min(int(ph * 0.9), 700)
            k = self._ease()
            self.box.setGeometry((pw - bw) // 2, (ph - bh) // 2 + int(24 * (1 - k)), bw, bh)

        def eventFilter(self, obj, e):
            if obj is parent and e.type() == QEvent.Type.Resize:
                self.place()
            return False

        def _ease(self):
            x = max(0.0, min(1.0, (time.time() - self._t0) / 0.32))
            x = 1 - (1 - x) ** 3
            return 1 - x if self._closing else x

        def _step(self):
            k = self._ease()
            eff = self.graphicsEffect()
            if eff is None:
                eff = QGraphicsOpacityEffect(self)
                self.setGraphicsEffect(eff)
            eff.setOpacity(k)
            self.place()
            if time.time() - self._t0 >= 0.32:
                self._anim.stop()
                if self._closing:
                    self._poll.stop()
                    parent.removeEventFilter(self)
                    _open[0] = None
                    self.hide()
                    self.deleteLater()
                else:
                    self.setGraphicsEffect(None)

        def close_card(self):
            if self._closing:
                return
            self._closing = True
            self._t0 = time.time()
            self._anim.start()

        def keyPressEvent(self, e):
            if e.key() == Qt.Key.Key_Escape:
                self.close_card()
            else:
                super().keyPressEvent(e)

        def mousePressEvent(self, e):
            if not self.box.geometry().contains(e.position().toPoint()):
                self.close_card()
            else:
                super().mousePressEvent(e)

    _open[0] = Card()
    return _open[0]


def _plain(msg: str) -> str:
    """Error text for him: no Python class names or traceback words."""
    m = (msg or "").strip()
    low = m.lower()
    if "connectionerror" in low or "max retries" in low or "name resolution" in low or "getaddrinfo" in low:
        return "no internet connection"
    if "timed out" in low or "timeout" in low:
        return "it took too long to answer"
    if "404" in low:
        return "the file isn't there any more"
    m = m.removeprefix("VOICEVOX setup stopped: ")
    return m.rstrip(".") + "." if m and not m.endswith((".", "!", "?")) else m
