"""Brain builder — turns Jarvis's second brain from a few lonely stars into a connected map.

What it does (in the background, while Jarvis is idle — first run ~2 minutes after he starts, then once a day):

1. INTERESTS. A hub note per real interest (Roblox, Minecraft, Chess, AI & Claude, Horror…) in
   Interests/. Every other note gets an "Interests:" line linking it to the one or two it belongs to, so the
   graph forms one colourful cluster per interest instead of one blob per *type* of thing.
2. CLEAN-UP. The taste profile used to invent a new topic name every run ("Chess tips",
   "Chess tips and tactics", "Chess tactics"…). Those get merged into the matching interest. Junk
   notes from misheard commands (named after half-heard words) and duplicates ("Spotify app" -> Spotify) are merged
   or moved to _Archive/ — nothing is ever deleted, and links to them are rewritten.
3. BACKFILL from what he can already see on this PC:
   • Spotify — your playlists and Liked Songs: a note per song (-> its artists and playlists), per artist
     (-> genres), per genre (-> Music).
   • Steam — every game you've played, with playtime.
   • YouTube — videos from your browser history (-> channel -> interests), plus the sites you use most.
4. GRAPH VIEW. Obsidian's graph hides the daily log, the self-review and the archive (they tied everything into
   one ball), and colours notes by interest.

Only ever writes inside the vault. Existing notes are only ever ADDED to (an "Interests:" / "By:" line) — your
own writing in them is never touched.
"""
import datetime
import json
import re
import shutil
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

import brain

VERSION = 1
BASE_DIR = Path(__file__).resolve().parent
STATE = BASE_DIR / "config" / "brain_build.json"
ARTISTS_PER_RUN = 60                                       # one-at-a-time artist lookups per rebuild
_run_lock = threading.Lock()

# name, colour, keyword patterns (case-insensitive; matched on the note's name + what's in it)
INTERESTS = [
    ("Roblox", "#ff5c5c", [r"roblox", r"blox ?fruits?", r"adopt me", r"brainrot", r"robux", r"\bobby\b", r"bedwars"]),
    ("Minecraft", "#5ee05e", [r"minecraft", r"\bsmp\b", r"redstone", r"hypixel", r"\bmc\b", r"creeper", r"nether"]),
    ("Chess", "#f2f2f2", [r"chess", r"checkmate", r"gambit", r"gotham ?chess", r"magnus", r"hikaru", r"stockfish",
                          r"\bpawn"]),
    ("AI & Claude", "#c79bff", [r"\bai\b", r"claude", r"chat ?gpt", r"openai", r"anthropic", r"\bgpt", r"\bllm",
                                r"artificial intelligence", r"gemini", r"\bagents?\b"]),
    ("Jarvis & coding", "#4fd1ff", [r"jarvis", r"coding", r"\bcode\b", r"python", r"programming", r"speech recognition",
                                    r"speech-to-text", r"roblox studio", r"\blua\b", r"\bscripts?\b", r"github",
                                    r"developer", r"\bdev\b", r"blender"]),
    ("Horror & creepy stories", "#ff8a3d", [r"horror", r"creepy", r"eerie", r"scary", r"\bfnaf\b", r"haunted",
                                            r"backrooms", r"nightmare", r"\bghosts?\b"]),
    ("Gaming", "#3dffb0", [r"roguelike", r"\bindie\b", r"sandbox", r"\bsteam\b", r"fortnite", r"\bgames?\b", r"gaming",
                           r"speedrun", r"playthrough", r"\bdemo\b", r"epic games", r"valorant", r"\bcs2\b", r"\bgta\b",
                           r"rocket league", r"apex", r"overwatch"]),
    ("Streamers & creators", "#ffd23d", [r"streamers?", r"pranks?", r"social experiment", r"\breacts?\b", r"twitch",
                                         r"trolling", r"mr ?beast", r"creators?", r"stunts?", r"\bclips\b"]),
    ("Money & challenges", "#9be15d", [r"money", r"\$\d", r"billion", r"million", r"get[- ]rich", r"empire",
                                       r"economy", r"\brich\b", r"\bbroke\b", r"challenge"]),
    ("Science, space & nature", "#5ea8ff", [r"science", r"\bspace\b", r"nature", r"wildlife", r"documentar",
                                            r"what if", r"thought experiment", r"planet", r"ocean", r"animals?",
                                            r"physics", r"universe", r"\bearth\b"]),
    ("Internet culture & Discord", "#8c9eff", [r"discord", r"scams?", r"\bhack", r"internet", r"memes?", r"tiktok",
                                               r"\bviral\b", r"online"]),
    ("Cozy & relaxing", "#ffb3d9", [r"cozy", r"calm", r"relax", r"peaceful", r"no[- ]commentary", r"longplay",
                                    r"\bsleep", r"\bchill", r"ambient", r"\bstudy\b", r"asmr"]),
    ("Movies & film", "#ff6b8b", [r"\bfilms?\b", r"movies?", r"marvel", r"cinematic", r"trailer", r"cinema", r"netflix"]),
    ("Music", "#b98cff", [r"music", r"\bsongs?\b", r"soundtrack", r"playlist", r"album", r"\blofi\b", r"\bbeats\b",
                          r"remix", r"slowed", r"reverb", r"spotify", r"instrumental", r"\bost\b", r"\bartist",
                          r"\bgenres?\b"]),
    ("School", "#9aa7b4", [r"school", r"homework", r"\bmath", r"quizlet", r"classroom", r"canvas", r"khan academy",
                           r"\bschoology\b", r"\bgrades?\b"]),
    ("PC & setup", "#8be9fd", [r"volume", r"bluetooth", r"monitors?", r"airpods", r"screen capture", r"\bpower\b",
                               r"\brestart", r"media control", r"malwarebytes", r"wallpaper engine", r"nvidia",
                               r"headphones?", r"\bmic\b", r"microphone", r"\bgpu\b", r"\bpc\b", r"keyboard",
                               r"windows", r"\bbrowser\b"]),
]
NAMES = [n for n, _, _ in INTERESTS]
COLOURS = {n: c for n, c, _ in INTERESTS}
_RX = {n: re.compile("|".join(f"(?:{p})" for p in pats), re.I) for n, _, pats in INTERESTS}
RELATED = {"Roblox": ["Gaming"], "Minecraft": ["Gaming"], "Chess": ["Gaming"],
           "Horror & creepy stories": ["Gaming", "Movies & film"], "Streamers & creators": ["Gaming"],
           "Jarvis & coding": ["AI & Claude", "PC & setup"], "AI & Claude": ["Jarvis & coding"],
           "Cozy & relaxing": ["Music"], "Money & challenges": ["Streamers & creators"]}

