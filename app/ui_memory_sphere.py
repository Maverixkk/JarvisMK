"""MEMORY, core view — Jarvis's second brain as a glowing amber hologram sphere.

Every memory is a small shard of light on a 3D sphere. Memories about the same interest sit together like a
region on a globe; the interest hubs float further in, closer to the glowing core. Broken rings of light turn
slowly around it all, and the whole thing drifts on its own until you grab it.

Drag: spin it. Scroll: zoom. Hover: a memory and its connections light up. Click: read it.
Double-click empty space: reset. (Same data as the brain / map views — switch at the top of Memory.)
"""
from __future__ import annotations

import hashlib
import math
import random
import threading
import time

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient
from PyQt6.QtWidgets import QWidget

PANEL = "#0d131a"
AMBER = (255, 176, 46)
GOLD = (255, 214, 120)
HOT = (255, 244, 214)


def _seed(name: str) -> int:
    return int(hashlib.md5(name.encode("utf-8", "ignore")).hexdigest()[:8], 16)


def _fib(n):
    import numpy as np
    i = np.arange(n, dtype=np.float32) + 0.5
    y = 1 - 2 * i / n
    r = np.sqrt(np.clip(1 - y * y, 0, 1))
    th = i * math.pi * (3 - math.sqrt(5))
    return np.column_stack([np.cos(th) * r, y, np.sin(th) * r]).astype(np.float32)


def _fill(points, centres, sizes):
    """Give each group `sizes[g]` of the points, nearest to its centre first (patches like countries)."""
    import numpy as np
    keys = list(sizes)
    C = np.array([centres[k] for k in keys], np.float32)
    dots = points @ C.T                                  # (N, K)
    order = np.argsort(-dots, axis=None)
    cap = np.array([sizes[k] for k in keys])
    owner = np.full(len(points), -1)
    left = len(points)
    for flat in order:
        i, k = divmod(int(flat), len(keys))
        if owner[i] < 0 and cap[k] > 0:
            owner[i] = k
            cap[k] -= 1
            left -= 1
            if left == 0:
                break
    return {k: np.nonzero(owner == j)[0] for j, k in enumerate(keys)}


def sphere_layout(names, nodes):
    """3D positions covering the whole sphere: one patch per interest (sized to how much is in it), playlists
    as smaller patches inside the music one, interest hubs floating in towards the core above their patch."""
    import numpy as np
    n = len(names)
    if not n:
        return np.zeros((0, 3), np.float32)
    hubs = [k for k in names if nodes[k]["folder"] == "Interests"]
    rest = [k for k in names if nodes[k]["folder"] != "Interests"]
    region = {k: nodes[k].get("legend") or nodes[k]["group"] for k in rest}
    sizes = {}
    for k in rest:
        sizes[region[k]] = sizes.get(region[k], 0) + 1
    order = sorted(sizes, key=lambda r: -sizes[r])
    cpts = _fib(max(len(order), 1))
    centres = {r: cpts[i] for i, r in enumerate(order)}
    pts = _fib(max(len(rest), 1))
    patches = _fill(pts, centres, sizes)
    pos = {}
    for r, ids in patches.items():
        members = [k for k in rest if region[k] == r]
        sub = {}
        for k in members:
            sub.setdefault(nodes[k]["group"], []).append(k)
        if len(sub) > 1:                                 # e.g. music: a smaller patch per playlist
            sp = pts[ids]
            pick = np.random.default_rng(_seed(r)).choice(len(ids), size=len(sub), replace=False)
            sc = {g: sp[j] for g, j in zip(sorted(sub, key=lambda g: -len(sub[g])), pick)}
            parts = _fill(sp, sc, {g: len(v) for g, v in sub.items()})
            groups = [(sub[g], ids[parts[g]]) for g in sub]
        else:
            groups = [(members, ids)]
        for mem, slots in groups:
            rng = np.random.default_rng(_seed(r + "|" + str(len(mem))))
            slots = slots[rng.permutation(len(slots))]
            for k, j in zip(sorted(mem), slots):
                rr = 0.8 + 0.2 * np.random.default_rng(_seed(k)).uniform() ** 0.5
                if nodes[k].get("hub"):
                    rr = 0.68
                pos[k] = pts[j] * rr
    for k in hubs:                                       # the interest itself, above its own patch
        c = centres.get(k)
        if c is None:
            c = _fib(len(hubs))[hubs.index(k)]
        pos[k] = c * 0.56
    return np.array([pos[k] for k in names], np.float32)


