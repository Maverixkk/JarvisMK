"""GAMING (Nov 12): "how did I do today?" and "tell the squad I'm on".

How did I do today:
  * Time played — Jarvis notices when Fortnite (any game he clips) opens and closes, and adds it up per day.
    Works with no setup.
  * Wins / eliminations / matches today — from Fortnite's public stats (fortnite-api.com, a free key). Fortnite
    only gives totals, so he notes your totals the first time you play each day and "today" is the difference.
    Setup once: "my Epic name is …" and a free key from dash.fortnite-api.com ("my fortnite stats key is …",
    typed with Right Ctrl). Your stats must be public: Fortnite → Settings → Account and Privacy → "Show on Career
    Leaderboard" on.

Squad:
  * "my squad is <Discord chat name>" once. Then "tell the squad I'm on" (or "tell the squad <anything>") sends it
    in that chat through Discord on your PC (the same as any Discord message he sends for you, read-back setting
    included).
  * When Fortnite opens he asks "Tell the squad you're on?" (not in quiet mode). "Always tell the squad" makes
    him just send it; "stop asking about the squad" turns the question off.
"""
import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "gaming.json"
_lock = threading.Lock()
_open = {}                     # game -> when it opened (this run)
ASK = [None]                   # set by main: notice(text, question=True) for the squad question
ASK_YES = [None]               # set by main: what "yes" does next (quick_commands.ask_yes)
DEFAULT_MSG = "I'm on, hop on"


def _load() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    STORE.parent.mkdir(exist_ok=True)
    STORE.write_text(json.dumps(d, indent=1), encoding="utf-8")


def _today() -> str:
    return datetime.date.today().isoformat()


def _pretty(exe: str) -> str:
    return {"fortniteclient-win64-shipping.exe": "Fortnite"}.get((exe or "").lower(), Path(exe or "game").stem)


# ── time played ────────────────────────────────────────────────────────────────────────────────────────────
def game_opened(exe: str):
    name = _pretty(exe)
    _open[name] = time.time()
    if name == "Fortnite":
        threading.Thread(target=_day_snapshot, daemon=True, name="fn-snapshot").start()
        _squad_on_open()


def game_closed(exe: str | None = None):
    for name in list(_open) if exe is None else [_pretty(exe)]:
        t0 = _open.pop(name, None)
        if t0:
            _add_time(name, time.time() - t0)


def _add_time(name: str, secs: float):
    with _lock:
        d = _load()
        day = d.setdefault("played", {}).setdefault(_today(), {})
        day[name] = day.get(name, 0) + int(secs)
        for k in sorted(d["played"])[:-30]:               # (keep a month)
            d["played"].pop(k, None)
        _save(d)


def played_today(name: str = "Fortnite") -> int:
    secs = _load().get("played", {}).get(_today(), {}).get(name, 0)
    if name in _open:
        secs += int(time.time() - _open[name])
    return secs


def _hm(secs: int) -> str:
    h, m = secs // 3600, secs % 3600 // 60
    if h and m:
        return f"{h} hour{'s' if h > 1 else ''} {m} minute{'s' if m != 1 else ''}"
    if h:
        return f"{h} hour{'s' if h > 1 else ''}"
    return f"{max(1, m)} minute{'s' if m != 1 else ''}" if secs >= 30 else "under a minute"


# ── Fortnite stats ─────────────────────────────────────────────────────────────────────────────────────────
def _cfg() -> dict:
    try:
        return json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _type_key_hint() -> str:
    try:
        import hotkeys
        k = hotkeys.key_label("type")
    except Exception:
        k = "Right Ctrl"
    return f" ({k} to type)" if k else ""


def _fetch() -> dict:
    """Lifetime totals {wins, kills, matches, minutes} — raises with a reason the user can act on."""
    c = _cfg()
    name, key = (c.get("fortnite_name") or "").strip(), (c.get("fortnite_api_key") or "").strip()
    if not name:
        raise RuntimeError("I don't know your Epic name yet. Say 'my Epic name is' and your name.")
    if not key:
        raise RuntimeError("I need a free stats key from dash.fortnite-api.com first. Type 'my fortnite stats key is' "
                           "and paste it" + _type_key_hint() + ".")
    import requests
    r = requests.get("https://fortnite-api.com/v2/stats/br/v2", params={"name": name, "timeWindow": "lifetime"},
                     headers={"Authorization": key}, timeout=12)
    if r.status_code == 403:
        raise RuntimeError("Your Fortnite stats are private. In Fortnite: Settings, Account and Privacy, turn on "
                           "'Show on Career Leaderboard'.")
    if r.status_code == 404:
        raise RuntimeError(f"Fortnite doesn't know an account called {name}. Is that your exact Epic name?")
    if r.status_code in (401, 400) and "key" in r.text.lower():
        raise RuntimeError("The stats key didn't work. Check the one from dash.fortnite-api.com.")
    r.raise_for_status()
    o = (((r.json().get("data") or {}).get("stats") or {}).get("all") or {}).get("overall") or {}
    return {"wins": int(o.get("wins") or 0), "kills": int(o.get("kills") or 0), "matches": int(o.get("matches") or 0),
            "minutes": int(o.get("minutesPlayed") or 0), "at": time.time()}


