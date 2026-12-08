"""Spotify control through the Spotify Web API (needs Spotify Premium).

Optional. Add to config/api_keys.json:
    "spotify_client_id": "...", "spotify_client_secret": "..."
Create the app at developer.spotify.com with redirect URI http://127.0.0.1:8888/callback.
Written for Spotify's 2026 Development Mode rules (search max 10, /me/library).
"""
import difflib
import json
import re
import os
import random
import sys
import time
from pathlib import Path


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = _base_dir()
API_FILE = BASE_DIR / "config" / "api_keys.json"
SCOPES = ("user-read-playback-state user-modify-playback-state user-read-currently-playing "
          "playlist-read-private playlist-read-collaborative playlist-modify-private playlist-modify-public "
          "user-library-read user-library-modify "
          "user-top-read user-read-recently-played")

_sp = None
_auth = None
_auth_thread = None
_playlists: dict[str, str] = {}


def _cfg() -> dict:
    try:
        return json.loads(API_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _client():
    """Spotify client. Never blocks waiting for the one-time browser approval."""
    global _sp, _auth, _auth_thread
    if _sp is not None:
        return _sp
    cfg = _cfg()
    if not (cfg.get("spotify_client_id") and cfg.get("spotify_client_secret")):
        raise RuntimeError("Spotify isn't connected yet. Say 'connect accounts' to set it up "
                           "(music still plays through YouTube Music without it).")
    import threading
    import spotipy
    from spotipy.oauth2 import SpotifyOAuth
    if _auth is None:
        _auth = SpotifyOAuth(
            client_id=cfg["spotify_client_id"], client_secret=cfg["spotify_client_secret"],
            redirect_uri=cfg.get("spotify_redirect_uri", "http://127.0.0.1:8888/callback"),
            scope=SCOPES, cache_path=str(BASE_DIR / "config" / ".spotify_token"), open_browser=True)
    if not _auth.validate_token(_auth.cache_handler.get_cached_token()):
        # First time: approval happens in the browser. Do it in the background so Jarvis isn't stuck.
        if _auth_thread is None or not _auth_thread.is_alive():
            def _approve():
                try:
                    _auth.get_access_token(as_dict=False)
                except Exception as e:
                    print(f"[Spotify] approval failed: {e}")
            _auth_thread = threading.Thread(target=_approve, daemon=True)
            _auth_thread.start()
        raise RuntimeError("Spotify needs a one-time OK: a browser tab opened — click Agree, then ask again.")
    _sp = spotipy.Spotify(auth_manager=_auth, requests_timeout=10, retries=2)
    return _sp


def _load_playlists(sp):
    global _playlists
    found, res = {}, sp.current_user_playlists(limit=50)
    while res:
        for p in res["items"]:
            if p and p.get("name"):
                found[p["name"].lower()] = p["uri"]
        res = sp.next(res) if res.get("next") else None
    _playlists = found
    return found


def _device(sp) -> str:
    """Always THIS PC's Spotify app — never an Alexa / phone / speaker that happened to be used last.
    If the Spotify app isn't running, open it and wait for it to show up."""
    import platform
    here = platform.node().lower()

    def pick(devices):
        computers = [d for d in devices if d.get("type", "").lower() == "computer"]
        if not computers:
            return None
        named = [d for d in computers if here and here in d.get("name", "").lower()]
        active = [d for d in computers if d.get("is_active")]
        return (named or active or computers)[0]

    dev = pick(sp.devices().get("devices", []))
    if dev:
        return dev["id"]
    print("[Spotify] no Spotify on this PC yet — opening the app")
    os.startfile("spotify:")
    for _ in range(30):                               # up to ~15 s for the app to register
        time.sleep(0.5)
        dev = pick(sp.devices().get("devices", []))
        if dev:
            return dev["id"]
    raise RuntimeError("Spotify didn't start on this PC.")


def _really_playing(sp) -> bool:
    for _ in range(5):
        time.sleep(0.35)
        try:
            cur = sp.current_playback()
        except Exception:
            continue
        if cur and cur.get("is_playing") and cur.get("item"):
            return True
    return False


def _play(sp, dev, uris=None, context_uri=None, offset=None) -> bool:
    """Start playback and CHECK it actually plays. Spotify often leaves an idle desktop app
    empty (--:--); then wake the app up properly and retry the SAME request."""
    def start():
        try:
            if context_uri:
                sp.start_playback(device_id=dev, context_uri=context_uri, offset=offset)
            else:
                sp.start_playback(device_id=dev, uris=uris)
        except Exception as e:
            print(f"[Spotify] start_playback failed: {e}")

    start()
    if _really_playing(sp):
        return True
    print("[Spotify] came up empty -> waking the Spotify app and retrying")
    try:
        sp.transfer_playback(dev, force_play=True)      # makes this PC the active player
    except Exception as e:
        print(f"[Spotify] transfer failed: {e}")
    time.sleep(1.0)
    start()
    if _really_playing(sp):
        return True
    print("[Spotify] still empty -> bringing the app forward and retrying")
    os.startfile("spotify:")
    time.sleep(2.0)
    start()
    if _really_playing(sp):
        return True
    try:
        from actions.direct_control import media
        media("play_pause")
    except Exception:
        pass
    return _really_playing(sp)


_STOP = {"my", "the", "a", "an", "music", "songs", "song", "playlist", "playlists", "some", "to", "for", "of", "and",
         "play", "me", "tracks", "mix", "vibes"}


def _by_words(q: str, names: list) -> str | None:
    """The playlist sharing the most real words with what was asked (ties -> None, so the AI asks)."""
    want = {w for w in re.findall(r"[a-z0-9]+", q.lower()) if w not in _STOP and len(w) > 2}
    if not want:
        return None
    scored = []
    for n in names:
        have = {w for w in re.findall(r"[a-z0-9]+", n.lower()) if w not in _STOP}
        hits = len(want & have) + 0.5 * sum(1 for w in want for h in have if w != h and len(w) > 3 and
                                             (w.startswith(h[:4]) or h.startswith(w[:4])))
        if hits:
            scored.append((hits + 0.2 * hits / max(len(have), 1), n))   # ties -> the one that's mostly that
    scored.sort(reverse=True)
    if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        return None
    return scored[0][1]

_last_play: dict = {}


def _restricted(sp, action: str) -> str:
    """What's really going on when Spotify refuses a play / pause / skip."""
    try:
        cur = sp.current_playback() or {}
    except Exception:
        cur = {}
    it = cur.get("item") or {}
    what = f"{it.get('name')} by " + ", ".join(a["name"] for a in it.get("artists", [])) if it.get("name") else ""
    playing = bool(cur.get("is_playing"))
    ad = (cur.get("currently_playing_type") == "ad")
    if action == "resume" and playing:
        return f"Already playing{': ' + what if what else ''}."
    if action == "pause" and not playing:
        return "Already paused." if it else "Nothing's playing."
    if ad:
        return f"Spotify won't {action} during an ad — it'll work once the ad ends."
    if not cur:
        return f"FAILED: Spotify refused to {action} — nothing is active on Spotify right now."
    return f"FAILED: Spotify refused to {action} right now ({'playing' if playing else 'paused'}{': ' + what if what else ''})."


def spotify(parameters: dict, player=None, **_) -> str:
    p = parameters or {}
    action = (p.get("action") or "play").lower()
    query = (p.get("query") or "").strip()
    kind = (p.get("kind") or "track").lower()
    try:
        import ytmusic
        if ytmusic.use_it():                         # no Spotify (or they chose YouTube Music): play it there
            r = ytmusic.from_spotify(p)
            # (Nov 14 report: the AI didn't realise this went to YouTube Music, not Spotify)
            return r if "YouTube Music" in str(r) else f"{r} (This was YouTube Music — Spotify isn't used here.)"
    except ImportError:
        pass
    sp = _client()

    if action == "list_playlists":
        names = list(_load_playlists(sp))
        return ("Your playlists: " + ", ".join(names)) if names else "No playlists."
    if action == "now_playing":
        cur = sp.current_playback()
        if not cur or not cur.get("item"):
            return "Nothing is playing."
        it = cur["item"]
        return f"{'Playing' if cur['is_playing'] else 'Paused'}: {it['name']} by " + \
            ", ".join(a["name"] for a in it.get("artists", []))
    if action == "like":
        cur = sp.current_playback()
        if not cur or not cur.get("item"):
            return "Nothing is playing."
        sp._put("me/library", uris=cur["item"]["uri"])
        return f"Liked {cur['item']['name']}."

    dev = _device(sp)
    simple = {
        "pause": lambda: sp.pause_playback(device_id=dev),
        "resume": lambda: sp.start_playback(device_id=dev),
        "next": lambda: sp.next_track(device_id=dev),
        "previous": lambda: sp.previous_track(device_id=dev),
        "shuffle_on": lambda: sp.shuffle(True, device_id=dev),
        "shuffle_off": lambda: sp.shuffle(False, device_id=dev),
        "repeat_track": lambda: sp.repeat("track", device_id=dev),          # this song, over and over
        "repeat_playlist": lambda: sp.repeat("context", device_id=dev),     # the playlist / album
        "repeat_off": lambda: sp.repeat("off", device_id=dev),
        "restart": lambda: sp.seek_track(0, device_id=dev),                 # back to the start of the song
    }
    if action in simple:
        try:
            simple[action]()
        except Exception as e:
            # Spotify answers 403 "Restriction" when the command doesn't fit the player's state (resume while it's
            # already playing, pause while paused, skipping during an ad). He used to guess from the raw error and
            # once said "already paused" when it wasn't — now he looks and says what's actually true.
            if "restriction" not in str(e).lower() and "403" not in str(e):
                raise
            return _restricted(sp, action)
        if action in ("repeat_track", "restart"):
            try:
                cur = sp.current_playback() or {}
                name = (cur.get("item") or {}).get("name")
                if name:
                    return ("Repeating" if action == "repeat_track" else "Restarted") + f" '{name}'."
            except Exception:
                pass
        return {"pause": "Paused.", "resume": "Resumed.", "next": "Skipped.", "previous": "Back one.",
                "shuffle_on": "Shuffle on.", "shuffle_off": "Shuffle off.", "repeat_playlist": "Repeating the playlist.",
                "repeat_off": "Repeat off."}.get(action, f"Spotify: {action}.")
    if action == "volume":
        level = max(0, min(100, int(p.get("level", 50))))
        sp.volume(level, device_id=dev)
        return f"Spotify volume {level}%."
    if action == "queue":
        # Nov 23: an empty query searched for nothing and crashed; the search didn't drop filler words like play
        # does; and with nothing playing Spotify's raw error came back instead of what's wrong
        if not query:
            return "What should I add to the queue, sir?"
        items = _search(sp, query, "track")
        if not items:
            return f"No track found for '{query}'."
        top = items[0]
        by = ", ".join(a.get("name", "") for a in (top.get("artists") or [])[:2] if a.get("name")).rstrip(".")
        try:
            sp.add_to_queue(top["uri"], device_id=dev)
        except Exception as e:
            low = str(e).lower()
            playing = None
            try:
                playing = bool((sp.current_playback() or {}).get("is_playing"))
            except Exception:
                pass
            if playing is False and ("no_active_device" in low or "no active device" in low or "404" in low
                                     or "restriction" in low or "403" in low):
                return (f"FAILED: Spotify wouldn't queue {top['name']}: nothing is playing on Spotify, so there's no "
                        f"queue to add to. Say \"play {top['name']}\" to start it instead.")
            raise
        return f"Queued {top['name']}" + (f" by {by}." if by else ".")

    if action in ("add_to_playlist", "save_to_playlist", "add"):
        cur = sp.current_playback() or {}
        item = cur.get("item") or {}
        uri, name = item.get("uri"), item.get("name", "this song")
        if not uri:
            return "Nothing's playing on Spotify to add, sir."
        dest = (query or "").strip().lower()
        if not dest or re.fullmatch(r"(my )?(liked|likes?|saved|favou?rites?)( songs?| music)?", dest):
            try:
                sp.current_user_saved_tracks_add([uri])
                return f"Added {name} to your Liked Songs, sir."
            except Exception as e:
                return f"Couldn't add it to your Liked Songs, sir: {e}"
        names = _playlists or _load_playlists(sp)
        match = dest if dest in names else next((n for n in names if dest in n), None) or             (difflib.get_close_matches(dest, list(names), n=1, cutoff=0.6) or [None])[0]
        if not match:
            return f"No playlist like '{query}', sir. Your playlists: {', '.join(list(names)[:40])}"
        pid = names[match].split(":")[-1]
        try:
            existing = set()
            res = sp.playlist_items(pid, fields="items.track.uri,next", limit=100)
            while res:
                existing |= {(it.get("track") or {}).get("uri") for it in res.get("items", [])}
                res = sp.next(res) if res.get("next") else None
            if uri in existing:
                return f"{name} is already in '{match}', sir."
        except Exception:
            pass
        try:
            sp.playlist_add_items(pid, [uri])
        except Exception as e:
            if "insufficient" in str(e).lower() or "scope" in str(e).lower():
                return "I need permission to edit your playlists, sir — sign in to Spotify again from Connect accounts."
            return f"Couldn't add it, sir: {e}"
        return f"Added {name} to '{match}', sir."

    # play — the same request again within two minutes while it's still playing: don't start it over
    key = (kind, re.sub(r"[^a-z0-9]", "", query.lower()))
    if key[1] and _last_play.get("key") == key and time.time() - _last_play.get("at", 0) < 120 and \
            p.get("shuffle") is None:
        try:
            cur = sp.current_playback() or {}
            if cur.get("is_playing") and cur.get("item"):
                return f"Already playing {cur['item']['name']} (you asked for it a moment ago, so I left it going)."
        except Exception:
            pass
    _last_play.update(key=key, at=time.time())
    if p.get("shuffle") is not None:
        sp.shuffle(bool(p["shuffle"]), device_id=dev)
    q = query.lower().strip()
    if re.fullmatch(r"(my )?(liked|like|likes|life|saved|favou?rites?)( songs?| music| tracks?)?", q):
        # Liked Songs is a special "collection", not a normal playlist (searching for it finds
        # random empty public playlists called "Liked Songs" — that's what played "nothing").
        ok = False
        try:
            ok = _play(sp, dev, context_uri=f"spotify:user:{sp.me()['id']}:collection")
        except Exception as e:
            print(f"[Spotify] collection play failed: {e}")
        if not ok:                                   # fallback: the list of liked tracks
            uris = []
            for off in (0, 50):
                items = sp.current_user_saved_tracks(limit=50, offset=off).get("items", [])
                uris += [u for u in ((t.get("track") or t.get("item") or {}).get("uri") for t in items) if u]
                if len(items) < 50:
                    break
            if p.get("shuffle"):
                random.shuffle(uris)
            ok = bool(uris) and _play(sp, dev, uris=uris)
        if not ok:
            return "Spotify didn't start your Liked Songs, sir."
        if p.get("shuffle"):
            sp.shuffle(True, device_id=dev)
        return "Playing your Liked Songs."
    asked, taught = query, ""
    if kind in ("my_playlist", "playlist") and q:
        try:                                         # a name that worked before ("rainy night" = Rainy Night Jazz)
            import brain
            taught = brain.alias_for(q)
        except Exception:
            taught = ""
        if taught and taught.lower() != q:
            print(f"[Spotify] '{query}' is what you call {taught!r}")
            query, q = taught, taught.lower()
        else:
            taught = ""
    if kind in ("my_playlist", "playlist"):
        # The user's own playlists first, then (for kind=playlist) a public search.
        names = list(_playlists or _load_playlists(sp))
        if q in ("", "random", "any", "a random one", "random playlist", "something", "anything"):
            pick = random.choice(names) if names else None
            if not pick:
                return "You don't have any playlists, sir."
            if not _play(sp, dev, context_uri=_playlists[pick]):
                return f"Spotify didn't start '{pick}', sir."
            return f"Playing your playlist '{pick}'."
        match = q if q in names else next((n for n in names if q and q in n), None) or \
            (difflib.get_close_matches(q, names, n=1, cutoff=0.6) or [None])[0]
        closest = False
        if not match:
            match = _by_words(q, names)              # "lock-in study music" -> "lofi study"
            closest = bool(match)
        if match:
            if not _play(sp, dev, context_uri=_playlists[match]):
                return f"Spotify didn't start '{match}', sir."
            if closest or taught:                    # a guess: "nah, not that" tries the next one
                _note_pick(sp, asked, match, lambda: _public_names(sp, asked),
                           taught=bool(taught))
            return (f"No playlist called '{query}' — playing your closest one, '{match}'." if closest
                    else f"Playing your playlist '{match}'.")
        # Not one of theirs: find one on Spotify instead of giving up ("play my rainy night playlist").
        kind, mine_missing = "playlist", True
    else:
        mine_missing = False
    items = _search(sp, query, kind)
    if not items:
        return f"Nothing on Spotify for '{query}'."
    top = _best_named(query, items) if kind == "playlist" else items[0]
    if kind == "playlist":
        ranked = sorted(items, key=lambda it: _best_score(query, it, items), reverse=True)
        _uris.update({it["name"]: it["uri"] for it in ranked if it.get("name") and it.get("uri")})
        _note_pick(sp, asked, top["name"], [it["name"] for it in ranked if it is not top], taught=bool(taught))
    if mine_missing:
        if not _play(sp, dev, context_uri=top["uri"]):
            return f"Spotify didn't start '{top['name']}', sir."
        if taught:
            return f"Playing '{top['name']}' (your '{asked}')."
        return (f"You don't have a '{query}' playlist, so I put on '{top['name']}' from Spotify "
                f"(say if you want a different one).")
    if kind == "track":
        album = (top.get("album") or {}).get("uri")
        ok = _play(sp, dev, context_uri=album, offset={"uri": top["uri"]}) if album else False
        if not ok:
            ok = _play(sp, dev, uris=[top["uri"]])
        if not ok:
            return f"Spotify didn't start {top['name']}, sir."
        by = ", ".join(a["name"] for a in top["artists"]).rstrip(".")   # ("by 猫 シ Corp.." had two dots, Nov 23)
        return f"Playing {top['name']} by {by}."
    if not _play(sp, dev, context_uri=top["uri"]):
        return f"Spotify didn't start {top['name']}, sir."
    return f"Playing {kind} '{top['name']}'."


def _search(sp, query: str, kind: str) -> list:
    """Spotify search that doesn't need the exact words: the whole thing, then without filler, then the
    longest run of words that finds something ("chill rainy night" -> "rainy night")."""
    tries, words = [query], [w for w in re.findall(r"[\w'&]+", query) if w.lower() not in _STOP]
    if words and " ".join(words) != query:
        tries.append(" ".join(words))
    if kind == "playlist":                # (a song / artist with words dropped is a different song: not those)
        for n in range(len(words) - 1, 0, -1):
            for i in range(len(words) - n + 1):
                tries.append(" ".join(words[i:i + n]))
    seen = set()
    for q in tries:
        if not q or q.lower() in seen:
            continue
        seen.add(q.lower())
        try:
            items = [i for i in sp.search(q=q, type=kind, limit=10)[kind + "s"]["items"] if i]
        except Exception as e:
            print(f"[Spotify] search '{q}' failed: {e}")
            items = []
        if items:
            if q != query:
                print(f"[Spotify] nothing for '{query}' — found it as '{q}'")
            return items
        if len(seen) >= 6:
            break
    return []


def _best_score(query: str, it: dict, items: list) -> tuple:
    want = {w for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in _STOP}
    have = set(re.findall(r"[a-z0-9]+", (it.get("name") or "").lower()))
    return (len(want & have), -items.index(it))


def _best_named(query: str, items: list) -> dict:
    """The result whose name shares the most of their words (Spotify's first hit is often something else)."""
    return max(items, key=lambda it: _best_score(query, it, items))


_uris: dict = {}                       # playlist name -> uri, for "nah, not that"


def _public_names(sp, query: str) -> list:
    items = [i for i in _search(sp, query, "playlist") if i.get("name") and i.get("uri")]
    items.sort(key=lambda it: _best_score(query, it, items), reverse=True)
    _uris.update({it["name"]: it["uri"] for it in items})
    return [it["name"] for it in items]


def _note_pick(sp, asked: str, chosen: str, alternates, taught: bool = False):
    """Tell followups what was picked, so the name is remembered — or "not that" plays the next one."""
    def redo(name):
        uri = _uris.get(name) or _playlists.get(name)
        if not uri or not _play(sp, _device(sp), context_uri=uri):
            return f"Spotify didn't start '{name}', sir."
        return f"Put on '{name}' instead."
    try:
        import followups
        followups.pick(asked, chosen, alternates, redo, domain="spotify", taught=taught)
    except Exception as e:
        print(f"[Spotify] couldn't note the pick: {e}")


SPOTIFY_DECLARATION = {
    "name": "spotify",
    "description": (
        "Controls the user's Spotify app through their account: play songs/artists/albums/playlists, "
        "play the user's OWN playlists by name (kind=my_playlist, or 'liked songs') — if they have none by that name it "
        "finds one on Spotify and plays it, so just call it with their words — pause, resume, skip, "
        "queue, shuffle, repeat (song / playlist / off), restart the current song, Spotify volume, what's playing, "
        "like the current song, add the current song to a playlist (action add_to_playlist, query=playlist name, "
        "for 'add this to my gym playlist' / 'save this to X'), list playlists. "
        "Prefer this over youtube_video for music whenever the user mentions Spotify or their playlists."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "play | pause | resume | next | previous | queue | "
                                                         "shuffle_on | shuffle_off | repeat_track (this song on repeat) | "
                                                         "repeat_playlist | repeat_off | restart (this song from the start) | "
                                                         "volume | now_playing | like | list_playlists | add_to_playlist (add the currently-playing song to a playlist; query = playlist name, or 'liked songs')"},
            "query": {"type": "STRING", "description": "What to play/queue, e.g. 'Blinding Lights', 'gym'. For a random playlist of the user's: kind=my_playlist, query='random'."},
            "kind": {"type": "STRING", "description": "track | artist | album | playlist | my_playlist (default track). The user's Liked Songs = kind my_playlist, query 'liked songs' (NOT a playlist with a similar name)."},
            "shuffle": {"type": "BOOLEAN", "description": "Shuffle when playing"},
            "level": {"type": "INTEGER", "description": "Volume 0-100 for action=volume"},
        },
        "required": ["action"],
    },
}
