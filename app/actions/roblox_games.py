"""Launch a specific Roblox game by name ("launch Grow a Garden", "play Blox Fruits on Roblox", "hop back on
the game I played last").

Finds the game with Roblox's own public search (the same one the website uses), preferring games you've
played before (read from Roblox's log files on this PC), then opens it straight into the Roblox app with
Roblox's official roblox://placeId=… link. No mouse, no browser.
"""
import difflib
import json
import os
import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CACHE = BASE / "config" / "roblox_games.json"          # placeId -> name, for games you've played
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JarvisMK", "Accept": "application/json"}


def _clean(name: str) -> str:
    """'[🌱] Grow a Garden 🌶️' -> 'grow a garden'"""
    n = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", name or "")
    n = re.sub(r"[^\w\s']", " ", n.lower())
    n = re.sub(r"\b(update|upd|new|event|x\d+|\d+x)\b", " ", n)
    n = re.sub(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|ii|iii)\b",
               lambda m: str(_NUM[m.group(1)]), n)
    n = re.sub(r"\s+", " ", n).strip()
    return re.sub(r"\s+(?:too|to)$", " 2", n)                    # "grow a garden two" heard as "…too"


_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "ii": 2, "iii": 3}


def _pretty(name: str) -> str:
    """'[🌱] Grow a Garden 🌶️' -> 'Grow a Garden' (what he says out loud)."""
    n = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", name or "")
    n = re.sub(r"[^\w\s'!?&:.,-]", " ", n)
    return re.sub(r"\s+", " ", n).strip(" -:") or (name or "").strip()


def pc_app(name: str) -> str:
    """The app/game installed on this PC with exactly this name ('Teardown', 'tear down' -> 'teardown'), or ''.
    (Dec 2: 'open Teardown' kept launching a Roblox game; Teardown is a PC game.)"""
    n = re.sub(r"[^\w]", "", (name or "").lower())
    n = re.sub(r"(?:onroblox|game|app)$", "", n)
    if not n:
        return ""
    try:
        apps = json.loads((BASE / "config" / "known_apps.json").read_text(encoding="utf-8")).get("apps") or []
    except Exception:
        return ""
    for a in apps:
        if re.sub(r"[^\w]", "", str(a).lower()) == n:
            return str(a)
    return ""


def _load_cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_cache(c: dict):
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def recent_places(limit: int = 15) -> list[tuple[float, str]]:
    """[(when, placeId)] of games you joined, newest first — from Roblox's own logs."""
    logs = Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox" / "logs"
    seen, out = set(), []
    try:
        files = sorted(logs.glob("*.log"), key=lambda f: f.stat().st_mtime, reverse=True)[:60]
    except Exception:
        return []
    for f in files:
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        ids = re.findall(r"Joining game '[^']*' place (\d+)", txt) or re.findall(r"placeId[=:]\s*(\d{5,})", txt)
        for pid in reversed(ids):
            if pid not in seen:
                seen.add(pid)
                out.append((f.stat().st_mtime, pid))
        if len(out) >= limit:
            break
    return out[:limit]


def _name_of(pid: str, cache: dict) -> str:
    if pid in cache:
        return cache[pid]
    import requests
    try:
        uni = requests.get(f"https://apis.roblox.com/universes/v1/places/{pid}/universe", headers=_UA, timeout=5).json()
        data = requests.get(f"https://games.roblox.com/v1/games?universeIds={uni['universeId']}", headers=_UA,
                            timeout=5).json()["data"]
        cache[pid] = data[0]["name"]
    except Exception:
        return ""
    return cache[pid]


def search(query: str) -> list[dict]:
    """Roblox's own game search: [{name, placeId, playing, likes}] best first (no ads)."""
    import requests
    r = requests.get("https://apis.roblox.com/search-api/omni-search", headers=_UA, timeout=7, params={
        "searchQuery": query, "sessionId": f"jarvis{int(time.time())}", "pageType": "all"})
    r.raise_for_status()
    data = r.json()
    groups = data.get("searchResults", data) if isinstance(data, dict) else data
    out = []
    for g in groups or []:
        if (g.get("contentGroupType") or "").lower() != "game":
            continue
        for c in g.get("contents") or []:
            if c.get("isSponsored") or not c.get("rootPlaceId"):
                continue
            out.append({"name": c.get("name", ""), "placeId": str(c["rootPlaceId"]),
                        "universeId": str(c.get("universeId") or ""),
                        "playing": c.get("playerCount") or 0, "likes": c.get("totalUpVotes") or 0,
                        "dislikes": c.get("totalDownVotes")})
    return out