SKIP_DIRS = {"Daily", "Review", "Hubs", "Interests", "_Archive", ".obsidian", ".trash"}
ROOT_KEEP = {"Jarvis Memory", "Profile", "Welcome"}

# misheard / duplicate app & game notes from before open_app names were checked
MERGE = {}
JUNK = {"untitled"}


# ── small helpers ──────────────────────────────────────────────────────────────
def interests_for(text: str, k: int = 2, extra: list | None = None) -> list[str]:
    """The interests a piece of text belongs to, best first (max k)."""
    text = text or ""
    hits = Counter({n: len(_RX[n].findall(text)) for n in NAMES})
    out = [n for n, c in hits.most_common() if c > 0]
    for e in extra or []:
        if e not in out:
            out.append(e)
    return out[:k]


def interest_line(text: str, k: int = 2, extra: list | None = None) -> str:
    """'Interests: [[A]] · [[B]]' (or '' if nothing fits)."""
    names = interests_for(text, k, extra)
    return ("Interests: " + " · ".join(f"[[{n}]]" for n in names)) if names else ""


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(d: dict):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"[BrainBuild] couldn't save state: {e}")


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def _write(p: Path, text: str):
    with brain._lock:
        p.parent.mkdir(parents=True, exist_ok=True)
        brain._safe_write(p, text)                       # (b347: a shutdown mid-save can't blank a note)


class Index:
    """lower-case title -> path of every note (archive / settings excluded)."""

    def __init__(self, v: Path):
        self.v = v
        self.by = {}
        for p in v.rglob("*.md"):
            rel = p.relative_to(v)
            if rel.parts[0] in ("_Archive", ".obsidian", ".trash"):
                continue
            self.by.setdefault(p.stem.lower(), p)

    def get(self, title: str):
        return self.by.get(title.lower())

    def add(self, p: Path):
        self.by[p.stem.lower()] = p

    def drop(self, p: Path):
        if self.by.get(p.stem.lower()) == p:
            self.by.pop(p.stem.lower())


