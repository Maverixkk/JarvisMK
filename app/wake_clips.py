"""WAKE CLIPS: short recordings of the moments the wake word goes wrong, to retrain it on (owner's copy only).

Nov 23-24 (owner: "So what would it take for us to have what elexa has, she never fails and she never hears me say it
when I didn't" ... "Wouldn't that take him recording non stop?" ... "just save it every time he mishears then it gets
better" ... "Que that change up to the next time I'm on" / "Alrighty go ahead"):

He still listens the way he always has (a couple of seconds in memory, thrown away as it goes). Only these moments
are saved, as ~2-3 s WAV clips with a small .json beside each (what was heard, the detector's score):
  false    the detector fired, but the check found no "Jarvis"          -> a NOT-Jarvis example
  missed   "Jarvis" was heard in the words, but the detector never fired -> a Jarvis example it missed
  close    the detector nearly fired on speech that wasn't "Jarvis"      -> a hard NOT-Jarvis example
  caught   1 in 4 real wakes                                             -> keeps it knowing what right sounds like
  unsure   he said "Jarvis" within a few seconds after speech that didn't wake him: maybe a miss, maybe not.
           Kept apart, never used for training without a listen first.
Clips stay on this PC (wake_clips\\<kind>\\), are capped per day, and go to the Recycle Bin after KEEP_DAYS.
Settings > Developer mode: "Learn from wake mistakes" (on/off) and "Wake clips" (opens the folder).
Not in friend copies (edition.public()).
"""
from __future__ import annotations

import json
import os
import random
import threading
import time
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent
DIR = BASE / "wake_clips"
CFG = BASE / "config" / "wake_clips.json"
KINDS = ("false", "missed", "close", "caught", "unsure")
PER_DAY = {"false": 60, "missed": 60, "close": 40, "caught": 25, "unsure": 30}
CAUGHT_ODDS = 0.25
KEEP_DAYS = 14
UNSURE_GAP = 6.0                       # seconds: "Jarvis" this soon after speech that didn't wake him
RATE = 16000
_lock = threading.Lock()
_last = {"audio": None, "t": 0.0, "text": "", "peak": 0.0}     # the last speech that didn't wake him
_tidied = [0.0]


def available() -> bool:
    """The owner's copy, or a friend's that turned on shared learning (wake_learn.py)."""
    try:
        import edition
        if not edition.public():
            return True
        import wake_learn
        return wake_learn.consented()
    except Exception:
        return False


def is_on() -> bool:
    if not available():
        return False
    try:
        return bool(json.loads(CFG.read_text(encoding="utf-8")).get("on", True))
    except Exception:
        return True


def set_on(on: bool):
    try:
        CFG.parent.mkdir(exist_ok=True)
        CFG.write_text(json.dumps({"on": bool(on)}), encoding="utf-8")
    except Exception as e:
        print(f"[WakeClips] {e}")


def open_folder():
    DIR.mkdir(exist_ok=True)
    try:
        os.startfile(str(DIR))                          # (Windows)
    except Exception as e:
        print(f"[WakeClips] {e}")


def _to_int16(audio):
    """frames (list of int16 arrays) or float32 -1..1 -> one int16 array."""
    import numpy as np
    if isinstance(audio, (list, tuple)):
        if not audio:
            return np.zeros(0, dtype=np.int16)
        return np.concatenate([np.asarray(f, dtype=np.int16).reshape(-1) for f in audio])
    a = np.asarray(audio)
    if a.dtype == np.int16:
        return a.reshape(-1)
    return (np.clip(a.astype(np.float32).reshape(-1), -1.0, 1.0) * 32767).astype(np.int16)


def _count_today(kind: str) -> int:
    day = time.strftime("%Y%m%d")
    try:
        return sum(1 for p in (DIR / kind).glob(f"{day}_*.wav"))
    except Exception:
        return 0


