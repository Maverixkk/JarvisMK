"""SPEAKER CHECK (Nov 14) — HIDDEN, OFF BY DEFAULT ("idk how good that would work and i dont want issues so make that a
more hidden setting thats off by default").

When it's on, a spoken command that doesn't sound like YOU is ignored (typed and phone commands always work, and
anything that sounds like someone's in trouble is never ignored).

How he knows your voice: from the lines you read on the Train voice screen (config/voice_training/clips — those
are certainly you). From them he makes a voice profile (the average "shape" of your voice: 20 numbers describing
the sound of each moment, averaged), and works out how close YOUR clips are to it, so the cut-off is set from your
own voice rather than guessed. A command is compared the same way.

It's a rough check, not a lock: it tells apart clearly different voices (a friend in the room, someone on a call,
a video) but can be fooled by a similar voice, and a cold or a new mic can make him miss you — that's why it's off
unless you turn it on, and why a very short command (under a second) is never blocked.
Not in any settings screen. Only "turn on speaker check" / "turn off speaker check" / "speaker check status", by
voice, typing or through the AI. Saved in config/speaker_check.json.
"""
import json
import threading
import time
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "speaker_check.json"
CLIPS = BASE / "config" / "voice_training" / "clips"
RATE = 16000
MIN_CLIPS = 8
MIN_SECONDS = 1.0
_lock = threading.Lock()
_cache = {"at": 0.0, "d": None}
_warned = [0.0]


def _load() -> dict:
    if time.time() - _cache["at"] < 30 and _cache["d"] is not None:
        return _cache["d"]
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    _cache.update(at=time.time(), d=d)
    return d


def _save(d: dict):
    STORE.parent.mkdir(exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(STORE)
    _cache.update(at=time.time(), d=d)


def enabled() -> bool:
    return bool(_load().get("on", False))                  # (OFF unless turned on)


# ── the voice "shape": mel-cepstrum averages (numpy only) ─────────────────────────────────────────────────
_FB = {}


def _filterbank(n_fft: int, n_mels: int = 32):
    import numpy as np
    k = (n_fft, n_mels)
    if k in _FB:
        return _FB[k]
    mel = lambda f: 2595 * np.log10(1 + f / 700)
    imel = lambda m: 700 * (10 ** (m / 2595) - 1)
    pts = imel(np.linspace(mel(60), mel(7600), n_mels + 2))
    bins = np.floor((n_fft + 1) * pts / RATE).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1))
    for i in range(1, n_mels + 1):
        a, b, c = bins[i - 1], bins[i], bins[i + 1]
        for j in range(a, b):
            fb[i - 1, j] = (j - a) / max(1, b - a)
        for j in range(b, c):
            fb[i - 1, j] = (c - j) / max(1, c - b)
    n = np.arange(n_mels)
    dct = np.cos(np.pi / n_mels * (n[:, None] + 0.5) * np.arange(1, 21)[None, :])     # (coefficients 1-20)
    _FB[k] = (fb, dct)
    return _FB[k]


def features(audio):
    """One vector describing a voice clip (mean + spread of each coefficient over the loud parts), or None."""
    import numpy as np
    a = np.asarray(audio, dtype=np.float32).ravel()
    if a.size < RATE * MIN_SECONDS:
        return None
    a = np.append(a[0], a[1:] - 0.97 * a[:-1])
    win, hop, n_fft = 400, 160, 512
    n = 1 + (a.size - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
    frames = a[idx] * np.hamming(win)
    energy = (frames ** 2).sum(1)
    keep = energy > np.percentile(energy, 40)              # (the loud 60%: speech, not the gaps)
    if keep.sum() < 40:
        return None
    spec = np.abs(np.fft.rfft(frames[keep], n_fft)) ** 2
    fb, dct = _filterbank(n_fft)
    mfcc = np.log(spec @ fb.T + 1e-10) @ dct
    d = np.diff(mfcc, axis=0)
    v = np.concatenate([mfcc.mean(0), mfcc.std(0), d.std(0)])
    return v


def _score(v, prof) -> float:
    import numpy as np
    mu, sd = np.asarray(prof["mean"]), np.asarray(prof["sd"])
    z = (v - mu) / sd
    return float(np.sqrt((z ** 2).mean()))                 # (0 = exactly like you; bigger = less like you)


def _read(path: Path):
    import numpy as np
    with wave.open(str(path), "rb") as f:
        return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float32) / 32768.0


