"""ROUTINES — one command for the things you always do together ("studio mode", "game mode", "minecraft mode").

Learned: from his activity log (config/activity, 30 days). He looks for a "trigger" app — something that
isn't open all day (a game, Roblox Studio, a launcher) — and what you start within ~10 minutes after it on
several different days (and whether music goes on). Apps that are open nearly all day anyway (your browser,
Discord, Claude here) don't count — "you opened Discord" means nothing when it's always open.
When you start the trigger app and the rest isn't open yet, he offers ONCE that day: "Want Blender and
Claude too, like usual?" — say yes and he opens them.

Saved by you: "make a homework mode that opens Docs and puts on my lofi playlist" -> routine save.
Built in: "game mode" = Do Not Disturb + offers to close what's eating CPU (asks first, never just closes).

Kept in config/routines.json. Nothing is ever opened or closed without you asking or saying yes.
"""
import datetime
import json
import re
import subprocess
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "routines.json"
ACTIVITY = BASE / "config" / "activity"
FOLLOW_MIN = 10 * 60            # "started right after" = within 10 minutes
GAP = 30 * 60                   # an app counts as (re)started after 30 minutes without it
MIN_DAYS = 3                    # a pattern needs at least this many different days…
SHARE = 0.5                     # …and on at least half the days the trigger was started
_SYSTEM = {"file explorer", "settings", "searchapp", "searchhost", "snippingtool", "jarvismk", "pythonw", "python",
           "taskmgr", "task manager", "applicationframehost", "lockapp", "shellexperiencehost", "notepad",
           "openwith", "control panel", "steam", "epicgameslauncher", "start", "windows security", "snip & sketch",
           "spotify", "music", "media player", "groove music", "vlc", "javaw"}      # (music players / helpers: not triggers)
_LAUNCHED_BY_OTHERS = {"javaw", "robloxplayerbeta", "minecraft"}   # started by their launcher, never opened directly
_NICE = {"roblox studio": "Studio", "robloxstudiobeta": "Studio", "javaw": "Minecraft", "blender": "Blender",
         "modrinth app": "Minecraft", "fortniteclient-win64-shipping": "Fortnite",
         "fortniteclient-win64-shipping_eac_eos": "Fortnite", "fortnitelauncher": "Fortnite"}


def family(app: str) -> str:
    """One name for all the processes of the same program ('FortniteClient-Win64-Shipping_EAC_EOS' and
    'FortniteClient-Win64-Shipping' are both Fortnite; 'Untitled - Paint 3D' is Paint 3D)."""
    a = nice(app).lower()
    a = re.split(r"\s+[\-\u2013]\s+|\u200e", a)[-1] if re.search(r"\s[\-\u2013]\s", a) else a
    a = re.sub(r"(client|launcher|_?eac(_eos)?|-?win64|-?shipping|\.exe|helper|updater)", "", a)
    return re.sub(r"[^a-z0-9]", "", a)[:12]


def _window_title(app: str) -> bool:
    """A document's window title, not an app ('Untitled - Paint 3D', 'Report.docx - Word')."""
    return bool(re.search(r"\s[\-\u2013]\s|\u200e|untitled|\*", app or "", re.I))
_lock = threading.Lock()


# ── storage ──────────────────────────────────────────────────────────────────────────────────────────────
def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"routines": {}, "offered": {}}


def _save(d: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)