def _offset(c, ang, az):
    """Point at angle `ang` (radians) away from unit vector c, turned `az` around it."""
    import numpy as np
    a = np.array([0, 1, 0], np.float32) if abs(c[1]) < 0.9 else np.array([1, 0, 0], np.float32)
    u = np.cross(c, a)
    u /= np.linalg.norm(u) + 1e-9
    v = np.cross(c, u)
    d = c * math.cos(ang) + (u * math.cos(az) + v * math.sin(az)) * math.sin(ang)
    return d / (np.linalg.norm(d) + 1e-9)


def _glow(rgb, size=64):
    px = QPixmap(size, size)
    px.fill(Qt.GlobalColor.transparent)
    g = QPainter(px)
    g.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = size / 2
    grad = QRadialGradient(QPointF(c, c), c)
    grad.setColorAt(0.0, QColor(*HOT, 255))
    grad.setColorAt(0.14, QColor(*HOT, 210))
    grad.setColorAt(0.3, QColor(*rgb, 170))
    grad.setColorAt(0.6, QColor(*rgb, 45))
    grad.setColorAt(1.0, QColor(*rgb, 0))
    g.setPen(Qt.PenStyle.NoPen)
    g.setBrush(grad)
    g.drawEllipse(QPointF(c, c), c, c)
    g.end()
    return px


