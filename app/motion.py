from __future__ import annotations

import math
import time

C_RUBBER = 0.55

SMOOTH = (0.42, 0.0)
SNAPPY = (0.34, 0.15)
BOUNCY = (0.45, 0.30)


def rubber(x: float, d: float, c: float = C_RUBBER) -> float:
    if d <= 0 or x == 0:
        return 0.0
    s = 1.0 if x > 0 else -1.0
    return s * (1.0 - 1.0 / (c * abs(x) / d + 1.0)) * d


def unrubber(y: float, d: float, c: float = C_RUBBER) -> float:
    if d <= 0 or y == 0:
        return 0.0
    s = 1.0 if y > 0 else -1.0
    y = min(abs(y), d * 0.999)
    return s * (d / c) * (1.0 / (1.0 - y / d) - 1.0)


def spring_constants(duration: float, bounce: float) -> tuple[float, float]:
    duration = max(0.05, float(duration))
    k = (2 * math.pi / duration) ** 2
    if bounce >= 0:
        b = 4 * math.pi * (1 - bounce) / duration
    else:
        b = 4 * math.pi / (duration * (1 + bounce))
    return k, b


class Spring:

    def __init__(self, value: float = 0.0, duration: float = SMOOTH[0], bounce: float = SMOOTH[1]):
        self.value = float(value)
        self.target = float(value)
        self.velocity = 0.0
        self.set(duration, bounce)

    def set(self, duration=None, bounce=None):
        if duration is not None:
            self.duration = float(duration)
        if bounce is not None:
            self.bounce = float(bounce)
        self.k, self.b = spring_constants(self.duration, self.bounce)

    def step(self, dt: float):
        dt = max(0.0, min(dt, 0.1))
        while dt > 0:
            h = min(dt, 1 / 240)
            a = -self.k * (self.value - self.target) - self.b * self.velocity
            self.velocity += a * h
            self.value += self.velocity * h
            dt -= h

    def settled(self, scale: float = 1.0) -> bool:
        return abs(self.value - self.target) < 0.002 * scale and abs(self.velocity) < 0.02 * scale


try:
    from PyQt6.QtCore import QEvent, QObject, QPoint, QTimer, Qt
except Exception:
    QObject = object


