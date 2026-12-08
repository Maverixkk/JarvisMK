"""A few quality-of-life tools: per-app volume, window snapping, quick PC facts, and "days until" a date."""
import ctypes
import datetime
import re
import shutil
import socket
import time


# ── per-app volume ──────────────────────────────────────────────────────────────
def _game_proc() -> str:
    try:
        import awareness
        s = awareness.snapshot()
        if s.get("game"):
            for w in s.get("windows", []):
                if w.get("title") and s["game"].lower() in (w.get("title") or "").lower():
                    return (w.get("proc") or "").lower()
        title, proc = s.get("focused") or ("", "")
        return (proc or "").lower()
    except Exception:
        return ""


def _match_procs(name: str) -> set:
    n = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    aliases = {"spotify": ["spotify"], "discord": ["discord"], "chrome": ["chrome"], "edge": ["msedge"],
               "opera": ["opera"], "firefox": ["firefox"], "brave": ["brave"], "vlc": ["vlc"],
               "roblox": ["robloxplayerbeta"], "steam": ["steam"], "spotifymusic": ["spotify"]}
    if n in ("game", "thegame", "mygame", "this", "thisapp", "thiswindow", "whatimplaying"):
        g = _game_proc()
        return {g} if g else set()
    for key, procs in aliases.items():
        if n and (n in key or key in n):
            return set(procs)
    return {n} if n else set()


LAST_KEY = [""]                 # the app last changed, already worked out ("proc:discord"): 'it' stays that app
_app_before: dict = {}          # app -> (time of his last change, [(session volume, level, muted)]) for "change it back"


def _sessions():
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass
    from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume
    out = []
    for s_ in AudioUtilities.GetAllSessions():
        try:
            p = s_.Process
            if p:
                out.append((p.name(), s_._ctl.QueryInterface(ISimpleAudioVolume)))
        except Exception:
            continue
    return out


def _pretty_app(exe: str) -> str:
    n = exe.rsplit(".", 1)[0]
    return {"msedge": "Edge", "opera": "Opera", "robloxplayerbeta": "Roblox", "fortniteclient-win64-shipping": "Fortnite",
            "discord": "Discord", "spotify": "Spotify", "chrome": "Chrome", "firefox": "Firefox"}.get(n.lower(), n)


def app_volume(app: str = "", action: str = "set", level: int | None = None, **_) -> str:
    """Set/raise/lower/mute one app's own volume (not the whole PC); read one or every app; undo."""
    act = (action or "set").lower()
    if act in ("list", "all") or (not (app or "").strip() and act in ("get", "read")):
        try:
            seen = {}
            for exe, v in _sessions():
                nm = _pretty_app(exe)
                if nm not in seen:
                    seen[nm] = f"{nm} {int(v.GetMasterVolume() * 100 + 0.5)}%" + (" (muted)" if v.GetMute() else "")
        except Exception as e:
            return f"Couldn't read the app volumes, sir: {e}"
        return ("App volumes: " + ", ".join(seen.values()) + ".") if seen else "No apps are making sound right now, sir."
    procs = set(app[5:].split(",")) if (app or "").startswith("proc:") else _match_procs(app)
    if not procs:
        return "Which app's volume, sir?"
    hits = []
    try:
        hits = [v for exe, v in _sessions() if any(a in exe.lower() for a in procs)]
    except Exception:
        hits = []
    if not hits:
        return f"{app} doesn't seem to be playing any sound, sir."
    label = app.strip() or "that app"
    key = ",".join(sorted(procs))
    if label.startswith("proc:"):
        label = _pretty_app(sorted(procs)[0])
    if act in ("get", "read", "status"):
        v = hits[0]
        return f"{label} is at {int(v.GetMasterVolume() * 100 + 0.5)}%{' (muted)' if v.GetMute() else ''}, sir."
    if act in ("undo", "back", "restore"):
        b = _app_before.pop(key, None)
        if not b:
            return f"I haven't changed {label}'s volume to put back, sir."
        try:
            for i_, v in enumerate(hits):
                lv, mu = b[1][min(i_, len(b[1]) - 1)]
                v.SetMasterVolume(lv, None)
                v.SetMute(1 if mu else 0, None)
        except Exception as e:
            return f"Couldn't put {label} back, sir: {e}"
        return f"{label} back to {int(b[1][0][0] * 100 + 0.5)}%, sir."
    if key not in _app_before or time.time() - _app_before[key][0] > 1800:
        _app_before[key] = (0, [(v.GetMasterVolume(), bool(v.GetMute())) for v in hits])
    _app_before[key] = (time.time(), _app_before[key][1])
    LAST_KEY[0] = "proc:" + key
    try:
        for v in hits:
            if act in ("mute", "off"):
                v.SetMute(1, None)
            elif act in ("unmute", "on"):
                v.SetMute(0, None)
            else:
                cur = v.GetMasterVolume()
                if act in ("up", "louder", "raise"):
                    tgt = min(1.0, cur + (level or 15) / 100)
                elif act in ("down", "quieter", "lower"):
                    tgt = max(0.0, cur - (level or 15) / 100)
                else:
                    tgt = max(0.0, min(1.0, (level if level is not None else 50) / 100))
                v.SetMute(0, None)
                v.SetMasterVolume(tgt, None)
    except Exception as e:
        return f"Couldn't change {label}'s volume, sir: {e}"
    if act in ("mute", "off"):
        return f"{label} muted, sir."
    if act in ("unmute", "on"):
        return f"{label} unmuted, sir."
    pct = int(hits[0].GetMasterVolume() * 100 + 0.5)
    return f"{label} at {pct}%, sir."