def _ensure(idx: Index, folder: str, name: str, type_line: str, lines: list[str], suffix: str = "") -> str:
    """Make sure a note exists and has these 'Key: value' lines (replacing a line with the same key, adding the
    rest under the Type line). Never removes anything else. Returns the note's title (for [[links]])."""
    title = brain._title(name)
    if not title or title == "Untitled":
        return ""
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)", title, re.I):   # names Windows won't allow as files
        title += " _"
    p = idx.get(title)
    if p is not None and suffix and p.parent.relative_to(idx.v).as_posix() != folder:
        # the name is taken by a different kind of note ("Coldplay" the artist vs a song called "Coldplay")
        title = f"{title} ({suffix})"
        p = idx.get(title)
    if p is None:
        p = idx.v / folder / f"{title}.md"
    try:
        _apply(idx, p, title, type_line, lines)
    except OSError as e:                                   # one odd name must never stop the whole build
        print(f"[BrainBuild] skipped '{title}': {e}")
        return ""
    return title


def _apply(idx: Index, p: Path, title: str, type_line: str, lines: list[str]):
    """Add / update 'Key: value' lines in note p (created if missing)."""
    text = _read(p) if p.exists() else f"# {title}\n\n{type_line}\n"
    rows = text.split("\n")
    changed = not p.exists()
    t_at = next((i for i, r in enumerate(rows) if r.startswith("Type:")), None)
    if t_at is None:
        t_at = next((i for i, r in enumerate(rows) if r.startswith("# ")), -1)
        rows.insert(t_at + 1, "")
        rows.insert(t_at + 2, type_line)
        t_at += 2
        changed = True
    insert_at = t_at + 1
    for ln in lines:
        if not ln:
            continue
        key = ln.split(":", 1)[0] + ":"
        at = next((i for i, r in enumerate(rows) if r.startswith(key)), None)
        if at is not None:
            if rows[at] != ln:
                rows[at] = ln
                changed = True
        else:
            rows.insert(insert_at, ln)
            insert_at += 1
            changed = True
    if changed:
        _write(p, "\n".join(rows).rstrip("\n") + "\n")
        idx.add(p)


def _links(names, cap: int = 6) -> str:
    seen = []
    for n in names:
        if n and n not in seen:
            seen.append(n)
    return " · ".join(f"[[{n}]]" for n in seen[:cap])


# ── 1. clean-up ────────────────────────────────────────────────────────────────
def _archive(v: Path, p: Path, idx: Index):
    dest = v / "_Archive" / p.relative_to(v)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest = dest.with_name(f"{dest.stem} ({int(time.time())}){dest.suffix}")
    with brain._lock:
        shutil.move(str(p), str(dest))
    idx.drop(p)


def _mention_lines(text: str) -> list[str]:
    return [r for r in text.split("\n") if r.startswith("- ")]


def cleanup(v: Path, idx: Index, report: dict) -> dict:
    """Merge duplicates / junk / one-off topic names. Returns {old title: new title or None (unlink)}."""
    renames = {}
    for folder in ("Apps", "Games"):
        for p in sorted((v / folder).glob("*.md")) if (v / folder).exists() else []:
            low = p.stem.lower()
            target = MERGE.get(low)
            if not target and low.endswith(" on steam"):
                target = brain._title(p.stem[:-9])
            if low in JUNK or (re.match(r"(a|an) ", low) and re.search(r"random|scan|game|song|video", low)):
                target = None
                renames[p.stem] = None
            elif target:
                renames[p.stem] = target
            else:
                continue
            if target:
                tp = idx.get(target)
                if tp is None:
                    tp = v / ("Games" if folder == "Games" else folder) / f"{target}.md"
                    _write(tp, f"# {target}\n\nType: [[{'Games' if tp.parent.name == 'Games' else 'Apps'}]]\n\n"
                               f"## Mentions\n")
                    idx.add(tp)
                old = _mention_lines(_read(p))
                cur = _read(tp)
                add = [m for m in old if m not in cur]
                if add:
                    if "## Mentions" not in cur:
                        cur = cur.rstrip("\n") + "\n\n## Mentions\n"
                    _write(tp, cur.rstrip("\n") + "\n" + "\n".join(add) + "\n")
            _archive(v, p, idx)
            report["archived"] += 1
    untitled = v / "Untitled.md"
    if untitled.exists() and not _read(untitled).strip():
        _archive(v, untitled, idx)
        renames["Untitled"] = None
        report["archived"] += 1
    # taste-profile topics ("interest: ..." lines) -> merged into the matching interest
    topics = v / "Topics"
    for p in sorted(topics.glob("*.md")) if topics.exists() else []:
        text = _read(p)
        ex = [m for m in _mention_lines(text) if " interest:" in m]
        if not ex or len(ex) < len(_mention_lines(text)):
            continue                                       # a real note (facts you told him) stays
        best = interests_for(p.stem + " " + text, 1)
        if not best:
            continue
        _add_watching(v, idx, best[0], p.stem, [re.sub(r"^- \S+ interest: ", "", m) for m in ex])
        renames[p.stem] = best[0]
        _archive(v, p, idx)
        report["topics_merged"] += 1
    return renames


