"""SHARED WAKE WORD LEARNING: every Jarvis that's opted in learns from its own wake word mistakes, and they share
what they learned (numbers, never audio) so his hearing gets better for everyone.

Nov 24 (owner: "they would share the progress with eachother not the clips" ... "Ok implement it and make sure the
top lines of the 'opt in?' thing is in all caps what it doesn't do ... then list what it just does like sharing
numbers and stuff"):

  1. wake_clips.py keeps ~2 s clips ONLY when he gets his name wrong (or nearly), on this PC.
  2. Here, once a day while idle, those clips become 192 numbers each (openWakeWord's own frozen sound features:
     the average and the peak of its embeddings) and a tiny "was that really 'Jarvis'?" check is trained on them
     (logistic regression: 192 weights + 1). No audio is kept in it and none can be rebuilt from it.
  3. What it learned is shared: the CHANGE in those 193 numbers since the shared version (clipped, with a little
     random noise mixed in), about 1 KB, to the owner's Firebase. Never a clip, never audio, never words.
  4. The owner's Jarvis combines everyone's changes (an average weighted by how much each learned from, capped),
     signs the result with his update key, and publishes it. Every copy checks the signature before using it.
  5. Each PC tests the shared check and its own on clips it didn't learn from, and uses whichever does better,
     only if it almost never blocks a real "Jarvis" (2 % at most on those clips).

What the check does (for now): when the wake detector fires, if the check is SURE nobody said "Jarvis", the wake is
dropped before the pop-up appears. It never wakes him on its own and never makes him harder to wake on purpose:
if it ever blocks a real "Jarvis" (he's woken by "Jarvis" within a few seconds after a block) that clip is saved as
a miss, and two of those in a day switch the check off until the next retrain.

Opt-in for friends (a card with the "doesn't" lines in capitals, see make_consent_card); the owner's copy is on.
Settings > Talking: "Help him hear everyone" turns it on or off any time.
"""
from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "wake_learn.json"            # consent, the shared + personal checks, what's been uploaded
DIM = 192
MAX_MISS = 0.02                     # a check may wrongly block at most this share of real "Jarvis" clips it hasn't seen
MIN_BLOCK = 0.2                     # ...and must block at least this share of the mistakes, or it isn't worth using
MIN_POS, MIN_NEG = 15, 15           # clips needed (each side) before training
CLIP_NORM, NOISE = 2.0, 0.02        # what's shared: the change, clipped to this size, plus this much random noise
N_CAP = 200                         # one PC's weight in the average is capped (one busy PC can't steer it)
TRAIN_EVERY = 20 * 3600
LOOP_EVERY = 3 * 3600
AGG_MIN_UPDATES = 2                 # owner: combine once this many PCs have sent something for the round
AGG_MIN_GAP = 3 * 86400             # ...and at most every 3 days
BAD_BLOCK_GAP = 6.0
# Dec 7 (owner: "even if they dont say yes why doesnt it use ours and just not send?"): copies that said no still USE
# the shared check (downloaded, signed; nothing is kept, learned or sent). With no clips to test it on their voice, it
# only blocks when very sure (RO_T), and the first time it blocks a real "Jarvis" it stays off until a newer round.
RO_T = 0.02
RO_EVERY = 20 * 3600
_lock = threading.Lock()
_emb = [None]
_active = {"m": None}               # the check in use: {"w","b","mu","sd","t","from"} (numpy arrays)
_block = {"t": 0.0, "clip": None, "bad": [], "off_until": 0.0}
SHOW_CONSENT = [None]               # set by the window: SHOW_CONSENT[0]() shows the opt-in card (any thread)


# ── settings and consent ─────────────────────────────────────────────────────────────────────────────────────────
def _load() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    try:
        CFG.parent.mkdir(exist_ok=True)
        tmp = CFG.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(CFG)
    except Exception as e:
        print(f"[WakeLearn] {e}")


