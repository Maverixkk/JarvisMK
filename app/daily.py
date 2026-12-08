"""Daily touches: a greeting with the weather on the first launch of the day, and
announcing apps/games as they get installed.

Location: "home_city" in config/api_keys.json (e.g. "Austin, Texas"), else where
your second brain says you live, else a rough guess from your internet connection.
Weather comes from Open-Meteo (free, no key).
"""
import datetime
import time
import json
import re
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CFG = BASE_DIR / "config" / "api_keys.json"
STATE = BASE_DIR / "config" / "state.json"
KNOWN_APPS = BASE_DIR / "config" / "known_apps.json"
_lock = threading.Lock()

_JUNK = re.compile(r"\b(uninstall|uninstaller|readme|read me|help|website|documentation|manual|license|"
                   r"release notes|changelog|support|feedback|repair|setup|updater|crash ?reporter|"
                   r"command prompt|debug|safe mode|\(x86\)|settings)\b", re.I)

WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "rain showers",
       81: "rain showers", 82: "violent rain showers", 85: "snow showers", 86: "heavy snow showers",
       95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ── first launch of the day ──────────────────────────────────────────────────
DAY_STARTS_AT = 5      # before 5 AM still counts as the night before (staying up late isn't "tomorrow")


def your_day() -> str:
    return (datetime.datetime.now() - datetime.timedelta(hours=DAY_STARTS_AT)).date().isoformat()


def first_launch_today() -> bool:
    """True once per day (and records it). A 'day' runs 5 AM to 5 AM."""
    with _lock:
        st = _read(STATE)
        today = your_day()
        if st.get("last_greeting") == today:
            return False
        st["last_greeting"] = today
        _write(STATE, st)
        return True


# ── weather ──────────────────────────────────────────────────────────────────
def _city() -> str:
    city = _read(CFG).get("home_city")
    if city:
        return city
    try:
        import brain
        v = brain.vault()
        if v:
            text = (v / "Jarvis Memory.md").read_text(encoding="utf-8")
            m = re.search(r"lives? in ([A-Z][\w .'-]+(?:,\s*[A-Z][\w .'-]+)?)", text)
            if m:
                return m.group(1).strip(" .")
    except Exception:
        pass
    return ""


def _coords():
    import requests
    cfg_all = _read(CFG)
    if cfg_all.get("home_coords"):                      # exact location set in config
        c = cfg_all["home_coords"]
        return {"lat": c["lat"], "lon": c["lon"], "name": c.get("name") or cfg_all.get("home_city", "home")}
    cfg = _read(STATE)
    city = _city()
    if cfg.get("coords") and cfg.get("coords_for") == city:
        return cfg["coords"]
    lat = lon = name = None
    if city:
        place, _, region = (p.strip() for p in city.partition(","))
        best = None
        for q in dict.fromkeys([place, re.sub(r"^St\.?\s", "Saint ", place), re.sub(r"^Saint\s", "St. ", place)]):
            try:
                res = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                                   params={"name": q, "count": 20, "language": "en"}, timeout=6).json()
            except Exception:
                continue
            hits = res.get("results") or []
            if region:   # only accept a place in the right state/country (no Austin, Minnesota)
                hits = [h for h in hits if region.lower() in
                        f"{h.get('admin1', '')} {h.get('country', '')} {h.get('country_code', '')}".lower()]
            if hits:
                best = hits[0]
                break
        if best:
            lat, lon, name = best["latitude"], best["longitude"], best["name"]
    if lat is None:
        try:
            ip = requests.get("https://ipapi.co/json/", timeout=6).json()
            lat, lon, name = ip.get("latitude"), ip.get("longitude"), ip.get("city")
        except Exception:
            return None
    if lat is None:
        return None
    coords = {"lat": lat, "lon": lon, "name": name}
    with _lock:
        st = _read(STATE)
        st["coords"], st["coords_for"] = coords, city
        _write(STATE, st)
    return coords


