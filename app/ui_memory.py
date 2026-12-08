"""MEMORY — Jarvis's second brain (your Obsidian vault) as a living map of what you're into.

Every note is a glowing dot, coloured by the interest it belongs to (Roblox, Chess, Music, Horror…) and bigger
the more it's connected. Every [[link]] is a faint thread. Notes that belong together pull into clusters —
one per interest, with the interest's hub glowing in the middle — so it reads like a map of countries.
Sparks run along the threads, and anything he learned in the last 15 minutes pulses.

Hover a dot: it and its connections light up. Click: read the note on the right (✕ closes the panel).
Drag: move around. Scroll: zoom. Double-click empty space: back to the whole map. Type: search.
The daily log, self-review, archive and category hubs are left out (they'd tie everything into one ball).
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import threading
import time
import urllib.parse

import memory_theme
from pathlib import Path

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QStackedWidget, QTextBrowser,
                             QVBoxLayout, QWidget)

# (Nov 3 redesign: the window's palette. CYAN is the one accent now — amber.)
BG, PANEL, PANEL2, BORDER = "#161615", "#161615", "#282826", "#2e2e2b"
TEXT, DIM, FAINT, CYAN = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6"
SURF = "#1f1f1d"
try:                                             # b372: in the Classic window (Window style): its navy and cyan
    import theme as _theme
    if not _theme.is_new():
        _C = _theme.CLASSIC
        BG, PANEL, PANEL2, BORDER, SURF = _C["bg"], _C["bg"], _C["surf2"], _C["line"], _C["surf"]
        TEXT, DIM, FAINT, CYAN = _C["text"], _C["dim"], _C["faint"], _C["acc"]
except Exception:
    pass

# the daily log / self-review / archive, and the category hubs ("Songs", "Artists"…) that link to hundreds of
# notes each, would tie everything into one ball — the interest hubs do the grouping instead
HIDDEN = {"Daily", "Review", "_Archive", ".obsidian", ".trash", "Hubs"}
# fallback colours when a note has no interest
FOLDER_COL = {"Music": (185, 140, 255), "YouTube": (255, 77, 109), "Games": (61, 255, 176), "Apps": (79, 180, 255),
              "Websites": (60, 215, 190), "Topics": (120, 200, 255), "People": (255, 190, 92),
              "Projects": (190, 255, 90), "Hubs": (225, 232, 240), "Core": (240, 248, 255)}
FOLDER_GROUP = {"Music": "Music", "Games": "Gaming", "YouTube": "YouTube", "Apps": "Apps", "Websites": "Websites",
                "Topics": "Topics", "People": "People", "Projects": "Projects"}


def _hex(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _interest_colours() -> dict:
    try:
        import brain_build
        return {n: _hex(c) for n, c in brain_build.COLOURS.items()}
    except Exception:
        return {}


def load_vault():
    """(nodes, edges). nodes: {name: {folder, group, hub, path, mtime, text}}."""
    import brain
    v = brain.vault()
    if not v:
        return {}, []
    v = Path(v)
    nodes = {}
    for p in v.rglob("*.md"):
        rel = p.relative_to(v)
        if rel.parts[0] in HIDDEN or rel.parts[0].startswith("."):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
            st = p.stat()
        except Exception:
            continue
        if not text.strip():
            continue
        folder = rel.parts[0] if len(rel.parts) > 1 else "Core"
        hub = folder in ("Interests", "Hubs") or folder == "Core"
        if folder == "Interests":
            group = p.stem
        else:
            m = re.search(r"^Interests:\s*\[\[([^\]|#]+)", text, re.M)
            group = m.group(1).strip() if m else FOLDER_GROUP.get(folder, "Core" if folder == "Core" else "Hubs")
            if folder == "Hubs":
                group = "Hubs"
        legend = group
        sub = rel.parts[1] if len(rel.parts) > 2 else ""
        if folder == "Music" and sub == "Songs":            # songs gather around their playlist
            m = re.search(r"^On:\s*\[\[([^\]|#]+)", text, re.M)
            group, legend = (f"♪ {m.group(1).strip()}" if m else "Music"), "Music"
        elif folder == "Music" and sub == "Playlists":
            group, legend, hub = f"♪ {p.stem}", "Music", True
        nodes[p.stem] = {"folder": folder, "group": group, "legend": legend, "hub": hub, "path": str(p),
                         "mtime": st.st_mtime, "text": text}
    low = {k.lower(): k for k in nodes}
    edges = set()
    for name, n in nodes.items():
        for target in re.findall(r"\[\[([^\]|#]+)", n["text"]):
            t = low.get(target.strip().lower())
            if t and t != name:
                edges.add(tuple(sorted((name, t))))
    return nodes, sorted(edges)


# ── layout ───────────────────────────────────────────────────────────────────────────────────────────────────
_CACHE = Path(__file__).resolve().parent / "config" / "memory_layout.json"


def layout(names, groups, hubs, edges, prev: dict | None = None, iters: int = 320):
    """2D positions: one cluster per interest (hubs pinned in the middle of theirs), linked notes pulled
    together, everything pushed apart just enough to read. Uses the previous layout as a starting point."""
    import numpy as np
    n = len(names)
    if n == 0:
        return np.zeros((0, 2), np.float32)
    rng = np.random.default_rng(11)
    idx = {k: i for i, k in enumerate(names)}
    sizes = {}
    for g in groups:
        sizes[g] = sizes.get(g, 0) + 1
    order = sorted(sizes, key=lambda g: -sizes[g])
    anchors = {}
    golden = math.pi * (3 - math.sqrt(5))
    for k, g in enumerate(order):                       # big clusters near the middle, small ones around
        r = 0.0 if k == 0 else 0.62 * math.sqrt(k) + 0.25
        anchors[g] = (r * math.cos(k * golden), r * math.sin(k * golden))
    anc = np.array([anchors[g] for g in groups], np.float32)
    spread = np.array([0.05 + 0.045 * math.sqrt(sizes[g]) ** 0.85 for g in groups], np.float32)[:, None]
    pos = anc + rng.normal(0, 1, (n, 2)).astype(np.float32) * spread * 0.6
    fresh = np.ones(n, bool)
    if prev:
        for name, i in idx.items():
            if name in prev:
                pos[i] = prev[name]
                fresh[i] = False
        if (~fresh).sum() > n * 0.8:
            iters = 70                                  # mostly known: just settle the new ones in
    hub = np.array([bool(h) for h in hubs])
    E = np.array([(idx[a], idx[b]) for a, b in edges if a in idx and b in idx], np.int64).reshape(-1, 2)
    deg = np.bincount(E.ravel(), minlength=n).astype(np.float32) if len(E) else np.zeros(n, np.float32)
    same = (np.array([groups[a] == groups[b] for a, b in E]) if len(E) else np.zeros(0, bool))
    k_len = np.where(same, 0.035, 0.12).astype(np.float32) if len(E) else None
    k_w = np.where(same, 0.10, 0.02).astype(np.float32) if len(E) else None
    rep = np.float32(0.00006 * (2000 / max(n, 200)) ** 0.5)
    M = min(n - 1, 96)                                  # repel against a random sample each step: n*M, not n*n
    scale = np.float32(max(n - 1, 1) / max(M, 1))
    for it in range(iters):
        heat = np.float32(1 - it / iters)
        f = np.zeros_like(pos)
        if M > 0:
            other = rng.integers(0, n, (n, M))
            d = pos[:, None, :] - pos[other]
            dist2 = (d * d).sum(-1) + np.float32(0.0004)
            f += (d / dist2[..., None]).sum(1) * rep * scale
        if len(E):
            de = pos[E[:, 1]] - pos[E[:, 0]]
            dl = np.sqrt((de * de).sum(-1)) + 1e-6
            pull = ((dl - k_len) * k_w / dl)[:, None] * de / np.sqrt(np.maximum(1, np.minimum(deg[E[:, 0]], deg[E[:, 1]])))[:, None]
            np.add.at(f, E[:, 0], pull)
            np.add.at(f, E[:, 1], -pull)
        f += (anc - pos) * np.float32(0.02)             # stay near your interest's patch
        f[hub] += (anc[hub] - pos[hub]) * np.float32(0.4)
        step = np.float32(0.012) * (np.float32(0.25) + heat)
        mag = np.sqrt((f * f).sum(-1, keepdims=True)) + 1e-9
        pos += f / mag * np.minimum(mag, step)
    pos -= np.median(pos, 0)
    pos /= max(float(np.percentile(np.abs(pos), 97)), 1e-6)   # a few strays mustn't shrink the whole map
    return np.clip(pos, -1.6, 1.6).astype(np.float32)


def _load_layout() -> dict:
    try:
        return {k: tuple(v) for k, v in json.loads(_CACHE.read_text(encoding="utf-8")).items()}
    except Exception:
        return {}


def _save_layout(names, pos):
    try:
        _CACHE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE.write_text(json.dumps({n: [round(float(p[0]), 4), round(float(p[1]), 4)]
                                      for n, p in zip(names, pos)}), encoding="utf-8")
    except Exception:
        pass


def _sprite(rgb, size=64, hot=0.12):
    """A glowing dot: white-hot centre fading out through the colour."""
    px = QPixmap(size, size)
    px.fill(Qt.GlobalColor.transparent)
    g = QPainter(px)
    g.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = size / 2
    grad = QRadialGradient(QPointF(c, c), c)
    grad.setColorAt(0.0, QColor(255, 255, 255, 255))
    grad.setColorAt(hot, QColor(255, 255, 255, 220))
    grad.setColorAt(hot + 0.12, QColor(*rgb, 235))
    grad.setColorAt(0.5, QColor(*rgb, 70))
    grad.setColorAt(1.0, QColor(*rgb, 0))
    g.setPen(Qt.PenStyle.NoPen)
    g.setBrush(grad)
    g.drawEllipse(QPointF(c, c), c, c)
    g.end()
    return px


class MemoryGraph(QWidget):
    note_clicked = pyqtSignal(str)
    loaded = pyqtSignal()
    _data = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(260)
        self.nodes, self.edges, self.names = {}, [], []
        self.pos = None
        self.neigh, self.deg, self.phase = {}, {}, {}
        self.hover = self.selected = None
        self.query = ""
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self._drag = None                       # (start point, pan at start, moved?)
        # Nov 16: the map stays on your memories ("you shouldn't be able to just go anywhere"). Dragging past the
        # edge of them stretches (the iOS rubber band) and a spring brings it back; you can't zoom out past the
        # whole map. While it springs back the cached picture is slid, like a drag (no heavy redraw every frame).
        self._gliding = False
        self._bbox = None                       # (id(pos), xmin, xmax, ymin, ymax) of the memories
        self._glide = None
        try:
            import motion as _motion
            self._motion = _motion
            self._glide = _motion.Springs(self, self._glided, {"x": 40.0, "y": 40.0})
            self._glide.add("x", 0.0, 0.42, 0.0, scale=100)   # (settled within a fifth of a pixel)
            self._glide.add("y", 0.0, 0.42, 0.0, scale=100)
        except Exception:
            self._motion = None
        self._static = None                     # cached picture of the whole map at the current view
        self._static_key = None
        self._screen = None                     # numpy (n, 3): x, y, radius on screen
        self.pulses: list = []
        self._loading = False
        self._t0 = time.time()
        self._cols = _interest_colours()
        self._shade: dict = {}
        self._sprites: dict = {}
        self.loaded.connect(self.update)
        self._data.connect(self._apply)
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._tick)
        self._tmr.start(33)
        self._reload_tmr = QTimer(self)
        self._reload_tmr.timeout.connect(lambda: self.reload() if self.isVisible() else None)
        self._reload_tmr.start(90000)

    # data -------------------------------------------------------------------------------------------------
    def colour(self, name):
        n = self.nodes[name]
        g = n["group"]
        if g.startswith("♪ "):                              # each playlist its own shade of violet / blue / pink
            c = self._shade.get(g)
            if c is None:
                import colorsys
                h = int(hashlib.md5(g.encode()).hexdigest()[:6], 16) / 0xFFFFFF
                r, gg, b = colorsys.hsv_to_rgb((0.55 + 0.38 * h) % 1.0, 0.5, 1.0)
                c = self._shade[g] = (int(r * 255), int(gg * 255), int(b * 255))
            return memory_theme.tint(c)
        return memory_theme.tint(self._cols.get(g) or FOLDER_COL.get(n["folder"]) or FOLDER_COL.get(g) or (200, 210, 225))

    def _sprite_for(self, rgb):
        s = self._sprites.get(rgb)
        if s is None:
            s = self._sprites[rgb] = _sprite(rgb)
        return s

    def reload(self):
        if self._loading:
            return
        self._loading = True
        self._load_t0 = time.time()                       # (for the "taking longer than expected" note)
        self.update()

        def run():
            try:
                nodes, edges = load_vault()
                names = sorted(nodes)
                key = hashlib.md5(("\n".join(names) + "|" + "\n".join(a + ">" + b for a, b in edges)).encode()).hexdigest()
                if names == self.names and edges == self.edges and self.pos is not None:
                    pos = self.pos
                else:
                    prev = {n: tuple(self.pos[i]) for i, n in enumerate(self.names)} if self.pos is not None else _load_layout()
                    pos = layout(names, [nodes[n]["group"] for n in names], [nodes[n]["hub"] for n in names],
                                 edges, prev)
                    _save_layout(names, pos)
                neigh = {n: set() for n in names}
                for a, b in edges:
                    neigh[a].add(b)
                    neigh[b].add(a)
                self._data.emit((nodes, edges, names, pos, neigh, key))   # hand over to the window's thread
            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"[Memory] couldn't load the second brain: {e}")
                self._loading = False
        threading.Thread(target=run, daemon=True, name="memory-load").start()

    def _apply(self, data):
        nodes, edges, names, pos, neigh, _key = data
        self.phase = {n: self.phase.get(n, random.random() * 6.28) for n in names}
        self.nodes, self.edges, self.names, self.pos = nodes, edges, names, pos
        self.neigh = neigh
        self.deg = {n: len(neigh[n]) for n in names}
        self._idx = {n: i for i, n in enumerate(names)}
        self.pulses = [p for p in self.pulses if p[0] in nodes and p[1] in nodes]
        if self.selected not in nodes:
            self.selected = None
        if self.hover not in nodes:
            self.hover = None
        self._static = None
        self._loading = False
        self.loaded.emit()

    # view -------------------------------------------------------------------------------------------------
    # Nov 17 (owner, with a screenshot: "i cant even see my entire memory"): the normal view used a fixed size
    # (46% of the window per layout unit), so a spread-out map ran off the edges, and since the border change you
    # couldn't zoom out to see the rest. Now the normal view is FITTED: the whole map, centred, with room for the
    # dots and their names, whatever shape the map or the window is.
    FIT_MARGIN = 38                                     # px kept clear round the edge (dot glow + names)

    def _fit(self):
        """(scale at zoom 1, centre of the map in layout units)"""
        b = self._box()
        w, h = max(1, self.width()), max(1, self.height())
        if b is None:
            return min(w, h) * 0.46, 0.0, 0.0
        x0, x1, y0, y1 = b
        m = self.FIT_MARGIN
        bw, bh = max(1e-3, x1 - x0), max(1e-3, y1 - y0)
        s = max(10.0, min((w - 2 * m) / bw, (h - 2 * m) / bh))
        return s, (x0 + x1) / 2, (y0 + y1) / 2

    def _scale(self):
        return self._fit()[0] * self.zoom

    def _to_screen(self, P):
        f, cx, cy = self._fit()
        s = f * self.zoom
        return (self.width() / 2 + self.pan.x() + (P[:, 0] - cx) * s,
                self.height() / 2 + self.pan.y() + (P[:, 1] - cy) * s)

    def _radius(self, n):
        node = self.nodes[n]
        base = 1.6 + 1.1 * math.sqrt(self.deg.get(n, 0))
        if node["folder"] == "Interests":
            base = max(base, 9.0)
        elif node["hub"]:
            base = max(base, 5.0)
        return min(base, 22.0) * (0.75 + 0.25 * min(self.zoom, 3.0))

    def center_on(self, name):
        if self.pos is None or name not in self._idx:
            return
        p = self.pos[self._idx[name]]
        self.zoom = max(self.zoom, 2.2)
        f, cx, cy = self._fit()
        s = f * self.zoom
        self.pan = self._clamped(QPointF(-(p[0] - cx) * s, -(p[1] - cy) * s), stretch=False)
        self._static = None
        self.update()

    def focus_note(self, name):
        self.selected = name
        self.update()

    def retheme(self):
        """Colours changed (◐ button): redraw the cached picture."""
        self._static = None
        self.update()

    def query_hits(self, q: str) -> list:
        """Notes that light up for what's typed in the search box (the meaning view adds meaning matches)."""
        return [n for n in self.names if q in n.lower()][:400]

    # input ------------------------------------------------------------------------------------------------
    # keeping the view on the memories (Nov 16) ---------------------------------------------------------------
    # Nov 17 (owner): "the auto correct shouldnt be there make it just only allow you to zoom OUT towards the middle
    # so it naturally goes back to normal not snappy corrections and just make borders for the map view". So: the
    # normal view (zoom 1, the whole map) is the border. Zoomed in, you can move around inside it but never past
    # it (no stretching, no gliding back); zooming out always heads for the middle and lands on the normal view.
    MIN_ZOOM = 1.0

    def _box(self):
        if self.pos is None or not len(self.pos):
            return None
        if self._bbox is None or self._bbox[0] != id(self.pos):
            P = self.pos
            self._bbox = (id(self.pos), float(P[:, 0].min()), float(P[:, 0].max()), float(P[:, 1].min()),
                          float(P[:, 1].max()))
        return self._bbox[1:]

    def _pan_limits(self, zoom=None):
        """The border: the window can show only what the normal view (zoom 1) shows, enlarged. So at zoom z the
        map can move at most (z - 1) x half the window each way; at zoom 1 it can't move at all."""
        z = self.zoom if zoom is None else zoom
        ex, ey = max(0.0, (z - 1.0) * self.width() / 2), max(0.0, (z - 1.0) * self.height() / 2)
        return -ex, ex, -ey, ey

    def _clamped(self, pan, stretch=False):
        """pan kept inside the limits; past them it follows less and less (rubber band), or not at all."""
        lim = self._pan_limits()
        if lim is None:
            return pan
        lx, hx, ly, hy = lim

        def one(v, lo, hi, d):
            if lo <= v <= hi:
                return v
            edge = lo if v < lo else hi
            if not stretch or self._motion is None:
                return edge
            return edge + self._motion.rubber(v - edge, d)
        return QPointF(one(pan.x(), lx, hx, max(1.0, self.width())), one(pan.y(), ly, hy, max(1.0, self.height())))

    def _glided(self):
        if not self._gliding:
            return
        self.pan = QPointF(self._glide.value("x"), self._glide.value("y"))
        if not self._glide.moving():
            self._gliding = False
            self._static = None                          # stopped: redrawn sharp once, here
        self.update()

    def wheelEvent(self, e):
        old = self.zoom
        self.zoom = max(self.MIN_ZOOM, min(12.0, self.zoom * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15)))
        if abs(self.zoom - 1.0) < 1e-3:
            self.zoom = 1.0                               # (lands exactly on the normal view, not 1.0000000002)
        if self.zoom == old:
            return
        if self.zoom > old:                               # in: toward the mouse (it stays inside the border)
            c = QPointF(self.width() / 2, self.height() / 2) + self.pan
            m = e.position()
            self.pan = self._clamped(self.pan + (m - c) * (1 - self.zoom / old))
        else:                                             # out: toward the middle, landing on the normal view
            k = (self.zoom - 1.0) / (old - 1.0) if old > 1.0 else 0.0
            self.pan = self._clamped(self.pan * k) if self.zoom > 1.0 else QPointF(0, 0)
        # While you're scrolling, the last picture is just stretched (instant); it's redrawn sharp once you
        # stop. (Redrawing the whole map on every scroll tick, ~50-60 ms each, is what made zooming lag.)
        self._zoom_until = time.time() + 0.11
        QTimer.singleShot(120, self._zoom_settle)
        self.update()
        if self._gliding:                                 # (zooming takes over from a spring back)
            self._gliding = False
            self._static = None

    def _grid_tile(self):
        tile = getattr(self, "_tile", None)
        if tile is None:
            tile = QPixmap(22, 22)
            tile.fill(Qt.GlobalColor.transparent)
            q = QPainter(tile)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(120, 160, 200, 16))
            q.drawEllipse(QPointF(0.8, 0.8), 0.8, 0.8)
            q.end()
            self._tile = tile
        return tile

    def _draw_threads(self, g, sx, sy, vis):
        """The faint threads, grouped by colour and drawn in one go per colour."""
        idx = self._idx
        groups: dict = {}
        for a, b in self.edges:
            i, j = idx[a], idx[b]
            if not (vis[i] or vis[j]):
                continue
            key = self.colour(a) if self.nodes[a]["group"] == self.nodes[b]["group"] else None
            groups.setdefault(key, []).append(QLineF(float(sx[i]), float(sy[i]), float(sx[j]), float(sy[j])))
        for key, lines in groups.items():
            g.setPen(QPen(QColor(*key, 30) if key else QColor(150, 170, 195, 18 if len(self.edges) > 3000 else 26), 0.7))
            g.drawLines(lines)

    def _view_key(self):
        return (self.width(), self.height(), (round(self.pan.x(), 1), round(self.pan.y(), 1)), self.zoom, id(self.pos),
                memory_theme.version())

    def _hi_pixmap(self, w: int, h: int) -> QPixmap:
        """Dec 7 (b371, owner: the memory lines "look like crap" on his laptop): on a scaled screen (125%, 150%)
        the map was drawn at the small size and then stretched, so the thin lines broke into dots. The pictures
        are made at the screen's real pixel size now (the drawing code is the same: Qt maps it)."""
        try:
            dpr = max(1.0, float(self.devicePixelRatioF()))
        except Exception:
            dpr = 1.0
        px = QPixmap(max(1, int(round(w * dpr))), max(1, int(round(h * dpr))))
        px.setDevicePixelRatio(dpr)
        return px

    def _render_edges(self):
        """The threads alone, for the current view (redrawn when you stop zooming)."""
        w, h = max(1, self.width()), max(1, self.height())
        px = self._hi_pixmap(w, h)
        px.fill(Qt.GlobalColor.transparent)
        if self.pos is not None and self.names:
            g = QPainter(px)
            g.setRenderHint(QPainter.RenderHint.Antialiasing)
            sx, sy = self._to_screen(self.pos)
            vis = (sx > -40) & (sx < w + 40) & (sy > -40) & (sy < h + 40)
            self._draw_threads(g, sx, sy, vis)
            g.end()
        self._edges_px, self._edges_k = px, self._view_key()

    def _paint_edge_layer(self, g):
        """Draw the threads layer, stretched from the zoom / pan it was drawn at to the current one."""
        px, k = getattr(self, "_edges_px", None), getattr(self, "_edges_k", None)
        if px is None or not k or k[0] != self.width() or k[1] != self.height() or k[4] != id(self.pos):
            return
        (ox, oy), z0 = k[2], k[3]
        if (ox, oy) == (round(self.pan.x(), 1), round(self.pan.y(), 1)) and z0 == self.zoom:
            g.drawPixmap(QPointF(0, 0), px)
            return
        c = QPointF(self.width() / 2, self.height() / 2)
        g.save()
        g.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        g.translate(c + self.pan)
        g.scale(self.zoom / z0, self.zoom / z0)
        g.translate(-(c + QPointF(ox, oy)))
        g.drawPixmap(QPointF(0, 0), px)
        g.restore()

    def _zooming(self) -> bool:
        return time.time() < getattr(self, "_zoom_until", 0.0)

    def _zoom_settle(self):
        if time.time() >= getattr(self, "_zoom_until", 0.0):
            self._static = None                          # redraw with sharp threads
            self.update()

    # the whole map, drawn once at the "fit" zoom: fills the edges straight away while you zoom out or drag
    # (the sharp picture only covers what was on screen when it was drawn)
    def _world_key(self):
        return (self.width(), self.height(), id(self.pos), memory_theme.version())

    def _build_world(self):
        if self.pos is None or not self.names or getattr(self, "_world_k", None) == self._world_key():
            return
        if self._zooming() or (self._drag and self._drag[2]):
            QTimer.singleShot(400, self._build_world)            # busy: try again in a moment
            return
        saved = (self.zoom, QPointF(self.pan), self._screen)
        try:
            self.zoom, self.pan = 1.0, QPointF(0, 0)
            self._world = self._render_static(scale=1.5, bg=False)
            self._world_k = self._world_key()
        finally:
            self.zoom, self.pan, self._screen = saved

    def _draw_world(self, p, pan):
        """The whole-map layer, placed for the current zoom and the given pan."""
        world = getattr(self, "_world", None)
        if world is None or getattr(self, "_world_k", None) != self._world_key():
            return False
        c = QPointF(self.width() / 2, self.height() / 2)
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(c + pan)
        p.scale(self.zoom, self.zoom)
        p.translate(-c)
        p.scale(1 / 1.5, 1 / 1.5)
        p.drawPixmap(QPointF(0, 0), world)
        p.restore()
        return True

    def _on_legend_btn(self, pos) -> bool:
        b = getattr(self, "_legend_btn", None)
        return bool(b is not None and b.contains(pos))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._on_legend_btn(e.position()):
            type(self).legend_open = not self.legend_open    # (stays how you left it while Jarvis is running)
            self.update()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            if self._gliding:                            # caught while springing back: carry on from there
                self._gliding = False
            self._drag = (e.position(), QPointF(self.pan), False)

    def mouseMoveEvent(self, e):
        if self._drag and e.buttons() & Qt.MouseButton.LeftButton:
            start, pan0, moved = self._drag
            d = e.position() - start
            if moved or abs(d.x()) + abs(d.y()) > 4:
                self._drag = (start, pan0, True)
                self.pan = self._clamped(pan0 + d)        # stops at the border (Nov 17: no stretching)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()
        else:
            on_btn = self._on_legend_btn(e.position())
            if on_btn != getattr(self, "_legend_hover", False):
                self._legend_hover = on_btn
                self.update()
            if on_btn:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                if self.hover is not None:
                    self.hover = None
                    self.update()
                return
            h = self._hit(e.position())
            self.setCursor(Qt.CursorShape.PointingHandCursor if h else Qt.CursorShape.OpenHandCursor)
            if h != self.hover:                          # (only redrawn when what's under the mouse changes:
                self.hover = h                           #  it was redrawn on every mouse move)
                self.update()

    def mouseReleaseEvent(self, e):
        if self._drag:
            start, pan0, moved = self._drag
            if moved:
                self._drag = None
                self._static = None                     # re-draw sharp at the new spot
            else:
                n = self._hit(e.position())
                if n:
                    self.selected = n
                    self.note_clicked.emit(n)
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()

    def mouseDoubleClickEvent(self, e):
        if not self._hit(e.position()):
            self.zoom, self.pan = 1.0, QPointF(0, 0)
            self._static = None
            self.update()

    def leaveEvent(self, e):
        self.hover = None
        self._legend_hover = False
        self.update()

    def resizeEvent(self, e):
        self._static = None
        super().resizeEvent(e)

    def _hit(self, p: QPointF):
        if self._screen is None or not len(self._screen):
            return None
        import numpy as np
        off = self._live_offset()
        sx, sy, r = self._screen[:, 0] + off.x(), self._screen[:, 1] + off.y(), self._screen[:, 2]
        d2 = (sx - p.x()) ** 2 + (sy - p.y()) ** 2
        ok = d2 < (r + 5) ** 2
        if not ok.any():
            return None
        i = int(np.where(ok, d2, 1e18).argmin())
        return self.names[i]

    def _live_offset(self):
        """While dragging, the cached picture is just slid along — no redraw until you let go."""
        if ((self._drag and self._drag[2]) or self._gliding) and self._static_key:
            px, py = self._static_key[2]
            return QPointF(self.pan.x() - px, self.pan.y() - py)
        return QPointF(0, 0)

    # animation --------------------------------------------------------------------------------------------
    def _tick(self):
        if not self.isVisible() or not self.edges:
            return
        if len(self.pulses) < 60 and random.random() < 0.7:
            now = time.time()
            e = None
            if random.random() < 0.35:
                recent = [x for x in self.edges[-4000:] if max(self.nodes[x[0]]["mtime"], self.nodes[x[1]]["mtime"]) > now - 900]
                e = random.choice(recent) if recent else None
            e = e or random.choice(self.edges)
            a, b = e if random.random() < 0.5 else (e[1], e[0])
            self.pulses.append([a, b, 0.0, 0.6 + random.random() * 0.9])
        for p in self.pulses:
            p[2] += 0.035 * p[3]
        self.pulses = [p for p in self.pulses if p[2] < 1.0]
        self.update()

    # drawing ----------------------------------------------------------------------------------------------
    def _render_static(self, scale: float = 1.0, bg: bool = True, edges: str = "draw"):
        """The whole map at the current zoom/pan, drawn once into a picture. (scale / bg=False: for the
        whole-map layer, see _build_world.) edges: "draw" = draw the threads here; "layer" = use the threads
        layer (_render_edges), stretched to fit if it was drawn at another zoom — threads are ~85% of the drawing
        time, so while you scroll only the dots and labels are redrawn (at their true size: nothing jumps)."""
        import numpy as np
        w, h = max(1, self.width()), max(1, self.height())
        px = self._hi_pixmap(max(1, int(w * scale)), max(1, int(h * scale)))
        px.fill(QColor(PANEL) if bg else Qt.GlobalColor.transparent)
        g = QPainter(px)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        if scale != 1.0:
            g.scale(scale, scale)
        # background: soft vignette glow + faint dot grid that drifts with the map
        g.setPen(Qt.PenStyle.NoPen)
        # (Nov 21: no blue glow or dot grid behind the map: plain graphite, like the rest of the app)
        self._screen = None
        if self.pos is None or not self.names:
            g.end()
            return px
        sx, sy = self._to_screen(self.pos)
        rad = np.array([self._radius(n) for n in self.names], np.float32)
        self._screen = np.column_stack([sx, sy, rad])
        vis = (sx > -40) & (sx < w + 40) & (sy > -40) & (sy < h + 40)
        idx = self._idx
        # threads (faint; within-cluster ones a touch of colour)
        if edges == "draw":
            self._draw_threads(g, sx, sy, vis)
        elif edges == "layer":
            self._paint_edge_layer(g)
        # dots, small first so hubs sit on top
        for i in sorted(np.nonzero(vis)[0], key=lambda i: rad[i]):
            n = self.names[i]
            leaf = self.deg.get(n, 0) <= 3 and not self.nodes[n]["hub"]
            R = rad[i] * (2.1 if leaf else 2.7)
            g.setOpacity(0.75 if leaf else 1.0)
            g.drawPixmap(QRectF(sx[i] - R, sy[i] - R, 2 * R, 2 * R), self._sprite_for(self.colour(n)), QRectF(0, 0, 64, 64))
        g.setOpacity(1.0)
        # labels: every interest hub, then the biggest notes once you've zoomed in
        g.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        taken = []
        hubs = [n for n in self.names if self.nodes[n]["folder"] == "Interests"]
        hubs += sorted((n for n in self.names if self.nodes[n]["group"] == f"♪ {n}"), key=lambda m: -self.deg[m])[:12]
        big = []
        if self.zoom > 1.6:
            cand = [n for n in self.names if vis[idx[n]] and n not in hubs]
            big = sorted(cand, key=lambda m: -self.deg[m])[:int(8 + 6 * self.zoom)]
        for k, n in enumerate(hubs + big):
            i = idx[n]
            if not vis[i]:
                continue
            is_hub = k < len(hubs)
            g.setFont(QFont("Segoe UI", 10 if is_hub else 8, QFont.Weight.DemiBold if is_hub else QFont.Weight.Normal))
            fm = g.fontMetrics()
            text = n if len(n) <= 32 else n[:31] + "…"
            tw = fm.horizontalAdvance(text)
            rect = QRectF(sx[i] + rad[i] + 5, sy[i] - 9, tw + 10, 18)
            if rect.right() > w - 4:                       # (Nov 17: names near the right edge go on the left)
                rect.moveRight(sx[i] - rad[i] - 5)
            if any(rect.intersects(o) for o in taken):
                rect.moveRight(sx[i] - rad[i] - 5)
                if any(rect.intersects(o) for o in taken):
                    continue
            taken.append(rect)
            g.setPen(Qt.PenStyle.NoPen)
            g.setBrush(QColor(7, 11, 16, 200))
            g.drawRoundedRect(rect, 5, 5)
            c = self.colour(n)
            g.setPen(QColor(*c) if is_hub else QColor(205, 218, 232, 210))
            g.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        g.end()
        return px

    def paintEvent(self, _):
        import numpy as np
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        key = self._view_key()
        dragging = bool(self._drag and self._drag[2]) or self._gliding
        if self._static is None or (not dragging and key != self._static_key):
            t0 = time.perf_counter()
            if not self._zooming() and getattr(self, "_edges_k", None) != key:
                self._render_edges()                     # stopped: threads redrawn sharp for this view
            t1 = time.perf_counter()
            self._static = self._render_static(edges="layer")    # dots + labels always at their true size
            self._static_key = key
            t2 = time.perf_counter()
            if t2 - t0 > 0.08 and time.time() - getattr(self, "_slow_said", 0.0) > 10:   # (at most every 10 s)
                self._slow_said = time.time()
                print(f"[Memory] slow redraw: threads {1000 * (t1 - t0):.0f} ms, dots and labels {1000 * (t2 - t1):.0f} ms "
                      f"({len(self.names)} notes, {len(self.edges)} threads, {self.width()}x{self.height()}, zoom {self.zoom:.1f})")
            if getattr(self, "_world_k", None) != self._world_key():
                QTimer.singleShot(250, self._build_world)
        off = self._live_offset()
        if dragging:
            p.fillRect(self.rect(), QColor(PANEL))
            self._draw_world(p, self.pan)                # the edges you drag into
        p.drawPixmap(QPointF(off), self._static)
        t = time.time() - self._t0
        if self.pos is None or not self.names or self._screen is None:
            if self._loading:                            # Nov 17: a soft loading cluster, and after 2 s a small
                try:                                     # "Taking longer than expected" fades in
                    import skeleton
                    skeleton.paint_loading(p, QRectF(self.rect()), getattr(self, "_load_t0", 0.0))
                except Exception:
                    p.setPen(QColor(DIM))
                    p.setFont(QFont("Segoe UI", 10))
                    p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Reading his memory…")
                QTimer.singleShot(33, self.update)       # (keeps it moving until the memories arrive)
            else:
                p.setPen(QColor(DIM))
                p.setFont(QFont("Segoe UI", 10))
                p.drawText(self.rect().adjusted(0, 0, 0, -20),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, "No memories found yet.")
            p.end()
            return
        S = self._screen
        idx = self._idx
        pt = lambda n: QPointF(S[idx[n], 0] + off.x(), S[idx[n], 1] + off.y())
        q = self.query.lower().strip()
        focus = self.hover or self.selected

        # search / focus: dim the rest, then redraw what matters bright on top
        if q or focus:                                   # Nov 21: "it darks out everything which is good but it doesnt
            p.fillRect(self.rect(), QColor(22, 22, 21, 238))   # look right": was navy at 2/3, glows and labels
                                                             # of other topics showed through; now graphite, ~93%
        if q:
            hits = self.query_hits(q)
            for n in hits:
                R = S[idx[n], 2] * 3.0
                c = pt(n)
                p.drawPixmap(QRectF(c.x() - R, c.y() - R, 2 * R, 2 * R), self._sprite_for(self.colour(n)), QRectF(0, 0, 64, 64))
        if focus:
            lit = self.neigh.get(focus, set())
            fc = self.colour(focus)
            p.setPen(QPen(QColor(*fc, 150), 1.2))
            for m in lit:
                p.drawLine(pt(focus), pt(m))
            for m in list(lit) + [focus]:
                R = S[idx[m], 2] * (3.4 if m == focus else 2.8)
                c = pt(m)
                p.drawPixmap(QRectF(c.x() - R, c.y() - R, 2 * R, 2 * R), self._sprite_for(self.colour(m)), QRectF(0, 0, 64, 64))
            # labels for the focused note and its biggest neighbours
            p.setFont(QFont("Segoe UI", 8))
            fm = p.fontMetrics()
            taken = []
            for m in [focus] + sorted(lit, key=lambda x: -self.deg[x])[:14]:
                c = pt(m)
                r = S[idx[m], 2]
                text = m if len(m) <= 34 else m[:33] + "…"
                rect = QRectF(c.x() + r + 6, c.y() - 9, fm.horizontalAdvance(text) + 10, 17)
                if rect.right() > self.width() - 4:
                    rect.moveRight(c.x() - r - 6)
                if m != focus and any(rect.intersects(o) for o in taken):
                    continue
                taken.append(rect)
                p.setPen(QPen(QColor(46, 46, 43), 1))
                p.setBrush(QColor(31, 31, 29, 240))
                p.drawRoundedRect(rect, 6, 6)
                p.setPen(QColor(233, 231, 226) if m == focus else QColor(163, 160, 152))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

        # sparks along the threads
        for a, b, prog, _ in self.pulses:
            if (q or focus) and not (focus in (a, b)):
                continue
            pa, pb = pt(a), pt(b)
            x = pa.x() + (pb.x() - pa.x()) * prog
            y = pa.y() + (pb.y() - pa.y()) * prog
            p.setOpacity(0.9 * math.sin(prog * math.pi))
            p.drawPixmap(QRectF(x - 4, y - 4, 8, 8), self._sprite_for(self.colour(a)), QRectF(0, 0, 64, 64))
        p.setOpacity(1.0)
        # fresh memories pulse
        now = time.time()
        keep = (self.neigh.get(focus, set()) | {focus}) if focus else None
        for n in self._fresh_notes(now):
            if keep is not None and n not in keep:         # (hovering: the rest stays dimmed, pulses too)
                continue
            if q and not focus:
                continue
            if n in idx:
                c = pt(n)
                R = S[idx[n], 2] * (3.0 + 1.2 * (0.5 + 0.5 * math.sin(t * 4 + self.phase[n])))
                p.setOpacity(0.6)
                p.drawPixmap(QRectF(c.x() - R, c.y() - R, 2 * R, 2 * R), self._sprite_for(self.colour(n)), QRectF(0, 0, 64, 64))
        p.setOpacity(1.0)
        if self.selected in idx:
            c = pt(self.selected)
            rr = S[idx[self.selected], 2] + 7 + 1.5 * math.sin(t * 3)
            p.setPen(QPen(QColor(255, 255, 255, 220), 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, rr, rr)
        self._legend(p)
        p.end()

    def _legend_counts(self):
        """How many notes each colour has (Nov 16: worked out once per load; it was re-counted for every
        note on every frame, 30 times a second)."""
        k = (id(self.nodes), len(self.names), id(self._cols))
        if getattr(self, "_legend_k", None) != k:
            counts = {}
            for n in self.names:
                g = self.nodes[n].get("legend") or self.nodes[n]["group"]
                if g in self._cols:
                    counts[g] = counts.get(g, 0) + 1
            self._legend_c, self._legend_k = counts, k
        return self._legend_c

    def _fresh_notes(self, now):
        """Notes written in the last 15 minutes (they pulse). Looked up every 2 s, not every frame."""
        if now - getattr(self, "_fresh_at", 0.0) > 2.0 or getattr(self, "_fresh_k", None) != id(self.nodes):
            self._fresh = [n for n in self.names if now - self.nodes[n]["mtime"] < 900]
            self._fresh_at, self._fresh_k = now, id(self.nodes)
        return self._fresh

    legend_open = False                                  # Nov 21: "make this thing auto hidden unless you pop it out
                                                         # by clicking a expand button like an arrow"

    def _chevron(self, p, c: QPointF, down: bool, colour):
        d = 3.2
        path = QPainterPath()
        if down:
            path.moveTo(c.x() - d, c.y() - d / 2); path.lineTo(c.x(), c.y() + d / 2); path.lineTo(c.x() + d, c.y() - d / 2)
        else:
            path.moveTo(c.x() - d, c.y() + d / 2); path.lineTo(c.x(), c.y() - d / 2); path.lineTo(c.x() + d, c.y() + d / 2)
        p.setPen(QPen(QColor(colour), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    def _legend(self, p):
        """Top-right: what each colour is, biggest first, folded into a small "Info" button until opened."""
        counts = self._legend_counts()
        if not counts:
            self._legend_btn = None
            return
        p.setFont(QFont("Segoe UI", 8))
        fm = p.fontMetrics()
        hover = getattr(self, "_legend_hover", False)
        bw = fm.horizontalAdvance("Info") + 34
        if not self.legend_open:
            btn = QRectF(self.width() - bw - 10, 10, bw, 26)
            p.setPen(QPen(QColor(CYAN if hover else BORDER), 1))
            p.setBrush(QColor(31, 31, 29, 235))
            p.drawRoundedRect(btn, 7, 7)
            p.setPen(QColor(TEXT if hover else DIM))
            p.drawText(QRectF(btn.x() + 12, btn.y(), bw - 30, btn.height()), Qt.AlignmentFlag.AlignVCenter, "Info")
            self._chevron(p, QPointF(btn.right() - 13, btn.center().y()), True, TEXT if hover else DIM)
            self._legend_btn = btn
            return
        p.setFont(QFont("Segoe UI", 7))
        fm = p.fontMetrics()
        rows = sorted(counts, key=lambda g: -counts[g])[:16]
        w = max(max(fm.horizontalAdvance(f"{g}  {counts[g]}") for g in rows) + 26, bw)
        x0, y0 = self.width() - w - 10, 10
        box = QRectF(x0 - 6, y0 - 4, w + 8, 14 * len(rows) + 10 + 24)
        p.setPen(QPen(QColor(BORDER), 1))
        p.setBrush(QColor(31, 31, 29, 235))
        p.drawRoundedRect(box, 8, 8)
        head = QRectF(box.x(), box.y(), box.width(), 24)
        p.setFont(QFont("Segoe UI", 8))
        p.setPen(QColor(TEXT if hover else DIM))
        p.drawText(QRectF(head.x() + 10, head.y() + 1, head.width() - 30, head.height()), Qt.AlignmentFlag.AlignVCenter,
                   "Info")
        self._chevron(p, QPointF(head.right() - 13, head.center().y() + 1), False, TEXT if hover else DIM)
        self._legend_btn = head
        p.setFont(QFont("Segoe UI", 7))
        y0 += 22
        for k, g in enumerate(rows):
            y = y0 + 6 + 14 * k
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*memory_theme.tint(self._cols[g])))
            p.drawEllipse(QPointF(x0 + 4, y + 1), 3.2, 3.2)
            p.setPen(QColor(DIM))
            p.drawText(QPointF(x0 + 13, y + 4), f"{g}")
            p.setPen(QColor(FAINT))
            p.drawText(QPointF(x0 + w - 4 - fm.horizontalAdvance(str(counts[g])), y + 4), str(counts[g]))


class ReaderPanel(QFrame):
    """The note you clicked, with a ✕ in the corner to put it away."""
    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(270)
        self.setObjectName("reader")
        self.setStyleSheet(f"QFrame#reader {{ background: {SURF}; border: none; border-radius: 8px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setStyleSheet(
            f"QTextBrowser {{ background: transparent; color: {TEXT}; border: none; padding: 10px 14px 10px 10px; "
            f"font: 9pt 'Segoe UI'; }}"
            f"QScrollBar:vertical {{ background: transparent; width: 8px; margin: 30px 2px 6px 2px; }}"
            f"QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 30px; }}"
            f"QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}")
        lay.addWidget(self.view)
        self.x = QPushButton("✕", self)
        self.x.setToolTip("Close")
        self.x.setCursor(Qt.CursorShape.PointingHandCursor)
        self.x.setFixedSize(26, 26)
        self.x.setStyleSheet(f"QPushButton {{ background: transparent; color: {FAINT}; border: none; "
                             f"border-radius: 6px; font: 9pt 'Segoe UI'; padding: 0; }}"
                             f"QPushButton:hover {{ color: {TEXT}; background: {PANEL2}; }}")
        self.x.clicked.connect(self.closed.emit)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.x.move(self.width() - self.x.width() - 8, 8)
        self.x.raise_()


_VIEW_FILE = Path(__file__).resolve().parent / "config" / "memory_view.txt"


class MemoryPage(QWidget):
    """The Memory screen: the brain or the map on the left (switch at the top), the note you clicked on the
    right, search on top."""
    back = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 14, 22, 14)
        v.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(10)
        back = self.back_btn = QPushButton("‹  Chat")
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.setFixedHeight(32)
        back.clicked.connect(self.back.emit)
        back.setStyleSheet(f"QPushButton {{ background: {PANEL2}; color: {CYAN}; border: 1px solid {BORDER}; "
                           f"border-radius: 10px; padding: 0 12px; font: 9pt 'Segoe UI'; }}"
                           f"QPushButton:hover {{ border-color: {CYAN}; }}")
        title = QLabel("Memory")
        title.setStyleSheet(f"color: {TEXT}; font: 12pt 'Segoe UI'; font-weight: 600; background: transparent;")
        self.count = QLabel("")
        self.count.setStyleSheet(f"color: {FAINT}; font: 9pt 'Segoe UI'; background: transparent;")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search")
        self.search.setFixedHeight(32)
        self.search.setFixedWidth(230)
        self.search.setStyleSheet(f"QLineEdit {{ background: {SURF}; color: {TEXT}; border: 1px solid {BORDER}; "
                                  f"border-radius: 8px; padding: 0 12px; font: 9pt 'Segoe UI'; }}"
                                  f"QLineEdit:focus {{ border-color: {FAINT}; }}")
        # Brain / Map switch
        self._view_btns = {}
        seg = QFrame()
        seg.setObjectName("seg")
        seg.setStyleSheet("QFrame#seg { background: transparent; border: none; }")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(3, 3, 3, 3)
        sl.setSpacing(2)
        # Nov 17 (owner): "meaning is the same thing as map but worse so remove meaning" ("core" is off too; code kept)
        for key, label in (("brain", "Brain"), ("map", "Map")):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(24)
            b.setStyleSheet(f"QPushButton {{ background: transparent; color: {DIM}; border: none; border-radius: 7px; "
                            f"padding: 0 12px; font: 9pt 'Segoe UI'; }}"
                            f"QPushButton:hover {{ color: {TEXT}; }}"
                            f"QPushButton:checked {{ background: {PANEL2}; color: {TEXT}; }}")
            b.clicked.connect(lambda _=False, k=key: self.set_view(k))
            sl.addWidget(b)
            self._view_btns[key] = b
        top.addWidget(back)
        top.addWidget(title)
        top.addWidget(self.count)
        top.addStretch()
        top.addWidget(seg)
        # small colour switch: original colours / Jarvis blue
        self.theme_btn = QPushButton("Colours")
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.setFixedHeight(26)
        self.theme_btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {FAINT}; border: none; "
                                     f"border-radius: 6px; font: 8pt 'Segoe UI'; padding: 0 8px; }}"
                                     f"QPushButton:hover {{ color: {TEXT}; background: {PANEL2}; }}")
        self.theme_btn.clicked.connect(self._toggle_colours)
        self._theme_tip()
        self.theme_btn.hide()                    # (Nov 17: always Jarvis blue — the Colours button was taken out)
        # Report a bug (Nov 21: replaced the Failure report file)
        self.report_btn = QPushButton("Report a bug")
        self.report_btn.setToolTip("Tell whoever looks after Jarvis what went wrong")
        self.report_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.report_btn.setFixedHeight(26)
        self.report_btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {FAINT}; border: none; "
                                      f"border-radius: 6px; padding: 0 8px; font: 8pt 'Segoe UI'; }}"
                                      f"QPushButton:hover {{ color: {TEXT}; background: {PANEL2}; }}")
        self.report_btn.clicked.connect(self._failure_report)
        top.addWidget(self.report_btn)
        self.you_btn = QPushButton("Your Jarvis")
        self.you_btn.setToolTip("What Jarvis has worked out about how you use your PC, and which features that turns on")
        self.you_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.you_btn.setFixedHeight(26)
        self.you_btn.setStyleSheet(self.report_btn.styleSheet())
        self.you_btn.clicked.connect(self._your_jarvis)
        top.addWidget(self.you_btn)
        self.you_btn.setVisible(False)                 # (now in the tray menu, with Developer mode on)
        top.addWidget(self.search)
        v.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(10)
        frame = QFrame()
        frame.setObjectName("memframe")
        frame.setStyleSheet(f"QFrame#memframe {{ background: {PANEL}; border: none; }}")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(1, 1, 1, 1)
        self.stack = QStackedWidget()
        self.map = MemoryGraph()
        self.brain = None                                # made the first time you switch to it
        self.core = None
        self.meaning = None
        self.stack.addWidget(self.map)
        fl.addWidget(self.stack)
        self.graph = self.map
        row.addWidget(frame, stretch=1)
        self.panel = ReaderPanel()
        self.reader = self.panel.view
        self.panel.closed.connect(self._close_panel)
        self._intro()
        self.reader.anchorClicked.connect(self._link)
        row.addWidget(self.panel)
        v.addLayout(row, stretch=1)
        self.map.note_clicked.connect(self.show_note)
        self.map.loaded.connect(self._loaded)
        self.search.textChanged.connect(self._search)
        self.search.returnPressed.connect(self._open_first)
        try:
            view = _VIEW_FILE.read_text(encoding="utf-8").strip()
        except Exception:
            view = "brain"
        view = "map" if view == "meaning" else view          # (the Meaning view was taken out, Nov 17)
        self.set_view(view if view in ("brain", "map") else "brain", save=False, load=False)

    def _your_jarvis(self):
        try:
            import ui_profiles
            ui_profiles.open_panel()
        except Exception as e:
            print(f"[UI] Your Jarvis panel unavailable: {e}")

    def _failure_report(self):
        """Nov 21: the button opens Report a bug (it replaced the Failure report file)."""
        try:
            import bug_report
            bug_report.show_view()
        except Exception as e:
            self.count.setText(f"Couldn't open Report a bug: {str(e)[:60]}")

    def _theme_tip(self):
        other = "original colours" if memory_theme.name() == "jarvis" else "Jarvis blue"
        self.theme_btn.setToolTip(f"Switch to {other}")

    def _toggle_colours(self):
        memory_theme.toggle()
        self._theme_tip()
        for g in (self.map, self.brain, self.meaning, self.core):
            if g is not None and hasattr(g, "retheme"):
                g.retheme()
        if self.graph.selected and self.panel.isVisible():
            self.show_note(self.graph.selected)

    def set_view(self, key: str, save: bool = True, load: bool = True):
        """Switch between the brain (3D, by kind of note), the map (clusters by interest), meaning (placed by
        what each note is about) and the core (an amber hologram sphere)."""
        if key == "core":
            key = "brain"                                # Core view is switched off (not useful enough); code kept
        if key == "meaning":
            key = "map"                                  # (Meaning was taken out, Nov 17: the map does it better)
        if key == "core" and self.core is None:
            try:
                import ui_memory_sphere
                ui_memory_sphere.PANEL = PANEL                # (the new window's background)
                self.core = ui_memory_sphere.SphereGraph()
                self.core.note_clicked.connect(self.show_note)
                self.core.loaded.connect(self._loaded)
                self.stack.addWidget(self.core)
            except Exception as e:
                print(f"[Memory] core view unavailable: {e}")
                key = "map"
        if key == "meaning" and self.meaning is None:
            try:
                import ui_memory_meaning
                self.meaning = ui_memory_meaning.MeaningGraph()
                self.meaning.note_clicked.connect(self.show_note)
                self.meaning.loaded.connect(self._loaded)
                self.stack.addWidget(self.meaning)
            except Exception as e:
                print(f"[Memory] meaning view unavailable: {e}")
                key = "map"
        if key == "brain" and self.brain is None:
            try:
                import ui_memory_brain
                ui_memory_brain.PANEL = PANEL                 # (the new window's background)
                self.brain = ui_memory_brain.BrainGraph()
                self.brain.note_clicked.connect(self.show_note)
                self.brain.loaded.connect(self._loaded)
                self.stack.addWidget(self.brain)
            except Exception as e:
                print(f"[Memory] brain view unavailable: {e}")
                key = "map"
        self.graph = {"brain": self.brain, "core": self.core, "meaning": self.meaning}.get(key) or self.map
        self.stack.setCurrentWidget(self.graph)
        for k, b in self._view_btns.items():
            b.setChecked(k == key)
        self.graph.query = self.search.text()
        if save:
            try:
                _VIEW_FILE.parent.mkdir(parents=True, exist_ok=True)
                _VIEW_FILE.write_text(key, encoding="utf-8")
            except Exception:
                pass
        if load and self.isVisible():
            self.graph.reload()
        self._loaded()

    def _intro(self):
        self.reader.setHtml(
            f"<div style='color:{DIM}'>"
            f"<p style='color:{TEXT}; font-size:10pt'><b>Click a dot to read it</b></p>"
            f"<p>Dots are memories, lines link them. Pulsing = just learned.</p>"
            f"<p style='color:{FAINT}'>Drag to move · scroll to zoom · double-click for all</p></div>")

    def _close_panel(self):
        self.panel.hide()
        self.graph.selected = None
        self.graph.update()

    def _loaded(self):
        g = self.graph
        if self.sender() is not None and self.sender() is not g and isinstance(self.sender(), QWidget):
            return                                       # the hidden view finished loading
        self.count.setText(f"{len(g.names)} memories  ·  {len(g.edges)} connections" if g.names else "")
        if g.selected and g.selected in g.nodes and self.panel.isVisible():
            self.show_note(g.selected)

    def _search(self, text):
        self.graph.query = text
        self.graph.update()

    def _open_first(self):
        g = self.graph
        q = self.search.text().lower().strip()
        if hasattr(g, "ranked_hits"):
            hits = g.ranked_hits(q)
        else:
            hits = sorted((n for n in g.names if q and q in n.lower()),
                          key=lambda n: (not n.lower().startswith(q), -g.deg[n]))
        if hits:
            self.show_note(hits[0])
            g.center_on(hits[0])

    def _link(self, url):
        name = urllib.parse.unquote(url.toString())
        name = name.split(":", 1)[1] if name.startswith("note:") else name
        self.show_note(name)
        self.graph.center_on(name)

    def show_note(self, name):
        g = self.graph
        n = g.nodes.get(name)
        if not n:
            return
        self.panel.show()
        g.focus_note(name)
        col = "#%02x%02x%02x" % g.colour(name)
        low = {k.lower(): k for k in g.nodes}

        def link(target, label=None):
            real = low.get(target.strip().lower())
            label = (label or target).replace("[", "(").replace("]", ")")
            return f"[{label}](note:{urllib.parse.quote(real)})" if real else label

        body = re.sub(r"^---\n.*?\n---\n", "", n["text"], flags=re.S)        # front-matter
        body = re.sub(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]", lambda m: link(m.group(1), m.group(2)), body)
        body = re.sub(r"^# .*\n?", "", body)
        body = re.sub(r"^(Type|Interests|By|On|Genres|Channel|Platform|Playtime|Tracks|Watched|Visits|Link):",
                      r"**\1:**", body, flags=re.M)
        body = re.sub(r"^(\*\*[A-Za-z]+:\*\*.*)$", r"\1  ", body, flags=re.M)      # keep those on their own lines
        if len(body) > 6000:
            body = body[:6000] + "\n\n*…more in Obsidian*"
        if hasattr(g, "neigh_order"):
            conns = g.neigh_order(name)
        else:
            conns = sorted(g.neigh.get(name, ()), key=lambda m: -g.deg[m])
        conn_md = (f"\n\n---\n\n**{getattr(g, 'conn_label', 'Connected to')}:** " + " · ".join(link(c) for c in conns[:30]) +
                   (f" … and {len(conns) - 30} more" if len(conns) > 30 else "")) if conns else ""
        when = time.strftime("%b %d, %I:%M %p", time.localtime(n["mtime"])).replace(" 0", " ")
        kind = n.get("folder", "") if n.get("folder") != "Core" else "Core memory"
        self.reader.setMarkdown(f"## {name}\n\n*{n.get('group', '')} · {kind} · updated {when}*\n\n{body}{conn_md}")
        self._tint_links(col)

    def _tint_links(self, col):
        """Links in the note take the colour of its interest (Qt's markdown ignores style sheets)."""
        doc = self.reader.document()
        cur = QTextCursor(doc)
        cur.beginEditBlock()
        block = doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid() and frag.charFormat().isAnchor():
                    c = QTextCursor(doc)
                    c.setPosition(frag.position())
                    c.setPosition(frag.position() + frag.length(), QTextCursor.MoveMode.KeepAnchor)
                    fmt = QTextCharFormat()
                    fmt.setForeground(QColor(col))
                    fmt.setFontUnderline(False)
                    c.mergeCharFormat(fmt)
                it += 1
            block = block.next()
        cur.endEditBlock()

    def showEvent(self, e):
        super().showEvent(e)
        self.graph.reload()
