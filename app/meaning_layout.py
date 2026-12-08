"""Where each note sits in the MEANING view: notes that mean similar things end up next to each other.

Takes the 384-number meaning of every note (from memory_vectors) and squashes it onto a flat map with t-SNE
(written here in plain numpy — no extra installs): notes that are close in meaning are kept close on the map.
On the real vault, 43% of each note's 10 nearest dots on the map are among its 10 nearest in meaning
(a random map: 1%, a plain 2-direction projection: 10%). The result is cached, so it only re-runs when notes
change, and then it starts from the old map so dots don't jump around.
"""
from __future__ import annotations

import math


def neighbours(vecs, k: int = 8, min_sim: float = 0.0):
    """For each note: its k closest notes in meaning, as (rows, cols, similarity)."""
    import numpy as np
    n = len(vecs)
    if n < 2:
        return np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros(0, np.float32)
    k = min(k, n - 1)
    rows, cols, sims = [], [], []
    for s in range(0, n, 512):                          # in blocks, so 5000 notes don't need 100 MB at once
        S = vecs[s:s + 512] @ vecs.T
        for r in range(len(S)):
            S[r, s + r] = -2
        top = np.argpartition(-S, k, axis=1)[:, :k]
        for r in range(len(S)):
            for c in top[r]:
                if S[r, c] >= min_sim:
                    rows.append(s + r); cols.append(int(c)); sims.append(float(S[r, c]))
    return np.array(rows, np.int64), np.array(cols, np.int64), np.array(sims, np.float32)


def force_layout(vecs, prev=None, k: int = 8, iters: int = 400, seed: int = 3):
    """Cheaper fallback for very big vaults (3000+ notes): springs between meaning-neighbours. Scores lower
    on quality() than the t-SNE below (0.30 vs 0.43 on the real vault) but costs n*64 per step, not n*n."""
    import numpy as np
    vecs = np.asarray(vecs, np.float32)
    n = len(vecs)
    if n == 0:
        return np.zeros((0, 2), np.float32)
    if n == 1:
        return np.zeros((1, 2), np.float32)
    rng = np.random.default_rng(seed)
    # start: the two main directions of difference (keeps the big picture)
    c = vecs - vecs.mean(0)
    try:
        _, _, vt = np.linalg.svd(c, full_matrices=False)
        pos = c @ vt[:2].T
    except Exception:
        pos = rng.normal(0, 1, (n, 2))
    pos = (pos / (pos.std(0) + 1e-6)).astype(np.float32) * 0.5
    pos += rng.normal(0, 0.02, pos.shape).astype(np.float32)
    known = None
    if prev is not None and len(prev) == n:
        prev = np.asarray(prev, np.float32)
        known = ~np.isnan(prev).any(1)
        if known.any():
            pos[known] = prev[known]
            if known.sum() > 0.85 * n:
                iters = 120                             # mostly the same notes: just settle the new ones in
    r, cl, s = neighbours(vecs, k)
    # tie strength: how much closer than usual this pair is (each note's own nearest-neighbour scale)
    if len(s):
        lo = np.zeros(n, np.float32)
        np.maximum.at(lo, r, 0)
        sig = np.full(n, 0.05, np.float32)
        best = np.full(n, -1.0, np.float32)
        np.maximum.at(best, r, s)
        w = np.exp(-(best[r] - s) / 0.06).astype(np.float32)        # closest neighbour = 1, weaker ones fade
        E = np.stack([r, cl], 1)
    else:
        E, w = np.zeros((0, 2), np.int64), np.zeros(0, np.float32)
    rest = np.float32(0.035)
    M = min(n - 1, 64)
    scale = np.float32((n - 1) / max(M, 1))
    rep = np.float32(0.00008 * (1000 / max(n, 200)) ** 0.5)
    for it in range(iters):
        heat = np.float32(1 - it / iters)
        f = np.zeros_like(pos)
        other = rng.integers(0, n, (n, M))
        d = pos[:, None, :] - pos[other]
        dist2 = (d * d).sum(-1) + np.float32(0.0006)
        f += (d / dist2[..., None]).sum(1) * rep * scale
        if len(E):
            de = pos[E[:, 1]] - pos[E[:, 0]]
            dl = np.sqrt((de * de).sum(-1)) + 1e-6
            pull = ((dl - rest) * w * np.float32(0.12) / dl)[:, None] * de
            np.add.at(f, E[:, 0], pull)
            np.add.at(f, E[:, 1], -pull)
        f -= pos * np.float32(0.004)                    # a gentle pull to the middle so islands don't drift off
        step = np.float32(0.014) * (np.float32(0.15) + heat)
        if known is not None and known.sum() > 0.85 * n:
            step = np.where(known[:, None], step * 0.15, step).astype(np.float32)
        mag = np.sqrt((f * f).sum(-1, keepdims=True)) + 1e-9
        pos += f / mag * np.minimum(mag, step)
    pos -= np.median(pos, 0)
    pos /= max(float(np.percentile(np.abs(pos), 97)), 1e-6)
    return np.clip(pos, -1.6, 1.6).astype(np.float32)


# ── t-SNE (the main one) ──────────────────────────────────────────────────────
def _affinities(V, perplexity):
    import numpy as np
    n = len(V); S = V @ V.T; D = np.maximum(0, 1 - S).astype(np.float32); np.fill_diagonal(D, np.inf)
    D -= D.min(1, keepdims=True)
    target = np.log(perplexity); b = np.ones((n, 1), np.float32); lo = np.zeros_like(b); hi = np.full_like(b, np.inf)
    for _ in range(50):                                  # all rows at once
        p = np.exp(-D * b); sp = p.sum(1, keepdims=True)
        H = np.log(sp) + b * (np.where(np.isinf(D), 0, D) * p).sum(1, keepdims=True) / sp
        up = H > target
        lo = np.where(up, b, lo); hi = np.where(up, hi, b)
        b = np.where(up, np.where(np.isinf(hi), b * 2, (b + hi) / 2), (b + lo) / 2)
    P = p / sp; P = (P + P.T) / (2 * n)
    return np.maximum(P, 1e-12).astype(np.float32)