if QObject is not object:

    _FRAME = [0]

    def frame_ms() -> int:
        if not _FRAME[0]:
            try:
                from PyQt6.QtGui import QGuiApplication
                rate = QGuiApplication.primaryScreen().refreshRate() or 60.0
            except Exception:
                rate = 60.0
            _FRAME[0] = int(max(8, min(16, round(1000.0 / max(30.0, rate)))))
        return _FRAME[0]

    class Springs(QObject):

        def __init__(self, parent, on_change, scale: dict | None = None):
            super().__init__(parent)
            self.on_change = on_change
            self.s: dict[str, Spring] = {}
            self.scale = scale or {}
            self._due: dict[str, tuple[float, float]] = {}
            self._t = QTimer(self)
            self._t.setSingleShot(True)
            self._t.setTimerType(Qt.TimerType.PreciseTimer)
            self._t.setInterval(frame_ms())
            self._t.timeout.connect(self._tick)
            self._last = 0.0
            self._frame_at = 0.0

        def add(self, name, value=0.0, duration=SMOOTH[0], bounce=SMOOTH[1], scale=1.0):
            self.s[name] = Spring(value, duration, bounce)
            self.scale[name] = scale
            return self.s[name]

        def value(self, name) -> float:
            return self.s[name].value

        def to(self, name, target, duration=None, bounce=None, delay=0.0, velocity=None):
            sp = self.s[name]
            sp.set(duration, bounce)
            if velocity is not None:
                sp.velocity = float(velocity)
            if delay > 0:
                self._due[name] = (time.monotonic() + delay, float(target))
            else:
                self._due.pop(name, None)
                sp.target = float(target)
            self._go()

        def run(self, name, start, target, duration=None, bounce=None, velocity=0.0):
            sp = self.s[name]
            self._due.pop(name, None)
            sp.value, sp.velocity = float(start), float(velocity)
            self.to(name, target, duration, bounce)
            self.on_change()

        def jump(self, name, value):
            sp = self.s[name]
            self._due.pop(name, None)
            sp.value = sp.target = float(value)
            sp.velocity = 0.0
            self.on_change()

        def moving(self, name=None) -> bool:
            if name is not None:
                return name in self._due or not self.s[name].settled(self.scale.get(name, 1.0))
            return bool(self._due) or any(not sp.settled(self.scale.get(n, 1.0)) for n, sp in self.s.items())

        def _go(self):
            if not self._t.isActive():
                self._last = time.monotonic()
                self._frame_at = self._last
                self._t.start(frame_ms())

        def _tick(self):
            now = time.monotonic()
            dt, self._last = now - self._last, now
            for n, (at, target) in list(self._due.items()):
                if now >= at:
                    self.s[n].target = target
                    del self._due[n]
            for sp in self.s.values():
                sp.step(dt)
            still = not self.moving()
            if still:
                for sp in self.s.values():
                    sp.value, sp.velocity = sp.target, 0.0
            self.on_change()
            if not still:
                f = frame_ms()
                wait = max(1, int(f - (time.monotonic() - now) * 1000))
                self._t.start(wait)

    class ElasticScroll(QObject):
        STEP = 96
        STRETCH = 80

        def __init__(self, area):
            super().__init__(area)
            self.area = area
            self.bar = area.verticalScrollBar()
            self.pull = 0.0
            self.sp = Springs(self, self._apply, {"y": 1.0, "over": 1.0})
            self.sp.add("y", self.bar.value(), 0.23, 0.0, scale=40)
            self.sp.add("over", 0.0, 0.34, 0.0, scale=40)
            self._release = QTimer(self)
            self._release.setSingleShot(True)
            self._release.timeout.connect(self._let_go)
            self._own = False
            self.bar.valueChanged.connect(self._bar_moved)
            area.viewport().installEventFilter(self)

        def _bar_moved(self, v):
            if not self._own:
                self.sp.jump("y", v)

        def glide(self, target):
            self.sp.s["y"].value = float(self.bar.value())
            self.sp.to("y", max(self.bar.minimum(), min(self.bar.maximum(), target)))

        def eventFilter(self, obj, e):
            if e.type() != QEvent.Type.Wheel:
                return False
            if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
                return False
            px = e.pixelDelta().y()
            ang = e.angleDelta().y()
            if px:
                self._move_by(-px, smooth=False)
            elif ang and abs(ang) < 120:
                self._move_by(-ang / 120.0 * self.STEP, smooth=False)
            elif ang:
                self._move_by(-ang / 120.0 * self.STEP, smooth=True)
            else:
                return False
            return True

        def _move_by(self, dy, smooth):
            lo, hi = self.bar.minimum(), self.bar.maximum()
            d = max(1.0, min(float(self.area.viewport().height()), float(self.STRETCH)))
            over = self.sp.value("over")
            if not self._release.isActive() and abs(over) >= 0.5:
                self.pull = unrubber(over, d)
            if self.pull:
                if (self.pull > 0) == (dy > 0):
                    self.pull += dy
                    dy = 0.0
                else:
                    rest = self.pull + dy
                    if rest != 0 and (rest > 0) == (self.pull > 0):
                        self.pull, dy = rest, 0.0
                    else:
                        self.pull, dy = 0.0, rest
                self._set_pull(d, smooth)
                if not dy:
                    return
            y = self.sp.s["y"]
            base = y.target if (smooth and self.sp.moving("y")) else float(self.bar.value())
            want = base + dy
            if lo <= want <= hi:
                if smooth:
                    self.sp.to("y", want)
                else:
                    self.sp.jump("y", want)
                return
            edge = lo if want < lo else hi
            if smooth:
                self.sp.to("y", edge)
            else:
                self.sp.jump("y", edge)
            self.pull = want - edge
            self._set_pull(d, smooth)

        def _set_pull(self, d, smooth):
            self.pull = max(-3 * d, min(3 * d, self.pull))
            self.sp.to("over", rubber(self.pull, d), 0.16 if smooth else 0.06, 0.0)
            if self.pull:
                self._release.start(120)

        def _let_go(self):
            self.pull = 0.0
            self.sp.to("over", 0.0, 0.5, 0.0)

        def _apply(self):
            self._own = True
            try:
                v = int(round(self.sp.value("y")))
                if v != self.bar.value():
                    self.bar.setValue(v)
            finally:
                self._own = False
            w = self.area.widget()
            if w is not None:
                over = self.sp.value("over")
                w.move(w.x(), -self.bar.value() - int(round(over)))

    class SpringIn(QObject):

        def __init__(self, win, rise: int = 10, duration: float = 0.34, bounce: float = 0.12):
            super().__init__(win)
            self.win, self.rise, self.duration, self.bounce = win, rise, duration, bounce
            self.home = None
            self.sp = Springs(self, self._apply)
            self.sp.add("t", 1.0, duration, bounce, scale=1.0)
            win.installEventFilter(self)

        def eventFilter(self, obj, e):
            t = e.type()
            if obj is self.win and t == QEvent.Type.Show and not e.spontaneous():
                try:
                    self.win.setWindowOpacity(0.0)
                except RuntimeError:
                    pass
                QTimer.singleShot(0, self._start)
            elif obj is self.win and t in (QEvent.Type.MouseButtonPress, QEvent.Type.Hide, QEvent.Type.Close):
                self._finish()
            return False

        def _start(self):
            try:
                if not self.win.isVisible():
                    self.win.setWindowOpacity(1.0)
                    return
                self.home = self.win.pos()
                self.sp.run("t", 0.0, 1.0, self.duration, self.bounce)
            except RuntimeError:
                pass
            except Exception:
                try:
                    self.home = None
                    self.win.setWindowOpacity(1.0)
                except Exception:
                    pass

        def _finish(self):
            if self.home is not None and self.sp.moving():
                self.sp.jump("t", 1.0)
            self.home = None
            try:
                self.win.setWindowOpacity(1.0)
            except RuntimeError:
                pass

        def _apply(self):
            if self.home is None:
                return
            try:
                t = self.sp.value("t")
                self.win.setWindowOpacity(max(0.0, min(1.0, t * 1.4)))
                self.win.move(self.home + QPoint(0, int(round((1.0 - t) * self.rise))))
                if not self.sp.moving():
                    self.win.setWindowOpacity(1.0)
                    self.win.move(self.home)
                    self.home = None
            except RuntimeError:
                pass

    def elastic(area) -> "ElasticScroll":
        es = getattr(area, "_elastic", None)
        if es is None:
            es = ElasticScroll(area)
            area._elastic = es
        return es

    def spring_in(win, **kw) -> "SpringIn":
        si = getattr(win, "_spring_in", None)
        if si is None:
            si = SpringIn(win, **kw)
            win._spring_in = si
        return si

    def spring_menu(menu):
        return spring_in(menu, rise=-6, duration=0.26, bounce=0.1)