# ── window snapping ─────────────────────────────────────────────────────────────
_VK = {"lwin": 0x5B, "shift": 0x10, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}


def _combo(*keys):
    vks = [_VK[k] for k in keys]
    for vk in vks:
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def snap_window(where: str = "left", **_) -> str:
    w = (where or "left").lower().strip()
    try:
        if w in ("left", "snap left", "left half"):
            _combo("lwin", "left"); return "Snapped left, sir."
        if w in ("right", "snap right", "right half"):
            _combo("lwin", "right"); return "Snapped right, sir."
        if w in ("maximize", "max", "fullscreen", "full screen", "full"):
            _combo("lwin", "up"); return "Maximised, sir."
        if w in ("minimize", "min", "hide"):
            _combo("lwin", "down"); return "Minimised, sir."
        if w in ("other monitor", "next monitor", "other screen", "move right screen", "right monitor"):
            _combo("lwin", "shift", "right"); return "Moved to your other screen, sir."
        if w in ("left monitor", "move left screen", "previous monitor"):
            _combo("lwin", "shift", "left"); return "Moved to your other screen, sir."
        if w in ("top left", "top-left"):
            _combo("lwin", "left"); _combo("lwin", "up"); return "Top-left corner, sir."
        if w in ("top right", "top-right"):
            _combo("lwin", "right"); _combo("lwin", "up"); return "Top-right corner, sir."
    except Exception as e:
        return f"Couldn't move the window, sir: {e}"
    return "I can snap it left, right, to a corner, your other monitor, maximise or minimise, sir."


# ── quick PC facts ──────────────────────────────────────────────────────────────
def _gb(n):
    return f"{n / 1024**3:.0f} GB" if n >= 1024**3 else f"{n / 1024**2:.0f} MB"


def pc_info(what: str = "", **_) -> str:
    w = (what or "").lower()
    bits = []
    if not w or re.search(r"storage|space|disk|drive|full", w):
        drives = []
        for d in "CDEFG":
            root = f"{d}:\\"
            try:
                u = shutil.disk_usage(root)
                drives.append(f"{d}: {_gb(u.free)} free of {_gb(u.total)}")
            except Exception:
                continue
        if drives:
            bits.append("Storage — " + "; ".join(drives))
    if re.search(r"\bip\b|address|network|wifi", w):
        try:
            host = socket.gethostname()
            ip = socket.gethostbyname(host)
            bits.append(f"Local IP {ip}")
        except Exception:
            pass
    if re.search(r"cpu|processor|lag|slow|hog", w) and \
            re.search(r"top|using|hog|eating|taking|most|which|process|what.?s|apps?|programs?", w):
        top = _top_cpu()
        if top:
            bits.append(top)
    if not w or re.search(r"running|how.?s|performance|cpu|ram|memory|health|temp|hot", w):
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=0.3)
            vm = psutil.virtual_memory()
            bits.append(f"CPU {cpu:.0f}%, RAM {vm.percent:.0f}% of {_gb(vm.total)}")
        except Exception:
            pass
        try:
            import awareness
            g = awareness.snapshot().get("gpu")
            if g:
                bits.append(f"GPU {g[0]}% at {g[1]}°C")
        except Exception:
            pass
    if re.search(r"output|speaker|headphone|audio|sound|playing through|mic|microphone|input", w):
        a = _audio_devices()
        if a:
            bits.append(a)
    if re.search(r"shut ?down|turned? off|restart|reboot|crash|sleep|power|went off|died|blue ?screen|wake|woke", w):
        bits.append(_power_history())
    return (" · ".join(bits) + ", sir.") if bits else "I couldn't read that, sir."


