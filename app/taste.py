"""What the user likes, learned in the background from their browser history (any browser) and Spotify.

Runs only while Jarvis is idle (never while you're talking to him):
- reads new browser history (Chrome / Edge / Brave / Opera — a copy — the browser is never touched or slowed down)
- works out which YouTube channels you watch most (via YouTube's public oEmbed info)
- asks Spotify for your top / recently played artists (if the Spotify OK includes it)
- writes it all into the vault: Profile/Taste.md plus a note per channel, linked into the graph
- keeps a short summary that goes into Jarvis's context, so "play something" fits you

Also finds new uploads from your favourite channels for the daily greeting.
Everything stays on this PC (the vault and config/taste.json).
"""
import datetime
import json
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

import brain

BASE_DIR = Path(__file__).resolve().parent
STORE = BASE_DIR / "config" / "taste.json"
_lock = threading.Lock()
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                     "Chrome/126.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
EPOCH_1601 = datetime.datetime(1601, 1, 1)
LOOKBACK_DAYS = 30
REFRESH_MINUTES = 30
_SKIP_SITES = {"google.com", "bing.com", "duckduckgo.com", "localhost", "127.0.0.1", "newtab", "opera.com",
               "accounts.google.com", "login.microsoftonline.com", "claude.ai"}


# ── videos HE opened (Nov 8, asked): a pick Jarvis puts on shows up in the browser history like anything else,
# and used to count as "watched", so his own recommendations shaped the taste they came from. Visits to a pick
# within PICK_WINDOW of him opening it are skipped; coming back to it later yourself still counts.
PICK_WINDOW = 6 * 3600


def mark_jarvis_pick(url_or_id: str):
    m = _VID.search(url_or_id or "")
    vid = m.group(1) if m else (url_or_id if re.fullmatch(r"[\w-]{11}", url_or_id or "") else "")
    if not vid:
        return
    with _lock:
        data = load()
        picks = data.setdefault("jarvis_picks", {})
        now = time.time()
        picks[vid] = now
        for k in [k for k, t in picks.items() if now - t > LOOKBACK_DAYS * 86400]:
            picks.pop(k)
        save(data)


def _is_pick_visit(data: dict, vid: str, when: float) -> bool:
    t = (data.get("jarvis_picks") or {}).get(vid)
    return bool(t) and t - 120 <= when <= t + PICK_WINDOW


def _clean_music_plays(data: dict):
    """Once: songs counted as 'watched' before the YouTube Music fix — the auto-made '… - Topic' music channels."""
    if data.get("music_cleaned"):
        return
    videos = data.get("videos") or {}
    gone = [k for k, v in videos.items() if re.search(r"\s-\s*topic$|vevo$", (v.get("channel") or "").strip(), re.I)
            or (v.get("title") or "").strip().endswith("YouTube Music")]
    for k in gone:
        videos.pop(k)
    if gone:
        print(f"[Taste] took {len(gone)} YouTube Music songs out of your video taste")
    data["music_cleaned"] = True


def _clean_old_picks(data: dict):
    """Once: take out recommendations he opened before this fix (found in his own action log)."""
    if data.get("picks_cleaned"):
        return
    try:
        rows = json.loads((Path(__file__).resolve().parent / "config" / "action_log.json").read_text(encoding="utf-8"))
    except Exception:
        rows = []
    titles = set()
    for r in rows:
        for a in r.get("acts") or []:
            if a.get("tool") == "recommend_video":
                m = re.search(r'Now playing "(.+?)"', a.get("result") or "")
                if m:
                    titles.add(m.group(1).strip().lower())
    videos = data.get("videos") or {}
    gone = [k for k, v in videos.items() if (v.get("title") or "").strip().lower() in titles]
    for k in gone:
        videos.pop(k)
        data.setdefault("jarvis_picks", {})[k] = time.time() - LOOKBACK_DAYS * 86400 + 86400
    if gone:
        print(f"[Taste] took {len(gone)} of my own recommendations out of your taste profile")
    data["picks_cleaned"] = True


# ── storage ──────────────────────────────────────────────────────────────────
def load() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        return {"videos": {}, "channels": {}, "sites": {}, "last_visit": 0, "updated": None}


def save(data: dict):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STORE)


# ── Opera GX history ─────────────────────────────────────────────────────────
def history_files() -> list[Path]:
    """Every Chromium-type browser's history on this PC: Opera GX, Opera, Chrome, Edge, Brave, Vivaldi, all profiles.
    (Until Nov 8 only Opera GX: a friend on Edge got a taste profile of nothing, so his picks were random.)"""
    import os
    app, local = Path(os.environ.get("APPDATA", "")), Path(os.environ.get("LOCALAPPDATA", ""))
    found = []

    def add(p: Path):
        try:
            if p.exists() and p.stat().st_size > 0 and p not in found:
                found.append(p)
        except OSError:
            pass
    for r in (app / "Opera Software", local / "Opera Software"):
        if r.exists():
            for d in r.iterdir():
                if "opera" in d.name.lower() and d.is_dir():
                    for cand in [d / "History", d / "Default" / "History"] + sorted(d.glob("_side_profiles/*/History")):
                        add(cand)
    for ud in (local / "Google" / "Chrome" / "User Data", local / "Microsoft" / "Edge" / "User Data",
               local / "BraveSoftware" / "Brave-Browser" / "User Data", local / "Vivaldi" / "User Data"):
        if ud.exists():
            for prof in [ud / "Default"] + sorted(ud.glob("Profile *")):
                add(prof / "History")
    return found


def firefox_files() -> list[Path]:
    import os
    root = Path(os.environ.get("APPDATA", "")) / "Mozilla" / "Firefox" / "Profiles"
    return [p for p in sorted(root.glob("*/places.sqlite")) if p.stat().st_size > 0] if root.exists() else []


def _to_webkit(ts: float) -> int:
    return int((datetime.datetime.utcfromtimestamp(ts) - EPOCH_1601).total_seconds() * 1_000_000)


def _from_webkit(v: int) -> float:
    return (EPOCH_1601 + datetime.timedelta(microseconds=v) - datetime.datetime(1970, 1, 1)).total_seconds()


READ_OK = [True]


def read_history(since_webkit: int) -> list[tuple[str, str, int]]:
    """(url, title, visit_time) for visits after `since_webkit`, from every browser's history on this PC.
    READ_OK[0] says afterwards whether every history file could be read (forgetting needs the whole picture)."""
    rows = []
    READ_OK[0] = True
    for f in history_files():
        tmp = Path(tempfile.gettempdir()) / f"jarvis_history_{abs(hash(str(f)))}.db"
        try:
            try:
                shutil.copy2(f, tmp)                      # read a copy: Opera keeps the original open
                con = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
            except (PermissionError, OSError):
                con = sqlite3.connect(f"file:{f}?mode=ro&immutable=1", uri=True)
            try:
                rows += con.execute(
                    "SELECT u.url, u.title, v.visit_time FROM visits v JOIN urls u ON u.id = v.url "
                    "WHERE v.visit_time > ? ORDER BY v.visit_time", (since_webkit,)).fetchall()
            finally:
                con.close()
        except Exception as e:
            READ_OK[0] = False
            print(f"[Taste] couldn't read {f}: {e}")
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    ff_since = since_webkit - 11644473600 * 1_000_000         # Firefox counts from 1970, the others from 1601
    for f in firefox_files():
        tmp = Path(tempfile.gettempdir()) / f"jarvis_ff_{abs(hash(str(f)))}.db"
        try:
            try:
                shutil.copy2(f, tmp)
                con = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
            except (PermissionError, OSError):
                con = sqlite3.connect(f"file:{f}?mode=ro&immutable=1", uri=True)
            try:
                rows += [(u, t, int(vd) + 11644473600 * 1_000_000) for u, t, vd in con.execute(
                    "SELECT p.url, p.title, v.visit_date FROM moz_historyvisits v JOIN moz_places p ON p.id = v.place_id "
                    "WHERE v.visit_date > ? ORDER BY v.visit_date", (ff_since,)).fetchall()]
            finally:
                con.close()
        except Exception as e:
            READ_OK[0] = False
            print(f"[Taste] couldn't read {f}: {e}")
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    rows.sort(key=lambda r: r[2])
    return rows