def _day_snapshot(force: bool = False):
    """Your totals at the start of today (first time Fortnite opens / first ask), so 'today' = now - then."""
    with _lock:
        d = _load()
        if not force and (d.get("start") or {}).get("day") == _today():
            return d["start"]
    try:
        snap = _fetch()
    except Exception as e:
        print(f"[Gaming] stats: {e}")
        return None
    snap["day"] = _today()
    with _lock:
        d = _load()
        if (d.get("start") or {}).get("day") != _today() or force:
            d["start"] = snap
            _save(d)
        return d["start"]


def how_did_i_do(**_) -> str:
    played = played_today("Fortnite")
    time_part = f"You've played {_hm(played)} of Fortnite today." if played else "You haven't played Fortnite today."
    start = _load().get("start") or {}
    try:
        now = _fetch()
    except Exception as e:
        return f"{time_part} {e}" if "Epic name" in str(e) or "key" in str(e) else f"{time_part} (Stats: {e})"
    if start.get("day") != _today():
        _day_snapshot(force=True)
        return (f"{time_part} I've only just started counting today's games, so ask me again after a match or two. "
                f"All time: {now['wins']} wins, {now['kills']} eliminations.")
    w, k, m = now["wins"] - start["wins"], now["kills"] - start["kills"], now["matches"] - start["matches"]
    if m <= 0:
        return f"{time_part} No finished matches showing yet today (Fortnite's stats can lag a few minutes)."
    return (f"{time_part} {m} match{'es' if m != 1 else ''}, {w} win{'s' if w != 1 else ''}, "
            f"{k} elimination{'s' if k != 1 else ''}" + (f", {k / m:.1f} a game." if m > 1 else "."))


def set_epic_name(name: str) -> str:
    import voice_io
    name = (name or "").strip().strip(".")
    if not name:
        return "What's your Epic name?"
    voice_io._set_cfg("fortnite_name", name)
    with _lock:
        d = _load()
        d.pop("start", None)
        _save(d)
    return f"Your Epic name's {name}." + ("" if _cfg().get("fortnite_api_key") else
                                                   " I still need a free stats key from dash.fortnite-api.com.")


def set_stats_key(key: str) -> str:
    import voice_io
    key = (key or "").strip()
    if len(key) < 20:
        return "That doesn't look like a full key. Paste the whole thing from dash.fortnite-api.com."
    voice_io._set_cfg("fortnite_api_key", key)
    return "Stats key saved." + ("" if _cfg().get("fortnite_name") else " Now tell me your Epic name.")


# ── the squad ──────────────────────────────────────────────────────────────────────────────────────────────
def squad() -> dict:
    return _load().get("squad") or {}


def set_squad(to: str = "", message: str = "", auto=None) -> str:
    with _lock:
        d = _load()
        sq = d.setdefault("squad", {})
        if to:
            sq["to"] = to.strip()
        if message:
            sq["message"] = message.strip()
        if auto is not None:
            sq["auto"] = auto
        _save(d)
    if to:
        return f"Okay, your squad is the {to} chat on Discord."
    if auto == "always":
        return "I'll tell the squad you're on whenever you open Fortnite."
    if auto == "never":
        return "I won't ask about the squad any more. 'Tell the squad I'm on' still works."
    if auto == "ask":
        return "I'll ask before telling the squad when you open Fortnite."
    return "Saved."


def tell_squad(message: str = "", confirmed: bool = False, **_) -> str:
    sq = squad()
    if not sq.get("to"):
        return "Which Discord chat is your squad? Say 'my squad is' and the chat's name."
    msg = (message or "").strip() or sq.get("message") or DEFAULT_MSG
    from actions import discord_pc
    r = discord_pc.discord_message(to=sq["to"], message=msg, confirmed=confirmed)
    if r.startswith("NOT SENT YET. Read it back"):         # their read-back setting: ask, and "yes" sends it
        if ASK_YES[0]:
            ASK_YES[0](lambda: tell_squad(message, confirmed=True))
        return f"Send \"{msg}\" to {sq['to']} on Discord?"
    if r.startswith("NOT SENT"):                           # (those lines are written for the AI: say it plainly)
        m = re.search(r"opened the chat '([^']+)'", r)
        return (f"I couldn't find {sq['to']} in Discord (it opened {m.group(1)} instead), so nothing was sent."
                if m else "Nothing was sent: Discord didn't find your squad's chat. Check the name with 'my squad is …'.")
    return r