def weather() -> dict | None:
    import requests
    c = _coords()
    if not c:
        return None
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
        "latitude": c["lat"], "longitude": c["lon"], "timezone": "auto", "forecast_days": 1,
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m,is_day",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code,sunset",
    }).json()
    cur, day = r.get("current", {}), r.get("daily", {})
    first = lambda k: (day.get(k) or [None])[0]
    return {
        "place": c.get("name"),
        "now": f"{round(cur.get('temperature_2m', 0))}°F, feels like {round(cur.get('apparent_temperature', 0))}°F, "
               f"{WMO.get(cur.get('weather_code'), 'unknown sky')}, wind {round(cur.get('wind_speed_10m', 0))} mph, "
               f"humidity {cur.get('relative_humidity_2m')}%, {'daytime' if cur.get('is_day') else 'dark out'}",
        "today": f"high {round(first('temperature_2m_max') or 0)}°F, low {round(first('temperature_2m_min') or 0)}°F, "
                 f"{WMO.get(first('weather_code'), '')}, {first('precipitation_probability_max')}% chance of rain, "
                 f"sunset {str(first('sunset') or '')[-5:]}",
    }


# ── new apps ─────────────────────────────────────────────────────────────────
def new_apps() -> list[str]:
    """Apps/games added to the Start menu since last check. The first ever check only remembers."""
    from actions import direct_control as dc
    dc.index_apps()
    current = {n for n in dc._start_apps if not _JUNK.search(n)}
    if not current:
        return []
    with _lock:
        known = set(_read(KNOWN_APPS).get("apps") or [])
        added = sorted(current - known) if known else []
        # Nov 15 ("<game> has finished installing" — "no it hasnt its at 16%"): Steam adds the Start-menu
        # shortcut when the download STARTS. A Steam game that's still downloading isn't new yet: it's left out
        # (and not remembered), so it's announced when Steam says it's really installed.
        waiting = {a for a in added if _still_downloading(dc._start_names.get(a, a))}
        added = [a for a in added if a not in waiting]
        if (current - waiting) - known:
            _write(KNOWN_APPS, {"apps": sorted(known | (current - waiting))})
    return [dc._start_names.get(a, a) for a in added]


def _still_downloading(name: str) -> bool:
    """A Steam game whose own manifest says it isn't fully installed yet (still downloading / installing)."""
    import re
    try:
        from actions import steam_games as sg
        root = sg.steam_dir()
        if not root:
            return False
        want = re.sub(r"[^a-z0-9]", "", name.lower())
        for lib in sg._libraries(root):
            for acf in lib.glob("appmanifest_*.acf"):
                txt = acf.read_text(encoding="utf-8", errors="ignore")
                n = re.search(r'"name"\s+"([^"]+)"', txt)
                if not n or re.sub(r"[^a-z0-9]", "", n.group(1).lower()) != want:
                    continue
                f = re.search(r'"StateFlags"\s+"(\d+)"', txt)
                flags = int(f.group(1)) if f else 4
                return not (flags & 4) or bool(flags & (2 | 256 | 512 | 1024))
    except Exception:
        return False
    return False


def installed_line(apps: list[str]) -> str:
    if not apps:
        return ""
    if len(apps) == 1:
        return f"{apps[0]} has finished installing, sir."
    if len(apps) <= 3:
        return f"{', '.join(apps[:-1])} and {apps[-1]} have been installed, sir."
    return f"{len(apps)} new apps were installed, sir, including {apps[0]} and {apps[1]}."


# ── the greeting ─────────────────────────────────────────────────────────────
# Nov 11 ("this is WAY too long"): the greeting is now short — the time of day, the weather in a few words, and only
# the one or two things that matter most (a crash / power loss, homework or a deadline today, the next event).
# Everything else (game updates, new apps, the rest of the briefing, a new video to offer) waits for "what else?".
REST = {}                 # what the short greeting left out, for "what else?"
ON_OFFER = [None]         # set by main: remember a video he offered (so "yes" plays it)
_TOP = __import__("re").compile(r"lost power|crash|unexpected|shut ?down|homework|due|test|quiz|exam|deadline|"
                                r"assignment|project", __import__("re").I)


