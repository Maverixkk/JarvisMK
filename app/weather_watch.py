"""WEATHER HEADS-UP (Nov 12): a short warning only when it's about to rain (or snow) or get really cold — not
every day. Checked every 30 minutes from the forecast for your town (the same one the morning greeting uses).

  * Rain / snow / storms: when it's dry now and the next 2 hours look wet (60%+ chance), at most once every 6 hours.
  * Cold: once a day, when it'll drop to freezing (32°F) or feel like 25°F or colder in the next 12 hours.
"weather alerts off" / "weather alerts on" switches it.
"""
import datetime
import json
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "weather_watch.json"
_lock = threading.Lock()
FREEZING, FEELS_COLD, WET_CHANCE = 32, 25, 60
WET = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
SNOW = {71, 73, 75, 77, 85, 86}


def _load() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    STORE.parent.mkdir(exist_ok=True)
    STORE.write_text(json.dumps(d, indent=1), encoding="utf-8")


def enabled() -> bool:
    return _load().get("on", True)


def set_on(on: bool) -> str:
    with _lock:
        d = _load()
        d["on"] = bool(on)
        _save(d)
    return ("Weather alerts on: I'll only speak up when rain or real cold is coming." if on
            else "Weather alerts off.")


def forecast() -> dict:
    import requests
    import daily
    c = daily._coords()
    if not c:
        raise RuntimeError("I don't know where you are for the weather.")
    return requests.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
        "latitude": c["lat"], "longitude": c["lon"], "timezone": "auto", "forecast_days": 2,
        "temperature_unit": "fahrenheit", "precipitation_unit": "inch",
        "current": "precipitation,weather_code,temperature_2m",
        "hourly": "precipitation_probability,precipitation,weather_code,temperature_2m,apparent_temperature",
    }).json()


def _hours_ahead(fc: dict, now: datetime.datetime, hours: int) -> list:
    h = fc.get("hourly") or {}
    out = []
    for i, t in enumerate(h.get("time") or []):
        try:
            when = datetime.datetime.fromisoformat(t)
        except ValueError:
            continue
        if now <= when + datetime.timedelta(minutes=59) and when <= now + datetime.timedelta(hours=hours):
            val = lambda k: ((h.get(k) or [None] * (i + 1))[i])
            out.append({"when": when, "chance": val("precipitation_probability") or 0, "amount": val("precipitation") or 0,
                        "code": val("weather_code"), "temp": val("temperature_2m"), "feels": val("apparent_temperature")})
    return out


def _clock(dt: datetime.datetime) -> str:
    return dt.strftime("%I %p").lstrip("0")


def check(notice, fc: dict | None = None, now: datetime.datetime | None = None):
    if not enabled():
        return
    now = now or datetime.datetime.now()
    fc = fc or forecast()
    d = _load()
    cur = fc.get("current") or {}
    wet_now = (cur.get("precipitation") or 0) > 0 or cur.get("weather_code") in WET | SNOW
    said = []
    # rain / snow coming in the next 2 hours (only when it's dry now)
    if not wet_now and time.time() - d.get("rain_at", 0) > 6 * 3600:
        soon = [x for x in _hours_ahead(fc, now, 2) if x["when"] > now - datetime.timedelta(minutes=30)
                and x["chance"] >= WET_CHANCE and (x["amount"] > 0 or x["code"] in WET | SNOW)]
        if soon:
            x = soon[0]
            mins = max(0, int((x["when"] - now).total_seconds() // 60))
            what = "Snow" if x["code"] in SNOW else "A storm" if (x["code"] or 0) >= 95 else "Rain"
            when = "within the hour" if mins < 60 else f"around {_clock(x['when'])}"
            said.append(f"{what} is likely {when}, sir.")
            d["rain_at"] = time.time()
    # real cold in the next 12 hours, once a day
    if d.get("cold_day") != now.date().isoformat():
        nxt = _hours_ahead(fc, now, 12)
        lows = [x for x in nxt if x["temp"] is not None]
        if lows:
            low = min(lows, key=lambda x: x["temp"])
            feel = min((x["feels"] for x in nxt if x["feels"] is not None), default=low["temp"])
            if low["temp"] <= FREEZING or feel <= FEELS_COLD:
                said.append(f"It'll drop to {round(low['temp'])}°F by {_clock(low['when'])}"
                            + (f", feeling like {round(feel)}" if feel < low["temp"] - 3 else "") + ". Dress warm if you go out.")
                d["cold_day"] = now.date().isoformat()
    if said:
        with _lock:
            _save(d)
        notice(" ".join(said))


_started = [False]


def start(notice):
    if _started[0]:
        return
    _started[0] = True

    def loop():
        time.sleep(120)                                  # (let the morning greeting go first)
        while True:
            try:
                check(notice)
            except Exception as e:
                print(f"[Weather watch] {e}")
            time.sleep(1800)
    threading.Thread(target=loop, daemon=True, name="weather-watch").start()


def weather_alerts(action: str = "status", **_) -> str:
    a = (action or "status").lower()
    if a in ("on", "off"):
        return set_on(a == "on")
    return "Weather alerts are " + ("on." if enabled() else "off.")


TOOLS = {"weather_alerts": weather_alerts}
DECLARATIONS = [{
    "name": "weather_alerts",
    "description": ("The automatic weather heads-up (you only speak up when rain/snow is coming in the next 2 hours "
                    "or it's about to get really cold): action 'on' / 'off' / 'status'. For the forecast itself use "
                    "the weather tool."),
    "parameters": {"type": "object", "properties": {"action": {"type": "string", "description": "on | off | status"}}},
}]