def owner() -> bool:
    try:
        import edition
        return not edition.public()
    except Exception:
        return False


def consented() -> bool:
    c = _load().get("consent")
    return (c is not False) if owner() else (c is True)


def asked() -> bool:
    return "consent" in _load() or owner()


def set_consent(on: bool):
    d = _load()
    d["consent"] = bool(on)
    d["asked_at"] = time.strftime("%Y-%m-%d %H:%M")
    if not on:
        d.pop("personal", None)
        _active["m"] = None
    _save(d)
    print(f"[WakeLearn] shared learning {'on' if on else 'off'}")
    if not on:
        load_active()                                    # (Dec 7: the shared check, receive-only)


# ── numbers <-> text ─────────────────────────────────────────────────────────────────────────────────────────────
def _enc(a) -> str:
    import numpy as np
    return base64.b64encode(np.asarray(a, dtype=np.float32).tobytes()).decode()


def _dec(s: str):
    import numpy as np
    return np.frombuffer(base64.b64decode(s), dtype=np.float32).astype(np.float64)


def _pack(m: dict) -> dict:
    return {"w": _enc(m["w"]), "b": float(m["b"]), "mu": _enc(m["mu"]), "sd": _enc(m["sd"]),
            **{k: m[k] for k in ("t", "round", "n", "from") if k in m}}


def _unpack(d: dict) -> dict | None:
    try:
        m = {"w": _dec(d["w"]), "b": float(d["b"]), "mu": _dec(d["mu"]), "sd": _dec(d["sd"])}
        if not (len(m["w"]) == len(m["mu"]) == len(m["sd"]) == DIM):
            return None
        m.update({k: d[k] for k in ("t", "round", "n", "from") if k in d})
        return m
    except Exception:
        return None


# ── clips -> 192 numbers ─────────────────────────────────────────────────────────────────────────────────────────
def _embedder():
    if _emb[0] is None:
        from openwakeword.utils import AudioFeatures
        _emb[0] = AudioFeatures(ncpu=1)
    return _emb[0]


def features(pcm) -> "object | None":
    """int16 audio (16 kHz) -> the average and the peak of openWakeWord's sound features (192 numbers)."""
    import numpy as np
    pcm = np.asarray(pcm, dtype=np.int16).reshape(-1)
    if len(pcm) < 16000:                                   # (under a second: pad in front, like the ring would be)
        pcm = np.concatenate([np.zeros(16000 - len(pcm), dtype=np.int16), pcm])
    e = np.asarray(_embedder()._get_embeddings(pcm), dtype=np.float64)
    if e.ndim == 1:
        e = e[None, :]
    return np.concatenate([e.mean(axis=0), e.max(axis=0)])


def _read_wav(p: Path):
    import numpy as np
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def dataset():
    """(X, y, held_out) from wake_clips: caught / missed = 1 ("Jarvis"), false / close = 0. 'unsure' isn't used.
    About a quarter of the clips (picked by name, so always the same ones) are kept out of training to test on."""
    import numpy as np
    import wake_clips
    X, y, hold = [], [], []
    for kind, label in (("caught", 1), ("missed", 1), ("false", 0), ("close", 0)):
        folder = wake_clips.DIR / kind
        if not folder.exists():
            continue
        for p in sorted(folder.glob("*.wav")):
            try:
                X.append(features(_read_wav(p)))
            except Exception as e:
                print(f"[WakeLearn] {p.name}: {e}")
                continue
            y.append(label)
            hold.append(int(hashlib.md5(p.name.encode()).hexdigest(), 16) % 4 == 0)
    if not X:
        return np.zeros((0, DIM)), np.zeros(0), np.zeros(0, dtype=bool)
    return np.array(X), np.array(y, dtype=np.float64), np.array(hold)


