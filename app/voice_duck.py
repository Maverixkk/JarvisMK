"""VOICE DUCKING (Dec 4, b339, owner's idea from a voice call: "whenever I talk, when you're talking, it lowers your
volume to show that it knows I'm talking… make him get quieter until it realizes I'm actually trying to talk over
him"). His choice of when:
  * Easy interrupt ON: he gets quieter as soon as you start talking over him; Easy interrupt still decides whether he
    stops (real words) or comes back up and carries on.
  * Easy interrupt OFF: he gets quieter when he hears "Jarvis", until you start talking (then he stops and listens).
    "Jarvis" and nothing else: he comes back up and carries on.

Only HIS voice dips: Windows' volume for Jarvis's own process (the same per-app control ducking.py uses for music).
Fades down in ~0.15 s, back up in ~0.3 s. The volume you set for him in the Windows mixer is kept and restored; if he
stops while ducked, the next start puts it back (config/voice_duck.json).
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
from pathlib import Path

DUCK_TO = 0.33                  # a third of his normal volume
FILE = Path(__file__).resolve().parent / "config" / "voice_duck.json"

_reasons: set = set()           # "talk" (Easy interrupt on, you're talking) / "wake" (heard "Jarvis")
_lock = threading.Lock()
_jobs: queue.Queue = queue.Queue()
_state = {"orig": None, "level": None, "thread": None}


def active() -> bool:
    return bool(_reasons)


def _session():
    from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume
    me = os.getpid()
    for s in AudioUtilities.GetAllSessions():
        try:
            if s.Process and s.Process.pid == me:
                return s._ctl.QueryInterface(ISimpleAudioVolume)
        except Exception:
            continue
    return None


def _fade(vol, to: float, secs: float):
    try:
        cur = float(vol.GetMasterVolume())
    except Exception:
        return
    steps = max(1, int(secs / 0.03))
    for i in range(1, steps + 1):
        try:
            vol.SetMasterVolume(cur + (to - cur) * i / steps, None)
        except Exception:
            return
        time.sleep(secs / steps)
    _state["level"] = to


def _worker():
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass
    _restore_after_crash()
    while True:
        want = _jobs.get()
        while not _jobs.empty():                         # (only the newest wish matters)
            want = _jobs.get_nowait()
        try:
            vol = _session()
            if vol is None:
                continue
            if want:
                if _state["orig"] is None:
                    _state["orig"] = float(vol.GetMasterVolume())
                    try:
                        FILE.write_text(json.dumps({"orig": _state["orig"]}), encoding="utf-8")
                    except Exception:
                        pass
                _fade(vol, _state["orig"] * DUCK_TO, 0.15)
            elif _state["orig"] is not None:
                _fade(vol, _state["orig"], 0.3)
                _state["orig"] = None
                try:
                    FILE.unlink()
                except Exception:
                    pass
        except Exception as e:
            print(f"[Duck] {e}")


def _restore_after_crash():
    """He stopped while ducked last time: put his volume back."""
    try:
        orig = json.loads(FILE.read_text(encoding="utf-8")).get("orig")
    except Exception:
        return
    for _ in range(20):                                  # (his audio session appears once he first makes a sound)
        try:
            vol = _session()
            if vol is not None:
                vol.SetMasterVolume(float(orig), None)
                FILE.unlink()
                print("[Duck] put his volume back after the last run")
                return
        except Exception:
            pass
        time.sleep(3)


def _start():
    if _state["thread"] is None:
        _state["thread"] = threading.Thread(target=_worker, daemon=True, name="voice-duck")
        _state["thread"].start()


def on(reason: str):
    with _lock:
        was = bool(_reasons)
        _reasons.add(reason)
        if not was:
            _start()
            _jobs.put(True)
            print(f"[Duck] 🔉 quieter ({reason})")


def off(reason: str | None = None):
    """reason=None: every reason (he finished talking, or stopped)."""
    with _lock:
        if not _reasons:
            return
        if reason is None:
            _reasons.clear()
        else:
            _reasons.discard(reason)
        if not _reasons:
            _jobs.put(False)
            print("[Duck] 🔊 back up")


_start()                                                  # (also puts the volume back if the last run ended ducked)
