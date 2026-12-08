"""PC WATCHDOG — speaks up only when something on the PC actually needs you. Each warning at most once:

  * Something hogging the CPU while you play (not the game itself, not Windows): after ~3 minutes, one line,
    and he offers to close it (you answer, no "Jarvis" needed).
  * A drive almost full (under 5% or 10 GB free): once a day per drive (remembered across restarts) — only the
    Windows drive and drives with Steam games on them, never USB sticks or other drives.
  * "Stop telling me about the D drive / downloads / …" -> watchdog_quiet switches that warning off for good
    (config/watchdog.json).
  * A Steam download / update that's stopped moving for 20 minutes: once per game.
  * A crash / unexpected restart overnight: not here — that goes in the morning briefing (briefing.py).

Quiet while Do Not Disturb is on (except nothing — all of these can wait), quiet if "Speak up with
suggestions" is off, and never mid-sentence (notices wait until he isn't busy).
"""
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent / "config" / "watchdog.json"

TICK = 30
CPU_HOG = 25.0                 # % of the WHOLE CPU (all cores) one app uses…
HOG_CHECKS = 6                 # …for this many checks in a row (6 x 30 s = 3 minutes) while a game runs
STUCK_AFTER = 20 * 60
LOW_PCT, LOW_GB = 5.0, 10.0

# never "hogs": Windows itself, drivers, anti-cheat, the game's own helpers, Jarvis, voice/streaming apps
_SAFE = re.compile(r"^(system|registry|idle|system idle process|svchost|csrss|wininit|winlogon|lsass|services|"
                   r"dwm|explorer|audiodg|smss|fontdrvhost|memcompression|msmpeng|nvcontainer|nvdisplay\.container|"
                   r"nvidia.*|amd.*|radeon.*|easyanticheat.*|beservice|vgc|vgtray|battleye.*|python[w]?|pythonw|"
                   r"steam|steamwebhelper|steamservice|gameoverlayui|epicgameslauncher|discord|obs64|obs|medal|"
                   r"spotify|searchhost|startmenuexperiencehost|textinputhost|ctfmon|runtimebroker|sihost|taskhostw)$", re.I)
_started = False


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(d: dict):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"[Watchdog] couldn't save: {e}")


def muted(kind: str, target: str = "") -> bool:
    m = set(_state().get("muted") or [])
    return kind in m or f"{kind}:{(target or '').lower()}" in m or "all" in m


def _drives_to_watch() -> list[str]:
    """The Windows drive and any drive with Steam games on it. (Not USB sticks or other drives.)"""
    out = [(os.environ.get("SystemDrive") or "C:")[0].upper()]
    try:
        from actions import steam_games as sg
        for lib in sg._libraries(sg.steam_dir()):
            d = str(lib)[:1].upper()
            if d.isalpha() and d not in out:
                out.append(d)
    except Exception:
        pass
    try:
        import ctypes
        out = [d for d in out if ctypes.windll.kernel32.GetDriveTypeW(f"{d}:\\") != 2]   # 2 = removable (USB)
    except Exception:
        pass
    return out


def watchdog_quiet(action: str = "mute", what: str = "disk", target: str = "", **_) -> str:
    """Switch a warning off (or back on) for good."""
    a, w = (action or "mute").lower(), (what or "").lower().strip()
    w = {"drive": "disk", "drives": "disk", "storage": "disk", "space": "disk", "download": "downloads",
         "steam": "downloads", "cpu": "hogs", "hog": "hogs", "apps": "hogs", "everything": "all"}.get(w, w)
    if w not in ("disk", "downloads", "hogs", "all") and a != "list":
        return "Which warning? disk (a drive filling up), downloads (stuck Steam downloads), hogs (CPU hogs) or all."
    t = re.sub(r"[^a-z0-9 .]", "", (target or "").lower()).strip()
    if w == "disk" and t:
        t = t.replace("drive", "").strip()[:1]               # "D drive" / "d:" -> "d"
    key = f"{w}:{t}" if t else w
    d = _state()
    m = list(dict.fromkeys(d.get("muted") or []))
    if a == "list":
        return "Switched off: " + (", ".join(m) if m else "nothing") + "."
    if a in ("unmute", "on", "resume"):
        m = [x for x in m if x != key]
        d["muted"] = m
        _save_state(d)
        return f"Back on: {key} warnings."
    if key not in m:
        m.append(key)
    d["muted"] = m
    _save_state(d)
    return f"Done — {key} warnings are off for good (saved, so it stays off after restarts)."