def _add_watching(v: Path, idx: Index, interest: str, topic: str, examples: list[str]):
    """Keep what the taste profile noticed, inside the interest note (deduped)."""
    p = v / "Interests" / f"{interest}.md"
    text = _read(p) if p.exists() else f"# {interest}\n\nPart of [[Interests]]\n"
    if "## What you watch about it" not in text:
        text = text.rstrip("\n") + "\n\n## What you watch about it\n"
    head, _, tail = text.partition("## What you watch about it\n")
    body, sep, rest = tail.partition("\n## ")
    have = {r[2:].split(" — ")[0].strip().lower() for r in body.split("\n") if r.startswith("- ")}
    new = []
    for e in examples:
        for one in re.split(r";\s+", e or ""):
            one = one.strip()
            key = one.split(" — ")[0].strip().lower()
            if one and key not in have and one.lower() not in have:
                have.add(key)
                new.append(f"- {one}")
    if new:
        rows = [r for r in body.split("\n") if r.startswith("- ")] + new
        body = "\n".join(rows[-40:]) + "\n"
        _write(p, head + "## What you watch about it\n" + body + (("\n## " + rest) if sep else ""))
        idx.add(p)


def topic_to_interest(name: str, examples: list[str] | None = None) -> str:
    """For taste.py: link a freshly-noticed topic to an existing interest instead of inventing a new note.
    Returns the [[link]] to use."""
    v = brain.vault()
    best = interests_for(f"{name} {' '.join(examples or [])}", 1)
    if not v or not best:
        return brain.touch(name, "Topics", "interest: " + "; ".join((examples or [])[:2]))
    _add_watching(v, Index(v), best[0], name, (examples or [])[:2] or [""])
    return f"[[{best[0]}]]"


def rewrite_links(v: Path, renames: dict, report: dict):
    if not renames:
        return
    pat = re.compile(r"\[\[(" + "|".join(re.escape(k) for k in renames) + r")(\|[^\]]*)?\]\]", re.I)
    low = {k.lower(): val for k, val in renames.items()}
    for p in v.rglob("*.md"):
        if p.relative_to(v).parts[0] in ("_Archive", ".obsidian"):
            continue
        text = _read(p)
        if "[[" not in text:
            continue
        new = pat.sub(lambda m: (f"[[{low[m.group(1).lower()]}{m.group(2) or ''}]]" if low[m.group(1).lower()]
                                 else (m.group(2) or "|" + m.group(1))[1:]), text)
        if new != text:
            _write(p, new)
            report["links_rewritten"] += 1


