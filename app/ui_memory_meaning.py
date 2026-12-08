"""MEMORY, meaning view — every note placed by what it MEANS, not by which folder or interest it's filed under.

Same look and controls as the Map (it's the Map's widget with different positions and threads):
  * Position: the note's meaning (its 384 numbers from memory_vectors) squashed flat by meaning_layout.
    Things that are about the same stuff sit together even across folders — a chess video lands by Chess,
    a Roblox-Claude tutorial lands by AI & Claude.
  * Threads: each note to the few notes closest to it in meaning (not its [[links]]).
  * Colour: still its interest / folder, so you can SEE where meaning and filing disagree.
  * Search: by meaning as well as by name — "something for homework" lights up lofi and study notes.
Clicking a note shows "Closest in meaning" under it instead of "Connected to".
Nothing is written into the vault; the layout is cached in config/meaning_layout.json.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path

from PyQt6.QtCore import pyqtSignal

import ui_memory
from ui_memory import MemoryGraph

_CACHE = Path(__file__).resolve().parent / "config" / "meaning_layout.json"
K_NEAR = 5               # threads per note
MIN_SIM = 0.72           # ...only to notes at least this close (the median 5th-closest is ~0.76)


def _vectors():
    """{note title: unit vector} from the meaning index (live in this process, or last saved copy)."""
    import memory_vectors as mv
    items, vecs = mv._state.get("items"), mv._state.get("vecs")
    if vecs is None or not len(items or []):
        items, vecs = mv._load_saved()
    out = {}
    if vecs is None:
        return out
    for it, v in zip(items, vecs):
        if it.get("kind") == "note":
            out.setdefault(it["title"], v)
    return out


def _load_cache() -> dict:
    try:
        return json.loads(_CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_cache(data: dict):
    try:
        _CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(_CACHE)
    except Exception:
        pass


def build(nodes: dict, vecmap: dict):
    """(names, pos, edges, near) for the notes that have a meaning. near: {name: [(sim, other), ...]}."""
    import numpy as np
    import meaning_layout
    names = sorted(n for n in nodes if n in vecmap)
    if not names:
        return [], np.zeros((0, 2), np.float32), [], {}
    V = np.stack([vecmap[n] for n in names]).astype(np.float32)
    sig = {n: hashlib.sha1(vecmap[n].tobytes()).hexdigest()[:10] for n in names}
    cache = _load_cache()
    old_pos, old_sig = cache.get("pos", {}), cache.get("sig", {})
    if all(n in old_pos and old_sig.get(n) == sig[n] for n in names) and len(old_pos) == len(names):
        pos = np.array([old_pos[n] for n in names], np.float32)               # nothing changed
    else:
        prev = np.array([old_pos[n] if n in old_pos and old_sig.get(n) == sig[n] else (np.nan, np.nan)
                         for n in names], np.float32)
        t0 = time.time()
        pos = meaning_layout.layout_bg(V, prev if (~np.isnan(prev).any(1)).any() else None)   # (own process)
        print(f"[Memory] 🧭 meaning map laid out ({len(names)} notes, {time.time() - t0:.1f}s)")
        _save_cache({"pos": {n: [round(float(p[0]), 4), round(float(p[1]), 4)] for n, p in zip(names, pos)},
                     "sig": sig})
    S = V @ V.T
    np.fill_diagonal(S, -1)
    near, edges = {}, set()
    k = min(K_NEAR, len(names) - 1)
    for i, n in enumerate(names):
        top = np.argsort(-S[i])[:max(k, 12)]
        near[n] = [(float(S[i, j]), names[j]) for j in top]
        for j in top[:k]:
            if S[i, j] >= MIN_SIM:
                edges.add(tuple(sorted((n, names[j]))))
    return names, pos, sorted(edges), near


class MeaningGraph(MemoryGraph):
    conn_label = "Closest in meaning"
    _mhits_ready = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.near: dict = {}
        self._mhits: dict = {}                  # query -> [names] by meaning
        self._asking = None
        self._mhits_ready.connect(self._hits_arrived)

    def reload(self):
        if self._loading:
            return
        self._loading = True
        self.update()

        def run():
            try:
                nodes, _links = ui_memory.load_vault()
                names, pos, edges, near = build(nodes, _vectors())
                nodes = {n: nodes[n] for n in names}
                neigh = {n: set() for n in names}
                for a, b in edges:
                    neigh[a].add(b)
                    neigh[b].add(a)
                self.near = near
                self._data.emit((nodes, edges, names, pos, neigh, None))
            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"[Memory] couldn't build the meaning view: {e}")
                self._loading = False
                self.update()
        threading.Thread(target=run, daemon=True, name="memory-meaning").start()

    def paintEvent(self, e):
        super().paintEvent(e)
        q = self.query.lower().strip()
        if q and self.names and self._screen is not None and not (self.hover or self.selected):
            self._mark_hits(q)
        if not self.names and not self._loading:
            import memory_vectors as mv
            from PyQt6.QtCore import Qt
            from PyQt6.QtGui import QColor, QFont, QPainter
            p = QPainter(self)
            p.setPen(QColor(ui_memory.DIM))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(self.rect().adjusted(20, 20, -20, -60), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       f"The meaning view needs his meaning index — {mv.status()}.")
            p.end()

    def _mark_hits(self, q):
        """Search results can be scattered across the map, so the best ones get a ring and their name."""
        from PyQt6.QtCore import QPointF, QRectF, Qt
        from PyQt6.QtGui import QColor, QFont, QPainter, QPen
        hits = self.query_hits(q)[:10]
        if not hits:
            return
        off = self._live_offset()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(QFont("Segoe UI", 8))
        fm = p.fontMetrics()
        taken = []
        for k, n in enumerate(hits):
            i = self._idx.get(n)
            if i is None:
                continue
            c = QPointF(self._screen[i, 0] + off.x(), self._screen[i, 1] + off.y())
            r = self._screen[i, 2]
            col = self.colour(n)
            p.setPen(QPen(QColor(255, 255, 255, 230 if k == 0 else 170), 1.4 if k == 0 else 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, r + 6, r + 6)
            text = n if len(n) <= 30 else n[:29] + "…"
            rect = QRectF(c.x() + r + 9, c.y() - 9, fm.horizontalAdvance(text) + 10, 17)
            if rect.right() > self.width() - 4:
                rect.moveRight(c.x() - r - 9)
            if any(rect.intersects(o) for o in taken):
                continue
            taken.append(rect)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(7, 11, 16, 215))
            p.drawRoundedRect(rect, 5, 5)
            p.setPen(QColor(*col) if k == 0 else QColor(215, 228, 240, 225))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        p.end()

    # the note panel lists these, closest first
    def neigh_order(self, name):
        return [m for s, m in self.near.get(name, []) if m in self.nodes][:20]

    # search by meaning as well as by name -------------------------------------------------------------------
    def query_hits(self, q: str) -> list:
        q = (q or "").lower().strip()
        if not q:
            return []
        named = [n for n in self.names if q in n.lower()]
        if len(q) >= 4 and q not in self._mhits and self._asking != q:
            self._ask(q)
        meant = [n for n in self._mhits.get(q, []) if n in self.nodes and n not in named]
        return (named + meant)[:400]

    def ranked_hits(self, q: str) -> list:
        q = (q or "").lower().strip()
        named = sorted((n for n in self.names if q and q in n.lower()),
                       key=lambda n: (not n.lower().startswith(q), -self.deg.get(n, 0)))
        return named + [n for n in self._mhits.get(q, []) if n in self.nodes and n not in named]

    def _ask(self, q):
        self._asking = q

        def run():
            time.sleep(0.25)                     # wait for you to stop typing
            if self._asking != q or q != self.query.lower().strip():
                return
            try:
                import memory_vectors as mv
                hits = mv.search(q, k=60, kind="note")
                if hits:
                    best = hits[0][0]
                    keep = [it["title"] for s, it in hits if s >= max(best - 0.07, 0.55)][:30]
                else:
                    keep = []
            except Exception:
                keep = []
            self._mhits[q] = keep
            if len(self._mhits) > 50:
                self._mhits.pop(next(iter(self._mhits)))
            self._asking = None
            self._mhits_ready.emit()
        threading.Thread(target=run, daemon=True, name="meaning-search").start()

    def _hits_arrived(self):
        self.update()
