"""THE TOUR — a short guided look around Jarvis for someone new.

Nov 23 (owner: "make a tutorial like it guides them into clicking stuff to show them things but also have an easy
way to skip while in it or before it happens"):
  * New installs only: it asks first ("Want a quick tour?" Show me around / Skip). Existing installs (the owner,
    friends who already use him) never get it on their own; anyone can start it from Settings > "Show me around"
    or by saying "show me around".
  * Each step dims the window except one thing, says what it is, and for some steps asks them to click it (the
    click really goes through: the Memory page opens, Settings opens...). Next always works too, so nobody is
    stuck, and "Skip tour" (or Esc) ends it at any point.
  * config/tour.json remembers that it's been offered, so it's offered once.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "tour.json"
START = [None]           # the window's "start the tour" (any thread), for "show me around"


def offered() -> bool:
    return FILE.exists()


def mark(how: str):
    try:
        FILE.parent.mkdir(exist_ok=True)
        FILE.write_text(json.dumps({"tour": how, "at": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")
    except Exception as e:
        print(f"[Tour] {e}")


def init():
    """Once, as the window is made: only a brand-new install gets offered the tour by itself. A copy that has
    been used before (or the owner's) is marked as offered, so an update never springs it on anyone."""
    if offered():
        return
    try:
        import edition
        if not edition.public():
            mark("owner's copy: not offered")
            return
    except Exception:
        pass
    cfg = BASE / "config"
    if any((cfg / n).exists() for n in ("whats_new_seen.json", "conversation.json", "command_history.json")):
        mark("already in use when the tour was added: not offered")


def start_from_anywhere() -> str:
    """'show me around' / 'give me the tour'."""
    if START[0] is None:
        return "The tour needs the Jarvis window open."
    try:
        START[0]()
    except Exception as e:
        return f"Couldn't start the tour: {e}"
    return "Here's a quick look around."


# ── the overlay (Qt) ──────────────────────────────────────────────────────────────────────────────────────────
def make_overlay(parent, colors: dict, steps: list, intro: bool, on_end):
    """parent: the window's central widget. steps: dicts with
         target   () -> QWidget | [QWidget] | None   (what's lit up; None = nothing, the card in the middle)
         title, text   (text may be a function, read when the step shows)
         click    True = "click it to go on" (the click goes through to it)
         skip_if  () -> bool   (left out when it doesn't fit, e.g. Memory didn't open)
         before   () -> None   (run as the step shows, e.g. scroll Settings to Keybinds)
       on_end(finished: bool)."""
    from PyQt6.QtCore import QEvent, QObject, QRect, QRectF, Qt, QTimer
    from PyQt6.QtGui import QColor, QFont, QKeySequence, QPainter, QPainterPath, QPen, QRegion, QShortcut
    from PyQt6.QtWidgets import (QAbstractScrollArea, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                                 QWidget)
    C = colors
    font = C.get("font", "Segoe UI")

    def lab(text, color, size, weight=None):
        l = QLabel(text)
        f = QFont(font, size)
        if weight is not None:
            f.setWeight(weight)
        l.setFont(f)
        l.setWordWrap(True)
        l.setStyleSheet(f"color: {color}; background: transparent;")
        return l

    class _ClickWatch(QObject):
        def __init__(self, fn):
            super().__init__()
            self.fn = fn
            self.fired = False

        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Type.MouseButtonRelease and not self.fired:
                self.fired = True                        # (one click = one step, even if two widgets saw it)
                QTimer.singleShot(280, self.fn)          # (let the click do its thing first: a page opens)
            return False

    class Tour(QWidget):
        def __init__(self):
            super().__init__(parent)
            self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.steps = list(steps)
            self.i = -1 if intro else 0
            self.hole = None
            self.watch = None
            self.watched = []
            self.ended = False
            self.card = QFrame(self)
            self.card.setObjectName("tourcard")
            self.card.setStyleSheet(f"#tourcard {{ background: {C['surf']}; border: 1px solid {C['line']}; "
                                    f"border-radius: 10px; }}")
            v = QVBoxLayout(self.card)
            v.setContentsMargins(18, 14, 18, 14)
            v.setSpacing(6)
            self.t_title = lab("", C["text"], 11, QFont.Weight.DemiBold)
            self.t_text = lab("", C["dim"], 9)
            self.t_hint = lab("", C["faint"], 8)
            v.addWidget(self.t_title)
            v.addWidget(self.t_text)
            v.addWidget(self.t_hint)
            row = QHBoxLayout()
            row.setContentsMargins(0, 6, 0, 0)
            self.b_skip = QPushButton("Skip tour")
            self.b_skip.setCursor(Qt.CursorShape.PointingHandCursor)
            self.b_skip.setStyleSheet(f"QPushButton {{ background: transparent; color: {C['faint']}; border: none; "
                                      f"padding: 5px 4px; font: 9pt '{font}'; }}"
                                      f"QPushButton:hover {{ color: {C['text']}; }}")
            self.b_skip.clicked.connect(lambda: self.end(False))
            self.b_next = QPushButton("Next")
            self.b_next.setCursor(Qt.CursorShape.PointingHandCursor)
            self.b_next.setFixedHeight(30)
            self.b_next.setStyleSheet(f"QPushButton {{ background: {C['acc']}; color: {C['bg']}; border: none; "
                                      f"border-radius: 7px; padding: 0 16px; font: 600 9pt '{font}'; }}")
            self.b_next.clicked.connect(self.next)
            row.addWidget(self.b_skip)
            row.addStretch()
            row.addWidget(self.b_next)
            v.addLayout(row)
            self.card.setFixedWidth(310)
            self.esc = QShortcut(QKeySequence("Escape"), parent.window())
            self.esc.activated.connect(lambda: self.end(False))
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.follow)
            self.timer.start(150)
            self.setGeometry(parent.rect())
            self.show()
            self.raise_()
            self.show_step()

        # which step, and what it says
        def show_step(self):
            self.unwatch()
            if self.i < 0:
                self.t_title.setText("Welcome to Jarvis")
                self.t_text.setText("Want a quick tour? It takes about a minute.")
                self.t_hint.hide()
                self.b_skip.setText("Skip")
                self.b_next.setText("Show me around")
                self.follow(force=True)
                return
            while self.i < len(self.steps):
                s = self.steps[self.i]
                try:
                    if s.get("skip_if") and s["skip_if"]():
                        self.i += 1
                        continue
                except Exception:
                    pass
                break
            if self.i >= len(self.steps):
                self.end(True)
                return
            s = self.steps[self.i]
            try:
                if s.get("before"):
                    s["before"]()
            except Exception as e:
                print(f"[Tour] {e}")
            text = s.get("text", "")
            self.t_title.setText(s.get("title", ""))
            self.t_text.setText(text() if callable(text) else text)
            last = self.i == len(self.steps) - 1
            self.t_hint.setText("Click it to go on." if s.get("click") else "")
            self.t_hint.setVisible(bool(s.get("click")))
            self.b_skip.setText("Skip tour")
            self.b_skip.setVisible(not last)
            self.b_next.setText("Done" if last else "Next")
            if s.get("click"):
                self.watch = _ClickWatch(lambda idx=self.i: self.clicked(idx))
                for w in self.targets():
                    for obj in [w] + ([w.viewport()] if isinstance(w, QAbstractScrollArea) else []):
                        obj.installEventFilter(self.watch)
                        self.watched.append(obj)
            self.follow(force=True)

        def clicked(self, idx):
            if not self.ended and idx == self.i:
                self.next()

        def unwatch(self):
            for obj in self.watched:
                try:
                    obj.removeEventFilter(self.watch)
                except RuntimeError:
                    pass
            self.watched = []

        def next(self):
            if self.ended:
                return
            if self.i >= len(self.steps) - 1 and self.i >= 0:
                self.end(True)
                return
            self.i += 1
            self.show_step()

        def end(self, finished: bool):
            if self.ended:
                return
            self.ended = True
            self.unwatch()
            self.timer.stop()
            try:
                self.esc.setEnabled(False)
                self.esc.deleteLater()
            except RuntimeError:
                pass
            self.hide()
            self.deleteLater()
            try:
                on_end(finished)
            except Exception as e:
                print(f"[Tour] {e}")

        # where things are
        def targets(self) -> list:
            if self.i < 0 or self.i >= len(self.steps):
                return []
            fn = self.steps[self.i].get("target")
            try:
                t = fn() if fn else None
            except Exception:
                t = None
            ts = t if isinstance(t, (list, tuple)) else [t]
            out = []
            for w in ts:
                try:
                    if w is not None and w.isVisible():
                        out.append(w)
                except RuntimeError:
                    pass
            return out

        def follow(self, force: bool = False):
            if self.ended:
                return
            try:
                if self.geometry() != parent.rect():
                    self.setGeometry(parent.rect())
                hole = None
                for w in self.targets():
                    r = QRect(w.mapTo(parent, w.rect().topLeft()), w.size())
                    hole = r if hole is None else hole.united(r)
                if hole is not None:
                    hole = hole.adjusted(-6, -6, 6, 6).intersected(self.rect().adjusted(4, 4, -4, -4))
                if hole == self.hole and not force:
                    return
                self.hole = hole
                click = self.i >= 0 and self.i < len(self.steps) and self.steps[self.i].get("click")
                if hole is not None and click:
                    self.setMask(QRegion(self.rect()).subtracted(QRegion(hole)))   # (clicks go through there)
                else:
                    self.clearMask()
                self.place_card()
                self.raise_()
                self.update()
            except RuntimeError:
                self.end(False)

        def place_card(self):
            cw = self.card.width()
            lay = self.card.layout()
            ch = lay.totalHeightForWidth(cw) if lay.hasHeightForWidth() else self.card.sizeHint().height()
            ch = max(ch, self.card.minimumSizeHint().height())   # (wrapped text needs its full height)
            W, H = self.width(), self.height()
            if self.hole is None:
                x, y = (W - cw) // 2, (H - ch) // 2
            else:
                h = self.hole
                x = min(max(12, h.center().x() - cw // 2), W - cw - 12)
                if h.bottom() + 12 + ch < H - 8:
                    y = h.bottom() + 12
                elif h.top() - 12 - ch > 8:
                    y = h.top() - 12 - ch
                else:                                    # (a tall thing: beside it)
                    y = min(max(12, h.center().y() - ch // 2), H - ch - 12)
                    x = h.left() - cw - 12 if h.left() - cw - 12 > 8 else min(h.right() + 12, W - cw - 12)
            self.card.setGeometry(x, y, cw, ch)

        def paintEvent(self, e):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            outer = QPainterPath()
            outer.addRoundedRect(QRectF(self.rect()), 10, 10)  # (the window's own round corners)
            path = QPainterPath(outer)
            if self.hole is not None:
                inner = QPainterPath()
                inner.addRoundedRect(QRectF(self.hole), 8, 8)
                path = outer.subtracted(inner)
            p.fillPath(path, QColor(0, 0, 0, 150))
            if self.hole is not None:
                # Dec 7 (b371, owner: the ring showed as four broken blue lines with no corners): on a "click it"
                # step the hole is cut out of this widget as a square, and the ring sat right on its edge, so the
                # cut took half the line and all four round corners. It's drawn just outside the hole now, where
                # this widget still paints, softer, with round corners that match the box.
                ring = QRectF(self.hole).adjusted(-4, -4, 4, 4)      # (4 px out: even the round corners
                #                                                       stay clear of the square cut)
                col = QColor(C["acc"])
                col.setAlphaF(0.85)
                p.setPen(QPen(col, 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(ring, 10, 10)

    return Tour()
