import datetime
import json
import os
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "profiles.json"
ACTIVITY = BASE / "config" / "activity"
_lock = threading.Lock()
_on_change = []

PROFILES = {
    "roblox_dev":   ("Roblox developer", 5, "player feedback from your game's Discord, publish reminders in briefings, script help"),
    "coder":        ("Coder", 4, "code helpers"),
    "artist_3d":    ("3D artist", 4, "'tell me when the render's done'"),
    "gamer":        ("Gamer", 4, "game updates, Steam, game mode, Roblox game launching, games in briefings"),
    "student":      ("Student", 4, "your school app's assignments read automatically: due today / tomorrow, new ones posted "
                                    "(connect it in Connect accounts — homework reminders work for everyone)"),
    "chess":        ("Chess player", 4, "real chess-engine help"),
    "minecraft":    ("Minecraft player", 4, "Minecraft routines"),
    "streamer":     ("Streamer / clipper", 3, "nothing yet (clipping is switched off)"),
    "video_editor": ("Video editor", 4, "'tell me when the export's done'"),
    "spotify":      ("Spotify listener", 2, "Spotify playlists by name (music still works without it)"),
    "youtube":      ("YouTube watcher", 4, "video picks for you"),
    "server_owner": ("Discord server owner", 5, "player / member feedback from your server"),
    "smart_home":   ("Smart home", 1, "lights and plugs (shows up once lights are connected)"),
    "phone":        ("Phone link", 1, "sending things to your phone (shows up once the phone is linked)"),
}


TOOL_PROFILES = {
    "player_feedback": ("roblox_dev", "server_owner"),
    "chess_help": ("chess",),
    "dev_agent": ("coder",), "code_helper": ("coder", "roblox_dev"),
    "game_updater": ("gamer",), "steam": ("gamer",), "steam_sales": ("gamer",), "roblox_game": ("gamer", "roblox_dev"),
    "clip_that": ("streamer", "gamer"),
    "recommend_video": ("youtube",),
    "smart_home": ("smart_home",),
    "send_to_phone": ("phone",),
}


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)


def _connected(name: str):
    try:
        cfg = json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        cfg = {}
    try:
        if name == "smart_home":
            from actions import smart_home
            return smart_home.connected(cfg)
        if name == "phone":
            return bool(cfg.get("discord_bot_token") and str(cfg.get("discord_owner_id") or "").strip().isdigit())
        if name == "student":
            import school_feed
            return True if school_feed.connected(cfg) else None
    except Exception:
        return None
    return None


def active(name: str) -> bool:
    if name not in PROFILES:
        return False
    d = _load()
    ov = (d.get("overrides") or {}).get(name)
    if ov is not None:
        return bool(ov)
    c = _connected(name)
    if c is not None:
        return c
    r = (d.get("results") or {}).get(name)
    return True if r is None else bool(r.get("on"))


def active_set() -> set:
    return {n for n in PROFILES if active(n)}


def set_override(name: str, value):
    with _lock:
        d = _load()
        ov = d.setdefault("overrides", {})
        if value is None:
            ov.pop(name, None)
        else:
            ov[name] = bool(value)
        _save(d)
    _changed()


def set_setting(key: str, value):
    with _lock:
        d = _load()
        d.setdefault("settings", {})[key] = value
        _save(d)


def setting(key: str, default=None):
    return (_load().get("settings") or {}).get(key, default)


def on_change(fn):
    _on_change.append(fn)


def _changed():
    for fn in list(_on_change):
        try:
            fn()
        except Exception as e:
            print(f"[Profiles] change hook failed: {e}")


def tool_allowed(name: str, act: set | None = None) -> bool:
    try:
        import edition
        if edition.tool_hidden(name):
            return False
    except Exception:
        pass
    need = TOOL_PROFILES.get(name)
    if not need:
        return True
    act = act if act is not None else active_set()
    return any(p in act for p in need)


