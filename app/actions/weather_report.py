"""Weather — real numbers (Open-Meteo, free, no key): now, today's high/low and rain, tomorrow, the next days.
Spoken from the numbers; the browser only opens when they ask to SEE it ("show me the weather")."""
import json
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


def _place(city: str):
    """(lat, lon, name) — home if no city (or the home city), else looked up by name."""
    import requests
    cfg = _cfg()
    home = cfg.get("home_coords") or {}
    hc = (cfg.get("home_city") or home.get("name") or "").lower()
    c = (city or "").strip()
    if (not c or c.lower() in ("here", "home", "my area", "outside", "today", "local") or
            (hc and c.lower().split(",")[0] in hc)) and home.get("lat") is not None:
        return home["lat"], home["lon"], home.get("name") or cfg.get("home_city") or "home"
    r = requests.get("https://geocoding-api.open-meteo.com/v1/search", timeout=6,
                     params={"name": c.split(",")[0].strip(), "count": 5, "language": "en"}).json()
    res = r.get("results") or []
    if "," in c and res:                                   # "Portland, ME": prefer the matching state/country
        want = c.split(",", 1)[1].strip().lower()
        res = sorted(res, key=lambda x: not any(want in (x.get(k) or "").lower() or
                                                 (len(want) == 2 and want.upper() == (x.get("admin1_code") or ""))
                                                 for k in ("admin1", "country", "country_code")))
    if not res:
        return None
    x = res[0]
    return x["latitude"], x["longitude"], ", ".join(v for v in (x.get("name"), x.get("admin1")) if v)


def weather_action(parameters: dict, player=None, session_memory=None):
    p = parameters or {}
    city = (p.get("city") or "").strip()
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
        return ". ".join(out) + ". (Answer only what they asked, in one short sentence.)"
    except Exception as e:
        return f"Couldn't get the weather right now ({str(e)[:80]})."