_VID = re.compile(r"(?:youtube\.com/watch\?(?:.*&)?v=|youtu\.be/|youtube\.com/shorts/)([\w-]{11})")


def _domain(url: str) -> str:
    m = re.match(r"https?://(?:www\.|m\.)?([^/:?#]+)", url or "")
    return m.group(1).lower() if m else ""


# ── YouTube lookups (public, no key) ─────────────────────────────────────────
def _oembed(video_id: str) -> dict | None:
    import requests
    try:
        r = requests.get("https://www.youtube.com/oembed", timeout=6, headers=_UA,
                         params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"})
        if r.status_code == 200:
            j = r.json()
            return {"title": j.get("title"), "channel": j.get("author_name"), "channel_url": j.get("author_url")}
    except Exception:
        pass
    return None


def _channel_id(channel_url: str) -> str | None:
    import requests
    if not channel_url:
        return None
    m = re.search(r"/channel/(UC[\w-]{22})", channel_url)
    if m:
        return m.group(1)
    try:
        html = requests.get(channel_url, timeout=8, headers=_UA, cookies={"CONSENT": "YES+1"}).text
        for pat in (r'"externalId":"(UC[\w-]{22})"', r'<meta itemprop="identifier" content="(UC[\w-]{22})"',
                    r'"channelId":"(UC[\w-]{22})"', r'channel_id=(UC[\w-]{22})'):
            m = re.search(pat, html)
            if m:
                return m.group(1)
    except Exception:
        pass
    return None


_short_cache: dict[str, bool] = {}


def is_short(video_id: str) -> bool:
    """True if a video is a YouTube Short. youtube.com/shorts/<id> loads for Shorts but redirects
    normal videos to the regular player — far more reliable than looking for '#shorts' in the title."""
    if video_id in _short_cache:
        return _short_cache[video_id]
    import requests
    try:
        r = requests.head(f"https://www.youtube.com/shorts/{video_id}", allow_redirects=False, timeout=6,
                          headers=_UA, cookies={"CONSENT": "YES+1"})
        result = r.status_code == 200
    except Exception:
        return False                                   # unknown: don't cache, try again later
    _short_cache[video_id] = result
    return result


def drop_shorts(cands: list[dict]) -> list[dict]:
    """Remove Shorts from a candidate list (checked in parallel, results cached)."""
    from concurrent.futures import ThreadPoolExecutor
    todo = [c for c in cands if not c.get("is_short")]
    with ThreadPoolExecutor(max_workers=8) as ex:
        flags = list(ex.map(lambda c: is_short(c["id"]), todo))
    return [c for c, f in zip(todo, flags) if not f]


def _ytdlp_list(url: str, limit: int) -> list[dict]:
    """Backup YouTube lookup through yt-dlp (it keeps up with YouTube's changes). Flat listing = fast;
    'approximate_date' turns '3 days ago' into a date. [] if yt-dlp isn't installed or it fails."""
    try:
        import yt_dlp
    except ImportError:
        return []
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": "in_playlist",
            "playlistend": limit, "noprogress": True, "socket_timeout": 10,
            "extractor_args": {"youtubetab": {"approximate_date": [""]}}}
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=False) or {}
    except Exception as e:
        print(f"[Taste] yt-dlp lookup failed ({url[:70]}): {str(e)[:120]}")
        return []
    out = []
    for e in (info.get("entries") or [])[:limit]:
        if not e or not e.get("id") or len(str(e.get("id"))) != 11:
            continue
        ts = e.get("timestamp") or e.get("release_timestamp")
        if not ts and e.get("upload_date"):
            try:
                ts = datetime.datetime.strptime(e["upload_date"], "%Y%m%d").replace(tzinfo=datetime.timezone.utc).timestamp()
            except Exception:
                ts = None
        out.append({"id": e["id"], "title": e.get("title") or "",
                    "channel": e.get("channel") or e.get("uploader") or info.get("channel") or info.get("uploader") or "",
                    "duration": e.get("duration") or 0, "views": e.get("view_count") or 0,
                    "description": re.sub(r"\s+", " ", e.get("description") or "")[:400], "timestamp": ts,
                    "url": f"https://www.youtube.com/watch?v={e['id']}"})
    return out


def latest_uploads(channel_id: str, limit: int = 3, channel_url: str = "") -> list[dict]:
    """A channel's newest uploads: YouTube's RSS feed, or yt-dlp when the feed is blocked/empty."""
    out = _rss_uploads(channel_id, limit) if channel_id else []
    if out:
        return out
    base = f"https://www.youtube.com/channel/{channel_id}" if channel_id else channel_url.rstrip("/")
    if not base:
        return []
    res = []
    for i, e in enumerate(_ytdlp_list(base + "/videos", limit)):
        ts = e.get("timestamp")
        res.append({"id": e["id"], "title": e["title"], "description": e["description"], "url": e["url"],
                    "published": (datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).isoformat() if ts else ""),
                    "order": i, "is_short": bool(e["duration"]) and e["duration"] < 120})
    return res


def _rss_uploads(channel_id: str, limit: int = 3) -> list[dict]:
    import requests
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
          "media": "http://search.yahoo.com/mrss/"}
    try:
        xml = requests.get("https://www.youtube.com/feeds/videos.xml", timeout=8, headers=_UA,
                           params={"channel_id": channel_id}).text
        root = ET.fromstring(xml)
    except Exception:
        return []
    out = []
    for e in root.findall("a:entry", ns)[:limit]:
        vid = e.findtext("yt:videoId", default="", namespaces=ns)
        desc = e.findtext("media:group/media:description", default="", namespaces=ns)
        out.append({"id": vid, "title": e.findtext("a:title", default="", namespaces=ns),
                    "published": e.findtext("a:published", default="", namespaces=ns),
                    "description": re.sub(r"\s+", " ", desc)[:400],
                    "url": f"https://www.youtube.com/watch?v={vid}",
                    "is_short": "#shorts" in (desc + e.findtext('a:title', default='', namespaces=ns)).lower()})
    return out


# ── the background update ────────────────────────────────────────────────────
def _search_of(url: str) -> str:
    import urllib.parse
    sq = re.search(r"youtube\.com/results\?(?:.*&)?search_query=([^&#]+)", url or "")
    return urllib.parse.unquote_plus(sq.group(1)).strip().lower()[:100] if sq else ""


def reconcile(data: dict, force: bool = False) -> int:
    """Nov 8: "if you delete a search history it deletes his memory of that search too". Anything Jarvis kept from
    browser history (videos, YouTube searches, sites) that's no longer in ANY browser's history was deleted by them,
    so it's forgotten here too. Only when every history file could be read (a locked file isn't a deletion), and at
    most every 30 minutes unless forced (the browser extension says something was just deleted)."""
    now = time.time()
    if not force and now - float(data.get("reconciled_at") or 0) < 1800:
        return 0
    if not history_files() and not firefox_files():
        return 0
    rows = read_history(_to_webkit(now - (LOOKBACK_DAYS + 2) * 86400))
    if not READ_OK[0]:
        return 0
    data["reconciled_at"] = now
    vids, searches, sites = set(), set(), Counter()
    for url, _t, _vt in rows:
        m = _VID.search(url or "")
        if m:
            vids.add(m.group(1))
            continue
        q = _search_of(url)
        if q:
            searches.add(q)
            continue
        d = _domain(url)
        if d:
            sites[d] += 1
    gone = 0
    for vid in [k for k in data.get("videos", {}) if k not in vids]:
        t = data["videos"].pop(vid).get("title")
        if t:
            data.setdefault("forgot_titles", []).append(t)       # also taken out of the channel notes
        gone += 1
    for vid in [k for k in data.get("shorts_seen", {}) if k not in vids]:
        data["shorts_seen"].pop(vid)
    for q in [k for k in data.get("searches", {}) if k not in searches]:
        data["searches"].pop(q)
        gone += 1
    for d, s in list(data.get("sites", {}).items()):
        if d not in sites:
            data["sites"].pop(d)
            gone += 1
        elif s.get("visits", 0) > sites[d]:
            s["visits"] = sites[d]
    if gone:
        print(f"[Taste] 🧽 forgot {gone} thing(s) you deleted from your browser history")
    return gone