def filter_prompt(text: str, act: set | None = None) -> str:
    act = act if act is not None else active_set()
    try:
        import edition
        hidden = edition.OWNER_ONLY_TOOLS if edition.public() else set()
    except Exception:
        hidden = set()
    out = []
    for line in text.splitlines():
        if hidden and any(t in line for t in hidden):
            continue
        m = re.match(r"^@([a-z_|]+)\s", line)
        if m:
            if not any(p in act for p in m.group(1).split("|")):
                continue
            line = line[m.end():]
        out.append(line)
    return "\n".join(out)


class Signals:
    def __init__(self, days: int = 30):
        self.days = days
        self._hours = None
        self._sites = None
        self._apps = None

    def installed(self, *names) -> bool:
        if self._apps is None:
            try:
                from actions import direct_control as dc
                if not dc._start_names:
                    dc.index_apps()
                self._apps = set(dc._start_names)
            except Exception:
                self._apps = set()
        pat = re.compile("|".join(re.escape(n.lower()) for n in names))
        return any(pat.search(a) for a in self._apps)

    def exe(self, *patterns) -> bool:
        import glob
        return any(glob.glob(os.path.expandvars(p)) for p in patterns)

    def hours(self, pattern: str) -> float:
        if self._hours is None:
            tot: dict = {}
            cutoff = (datetime.date.today() - datetime.timedelta(days=self.days)).isoformat()
            for f in ACTIVITY.glob("*.json"):
                if f.stem < cutoff:
                    continue
                try:
                    d = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    continue
                for k, v in list((d.get("apps") or {}).items()) + list((d.get("games") or {}).items()):
                    tot[k] = tot.get(k, 0) + v
                for s in d.get("sessions") or []:
                    for what in s[3] if len(s) > 3 else []:
                        key = "title:" + str(what).lower()
                        tot[key] = tot.get(key, 0) + max(0, s[1] - s[0])
            self._hours = tot
        rx = re.compile(pattern, re.I)
        return sum(v for k, v in self._hours.items() if rx.search(k)) / 3600

    def game_hours(self) -> float:
        h = 0.0
        cutoff = (datetime.date.today() - datetime.timedelta(days=self.days)).isoformat()
        for f in ACTIVITY.glob("*.json"):
            if f.stem >= cutoff:
                try:
                    h += sum((json.loads(f.read_text(encoding="utf-8")).get("games") or {}).values()) / 3600
                except Exception:
                    pass
        return h + self.hours(r"^roblox$")

    def visits(self, pattern: str) -> int:
        if self._sites is None:
            try:
                from actions import browser_history as bh
                self._sites = dict(bh.top_sites(self.days, 400))
            except Exception:
                self._sites = {}
        rx = re.compile(pattern, re.I)
        return sum(n for host, n in self._sites.items() if rx.search(host))

    def recent_files(self, exts: tuple, days: int = 60, cap_s: float = 3.0) -> tuple[int, float | None]:
        home = Path.home()
        roots = [home / "Desktop", home / "Documents", home / "Downloads", home / "Videos", home / "Pictures"]
        roots += [p for p in home.glob("OneDrive*") if p.is_dir()]
        t0, since, n, newest = time.time(), time.time() - days * 86400, 0, None
        for root in roots:
            if not root.exists():
                continue
            for dirpath, dirs, files in os.walk(root):
                if time.time() - t0 > cap_s:
                    return n, newest
                depth = len(Path(dirpath).relative_to(root).parts)
                dirs[:] = [d for d in dirs if not d.startswith((".", "node_modules", "AppData", "$")) and depth < 4]
                for f in files:
                    if f.lower().endswith(exts):
                        try:
                            m = os.path.getmtime(os.path.join(dirpath, f))
                        except OSError:
                            continue
                        if m >= since:
                            n += 1
                            newest = max(newest or 0, m)
        return n, newest

    def git_repos(self, cap_s: float = 2.0) -> int:
        home = Path.home()
        roots = [home / "source", home / "Projects", home / "projects", home / "Documents", home / "Desktop",
                 home / "dev", home / "code", home / "repos"]
        t0, n = time.time(), 0
        for root in roots:
            if not root.exists():
                continue
            for dirpath, dirs, _ in os.walk(root):
                if time.time() - t0 > cap_s:
                    return n
                if ".git" in dirs:
                    n += 1
                    dirs[:] = []
                    continue
                depth = len(Path(dirpath).relative_to(root).parts)
                dirs[:] = [d for d in dirs if not d.startswith((".", "node_modules", "$")) and depth < 3]
        return n


