from __future__ import annotations

import math
import random
import re
import threading
import time
import urllib.parse
from pathlib import Path

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QColor, QTextCharFormat, QTextCursor, QFont, QImage, QPainter, QPen, QPixmap, QPolygonF,
                         QRadialGradient)
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QVBoxLayout,
                             QWidget)

BG, PANEL, PANEL2, BORDER = "#161615", "#161615", "#282826", "#2e2e2b"
TEXT, DIM, FAINT, CYAN = "#e6edf3", "#8b98a5", "#56616d", "#4fd1ff"
try:
    import theme as _theme
    if not _theme.is_new():
        BG, PANEL, PANEL2, BORDER = (_theme.CLASSIC[k] for k in ("bg", "bg", "surf2", "line"))
except Exception:
    pass

CATS = {
    "Core":     ((235, 250, 255), "Core memory", (0.05, 0.3)),
    "Hubs":     ((79, 209, 255), "Hubs", (0.0, 0.05)),
    "Daily":    ((205, 215, 225), "Daily log", (-0.15, 0.5)),
    "Review":   ((255, 150, 80), "Self-review", (0.25, 0.5)),
    "People":   ((255, 190, 92), "People", (0.75, 0.15)),
    "Projects": ((190, 255, 90), "Projects", (0.6, 0.35)),
    "Topics":   ((96, 150, 255), "Interests", (0.45, -0.1)),
    "YouTube":  ((255, 107, 139), "YouTube", (-0.6, 0.15)),
    "Music":    ((185, 140, 255), "Music", (0.1, -0.35)),
    "Games":    ((61, 255, 176), "Games", (-0.35, 0.35)),
    "Apps":     ((79, 220, 255), "Apps", (-0.3, -0.15)),
    "Websites": ((60, 215, 190), "Websites", (-0.7, -0.15)),
    "Interests": ((255, 215, 90), "Interest hubs", (0.3, 0.15)),
}
def _col(cat):
    import memory_theme
    return memory_theme.tint(CATS[cat][0])


LEGEND = ("Interest hubs", "Interests", "YouTube", "Music", "Games", "Apps", "Websites", "People", "Daily log",
          "Self-review")

CX, CY, RX, RY_TOP, RY_BOT, RZ = 0.0, 0.05, 0.95, 0.62, 0.42, 0.62


def _cat(rel: Path) -> str:
    return rel.parts[0] if len(rel.parts) > 1 and rel.parts[0] in CATS else "Core"


def load_vault():
    import brain
    v = brain.vault()
    if not v:
        return {}, []
    nodes = {}
    for p in Path(v).rglob("*.md"):
        rel = p.relative_to(v)
        if rel.parts[0].startswith(".") or rel.parts[0] == "_Archive":
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
            st = p.stat()
        except Exception:
            continue
        if not text.strip():
            continue
        cat = _cat(rel)
        nodes[p.stem] = {"cat": cat, "path": str(p), "mtime": st.st_mtime, "text": text,
                         "group": CATS[cat][1], "folder": rel.parts[0] if len(rel.parts) > 1 else "Core"}
    low = {k.lower(): k for k in nodes}
    edges = set()
    for name, n in nodes.items():
        for target in re.findall(r"\[\[([^\]|#]+)", n["text"]):
            t = low.get(target.strip().lower())
            if t and t != name:
                edges.add(tuple(sorted((name, t))))
    return nodes, sorted(edges)


def _bottom(x):
    import numpy as np
    return RY_BOT + 0.16 * np.exp(-((x - 0.2) / 0.32) ** 2)


def _inside(xy):
    import numpy as np
    x, y = xy[:, 0] - CX, xy[:, 1] - CY
    ry = np.where(y > 0, RY_TOP, _bottom(x))
    return np.sqrt((x / RX) ** 2 + (y / ry) ** 2)


