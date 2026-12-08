"""Constant awareness: what's open on the PC right now, what you're looking at, what's playing, which
game is running, how busy the graphics card is and what's downloading.

A background thread keeps a fresh snapshot (cheap Windows calls every 2 s, heavier checks less often),
so adding it to every request costs nothing. context_line() is what Jarvis sees with each request.
"""
import ctypes
import os
import re
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

_state = {"focused": ("", ""), "windows": [], "playing": "", "game": "", "gpu": None, "downloads": [], "at": 0.0}
_lock = threading.Lock()
_names: dict = {}                    # pid -> process name (cached)
_started = False

_SKIP_TITLES = {"program manager", "windows input experience", "microsoft text input application",
                "nvidia geforce overlay", "settings", "windows shell experience host", "default ime", "msctfime ui"}
_PRETTY = {"opera": "Opera GX", "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "brave": "Brave",
           "explorer": "File Explorer", "discord": "Discord", "spotify": "Spotify", "steamwebhelper": "Steam",
           "steam": "Steam", "code": "VS Code", "claude": "Claude", "robloxstudiobeta": "Roblox Studio",
           "robloxplayerbeta": "Roblox", "windowsterminal": "Terminal", "obs64": "OBS", "notepad": "Notepad",
           "wallpaper64": "Wallpaper Engine", "webwallpaper64": "Wallpaper Engine", "applicationframehost": ""}


def _proc_name(pid: int) -> str:
    if pid in _names:
        return _names[pid]
    try:
        import psutil
        n = psutil.Process(pid).name().lower().removesuffix(".exe")
    except Exception:
        n = ""
    if len(_names) > 500:
        _names.clear()
    _names[pid] = n
    return n


def _app_label(proc: str, title: str) -> str:
    if proc in ("python", "pythonw") and "jarvis" in (title or "").lower():
        return "JarvisMK"                              # his own window
    if proc in _PRETTY and _PRETTY[proc]:
        return _PRETTY[proc]
    if proc == "applicationframehost":              # Store apps: the window title is the app name
        return title.split(" - ")[-1][:30]
    return proc.capitalize() if proc else title[:30]


def _windows():
    u32 = ctypes.windll.user32
    dwm = ctypes.windll.dwmapi
    me = os.getpid()
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd) or u32.GetWindow(hwnd, 4):        # 4 = GW_OWNER (popups)
            return True
        n = u32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        cloaked = ctypes.c_int(0)
        dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))   # hidden UWP windows
        if cloaked.value:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value.strip()
        if not title or title.lower() in _SKIP_TITLES:
            return True
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == me:
            return True
        out.append({"hwnd": hwnd, "title": title, "proc": _proc_name(pid.value),
                    "minimized": bool(u32.IsIconic(hwnd))})
        return True
    u32.EnumWindows(cb, 0)
    return out


def _focused():
    u32 = ctypes.windll.user32
    hwnd = u32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    n = u32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(hwnd, buf, n + 1)
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return buf.value.strip(), _proc_name(pid.value)


def _now_playing(wins) -> str:
    """Spotify's window title is 'Artist - Song' while music plays (just 'Spotify…' when paused)."""
    for w in wins:
        if w["proc"] == "spotify":
            t = w["title"]
            if " - " in t and not t.lower().startswith("spotify"):
                return t
    return ""


def _game() -> str:
    try:
        import immersive
        from actions.winutil import procs                # own info dicts: p.info is shared across threads
        for _, info in procs(["exe"]):
            exe = (info.get("exe") or "")
            if "steamapps" in exe.lower() or "epic games" in exe.lower():
                g = immersive.Watcher._game_name(exe)
                if g:
                    return immersive._pretty_game(g)
    except Exception:
        pass
    return ""


def _gpu():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3,
                           creationflags=0x08000000)
        use, temp = [int(x) for x in r.stdout.strip().splitlines()[0].split(",")]
        return use, temp
    except Exception:
        return None


def _downloads():
    d = Path.home() / "Downloads"
    out = []
    try:
        now = time.time()
        for p in d.iterdir():
            if p.suffix.lower() in (".crdownload", ".part", ".tmp", ".download", ".opdownload"):
                out.append(f"{p.stem} (downloading)")
            elif p.is_file() and now - p.stat().st_mtime < 600:
                out.append(f"{p.name} (just finished)")
    except Exception:
        pass
    return out[:4]


def _loop():
    tick = 0
    while True:
        try:
            wins = _windows()
            snap = {"windows": wins, "focused": _focused(), "playing": _now_playing(wins), "at": time.time()}
            if tick % 5 == 0:
                snap["game"] = _game()
                snap["gpu"] = _gpu()
            if tick % 15 == 0:
                snap["downloads"] = _downloads()
            with _lock:
                _state.update(snap)
        except Exception as e:
            print(f"[Aware] ⚠️ {e}")
        tick += 1
        time.sleep(2)


def start():
    global _started
    if not _started:
        _started = True
        threading.Thread(target=_loop, daemon=True, name="awareness").start()


def snapshot() -> dict:
    with _lock:
        return dict(_state)


def open_apps() -> list[tuple[str, list[str]]]:
    """[(app, [window titles])], focused app first."""
    s = snapshot()
    apps: dict = {}
    for w in s["windows"]:
        label = _app_label(w["proc"], w["title"])
        if label:
            apps.setdefault(label, []).append(w["title"] + (" (minimised)" if w["minimized"] else ""))
    return sorted(apps.items(), key=lambda kv: kv[0].lower())


def context_line() -> str:
    """One compact block for Claude: what you're looking at, what's open, what's playing, etc."""
    s = snapshot()
    if not s["at"]:
        return ""
    title, proc = s["focused"]
    parts = []
    if title:
        label = _app_label(proc, title)
        parts.append(f"Looking at: {label}" + ("" if label.lower() == title.strip().lower() else f" — \"{title[:90]}\""))
    apps = []
    for app, titles in open_apps():
        shown = "; ".join(t[:50] for t in titles[:3])
        apps.append(f"{app} ({shown})" if shown and shown.lower() != app.lower() else app)
    if apps:
        parts.append("Open: " + ", ".join(apps)[:700])
    if s["playing"]:
        parts.append(f"Spotify playing: {s['playing']}")
    elif any(w["proc"] == "spotify" for w in s["windows"]):
        parts.append("Spotify: open, paused")
    if s.get("game"):
        parts.append(f"Game running: {s['game']}")
    if s.get("gpu"):
        use, temp = s["gpu"]
        if use >= 40:
            parts.append(f"Graphics card {use}% busy ({temp}°C)")
    if s.get("downloads"):
        parts.append("Downloads: " + ", ".join(s["downloads"]))
    return "[Right now on the PC — use this for 'this', 'it', 'that app', 'what's open'] " + " | ".join(parts) + "\n"