def tsne(V, perplexity=20, iters=750, prev=None):
    """t-SNE, plain numpy: 2.4 s for 880 notes, ~23 s for 2600 (only when notes change; cached)."""
    import numpy as np
    V = np.asarray(V, np.float32); n = len(V)
    P = _affinities(V, perplexity)
    c = V - V.mean(0); _, _, vt = np.linalg.svd(c, full_matrices=False)
    Y = (c @ vt[:2].T); Y = (Y / Y[:, 0].std() * 1e-4).astype(np.float32); exag_until = 250
    if prev is not None:
        Y = np.asarray(prev, np.float32).copy(); Y -= Y.mean(0); Y = Y / (Y.std() + 1e-9) * 10; iters, exag_until = 300, 0
    lr = np.float32(max(n / 12 / 4, 50)); vel = np.zeros_like(Y); gains = np.ones_like(Y)
    for it in range(iters):
        ex = np.float32(12.0 if it < exag_until else 1.0)
        sq = (Y * Y).sum(1)
        num = Y @ Y.T; num *= -2; num += sq[:, None]; num += sq[None]; num += 1; np.reciprocal(num, out=num)
        np.fill_diagonal(num, 0)
        W = P * ex; W -= num / num.sum(); W *= num
        g = 4 * (W.sum(1)[:, None] * Y - W @ Y)
        mom = np.float32(0.5 if it < 250 else 0.8)
        gains = np.where(np.sign(g) != np.sign(vel), gains + 0.2, gains * 0.8).clip(0.01).astype(np.float32)
        vel = mom * vel - lr * gains * g; Y += vel
    return Y


def layout(vecs, prev=None):
    """(n, 2) positions in about -1.6..1.6. prev: optional (n, 2) with NaN rows for new notes; when most
    notes are known the map is only nudged, so it doesn't jump around every time he learns something."""
    import numpy as np
    vecs = np.asarray(vecs, np.float32)
    n = len(vecs)
    if n < 3:
        return np.zeros((n, 2), np.float32)
    if n > 3000:
        return force_layout(vecs, prev)
    start = None
    if prev is not None and len(prev) == n:
        prev = np.asarray(prev, np.float32)
        known = ~np.isnan(prev).any(1)
        if known.sum() >= 0.85 * n:
            start = prev.copy()
            if (~known).any():                        # a new note starts beside its closest known note
                S = vecs[~known] @ vecs[known].T
                near = prev[known][S.argmax(1)]
                start[~known] = near + np.random.default_rng(0).normal(0, 0.02, near.shape).astype(np.float32)
    pos = tsne(vecs, prev=start)
    pos -= np.median(pos, 0)
    pos /= max(float(np.percentile(np.abs(pos), 97)), 1e-6)
    return np.clip(pos, -1.6, 1.6).astype(np.float32)


def quality(vecs, pos, k: int = 10) -> float:
    """Of each note's 10 closest notes ON THE MAP, how many are among its 10 closest in MEANING (0..1)."""
    import numpy as np
    vecs = np.asarray(vecs, np.float32)
    n = len(vecs)
    k = min(k, n - 1)
    S = vecs @ vecs.T
    np.fill_diagonal(S, -2)
    D = ((pos[:, None, :] - pos[None]) ** 2).sum(-1)
    np.fill_diagonal(D, 1e9)
    a = np.argpartition(-S, k, 1)[:, :k]
    b = np.argpartition(D, k, 1)[:, :k]
    return float(np.mean([len(set(a[i]) & set(b[i])) / k for i in range(n)]))


def layout_bg(vecs, prev=None, timeout: float = 240):
    """layout(), but in its own low-priority program with 2 processor threads. Run inside Jarvis it took every core
    for 7–30 s (more while Train voice runs) and his hearing stalled — "what time is it?" took 9 s to come through.
    Falls back to layout() here if the separate program can't run."""
    import os
    import subprocess
    import sys
    import tempfile
    import numpy as np
    d = tempfile.mkdtemp(prefix="jarvis_map_")
    src, out = os.path.join(d, "in.npz"), os.path.join(d, "out.npy")
    try:
        np.savez(src, vecs=np.asarray(vecs, np.float32),
                 prev=np.asarray(prev, np.float32) if prev is not None else np.zeros((0, 2), np.float32))
        here = os.path.dirname(os.path.abspath(__file__))
        code = ("import sys, numpy as np; sys.path.insert(0, sys.argv[1]); import meaning_layout as m; "
                "z = np.load(sys.argv[2]); p = z['prev']; "
                "np.save(sys.argv[3], m.layout(z['vecs'], p if len(p) else None))")
        env = dict(os.environ, OPENBLAS_NUM_THREADS="2", MKL_NUM_THREADS="2", OMP_NUM_THREADS="2")
        flags = (0x00000040 | 0x08000000) if os.name == "nt" else 0       # idle priority, no window
        subprocess.run([sys.executable, "-c", code, here, src, out], env=env, timeout=timeout,
                       creationflags=flags, capture_output=True, check=True)
        return np.load(out)
    except Exception as e:
        print(f"[Memory] map layout in the background failed ({str(e)[:80]}) — doing it here")
        return layout(vecs, prev)
    finally:
        for f in (src, out):
            try:
                os.remove(f)
            except OSError:
                pass
        try:
            os.rmdir(d)
        except OSError:
            pass