def _top_cpu(n: int = 5) -> str:
    """Which apps are using the most CPU right now (measured over ~0.6 s, grouped by app, % of the whole CPU)."""
    try:
        import psutil
        import time as _t
        from actions.winutil import procs as _procs      # own info dicts: p.info is shared across threads
        procs = _procs(["name"])
        for p, _ in procs:
            try:
                p.cpu_percent(None)
            except Exception:
                pass
        _t.sleep(0.6)
        cores = psutil.cpu_count() or 1
        use: dict = {}
        for p, info in procs:
            try:
                name = (info["name"] or "").replace(".exe", "")
                if not name or name.lower() in ("system idle process", "idle"):
                    continue
                use[name] = use.get(name, 0.0) + p.cpu_percent(None) / cores
            except Exception:
                continue
        top = sorted(use.items(), key=lambda x: -x[1])[:n]
        top = [(k, v) for k, v in top if v >= 0.5]
        return ("Top CPU right now: " + ", ".join(f"{k} {v:.0f}%" for k, v in top)) if top else "Nothing is using much CPU right now"
    except Exception:
        return ""


def _audio_devices() -> str:
    """The Windows DEFAULT playback / recording devices — what sound actually goes through."""
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass
    out = []
    try:
        from pycaw.pycaw import AudioUtilities
        for label, getter in (("Audio output", "GetSpeakers"), ("Mic", "GetMicrophone")):
            try:
                d = getattr(AudioUtilities, getter)()
                name = getattr(d, "FriendlyName", None)
                if not name:
                    name = AudioUtilities.CreateDevice(d).FriendlyName
                if name:
                    out.append(f"{label}: {name}")
            except Exception:
                continue
    except Exception as e:
        return f"Couldn't read the audio devices ({e})"
    return " · ".join(out)


_POWER_IDS = {41: "lost power / crashed without shutting down properly", 6008: "the previous shutdown was unexpected",
              1074: "", 6006: "shut down normally", 12: "started up", 42: "went to sleep", 107: "woke from sleep"}


def _power_history(days: int = 3) -> str:
    """Recent shutdowns / restarts / sleeps / wakes from Windows' System log (read-only)."""
    import subprocess
    ps = ("$e = Get-WinEvent -FilterHashtable @{LogName='System'; Id=41,42,107,1074,6006,6008,12; "
          f"StartTime=(Get-Date).AddDays(-{days})}} -MaxEvents 14 -ErrorAction SilentlyContinue; "
          "foreach ($x in $e) { '{0:ddd h:mm tt}|{1}|{2}' -f $x.TimeCreated, $x.Id, "
          "(($x.Message -split \"`n\")[0]).Trim() }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        lines = [l for l in r.stdout.splitlines() if l.count("|") >= 2]
    except Exception as e:
        return f"Couldn't read the power history ({e})"
    if not lines:
        return f"No shutdowns, restarts or sleeps logged in the last {days} days"
    events = []
    for l in lines[:8]:
        when, eid, msg = l.split("|", 2)
        eid = int(eid) if eid.isdigit() else 0
        if eid == 1074:
            m = re.search(r"process (.+?) has initiated the (power off|restart|shutdown)", msg, re.I)
            what = (f"{m.group(2).lower()} started by {m.group(1).split(chr(92))[-1].split(' (')[0]}" if m
                    else "shutdown/restart requested")
        else:
            what = _POWER_IDS.get(eid, msg[:80])
        events.append(f"{when}: {what}")
    return "Power history (newest first) — " + "; ".join(events)


# ── days until a date ───────────────────────────────────────────────────────────
_MONTHS = {m.lower(): i for i, m in enumerate(
    ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
     "November", "December"])}
_MONTHS.update({m[:3].lower(): i for m, i in list(_MONTHS.items()) if m})


def _holiday(name: str, year: int):
    h = {"christmas": (12, 25), "christmas eve": (12, 24), "halloween": (10, 31), "new year": (1, 1),
         "new years": (1, 1), "new year's": (1, 1), "valentines": (2, 14), "valentine's": (2, 14),
         "july 4th": (7, 4), "fourth of july": (7, 4), "independence day": (7, 4)}
    for k, (mo, da) in h.items():
        if k in name:
            return datetime.date(year, mo, da)
    return None