def forget_urls(urls: list, everything: bool = False) -> int:
    """The browser extension saw history being deleted: forget those videos / searches right away, then check the
    rest against what's left (and redo the profile) in the background."""
    with _lock:
        data = load()
        gone = 0
        for u in urls or []:
            m = _VID.search(u or "")
            v = data.get("videos", {}).pop(m.group(1), None) if m else None
            if v is not None:
                gone += 1
                if v.get("title"):
                    data.setdefault("forgot_titles", []).append(v["title"])
            if m:
                data.get("shorts_seen", {}).pop(m.group(1), None)
            q = _search_of(u)
            if q and data.get("searches", {}).pop(q, None) is not None:
                gone += 1
        save(data)

    def later():
        time.sleep(8)                                   # the browser writes the deletion to disk first
        with _lock:
            d = load()
            n = reconcile(d, force=True)
            save(d)
        if gone or n or everything:
            try:
                update(max_lookups=0)                   # recount channels, rewrite the profile and notes
            except Exception as e:
                print(f"[Taste] update after forgetting failed: {e}")
    threading.Thread(target=later, daemon=True, name="taste-forget").start()
    return gone


def update(max_lookups: int = 60) -> dict:
    """Read new history, refresh channel stats, write the vault. Safe to call repeatedly."""
    with _lock:
        data = load()
        now = time.time()
        floor = _to_webkit(now - LOOKBACK_DAYS * 86400)
        since = max(int(data.get("last_visit") or 0), floor)
        rows = read_history(since)
        reconcile(data)                                  # forget what they deleted from their history
        _clean_old_picks(data)
        _clean_music_plays(data)
        videos, sites = data.setdefault("videos", {}), data.setdefault("sites", {})
        for url, title, vt in rows:
            data["last_visit"] = max(int(data.get("last_visit") or 0), int(vt))
            m = _VID.search(url or "")
            when = _from_webkit(vt)
            if m and "/shorts/" in (url or ""):
                data.setdefault("shorts_seen", {})[m.group(1)] = when      # Shorts don't shape your taste
                videos.pop(m.group(1), None)
                continue
            if m and _is_pick_visit(data, m.group(1), when):
                continue                                                    # his own pick, not your choice
            if m and "music.youtube.com" in (url or ""):
                continue                    # a song on YouTube Music isn't a video they watched (Nov 8: picks were all music)
            if m:
                v = videos.setdefault(m.group(1), {"title": re.sub(r"\s*-\s*YouTube$", "", title or "").strip(),
                                                   "views": 0, "last": 0})
                v["views"] += 1
                v["last"] = max(v["last"], when)
                if title and not v.get("title"):
                    v["title"] = re.sub(r"\s*-\s*YouTube$", "", title).strip()
                continue
            sq = re.search(r"youtube\.com/results\?(?:.*&)?search_query=([^&#]+)", url or "")
            if sq:
                import urllib.parse
                q = urllib.parse.unquote_plus(sq.group(1)).strip().lower()[:100]
                if q:
                    e = data.setdefault("searches", {}).setdefault(q, {"n": 0, "last": 0})
                    e["n"] += 1
                    e["last"] = max(e["last"], when)
                continue
            d = _domain(url)
            if d and d not in _SKIP_SITES and not d.endswith(".local"):
                s = sites.setdefault(d, {"visits": 0, "last": 0})
                s["visits"] += 1
                s["last"] = max(s["last"], when)
        # forget things older than the look-back window
        cutoff = now - LOOKBACK_DAYS * 86400
        for k in [k for k, v in videos.items() if v["last"] < cutoff]:
            videos.pop(k)
        for k in [k for k, v in sites.items() if v["last"] < cutoff]:
            sites.pop(k)
        searches = data.setdefault("searches", {})
        for k in [k for k, v in searches.items() if v["last"] < cutoff]:
            searches.pop(k)
        # videos opened from a normal link can still be Shorts: check (cached) and drop them
        for k in [k for k, v in videos.items() if "short" not in v][:80]:
            videos[k]["short"] = is_short(k)
        for k in [k for k, v in videos.items() if v.get("short")]:
            videos.pop(k)
        cut = now - LOOKBACK_DAYS * 86400
        data["shorts_seen"] = {k: t for k, t in data.get("shorts_seen", {}).items() if t > cut}
        # who made each video (a few lookups per run, newest first)
        todo = sorted((k for k, v in videos.items() if "channel" not in v), key=lambda k: -videos[k]["last"])
        for vid in todo[:max_lookups]:
            info = _oembed(vid)
            videos[vid]["channel"] = (info or {}).get("channel") or ""
            videos[vid]["channel_url"] = (info or {}).get("channel_url") or ""
            if info and info.get("title"):
                videos[vid]["title"] = info["title"]
        # channel scores: distinct videos watched, recent ones count more
        chans = data.setdefault("channels", {})
        score, count, last = defaultdict(float), Counter(), {}
        for vid, v in videos.items():
            c = v.get("channel")
            if not c:
                continue
            age_days = (now - v["last"]) / 86400
            score[c] += 1.0 if age_days < 7 else 0.6 if age_days < 14 else 0.3
            count[c] += 1
            last[c] = max(last.get(c, 0), v["last"])
            chans.setdefault(c, {})["url"] = v.get("channel_url") or chans.get(c, {}).get("url", "")
        liked = data.get("liked_channels") or {}
        for c in list(chans):
            if c not in score:
                if c not in liked:
                    chans.pop(c)
                continue
            chans[c].update({"score": round(score[c], 2), "raw": round(score[c], 2), "videos": count[c], "last": last[c]})
        _apply_liked(data)
        # channel ids for the top few (needed for "new video" checks)
        for c in sorted(chans, key=lambda c: -chans[c]["score"])[:15]:
            if not chans[c].get("id") and chans[c].get("url"):
                chans[c]["id"] = _channel_id(chans[c]["url"]) or ""
        data["music"] = _spotify_taste() or data.get("music") or {}
        data["updated"] = datetime.datetime.now().isoformat(timespec="minutes")
        save(data)
    try:
        prof = analyze_interests(data)
        if prof:
            with _lock:
                data = load()
                data["profile"] = prof
                save(data)
    except Exception as e:
        print(f"[Taste] interest analysis failed: {e}")
    try:
        write_vault(data)
    except Exception as e:
        print(f"[Taste] vault write failed: {e}")
    try:                                                 # Dec 2: new evidence -> what changed about him
        import understanding
        understanding.from_taste(data)
    except Exception as e:
        print(f"[Taste] understanding: {e}")
    print(f"[Taste] 🎯 profile updated: {len(rows)} new visits, {len(data['channels'])} channels")
    return data


# ── what you're into: topics, formats, hooks ────────────────────────────────
def _watch_lines(data: dict, n: int = 150) -> list[str]:
    now = time.time()
    vids = sorted(data.get("videos", {}).values(), key=lambda v: -v["last"])[:n]
    out = []
    for v in vids:
        if not v.get("title"):
            continue
        days = int((now - v["last"]) / 86400)
        rew = f", watched {v['views']}x" if v.get("views", 1) > 1 else ""
        out.append(f"- {v['title']} — {v.get('channel') or '?'} ({days}d ago{rew})")
    return out