def layout(names, cats, edges, iters=300, start=None):
    import numpy as np
    n = len(names)
    if n == 0:
        return np.zeros((0, 3))
    rng = np.random.default_rng(7)
    idx = {k: i for i, k in enumerate(names)}
    anchor = np.array([CATS[c][2] for c in cats], float) * np.array([RX * 0.9, 0.7]) + np.array([CX, CY])
    pos = anchor + rng.normal(0, 0.1, (n, 2))
    E = np.array([(idx[a], idx[b]) for a, b in edges if a in idx and b in idx], int).reshape(-1, 2)
    fixed = np.zeros(n, bool)
    old_z = np.zeros(n)
    if start:
        for k, i in idx.items():
            if k in start:
                pos[i], old_z[i], fixed[i] = start[k][:2], start[k][2], True
        if fixed.all():
            return np.column_stack([pos, old_z])
        for a, b in E:
            for x, y in ((a, b), (b, a)):
                if not fixed[x] and fixed[y]:
                    pos[x] = pos[y] + rng.normal(0, 0.03, 2)
    deg = np.bincount(E.ravel(), minlength=n).astype(float) if len(E) else np.zeros(n)
    w = (0.04 / np.sqrt(np.maximum(1, np.maximum(deg[E[:, 0]], deg[E[:, 1]]))))[:, None] if len(E) else None
    k_rep = 0.012 / max(n, 1)
    M = min(n - 1, 96)
    scale = max(n - 1, 1) / max(M, 1)
    for it in range(iters):
        heat = 1 - it / iters
        if M > 0:
            other = rng.integers(0, n, (n, M))
            d = pos[:, None, :] - pos[other]
            dist2 = (d ** 2).sum(-1) + 0.0025
            f = (d / dist2[..., None]).sum(1) * k_rep * scale
        else:
            f = np.zeros_like(pos)
        if len(E):
            de = (pos[E[:, 1]] - pos[E[:, 0]]) * w
            np.add.at(f, E[:, 0], de)
            np.add.at(f, E[:, 1], -de)
        f += (anchor - pos) * 0.03
        r = _inside(pos)
        out = r > 0.9
        if out.any():
            toward = np.array([CX, CY]) - pos
            f[out] += toward[out] * (r[out] - 0.9)[:, None] * 0.6
        step = np.clip(f, -0.03, 0.03) * (0.3 + heat)
        step[fixed] = 0.0
        pos += step
    r = np.clip(_inside(pos), 0, 1)
    z = rng.uniform(-1, 1, n) * RZ * 0.8 * np.sqrt(1 - r ** 2 * 0.85)
    z[fixed] = old_z[fixed]
    return np.column_stack([pos, z])


def brain_shell(count=2600, seed=5):
    import numpy as np
    rng = np.random.default_rng(seed)
    u = rng.normal(size=(int(count * 0.8), 3))
    u /= np.linalg.norm(u, axis=1, keepdims=True)
    x = u[:, 0] * RX
    y = np.where(u[:, 1] > 0, u[:, 1] * RY_TOP, u[:, 1] * _bottom(x))
    z = u[:, 2] * RZ
    fold = 0.5 + 0.5 * np.sin(8.5 * x + 4.5 * np.sin(4.2 * y + 2.0 * z) + 3.0 * np.cos(4.8 * z))
    fissure = np.abs(z) < 0.035 * RZ * 4 * (u[:, 1] > 0.2)
    lateral = np.abs(y - (-0.05 + 0.32 * (x - 0.25))) < 0.03
    fold = np.where(fissure | lateral, 0.0, fold)
    wob = 1 + 0.04 * fold
    cer = np.column_stack([CX + x * wob, CY + y * wob, z * wob])
    m = int(count * 0.14)
    v = rng.normal(size=(m, 3))
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    cb = np.column_stack([-0.6 + v[:, 0] * 0.3, -0.42 + v[:, 1] * 0.18, v[:, 2] * 0.42])
    cb_fold = 0.5 + 0.5 * np.sin(v[:, 1] * 26)
    k = count - len(cer) - m
    a = rng.uniform(0, 2 * np.pi, k)
    h = rng.uniform(0, 1, k)
    stem = np.column_stack([-0.28 - h * 0.12 + np.cos(a) * 0.09, -0.32 - h * 0.5, np.sin(a) * 0.1])
    normals = np.concatenate([u, v, np.column_stack([np.cos(a), np.zeros(k), np.sin(a)])])
    return np.concatenate([cer, cb, stem]), np.concatenate([fold, cb_fold, np.full(k, 0.55)]), normals