def _key(name: str) -> str:
    n = re.sub(r"\b(mode|routine|setup)\b", "", (name or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", n).strip()


def nice(app: str) -> str:
    return _NICE.get(app.lower(), app)


# ── learning from the activity log ───────────────────────────────────────────────────────────────────────
def _days(n: int = 30) -> list[dict]:
    out = []
    for f in sorted(ACTIVITY.glob("*.json"))[-n:]:
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return out


def _always_open(days: list[dict]) -> set:
    """Apps that are around for most of your active hours on most days (browser, Discord…): never a trigger,
    never a 'follower'. (Measured by how spread out they are, not how much they're used — a long Studio
    session doesn't make Studio 'always open'.)"""
    seen: dict = {}
    counted = 0
    for d in days:
        hours: dict = {}
        active = set()
        for s in d.get("sessions", []):
            h0, h1 = int(s[0] // 3600), int(s[1] // 3600)
            for h in range(h0, h1 + 1):
                active.add(h)
                hours.setdefault(s[2], set()).add(h)
        if len(active) < 3:
            continue
        counted += 1
        for app, hs in hours.items():
            if len(hs) / len(active) >= 0.6:
                seen[app] = seen.get(app, 0) + 1
    return {a for a, c in seen.items() if counted and c >= max(1, 0.6 * counted)}


def _starts(day: dict) -> list[tuple[float, str]]:
    """(time, app) whenever an app comes into use after 30+ minutes without it."""
    last: dict = {}
    out = []
    for s in day.get("sessions", []):
        t0, t1, app = s[0], s[1], s[2]
        if app and (app not in last or t0 - last[app] > GAP):
            out.append((t0, app))
        last[app] = max(last.get(app, 0), t1)
    return out


def learn(days: list[dict] | None = None) -> dict:
    """{trigger app: {"apps": [...], "music": bool, "days": n}} found in the log."""
    days = days if days is not None else _days()
    common = _always_open(days)
    skip = lambda a: a.lower() in _SYSTEM or a in common or _window_title(a)
    trig_days: dict = {}
    pair_days: dict = {}
    music_days: dict = {}
    for d in days:
        starts = _starts(d)
        songs, prev = [], None                            # music STARTING after 30+ quiet minutes
        for t, _ in d.get("songs", []):
            if prev is None or t - prev > GAP:
                songs.append(t)
            prev = t
        for i, (t, a) in enumerate(starts):
            if skip(a):
                continue
            trig_days.setdefault(a, set()).add(d.get("day"))
            for t2, b in starts[i + 1:]:
                if t2 - t > FOLLOW_MIN:
                    break
                if b != a and not skip(b) and b.lower() not in _LAUNCHED_BY_OTHERS and family(b) != family(a):
                    pair_days.setdefault((a, b), set()).add(d.get("day"))
            if any(t <= s <= t + FOLLOW_MIN for s in songs):
                music_days.setdefault(a, set()).add(d.get("day"))
    found = {}
    for a, ds in trig_days.items():
        need = max(MIN_DAYS, SHARE * len(ds))
        follow = sorted((b for (x, b), dd in pair_days.items() if x == a and len(dd) >= need),
                        key=lambda b: -len(pair_days[(a, b)]))
        music = len(music_days.get(a, ())) >= need
        if follow or (music and len(ds) >= MIN_DAYS):
            found[a] = {"apps": follow[:4], "music": music, "days": len(ds)}
    return found


def refresh() -> dict:
    """Re-learn from the log; keeps routines you saved yourself (and any you told him to stop offering)."""
    learned = learn()
    with _lock:
        d = _load()
        rs = d.setdefault("routines", {})
        for k in [k for k, r in rs.items() if r.get("source") == "learned"
                  and not any(_key(nice(t)) == k for t in learned)]:
            rs.pop(k, None)                            # (learned ones that don't hold any more, e.g. Fortnite
                                                       #  "opening" its own anti-cheat — Nov 14)
        for trig, info in learned.items():
            k = _key(nice(trig))
            r = rs.get(k)
            if r and r.get("source") == "you":
                continue
            rs[k] = {"name": f"{nice(trig)} mode", "trigger": trig, "apps": [trig] + info["apps"],
                     "music": info["music"], "quiet": False, "source": "learned", "days": info["days"],
                     "no_offer": (r or {}).get("no_offer", False)}
        _save(d)
    return learned


# ── running one ──────────────────────────────────────────────────────────────────────────────────────────
def _open_now() -> set:
    try:
        import awareness
        return {a.lower() for a, _ in awareness.open_apps()}
    except Exception:
        return set()


def _cpu_hogs(min_pct: float = 3.0) -> list[tuple[str, float]]:
    import watchdog
    game = ""
    try:
        import awareness
        game = awareness.snapshot().get("game") or ""
    except Exception:
        pass
    words = {w for w in re.findall(r"[a-z0-9]+", game.lower()) if len(w) > 2}
    use = watchdog.Watchdog.cpu_by_app()
    out = [(a, p) for a, p in use.items() if p >= min_pct and not watchdog._SAFE.match(a.lower())
           and not any(w in a.lower() for w in words)]
    return sorted(out, key=lambda x: -x[1])[:5]


def run(name: str, confirmed: bool = False) -> str:
    k = _key(name)
    if k in ("game", "gaming"):
        return _game_mode(confirmed)
    d = _load()
    if k in ("morning", "day", "normal") and k not in d.get("routines", {}):
        return end_scene(k)
    if k in _BUILT_IN_SCENES and k not in d.get("routines", {}):
        sc = _BUILT_IN_SCENES[k]
        bits = run_scene(k, sc)
        return f"{sc['name']} on: " + (", ".join(bits) if bits else "everything was already set") + \
            f". Say 'end {sc['name'].lower()}' to put it all back."
    if k in ("study", "homework", "focus", "school") and k not in d.get("routines", {}):
        return _study_mode()
    r = d.get("routines", {}).get(k) or next((v for kk, v in d.get("routines", {}).items() if k and k in kk), None)
    if not r:
        names = ", ".join(v["name"] for v in d.get("routines", {}).values()) or "none yet"
        return f"No routine called '{name}'. Routines: {names}, plus game mode."
    from actions import direct_control as dc
    open_now = _open_now()
    opened, failed = [], []
    for app in r.get("apps", []):
        if app.lower() in open_now or nice(app).lower() in open_now:
            continue
        res = dc.open_app(app_name=nice(app) if nice(app) != app else app)
        (failed if re.search(r"couldn't|could not|not found|no app|failed", str(res), re.I) else opened).append(nice(app))
    bits = []
    if r.get("playlist") or r.get("music"):
        try:
            from actions.spotify_control import spotify
            res = spotify({"action": "play", "kind": "my_playlist", "query": r["playlist"]}) if r.get("playlist") \
                else spotify({"action": "resume"})
            bits.append(str(res))
        except Exception as e:
            bits.append(f"music didn't start ({str(e)[:60]})")
    if r.get("quiet"):
        try:
            import dnd
            bits.append(dnd.on(120))
        except Exception:
            pass
    if _has_settings(r) or r.get("quiet"):
        sc_bits = run_scene(k, {kk: vv for kk, vv in r.items() if kk != "quiet"}, quiet=bool(r.get("quiet")))
        if sc_bits:
            bits.append(", ".join(sc_bits)[:1].upper() + ", ".join(sc_bits)[1:] + ".")
    head = f"{r['name']}: " + (f"opened {', '.join(opened)}" if opened else
                               "everything was already open" if r.get("apps") else "on")
    return head + (f"; couldn't open {', '.join(failed)}" if failed else "") + (". " + " ".join(bits) if bits else ".")


def _study_mode() -> str:
    """Built in: do not disturb for two hours + one of your study / lofi / focus playlists (if you have one)."""
    bits = []
    try:
        import dnd
        bits.append(dnd.on(120))
    except Exception:
        pass
    try:
        from actions import spotify_control as sc
        names = list(sc._playlists or sc._load_playlists(sc._client()))
        pick = next((n for n in names if re.search(r"study|lofi|lo-fi|focus|homework|chill|calm", n, re.I)), None)
        bits.append(sc.spotify({"action": "play", "kind": "my_playlist", "query": pick}) if pick else
                    "No study playlist found (ask if they want one put on).")
    except Exception:
        bits.append("Music not started (Spotify isn't connected).")
    return "Study mode: " + " ".join(bits)


def _game_mode(confirmed: bool = False) -> str:
    bits = []
    try:
        import dnd
        bits.append(dnd.on(180))
    except Exception:
        pass
    hogs = _cpu_hogs()
    if not hogs:
        return "Game mode: " + " ".join(bits) + " Nothing else is eating CPU."
    if not confirmed:
        return ("Game mode: " + " ".join(bits) + " Using CPU in the background: " +
                ", ".join(f"{a} ({p:.0f}%)" for a, p in hogs) +
                ". ASK the user whether to close them (say which). Only if they say yes: routine action=run "
                "name='game mode' confirmed=true.")
    from actions import direct_control as dc
    closed = [a for a, _ in hogs if not re.search(r"couldn't|not running", str(dc.close_app(app_name=a, tabs=False)), re.I)]
    return "Game mode: " + " ".join(bits) + (f" Closed {', '.join(closed)}." if closed else " Couldn't close them.")


# ── scenes: one word changes the PC's settings, and "end it" puts them back (Nov 9) ─────────────────────────
# Built in: night mode (dims every monitor, dark mode, volume down), movie mode (dims, do not disturb), and
# morning mode (ends night mode; with none on, brightness back to your saved levels). Your own routines can set
# brightness / volume / dark or light / power mode / which speakers, and run any commands you'd say.
_BUILT_IN_SCENES = {
    "night": {"name": "Night mode", "brightness_max": 25, "volume_max": 25, "theme": "dark"},
    "movie": {"name": "Movie mode", "brightness_max": 30, "quiet": True},
}
SUBMIT = [None]            # set by main: run a command as if you'd typed it (a routine's "commands")


def _capture() -> dict:
    """How the PC is set right now: what 'end night mode' goes back to."""
    from actions import direct_control as dc
    st = {"at": time.time()}
    try:
        st["brightness"] = [{"n": m["n"], "serial": m["serial"], "name": m["name"], "level": m["level"]}
                            for m in dc._bright_monitors() if m["level"] is not None]
    except Exception:
        pass
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass
    try:
        v = dc._endpoint_volume()
        st["volume"] = [round(v.GetMasterVolumeLevelScalar() * 100), bool(v.GetMute())]
    except Exception:
        pass
    try:
        st["theme"] = dc._theme_now()
    except Exception:
        pass
    try:
        act = next((p for p in dc._plans() if p[2]), None)
        st["power"] = [act[0], dc._overlay_now()] if act else None
    except Exception:
        pass
    try:
        st["sound"] = dc._audio_devs(False)[1]
    except Exception:
        pass
    return st


def _put_back(st: dict, keys=None) -> list:
    """Put back what the scene(s) changed (keys), nothing else: sound device first, then the volume on it."""
    from actions import direct_control as dc
    keys = set(keys) if keys is not None else {"brightness", "volume", "theme", "power", "sound"}
    done = []
    if "sound" in keys and st.get("sound"):
        try:
            devs, cur = dc._audio_devs(False)
            if cur != st["sound"] and any(i == st["sound"] for i, _n in devs):
                from pycaw.pycaw import AudioUtilities
                from pycaw.constants import ERole
                AudioUtilities.SetDefaultDevice(st["sound"], roles=[ERole.eConsole, ERole.eMultimedia, ERole.eCommunications])
                done.append("speakers")
        except Exception:
            pass
    if "brightness" in keys and st.get("brightness"):
        try:
            mons = dc._bright_monitors()
            for m in st["brightness"]:
                t = next((x for x in mons if m.get("serial") and x["serial"] == m["serial"]), None) or \
                    next((x for x in mons if x["n"] == m["n"] and x["name"] == m["name"]), None)
                if t and dc._bright_set(t, m["level"]) and "brightness" not in done:
                    done.append("brightness")
        except Exception:
            pass
    if "volume" in keys and st.get("volume"):
        try:
            v = dc._endpoint_volume()
            v.SetMasterVolumeLevelScalar(st["volume"][0] / 100, None)
            v.SetMute(1 if st["volume"][1] else 0, None)
            done.append("volume")
        except Exception:
            pass
    if "theme" in keys and st.get("theme") in ("dark", "light"):
        try:
            if dc._theme_now() != st["theme"]:
                dc.theme(st["theme"])
                done.append(f"{st['theme']} mode")
        except Exception:
            pass
    if "power" in keys and st.get("power"):
        try:
            plan, ov = st["power"]
            act = next((p for p in dc._plans() if p[2]), None)
            if not act or act[0] != plan or (ov and dc._overlay_now() != ov):
                subprocess.run(["powercfg", "/setactive", plan], creationflags=0x08000000, timeout=15)
                if ov:
                    dc._set_overlay(ov)
                done.append("power mode")
        except Exception:
            pass
    return done


def _keys_of(sc: dict) -> set:
    k = set()
    if sc.get("brightness") is not None or sc.get("brightness_max") is not None:
        k.add("brightness")
    if sc.get("volume") is not None or sc.get("volume_max") is not None:
        k.add("volume")
    for key in ("theme", "power", "sound"):
        if sc.get(key):
            k.add(key)
    return k


def _apply(sc: dict) -> list:
    """Change the settings a scene asks for; returns what changed, in words."""
    from actions import direct_control as dc
    bits = []
    if sc.get("sound"):                                    # (first: the volume below is for THAT device)
        r = dc.audio_device("switch", sc["sound"])
        bits.append(r.rstrip(".") if "switched" in r else "")
    if sc.get("brightness") is not None or sc.get("brightness_max") is not None:
        try:
            for m in dc._bright_monitors():
                if m["level"] is None:
                    continue
                want = int(sc["brightness"]) if sc.get("brightness") is not None else min(m["level"], int(sc["brightness_max"]))
                if want != m["level"]:
                    dc._bright_set(m, want)
            bits.append("dimmed the screens" if sc.get("brightness_max") is not None or (sc.get("brightness") or 100) < 50
                        else f"brightness {sc['brightness']}%")
        except Exception as e:
            bits.append(f"couldn't change the brightness ({str(e)[:50]})")
    if sc.get("volume") is not None or sc.get("volume_max") is not None:
        try:
            v = dc._endpoint_volume()
            cur = round(v.GetMasterVolumeLevelScalar() * 100)
            want = int(sc["volume"]) if sc.get("volume") is not None else min(cur, int(sc["volume_max"]))
            if want != cur:
                v.SetMasterVolumeLevelScalar(max(0, min(100, want)) / 100, None)
                bits.append(f"volume {want}%")
        except Exception:
            pass
    if sc.get("theme") in ("dark", "light"):
        try:
            if dc._theme_now() != sc["theme"]:
                dc.theme(sc["theme"])
                bits.append(f"{sc['theme']} mode")
        except Exception:
            pass
    if sc.get("power"):
        r = dc.power_mode(sc["power"])
        bits.append(r.rstrip(".").lower() if not r.startswith("Already") else "")
    if sc.get("quiet"):
        try:
            import dnd
            dnd.on(int(sc.get("quiet_minutes") or 180))
            bits.append("notifications silenced")
        except Exception:
            pass
    for c in sc.get("commands") or []:
        if re.search(r"shut ?down|restart|reboot|log ?off|sign out|hibernate|\bsleep\b|power off", c, re.I):
            bits.append(f'skipped "{c}" (a routine never turns the PC off)')
            continue
        if _key(sc.get("name") or "") and _key(sc.get("name") or "") in _key(c):
            continue                                       # (a routine never starts itself again)
        if SUBMIT[0]:
            SUBMIT[0](c)
            bits.append(f'"{c}"')
    return [b for b in bits if b]


def _has_settings(r: dict) -> bool:
    return any(r.get(k) not in (None, "", []) for k in ("brightness", "brightness_max", "volume", "volume_max", "theme",
                                                        "power", "sound", "commands"))


def run_scene(k: str, r: dict, quiet: bool = False) -> list:
    """Remember how things were (only when no scene is already on, so ending goes back to before all of them)."""
    with _lock:
        d = _load()
        sb = d.get("scene_before")
        if sb and time.time() - sb.get("state", {}).get("at", 0) > 12 * 3600:
            sb = None                                      # (one left on since yesterday: start fresh from now)
        if not sb:
            d["scene_before"] = {"scene": r.get("name") or k, "state": _capture(), "keys": []}
        else:
            d["scene_before"]["scene"] = r.get("name") or k
        d["scene_before"]["keys"] = sorted(set(d["scene_before"].get("keys") or []) | _keys_of(r))
        if quiet or r.get("quiet"):
            d["scene_before"]["quiet"] = True
        _save(d)
    return _apply(r)


def scene_is(name: str) -> bool:
    """Is this the name of a scene: one of yours with settings, or the one that's on now?"""
    k = _key(name)
    if not k:
        return False
    d = _load()
    r = d.get("routines", {}).get(k)
    sb = d.get("scene_before") or {}
    return bool(r and (_has_settings(r) or r.get("quiet"))) or k == _key(sb.get("scene", ""))


def end_scene(name: str = "") -> str:
    with _lock:
        d = _load()
        sb = d.pop("scene_before", None)
        _save(d)
    if not sb:
        if _key(name) in ("morning", "day", ""):
            from actions import direct_control as dc
            return "Morning: " + dc.brightness(action="restore")
        return "There's no scene on to undo."
    done = _put_back(sb["state"], sb.get("keys"))
    try:
        if sb.get("quiet"):
            import dnd
            dnd.off()
    except Exception:
        pass
    return f"{sb['scene']} off: " + (", ".join(dict.fromkeys(done)) + " back how they were." if done else "everything was already back.")


# ── the tool ─────────────────────────────────────────────────────────────────────────────────────────────
def routine(action: str = "run", name: str = "", apps=None, playlist: str = "", quiet: bool = False,
            confirmed: bool = False, brightness=None, volume=None, theme: str = "", power: str = "", sound: str = "",
            commands=None, **_) -> str:
    action = (action or "run").lower()
    if action == "run":
        return run(name, confirmed)
    if action in ("end", "stop", "off", "undo"):
        return end_scene(name)
    if action in ("list", "show"):
        refresh()
        rs = _load().get("routines", {})
        if not rs:
            return "No routines yet (he needs a few days of activity to spot one) — besides game mode."
        return "Routines: " + "; ".join(
            f"{r['name']} ({', '.join(nice(a) for a in r['apps'])}"
            + (", music" if r.get("music") or r.get("playlist") else "") + (", do not disturb" if r.get("quiet") else "")
            + (", learned" if r.get("source") == "learned" else "") + ")" for r in rs.values()) + "; plus game mode."
    if action in ("save", "make", "create", "edit"):
        if not name:
            return "What should the routine be called?"
        apps = [a.strip() for a in (apps if isinstance(apps, list) else str(apps or "").split(",")) if a.strip()]
        with _lock:
            d = _load()
            k = _key(name)
            old = d.setdefault("routines", {}).get(k, {})
            d["routines"][k] = {"name": f"{name.strip().title().replace(' Mode', '')} mode", "trigger": (apps or old.get("apps") or [""])[0],
                                "apps": apps or old.get("apps", []), "playlist": playlist or old.get("playlist", ""),
                                "music": bool(playlist) or old.get("music", False), "quiet": bool(quiet) or old.get("quiet", False),
                                "source": "you", "no_offer": old.get("no_offer", False),
                                "brightness": brightness if brightness is not None else old.get("brightness"),
                                "volume": volume if volume is not None else old.get("volume"),
                                "theme": (theme or old.get("theme") or "").lower(),
                                "power": power or old.get("power", ""), "sound": sound or old.get("sound", ""),
                                "commands": [c for c in (commands if isinstance(commands, list) else
                                             ([commands] if commands else old.get("commands", []))) if c]}
            _save(d)
        return f"Saved {d['routines'][k]['name']}."
    if action in ("forget", "delete", "remove"):
        with _lock:
            d = _load()
            gone = d.get("routines", {}).pop(_key(name), None)
            _save(d)
        return f"Forgot {gone['name']}." if gone else f"No routine called '{name}'."
    if action in ("stop_offering", "no_offer"):
        with _lock:
            d = _load()
            r = d.get("routines", {}).get(_key(name))
            if r:
                r["no_offer"] = True
                _save(d)
        if r:
            import offers                              # (also in code, so re-learning can't bring it back)
            return offers.mute(f"routines:{nice(r.get('trigger') or name)}", name)
        return "Won't offer that one again."
    return "Routine actions: run | list | save | forget | stop_offering."


DECLARATION = {
    "name": "routine",
    "description": ("One-word setups: run a routine ('studio mode', 'game mode', 'minecraft mode'), list them, or "
                    "save one the user describes ('make a homework mode that opens Docs and plays my lofi playlist'). "
                    "Scenes: 'night mode' (dims every monitor, dark mode, volume down), 'movie mode' (dims, do not "
                    "disturb), 'morning mode' (ends night mode). action 'end' (name = the scene) puts brightness, "
                    "volume, dark/light, power mode and speakers back how they were ('end movie mode', 'undo night "
                    "mode'). A saved routine can also set brightness (0-100), volume (0-100), theme (dark | light), "
                    "power (performance | balanced | saver), sound (speakers / headphones by name) and commands (things "
                    "to do as if they said them, e.g. 'turn on quiet mode'). "
                    "Some are learned from what they usually open together. 'game mode' = do not disturb + offers to "
                    "close what's eating CPU (ask first). If they decline an offered routine twice, stop_offering."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "run | end | list | save | forget | stop_offering"},
        "brightness": {"type": "INTEGER", "description": "for save: every monitor's brightness 0-100"},
        "volume": {"type": "INTEGER", "description": "for save: PC volume 0-100"},
        "theme": {"type": "STRING", "description": "for save: dark | light"},
        "power": {"type": "STRING", "description": "for save: performance | balanced | saver"},
        "sound": {"type": "STRING", "description": "for save: which speakers / headphones"},
        "commands": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "for save: other commands to run, in their words"},
        "name": {"type": "STRING", "description": "the routine, e.g. 'studio mode', 'game mode'"},
        "apps": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "for save: apps to open"},
        "playlist": {"type": "STRING", "description": "for save: one of their playlists to play"},
        "quiet": {"type": "BOOLEAN", "description": "for save: turn on do not disturb too"},
        "confirmed": {"type": "BOOLEAN", "description": "game mode: true only after they said yes to closing the listed apps"}},
        "required": ["action"]},
}