# ── the check itself (logistic regression, plain numpy) ──────────────────────────────────────────────────────────
def _sig(z):
    import numpy as np
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def prob(m: dict, X):
    """Chance each row is "Jarvis"."""
    return _sig(((X - m["mu"]) / m["sd"]) @ m["w"] + m["b"])


def fit(X, y, start: dict | None = None, epochs: int = 400, lr: float = 0.2, l2: float = 1e-3) -> dict:
    """Train from `start` (the shared check) or from zero. Both sides count equally however many clips each has."""
    import numpy as np
    if start is not None:
        mu, sd, w, b = start["mu"], start["sd"], start["w"].copy(), float(start["b"])
    else:
        mu, sd = X.mean(axis=0), X.std(axis=0) + 1e-6
        w, b = np.zeros(X.shape[1]), 0.0
    Z = (X - mu) / sd
    pos = max(1.0, y.sum())
    neg = max(1.0, len(y) - y.sum())
    cw = np.where(y > 0.5, 0.5 / pos, 0.5 / neg)
    for _ in range(epochs):
        g = (_sig(Z @ w + b) - y) * cw
        w -= lr * (Z.T @ g + l2 * w)
        b -= lr * g.sum()
    return {"w": w, "b": b, "mu": mu, "sd": sd}


def judge(m: dict, X, y) -> dict:
    """On clips it didn't learn from: the highest blocking line that wrongly blocks at most MAX_MISS of the real
    "Jarvis" clips, and how many of the mistakes it blocks there."""
    import numpy as np
    p = prob(m, X)
    pos, neg = p[y > 0.5], p[y < 0.5]
    if len(pos) < 4 or len(neg) < 4:
        return {"t": 0.0, "blocked": 0.0, "missed": 0.0, "ok": False}
    allowed = int(np.floor(MAX_MISS * len(pos)))
    t = float(np.sort(pos)[allowed]) if allowed < len(pos) else 0.0     # (block below this: at most `allowed` real ones)
    t = min(t, 0.5)
    blocked = float((neg < t).mean())
    missed = float((pos < t).mean())
    return {"t": t, "blocked": blocked, "missed": missed, "ok": blocked >= MIN_BLOCK and missed <= MAX_MISS}


# ── in use: when the wake detector fires ─────────────────────────────────────────────────────────────────────────
def _use(m: dict | None):
    _active["m"] = m


def _receive_only(d: dict) -> dict | None:
    """The shared check for a copy that said no (or hasn't been asked): strict bar, off after one wrong block."""
    sh = d.get("shared") or {}
    if not sh or d.get("ro_off_round") == sh.get("round"):
        return None
    m = _unpack(sh)
    if m is not None:
        m["t"], m["from"] = RO_T, "shared (receive-only)"
    return m


def receive_only_step(force: bool = False) -> str:
    """Download the newest signed shared check. Nothing is kept, learned or sent (Dec 7)."""
    if consented():
        return "consented"
    d = _load()
    if not force and time.time() - float(d.get("ro_fetched_at", 0)) < RO_EVERY:
        return "not due"
    shared = fetch_shared()
    d = _load()
    d["ro_fetched_at"] = time.time()
    if shared is not None:
        d["shared"] = {**_pack(shared), "round": shared["round"], "n": shared.get("n", 0)}
    _save(d)
    load_active()
    m = _active["m"]
    msg = (f"using the shared check, round {d['shared'].get('round')} (receive-only: nothing sent)" if m is not None
           else "no shared check to use")
    print(f"[WakeLearn] {msg}")
    return msg


def load_active():
    d = _load()
    if not consented():
        _use(_receive_only(d))
        return
    pick = d.get("use")
    if pick is None and "last" not in d:                 # (Dec 7: turned on but not enough clips to test yet: the
        _use(_receive_only(d))                           #  careful receive-only version meanwhile)
        return
    m = _unpack(d.get(pick) or {}) if pick in ("shared", "personal") else None
    if m is not None and "t" in (d.get(pick) or {}):
        m["t"] = float(d[pick]["t"])
        m["from"] = pick
    _use(m)


