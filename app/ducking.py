"""Turn Spotify (and other media) down a bit while Jarvis is talking, then back up when he's done.

Uses Windows' per-app volume, so only the music dips — his own voice is untouched. Ref-counted so it stays
ducked smoothly across a multi-sentence reply, and restores a moment after he stops. Config: duck_music (on).
"""
import threading
import time

DUCK_TO = 0.30                   # music drops to 30% while he talks
APPS = ("spotify.exe", "chrome.exe", "msedge.exe", "opera.exe", "brave.exe", "firefox.exe", "vlc.exe")
_depth = 0
_saved = {}                      # session -> original volume
_lock = threading.Lock()
_restore_timer = None


def _enabled() -> bool:
    import json
    from pathlib import Path
    try:
        return json.loads((Path(__file__).resolve().parent / "config" / "api_keys.json")
                          .read_text(encoding="utf-8")).get("duck_music", True)
    except Exception:
        return True


def _sessions():
    from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume
    out = []
    for s in AudioUtilities.GetAllSessions():
        try:
            proc = s.Process
            if proc and proc.name().lower() in APPS:
                out.append(s._ctl.QueryInterface(ISimpleAudioVolume))
        except Exception:
            continue
    return out


def _do_duck():
    try:
        for vol in _sessions():
            try:
                cur = vol.GetMasterVolume()
                if cur > DUCK_TO + 0.02:
                    _saved[vol] = cur
                    vol.SetMasterVolume(DUCK_TO, None)
            except Exception:
                continue
    except Exception as e:
        print(f"[Ducking] {e}")


def _do_restore():
    for vol, cur in list(_saved.items()):
        try:
            vol.SetMasterVolume(cur, None)
        except Exception:
            pass
    _saved.clear()


def start():
    """Jarvis started talking."""
    global _depth, _restore_timer
    if not _enabled():
        return
    with _lock:
        if _restore_timer is not None:
            _restore_timer.cancel()
            _restore_timer = None
        _depth += 1
        if _depth == 1:
            threading.Thread(target=_do_duck, daemon=True).start()


def stop():
    """Jarvis finished a line (restores shortly after, so gaps between sentences don't bounce the volume)."""
    global _depth, _restore_timer
    with _lock:
        _depth = max(0, _depth - 1)
        if _depth == 0:
            if _restore_timer is not None:
                _restore_timer.cancel()
            _restore_timer = threading.Timer(0.5, _do_restore)
            _restore_timer.daemon = True
            _restore_timer.start()
