"""Nov 21 (owner, after "My window's covering most of the game, sir… Close my window and I'll look again"): Jarvis's
own windows are left out of the pictures he takes to LOOK at the screen (co-work and "look at my screen"), so he
sees what's behind them. Only for the moment the picture is taken: your own screenshots and screen shares still
show him. Not used for screen control or pressing things, which have to see what's really on top to click it.

Windows 10 (version 2004) and later: SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE). Older Windows, or if it's
refused: nothing changes, the picture is taken as before."""
import contextlib
import ctypes
import os
import threading
import time

WDA_NONE = 0x0
WDA_EXCLUDEFROMCAPTURE = 0x11
_lock = threading.Lock()
_depth = [0]
_hidden: list = []
_warned = [False]


def _own_windows() -> list:
    """Jarvis's visible top-level windows (this process only)."""
    out = []
    try:
        u = ctypes.windll.user32
        me = os.getpid()
        Proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def cb(h, _):
            pid = ctypes.c_ulong()
            u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
            if pid.value == me and u.IsWindowVisible(ctypes.c_void_p(h)):
                out.append(h)
            return True
        u.EnumWindows(Proto(cb), 0)
    except Exception:
        pass
    return out


def _set(h, v) -> bool:
    try:
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(ctypes.c_void_p(h), ctypes.c_uint(v)))
    except Exception:
        return False


@contextlib.contextmanager
def hidden():
    """with hide_self.hidden(): take the picture"""
    with _lock:
        _depth[0] += 1
        first = _depth[0] == 1
        if first:
            _hidden.clear()
            for h in _own_windows():
                if _set(h, WDA_EXCLUDEFROMCAPTURE):
                    _hidden.append(h)
            if not _hidden and not _warned[0]:
                _warned[0] = True
                print("[Look] couldn't leave my own windows out of the picture (needs Windows 10 2004+)")
    if first and _hidden:
        time.sleep(0.05)                 # (the next screen frame is the first one without them)
    try:
        yield
    finally:
        with _lock:
            _depth[0] -= 1
            if _depth[0] == 0:
                for h in _hidden:
                    _set(h, WDA_NONE)
                _hidden.clear()
