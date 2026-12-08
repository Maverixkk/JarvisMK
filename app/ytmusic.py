"""YOUTUBE MUSIC — the whole thing, in the browser or the desktop apps (Nov 7, asked: "make him have yt music in the
browser and app fully integrated").

WHERE IT PLAYS (picked by itself, or "use Pear" / "use the browser"):
  • Pear Desktop (the open-source YouTube Music app)      — through its "API Server" plugin (port 26538).
  • YouTube Music Desktop App (ytmdesktop)               — through its "Companion server" (port 9863).
  • The browser — its own small YouTube Music window in the browser they use (see browsers.py).
  The first time Jarvis talks to an app, the app asks "Allow Jarvis?" once. Click Allow.

WHAT IT DOES: play a song (then similar songs), an artist, an album, a playlist, their liked songs or library;
pause / resume / next / previous / seek; like / dislike / unlike; shuffle; repeat off / all / one; volume;
"play X next" / "add X to the queue"; what's playing.

THEIR ACCOUNT (optional, a one-time sign-in in Connect accounts): their playlists by name, add a song to one,
make a new one, their library. The sign-in is stored only on this PC (config/ytmusic_auth.json).

Search never needs a sign-in. Music goes here by itself when Spotify isn't connected (or "music_app": "youtube").
"""
import ctypes
import difflib
import json
import os
import re
import socket
import threading
import time
import urllib.parse
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
AUTH = BASE / "config" / "ytmusic_auth.json"
HOME = "https://music.youtube.com/"
LIKED = "LM"
APP_ID = "jarvis"
_lock = threading.Lock()
_BROWSER_TABS = re.compile(r" [-–—] (Google Chrome|Microsoft​? Edge|Microsoft Edge|Opera|Opera GX|Brave|Vivaldi|"
                           r"Mozilla Firefox)\s*$", re.I)


# ── settings ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(**kv):
    with _lock:
        d = _cfg()
        for k, v in kv.items():
            if v is None:
                d.pop(k, None)
            else:
                d[k] = v
        try:
            CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
        except Exception as e:
            print(f"[YouTube Music] couldn't save settings: {e}")


def use_it() -> bool:
    """True when music should go to YouTube Music: Spotify isn't set up, or they chose YouTube Music."""
    c = _cfg()
    if (c.get("music_app") or "").lower() in ("youtube", "youtube_music", "ytmusic", "youtube music"):
        return True
    return not (c.get("spotify_client_id") and c.get("spotify_client_secret"))


def _say(text: str):
    """Out loud while a tool is still waiting (an app's "Allow Jarvis?" box)."""
    try:
        import voice_io
        threading.Thread(target=voice_io.speak, args=(text,), daemon=True).start()
    except Exception:
        pass
    print(f"[YouTube Music] {text}")


# ── search and their account (ytmusicapi) ───────────────────────────────────────────────────────────────────────
_api_cache: dict = {}
ERRORS: list = []                                    # the last few things that went wrong (for "check YouTube Music")


def _err(where: str, e) -> None:
    msg = f"{time.strftime('%H:%M:%S')} {where}: {type(e).__name__}: {str(e)[:200]}"
    print(f"[YouTube Music] ⚠️ {msg}")
    ERRORS.append(msg)
    del ERRORS[:-12]


def signed_in() -> bool:
    return AUTH.exists()


def _ensure_lib():
    """ytmusicapi is new (Nov 7): installed by itself the first time it's needed (about 10 s, once)."""
    try:
        import ytmusicapi  # noqa: F401
        return
    except ImportError:
        pass
    import subprocess
    import sys
    py = Path(sys.executable).with_name("python.exe")
    py = str(py) if py.exists() else sys.executable
    print("[YouTube Music] installing ytmusicapi (one time)...")
    r = subprocess.run([py, "-m", "pip", "install", "-q", "ytmusicapi"], capture_output=True, text=True, timeout=300,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    print(f"[YouTube Music] ytmusicapi install exit {r.returncode}: {(r.stderr or '')[-200:]}")
    if r.returncode != 0:
        _err("installing ytmusicapi", RuntimeError((r.stderr or r.stdout or "")[-300:]))
    import importlib
    importlib.invalidate_caches()


def prepare():
    """At startup, in the background: make sure the search libraries are really installed (one at a time, so one
    failing package can't stop the others)."""
    def go():
        _ensure_lib()
        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            import subprocess
            import sys
            py = Path(sys.executable).with_name("python.exe")
            subprocess.run([str(py) if py.exists() else sys.executable, "-m", "pip", "install", "-q", "yt-dlp"],
                           capture_output=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    threading.Thread(target=go, daemon=True, name="ytm-prepare").start()


def _api(signed: bool = False):
    _ensure_lib()
    from ytmusicapi import YTMusic
    key = "signed" if signed else "anon"
    if key not in _api_cache:
        _api_cache[key] = YTMusic(str(AUTH)) if signed else YTMusic()
    return _api_cache[key]


def _artists(item: dict) -> str:
    a = item.get("artists") or []
    if isinstance(a, list):
        return ", ".join(x.get("name", "") for x in a[:2] if isinstance(x, dict) and x.get("name"))
    return str(item.get("artist") or "")


def _web_find(query: str):
    """Last way to search, needing nothing installed (Nov 8: a friend's PC had neither search library, so liked songs
    played and everything else 'didn't exist'): YouTube's own results page, closest title wins."""
    import requests
    try:
        r = requests.get("https://www.youtube.com/results", params={"search_query": query},
                         headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                                "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
                                  "Accept-Language": "en-US,en;q=0.9"}, timeout=10)
        found = re.findall(r'"videoRenderer":\{"videoId":"([\w-]{11})".{0,1500}?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"',
                           r.text)
    except Exception as e:
        _err("plain web search", e)
        return None
    pool = []
    for vid, title in found[:8]:
        try:
            title = json.loads(f'"{title}"')
        except Exception:
            pass
        if vid not in [p["videoId"] for p in pool]:
            pool.append({"videoId": vid, "title": title})
    if not pool:
        return None
    best = max(enumerate(pool), key=lambda ip: (_match(query, ip[1]), -ip[0]))[1]
    return {"kind": "song", "videoId": best["videoId"], "title": best["title"], "artist": ""}


def _ytdlp_find(query: str):
    try:
        import yt_dlp
    except Exception:
        return None
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": True, "playlistend": 5,
            "socket_timeout": 10}
    for url in (f"ytsearch5:{query} official audio", f"ytsearch5:{query}"):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False) or {}
        except Exception:
            continue
        for e in info.get("entries") or []:
            vid = (e or {}).get("id") or ""
            if re.fullmatch(r"[\w-]{11}", vid):
                artist = re.sub(r"\s*-\s*Topic$|VEVO$", "", e.get("channel") or e.get("uploader") or "").strip()
                return {"kind": "song", "videoId": vid, "title": (e.get("title") or query).strip(), "artist": artist}
    return None


