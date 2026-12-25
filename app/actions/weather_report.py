import json
import re
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus

BASE = Path(__file__).resolve().parent.parent
WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy", 51: "light drizzle",
       53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain",
       67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "showers",
       81: "showers", 82: "heavy showers", 85: "snow showers", 86: "snow showers", 95: "thunderstorms",
       96: "thunderstorms with hail", 99: "thunderstorms with hail"}


def _cfg() -> dict:
    try:
        return json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


_STATES = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california", "co": "colorado",
    "ct": "connecticut", "de": "delaware", "dc": "district of columbia", "fl": "florida", "ga": "georgia",
    "hi": "hawaii", "id": "idaho", "il": "illinois", "in": "indiana", "ia": "iowa", "ks": "kansas", "ky": "kentucky",
    "la": "louisiana", "me": "maine", "md": "maryland", "ma": "massachusetts", "mi": "michigan", "mn": "minnesota",
    "ms": "mississippi", "mo": "missouri", "mt": "montana", "ne": "nebraska", "nv": "nevada", "nh": "new hampshire",
    "nj": "new jersey", "nm": "new mexico", "ny": "new york", "nc": "north carolina", "nd": "north dakota",
    "oh": "ohio", "ok": "oklahoma", "or": "oregon", "pa": "pennsylvania", "ri": "rhode island", "sc": "south carolina",
    "sd": "south dakota", "tn": "tennessee", "tx": "texas", "ut": "utah", "vt": "vermont", "va": "virginia",
    "wa": "washington", "wv": "west virginia", "wi": "wisconsin", "wy": "wyoming", "ab": "alberta",
    "bc": "british columbia", "mb": "manitoba", "nb": "new brunswick", "nl": "newfoundland and labrador",
    "ns": "nova scotia", "on": "ontario", "pe": "prince edward island", "qc": "quebec", "sk": "saskatchewan"}
_COUNTRIES = {"uk": "gb", "usa": "us", "u.s.": "us", "u.s.a.": "us"}


def _is_home(asked: str, home: str) -> bool:
    a, h = ([x.strip() for x in s.lower().split(",") if x.strip()] for s in (asked, home))
    if not a or not h or a[0] != h[0]:
        return False
    return all(x in h or _STATES.get(x, x) in h or any(_STATES.get(y) == x for y in h) for x in a[1:])


def _place(city: str):
    import requests
    cfg = _cfg()
    home = cfg.get("home_coords") or {}
    hc = (cfg.get("home_city") or home.get("name") or "").lower()
    c = (city or "").strip()
    if (not c or c.lower() in ("here", "home", "my area", "outside", "today", "local") or
            _is_home(c, hc)) and home.get("lat") is not None:
        return home["lat"], home["lon"], home.get("name") or cfg.get("home_city") or "home"
    name = c.split(",")[0].strip()
    want = c.split(",", 1)[1].strip().lower() if "," in c else ""

    def matching(found):
        words = [w.strip() for w in want.split(",") if w.strip()]
        for w in words:
            state = _STATES.get(w, w)
            for test in (lambda x: (x.get("admin1") or "").lower() == state,
                         lambda x: (x.get("country_code") or "").lower() == _COUNTRIES.get(w, w),
                         lambda x: len(w) > 2 and any(w in (x.get(k) or "").lower() for k in ("admin1", "country"))):
                hits = [x for x in found if test(x)]
                if hits:
                    found = hits
                    break
            else:
                return []
        return found
    alt = re.sub(r"^(st|ft|mt)\.?\s+", lambda m: {"st": "Saint ", "ft": "Fort ", "mt": "Mount "}[m.group(1).lower()],
                 name, flags=re.I)
    res, first = [], []
    for n in dict.fromkeys([name, alt]):
        got = requests.get("https://geocoding-api.open-meteo.com/v1/search", timeout=6,
                           params={"name": n, "count": 10, "language": "en"}).json().get("results") or []
        first = first or got
        res = matching(got) if want else got
        if res:
            break
    res = res or first
    if not res:
        return None
    x = res[0]
    return x["latitude"], x["longitude"], ", ".join(v for v in (x.get("name"), x.get("admin1")) if v)


def _warnings(lat, lon) -> str:
    try:
        import requests
        r = requests.get("https://api.weather.gov/alerts/active", timeout=6,
                         params={"point": f"{round(lat, 4)},{round(lon, 4)}"},
                         headers={"User-Agent": "Jarvis desktop assistant (weather)", "Accept": "application/geo+json"})
        if r.status_code != 200:
            return ""
        seen, out = set(), []
        for f in r.json().get("features") or []:
            pr = f.get("properties") or {}
            ev = (pr.get("event") or "").strip()
            if not ev or ev in seen:
                continue
            seen.add(ev)
            until = ""
            try:
                import datetime as _dt
                end = _dt.datetime.fromisoformat((pr.get("ends") or pr.get("expires") or "").replace("Z", "+00:00"))
                until = " until " + end.astimezone().strftime("%a %I:%M %p").replace(" 0", " ")
            except Exception:
                pass
            out.append(ev + until)
        return ("Official warnings there now: " + "; ".join(out[:4])) if out else \
            "No official weather warnings there right now (US National Weather Service)"
    except Exception:
        return ""


def weather_action(parameters: dict, player=None, session_memory=None):
    p = parameters or {}
    city = str(p.get("city") or p.get("query") or p.get("location") or p.get("place") or "").strip()
    when = (p.get("time") or "today").strip().lower()
    if p.get("show"):
        import browsers
        browsers.open_url(f"https://www.google.com/search?q={quote_plus('weather ' + city + ' ' + when)}")
        return f"Showing the weather for {city or 'here'}."
    try:
        import requests
        place = _place(city)
        if not place:
            return f"I couldn't find a place called '{city}'."
        lat, lon, name = place
        unit = (_cfg().get("temperature_unit") or "fahrenheit").lower()
        u = "°F" if unit.startswith("f") else "°C"
        r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 7,
            "temperature_unit": "fahrenheit" if u == "°F" else "celsius", "wind_speed_unit": "mph" if u == "°F" else "kmh",
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        }).json()
        cur, d = r.get("current") or {}, r.get("daily") or {}
        days = d.get("time") or []

        def day(i, label):
            return (f"{label}: high {round(d['temperature_2m_max'][i])}{u}, low {round(d['temperature_2m_min'][i])}{u}, "
                    f"{WMO.get(d['weather_code'][i], 'mixed')}, {d['precipitation_probability_max'][i] or 0}% chance of rain")
        out = [f"Weather for {name}. Now: {round(cur.get('temperature_2m', 0))}{u} (feels like "
               f"{round(cur.get('apparent_temperature', 0))}{u}), {WMO.get(cur.get('weather_code'), 'mixed')}"]
        if days:
            out.append(day(0, "Today"))
        if len(days) > 1:
            out.append(day(1, "Tomorrow"))
        if any(w in when for w in ("week", "weekend", "days", "next")):
            import datetime as _dt
            for i in range(2, len(days)):
                out.append(day(i, _dt.date.fromisoformat(days[i]).strftime("%A")))
        warn = _warnings(lat, lon)
        if warn:
            out.append(warn)
        return ". ".join(out) + (". (Answer only what they asked, in one short sentence. For anything these numbers "
                                 "don't cover, web_search it yourself now; never tell them to search.)")
    except Exception as e:
        return f"Couldn't get the weather right now ({str(e)[:80]})."
