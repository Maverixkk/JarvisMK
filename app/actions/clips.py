"""'Clip that' — Jarvis's side (Nov 8: "when I say clip that it clips the last 15 sec, but only enable clipping while
playing Fortnite, capture the voices from Discord not my mic, and make it performance good").

Nothing records until a game in "clip_games" (config; Fortnite by default) is running. Then clip_service.py — its
own low-priority program, recording on the graphics card — keeps the last 30 seconds; when the game closes it's
stopped and its temp chunks are deleted. "Clip that" saves the last 15 seconds to C:\\JARVIS - snipsvids as
"Clip YYYY-MM-DD HHMMSS.mp4": the game, your Discord call, and your voice cleaned up like Discord does it
(noise suppression + a gate), not your raw mic.
"""
import json
import queue
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
FOLDER = Path(r"C:\JARVIS - snipsvids")
ENABLED = True           # (was off since Oct 28 — the old recorder used the processor; this one uses the graphics card)
CLIP_SECONDS = 15
GAMES = ["FortniteClient-Win64-Shipping.exe"]
CHECK_EVERY = 5.0

_svc = {"proc": None, "game": None, "pid": None}
GAME_NOW = [None]        # the game that's open right now (whether or not the recorder runs)
on_game = None           # set by main: called with the game's name when one opens, None when it closes
_answers: "queue.Queue[str]" = queue.Queue()
_lock = threading.Lock()
_started = [False]


def _log(msg: str):
    print(f"[Clip] {msg}")


def _cfg() -> dict:
    try:
        return json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def enabled() -> bool:
    """The Clipping switch (Nov 10): off = nothing records, even in Fortnite."""
    return _cfg().get("clip_recorder") is not False


def set_enabled(on: bool) -> str:
    try:
        import voice_io
        voice_io._set_cfg("clip_recorder", bool(on))
    except Exception as e:
        return f"Couldn't change that: {e}"
    if on:
        exe, _pid = running_game()
        return "Clipping is on." + (f" Recording {_pretty(exe)} now." if exe else
                                    " I'll start recording when you open " + " or ".join(_pretty(g) for g in games()) + ".")
    return "Clipping is off. Nothing records until you turn it back on."


def games() -> list:
    g = _cfg().get("clip_games")
    return [str(x) for x in g] if isinstance(g, list) and g else GAMES


def _pretty(exe: str) -> str:
    return {"fortniteclient-win64-shipping.exe": "Fortnite"}.get(exe.lower(), Path(exe).stem)


def running_game():
    """(exe name, pid) of a game we clip that's running now, or (None, None)."""
    try:
        import psutil
    except ImportError:
        return None, None
    want = {g.lower() for g in games()}
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() in want:
                return p.info["name"], p.pid
        except Exception:
            continue
    return None, None


def _reader(proc):
    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        if line.startswith("LOG "):
            _log(line[4:])
        elif line.startswith("SAVED "):
            _log(f"🎬 saved {line[6:]}")
        elif line.startswith("FAILED"):
            _log(f"⚠️ clip failed: {line[7:]}")
        else:
            _answers.put(line)


def _launch(pid: int):
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe" and py.with_name("python.exe").exists():
        py = py.with_name("python.exe")
    p = subprocess.Popen([str(py), str(Path(__file__).with_name("clip_service.py")), str(pid)],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         text=True, bufsize=1, cwd=str(BASE), creationflags=0x08000000)   # no console window
    _svc["proc"] = p
    threading.Thread(target=_reader, args=(p,), daemon=True, name="clip-reader").start()


def _alive() -> bool:
    p = _svc["proc"]
    return p is not None and p.poll() is None


def _stop():
    p = _svc["proc"]
    _svc.update(proc=None, game=None, pid=None)
    if p is not None and p.poll() is None:
        try:
            p.stdin.write("STOP\n")
            p.stdin.flush()
            p.wait(5)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass


def _watch():
    """Every few seconds: game open -> recorder on; game closed -> recorder off (and its chunks deleted)."""
    while True:
        try:
            exe_now, _p = running_game()
            if exe_now != GAME_NOW[0]:
                GAME_NOW[0] = exe_now
                if on_game is not None:
                    try:
                        on_game(exe_now)                     # (speech-to-text gets ready for a busy graphics card)
                    except Exception as e:
                        _log(f"on_game: {e}")
            if _cfg().get("clip_recorder") is False:
                if _alive():
                    _stop()
            else:
                exe, pid = running_game()
                with _lock:
                    if pid and (not _alive() or _svc["pid"] != pid):
                        if _alive():
                            _stop()
                        _launch(pid)
                        _svc.update(game=exe, pid=pid)
                        _log(f"{_pretty(exe)} is open: recording the last 30 seconds (on the graphics card)")
                    elif not pid and _alive():
                        _log(f"{_pretty(_svc['game'] or '')} closed: clip recorder off")
                        _stop()
        except Exception as e:
            _log(f"watch: {e}")
        time.sleep(CHECK_EVERY)


_PARTS = {"imageio_ffmpeg": "imageio-ffmpeg", "pyaudiowpatch": "PyAudioWPatch", "psutil": "psutil"}


def _ensure_parts():
    """Clipping needs a few add-ons (the video recorder, the game-sound recorder). If an install or update
    missed one, get it now, quietly, instead of clipping failing later (Nov 10: "make him get it")."""
    import importlib.util
    missing = [pip for mod, pip in _PARTS.items() if importlib.util.find_spec(mod) is None]
    if not missing:
        return
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe" and py.with_name("python.exe").exists():
        py = py.with_name("python.exe")
    _log("getting what clipping needs: " + ", ".join(missing))
    for pkg in missing:
        try:
            r = subprocess.run([str(py), "-m", "pip", "install", "-q", pkg], capture_output=True, text=True,
                               timeout=600, creationflags=0x08000000)
            _log(f"{pkg}: {'installed' if r.returncode == 0 else 'failed: ' + (r.stderr or '').strip()[-160:]}")
        except Exception as e:
            _log(f"{pkg}: couldn't install ({e})")
    importlib.invalidate_caches()


def start():
    """Called once when Jarvis starts: watch for the game (nothing records until it's open)."""
    if not ENABLED or _started[0]:
        return
    _started[0] = True
    threading.Thread(target=_ensure_parts, daemon=True, name="clip-parts").start()
    threading.Thread(target=_watch, daemon=True, name="clip-watch").start()
    if enabled():
        _log("watching for " + ", ".join(_pretty(g) for g in games()))
    else:                                                # (Nov 21: it said "watching for Fortnite" while switched off,
        _log("off: nothing records until Clipping is switched on")   #  which read as if it was recording)


def clip_that(**_) -> str:
    """Save the 15 seconds that JUST happened."""
    t_end = time.time()
    if not ENABLED:
        return "Clipping is switched off, sir."
    if not enabled():
        return "Clipping is turned off, sir. Say 'turn on clipping' and I'll start recording."
    if not _alive():
        exe, _pid = running_game()
        if exe:
            return f"{_pretty(exe)} only just opened, sir. The recorder's starting, try again in a few seconds."
        return "Clipping only runs while you're playing " + " or ".join(_pretty(g) for g in games()) + ", sir."
    dest = FOLDER / f"Clip {datetime.now():%Y-%m-%d %H%M%S}.mp4"
    _ref[0] = str(dest)
    with _lock:
        while not _answers.empty():
            _answers.get_nowait()
        try:
            _svc["proc"].stdin.write(f"SAVE {t_end:.3f} {CLIP_SECONDS} {dest}\n")
            _svc["proc"].stdin.flush()
        except Exception as e:
            return f"Couldn't reach the clip recorder: {e}"
        try:
            ans = _answers.get(timeout=8)
        except queue.Empty:
            return "The clip recorder didn't answer, sir."
    if ans.startswith("ERR"):
        why = ans[4:]
        if "not recording" in why:
            return "The recorder's only just started, sir. Give it a moment."
        return f"Couldn't clip that: {why}"
    _, have, sound, mic = (ans.split() + ["", "", "", ""])[:4]
    note = " No sound on it, though." if sound == "nosound" else \
        " Your voice isn't on it, though (I couldn't open your mic)." if mic == "nomic" else ""
    try:
        if float(have) < CLIP_SECONDS - 1:
            return f"Clipped, but I only had the last {int(float(have))} seconds.{note}"
    except ValueError:
        pass
    return "Clipped." + note


