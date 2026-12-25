from __future__ import annotations

import re
import time

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

import holiday
import ui_mk as mk
from ui_write import WriteBar

DOWN = 22
LATE = 2.5


def plain(text: str) -> str:
    t = re.sub(r"```\w*\n?|\*\*|__|`", "", text or "")
    t = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", t)
    t = re.sub(r"(?m)^(\s*)[*•]\s+", r"\1- ", t)
    t = re.sub(r"\[([^\]]+)\]\((?:https?|mailto)[^)]*\)", r"\1", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()[:6000]


class _Copy:
    def __init__(self, text):
        self.text = text

    def copy(self):
        import ask_here
        ask_here.clip_put(ask_here._as_text(self.text))


class Halo(WriteBar):
    def __init__(self):
        super().__init__()
        self.win = None
        self.state, self.enabled = "LISTENING", True
        self.engaged = self.voice = self.skip = False
        self.ended = self.peek_until = 0.0
        self.said = ""
        self._ontop = QTimer(self)
        self._ontop.timeout.connect(self._stay_on_top)
        self._ontop.start(3000)

    def _place(self, _rect):
        if self.stay:
            return
        g = QApplication.primaryScreen().geometry()
        y = g.y() + DOWN
        for r in getattr(self.win, "_rings", None) or []:
            try:
                if r.isVisible() and r.y() < y + self.H and abs(r.x() + r.width() / 2 - g.center().x()) < self.W / 2:
                    y = max(y, r.y() + r.height() + 8)
            except RuntimeError:
                pass
        self.area, self.above, self.up = g, False, False
        self.move(g.x() + (g.width() - self.width()) // 2, y - self.PAD)

    def _stay_on_top(self):
        if self.isVisible():
            self.raise_()

    def _seen(self, w) -> bool:
        try:
            return w is not None and w.isVisible() and not getattr(w, "_sliding", False)
        except RuntimeError:
            return False

    def _covered(self) -> bool:
        cards = getattr(self.win, "_cards", None) or {}
        return any(self._seen(cards.get(k)) for k in ("ask", "heard")) or self._seen(getattr(self.win, "_typepop", None))

    def _elsewhere(self) -> bool:
        return getattr(getattr(self.win, "_writepop", None), "mode", "off") != "off"

    def _in_chat(self) -> bool:
        try:
            return self.win is not None and self.win.isActiveWindow() and not self.win.isMinimized()
        except RuntimeError:
            return False

    def _up(self) -> bool:
        return self.mode != "off" and self.dir > 0 and not (self.leave and time.perf_counter() >= self.leave)

    def _begin(self, mode: str):
        if not self._up() or self.mode != mode:
            self._open(self.id + 1)
            self.said = ""
            if mode != "listen":
                self._mode(mode)
        self.leave = 0.0

    def set_state(self, state: str):
        self.state = state
        if not self.enabled:
            self.engaged = False
            self._go()
        elif state == "RECORDING":
            self.engaged = self.voice = True
            self.peek_until, self.skip = 0.0, False
            self._begin("listen")
        elif state in ("THINKING", "PROCESSING"):
            if self.skip or self._elsewhere():
                self.skip = True
                return
            self.peek_until = 0.0
            if not self._up():
                typed, at = getattr(self.win, "_pop_said", None) or ("", 0)
                typed = typed if time.time() - at < 6 else ""
                self.voice = bool(typed)
                if not typed and self._in_chat():
                    return
                self._begin("think")
                self._set(typed)
            elif self.mode == "listen":
                self._mode("think")
            self.engaged, self.leave = True, 0.0
        elif state == "SPEAKING":
            if self._up() and self.engaged and self.mode == "listen":
                self._mode("think")
        elif state in ("LISTENING", "MUTED"):
            if self.engaged:
                self.ended = time.time()
            self.engaged = self.skip = False
            self.peek_until = 0.0
            self._rest()

    def _rest(self):
        now, n = time.perf_counter(), len(self.said.split())
        if self.mode == "answer":
            self.until = now + max(4.0, 2.5 + 0.28 * n)
        elif self.mode == "note":
            self.leave = now + max(2.2, 1.2 + 0.3 * n)
        elif self.mode != "off" and not self.leave:
            self.leave = now + 0.3

    def _go(self):
        if self.mode != "off" and not self.leave:
            self.leave = time.perf_counter()

    def unsure(self, seconds: float = 10.0):
        self.peek(seconds)

    def peek(self, seconds: float = 1.6):
        if not self.enabled or self.state == "MUTED" or self.engaged or self._elsewhere():
            return
        self.peek_until = max(self.peek_until, time.time() + seconds)
        self._begin("listen")

    def heard(self, text: str):
        text = re.sub(r"\s+", " ", text or "").strip()
        if text and self.enabled and self.mode == "listen" and self._up():
            self._set(text[:1].upper() + text[1:])

    def reply(self, text: str):
        text = plain(text)
        if not text or not self.enabled or not self.voice or self.skip:
            return
        if not self.engaged and time.time() - self.ended > LATE:
            return
        if self._in_chat() or self._covered() or self._elsewhere():
            return
        asked = " ".join(w.t for w in self.words)
        if not self._up():
            self._open(self.id + 1)
        self.said = text
        if "\n" not in text and self.fm.horizontalAdvance(text) < 420 and self.mode != "answer":
            self.note = text
            self._mode("note")
            self.leave = 0.0
        else:
            self._answer({"asked": asked or "Jarvis", "text": text, "ask": _Copy(text), "more": False})
        if not self.engaged:
            self._rest()

    def _loud(self) -> float:
        if self.state == "SPEAKING":
            return min(1.0, mk._level("SPEAKING") * 1.3)
        return super()._loud()

    def _light(self) -> str:
        return "fast" if self.mode == "think" and self.state != "SPEAKING" else "slow" if self.engaged else super()._light()

    def _c(self, name: str) -> QColor:
        if mk._tint["on"] and name in ("W_LIVE", "W_ACC_HI") and not mk.INCOG[0]:
            return QColor(*mk._TINT_RGB)
        if name in ("W_LIVE", "W_ACC_HI") and holiday.orb():
            return QColor(*(holiday.GREEN if name == "W_LIVE" else holiday.RED))
        return super()._c(name)

    def _tick(self):
        if self.peek_until and time.time() > self.peek_until and not self.engaged:
            self.peek_until = 0.0
            self._go()
        if self.mode == "answer":
            if self.engaged:
                self.until = max(self.until, time.perf_counter() + 3)
            if self._covered():
                self._go()
        super()._tick()
