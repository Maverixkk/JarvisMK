import json
import queue
import threading
from pathlib import Path

DUCK_TO = 0.30
APPS = ("spotify.exe", "chrome.exe", "msedge.exe", "opera.exe", "brave.exe", "firefox.exe", "vlc.exe")
FILE = Path(__file__).resolve().parent / "config" / "music_duck.json"
_depth = 0
_saved: list = []
_left: dict = {}
_lock = threading.Lock()
_jobs: queue.Queue = queue.Queue()
_thread = [None]
_restore_timer = None


def _enabled() -> bool:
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
            app = proc.name().lower() if proc else ""
            if app in APPS:
                out.append((s._ctl.QueryInterface(ISimpleAudioVolume), app))
        except Exception:
            continue
    return out


def _note():
    now = dict(_left)
    for _vol, app, cur in _saved:
        now[app] = cur
    try:
        if now:
            FILE.write_text(json.dumps(now), encoding="utf-8")
        else:
            FILE.unlink(missing_ok=True)
    except Exception:
        pass


def _do_duck():
    for vol, app in _sessions():
        try:
            cur = float(vol.GetMasterVolume())
            if cur > DUCK_TO + 0.02:
                _saved.append((vol, app, cur))
                vol.SetMasterVolume(DUCK_TO, None)
            elif app in _left and abs(cur - DUCK_TO) < 0.02:
                _saved.append((vol, app, float(_left[app])))
        except Exception:
            continue
    for _vol, app, _cur in _saved:
        _left.pop(app, None)
    _note()


def _do_restore():
    for vol, _app, cur in reversed(_saved):
        try:
            if abs(float(vol.GetMasterVolume()) - DUCK_TO) < 0.02:
                vol.SetMasterVolume(cur, None)
        except Exception:
            pass
    _saved.clear()
    _note()


def _worker():
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass
    try:
        _left.update({str(k): float(v) for k, v in json.loads(FILE.read_text(encoding="utf-8")).items()})
    except Exception:
        pass
    while True:
        down, done = _jobs.get()
        try:
            _do_duck() if down else _do_restore()
        except Exception as e:
            print(f"[Ducking] {e}")
        if done is not None:
            done.set()


def _ask(down: bool, done=None):
    if _thread[0] is None:
        _thread[0] = threading.Thread(target=_worker, daemon=True, name="music-duck")
        _thread[0].start()
    _jobs.put((down, done))


def _up():
    global _restore_timer
    with _lock:
        _restore_timer = None
        if _depth == 0:
            _ask(False)


def restore_now(wait: float = 1.0):
    global _depth, _restore_timer
    with _lock:
        if _thread[0] is None:
            return
        if _restore_timer is not None:
            _restore_timer.cancel()
            _restore_timer = None
        _depth = 0
        done = threading.Event()
        _ask(False, done)
    done.wait(wait)


def start():
    global _depth, _restore_timer
    if not _enabled():
        return
    with _lock:
        if _restore_timer is not None:
            _restore_timer.cancel()
            _restore_timer = None
        _depth += 1
        if _depth == 1:
            _ask(True)


def stop():
    global _depth, _restore_timer
    with _lock:
        _depth = max(0, _depth - 1)
        if _depth == 0:
            if _restore_timer is not None:
                _restore_timer.cancel()
            _restore_timer = threading.Timer(0.5, _up)
            _restore_timer.daemon = True
            _restore_timer.start()