# ── your clips, by voice (Nov 9): open the last one, show them, rename, delete (asks first) ───────────────────
_ref = [None]              # "that clip" = the one he last saved / opened for you


def _clips() -> list:
    try:
        return sorted((p for p in FOLDER.glob("*.mp4") if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []


def _which(which: str):
    cs = _clips()
    if not cs:
        return None
    w = (which or "last").lower().strip()
    if w in ("that", "this", "it") and _ref[0] and Path(_ref[0]).exists():
        return Path(_ref[0])
    if w in ("previous", "one before", "before that", "second", "second to last"):
        base = Path(_ref[0]) if _ref[0] and Path(_ref[0]) in cs else cs[0]
        i = cs.index(base) + 1
        return cs[i] if i < len(cs) else None
    if w.isdigit() and 1 <= int(w) <= len(cs):
        return cs[int(w) - 1]
    if w in ("last", "latest", "newest", "that", "this", "it", "most recent"):
        return cs[0]
    hit = [c for c in cs if w in c.stem.lower()]
    return hit[0] if hit else None                       # (a name that matches nothing: not some other clip)


def _age(p: Path) -> str:
    s = max(0, time.time() - p.stat().st_mtime)
    return "just now" if s < 90 else f"{int(s // 60)} minutes ago" if s < 3600 else \
        f"{int(s // 3600)} hour{'s' if s >= 7200 else ''} ago" if s < 86400 else \
        datetime.fromtimestamp(p.stat().st_mtime).strftime("on %b %d").replace(" 0", " ")


ASK = [None]               # set by quick_commands: remember a yes/no question (the delete)


def clip_files(action: str = "open", which: str = "last", name: str = "", confirmed: bool = False, **_) -> str:
    import os
    act = (action or "open").lower()
    if act in ("show", "folder", "list"):
        cs = _clips()
        if act == "list":
            if not cs:
                return "You don't have any clips yet."
            return f"You have {len(cs)} clip{'s' if len(cs) != 1 else ''}. Newest: " + \
                "; ".join(f"{c.stem} ({_age(c)})" for c in cs[:5]) + "."
        FOLDER.mkdir(parents=True, exist_ok=True)
        try:
            if cs:
                subprocess.Popen(["explorer.exe", "/select,", str(cs[0])])
            else:
                os.startfile(str(FOLDER))
        except Exception as e:
            return f"Couldn't open your clips folder: {e}"
        return f"Here are your clips ({len(cs)})." if cs else "Your clips folder is empty so far."
    if act == "count":
        n = len(_clips())
        return f"You have {n} clip{'s' if n != 1 else ''}."
    c = _which(which)
    if c is None:
        if not _clips():
            return "You don't have any clips yet."
        return "There isn't a clip before that one." if (which or "").lower() in ("previous", "one before", "before that") \
            else f"I don't have a clip called '{which}'."
    if act in ("open", "play", "watch"):
        try:
            os.startfile(str(c))
        except Exception as e:
            return f"Couldn't open {c.name}: {e}"
        _ref[0] = str(c)
        return f"Opening {c.stem} ({_age(c)})."
    if act == "rename":
        new = re.sub(r'[\\/:*?"<>|]+', " ", name or "").strip()[:80]
        if not new:
            return "What should I call it?"
        dest = c.with_name(new + c.suffix)
        if dest.exists():
            return f"There's already a clip called {new}."
        try:
            c.rename(dest)
        except OSError as e:
            return f"Couldn't rename it (is it open in a player?): {e}"
        _ref[0] = str(dest)
        return f"Renamed it to {new}."
    if act in ("delete", "remove", "trash"):
        if not confirmed:
            _ref[0] = str(c)
            if ASK[0]:
                ASK[0](lambda p=str(c): _delete(Path(p)))     # (exactly this clip, whatever happens meanwhile)
            return f"Delete {c.stem} from {_age(c)}? It goes to the Recycle Bin."
        return _delete(c)
    return "I can open, show, rename or delete your clips."


def _delete(c: Path) -> str:
    if not c.exists():
        return f"{c.stem} is already gone."
    try:
        from send2trash import send2trash
        send2trash(str(c))
    except Exception as e:
        return f"Couldn't delete it (is it open in a player?): {e}"
    if _ref[0] == str(c):
        _ref[0] = None
    return f"Deleted {c.stem}. It's in the Recycle Bin if you want it back."


def clip_settings(action: str = "status", key: str = "", **_) -> str:
    """Clipping on/off, and the clip key (on/off, which key) — for any way they say it."""
    import hotkeys
    a = (action or "status").lower()
    if a in ("on", "enable", "clipping_on"):
        return set_enabled(True)
    if a in ("off", "disable", "clipping_off"):
        return set_enabled(False)
    if a in ("key_on", "key_off"):
        return hotkeys.set_clip_key(a == "key_on")
    if a in ("set_key", "key"):
        return hotkeys.choose_clip_key(key)
    k = hotkeys.clip_key_name()
    return (f"Clipping is {'on' if enabled() else 'off'}. The clip key is "
            + (f"{'the dot next to keypad 0' if k == 'numpad dot' else k.title()}" if hotkeys.clip_key_on() else "off") + ".")


TOOLS = {"clip_that": clip_that, "clip_files": clip_files, "clip_settings": clip_settings}
DECLARATIONS = [{
    "name": "clip_that",
    "description": ("Save the LAST 15 SECONDS of their game (only while they're playing Fortnite) — the game, "
                    "their Discord call, and their voice cleaned up like Discord does it — as an MP4 in "
                    "C:\\JARVIS - snipsvids. Use for 'clip that', 'clip it', 'save that clip', 'clip the last 15 "
                    "seconds'."),
    "parameters": {"type": "object", "properties": {}, "required": []},
}, {
    "name": "clip_settings",
    "description": ("Clipping settings, however they say it: action 'on' / 'off' = the whole clip recorder ('stop "
                    "recording my games', 'turn clipping back on'); 'key_off' / 'key_on' = the clip key (one key that "
                    "clips without saying anything); 'set_key' (key = page down, page up, insert, home, end, pause, "
                    "scroll lock, f1-f12, numpad dot) = 'make F9 my clip button'; 'status' = what's on."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "on | off | key_on | key_off | set_key | status"},
        "key": {"type": "string", "description": "set_key: which key"}}},
}, {
    "name": "clip_files",
    "description": ("Their saved clips in C:\\JARVIS - snipsvids. action 'open' (which = last | previous | that | a number | "
                    "part of its name) = 'open my last clip', 'play that clip'; 'show' = open the folder; 'list' = "
                    "the newest few; 'count'; 'rename' (name = the new name); 'delete' = ask first (it goes to the "
                    "Recycle Bin): call with confirmed=true only after they said yes."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "open | show | list | count | rename | delete"},
        "which": {"type": "string", "description": "last | previous | that | a number | part of the name"},
        "name": {"type": "string", "description": "rename: the new name"},
        "confirmed": {"type": "boolean", "description": "delete: true only after they said yes"}}},
}]