def greeting(apps: list[str], wx: dict | None, video: dict | None = None, events: list | None = None,
             more: list | None = None) -> str:
    now = datetime.datetime.now()
    part = "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
    facts = [f"Local time: {now:%A %I:%M %p} (good {part})."]
    if wx:
        facts.append(f"Weather in {wx['place']}: now {wx['now']}; today {wx['today']}.")
    top = [m for m in (more or []) if _TOP.search(m)]
    if top:
        facts.append("Most important (mention only these, as briefly as possible): " + " ".join(top))
    soon = []
    for e in events or []:
        try:
            if not e["all_day"] and (e["start"].astimezone() - now.astimezone()).total_seconds() < 3 * 3600:
                soon.append(f"{e['title']} at {e['start'].astimezone().strftime('%I:%M %p').lstrip('0')}")
        except Exception:
            pass
    if soon:
        facts.append("Coming up soon on their calendar: " + soon[0] + ".")
    REST.clear()
    REST.update(at=time.time(), apps=list(apps or []), events=list(events or []), wx=wx, video=video,
                more=[m for m in (more or []) if m not in top])
    try:
        import claude_client as cc
        rules = ("You are J.A.R.V.I.S., a calm British butler AI, greeting the user the first time they start their PC "
                 "today. Be VERY short: one or two short sentences, at most 25 words in total. Greet them for the time "
                 "of day, the weather in a few words (one number at most, mention rain only if it's coming), then ONLY "
                 "the 'most important' items and a soon calendar event if given, each in a few words. Nothing else, no "
                 "questions, never say 'Jarvis', no emoji or markdown, 'sir' at most once.")
        text = cc.complete("\n".join(facts), system=rules, max_tokens=90).strip()
        if text:
            return text
    except Exception as e:
        print(f"[Daily] greeting via Claude failed: {e}")
    line = f"Good {part}, sir."
    if wx:
        line += f" {wx['now'].split(',')[0]} out."
    if top:
        line += " " + top[0][:120]
    return line


def rest_line() -> str:
    """'What else?' after the greeting: everything the short greeting left out (and the video offer)."""
    if not REST or time.time() - REST.get("at", 0) > 6 * 3600:
        return ""
    apps, events, more, video = REST.get("apps"), REST.get("events"), REST.get("more"), REST.get("video")
    facts = []
    if apps:
        facts.append("Installed since the user last ran you: " + ", ".join(apps[:5]) + ".")
    if events:
        items = [f"{e['title']} ({'all day' if e['all_day'] else e['start'].astimezone().strftime('%I:%M %p').lstrip('0')})"
                 for e in events[:4]]
        facts.append("On their calendar for the rest of today: " + "; ".join(items) + ".")
    if more:
        facts.append("Also: " + " ".join(more))
    if video:
        age = video.get("age_hours", 0)
        when = "in the last hour" if age < 1 else f"{age} hours ago" if age < 24 else f"{age // 24} day(s) ago"
        facts.append(f"New video from {video['channel']} (a channel they watch a lot), posted {when}: "
                     f"\"{video['title']}\". Description: {video.get('description', '')[:300]}")
    REST.clear()
    if not facts:
        return "That's everything, sir."
    try:
        import claude_client as cc
        rules = ("You are J.A.R.V.I.S., a calm British butler AI. The user asked 'what else?' after your short morning "
                 "greeting. Tell them the rest, briefly, most important first, max 50 words, no lists of numbers, "
                 "'sir' at most once, never say 'Jarvis', no emoji or markdown."
                 + (" If there's a new video, END by asking in a few words if they'd like it put on." if video else ""))
        text = cc.complete("\n".join(facts), system=rules, max_tokens=160).strip()
    except Exception as e:
        print(f"[Daily] what else: {e}")
        text = ""
    if not text:
        text = " ".join(f for f in facts if not f.startswith("New video"))[:300]
        if video:
            text += f" {video['channel']} posted \"{video['title']}\". Put it on?"
    if video and ON_OFFER[0] and text.rstrip().endswith("?"):
        try:
            ON_OFFER[0](video, text)
        except Exception as e:
            print(f"[Daily] offer: {e}")
    return text
