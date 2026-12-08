"""Dec 2: understanding the person behind the data, not just storing it.

He asked: "Like if you started listening to dad music this week he would know that it's like a new interest … and
for him to go back and edit/recycle notes so they stay fresh like if you stop listening to smth … but I don't want
this to feel like a system where it's just triggers and set things … no timers … I want it to be real."

So nothing here runs on a clock. Every interest and habit keeps a short history (which days it showed up), and it's
looked at again only when NEW evidence arrives, at moments that already happen:
  • taste.update (new YouTube watching, Spotify taste)       -> from_taste()
  • a finished day in the activity diary (songs, games, apps,
    when he got off the PC), read the first time he's at the PC the morning after   -> from_diary()
  • something he said in a chat that names one of them        -> from_chat()   (learner)
The arithmetic only says what MIGHT have changed; the cheap AI model looks at the history next to the old
understanding and decides, in words, like a friend would ("dad rock is new this week", "Drake was daily in October,
twice since Nov 15"). In Keyless mode it's the plain arithmetic with dates.

Rule from his ChatGPT notes: less played is NOT disliked. Statuses: new / current / fading / quiet / back, and
"dropped" only when his own words say so. Nothing is ever deleted for being quiet; old Likes in Jarvis Memory are
rewritten ("used to …"), not removed. Nothing is said out loud about it unless he asks ("what have I been into
lately?").
"""
from __future__ import annotations

import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "understanding.json"
DIARY = BASE / "config" / "activity"
KEEP_DAYS = 180                       # history kept per item (the item itself is never dropped once it mattered)
_lock = threading.RLock()
_busy = threading.Lock()

STATUSES = ("new", "current", "fading", "quiet", "back", "dropped")
# apps that are just Windows plumbing, not something he's "into"
_JUNK_APPS = re.compile(r"^(dwm|searchapp|werfault|openwith|shellexperiencehost|file explorer|settings|pythonw?|"
                        r"snippingtool|windows security|nvidia app|wallpaper.*|jarvismk|jarvis|explorer|taskmgr|"
                        r"task manager|lockapp|applicationframehost|startmenuexperiencehost|winrar|7-?zip|"
                        r"malwarebytes|perftweaks|notepad|cmd|powershell|windowsterminal|steamwebhelper|"
                        r"textinputhost|systemsettings|rundll32|consent|msiexec|setup|installer|update.*)$", re.I)
_GAME_EXE = re.compile(r"win64|win32|x64|shipping|javaw|unitycrashhandler|crashreport|easyanticheat|battleye|"
                       r"launcher$", re.I)
_NIGHT_FROM = 18 * 60                # "late" is measured in minutes after 6 pm


# ── storage ──────────────────────────────────────────────────────────────────
def _today() -> str:
    return datetime.date.today().isoformat()


def _d(s: str) -> datetime.date:
    return datetime.date.fromisoformat(s)


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    d.setdefault("items", {})
    d.setdefault("seen_videos", [])
    d.setdefault("days_read", [])
    d.setdefault("src_days", {})
    d.setdefault("changes", [])
    return d


def save(d: dict):
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STORE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")
        tmp.replace(STORE)
    except Exception as e:
        print(f"[Understanding] couldn't save: {e}")


def _incognito() -> bool:
    try:
        import incognito
        return incognito.on()
    except Exception:
        return False


def _keyless() -> bool:
    try:
        import no_ai
        return no_ai.on()
    except Exception:
        return False


def _key(kind: str, name: str) -> str:
    return kind + ":" + " ".join(name.strip().lower().split())