def _plainname(text: str) -> str:
    """'CODE: Echidna 🦔' -> 'code echidna' (no punctuation, emoji or extra spaces)."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower())).strip()


def _name_score(asked: str, name: str) -> float:
    """How well a playlist / tile name fits what they said (0-1). Punctuation, emoji, spacing and a misheard
    letter or two don't matter (Nov 7: a friend's 'code echidna' playlist was missed)."""
    a, b = _plainname(asked), _plainname(name)
    if not a or not b:
        return 0.0
    if a == b or a.replace(" ", "") == b.replace(" ", ""):
        return 1.0
    sc = max(difflib.SequenceMatcher(None, a, b).ratio(),
             difflib.SequenceMatcher(None, a.replace(" ", ""), b.replace(" ", "")).ratio())
    if a in b or b in a:
        sc = max(sc, 0.85)
    wa, wb = a.split(), b.split()
    hits = sum(1 for w in wa if any(w == x or (len(w) > 3 and difflib.SequenceMatcher(None, w, x).ratio() >= 0.8)
                                    for x in wb))
    if wa and hits == len(wa):
        sc = max(sc, 0.9 if len(wa) >= len(wb) else 0.8)
    return sc


def _best(name: str, options: list, key=lambda x: x) -> tuple:
    """(score, item) of the closest name."""
    best = (0.0, None)
    for o in options:
        s = _name_score(name, key(o) or "")
        if s > best[0]:
            best = (s, o)
    return best


_FILL = {"the", "a", "an", "by", "song", "songs", "music", "track", "official", "audio", "video", "ft", "feat", "on",
         "youtube", "play", "some", "me", "of", "and"}


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9']+", (text or "").lower().replace("-", "")) if w not in _FILL}


def _match(query: str, r: dict) -> float:
    """How much of what they asked is in this result's title / artist / album (0-1, small bonus for the title)."""
    want = _words(query)
    if not want:
        return 0.0
    title = _words(r.get("title", ""))
    have = title | _words(_artists(r)) | _words((r.get("album") or {}).get("name", "") if isinstance(r.get("album"), dict) else "")
    return len(want & have) / len(want) + 0.1 * len(want & title) / len(want)


_MINE = {"at": 0.0, "list": []}


def my_playlists(fresh: bool = False) -> list:
    """[{title, playlistId}] of their YouTube Music playlists (needs the sign-in). Kept for 5 minutes (Nov 14 report:
    one playlist request read the whole list two or three times over — part of why it took 19-33 seconds)."""
    if not signed_in():
        return []
    if not fresh and time.time() - _MINE["at"] < 300 and _MINE["list"]:
        return _MINE["list"]
    try:
        out = [{"title": p.get("title", ""), "playlistId": p.get("playlistId", "")}
               for p in _api(True).get_library_playlists(limit=200) or [] if p.get("playlistId")]
        _MINE.update(at=time.time(), list=out)
        return out
    except Exception as e:
        _err("reading your playlists", e)
        return _MINE["list"]


_HIST = {"at": 0.0, "list": []}
_PL_URL = re.compile(r"^https?://(?:music|www|m)\.youtube\.com/(?:playlist\?(?:.*&)?list=|browse/VL)([A-Za-z0-9_-]{10,})")
_ANY_LIST = re.compile(r"^https?://(?:music|www|m)\.youtube\.com/watch\?.*[?&]list=([A-Za-z0-9_-]{10,})")


def history_playlists() -> list:
    """[{title, playlistId}] of playlists they've opened in any browser on this PC, newest first — no sign-in needed
    (Nov 8, a friend: liked songs played but "he can't play playlists"; reading the tiles off his Playlists page
    found nothing). A playlist page's title is its name ("Code Echidna - YouTube Music"); one only ever played
    from a tile (a watch page, titled with the song) gets its name looked up once, if it's public or unlisted."""
    if time.time() - _HIST["at"] < 60:
        return _HIST["list"]
    try:
        import taste
        rows = taste.read_history(0)
    except Exception as e:
        _err("reading your browser history for playlists", e)
        return _HIST["list"]
    names, last, unnamed = {}, {}, {}
    for url, title, t in rows:
        m = _PL_URL.match(url or "")
        pid = m.group(1) if m else None
        if pid:
            name = re.sub(r"\s*[-–—]\s*YouTube(?: Music)?\s*$", "", title or "").strip()
            if name and name.lower() not in ("youtube music", "youtube"):
                names[pid] = name
        else:
            m = _ANY_LIST.match(url or "")
            pid = m.group(1) if m else None
            if pid:
                unnamed[pid] = max(unnamed.get(pid, 0), t)
        if pid:
            last[pid] = max(last.get(pid, 0), t)
    keep = lambda pid: pid not in ("LM", "WL", "LL") and not pid.startswith(("RD", "OLAK5uy_", "UU", "FL"))
    known = dict(_cfg().get("ytmusic_pl_names") or {})
    looked = 0
    for pid in sorted(unnamed, key=lambda k: -unnamed[k]):
        if pid in names or not keep(pid):
            continue
        if pid not in known and looked < 12:                 # private ones can't be named this way (then: their page)
            looked += 1
            try:
                known[pid] = (_api().get_playlist(pid, limit=1) or {}).get("title") or ""
            except Exception:
                known[pid] = ""
        if known.get(pid):
            names[pid] = known[pid]
    if looked:
        _save(ytmusic_pl_names=known)
    out = [{"title": n, "playlistId": pid} for pid, n in sorted(names.items(), key=lambda kv: -last.get(kv[0], 0))
           if keep(pid)]
    _HIST.update(at=time.time(), list=out)
    return out


def find(query: str, kind: str = "song") -> dict | None:
    """The best match: {kind, title, artist, videoId?, playlistId?} — song, artist, album or playlist."""
    q = (query or "").strip()
    kind = (kind or "song").lower().rstrip("s")
    kind = {"track": "song", "music": "song", "band": "artist", "record": "album", "mix": "playlist"}.get(kind, kind)
    try:
        api = _api()
        if kind == "playlist":
            mine = my_playlists()
            sc, hit = _best(q, mine, key=lambda p: p["title"])
            if hit and sc >= 0.6:
                return {"kind": "playlist", "title": hit["title"], "playlistId": hit["playlistId"], "mine": True}
            for flt in ("playlists", "community_playlists"):
                for r in api.search(q, filter=flt, limit=5) or []:
                    bid = r.get("browseId") or r.get("playlistId") or ""
                    pid = bid[2:] if bid.startswith("VL") else bid
                    if pid:
                        return {"kind": "playlist", "title": r.get("title", q), "playlistId": pid,
                                "artist": r.get("author") or ""}
        if kind == "artist":
            for r in api.search(q, filter="artists", limit=3) or []:
                if r.get("browseId"):
                    a = api.get_artist(r["browseId"])
                    pid = a.get("radioId") or a.get("shuffleId")
                    if pid:
                        return {"kind": "artist", "title": a.get("name") or r.get("artist") or q, "playlistId": pid}
            kind = "song"                                   # (no artist page: their top song + radio)
            q = f"{q} songs"
        if kind == "album":
            for r in api.search(q, filter="albums", limit=3) or []:
                if r.get("browseId"):
                    al = api.get_album(r["browseId"])
                    pid = al.get("audioPlaylistId")
                    if pid:
                        return {"kind": "album", "title": al.get("title", q), "artist": _artists(al), "playlistId": pid}
        found = {}

        def search(flt, n):                              # (both at once: Nov 14 report, plays took 9-16 s)
            try:
                found[flt] = [r for r in api.search(q, filter=flt, limit=n) or [] if r.get("videoId")]
            except Exception:
                found[flt] = []
        ts = [threading.Thread(target=search, args=a, daemon=True) for a in (("songs", 6), ("videos", 4))]
        for t in ts:
            t.start()
        for t in ts:
            t.join(12)
        pool = list(found.get("songs") or []) + list(found.get("videos") or [])
        if pool:                         # Nov 7: "X-Tale live" got a different live track — the closest match wins
            best = max(enumerate(pool), key=lambda ir: (_match(q, ir[1]), -ir[0]))[1]
            return {"kind": "song", "title": best.get("title", q), "artist": _artists(best), "videoId": best["videoId"],
                    "score": _match(q, best)}
    except Exception as e:
        _err(f"searching '{q[:40]}'", e)
    hit = _ytdlp_find(q) or _web_find(q)
    if hit:
        hit["rough"] = True                          # a plain YouTube search: say so (Nov 7: "plays random stuff")
    return hit