def analyze_interests(data: dict, force: bool = False) -> dict | None:
    """Ask Claude (in the background, while idle) what the user is into — not just who they watch:
    topics, formats, what hooks them, current obsessions, what to avoid. Runs when there's enough new
    watching since the last look (or once a day)."""
    prof = data.get("profile") or {}
    nvid = len(data.get("videos", {}))
    fresh = time.time() - prof.get("at", 0) < 24 * 3600
    if not force and prof and fresh and nvid - prof.get("videos_seen", 0) < 12 and prof.get("search_queries"):
        return None
    lines = _watch_lines(data)
    if len(lines) < 8:
        return None
    searches = sorted(data.get("searches", {}).items(), key=lambda kv: -kv[1]["last"])[:40]
    # Dec 2 (understanding.py): compare, don't overwrite. The last profile goes in next to the new watching, and
    # it says what CHANGED ("dad rock is new this week"), which understanding.py keeps as a history.
    old = data.get("profile") or {}
    before = ""
    if old.get("topics"):
        when = datetime.datetime.fromtimestamp(old.get("at") or time.time()).strftime("%b %d")
        before = (f"\n\nWHAT YOU UNDERSTOOD BEFORE ({when}):\n- into: "
                  + ", ".join(f"{t['name']} ({t.get('weight', '?')}/10)" for t in old["topics"][:10])
                  + ("\n- lately obsessed with: " + ", ".join(old.get("current_obsessions") or [])
                     if old.get("current_obsessions") else ""))
    import claude_client as cc
    prof = cc.complete_json(
        "VIDEOS THE USER WATCHED (newest first; 'watched Nx' = rewatched, a strong signal):\n" + "\n".join(lines) +
        ("\n\nTHEIR RECENT YOUTUBE SEARCHES:\n" + "\n".join(f"- {q} ({e['n']}x)" for q, e in searches)
         if searches else "") + before,
        system=(
            "You analyse someone's YouTube watching to understand WHAT draws them in — not just which channels. "
            "Look past creators to the subject matter, the format, and the specific hooks in titles that make them "
            "click (stakes, challenges, 'I survived', money, building, chaos, mysteries, rankings, drama, tutorials, "
            "speedruns, story/lore, etc.). Weigh rewatches and searches heavily, and recent viewing more than old. "
            "Don't let one channel they binge swallow the whole profile: cover the full spread of what they watch.\n"
            "Return ONLY JSON: {\"topics\": [{\"name\": short, \"weight\": 1-10, \"examples\": [1-2 titles]}] (5-10), "
            "\"formats\": [short strings] (3-6), \"hooks\": [short phrases describing what makes them click] (3-6), "
            "\"current_obsessions\": [what they've been into in the last week] (0-4), "
            "\"avoid\": [things they seem to skip or not care about, only if clear] (0-3), "
            "\"search_queries\": [6-8 YouTube searches that would find NEW videos they'd love from creators they "
            "DON'T already watch — built from the topics and hooks, not channel names] , "
            "\"summary\": one or two sentences in plain English, written to the user ('You're into…'), "
            "\"changes\": [compared with WHAT YOU UNDERSTOOD BEFORE, if given: {\"what\": short topic name, "
            "\"how\": new|growing|fading|back|gone, \"note\": under 12 plain words with when}] (0-5, only real "
            "shifts in the watching itself; fewer videos on a topic is not 'gone' unless it really stopped; [] if no "
            "BEFORE)}"),
        max_tokens=3000)
    if not isinstance(prof, dict) or not prof.get("topics"):
        return None
    prof["at"] = time.time()
    prof["videos_seen"] = nvid
    print(f"[Taste] 🧠 interests: {', '.join(t['name'] for t in prof['topics'][:6])} | hooks: "
          f"{', '.join(prof.get('hooks', [])[:3])}")
    return prof


def interests_line(data: dict | None = None) -> str:
    prof = (data or load()).get("profile") or {}
    if not prof:
        return ""
    parts = []
    if prof.get("topics"):
        parts.append("Into: " + ", ".join(t["name"] for t in sorted(prof["topics"], key=lambda t: -t.get("weight", 0))[:7]))
    if prof.get("formats"):
        parts.append("Formats they like: " + ", ".join(prof["formats"][:4]))
    if prof.get("hooks"):
        parts.append("What hooks them: " + "; ".join(prof["hooks"][:4]))
    if prof.get("current_obsessions"):
        parts.append("Lately obsessed with: " + ", ".join(prof["current_obsessions"][:3]))
    if prof.get("avoid"):
        parts.append("Not into: " + ", ".join(prof["avoid"][:3]))
    a = (data or load()).get("avoid") or {}
    if a.get("topics") or a.get("channels"):
        parts.append("THEY TOLD YOU NEVER TO SUGGEST: " + ", ".join(a.get("topics", []) + a.get("channels", [])))
    return " | ".join(parts)


def rank_for_user(cands: list[dict], data: dict | None = None) -> dict | None:
    """Pick the candidate that best fits what hooks the user, with a short 'why you'd like it'."""
    if not cands:
        return None
    data = data or load()
    prof_line = interests_line(data)
    if not prof_line or len(cands) == 1:
        return cands[0]
    import claude_client as cc
    listing = "\n".join(f"{i}. \"{c['title']}\" — {c['channel']} ({c.get('age_hours', 0) // 24}d old"
                        f"{', ' + str(c['views']) + ' views' if c.get('views') else ''}; {c.get('source', '')}). "
                        f"{(c.get('description') or '')[:160]}" for i, c in enumerate(cands[:30]))
    recent = "\n".join(_watch_lines(data, 25))
    last = ", ".join((data.get("suggested_channels") or [])[-3:])
    try:
        j = cc.complete_json(
            f"THE USER: {prof_line}\n\nWHAT THEY'VE ACTUALLY WATCHED LATELY (newest first):\n{recent}\n\n"
            + (f"YOU RECENTLY SUGGESTED VIDEOS FROM: {last}\n\n" if last else "")
            + f"CANDIDATE VIDEOS:\n{listing}",
            system=("Pick the ONE video this person is most likely to click and enjoy right now. "
                    "Favour their CURRENT obsessions and highest-weight topics. A channel they watched only once is not a "
                    "favourite. Never pick anything they told you never to suggest. ""Judge by the "
                    "subjects, formats and hooks of what they've watched lately — not by which channel they binge "
                    "most. Vary it: avoid the creators you recently suggested unless nothing else fits; a fresh "
                    "video on a topic they love from a creator they don't watch yet is a great pick. Skip anything "
                    "that looks like a reupload of an old video (clip channels of creators they watch ARE favourites). "
                    "Return ONLY JSON: "
                    "{\"pick\": index, \"why\": \"under 15 words, what about it matches what hooks them\"}"),
            max_tokens=400)
        best = dict(cands[int(j["pick"])])
        best["why"] = str(j.get("why", ""))[:160]
        return best
    except Exception as e:
        print(f"[Taste] ranking failed ({e}); picking by their top interests instead")
        return _fallback_order(cands, data)[0]


def _fallback_order(cands: list[dict], data: dict) -> list[dict]:
    """No AI available: favour videos whose titles share words with their obsessions / top topics, then
    their most-watched creators."""
    prof = data.get("profile") or {}
    words = set()
    for t in (prof.get("current_obsessions") or []) + [x["name"] for x in prof.get("topics", [])
                                                        if x.get("weight", 0) >= 6]:
        words |= {w for w in re.findall(r"[a-z]{4,}", t.lower())}
    chans = data.get("channels", {})

    def score(c):
        title = c.get("title", "").lower()
        hits = sum(1 for w in words if w in title or w in c.get("channel", "").lower())
        return (hits, chans.get(c.get("channel", ""), {}).get("score", 0))
    return sorted(cands, key=score, reverse=True) or cands