class Watchdog:
    def __init__(self, notice, proactive_on):
        self.notice = notice
        self.proactive_on = proactive_on
        self.hog_counts: dict = {}
        self.warned_hogs: set = set()
        self.disk_warned: dict = {}            # drive -> day warned
        self.dl_seen: dict = {}                # appid -> (bytes, since)
        self.dl_warned: set = set()

    # ── CPU hog while gaming ───────────────────────────────────────────────────────────────────────────
    @staticmethod
    def cpu_by_app(sample: float = 0.8) -> dict:
        """{app name: % of the whole CPU} over a short sample."""
        import psutil
        from actions.winutil import procs as _procs      # own info dicts: p.info is shared across threads
        procs = _procs(["name", "exe"])
        Watchdog._exes = {}
        for p, _ in procs:
            try:
                p.cpu_percent(None)
            except Exception:
                pass
        time.sleep(sample)
        cores = psutil.cpu_count() or 1
        use: dict = {}
        for p, info in procs:
            try:
                n = (info["name"] or "").replace(".exe", "")
                if n:
                    use[n] = use.get(n, 0.0) + p.cpu_percent(None) / cores
                    if info.get("exe"):
                        Watchdog._exes[n] = info["exe"]
            except Exception:
                continue
        return use

    _exes: dict = {}                       # app name -> exe path (from the last sample)

    def _played(self, game: str) -> tuple[set, str]:
        """Nov 21: a game ran as something like "Game2021-Win64-Shipping", which shares no words with its name, so he
        offered to close the game being played. Now: (install folders of the game being played, the app in front).
        Anything in those folders, and whatever you're looking at, is the game, never a hog."""
        front = ""
        try:
            import awareness
            front = (awareness.snapshot().get("focused") or ("", ""))[1] or ""
        except Exception:
            pass
        front = front.lower().replace(".exe", "")
        folders = set()
        try:
            import immersive
            for name, exe in self._exes.items():
                g = immersive.Watcher._game_name(exe or "")
                if not g:
                    continue
                e = exe.replace("/", "\\").lower()
                i = e.find("\\" + g + "\\")
                if i < 0:
                    continue
                if immersive._pretty_game(g) == game or name.lower() == front:
                    folders.add(e[:i + len(g) + 2])
        except Exception:
            pass
        return folders, front

    def _game_exe_words(self, game: str) -> set:
        return {w for w in re.findall(r"[a-z0-9]+", (game or "").lower()) if len(w) > 2}

    def check_hogs(self, game: str):
        if not game:
            self.hog_counts.clear()
            self.warned_hogs.clear()               # a new game session = can warn again
            return None
        if muted("hogs"):
            return None
        use = self.cpu_by_app()
        words = self._game_exe_words(game)
        folders, front = self._played(game)
        hot = {}
        for app, pct in use.items():
            low = app.lower()
            if pct < CPU_HOG or _SAFE.match(low) or any(w in low for w in words) or low == front:
                continue
            exe = (self._exes.get(app) or "").replace("/", "\\").lower()
            if exe and any(exe.startswith(f) for f in folders):
                continue                                # (the game itself, its anti-cheat, its crash reporter…)
            if muted("hogs", low):
                continue
            hot[app] = pct
        for app in list(self.hog_counts):
            if app not in hot:
                del self.hog_counts[app]
        for app, pct in hot.items():
            self.hog_counts[app] = self.hog_counts.get(app, 0) + 1
            if self.hog_counts[app] >= HOG_CHECKS and app not in self.warned_hogs:
                self.warned_hogs.add(app)
                return (f"{app}'s been hogging your processor while you play. Close it?", f"offer: close_app '{app}' if they say yes (it was hogging the CPU)")
        return None

    # ── disk space ────────────────────────────────────────────────────────────────────────────────────
    def check_disks(self):
        today = time.strftime("%Y-%m-%d")
        st = _state()
        warned = st.get("disk_warned") or {}
        for d in _drives_to_watch():
            if muted("disk", d):
                continue
            root = f"{d}:\\"
            try:
                u = shutil.disk_usage(root)
            except Exception:
                continue
            free_gb, pct = u.free / 1e9, 100 * u.free / max(1, u.total)
            if (pct < LOW_PCT or free_gb < LOW_GB) and u.total > 30e9 and warned.get(d) != today:
                warned[d] = today                          # (saved: a restart doesn't make him say it again)
                st["disk_warned"] = warned
                _save_state(st)
                return (f"Your {d} drive is nearly full, sir: {free_gb:.0f} gigabytes left. "
                        f"Worth clearing some space before something fails to save.", "")
        return None

    # ── stuck Steam downloads ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _manifest(appid: str) -> str:
        try:
            from actions import steam_games as sg
            root = sg.steam_dir()
            for lib in sg._libraries(root):
                m = lib / f"appmanifest_{appid}.acf"
                if m.exists():
                    return m.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            pass
        return ""

    @classmethod
    def _bytes_done(cls, appid: str):
        b = re.search(r'"BytesDownloaded"\s+"(\d+)"', cls._manifest(appid))
        return int(b.group(1)) if b else None

    @classmethod
    def _really_downloading(cls, appid: str) -> bool:
        """Steam's own status for the game: an update RUNNING (256) and not PAUSED (512). A leftover folder
        from a queued / paused / scheduled update isn't a stuck download."""
        f = re.search(r'"StateFlags"\s+"(\d+)"', cls._manifest(appid))
        if not f:
            return False
        flags = int(f.group(1))
        return bool(flags & 256) and not flags & 512

    _NOT_GAMES = re.compile(r"redistributable|runtime|proton|steamworks|directx|vc\+\+|dedicated server|"
                            r"\bsdk\b|steamvr|soundtrack", re.I)

    def check_downloads(self, now=None):
        now = now or time.time()
        try:
            from actions import steam_games as sg
            cur = sg.downloading_now()
        except Exception:
            return None
        for appid in list(self.dl_seen):
            if appid not in cur:
                del self.dl_seen[appid]
        if muted("downloads"):
            return None
        for appid, name in cur.items():
            if muted("downloads", name) or self._NOT_GAMES.search(name or "") or not self._really_downloading(appid):
                self.dl_seen.pop(appid, None)            # queued / paused / Steam's own tools: not "stuck"
                continue
            b = self._bytes_done(appid)
            seen = self.dl_seen.get(appid)
            if seen is None or seen[0] != b:
                self.dl_seen[appid] = (b, now)
                continue
            if now - seen[1] >= STUCK_AFTER and appid not in self.dl_warned:
                self.dl_warned.add(appid)
                return (f"The Steam download for {name} hasn't moved in {int((now - seen[1]) // 60)} minutes, sir. "
                        f"It looks stuck — Steam's Downloads page will say why.", "")
        return None

    # ── loop ─────────────────────────────────────────────────────────────────────────────────────────
    def loop(self):
        import awareness
        n = 0
        while True:
            try:
                time.sleep(TICK)
                n += 1
                if not self.proactive_on():
                    continue
                try:
                    import dnd
                    if dnd.quiet():
                        continue
                except Exception:
                    pass
                snap = awareness.snapshot()
                found, kind = self.check_hogs(snap.get("game") or ""), "watchdog:cpu"
                if not found and n % 10 == 0:                  # every 5 minutes
                    found, kind = self.check_disks(), "watchdog:disk"
                    if not found:
                        found, kind = self.check_downloads(), "watchdog:download"
                if found:
                    text, note = found
                    import offers
                    offers.say(self.notice, text, kind, question=bool(note), note=note)
            except Exception as e:
                print(f"[Watchdog] ⚠️ {e}")