def _poly(xs, ys):
    import numpy as np
    n = len(xs)
    try:
        poly = QPolygonF()
        poly.resize(n)
        if n:
            ptr = poly.data()
            ptr.setsize(n * 16)
            a = np.frombuffer(ptr, dtype=np.float64).reshape(n, 2)
            a[:, 0] = xs
            a[:, 1] = ys
        return poly
    except Exception:
        return QPolygonF([QPointF(float(a), float(b)) for a, b in zip(xs, ys)])


_CAT_KEYS = list(CATS)
_CAT_INDEX = {k: i for i, k in enumerate(_CAT_KEYS)}


def _sprite(rgb, size=64):
    px = QPixmap(size, size)
    px.fill(Qt.GlobalColor.transparent)
    g = QPainter(px)
    g.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = size / 2
    grad = QRadialGradient(QPointF(c, c), c)
    grad.setColorAt(0.0, QColor(255, 255, 255, 255))
    grad.setColorAt(0.12, QColor(255, 255, 255, 230))
    grad.setColorAt(0.25, QColor(*rgb, 220))
    grad.setColorAt(0.55, QColor(*rgb, 60))
    grad.setColorAt(1.0, QColor(*rgb, 0))
    g.setPen(Qt.PenStyle.NoPen)
    g.setBrush(grad)
    g.drawEllipse(QPointF(c, c), c, c)
    g.end()
    return px