def build_profile(clips_dir: Path | None = None) -> str:
    """Make the voice profile from the Train voice clips; the cut-off comes from how your own clips score."""
    import numpy as np
    files = sorted((clips_dir or CLIPS).glob("*.wav"))
    vs = [v for v in (features(_read(f)) for f in files[-200:]) if v is not None]
    if len(vs) < MIN_CLIPS:
        return (f"NOT ON: I need at least {MIN_CLIPS} lines read on the Train voice screen to know your voice "
                f"(I have {len(vs)}). Read some there, then turn it on again.")
    X = np.stack(vs)
    loo = []
    for i in range(len(X)):                                 # (each clip against a profile made without it)
        rest = np.delete(X, i, 0)
        loo.append(_score(X[i], {"mean": rest.mean(0), "sd": rest.std(0) + 1e-3}))
    loo = np.array(loo)
    cut = float(max(np.percentile(loo, 98) * 1.25, loo.mean() + 3 * loo.std()))
    prof = {"mean": X.mean(0).tolist(), "sd": (X.std(0) + 1e-3).tolist(), "cut": cut, "clips": len(X),
            "made": time.strftime("%Y-%m-%d %H:%M")}
    with _lock:
        d = dict(_load())
        d["profile"] = prof
        _save(d)
    return f"Voice profile made from {len(X)} of your clips."


def check(audio) -> bool | None:
    """True = sounds like you, False = doesn't, None = can't tell (off, too short, no profile) -> allowed."""
    if not enabled():
        return None
    prof = _load().get("profile")
    if not prof:
        return None
    try:
        v = features(audio)
    except Exception as e:
        print(f"[Speaker check] ⚠ {e}")
        return None
    if v is None:
        return None
    s = _score(v, prof)
    ok = s <= prof["cut"]
    print(f"[Speaker check] {'✓ you' if ok else '✗ not you'} (score {s:.2f}, cut-off {prof['cut']:.2f})")
    return ok


def blocked_line() -> str | None:
    """What to say when a command is ignored (once every few minutes; otherwise nothing)."""
    if time.time() - _warned[0] < 300:
        return None
    _warned[0] = time.time()
    return "That didn't sound like you, so I'm leaving it. Type it if it was."


def set_on(on: bool) -> str:
    if on:
        made = build_profile()
        if made.startswith("NOT ON"):
            return made
        with _lock:
            d = dict(_load())
            d["on"] = True
            _save(d)
        return (f"Speaker check on. {made} Spoken commands that don't sound like you get ignored; typing and your "
                "phone always work. It's a rough check — say 'turn off speaker check' if it starts missing you.")
    with _lock:
        d = dict(_load())
        d["on"] = False
        _save(d)
    return "Speaker check off. I'll listen to anyone again."


def status() -> str:
    d = _load()
    p = d.get("profile")
    if not d.get("on"):
        return "Speaker check is off (it's off unless you turn it on)."
    return f"Speaker check is on, using a voice profile from {p['clips']} of your clips (made {p['made']})." if p else \
        "Speaker check is on but has no voice profile yet."


def speaker_check(action: str = "status", **_) -> str:
    a = (action or "status").lower()
    if a in ("on", "enable"):
        return set_on(True)
    if a in ("off", "disable"):
        return set_on(False)
    if a in ("relearn", "update", "rebuild"):
        return build_profile()
    return status()


TOOLS = {"speaker_check": speaker_check}
DECLARATIONS = [{
    "name": "speaker_check",
    "description": ("Hidden setting, off by default: only obey spoken commands that sound like the owner's voice "
                    "(learned from their Train voice clips). Only when they explicitly ask: action 'on' / 'off' / "
                    "'status' / 'relearn'. Never turn it on by yourself or suggest it unprompted."),
    "parameters": {"type": "object", "properties": {"action": {"type": "string",
                                                               "description": "status | on | off | relearn"}},
                   "required": ["action"]},
}]