def should_block(frames) -> tuple[bool, float | None]:
    """The detector fired: is the check sure nobody said "Jarvis"? (False, None) when there's no check in use."""
    m = _active["m"]
    if m is None or time.time() < _block["off_until"]:
        return False, None
    if m.get("from") == "shared (receive-only)" or not consented():
        if m.get("from") != "shared (receive-only)":
            return False, None
        if _block["clip"] and time.time() - _block["t"] <= BAD_BLOCK_GAP:
            return False, None                           # (said it again right away: let it through, and woke()
                                                         #  then switches the check off)
    try:
        import numpy as np
        pcm = np.concatenate([np.asarray(f, dtype=np.int16).reshape(-1) for f in frames])
        p = float(prob(m, features(pcm)[None, :])[0])
    except Exception as e:
        print(f"[WakeLearn] check failed: {e}")
        return False, None
    if p < float(m.get("t", 0.0)):
        _block.update(t=time.time(), clip=list(frames))
        return True, p
    return False, p


def woke():
    """He woke (a detector wake that was confirmed, or "Jarvis" heard in the words). Right after a block, that block
    was probably wrong: the clip is kept as a miss, and two in a day switch the check off until the next retrain."""
    if not _block["clip"] or time.time() - _block["t"] > BAD_BLOCK_GAP:
        return
    clip, _block["clip"] = _block["clip"], None
    if (_active["m"] or {}).get("from") == "shared (receive-only)":   # (receive-only: one wrong block = off until
        d = _load()                                      #  a newer shared round comes out)
        d["ro_off_round"] = (d.get("shared") or {}).get("round")
        _save(d)
        _use(None)
        if consented():                                  # (turned on: the clip is kept as a miss, as usual)
            try:
                import wake_clips
                wake_clips.save("missed", clip, 0.0, 2.0, note="blocked by the shared check, then he woke right after")
            except Exception:
                pass
        print("[WakeLearn] the shared check blocked a real 'Jarvis': off until a newer version comes out")
        return
    try:
        import wake_clips
        wake_clips.save("missed", clip, 0.0, 2.0, note="blocked by the wake check, then he woke right after")
    except Exception:
        pass
    now = time.time()
    _block["bad"] = [t for t in _block["bad"] if now - t < 86400] + [now]
    print("[WakeLearn] the wake check blocked a real 'Jarvis' (saved as a miss)")
    if len(_block["bad"]) >= 2:
        _block["off_until"] = now + 86400 * 7
        d = _load()
        d["use"] = None
        _save(d)
        _use(None)
        print("[WakeLearn] wake check switched off until the next retrain (blocked 'Jarvis' twice today)")


# ── Firebase (the same project and sign-in as Report a bug) ──────────────────────────────────────────────────────
def _fb():
    import bug_report
    return bug_report


def _signed_text(m: dict) -> bytes:
    core = {k: m[k] for k in ("w", "b", "mu", "sd", "round", "n")}
    return ("jarvis-wake-check\n" + hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()).encode()


def fetch_shared() -> dict | None:
    """The newest shared check, if its signature is the owner's."""
    import update_channel as uc
    try:
        d = uc._get("wake_learn/shared")
    except Exception as e:
        print(f"[WakeLearn] couldn't fetch the shared check: {e}")
        return None
    if not d or "sig" not in d:
        return None
    try:
        good = uc.verify(bytes.fromhex(uc.UPDATE_PUBKEY), _signed_text(d), bytes.fromhex(d["sig"]))
    except Exception:
        good = False
    if not good:
        print("[WakeLearn] shared check thrown away: not signed by the owner")
        return None
    m = _unpack(d)
    if m is not None:
        m["round"], m["n"] = int(d.get("round", 0)), int(d.get("n", 0))
    return m


