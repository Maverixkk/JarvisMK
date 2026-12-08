"""Immersive touches: Jarvis notices what you're doing and speaks up (sparingly).

1. Endless YouTube scrolling: if you're on the YouTube home / subscriptions feed in your browser,
   actively scrolling or refreshing for a while without picking anything, he asks if you'd like
   a suggestion. Say yes and he pitches a new video from a channel you like.
2. Game launches: when you start a Steam / Epic game he makes a short remark (once per game per
   few hours).

Both are cheap: they only read the title of the window you're looking at and the list of running
programs every few seconds. Turn them off from the tray menu ("Speak up with suggestions").
"""
import ctypes
import json
import re
import threading
import time
from ctypes import wintypes
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CFG = BASE_DIR / "config" / "api_keys.json"

FEED_SECONDS = 45          # active time on the feed (within the last ~2 minutes) before he asks
REFRESHES = 3              # ...or this many refreshes / returns to the feed in ~3 minutes
OFFER_COOLDOWN = 30 * 60   # at most one offer per half hour
DECLINE_COOLDOWN = 2 * 3600
GAME_COOLDOWN = 3 * 3600

_FEED_TITLE = re.compile(r"^(?:\(\d+\)\s*)?(YouTube|Subscriptions - YouTube|Home - YouTube)"
                         r"(?:\s*[-—–]\s*(?:Opera|Opera GX|Google Chrome|Microsoft Edge|Brave|Mozilla Firefox).*)?$", re.I)
_BROWSERS = ("opera", "chrome", "msedge", "brave", "firefox")


def enabled() -> bool:
    try:
        return bool(json.loads(CFG.read_text(encoding="utf-8")).get("proactive", True))
    except Exception:
        return True


# ── what's on screen ─────────────────────────────────────────────────────────
def foreground() -> tuple[str, str]:
    """(window title, process name) of the window you're using."""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name = ""
    try:
        import psutil
        name = psutil.Process(pid.value).name().lower()
    except Exception:
        pass
    return buf.value.strip(), name


def idle_seconds() -> float:
    """Seconds since you last touched the mouse or keyboard."""
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000.0


def on_youtube_feed(title: str, proc: str) -> bool:
    return any(b in proc for b in _BROWSERS) and bool(_FEED_TITLE.match(title))


# ── the watcher ──────────────────────────────────────────────────────────────
class Watcher:
    def __init__(self, ask_feed, remark_game, can_speak):
        """ask_feed(): offer a suggestion. remark_game(name): comment on a game.
        can_speak(): True when Jarvis is idle (not listening to / talking with you)."""
        self.ask_feed, self.remark_game, self.can_speak = ask_feed, remark_game, can_speak
        self.feed_active: list[float] = []      # timestamps of active seconds on the feed
        self.feed_entries: list[float] = []     # times you (re)loaded the feed
        self.was_on_feed = False
        self.last_offer = 0.0
        self.declined_at = 0.0
        self.games_seen: dict[str, float] = {}
        self.known_pids: set = set()

    def declined(self):
        self.declined_at = time.time()

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="immersive").start()

    def _loop(self):
        self._prime_games()
        tick = 0
        while True:
            time.sleep(2)
            tick += 1
            try:
                if not enabled():
                    continue
                self._check_feed()
                if tick % 3 == 0:
                    self._check_games()
            except Exception as e:
                print(f"[Immersive] ⚠️ {e}")
                time.sleep(10)

    # YouTube feed
    def _check_feed(self):
        now = time.time()
        title, proc = foreground()
        on_feed = on_youtube_feed(title, proc)
        if on_feed and not self.was_on_feed:
            self.feed_entries.append(now)
        self.was_on_feed = on_feed
        if on_feed and idle_seconds() < 4:              # actually scrolling / clicking around
            self.feed_active.append(now)
        self.feed_active = [t for t in self.feed_active if now - t < 120]
        self.feed_entries = [t for t in self.feed_entries if now - t < 180]
        if not on_feed:
            return
        browsing = len(self.feed_active) * 2 >= FEED_SECONDS or len(self.feed_entries) >= REFRESHES
        if not browsing or now - self.last_offer < OFFER_COOLDOWN or now - self.declined_at < DECLINE_COOLDOWN:
            return
        if not self.can_speak():
            return
        self.last_offer = now
        self.feed_active.clear()
        self.feed_entries.clear()
        print("[Immersive] 📺 lots of feed scrolling — offering a suggestion")
        self.ask_feed()

    # games
    @staticmethod
    def _game_name(exe: str) -> str | None:
        e = exe.replace("/", "\\").lower()
        m = re.search(r"\\steamapps\\common\\([^\\]+)\\", e) or re.search(r"\\epic games\\([^\\]+)\\", e)
        if not m:
            return None
        name = m.group(1)
        if name in _NOT_GAMES or any(w in name for w in ("wallpaper", "soundpad", "steamvr", "redist", "sdk",
                                                         "dedicated server", "benchmark", "lossless scaling",
                                                         "tool", "editor", "launcher", "voicemod", "obs ")):
            return None
        return name

    def _game_procs(self):
        from actions.winutil import procs                # own info dicts: p.info is shared across threads
        for p, info in procs(["exe"]):
            exe = info.get("exe") or ""
            if "steamapps" in exe.lower() or "epic games" in exe.lower():
                g = self._game_name(exe)
                if g:
                    yield p.pid, g

    def _prime_games(self):
        try:
            self.known_pids = {pid for pid, _ in self._game_procs()}    # already running: no remark
        except Exception:
            pass

    def _check_games(self):
        now = time.time()
        for pid, game in list(self._game_procs()):
            if pid in self.known_pids:
                continue
            self.known_pids.add(pid)
            if now - self.games_seen.get(game, 0) < GAME_COOLDOWN:
                continue
            self.games_seen[game] = now
            pretty = _pretty_game(game)
            print(f"[Immersive] 🎮 {pretty} started")
            self.remark_game(pretty)


_NOT_GAMES = {"launcher", "epic online services", "directxredist", "steamworks shared", "steam controller configs",
              "wallpaper_engine", "wallpaper engine", "soundpad", "steamvr", "lossless scaling", "fpsmonitor",
              "spacewar", "steam linux runtime", "proton", "medal", "overwolf", "aseprite", "blender",
              "rpg maker", "game maker studio 2", "gamemaker", "unity hub", "streamlabs", "voicemeeter"}


def _pretty_game(folder: str) -> str:
    """Steam folder names -> how the game is called ('rocket league' -> 'Rocket League')."""
    try:
        from actions import direct_control as dc
        for low, real in dc._start_names.items():
            if re.sub(r"[^a-z0-9]", "", low) == re.sub(r"[^a-z0-9]", "", folder):
                return real
    except Exception:
        pass
    return " ".join(w.capitalize() if w.islower() else w for w in re.split(r"[_\s]+", folder) if w)


def game_remark(game: str) -> str:
    try:
        import claude_client as cc
        text = cc.complete(f"The user just launched the game: {game}.",
                           system=("You are J.A.R.V.I.S., a dry-witted British butler AI. Say ONE short line "
                                   "(max 14 words) reacting to the user starting this game — playful, in character. "
                                   "It must be a statement: NO question, NO offer to do anything, no emoji, never "
                                   "say 'Jarvis'."),
                           max_tokens=60).strip()
        if text and "?" not in text:
            return text
    except Exception as e:
        print(f"[Immersive] remark failed: {e}")
    return f"{game}. Enjoy, sir."
