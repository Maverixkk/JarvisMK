"""TRAIN VOICE screen — read lines out loud so his speech-to-text learns YOUR voice (see voice_train.py).

  Record → read the line → words light up as he hears them → Redo / Next.
  Next saves it (and gives a small instant boost). After enough lines: "Learn my voice" (a few minutes on the
  graphics card), then he tests it and only keeps it if he hears you better.
Keys: Space = Record / Next · R = Redo.
While this screen is open he doesn't react to the mic (so reading "Jarvis, lock the PC" doesn't lock it).
"""
from __future__ import annotations

import html

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout,
                             QWidget)

import voice_train

# (Nov 3 redesign: the window's palette — one accent for the live thing, red only for problems)
BG, PANEL, PANEL2, BORDER = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
TEXT, DIM, FAINT, CYAN, MINT, AMBER, RED = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6", "#e9e7e2", "#e0675c", "#e0675c"
try:                                             # b372: in the Classic window (Window style): its navy and cyan
    import theme as _theme
    if not _theme.is_new():
        _C = _theme.CLASSIC
        BG, PANEL, PANEL2, BORDER = _C["bg"], _C["surf"], _C["surf2"], _C["line"]
        TEXT, DIM, FAINT, CYAN, MINT, RED = _C["text"], _C["dim"], _C["faint"], _C["acc"], _C["mint"], _C["red"]
except Exception:
    pass


def _btn(text, primary=False, small=False):
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFixedHeight(30 if small else 40)
    col = BG if primary else DIM
    bg = CYAN if primary else "transparent"
    b.setStyleSheet(
        f"QPushButton {{ background: {bg}; color: {col}; border: 1px solid {CYAN if primary else BORDER}; "
        f"border-radius: 8px; padding: 0 {12 if small else 20}px; font: {'9' if small else '10'}pt 'Segoe UI'; "
        f"{'font-weight: 600;' if primary else ''} }}"
        f"QPushButton:hover {{ {'border-color: ' + FAINT + '; color: ' + TEXT + ';' if not primary else ''} }}"
        f"QPushButton:disabled {{ color: {FAINT}; border-color: {BORDER}; background: transparent; }}")
    return b


def _bar():
    p = QProgressBar()
    p.setTextVisible(False)
    p.setFixedHeight(3)
    p.setStyleSheet(f"QProgressBar {{ background: {BORDER}; border: none; border-radius: 1px; }}"
                    f"QProgressBar::chunk {{ background: {DIM}; border-radius: 1px; }}")
    return p


def _lbl(text="", color=TEXT, size=10, bold=False):
    l = QLabel(text)
    l.setWordWrap(True)
    l.setStyleSheet(f"color: {color}; font: {'bold ' if bold else ''}{size}pt 'Segoe UI'; background: transparent;")
    return l