def days_until(date: str = "", **_) -> str:
    q = " ".join((date or "").lower().split()).strip(" ?.!")
    q = re.sub(r"^(how many days|how long|days) (until|till|til|to|until it'?s)\s+", "", q).strip()
    q = re.sub(r"^(until|till|til)\s+", "", q).strip()
    today = datetime.date.today()
    target = None
    hol = _holiday(q, today.year)
    if hol:
        target = hol if hol >= today else _holiday(q, today.year + 1)
    if target is None:
        m = re.search(r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(\d{4}))?", q) or \
            re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]+)", q)
        if m:
            g = m.groups()
            mo = _MONTHS.get((g[0] if g[0] in _MONTHS else g[1]), 0)
            day = int(g[1] if g[0] in _MONTHS else g[0])
            yr = int(g[2]) if len(g) > 2 and g[2] else today.year
            try:
                target = datetime.date(yr, mo, day)
                if target < today and (len(g) <= 2 or not g[2]):
                    target = datetime.date(yr + 1, mo, day)
            except ValueError:
                return "That date doesn't look right, sir."
    if target is None:
        m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", q)
        if m:
            try:
                if m.group(1):
                    target = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                else:
                    yr = m.group(6)
                    yr = int(yr) + (2000 if yr and len(yr) == 2 else 0) if yr else today.year
                    target = datetime.date(yr, int(m.group(4)), int(m.group(5)))
                    if target < today and not m.group(6):
                        target = target.replace(year=yr + 1)
            except ValueError:
                return "That date doesn't look right, sir."
    if target is None:
        return "Which date, sir?"
    n = (target - today).days
    when = target.strftime("%B %-d") if hasattr(datetime.date, "strftime") else str(target)
    try:
        when = target.strftime("%B %-d")
    except ValueError:
        when = target.strftime("%B %d").replace(" 0", " ")
    if n == 0:
        return f"That's today, sir."
    if n < 0:
        return f"{when} was {-n} day{'s' if -n != 1 else ''} ago, sir."
    return f"{n} day{'s' if n != 1 else ''} until {when}, sir."


TOOLS = {"app_volume": app_volume, "snap_window": snap_window, "pc_info": pc_info, "days_until": days_until}
DECLARATIONS = [
    {"name": "app_volume",
     "description": ("Change ONE app's volume, not the whole PC ('turn Spotify down', 'make Discord louder', 'mute "
                     "the game', 'set chrome to 20'). app = the app name, or 'game' for the game they're playing. "
                     "action set (with level 0-100) | up | down | mute | unmute | get (how loud that app is) | list "
                     "(every app making sound and its volume; app can be empty) | undo (put that app back to "
                     "how it was before your last changes)."),
     "parameters": {"type": "object", "properties": {
         "app": {"type": "string", "description": "spotify, discord, chrome, 'game', etc."},
         "action": {"type": "string", "description": "set | up | down | mute | unmute | get | list | undo"},
         "level": {"type": "integer", "description": "0-100 for set, or step for up/down"}}}},
    {"name": "snap_window",
     "description": ("Move/snap the window the user's looking at ('snap this left', 'put this on my other monitor', "
                     "'maximize this'). where = left | right | maximize | minimize | other monitor | top left | "
                     "top right."),
     "parameters": {"type": "object", "properties": {"where": {"type": "string"}}, "required": ["where"]}},
    {"name": "pc_info",
     "description": ("Quick facts about this PC — free storage, local IP, how it's running (CPU/RAM/GPU), which "
                     "audio output / mic is in use, or its power history (when and why it shut down, restarted, "
                     "crashed, slept or woke — from Windows' event log). 'how much storage do I have left?', "
                     "'what's my IP?', 'what's my audio output?', 'why did my PC turn off?', 'did it restart?'"),
     "parameters": {"type": "object", "properties": {
         "what": {"type": "string", "description": "storage | ip | performance | audio output | power history "
                                                    "(blank = storage + performance)"}}}},
    {"name": "days_until",
     "description": ("How many days until a date or holiday — 'how many days until Christmas / my birthday / "
                     "Dec 25 / finals'. date = the day or holiday named."),
     "parameters": {"type": "object", "properties": {"date": {"type": "string"}}, "required": ["date"]}},
]
