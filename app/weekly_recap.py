"""Your week in review, sent to your phone on Sundays (and on demand: "what did my week look like?").

No screen-time or hours — just the fun stuff: your most-played songs, the games you played most, the sites you
visited most, and what you asked Jarvis for most. All read from what he already tracks on this PC.
"""
import datetime
import json
import re
import threading
import time
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
ACT = BASE / "config" / "activity"
STATE = BASE / "config" / "recap_state.json"
_started = False


def _days(n: int = 7) -> list[dict]:
    out = []
    for i in range(n):
        d = (datetime.date.today() - datetime.timedelta(days=i)).isoformat()
        try:
            out.append(json.loads((ACT / f"{d}.json").read_text(encoding="utf-8")))
        except Exception:
            pass
    return out


def _top_songs(days, k=5):
    c = Counter()
    for day in days:
        for _ts, song in day.get("songs", []):
            s = (song or "").strip()
            if s and " - " in s:                          # "Artist - Title" (skip app noise)
                c[s] += 1
    return c.most_common(k)


def _top_games(days, k=5):
    c = Counter()
    for day in days:
        for g, _secs in day.get("games", {}).items():
            c[g] += 1                                      # how many days played, not hours
    return c.most_common(k)


def _top_asks(days, k=6):
    """What you asked Jarvis for most — from the command history the typing bar also uses."""
    c = Counter()
    try:
        h = json.loads((BASE / "config" / "command_history.json").read_text(encoding="utf-8"))
        wk = time.time() - 7 * 86400
        for _key, (n, last, orig) in h.items():
            if last >= wk:
                c[orig] += n
    except Exception:
        pass
    return c.most_common(k)


def _top_sites(k=5):
    try:
        from actions import browser_history as bh
        return bh.top_sites(days=7, limit=k)
    except Exception:
        return []


def _gather():
    days = _days(7)
    return _top_songs(days), _top_games(days), _top_sites(), _top_asks(days)


def _range_label() -> str:
    end = datetime.date.today()
    start = end - datetime.timedelta(days=6)
    fmt = lambda d: d.strftime("%b %d").replace(" 0", " ")
    return f"{fmt(start)} – {fmt(end)}"


def _numbered(items, fmt=lambda x: x) -> str:
    return "\n".join(f"`{i}.` {fmt(x)}" for i, x in enumerate(items, 1))[:1024]


def build_embed() -> dict | None:
    songs, games, sites, asks = _gather()
    if not any([songs, games, sites, asks]):
        return None
    fields = []
    if songs:
        def song(x):
            artist, _, title = x.partition(" - ")
            return f"**{title.strip() or x}** — {artist.strip()}" if title else x
        fields.append({"name": "Most played", "value": _numbered([s for s, _n in songs], song)})
    if games:
        fields.append({"name": "Games", "value": _numbered([g for g, _n in games]), "inline": True})
    if sites:
        fields.append({"name": "Top sites", "value": _numbered([h for h, _n in sites],
                                                                lambda h: f"[{h}](https://{h})"), "inline": True})
    if asks:
        fields.append({"name": "You asked for most", "value": _numbered([a for a, _n in asks],
                                                                          lambda a: a[:1].upper() + a[1:])})
    return {
        "title": "Your week",
        "description": _range_label(),
        "color": 0x4FD1FF,
        "fields": fields,
        "footer": {"text": "JarvisMK weekly recap"},
    }


def build() -> str:
    """Plain-text version (spoken answer, or if the card can't be sent)."""
    songs, games, sites, asks = _gather()
    if not any([songs, games, sites, asks]):
        return ""
    lines = [f"Your week, {_range_label()}"]
    if songs:
        lines += ["", "Most played:"] + [f"  {i}. {s}" for i, (s, _n) in enumerate(songs, 1)]
    if games:
        lines += ["", "Games:"] + [f"  {i}. {g}" for i, (g, _n) in enumerate(games, 1)]
    if sites:
        lines += ["", "Top sites:"] + [f"  {i}. {h}" for i, (h, _n) in enumerate(sites, 1)]
    if asks:
        lines += ["", "You asked for most:"] + [f"  {i}. {a}" for i, (a, _n) in enumerate(asks, 1)]
    return "\n".join(lines)


def _send_card() -> bool:
    try:
        import phone_link
        if not phone_link.configured():
            return False
        emb = build_embed()
        return bool(emb) and phone_link.send_embed(emb)
    except Exception as e:
        print(f"[Recap] {e}")
        return False


def weekly_recap(**_) -> str:
    songs, games, _sites, _asks = _gather()
    if _send_card():
        bits = []
        if songs:
            bits.append(f"top song {songs[0][0].partition(' - ')[2].strip() or songs[0][0]}")
        if games:
            bits.append(f"most played game {games[0][0]}")
        return "I've sent your week to your phone, sir" + (f" — {', '.join(bits)}." if bits else ".")
    r = build()
    return r or "I don't have enough from this week yet, sir — give me a few days of use."


def _send() -> bool:
    return _send_card()


def _loop():
    while True:
        try:
            now = datetime.datetime.now()
            try:
                last = json.loads(STATE.read_text(encoding="utf-8")).get("last", "")
            except Exception:
                last = ""
            # Sunday, from 6 pm, once a week
            if now.weekday() == 6 and now.hour >= 18 and last != now.date().isoformat():
                if _send():
                    print("[Recap] 📬 sent your weekly recap")
                try:
                    STATE.write_text(json.dumps({"last": now.date().isoformat()}), encoding="utf-8")
                except Exception:
                    pass
        except Exception as e:
            print(f"[Recap] ⚠️ {e}")
        time.sleep(600)


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, daemon=True, name="weekly-recap").start()
    print("[Recap] weekly recap on (Sundays)")


TOOLS = {"weekly_recap": weekly_recap}
DECLARATIONS = [{
    "name": "weekly_recap",
    "description": ("The user's week in review — most-played songs, games played most, top websites, and what they "
                    "asked you for most ('what did my week look like?', 'my weekly recap'). No screen time or hours. "
                    "He also sends this to their phone on Sundays."),
    "parameters": {"type": "object", "properties": {}},
}]