# ── 2. backfill ────────────────────────────────────────────────────────────────
def backfill_spotify(v: Path, idx: Index, report: dict, max_tracks: int = 2500):
    from actions import spotify_control as sc
    try:
        sp = sc._client()
    except Exception as e:
        report["notes"].append(f"Spotify skipped ({e})")
        return
    tracks = {}                                            # id -> {name, artists, album, lists}

    def take(items, plist):
        for it in items or []:
            t = (it or {}).get("track") or {}
            if not t or not t.get("id") or t.get("type", "track") != "track" or not t.get("name"):
                continue
            e = tracks.setdefault(t["id"], {"name": t["name"], "album": (t.get("album") or {}).get("name", ""),
                                            "artists": [(a.get("id"), a.get("name")) for a in t.get("artists") or []
                                                        if a.get("name")], "lists": []})
            if plist not in e["lists"]:
                e["lists"].append(plist)

    playlists = []
    try:
        res = sp.current_user_playlists(limit=50)
        while res:
            playlists += [p for p in res.get("items") or [] if p and p.get("id") and p.get("name")]
            res = sp.next(res) if res.get("next") else None
    except Exception as e:
        report["notes"].append(f"couldn't list playlists ({e})")
    try:
        me = (sp.current_user() or {}).get("id")
    except Exception:
        me = None
    followed = []
    for p in playlists:
        if len(tracks) >= max_tracks:
            break
        got = 0
        mine = p.get("collaborative") or not me or ((p.get("owner") or {}).get("id") == me)
        if not mine:
            # Since Feb 2026 Spotify only gives apps like this one the songs of playlists you OWN or collaborate
            # on — asking for a followed playlist's songs is a 403. Keep its note, skip its songs.
            followed.append(p["name"])
            _ensure(idx, "Music/Playlists", p["name"], "Type: [[Playlists]]",
                    [interest_line(p["name"], 2, ["Music"]), "Followed (not yours): Spotify doesn't share its songs"])
            report["playlists"] += 1
            continue
        try:
            res = sp.playlist_items(p["id"], limit=100, additional_types=("track",))
            while res and got < 400:
                take(res.get("items"), p["name"])
                got += len(res.get("items") or [])
                res = sp.next(res) if res.get("next") else None
        except Exception as e:
            report["notes"].append(f"playlist '{p['name']}' skipped ({str(e)[:80]})")
        lines = [f"Tracks: {(p.get('tracks') or {}).get('total', got)}", interest_line(p["name"], 2, ["Music"])]
        _ensure(idx, "Music/Playlists", p["name"], "Type: [[Playlists]]", lines)
        report["playlists"] += 1
    try:
        res, got = sp.current_user_saved_tracks(limit=50), 0
        while res and got < 800 and len(tracks) < max_tracks:
            take(res.get("items"), "Liked Songs")
            got += len(res.get("items") or [])
            res = sp.next(res) if res.get("next") else None
        _ensure(idx, "Music/Playlists", "Liked Songs", "Type: [[Playlists]]",
                [f"Tracks: {got}+" if got >= 800 else f"Tracks: {got}", "Interests: [[Music]]"])
    except Exception as e:
        report["notes"].append(f"Liked Songs skipped ({str(e)[:80]})")
    # artists -> genres
    ids = list(dict.fromkeys(a for t in tracks.values() for a, _ in t["artists"] if a))[:1000]
    genres = {}
    try:
        top = sp.current_user_top_artists(limit=50, time_range="medium_term")
        for a in top.get("items") or []:
            genres[a["id"]] = a.get("genres") or []
            ids.append(a["id"])
            _ensure(idx, "Music/Artists", a["name"], "Type: [[Artists]]",
                    ["Genres: " + _links([brain._title(g) for g in genres[a["id"]][:3]]) if genres[a["id"]] else "",
                     "Interests: [[Music]]", "Top artist: yes (your Spotify top artists)"])
    except Exception:
        pass
    # Since Feb 2026 Spotify removed "look up 50 artists at once" for apps like this one: look them up one at a
    # time instead, a few per rebuild, and remember the answers so each artist is only ever asked about once.
    st = _load_state()
    cache = st.get("artist_genres") or {}
    for aid, gl in cache.items():
        genres.setdefault(aid, gl)
    todo = [i for i in dict.fromkeys(ids) if i not in genres]
    looked = 0
    for aid in todo[:ARTISTS_PER_RUN]:
        try:
            a = sp.artist(aid) or {}
            genres[aid] = a.get("genres") or []
            looked += 1
        except Exception as e:
            report["notes"].append(f"genres lookup stopped ({str(e)[:80]})")
            break
    try:
        st = _load_state()
        st["artist_genres"] = {k: v for k, v in genres.items() if k}
        _save_state(st)
    except Exception:
        pass
    if len(todo) > looked:
        print(f"[BrainBuild] 🎵 looked up {looked} artists' genres ({len(todo) - looked} left for later rebuilds)")
    if followed:
        print(f"[BrainBuild] 🎵 {len(followed)} followed playlist(s) listed without songs (Spotify only shares "
              f"songs of playlists you own)")
    # write: genres, artists, songs
    names = {}
    for t in tracks.values():
        for aid, an in t["artists"]:
            names[aid or an] = an
    gcount = Counter(g for a in names for g in genres.get(a, [])[:3])
    for g in gcount:
        _ensure(idx, "Music/Genres", brain._title(g), "Type: [[Genres]]", ["Interests: [[Music]]"])
    report["genres"] += len(gcount)
    for aid, an in names.items():
        gl = [brain._title(g) for g in genres.get(aid, [])[:3]]
        _ensure(idx, "Music/Artists", an, "Type: [[Artists]]",
                ["Genres: " + _links(gl) if gl else "", "Interests: [[Music]]"], suffix="artist")
        report["artists"] += 1
    for t in tracks.values():
        by = [brain._title(an) for _, an in t["artists"]][:3]
        _ensure(idx, "Music/Songs", t["name"], "Type: [[Songs]]",
                ["By: " + _links(by), "On: " + _links(t["lists"], 4),
                 f"Album: {t['album']}" if t["album"] and t["album"] != t["name"] else ""], suffix="song")
        report["songs"] += 1


