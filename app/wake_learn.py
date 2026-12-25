from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "wake_learn.json"
DIM = 192
MAX_MISS = 0.02
MIN_BLOCK = 0.2
MIN_POS, MIN_NEG = 15, 15
CLIP_NORM, NOISE = 2.0, 0.02
N_CAP = 200
TRAIN_EVERY = 20 * 3600
LOOP_EVERY = 3 * 3600
AGG_MIN_UPDATES = 2
AGG_MIN_GAP = 3 * 86400
BAD_BLOCK_GAP = 6.0
RO_T = 0.02
RO_EVERY = 20 * 3600
_lock = threading.Lock()
_emb = [None]
_active = {"m": None}
_block = {"t": 0.0, "clip": None, "bad": [], "off_until": 0.0}
SHOW_CONSENT = [None]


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
        load_active()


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


def _embedder():
    if _emb[0] is None:
        from openwakeword.utils import AudioFeatures
        _emb[0] = AudioFeatures(ncpu=1)
    return _emb[0]


def features(pcm) -> "object | None":
    import numpy as np
    pcm = np.asarray(pcm, dtype=np.int16).reshape(-1)
    if len(pcm) < 16000:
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


def _sig(z):
    import numpy as np
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def prob(m: dict, X):
    return _sig(((X - m["mu"]) / m["sd"]) @ m["w"] + m["b"])


def fit(X, y, start: dict | None = None, epochs: int = 400, lr: float = 0.2, l2: float = 1e-3) -> dict:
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
    import numpy as np
    p = prob(m, X)
    pos, neg = p[y > 0.5], p[y < 0.5]
    if len(pos) < 4 or len(neg) < 4:
        return {"t": 0.0, "blocked": 0.0, "missed": 0.0, "ok": False}
    allowed = int(np.floor(MAX_MISS * len(pos)))
    t = float(np.sort(pos)[allowed]) if allowed < len(pos) else 0.0
    t = min(t, 0.5)
    blocked = float((neg < t).mean())
    missed = float((pos < t).mean())
    return {"t": t, "blocked": blocked, "missed": missed, "ok": blocked >= MIN_BLOCK and missed <= MAX_MISS}


def _use(m: dict | None):
    _active["m"] = m


def _receive_only(d: dict) -> dict | None:
    sh = d.get("shared") or {}
    if not sh or d.get("ro_off_round") == sh.get("round"):
        return None
    m = _unpack(sh)
    if m is not None:
        m["t"], m["from"] = RO_T, "shared (receive-only)"
    return m


def receive_only_step(force: bool = False) -> str:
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
    if pick is None and "last" not in d:
        _use(_receive_only(d))
        return
    m = _unpack(d.get(pick) or {}) if pick in ("shared", "personal") else None
    if m is not None and "t" in (d.get(pick) or {}):
        m["t"] = float(d[pick]["t"])
        m["from"] = pick
    _use(m)


def should_block(frames) -> tuple[bool, float | None]:
    m = _active["m"]
    if m is None or time.time() < _block["off_until"]:
        return False, None
    if m.get("from") == "shared (receive-only)" or not consented():
        if m.get("from") != "shared (receive-only)":
            return False, None
        if _block["clip"] and time.time() - _block["t"] <= BAD_BLOCK_GAP:
            return False, None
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
    if not _block["clip"] or time.time() - _block["t"] > BAD_BLOCK_GAP:
        return
    clip, _block["clip"] = _block["clip"], None
    if (_active["m"] or {}).get("from") == "shared (receive-only)":
        d = _load()
        d["ro_off_round"] = (d.get("shared") or {}).get("round")
        _save(d)
        _use(None)
        if consented():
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


def _fb():
    import bug_report
    return bug_report


def _signed_text(m: dict) -> bytes:
    core = {k: m[k] for k in ("w", "b", "mu", "sd", "round", "n")}
    return ("jarvis-wake-check\n" + hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()).encode()


def fetch_shared() -> dict | None:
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
    try:
        import support
        if support.unsupported():
            print(f"[WakeLearn] not shared: {support.line('wake')}")
            return
    except Exception:
        pass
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


DELTA_MAX = CLIP_NORM + 0.5
STEP_MAX = 1.0
OUTLIER_X = 3.0
NEW_DAYS = 7
NEW_WEIGHT = 0.05
MIN_WEIGHT = 1.5
WORSE_SLACK = 0.05
MARGIN_MIN = 0.2
_SKIP_LOG = [0.0]