class BrainGraph(QWidget):
    note_clicked = pyqtSignal(str)
    loaded = pyqtSignal()
    _data = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(260)
        self.nodes, self.edges, self.names, self.pos = {}, [], [], None
        self.neigh, self.deg, self.phase = {}, {}, {}
        self.hover = self.selected = None
        self.query = ""
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.yaw_user, self.pitch_user = 0.0, 0.12
        self._press = None
        self._pts = None
        try:
            import motion as _motion
            self._motion = _motion
            self._tilt = _motion.Springs(self, self._tilted, {"p": 0.02})
            self._tilt.add("p", 0.12, 0.40, 0.0, scale=0.02)
        except Exception:
            self._motion = self._tilt = None
        self._last_drag = 0.0
        self._sway0 = 0.0
        self._proj: dict = {}
        self.pulses: list = []
        self._loading = False
        self._grid = None
        self._t0 = time.time()
        self._sprites = {k: _sprite(_col(k)) for k in CATS}
        self._make_atlas()
        self.shell, self.fold, self.normals = brain_shell()
        self.loaded.connect(self.update)
        self._data.connect(self._apply)
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._tick)
        self._tmr.start(33)
        self._reload_tmr = QTimer(self)
        self._reload_tmr.timeout.connect(lambda: self.reload() if self.isVisible() else None)
        self._reload_tmr.start(60000)

    def reload(self):
        if self._loading:
            return
        self._loading = True
        self._load_t0 = time.time()
        self.update()

        def run():
            try:
                nodes, edges = load_vault()
                names = sorted(nodes)
                if self.pos is not None and names == self.names:
                    pos = self.pos
                elif self.pos is not None and self.names:
                    old = {n: self.pos[i] for i, n in enumerate(self.names)}
                    pos = layout(names, [nodes[n]["cat"] for n in names], edges, iters=60, start=old)
                else:
                    pos = layout(names, [nodes[n]["cat"] for n in names], edges)
                neigh = {n: set() for n in names}
                for a, b in edges:
                    neigh[a].add(b)
                    neigh[b].add(a)
                self._data.emit((nodes, edges, names, pos, neigh))
            except Exception as e:
                print(f"[Memory] couldn't load the brain view: {e}")
                self._loading = False
        threading.Thread(target=run, daemon=True, name="memory-load").start()

    def _apply(self, data):
        nodes, edges, names, pos, neigh = data
        self.phase = {n: self.phase.get(n, random.random() * 6.28) for n in names}
        self.nodes, self.edges, self.names, self.pos = nodes, edges, names, pos
        self.neigh = neigh
        self.deg = {n: len(neigh[n]) for n in names}
        self.pulses = [p for p in self.pulses if p[0] in nodes and p[1] in nodes]
        if self.selected not in nodes:
            self.selected = None
        if self.hover not in nodes:
            self.hover = None
        self._arrays()
        self._loading = False
        self.loaded.emit()

    def _arrays(self):
        import numpy as np
        names, nodes = self.names, self.nodes
        self._idx = idx = {n: i for i, n in enumerate(names)}
        self._rad0 = np.array([self._radius(n) for n in names], float)
        self._cati = np.array([_CAT_INDEX.get(nodes[n]["cat"], 0) for n in names], int)
        self._mt = np.array([nodes[n]["mtime"] for n in names], float)
        self._ph = np.array([self.phase[n] for n in names], float)
        pairs = [(idx[a], idx[b]) for a, b in self.edges if a in idx and b in idx]
        E = np.array(pairs, int).reshape(-1, 2)
        self._EI, self._EJ = E[:, 0].copy(), E[:, 1].copy()
        self._ecat = self._cati[self._EI] if len(E) else np.zeros(0, int)
        self._edge_names = [(a, b) for a, b in self.edges if a in idx and b in idx]
        self._idle_labels = sorted((n for n in names if self.deg[n] >= 6 and nodes[n]["cat"] not in ("Daily", "Review")),
                                   key=lambda m: -self.deg[m])[:9]
        self._present = {nodes[n]["cat"] for n in names}
        self._recent_at = 0.0
        self._match_k = None

    def _make_atlas(self):
        px = QPixmap(68 * len(_CAT_KEYS), 64)
        px.fill(Qt.GlobalColor.transparent)
        g = QPainter(px)
        for k, key in enumerate(_CAT_KEYS):
            g.drawPixmap(68 * k, 0, self._sprites[key])
        g.end()
        self._atlas = px
        self._atlas_src = [QRectF(68 * k, 0, 64, 64) for k in range(len(_CAT_KEYS))]

    def _matches(self, q):
        if self._match_k != (q, id(self.names)):
            self._match = {n for n in self.names if q in n.lower()} if q else set()
            self._match_k = (q, id(self.names))
        return self._match

    def _draw_edges(self, snap):
        try:
            import numpy as np
            nx, ny, nz, focus, q, match, w, h, key, EI, EJ, ecat, fi, mm = snap
            if len(nx) != len(mm):
                return
            depth = (nz + 1) / 2
            m = 40
            on = (nx > -m) & (nx < w + m) & (ny > -m) & (ny < h + m)
            keep = on[EI] | on[EJ]
            if fi is not None:
                keep &= (EI != fi) & (EJ != fi)
            ks = np.nonzero(keep)[0]
            I, J = EI[ks], EJ[ks]
            if focus:
                dim = np.ones(len(ks), bool)
            elif q:
                dim = ~(mm[I] | mm[J])
            else:
                dim = np.zeros(len(ks), bool)
            dd = 0.45 + 0.55 * np.minimum(depth[I], depth[J])
            alpha = (np.where(dim, 8, 34) * dd).astype(int) // 12 * 12
            bucket = ecat[ks] * 1000 + alpha
            dpr = float(getattr(self, "_dpr", 1.0) or 1.0)
            img = QImage(max(1, int(w * dpr)), max(1, int(h * dpr)), QImage.Format.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            img.fill(Qt.GlobalColor.transparent)
            g = QPainter(img)
            if len(ks) <= self.SMOOTH_MAX:
                g.setRenderHint(QPainter.RenderHint.Antialiasing)
            if len(ks):
                keys, first = np.unique(bucket, return_index=True)
                for b in keys[np.argsort(first)]:
                    sel = bucket == b
                    cat, a = _CAT_KEYS[int(b) // 1000], int(b) % 1000
                    xs = np.empty(2 * int(sel.sum()))
                    ys = np.empty_like(xs)
                    xs[0::2], xs[1::2] = nx[I[sel]], nx[J[sel]]
                    ys[0::2], ys[1::2] = ny[I[sel]], ny[J[sel]]
                    pen = QPen(QColor(*_col(cat), min(255, int(max(a, 6) * 1.35))), 0)
                    pen.setCosmetic(True)
                    g.setPen(pen)
                    for k in range(0, len(xs), 2 * self.LINE_BATCH):
                        g.drawLines(_poly(xs[k:k + 2 * self.LINE_BATCH], ys[k:k + 2 * self.LINE_BATCH]))
                        time.sleep(0)
            g.end()
            self._edge_img, self._edge_key = img, key
        except Exception as e:
            print(f"[Memory] threads layer: {e}")
        finally:
            self._edge_busy = False

    def _angles(self, t):
        return self.yaw_user, self.pitch_user

    def _project(self, P, t):
        yaw, pitch = self._angles(t)
        cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
        x = P[:, 0] * cy + P[:, 2] * sy
        z = -P[:, 0] * sy + P[:, 2] * cy
        y = P[:, 1] * cp - z * sp
        z = P[:, 1] * sp + z * cp
        persp = 3.2 / (3.2 - z)
        s = min(self.width() / 2.35, self.height() / 2.05) * self.zoom
        sx = self.width() / 2 + self.pan.x() + x * s * persp
        syy = self.height() / 2 - 4 + self.pan.y() - (y + 0.1) * s * persp
        return sx, syy, z, persp

    def _radius(self, n):
        return 2.4 + 1.25 * math.sqrt(self.deg.get(n, 0)) + (1.0 if self.nodes[n]["cat"] == "Core" else 0)

    def _hit(self, p: QPointF):
        if self._pts is None:
            return None
        import numpy as np
        names, x, y, r = self._pts
        if not len(names):
            return None
        d = (x - p.x()) ** 2 + (y - p.y()) ** 2
        ok = d < (r + 5) ** 2
        if not ok.any():
            return None
        return names[int(np.where(ok, d, 1e18).argmin())]

    def _tick(self):
        if not self.isVisible():
            return
        if self.edges and random.random() < 0.55:
            now = time.time()
            if now - getattr(self, "_recent_at", 0.0) > 2.0:
                import numpy as np
                self._recent_at = now
                if getattr(self, "_EI", None) is not None and len(self._EI):
                    fresh = np.maximum(self._mt[self._EI], self._mt[self._EJ]) > now - 900
                    self._recent = [self._edge_names[k] for k in np.nonzero(fresh)[0]]
                else:
                    self._recent = []
            recent = getattr(self, "_recent", [])
            e = random.choice(recent) if recent and random.random() < 0.5 else random.choice(self.edges)
            a, b = e if random.random() < 0.5 else (e[1], e[0])
            self.pulses.append([a, b, 0.0, 0.5 + random.random() * 0.9])
        for p in self.pulses:
            p[2] += 0.03 * p[3]
        self.pulses = [p for p in self.pulses if p[2] < 1.0][-70:]
        self.update()

    SMOOTH_MAX = 4000
    LINE_BATCH = 150
    MIN_ZOOM, MAX_ZOOM = 0.9, 4.0
    TILT = 0.9

    def _pan_limit(self, zoom=None):
        z = self.zoom if zoom is None else zoom
        s = min(self.width() / 2.35, self.height() / 2.05) * z
        half_w, half_h = 1.0 * s, 0.8 * s
        return max(0.0, half_w - self.width() / 2 + 30), max(0.0, half_h - self.height() / 2 + 30)

    def _clamp_pan(self, pan):
        lx, ly = self._pan_limit()
        return QPointF(max(-lx, min(lx, pan.x())), max(-ly, min(ly, pan.y())))

    def wheelEvent(self, e):
        old = self.zoom
        self.zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, self.zoom * (1.12 if e.angleDelta().y() > 0 else 1 / 1.12)))
        if self.zoom == old:
            return
        c = QPointF(self.width() / 2, self.height() / 2 - 4) + self.pan
        self.pan = self._clamp_pan(self.pan + (e.position() - c) * (1 - self.zoom / old))
        self.update()

    def _stretch_tilt(self, raw):
        lim = self.TILT
        if abs(raw) <= lim or self._motion is None:
            return max(-lim, min(lim, raw))
        over = abs(raw) - lim
        return math.copysign(lim + self._motion.rubber(over, 0.3), raw)

    def _tilted(self):
        if self._tilt is not None and self._press is None:
            self.pitch_user = self._tilt.value("p")
            self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if self._tilt is not None and self._tilt.moving():
                self._tilt.jump("p", self.pitch_user)
            t = time.time() - self._t0
            yaw, pitch = self._angles(t)
            self._press = (e.position(), yaw, pitch, False)

    def mouseMoveEvent(self, e):
        if self._press and e.buttons() & Qt.MouseButton.LeftButton:
            start, yaw0, pitch0, moved = self._press
            dx, dy = e.position().x() - start.x(), e.position().y() - start.y()
            if moved or abs(dx) + abs(dy) > 4:
                self._press = (start, yaw0, pitch0, True)
                self.yaw_user = yaw0 + dx * 0.008
                self.pitch_user = self._stretch_tilt(pitch0 + dy * 0.006)
                self._last_drag = time.time()
                self._sway0 = time.time() - self._t0
                self.update()
        else:
            h = self._hit(e.position())
            self.setCursor(Qt.CursorShape.PointingHandCursor if h else Qt.CursorShape.OpenHandCursor)
            if h != self.hover:
                self.hover = h
                self.update()

    def mouseReleaseEvent(self, e):
        if self._press and not self._press[3]:
            n = self._hit(e.position())
            if n:
                self.selected = n
                self.note_clicked.emit(n)
        elif self._press:
            self._last_drag = time.time()
            self._sway0 = time.time() - self._t0
        self._press = None
        if abs(self.pitch_user) > self.TILT + 1e-6:
            if self._tilt is not None:
                self._tilt.run("p", self.pitch_user, math.copysign(self.TILT, self.pitch_user))
            else:
                self.pitch_user = math.copysign(self.TILT, self.pitch_user)

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def retheme(self):
        self._sprites = {k: _sprite(_col(k)) for k in CATS}
        self._make_atlas()
        self._edge_key = None
        self._edge_at = 0.0
        self.update()

    def focus_note(self, name):
        self.selected = name
        self.update()

    def center_on(self, name):
        self.focus_note(name)

    def colour(self, name):
        return _col(self.nodes[name]["cat"])

    def _grid_px(self):
        px = QPixmap(self.size())
        px.fill(QColor(PANEL))
        g = QPainter(px)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        g.end()
        return px

    def resizeEvent(self, e):
        self._grid = None
        super().resizeEvent(e)
        self.pan = self._clamp_pan(self.pan)

    def paintEvent(self, _):
        import numpy as np
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._grid is None or self._grid.size() != self.size():
            self._grid = self._grid_px()
        p.drawPixmap(0, 0, self._grid)
        t = time.time() - self._t0
        now = time.time()

        breathe = 1 + 0.012 * math.sin(t * 0.9)
        sx, sy, sz, _ = self._project(self.shell * breathe, t)
        _, _, nzv, _ = self._project(self.normals, t)
        rim = 1 - np.abs(nzv)
        depth = (sz + 1) / 2
        bright = (0.2 + 0.8 * self.fold) * (0.45 + 0.55 * depth) + rim ** 3 * 0.75
        level = np.clip(bright * 4.4, 0, 4.99).astype(int)
        for lv, (alpha, w) in enumerate(((14, 1.1), (34, 1.3), (62, 1.6), (100, 1.9), (160, 2.1))):
            m = level == lv
            if not m.any():
                continue
            p.setPen(QPen(QColor(110, 210, 255, alpha), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPoints(_poly(sx[m], sy[m]))

        if self.pos is None or not self.names:
            if self._loading:
                try:
                    import skeleton
                    skeleton.paint_loading(p, QRectF(self.rect()), getattr(self, "_load_t0", 0.0))
                except Exception:
                    p.setPen(QColor(DIM))
                    p.setFont(QFont("Segoe UI", 10))
                    p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Reading his memory…")
                QTimer.singleShot(33, self.update)
            else:
                p.setPen(QColor(DIM))
                p.setFont(QFont("Segoe UI", 10))
                p.drawText(self.rect().adjusted(0, 0, 0, -20),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, "No memories found yet.")
            p.end()
            return

        if getattr(self, "_rad0", None) is None or len(self._rad0) != len(self.names):
            self._arrays()
        idx = self._idx
        P = self.pos.copy()
        ph = self._ph
        P[:, 0] += 0.01 * np.sin(t * 0.7 + ph)
        P[:, 1] += 0.01 * np.cos(t * 0.6 + ph * 1.3)
        nx, ny, nz, npersp = self._project(P, t)
        ndepth = (nz + 1) / 2
        pt = lambda n: QPointF(float(nx[idx[n]]), float(ny[idx[n]]))
        q = self.query.lower().strip()
        match = self._matches(q)
        focus = self.hover or self.selected
        if focus not in idx:
            focus = None
        lit = ({focus} | self.neigh.get(focus, set())) if focus else set()
        mm = np.zeros(len(self.names), bool)
        if match:
            mm[[idx[n] for n in match]] = True

        key = (focus, q, self.width(), self.height())
        view = (self.yaw_user, self.pitch_user, self.zoom, self.pan.x(), self.pan.y())
        if view != getattr(self, "_view_last", None):
            self._view_last, self._view_at = view, time.time()
        gap = 0.066 if time.time() - getattr(self, "_view_at", 0.0) < 0.6 else 0.25
        if not getattr(self, "_edge_busy", False) and self.edges and \
                (time.time() - getattr(self, "_edge_at", 0.0) > gap or key != getattr(self, "_edge_key", None)):
            self._edge_busy, self._edge_at = True, time.time()
            snap = (nx.copy(), ny.copy(), nz.copy(), focus, q, frozenset(match), self.width(), self.height(), key,
                    self._EI, self._EJ, self._ecat, idx.get(focus) if focus else None, mm.copy())
            threading.Thread(target=self._draw_edges, args=(snap,), daemon=True, name="memory-threads").start()
        img = getattr(self, "_edge_img", None)
        self._dpr = self.devicePixelRatioF()
        if img is not None and img.width() == max(1, int(self.width() * self._dpr)) and \
                img.height() == max(1, int(self.height() * self._dpr)):
            p.save()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(0, 0, self.width(), self.height()), img)
            p.restore()
        if focus:
            fi = idx[focus]
            for m in self.neigh.get(focus, ()):
                j = idx.get(m)
                if j is not None:
                    dd = 0.45 + 0.55 * min(ndepth[fi], ndepth[j])
                    p.setPen(QPen(QColor(*_col(self.nodes[m]["cat"]), max(int(170 * dd) // 12 * 12, 6)), 1.4))
                    p.drawLine(QLineF(pt(focus), pt(m)))

        for a, b, prog, _ in self.pulses:
            if a not in idx or b not in idx:
                continue
            pa, pb = pt(a), pt(b)
            x = pa.x() + (pb.x() - pa.x()) * prog
            y = pa.y() + (pb.y() - pa.y()) * prog
            dim = (q and not ({a, b} & match)) or (focus and focus not in (a, b))
            p.setOpacity((0.25 if dim else 0.95) * math.sin(prog * math.pi))
            p.drawPixmap(QRectF(x - 5, y - 5, 10, 10), self._sprites[self.nodes[a]["cat"]], QRectF(0, 0, 64, 64))
        p.setOpacity(1.0)

        r = self._rad0 * npersp * (0.85 + 0.15 * self.zoom)
        fresh = now - self._mt < 900
        dim = np.zeros(len(self.names), bool)
        if q:
            dim |= ~mm
        if focus:
            litm = np.zeros(len(self.names), bool)
            litm[[idx[n] for n in lit if n in idx]] = True
            dim |= ~litm
        pulse = 1 + np.where(fresh, 0.4 * (0.5 + 0.5 * np.sin(t * 4 + ph)), 0.07 * np.sin(t * 1.6 + ph))
        R = r * 3.2 * pulse
        op = np.where(dim, 0.28, 1.0) * (0.55 + 0.45 * ndepth)
        order = np.argsort(nz, kind="stable")
        F, src = QPainter.PixmapFragment.create, self._atlas_src
        frags = [F(QPointF(x, y), src[c], sc, sc, 0.0, o) for x, y, c, sc, o in
                 zip(nx[order].tolist(), ny[order].tolist(), self._cati[order].tolist(), (R[order] / 32).tolist(),
                     op[order].tolist())]
        p.drawPixmapFragments(frags, self._atlas)
        self._pts = (self.names, nx.copy(), ny.copy(), r)
        p.setOpacity(1.0)
        if self.selected in idx:
            rr = r[idx[self.selected]] + 7 + 1.5 * math.sin(t * 3)
            p.setPen(QPen(QColor(255, 255, 255, 210), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(pt(self.selected), rr, rr)

        if focus:
            labels = [focus] + sorted(self.neigh.get(focus, ()), key=lambda m: -self.deg[m])[:12]
        elif q:
            labels = sorted(match, key=lambda m: -self.deg[m])[:16]
        else:
            labels = self._idle_labels
        p.setFont(QFont("Segoe UI", 8))
        fm = p.fontMetrics()
        taken = []
        for n in labels:
            i = idx.get(n)
            if i is None:
                continue
            x, y, rn = float(nx[i]), float(ny[i]), float(r[i])
            text = n if len(n) <= 30 else n[:29] + "…"
            tw = fm.horizontalAdvance(text)
            rect = QRectF(x + rn + 6, y - 9, tw + 10, 17)
            if rect.right() > self.width() - 4:
                rect.moveRight(x - rn - 6)
            if n != focus and any(rect.intersects(o) for o in taken):
                rect.moveRight(x - rn - 6)
                if any(rect.intersects(o) for o in taken):
                    continue
            taken.append(rect)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(7, 11, 16, 170))
            p.drawRoundedRect(rect, 5, 5)
            p.setPen(QColor(255, 255, 255, 240) if n == focus else QColor(200, 215, 230, 200))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

        p.setFont(QFont("Segoe UI", 7))
        fm = p.fontMetrics()
        x = 12
        present = self._present
        for key, (col, label, _) in CATS.items():
            if label not in LEGEND or key not in present:
                continue
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*_col(key)))
            p.drawEllipse(QPointF(x + 4, self.height() - 14), 3.2, 3.2)
            p.setPen(QColor(DIM))
            p.drawText(QPointF(x + 11, self.height() - 10), label)
            x += 22 + fm.horizontalAdvance(label)
        p.end()