def backfill_steam(v: Path, idx: Index, report: dict):
    try:
        from actions import steam_games as sg
        played = sg.playtime()
        installed = sg.installed_games()
    except Exception as e:
        report["notes"].append(f"Steam skipped ({e})")
        return
    seen = set()
    for g in played:
        name = g.get("name")
        if not name:
            continue
        hrs = g["minutes"] / 60
        last = datetime.date.fromtimestamp(g["last"]).isoformat() if g.get("last") else ""
        _ensure(idx, "Games", name, "Type: [[Games]]",
                [f"Playtime: {hrs:.1f} h" + (f" · last played {last}" if last else ""), "Platform: [[Steam]]",
                 interest_line(name, 2, ["Gaming"])])
        seen.add(name.lower())
        report["games"] += 1
    for name in installed:
        if name.lower() in seen or re.search(r"redistributable|steamworks|proton|runtime|sdk|server", name, re.I):
            continue
        _ensure(idx, "Games", name, "Type: [[Games]]", ["Platform: [[Steam]]", "Installed: yes",
                                                        interest_line(name, 2, ["Gaming"])])
        report["games"] += 1
    if report["games"]:
        _ensure(idx, "Apps", "Steam", "Type: [[Apps]]", ["Interests: [[Gaming]]"])


def backfill_youtube(v: Path, idx: Index, report: dict, days: int = 120, max_lookups: int = 250):
    import taste
    data = taste.load()
    state = _load_state()
    cache = state.setdefault("yt", {})                     # video id -> [title, channel]
    for vid, x in (data.get("videos") or {}).items():
        if x.get("title") and not x.get("short"):
            cache[vid] = [x["title"], x.get("channel") or (cache.get(vid) or ["", ""])[1], x.get("last", 0)]
    try:                                                   # older history too (taste only keeps 30 days)
        rows = taste.read_history(taste._to_webkit(time.time() - days * 86400))
        for url, title, vt in rows:
            m = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", url or "")
            if not m or "/shorts/" in (url or ""):
                continue
            t = re.sub(r"\s*-\s*YouTube$", "", title or "").strip()
            if not t or t.lower() == "youtube":
                continue
            when = taste._from_webkit(vt)
            c = cache.setdefault(m.group(1), [t, "", 0])
            c[0] = c[0] or t
            c[2] = max(c[2] if len(c) > 2 else 0, when)
    except Exception as e:
        report["notes"].append(f"older YouTube history skipped ({str(e)[:80]})")
    todo = sorted((k for k, c in cache.items() if not c[1]), key=lambda k: -(cache[k][2] if len(cache[k]) > 2 else 0))
    for vid in todo[:max_lookups]:                         # who made it (cached, so each video is looked up once)
        try:
            info = taste._oembed(vid) or {}
            cache[vid][1] = info.get("channel") or "?"
            if info.get("title"):
                cache[vid][0] = info["title"]
        except Exception:
            cache[vid][1] = "?"
    _save_state(state)
    by_channel = defaultdict(list)
    for vid, c in cache.items():
        if c[1] and c[1] != "?":
            by_channel[c[1]].append(c[0])
    for ch, titles in by_channel.items():
        _ensure(idx, "YouTube/Channels", ch, "Type: [[YouTube Channels]] · [[YouTube]]",
                [interest_line(ch + " " + " ".join(titles), 2)], suffix="channel")
        report["channels"] += 1
    recent = sorted(cache.items(), key=lambda kv: -(kv[1][2] if len(kv[1]) > 2 else 0))[:900]
    for vid, c in recent:
        title, ch = c[0], c[1] if c[1] != "?" else ""
        if not title:
            continue
        when = datetime.date.fromtimestamp(c[2]).isoformat() if len(c) > 2 and c[2] else ""
        _ensure(idx, "YouTube/Videos", title[:80], "Type: [[YouTube Videos]]",
                [f"Channel: [[{brain._title(ch)}]]" if ch else "",
                 interest_line(title + " " + ch, 2) or (interest_line(" ".join(by_channel.get(ch, [])), 1) if ch else ""),
                 f"Watched: {when}" if when else "", f"Link: https://youtu.be/{vid}"], suffix="video")
        report["videos"] += 1
    sites = Counter()
    for d, s in (data.get("sites") or {}).items():         # mail.google.com + docs.google.com -> google.com
        parts = d.lower().split(".")
        keep = 3 if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "ac") and len(parts[-1]) == 2 else 2
        sites[".".join(parts[-keep:])] += s.get("visits", 0)
    for d, n in sites.most_common(50):
        if n < 2:
            continue
        _ensure(idx, "Websites", d, "Type: [[Websites]]",
                [f"Visits: {n} in the last {taste.LOOKBACK_DAYS} days", interest_line(d.replace(".", " "), 1)])
        report["sites"] += 1