def _share(personal: dict, shared: dict, n: int):
    """Send what was learned: the change since the shared check (clipped, with noise). About 1 KB, no audio."""
    import numpy as np
    d = np.concatenate([personal["w"] - shared["w"], [personal["b"] - shared["b"]]])
    norm = float(np.linalg.norm(d))
    if norm > CLIP_NORM:
        d *= CLIP_NORM / norm
    d = d + np.random.normal(0.0, NOISE, d.shape)
    br = _fb()
    uid, tok = br._token()
    body = {"round": int(shared["round"]), "delta": _enc(d), "n": int(min(n, N_CAP)), "at": {".sv": "timestamp"}}
    br._post(f"{br.DB_URL.rstrip('/')}/wake_learn/updates/{uid}.json?auth={tok}", body, method="PUT")
    print(f"[WakeLearn] shared what it learned (round {shared['round']}, {len(body['delta'])} characters, no audio)")


# ── the owner: combine everyone's changes, sign, publish ─────────────────────────────────────────────────────────
def _publish(m: dict, round_: int, n: int) -> str:
    import update_channel as uc
    br = _fb()
    out = _pack(m)
    out = {k: out[k] for k in ("w", "b", "mu", "sd")}
    out.update(round=int(round_), n=int(n))
    out["sig"] = uc.sign(uc._seed(), _signed_text(out)).hex()
    out["at"] = {".sv": "timestamp"}
    uid, tok = br._token()
    br._post(f"{br.DB_URL.rstrip('/')}/wake_learn/shared.json?auth={tok}", out, method="PUT")
    print(f"[WakeLearn] published shared wake check round {round_} ({n} clips' worth)")
    return f"round {round_}"


def aggregate(shared: dict | None, own: dict | None, own_n: int) -> str:
    """Owner: round 1 = his own check. After that: the shared check + the weighted average of everyone's changes."""
    import numpy as np
    d = _load()
    if shared is None:
        if own is None:
            return ""
        d["last_publish"] = time.time()
        _save(d)
        return _publish(own, 1, own_n)
    if time.time() - float(d.get("last_publish", 0)) < AGG_MIN_GAP:
        return ""
    import update_channel as uc
    br = _fb()
    uid, tok = br._token()
    ups = uc._get("wake_learn/updates", auth=tok) or {}
    mine = [(k, u) for k, u in ups.items() if isinstance(u, dict) and int(u.get("round", -1)) == int(shared["round"])]
    if len(mine) < AGG_MIN_UPDATES:
        return ""
    total, acc = 0, np.zeros(DIM + 1)
    for _, u in mine:
        try:
            delta = _dec(u["delta"])
            n = max(1, min(int(u.get("n", 1)), N_CAP))
        except Exception:
            continue
        if len(delta) != DIM + 1 or not np.all(np.isfinite(delta)) or np.linalg.norm(delta) > CLIP_NORM * 3:
            continue                                          # (malformed or tampered: left out)
        acc += n * delta
        total += n
    if not total:
        return ""
    step = acc / total
    new = {"w": shared["w"] + step[:-1], "b": shared["b"] + float(step[-1]), "mu": shared["mu"], "sd": shared["sd"]}
    res = _publish(new, int(shared["round"]) + 1, int(shared.get("n", 0)) + total)
    done = [k for k, u in ups.items() if not isinstance(u, dict) or int(u.get("round", -1)) <= int(shared["round"])]
    for k in done:                                        # (this round's and any older ones: used up)
        try:
            br._post(f"{br.DB_URL.rstrip('/')}/wake_learn/updates/{k}.json?auth={tok}", method="DELETE")
        except Exception:
            pass
    d = _load()
    d["last_publish"] = time.time()
    _save(d)
    return res