class SphereGraph(QWidget):
    note_clicked = pyqtSignal(str)
    loaded = pyqtSignal()
    _data = pyqtSignal(object)

    def __init__(self, parent=None):
        import numpy as np
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(260)
        self.nodes, self.edges, self.names = {}, [], []
        self.pos = None
        self.neigh, self.deg = {}, {}
        self.hover = self.selected = None
        self.query = ""
        self.zoom = 1.0
        self.yaw, self.pitch = 0.4, 0.28
        self._target = None
        self._drag = None
        self._last_drag = 0.0
        self._loading = False
        self._t0 = time.time()
        self._last = time.time()
        self._proj = None
        self._glow = _glow(AMBER)
        self._glow_hot = _glow(GOLD)
        rng = np.random.default_rng(42)
        # floating dust inside the sphere
        d = rng.normal(size=(2600, 3)).astype(np.float32)
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        self.dust = d * (rng.uniform(0.15, 1.12, (2600, 1)) ** 0.6).astype(np.float32)
        # broken rings of light: (normal, radius, arc start, arc length, own spin speed, width, ticks?)
        self.rings = []
        for k in range(9):
            nrm = rng.normal(size=3).astype(np.float32)
            nrm /= np.linalg.norm(nrm)
            self.rings.append((nrm, float(rng.uniform(0.55, 1.15)), float(rng.uniform(0, 6.28)),
                               float(rng.uniform(1.2, 5.6)), float(rng.uniform(-0.5, 0.5)),
                               float(rng.uniform(0.8, 2.2)), k % 3 == 0))
        for k in range(46):                              # short shards of light: the "data" texture
            nrm = rng.normal(size=3).astype(np.float32)
            nrm /= np.linalg.norm(nrm)
            self.rings.append((nrm, float(rng.uniform(0.7, 1.08)), float(rng.uniform(0, 6.28)),
                               float(rng.uniform(0.12, 0.6)), float(rng.uniform(-0.25, 0.25)),
                               float(rng.uniform(0.9, 2.6)), False))
        self.loaded.connect(self.update)
        self._data.connect(self._apply)
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._tick)
        self._tmr.start(33)
        self._reload_tmr = QTimer(self)
        self._reload_tmr.timeout.connect(lambda: self.reload() if self.isVisible() else None)
        self._reload_tmr.start(90000)

    # data -------------------------------------------------------------------------------------------------
    def reload(self):
        if self._loading:
            return
        self._loading = True
        self.update()

        def run():
            try:
                import ui_memory
                nodes, edges = ui_memory.load_vault()
                names = sorted(nodes)
                pos = sphere_layout(names, nodes)
                neigh = {n: set() for n in names}
                for a, b in edges:
                    neigh[a].add(b)
                    neigh[b].add(a)
                self._data.emit((nodes, edges, names, pos, neigh))
            except Exception as e:
                print(f"[Memory] couldn't load the core view: {e}")
                self._loading = False
        threading.Thread(target=run, daemon=True, name="memory-core-load").start()

    def _apply(self, data):
        self.nodes, self.edges, self.names, self.pos, self.neigh = data
        self.deg = {n: len(self.neigh[n]) for n in self.names}
        self._idx = {n: i for i, n in enumerate(self.names)}
        if self.selected not in self.nodes:
            self.selected = None
        if self.hover not in self.nodes:
            self.hover = None
        self._loading = False
        self.loaded.emit()

    def colour(self, name):
        return GOLD if self.nodes.get(name, {}).get("folder") == "Interests" else AMBER

    def focus_note(self, name):
        self.selected = name
        self.update()

    def center_on(self, name):
        """Turn the sphere so this memory faces you."""
        if self.pos is None or name not in self._idx:
            return
        x, y, z = (float(v) for v in self.pos[self._idx[name]])
        yaw = math.atan2(-x, z)
        zr = -x * math.sin(yaw) + z * math.cos(yaw)
        self._target = (yaw, math.atan2(y, zr))
        self.zoom = max(self.zoom, 1.6)
        self.selected = name

    # 3D -> screen -----------------------------------------------------------------------------------------
    def _rot(self, P, yaw=None, pitch=None):
        yaw = self.yaw if yaw is None else yaw
        pitch = self.pitch if pitch is None else pitch
        cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
        x = P[:, 0] * cy + P[:, 2] * sy
        z = -P[:, 0] * sy + P[:, 2] * cy
        y = P[:, 1] * cp - z * sp
        z = P[:, 1] * sp + z * cp
        return x, y, z

    def _project(self, x, y, z):
        persp = 3.4 / (3.4 - z)
        s = min(self.width(), self.height()) * 0.40 * self.zoom
        return self.width() / 2 + x * s * persp, self.height() / 2 - y * s * persp, persp

    # input ------------------------------------------------------------------------------------------------
    def wheelEvent(self, e):
        self.zoom = max(0.5, min(5.0, self.zoom * (1.12 if e.angleDelta().y() > 0 else 1 / 1.12)))
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = (e.position(), self.yaw, self.pitch, False)
            self._target = None

    def mouseMoveEvent(self, e):
        if self._drag and e.buttons() & Qt.MouseButton.LeftButton:
            start, yaw0, pitch0, moved = self._drag
            dx, dy = e.position().x() - start.x(), e.position().y() - start.y()
            if moved or abs(dx) + abs(dy) > 4:
                self._drag = (start, yaw0, pitch0, True)
                self.yaw = yaw0 + dx * 0.008
                self.pitch = max(-1.4, min(1.4, pitch0 + dy * 0.008))
                self._last_drag = time.time()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
        else:
            self.hover = self._hit(e.position())
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.hover else Qt.CursorShape.OpenHandCursor)
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and not self._drag[3]:
            n = self._hit(e.position())
            if n:
                self.selected = n
                self.note_clicked.emit(n)
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, e):
        if not self._hit(e.position()):
            self.zoom, self._target = 1.0, (0.4, 0.28)

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def _hit(self, p: QPointF):
        if self._proj is None:
            return None
        import numpy as np
        sx, sy, z, r = self._proj
        d2 = (sx - p.x()) ** 2 + (sy - p.y()) ** 2
        ok = (d2 < (r + 6) ** 2) & (z > -0.35)                 # only what's on the near side
        if not ok.any():
            return None
        score = np.where(ok, d2 - z * 40, 1e18)               # prefer the one nearest you
        return self.names[int(score.argmin())]

    # animation --------------------------------------------------------------------------------------------
    def _tick(self):
        if not self.isVisible():
            return
        now = time.time()
        dt = min(0.1, now - self._last)
        self._last = now
        if self._target:
            ty, tp = self._target
            dy = (ty - self.yaw + math.pi) % (2 * math.pi) - math.pi
            self.yaw += dy * 0.12
            self.pitch += (tp - self.pitch) * 0.12
            if abs(dy) < 0.002 and abs(tp - self.pitch) < 0.002:
                self._target = None
        elif not self._drag and now - self._last_drag > 3 and not self.hover:
            self.yaw += dt * 0.09                                 # slow drift
        self.update()

    # drawing ----------------------------------------------------------------------------------------------
    def paintEvent(self, _):
        import numpy as np
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        t = time.time() - self._t0
        p.fillRect(self.rect(), QColor(PANEL))
        cx, cy = w / 2, h / 2
        R = min(w, h) * 0.40 * self.zoom
        # ambient glow behind the sphere
        bg = QRadialGradient(QPointF(cx, cy), R * 1.5)
        bg.setColorAt(0, QColor(255, 150, 30, 34))
        bg.setColorAt(0.55, QColor(255, 120, 20, 10))
        bg.setColorAt(1, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRect(self.rect())

        # dust
        x, y, z = self._rot(self.dust)
        sx, sy, _ = self._project(x, y, z)
        for lv, (alpha, wdt) in enumerate(((16, 1.0), (34, 1.3), (60, 1.6))):
            m = ((z + 1.1) / 2.2 * 3).astype(int).clip(0, 2) == lv
            if m.any():
                p.setPen(QPen(QColor(*AMBER, alpha), wdt, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawPoints(QPolygonF([QPointF(a, b) for a, b in zip(sx[m], sy[m])]))

        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)   # light adds up
        # broken rings of light (back halves dimmer)
        for k, (nrm, rad, a0, length, spin, width, ticks) in enumerate(self.rings):
            u = np.cross(nrm, [0.0, 1.0, 0.0] if abs(nrm[1]) < 0.9 else [1.0, 0.0, 0.0])
            u /= np.linalg.norm(u)
            v = np.cross(nrm, u)
            ang = a0 + spin * t + np.linspace(0, length, max(6, int(16 * length)))
            pts = (np.outer(np.cos(ang), u) + np.outer(np.sin(ang), v)) * rad
            rx, ry, rz = self._rot(pts.astype(np.float32))
            px_, py_, _ = self._project(rx, ry, rz)
            segs = {0: [], 1: [], 2: []}
            for i in range(len(px_) - 1):
                lv = int(min(2, max(0, (rz[i] + 1.1) / 2.2 * 3)))
                segs[lv].append(QLineF(px_[i], py_[i], px_[i + 1], py_[i + 1]))
            for lv, lines in segs.items():
                if lines:
                    p.setPen(QPen(QColor(*AMBER, (40, 95, 190)[lv]), width * (0.7 + 0.25 * lv),
                                  Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLines(lines)
            if ticks:                                             # little HUD ticks along some rings
                tk = []
                for i in range(0, len(px_), 6):
                    if rz[i] > -0.2:
                        dx, dy = px_[i] - cx, py_[i] - cy
                        L = math.hypot(dx, dy) + 1e-6
                        tk.append(QLineF(px_[i], py_[i], px_[i] + dx / L * 7, py_[i] + dy / L * 7))
                if tk:
                    p.setPen(QPen(QColor(*GOLD, 120), 1.1))
                    p.drawLines(tk)

        # the core
        pulse = 1 + 0.06 * math.sin(t * 2.2)
        core = QRadialGradient(QPointF(cx, cy), R * 0.32 * pulse)
        core.setColorAt(0, QColor(*HOT, 235))
        core.setColorAt(0.18, QColor(*GOLD, 170))
        core.setColorAt(0.5, QColor(*AMBER, 60))
        core.setColorAt(1, QColor(*AMBER, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(core)
        p.drawEllipse(QPointF(cx, cy), R * 0.32 * pulse, R * 0.32 * pulse)
        for k in range(3):                                        # tight spinning rings round the core
            rr = R * (0.1 + 0.035 * k)
            p.setPen(QPen(QColor(*GOLD, 150 - 35 * k), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            start = int(((t * (60 + 40 * k) * (-1) ** k) % 360) * 16)
            p.drawArc(QRectF(cx - rr, cy - rr * (0.45 + 0.2 * k), 2 * rr, 2 * rr * (0.45 + 0.2 * k)), start, 250 * 16)

        if self.pos is None or not self.names:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setPen(QColor(*GOLD, 160))
            p.setFont(QFont("Segoe UI", 10))
            p.drawText(self.rect().adjusted(0, 0, 0, -20), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                       "Reading his memory…" if self._loading else "No memories found yet.")
            p.end()
            return

        # memories: little shards of light, streaked the way the sphere turns
        x, y, z = self._rot(self.pos)
        sx, sy, persp = self._project(x, y, z)
        idx = self._idx
        deg = np.array([self.deg.get(n, 0) for n in self.names], np.float32)
        hub = np.array([self.nodes[n]["folder"] == "Interests" for n in self.names])
        rad = (1.2 + 0.55 * np.sqrt(deg)).clip(1.2, 7) * persp * (0.8 + 0.2 * self.zoom)
        rad[hub] = 7.5 * persp[hub] * (0.8 + 0.2 * self.zoom)
        self._proj = (sx, sy, z, rad)
        q = self.query.lower().strip()
        focus = self.hover or self.selected
        lit = (self.neigh.get(focus, set()) | {focus}) if focus else set()
        depth = (z + 1.1) / 2.2
        bright = (0.15 + 0.85 * depth.clip(0, 1)) * (1.0 if not (q or focus) else 0.35)
        # streak direction = how a point moves as the sphere turns (tangent around the vertical axis)
        x2, y2, z2 = self._rot(self.pos, self.yaw + 0.035)
        sx2, sy2, _ = self._project(x2, y2, z2)
        dx, dy = sx2 - sx, sy2 - sy
        L = np.hypot(dx, dy) + 1e-6
        ln = (2.0 + 3.5 * rad / 7) * (0.6 + 0.4 * depth)
        ex, ey = sx + dx / L * ln, sy + dy / L * ln
        bx, by = sx - dx / L * ln * 0.5, sy - dy / L * ln * 0.5
        lvls = (bright * 7.99).astype(int).clip(0, 7)
        for lv in range(8):
            m = (lvls == lv) & ~hub
            if not m.any():
                continue
            a = int(35 + 220 * (lv / 7) ** 1.2)
            col = QColor(*(GOLD if lv >= 6 else AMBER), a)
            p.setPen(QPen(col, 1.0 + 0.35 * lv, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLines([QLineF(bx[i], by[i], ex[i], ey[i]) for i in np.nonzero(m)[0]])
        # brightest front memories get a soft glow
        front = np.nonzero((depth > 0.72) & ~hub)[0]
        p.setOpacity(0.32 if not (q or focus) else 0.12)
        for i in front[:700]:
            G = rad[i] * 3.0
            p.drawPixmap(QRectF(sx[i] - G, sy[i] - G, 2 * G, 2 * G), self._glow, QRectF(0, 0, 64, 64))
        p.setOpacity(1.0)

        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        # search hits / the focused memory and its connections
        hits = [n for n in self.names if q in n.lower()][:300] if q else []
        if focus:
            fi = idx[focus]
            p.setPen(QPen(QColor(*GOLD, 150), 1.1))
            for m_ in lit:
                j = idx[m_]
                p.drawLine(QPointF(sx[fi], sy[fi]), QPointF(sx[j], sy[j]))
        for n in hits + list(lit):
            i = idx[n]
            G = rad[i] * (4.0 if n == focus else 3.0)
            p.drawPixmap(QRectF(sx[i] - G, sy[i] - G, 2 * G, 2 * G), self._glow_hot, QRectF(0, 0, 64, 64))
        # interest hubs: bright beacons with their names
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        fm = p.fontMetrics()
        taken_h = []
        for i in sorted(np.nonzero(hub)[0], key=lambda i: -z[i]):
            G = rad[i] * (3.2 + 0.3 * math.sin(t * 2 + i))
            p.setOpacity(0.35 + 0.65 * float(depth[i].clip(0, 1)))
            p.drawPixmap(QRectF(sx[i] - G, sy[i] - G, 2 * G, 2 * G), self._glow_hot, QRectF(0, 0, 64, 64))
            if z[i] > 0.0 and not focus:
                name = self.names[i]
                rect = QRectF(sx[i] + rad[i] + 6, sy[i] - 9, fm.horizontalAdvance(name) + 10, 18)
                if any(rect.intersects(o) for o in taken_h):
                    rect.moveRight(sx[i] - rad[i] - 6)
                    if any(rect.intersects(o) for o in taken_h):
                        continue
                taken_h.append(rect)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(10, 8, 4, 150))
                p.drawRoundedRect(rect, 5, 5)
                p.setPen(QColor(*GOLD))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, name)
        p.setOpacity(1.0)
        # labels for what you're pointing at
        if focus:
            p.setFont(QFont("Segoe UI", 8))
            fm = p.fontMetrics()
            taken = []
            for n in [focus] + sorted(lit - {focus}, key=lambda m_: -self.deg[m_])[:12]:
                i = idx[n]
                if z[i] < -0.4 and n != focus:
                    continue
                text = n if len(n) <= 34 else n[:33] + "…"
                rect = QRectF(sx[i] + rad[i] + 6, sy[i] - 9, fm.horizontalAdvance(text) + 10, 17)
                if rect.right() > w - 4:
                    rect.moveRight(sx[i] - rad[i] - 6)
                if n != focus and any(rect.intersects(o) for o in taken):
                    continue
                taken.append(rect)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(10, 8, 4, 200))
                p.drawRoundedRect(rect, 5, 5)
                p.setPen(QColor(*HOT) if n == focus else QColor(*GOLD, 220))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        if self.selected in idx:
            i = idx[self.selected]
            rr = rad[i] + 7 + 1.5 * math.sin(t * 3)
            p.setPen(QPen(QColor(*HOT, 220), 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(sx[i], sy[i]), rr, rr)
        p.end()