def _add(d: dict, kind: str, name: str, src: str, day: str, n: float = 1, value: bool = False) -> str:
    """Record evidence: `name` showed up on `day` (n = plays / videos / minutes). value=True stores n as the day's
    value instead of adding (habits like when he got off the PC)."""
    name = (name or "").strip()
    if not name:
        return ""
    k = _key(kind, name)
    it = d["items"].setdefault(k, {"kind": kind, "name": name, "src": src, "days": {}, "first": day, "last": day})
    days = it["days"]
    days[day] = n if value else round(days.get(day, 0) + n, 1)
    it["first"] = min(it.get("first") or day, day)
    it["last"] = max(it.get("last") or day, day)
    if len(days) > KEEP_DAYS:
        for old in sorted(days)[:-KEEP_DAYS]:
            days.pop(old)
    d["src_days"].setdefault(src, [])
    if day not in d["src_days"][src]:
        d["src_days"][src] = sorted(d["src_days"][src] + [day])[-KEEP_DAYS:]
    return k


# ── what the numbers say (facts, and a plain guess at the status) ────────────
def facts(d: dict, it: dict, today: datetime.date | None = None) -> dict:
    today = today or datetime.date.today()
    days = {_d(k): v for k, v in it.get("days", {}).items() if v}
    src = [_d(x) for x in d["src_days"].get(it.get("src"), [])]
    last = max(days) if days else None
    recent = {k: v for k, v in days.items() if (today - k).days < 7}
    before = {k: v for k, v in days.items() if 7 <= (today - k).days < 35}
    src_recent = sum(1 for x in src if (today - x).days < 7)
    src_before = sum(1 for x in src if 7 <= (today - x).days < 35)
    gap = 0                                   # longest break
    ds = sorted(days)
    for a, b in zip(ds, ds[1:]):
        gap = max(gap, (b - a).days)
    i = len(ds) - 1                           # the latest stretch (no week-long breaks inside it) and the break before it
    while i > 0 and (ds[i] - ds[i - 1]).days < 7:
        i -= 1
    stretch_from = ds[i] if ds else None
    return_gap = (ds[i] - ds[i - 1]).days if i > 0 else 0
    return {"first": min(days) if days else None, "last": last, "active_days": len(days),
            "total": round(sum(days.values()), 1),
            "recent_days": len(recent), "recent_total": round(sum(recent.values()), 1),
            "before_days": len(before), "before_total": round(sum(before.values()), 1),
            "src_recent": src_recent, "src_before": src_before,
            # days the SOURCE was active (he was on the PC / played music / watched YouTube) without this item:
            # absence only means something when the source itself was busy
            "missing_for": sum(1 for x in src if last and x > last),
            "since_last": (today - last).days if last else None,
            "stretch_from": stretch_from, "return_gap": return_gap, "gap": gap}


def matters(it: dict, d: dict | None = None) -> bool:
    """A one-off (one song, one 10-minute app) never becomes a memory."""
    days = [v for v in it.get("days", {}).values() if v]
    if it.get("kind") in ("habit", "topic"):
        return len(days) >= 1
    if it.get("kind") == "activity":
        return len(days) >= 3
    if it.get("kind") in ("app", "game"):
        return len(days) >= 2 and sum(days) >= 60          # minutes
    if it.get("kind") == "genre":
        return len(days) >= 2
    if it.get("kind") == "artist":
        # Dec 2, his real diary: 1,123 plays over 284 artists, the top one 3% (a shuffled playlist). Single artists
        # in a mix aren't interests: one counts when he binges it (5+ plays on 2+ days) or it's a real share of
        # everything he played on the days it came up
        if sum(1 for v in days if v >= 5) >= 2:
            return True
        allp = (d or {}).get("items", {}).get("activity:listening to music", {}).get("days", {})
        span = sum(v for k, v in allp.items() if it.get("days", {}).get(k))
        return len(days) >= 3 and sum(days) >= 8 and span > 0 and sum(days) / span >= 0.08
    return (len(days) >= 3 and sum(days) >= 6) or (len(days) >= 2 and sum(days) >= 10)


def regular(d: dict, it: dict) -> bool:
    """Was it part of his routine? (Showed up on at least 1 in 5 of the days the source was active, 4+ days.) Only
    those can fade or go quiet: a song he played twice a month ago didn't 'stop'."""
    days = sorted(k for k, v in it.get("days", {}).items() if v)
    if len(days) < 4:
        return False
    span = [x for x in d["src_days"].get(it.get("src"), []) if days[0] <= x <= days[-1]]
    return len(days) / max(1, len(span)) >= 0.2


