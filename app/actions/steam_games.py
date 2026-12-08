"""Steam: launch / install your games by name, and (with a free Steam Web API key) see friends online.

Your installed games are read straight from your Steam folder — no account needed.
Optional in config/api_keys.json: steam_api_key (steamcommunity.com/dev/apikey) for friends + owned games.
"""
import difflib
import json
import os
import re
import time
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
CFG = BASE_DIR / "config" / "api_keys.json"
_owned_cache = {"at": 0, "games": {}}
_SKIP = re.compile(r"(redistributable|steamworks|proton|steam linux runtime|soundtrack|dedicated server|sdk\b)", re.I)


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def steam_dir() -> Path | None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            p = Path(winreg.QueryValueEx(k, "SteamPath")[0])
            if p.exists():
                return p
    except Exception:
        pass
    for p in (Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam",
              Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Steam"):
        if p.exists():
            return p
    return None


def _libraries(root: Path) -> list[Path]:
    libs = [root / "steamapps"]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    try:
        for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
            p = Path(m.group(1).replace("\\\\", "\\")) / "steamapps"
            if p.exists() and p not in libs:
                libs.append(p)
    except Exception:
        pass
    return libs


def installed_games() -> dict[str, str]:
    """{game name: appid} for games installed on this PC."""
    root = steam_dir()
    games = {}
    if not root:
        return games
    for lib in _libraries(root):
        for acf in lib.glob("appmanifest_*.acf"):
            try:
                txt = acf.read_text(encoding="utf-8", errors="ignore")
                name = re.search(r'"name"\s+"([^"]+)"', txt).group(1)
                appid = re.search(r'"appid"\s+"(\d+)"', txt).group(1)
                if not _SKIP.search(name):
                    games[name] = appid
            except Exception:
                continue
    return games


def my_steam_id() -> str | None:
    root = steam_dir()
    try:
        txt = (root / "config" / "loginusers.vdf").read_text(encoding="utf-8", errors="ignore")
        users = re.findall(r'"(7656\d{13})"\s*\{(.*?)\}', txt, re.S)
        for sid, body in users:
            if re.search(r'"(MostRecent|mostrecent)"\s+"1"', body):
                return sid
        return users[0][0] if users else None
    except Exception:
        return None


def downloading_now() -> dict[str, str]:
    """{appid: game name} for Steam games currently downloading/updating on this PC (from the 'downloading'
    folder). When an appid drops off this list between checks, that game just finished."""
    root = steam_dir()
    if not root:
        return {}
    out = {}
    for lib in _libraries(root):
        dl = lib / "downloading"
        try:
            active = {p.name.split(".")[0].replace("state_", "") for p in dl.iterdir()}
        except Exception:
            continue
        for appid in active:
            if not appid.isdigit():
                continue
            name = ""
            mani = lib / f"appmanifest_{appid}.acf"
            try:
                m = re.search(r'"name"\s+"([^"]+)"', mani.read_text(encoding="utf-8", errors="ignore"))
                name = m.group(1) if m else ""
            except Exception:
                pass
            out[appid] = name or _app_name(appid) or f"app {appid}"
    return out


def owned_games() -> dict[str, str]:
    """{name: appid} for every game you own (needs steam_api_key)."""
    key = _cfg().get("steam_api_key")
    sid = my_steam_id()
    if not (key and sid):
        return {}
    if time.time() - _owned_cache["at"] < 6 * 3600 and _owned_cache["games"]:
        return _owned_cache["games"]
    try:
        r = requests.get("https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/", timeout=10,
                         params={"key": key, "steamid": sid, "include_appinfo": 1, "include_played_free_games": 1})
        games = {g["name"]: str(g["appid"]) for g in r.json().get("response", {}).get("games", [])}
        _owned_cache.update(at=time.time(), games=games)
        return games
    except Exception as e:
        print(f"[Steam] owned games failed: {e}")
        return {}


def _vdf(text: str) -> dict:
    """Tiny parser for Valve's KeyValues text files."""
    toks = re.findall(r'"((?:[^"\\]|\\.)*)"|([{}])', text)
    stack, cur, key = [], {}, None
    for q, brace in toks:
        if brace == "{":
            new = {}
            if key is not None:
                cur[key] = new
            stack.append(cur)
            cur, key = new, None
        elif brace == "}":
            cur = stack.pop() if stack else cur
            key = None
        elif key is None:
            key = q
        else:
            cur[key] = q
            key = None
    return cur


def _find_key(d: dict, name: str):
    for k, v in d.items():
        if k.lower() == name.lower():
            return v
    return None


_name_cache: dict[str, str] = {}


def _app_name(appid: str) -> str:
    if appid in _name_cache:
        return _name_cache[appid]
    name = ""
    try:
        j = requests.get("https://store.steampowered.com/api/appdetails", timeout=6,
                         params={"appids": appid, "filters": "basic"}).json()
        name = (j.get(appid, {}).get("data") or {}).get("name", "")
    except Exception:
        pass
    _name_cache[appid] = name
    return name


def playtime() -> list[dict]:
    """Every game's total playtime on this Steam account, most played first — read from Steam's own
    local file (userdata/<you>/config/localconfig.vdf), no key needed. Steam keeps it up to date."""
    root, sid = steam_dir(), my_steam_id()
    if not root:
        return []
    files = []
    if sid:
        files.append(root / "userdata" / str(int(sid) - 76561197960265728) / "config" / "localconfig.vdf")
    files += sorted((root / "userdata").glob("*/config/localconfig.vdf"), key=lambda p: -p.stat().st_mtime)
    data = None
    for f in files:
        if f.exists():
            try:
                data = _vdf(f.read_text(encoding="utf-8", errors="ignore"))
                break
            except Exception:
                continue
    if not data:
        return []
    node = data
    for k in ("UserLocalConfigStore", "Software", "Valve", "Steam"):
        node = _find_key(node, k) or {}
    apps = _find_key(node, "apps") or {}
    names = {v: k for k, v in installed_games().items()}
    names.update({v: k for k, v in owned_games().items()})
    out = []
    for appid, info in apps.items():
        if not isinstance(info, dict):
            continue
        mins = int(info.get("Playtime") or info.get("playtime") or 0)
        if mins <= 0:
            continue
        out.append({"appid": appid, "minutes": mins, "two_weeks": int(info.get("Playtime2wks") or 0),
                    "last": int(info.get("LastPlayed") or 0), "name": names.get(appid, "")})
    out.sort(key=lambda g: -g["minutes"])
    for g in out[:12]:
        if not g["name"]:
            g["name"] = _app_name(g["appid"])
    return [g for g in out if g["name"] and not _SKIP.search(g["name"])]


def _hours(m: int) -> str:
    return f"{m / 60:.1f} hours" if m >= 60 else f"{m} minutes"


_last_picks: list[str] = []
_NOT_A_GAME = re.compile(r"wallpaper|soundpad|lossless scaling|\btools?\b|editor|\bsdk\b|benchmark|steamvr|"
                         r"\bobs\b|voicemeeter|aseprite|blender|rpg maker|gamemaker|game maker|streamlabs|"
                         r"fpsmonitor|spacewar|medal|overwolf|unity hub|driver|launcher", re.I)


def pick_game() -> dict | None:
    """A game you'd like to play right now: one of your INSTALLED games, weighted toward what you've
    been playing lately and what you've put the most hours into, with a little variety."""
    import math
    import random
    installed = installed_games()
    if not installed:
        return None
    by_id = {v: k for k, v in installed.items() if not _NOT_A_GAME.search(k)}
    if not by_id:
        return None
    played = {g["appid"]: g for g in playtime() if g["appid"] in by_id}
    now = time.time()
    scored = []
    for appid, name in by_id.items():
        g = played.get(appid)
        if g:
            days = (now - g["last"]) / 86400 if g["last"] else 365
            score = (1 + g["two_weeks"] / 60) * 3 + math.log1p(g["minutes"] / 60) + 2 / (1 + days / 7)
        else:
            score = 0.3                                   # installed but never played: small chance
        if name in _last_picks[-2:]:
            score *= 0.3                                  # don't pick the same one every time
        scored.append((score, name, appid, g))
    scored.sort(key=lambda x: -x[0])
    top = scored[:5]
    score, name, appid, g = random.choices(top, weights=[x[0] ** 2 for x in top])[0]
    _last_picks.append(name)
    return {"name": name, "appid": appid, "minutes": (g or {}).get("minutes", 0),
            "two_weeks": (g or {}).get("two_weeks", 0)}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _find(name: str, games: dict[str, str]) -> str | None:
    q = _norm(name)
    if not q or not games:
        return None
    by = {_norm(n): n for n in games}
    if q in by:
        return by[q]
    starts = [n for k, n in by.items() if k.startswith(q)]
    if starts:
        return min(starts, key=len)
    contains = [n for k, n in by.items() if q in k]
    if contains:
        return min(contains, key=len)
    close = difflib.get_close_matches(q, list(by), n=1, cutoff=0.6)
    return by[close[0]] if close else None


def unplayed_games() -> list[str]:
    """Installed games with no playtime at all on this account (not tools)."""
    installed = installed_games()
    played = {g["appid"] for g in playtime() if g.get("minutes")}
    return sorted(n for n, a in installed.items() if a not in played and not _NOT_A_GAME.search(n))


def steam(action: str = "launch", game: str = "", **_):
    action = (action or "launch").lower()
    if action in ("new", "new_game", "unplayed", "never_played"):
        import random
        names = unplayed_games()
        if not names:
            return "Every game installed on Steam has playtime already — nothing new to you there."
        random.shuffle(names)
        installed = installed_games()
        os.startfile(f"steam://rungameid/{installed[names[0]]}")

        def redo(n):
            os.startfile(f"steam://rungameid/{installed[n]}")
            return f"Launching {n} instead (never played)."
        try:
            import followups
            followups.pick("a new steam game", names[0], names[1:6], redo, domain="steam", shortcut=False)
        except Exception:
            pass
        return f"Launching {names[0]}: installed, and you've never played it."
    if action in ("pick", "suggest", "random", "recommend"):
        g = pick_game()
        if not g:
            return "No installed Steam games found."
        os.startfile(f"steam://rungameid/{g['appid']}")
        why = (f"{_hours(g['two_weeks'])} in the last two weeks" if g["two_weeks"] else
               f"{_hours(g['minutes'])} total" if g["minutes"] else "installed but not played yet")
        return f"Launching {g['name']} ({why})."
    if action in ("playtime", "most_played", "stats", "hours"):
        games = playtime()
        if not games:
            return "I couldn't read your Steam playtime (is Steam installed and signed in on this PC?)."
        if game:
            m = _find(game, {g["name"]: g for g in games})
            g = next((x for x in games if x["name"] == m), None)
            if not g:
                return f"No playtime recorded for '{game}'."
            last = time.strftime("%b %d", time.localtime(g["last"])) if g["last"] else "unknown"
            return (f"{g['name']}: {_hours(g['minutes'])} total, {_hours(g['two_weeks'])} in the last two weeks, "
                    f"last played {last}.")
        top = ", ".join(f"{g['name']} ({_hours(g['minutes'])})" for g in games[:8])
        recent = sorted((g for g in games if g["two_weeks"]), key=lambda g: -g["two_weeks"])[:4]
        return (f"Most played on Steam: {top}."
                + (" Last two weeks: " + ", ".join(f"{g['name']} ({_hours(g['two_weeks'])})" for g in recent) + "."
                   if recent else ""))
    if action in ("list", "library", "installed"):
        games = sorted(installed_games())
        return f"Installed Steam games ({len(games)}): " + ", ".join(games) if games else "No Steam games found."
    if action == "friends":
        key, sid = _cfg().get("steam_api_key"), my_steam_id()
        if not key:
            return "I need a Steam Web API key for that — add it in the Connect accounts window."
        try:
            fl = requests.get("https://api.steampowered.com/ISteamUser/GetFriendList/v1/", timeout=10,
                              params={"key": key, "steamid": sid, "relationship": "friend"}).json()
            ids = [f["steamid"] for f in fl.get("friendslist", {}).get("friends", [])][:100]
            if not ids:
                return "I can't see your friends list (it may be private)."
            ps = requests.get("https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/", timeout=10,
                              params={"key": key, "steamids": ",".join(ids)}).json()["response"]["players"]
        except Exception as e:
            return f"Steam friends lookup failed: {e}"
        playing = [f"{p['personaname']} ({p['gameextrainfo']})" for p in ps if p.get("gameextrainfo")]
        online = [p["personaname"] for p in ps if p.get("personastate", 0) > 0 and not p.get("gameextrainfo")]
        parts = []
        if playing:
            parts.append("Playing: " + ", ".join(playing))
        if online:
            parts.append("Online: " + ", ".join(online))
        return "; ".join(parts) or "None of your Steam friends are online."
    installed = installed_games()
    match = _find(game, installed)
    if action == "launch":
        if match:
            os.startfile(f"steam://rungameid/{installed[match]}")
            return f"Launching {match}."
        owned = owned_games()
        m2 = _find(game, owned)
        if m2:
            return f"{m2} isn't installed. Say 'install {m2}' and I'll start the download."
        return f"I couldn't find '{game}' in your Steam library."
    if action == "install":
        if match:
            return f"{match} is already installed."
        owned = owned_games()
        m2 = _find(game, owned)
        if m2:
            os.startfile(f"steam://install/{owned[m2]}")
            return f"Steam is asking to install {m2} — confirm in Steam."
        return (f"I couldn't find '{game}' in the games you own." if owned else
                "I need a Steam Web API key to see games you own but haven't installed.")
    return f"Unknown Steam action '{action}'."


TOOLS = {"steam": steam}
DECLARATIONS = [{
    "name": "steam",
    "description": ("The user's Steam library: launch an installed game by name, install an owned game, list "
                    "installed games, see their playtime (most played games, hours in a game, what they've played "
                    "lately), or see which Steam friends are online / what they're playing."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "launch | install | list | playtime | pick | new | friends. "
                   "new = an installed game they've NEVER played (0 playtime). "
                   "'pick' = they want you to choose a game for them ('a game I'd like', 'a random game'): "
                   "picks one of their installed games from what they actually play and launches it"},
        "game": {"type": "string", "description": "Game name as the user said it"}},
        "required": ["action"]},
}]