# ── once a day: learn, pick, share ───────────────────────────────────────────────────────────────────────────────
def step(force: bool = False) -> str:
    """Learn from this PC's clips, pick the check to use, share the change. Returns a short note."""
    if not consented():
        return "off"
    with _lock:
        d = _load()
        if not force and time.time() - float(d.get("trained_at", 0)) < TRAIN_EVERY:
            return "not due"
        shared = fetch_shared()
        X, y, hold = dataset()
        d = _load()
        d["trained_at"] = time.time()
        if shared is not None:
            d["shared"] = {**_pack(shared), "round": shared["round"], "n": shared.get("n", 0)}
        n_pos, n_neg = int(y.sum()), int(len(y) - y.sum())
        note = f"{n_pos} 'Jarvis' / {n_neg} mistake clips"
        if n_pos < MIN_POS or n_neg < MIN_NEG:
            _save(d)
            load_active()                                # (Dec 7: the careful shared version meanwhile)
            print(f"[WakeLearn] not enough clips yet ({note})")
            return f"waiting for clips ({note})"
        tr = ~hold
        personal = fit(X[tr], y[tr], start=shared)
        res_p = judge(personal, X[hold], y[hold])
        res_s = judge(shared, X[hold], y[hold]) if shared is not None else {"ok": False, "blocked": 0.0}
        best = None
        if res_p["ok"] and (not res_s["ok"] or res_p["blocked"] >= res_s["blocked"]):
            best, res = "personal", res_p
        elif res_s["ok"]:
            best, res = "shared", res_s
        final = fit(X, y, start=shared)                       # (the one kept: learned from every clip)
        d["personal"] = {**_pack(final), "t": res_p["t"]}
        if shared is not None:
            d["shared"]["t"] = res_s.get("t", 0.0)
        d["use"] = best
        d["last"] = {"at": time.strftime("%Y-%m-%d %H:%M"), "clips": note, "personal": res_p, "shared": res_s,
                     "use": best}
        _save(d)
        load_active()
        msg = (f"using the {best} check (blocks {res['blocked']:.0%} of mistakes, missed {res['missed']:.0%} "
               f"of 'Jarvis' on clips it hadn't seen)" if best else "no check good enough yet")
        print(f"[WakeLearn] {note}: {msg}")
        try:
            if shared is not None and d.get("shared_round") != shared["round"]:
                _share(final, shared, len(y))
                d = _load()
                d["shared_round"] = shared["round"]
                _save(d)
            if owner():
                aggregate(shared, final if shared is None else None, len(y))
        except Exception as e:
            print(f"[WakeLearn] sharing didn't go through ({str(e)[:120]}); next time")
        return msg


def start():
    """Background: load the check in use, then learn / share every few hours (only if it's on)."""
    load_active()

    def loop():
        time.sleep(300)                                       # (not while he's starting up)
        while True:
            try:
                if consented():
                    step()
                else:
                    receive_only_step()
            except Exception as e:
                print(f"[WakeLearn] {e}")
            time.sleep(LOOP_EVERY)
    threading.Thread(target=loop, daemon=True, name="wake-learn").start()


# ── the opt-in card (friends' copies, once) ──────────────────────────────────────────────────────────────────────
CAPS_LINES = [                      # (owner: "it does not record you all the time" first read like "sometimes it does")
    "IT NEVER SENDS ANY AUDIO, CLIPS OR WORDS.",
    "NO RECORDING EVER LEAVES THIS PC.",
    "IT ONLY SENDS THE NUMBERS IT LEARNED.",
]
DOES_LINES = [
    "Keeps a few seconds of sound only when Jarvis gets his name wrong, on this PC. Those clips are deleted after "
    "two weeks.",
    "Learns from them on this PC.",
    "Shares only the numbers it learned (about 1 KB, with a little noise mixed in), and gets back numbers learned "
    "by everyone who turned this on.",
    "Tests every new version on this PC first, and only uses it if it's better.",
    "Can be turned off any time in Settings > Talking.",
]