def _sender_weight(uid: str, installs: dict, me: str, now_ms: float) -> float:
    if uid == me:
        return 1.0
    inst = installs.get(uid) if isinstance(installs, dict) else None
    try:
        first = float((inst or {}).get("first"))
    except (TypeError, ValueError):
        return NEW_WEIGHT
    age_days = (now_ms - first) / 86_400_000
    if age_days < 1:
        return NEW_WEIGHT
    return max(NEW_WEIGHT, min(1.0, age_days / NEW_DAYS))


def _weighted_median(D, wts):
    import numpy as np
    out = np.empty(D.shape[1])
    half = wts.sum() / 2.0
    for j in range(D.shape[1]):
        order = np.argsort(D[:, j])
        cum = np.cumsum(wts[order])
        out[j] = D[order[np.searchsorted(cum, half)], j]
    return out


def combine(rows) -> tuple:
    import numpy as np
    good = [(k, dl, w) for k, dl, w in rows if len(dl) == DIM + 1 and np.all(np.isfinite(dl))
            and np.linalg.norm(dl) <= DELTA_MAX and w > 0]
    too_big = len(rows) - len(good)
    if len(good) < AGG_MIN_UPDATES:
        return None, f"only {len(good)} usable change(s) ({too_big} left out as malformed or too big)"
    D = np.array([dl for _, dl, _ in good])
    W = np.array([w for _, _, w in good], dtype=np.float64)
    mid = _weighted_median(D, W)
    dist = np.linalg.norm(D - mid, axis=1)
    typical = float(np.median(dist))
    keep = dist <= max(OUTLIER_X * typical, 0.25)
    if keep.sum() < AGG_MIN_UPDATES or W[keep].sum() < MIN_WEIGHT:
        return None, (f"not enough trusted weight ({W[keep].sum():.2f} from {int(keep.sum())} senders; "
                      f"{int((~keep).sum())} far from the rest, {too_big} too big)")
    step = _weighted_median(D[keep], W[keep])
    norm = float(np.linalg.norm(step))
    if norm > STEP_MAX:
        step = step * (STEP_MAX / norm)
    return step, (f"{int(keep.sum())} senders (weight {W[keep].sum():.2f}); left out: {int((~keep).sum())} far from "
                  f"the rest, {too_big} too big")


def safe_to_publish(new: dict, cur: dict, X, y, hold, best_blocked: float = 0.0) -> tuple[bool, str]:
    import numpy as np
    pos_all = X[y > 0.5]
    if len(pos_all) < MIN_POS or int((y < 0.5).sum()) < MIN_NEG:
        return False, f"not enough of your clips to test it on ({len(pos_all)} 'Jarvis' / {int((y < 0.5).sum())} mistakes)"
    p_new, p_cur = prob(new, pos_all), prob(cur, pos_all)
    ro_new, ro_cur = float((p_new < RO_T).mean()), float((p_cur < RO_T).mean())
    if ro_new > ro_cur:
        return False, f"it would block {ro_new:.0%} of your real 'Jarvis' clips for copies that didn't opt in (now {ro_cur:.0%})"
    low_new, low_cur = float(np.percentile(p_new, 5)), float(np.percentile(p_cur, 5))
    if low_new < min(MARGIN_MIN, low_cur):
        return False, (f"your quietest real 'Jarvis' clips would score {low_new:.2f} (must stay at least "
                       f"{min(MARGIN_MIN, low_cur):.2f}): it's drifting towards blocking them")
    res_new, res_cur = judge(new, X[hold], y[hold]), judge(cur, X[hold], y[hold])
    if res_new["missed"] > MAX_MISS:
        return False, f"it misses {res_new['missed']:.0%} of your real 'Jarvis' clips it hadn't seen"
    floor = max(res_cur["blocked"], best_blocked) - WORSE_SLACK
    if res_new["blocked"] < floor:
        return False, f"it catches fewer mistakes ({res_new['blocked']:.0%}, the best so far {floor + WORSE_SLACK:.0%})"
    return True, (f"blocks {ro_new:.0%} of real 'Jarvis' at the strict bar (quietest score {low_new:.2f}), catches "
                  f"{res_new['blocked']:.0%} of mistakes")