def _ago(ts: float | None) -> str:
    if not ts:
        return ""
    d = int((time.time() - ts) // 86400)
    return "today" if d == 0 else "yesterday" if d == 1 else f"{d} days ago"


def roblox_games(username: str) -> dict:
    import requests
    r = requests.post("https://users.roblox.com/v1/usernames/users", timeout=8,
                      json={"usernames": [username], "excludeBannedUsers": False}).json()
    users = r.get("data") or []
    if not users:
        raise RuntimeError(f"no Roblox user called {username}")
    uid = users[0]["id"]
    games = []
    g = requests.get(f"https://games.roblox.com/v2/users/{uid}/games", timeout=8,
                     params={"limit": 50, "sortOrder": "Desc", "accessFilter": 2}).json()
    games += g.get("data") or []
    try:
        roles = requests.get(f"https://groups.roblox.com/v1/users/{uid}/groups/roles", timeout=8).json().get("data") or []
        for gr in roles:
            if (gr.get("role") or {}).get("rank") == 255:
                gg = requests.get(f"https://games.roblox.com/v2/groups/{gr['group']['id']}/games", timeout=8,
                                  params={"limit": 50, "sortOrder": "Desc", "accessFilter": 2}).json()
                games += gg.get("data") or []
    except Exception:
        pass

    def ts(v):
        try:
            return datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
        except Exception:
            return 0.0
    return {"games": len(games), "names": [x.get("name", "") for x in games][:6],
            "newest_update": max((ts(x.get("updated")) for x in games), default=0.0) or None,
            "newest_created": max((ts(x.get("created")) for x in games), default=0.0) or None}


def _studio_last_opened() -> float | None:
    newest = None
    for d in (os.path.expandvars(r"%LOCALAPPDATA%\Roblox\logs"), os.path.expandvars(r"%LOCALAPPDATA%\Roblox\Logs")):
        try:
            for f in Path(d).glob("*Studio*"):
                m = f.stat().st_mtime
                newest = max(newest or 0, m)
        except Exception:
            continue
    return newest


def _studio_mcp() -> bool:
    cands = [Path(os.path.expandvars(r"%APPDATA%\Claude\claude_desktop_config.json"))]
    cands += list(Path(os.path.expandvars(r"%LOCALAPPDATA%\Packages")).glob(
        "Claude_*/LocalCache/Roaming/Claude/claude_desktop_config.json"))
    for c in cands:
        try:
            if re.search(r"roblox", c.read_text(encoding="utf-8"), re.I):
                return True
        except Exception:
            continue
    return False


def _server_owner() -> tuple[bool, str]:
    try:
        import phone_link
        cfg = json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
        token, owner = (cfg.get("discord_bot_token") or "").strip(), str(cfg.get("discord_owner_id") or "")
        if not token or not owner:
            return False, ""
        for g in phone_link.api("GET", "/users/@me/guilds", token) or []:
            full = phone_link.api("GET", f"/guilds/{g['id']}", token) or {}
            if str(full.get("owner_id")) == owner:
                return True, g.get("name", "a server")
    except Exception:
        pass
    return False, ""


def score_all(s: Signals | None = None) -> dict:
    s = s or Signals()
    R = {}

    def add(name, pts, why):
        R.setdefault(name, []).append((pts, why))

    if s.exe(r"%LOCALAPPDATA%\Roblox\Versions\*\RobloxStudioBeta.exe") or s.installed("roblox studio"):
        add("roblox_dev", 2, "Roblox Studio is installed")
    h = s.hours(r"roblox studio|robloxstudio")
    if h >= 1:
        add("roblox_dev", 4 if h >= 10 else 3, f"Studio used {h:.0f} h this month")
    last_studio = _studio_last_opened()
    if last_studio and time.time() - last_studio < 30 * 86400:
        add("roblox_dev", 3 if time.time() - last_studio < 7 * 86400 else 2, f"Studio last opened {_ago(last_studio)}")
    n, newest = s.recent_files((".rbxl", ".rbxlx", ".rbxm", ".rbxmx"))
    if n:
        add("roblox_dev", 3 if newest and time.time() - newest < 7 * 86400 else 2,
            f"{n} Roblox place/model file(s) saved lately (newest {_ago(newest)})")
    if _studio_mcp():
        add("roblox_dev", 2, "Studio is connected to Claude")
    user = setting("roblox_username")
    if user:
        try:
            rg = roblox_games(user)
            last = max(rg["newest_update"] or 0, rg["newest_created"] or 0)
            if rg["games"] and last and time.time() - last < 90 * 86400:
                add("roblox_dev", 5 if time.time() - last < 30 * 86400 else 3,
                    f"{rg['games']} game(s) of yours on Roblox, last updated {_ago(last)}")
            elif rg["games"]:
                add("roblox_dev", 1, f"{rg['games']} game(s) of yours on Roblox (none updated in 3 months)")
        except Exception as e:
            print(f"[Profiles] Roblox games check: {e}")
    if s.installed("visual studio code", "pycharm", "cursor", "intellij", "visual studio 20", "sublime text", "zed"):
        add("coder", 1, "a code editor is installed")
    h = s.hours(r"vs code|^code$|pycharm|cursor|intellij|devenv|visual studio|terminal|sublime")
    if h >= 2:
        add("coder", 3 if h >= 6 else 2, f"code editor / terminal used {h:.0f} h this month")
    repos = s.git_repos()
    if repos:
        add("coder", 2, f"{repos} code project(s) (git) on the PC")
    if s.installed("blender", "maya", "cinema 4d", "3ds max", "houdini", "zbrush"):
        add("artist_3d", 2, "a 3D program is installed")
    h = s.hours(r"blender|maya|cinema 4d|3ds max|houdini|zbrush")
    if h >= 1:
        add("artist_3d", 3, f"3D program used {h:.0f} h this month")
    n, newest = s.recent_files((".blend", ".fbx", ".obj", ".ma", ".mb", ".c4d"))
    if n:
        add("artist_3d", 2, f"{n} 3D file(s) saved lately")
    if s.installed("steam", "epic games", "battle.net", "riot client", "ea app", "xbox", "ubisoft connect", "roblox"):
        add("gamer", 1, "a game launcher is installed")
    h = s.game_hours()
    if h >= 1:
        add("gamer", 4 if h >= 3 else 2, f"{h:.0f} h of games this month")
    v = s.visits(r"classroom\.google|instructure|canvas|schoology|blackboard|quizlet|khanacademy|edpuzzle|"
                 r"clever\.com|powerschool|ixl\.com|brainly|gradescope|\.k12\.|\.edu$|\.edu\.")
    if v >= 5:
        add("student", 4 if v >= 15 else 3, f"school sites visited {v} times this month")
    try:
        import remember
        f = remember._file()
        if f and re.search(r"\b(homework|quiz|test|teacher|school|assignment)\b", remember._read(f), re.I):
            add("student", 1, "school things in what you asked him to remember")
    except Exception:
        pass
    v = s.visits(r"chess\.com|lichess|chess24|chesstempo")
    if v >= 3:
        add("chess", 4, f"chess sites visited {v} times this month")
    h = s.hours(r"title:.*(chess\.com|lichess)")
    if h >= 0.5:
        add("chess", 2, f"{h:.1f} h on chess sites")
    if s.installed("chess.com", "lichess"):
        add("chess", 2, "a chess app is installed")
    if s.installed("modrinth", "prism launcher", "curseforge", "minecraft launcher", "lunar client", "tlauncher"):
        add("minecraft", 2, "a Minecraft launcher is installed")
    h = s.hours(r"^javaw$|minecraft")
    if h >= 1:
        add("minecraft", 3, f"Minecraft played {h:.0f} h this month")
    if s.installed("obs studio", "streamlabs", "medal", "outplayed", "nvidia app"):
        add("streamer", 2, "streaming / clipping software is installed")
    h = s.hours(r"^obs$|obs64|streamlabs|medal")
    if h >= 0.5:
        add("streamer", 2, f"streaming / clipping software used {h:.0f} h")
    if s.visits(r"twitch\.tv|kick\.com|dashboard\.twitch") >= 5:
        add("streamer", 1, "visits Twitch / Kick")
    if s.installed("premiere", "davinci resolve", "capcut", "vegas pro", "after effects", "shotcut", "filmora"):
        add("video_editor", 2, "a video editor is installed")
    h = s.hours(r"premiere|resolve|capcut|vegas|after effects|shotcut|filmora")
    if h >= 1:
        add("video_editor", 3, f"video editor used {h:.0f} h this month")
    if s.installed("spotify"):
        add("spotify", 2, "Spotify is installed")
    try:
        cfg = json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
        if cfg.get("spotify_client_id") and (BASE / "config" / ".spotify_token").exists():
            add("spotify", 2, "Spotify is connected to Jarvis")
    except Exception:
        cfg = {}
    v = s.visits(r"youtube\.com|youtu\.be")
    if v >= 10:
        add("youtube", 4, f"YouTube visited {v} times this month")
    own, server = _server_owner()
    if own:
        add("server_owner", 5, f"you own the server '{server}' (the Jarvis bot is in it)")
    try:
        from actions import smart_home
        b = smart_home.brands(cfg)
        if b:
            add("smart_home", 1, "lights connected: " + ", ".join(smart_home.BRANDS[x] for x in b))
    except Exception:
        pass
    try:
        import school_feed
        if school_feed.connected(cfg):
            add("student", 4, f"{school_feed.platform_name(cfg)} is connected")
    except Exception:
        pass
    try:
        import phone_link
        if phone_link.configured():
            add("phone", 1, "the phone link is set up")
    except Exception:
        pass
    return R


def detect() -> dict:
    t0 = time.time()
    try:
        R = score_all()
    except Exception as e:
        print(f"[Profiles] detection failed: {e}")
        return (_load().get("results") or {})
    results = {}
    for name, (label, need, _) in PROFILES.items():
        sig = R.get(name, [])
        sc = sum(p for p, _ in sig)
        results[name] = {"on": sc >= need, "score": sc, "need": need, "reasons": [w for _, w in sig]}
    before = active_set()
    with _lock:
        d = _load()
        d["results"], d["checked"] = results, time.time()
        _save(d)
    print(f"[Profiles] checked in {time.time() - t0:.1f}s — on: "
          + ", ".join(PROFILES[n][0] for n in PROFILES if results[n]["on"]))
    if active_set() != before:
        _changed()
    return results


def summary() -> list[dict]:
    d = _load()
    res, ov = d.get("results") or {}, d.get("overrides") or {}
    rows = []
    for name, (label, need, unlocks) in PROFILES.items():
        r = res.get(name)
        rows.append({"name": name, "label": label, "unlocks": unlocks, "on": active(name), "connected": _connected(name),
                     "override": ov.get(name), "detected": None if r is None else bool(r.get("on")),
                     "reasons": (r or {}).get("reasons", []), "score": (r or {}).get("score", 0), "need": need})
    return rows


def start():
    def loop():
        time.sleep(60)
        while True:
            try:
                if time.time() - (_load().get("checked") or 0) > 20 * 3600:
                    detect()
            except Exception as e:
                print(f"[Profiles] ⚠️ {e}")
            time.sleep(3600)
    threading.Thread(target=loop, daemon=True, name="profiles").start()