# ── "a game I've NEVER played" (Nov 6) ─────────────────────────────────────────────────────────────────────────────
# Asked for a new game, he launched seven games in a row the user had played for years — he could only see the
# last few games in Roblox's logs, so he picked the most popular ones (exactly the ones everyone has played).
# Now: the user's whole history comes from the badges they've earned (almost every real game gives badges, and
# Roblox shows anyone's earned badges), plus the logs, plus every game they've said "I've played that" to.
# Picks come from Roblox's own charts, only well-liked games with real player counts (no low-effort "AI slop").
PLAYED = BASE / "config" / "roblox_played.json"
_new_picks: list[dict] = []


def _played_file() -> dict:
    try:
        return json.loads(PLAYED.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_played(d: dict):
    try:
        PLAYED.parent.mkdir(parents=True, exist_ok=True)
        PLAYED.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _user_id() -> str:
    """Their Roblox user id: told once ("my Roblox name is …"), from config (roblox_user_id), or from Roblox's
    own logs on this PC."""
    if str(_played_file().get("user_id") or "").isdigit():
        return str(_played_file()["user_id"])
    try:
        cfg = json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
        if str(cfg.get("roblox_user_id") or "").isdigit():
            return str(cfg["roblox_user_id"])
    except Exception:
        pass
    logs = Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox" / "logs"
    try:
        files = sorted(logs.glob("*.log"), key=lambda f: f.stat().st_mtime, reverse=True)[:15]
    except Exception:
        return ""
    for f in files:
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        m = re.search(r"userid[\s:=\"]+(\d{3,})", txt, re.I) or re.search(r"\buserId=(\d{3,})", txt)
        if m:
            return m.group(1)
    return ""


def _badge_universes(uid: str, pages: int = 20) -> set:
    """Every game they've earned a badge in (universe ids; place ids too, to be safe)."""
    import requests
    out, cursor = set(), ""
    for _ in range(pages):
        try:
            r = requests.get(f"https://badges.roblox.com/v1/users/{uid}/badges", headers=_UA, timeout=8,
                             params={"limit": 100, "sortOrder": "Desc", **({"cursor": cursor} if cursor else {})})
            if r.status_code == 429:
                break                                   # rate limited: use what we have
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            print(f"[Roblox] badge history: {e}")
            break
        for b in data.get("data") or []:
            for k in ("awardingUniverse", "awarder"):
                v = b.get(k) or {}
                if v.get("id"):
                    out.add(str(v["id"]))
                if v.get("rootPlaceId"):
                    out.add(str(v["rootPlaceId"]))
        cursor = data.get("nextPageCursor") or ""
        if not cursor:
            break
        time.sleep(0.15)
    return out


def played_ids(refresh: bool = False) -> tuple[set, set]:
    """(ids of games they've played, cleaned names of games they've said they played)."""
    d = _played_file()
    if refresh or time.time() - d.get("badges_at", 0) > 86400:
        uid = _user_id()
        if uid:
            got = _badge_universes(uid)
            if got:
                d["badge_ids"], d["badges_at"] = sorted(got), time.time()
                print(f"[Roblox] history: {len(got)} games from badges")
            _save_played(d)
        else:
            print("[Roblox] no Roblox user id found — using recent games only")
    ids = set(d.get("badge_ids") or []) | set(d.get("marked_ids") or [])
    ids |= {pid for _, pid in recent_places(60)}
    return ids, set(d.get("marked_names") or [])


def set_user(username: str) -> str:
    """'my Roblox name is X' -> their user id, kept so the whole play history can be read."""
    import requests
    name = (username or "").strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", name):
        return "What's your Roblox username, exactly as it's spelled?"
    try:
        r = requests.post("https://users.roblox.com/v1/usernames/users", headers=_UA, timeout=8,
                          json={"usernames": [name], "excludeBannedUsers": False})
        hit = (r.json().get("data") or [None])[0]
    except Exception as e:
        return f"Couldn't reach Roblox to look that name up ({e})."
    if not hit:
        return f"Roblox has no user called {name}."
    d = _played_file()
    d["user_id"], d["badges_at"] = str(hit["id"]), 0
    _save_played(d)
    ids, _ = played_ids(refresh=True)
    return f"That's you: {hit.get('name', name)}. {len(ids)} games played, I see."


def mark_played(name: str = "", place: str = "", universe: str = ""):
    d = _played_file()
    if name:
        d.setdefault("marked_names", [])
        if _clean(name) not in d["marked_names"]:
            d["marked_names"].append(_clean(name))
    for i in (place, universe):
        if i:
            d.setdefault("marked_ids", [])
            if str(i) not in d["marked_ids"]:
                d["marked_ids"].append(str(i))
    _save_played(d)


def _walk_games(o, out: list):
    """Every game object in an explore/charts reply, whatever the nesting."""
    if isinstance(o, dict):
        if o.get("rootPlaceId") and o.get("universeId") and o.get("name"):
            out.append({"name": o["name"], "placeId": str(o["rootPlaceId"]), "universeId": str(o["universeId"]),
                        "playing": o.get("playerCount") or 0, "likes": o.get("totalUpVotes") or 0,
                        "dislikes": o.get("totalDownVotes")})
        for v in o.values():
            _walk_games(v, out)
    elif isinstance(o, list):
        for v in o:
            _walk_games(v, out)


def _chart_games() -> list[dict]:
    """Games on Roblox's own charts (top rated, trending, popular…)."""
    import requests
    out, token = [], ""
    sid = f"jarvis{int(time.time())}"
    for _ in range(3):
        try:
            r = requests.get("https://apis.roblox.com/explore-api/v1/get-sorts", headers=_UA, timeout=8,
                             params={"sessionId": sid, "device": "computer", "country": "all",
                                     **({"sortsPageToken": token} if token else {})})
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            print(f"[Roblox] charts: {e}")
            break
        _walk_games(data, out)
        token = data.get("nextSortsPageToken") or ""
        if not token:
            break
    if len(out) < 20:                                   # charts unreachable: Roblox's search for broad kinds
        for q in ("top rated", "story", "horror", "tycoon", "simulator", "obby", "fighting", "survival"):
            try:
                out += search(q)
            except Exception:
                pass
    return out


def _fill_votes(games: list[dict]):
    """Dislike counts for games that came without them (Roblox's votes API, 50 at a time)."""
    import requests
    need = [g for g in games if g.get("dislikes") is None and g.get("universeId")]
    for i in range(0, len(need), 50):
        chunk = need[i:i + 50]
        try:
            r = requests.get("https://games.roblox.com/v1/games/votes", headers=_UA, timeout=8,
                             params={"universeIds": ",".join(g["universeId"] for g in chunk)})
            votes = {str(v["id"]): v for v in r.json().get("data") or []}
        except Exception:
            continue
        for g in chunk:
            v = votes.get(g["universeId"])
            if v:
                g["likes"], g["dislikes"] = v.get("upVotes") or 0, v.get("downVotes") or 0


def new_games(limit: int = 8) -> list[dict]:
    """Well-liked Roblox games they've never played, best first."""
    import math
    ids, names = played_ids()
    cache = _load_cache()
    known = {_clean(n) for n in cache.values()} | names
    seen, pool = set(), []
    for g in _chart_games():
        key = g.get("universeId") or g["placeId"]
        if key in seen:
            continue
        seen.add(key)
        if g["placeId"] in ids or g.get("universeId") in ids:
            continue
        c = _clean(g["name"])
        if not c or c in known or any(_score(c, k) >= 0.85 for k in known):
            continue
        pool.append(g)
    _fill_votes(pool)
    good = []
    for g in pool:
        up, down = g.get("likes") or 0, g.get("dislikes") or 0
        votes = up + down
        if votes < 5000 or up / max(1, votes) < 0.85 or (g.get("playing") or 0) < 300:
            continue                                     # low-rated, tiny or brand-new: likely low effort
        g["liked"] = up / votes
        g["score"] = g["liked"] * math.log10(10 + (g.get("playing") or 0)) * math.log10(10 + votes)
        good.append(g)
    good.sort(key=lambda g: -g["score"])
    return good[:limit]


def _launch_new() -> str:
    games = new_games()
    if not games:
        return ("I couldn't find a well-liked Roblox game you haven't played. Name a kind of game "
                "(horror, tycoon, story…) and I'll look for that.")
    top, rest = games[0], games[1:]
    err = _launch(top["placeId"])
    if err:
        return err
    _new_picks.append(top)
    by_name = {g["name"]: g for g in rest}

    def redo(name):
        if _new_picks:                                   # turned down = they've played it (or don't want it)
            last = _new_picks[-1]
            mark_played(last["name"], last["placeId"], last.get("universeId", ""))
        g = by_name[name]
        e = _launch(g["placeId"])
        if e:
            return e
        _new_picks.append(g)
        return f"Launching {_pretty(g['name'])} instead. {_why(g)}"
    try:
        import followups
        followups.pick("a new roblox game", top["name"], list(by_name), redo, domain="roblox", shortcut=False)
    except Exception as e:
        print(f"[Roblox] couldn't note the pick: {e}")
    ask = "" if _user_id() else (" [I could only check their recent games: ask once for their Roblox username "
                                 "so the whole history counts (roblox_game action=set_user game=<username>).]")
    return f"Launching {_pretty(top['name'])} on Roblox. {_why(top)}{ask}"


def _why(g: dict) -> str:
    return (f"{round(g.get('liked', 0) * 100)}% liked, {g.get('playing', 0):,} playing, "
            f"and it's not in your Roblox history.")


def _score(q: str, name: str) -> float:
    s = _score_words(q, name)
    # sequels: "grow a garden 2" must not land on "Grow a Garden" (and the other way round)
    if set(re.findall(r"\d+", q)) != set(re.findall(r"\d+", _clean(name))):
        s *= 0.6
    return s


def _score_words(q: str, name: str) -> float:
    n = _clean(name)
    if not n:
        return 0.0
    if n == q:
        return 1.0
    if n.startswith(q) or q in n.split(" - ")[0]:
        return 0.9
    if q in n:
        return 0.8
    return difflib.SequenceMatcher(None, q, n).ratio()


def _handler(proto: str) -> str:
    """The command Windows runs for a link like roblox://… ('' if nothing is registered)."""
    try:
        import winreg
        for root, sub in ((winreg.HKEY_CURRENT_USER, rf"Software\Classes\{proto}\shell\open\command"),
                          (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Classes\{proto}\shell\open\command"),
                          (winreg.HKEY_CLASSES_ROOT, rf"{proto}\shell\open\command")):
            try:
                with winreg.OpenKey(root, sub) as k:
                    v = winreg.QueryValueEx(k, "")[0]
                    if v:
                        return v
            except OSError:
                continue
    except Exception:
        pass
    return ""


def _player_exe() -> str:
    """Path to RobloxPlayerBeta.exe (newest install), wherever Roblox put it."""
    cmd = _handler("roblox-player") or _handler("roblox")
    m = re.search(r'"?([A-Za-z]:\\[^"]+?RobloxPlayerBeta\.exe)"?', cmd or "", re.I)
    if m and Path(m.group(1)).exists():
        return m.group(1)
    found = []
    for root in (Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox" / "Versions",
                 Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Roblox" / "Versions",
                 Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Roblox" / "Versions"):
        try:
            found += [p for p in root.glob("version-*/RobloxPlayerBeta.exe")]
        except Exception:
            pass
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return str(found[0]) if found else ""


def _roblox_running() -> bool:
    try:
        import psutil
        return any((p.info["name"] or "").lower().startswith("robloxplayerbeta") for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def _installer_running() -> bool:
    try:
        import psutil
        return any("robloxplayerinstaller" in (p.info["name"] or "").lower() or
                   "robloxplayerlauncher" in (p.info["name"] or "").lower() for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def _launch(pid: str) -> str:
    """Open the game in the Roblox app. Tries, in order: the roblox:// link, running Roblox's own player with
    that link, then Roblox's web launch link in your browser (which hands it to the app). '' = launched."""
    link = f"roblox://placeId={pid}"
    if not _handler("roblox") and not _player_exe() and not _installer_running():
        return ("Roblox itself isn't installed on this PC, so the game can't open yet. Offer to install Roblox "
                "(run_installer app='Roblox') — the game lives inside Roblox, never search for the game's own installer.")
    for _ in range(90):                                    # Roblox still installing/updating: wait for it
        if not _installer_running():
            break
        time.sleep(1)
    was_running = _roblox_running()
    tried = []
    if _handler("roblox"):
        try:
            os.startfile(link)
            tried.append("link")
        except Exception as e:
            print(f"[Roblox] roblox:// link failed: {e}")
    if not tried:
        exe = _player_exe()
        if exe:
            try:
                import subprocess
                subprocess.Popen([exe, link], close_fds=True)
                tried.append("player")
            except Exception as e:
                print(f"[Roblox] couldn't start {exe}: {e}")
    if tried and not was_running:
        for _ in range(16):                                # did Roblox actually start?
            time.sleep(0.5)
            if _roblox_running():
                print(f"[Roblox] ▶ launched place {pid} via {tried[0]}")
                return ""
        print("[Roblox] Roblox didn't start from the app link; using the web launch link")
    elif tried:
        print(f"[Roblox] ▶ launched place {pid} via {tried[0]}")
        return ""
    # last resort: Roblox's own web launch link — your browser (already signed in) hands it to the app
    try:
        __import__("browsers").open_url(f"https://www.roblox.com/games/start?placeId={pid}")
        print(f"[Roblox] ▶ launched place {pid} via the website")
        return ""
    except Exception as e:
        return f"Roblox didn't open ({e}). Is Roblox installed?"


def roblox_game(action: str = "launch", game: str = "", **_) -> str:
    action = (action or "launch").lower()
    cache = _load_cache()
    try:
        if action in ("recent", "list", "played"):
            names = []
            for when, pid in recent_places(12):
                n = _name_of(pid, cache)
                if n:
                    names.append(f"{n} ({time.strftime('%b %d', time.localtime(when))})")
            _save_cache(cache)
            return ("Roblox games you've played lately: " + "; ".join(names)) if names else \
                "I can't see any Roblox games you've played on this PC yet."

        if action in ("new", "new_game", "unplayed", "discover", "never_played"):
            return _launch_new()
        if action in ("set_user", "username", "my_account"):
            return set_user(game)
        if action in ("mark_played", "played_it", "already_played"):
            target = game or (_new_picks[-1]["name"] if _new_picks else "")
            if not target:
                return "Which game have you played?"
            last = next((g for g in reversed(_new_picks) if _score(_clean(target), _clean(g["name"])) >= 0.6), None)
            mark_played(target, *( (last["placeId"], last.get("universeId", "")) if last else ("", "")))
            return f"{_pretty(target)}'s off the list, then."

        q = _clean(game)
        if not q or re.fullmatch(r"(the )?(last|recent|same|previous)( one| game)?|what i (was )?play(ed|ing)( last)?|"
                                 r"(my )?last (roblox )?game", q):
            rec = recent_places(1)
            if not rec:
                return "I can't see a Roblox game you've played recently — which game?"
            pid = rec[0][1]
            name = _name_of(pid, cache) or "your last game"
            _save_cache(cache)
            err = _launch(pid)
            return err or f"Launching {_pretty(name)} on Roblox."

        # a name you've taught him ("Fruits" = Blox Fruits) beats any spelling match
        try:
            import brain
            taught = brain.alias_for(game)
        except Exception:
            taught = ""
        original = game
        # A game installed on this PC (Teardown) isn't a Roblox game, unless you've played one by that name on
        # Roblox. Open the PC one; "nah, not that" still searches Roblox (Dec 2).
        local = pc_app(game) if action == "launch" else ""
        if local and not any(_score(q, _name_of(pid, cache) or "") >= 0.9 for _, pid in recent_places(25)):
            print(f"[Roblox] '{game}' is installed on this PC ({local}): opening that, not Roblox")
            from actions import direct_control as dc
            r = dc.open_app(app_name=game)
            try:
                import followups
                def redo(_name, g=game):
                    return roblox_game(action="search_launch", game=g)
                followups.pick(original, game, ["Roblox: " + game], redo, domain="app", shortcut=False)
            except Exception as e:
                print(f"[Roblox] couldn't note the pick: {e}")
            return r
        if action == "search_launch":
            action = "launch"
        if taught:
            print(f"[Roblox] '{game}' is what you call {taught!r}")
            game, q = taught, _clean(taught)
        # games you've played before win if the name fits
        best = None
        for _, pid in recent_places(25):
            n = _name_of(pid, cache)
            s = _score(q, n)
            if s >= 0.8 and (not best or s > best[0]):
                best = (s, n, pid, None)
        _save_cache(cache)
        if not best:
            results = search(q) or search(game)
            if not results:
                return f"Roblox's search found nothing for '{game}'."
            ranked = sorted(results[:12], key=lambda r: (-round(_score(q, r["name"]), 1), -r["playing"]))
            top = ranked[0]
            if _score(q, top["name"]) < 0.5:
                top = results[0]                          # Roblox's own top hit beats a weak name match
            best = (_score(q, top["name"]), top["name"], top["placeId"], top["playing"])
            if action != "search":                       # a search pick: "nah, not that" tries the next one
                others = {r["name"]: r["placeId"] for r in ranked if r is not top}
                def redo(name, others=others):
                    err = _launch(others[name])
                    if err:
                        return err
                    cache[others[name]] = name
                    _save_cache(cache)
                    return f"Launching {_pretty(name)} instead."
                try:
                    import followups
                    followups.pick(original, top["name"], list(others)[:5], redo,
                                   domain="roblox", taught=bool(taught))
                except Exception as e:
                    print(f"[Roblox] couldn't note the pick: {e}")
        if action == "search":
            return f"Best match: {_pretty(best[1])}" + (f" ({best[3]:,} playing)" if best[3] else "")
        err = _launch(best[2])
        if err:
            return err
        cache[best[2]] = best[1]
        _save_cache(cache)
        return f"Launching {_pretty(best[1])} on Roblox" + (f" ({best[3]:,} playing now)." if best[3] else ".")
    except Exception as e:
        return f"Couldn't reach Roblox to find '{game}': {e}"


TOOLS = {"roblox_game": roblox_game}
DECLARATIONS = [{
    "name": "roblox_game",
    "description": ("Launch a specific Roblox game straight into the Roblox app ('launch Grow a Garden', 'play "
                    "Blox Fruits on Roblox', 'get me on Adopt Me'). action 'launch' (default) needs game = its "
                    "name (fix mishearings first, e.g. 'blocks fruit' -> 'Blox Fruits'); game='last' relaunches "
                    "the game they played most recently. action 'recent' lists Roblox games they've played; "
                    "'search' just finds it. Use this instead of open_app / run_installer when a Roblox game is "
                    "named. A game installed on this PC (Steam etc.) is not a Roblox game: open it with open_app. "
                    "action 'new' = they want a game they've NEVER played ('pick me a new game', 'something I "
                    "haven't played'): it checks their whole Roblox history and launches a well-liked one — never "
                    "pick a 'new' game yourself from memory or popularity, the most popular games are the ones "
                    "they've played. action 'mark_played' (game = its name) when they say they've played one. "
                    "action 'set_user' (game = their Roblox username) when they tell you their Roblox name."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "launch | new | mark_played | set_user | recent | search"},
        "game": {"type": "string", "description": "the Roblox game's name, or 'last'"}},
        "required": []},
}]