def start(notice, proactive_on):
    global _started
    if _started:
        return
    _started = True
    w = Watchdog(notice, proactive_on)
    threading.Thread(target=w.loop, daemon=True, name="watchdog").start()
    print("[Watchdog] watching for CPU hogs while gaming, full drives and stuck downloads")


# ── "tell me when the render / export / install is done" ─────────────────────────────────────────────────
_job = {"stop": threading.Event()}


def _app_load(words: list[str]) -> tuple[float, bool]:
    """(CPU % of the whole machine used by the app's processes, are any still running)."""
    import psutil
    from actions.winutil import procs as _procs          # own info dicts: p.info is shared across threads
    procs = [p for p, info in _procs(["name"])
             if any(w in (info["name"] or "").lower() for w in words)]
    if not procs:
        return 0.0, False
    for p in procs:
        try:
            p.cpu_percent(None)
        except Exception:
            pass
    time.sleep(1.0)
    cores = psutil.cpu_count() or 1
    tot = 0.0
    for p in procs:
        try:
            tot += p.cpu_percent(None) / cores
        except Exception:
            pass
    return tot, True


def _gpu_load() -> float:
    try:
        import awareness
        g = awareness.snapshot().get("gpu")
        return float(g[0]) if g else 0.0
    except Exception:
        return 0.0