def _night_values(it: dict, today: datetime.date):
    vals = {_d(k): v for k, v in it.get("days", {}).items()}
    recent = sorted(v for k, v in vals.items() if (today - k).days <= 7)
    before = sorted(v for k, v in vals.items() if 7 < (today - k).days <= 35)
    med = lambda xs: xs[len(xs) // 2] if xs else None
    return med(recent), med(before), len(recent), len(before)


def plain_status(d: dict, it: dict, today: datetime.date | None = None) -> str:
    """Just arithmetic: what MIGHT have changed. The AI makes the call (this is used as-is in Keyless mode)."""
    today = today or datetime.date.today()
    if it.get("kind") == "habit":
        r, b, nr, nb = _night_values(it, today)
        if r is None or b is None or nr < 3 or nb < 3:
            return "current"
        return "later" if r - b >= 45 else "earlier" if b - r >= 45 else "current"
    if it.get("kind") == "topic":
        return it.get("status") or "current"
    f = facts(d, it, today)
    if not f["last"]:
        return "quiet"
    was_regular = regular(d, it)
    if f["missing_for"] >= 7 and f["since_last"] >= 14:
        return "quiet" if was_regular else "current"
    if not f["recent_days"] and f["missing_for"] < 3:
        return it.get("status") or "current"         # the source itself went silent: nothing to conclude
    if f["recent_days"] >= 2 and (today - f["first"]).days <= 10:
        return "new"
    if f["recent_days"] and f["return_gap"] >= 21 and f["active_days"] - f["recent_days"] >= 2:
        return "back"
    if was_regular and f["before_days"] >= 4 and f["src_recent"] >= 3:
        rate_now = f["recent_total"] / max(1, f["src_recent"])
        rate_then = f["before_total"] / max(1, f["src_before"])
        if rate_now < rate_then * 0.35:
            return "fading"
    return "current" if (f["recent_days"] or f["before_days"]) else "quiet"


def _clock(mins: float) -> str:
    t = int(_NIGHT_FROM + mins) % 1440
    h, m = divmod(t, 60)
    m = int(round(m / 10.0) * 10) % 60
    return datetime.time(h, m).strftime("%I:%M %p").lstrip("0").lower()


def _day(x) -> str:
    return f"{x:%b} {x.day}" if x else "?"


def plain_note(d: dict, it: dict, status: str, today: datetime.date | None = None) -> str:
    today = today or datetime.date.today()
    if it.get("kind") == "habit":
        r, b, _, _ = _night_values(it, today)
        if r is None:
            return ""
        return f"off the PC around {_clock(r)} lately" + (f" (before: around {_clock(b)})" if b is not None else "")
    f = facts(d, it, today)
    if status == "new":
        return f"new: first on {_day(f['first'])}, {f['recent_days']} of the last 7 days"
    if status == "back":
        return f"back since {_day(f['stretch_from'])} after {f['return_gap'] // 7} weeks away"
    if status == "fading":
        unit = "min" if it.get("kind") in ("app", "game") else "plays" if it.get("src") == "music" else "times"
        now_ = f["recent_total"] / max(1, f["src_recent"])
        then = f["before_total"] / max(1, f["src_before"])
        if not f["recent_total"]:
            return f"none this week (on {f['src_recent']} days on the PC); about {then:.0f} {unit} a day before"
        return f"less lately: about {now_:.0f} {unit} a day this week, {then:.0f} before"
    if status == "quiet":
        return f"quiet: last on {_day(f['last'])}"
    return f"{f['active_days']} days since {_day(f['first'])}, last on {_day(f['last'])}"


def _facts_line(d: dict, it: dict) -> str:
    today = datetime.date.today()
    if it.get("kind") == "habit":
        vals = sorted(it.get("days", {}).items())[-21:]
        return "got off the PC at: " + ", ".join(f"{_day(_d(k))} {_clock(v)}" for k, v in vals)
    if it.get("kind") == "topic":
        return f"from the YouTube profile: {it.get('note', '')}"
    f = facts(d, it, today)
    unit = "min" if it.get("kind") in ("app", "game") else "plays" if it.get("src") == "music" else "times"
    weeks = []
    for w in range(5, -1, -1):                # six weeks, oldest first
        lo, hi = w * 7, w * 7 + 7
        weeks.append(str(int(sum(v for k, v in it.get("days", {}).items() if lo <= (today - _d(k)).days < hi))))
    return (f"first {_day(f['first'])}, last {_day(f['last'])} ({f['since_last']} days ago); {unit} per week, "
            f"6 weeks ago -> this week: {' / '.join(weeks)}; the source was active {f['src_recent']} of the last 7 "
            f"days and {f['missing_for']} active days since it last showed up")


# ── evidence ─────────────────────────────────────────────────────────────────
def from_taste(data: dict):
    """After taste.update: new YouTube videos (by channel), Spotify genres, and what the AI profile said changed."""
    if _incognito():
        return
    with _lock:
        d = load()
        seen = set(d["seen_videos"])
        touched = set()
        for vid, v in (data.get("videos") or {}).items():
            if vid in seen or not v.get("channel") or not v.get("last"):
                continue
            seen.add(vid)
            day = datetime.date.fromtimestamp(v["last"]).isoformat()
            touched.add(_add(d, "channel", v["channel"], "youtube", day, 1))
        d["seen_videos"] = list(seen)[-4000:]
        music = data.get("music") or {}
        if music.get("genres"):
            for g in music["genres"][:6]:
                touched.add(_add(d, "genre", g, "spotify", _today(), 1, value=True))
        for ch in (data.get("profile") or {}).get("changes") or []:
            if not isinstance(ch, dict) or not ch.get("what"):
                continue
            k = _add(d, "topic", str(ch["what"])[:60], "youtube_profile", _today(), 1, value=True)
            it = d["items"][k]
            how = str(ch.get("how") or "").lower()
            st = {"growing": "current", "new": "new", "fading": "fading", "back": "back", "gone": "quiet"}.get(how)
            if st and st != it.get("status"):
                _set_status(d, k, st, str(ch.get("note") or "")[:120], why="the YouTube profile")
        save(d)
    rethink(touched, reason="new YouTube / Spotify")


def _diary(day: str) -> dict | None:
    try:
        return json.loads((DIARY / f"{day}.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def read_day(d: dict, day: str) -> set:
    """One finished diary day -> evidence. Returns the touched keys."""
    data = _diary(day)
    if not data:
        return set()
    touched = set()
    for game, secs in (data.get("games") or {}).items():
        if secs >= 300:
            touched.add(_add(d, "game", game, "pc", day, round(secs / 60)))
    games = {re.sub(r"[^a-z0-9]", "", g.lower())[:5] for g in (data.get("games") or {})}
    for app, secs in (data.get("apps") or {}).items():
        if (secs >= 600 and not _JUNK_APPS.match(app.strip()) and not _GAME_EXE.search(app)
                and re.sub(r"[^a-z0-9]", "", app.lower())[:5] not in games):     # (the game's own .exe)
            touched.add(_add(d, "app", app, "pc", day, round(secs / 60)))
    plays = {}
    for _ts, song in data.get("songs") or []:
        artist = (song or "").split(" - ", 1)[0].split(",")[0].strip()
        if artist and " - " in (song or ""):
            plays[artist] = plays.get(artist, 0) + 1
    for artist, n in plays.items():
        touched.add(_add(d, "artist", artist, "music", day, n))
    if data.get("apps"):                          # how much music at all (zero days count: he was on the PC)
        touched.add(_add(d, "activity", "listening to music", "pc", day, sum(plays.values()), value=True))
    # when he got off the PC that night: the last thing after 6 pm, or after midnight (before 5 am next morning)
    nxt = _diary((_d(day) + datetime.timedelta(days=1)).isoformat()) or {}
    base = datetime.datetime.combine(_d(day), datetime.time(18, 0)).timestamp()
    ends = [s[1] for s in data.get("sessions") or [] if s[1] >= base]
    ends += [s[1] for s in nxt.get("sessions") or [] if base < s[1] < base + 11 * 3600]
    if ends:
        touched.add(_add(d, "habit", "late nights", "pc", day, round((max(ends) - base) / 60), value=True))
    if data.get("apps"):                          # he was on the PC that day (absence only counts on days like this)
        d["src_days"].setdefault("pc", [])
        if day not in d["src_days"]["pc"]:
            d["src_days"]["pc"] = sorted(d["src_days"]["pc"] + [day])[-KEEP_DAYS:]
    return touched


def from_diary():
    """The finished days in the activity diary that haven't been read yet (a day counts as finished at 5 am the
    next morning, so a late night lands on the right day). Nothing to do = no work at all."""
    if _incognito() or not _busy.acquire(blocking=False):
        return
    try:
        now = datetime.datetime.now()
        last_done = (now - datetime.timedelta(hours=5)).date() - datetime.timedelta(days=1)
        with _lock:
            d = load()
            done = set(d["days_read"])
            todo = sorted(f.stem for f in DIARY.glob("*.json")
                          if re.fullmatch(r"\d{4}-\d{2}-\d{2}", f.stem) and f.stem not in done
                          and _d(f.stem) <= last_done)
            touched = set()
            for day in todo:
                touched |= read_day(d, day)
                d["days_read"] = sorted(set(d["days_read"]) | {day})[-60:]
            if todo:
                save(d)
        if todo:
            print(f"[Understanding] 📓 read {len(todo)} diary day(s): {', '.join(todo[-3:])}")
            rethink(touched, reason="a finished day on the PC")
    finally:
        _busy.release()


def from_chat(batch: list[dict]):
    """Something he said names an interest or habit Jarvis knows: let the AI look again with his own words (the only
    way something becomes 'dropped')."""
    if _incognito() or _keyless():
        return
    said = " ".join(x.get("you") or "" for x in batch if not x.get("persona"))
    low = f" {said.lower()} "
    if len(low) < 8:
        return
    with _lock:
        d = load()
        hit = {k for k, it in d["items"].items()
               if it.get("kind") not in ("habit",) and len(it["name"]) >= 3 and matters(it, d)
               and re.search(rf"(?<![a-z0-9]){re.escape(it['name'].lower())}(?![a-z0-9])", low)}
        if not re.search(r"\b(anymore|any more|no longer|used to|stopped|quit|over it|into|lately|these days|"
                         r"again|getting back|got back|sick of|tired of|bored of|hate|love|obsessed|addicted)\b", low):
            hit = set()
    if hit:
        rethink(hit, reason="something they said", said=said[-600:])


# ── rethinking ───────────────────────────────────────────────────────────────
def _set_status(d: dict, k: str, status: str, note: str, why: str = ""):
    it = d["items"][k]
    old = it.get("status")
    it["status"], it["note"] = status, note
    it["looked"] = _today()
    if old != status:
        it["since"] = _today()
        if old or status != "current":
            d["changes"] = (d["changes"] + [{"at": _today(), "key": k, "from": old, "to": status, "note": note,
                                              "why": why}])[-60:]
            print(f"[Understanding] 🔄 {it['name']} ({it['kind']}): {old or '—'} → {status} · {note}")


def _memory_lines(names: list[str]) -> list[tuple[str, str]]:
    """Likes / Dislikes / Facts lines in Jarvis Memory that mention one of these names."""
    try:
        import brain
        secs = brain.sections()
    except Exception:
        return []
    out = []
    for sec in ("Likes", "Dislikes", "Facts", "Preferences"):
        for line in secs.get(sec) or []:
            t = line.lstrip("- ").strip()
            if any(len(n) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(n.lower())}(?![a-z0-9])", t.lower())
                   for n in names):
                out.append((sec, t))
    return out[:12]


def rewrite_memory(old: str, new: str) -> bool:
    """Item 6: an old Like / Fact gets rewritten in place ("used to …"), never deleted."""
    try:
        import brain
        v = brain.vault()
        if not v or not old.strip() or not new.strip():
            return False
        mem = v / "Jarvis Memory.md"
        with brain._lock:
            rows = brain._read_mem(v).split("\n")          # (b347: repaired if a shutdown broke it)
            for i, r in enumerate(rows):
                if not r.startswith("- "):
                    continue
                text = re.split(r"\s{2,}", re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", r[2:]).strip())[0]
                if text.strip() == old.strip():
                    links = " ".join(re.findall(r"\[\[[^\]]+\]\]", r))
                    rows[i] = f"- {new.strip()}" + (f"  {links}" if links else "") + f"  _({_today()}, was: {old.strip()[:80]})_"
                    brain._safe_write(mem, "\n".join(rows))      # (b347: a shutdown can't erase it)
                    print(f"[Understanding] ✏️ memory rewritten: {old[:60]!r} → {new[:60]!r}")
                    return True
    except Exception as e:
        print(f"[Understanding] ⚠ couldn't rewrite memory: {e}")
    return False


_SYSTEM = (
    "You keep Jarvis's understanding of the person behind the data up to date: not what they did, but what it means "
    "about them NOW. For each item, look at its history next to what Jarvis understood before, and decide how it "
    "stands today:\n"
    "  new = just started, recent and wasn't there before · current = part of their life now · fading = less than "
    "it used to be but still there · quiet = not seen for a while (less relevant, NOT disliked) · back = returned "
    "after a real break · dropped = ONLY when their own words say they stopped liking or doing it.\n"
    "  The 'late nights' habit: later = getting off the PC later than before · earlier · current = about the same.\n"
    "Weigh it like a friend who's paying attention would, not by fixed rules: the 'arithmetic says' value is only a "
    "hint. A quiet week when the source itself was barely used (they weren't on the PC, didn't play music) means "
    "nothing: keep the old status. One play / one video is not an interest.\n"
    "note: what changed, in under 15 plain words with real dates ('daily in October, twice since Nov 15'; 'new this "
    "week, nothing before'; 'off the PC around 2:30 am this week, 12:40 before'). Written about them, no 'you'.\n"
    "memory: if one of the listed memory lines about this item is now out of date because of this, rewrite it: "
    "{\"old\": the line exactly as listed, \"new\": the rewrite}. Quiet / fading -> past tense with when ('Used to "
    "listen to Drake a lot (October 2026); hasn't much lately'). Back -> present tense again. Never just delete it, "
    "never rewrite a line that is still true, otherwise null.\n"
    "Return ONLY JSON: {\"items\": [{\"key\": same key, \"status\": one of the words above, \"note\": ..., "
    "\"memory\": null or {\"old\": ..., \"new\": ...}}]}")


def rethink(keys, reason: str = "", said: str = ""):
    """Look again at the items this evidence touched, plus any whose arithmetic has moved since last time (an
    interest going quiet is evidence too). Only those, and only when there are some."""
    if _incognito():
        return
    with _lock:
        d = load()
        cands = []
        for k, it in d["items"].items():
            if not matters(it, d):
                continue
            plain = plain_status(d, it)
            if said and k in keys:
                cands.append((k, plain))
            elif plain != it.get("plain") or (k in keys and not it.get("status")):
                cands.append((k, plain))
        if not cands:
            return
        # steady and seen for the first time: nothing changed, nothing to weigh (no AI needed)
        plain_only = [(k, p) for k, p in cands if p == "current" and not d["items"][k].get("status") and not said]
        cands = [c for c in cands if c not in plain_only]
        # the most-used first; the rest wait for the next evidence (they'll still differ then)
        cands.sort(key=lambda kp: -sum(d["items"][kp[0]].get("days", {}).values()))
        if not _keyless():
            cands = cands[:12]
    decided = {}
    if cands and not _keyless():
        try:
            decided = _ask_ai(d, cands, reason, said)
        except Exception as e:
            print(f"[Understanding] ⚠ AI look failed ({str(e)[:100]}); using the plain numbers")
    with _lock:
        d2 = load()
        for k, plain in plain_only + cands:
            if k not in d2["items"]:
                continue
            it = d2["items"][k]
            got = decided.get(k) or {}
            st = str(got.get("status") or "").lower()
            if st not in STATUSES + ("later", "earlier"):
                st = plain
                note = plain_note(d2, it, st)
            else:
                note = str(got.get("note") or "").strip()[:140] or plain_note(d2, it, st)
            it["plain"] = plain
            _set_status(d2, k, st, note, why=reason)
            mem = got.get("memory")
            if isinstance(mem, dict) and mem.get("old") and mem.get("new"):
                if rewrite_memory(str(mem["old"]), str(mem["new"])):
                    d2["changes"] = (d2["changes"] + [{"at": _today(), "key": k, "memory": [mem["old"], mem["new"]]}])[-60:]
        save(d2)
    try:
        write_vault(d2)
    except Exception as e:
        print(f"[Understanding] ⚠ Lately note: {e}")


def _ask_ai(d: dict, cands: list, reason: str, said: str) -> dict:
    import claude_client as cc
    rows, names = [], []
    for k, plain in cands:
        it = d["items"][k]
        names.append(it["name"])
        rows.append(f"- key: {k}\n  {it['kind']} \"{it['name']}\" ({it.get('src')})\n  history: {_facts_line(d, it)}\n"
                    f"  before, Jarvis understood: {it.get('status') or '(nothing yet)'}"
                    f"{' — ' + it['note'] if it.get('note') else ''}\n  arithmetic says: {plain}")
    mem = _memory_lines(names)
    content = (f"Today is {datetime.date.today():%A %B %d, %Y}. What's new: {reason}.\n\nITEMS:\n" + "\n".join(rows)
               + ("\n\nMEMORY LINES THAT MENTION THEM:\n" + "\n".join(f"[{s}] {t}" for s, t in mem) if mem else "")
               + (f"\n\nWHAT THEY JUST SAID:\n{said}" if said else ""))
    res = cc.complete_json(content, system=_SYSTEM, max_tokens=1500)
    out = {}
    for x in (res.get("items") or []) if isinstance(res, dict) else []:
        if isinstance(x, dict) and x.get("key"):
            out[str(x["key"])] = x
    return out


# ── using it ─────────────────────────────────────────────────────────────────
_ORDER = {"new": 0, "back": 1, "later": 2, "earlier": 2, "fading": 3, "dropped": 4, "quiet": 5, "current": 6}
_LABEL = {"new": "New", "back": "Back again", "later": "Later nights", "earlier": "Earlier nights",
          "fading": "Fading", "dropped": "Stopped (their words)", "quiet": "Quiet for a while", "current": "Steady"}


def _shown(d: dict) -> list[dict]:
    out = []
    for k, it in d["items"].items():
        if matters(it, d) and it.get("status"):
            out.append({**it, "key": k})
    out.sort(key=lambda it: (_ORDER.get(it["status"], 9), -(_d(it.get("since") or "2000-01-01").toordinal())))
    return out


def context_line() -> str:
    """For every request: what's CHANGED about them lately (the taste line already says what they're into)."""
    try:
        d = load()
    except Exception:
        return ""
    today = datetime.date.today()
    parts = []
    for it in _shown(d):
        st = it["status"]
        if st == "current" and it.get("kind") != "habit":
            continue
        if st == "quiet" and (today - _d(it.get("since") or _today())).days > 60:
            continue                                  # long settled: it's in the Lately note, not every request
        if it.get("kind") == "habit":
            parts.append(f"{_LABEL.get(st, st)}: {it.get('note') or ''}")
        else:
            parts.append(f"{_LABEL.get(st, st)}: {it['name']} ({it.get('note') or ''})".replace(" ()", ""))
        if len(parts) >= 9:
            break
    if not parts:
        return ""
    return ("[How they've been changing lately (from their music, YouTube and time on the PC). Lately / used to — "
            "less played does NOT mean they stopped liking it; don't bring this up unless it fits or they ask] "
            + " · ".join(parts) + "\n")


def summary(full: bool = False) -> str:
    d = load()
    groups: dict[str, list[str]] = {}
    for it in _shown(d):
        if it["status"] == "current" and not full and it.get("kind") != "habit":
            continue
        label = it["name"] if it.get("kind") != "habit" else "your nights"
        groups.setdefault(it["status"], []).append(f"{label} ({it['note']})" if full and it.get("note") else label)
    if not groups:
        return ("Nothing's changed that I've noticed yet, sir. I need a few days of your music, YouTube and time "
                "on the PC to see what's new and what's fading.")
    words = {"new": "New lately", "back": "Back again", "later": "You've been up later",
             "earlier": "You've been getting off earlier", "fading": "Less than before",
             "quiet": "Quiet for a while", "dropped": "You said you stopped", "current": "Steady"}
    out = []
    for st in sorted(groups, key=lambda s: _ORDER.get(s, 9)):
        xs = groups[st] if full else groups[st][:4]
        if st in ("later", "earlier"):
            out.append(words[st] + (": " + "; ".join(xs) if full else "."))
        else:
            out.append(f"{words.get(st, st)}: " + (", ".join(xs[:-1]) + " and " + xs[-1] if len(xs) > 1 else xs[0]) + ".")
    return " ".join(out)


def instant(t: str):
    """Instant phrase (works in Keyless mode too): "what have I been into lately?" """
    if re.fullmatch(r"(?:jarvis |hey )?(?:so )?(?:what (?:have|has) i been (?:into|doing|listening to|watching|playing)"
                    r"(?: lately| recently| these days)?|what am i into (?:lately|now|these days)|"
                    r"what(?:'s| is| has) (?:new|changed) (?:with|about) me(?: lately)?|how have i (?:been )?chang(?:ed|ing)"
                    r"(?: lately)?|what (?:have|did) i (?:stop|stopped|quit) (?:doing|listening to|watching|playing)"
                    r"(?: lately)?|what(?:'s| is) different about me(?: lately)?)\??", t.strip().lower()):
        return ("what's changed about him", summary())
    return None


def how_ive_changed(**_) -> str:
    return summary(full=True)


# ── the Memory screen (a vault note, shown in the graph / reader like the rest) ──
def write_vault(d: dict | None = None):
    import brain
    v = brain.vault()
    if not v:
        return
    d = d or load()
    groups: dict[str, list[str]] = {}
    for it in _shown(d):
        name = f"[[{brain._title(it['name'])}]]" if it.get("kind") in ("artist", "channel") else it["name"]
        if it.get("kind") == "habit":
            name = "Late nights"
        since = f" · since {_day(_d(it['since']))}" if it.get("since") else ""
        groups.setdefault(it["status"], []).append(f"- {name} ({it['kind']}) — {it.get('note') or ''}{since}")
    heads = {"new": "New", "back": "Back again", "later": "Later nights than before",
             "earlier": "Earlier nights than before", "fading": "Fading (still there, less than before)",
             "dropped": "Stopped (they said so)", "quiet": "Quiet for a while (less relevant, not disliked)",
             "current": "Steady"}
    lines = ["# Lately", "", "How you've been changing, from your music, YouTube and time on the PC. Jarvis looks "
             "again only when there's something new to go on, and never deletes anything for going quiet. "
             f"Updated {datetime.datetime.now():%b %d, %I:%M %p}.", "",
             "Part of [[Profile]] · [[Jarvis Memory]]"]
    for st in sorted(groups, key=lambda s: _ORDER.get(s, 9)):
        lines += ["", f"## {heads.get(st, st)}"] + groups[st][:25]
    mem = [c for c in d.get("changes", []) if c.get("memory")][-8:]
    if mem:
        lines += ["", "## Memories rewritten"] + [f"- {c['at']}: \"{c['memory'][0]}\" → \"{c['memory'][1]}\"" for c in mem]
    with brain._lock:
        (v / "Lately.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