def _tracks(playlist_id: str, limit: int = 40) -> list:
    """Video ids in a playlist / radio / album (for Pear, which takes songs one at a time)."""
    try:
        if playlist_id == LIKED:
            if not signed_in():
                return []
            items = _api(True).get_liked_songs(limit=limit).get("tracks") or []
        elif playlist_id.startswith(("RD", "OLAK")) or not signed_in():
            try:
                items = _api().get_playlist(playlist_id, limit=limit).get("tracks") or []
            except Exception:
                items = _api().get_watch_playlist(playlistId=playlist_id, limit=limit).get("tracks") or []
        else:
            items = _api(True).get_playlist(playlist_id, limit=limit).get("tracks") or []
        return [t["videoId"] for t in items if t.get("videoId")][:limit]
    except Exception as e:
        print(f"[YouTube Music] couldn't list that playlist: {e}")
        return []


def _radio(video_id: str, limit: int = 25) -> list:
    try:
        tr = _api().get_watch_playlist(videoId=video_id, limit=limit, radio=True).get("tracks") or []
        ids = [t["videoId"] for t in tr if t.get("videoId")]
        return [video_id] + [v for v in ids if v != video_id][:limit]
    except Exception:
        return [video_id]


# ── the window list (browser + app windows) ───────────────────────────────────────────────────────────────────────
def _windows():
    out = []
    try:
        user32 = ctypes.windll.user32
    except Exception:
        return out
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                out.append((hwnd, buf.value))
        return True
    user32.EnumWindows(proto(cb), 0)
    return out


_BROWSER_EXES = {"chrome.exe", "msedge.exe", "opera.exe", "brave.exe", "vivaldi.exe", "firefox.exe"}


def _proc_name(hwnd) -> str:
    """The program a window belongs to ('chrome.exe'), lower case."""
    try:
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        import psutil
        return psutil.Process(pid.value).name().lower()
    except Exception:
        return ""