_ALIASES = {"premiere": ["premiere", "adobe premiere"], "davinci": ["resolve"], "resolve": ["resolve"],
            "after effects": ["afterfx", "aerender"], "capcut": ["capcut"], "blender": ["blender"],
            "vegas": ["vegas"], "handbrake": ["handbrake"], "obs": ["obs64", "obs"], "unreal": ["unrealeditor"],
            "roblox studio": ["robloxstudio"], "studio": ["robloxstudio"]}


def watch_app(app: str = "", notify: str = "auto", _notice=None, **_) -> str:
    """Watch an app until it finishes its heavy job (a render, an export, an install), then say so."""
    name = (app or "").strip().lower()
    if not name:
        return "Which app should I watch?"
    words = _ALIASES.get(name) or [w for w in re.findall(r"[a-z0-9]+", name) if len(w) > 2][:1] or [name]
    cpu, running = _app_load(words)
    if not running:
        return f"{app} isn't running, so there's nothing to watch."
    _job["stop"].set()
    stop = threading.Event()
    _job["stop"] = stop

    def run():
        busy_seen = cpu >= 12 or _gpu_load() >= 40
        quiet = 0
        t0 = time.time()
        while not stop.is_set() and time.time() - t0 < 6 * 3600:
            time.sleep(9)
            c, alive = _app_load(words)
            g = _gpu_load()
            if not alive:
                msg = f"{app} has closed, sir — if it was rendering or exporting, that's finished (or it crashed)."
                break
            if c >= 12 or g >= 40:
                busy_seen, quiet = True, 0
                continue
            if busy_seen and c < 5 and g < 20:
                quiet += 1
                if quiet >= 3:                             # ~30 s calm after working hard = done
                    msg = f"{app} looks finished, sir — it's gone quiet after working hard."
                    break
        else:
            return
        away = False
        try:
            import assistant
            away = assistant._idle_seconds() > 300
        except Exception:
            pass
        if notify == "phone" or (notify == "auto" and away):
            try:
                import phone_link
                if phone_link.configured():
                    phone_link.send_to_phone(action="message", text=msg)
                    return
            except Exception:
                pass
        if _notice:
            _notice(msg, note=f"{app} finished its job (render / export / install) — they asked to be told")
    threading.Thread(target=run, daemon=True, name="watch-app").start()
    return (f"Watching {app}. I'll tell you when it finishes"
            + (" (it's working hard right now)." if cpu >= 12 else " — it's not busy yet; I'll wait for it to start and finish."))


TOOLS = {"watch_app": watch_app, "watchdog_quiet": watchdog_quiet}
try:                                             # Nov 23: Ask Claude is the owner's only (edition.py)
    import edition as _edition
    _CLAUDE_HINT = "" if _edition.public() else "For Claude use ask_claude watch; "
except Exception:
    _CLAUDE_HINT = "For Claude use ask_claude watch; "
DECLARATIONS = [{
    "name": "watch_app",
    "description": ("'Tell me when the render / export / install is done' — watches that app (Blender, Premiere, "
                    "DaVinci Resolve, CapCut, an installer…) and tells them when it goes quiet after working hard, "
                    "or closes. On their phone if they're away (or notify=phone). " + _CLAUDE_HINT +
                    "for Steam downloads they're told automatically."),
    "parameters": {"type": "OBJECT", "properties": {
        "app": {"type": "STRING", "description": "the app doing the job, e.g. 'Blender'"},
        "notify": {"type": "STRING", "description": "auto (default) | voice | phone"}},
        "required": ["app"]},
}, {
    "name": "watchdog_quiet",
    "description": ("Switch one of your own warnings off for good (or back on): 'stop telling me about the D drive' -> "
                    "what=disk target=D; 'stop the download warnings' -> what=downloads; 'stop telling me X is using "
                    "the CPU' -> what=hogs target=X; 'stop all your warnings' -> all. action unmute / list too. ALWAYS "
                    "call this when they ask you to stop a warning — never just say you will."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "mute (default) | unmute | list"},
        "what": {"type": "STRING", "description": "disk | downloads | hogs | all"},
        "target": {"type": "STRING", "description": "a drive letter, game or app (optional; empty = all of that kind)"}},
        "required": []},
}]