# ── offering one when its trigger starts ─────────────────────────────────────────────────────────────────
class Offerer:
    """When a routine's trigger app appears and its other apps aren't open: offer once that day."""
    def __init__(self, notice, proactive_on):
        self.notice, self.proactive_on = notice, proactive_on
        self.prev: set = set()

    def check(self, open_now: set | None = None) -> tuple[str, str] | None:
        open_now = open_now if open_now is not None else _open_now()
        new = open_now - self.prev
        self.prev = open_now
        if not new:
            return None
        d = _load()
        today = datetime.date.today().isoformat()
        for k, r in d.get("routines", {}).items():
            trig = (r.get("trigger") or "").lower()
            if not trig or r.get("no_offer") or d.get("offered", {}).get(k) == today:
                continue
            try:
                import offers
                if offers.is_muted(f"routines:{nice(trig)}"):         # "don't ask me that again" (Nov 14)
                    continue
            except Exception:
                pass
            if trig not in new and nice(trig).lower() not in new:
                continue
            missing = [nice(a) for a in r.get("apps", [])[1:] if a.lower() not in open_now and nice(a).lower() not in open_now]
            if not missing and not (r.get("music") or r.get("playlist")):
                continue
            with _lock:
                d = _load()
                d.setdefault("offered", {})[k] = today
                _save(d)
            what = " and ".join([", ".join(missing[:-1]), missing[-1]] if len(missing) > 1 else missing) if missing else ""
            music = r.get("playlist") or ("music" if r.get("music") else "")
            ask = f"Want {what}{' and ' if what and music else ''}{'some ' + music if music == 'music' else music} too, like usual?"
            return (ask, f"offer: if they say yes, routine action=run name='{r['name']}'. If no, just carry on. "
                         f"'Don't ask me that again' = stop_asking action=stop what=that.", f"routines:{nice(trig)}")
        return None

    def loop(self):
        n = 0
        while True:
            time.sleep(20)
            n += 1
            try:
                if n % 180 == 1:                       # re-learn every hour
                    refresh()
                found = self.check()
                if found and self.proactive_on():
                    import offers
                    offers.say(self.notice, found[0], found[2], question=True, note=found[1])
            except Exception as e:
                print(f"[Routines] ⚠️ {e}")


_started = False


def start(notice, proactive_on):
    global _started
    if _started:
        return
    _started = True
    o = Offerer(notice, proactive_on)
    o.prev = _open_now()                               # what's open at startup isn't "just started"
    threading.Thread(target=o.loop, daemon=True, name="routines").start()


TOOLS = {"routine": routine}
DECLARATIONS = [DECLARATION]