# ── 3. link everything to its interests ───────────────────────────────────────
def link_existing(v: Path, idx: Index, report: dict):
    for p in list(v.rglob("*.md")):
        rel = p.relative_to(v)
        if rel.parts[0] in SKIP_DIRS or len(rel.parts) == 1:
            continue
        text = _read(p)
        if re.search(r"^Interests:", text, re.M):
            continue
        kind = rel.parts[0]
        if kind == "Music" and len(rel.parts) > 1 and rel.parts[1] == "Songs":
            continue                                       # songs connect through their artists / playlists
        extra = {"Games": ["Gaming"], "Music": ["Music"]}.get(kind, [])
        body = "\n".join(r for r in text.split("\n") if not r.startswith(("Type:", "# ")))
        body = re.sub(r"\(from \[\[Jarvis Memory\]\]\)|\[\[(Apps|Games|Topics|Websites|Songs|Artists|Playlists|"
                      r"YouTube Channels|YouTube|Music)\]\]", " ", body)
        line = interest_line(p.stem + " " + p.stem + " " + body, 2, extra)
        if line:
            _apply(idx, p, p.stem, "Type: [[Topics]]", [line])
            report["linked"] += 1


def write_interests(v: Path, idx: Index, report: dict):
    """Interests/<name>.md for each interest (members listed), plus the Interests hub."""
    members = defaultdict(lambda: defaultdict(list))
    for p in v.rglob("*.md"):
        rel = p.relative_to(v)
        if rel.parts[0] in SKIP_DIRS:
            continue
        m = re.search(r"^Interests:(.*)$", _read(p), re.M)
        if not m:
            continue
        kind = "/".join(rel.parts[:-1]) or "Notes"
        for n in re.findall(r"\[\[([^\]|]+)", m.group(1)):
            members[n][kind].append(p.stem)
    nice = {"Music/Genres": "Genres", "Music/Artists": "Artists", "Music/Playlists": "Playlists",
            "YouTube/Channels": "Channels", "YouTube/Videos": "Videos", "Topics": "Things you've told Jarvis"}
    used = [n for n in NAMES if sum(len(x) for x in members[n].values())]
    for n in used:
        p = v / "Interests" / f"{n}.md"
        old = _read(p)
        keep = ""
        if "## What you watch about it" in old:
            keep = "## What you watch about it" + old.split("## What you watch about it", 1)[1].split("\n## ")[0]
        total = sum(len(x) for x in members[n].values())
        rel = [r for r in RELATED.get(n, []) if r in used]
        out = [f"# {n}", "", "Part of [[Interests]]" + (" · related: " + _links(rel) if rel else ""), "",
               f"{total} notes link here.", ""]
        if keep:
            out += [keep.rstrip("\n"), ""]
        for kind in sorted(members[n], key=lambda k: -len(members[n][k])):
            names = sorted(set(members[n][kind]))
            cap = 25 if kind in ("YouTube/Videos", "Music/Songs") else 60
            out += [f"## {nice.get(kind, kind.split('/')[-1])} ({len(names)})",
                    " · ".join(f"[[{x}]]" for x in names[:cap]) + (" …" if len(names) > cap else ""), ""]
        _write(p, "\n".join(out).rstrip("\n") + "\n")
        idx.add(p)
    hub = v / "Hubs" / "Interests.md"
    st = report
    _write(hub, "\n".join([
        "# Interests", "", "Part of [[Jarvis Memory]]", "",
        "What you're into — each one is a cluster in the graph. Jarvis keeps these up to date.", "",
        *[f"- [[{n}]] — {sum(len(x) for x in members[n].values())} notes" for n in
          sorted(used, key=lambda n: -sum(len(x) for x in members[n].values()))], "",
        f"*Last rebuilt {datetime.datetime.now():%Y-%m-%d %H:%M}: {st['songs']} songs, {st['artists']} artists, "
        f"{st['genres']} genres, {st['videos']} videos, {st['channels']} channels, {st['games']} games, "
        f"{st['sites']} sites.*"]) + "\n")
    mem = v / "Jarvis Memory.md"
    t = brain._read_mem(v)                               # (b347: repaired if a shutdown broke it)
    if t and "[[Interests]]" not in t:
        t2 = re.sub(r"^(Hubs:.*)$", r"\1 · [[Interests]]", t, count=1, flags=re.M)
        if t2 == t:
            t2 = t.rstrip("\n") + "\n\nHubs: [[Interests]]\n"
        _write(mem, t2)
    for name, parent in (("Genres", "Music"), ("YouTube Videos", "YouTube")):
        h = v / "Hubs" / f"{name}.md"
        if not h.exists():
            _write(h, f"# {name}\n\nPart of [[{parent}]]\n")
    report["interests"] = len(used)


