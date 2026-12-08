"""NIGHT VOICE (Nov 14: "make him slowly lower his voice depending on how late it is and make this personal so he
tracks when your pc shuts off at night and treats that like your bedtime").

YOUR BEDTIME is learned, not set: every minute he notes he's still on (config/last_seen.json). When he starts up
and the last time he was on was at night (7 pm - 5 am) with a gap of 4+ hours since, that's a night the PC went
off — and that time goes in the list (config/bedtime.json, the last 21 nights). Your bedtime = the middle of the
recent ones (weekend nights and school nights separately once there are enough of each).

HIS VOICE then gets quieter, smoothly: full volume until 2 hours before your bedtime, down to 55% at bedtime,
and 45% after it (until 5 am). Only HIS voice — the music and everything else stay as they are.
"night voice off" / "night voice on"; "what's my bedtime?" says what he's learned.
Until he's seen 3 nights, he assumes 11 pm.
"""
import datetime
import json
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
SEEN = BASE / "config" / "last_seen.json"
STORE = BASE / "config" / "bedtime.json"
DEFAULT_BED = 23 * 60            # minutes after midnight (11 pm) until there's data
RAMP_MIN = 120                   # starts getting quieter this long before bedtime
AT_BED, AFTER_BED = 0.55, 0.45
_lock = threading.Lock()


def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(p: Path, d: dict):
    p.parent.mkdir(exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(p)


def _night_minutes(dt: datetime.datetime) -> int | None:
    """Minutes past 7 pm-ish on a 'night' scale (7 pm = 1140 .. 5 am = 1740), or None in the daytime."""
    m = dt.hour * 60 + dt.minute
    if m >= 19 * 60:
        return m
    if m < 5 * 60:
        return m + 24 * 60
    return None


def note_startup(now: datetime.datetime | None = None):
    """At startup: was he last on at night, with a long gap since? Then that was when the PC went off."""
    now = now or datetime.datetime.now()
    last = _load(SEEN).get("at")
    if not last:
        return
    off = datetime.datetime.fromtimestamp(last)
    if (now - off).total_seconds() < 4 * 3600:
        return
    nm = _night_minutes(off)
    if nm is None:
        return
    with _lock:
        d = _load(STORE)
        nights = d.setdefault("nights", [])
        day = (off - datetime.timedelta(hours=5)).date()          # (1 am belongs to the night before)
        if any(n["night"] == day.isoformat() for n in nights):
            return
        nights.append({"night": day.isoformat(), "off": nm, "weekend": day.weekday() in (4, 5)})
        d["nights"] = nights[-21:]
        _save(STORE, d)
    print(f"[Night voice] 🌙 PC went off at {off:%I:%M %p} on {day} — noted for your bedtime")


def heartbeat():
    _save(SEEN, {"at": time.time()})


def bedtime(weekend: bool | None = None) -> int:
    """Learned bedtime in night-minutes (e.g. 1410 = 11:30 pm, 1470 = 00:30)."""
    nights = _load(STORE).get("nights", [])
    if weekend is not None:
        same = [n for n in nights if n.get("weekend") == weekend]
        if len(same) >= 3:
            nights = same
    if len(nights) < 3:
        return DEFAULT_BED
    xs = sorted(n["off"] for n in nights)
    return xs[len(xs) // 2]


def _clock(nm: int) -> str:
    m = nm % (24 * 60)
    return datetime.time(m // 60, m % 60).strftime("%I:%M %p").lstrip("0")


def enabled() -> bool:
    return _load(STORE).get("on", True)


def gain(now: datetime.datetime | None = None) -> float:
    """How loud his voice is right now (1.0 = normal)."""
    if not enabled():
        return 1.0
    now = now or datetime.datetime.now()
    nm = _night_minutes(now)
    if nm is None:
        return 1.0
    day = (now - datetime.timedelta(hours=5)).date()
    bed = bedtime(weekend=day.weekday() in (4, 5))
    if nm >= bed:
        return AFTER_BED
    start = bed - RAMP_MIN
    if nm <= start:
        return 1.0
    f = (nm - start) / RAMP_MIN                                     # 0 .. 1 over the two hours before bed
    return round(1.0 - (1.0 - AT_BED) * f, 3)


def set_on(on: bool) -> str:
    with _lock:
        d = _load(STORE)
        d["on"] = bool(on)
        _save(STORE, d)
    return "Night voice on: I'll get quieter as your bedtime gets close." if on else "Night voice off."


def status() -> str:
    nights = _load(STORE).get("nights", [])
    if len(nights) < 3:
        return (f"I haven't learned your bedtime yet ({len(nights)} of 3 nights seen), so I'm assuming "
                f"{_clock(DEFAULT_BED)}. I learn it from when your PC goes off at night.")
    wk, we = bedtime(False), bedtime(True)
    both = f"around {_clock(wk)}" + (f", and {_clock(we)} on Friday and Saturday nights" if abs(we - wk) >= 30 else "")
    return f"From when your PC goes off, your bedtime's {both}. I start talking quieter two hours before."


_started = [False]


def start():
    if _started[0]:
        return
    _started[0] = True
    try:
        note_startup()
    except Exception as e:
        print(f"[Night voice] {e}")

    def loop():
        while True:
            try:
                heartbeat()
            except Exception:
                pass
            time.sleep(60)
    threading.Thread(target=loop, daemon=True, name="night-voice").start()


def night_voice(action: str = "status", **_) -> str:
    a = (action or "status").lower()
    if a in ("on", "off"):
        return set_on(a == "on")
    return status()


TOOLS = {"night_voice": night_voice}
DECLARATIONS = [{
    "name": "night_voice",
    "description": ("Your voice gets quieter as their bedtime gets close (learned from when their PC goes off at "
                    "night). action 'status' = 'what's my bedtime?' / 'why are you so quiet?'; 'on' / 'off'."),
    "parameters": {"type": "object", "properties": {"action": {"type": "string", "description": "status | on | off"}},
                   "required": ["action"]},
}]