def make_consent_card(parent, on_done=None):
    """Calm Graphite card over the window: the "doesn't" lines in capitals first, then what it does."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

    SURF, LINE = "#1f1f1d", "#2e2e2b"
    TEXT, DIM, ACC, BG = "#e9e7e2", "#a3a098", "#6a98d6", "#161615"
    FONT = "Segoe UI"
    try:                                         # b372: the Classic window's navy and cyan (Window style)
        import theme as _theme
        if not _theme.is_new():
            _C = _theme.CLASSIC
            SURF, LINE, TEXT, DIM, ACC, BG = _C["surf"], _C["line"], _C["text"], _C["dim"], _C["acc"], _C["bg"]
    except Exception:
        pass

    def lab(text, color, size, bold=False):
        lb = QLabel(text)
        f = QFont(FONT, size)
        if bold:
            f.setWeight(QFont.Weight.DemiBold)
        lb.setFont(f)
        lb.setWordWrap(True)
        lb.setStyleSheet(f"color: {color}; background: transparent;")
        return lb

    class Card(QFrame):
        def __init__(self):
            super().__init__(parent)
            self.setObjectName("wlShade")
            self.setStyleSheet("#wlShade { background: rgba(0, 0, 0, 150); border-radius: 10px; }")
            self.setGeometry(parent.rect())
            box = QFrame(self)
            box.setObjectName("wlBox")
            box.setStyleSheet(f"#wlBox {{ background: {SURF}; border: 1px solid {LINE}; border-radius: 14px; }}")
            self.box = box
            v = QVBoxLayout(box)
            v.setContentsMargins(26, 22, 26, 20)
            v.setSpacing(8)
            v.addWidget(lab("Help Jarvis hear everyone better?", TEXT, 14, True))
            v.addSpacing(4)
            for line in CAPS_LINES:
                v.addWidget(lab(line, TEXT, 10, True))
            v.addSpacing(8)
            v.addWidget(lab("What it does", DIM, 9, True))
            for line in DOES_LINES:
                row = QHBoxLayout()
                row.setSpacing(8)
                dot = lab("•", DIM, 10)
                dot.setFixedWidth(10)
                dot.setAlignment(Qt.AlignmentFlag.AlignTop)
                row.addWidget(dot)
                row.addWidget(lab(line, DIM, 10), 1)
                v.addLayout(row)
            v.addSpacing(10)
            btns = QHBoxLayout()
            btns.addStretch()
            no = QPushButton("No thanks")
            no.setCursor(Qt.CursorShape.PointingHandCursor)
            no.setStyleSheet(f"QPushButton {{ background: transparent; color: {DIM}; border: none; padding: 7px 12px; "
                             f"font: 10pt '{FONT}'; }} QPushButton:hover {{ color: {TEXT}; }}")
            yes = QPushButton("Turn on")
            yes.setCursor(Qt.CursorShape.PointingHandCursor)
            yes.setFixedHeight(32)
            yes.setStyleSheet(f"QPushButton {{ background: {ACC}; color: {BG}; border: none; border-radius: 7px; "
                              f"padding: 0 18px; font: 600 10pt '{FONT}'; }}")
            no.clicked.connect(lambda: self.done(False))
            yes.clicked.connect(lambda: self.done(True))
            btns.addWidget(no)
            btns.addWidget(yes)
            v.addLayout(btns)
            self.place()
            self.show()
            self.raise_()

        def place(self):
            self.setGeometry(parent.rect())
            w = min(520, parent.width() - 40)
            self.box.setFixedWidth(w)
            self.box.adjustSize()
            h = self.box.sizeHint().height()
            self.box.setGeometry((self.width() - w) // 2, max(20, (self.height() - h) // 2), w, h)

        def done(self, on: bool):
            set_consent(on)
            if on:
                load_active()
            self.hide()
            self.deleteLater()
            if on_done:
                try:
                    on_done(on)
                except Exception:
                    pass

    return Card()