def rank_top(cands: list[dict], data: dict | None = None, k: int = 5) -> list[dict]:
    """The k videos this person is most likely to enjoy, best first, all from different creators."""
    if not cands:
        return []
    data = data or load()
    prof_line = interests_line(data)
    if not prof_line or len(cands) <= 1:
        return cands[:k]
    import claude_client as cc
    listing = "\n".join(f"{i}. \"{c['title']}\" — {c['channel']} ({c.get('age_hours', 0) // 24}d old"
                        f"{', ' + str(c['views']) + ' views' if c.get('views') else ''}; {c.get('source', '')}). "
                        f"{(c.get('description') or '')[:140]}" for i, c in enumerate(cands[:30]))
    recent = "\n".join(_watch_lines(data, 25))
    try:
        j = cc.complete_json(
            f"THE USER: {prof_line}\n\nWHAT THEY'VE ACTUALLY WATCHED LATELY (newest first):\n{recent}\n\n"
            f"CANDIDATE VIDEOS:\n{listing}",
            system=(f"Pick the {k} videos this person is most likely to click and enjoy right now, best first. "
                    "Favour their CURRENT obsessions and highest-weight topics. A channel they watched only once is not a "
                    "favourite. Never pick anything they told you never to suggest. ""Judge "
                    "by the subjects, formats and hooks of what they've watched lately, not just which channel they "
                    "binge. Every pick from a DIFFERENT creator; mix favourites with fresh finds from creators they "
                    "don't watch yet. Skip obvious reuploads of old videos (clip channels they watch ARE favourites). "
                    "Return ONLY JSON: "
                    "{\"picks\": [{\"index\": n, \"why\": \"under 15 words\"}]}"),
            max_tokens=800)
        if isinstance(j, list):                           # sometimes the list comes back on its own
            j = {"picks": j}
        elif isinstance(j, dict) and not j.get("picks"):  # …or under another name ("videos", "top", …)
            j = {"picks": next((v for v in j.values() if isinstance(v, list) and v), [])}
        if isinstance(j, dict):
            j["picks"] = [p if isinstance(p, dict) else {"index": p} for p in j.get("picks") or []
                          if isinstance(p, (dict, int, str))]
        if not isinstance(j, dict) or not j.get("picks"):
            raise ValueError(f"no picks in the reply — got {type(j).__name__}: {str(j)[:120]!r}")
        out, seen = [], set()
        for p in (j or {}).get("picks", []):
            try:
                i = int(p.get("index", -1))
            except (TypeError, ValueError):
                continue
            if 0 <= i < len(cands) and i not in seen and creator(cands[i]["channel"]) not in \
                    {creator(x["channel"]) for x in out}:
                seen.add(i)
                out.append({**cands[i], "why": str(p.get("why", ""))[:160]})
        for c in cands:                                   # top up if the AI returned fewer
            if len(out) >= k:
                break
            if creator(c["channel"]) not in {creator(x["channel"]) for x in out}:
                out.append(c)
        return out[:k]
    except Exception as e:
        print(f"[Taste] ranking failed ({e}); picking by their top interests instead")
        out = []
        for c in _fallback_order(cands, data):
            if creator(c["channel"]) not in {creator(x["channel"]) for x in out}:
                out.append(c)
        return out[:k]


# ── a queue of picks kept ready, so "recommend me a video" answers instantly ──
READY_SIZE = 5
READY_MAX_AGE = 4 * 3600
_ready_lock = threading.Lock()
_refilling = threading.Event()


def _ready_list(data: dict) -> list[dict]:
    r = data.get("ready") or {}
    if time.time() - r.get("at", 0) > READY_MAX_AGE:
        return []
    watched = set(data.get("videos", {}))
    shown = set(data.get("suggested", []))
    return [v for v in r.get("videos", []) if v["id"] not in watched and v["id"] not in shown]


def ready_picks() -> list[dict]:
    return _ready_list(load())


def refill(force: bool = False):
    """Work out a fresh set of picks in the background (a few seconds of lookups + one AI call)."""
    if _refilling.is_set():
        return
    if not force and len(ready_picks()) >= 3:
        return
    _refilling.set()

    def run():
        try:
            picks = pick_suggestions(k=READY_SIZE)
            if picks:
                with _lock:
                    d = load()
                    d["ready"] = {"at": time.time(), "videos": picks}
                    save(d)
                print(f"[Taste] 📺 {len(picks)} picks ready: " + " | ".join(f"{p['channel']}: {p['title'][:40]}" for p in picks))
        except Exception as e:
            print(f"[Taste] couldn't line up picks: {e}")
        finally:
            _refilling.clear()
    threading.Thread(target=run, daemon=True, name="taste-refill").start()


def next_pick(exclude=()) -> dict | None:
    """The best ready pick (instant). Falls back to working one out now if the queue is empty."""
    with _ready_lock:
        picks = [v for v in ready_picks() if v["id"] not in set(exclude)]
        if picks:
            choice = picks[0]
            with _lock:
                d = load()
                r = d.get("ready") or {}
                r["videos"] = [v for v in r.get("videos", []) if v["id"] != choice["id"]]
                d["ready"] = r
                d["suggested_channels"] = (d.get("suggested_channels", []) + [choice["channel"]])[-10:]
                save(d)
            if len(picks) - 1 < 3:
                refill(force=True)                   # running low: line up more in the background
            return choice
    v = pick_suggestion(exclude)
    refill(force=True)
    return v


def _spotify_taste() -> dict:
    """Top / recent artists — needs the Spotify OK to include 'top' and 'recently played'."""
    try:
        from actions import spotify_control as sc
        if sc._sp is None:            # never pop up a Spotify sign-in from the background
            return {}
        sp = sc._sp
        top = sp.current_user_top_artists(limit=10, time_range="short_term").get("items", [])
        recent = sp.current_user_recently_played(limit=30).get("items", [])
        rec_artists = Counter(a["name"] for it in recent for a in (it.get("track") or {}).get("artists", [])[:1])
        return {"top_artists": [a["name"] for a in top],
                "genres": [g for g, _ in Counter(g for a in top for g in a.get("genres", [])).most_common(6)],
                "recent_artists": [a for a, _ in rec_artists.most_common(8)],
                "recent_tracks": list(dict.fromkeys(
                    f"{(it.get('track') or {}).get('name')} by {((it.get('track') or {}).get('artists') or [{}])[0].get('name')}"
                    for it in recent[:10]))}
    except Exception as e:
        print(f"[Taste] Spotify taste skipped: {str(e)[:120]}")
        return {}


# ── vault + context ──────────────────────────────────────────────────────────
def top_channels(data=None, n=8) -> list[str]:
    data = data or load()
    ch = data.get("channels", {})
    return sorted(ch, key=lambda c: -ch[c].get("score", 0))[:n]