def _squad_on_open():
    sq = squad()
    if not sq.get("to") or sq.get("auto") == "never" or _load().get("squad_told") == _today():
        return
    with _lock:
        d = _load()
        d["squad_told"] = _today()                       # (once a day, not every time the game restarts)
        _save(d)
    if sq.get("auto") == "always":
        r = tell_squad(confirmed=True)
        print(f"[Gaming] squad: {r}")
        return
    try:
        import voice_io
        if voice_io.talk_mode() == "quiet":
            return
    except Exception:
        pass
    if ASK[0]:
        if ASK_YES[0]:
            ASK_YES[0](lambda: tell_squad(confirmed=True))     # (their "yes" is the go-ahead)
        ASK[0]("Tell the squad you're on?")


def gaming(action: str = "today", to: str = "", message: str = "", name: str = "", key: str = "", item: str = "",
           at: str = "", nightly: bool = False, **_) -> str:
    a = (action or "today").lower()
    if a == "shop":
        return shop_today()
    if a == "shop_watch":
        return shop_watch(item)
    if a == "shop_unwatch":
        return shop_watch(item, stop=True)
    if a in ("status", "down", "servers"):
        return fortnite_status()
    if a == "bedtime":
        return set_bedtime(at, nightly)
    if a == "bedtime_off":
        return set_bedtime(off=True)
    if a in ("today", "stats", "how_did_i_do"):
        return how_did_i_do()
    if a in ("time", "played"):
        p = played_today()
        return f"You've played {_hm(p)} of Fortnite today." if p else "You haven't played Fortnite today."
    if a in ("tell_squad", "squad"):
        return tell_squad(message)
    if a == "set_squad":
        return set_squad(to=to, message=message)
    if a in ("squad_always", "squad_never", "squad_ask"):
        return set_squad(auto=a.split("_")[1])
    if a == "epic_name":
        return set_epic_name(name)
    if a == "stats_key":
        return set_stats_key(key)
    return "I can tell you how you did today, how long you've played, or tell your squad you're on."


TOOLS = {"gaming": gaming}
DECLARATIONS = [{
    "name": "gaming",
    "description": ("Their gaming. action 'today' = 'how did I do today' (Fortnite time played, matches, wins, "
                    "eliminations today); 'time' = how long they've played today; 'tell_squad' = send their squad's "
                    "Discord chat a message ('tell the squad I'm on', message = what to say, default 'I'm on, hop "
                    "on'); 'set_squad' (to = the Discord chat's name, message = their usual line); 'squad_always' / "
                    "'squad_ask' / 'squad_never' = when Fortnite opens: send it / ask first / don't ask; 'epic_name' "
                    "(name) and 'stats_key' (key, from dash.fortnite-api.com) = stats setup; 'shop' = what's in the "
                    "Fortnite item shop today; 'shop_watch' (item) = 'tell me when X is in the shop'; 'shop_unwatch'; "
                    "'status' = 'is Fortnite down' / 'why can't I connect' (Epic's servers vs their internet); "
                    "'bedtime' (at = '11 pm', nightly = every night) = 'kick me off at 11': warnings only, nothing "
                    "is closed; 'bedtime_off'."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "today | time | tell_squad | set_squad | squad_always | squad_ask | squad_never | epic_name | stats_key | shop | shop_watch | shop_unwatch | status | bedtime | bedtime_off"},
        "to": {"type": "string"}, "message": {"type": "string"}, "name": {"type": "string"}, "key": {"type": "string"},
        "item": {"type": "string"}, "at": {"type": "string"}, "nightly": {"type": "boolean"}},
        "required": ["action"]},
}]


# ── the Fortnite item shop (Nov 12): "what's in the shop?", "tell me when X is in the shop" ──────────────────
SHOP_URL = "https://fortnite-api.com/v2/shop"          # (no key needed; the shop changes at 00:00 UTC = 7 pm here)


def _entry_names(e: dict) -> list:
    """Every item's name in one shop entry (outfits, emotes, songs, cars, LEGO kits…)."""
    names = []
    for key in ("brItems", "items", "tracks", "instruments", "cars", "legoKits"):
        for it in e.get(key) or []:
            n = it.get("name") or it.get("title")
            if n:
                names.append(str(n))
    return names