def _running(*names) -> bool:
    try:
        import psutil
        want = {n.lower() for n in names}
        return any((p.info.get("name") or "").lower() in want for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


class NotPaired(Exception):
    pass


# ── players ───────────────────────────────────────────────────────────────────────────────────────────────────────
class Pear:
    """Pear Desktop (formerly th-ch/youtube-music): Plugins → API Server."""
    name = "Pear Desktop"
    key = "pear"
    port = 26538
    exes = ("Pear Desktop.exe", "YouTube Music.exe")
    turn_on = "In Pear Desktop: Plugins → API Server → turn it on, then ask me again."

    def up(self) -> bool:
        return _port_open(self.port)

    def app_running(self) -> bool:
        return _running(*self.exes)

    def pair(self) -> str:
        import requests
        _say("Pear Desktop is asking to allow Jarvis. Click Allow.")
        try:
            r = requests.post(f"http://127.0.0.1:{self.port}/auth/{APP_ID}", timeout=90)
        except Exception as e:
            raise NotPaired(f"Couldn't reach Pear Desktop ({e}).")
        if r.status_code == 403:
            raise NotPaired("Pear Desktop said no. Ask me again and click Allow.")
        tok = (r.json() or {}).get("accessToken") if r.ok else None
        if not tok:
            raise NotPaired(f"Pear Desktop didn't give me access ({r.status_code}).")
        _save(pear_token=tok)
        return tok

    def _req(self, method: str, path: str, body=None, retry: bool = True):
        import requests
        tok = _cfg().get("pear_token") or ""
        h = {"Authorization": f"Bearer {tok}"} if tok else {}
        r = requests.request(method, f"http://127.0.0.1:{self.port}/api/v1/{path}", json=body, headers=h, timeout=8)
        if r.status_code in (401, 403) and retry:
            self.pair()
            return self._req(method, path, body, retry=False)
        r.raise_for_status()
        try:
            return r.json() if r.content else None
        except ValueError:
            return None

    def state(self) -> dict:
        s = self._req("GET", "song") or {}
        return {"title": s.get("title", ""), "artist": s.get("artist", ""), "videoId": s.get("videoId", ""),
                "paused": s.get("isPaused")}

    def _play_ids(self, ids: list):
        if not ids:
            raise RuntimeError("nothing to play")
        self._req("DELETE", "queue")
        for v in ids:
            self._req("POST", "queue", {"videoId": v, "insertPosition": "INSERT_AT_END"})
        time.sleep(0.4)
        self._req("PATCH", "queue", {"index": 0})
        self._req("POST", "play")

    def play_video(self, vid: str):
        self._play_ids(_radio(vid))

    def play_playlist(self, pid: str):
        ids = _tracks(pid)
        if not ids:
            raise RuntimeError("Sign in to YouTube Music in Connect accounts so I can read that playlist."
                               if pid == LIKED else "That playlist came back empty.")
        self._play_ids(ids)

    def queue(self, vid: str, nxt: bool = True):
        self._req("POST", "queue", {"videoId": vid,
                                    "insertPosition": "INSERT_AFTER_CURRENT_VIDEO" if nxt else "INSERT_AT_END"})

    def control(self, what: str, value=None) -> str | None:
        simple = {"pause": "pause", "resume": "play", "play_pause": "toggle-play", "next": "next",
                  "previous": "previous", "shuffle": "shuffle"}
        if what in simple:
            self._req("POST", simple[what])
            return None
        if what in ("like", "dislike", "unlike"):
            cur = ((self._req("GET", "like-state") or {}).get("state") or "").upper()
            if what == "unlike":
                if cur == "LIKE":
                    self._req("POST", "like")              # (pressing like again takes it off)
                elif cur == "DISLIKE":
                    self._req("POST", "dislike")
                return None
            if cur != what.upper():
                self._req("POST", what)
            return None
        if what == "repeat":
            order = ["NONE", "ALL", "ONE"]
            cur = ((self._req("GET", "repeat-mode") or {}).get("mode") or "NONE").upper()
            n = (order.index(value) - order.index(cur if cur in order else "NONE")) % 3
            if n:
                self._req("POST", "switch-repeat", {"iteration": n})
            return None
        if what == "volume":
            self._req("POST", "volume", {"volume": int(value)})
            return None
        if what == "get_volume":
            return str((self._req("GET", "volume") or {}).get("state", ""))
        if what == "seek":
            self._req("POST", "seek-to", {"seconds": float(value)})
            return None
        raise RuntimeError("unsupported")


class Ytmd:
    """YouTube Music Desktop App: Settings → Integrations → Companion server (+ 'Enable companion authorization')."""
    name = "YouTube Music Desktop App"
    key = "ytmd"
    port = 9863
    exes = ("YouTube Music Desktop App.exe",)
    turn_on = ("In YouTube Music Desktop App: Settings → Integrations → turn on 'Companion server' and "
               "'Enable companion authorization', then ask me again.")

    def up(self) -> bool:
        return _port_open(self.port)

    def app_running(self) -> bool:
        return _running(*self.exes)

    def _url(self, p):
        return f"http://127.0.0.1:{self.port}/api/v1/{p}"

    def pair(self) -> str:
        import requests
        body = {"appId": APP_ID, "appName": "Jarvis", "appVersion": "1.0.0"}
        try:
            r = requests.post(self._url("auth/requestcode"), json=body, timeout=10)
        except Exception as e:
            raise NotPaired(f"Couldn't reach YouTube Music Desktop App ({e}).")
        if not r.ok:
            raise NotPaired(self.turn_on if "DISABLED" in r.text.upper() else
                            f"YouTube Music Desktop App wouldn't pair ({r.status_code}).")
        code = (r.json() or {}).get("code")
        _say("YouTube Music Desktop App is asking to allow Jarvis. Click Allow.")
        r = requests.post(self._url("auth/request"), json={"appId": APP_ID, "code": code}, timeout=90)
        tok = (r.json() or {}).get("token") if r.ok else None
        if not tok:
            raise NotPaired("YouTube Music Desktop App didn't allow it. Ask me again and click Allow.")
        _save(ytmd_token=tok)
        return tok

    def _req(self, method: str, path: str, body=None, retry: bool = True):
        import requests
        tok = _cfg().get("ytmd_token") or ""
        if not tok and retry:
            tok = self.pair()
        r = requests.request(method, self._url(path), json=body, headers={"Authorization": tok}, timeout=8)
        if r.status_code in (401, 403) and retry:
            _save(ytmd_token=None)
            self.pair()
            return self._req(method, path, body, retry=False)
        r.raise_for_status()
        try:
            return r.json() if r.content else None
        except ValueError:
            return None

    def _cmd(self, command: str, data=None):
        body = {"command": command}
        if data is not None:
            body["data"] = data
        return self._req("POST", "command", body)

    def _state(self) -> dict:
        return self._req("GET", "state") or {}

    def state(self) -> dict:
        s = self._state()
        v = s.get("video") or {}
        return {"title": v.get("title", ""), "artist": v.get("author", ""), "videoId": v.get("id", ""),
                "paused": (s.get("player") or {}).get("trackState") == 0}

    def play_video(self, vid: str):
        self._cmd("changeVideo", {"videoId": vid, "playlistId": f"RDAMVM{vid}"})

    def play_playlist(self, pid: str):
        self._cmd("changeVideo", {"playlistId": pid})

    def queue(self, vid: str, nxt: bool = True):
        q = (self._state().get("player") or {}).get("queue") or {}
        idx = (q.get("selectedItemIndex") or 0) + 1 if nxt else len(q.get("items") or [])
        self._cmd("queueAdd", {"videoId": vid, "index": max(0, idx)})

    def control(self, what: str, value=None) -> str | None:
        simple = {"pause": "pause", "resume": "play", "play_pause": "playPause", "next": "next",
                  "previous": "previous", "shuffle": "shuffle"}
        if what in simple:
            self._cmd(simple[what])
            return None
        if what in ("like", "dislike", "unlike"):
            cur = ((self._state().get("video") or {}).get("likeStatus"))   # 0 dislike, 1 none, 2 like
            if what == "like" and cur != 2:
                self._cmd("toggleLike")
            elif what == "dislike" and cur != 0:
                self._cmd("toggleDislike")
            elif what == "unlike":
                if cur == 2:
                    self._cmd("toggleLike")
                elif cur == 0:
                    self._cmd("toggleDislike")
            return None
        if what == "repeat":
            self._cmd("repeatMode", {"NONE": 0, "ALL": 1, "ONE": 2}[value])
            return None
        if what == "volume":
            self._cmd("setVolume", max(0, min(100, int(value))))
            return None
        if what == "get_volume":
            return str((self._state().get("player") or {}).get("volume", ""))
        if what == "seek":
            self._cmd("seekTo", max(0, float(value)))
            return None
        raise RuntimeError("unsupported")


def _ext():
    """The Jarvis browser extension, if it's connected (it plays and reads YouTube Music from inside the page)."""
    try:
        import browser_bridge
        return browser_bridge if browser_bridge.connected() else None
    except Exception:
        return None


class Browser:
    """music.youtube.com in their browser (its own small window). Buttons are pressed through Windows' accessibility
    (no mouse); play / pause / next / previous are the media keys."""
    name = "browser"
    key = "browser"

    def windows(self):
        return [(h, t) for h, t in _windows() if re.search(r"YouTube Music(?:\s+[-–—]\s+[^-–—]+)?\s*$", t)
                and _proc_name(h) in _BROWSER_EXES]

    def app_windows(self):
        """Our small app windows: a browser's window, titled '… YouTube Music' with no browser name after it.
        Normal browser windows, and the desktop apps' own windows, are never closed."""
        return [(h, t) for h, t in _windows() if re.search(r"YouTube Music\s*$", t) and not _BROWSER_TABS.search(t)
                and _proc_name(h) in _BROWSER_EXES]

    def up(self) -> bool:
        return bool(self.windows())

    def app_running(self) -> bool:
        return self.up()

    def _open(self, url: str):
        for h, _t in self.app_windows():                  # one music window at a time
            try:
                ctypes.windll.user32.PostMessageW(h, 0x0010, 0, 0)   # WM_CLOSE
            except Exception:
                pass
        try:
            import browsers
            browsers.open_url(url, app=True)
        except Exception as e:
            print(f"[YouTube Music] {e}")
            import webbrowser
            webbrowser.open(url)

    def state(self) -> dict:
        x = _ext()
        if x:
            try:
                r = x.ask("ytm_control", {"what": "now"}) or {}
                if r.get("title"):
                    return {"title": r["title"], "artist": r.get("artist", ""), "videoId": "", "paused": r.get("paused")}
            except Exception:
                pass
        for _h, t in self.windows():
            m = re.match(r"(.+?)\s+[-–—]\s+YouTube Music", t)
            if m and m.group(1).strip().lower() not in ("youtube music", "home", "explore", "library"):
                title, _, artist = m.group(1).strip().partition(" • ")
                return {"title": title.strip(), "artist": artist.strip(), "videoId": "", "paused": None}
        return {"title": "", "artist": "", "videoId": "", "paused": None}

    def _ext_play(self, url: str) -> bool:
        x = _ext()
        if not x:
            return False
        try:
            x.ask("ytm_play", {"url": url}, timeout=30)
            return True
        except Exception as e:
            print(f"[YouTube Music] the browser extension couldn't play it ({e}), opening it instead")
            return False

    def play_video(self, vid: str):
        if self._ext_play(f"{HOME}watch?v={vid}&list=RDAMVM{vid}"):
            return
        self._open(f"{HOME}watch?v={vid}&list=RDAMVM{vid}")
        self._make_it_play()

    def play_playlist(self, pid: str):
        if self._ext_play(f"{HOME}watch?list={pid}"):
            return
        self._open(f"{HOME}watch?list={pid}")
        self._make_it_play()

    def _make_it_play(self):
        """Nov 7 (a friend, in Edge): 'it's just opening stuff, not even playing' — the browser blocked autoplay.
        In the background: once the page is up, if its player shows 'Play' (not 'Pause'), press it."""
        def go():
            try:
                from actions import app_control as ac
            except Exception:
                return
            for _ in range(16):
                time.sleep(0.75)
                for h, _t in self.windows():
                    try:
                        items = ac._controls_full(h, ac.PRESSABLE)
                    except Exception:
                        continue
                    names = {(n or "").strip().lower(): (en, el) for n, _ct, en, el in items}
                    if any(re.fullmatch(r"pause(?: \(k\))?", n) for n in names):
                        return                               # it's playing
                    for n, (en, el) in names.items():
                        if en and re.fullmatch(r"play(?: \(k\))?", n):
                            ac._activate(el, ac._uia()[1])
                            print("[YouTube Music] the browser didn't start it, so I pressed Play")
                            return
        threading.Thread(target=go, daemon=True, name="ytm-autoplay").start()

    _NAV = {"home", "explore", "library", "upgrade", "search", "settings", "back", "forward", "menu", "close",
            "minimize", "maximize", "restore", "new playlist", "playlists", "songs", "albums", "artists",
            "subscriptions", "podcasts", "recent activity", "liked music", "your likes", "episodes for later"}

    def play_my_playlist(self, name: str) -> str:
        """Their own playlist, without the account sign-in (Nov 7, a friend: 'play my playlist X' put on a
        stranger's playlist): open their Playlists page in the signed-in browser, find the tile by name, open it,
        press Play. Returns the playlist's name, or '' if it isn't there."""
        try:
            from actions import app_control as ac
        except Exception:
            return ""
        self._open(f"{HOME}library/playlists")
        hit = None
        for _ in range(14):                                  # the page and its accessibility tree take a moment
            time.sleep(0.7)
            for h, _t in self.windows():
                try:
                    items = ac._controls_full(h, ac.PRESSABLE)
                except Exception:
                    continue
                cands = [it for it in items if it[2] and (it[0] or "").strip()
                         and (it[0] or "").strip().lower() not in self._NAV and len(it[0]) <= 120]
                sc, best = _best(name, cands, key=lambda it: re.split(r"\s+[•·]\s+|\n", it[0].strip())[0])
                if best and sc >= 0.72:
                    hit = (h, best)
                    break
            if hit:
                break
        if not hit:
            return ""
        h, (title, _ct, _en, el) = hit
        ac._activate(el, ac._uia()[1])
        for _ in range(12):                                  # its page: press Play (or Shuffle)
            time.sleep(0.6)
            try:
                items = ac._controls_full(h, ac.PRESSABLE)
            except Exception:
                continue
            for want in ("play", "play all", "shuffle"):
                for n, _ct, en, el2 in items:
                    if en and (n or "").strip().lower() == want:
                        ac._activate(el2, ac._uia()[1])
                        return title.strip()
        return title.strip()                                 # (opened it; Play wasn't reachable)

    def queue(self, vid: str, nxt: bool = True):
        raise RuntimeError("In the browser I can't add to the queue. Use Pear Desktop or YouTube Music Desktop "
                           "App for that.")

    def _press(self, *names) -> bool:
        try:
            from actions import app_control as ac
        except Exception:
            return False
        for h, _t in self.windows():
            try:
                items = ac._controls_full(h, ac.PRESSABLE)
            except Exception:
                continue
            for want in names:
                for n, ct, enabled, el in items:
                    if enabled and (n or "").strip().lower() == want.lower():
                        if ac._activate(el, ac._uia()[1]):
                            return True
        return False

    def control(self, what: str, value=None) -> str | None:
        from actions import direct_control as dc
        x = _ext()
        if x and what in ("pause", "resume", "play_pause", "next", "previous", "like", "dislike"):
            try:                                            # exact: pause means pause (a media key only toggles)
                x.ask("ytm_control", {"what": {"resume": "play", "play_pause": "toggle"}.get(what, what)})
                return None
            except Exception as e:
                print(f"[YouTube Music] extension: {e}")
        if what in ("pause", "resume", "play_pause", "next", "previous"):
            dc.media({"pause": "play_pause", "resume": "play_pause"}.get(what, what))
            return None
        if what in ("like", "dislike"):
            if self._press(what.title()):
                return None
            raise RuntimeError("press-failed")
        if what == "shuffle":
            if self._press("Shuffle"):
                return None
            raise RuntimeError("press-failed")
        if what == "repeat":
            for _ in range(3):                             # its button cycles off → all → one
                st = self._repeat_label()
                if st == value:
                    return None
                if not self._press("Repeat off", "Repeat all", "Repeat one"):
                    break
                time.sleep(0.3)
            raise RuntimeError("press-failed")
        if what in ("volume", "get_volume"):
            import browsers
            import quick_tools
            b = (browsers.LAST[0] or browsers.preferred() or "").lower().replace(" ", "")
            app = {"operagx": "opera", "edge": "msedge"}.get(b, b) or "chrome"
            if what == "get_volume":
                return None
            quick_tools.app_volume(app=app, action="set", level=int(value))
            return None
        raise RuntimeError("unsupported")

    def _repeat_label(self) -> str:
        try:
            from actions import app_control as ac
            for h, _t in self.windows():
                for n, *_ in ac._controls_full(h, ac.PRESSABLE):
                    m = re.fullmatch(r"repeat (off|all|one)", (n or "").strip().lower())
                    if m:
                        return {"off": "NONE", "all": "ALL", "one": "ONE"}[m.group(1)]
        except Exception:
            pass
        return ""


PLAYERS = {"pear": Pear(), "ytmd": Ytmd(), "browser": Browser()}


def _launch(p) -> bool:
    """Start a desktop app they have and wait for it to answer."""
    try:
        from actions import direct_control as dc
        dc.open_app(app_name=p.name)
    except Exception as e:
        print(f"[YouTube Music] couldn't start {p.name}: {e}")
        return False
    for _ in range(40):
        time.sleep(0.5)
        if p.up():
            time.sleep(1.5)                                # (its page is still loading)
            return True
    return False


def player(for_play: bool = False):
    """Which one to use: the one they chose; else whichever app is answering; else an app they used before
    (started for a 'play'); else the browser. Returns (player, note) — note = a problem to tell them."""
    want = (_cfg().get("ytmusic_player") or "auto").lower()
    if want in PLAYERS and want != "browser":
        p = PLAYERS[want]
        if p.up():
            return p, ""
        if p.app_running():
            return None, p.turn_on
        if for_play and _launch(p):
            return p, ""
        return PLAYERS["browser"], f"{p.name} isn't open, so I used the browser."
    if want == "browser":
        return PLAYERS["browser"], ""
    for k in ("pear", "ytmd"):
        if PLAYERS[k].up():
            return PLAYERS[k], ""
    for k in ("pear", "ytmd"):                             # the app is open but can't be talked to yet
        if PLAYERS[k].app_running():
            return None, PLAYERS[k].turn_on
    last = _cfg().get("ytmusic_last_app")
    if for_play and last in ("pear", "ytmd") and not PLAYERS["browser"].up():
        if _launch(PLAYERS[last]):
            return PLAYERS[last], ""
    return PLAYERS["browser"], ""


# ── what Jarvis can do ────────────────────────────────────────────────────────────────────────────────────────────
_LIKED_WORDS = re.compile(r"^(?:my )?(?:liked|like|likes|life|saved|favou?rites?)(?: songs?| music| tracks?)?$", re.I)
_LIB_WORDS = re.compile(r"^(?:my )?(?:library|music library|songs|own music|stuff)$", re.I)


def _label(hit: dict) -> str:
    t = hit.get("title") or "it"
    a = hit.get("artist") or ""
    return t + (f" by {a}" if a and a.lower() not in t.lower() else "")


def _current(p) -> dict:
    try:
        return p.state() or {}
    except Exception:
        return {}


def _current_id(p) -> tuple:
    """(videoId, label) of what's playing; looked up by name in the browser."""
    s = _current(p)
    if s.get("videoId"):
        return s["videoId"], _label(s)
    if s.get("title"):
        hit = find(f"{s['title']} {s.get('artist', '')}".strip())
        if hit and hit.get("videoId"):
            return hit["videoId"], _label(s)
    return "", ""


_MY = re.compile(r"^\s*(?:my|mine|our)\s+(?:own\s+)?(?:playlist\s+)?(?:called\s+|named\s+)?", re.I)


def _play_mine(p, q: str, where: str) -> str:
    """Their own playlist by name. Theirs first, every way there is (their list, then their Playlists page in the
    signed-in browser); a public playlist only if it truly isn't theirs, and said plainly."""
    name = re.sub(r"\s+(?:or (?:wtv|whatever|w/e|something|smth|sum)|or what ?ever)\s*$", "", _MY.sub("", q), flags=re.I)
    name = re.sub(r"\s+(?:playlist|play list|mix)$", "", name.strip(), flags=re.I).strip() or q
    def from_history():                                      # ones they've opened in their browser (no sign-in)
        x = _ext()
        if x:                                                # the extension reads their real Playlists page
            try:
                lst = [{"title": i["title"], "playlistId": i["id"]} for i in x.ask("ytm_playlists", timeout=10) or []]
                esc, epl = _best(name, lst, key=lambda i: i["title"])
                if epl and esc >= 0.72:
                    p.play_playlist(epl["playlistId"])
                    return f"Playing your playlist {epl['title']}{where}."
            except Exception as e:
                print(f"[YouTube Music] extension playlists: {e}")
        hsc, hpl = _best(name, history_playlists(), key=lambda x: x["title"])
        if hpl and hsc >= 0.72:
            p.play_playlist(hpl["playlistId"])
            return f"Playing your playlist {hpl['title']}{where}."
        return ""
    if not signed_in():
        got = from_history()
        if got:
            return got
    if signed_in():
        mine = my_playlists()
        sc, pl = _best(name, mine, key=lambda x: x["title"])
        if not (pl and sc >= 0.6) and _MINE["at"]:          # (not in the kept list: maybe it's new — read it again)
            mine = my_playlists(fresh=True)
            sc, pl = _best(name, mine, key=lambda x: x["title"])
        if pl and sc >= 0.6:
            p.play_playlist(pl["playlistId"])
            return f"Playing your playlist {pl['title']}{where}."
        got = from_history()
        if got:
            return got
        print(f"[YouTube Music] '{name}' isn't one of the {len(mine)} playlists I read"
              + (f" (closest: '{pl['title']}', {sc:.2f})" if pl else "") + " — checking your Playlists page")
        b = PLAYERS["browser"]
        got = b.play_my_playlist(name)                       # (their list can miss saved / YouTube playlists)
        if got:
            return f"Playing your playlist {got}" + ("" if p.key == "browser" else " in the browser") + "."
        return _not_mine(name, mine)
    b = PLAYERS["browser"]
    got = b.play_my_playlist(name)                           # the browser is signed in: find it on their page
    if got:
        return f"Playing your playlist {got}" + ("" if p.key == "browser" else " in the browser") + "."
    if b.windows():
        return (f"I couldn't find '{name}' in your playlists, so I left them open for you. Signing in once in "
                f"Connect accounts (YouTube Music) lets me read them directly.")
    return ("I can't see your YouTube Music playlists yet. Sign in once in Connect accounts (YouTube Music) and "
            "ask again.")


def _not_mine(name: str, mine: list | None = None) -> str:
    """Their playlist isn't there: say so, with the closest names, and play NOTHING else (Nov 14 report: 'play my
    code playlist' put on a stranger's Sonic playlist, then two random songs)."""
    pool = {p["title"]: p for p in (mine or []) + history_playlists() if p.get("title")}
    close = sorted(pool, key=lambda t: -_name_score(name, t))[:3]
    return (f"NOT PLAYED: they have no playlist called '{name}' on YouTube Music"
            + (f" (closest: {', '.join(close)})" if close else "") + ". Nothing else was put on. Tell them that and "
            "ask which one — don't play anything else for this request.")


def play(query: str = "", kind: str = "song", mine: bool = False) -> str:
    q = (query or "").strip()
    p, note = player(for_play=True)
    if p is None:
        return note
    if p.key in ("pear", "ytmd"):
        _save(ytmusic_last_app=p.key)
    where = "" if p.key == "browser" else f" in {p.name}"
    try:
        if _LIKED_WORDS.match(q) or (kind or "").lower() == "liked":
            p.play_playlist(LIKED)
            return f"Playing your liked songs on YouTube Music{where}."
        if _LIB_WORDS.match(q) or (kind or "").lower() == "library":
            if not signed_in():
                return "Sign in to YouTube Music in Connect accounts first, then I can play your library."
            ids = [s["videoId"] for s in _api(True).get_library_songs(limit=50) if s.get("videoId")]
            if not ids:
                return "Your YouTube Music library looks empty."
            if p.key == "pear":
                p._play_ids(ids)
            else:
                p.play_video(ids[0])
            return f"Playing your library{where}."
        if not q or q.lower() in ("random", "something", "anything", "music", "some music"):
            if p.key == "browser":
                p._open(HOME)
                return "Opened YouTube Music. Tell me a song, artist or vibe."
            p.control("resume")
            return f"Resumed YouTube Music{where}."
        if mine or ((kind or "").lower().rstrip("s") == "playlist" and _MY.match(q)):
            return _play_mine(p, q, where)
        hit = find(q, kind)
        if not hit:
            if p.key == "browser":
                p._open(f"{HOME}search?q={urllib.parse.quote_plus(q)}")
                return f"I couldn't pick one, so I opened the YouTube Music search for '{q}'."
            return f"Couldn't find '{q}' on YouTube Music."
        if hit.get("videoId"):
            p.play_video(hit["videoId"])
            _remember(q, hit)
            if hit.get("rough"):
                return (f"Playing {_label(hit)}{where}, but my YouTube Music search isn't working right now, so "
                        f"that's from a plain YouTube search and might be off. Say \"check YouTube Music\" and "
                        f"I'll find out why.")
            if hit.get("score") is not None and hit["score"] < 0.6:
                return (f"Playing {_label(hit)}{where} — NOT a close match for '{q}': tell them the real title and "
                        f"who it's by, so they can say if it's wrong.")
            return f"Playing {_label(hit)}{where}."
        p.play_playlist(hit["playlistId"])
        _remember(q, hit)
        what = {"artist": f"{hit['title']} radio", "album": f"the album {_label(hit)}",
                "playlist": (f"your playlist {hit['title']}" if hit.get("mine") else
                     f"the public playlist {hit['title']}")}.get(hit["kind"], _label(hit))
        return f"Playing {what}{where}."
    except NotPaired as e:
        return str(e)
    except Exception as e:
        print(f"[YouTube Music] play failed in {p.name}: {e}")
        if p.key != "browser" and str(e).startswith("Sign in") and _LIKED_WORDS.match(q or "liked"):
            PLAYERS["browser"].play_playlist(LIKED)          # the browser is signed in already
            return (f"{p.name} can't read your liked songs until you sign in once in Connect accounts, so I put "
                    f"them on in the browser.")
        if p.key != "browser":                               # the app hiccuped: the browser still works
            return play_in_browser(q, kind, f"{p.name} didn't take it, so ")
        return f"YouTube Music didn't play it ({e})."


def play_in_browser(q: str, kind: str, prefix: str = "") -> str:
    b = PLAYERS["browser"]
    hit = find(q, kind) if q else None
    if hit and hit.get("videoId"):
        b.play_video(hit["videoId"])
    elif hit:
        b.play_playlist(hit["playlistId"])
    else:
        b._open(HOME)
    return f"{prefix}I put it on in the browser" + (f": {_label(hit)}." if hit else ".")


def _remember(asked: str, hit: dict):
    """'nah not that' → the next match (followups)."""
    try:
        import followups
        if hit.get("kind") == "song":
            followups.pick(asked, hit.get("title", ""), alternates=lambda: _alternates(asked, hit),
                           redo=lambda name: play(name), domain="youtube_music")
    except Exception:
        pass


def _alternates(asked: str, hit: dict) -> list:
    try:
        rs = _api().search(asked, filter="songs", limit=6) or []
        return [f"{r.get('title')} {_artists(r)}".strip() for r in rs if r.get("videoId") != hit.get("videoId")][:4]
    except Exception:
        return []


def control(what: str, value=None) -> str:
    p, note = player()
    if p is None:
        return note
    try:
        out = p.control(what, value)
    except NotPaired as e:
        return str(e)
    except Exception as e:
        if what in ("like", "dislike", "unlike") and signed_in():
            vid, lab = _current_id(p)                      # the browser button wasn't reachable: use the account
            if vid:
                _api(True).rate_song(vid, {"like": "LIKE", "dislike": "DISLIKE"}.get(what, "INDIFFERENT"))
                return {"like": f"Liked {lab}.", "dislike": f"Disliked {lab}.", "unlike": f"Took the rating off {lab}."}[what]
        if "press-failed" in str(e):
            return (f"I couldn't reach YouTube Music's {what} button in the browser. Click on its window once, or "
                    f"sign in to YouTube Music in Connect accounts so I can do it through your account.")
        if "unsupported" in str(e):
            return f"I can't do that in {p.name}."
        print(f"[YouTube Music] {what} failed in {p.name}: {e}")
        return f"{p.name} didn't take that ({e})."
    if what == "get_volume":
        return f"YouTube Music volume is {out}." if out else "I can't read the volume there."
    s = _current(p) if what in ("like", "dislike", "unlike", "next", "previous") else {}
    lab = _label(s) if s.get("title") else "it"
    return {"pause": "Paused.", "resume": "Playing.", "play_pause": "Done.", "next": f"Skipped. Now: {lab}." if s.get("title") else "Skipped.",
            "previous": "Back one.", "like": f"Liked {lab}.", "dislike": f"Disliked {lab}.",
            "unlike": f"Took the rating off {lab}.", "shuffle": "Shuffle switched.",
            "repeat": {"NONE": "Repeat off.", "ALL": "Repeating the queue.", "ONE": "Repeating this song."}.get(value, "Done."),
            "volume": f"YouTube Music volume {value}.", "seek": "Done."}.get(what, "Done.")


def now_playing() -> str:
    p, note = player()
    if p is None:
        return note
    s = _current(p)
    if not s.get("title"):
        return "Nothing's playing on YouTube Music that I can see."
    where = "" if p.key == "browser" else f" in {p.name}"
    return f"{'Paused' if s.get('paused') else 'Playing'}{where}: {_label(s)}."


def queue(query: str, nxt: bool = True) -> str:
    if not (query or "").strip():                       # (Nov 23: an empty one searched for nothing)
        return "What should I add to the queue, sir?"
    p, note = player()
    if p is None:
        return note
    hit = find(query)
    if not hit or not hit.get("videoId"):
        return f"Couldn't find '{query}' on YouTube Music."
    try:
        p.queue(hit["videoId"], nxt)
    except Exception as e:
        return str(e) if "browser" in str(e) else f"{p.name} didn't add it ({e})."
    return f"{_label(hit)} is {'up next' if nxt else 'at the end of the queue'}."


def add_to_playlist(playlist: str, query: str = "") -> str:
    if not signed_in():
        return "Sign in to YouTube Music in Connect accounts first, then I can add songs to your playlists."
    mine = my_playlists()
    sc, pl = _best(playlist, mine, key=lambda x: x["title"])
    if not pl or sc < 0.55:
        names = ", ".join(x["title"] for x in mine[:8]) or "none"
        return f"You don't have a YouTube Music playlist called '{playlist}'. You have: {names}."
    if query:
        hit = find(query)
        vid, lab = (hit["videoId"], _label(hit)) if hit and hit.get("videoId") else ("", "")
    else:
        p, _n = player()
        vid, lab = _current_id(p) if p else ("", "")
    if not vid:
        return "Nothing's playing to add." if not query else f"Couldn't find '{query}'."
    try:
        _api(True).add_playlist_items(pl["playlistId"], [vid])
    except Exception as e:
        return f"YouTube Music wouldn't add it ({e})."
    return f"Added {lab} to {pl['title']}."


def create_playlist(name: str, query: str = "") -> str:
    if not signed_in():
        return "Sign in to YouTube Music in Connect accounts first, then I can make playlists."
    vids = []
    if query:
        hit = find(query)
        if hit and hit.get("videoId"):
            vids = [hit["videoId"]]
    try:
        _api(True).create_playlist(name, "", video_ids=vids or None)
    except Exception as e:
        return f"YouTube Music wouldn't make it ({e})."
    return f"Made the playlist {name}" + (" with that song in it." if vids else ".")


def list_playlists() -> str:
    if not signed_in():
        return "Sign in to YouTube Music in Connect accounts first, then I can see your playlists."
    mine = my_playlists()
    if not mine:
        return "You don't have any YouTube Music playlists yet."
    return "Your YouTube Music playlists: " + ", ".join(x["title"] for x in mine[:25]) + "."


def connect(app: str = "") -> str:
    """'connect Pear' / 'connect YouTube Music Desktop' — pair now (the app shows an Allow box)."""
    keys = [k for k in ("pear", "ytmd") if not app or app in k or app in PLAYERS[k].name.lower()]
    for k in keys:
        p = PLAYERS[k]
        if p.up():
            try:
                p.pair()
                _save(ytmusic_last_app=k)
                return f"Connected to {p.name}."
            except NotPaired as e:
                return str(e)
        if p.app_running():
            return p.turn_on
    return ("Open Pear Desktop or YouTube Music Desktop App first. (In the browser there's nothing to connect: "
            "it just works.)")


def use(where: str) -> str:
    w = (where or "").lower()
    k = "pear" if "pear" in w else "ytmd" if ("desktop" in w or "ytmd" in w) else "browser" if "browser" in w \
        else "auto" if w in ("auto", "any", "default") else ""
    if not k:
        return "I can use Pear Desktop, YouTube Music Desktop App, the browser, or pick by itself."
    _save(ytmusic_player=None if k == "auto" else k)
    if k == "auto":
        return "I'll pick by myself: an open app first, else the browser."
    return "YouTube Music will play in the browser." if k == "browser" else f"YouTube Music will play in {PLAYERS[k].name}."


def _from_curl(raw: str) -> str:
    """'Copy as cURL (bash)' / '(cmd)' → plain 'name: value' header lines (Nov 7: newer browsers don't have
    'Copy request headers' in that menu any more)."""
    if not re.match(r"\s*curl(?:\.exe)?\b", raw, re.I):
        return raw
    t = raw
    if "^\"" in t:                                           # the cmd version: ^" quotes and ^ escapes
        t = t.replace('^\\^"', '"').replace('^"', '"').replace("^%", "%").replace("^^", "^")
        t = re.sub(r"\^\s*\n", " ", t).replace("^", "")
    t = re.sub(r"\\\s*\n", " ", t)                           # bash line continuations
    lines = []
    for a, b in re.findall(r"(?:-H|--header)\s+\$?'([^']*)'" + r'|(?:-H|--header)\s+"((?:[^"\\]|\\.)*)"', t):
        lines.append((a or b).replace('\\"', '"'))
    for a, b in re.findall(r"(?:-b|--cookie)\s+\$?'([^']*)'" + r'|(?:-b|--cookie)\s+"((?:[^"\\]|\\.)*)"', t):
        lines.append("cookie: " + (a or b))
    return "\n".join(lines)


def sign_in(headers_raw: str) -> str:
    """Connect accounts: the copied request headers (or 'Copy as cURL') from music.youtube.com → their account,
    on this PC only."""
    raw = _from_curl((headers_raw or "").strip())
    if "cookie" not in raw.lower():
        return "That doesn't have the cookie line in it. Copy all the request headers again."
    try:
        _ensure_lib()
        import ytmusicapi
        AUTH.parent.mkdir(exist_ok=True)
        ytmusicapi.setup(filepath=str(AUTH), headers_raw=raw)
        _api_cache.pop("signed", None)
        n = len(_api(True).get_library_playlists(limit=5) or [])
    except Exception as e:
        try:
            AUTH.unlink()
        except Exception:
            pass
        return f"That didn't work ({str(e)[:120]}). Copy the headers again from a fresh 'browse' request."
    return f"Signed in to YouTube Music ✓ ({n}+ playlists found)."


def sign_out() -> str:
    try:
        AUTH.unlink()
    except FileNotFoundError:
        pass
    _api_cache.pop("signed", None)
    return "Signed out of YouTube Music on this PC."


def check() -> str:
    """'Check YouTube Music': what works and what doesn't, out loud in short, and in full in a file in Downloads
    ('Jarvis YouTube Music Check.txt') they can send. Lists playlist NAMES only if they're signed in."""
    lines, bad = [], []
    try:
        _ensure_lib()
        import ytmusicapi
        lines.append(f"Search library: ytmusicapi {getattr(ytmusicapi, '__version__', '?')} installed")
    except Exception as e:
        lines.append(f"Search library: NOT installed ({e})")
        bad.append("the YouTube Music search library won't install")
    try:
        r = _api().search("never gonna give you up", filter="songs", limit=1) or []
        lines.append(f"Search: works ({r[0].get('title') if r else 'no results'})")
        if not r:
            bad.append("search comes back empty")
    except Exception as e:
        lines.append(f"Search: FAILS — {type(e).__name__}: {str(e)[:200]}")
        bad.append("search is failing")
    if signed_in():
        try:
            pls = _api(True).get_library_playlists(limit=100) or []
            lines.append(f"Signed in: yes — {len(pls)} playlists: " + ", ".join(x.get("title", "?") for x in pls[:40]))
            if not pls:
                bad.append("your sign-in sees no playlists (the copied sign-in may be from the wrong account or "
                           "expired: copy it again)")
        except Exception as e:
            lines.append(f"Signed in: yes, but reading playlists FAILS — {type(e).__name__}: {str(e)[:200]}")
            bad.append("your sign-in doesn't work any more: copy it again in Connect accounts")
    else:
        lines.append("Signed in: no (playlists by name come from your browser history, then your Playlists page)")
    try:
        lines.append(f"Playlists I know from your browser history: {len(history_playlists())}")
    except Exception as e:
        lines.append(f"Playlists from your browser history: FAILS ({e})")
    for k in ("pear", "ytmd"):
        pl = PLAYERS[k]
        lines.append(f"{pl.name}: " + ("answering" if pl.up() else "open but its server is off" if pl.app_running()
                                         else "not open"))
    b = PLAYERS["browser"]
    wins = b.windows()
    try:
        import browsers
        lines.append(f"Browser: {browsers.preferred() or 'Windows default'}; YouTube Music windows: "
                     + (", ".join(t for _h, t in wins) or "none open"))
    except Exception:
        pass
    if wins:
        try:
            from actions import app_control as ac
            n = len(ac._controls_full(wins[0][0], ac.PRESSABLE))
            lines.append(f"Buttons I can see in that window: {n}")
            if n < 5:
                bad.append("I can't see the buttons in the YouTube Music window, so I can't press Play or find your "
                           "playlists there")
        except Exception as e:
            lines.append(f"Buttons I can see: FAILS ({e})")
    lines.append("Picks: " + (_cfg().get("ytmusic_player") or "auto"))
    lines.append("Recent problems:" + ("".join(f"\n  {x}" for x in ERRORS) if ERRORS else " none"))
    try:
        out = Path.home() / "Downloads" / "Jarvis YouTube Music Check.txt"
        out.write_text("JARVIS — YOUTUBE MUSIC CHECK\n" + time.strftime("%Y-%m-%d %H:%M") + "\n\n"
                       + "\n".join(lines) + "\n", encoding="utf-8")
        saved = " The full check is in your Downloads: Jarvis YouTube Music Check.txt."
    except Exception:
        saved = ""
    if not bad:
        return "YouTube Music looks fine from here." + saved
    return "Found the problem: " + "; ".join(bad) + "." + saved


def youtube_music(action: str = "play", query: str = "", kind: str = "song", playlist: str = "", value=None,
                  **_) -> str:
    a = (action or "play").lower().replace(" ", "_")
    a = {"skip": "next", "back": "previous", "unpause": "resume", "toggle": "play_pause", "status": "now_playing",
         "what": "now_playing", "thumbs_up": "like", "thumbs_down": "dislike", "remove_like": "unlike",
         "play_next": "queue_next", "add_to_queue": "queue", "save": "add_to_playlist", "playlists": "list_playlists",
         "new_playlist": "create_playlist", "pair": "connect"}.get(a, a)
    q = (query or "").strip()
    if a == "play":
        return play(q, kind)
    if a == "play_playlist":
        return play(playlist or q, "playlist", mine=True)
    if a in ("pause", "resume", "play_pause", "next", "previous", "like", "dislike", "unlike", "shuffle"):
        return control(a)
    if a == "repeat":
        v = str(value or q or "all").lower()
        mode = "NONE" if v in ("off", "none", "no", "false", "0") else "ONE" if v in ("one", "song", "track", "this") else "ALL"
        return control("repeat", mode)
    if a == "volume":
        v = str(value if value is not None else q).lower().strip()
        if v in ("", "what", "?"):
            return control("get_volume")
        if v in ("up", "louder", "down", "quieter"):
            p, _n = player()
            try:
                cur = int(float(p.control("get_volume") or 50)) if p else 50
            except Exception:
                cur = 50
            v = str(min(100, cur + 10) if v in ("up", "louder") else max(0, cur - 10))
        try:
            return control("volume", max(0, min(100, int(float(v)))))
        except ValueError:
            return "Volume is 0 to 100, or up / down."
    if a == "seek":
        try:
            return control("seek", float(value if value is not None else q))
        except (TypeError, ValueError):
            return "Seek to how many seconds in?"
    if a == "now_playing":
        return now_playing()
    if a == "queue_next":
        return queue(q, True)
    if a == "queue":
        return queue(q, False)
    if a == "add_to_playlist":
        return add_to_playlist(playlist or q, q if playlist else "")
    if a == "create_playlist":
        return create_playlist(playlist or q, q if playlist else "")
    if a == "list_playlists":
        return list_playlists()
    if a == "connect":
        return connect(q.lower())
    if a == "use":
        return use(q)
    if a == "sign_out":
        return sign_out()
    if a in ("check", "diagnose", "test", "doctor"):
        return check()
    return "On YouTube Music I can play, pause, skip, like, shuffle, repeat, set the volume, queue songs and use your playlists."


def from_spotify(p: dict) -> str:
    """The spotify tool, answered with YouTube Music (Spotify isn't connected)."""
    action = (p.get("action") or "play").lower()
    q = (p.get("query") or "").strip()
    kind = (p.get("kind") or "track").lower()
    if action == "play":
        if kind == "my_playlist":
            if _LIKED_WORDS.match(q) or not q:
                return youtube_music("play", query="liked songs")
            return youtube_music("play_playlist", playlist=q)
        return youtube_music("play", query=q, kind={"track": "song"}.get(kind, kind))
    if action in ("shuffle_on", "shuffle_off"):
        return youtube_music("shuffle")
    if action in ("repeat_track", "repeat_playlist", "repeat_off"):
        return youtube_music("repeat", value={"repeat_track": "one", "repeat_playlist": "all"}.get(action, "off"))
    if action == "restart":
        return youtube_music("seek", value=0)
    if action == "volume":
        return youtube_music("volume", value=p.get("level", q))
    if action == "queue":
        return youtube_music("queue_next", query=q)
    if action in ("add_to_playlist", "save_to_playlist", "add"):
        if not q or _LIKED_WORDS.match(q):
            return youtube_music("like")
        return youtube_music("add_to_playlist", playlist=q)
    return youtube_music(action, query=q)


TOOLS = {"youtube_music": youtube_music}
DECLARATIONS = [{
    "name": "youtube_music",
    "description": (
        "YouTube Music: plays in Pear Desktop or YouTube Music Desktop App if one is open, else its own browser "
        "window. Use when they say YouTube Music, or for any music when Spotify isn't connected. "
        "action: play (query = song / artist / album / playlist / vibe, kind = song|artist|album|playlist; "
        "'liked songs' and 'my library' work) | play_playlist (playlist = THEIR OWN playlist's name: ANY 'my playlist X' / "
        "'my X playlist' goes here, never to play) | pause | resume | "
        "next | previous | like | dislike | unlike | shuffle | repeat (value off|all|one) | volume (value 0-100 or "
        "up/down; empty = say it) | seek (value = seconds) | now_playing | queue_next (query; 'play X next') | queue "
        "(query; end of the queue) | add_to_playlist (playlist name; query = a song, or empty = what's playing) | "
        "create_playlist (playlist = name) | list_playlists | connect (pair the app: 'connect Pear') | use (query = "
        "pear / desktop app / browser / auto) | check ('check YouTube Music', 'why isn't YouTube Music working')."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string"},
        "query": {"type": "string", "description": "what to play / find"},
        "kind": {"type": "string", "description": "song | artist | album | playlist (default song)"},
        "playlist": {"type": "string", "description": "their playlist's name"},
        "value": {"type": "string", "description": "repeat mode, volume, or seconds"}},
        "required": ["action"]},
}]
