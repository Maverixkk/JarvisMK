"""ROUTINES FROM WHAT YOU ASK (Nov 14): when you keep asking for the same few things together — the lofi playlist,
Docs and Do Not Disturb, three evenings this week — he offers to make them one command:
  "You usually ask for Docs and Do Not Disturb with your lofi playlist. Want me to make that one command?"
Say yes (and a name, or take his suggestion) and it's saved as a routine whose steps are the things you said.

Rules: only from your own commands in the last 14 days (config/action_log.json), only harmless repeatable things
(music, apps, games, volume, do not disturb… — never messages, closing apps or files), together within 10 minutes
on at least 3 different days. At most one offer a day, only with Suggestions on, never twice for the same set, and
"don't ask me that again" after one switches these offers off for good (the "learned_routine" kind).
"""
import datetime
import itertools
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
LOG = BASE / "config" / "action_log.json"
STORE = BASE / "config" / "learned_routines.json"
OK_TOOLS = {"spotify", "open_app", "open_target", "roblox_game", "youtube_video", "volume", "app_volume",
            "smart_home", "set_volume", "brightness", "steam", "play_music", "wallpaper", "bluetooth", "dnd",
            "do_not_disturb", "theme", "night_light"}
TOGETHER = 10 * 60
DAYS = 14
MIN_DAYS = 3
_lock = threading.Lock()


def _load(p: Path, empty):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return empty


def _sig(row: dict) -> str | None:
    """What a command DID, so 'put on lofi' and 'play my lofi playlist' count as the same thing."""
    acts = [a for a in row.get("acts") or [] if a.get("tool") in OK_TOOLS]
    if not acts or len(acts) != len(row.get("acts") or []):
        return None                                     # (anything not harmless in it: not part of a routine)
    parts = []
    for a in acts[:2]:
        args = a.get("args") or {}
        val = next((str(args[k]) for k in ("query", "app_name", "name", "target", "app", "game", "playlist", "device",
                                            "level", "action") if args.get(k) not in (None, "")), "")
        parts.append(f"{a['tool']}:{re.sub(r'[^a-z0-9]+', ' ', val.lower()).strip()[:40]}")
    return " + ".join(parts)


def _clean(heard: str) -> str:
    return re.sub(r"^\W*(?:(?:jarvis|hey|yo|please|can you|could you)\W+)*", "", heard or "", flags=re.I).strip(" .!?")


def sessions(rows: list | None = None, now: float | None = None) -> list[tuple[str, dict]]:
    """[(day, {signature: what they said})] — runs of commands with no gap over 10 minutes."""
    now = now or time.time()
    rows = [r for r in (rows if rows is not None else _load(LOG, [])) if now - r.get("at", 0) < DAYS * 86400]
    rows.sort(key=lambda r: r["at"])
    out, cur, last = [], {}, 0.0
    for r in rows:
        s = _sig(r)
        if not s:
            continue
        if cur and r["at"] - last > TOGETHER:
            out.append((day, cur))
            cur = {}
        if not cur:
            day = datetime.date.fromtimestamp(r["at"]).isoformat()
        cur[s] = _clean(r.get("heard", ""))
        last = r["at"]
    if cur:
        out.append((day, cur))
    return [(d, s) for d, s in out if len(s) >= 2]


def candidates(rows: list | None = None, now: float | None = None) -> list[dict]:
    """Sets of 2-4 things asked for together on 3+ different days, biggest and most frequent first."""
    days_for, said = {}, {}
    for day, sess in sessions(rows, now):
        keys = sorted(sess)[:8]
        for n in range(2, min(4, len(keys)) + 1):
            for combo in itertools.combinations(keys, n):
                days_for.setdefault(combo, set()).add(day)
                for k in combo:
                    said[k] = sess[k]
    found = [{"sigs": list(c), "days": len(d), "commands": [said[k] for k in c]}
             for c, d in days_for.items() if len(d) >= MIN_DAYS]
    found.sort(key=lambda f: (-f["days"], -len(f["sigs"])))
    keep = []
    for f in found:                                      # (a pair inside a bigger set found as often: just the set)
        if any(set(f["sigs"]) < set(k["sigs"]) and k["days"] >= f["days"] for k in keep):
            continue
        keep.append(f)
    return keep


def _covered(sigs: list) -> bool:
    """Already a saved routine with these steps?"""
    try:
        rs = json.loads((BASE / "config" / "routines.json").read_text(encoding="utf-8")).get("routines", {})
    except Exception:
        return False
    for r in rs.values():
        cmds = " ".join(r.get("commands") or []).lower()
        if cmds and all(any(w in cmds for w in s.split(":", 1)[1].split()[:2]) for s in sigs):
            return True
    return False


def _name_for(f: dict) -> str:
    for s in f["sigs"]:
        tool, val = s.split(" + ")[0].split(":", 1)
        if tool in ("spotify", "play_music") and val:
            return f"{val.split()[0]} mode"
        if tool in ("open_app", "open_target", "roblox_game", "steam") and val:
            return f"{val.split()[0]} mode"
    return "my usual"


def due(now: float | None = None, rows: list | None = None) -> tuple[str, str] | None:
    """(offer, note) if now's a good moment: they've just asked for one thing of a set that's still missing the rest."""
    now = now or time.time()
    rows = rows if rows is not None else _load(LOG, [])
    st = _load(STORE, {})
    today = datetime.date.fromtimestamp(now).isoformat()
    if st.get("offered_on") == today or not rows:
        return None
    last = rows[-1]
    if now - last.get("at", 0) > 120:
        return None
    s = _sig(last)
    if not s:
        return None
    done = set(st.get("offered", []))
    for f in candidates(rows, now):
        key = " | ".join(f["sigs"])
        if key in done or s not in f["sigs"] or _covered(f["sigs"]):
            continue
        others = [c for c, g in zip(f["commands"], f["sigs"]) if g != s]
        name = _name_for(f)
        with _lock:
            st = _load(STORE, {})
            st["offered_on"] = today
            st.setdefault("offered", []).append(key)
            STORE.parent.mkdir(exist_ok=True)
            STORE.write_text(json.dumps(st, indent=1), encoding="utf-8")
        want = " and ".join([", ".join(f'"{o}"' for o in others[:-1]), f'"{others[-1]}"'] if len(others) > 1 else
                            [f'"{others[0]}"'])
        ask = (f"You've asked for that together with {want} on {f['days']} different days. Want me to make them "
               f"one command, like '{name}'?")
        note = (f"offer: if yes, routine action=save name='{name}' (or the name they give) commands="
                f"{json.dumps(f['commands'])}, then tell them to say the name to run it. If no, just carry on. "
                f"'Don't ask me that again' = stop_asking action=stop what=that.")
        return ask, note
    return None


_started = [False]


def start(notice, proactive_on):
    if _started[0]:
        return
    _started[0] = True

    def loop():
        time.sleep(90)
        while True:
            try:
                import offers
                if proactive_on() and not offers.is_muted("learned_routine"):
                    found = due()
                    if found:
                        offers.say(notice, found[0], "learned_routine", question=True, note=found[1])
            except Exception as e:
                print(f"[Routines] ⚠ learning from commands: {e}")
            time.sleep(45)
    threading.Thread(target=loop, daemon=True, name="learned-routines").start()