def shop_items() -> list:
    """[(names in the entry, bundle name or "", price, section)] for today's shop."""
    import requests
    r = requests.get(SHOP_URL, timeout=15)
    r.raise_for_status()
    out = []
    for e in (r.json().get("data") or {}).get("entries") or []:
        names = _entry_names(e)
        bundle = ((e.get("bundle") or {}).get("name") or "") if isinstance(e.get("bundle"), dict) else ""
        if names or bundle:
            out.append((names, bundle, e.get("finalPrice"), ((e.get("layout") or {}).get("name") or "")))
    return out


def _rarity_first(items: list) -> list:
    return sorted(items, key=lambda x: -(x[2] or 0))


def shop_today(**_) -> str:
    try:
        items = shop_items()
    except Exception as e:
        return f"I couldn't get today's Fortnite shop: {e}"
    if not items:
        return "The Fortnite shop came back empty. It might be changing over right now."
    picks, seen = [], set()
    for names, bundle, price, _sec in _rarity_first(items):          # bundles and the priciest items first
        label = bundle or names[0]
        if label.lower() in seen:
            continue
        seen.add(label.lower())
        picks.append(f"{label}" + (f" ({price} V-Bucks)" if price else ""))
        if len(picks) == 6:
            break
    watch = [w for w in _load().get("shop_watch", []) if _in_shop(w, items)]
    head = "Something you're waiting for is in: " + ", ".join(watch) + ". " if watch else ""
    return f"{head}Today's shop has {len(items)} things, including " + ", ".join(picks) + "."


def _in_shop(want: str, items: list) -> str:
    w = want.lower()
    for names, bundle, _p, _s in items:
        for n in names + ([bundle] if bundle else []):
            if w == n.lower() or (len(w) > 3 and w in n.lower()):
                return n
    return ""


def shop_watch(item: str = "", stop: bool = False) -> str:
    item = (item or "").strip().strip(".")
    with _lock:
        d = _load()
        w = d.setdefault("shop_watch", [])
        if stop:
            keep = [x for x in w if item.lower() not in x.lower()] if item else []
            gone = len(w) - len(keep)
            d["shop_watch"] = keep
            _save(d)
            return f"Stopped watching the shop for {item or 'everything'}." if gone else f"I wasn't watching for {item}."
        if not item:
            return "Watching the shop for: " + ", ".join(w) + "." if w else "I'm not watching the shop for anything."
        if item.lower() not in [x.lower() for x in w]:
            w.append(item)
            _save(d)
    try:
        hit = _in_shop(item, shop_items())
    except Exception:
        hit = ""
    return (f"{hit} is in the shop right now. I'll also tell you whenever it comes back." if hit else
            f"I'll tell you when {item} is in the Fortnite shop. I check every evening when it changes.")


def _shop_check(notice):
    d = _load()
    if not d.get("shop_watch"):
        return
    day = datetime.datetime.utcnow().date().isoformat()          # (the shop's own day)
    if d.get("shop_checked") == day:
        return
    try:
        items = shop_items()
    except Exception as e:
        print(f"[Gaming] shop: {e}")
        return
    hits = [h for h in (_in_shop(w, items) for w in d["shop_watch"]) if h]
    with _lock:
        d = _load()
        d["shop_checked"] = day
        _save(d)
    if hits:
        import offers
        offers.say(notice, f"{' and '.join(hits)} {'is' if len(hits) == 1 else 'are'} in the Fortnite shop today.", "gaming:shop")


# ── is Fortnite down? (Nov 12) ─────────────────────────────────────────────────────────────────────────────
STATUS_URL = "https://status.epicgames.com/api/v2/summary.json"


def _internet_ok() -> bool:
    import requests
    for url in ("https://www.google.com/generate_204", "https://cloudflare.com/cdn-cgi/trace"):
        try:
            if requests.get(url, timeout=6).status_code < 400:
                return True
        except Exception:
            continue
    return False


