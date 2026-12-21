from __future__ import annotations

import json
import os
import queue
import threading
import time
from pathlib import Path

DUCK_TO = 0.33
FILE = Path(__file__).resolve().parent / "config" / "voice_duck.json"

_reasons: set = set()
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
        while not _jobs.empty():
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
    try:
        orig = json.loads(FILE.read_text(encoding="utf-8")).get("orig")
    except Exception:
        return
    for _ in range(20):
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


_start()