class TrainVoicePage(QWidget):
    back = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.rec = None
        self.line = None
        self._last_learned = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 18, 26, 14)
        v.setSpacing(14)

        # top: title + how far along
        top = QHBoxLayout()
        title = _lbl("Train voice", TEXT, 12, True)
        top.addWidget(title)
        top.addStretch()
        self.count = _lbl("", DIM, 9)
        self.count.setWordWrap(False)
        top.addWidget(self.count)
        v.addLayout(top)
        self.count_bar = _bar()
        v.addWidget(self.count_bar)

        # the card with the line to read
        card = QFrame()
        card.setObjectName("tvcard")
        card.setStyleSheet("QFrame#tvcard { background: transparent; border: none; }")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(0, 18, 0, 10)
        cl.setSpacing(14)
        self.hint = _lbl("Read this out loud", FAINT, 9)
        cl.addWidget(self.hint)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setMinimumHeight(90)
        self.text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.text.setStyleSheet("background: transparent;")
        cl.addWidget(self.text)
        self.status = _lbl("", DIM, 9)
        cl.addWidget(self.status)
        self.heard = _lbl("", FAINT, 8)
        cl.addWidget(self.heard)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.b_record = _btn("Record", primary=True)
        self.b_record.clicked.connect(self._record)
        self.b_stop = _btn("Stop")
        self.b_stop.clicked.connect(self._stop)
        self.b_redo = _btn("Redo")
        self.b_redo.clicked.connect(self._redo)
        self.b_next = _btn("Next", primary=True)
        self.b_next.clicked.connect(self._next)
        self.b_skip = _btn("Skip", small=True)
        self.b_skip.clicked.connect(self._skip)
        for b in (self.b_record, self.b_stop, self.b_redo, self.b_next):
            row.addWidget(b)
        row.addStretch()
        row.addWidget(self.b_skip)
        cl.addLayout(row)
        v.addWidget(card)

        # learning
        lcard = QFrame()
        lcard.setObjectName("tvlearn")
        lcard.setStyleSheet(f"QFrame#tvlearn {{ background: transparent; border: none; border-top: 1px solid {BORDER}; }}")
        ll = QVBoxLayout(lcard)
        ll.setContentsMargins(0, 16, 0, 0)
        ll.setSpacing(10)
        lrow = QHBoxLayout()
        self.learn_title = _lbl("Your voice model", TEXT, 10, True)
        lrow.addWidget(self.learn_title)
        lrow.addStretch()
        self.b_learn = _btn("Learn my voice", primary=True)
        self.b_learn.clicked.connect(self._learn)
        self.b_learn_stop = _btn("Stop")
        self.b_learn_stop.clicked.connect(voice_train.stop_learn)
        self.b_undo = _btn("Use normal model", small=True)
        self.b_undo.clicked.connect(self._undo)
        lrow.addWidget(self.b_undo)
        lrow.addWidget(self.b_learn_stop)
        lrow.addWidget(self.b_learn)
        ll.addLayout(lrow)
        self.learn_msg = _lbl("", DIM, 9)
        ll.addWidget(self.learn_msg)
        self.learn_bar = _bar()
        ll.addWidget(self.learn_bar)
        v.addWidget(lcard)
        v.addStretch()
        foot = _lbl("Space  record / next      R  redo      Mic is off here", FAINT, 8)
        v.addWidget(foot)

        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._tick)
        self._load_line()

    # ── screen open / closed ─────────────────────────────────────────────────────────────────────────────
    def showEvent(self, e):
        super().showEvent(e)
        voice_train.set_open(True)
        self._tmr.start(60)
        self.setFocus()
        self._refresh()

    def hideEvent(self, e):
        super().hideEvent(e)
        if self.rec:
            self.rec.cancel()
            self.rec = None
        voice_train.set_open(False)
        self._tmr.start(500)              # (keeps the learning progress fresh if it's still running)

    # ── the line ─────────────────────────────────────────────────────────────────────────────────────────
    def _load_line(self):
        self.line = voice_train.next_line()
        self.rec = None
        self._show_words([False] * len(voice_train.words(self.line["text"])) if self.line else [])
        self.heard.setText("")
        self.status.setText("Space to record" if self.line else "")
        self._refresh()

    def _show_words(self, lit):
        if not self.line:
            self.text.setText(f"<span style='color:{DIM}; font: 16pt Segoe UI'>That's every line for now — "
                              f"thanks! Press Learn my voice.</span>")
            return
        # colour each spoken word: lit (he heard it) = cyan, not yet = dim. Punctuation stays with its word.
        import re
        parts = re.findall(r"\S+", self.line["text"])
        out, k = [], 0
        for p in parts:
            n = len(voice_train.words(p))
            on = n > 0 and all(lit[k:k + n]) if k + n <= len(lit) else False
            k += n
            out.append(f"<span style='color:{CYAN if on else TEXT if not any(lit) else DIM}'>{html.escape(p)}</span>")
        self.text.setText(f"<div style='font: 22pt Segoe UI; line-height: 140%'>{' '.join(out)}</div>")

    def _buttons(self, phase):
        rec = phase == "recording"
        self.b_record.setVisible(phase in ("idle", "nothing") and bool(self.line))
        self.b_stop.setVisible(rec)
        self.b_redo.setVisible(phase in ("done", "redo"))
        self.b_next.setVisible(phase == "done")
        self.b_skip.setVisible(phase in ("idle", "nothing", "redo") and bool(self.line))

    # ── actions ──────────────────────────────────────────────────────────────────────────────────────────
    def _record(self):
        if not self.line:
            return
        self.rec = voice_train.Recorder(self.line)
        self.rec.start()
        self.status.setText("Listening…")
        self.heard.setText("")

    def _stop(self):
        if self.rec and self.rec.state["phase"] == "recording":
            import threading
            self.rec._stop.set()
            self.rec.state["phase"] = "checking"
            threading.Thread(target=self.rec._finish, args=(True,), daemon=True).start()

    def _redo(self):
        if self.rec:
            self.rec.cancel()
        self.rec = None
        self._show_words([False] * len(voice_train.words(self.line["text"])))
        self._record()

    def _next(self):
        if not (self.rec and self.rec.state["phase"] == "done"):
            return
        learned = voice_train.save(self.rec)
        self._last_learned = f"Instant boost: {learned}." if learned else ""
        self._load_line()

    def _skip(self):
        if self.rec:
            self.rec.cancel()
        s = voice_train.script()
        for ln in s:                                       # move this line to the end of the script
            if ln["id"] == self.line["id"]:
                s.remove(ln)
                s.append(ln)
                break
        import json
        voice_train.SCRIPT_FILE.write_text(json.dumps(s, indent=1, ensure_ascii=False), encoding="utf-8")
        self._load_line()

    def _learn(self):
        voice_train.start_learn()
        self._refresh()

    def _undo(self):
        self.learn_msg.setText(voice_train.undo_personal())
        self._refresh()

    def keyPressEvent(self, e):
        k = e.key()
        phase = self.rec.state["phase"] if self.rec else "idle"
        if k == Qt.Key.Key_Space:
            if phase == "done":
                self._next()
            elif phase in ("idle", "nothing"):
                self._record()
            elif phase == "recording":
                self._stop()
        elif k == Qt.Key.Key_R and phase in ("done", "redo"):
            self._redo()
        else:
            super().keyPressEvent(e)

    # ── live updates ─────────────────────────────────────────────────────────────────────────────────────
    def _tick(self):
        if self.isVisible() and self.rec:
            st = self.rec.state
            self._show_words(st["lit"])
            if st.get("heard"):
                self.heard.setText(f"He heard: “{st['heard']}”")
            msgs = {"recording": "Listening… read the line.", "checking": "Checking…",
                    "done": st.get("msg") or "Got it. Next, or Redo if you stumbled.",
                    "redo": st.get("msg") or "Read it again?", "nothing": st.get("msg"), "error": st.get("msg")}
            self.status.setText(msgs.get(st["phase"], ""))
            if st["phase"] in ("nothing", "error"):
                self.rec = None
            self._buttons(st["phase"])
        elif self.isVisible():
            self._buttons("idle")
            if self._last_learned:
                self.heard.setText(self._last_learned)
        self._refresh_learn()

    def _refresh(self):
        done, need = voice_train.progress()
        goal = need if done < need else voice_train.GOOD_LINES if done < voice_train.GOOD_LINES else done
        self.count.setText(f"{done} of {goal} lines")
        self.count_bar.setMaximum(max(1, goal))
        self.count_bar.setValue(min(done, goal))
        self._buttons(self.rec.state["phase"] if self.rec else "idle")
        self._refresh_learn()

    def _refresh_learn(self):
        s = voice_train.learn_state()
        done, need = voice_train.progress()
        busy = s["phase"] in ("setup", "training", "testing")
        self.b_learn.setVisible(not busy)
        self.b_learn.setEnabled(done >= need)
        self.b_learn_stop.setVisible(busy)
        self.b_undo.setVisible(not busy and bool(voice_train._personal()))
        self.learn_bar.setVisible(busy)
        self.learn_bar.setMaximum(100)
        self.learn_bar.setValue(s["pct"])
        if busy or s["phase"] in ("done", "kept", "failed"):
            col = {"done": MINT, "failed": AMBER}.get(s["phase"], DIM)
            self.learn_msg.setStyleSheet(f"color: {col}; font: 9pt 'Segoe UI'; background: transparent;")
            self.learn_msg.setText(s["msg"])
        elif not self.learn_msg.text():
            p = voice_train._personal()
            self.learn_msg.setStyleSheet(f"color: {DIM}; font: 9pt 'Segoe UI'; background: transparent;")
            if p:
                self.learn_msg.setText(f"In use since {p.get('at', '?')} · {p.get('lines_trained', '?')} lines")
            elif done < need:
                self.learn_msg.setText(f"Unlocks at {need} lines · first time downloads 2.5 GB")
            else:
                self.learn_msg.setText("Ready to learn")