def write_vault(data: dict):
    v = brain.vault()
    if not v:
        return
    brain.ensure_structure()
    with brain._lock:
        hubs = v / "Hubs"
        if not (hubs / "YouTube Channels.md").exists():
            (hubs / "YouTube Channels.md").write_text("# YouTube Channels\n\nPart of [[Profile]] · [[Websites]]\n",
                                                      encoding="utf-8")
        chdir = v / "YouTube" / "Channels"
        chdir.mkdir(parents=True, exist_ok=True)
    videos = data.get("videos", {})
    tops = top_channels(data, 15)
    for c in tops:
        info = data["channels"][c]
        recent = sorted((x for x in videos.values() if x.get("channel") == c), key=lambda x: -x["last"])[:8]
        title = brain._title(c)
        try:
            import brain_build
            il = brain_build.interest_line(c + " " + " ".join(x.get("title", "") for x in recent), 2)
        except Exception:
            il = ""
        body = [f"# {title}", "", "Type: [[YouTube Channels]] · [[YouTube]]"] + ([il] if il else []) + ["",
                f"- Channel: {info.get('url', '')}",
                f"- Watched {info['videos']} video(s) in the last {LOOKBACK_DAYS} days · score {info['score']}",
                f"- Last watched: {datetime.datetime.fromtimestamp(info['last']):%Y-%m-%d}", "", "## Recently watched"]
        body += [f"- {x['title']}" for x in recent]
        with brain._lock:
            existing = next(v.rglob(f"{title}.md"), None)
            path = existing if existing and "YouTube" in existing.parts else chdir / f"{title}.md"
            path.write_text("\n".join(body) + "\n", encoding="utf-8")
    forgot = set(data.get("forgot_titles") or [])
    if forgot:                                      # videos they deleted from their history: out of every channel note
        with brain._lock:
            for note in chdir.glob("*.md"):
                try:
                    rows = note.read_text(encoding="utf-8").split("\n")
                    keep = [r for r in rows if not (r.startswith("- ") and r[2:].strip() in forgot)]
                    if len(keep) < len(rows):
                        note.write_text("\n".join(keep), encoding="utf-8")
                except OSError:
                    continue
        data["forgot_titles"] = []
        try:
            with _lock:
                d = load()
                d["forgot_titles"] = []
                save(d)
        except Exception:
            pass
    music = data.get("music") or {}
    for a in (music.get("top_artists") or [])[:10]:
        brain.touch(a, "Music/Artists")
    sites = sorted(data.get("sites", {}).items(), key=lambda kv: -kv[1]["visits"])[:12]
    lines = ["# Profile", "", "What Jarvis has picked up about your taste (from your browser history and Spotify). "
             f"Updated {data.get('updated')}. Edit [[Jarvis Memory]] to correct him.", "",
             "Part of [[Jarvis Memory]] · [[YouTube Channels]] · [[Music]] · [[Websites]] · how it's changing: "
             "[[Lately]]", "",
             "## YouTube channels you watch most"]
    lines += [f"- [[{brain._title(c)}]] — {data['channels'][c]['videos']} videos" for c in tops[:10]]
    if music:
        lines += ["", "## Music"]
        if music.get("top_artists"):
            lines.append("- Top artists lately: " + ", ".join(f"[[{brain._title(a)}]]" for a in music["top_artists"][:8]))
        if music.get("genres"):
            lines.append("- Genres: " + ", ".join(music["genres"]))
        if music.get("recent_tracks"):
            lines.append("- Recently played: " + "; ".join(music["recent_tracks"][:6]))
    prof = data.get("profile") or {}
    if prof:
        lines += ["", "## What you're into", prof.get("summary", "")]
        seen_links = set()
        for t in sorted(prof.get("topics", []), key=lambda t: -t.get("weight", 0)):
            try:                                   # merge into the matching interest instead of a new topic note
                import brain_build
                link = brain_build.topic_to_interest(t["name"], t.get("examples", [])[:2])
            except Exception:
                link = brain.touch(t["name"], "Topics", "interest: " + "; ".join(t.get("examples", [])[:2]))
            if link in seen_links:
                continue
            seen_links.add(link)
            lines.append(f"- {link} — {t['name']} ({t.get('weight', '?')}/10)")
        if prof.get("formats"):
            lines += ["", "## Formats you like"] + [f"- {f}" for f in prof["formats"]]
        if prof.get("hooks"):
            lines += ["", "## What hooks you"] + [f"- {h}" for h in prof["hooks"]]
        if prof.get("current_obsessions"):
            lines += ["", "## Lately"] + [f"- {o}" for o in prof["current_obsessions"]]
        if prof.get("avoid"):
            lines += ["", "## Not really your thing"] + [f"- {a}" for a in prof["avoid"]]
    lines += ["", "## Sites you use most"]
    lines += [f"- {d} ({s['visits']} visits)" for d, s in sites]
    with brain._lock:
        (v / "Profile.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def context_line() -> str:
    """Short summary for Claude's context."""
    data = load()
    if not data.get("updated"):
        return ""
    parts = []
    tops = top_channels(data, 6)
    il = interests_line(data)
    if il:
        parts.append(il)
    if tops:
        parts.append("Watches on YouTube most: " + ", ".join(tops))
    m = data.get("music") or {}
    if m.get("top_artists"):
        parts.append("Top music artists lately: " + ", ".join(m["top_artists"][:6]))
    if m.get("genres"):
        parts.append("Music genres: " + ", ".join(m["genres"][:4]))
    if m.get("recent_tracks"):
        parts.append("Recently played: " + "; ".join(m["recent_tracks"][:4]))
    sites = sorted(data.get("sites", {}).items(), key=lambda kv: -kv[1]["visits"])[:5]
    if sites:
        parts.append("Uses most: " + ", ".join(d for d, _ in sites))
    return " | ".join(parts)


# ── suggestions ──────────────────────────────────────────────────────────────
def new_video_suggestion(max_age_hours: int = 72) -> dict | None:
    """Newest upload (not a Short, not already watched) from one of the user's top channels."""
    data = load()
    watched = set(data.get("videos", {}))
    shown = set(data.get("suggested", []))
    now = datetime.datetime.now(datetime.timezone.utc)
    cands = []
    for rank, c in enumerate(top_channels(data, 10)):
        cid = data["channels"][c].get("id")
        if not cid:
            continue
        for up in latest_uploads(cid, limit=4):
            if not up["id"] or up["id"] in watched or up["id"] in shown or up["is_short"]:
                continue
            try:
                pub = datetime.datetime.fromisoformat(up["published"].replace("Z", "+00:00"))
            except Exception:
                continue
            age_h = (now - pub).total_seconds() / 3600
            if age_h <= max_age_hours:
                cands.append({**up, "channel": c, "age_hours": round(age_h), "rank": rank})
    cands.sort(key=lambda c: (c["rank"], c["age_hours"]))
    return rank_for_user(drop_shorts(cands)[:30])


def mark_suggested(video_id: str):
    with _lock:
        data = load()
        data["suggested"] = (data.get("suggested", []) + [video_id])[-50:]
        save(data)


# ── idle loop ────────────────────────────────────────────────────────────────
def start(is_idle):
    def loop():
        time.sleep(90)                                   # let startup finish first
        last = 0.0
        while True:
            try:
                if time.time() - last > REFRESH_MINUTES * 60 and is_idle():
                    update()
                    last = time.time()
                if is_idle() and len(ready_picks()) < 3:
                    refill()
            except Exception as e:
                print(f"[Taste] ⚠️ {e}")
                last = time.time()
            time.sleep(20)
    threading.Thread(target=loop, daemon=True, name="taste").start()


_FAMILY_JUNK = re.compile(r"\b(clips?|live|vods?|shorts|highlights?|extras?|plus|tv|official|channel|"
                          r"gaming|games|music|archive|reuploads?|fan ?page|uncut|stream(?:s)?|\d+)\b", re.I)


def creator(channel: str) -> str:
    """'SomeCreator Clips' / 'SomeCreator Live' / 'SomeCreator' -> 'somecreator' (one creator, many accounts)."""
    k = _FAMILY_JUNK.sub(" ", channel or "")
    k = re.sub(r"[^a-z0-9]", "", k.lower())
    return k or re.sub(r"[^a-z0-9]", "", (channel or "").lower())


def _age_hours(text: str) -> float | None:
    """'3 days ago' / 'Streamed 2 weeks ago' -> hours."""
    m = re.search(r"(\d+)\s*(second|minute|hour|day|week|month|year)", text or "", re.I)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2).lower()
    return n * {"second": 1 / 3600, "minute": 1 / 60, "hour": 1, "day": 24, "week": 168,
                "month": 730, "year": 8760}[unit]