def graph_settings(v: Path):
    g = v / ".obsidian" / "graph.json"
    try:
        data = json.loads(g.read_text(encoding="utf-8")) if g.exists() else {}
    except Exception:
        data = {}
    hexrgb = lambda h: int(h.lstrip("#"), 16)
    groups = [{"query": "path:Interests", "color": {"a": 1, "rgb": 0xFFFFFF}}]
    groups += [{"query": f'line:("Interests:" "[[{n}]]")', "color": {"a": 1, "rgb": hexrgb(c)}}
               for n, c, _ in INTERESTS if n != "Music"]
    groups += [{"query": "path:Music", "color": {"a": 1, "rgb": hexrgb(COLOURS["Music"])}},
               {"query": "path:YouTube", "color": {"a": 1, "rgb": 0xFF4D6D}},
               {"query": "path:Games", "color": {"a": 1, "rgb": hexrgb(COLOURS["Gaming"])}},
               {"query": "path:Hubs", "color": {"a": 1, "rgb": 0xDDDDDD}}]
    data.update({"search": "-path:Daily -path:Review -path:_Archive -path:Hubs", "showOrphans": False,
                 "hideUnresolved": True,
                 "colorGroups": groups, "showArrow": False})
    data.setdefault("lineSizeMultiplier", 0.5)
    data.setdefault("nodeSizeMultiplier", 1.1)
    data.setdefault("repelStrength", 12)
    data.setdefault("linkDistance", 180)
    g.parent.mkdir(exist_ok=True)
    g.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ── run ────────────────────────────────────────────────────────────────────────
def run(full: bool = True) -> dict:
    v = brain.vault()
    if not v:
        return {"error": "no vault"}
    if not _run_lock.acquire(blocking=False):
        return {"error": "already running"}
    t0 = time.time()
    report = Counter()
    report["notes"] = []
    try:
        brain.ensure_structure()
        idx = Index(v)
        state = _load_state()
        if state.get("cleanup_version") != VERSION:
            renames = cleanup(v, idx, report)
            rewrite_links(v, renames, report)
            state = _load_state()
            state["cleanup_version"] = VERSION
            _save_state(state)
        for step in ((backfill_spotify, backfill_steam, backfill_youtube) if full else ()):
            try:
                step(v, idx, report)
            except Exception as e:
                report["notes"].append(f"{step.__name__} failed: {e}")
                print(f"[BrainBuild] ⚠️ {step.__name__}: {e}")
        link_existing(v, idx, report)
        write_interests(v, idx, report)
        graph_settings(v)
        state = _load_state()
        state.update({"version": VERSION, "last": time.time(),
                      "stats": {k: val for k, val in report.items() if k != "notes"}})
        _save_state(state)
    finally:
        _run_lock.release()
    report["seconds"] = round(time.time() - t0, 1)
    print(f"[BrainBuild] 🧠 rebuilt in {report['seconds']}s — " +
          ", ".join(f"{k} {val}" for k, val in report.items() if k not in ("notes", "seconds") and val) +
          (f" | {'; '.join(report['notes'][:4])}" if report["notes"] else ""))
    return dict(report)


def start(is_idle=lambda: True):
    def loop():
        time.sleep(120)
        while True:
            try:
                st = _load_state()
                due = st.get("version") != VERSION or time.time() - st.get("last", 0) > 20 * 3600
                if due and is_idle():
                    run()
            except Exception as e:
                print(f"[BrainBuild] ⚠️ {e}")
            time.sleep(600)
    threading.Thread(target=loop, daemon=True, name="brain-build").start()