def fortnite_status(**_) -> str:
    import requests
    try:
        data = requests.get(STATUS_URL, timeout=10).json()
    except Exception:
        return ("Your internet looks fine, but I couldn't reach Epic's status page." if _internet_ok() else
                "It's your internet: I can't reach anything online right now.")
    comps = data.get("components") or []
    groups = {c.get("id"): c.get("name", "") for c in comps if c.get("group")}
    fn = [c for c in comps if "fortnite" in (c.get("name") or "").lower()
          or "fortnite" in groups.get(c.get("group_id"), "").lower()]
    bad = [c for c in fn if (c.get("status") or "operational") != "operational" and not c.get("group")]
    incidents = [i for i in data.get("incidents") or [] if "fortnite" in json.dumps(i).lower()
                 and (i.get("status") or "") not in ("resolved", "completed", "postmortem")]
    word = {"degraded_performance": "slow", "partial_outage": "partly down", "major_outage": "down",
            "under_maintenance": "under maintenance"}
    if bad or incidents:
        parts = [f"{c['name']} is {word.get(c.get('status'), c.get('status'))}" for c in bad[:4]]
        if incidents:
            parts.append(f"Epic says: {incidents[0].get('name')}")
        return "It's Epic, not you. " + "; ".join(parts) + "."
    if not _internet_ok():
        return "Fortnite's servers are fine. It's your internet: I can't reach anything else either."
    return "Fortnite's servers are all up and your internet works, so it may be just your game. Try restarting it."


# ── bedtime (Nov 12): "kick me off at 11" — reminders only, nothing is closed or blocked ─────────────────────
def _parse_clock(s: str):
    """'11' / '11 pm' / '10:30' / '12' / '1 am' -> (hour, minute). Without am/pm it's a bedtime: 5-11 means the
    evening, 12 means midnight, 1-4 means the small hours."""
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?", s or "")
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
    if ap:
        if h > 12:
            return None
        h = h % 12 + (12 if ap == "pm" else 0)
    elif h == 12:
        h = 0
    elif 5 <= h <= 11:
        h += 12
    if h > 23 or mi > 59:
        return None
    return h, mi


def _when_words(h: int, mi: int) -> str:
    return datetime.time(h, mi).strftime("%I:%M %p").lstrip("0").replace(":00", "")


def set_bedtime(at: str = "", nightly: bool = False, off: bool = False) -> str:
    with _lock:
        d = _load()
        if off:
            d.pop("bedtime", None)
            _save(d)
            return "Bedtime reminders off."
        hm = _parse_clock(at)
        if not hm:
            return "What time? Say something like 'kick me off at 11'."
        d["bedtime"] = {"h": hm[0], "m": hm[1], "nightly": bool(nightly), "set": _today(), "said": []}
        _save(d)
    return (f"Okay. I'll warn you 10 minutes before {_when_words(*hm)}, and again at {_when_words(*hm)}"
            + (" every night." if nightly else " tonight.") + " I won't close anything.")


def _bedtime_check(notice, now=None):
    now = now or datetime.datetime.now()
    d = _load()
    b = d.get("bedtime")
    if not b:
        return
    target = now.replace(hour=b["h"], minute=b["m"], second=0, microsecond=0)
    if target - now > datetime.timedelta(hours=12):          # (an 11 pm bedtime checked at 00:30 = last night's)
        target -= datetime.timedelta(days=1)
    elif now - target > datetime.timedelta(hours=12):
        target += datetime.timedelta(days=1)
    key = target.date().isoformat()
    said = b.get("said") or []
    mins = (target - now).total_seconds() / 60
    say = None
    if 0 < mins <= 10 and f"{key} warn" not in said:
        say, tag = f"Ten minutes until {_when_words(b['h'], b['m'])}, sir. Time to finish this game.", "warn"
    elif -20 < mins <= 0 and f"{key} now" not in said:
        say, tag = f"It's {_when_words(b['h'], b['m'])}. Time to wrap up for the night.", "now"
    elif mins <= -20 and f"{key} late" not in said and _open:
        say, tag = "You're still playing, sir. It's well past the time you set.", "late"
    if not say:
        if mins <= -60 and not b.get("nightly") and f"{key} now" in said:
            with _lock:
                d = _load()
                d.pop("bedtime", None)                       # (just tonight: done)
                _save(d)
        return
    with _lock:
        d = _load()
        if d.get("bedtime"):
            d["bedtime"]["said"] = (said + [f"{key} {tag}"])[-12:]
            _save(d)
    import offers
    offers.say(notice, say, "gaming:bedtime")


# ── the background check (shop watch, bedtime) ─────────────────────────────────────────────────────────────
_started = [False]


def start(notice):
    if _started[0]:
        return
    _started[0] = True

    def loop():
        last_shop = 0.0
        while True:
            try:
                _bedtime_check(notice)
                if time.time() - last_shop > 3600:
                    last_shop = time.time()
                    _shop_check(notice)
            except Exception as e:
                print(f"[Gaming] {e}")
            time.sleep(30)
    threading.Thread(target=loop, daemon=True, name="gaming").start()