def aggregate(shared: dict | None, own: dict | None, own_n: int, data=None) -> str:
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

    def rnd(u):
        try:
            return int(u.get("round", -1))
        except (TypeError, ValueError):
            return -1
    mine = [(k, u) for k, u in ups.items() if isinstance(u, dict) and rnd(u) == int(shared["round"])]
    if len(mine) < AGG_MIN_UPDATES:
        return ""
    try:
        installs = uc._get("installs", auth=tok) or {}
    except Exception as e:
        print(f"[WakeLearn] couldn't read installs ({str(e)[:80]}): every other sender counts as new")
        installs = {}
    try:
        import support
        vers = support.releases()
        before = len(mine)
        mine = [(k, u) for k, u in mine if k == uid or not isinstance(installs.get(k), dict)
                or support.supported(str(installs[k].get("version", "")), vers)]
        if len(mine) < before:
            print(f"[WakeLearn] left out {before - len(mine)} change(s) from versions that aren't supported any more")
        if len(mine) < AGG_MIN_UPDATES:
            return ""
    except Exception as e:
        print(f"[WakeLearn] couldn't check versions ({str(e)[:80]})")
    now_ms = time.time() * 1000
    rows = []
    for k, u in mine:
        try:
            rows.append((k, _dec(u["delta"]), _sender_weight(k, installs, uid, now_ms)))
        except Exception:
            continue

    def used_up():
        for k in [k for k, u in ups.items() if not isinstance(u, dict) or rnd(u) <= int(shared["round"])]:
            try:
                br._post(f"{br.DB_URL.rstrip('/')}/wake_learn/updates/{k}.json?auth={tok}", method="DELETE")
            except Exception:
                pass

    step, note = combine(rows)
    if step is None:
        if time.time() - _SKIP_LOG[0] > 3600:
            _SKIP_LOG[0] = time.time()
            print(f"[WakeLearn] not combining round {shared['round']} yet: {note}")
        return ""
    new = {"w": shared["w"] + step[:-1], "b": shared["b"] + float(step[-1]), "mu": shared["mu"], "sd": shared["sd"]}
    X, y, hold = data if data is not None else dataset()
    ok, why = safe_to_publish(new, shared, X, y, hold, float(d.get("best_blocked", 0.0)))
    if not ok:
        print(f"[WakeLearn] ✋ round {int(shared['round']) + 1} NOT published: {why}. ({note}) Its changes are thrown "
              f"away; the current check stays.")
        if not why.startswith("not enough of your clips"):
            used_up()
        d = _load()
        d["last_skip"] = {"at": time.strftime("%Y-%m-%d %H:%M"), "round": int(shared["round"]) + 1, "why": why}
        _save(d)
        return ""
    print(f"[WakeLearn] round {int(shared['round']) + 1} passed the test on your clips: {why}. ({note})")
    total = int(sum(1 for _ in rows))
    res = _publish(new, int(shared["round"]) + 1, int(shared.get("n", 0)) + total)
    used_up()
    d = _load()
    d["last_publish"] = time.time()
    try:
        d["best_blocked"] = max(float(d.get("best_blocked", 0.0)), judge(new, X[hold], y[hold])["blocked"])
    except Exception:
        pass
    _save(d)
    return res


def step(force: bool = False) -> str:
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
            load_active()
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
        final = fit(X, y, start=shared)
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
                aggregate(shared, final if shared is None else None, len(y), data=(X, y, hold))
        except Exception as e:
            print(f"[WakeLearn] sharing didn't go through ({str(e)[:120]}); next time")
        return msg


def start():
    load_active()

    def loop():
        time.sleep(300)
        while True:
            try:
                import wake_clips
                wake_clips.tidy()
            except Exception as e:
                print(f"[WakeLearn] {e}")
            try:
                if consented():
                    step()
                else:
                    receive_only_step()
            except Exception as e:
                print(f"[WakeLearn] {e}")
            time.sleep(LOOP_EVERY)
    threading.Thread(target=loop, daemon=True, name="wake-learn").start()


CAPS_LINES = [
    "IT NEVER SENDS ANY AUDIO, CLIPS OR WORDS.",
    "NO RECORDING EVER LEAVES THIS PC.",
    "IT ONLY SENDS THE NUMBERS IT LEARNED.",
]
DOES_LINES = [
    "Keeps a few seconds of sound when Jarvis gets his name wrong, and about 1 in 4 times he gets it right, on this "
    "PC. Those clips are deleted after two weeks.",
    "Learns from them on this PC.",
    "Shares only the numbers it learned (about 1 KB, with a little noise mixed in), and gets back numbers learned "
    "by everyone who turned this on.",
    "Tests every new version on this PC first, and only uses it if it's better.",
    "Can be turned off any time in Settings > Talking.",
]


def make_consent_card(parent, on_done=None):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

    SURF, LINE = "#1f1f1d", "#2e2e2b"
    TEXT, DIM, ACC, BG = "#e9e7e2", "#a3a098", "#6a98d6", "#161615"
    FONT = "Segoe UI"
    try:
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