def _views(text: str) -> int:
    m = re.search(r"([\d.,]+)\s*([KMB]?)", (text or "").replace("\u00a0", " "), re.I)
    if not m:
        return 0
    try:
        n = float(m.group(1).replace(",", ""))
    except ValueError:
        return 0
    return int(n * {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[m.group(2).lower()])


def search_videos(query: str, limit: int = 12) -> list[dict]:
    """Recent (this month) normal videos for a YouTube search — title, channel, age, views, length."""
    import requests
    try:
        html = requests.get("https://www.youtube.com/results", timeout=10, headers=_UA, cookies={"CONSENT": "YES+1"},
                            params={"search_query": query, "sp": "EgQIBBAB"}).text   # type: video, uploaded this month
    except Exception as e:
        print(f"[Taste] search failed for {query!r}: {e}")
        return []
    dec, out, seen = json.JSONDecoder(), [], set()
    for m in re.finditer(r'"videoRenderer":', html):
        try:
            r, _ = dec.raw_decode(html, m.end())
        except Exception:
            continue
        vid = r.get("videoId")
        if not vid or vid in seen:
            continue
        seen.add(vid)
        txt = lambda k: (r.get(k) or {}).get("simpleText") or "".join(x.get("text", "") for x in (r.get(k) or {}).get("runs", []))
        length = txt("lengthText")
        if not length:                       # live now / upcoming
            continue
        parts = [int(x) for x in length.split(":") if x.isdigit()]
        secs = sum(v * 60 ** i for i, v in enumerate(reversed(parts)))
        if secs and secs < 120:              # Shorts-length
            continue
        age = _age_hours(txt("publishedTimeText"))
        snippet = " ".join(x.get("text", "") for sn in r.get("detailedMetadataSnippets", [])
                           for x in (sn.get("snippetText") or {}).get("runs", []))
        out.append({"id": vid, "title": txt("title"), "channel": txt("ownerText") or txt("longBylineText"),
                    "age_hours": round(age) if age is not None else 9999, "views": _views(txt("viewCountText")),
                    "length": length, "description": snippet[:300],
                    "url": f"https://www.youtube.com/watch?v={vid}", "source": f"search: {query}"})
        if len(out) >= limit:
            break
    if not out:                    # page couldn't be read: same search ("this month", videos) via yt-dlp
        url = "https://www.youtube.com/results?search_query=" + __import__("urllib.parse").parse.quote_plus(query) + "&sp=EgQIBBAB"
        for e in _ytdlp_list(url, limit):
            if e["duration"] and e["duration"] < 120:
                continue
            age = (time.time() - e["timestamp"]) / 3600 if e.get("timestamp") else 24 * 7   # filter = this month
            out.append({"id": e["id"], "title": e["title"], "channel": e["channel"], "age_hours": round(age),
                        "views": e["views"], "length": "", "description": e["description"][:300], "url": e["url"],
                        "source": f"search: {query}"})
    return out


def _recent_suggested_creators(data: dict, n: int = 3) -> list[str]:
    return [creator(c) for c in (data.get("suggested_channels") or [])[-n:]]


# ── things the user doesn't want suggested ────────────────────────────────────
_SEED_AVOID = {"channels": [], "topics": []}
_TOPIC_WORDS = {   # quick title filter for the obvious ones (the AI ranker also gets the whole list)
    "documentar": r"documentar|wildlife|\b4k uhd\b|planet earth|nature (?:doc|film)|national geographic",
    "ai-generated": r"\bai[- ](?:generated|voice|story|animated)\b|\(ai\)|\bai video\b",
    "medical": r"injection|fever|\bpatient|hospital|\bER\b|surgery|\bdoctor\b",
    # Nov 8 (a friend: "no music" was said, and music kept coming): music videos, songs, lyrics, mixes
    "music": r"official (?:music )?video|music video|\blyrics?\b|lyric video|\(audio\)|official audio|\bft\.|\bfeat\.|"
             r"\bvevo\b|\s-\s*topic\b|\bremix\b|\bslowed\b|\breverb\b|\bnightcore\b|\bsped up\b|\bplaylist\b|"
             r"\bsongs?\b|\bbeats?\b|\bmix\b|\balbum\b|\bep\b|\bsinging\b|\bcover\b|\bkaraoke\b|\bconcert\b|"
             r"\blive (?:performance|session)\b|\bphonk\b|\brap\b|\bdrill\b|\blofi\b|\blo-fi\b|\bmusic\b",
    "asmr": r"\basmr\b|tingl|whisper",
}
_STOPWORDS = set("no not any more videos video stuff things kind of the a an and or about with that this those these "
                 "please anymore ever again".split())


def avoid(data: dict | None = None) -> tuple[set, list]:
    """({creator keys never to suggest}, [topics never to suggest])."""
    a = (data or load()).get("avoid") or {}
    return {creator(c) for c in a.get("channels", [])}, list(a.get("topics", []))


def _ensure_avoid_seed(data: dict) -> bool:
    if data.get("avoid_seed_v1"):
        return False
    a = data.setdefault("avoid", {})
    for k, vals in _SEED_AVOID.items():
        a[k] = list(dict.fromkeys(a.get(k, []) + vals))
    data["avoid_seed_v1"] = True
    data["ready"] = {}                                     # re-pick the queue with the new rules
    return True


def _avoided(v: dict, chans: set, topics: list) -> bool:
    if creator(v.get("channel", "")) in chans:
        return True
    text = f"{v.get('title', '')} {v.get('channel', '')}"
    for t in topics:
        tl = t.lower()
        known = False
        for key, rx in _TOPIC_WORDS.items():
            if key in tl or (key == "music" and re.search(r"\b(?:songs?|music)\b", tl)):
                known = True
                if re.search(rx, text, re.I):
                    return True
        if not known:                       # any other kind they named ("no minecraft"): its own words in the title
            words = [w for w in re.findall(r"[a-z0-9']{3,}", tl) if w not in _STOPWORDS]
            if words and all(re.search(rf"\b{re.escape(w.rstrip('s'))}", text, re.I) for w in words[:3]):
                return True
    return False


def _find_channel(name: str) -> dict | None:
    """A channel by name: {title, id, url} (its @handle page first, then YouTube's channel search)."""
    import requests
    name = (name or "").strip().lstrip("@")
    if not name:
        return None
    handle = re.sub(r"[^\w.-]", "", name)
    if handle:
        url = f"https://www.youtube.com/@{handle}"
        cid = _channel_id(url)
        if cid:
            return {"title": name, "id": cid, "url": url}
    try:
        html = requests.get("https://www.youtube.com/results", headers=_UA, cookies={"CONSENT": "YES+1"}, timeout=10,
                            params={"search_query": name, "sp": "EgIQAg%3D%3D"}).text      # (channels only)
        for cid, title in re.findall(r'"channelRenderer":\{"channelId":"(UC[\w-]{22})".{0,400}?"title":\{"simpleText":"((?:[^"\\]|\\.)*)"',
                                     html)[:5]:
            return {"title": json.loads(f'"{title}"'), "id": cid, "url": f"https://www.youtube.com/channel/{cid}"}
    except Exception as e:
        print(f"[Taste] channel search failed: {e}")
    return None


def like_channel(channel: str) -> str:
    """'I like this channel' (in any words) — their videos get picked more, for good (Nov 8, asked)."""
    channel = (channel or "").strip()
    if not channel:
        return "Which channel? (If it's the one on screen, look at the screen first and pass its name.)"
    with _lock:
        d = load()
    known = next((c for c in d.get("channels", {}) if creator(c) == creator(channel)), None)
    info = None
    if known and (d["channels"][known].get("id") or d["channels"][known].get("url")):
        info = {"title": known, "id": d["channels"][known].get("id", ""), "url": d["channels"][known].get("url", "")}
    else:
        info = _find_channel(channel)
    if not info:
        return f"Couldn't find a YouTube channel called {channel}. How is it spelled?"
    with _lock:
        d = load()
        liked = d.setdefault("liked_channels", {})
        liked[info["title"]] = {"id": info["id"], "url": info["url"], "at": time.time()}
        a = d.setdefault("avoid", {})
        a["channels"] = [c for c in a.get("channels", []) if creator(c) != creator(info["title"])]
        _apply_liked(d)
        d["ready"] = {}                                    # re-pick with them in
        save(d)
    refill()
    return f"{info['title']}, then. More of theirs from now on."


def _apply_liked(data: dict):
    """Liked channels always count as channels you watch, near the top."""
    chans = data.setdefault("channels", {})
    for title, li in (data.get("liked_channels") or {}).items():
        c = chans.setdefault(title, {"videos": 0, "last": li.get("at", 0)})
        c["url"] = c.get("url") or li.get("url", "")
        c["id"] = c.get("id") or li.get("id", "")
        raw = c.get("raw", 0.0 if c.get("liked") else c.get("score", 0.0))
        c["raw"] = raw
        c["score"] = round(raw + 6.0, 2)                   # (never stacks: always from the plain score)
        c["liked"] = True


def dislike(channel: str = "", topic: str = "") -> str:
    """'Not that' — never suggest this channel (and/or this kind of video) again."""
    with _lock:
        d = load()
        a = d.setdefault("avoid", {})
        done = []
        if channel:
            a["channels"] = list(dict.fromkeys(a.get("channels", []) + [channel]))
            done.append(channel)
        if topic:
            a["topics"] = list(dict.fromkeys(a.get("topics", []) + [topic.strip()]))
            done.append(topic.strip())
        chans, topics = avoid(d)
        r = d.get("ready") or {}
        r["videos"] = [v for v in r.get("videos", []) if not _avoided(v, chans, topics)]
        d["ready"] = r
        save(d)
    refill()
    return "Won't suggest " + " or ".join(done) + " again." if done else "Nothing to change."


def pick_suggestion(exclude=()) -> dict | None:
    picks = pick_suggestions(exclude, k=1)
    return picks[0] if picks else None


def pick_suggestions(exclude=(), k: int = 1) -> list[dict]:
    """Something to watch right now, picked from the WHOLE spread of what you watch:
    - recent uploads (≤ 2 weeks) from channels you watch — every channel, not just the top one;
    - fresh videos (this month) found by searching your topics / hooks / recent searches, from creators
      you may not know yet;
    then Claude picks the one that best fits what you've actually been watching lately.
    Each creator counts once however many accounts they post from (Creator / Creator Clips…), and
    whoever was suggested last time is pushed down so it isn't the same creator every time."""
    from concurrent.futures import ThreadPoolExecutor
    data = load()
    if _ensure_avoid_seed(data):
        with _lock:
            d = load()
            _ensure_avoid_seed(d)
            save(d)
    bad_chans, bad_topics = avoid(data)
    watched = set(data.get("videos", {}))
    skip = set(data.get("suggested", [])) | set(exclude)
    now = datetime.datetime.now(datetime.timezone.utc)
    chans = data.get("channels", {})
    # channels: group by creator, best account wins; dampen bingeing so one creator can't drown the rest
    fams: dict[str, tuple[float, str]] = {}
    for c, info in chans.items():
        if not info.get("id"):
            continue
        f = creator(c)
        fams[f] = (fams.get(f, (0, ""))[0] + info.get("score", 0), fams.get(f, (0, c))[1])
    chan_list = [c for c in sorted(chans, key=lambda c: -chans[c].get("score", 0))
                 if (chans[c].get("id") or chans[c].get("url")) and creator(c) not in bad_chans][:20]
    with ThreadPoolExecutor(max_workers=10) as ex:
        uploads = dict(zip(chan_list, ex.map(lambda c: latest_uploads(chans[c].get("id", ""), limit=5,
                                                                      channel_url=chans[c].get("url", "")), chan_list)))
        prof = data.get("profile") or {}
        queries = list(prof.get("search_queries") or [])[:6]
        if not queries:
            queries = [t["name"] for t in sorted(prof.get("topics", []), key=lambda t: -t.get("weight", 0))[:5]]
        queries += [q for q, _ in sorted(data.get("searches", {}).items(), key=lambda kv: -kv[1]["last"])[:2]]
        found = list(ex.map(search_videos, list(dict.fromkeys(queries))[:8]))
    recent_creators = _recent_suggested_creators(data)
    pool: list[tuple[float, dict]] = []
    for c, ups in uploads.items():
        fam_score = (fams.get(creator(c)) or (chans[c].get("score", 1), c))[0]
        for up in ups:
            if not up["id"] or up["id"] in watched or up["id"] in skip or up["is_short"]:
                continue
            try:
                pub = datetime.datetime.fromisoformat(up["published"].replace("Z", "+00:00"))
                age_days = (now - pub).total_seconds() / 86400
            except Exception:
                if "order" not in up:
                    continue
                age_days = 3 + 4 * up["order"]           # date unknown (yt-dlp): newest first, assume recent-ish
            if age_days > 14:
                continue
            score = (1 + fam_score) ** 0.5 / (1 + age_days / 4)
            if creator(c) in recent_creators:
                score *= 0.35
            if fam_score < 1.5:
                score *= 0.6                                 # a channel they watched once isn't a favourite
            pool.append((score, {**up, "channel": c, "age_hours": round(age_days * 24), "source": "a channel you watch"}))
    known = {creator(c) for c in chans}
    for res in found:
        for v in res:
            if v["id"] in watched or v["id"] in skip or v["age_hours"] > 24 * 31 or not v["channel"]:
                continue
            score = 1.0 / (1 + v["age_hours"] / 24 / 7) * (1.2 if v["views"] > 50_000 else 1.0)
            if creator(v["channel"]) in recent_creators:
                score *= 0.35
            if creator(v["channel"]) in known:
                v["source"] = "a channel you watch"
            pool.append((score, v))
    n_up, n_found = sum(len(u) for u in uploads.values()), sum(len(r) for r in found)
    print(f"[Taste] 🔎 looked at {n_up} uploads from {len(chan_list)} channels + {n_found} search results")
    if not pool:
        if not n_up and not n_found:
            print("[Taste] ⚠️ YouTube lookups returned nothing (blocked, or yt-dlp missing/outdated)")
        return []
    pool = [p for p in pool if not _avoided(p[1], bad_chans, bad_topics)]
    if not pool:
        return []
    pool.sort(key=lambda p: -p[0])
    # at most 2 per creator, so the shortlist covers the spread of what you watch
    # ...and a mix: up to 18 from channels you watch, up to 12 new finds from your interests
    per, ids, mine, new = Counter(), set(), [], []
    for _, v in pool:
        f = creator(v["channel"])
        if per[f] >= 2 or v["id"] in ids:
            continue
        bucket = mine if v.get("source") == "a channel you watch" else new
        if len(bucket) >= (24 if bucket is mine else 16):
            continue
        per[f] += 1
        ids.add(v["id"])
        bucket.append(v)
    mine, new = drop_shorts(mine)[:18], drop_shorts(new)[:12]
    short = [x for pair in zip(mine, new) for x in pair] + mine[len(new):] + new[len(mine):]
    print(f"[Taste] 🎬 picking from {len(mine)} uploads by channels you watch + {len(new)} new finds")
    if k == 1:
        best = rank_for_user(short, data)
        if best:
            with _lock:
                d = load()
                d["suggested_channels"] = (d.get("suggested_channels", []) + [best["channel"]])[-10:]
                save(d)
        return [best] if best else []
    return rank_top(short, data, k)


def pitch(video: dict) -> str:
    """One or two spoken sentences: who, what it is, and 'want me to put it on?'."""
    age = video.get("age_hours", 0)
    when = "today" if age < 24 else "yesterday" if age < 48 else f"{age // 24} days ago"
    try:
        import claude_client as cc
        text = cc.complete(
            f"Channel: {video['channel']} ("
            + ("one the user already watches" if video.get("source", "a channel you watch") == "a channel you watch"
               else "a creator they haven't watched yet — found because it fits what they like")
            + f"). Posted {when}. Title: {video['title']}. "
            f"Description: {video.get('description', '')[:400]}"
            + (f"\nWhy it suits them: {video['why']}" if video.get("why") else ""),
            system=("You are J.A.R.V.I.S., a calm British butler AI, suggesting one YouTube video to the user. "
                    "In at most 40 spoken words: who made it, the title (shortened if long), what it seems to be "
                    "about in a few words of your own — and if a reason it suits them is given, work that in briefly "
                    "(e.g. 'right up your alley: …') — then end with one short question offering to put it on. "
                    "Dry wit welcome. No emoji, no markdown, never say 'Jarvis', 'sir' at most once."),
            max_tokens=120).strip()
        if text:
            return text
    except Exception as e:
        print(f"[Taste] pitch failed: {e}")
    return f"{video['channel']} posted \"{video['title']}\" {when}. Put it on?"