def _write(kind: str, pcm, info: dict):
    with _lock:
        if _count_today(kind) >= PER_DAY.get(kind, 30):
            return None
        folder = DIR / kind
        folder.mkdir(parents=True, exist_ok=True)
        name = time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}"
        path = folder / f"{name}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm.tobytes())
        meta = {"kind": kind, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(len(pcm) / RATE, 2)}
        meta.update({k: v for k, v in info.items() if v is not None})
        path.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=1, default=float),  # (Nov 24:
                                             encoding="utf-8")       # the score is a numpy float32: it failed every time)
    print(f"[WakeClips] saved a '{kind}' clip ({meta['seconds']} s)")
    return path


def save(kind: str, audio, start_s: float = 0.0, seconds: float = 3.0, **info):
    """Save a clip in the background (never holds up listening). audio: frames or float32; the clip is
    audio[start_s : start_s + seconds]."""
    if kind not in KINDS or not is_on() or audio is None:
        return
    if kind == "caught" and random.random() > CAUGHT_ODDS:
        return

    def run():
        try:
            pcm = _to_int16(audio)
            a = max(0, int(start_s * RATE))
            pcm = pcm[a:a + int(seconds * RATE)]
            if len(pcm) < RATE // 2:                     # (under half a second: nothing to learn from)
                return
            _write(kind, pcm, info)
            tidy()
        except Exception as e:
            print(f"[WakeClips] couldn't save a clip: {e}")
    threading.Thread(target=run, daemon=True).start()


# ── what main reports ────────────────────────────────────────────────────────────────────────────────────────────
def heard_no_wake(audio, text: str, peak: float, peak_s: float | None, threshold: float, model: str = ""):
    """Speech that didn't wake him. A near miss of the detector = 'close'; remembered for 'unsure'."""
    _last.update(audio=audio, t=time.time(), text=text, peak=peak)
    if peak >= threshold * 0.6:
        start = max(0.0, (peak_s or 0.0) - 1.6)
        save("close", audio, start, 2.4, heard=text, score=round(peak, 3), threshold=threshold, model=model)


def woke(how: str, clip=None, text: str = "", score: float | None = None, threshold: float | None = None,
         model: str = ""):
    """He woke. how: 'detector-false' (no "Jarvis" after all), 'detector' (a real wake by the detector),
    'words' (heard "Jarvis" in the words; the detector missed it)."""
    if how == "detector-false":
        save("false", clip, 0.0, 2.0, heard=text, score=score, threshold=threshold, model=model)
        return
    try:
        import wake_learn
        wake_learn.woke()                               # (a wake right after the check blocked one = a bad block)
    except Exception:
        pass
    if how == "detector":
        save("caught", clip, 0.0, 2.0, score=score, threshold=threshold, model=model)
    elif how == "words":
        save("missed", clip, 0.0, 2.5, heard=text, score=score, threshold=threshold, model=model)
    if _last["audio"] is not None and time.time() - _last["t"] <= UNSURE_GAP:
        save("unsure", _last["audio"], 0.0, 3.0, heard=_last["text"], score=round(_last["peak"], 3),
             threshold=threshold, model=model, note="said 'Jarvis' right after this; maybe a miss")
    _last.update(audio=None, t=0.0)


def tidy():
    """Clips older than KEEP_DAYS go to the Recycle Bin (at most once an hour)."""
    if time.time() - _tidied[0] < 3600:
        return
    _tidied[0] = time.time()
    cutoff = time.time() - KEEP_DAYS * 86400
    old = [p for k in KINDS for p in (DIR / k).glob("*.*") if p.stat().st_mtime < cutoff] if DIR.exists() else []
    if not old:
        return
    try:
        from send2trash import send2trash
        for p in old:
            send2trash(str(p))
        print(f"[WakeClips] {len(old)} old clip files to the Recycle Bin")
    except Exception as e:
        print(f"[WakeClips] tidy: {e}")
