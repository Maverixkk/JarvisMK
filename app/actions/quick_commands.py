"""Instant commands: handled locally the moment Jarvis hears them, no AI round trip.

try_quick(text) returns None if it isn't a simple command (then Claude handles it),
or (log_text, spoken_text_or_None) if it was handled.
"""
import json
import random
import re
from pathlib import Path
import threading
import time

from actions import direct_control as dc

_FILLER_START = re.compile(r"^(?:(?:hey|yo|ok|okay|so|um|uh|jarvis|can you|could you|would you|will you|"
                           r"please|go ahead and|just|i want you to|i need you to)\s+)+")
_FILLER_END = re.compile(r"(?:\s+(?:please|for me|now|right now|real quick|thanks|thank you|jarvis))+$")
_FAIL = ("couldn't", "isn't running", "not running", "no window", "several apps", "unknown", "won't",
         "not found", "no matching", "failed", "error")


def _sounds_like_jarvis(word: str) -> bool:
    import difflib
    r = difflib.SequenceMatcher(None, word, "jarvis").ratio()
    return r >= 0.6 or (r >= 0.5 and word.startswith("j"))


def _clean(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"[^\w\s'%-]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    words = t.split()
    if words and _sounds_like_jarvis(words[0]):      # misheard wake word ("Jivers play...")
        t = " ".join(words[1:])
    t = re.sub(r"^(played|playing|plays|place)\b", "play", t)   # common mishearings of "play"
    t = re.sub(r"^(opened|opening|opens|often|openly)\b", "open", t)   # …and of "open"
    t = re.sub(r"^(turned|turns|turning)\b", "turn", t)
    t = _FILLER_START.sub("", t)
    # "pause my music" misheard as "possible music", "paws the music", "post my music"…
    t = re.sub(r"^(possible|possibly|positive|pose|paws|pours|pass|post|pores|purse|paul's|polls|posh|porch|"
               r"puzzle|puzzles|puzzled|pause'll|paused|pauses|pausing|posted|poses|pals|palms|parse|pulse|pods|"
               r"pause\s+a|pause\s+them)\b"
               r"(?=\s+(?:my |the |this |a )?(?:music|song|songs|track|spotify|it)\b)", "pause", t)
    t = re.sub(r"^pause\s+(?:my|the|this)?\s*musics?\b", "pause my music", t)
    t = re.sub(r"^(played|playing|plays|place)\b", "play", t)
    t = re.sub(r"^(opened|opening|opens|often|openly)\b", "open", t)
    t = _FILLER_END.sub("", t)
    return t.strip()


LAST = None   # (tool name, args) of the last instant command, for Jarvis's second brain
_RAW = [""]   # Nov 30: the request as said (before _clean drops "+", "/" and commas), for everyday.py
PRESS_OK = [lambda: False]   # Nov 16: set by main.py — a live request from the owner, at the PC or (Nov 17) his phone
LEVEL = ["volume", 0.0]   # the last level they changed (volume / brightness) and when — for "turn it down more"


def note_level(which: str):
    LEVEL[0], LEVEL[1] = which, time.time()


def change_back() -> str:
    """Put back the level he changed last (Nov 30: shared by "change it back" and "undo that")."""
    from actions import direct_control as dc
    was = LEVEL[0]
    note_level("volume")
    LEVEL[1] = 0.0
    if was in ("audio", "audio:mic"):
        return dc.audio_device("back", mic=was == "audio:mic")
    if was == "theme":
        return dc.theme("toggle")
    if was == "power":
        return dc.power_mode("back")
    if was == "brightness":
        return dc.brightness(action="undo")
    if was.startswith("app:"):
        import quick_tools
        return quick_tools.app_volume(app=was[4:], action="undo")
    return dc.volume("undo")


def _it_means_brightness(t: str) -> bool:
    """'turn it down more' right after a brightness change = brightness (Nov 9: it turned the VOLUME down).
    Naming volume / music / sound still means volume."""
    return LEVEL[0] == "brightness" and time.time() - LEVEL[1] < 300 and \
        not re.search(r"\b(volume|music|sound|song|audio|spotify|louder|quieter)\b", t)
def _it_means_app(t: str) -> bool:
    """'turn it down more' right after changing ONE app's volume ('turn Discord down') = that app again.
    Saying volume / music / sound still means the whole PC."""
    return LEVEL[0].startswith("app:") and time.time() - LEVEL[1] < 300 and \
        bool(re.fullmatch(r"turn(?:ed)? (?:it|that) (?:up|down)(?: a (?:little|bit|little bit|tad|touch))?(?: more)?|"
                          r"turn(?:ed)? (?:up|down) (?:it|that)(?: more)?|(?:a (?:little|bit) )?(?:more)", t) or
             re.fullmatch(r"turn(?:ed)? (?:it )?(?:up|down) (?:a (?:little|bit|little bit|tad|touch) )?more", t))


on_late = None   # set by main: say something later (a launch that turned out to fail after he'd answered)


_sites = {"at": 0.0, "hosts": []}


def _open_exactly(site: str) -> str:
    import webbrowser
    import browsers
    browsers.open_url(f"https://{site}")
    return f"Opened {site} instead."


def _known_site(target: str) -> str:
    """A site you've never visited that starts like one you visit often is probably that one misheard
    ("gethub.com" heard instead of github.com). Same rule as misheard names: same first letters, same
    ending, about as long, and only one fits — else it opens exactly what was heard."""
    import difflib
    m = re.match(r"(?:https?://)?(?:www\.)?([\w-]+)\.([\w.]+)", target, re.I)
    if not m:
        return target
    name, tld = m.group(1).lower(), m.group(2).lower()
    if time.time() - _sites["at"] > 600:
        try:
            from actions import browser_history
            _sites["hosts"] = [h for h, n in browser_history.top_sites(days=30, limit=60) if n >= 3]
        except Exception:
            _sites["hosts"] = []
        _sites["at"] = time.time()
    hosts = _sites["hosts"]
    if not hosts or any(h == f"{name}.{tld}" or h.endswith(f".{name}.{tld}") for h in hosts):
        return target
    cands = []
    for h in hosts:
        hm = re.match(r"([\w-]+)\.([\w.]+)$", h)
        if not hm or hm.group(2) != tld:
            continue
        hn = hm.group(1)
        r = difflib.SequenceMatcher(None, name, hn).ratio()
        if hn[:2] == name[:2] and abs(len(hn) - len(name)) <= 2 and r >= 0.4:
            cands.append((r, h))
    if len(cands) == 1:
        print(f"[Quick] ('{name}.{tld}' — never visited; you visit {cands[0][1]} a lot — opening that)")
        try:
            import followups
            heard = f"{name}.{tld}"
            followups.pick(heard, cands[0][1], [heard], _open_exactly, domain="site", shortcut=False)
        except Exception:
            pass
        return cands[0][1]
    return target


def _soon(fn, say_now: str | None, wait: float = 1.2):
    """Run a launch; if it's still going after `wait` s (Steam games, Roblox, a restart: 5-9 s, once 39 s — all
    spent checking that it really started), answer NOW and finish in the background. Only a failure is spoken
    afterwards, so you're never left waiting on a success he'd only confirm."""
    box = {}

    def run():
        try:
            box["r"] = fn()
        except Exception as e:
            box["r"] = f"Couldn't do that: {e}"
    th = threading.Thread(target=run, daemon=True, name="quick-launch")
    th.start()
    th.join(wait)
    if "r" in box:
        return box["r"], False

    def watch():
        th.join(120)
        r = str(box.get("r", "It's still starting."))
        print(f"[Quick] (finished in the background) {r[:120]}")
        if any(f in r.lower() for f in _FAIL + ("didn't", "did not", "not installed")) and on_late:
            on_late(r)
    threading.Thread(target=watch, daemon=True).start()
    return say_now, True

# A careful-app question he just asked ("Just checking before I nuke claude… want me to anyway?"):
# (verb, app, time). "yes" / "do it", or asking for the same thing again, is the go-ahead — a default is a
# question, not a wall. Anything else clears it.
PENDING = None
PENDING_YES = None           # (what to do on "yes", when it was asked) — e.g. deleting a clip


def ask_yes(fn):
    global PENDING_YES
    PENDING_YES = (fn, time.time())


_YES = re.compile(r"(?:yes|yeah|yep|yup|ya|sure|ok|okay|do it|go ahead|go for it|yes do it|yes please|"
                  r"i'?m sure|i said so|just do it|do it anyway|anyway|confirm|confirmed)(?:\s+(?:sir|please|now|jarvis))*")
_INSIST = re.compile(r"\b(?:anyway|anyways|i'?m sure|i said|for real|just do it|seriously)\b")


def _open_now(name: str) -> bool:
    """Is an app by (about) this name open right now? (window titles + programs)"""
    n = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    if len(n) < 3:
        return False
    try:
        return " IS running" in (dc.running_apps(search=name) or "")
    except Exception:
        return False


def _careful(verb: str, app: str, insisted: bool):
    """Run close / nuke; a careful app comes back as a question, which is remembered for the yes."""
    global PENDING, LAST
    fn = dc.nuke if verb == "nuke" else dc.close_app
    again = bool(PENDING and PENDING[0] == verb and PENDING[1] == app and time.time() - PENDING[2] < 180)
    r = fn(app_name=app, confirmed=insisted or again)
    PENDING = (verb, app, time.time()) if dc.is_check(r) else None
    LAST = (("nuke" if verb == "nuke" else "close_app"), {"app_name": app, **({"confirmed": True} if insisted or again else {})})
    return r

# "do X in app Y" in one go: (what you say, app to open, button to press, what he says)
_ROUTINES = [
    (r"(?:run|start|do|launch|perform|begin)\s+(?:a\s+|an\s+)?(?:quick\s+|full\s+|virus\s+|threat\s+)*"
     r"(?:malware ?bytes?|malwarebyte)\s+(?:scan|check)(?:\s+(?:please|now|for me))*"
     r"|(?:run|start|do)\s+(?:a\s+)?(?:virus\s+)?scan\s+(?:with|on|in|using)\s+(?:malware ?bytes?)(?:\s+(?:please|now))*"
     r"|(?:scan|check)\s+(?:my\s+)?(?:pc|computer|laptop)\s+(?:with\s+malware ?bytes?|for (?:viruses|malware))(?:\s+please)*"
     r"|malware ?bytes?\s+scan"
     r"|(?:check|scan)\s+(?:my\s+|the\s+|this\s+)?(?:pc\s+|computer\s+|laptop\s+)?for\s+(?:viruses|virus|malware)(?:\s+(?:please|now|for me))*"
     r"|(?:run|do|start)?\s*(?:a\s+)?virus\s+(?:check|scan)(?:\s+(?:please|now|for me))*",
     "Malwarebytes", "Scan", "Malwarebytes scan started."),
]


def _have(what: str) -> bool:
    import json
    from pathlib import Path
    base = Path(__file__).resolve().parent.parent
    if what == "google":
        return (base / "config" / "google_token.json").exists()
    try:
        cfg = json.loads((base / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        return False
    from actions import smart_home
    return smart_home.connected(cfg)


_COLOR_WORDS = ("red|green|blue|white|warm white|yellow|orange|purple|pink|cyan|teal|magenta|lime|gold|violet|"
                "indigo|turquoise|lavender|crimson|amber")


def _smart_home(t: str):
    """Instant light/switch commands. Returns None if it isn't one (or no smart home is connected)."""
    global LAST
    if not _have("smart_home"):
        return None
    from actions import smart_home as sh
    dev = None
    m = re.fullmatch(r"(?:turn|switch|shut|flip)\s+(on|off)\s+(?:the\s+|my\s+)?(.+?)", t) or \
        re.fullmatch(r"(?:turn|switch|shut|flip)\s+(?:the\s+|my\s+)?(.+?)\s+(on|off)", t) or \
        re.fullmatch(r"(?:the\s+|my\s+)?(lights?|.+? lights?|.+? lamp|.+? switch|.+? plug|.+? fan)\s+(on|off)", t) or \
        re.fullmatch(r"(lights) (out)", t)
    if m:
        a, b = m.group(1), m.group(2)
        state, dev = (a, b) if a in ("on", "off") else (b, a)
        state = "off" if state == "out" else state
        if sh._match(dev):
            LAST = ("smart_home", {"action": state, "device": dev})
            r = sh.smart_home(state, dev)
            return (r, None if not r.startswith(("I couldn't", "Couldn't")) else r)
        return None
    m = re.fullmatch(rf"(?:set|make|turn|change|put)\s+(?:the\s+|my\s+)?(.+?)\s+(?:to\s+)?({_COLOR_WORDS})", t) or \
        re.fullmatch(rf"(?:the\s+|my\s+)?(lights?|.+? lights?)\s+(?:to\s+)?({_COLOR_WORDS})", t)
    if m and sh._match(m.group(1)):
        LAST = ("smart_home", {"action": "color", "device": m.group(1), "value": m.group(2)})
        r = sh.smart_home("color", m.group(1), m.group(2))
        return (r, None if not r.startswith(("I couldn't", "Couldn't")) else r)
    m = re.fullmatch(r"(?:set|dim|turn|put)\s+(?:the\s+|my\s+)?(.+?)\s+(?:to\s+|down to\s+|up to\s+)?(\d{1,3})(?:\s*%| percent)", t) or \
        re.fullmatch(r"(?:set|dim|turn|put)\s+(?:the\s+|my\s+)?(.*?lights?|.+? lamp)\s+(?:to\s+|down to\s+|up to\s+)?(\d{1,3})", t) or \
        re.fullmatch(r"(?:the\s+|my\s+)?(lights?|.+? lights?)\s+(?:to\s+)?(\d{1,3})(?:\s*%| percent)?", t)
    if m and sh._match(m.group(1)):
        LAST = ("smart_home", {"action": "brightness", "device": m.group(1), "value": m.group(2)})
        r = sh.smart_home("brightness", m.group(1), m.group(2))
        return (r, None if not r.startswith(("I couldn't", "Couldn't")) else r)
    m = re.fullmatch(r"dim (?:the |my )?(lights?|.+? lights?|.+? lamp)", t)
    if m and sh._match(m.group(1)):
        LAST = ("smart_home", {"action": "brightness", "device": m.group(1), "value": "25"})
        r = sh.smart_home("brightness", m.group(1), "25")
        return (r, None)
    return None


_last_spotify_launch = [0.0]


def mentions_spotify(text: str) -> bool:
    t = (text or "").lower()
    if not re.search(r"\b(spotify|spotty|spotif\w*|spot ?ify|spot a fly)\b", t):
        return False
    return not re.search(r"\b(close|quit|exit|kill|shut|end|stop using)\b[^.]*\b(spotify|spotty|spotif)", t)


def open_spotify_now() -> str:
    """Open the Spotify app immediately — no AI, no checks, no waiting (once per ~15 s)."""
    import os
    import threading
    import time
    if time.time() - _last_spotify_launch[0] < 15:
        return "Spotify is opening."
    _last_spotify_launch[0] = time.time()
    def go():
        os.startfile("spotify:")              # starts Spotify, or brings it up if it's already running
        time.sleep(1.2)
        try:                                  # already open but minimised: bring its window forward
            import ctypes
            import psutil
            import pygetwindow as gw
            pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "spotify.exe"}
            pid = ctypes.c_ulong()
            for w in gw.getAllWindows():      # its title is usually the song playing, so match by app
                if not w.title:
                    continue
                ctypes.windll.user32.GetWindowThreadProcessId(w._hWnd, ctypes.byref(pid))
                if pid.value in pids:
                    if w.isMinimized:
                        w.restore()
                    try:
                        w.activate()
                    except Exception:
                        pass
                    break
        except Exception:
            pass
    threading.Thread(target=go, daemon=True).start()
    print("[Timing] ⚡ opening Spotify right away")
    return "Opening Spotify."


def spotify_recently_opened(seconds: float = 30) -> bool:
    import time
    return time.time() - _last_spotify_launch[0] < seconds


def _title(s: str) -> str:
    return " ".join(w if w.isupper() else w.capitalize() for w in s.split())


def _spotify_state():
    """'playing' / 'paused' from Spotify's own window title (it shows 'Artist - Song' while playing and just
    'Spotify' when paused) — instant, no internet. None if Spotify isn't open."""
    try:
        import ctypes
        import psutil
        from ctypes import wintypes
        pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "spotify.exe"}
        if not pids:
            return None
        user32, titles = ctypes.windll.user32, []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                n = user32.GetWindowTextLengthW(hwnd)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(hwnd, buf, n + 1)
                    titles.append(buf.value)
            return True
        user32.EnumWindows(cb, 0)
        titles = [x for x in titles if x and x not in ("Default IME", "MSCTFIME UI", "GDI+ Window")]
        if any(" - " in x for x in titles):
            return "playing"
        if any(x.lower().startswith("spotify") for x in titles):
            return "paused"
    except Exception:
        pass
    return None


def _other_media_open() -> bool:
    """A video site open in a browser (so 'pause' might be for that, not Spotify)."""
    try:
        from actions import pc_files
        return any(re.search(r"YouTube|Twitch|Netflix|Prime Video|Disney\+|Crunchyroll|Kick", t)
                   for _h, _p, t, _c in pc_files._visible_windows())
    except Exception:
        return False


def _default_browser() -> str:
    """The browser they use: the one they picked ("use Brave"), else Windows' default ('Opera GX', 'Chrome'…)."""
    try:
        import browsers
        b = browsers.preferred()
        if b:
            return b
    except Exception:
        pass
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice")
        prog = str(winreg.QueryValueEx(k, "ProgId")[0]).lower()
    except Exception:
        prog = ""
    for key, name in (("operagx", "Opera GX"), ("opera gx", "Opera GX"), ("opera", "Opera"), ("chrome", "Chrome"),
                      ("brave", "Brave"), ("firefox", "Firefox"), ("msedge", "Edge"), ("edge", "Edge")):
        if key in prog:
            return name
    return "Edge"                                       # (Windows' own default when none was ever picked)


def _spotify(**params):
    global LAST
    LAST = ("spotify", params)
    from actions.spotify_control import spotify
    try:
        return spotify(parameters=params)
    except Exception as e:
        return f"Spotify: {e}"


_WHEN = r"(?: (?:right )?now| today| (?:right )?now today)?"
_CLOCK_TIME = re.compile(r"(?:what(?:'s| is|s)? the (?:current )?time|what time(?: is it|'s it| it is)|"
                         r"what's the time|time check|got the time)" + _WHEN)
_CLOCK_DATE = re.compile(r"(?:what(?:'s| is|s)? (?:the |today's |todays |the current )?date|"
                         r"what(?:'s| is|s)? today(?:'s date)?|what day(?: of the week)? is it|"
                         r"what(?:'s| is|s)? the day)" + _WHEN)


def _clock(t: str):
    """'what time is it' -> "It's 9:50 PM."; "what's the date" / 'what day is it' -> "It's Thursday, October 29."
    None for anything else."""
    import datetime
    t = re.sub(r"\s+", " ", (t or "").strip(" ?.!")).replace("’", "'")
    is_time = bool(_CLOCK_TIME.fullmatch(t))
    if not is_time and not _CLOCK_DATE.fullmatch(t):
        return None
    now = datetime.datetime.now()                  # the PC's local time
    if is_time:
        s = f"It's {now.strftime('%I:%M %p').lstrip('0')}."
    else:
        s = f"It's {now.strftime('%A, %B')} {now.day}."
    return (s, s)


def _instant_extras(t: str):
    """Timers, Liked Songs, weekly recap, Discord status, 'you awake?'. None = not one of these."""
    global LAST
    # the clock: "what time is it" / "what's the date" — answered from the PC's own clock, no AI round trip.
    # (whole-phrase only: "time in Tokyo", "what time is my quiz", "until…", "what time does it start" go to the AI)
    r = _clock(t)
    if r is not None:
        LAST = ("clock", {})
        return r
    import timers
    # timers — only a clean "N minute timer": anything with extra words (a label, "sleep") goes to the AI
    if "sleep" not in t:
        m = re.fullmatch(r"(?:can you |please )?(?:set|start|make|put on|give me|do|run)?\s*(?:me\s+)?(?:a |an )?"
                         r"(?:timer (?:for |of )?(.+?)|(.+?)(?: long)? timer)(?: please| now)?", t)
        if m:
            dur = (m.group(1) or m.group(2) or "").strip()
            only_time = not re.sub(r"\b(\d+|an?|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|"
                                   r"thirty|forty|fifty|sixty|ninety|half|quarter|of|and|hours?|hrs?|h|minutes?|mins?|"
                                   r"m|seconds?|secs?|s)\b|[\s-]", "", dur)
            secs, label = timers.parse_duration(f"timer for {dur}")
            if secs > 0 and not label and only_time:
                LAST = ("timer", {"action": "set", "duration": dur})
                r = timers.set_timer(duration=dur)
                return (r, r)
    if re.fullmatch(r"(?:cancel|stop|clear|end|kill|delete|turn off)(?: the| my| all| that)?(?: the| my)? timers?"
                    r"(?: please| now)?", t):
        LAST = ("timer", {"action": "cancel"})
        r = timers.cancel_timers()
        return (r, r)
    if re.fullmatch(r"how (?:much time|long)(?: is| do i have)? left(?: on (?:the|my|that) timer)?|"
                    r"(?:how much )?time left(?: on (?:the|my|that) timer)?|timer status|how's (?:the|my) timer", t):
        r = timers.timer_status()
        return (r, r)
    # Liked Songs
    if re.fullmatch(r"(?:play|put on|shuffle|start)(?: me)?(?: up)? (?:my |the )?(?:liked|saved|like|life|likes)"
                    r"(?: songs?| music| tracks?| playlist)(?: please| on shuffle)?", t):
        r = _spotify(action="play", query="liked songs", kind="my_playlist")
        return (r, None if not any(f in r.lower() for f in _FAIL) else r)
    # weekly recap
    if re.fullmatch(r"(?:give me |show me |send me |what'?s |what is )?(?:my |the |a )?weekly recap(?: please)?|"
                    r"what did my week look like|how was my week|recap my week", t):
        import weekly_recap
        LAST = ("weekly_recap", {})
        r = weekly_recap.weekly_recap()
        return (r, r)
    # Discord status (twice this was answered with "Noted.")
    m = re.fullmatch(r"(?:set|change|put|make|switch)(?: my)? discord(?: status)?(?: to| on| as| into)? "
                     r"(online|idle|away|do not disturb|dnd|invisible|offline|appear offline)(?: please| mode)?|"
                     r"(?:set|put|make|switch|change|turn)(?: me| my status)? (?:as |to |on |into )?"
                     r"(online|idle|away|do not disturb|dnd|invisible)(?: mode)? (?:on|in) discord", t)
    if m:
        st = (m.group(1) or m.group(2)).replace("dnd", "do not disturb").replace("away", "idle") \
            .replace("appear offline", "invisible").replace("offline", "invisible")
        from actions import discord_control
        LAST = ("discord_control", {"action": "status", "status": st})
        r = discord_control.set_status(st)
        return (r, r)
    # Discord calls: "decline my calls for an hour", "don't let anyone call me", "let my calls through"
    m = re.fullmatch(r"(?:(?:auto )?(?:decline|block|reject|turn away|stop|ignore|silence)(?: all)?(?: my| any| the)?"
                     r"(?: discord)? calls|don'?t let (?:anyone|anybody|people) call me|no (?:more )?(?:discord )?calls"
                     r"|i don'?t want (?:any )?(?:discord )?calls)(?: on discord)?(?: for (?:the next )?(.+?))?", t)
    if m:
        import scheduled
        from actions import discord_control
        mins = 60.0
        if m.group(1):
            mm = re.fullmatch(scheduled._N + r"\s*" + scheduled._U, m.group(1))
            if not mm:
                return None                                 # "for my stream" etc.: let the AI read it
            mins = scheduled._secs(mm.group(1), mm.group(2)) / 60
        LAST = ("discord_control", {"action": "no_calls", "minutes": mins})
        r = discord_control.no_calls(mins)
        return (r, None)
    if re.fullmatch(r"(?:let|allow)(?: my| all)?(?: discord)? calls(?: through| again| back on)?|(?:you can |people can )?"
                    r"let (?:people|anyone) call me(?: again)?|stop (?:declining|blocking) (?:my )?calls|calls back on", t):
        from actions import discord_control
        return (discord_control.calls_on(), None)
    # a cut-off "can you open up…" — ask what, never guess an app (it once opened Uplay)
    if re.fullmatch(r"(?:can you |could you |please |go )?(?:open|launch|start|pull|bring|boot|load)(?: up)?(?: (?:the|my|a))?", t):
        return ("asked what to open", "Open what, sir?")
    # updates and Obsidian
    if re.fullmatch(r"(?:please )?(?:update|update (?:yourself|jarvis|now)|(?:check|look) for (?:an? )?updates?|install (?:the|that) update|"
                    r"is there an update|any updates?)(?: please| now)?", t):
        import update as jarvis_update
        act = "check" if re.search(r"check|look|is there|any", t) else "install"
        r = jarvis_update.update_jarvis(action=act)
        return (r, r)
    if re.fullmatch(r"(?:open|show)(?: me)? (?:your|my|the) (?:memory|notes|brain|vault) in obsidian|open obsidian", t):
        import obsidian
        r = obsidian.obsidian("open")
        return (r, None)
    # "you awake?" / "you back up yet?" — just answer
    if re.fullmatch(r"(?:are )?(?:you|ya|u)(?:'re)? (?:awake|up|there|here|back|back up|online|alive|listening|working|on)"
                    r"(?: yet| now| jarvis)?|you (?:back|up) yet", t):
        return ("present", "Right here, sir.")
    # Nov 30: everyday things with no AI at all: alarms, more timer controls, reminders, stopwatch, dates, maths,
    # conversions, lists, coin / dice, weather, calendar, lock / sleep / shut down later, Do Not Disturb (everyday.py)
    try:                                                   # Dec 2: "what have I been into lately?"
        import understanding
        r = understanding.instant(t)
        if r is not None:
            return r
    except Exception as e:
        print(f"[Quick] understanding: {e}")
    try:                                                   # Dec 2 (b323): "krillion: name a spider" (revealed lists)
        import krillion
        r = krillion.instant(t)
        if r is not None:
            return r
    except Exception as e:
        print(f"[Quick] krillion: {e}")
    try:
        import everyday
        r = everyday.instant(t, _RAW[0])
    except Exception as e:
        print(f"[Quick] everyday: {e}")
        r = None
    if r is not None:
        LAST = (r[2], r[3])
        return (r[0], r[1])
    return None


# Him closing himself (Nov 7: "shut down Jarvis" closed an app called "down", "close your app" one called "your",
# and "close yourself" got "Shall I shut down?" — then his own check refused the yes).
_ME = r"(?:yourself|urself|jarvis|jervis|you)"
_OFF = (r"(?:shut (?:yourself|urself) down|shut down " + _ME + r"|shut " + _ME + r" off|turn " + _ME + r" off|"
        r"turn off " + _ME + r"|power (?:yourself |urself )?off|(?:quit|exit|close|kill) " + _ME + r"|"
        r"close (?:your|ur) (?:own )?(?:app|program|window)|close everything yourself|close jarvis app)")
_SELF_OFF = re.compile(r"(?:(?:yes|yeah|yep|ok|okay|just|please|go ahead and|now|can you|could you)\s+)*" + _OFF +
                       r"(?:\s+(?:like|and|i mean|or|just)?\s*" + _OFF + r")*(?:\s+(?:please|now|sir|right now))*")
_ABOUT_HIM = re.compile(r"^(?:down|up|off)$|^(?:your|ur)\b|\b(?:yourself|urself|jarvis|jervis|you)\b")


_B = r"(?:opera ?gx|opera|google chrome|chrome|microsoft edge|edge|brave|vivaldi|fire ?fox|mozilla)"
_TAIL = r"(?:\s+(?:instead|anymore|any ?more|again|from now on|for everything|for (?:youtube|music|links|stuff|that)|" \
        r"please|ever|bro|dude|man|jarvis|sir|ok|okay|it'?s (?:the )?wrong (?:one|browser)))*"
_NO = r"(?:don'?t|do not|dont|never|stop|quit|no more)"
_BR_AVOID = re.compile(r"(?:(?:no|nah|bro|dude|jarvis)\s+)*" + _NO + r" (?:use|using|open(?:ing)?(?: (?:stuff|things|it|links|that|them))? (?:in|with)) "
                       r"(?:the )?(" + _B + r"|(?:that|this) (?:one|browser))(?: browser)?" + _TAIL)
_BR_THAT = re.compile(r"(?:(?:no|nah|bro|dude)\s+)*(?:not that browser|wrong browser|(?:that'?s|you used|you opened it in) "
                      r"the wrong browser|(?:use|try) (?:a )?different browser)" + _TAIL)
_BR_USE = re.compile(r"(?:(?:no|nah|just|always|only|please|can you|could you)\s+)*(?:use|open (?:stuff|things|everything|links|it|"
                     r"them|that|everything) (?:in|with)|switch (?:to|browsers? to)|set (?:my )?browser to|make (?:my )?browser) "
                     r"(?:the )?(" + _B + r")(?: browser)?" + _TAIL)


def _browser_choice(t: str):
    """'use brave' -> {use: brave}; 'don't use chrome' -> {avoid: chrome}; 'not that browser' -> {avoid: that}."""
    m = _BR_AVOID.fullmatch(t)
    if m:
        if m.group(1).endswith(" one"):                  # "don't use that one": only right after a link opened
            import browsers
            if not browsers.just_opened():
                return None
        return {"avoid": m.group(1)}
    if _BR_THAT.fullmatch(t):
        return {"avoid": "that"}
    m = _BR_USE.fullmatch(t)
    if m:
        return {"use": m.group(1)}
    return None


def _plain(text: str) -> str:
    """Lower case, no punctuation, and no "Jarvis," in front (but "shut down Jarvis" keeps its Jarvis)."""
    t = re.sub(r"[^\w\s']", " ", (text or "").lower())
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"^(?:hey |ok |okay )?(?:jarvis|jervis)\s+", "", t)


# B-b-buggin' (Nov 7): now its own file, buggin.py, and only once ever (Nov 23): after that it's sent to the Recycle
# Bin on the next start, so it may simply not be there.
def stop_buggin():
    try:
        import buggin
        buggin.stop()
    except Exception:
        pass


def _buggin(text: str):
    try:
        import buggin
    except Exception:
        return None                                   # (used up and recycled)
    try:
        return buggin.check(text)
    except Exception as e:
        print(f"[Buggin] {e}")
        return None


# Nov 7 (a friend's failure report): "I'm about to kill myself" got NO reply (the answer was cut off). It was a
# joke that time — frustration — so an obvious joke gets a light, kind answer that keeps helping, with 988 said
# once at the end. Anything that isn't plainly a joke gets a real, warm answer. Never ignored, never a lecture.
_SELF_HARM = re.compile(r"\b(?:kill|hurt|harm|end)\s+(?:my ?self|me)\b|\bkms\b|\bsuicid\w*|\bwant(?:na| to) die\b|"
                        r"\bend it all\b|\bdon'?t want to (?:live|be alive|be here anymore)\b|\bunalive (?:my ?self|me)\b",
                        re.I)
_JOKEY = re.compile(r"\b(?:lol|lmao|lmfao|bro|bruh|dude|ugh|bro+|can'?t find|cannot find|this (?:token|game|thing|code|"
                    r"homework|lag|wifi)|token|lag|wifi|homework|fortnite|roblox|stupid|annoying|laughing|so bad|"
                    r"if (?:i|this)|i swear|literally)\b", re.I)


# Nov 14 (owner): "always assume it's a joke no matter what unless he's telling Jarvis how serious he's being".
# So the light reply is the default — it still says 988 every time — and the serious one is for when they say they
# mean it, or talk about a plan, a way to do it, a note or goodbye.
_SERIOUS = re.compile(r"\b(?:i'?m (?:dead |being )?serious|not (?:even )?(?:joking|kidding)|no joke|this isn'?t a "
                      r"joke|for real|fr fr|i (?:really )?mean it|i really (?:am|will|want)|actually (?:going|gonna|want)|"
                      r"i have a plan|my plan|goodbye|good ?bye|bye forever|(?:a |my )?(?:suicide )?note|pills|"
                      r"overdose|rope|hang myself|gun|jump off|bridge|cut myself|cutting)\b", re.I)


def _crisis(text: str):
    t = text or ""
    if not _SELF_HARM.search(t) or re.search(
            r"\b(?:game|character|boss|enemy|mob|zombie|he|she|they|mom|dad|mum|teacher|it|this|that|someone|"
            r"somebody)s?\b[^.!?]{0,25}\b(?:kill|hurt)s?(?:ing)?\s+me\b", t, re.I):   # "my mom's gonna kill me"
        return None
    if not _SERIOUS.search(t):
        return ("Don't do that, I'd miss you. Let's sort it out: what are you stuck on? (And if you ever actually "
                "mean it, call or text 988, any time.)",
                "Don't do that, I'd miss you. Let's sort it out. What are you stuck on? And if you ever actually "
                "mean it, call or text 9 8 8, any time.")
    return ("I'm really glad you told me. You matter, and you don't have to deal with this by yourself. Please talk "
            "to someone you trust, or call or text 988 right now (free, 24/7). I'm here too: what's going on?",
            "I'm really glad you told me. You matter, and you don't have to deal with this by yourself. Please talk "
            "to someone you trust, or call or text 9 8 8 right now. It's free, any time. I'm here too. What's going on?")


# "play a 3FS video" = search THAT on YouTube (Nov 8: a friend's Jarvis handed out a random pick — ASMR — instead).
# Only when they name something; "play a good video" / "recommend me a video" still go to the recommender.
_GENERIC_VIDEO = re.compile(r"^(?:a |an |some |me a |me an |me some )?(?:random|good|new|cool|funny|nice|interesting|"
                            r"short|long|youtube|any|fun|chill|different|another|other|fresh|great|decent|video|"
                            r"something|the next|next)(?: one)?$", re.I)


_NUMW = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "fifteen": 15, "twenty": 20,
         "thirty": 30, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "a few": 10,
         "a couple": 2, "a couple of": 2, "half a": 0.5}
_VQ_PRE = r"\W*(?:(?:jarvis|hey|yo|please|can you|could you)\W+)*"


_GAME_OPEN = re.compile(r"(?:^|\bjarvis\W+|[.!?]\s+)(?:(?:can you|could you|please|go ahead and)\s+)*"
                        r"(?:open|launch|start|run|boot(?: up)?|load(?: up)?|fire up|get on|hop on|jump on|put on)\s+"
                        r"(?:up\s+)?(?:the\s+)?(fortnite|fort nite|fortnight|rocket league|fall guys)"
                        r"(?:\s+(?:for me|please|now|real quick))*\W*$", re.I)


def _epic_quick(text: str):
    """'open Fortnite' (even after chatter: "…I'm getting on. Jarvis, open Fortnite") — instantly, through Epic, after
    really checking whether it's already open (Nov 9: he answered "it's already running" without looking)."""
    m = _GAME_OPEN.search((text or "").strip())
    if not m:
        return None
    from actions import direct_control as dc
    r = dc.launch_epic(m.group(1))
    if r is None:
        return None                                      # not installed through Epic: the usual way
    global LAST
    LAST = ("open_app", {"app_name": m.group(1)})
    return (r, r)


_VID = r"(?:the |this |that |my )?(?:youtube )?(?:video|vid|clip on youtube)"
_NUMS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
         "half an": 0.5, "an": 1, "a": 1}


def _num(w: str):
    w = w.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", w):
        return float(w)
    parts = w.replace("-", " ").split()
    if parts and all(p in _NUMS for p in parts):
        return float(sum(_NUMS[p] for p in parts))
    return _NUMS.get(w)


def _timestamp(s: str):
    """'4:30' / '1:02:30' / '4.30' / '4 30' / '4 minutes 30 seconds' / 'minute 4' / 'the 10 minute mark' /
    'an hour and 5 minutes' -> seconds, or None."""
    s = s.strip().lower().rstrip(".!?")
    s = re.sub(r"\b(?:in(?: the video)?|mark|into (?:it|the video)|please|of the video)\b", " ", s)
    s = re.sub(r"^\s*(?:the|minute)\s+(?=\S)", lambda m: "minute " if "minute" in m.group(0) else "", s).strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if m:
        a, b, c = int(m.group(1)), int(m.group(2)), m.group(3)
        return a * 3600 + b * 60 + int(c) if c else a * 60 + b
    m = re.fullmatch(r"(\d{1,3})[.\s](\d{2})", s)                  # "4.30" / "4 30" (speech for 4:30)
    if m and int(m.group(2)) < 60:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = re.fullmatch(r"minute\s+(\S+(?:\s\S+)?)", s)
    if m and _num(m.group(1)) is not None:
        return int(_num(m.group(1)) * 60)
    total, found = 0.0, False
    for num, unit in re.findall(r"([\w.-]+(?:\s(?:one|two|three|four|five|six|seven|eight|nine))?)\s*"
                                r"(hours?|hrs?|minutes?|mins?|seconds?|secs?)\b", s):
        n = _num(num)
        if n is None:
            return None
        total += n * (3600 if unit.startswith("h") else 60 if unit.startswith("m") else 1)
        found = True
    if found:
        left = re.sub(r"[\w.-]+(?:\s(?:one|two|three|four|five|six|seven|eight|nine))?\s*(?:hours?|hrs?|minutes?|mins?|"
                      r"seconds?|secs?)\b|\band\b", "", s).strip()
        return int(total) if not left else None
    return None


def _video_seek_words(t: str):
    """Nov 12 ("make him able to restart videos on yt and go to certain time stamps"): (op, value, said_video)."""
    t = re.sub(r"^" + _VQ_PRE, "", t).strip().rstrip(".!?")
    said = bool(re.search(r"\b(?:video|vid|youtube)\b", t))
    # restart: "restart the video", "start it over", "from the beginning", "back to the start"
    if re.fullmatch(r"(?:restart|replay|rewatch) " + _VID + r"(?: from the (?:start|beginning))?|"
                    r"(?:start|play) (?:it|this|that|" + _VID + r") (?:over|again from the (?:start|beginning))|"
                    r"(?:play|watch|start) (?:it |this |that |" + _VID + r" )?from the (?:start|beginning|top)|"
                    r"(?:go|take it|skip|jump|rewind)(?: it)?(?: all the way)? back to the (?:start|beginning)(?: of " + _VID + r")?|"
                    r"(?:go|skip|jump) to the (?:start|beginning) of " + _VID + r"|start (?:it |this )?over", t):
        return "seek", 0, said
    if re.fullmatch(r"(?:go|skip|jump) to (?:the )?(?:halfway|middle)(?: point)?(?: of " + _VID + r")?|"
                    r"(?:go|skip|jump) halfway(?: through)?(?: " + _VID + r")?", t):
        return "seek", "frac:0.5", said
    m = re.fullmatch(r"(?:go|skip|jump|fast forward|rewind|take (?:it|me)|put (?:it|the video)|set (?:it|the video)|"
                     r"start (?:it|the video|this)?|play (?:it|the video|this)?)\s*(?:back |ahead |forward )?(?:to|at|from) "
                     r"(.+?)(?: (?:in|of) " + _VID + r")?", t)
    if m:
        secs = _timestamp(m.group(1))
        if secs is not None:
            return "seek", secs, said
    return None, None, said


def _video_quick(text: str):
    """Nov 8 (browser extension): 'speed this up', 'slow it down', 'normal speed', '1.5x speed', 'go back 30
    seconds', 'skip ahead a minute' — instant, on the video in their browser. Only when the extension is connected
    (otherwise it's left to the usual handling)."""
    global LAST
    t = (text or "").lower().strip()
    op = val = None
    if re.fullmatch(_VQ_PRE + r"(?:speed (?:it |this |that |the video )?up|play (?:it |this )?faster|faster)(?: please)?\W*", t):
        op, val = "speed", "up"
    elif re.fullmatch(_VQ_PRE + r"(?:slow (?:it |this |that |the video )?down|play (?:it |this )?slower|slower)(?: please)?\W*", t):
        op, val = "speed", "down"
    elif re.fullmatch(_VQ_PRE + r"(?:(?:back to |go back to |set it to |play at )?(?:normal|regular) speed|reset the speed)\W*", t):
        op, val = "speed", "normal"
    elif m := re.fullmatch(_VQ_PRE + r"(?:play (?:it |this )?at |set (?:the )?speed to |speed )?(\d(?:\.\d+)?)\s*(?:x|times)(?: speed)?\W*", t):
        op, val = "speed", m.group(1)
    else:
        m = re.fullmatch(_VQ_PRE + r"(?:(go|skip|jump|rewind|fast forward)\s+)?(back|backwards|ahead|forward|forwards)?\s*"
                         r"(\d+|a few|a couple(?: of)?|half a|a|one|two|three|four|five|ten|fifteen|twenty|thirty|forty five|"
                         r"forty|fifty|sixty|ninety)\s*(seconds?|secs?|minutes?|mins?)\W*", t)
        if m and (m.group(1) or m.group(2)):
            n = float(m.group(3)) if m.group(3).isdigit() else _NUMW.get(m.group(3), 0)
            n *= 60 if m.group(4).startswith("min") else 1
            back = m.group(2) in ("back", "backwards") or m.group(1) == "rewind"
            if n:
                op, val = "skip", -n if back else n
    sure = True                                          # (said "the video": always the browser's video)
    if not op:
        m = re.fullmatch(_VQ_PRE + r"(?:skip|go|jump|fast forward|take me|rewind)(?: ahead| back)? to (?:the (?:part|bit|moment|section) "
                         r"(?:about|with|where|when)|where (?:he|she|they|it|you) (?:talks? about|says?|mentions?|gets? to|shows?)|"
                         r"when (?:he|she|they|it) (?:talks? about|says?|mentions?|gets? to|shows?))\s+(.{2,80}?)\W*", t) or \
            re.fullmatch(_VQ_PRE + r"find (?:the (?:part|bit|moment) (?:about|where|when|with)|where (?:he|she|they) (?:talks? "
                         r"about|says?|mentions?))\s+(.{2,80}?)(?: in (?:the|this) video)?\W*", t)
        if m:
            try:
                import browser_bridge
                if not browser_bridge.connected():
                    return None
                r = browser_bridge.skip_to_part(m.group(1))
            except Exception as e:
                print(f"[Quick] video part: {e}")
                return None
            if r.startswith("There's no"):
                return None
            LAST = ("browser_video", {"action": "part", "value": m.group(1)})
            return (r, r)
        op, val, sure = _video_seek_words(t)
    if not op:
        return None
    try:
        import browser_bridge
        if not browser_bridge.connected():
            return None
        if not sure:
            # "start it over" / "go to 4:30" without saying video: only if a browser video is PLAYING right now
            # (otherwise it might be meant for Spotify, which stays exactly as it was)
            try:
                info = browser_bridge.ask("video", {"op": "info", "value": None}) or {}
            except Exception:
                return None
            if info.get("paused", True):
                return None
        if op == "seek" and isinstance(val, str) and val.startswith("frac:"):
            info = browser_bridge.ask("video", {"op": "info", "value": None}) or {}
            if not info.get("duration"):
                return None
            val = int(info["duration"] * float(val[5:]))
        r = browser_bridge.video(op, val)
        if op == "seek" and val == 0 and r.startswith("At "):
            r = "From the start."
    except Exception as e:
        print(f"[Quick] video: {e}")
        return None
    if r.startswith("There's no video"):
        return None                                      # no browser video: let the usual handling have it
    LAST = ("browser_video", {"action": op, "value": val})
    return (r, r)


_TM_PRE = r"(?:switch to |change to |go to |go into |put (?:yourself )?(?:in|into) |use |turn on |enter |activate |enable |start |set (?:it |yourself )?to |be in )?(?:the )?"


def _talk_mode_cmd(t: str):
    """'talkative mode' / 'regular mode' / 'minimal mode' / 'quiet mode' (+ 'quiet mode off', 'talk less', …) ->
    the mode, '?' for 'what mode are you in', else None."""
    t = re.sub(r"[.!?,]+$", "", (t or "").lower().strip())
    if re.fullmatch(r"(?:what|which) (?:talk(?:ing)? )?mode (?:are you (?:in|on)|is (?:it|on))|are you in (?:quiet|silent) mode", t):
        return "?"
    m = re.fullmatch(_TM_PRE + r"(talkative|chatty|chatter|regular|normal|default|minimal|minimum|quiet|silent)"
                     r"(?: talk(?:ing)?)? mode(?: on| please)?|(?:turn|switch) (?:the )?(talkative|chatty|minimal|quiet|silent) mode on", t)
    if m:
        w = next(g for g in m.groups() if g)
        return {"chatty": "talkative", "chatter": "talkative", "normal": "regular", "default": "regular",
                "minimum": "minimal", "silent": "quiet"}.get(w, w)
    if re.fullmatch(r"(?:turn |switch )?(?:the )?(?:quiet|minimal|talkative|silent) mode off|(?:turn|switch) off (?:the )?"
                    r"(?:quiet|minimal|talkative|silent) mode|(?:exit|leave|stop|end|disable) (?:the )?(?:quiet|minimal|"
                    r"talkative|silent) mode|you can talk again|talk to me again|start talking again|unmute yourself|"
                    r"talk normally|talk normal|back to normal talking", t):
        return "regular"
    if re.fullmatch(r"go quiet|go silent", t):            # (not "stop talking": that means stop right now)
        return "quiet"
    if re.fullmatch(r"talk less|(?:only|just) (?:talk|speak) (?:when|if) (?:you need to|needed|necessary|it'?s needed)|"
                    r"less talking|be less chatty", t):
        return "minimal"
    if re.fullmatch(r"talk more|be (?:more )?(?:talkative|chatty)|more commentary", t):
        return "talkative"
    return None


def _named_video(text: str):
    m = re.fullmatch(r"\W*(?:(?:jarvis|hey|yo|please|can you|could you)\W+)*(?:play|put on|pull up|show me|throw on)\s+"
                     r"(?:me\s+)?(?:(?:a|an|some|one|the)\s+)?(.+?)\s+(?:video|vid|youtube video|yt video)s?"
                     r"(?:\s+(?:on youtube|please|for me|rn|now))*\W*", text or "", re.I)
    if not m:
        return None
    what = re.sub(r"^of\s+", "", m.group(1).strip(), flags=re.I)          # ("play one of Mark Rober's videos")
    if re.search(r"\b(?:his|her|their|him|them|that guy'?s?|this guy'?s?|that channel'?s?|the same)\b", what, re.I):
        return None          # Nov 12: "play one of his more recent videos" searched "of his more recent" and put on a
                             # hymn. WHO "his" is needs the conversation, so the AI does it.
    if _GENERIC_VIDEO.match(what) or re.search(r"\brecommend|\bsuggest|\byou (?:like|pick|choose)", what, re.I) \
            or len(what) < 2:
        return None
    global LAST
    try:
        from actions.youtube_video import youtube_video
        r = youtube_video(parameters={"action": "play", "query": f"{what}"}, response=None, player=None) or ""
    except Exception as e:
        return None if "No module" in str(e) else (f"Couldn't play a {what} video: {e}", None)
    LAST = ("youtube_video", {"action": "play", "query": what})
    return (r or f"Playing a {what} video.", r or f"Playing a {what} video.")


_CFG_DIR = Path(__file__).resolve().parent.parent / "config"


def _owner_only_hidden(tool: str) -> bool:
    """Nov 23: the Claude app hand-off and the coding session are the owner's only (edition.py)."""
    try:
        import edition
        return edition.tool_hidden(tool)
    except Exception:
        return False


_CC = r"(?:my |the )?(?:control (?:center|centre)|quick actions?(?: menu| button)?)"   # (Nov 16: renamed Quick actions)


def _control_center_quick(text: str):
    """The Control Center circle (Nov 14): add / take out / list / show / hide / move / edit, by voice."""
    raw = re.sub(r"^\W*(?:jarvis\W+)?", "", (text or "").strip(), flags=re.I).rstrip(" .!?")
    if not re.search(r"control (?:center|centre)|quick actions?", raw, re.I):
        return None
    import control_center as cc
    m = re.fullmatch(r"(?:can you |please )?(?:add|put|pin|stick|place) (.+?) (?:to|in|into|on|onto) " + _CC +
                     r"(?: please)?", raw, re.I)
    if m:
        return (cc.add(m.group(1)), None)
    m = re.fullmatch(r"(?:can you |please )?(?:remove|take|delete|unpin|get rid of) (.+?) (?:out of|off of|off|from) "
                     + _CC + r"(?: please)?", raw, re.I) or \
        re.fullmatch(r"(?:take|get) (.+?) out of " + _CC, raw, re.I)
    if m:
        return (cc.remove(m.group(1)), None)
    if re.fullmatch(r"(?:what'?s|what is) (?:in|on) " + _CC + r"|(?:list|read|show me what'?s in) " + _CC +
                    r"(?: tasks)?", raw, re.I):
        r = cc.listing()
        return (r, r)
    if re.fullmatch(r"(?:clear|empty) (?:out )?" + _CC, raw, re.I):
        return (cc.set_slots([]), None)
    m = re.fullmatch(r"(?:move|put) " + _CC + r" (?:to|on|over to) the (left|right)(?: side)?(?: of (?:the|my) screen)?",
                     raw, re.I)
    if m:
        return (cc.set_side(m.group(1)), None)
    if re.fullmatch(r"(?:show|turn on|bring back|unhide|enable) " + _CC, raw, re.I):
        return (cc.set_on(True), None)
    if re.fullmatch(r"(?:hide|turn off|get rid of|disable|close) " + _CC, raw, re.I):
        return (cc.set_on(False), None)
    if re.fullmatch(r"(?:edit|open|change|set up|customi[sz]e) " + _CC + r"(?: tasks| settings)?", raw, re.I):
        return (cc.control_center("edit"), None)
    return None


_STOP_ASK = re.compile(r"\b(?:don'?t|do not|never|stop|quit|no more)\b(?:\s+(?:ever|even|you|jarvis|please)){0,2}\s+"
                       r"(?P<verb>ask(?:ing)?|tell(?:ing)?|remind(?:ing)?|offer(?:ing)?|suggest(?:ing)?|bug(?:ging)?|"
                       r"bother(?:ing)?|say(?:ing)?|mention(?:ing)?|do(?:ing)?)(?:\s+me)?\s+(?:about\s+)?"
                       r"(?:that|this|it)\b(?:\s+(?:again|anymore|any more|ever again|every day))?", re.I)


def _stop_asking_quick(text: str):
    """'Don't ask me that again' right after something he said on his own: switch THAT off, in code (Nov 14)."""
    import offers
    t = (text or "").strip()
    if len(t.split()) > 14:
        return None
    if re.search(r"\bwhat (?:have you|did i (?:tell|ask) you to) stop(?:ped)? (?:asking|telling|doing)|"
                 r"what(?:'s| is| have you) (?:switched|turned) off\b", t, re.I):
        r = offers.listing()
        return (r, r)
    m = re.search(r"\byou can (?:ask|tell|remind) me (?:about )?(.+?) again\b", t, re.I)
    if m:
        return (offers.stop_asking("allow", m.group(1)), None)
    try:                                               # Nov 24: "stop saying my name" is the name rule,
        import name_rule                               # never "stop that" (it switched his briefing off)
        r = name_rule.quick(t)
        if r:
            return r
    except Exception:
        pass
    m = _STOP_ASK.search(t)
    if not m:
        return None
    if re.search(r"\bmy (?:name|nickname)\b", t, re.I):   # (any other wording about his name: the AI handles it)
        return None
    within = 180 if m.group("verb").lower().startswith("do") else 900   # ("stop doing that": only right after)
    r = offers.last(within)
    if not r:
        return None                                    # (no recent offer: the AI works out what "that" is)
    return (offers.mute(r["key"], r["text"]), None)


def _about_me_quick(text: str):
    """Nov 14: "what did you just do?", "what can you do with Spotify?", "how much RAM are you using?",
    the hidden speaker check, research notebooks and the Discord catch-up."""
    global LAST
    t = re.sub(r"^\W*(?:(?:jarvis|hey|yo|ok|okay|so|wait)\W+)*", "", (text or "").strip(), flags=re.I)
    t = re.sub(r"(?:\W+(?:jarvis|sir|bro|please))*\W*$", "", t, flags=re.I).lower()
    if len(t.split()) > 14:
        return None
    import transparency
    if re.fullmatch(r"what (?:did|have) you (?:just )?(?:do|done)(?: (?:just now|there|then))?|what just happened|"
                    r"what did you (?:just )?(?:hear|think i said|understand)|what did you hear me say|"
                    r"what were you doing just now|show me what you (?:just )?did", t):
        LAST = ("jarvis_info", {"action": "last"})
        return (transparency.what_happened(), transparency.what_happened(short=True))
    m = re.fullmatch(r"what (?:can|could|else can) you do (?:with|on|in|for|about) (?:my |the )?(.{2,30}?)(?: for me)?", t)
    if m and m.group(1) not in ("this", "that", "it", "these", "those", "here", "me"):
        # (plain "what can you do?" stays with the AI, which answers it in its own words from the same list)
        LAST = ("jarvis_info", {"action": "help", "topic": m.group(1)})
        r = transparency.catalogue(m.group(1))
        lines = [ln[2:].rstrip(".") for ln in r.split("\n")[1:4]]
        said = (f"With {m.group(1)} I can: " + "; ".join(lines) + ". The full list is on screen.") if lines else r
        return (r, said)
    if re.fullmatch(r"how much (?:cpu|ram|memory|processor|power|of my (?:pc|computer|cpu|ram))(?: (?:and|or) (?:cpu|ram|memory))? "
                    r"(?:are|do) you (?:using|use|taking(?: up)?|eating)(?: right now| now)?|how much are you using|"
                    r"how heavy are you|are you (?:using|eating) (?:a lot of|too much) (?:cpu|ram|memory)|"
                    r"(?:what'?s|what is) your (?:cpu|ram|memory) usage", t):
        LAST = ("jarvis_info", {"action": "resources"})
        r = transparency.resources()
        return (r, r)
    m = re.fullmatch(r"(?:turn|switch) (on|off) (?:the )?speaker (?:check|lock)|speaker (?:check|lock) (on|off|status)|"
                     r"is (?:the )?speaker (?:check|lock) on", t)
    if m:
        import speaker_check
        a = m.group(1) or m.group(2) or "status"
        LAST = ("speaker_check", {"action": a})
        r = speaker_check.speaker_check(a)
        return (r, r)
    m = re.fullmatch(r"(?:turn|switch) (on|off) (?:the )?easy interrupt(?:ion|ing)?|easy interrupt(?:ion)? (on|off)|"
                     r"is (?:the )?easy interrupt(?:ion)? on", t)
    if m:
        import easy_interrupt
        a = m.group(1) or m.group(2) or "status"
        LAST = ("easy_interrupt", {"action": a})
        r = easy_interrupt.easy_interrupt(a)
        return (r, r)
    # Dec 1: incognito (other wordings go through the AI tool `incognito_mode`)
    m = re.fullmatch(r"(?:go |going )?incognito(?: mode)?(?: (on|off))?|(?:turn|switch) (on|off) incognito(?: mode)?|"
                     r"(?:turn|switch) incognito(?: mode)? (on|off)|(?:stop|exit|leave|end) incognito(?: mode)?|"
                     r"is incognito(?: mode)? on", t)
    if m:
        import incognito
        a = m.group(1) or m.group(2) or m.group(3) or \
            ("off" if t.split()[0] in ("stop", "exit", "leave", "end") else "status" if t.startswith("is ") else "on")
        LAST = ("incognito_mode", {"action": a})
        r = incognito.incognito_mode(a)
        return (r, r)
    # Nov 16: the AI budget + how smart he is
    m = re.fullmatch(r"(?:set|make|change) (?:my |the |your )?(?:ai |api )?budget (?:to )?\$?(\d+(?:\.\d+)?)(?: dollars?| bucks?)?"
                     r"(?: (?:a|per|every) (week|month))?", t)
    if m:
        import budget
        LAST = ("ai_budget", {"action": "set", "amount": float(m.group(1)), "per": m.group(2) or ""})
        r = budget.set_budget(float(m.group(1)), m.group(2), True)
        return (r, r)
    if re.fullmatch(r"(?:turn (?:off|on) (?:the |my )?(?:ai )?budget|(?:ai )?budget (?:off|on))", t):
        import budget
        on = " on" in f" {t}" and " off" not in f" {t}"
        LAST = ("ai_budget", {"action": "on" if on else "off"})
        r = budget.set_budget(on=on)
        return (r, r)
    if re.fullmatch(r"how much (?:have i|have you|did i|did you) spen[dt](?: on (?:ai|the api|claude))?(?: (?:today|this (?:week|month)|so far))*|"
                    r"(?:what'?s|how'?s) (?:my |the )?(?:ai )?budget(?: looking| doing)?", t):
        import budget
        LAST = ("ai_budget", {"action": "status"})
        r = budget.spend_summary()
        return (r, budget.pace_line())
    m = re.fullmatch(r"(?:set|make|change|turn) (?:your )?(?:smartness|intelligence|brain)(?: level)? (?:to )?(dumb|smart|genius|max)", t)   # (max -> "taken out")
    if m:
        import budget
        tier = m.group(1)
        LAST = ("ai_budget", {"action": "smartness", "smartness": tier})
        r = budget.set_smartness(tier)
        return (r, r)
    m = re.fullmatch(r"i(?:'ve| have)? already spent \$?(\d+(?:\.\d+)?)(?: dollars?| bucks?)?(?: (?:this|on the) (?:week|month)| on (?:ai|the api|claude))*", t)
    if m:
        import budget
        LAST = ("ai_budget", {"action": "already", "amount": float(m.group(1))})
        r = budget.already_spent(float(m.group(1)))
        return (r, r)
    # Nov 16: his own performance mode / sleep (bare "performance mode" stays the Windows power plan, below)
    if re.fullmatch(r"(?:go to sleep|go to bed|take a nap|(?:go (?:in)?to|enter|turn on|switch to|use) (?:your )?sleep mode|"
                    r"sleep mode(?: on)?)(?: for now| now| please)*", t):
        import power
        LAST = ("jarvis_power", {"action": "sleep"})
        r = power.sleep_soon("you asked")
        return (r, "Going to sleep. I'll stay asleep until you turn sleep mode off on the PC.")
    if re.fullmatch(r"(?:turn on|switch to|go (?:in)?to|enter|use|start) (?:your|jarvis'?s?) performance mode|"
                    r"(?:your|jarvis'?s?) performance mode(?: on)?|performance mode for (?:yourself|you)|"
                    r"stay out of (?:my|the) (?:way|game)(?: for now)?", t):
        import power
        LAST = ("jarvis_power", {"action": "performance"})
        r = power.set_mode("performance", why="you asked")
        return (r, r)
    if re.fullmatch(r"(?:turn off|exit|leave|stop|end|get out of|come out of) (?:your |jarvis'?s? )?performance mode|"
                    r"(?:your |jarvis'?s? )?performance mode off|(?:go )?back to normal", t):   # ("normal mode" = talk mode)
        import power
        if power.performance():                          # (otherwise: not his; the Windows plan / the AI decide)
            LAST = ("jarvis_power", {"action": "normal"})
            r = power.set_mode("normal", why="you asked")
            return (r, r)
    m = re.fullmatch(r"(?:add|put) (this(?: game| app| program)?|[\w' .-]{2,30}?) (?:to|in|on) (?:your |the )?"
                     r"(?:auto(?:matic)? )?performance(?: mode)?(?: list)?|use (?:your )?performance mode (?:for|with|in|on) "
                     r"(this(?: game| app)?|[\w' .-]{2,30}?)", t)
    if m:
        import power
        app = (m.group(1) or m.group(2) or "").strip()
        LAST = ("jarvis_power", {"action": "add_app", "app": app})
        r = power.power_mode("add_app", app=app)
        return (r, r)
    m = re.fullmatch(r"(?:remove|take) (this(?: game| app| program)?|[\w' .-]{2,30}?) (?:off|out of|from) (?:your |the )?"
                     r"(?:auto(?:matic)? )?performance(?: mode)?(?: list)?", t)
    if m:
        import power
        app = m.group(1).strip()
        if app.startswith("this"):
            app = power.foreground_program() or app
        LAST = ("jarvis_power", {"action": "remove_app", "app": app})
        r = power.remove_app(app)
        return (r, r)
    m = re.fullmatch(r"(?:turn|switch) (on|off) auto(?:matic)? performance(?: mode)?|auto(?:matic)? performance(?: mode)? (on|off)", t)
    if m:
        import power
        on = (m.group(1) or m.group(2)) == "on"
        LAST = ("jarvis_power", {"action": "auto_on" if on else "auto_off"})
        r = power.set_auto(on)
        return (r, r)
    if re.fullmatch(r"(?:are you|is jarvis) in performance mode|are you asleep", t):
        import power
        LAST = ("jarvis_power", {"action": "status"})
        r = power.status()
        return (r, r)
    m = re.fullmatch(r"(?:turn|switch) (on|off) (?:the )?background (?:thinking|brain)|background (?:thinking|brain) "
                     r"(on|off)|(?:start|stop) thinking in the background", t)
    if m:
        import background_brain
        a = m.group(1) or m.group(2) or ("on" if t.startswith("start") else "off")
        LAST = ("background_brain", {"action": a})
        r = background_brain.background_brain(a)
        return (r, r)
    if re.fullmatch(r"(?:how much (?:has|did) (?:the )?background (?:thinking|brain) cost(?: (?:me|today|so far))*|"
                    r"what (?:has|did) (?:your |the )?background (?:thinking|brain) (?:been )?(?:do(?:ing)?|did)(?: today)?|"
                    r"is (?:the )?background (?:thinking|brain) on)", t):
        import background_brain
        LAST = ("background_brain", {"action": "status"})
        r = background_brain.status()
        return (r, r.split("\n")[1] if "\n" in r else r)
    m = re.fullmatch(r"(?:turn|switch) (on|off) (?:the )?ask(?:ing)? first(?: (?:switch|setting))?", t)
    if m:
        import background_brain
        a = "ask_off" if m.group(1) == "off" else "ask_on"
        LAST = ("background_brain", {"action": a})
        r = background_brain.background_brain(a)
        return (r, r)
    import research
    if re.fullmatch(r"what am i researching|(?:list|show) my research(?: notebooks)?|what research (?:do i have|notebooks do i have)", t):
        LAST = ("research", {"action": "list"})
        r = research.listing()
        return (r, r)
    m = re.fullmatch(r"(?:start |can you |could you )?research(?:ing)? (?!says|shows|is|was)(.{3,60}?)(?: for me)?", t)
    if m and m.group(1) not in ("it", "that", "this", "them") and \
            not re.search(r"\b(?:due|is|are|was|were|says|said|shows|showed)\b|^papers?\b", m.group(1)):
        LAST = ("research", {"action": "start", "topic": m.group(1)})
        r = research.start(m.group(1))
        return (r, r)
    m = re.fullmatch(r"(?:dig|look) deeper (?:on|into) (?:my |the )?(.{2,50}?)(?: research)?", t)
    if m and m.group(1) not in ("it", "that", "this"):
        LAST = ("research", {"action": "deeper", "topic": m.group(1)})
        r = research.research("deeper", m.group(1))
        return (r, r)
    if re.fullmatch(r"what did i miss on discord|(?:catch me up|fill me in) on discord|what(?:'s| has) happened on discord"
                    r"(?: while i was (?:gone|away|out))?|discord catch ?up", t):
        from actions import discord_pc
        LAST = ("discord_read", {"action": "catchup"})
        raw = discord_pc.catch_up()
        if not raw.startswith("DISCORD SINCE"):
            return (raw, raw)
        try:
            import claude_client as cc
            said = cc.complete(raw, system=("Sum this up out loud for them in 2-4 short sentences: DMs and @mentions "
                                             "first (who and the gist), then busy channels in one line. Only what's "
                                             "in it. Plain speech, no lists, no slang."), max_tokens=300).strip()
        except Exception:
            said = ""
        shown = "\n".join(ln for ln in raw.split("\n") if not ln.startswith("(Only the notifications"))
        return (shown, said or raw.split("\n")[1][2:])
    return None


_NUMW = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "fifteen": 15,
         "twenty": 20, "thirty": 30, "half an": 0.5, "a couple of": 2, "a few": 3}


def _amount(n: str, unit: str) -> float:
    n = (n or "1").lower().strip()
    v = float(n) if re.fullmatch(r"\d+(?:\.\d+)?", n) else _NUMW.get(n, 1)
    return v * (60 if unit.lower().startswith("h") else 1)


def _tracking_quick(text: str):
    """Activity-tracking controls (Nov 14)."""
    t = re.sub(r"^\W*(?:jarvis\W+)?", "", (text or "").strip(), flags=re.I).rstrip(" .!?").lower()
    if "track" not in t and not t.startswith("forget"):
        return None
    import activity
    m = re.fullmatch(r"(?:stop|pause|turn off) (?:the )?tracking(?: me)?(?: for (half an|an|a|a couple of|a few|\d+(?:\.\d+)?|"
                     r"one|two|three|four|five|ten|fifteen|twenty|thirty) (hours?|minutes?|mins?))?", t)
    if m:
        return (activity.pause(_amount(m.group(1), m.group(2)) if m.group(1) else 60), None)
    if re.fullmatch(r"(?:resume|start|turn on) (?:the )?tracking(?: me)?(?: again)?|you can track me again", t):
        return (activity.resume(), None)
    m = re.fullmatch(r"(?:don'?t|never|stop) track(?:ing)? (?:my |the )?(?!me\b)(.{2,30}?)(?: app)?(?: (?:any ?more|again))?", t)
    if m:
        return (activity.never_track(m.group(1), True), None)
    m = re.fullmatch(r"(?:you can |start )?track (?:my |the )?(?!me\b)(.{2,30}?) again", t)
    if m:
        return (activity.never_track(m.group(1), False), None)
    m = re.fullmatch(r"forget (?:what i did in |everything from |what i was doing in )?the last (half an|an|a|a couple of|a few|"
                     r"\d+|one|two|three|four|five|ten|fifteen|twenty|thirty) (hours?|minutes?|mins?)", t)
    if m:
        return (activity.forget_recent(_amount(m.group(1), m.group(2))), None)
    if re.fullmatch(r"(?:are you|what are you) tracking(?: me)?|is tracking (?:on|paused)", t):
        r = activity.status()
        return (r, r)
    return None


def _game_in_front() -> bool:
    """A game (or anything full screen, like a film) is the window in front: its buttons aren't reachable the
    normal way (app_control), only by looking at the screen."""
    try:
        import ctypes
        import power
        exe = (power.foreground_program() or "").lower()
        if not exe or exe in power._NOT_GAMES:
            return False
        if exe in {a.lower() for a in power.apps()}:
            return True
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        from actions import direct_control as _dc
        mons = _dc.monitors()
        i = _dc._screen_of(hwnd, mons)
        rc = _dc._RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(rc))
        return i is not None and (rc.left, rc.top, rc.right, rc.bottom) == mons[i]["rect"]
    except Exception:
        return False


def _shortcuts_quick(text: str):
    global LAST
    import instant_learn
    t = instant_learn.norm(text)
    _sc = r"(?:shortcuts?|instant (?:phrases?|commands?))"
    if re.fullmatch(rf"(?:what|which) {_sc} (?:have you learned|have you learnt|do you (?:have|know))|"
                    rf"(?:list|show|tell me) (?:your |my |the )?(?:learned |learnt )?{_sc}", t):
        LAST = ("instant_shortcuts", {"action": "list"})
        r = instant_learn.listing()
        return (r, r)
    if re.fullmatch(rf"(?:forget|clear|delete|reset) (?:all )?(?:of )?(?:your |the )?(?:learned |learnt )?{_sc}", t) and \
            re.search(r"\ball\b|\bclear\b|\breset\b|shortcuts|phrases|commands", t):
        LAST = ("instant_shortcuts", {"action": "clear"})
        r = instant_learn.clear()
        return (r, r)
    if re.fullmatch(r"(?:forget|drop|undo|remove) (?:that|the last) (?:shortcut|instant (?:phrase|command))|"
                    r"(?:don'?t|do not) do that (?:one )?instantly(?: (?:again|anymore))?|"
                    r"stop doing that (?:one )?instantly", t):
        LAST = ("instant_shortcuts", {"action": "forget"})
        r = "Okay, I'll ask my brain about that one again." if instant_learn.drop() else "I haven't used a learned shortcut yet."
        return (r, r)
    return None


_CW = r"(?:co[- ]?work(?:ing)?|cowork(?:ing)?)"


def _cowork_quick(text: str):
    """Co-work mode by voice (and its "hold on" / "I'm back" while it's on)."""
    global LAST
    import cowork
    t = re.sub(r"\s+", " ", re.sub(r"[^\w\s'-]", " ", (text or "").lower())).strip()
    t = re.sub(r"^(?:(?:hey|yo|ok|okay|jarvis|please)\s+)+", "", t)
    t = re.sub(r"(?:\s+(?:please|now|for me|jarvis))+$", "", t)
    if re.fullmatch(rf"(?:(?:start|turn on|enable|go into|go in|enter|switch to|begin|use|put on|do)\s+)?(?:the |your |a )?{_CW}"
                    rf"(?: mode)?(?: on)?|let'?s {_CW}|let'?s work (?:on this )?together|work with me|"
                    rf"(?:can you |could you )?(?:help|work) with me (?:for a (?:while|bit)|while i work)", t):
        LAST = ("cowork", {"action": "on"})
        r = cowork.start()
        return (r, r)
    if re.fullmatch(rf"(?:stop|end|turn off|exit|quit|leave|disable|close|cancel)\s+(?:the |your )?{_CW}(?: mode)?|"
                    rf"{_CW}(?: mode)? off", t) or (cowork.active() and re.fullmatch(
                        r"(?:ok(?:ay)?\s+)?(?:we'?re|i'?m|were|im) done(?: (?:working|for now|for today|here))?|"
                        r"(?:that'?s|thats) all for (?:now|today)|(?:you can )?stop listening", t)):
        if not cowork.active():
            return None if not re.search(_CW, t) else ("Co-work mode wasn't on.", "Co-work mode wasn't on.")
        LAST = ("cowork", {"action": "off"})
        r = cowork.stop()
        return (r, r)
    if re.fullmatch(rf"(?:are you in|is|are we in) (?:the )?{_CW}(?: mode)?(?: on)?", t):
        r = cowork.status()
        return (r, r)
    if cowork.active() and cowork.PAUSE.fullmatch(t):
        LAST = ("cowork", {"action": "pause"})
        r = cowork.pause()
        return (r, r)
    if cowork.paused() and cowork.RESUME.fullmatch(t):          # (only while on hold: "go ahead" is also an answer)
        LAST = ("cowork", {"action": "resume"})
        r = cowork.resume()
        return (r, r)
    return None


_TELL_CLAUDE = re.compile(r"\W*(?:(?:jarvis|please|hey)\W+)*(?:can you\s+|could you\s+)?(?:tell|send|paste|type|give)\s+"
                          r"(?:this\s+|that\s+)?(?:(?:in)?to\s+|in\s+)?claude(?:'?s?\s+(?:text bar|chat|message box|box))?"
                          r"(?:\s+(?:this|that))?\s*[:,\-]?\s*(?P<msg>[\"“'].+|.+)", re.I | re.S)


def try_quick(text: str):
    r = _try_quick(text)
    if r is not None and LAST:
        try:                                           # Dec 4 (b340): the list of his last 20 actions
            import did_log
            log = r[0] if isinstance(r, (tuple, list)) and r else r
            did_log.add(text, LAST[0], LAST[1] if len(LAST) > 1 else {}, log,
                        bool(re.match(r"\W*(?:not |couldn'?t|can'?t|failed)", str(log or ""), re.I)))
        except Exception as e:
            print(f"[Did] {e}")
    return r


# ── Dec 6 (b350, owner: "a lot of the time I say open this and then do this and he thinks the entire sentence after
#    is the app… not just a list of things excluded but just be able to tell with all tasks"). His log: "open dressing
#    room and press on Roblox" launched a Roblox game called "dressing room and press". Every instant handler reads
#    the whole sentence, so one that asks for more than one thing is never handed to them as one name: main.py splits
#    it into its steps (clear ones run at once, in order) and the AI, which understands the meaning, does the rest. ──
_STEP_JOIN = re.compile(r"\s*(?:,\s*(?:and\s+|then\s+|so\s+)?|\s+and then\s+|\s+then\s+|\s+and also\s+|\s+and\s+|"
                        r"\s+also\s+|\s+after that\s+|\s+afterwards?\s+|\s+once (?:it'?s|that'?s|you'?ve|you are|you'?re)"
                        r"(?: \w+)?\s+|\s+so (?:that )?(?:i|you|we) can\s+|\s+and make sure\s+|;\s*|[.!?]+\s+)", re.I)
_STEP_START = re.compile(r"^\W*(?:(?:please|jarvis|now|just|and|then|also|can you|could you|go ahead and|try to|"
                         r"make sure (?:to|you)|i want you to)\s+)*"
                         r"(?:open|close|save|quit|exit|kill|launch|start|play|pause|resume|skip|queue|shuffle|turn|set|"
                         r"mute|unmute|send|text|message|dm|type|write|click|press|tap|hit|select|choose|pick|copy|paste|"
                         r"move|drag|minimi[sz]e|maximi[sz]e|snap|lock|restart|reboot|shut|put|switch|connect|disconnect|"
                         r"join|leave|take|screenshot|delete|rename|download|install|add|remove|create|make|reply|record|"
                         r"stop|end|run|go|search|look|find|pull up|bring up|show|tell|remind|schedule|check|read|sign|"
                         r"log|enter|scroll|watch|listen|answer|call|change|fix|clear|load|equip|buy|use|do)\b"
                         r"(?:\W+\w+)", re.I)


def steps(text: str) -> list[str]:
    """The parts of what was said ("open Discord", "message Bob"), split where a new part starts."""
    return [p.strip(" .!?,") for p in _STEP_JOIN.split((text or "").strip()) if p and p.strip(" .!?,")]


def more_than_one_step(text: str) -> bool:
    """True when this asks for more than one thing: two or more parts start with something to DO ("open X … and press
    play", "… then message Bob", "…. Close it."). "Open Steam and Discord", "play Rock and Roll", "Jarvis, restart
    yourself", "Thanks. Open Steam." are one step."""
    return sum(1 for p in steps(text) if _STEP_START.match(p)) >= 2


def _tabs_quick(text: str):
    """b369 (owner: "he should be able to see tabs and do stuf to certain tabs"), through the Jarvis browser
    extension: "what tabs do I have open", "switch to the YouTube tab", "close the TikTok tab". (Plain "close
    TikTok" goes through close_app, which falls back to a tab when no app has that name.)"""
    global LAST
    t = re.sub(r"\s+", " ", re.sub(r"^\W*(?:(?:hey |ok |okay )?(?:jarvis|jervis)\W*)?(?:can you |could you |please )?",
                                   "", (text or "").lower())).strip(" .!?")
    t = re.sub(r"\s+(?:please|for me|now|real quick)$", "", t)
    if re.fullmatch(r"(?:what|which) tabs? (?:do i have |have i got |are |is |i have )?(?:open|up)(?: right now| now)?"
                    r"|(?:list|show|tell)(?: me)? (?:all )?(?:of )?(?:my |the )?(?:open )?tabs(?: i have open| open)?"
                    r"|(?:read|say) (?:me )?my tabs", t):
        import browser_bridge
        LAST = ("browser_tab", {"action": "tabs"})
        return (browser_bridge.list_tabs(), None)
    m = re.fullmatch(r"(?:switch|go|jump|flip|change|take me)(?: back| over)? to (?:the |my )?(.+?) tab", t)
    if m:
        import browser_bridge
        r = browser_bridge.switch_matching(m.group(1))
        if r:
            LAST = ("browser_tab", {"action": "switch", "match": m.group(1)})
            return (r, None)
        return None                                    # (no extension / no such tab: the AI works it out)
    m = re.fullmatch(r"(?:close|quit|exit|kill|shut)(?: down)? (?:the |my |that |this )?(.+?) tabs?", t)
    if m and m.group(1) not in ("old", "other", "all", "all the", "all my", "all of the", "every", "unused"):
        import browser_bridge
        r = browser_bridge.close_matching(m.group(1))
        if r:
            LAST = ("browser_tab", {"action": "close", "match": m.group(1)})
            return (r, None)
        return None
    return None


def _try_quick(text: str):
    global LAST
    LAST = None
    c = _crisis(text)
    if c:
        LAST = ("care", {})
        return c
    _tq = _tabs_quick(text)                            # b369: browser tabs, before "go to …" can take a tab name
    if _tq:
        return _tq
    import screen_control as _sc                       # Nov 20: screen control (blue outline): "stop" lets go at once
    if _sc.active() and _sc.STOP_RE.fullmatch(text or ""):
        LAST = ("use_screen", {"action": "stop"})
        _sc.stop("you said stop")
        return ("Stopped.", "Stopped. I've let go of your screen.")
    _job = _sc.resume_job(text)                        # b342: "I didn't say that, continue" right after a stop
    if _job:
        LAST = ("use_screen", {"action": "start", "task": _job})
        r = _sc.start(_job)
        return ("Back on it." if r.startswith("On it") else r, r)
    _m = _sc.START_RE.fullmatch(text or "")
    if _m and PRESS_OK[0]() and not _sc.vague(_sc.split_job(_m.group("task"))[0]):   # ("… do it" = the AI, which
                                                       #  knows what "it" was: b324)
        LAST = ("use_screen", {"action": "start", "task": _m.group("task")})
        r = _sc.start(_m.group("task").strip(" .!?"))
        return (r, r)
    _m = _TELL_CLAUDE.fullmatch(text or "")            # b324: "Tell Claude this "…"" went on the feature list instead
    if _m:
        msg = _m.group("msg").strip().strip("\"“”'‘’ ").strip()
        if len(msg) >= 8:
            import claude_handoff
            LAST = ("ask_claude", {"action": "send", "task": msg})
            r = claude_handoff.send(msg)
            print(f"[Quick] tell Claude: {r}")
            return (r, "Sent to Claude, sir." if r.startswith("sent") else r)
    if more_than_one_step(text) and not _SELF_OFF.fullmatch(_plain(text)):   # (b350: see steps() above: each part
        print(f"[Quick] {len(steps(text))} steps, not one name: {steps(text)}")   #  on its own, never the whole
        return None                                    #  sentence as one name. "Quit yourself. Like, close yourself…"
    #                                                     is one ask said 4 ways: that whole-sentence command stays)
    import no_ai                                       # Nov 18: No AI mode on / off (instant: off never needs the AI)
    if no_ai.OFF_RE.fullmatch(text or ""):
        LAST = ("no_ai_mode", {"action": "off"})
        r = no_ai.set_on(False)
        return (r, r)
    import attitude as _att                            # Nov 20: attitude modes ("tsundere mode on" / "attitude off")
    if _att.VOICE_OFF_RE.fullmatch(text or ""):
        LAST = ("attitude_mode", {"action": "voice_off"})
        r = _att.set_voice(False)
        return (r, r)
    if _att.VOICE_ON_RE.fullmatch(text or ""):
        LAST = ("attitude_mode", {"action": "voice_on"})
        r = _att.set_voice(True)
        return (r, r)
    if _att.ASMR_OFF_RE.fullmatch(text or ""):          # Nov 22: Mommy's ASMR (only her)
        LAST = ("asmr", {"action": "off"})
        r = _att.set_asmr(False)
        return (r, r)
    if _att.ASMR_ON_RE.fullmatch(text or ""):
        LAST = ("asmr", {"action": "on"})
        r = _att.set_asmr(True)
        return (r, r)
    if _att.OFF_RE.fullmatch(text or ""):
        LAST = ("attitude_mode", {"action": "off"})
        r = _att.set_mode("")
        return (r, r)
    _am = _att.on_phrase(text or "")
    if _am and not _att.current():                     # Nov 21: switched ON only in Settings; he denies being one
        name = _att.MODES.get(_am, {}).get("name", _am).lower()
        r = f"I'm a butler, sir, not a {name}. That one's in Settings, under Experimental."
        return (r, r)
    import terms as _terms                             # Nov 20: "show me the terms" opens the terms of use
    if _terms.ASK_RE.fullmatch(text or ""):
        LAST = ("terms_of_use", {"action": "show"})
        r = _terms.terms_of_use("show")
        return ("Here are the terms." if r.startswith("Here are") else r, r)
    import bug_report as _bug                          # Nov 21: "report a bug" opens the Report a bug window
    if _bug.TEST_RE.fullmatch(text or "") and not _bug.FRIEND_BUILD:    # ("send a test bug report": checks it all works)
        LAST = ("report_bug", {"action": "test"})
        r = _bug.self_test()                           # (a few seconds; the answer IS the reply, so it's never held back)
        return (r, r)
    import update_channel as _upd                      # Nov 21: "test cloud updates" (owner): the update path, end to end
    if _upd.TEST_RE.fullmatch(text or "") and not _bug.FRIEND_BUILD:
        LAST = ("online_update", {"action": "test"})
        r = _upd.self_test()
        return (r, r)
    if _bug.ASK_RE.fullmatch(text or ""):
        LAST = ("report_bug", {})
        r = _bug.report_bug()
        return ("Here's the bug report window." if r.startswith("Opened") else r, r)
    import whats_new as _wn                            # Nov 20: "what's new" opens the What's New card
    if _wn.ASK_RE.fullmatch(text or ""):
        LAST = ("whats_new", {"action": "show"})
        r = _wn.whats_new("show")
        return ("Here's what's new." if r.startswith("Showing") else r, r)
    import ai_providers as _ap                         # Nov 18: "which AI keys are you using" (instant)
    if _ap.STATUS_RE.fullmatch(text or ""):
        LAST = ("ai_keys", {"action": "status"})
        r = _ap.status()
        return (r, r)
    if no_ai.ON_RE.fullmatch(text or ""):
        LAST = ("no_ai_mode", {"action": "on"})
        r = no_ai.set_on(True)
        return (r, r)
    v = _cowork_quick(text)                            # Nov 16: co-work mode on / off / "hold on" / "I'm back"
    if v:
        return v
    try:                                               # Dec 4 (b337): live camera mode on / off / hold / back
        import live_camera
        v = live_camera.quick(text)
    except Exception as e:
        print(f"[Camera] quick: {e}")
        v = None
    if v:
        LAST = ("live_camera", {"action": "status"})
        return v
    v = _shortcuts_quick(text)                         # Nov 16: his learned instant phrases (list / forget)
    if v:
        return v
    if re.fullmatch(r"\W*(?:jarvis\W+)?(?:what|which|any) (?:tasks?|jobs?) (?:are|is|do you have)? ?(?:waiting|left|"
                    r"pending|queued|set up)?\W*|\W*(?:jarvis\W+)?(?:list|show) (?:my |the )?(?:waiting )?tasks\W*", text or "", re.I):
        import tasks
        r = tasks.listing()
        return (r, r)
    m = re.fullmatch(r"\W*(?:jarvis\W+)?cancel (all (?:the |my )?tasks|(?:the |my )?(.{2,40}?) task)\W*", text or "", re.I)
    if m:
        import tasks
        return (tasks.cancel(m.group(1)), None)
    v = _tracking_quick(text)                          # "stop tracking me for an hour" / "forget the last 10 minutes"
    if v:
        return v
    v = _stop_asking_quick(text)                       # "don't ask me that again" (before yes/no answers)
    if v:
        LAST = ("stop_asking", {"action": "stop", "what": "that"})
        return v
    v = _about_me_quick(text)                          # "what did you just do?" / "how much RAM are you using?"
    if v:
        return v
    if re.fullmatch(r"\W*(?:(?:jarvis|hey|yo|please|can you|could you)\W+)*(?:check|test|diagnose|fix|debug)\s+(?:the\s+|my\s+)?"
                    r"(?:youtube music|yt music|you tube music)(?:\s+(?:please|now|for me))*\W*|\W*why (?:isn'?t|is not|doesn'?t) "
                    r"(?:youtube music|yt music) (?:working|work)\W*", text or "", re.I):
        import ytmusic
        LAST = ("youtube_music", {"action": "check"})
        r = ytmusic.check()
        return (r, r)
    v = _control_center_quick(text)                    # "add night mode to my control center" (before "open X")
    if v:
        return v
    v = _named_video(text)
    if v:
        return v
    v = _video_quick(text)                             # 'speed this up' / 'go back 30 seconds' (browser extension)
    if v:
        return v
    v = _epic_quick(text)                              # 'open Fortnite': Epic's own link, instantly
    if v:
        return v
    b = _buggin(text)
    if b:
        LAST = ("buggin", {})
        return b
    # Only when that's the WHOLE request ("open youtube.com"), not "open youtube.com and play X".
    # The verb is optional and may be misheard ("up in chess.com", "opening chess.com", or just "chess.com"):
    # a website on its own is an obvious request. (Oct 29: "up in chess.com" went to the AI and took ~6 s.)
    # b342: "open the daily Krillion" tried an app called "daily krillion" and failed: it's a website
    kr = re.fullmatch(r"\W*(?:(?:hey |ok |okay )?(?:jarvis|jervis)\W*)?(?:can you |could you |please )?"
                      r"(?:open|opening|open up|go to|go on|pull up|bring up|launch|load|start|get me on|hop on)\s+"
                      r"(?:up\s+)?(?:the |a |my )?(daily |today'?s |unlimited |)(?:krill?ion|krill ?ian|krillian|crillion)"
                      r"(?: (daily|unlimited|game|dive|website|site))?(?:\s+(?:please|for me|now|real quick))?[\s.!?]*",
                      text, re.IGNORECASE)
    if kr:
        which = ((kr.group(1) or "") + " " + (kr.group(2) or "")).lower()
        target = "https://playdaily.org/krillion" if "unlimited" in which else "https://krillion.io"
        LAST = ("open_target", {"target": target})
        return (dc.open_target(target=target), None)
    # b345/b346: a settings page, Windows tool / panel / app, Steam / browser / site page or named folder: at once
    sysm = re.fullmatch(r"\W*(?:(?:hey |ok |okay )?(?:jarvis|jervis)\W*)?(?:can you |could you |please )?"
                        r"(?:open|opening|open up|pull up|bring up|go to|show me|take me to|launch|load)\s+(?:up\s+)?"
                        r"(.+?)(?:\s+(?:please|for me|now|real quick))?[\s.!?]*", text, re.IGNORECASE)
    if sysm:
        _nm = sysm.group(1).strip()
        _sp = dc.system_page(_nm)
        _k = re.sub(r"^(?:my|the)\s+", "", _nm.lower())
        if _sp and not ("setting" not in _k and _k in (dc._start_apps or {})):
            LAST = ("open_target", {"target": _nm})
            try:
                dc._open_system(_sp[0])
                return (f"Opened {_sp[1]}.", None)
            except Exception as e:
                print(f"[Quick] {_sp[0]}: {e}")
    site = re.fullmatch(r"\W*(?:(?:hey |ok |okay )?(?:jarvis|jervis)\W*)?(?:can you |could you |please )?"
                        r"(?:(?:open|opened|opening|open up|up in|upon|up on|go to|go on|pull up|bring up|launch|load|"
                        r"visit|take me to|get me on|hop on)\s+)?(?:up\s+)?"
                        r"((?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|io|tv|gg|co|app|dev|me|ai|edu|gov|us|uk)\b\S*?)"
                        r"(?:\s+(?:please|for me|now|real quick))?[\s.!?]*", text, re.IGNORECASE)
    if site:
        target = _known_site(site.group(1).rstrip(".,!?"))
        LAST = ("open_target", {"target": target})
        return (dc.open_target(target=target), None)
    b = _browser_choice(_plain(text))                 # "use Brave" / "don't use Chrome" / "not that browser"
    if b:
        import browsers
        LAST = ("set_browser", b)
        return (browsers.set_browser(**b), None)
    if _SELF_OFF.fullmatch(_plain(text)):          # "close yourself" / "shut down Jarvis": no question, no app search
        LAST = ("shutdown_jarvis", {})
        return ("Shutting down.", "Goodbye, sir.")
    t = _clean(text)
    if not t:
        return None
    global PENDING, PENDING_YES
    if PENDING_YES:                              # a yes / no question he just asked ("Delete Clip …?")
        fn, at = PENDING_YES
        if time.time() - at < 90 and _YES.fullmatch(t):
            PENDING_YES = None
            r = fn()
            return (r, r)
        PENDING_YES = None
        if re.fullmatch(r"(?:no|nope|nah|don'?t|cancel|never ?mind|leave it|keep it)(?: (?:it|that|sir|thanks|thank you))*", t):
            return ("Okay, I'll leave it.", "Okay, I'll leave it.")
    if PENDING:
        if time.time() - PENDING[2] < 90 and _YES.fullmatch(t):
            verb, app, _t = PENDING
            PENDING = None
            r = _careful(verb, app, True)
            return (r, r)
        if not re.match(r"(?:nuke|end[- ]?task|force[- ]?|close|quit|exit|kill)", t):
            PENDING = None                       # they moved on (a "no" goes to the AI as usual)
    try:
        import quiz
        import getknow
        if (quiz.active() or getknow.active()) and len(t.split()) <= 3:
            return None                              # a quiz answer / "stop" / "next" — he handles it, not the music
    except Exception:
        pass
    t = re.sub(r"^disconnect (?:and|then|&) (?:re-?connect|connect)\b", "reconnect", t)   # one action, not two

    # ── instant everyday asks (these used to wait 4-15 s on a full AI round trip) ──
    _RAW[0] = text or ""                               # (what they said, symbols and commas kept: "5 + 3", lists)
    r = _instant_extras(t)
    if r is not None:
        return r

    # ── clip the last 15 seconds (only while playing Fortnite; clips.py) ─────
    from actions import clips as _clips
    if _clips.ENABLED and re.fullmatch(r"(?:(?:clip|klip|clipped|clips)\s+(?:that|it|this|dat)|clip|"
                    r"(?:clip|save|record)\s+(?:the\s+)?last\s+(?:10|ten|15|fifteen)\s+seconds?|"
                    r"(?:save|make|take|grab)\s+(?:a|the|that|this)\s+clip(?:\s+of\s+(?:that|this))?)"
                    r"(?:\s+(?:for me|now|real quick|quick|please))*", t):
        from actions import clips
        LAST = ("clip_that", {})
        r = clips.clip_that()
        return (r, r)

    # ── NUKE: force-end an app like Task Manager. ONLY these exact phrasings ──────
    m = re.fullmatch(r"(?:can you |could you |please )?(?:nuke|end[- ]?task(?: on| for| of)?|force[- ]?(?:close|quit|kill|end))\s+"
                     r"(?:the |my )?(.+?)(?:\s+(?:app|application|process|task))?(?:\s+(?:please|now|right now|for me))*", t)
    if m:
        target = m.group(1).strip()
        if target in ("everything", "all", "it all", "all apps", "everything open", "the pc", "pc", "computer",
                      "windows", "jarvis", "yourself", "you"):
            r = "I'll only nuke one app at a time, sir. For everything, say steel door protocol."
            return (r, r)
        if target in ("it", "that"):
            r = "Nuke which app, sir? Say its name, or 'nuke this' for the window in front."
            return (r, r)
        insisted = bool(_INSIST.search(t))
        target = _INSIST.sub("", target).strip() or target
        r = _careful("nuke", target, insisted)
        return (r, r)

    # ── a specific Roblox game ("launch grow a garden on roblox") ────────────
    rb = None
    if re.fullmatch(r"(?:launch|play|open|join|load|hop back on|get back on|rejoin|start)\s+(?:up\s+)?(?:my |the )?"
                    r"(?:last|recent|previous|same)\s+roblox\s+game(?:\s+(?:again|i played))?", t):
        rb = "last"
    else:
        m = (re.fullmatch(r"(?:launch|play|open|start|join|load|boot up|hop on|get on|get me on|put me (?:in|on)|"
                          r"take me to)\s+(?:up\s+)?(?:the\s+)?(?:roblox\s+game\s+)?(.+?)\s+(?:on|in|from)\s+roblox"
                          r"(?:\s+(?:please|now|for me))?", t)
             or re.fullmatch(r"(?:launch|play|open|start|join|load|boot up)\s+(?:up\s+)?(?:the\s+)?roblox\s+game\s+(.+)", t))
        if m and m.group(1) not in ("a game", "a random game", "something", "a", "some"):
            rb = re.sub(r"\s+game$", "", m.group(1)).strip()
    if rb:
        from actions import roblox_games
        LAST = ("roblox_game", {"action": "launch", "game": rb})
        r, later = _soon(lambda: roblox_games.roblox_game(action="launch", game=rb), None, wait=1.5)
        if later:
            r = f"Launching it on Roblox." if rb == "last" else f"Launching {rb} on Roblox."
        if r.startswith("Launching"):
            return (r, re.sub(r"\s*\(.*?\)", "", r))
        return None                                    # let the AI sort out what was meant

    # ── "open a game you think I'd like" ─────────────────────────────────────
    if re.fullmatch(r"(?:open|launch|start|play|boot|boot up|pull up|put on|load|run)\s+(?:up\s+)?"
                    r"(?:me\s+)?(?:a|an|some|any|one of my)\s+(?:random\s+|good\s+|fun\s+)?(?:steam\s+)?games?"
                    r"(?:\s+(?:on steam|from steam|from my library))?"
                    r"(?:\s+(?:that\s+|which\s+)?(?:you think\s+|you know\s+)?i(?:'d|'ll| would| will| might| may)?\s+"
                    r"(?:like|love|enjoy|want)|\s+for me|\s+you'?d pick|\s+you choose)?(?:\s+(?:please|now|to play))*", t):
        from actions import steam_games
        LAST = ("steam", {"action": "pick"})
        r = steam_games.steam(action="pick")
        name = re.match(r"Launching (.+?) \(", r)
        return (r, f"Launching {name.group(1)}." if name else r)

    # ── screenshot ───────────────────────────────────────────────────────────
    m = re.fullmatch(r"(?:(?:take|grab|get|snap|make|do)\s+(?:me\s+)?(?:a\s+|an\s+)?)?(?:quick\s+)?"
                     r"(?:screen ?shot|screen ?cap|screen ?grab|snip|picture of (?:my |the )?screen)s?"
                     r"(?:\s+(?:this|that|it|now|real quick|quick))?"
                     r"(?:\s+(?:of|on)\s+(?:my\s+|the\s+)?(main|middle|left|right|all(?: (?:my|of my|the))?|every|both)?"
                     r"\s*(?:screens?|monitors?|displays?))?(?:\s+(?:please|for me|now))*", t)
    if m:
        from actions import screenshot
        which = (m.group(1) or "").split()[0] if m.group(1) else ""
        which = {"main": "", "middle": "", "every": "all", "both": "all"}.get(which, which)
        LAST = ("take_screenshot", {"screen": which})
        r = screenshot.take_screenshot(screen=which)
        return (r, ("Screenshot taken and copied." if "cop" in r.lower() else "Screenshot taken.")
                if r.startswith("Screenshot saved") else r)

    # ── protocols ────────────────────────────────────────────────────────────
    if re.fullmatch(r"(?:(?:engage|initiate|activate|start|run|do|begin|execute|go)\s+)?(?:the\s+|a\s+)?"
                    r"(?:barn|born|bar|barns|bard|bond|band|barren)[ -]?doors?(?:\s+protocol)?(?:\s+now)?", t):
        from actions import pc_files
        LAST = ("barn_door_protocol", {})
        return (pc_files.barn_door_protocol(), "Barn door protocol engaged.")
    if re.fullmatch(r"(?:(?:engage|initiate|activate|start|run|do|begin|execute|go)\s+)?(?:the\s+|a\s+)?"
                    r"(?:steel|still|steal|steele|stele|stiel|deal)[ -]?doors?(?:\s+protocol)?(?:\s+now)?", t):
        import threading
        from actions import pc_files
        LAST = ("steel_door_protocol", {})

        def go():
            try:
                print(f"[Protocol] {pc_files.steel_door_protocol()}")
            except Exception as e:
                print(f"[Protocol] steel door failed: {e}")
        threading.Thread(target=go, daemon=True, name="steel-door").start()
        return ("Steel door protocol engaged: closing everything and locking the PC.",
                "Steel door protocol engaged. Closing everything down and locking up, sir.")
    if re.fullmatch(r"(?:(?:engage|initiate|activate|start|run|do|begin|execute|go)\s+)?(?:the\s+|a\s+)?"
                    r"(?:intruders?|in truders?|intruder alert|intrusion|entruder)(?:[ -]protocol)?(?:\s+now)?", t):
        from actions import pc_files
        LAST = ("intruder_protocol", {})
        return (pc_files.intruder_protocol(),
                "Intruder protocol engaged. Locking down and starting a virus scan, sir.")
    if re.fullmatch(r"(?:(?:please|now)\s+)?lock\s+(?:up\s+)?(?:the|my|this)\s+(?:pc|computer|laptop|desktop)(?:\s+(?:now|please|up))*", t):
        from actions import pc_files
        LAST = ("barn_door_protocol", {})
        return (pc_files.barn_door_protocol(), "Locked.")
    if re.fullmatch(r"(?:(?:start|begin|open|run|launch|initiate|set up|time for|let's do|do)\s+)?(?:my |the |a )?"
                    r"(?:coding|code|programming)\s+(?:session|time|mode)(?: protocol)?(?: please)?", t) \
            and not _owner_only_hidden("coding_session"):
        from actions import pc_files
        LAST = ("coding_session", {})
        r = pc_files.coding_session()
        return (r, "Coding session underway." if "couldn't" not in r.lower() and "didn't" not in r.lower() else r)

    # ── install / download apps from the installers in Downloads ─────────────
    m = re.fullmatch(r"(?:download|install|reinstall|update|redownload)\s+(?:the\s+|my\s+)?(.+?)(?:\s+(?:for me|from my downloads))?", t)
    if m:
        from actions import pc_files
        apps = [a.strip() for a in re.split(r"\s*(?:,|\band\b|&)\s*", m.group(1)) if a.strip()]
        # "roblox player and studio" -> "roblox player", "roblox studio"
        if len(apps) > 1 and len(apps[-1].split()) == 1 and len(apps[0].split()) > 1:
            apps[-1] = apps[0].split()[0] + " " + apps[-1]
        found = [pc_files._find_installer(a) for a in apps]
        if apps and all(found):
            results = [pc_files.run_installer(a) for a in apps]
            LAST = ("run_installer", {"app": " + ".join(apps)})
            names = " and ".join(_title(a) for a in apps)
            return ("; ".join(results), f"Installing {names}.")
        # no installer found: let the AI deal with it

    if len(t.split()) > 9 or " and " in f" {t} " or " then " in f" {t} ":
        return None

    # ── what song is this (no Claude round trips: it was 15-24 s) ─────────────
    # "what's playing": Spotify first (as always); otherwise whatever Windows shows playing (YouTube in Opera…)
    m = re.fullmatch(r"what(?:'?s| is) playing(?: right now| now)?|what(?:'?s| is) (?:playing |on )(?:in|on) (?:my )?"
                     r"(browser|youtube|youtube music|opera|vlc|media player)|what video is (?:this|that|playing|on)|"
                     r"what am i watching", t)
    if m:
        import song_id
        import media_now
        asked_app = m.group(1) or "video" in t or "watching" in t
        known = "" if asked_app else song_id._spotify_now()
        if known:
            return (known, known)
        if asked_app:
            r = media_now.media_now("status", m.group(1) or "")
            LAST = ("media_now", {"action": "status", "app": m.group(1) or ""})
            return (r, r)
        others = media_now.playing_not_spotify()       # a video / YouTube Music in the browser, VLC…
        if others:
            x = next((o for o in others if o.get("current")), others[0])
            r = media_now._line(x) + "."
            return (r, r)
        LAST = ("identify_song", {})                    # nothing else playing: listen, exactly as before
        r = song_id.identify_song()
        return (r, r)
    if re.fullmatch(r"(?:what|which)(?:'s| is)? (?:the |this )?song(?: is)?(?: this| that| playing| on)?(?: right now| now)?|"
                    r"what (?:song )?is (?:this|that|playing)(?: song)?|what'?s this song|"
                    r"(?:name|identify|shazam) (?:this|that|the) song|what song am i (?:listening to|hearing)", t):
        import song_id
        LAST = ("identify_song", {})
        r = song_id.identify_song()
        return (r, r)

    # ── how much he talks: talkative / regular / minimal / quiet (Nov 8) ───────
    tm = _talk_mode_cmd(t)
    if tm:
        import voice_io
        LAST = ("talk_mode", {"mode": tm})
        if tm == "?":
            r = f"I'm in {voice_io.talk_mode().replace('quiet', 'silent')} mode."
        else:
            r = voice_io.set_talk_mode(tm)               # (the Switches buttons follow within 2 s)
        return (r, r)

    # ── wake word on / off ───────────────────────────────────────────────────
    m = re.fullmatch(r"(?:turn|switch|shut|put)\s+(on|off)\s+(?:the\s+|your\s+)?wake\s*word|"
                     r"(?:turn|switch|shut|put)\s+(?:the\s+|your\s+)?wake\s*word\s+(on|off|back on)|"
                     r"(disable|enable|stop|start)\s+(?:the\s+|your\s+)?wake\s*word|"
                     r"(stop) listening for(?: your name| jarvis| me saying jarvis| the wake ?word)?|"
                     r"(start) listening for(?: your name| jarvis| the wake ?word)?", t)   # ("jarvis" at the end is trimmed)
    if m:
        import voice_io
        w = next(g for g in m.groups() if g)
        on = w in ("on", "back on", "enable", "start")
        LAST = ("wake_word", {"on": on})
        r = voice_io.set_wake(on)                        # (the Quick switches toggle follows within 2 s)
        return (r, r)

    # ── his voice ────────────────────────────────────────────────────────────
    m = re.fullmatch(r"(?:use|switch to|change (?:your voice )?to|try|go back to|put on|give me)\s+(?:the |your |a )?"
                     r"(george|fable|lewis|daniel|butler|deep|deeper|old|new|original|previous|microsoft|kokoro|voice ?studio)(?: voice)?"
                     r"|change your voice to (?:the )?(george|fable|lewis|daniel|butler|deep|deeper|old|new)(?: voice)?", t)
    if m:
        import voice_io
        LAST = ("set_voice", {"voice": m.group(1) or m.group(2)})
        r = voice_io.set_voice(m.group(1) or m.group(2))
        return (r, r)

    # ── Train voice (read lines so he learns your voice) ─────────────────────
    if re.fullmatch(r"(?:(?:open|show|start|pull up|bring up|go to)\s+)?(?:the\s+)?(?:train(?:ing)?\s+(?:my\s+|your\s+)?voice|"
                    r"voice\s+training|learn\s+my\s+voice|let'?s\s+train\s+my\s+voice)(?:\s+(?:screen|page|mode))?", t):
        import ui_mk
        LAST = None
        return ("Read each line out loud and I'll learn your voice. I'll ignore the mic until you close it."
                if ui_mk.open_train(True) else "Voice training only works in the new window style.", None)

    # ── his Memory screen (the vault as a brain) ─────────────────────────────
    if re.fullmatch(r"(?:open|show|pull up|bring up|let me see|show me|go to|take me to)\s+(?:me\s+)?(?:up\s+)?"
                    r"(?:(?:your|ur|the|his|jarvis's|jarviss|jarvis|my)\s+)?(?:memory|memories|brain|second brain|mind)"
                    r"(?:\s+(?:view|page|screen|graph|map))?", t):
        import ui_mk
        LAST = None
        return ("Here's my memory." if ui_mk.open_memory(True) else
                "My memory view only works in the new window style.", None)
    if re.fullmatch(r"(?:close|hide|exit|leave)\s+(?:your|ur|the|his|my)\s+(?:memory|memories|brain|mind)"
                    r"(?:\s+(?:view|page|screen))?|(?:go\s+)?back\s+to\s+(?:the\s+)?chat", t):
        import ui_mk
        ui_mk.open_memory(False)
        return ("Back to the chat.", None)

    # ── status indicator style ───────────────────────────────────────────────
    m = re.fullmatch(r"(?:use|switch to|go back to|bring back|change to|give me)\s+(?:the\s+|my\s+)?"
                     r"(old|classic|simple|original|new|fancy|cool|arc reactor|reactor|sphere|ball|orb)\s*(?:status\s+)?"
                     r"(?:dot|dots|indicator|light|reactor|ring|pop ?up)?s?", t)
    if m:
        import voice_io
        w = m.group(1)
        style = "reactor" if (w in ("old", "classic", "simple", "original") or "reactor" in w) else \
            "sphere"
        voice_io._set_cfg("dot_style", style)
        LAST = ("dot_style", {"style": style})
        return ("Pop-up: " + {"reactor": "arc reactor", "sphere": "sphere"}[style], None)

    # ── lights react to his state ────────────────────────────────────────────
    m = re.fullmatch(r"(?:(stop|turn off|disable|don'?t)\s+)?(?:make\s+)?(?:your\s+|the\s+|my\s+)?lights?\s+"
                     r"(?:should\s+)?(?:react|respond|follow(?:\s+along)?|change|sync)(?:\s+(?:to|with)\s+(?:you|your\s+"
                     r"(?:state|voice|mood)))?(?:\s+(on|off))?"
                     r"|(?:(stop|turn off|disable)\s+)?(?:the\s+)?(?:jarvis\s+)?(?:light\s+show|reactive\s+lights?)"
                     r"|react\s+with\s+(?:the\s+|my\s+)?lights?", t)
    if m:
        off = bool(re.search(r"\b(stop|turn off|disable|don'?t|off)\b", t))
        import ambient
        r = ambient.turn(not off)
        LAST = None
        return (r, r)

    # ── auto-lock when idle ──────────────────────────────────────────────────
    m = re.fullmatch(r"(stop|turn off|disable|don'?t)\s+auto[- ]?lock(?:ing)?(?:\s+(?:my|the)\s+(?:pc|computer))?"
                     r"|auto[- ]?lock\s+(on|off)"
                     r"|(?:turn\s+|switch\s+)?auto[- ]?lock(?:ing)?\s+(on|off)"
                     r"|(start|enable)\s+auto[- ]?lock(?:ing)?", t)
    if m:
        off = bool(re.search(r"\b(stop|turn off|disable|don'?t|off)\b", t))
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parent.parent / "config" / "api_keys.json"
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        data["auto_lock_min"] = 0 if off else 30
        try:
            p.write_text(json.dumps(data, indent=4), encoding="utf-8")
        except Exception:
            pass
        LAST = None
        r = "I'll stop locking the PC when you're idle, sir." if off else \
            "I'll lock the PC if you're idle for thirty minutes, sir."
        return (r, r)

    # ── re-lock the phone link (make it ask for the PIN again) ───────────────
    if re.fullmatch(r"(?:(?:please|now)\s+)?(?:lock( the)?( phone)?( link)?|phone( link)? ?lock|secure( the)? phone"
                    r"( link)?|(?:re-?)?lock (the )?phone|reset (the )?(phone )?pin|phone reset|re-?lock)"
                    r"(?:\s+(?:please|now))?", t):
        try:
            import pinpad
            pinpad.relock()
            r = "Phone link secured, sir — it'll ask for the PIN again next time. (To change the code itself, set a new one in my window.)"
        except Exception:
            r = "Couldn't reach the phone lock, sir."
        LAST = None
        return (r, "Phone link secured, sir.")

    # ── app routines: open the app AND press its button ("run a Malwarebytes scan") ───
    for pattern, app, button, say in _ROUTINES:
        if re.fullmatch(pattern, t):
            import virus_scan
            if app == "Malwarebytes" and not virus_scan.has_malwarebytes():
                LAST = ("check_for_viruses", {})
                return virus_scan.check_for_viruses()
            from actions import app_control
            opened = dc.open_app(app_name=app)
            if any(f in opened.lower() for f in _FAIL):
                return (opened, opened)
            r = app_control.app_control(action="press", app=app, target=button, wait=20)
            LAST = ("app_control", {"action": "press", "app": app, "target": button})
            if r.startswith("Pressed"):
                return (f"{opened} {r}", say)
            return (f"{opened} {r}", f"{app} is open, but I couldn't find its {button} button.")

    # ── press a button you can SEE, in a game (Nov 16, his feature list: "play the Play button on my screen") ──
    # Moves the mouse, so only when he asks right then, at the PC or from his phone (PRESS_OK); otherwise the AI
    # says why not. From the phone, screen_press cancels if the PC's mouse moves.
    m = re.fullmatch(r"(?:press|click|hit|tap|push|play)\s+(?:on\s+)?(?:the\s+)?(.+?)\s+button\s+(?:on|in)\s+(?:my\s+|the\s+)?"
                     r"(?:screen|game)(?:\s+(?:please|for me|now))*|(?:press|click|hit|tap|push)\s+(?:on\s+)?(?:the\s+)?(.+?)\s+"
                     r"(?:on|in)\s+(?:my\s+|the\s+)?(?:screen|game)(?:\s+(?:please|for me|now))*", t)
    g = re.fullmatch(r"(?:press|click|hit|tap|push|play)\s+(?:on\s+)?(?:the\s+)?(.+?)\s+button(?:\s+(?:please|for me|now))*", t)
    if (m or (g and _game_in_front())) and PRESS_OK[0]():
        target = (m.group(1) or m.group(2)) if m else g.group(1)
        import screen_press
        LAST = ("press_on_screen", {"target": target})
        r = screen_press.press_on_screen(target=target)
        return (r, None)

    # ── press a button in an app, instantly ("press scan", "click settings in discord") ─
    m = re.fullmatch(r"(?:press|click|hit|tap|push)\s+(?:on\s+)?(?:the\s+)?(.+?)(?:\s+button)?"
                     r"(?:\s+(?:in|on)\s+(?:the\s+|my\s+)?(.+?))?(?:\s+(?:please|for me|now))*", t)
    if m and m.group(1) not in ("it", "this", "that", "play", "pause", "enter", "escape", "space"):
        from actions import app_control
        r = app_control.app_control(action="press", app=m.group(2) or "", target=m.group(1))
        LAST = ("app_control", {"action": "press", "app": m.group(2) or "", "target": m.group(1)})
        if r.startswith("Pressed"):
            return (r, "Done.")
        LAST = None                                  # not found: carry on (other commands / the AI work it out)

    # ── which mic he listens on ──────────────────────────────────────────────
    m = re.fullmatch(r"(?:switch|change|set|move)\s+(?:your|the|my)?\s*(?:mic|microphone|input)(?:\s+input)?\s+to\s+(?:the\s+|my\s+)?(.+?)"
                     r"(?:\s+(?:mic|microphone))?"
                     r"|(?:use|listen (?:through|on|with|to))\s+(?:the\s+|my\s+)?(.+?)\s+(?:mic|microphone)(?:\s+instead)?", t)
    if m:
        import voice_io
        r = voice_io.set_mic(m.group(1) or m.group(2))
        LAST = None
        return (r, r)
    if re.fullmatch(r"(?:what|which)\s+(?:mic|microphone)\s+(?:are you|you're|you are)\s+(?:using|listening (?:on|to|with))"
                    r"|(?:list|show)\s+(?:the\s+|my\s+)?(?:mics|microphones)", t):
        import voice_io
        r = voice_io.set_mic("list")
        LAST = None
        return (r, r)

    # ── Jarvis's own mic boost ("turn my mic up") ─────────────────────────────
    m = re.fullmatch(r"(?:turn|make|set|put)?\s*(?:my\s+|the\s+)?(?:mic|microphone|input)(?:\s+(?:volume|level|boost))?"
                     r"\s+(up|louder|higher|down|quieter|lower|softer)(?:\s+(?:a bit|a little|more))*"
                     r"|(?:turn|make)\s+(?:my\s+|the\s+)?(?:mic|microphone|input)(?:\s+(?:volume|level))?\s+"
                     r"(up|louder|higher|down|quieter|lower|softer)(?:\s+(?:a bit|a little|more))*"
                     r"|(boost|amplify)\s+(?:my\s+|the\s+)?(?:mic|microphone|input)(?:\s+(?:more|a bit))*"
                     r"|(?:turn|crank|bump|put)\s+(up|down)\s+(?:my\s+|the\s+|your\s+)?(?:mic|microphone|input)"
                     r"(?:\s+(?:boost|volume|level|gain))?(?:\s+(?:a bit|a little|more))*", t)
    if m:
        import voice_io
        word = next(g for g in m.groups() if g)
        up = word in ("up", "louder", "higher", "boost", "amplify")
        r = voice_io.adjust_mic_boost(1.4 if up else 0.7)
        LAST = ("mic_boost", {"direction": "up" if up else "down"})
        return (r, "Mic boosted." if up else "Mic turned down a touch.")

    # ── restart an app / game: close it, then open it again ──────────────────
    m = re.fullmatch(r"(?:restart|relaunch|reopen|reboot)\s+(?:the\s+|my\s+)?(.+?)(?:\s+(?:app|game|please|now))*", t)
    if m and not re.fullmatch(r"(?:yourself|jarvis|you|the pc|my pc|pc|the computer|my computer|computer|"
                              r"windows|the system|now|please|with .*|(?:the |my |this )?(?:music|song|track|video|playlist)|it|this|that)",
                              m.group(1)):
        app = m.group(1)
        if re.fullmatch(r"(?:web |internet )?browser|internet", app):
            app = _default_browser()                      # "restart my browser" = close Opera GX and reopen it
        closed = dc.close_app(app_name=app, tabs=False)       # (b369: restarting is about apps, never tabs)
        if dc.is_check(closed):            # a careful app: that question is the answer
            return (closed, closed)
        if not any(f in closed.lower() for f in ("couldn't", "isn't running", "not running", "no ", "didn't")):
            LAST = ("open_app", {"app_name": app})

            def reopen():
                time.sleep(0.5)                           # (close_app already waited for it to exit)
                return dc.open_app(app_name=app)
            opened, later = _soon(reopen, f"Restarting {_title(app)}.", wait=0.8)
            if later:
                return (f"{closed} Reopening in the background.", opened)
            if not any(f in opened.lower() for f in _FAIL):
                return (f"{closed} {opened}", f"Restarting {_title(app)}.")
            return (f"{closed} {opened}", opened)
        # it wasn't running: just start it — and if it's not an app at all ("restart my AirPods", "restart the
        # connection on Bluetooth"), it's not this command: let the AI handle it instead of "couldn't find an app"
        dev = re.sub(r"^(?:the\s+)?(?:bluetooth\s+)?connection\s+(?:on\s+bluetooth\s+)?(?:to|with|for|of)\s+(?:the\s+|my\s+)?",
                     "", app)
        dev = re.sub(r"\s+(?:on|over|via)\s+bluetooth$", "", dev)
        try:
            from actions import bluetooth
            dn = bluetooth._find(dev, bluetooth.devices())
        except Exception:
            dn = None
        if dn:                                            # "restart my AirPods" = reconnect them
            LAST = ("bluetooth", {"action": "reconnect", "device": dn})
            r = bluetooth.bluetooth(action="reconnect", device=dn)
            return (r, r)
        opened = dc.open_app(app_name=app)
        if any(f in opened.lower() for f in _FAIL):
            LAST = None
            return None
        LAST = ("open_app", {"app_name": app})
        return (opened, None)

    # ── restart himself ──────────────────────────────────────────────────────
    if re.fullmatch(r"(restart|reboot|reload|relaunch|reset) (yourself|jarvis|you)(?: (?:now|please))*", t) or \
            (re.fullmatch(r"restart|reboot|relaunch", t) and re.search(r"\b(?:now|please|jarvis|jervis|yourself)\W*$", text.lower())):
        LAST = ("restart_jarvis", {})
        return ("🔄 restarting", "Restarting, sir.")
    # a bare "restart" = restart himself, straight away (Nov 15: "I told you not to ask that stupid question" — it
    # used to ask "Restart me, sir?" in case it was a cut-off "restart <app>", and since that was written in code,
    # telling him to stop asking never stuck)
    if re.fullmatch(r"(?:(?:so|ok(?:ay)?|just|now|yeah|yes|go|and)\s+)*(?:restart|reboot|relaunch)(?:\s+(?:now|then|already|pls|please))*", t):
        LAST = ("restart_jarvis", {})
        return ("🔄 restarting", "Restarting, sir.")

    # ── media ────────────────────────────────────────────────────────────────
    # repeat / restart the song (Spotify)
    _song = r"(?:(?:the |this |my |that )?(?:song|track|tune)(?: i'?m (?:listening to|playing)| i was listening to| that'?s playing)?|it|this|that)"
    if re.fullmatch(rf"(?:turn|put|set)?\s*(?:on\s+)?(?:{_song}\s+)?(?:on\s+)?(?:repeat|loop)(?:\s+on)?(?:\s+{_song})?"
                    rf"|(?:repeat|loop)\s+{_song}|turn (?:on )?repeat(?: on)?|(?:put|set|turn) {_song} on (?:repeat|loop)", t) \
            and not re.search(r"\b(off|stop|no more)\b", t):
        r = _spotify(action="repeat_track")
        return (r, "On repeat." if not any(f in r.lower() for f in _FAIL) else r)
    if re.fullmatch(r"(?:turn )?(?:off )?(?:the )?repeat off|turn off (?:the )?repeat|stop (?:repeating|looping)(?: it| this| the song)?"
                    r"|no (?:more )?repeat|(?:take|turn) (?:it|this|the song) off repeat", t):
        r = _spotify(action="repeat_off")
        return (r, "Repeat's off." if not any(f in r.lower() for f in _FAIL) else r)
    if re.fullmatch(rf"(?:restart|replay|rewind)\s+{_song}|(?:play|start)\s+{_song}\s+(?:again|over|from the (?:start|beginning|top))"
                    rf"|(?:start|play) (?:it )?(?:over|from the (?:start|beginning|top))|(?:back )?from the top|rewind it", t):
        r = _spotify(action="restart")
        return (r, "From the top." if not any(f in r.lower() for f in _FAIL) else r)
    if re.fullmatch(r"(skip|next)( (this|the|that|it))?( (song|track|one))?|skip it|next song|next track", t):
        dc.media("next"); return ("⏭ skipped", None)
    if re.fullmatch(r"(previous|last|back)( (song|track|one))?|go back( a)?( (song|track))?|"
                    r"play the (previous|last) (song|track)", t):
        dc.media("previous"); return ("⏮ previous", None)
    # (the media key is a TOGGLE: "pause" while it was already paused used to start the music again)
    if re.fullmatch(r"(pause|stop)( (the |my |this )?(music|song|track|it|spotify|this|tunes))?"
                    r"|(?:turn|switch|shut) off (?:my |the )?(?:music|spotify|song)|(?:turn|switch|shut) (?:my |the )?"
                    r"(?:music|spotify|song) off|kill (?:my |the )?music", t):
        if _spotify_state() == "paused" and not _other_media_open():
            return ("already paused", "It's already paused, sir.")
        dc.media("play_pause"); return ("⏸ paused", None)
    if re.fullmatch(r"(resume|unpause|continue)( (the |my )?(music|song|it|spotify|tunes))?|play( the| my)? music|play it", t):
        if _spotify_state() == "playing":
            return ("already playing", "It's already playing, sir.")
        dc.media("play_pause"); return ("▶ resumed", None)
    # what's playing — straight from Spotify, no AI round trip
    if re.fullmatch(r"(?:what'?s|what is) (?:playing|on)(?: right now| now)?|what (?:song|track) is (?:playing|on)(?: right now| now)?"
                    r"|is (?:my |the )?(?:music|spotify|song) (?:playing|paused|on|off|still on)|what happened to (?:my |the )?music"
                    r"|(?:did|why did) (?:my |the )?music (?:stop|pause)|what am i listening to", t):
        r = _spotify(action="now_playing")
        return (r, r)

    # Sound-alike safety net for the everyday music commands ("pass my music", "skip the song").
    if len(t.split()) <= 4:
        import difflib
        canon = {"pause my music": "play_pause", "pause the music": "play_pause", "pause music": "play_pause",
                 "skip this song": "next", "skip the song": "next", "next song": "next",
                 "previous song": "previous", "go back a song": "previous",
                 "resume my music": "play_pause", "resume the music": "play_pause"}
        best = max(canon, key=lambda c: difflib.SequenceMatcher(None, t, c).ratio())
        if difflib.SequenceMatcher(None, t, best).ratio() >= 0.82:
            dc.media(canon[best])
            return ({"play_pause": "⏯ pause/resume", "next": "⏭ skipped", "previous": "⏮ previous"}[canon[best]], None)

    # ── brightness: save / put back / read every monitor (Nov 9) ─────────────────
    _b = r"(?:my |the |screen |monitor )*(?:brightness|brightness levels?|monitor brightness|screen brightness)"
    if re.fullmatch(rf"(?:save|remember|store|keep) {_b}(?: (?:levels?|settings?))?(?: (?:as it is|like this|now|right now))?", t):
        return (dc.brightness(action="save"), None)
    if re.fullmatch(rf"(?:put|set|change|turn|bring|switch) {_b} back(?: to (?:normal|how it was|what it was))?|"
                    rf"restore {_b}|reset {_b}|{_b} back(?: to normal)?", t):
        note_level("volume")
        return (dc.brightness(action="restore"), None)
    # "change it back" = undo whatever level he changed last (brightness, the volume, or one app's volume)
    if time.time() - LEVEL[1] < 600 and \
            re.fullmatch(r"(?:change|put|set|turn|switch) it back(?: to (?:normal|how it was|what it was|where it was))?|"
                         r"(?:no )?put it back", t):
        return (change_back(), None)
    # Nov 30 (b310): "undo that" = put back the last thing he did (an app or tabs he closed, minimize everything, a
    # level). Only when there's something from the last 10 minutes; otherwise the AI decides (it may mean Ctrl+Z).
    if re.fullmatch(r"(?:(?:no|okay|ok|wait|actually)\W+)?(?:jarvis\W+)?(?:undo|reverse|revert) (?:that|it|this|"
                    r"what you (?:just )?did|the last (?:thing|one|change)|your last (?:thing|change|action))"
                    r"(?: (?:please|jarvis))?", t):
        import undo
        if undo.can_undo():
            LAST = ("undo_last", {})
            return (undo.undo(), None)
    if re.fullmatch(r"(?:put|set|change|turn|bring) (?:the |my )?volume back(?: to (?:normal|how it was|what it was))?|"
                    r"(?:the )?volume back(?: to normal)?|undo (?:the )?volume(?: change)?", t):
        return (dc.volume("undo"), None)
    if re.fullmatch(r"(?:what(?:'s| is) (?:my |the )?volume|how loud is (?:it|my (?:pc|computer))|what(?:'s| is) the volume at)", t):
        return (dc.volume("get"), None)

    # ── windows ─────────────────────────────────────────────────────────────────
    # Nov 16 (his feature list): "put Spotify open on my right monitor" — that screen exactly, opening it first
    m = re.fullmatch(r"(?:put|move|throw|send|drag|stick|open|launch|start|pull up|bring up)\s+(?:up\s+)?(.+?)\s+(?:open\s+)?"
                     r"(?:on|onto|to|over to|in|into)\s+(?:my\s+|the\s+)?(?:(left|right|middle|main|center|centre|primary|"
                     r"first|second|third|other|[123])(?:\s+one)?\s+(?:monitor|screen|display)|(?:monitor|screen|display)\s+"
                     r"(one|two|three|[123]))(?:\s+(?:please|for me|now))*", t)
    if m:
        app = re.sub(r"^(?:my|the)\s+", "", m.group(1)).strip()
        app = "" if app in ("this", "it", "this window", "that", "that window", "the window") else app
        which = m.group(2) or m.group(3)
        LAST = ("window", {"action": "to_monitor", "title": app, "monitor": which})
        r = dc.move_to_monitor(app, which)
        return (r, None)
    if re.fullmatch(r"(?:minimi[sz]e (?:everything|all(?: (?:my |the )?windows)?|all of (?:them|it))|show (?:me )?(?:my |the )?desktop|"
                    r"hide (?:everything|all (?:my |the )?windows)|clear my screen)", t):
        return (dc.window("minimize_all"), None)
    if re.fullmatch(r"(?:bring (?:them|everything|it all|(?:all )?my windows|the windows) back|(?:restore|unminimi[sz]e) "
                    r"(?:everything|(?:all )?my windows|all(?: (?:the )?windows)?)|put (?:my |the )?windows back)", t):
        if not dc._hidden_by_me:                          # not his minimize: maybe "reopen what I had" (restore_setup)
            return None
        return (dc.window("bring_back"), None)

    # ── dark / light mode ───────────────────────────────────────────────────────
    m = re.fullmatch(r"(?:(?:switch|change|go|put (?:it|windows|my pc|the pc)) (?:to|into|in) |turn on |enable |use )?(dark|light) mode(?: on)?|"
                     r"(toggle|switch) (?:dark|light) mode|(?:turn off|disable) (dark|light) mode", t)
    if m:
        mode = m.group(1) or ("toggle" if m.group(2) else {"dark": "light", "light": "dark"}[m.group(3)])
        r = dc.theme(mode)
        if r.endswith("mode on."):
            note_level("theme")
        return (r, None)
    if re.fullmatch(r"(?:am i|is (?:my pc|windows|it)) (?:in|on) (?:dark|light) mode|which mode is windows in", t):
        return (dc.theme("status"), None)

    # ── which speakers / headphones the sound goes through ─────────────────────
    m = re.fullmatch(r"(?:switch|change|move|set) (?:the |my )?(?:sound|audio|output) back|switch (?:the sound |audio |it )?back to "
                     r"(?:what it was|how it was|before)", t)
    if m:
        return (dc.audio_device("back"), None)
    m = re.fullmatch(r"(?:switch|change|move|set) (?:the |my )?(?:sound|audio|output) (?:to|over to) (?:my |the )?(.+)|"
                     r"(?:play|put) (?:the |my )?(?:sound|audio|it) (?:through|out of) (?:my |the )?(.+)|"
                     r"(?:switch|change) (?:over )?to (?:my |the )?((?:\w+ )?(?:speakers?|headphones|headset|airpods|earbuds|monitor speakers))|"
                     r"use (?:my |the )?((?:\w+ )?(?:speakers?|headphones|headset|airpods|earbuds))(?: for (?:sound|audio))?", t)
    if m:
        want = next(g for g in m.groups() if g)
        r = dc.audio_device("switch", want)
        if r.startswith("I don't see"):                 # not connected? maybe it's Bluetooth headphones that are off
            try:
                from actions import bluetooth
                dn = bluetooth._find(want, bluetooth.devices())
            except Exception:
                dn = None
            if dn:
                LAST = ("bluetooth", {"action": "connect", "device": dn})
                return (bluetooth.bluetooth(action="connect", device=dn), None)
            return None                                 # not a sound device after all: let the AI take it
        if "switched to" in r:
            note_level("audio")
        return (r, None)
    if re.fullmatch(r"what(?:'s| is) (?:my )?(?:sound|audio) (?:output|going through|coming out of|playing through)|"
                    r"(?:what|which) (?:speakers?|headphones|output) (?:am i using|is (?:it|the sound) (?:on|using))", t):
        return (dc.audio_device("list"), None)

    # ── one app's volume: "turn it down more" right after = that app ────────────
    if re.fullmatch(r"(?:what are )?(?:my |the |all )?(?:app|apps') volumes?|how loud is everything|what(?:'s| is) making (?:sound|noise)", t):
        import quick_tools
        return (quick_tools.app_volume(action="list"), None)
    if re.fullmatch(rf"(?:what(?:'s| is| are)|check|read) {_b}(?: on (?:my |all |every |each )?(?:monitors?|screens?))?|"
                    rf"how bright (?:are|is) my (?:monitors?|screens?)", t):
        return (dc.brightness(), None)

    # ── "no, the other one" (Nov 9) ──────────────────────────────────────────────
    import other_one
    if other_one.pending() and re.fullmatch(r"(?:no |nope |nah )?(?:not that one|not (?:this|that)|the other one|other one|"
                                            r"wrong one|that'?s the wrong one|that'?s not it|try the other one|"
                                            r"no the other)(?: please| sir)?", t):
        r = other_one.next_one()
        return (r, None)

    # ── scenes: night / movie / morning, and ending one (Nov 9) ────────────────────
    import routines
    m = re.fullmatch(r"(?:turn on |start |go (?:to|into) |switch to |put (?:it|the pc|my pc) in )?(night|movie|morning) mode(?: on| please)?", t)
    if m:
        LAST = ("routine", {"action": "run", "name": m.group(1) + " mode"})
        return (routines.run(m.group(1) + " mode"), None)
    m = re.fullmatch(r"(?:end|stop|exit|leave|cancel|undo|turn off|switch off|get out of) (?:the )?([a-z ]+?) mode|"
                     r"(?:turn |switch )?(?:the )?(night|movie) mode off|(?:end|undo|cancel) (?:the |that )?scene", t)
    if m:
        nm = (m.group(1) or m.group(2) or "")
        if nm in ("night", "movie", "morning", "") or routines.scene_is(nm):
            return (routines.end_scene(nm), None)
        # anything else ("turn off airplane mode", "end quiet mode", "exit full screen mode") isn't a scene

    # ── power mode (Nov 9) ──────────────────────────────────────────────────────
    m = re.fullmatch(r"(?:turn on |switch to |go to |put (?:it|the pc|my pc) (?:in|on) |use |set (?:it |the pc )?to )?"
                     r"(max(?:imum)? performance|best performance|high performance|ultimate performance|performance|"
                     r"battery saver|power saver|power saving|energy saver|eco|best power efficiency|balanced)"
                     r"(?: power)? (?:mode|plan)(?: on| please)?", t)
    if m:
        r = dc.power_mode(m.group(1))
        if r.endswith(" on."):
            note_level("power")
        return (r, None)
    if re.fullmatch(r"(?:what|which) power (?:mode|plan)(?: (?:am i|is it|are we|is the pc|is my pc) (?:in|on))?|"
                    r"what(?:'s| is) (?:my |the )?power (?:mode|plan)", t):
        return (dc.power_mode("status"), None)

    # ── gaming: "how did I do today?", "tell the squad I'm on" (Nov 12) ──────────
    import gaming
    gaming.ASK_YES[0] = ask_yes                          # ("Send 'I'm on' to the squad?" -> "yes")
    quiz_on = False
    try:
        import quiz
        quiz_on = quiz.active()                          # ("how did I do?" after a quiz is about the quiz)
    except Exception:
        pass
    if not quiz_on and re.fullmatch(r"how (?:did|'d) i do (?:today|in fortnite(?: today)?)|how'?d i do (?:today|in fortnite)|"
                                    r"(?:what are |show me |what'?s )?my fortnite stats(?: today| for today)?|"
                                    r"(?:what are |show me |what'?s )?my stats (?:today|for today)|"
                                    r"how many (?:wins|kills|eliminations|elims) (?:did i get|do i have)(?: today| in fortnite)", t):
        LAST = ("gaming", {"action": "today"})
        r = gaming.how_did_i_do()
        return (r, r)
    if re.fullmatch(r"how long (?:have i (?:played|been playing)|did i play)(?: fortnite)?(?: today| for)?", t):
        r = gaming.gaming("time")
        return (r, r)
    m = re.fullmatch(r"(?:my|the) squad(?:'s| chat is| is)(?: chat)?(?: is)? (?:the )?(.{2,60}?)(?: chat| group| on discord)*|"
                     r"set (?:my|the) squad(?: chat)? to (?:the )?(.{2,60}?)(?: chat| group| on discord)*", t)
    if m:
        return (gaming.set_squad(to=m.group(1) or m.group(2)), None)
    if re.fullmatch(r"always tell (?:the|my) squad(?: when i (?:open|play|get on|start) fortnite)?|"
                    r"just tell (?:the|my) squad (?:every time|automatically)", t):
        return (gaming.set_squad(auto="always"), None)
    if re.fullmatch(r"(?:stop|don'?t|never) ask(?:ing)? (?:me )?about (?:the|my) squad|never tell (?:the|my) squad", t):
        return (gaming.set_squad(auto="never"), None)
    if re.fullmatch(r"ask (?:me )?(?:first |before you )?(?:before )?tell(?:ing)? (?:the|my) squad", t):
        return (gaming.set_squad(auto="ask"), None)
    m = re.fullmatch(r"(?:tell|text|message|let) (?:the|my) squad(?: know)?(?: that)?\s*(.*)", t)
    if m:
        said_raw = re.sub(r"^.*?\bsquad\b(?:\s+know)?(?:\s+that)?\s*", "", text.strip(), flags=re.I).strip(" .!")
        msg = "" if re.fullmatch(r"(?:i'?m|i am) (?:on|online|on now|getting on|hopping on)|i'?m here|", m.group(1) or "") \
            else said_raw
        LAST = ("gaming", {"action": "tell_squad", "message": msg})
        r = gaming.tell_squad(msg)
        return (r, r)
    if re.fullmatch(r"what(?:'s| is) in (?:the )?(?:fortnite )?(?:item )?shop(?: today)?|(?:show me |check )?(?:the )?"
                    r"(?:fortnite )?item shop(?: today)?|what(?:'s| is) in fortnite(?:'s)? shop(?: today)?", t):
        r = gaming.shop_today()
        return (r, r)
    m = re.fullmatch(r"(?:tell|let) me (?:know )?(?:when|if) (?:the )?(.{2,40}?) (?:is|comes|gets|shows up|goes) "
                     r"(?:back )?(?:in|into|in the) (?:the )?(?:fortnite )?(?:item )?shop|watch (?:the )?(?:fortnite )?shop for (.{2,40})", t)
    if m:
        return (gaming.shop_watch(m.group(1) or m.group(2)), None)
    m = re.fullmatch(r"stop watching (?:the )?(?:fortnite )?shop(?: for (.{2,40}))?", t)
    if m:
        return (gaming.shop_watch(m.group(1) or "", stop=True), None)
    if re.fullmatch(r"(?:is|are) (?:fortnite|the fortnite servers?|fortnite servers?|epic) (?:down|up|working|broken|offline)"
                    r"(?: right now)?|why (?:can'?t|won'?t) (?:i|fortnite) (?:connect|log in|load|get in)(?: to fortnite)?|"
                    r"(?:is it|is this) (?:my internet|epic)|fortnite (?:won'?t|isn'?t) (?:connecting|loading|working)", t):
        r = gaming.fortnite_status()
        return (r, r)
    # (not "remind me to stop at 11" or "stop playing at 11": those stay reminders / scheduled commands)
    m = re.fullmatch(r"(?:kick|boot) me off(?: (?:fortnite|the game|the pc|my pc))? at (.{1,12}?)( every night| tonight)?|"
                     r"(?:set )?(?:my )?bedtime (?:is |to |at )?(.{1,12}?)( every night| tonight)?", t)
    if m:
        at = m.group(1) or m.group(3)
        when = (m.group(2) or m.group(4) or "")
        if gaming._parse_clock(at):
            return (gaming.set_bedtime(at, nightly="every night" in when), None)
    if re.fullmatch(r"(?:no bedtime(?: tonight)?|cancel (?:my |the )?bedtime(?: reminders?)?|turn off (?:my |the )?bedtime(?: reminders?)?|"
                    r"stop (?:the )?bedtime reminders?)", t):
        return (gaming.set_bedtime(off=True), None)

    # ── birthdays: "Sam's birthday is March 3rd" (Nov 12) ──────────
    import birthdays
    birthdays.ASK_YES[0] = ask_yes

    def _case(name):                                     # (the name as they said it: "Sam", not "sam")
        m_ = re.search(r"\b" + re.escape(name) + r"\b", text, re.I)
        return m_.group(0) if m_ else name
    m = re.fullmatch(r"(?:remember (?:that )?)?(?:my |our )?(?!my\b|whose\b|who\b|what\b|when\b|which\b|is\b)([a-z][\w' -]{0,30}?)(?:'s| s)? "
                     r"birthday(?:'s| is)(?: on)? (.{3,25})", t)
    if m:
        raw = re.search(r"birthday(?:'s| is)(?: on)?\s+(.+)$", text.strip().rstrip(".!"), re.I)
        if raw and birthdays.parse_date(raw.group(1)):
            name = re.sub(r"^(?:my|our) ", "", m.group(1).strip())
            LAST = ("birthdays", {"action": "set"})
            return (birthdays.set_birthday(_case(name), raw.group(1)), None)
    m = re.fullmatch(r"when(?:'s| is) ([a-z][\w' -]{0,30}?)(?:'s| s) birthday", t)
    if m and m.group(1) not in ("my", "your", "his", "her", "their"):
        r = birthdays.when_is(_case(re.sub(r"^(?:my|our) ", "", m.group(1))))
        return (r, r)
    if re.fullmatch(r"(?:whose|who'?s|who has the) (?:birthday is )?(?:next|coming up|the next birthday)(?: birthday)?|"
                    r"(?:whose|who'?s) birthday is (?:next|coming up)|(?:when(?:'s| is) )?the next birthday|"
                    r"(?:are there )?any birthdays coming up", t):
        r = birthdays.next_up()
        return (r, r)
    if re.fullmatch(r"(?:list|read|tell me) (?:all )?(?:the |my )?birthdays|what birthdays do you (?:know|have)|"
                    r"(?:whose|which) birthdays do you know", t):
        r = birthdays.listing()
        return (r, r)
    m = re.fullmatch(r"(?:forget|delete|remove) ([a-z][\w' -]{0,30}?)(?:'s| s) birthday", t)
    if m:
        return (birthdays.forget(_case(re.sub(r"^(?:my|our) ", "", m.group(1)))), None)

    # ── weather heads-up on / off (Nov 12) ──────────
    m = re.fullmatch(r"(?:turn |switch )?(on|off) (?:the )?weather (?:alerts?|warnings?|heads ?-?ups?)|"
                     r"(?:turn |switch )?(?:the )?weather (?:alerts?|warnings?|heads ?-?ups?) (on|off)|"
                     r"(stop|start) (?:the |giving me )?weather (?:alerts?|warnings?|heads ?-?ups?)", t)
    if m:
        import weather_watch
        w = m.group(1) or m.group(2) or m.group(3)
        return (weather_watch.set_on(w in ("on", "start")), None)
    m = re.fullmatch(r"\W*(?:jarvis\W+)?my epic (?:games )?(?:name|username|user name|account|id) is\s+(.{2,40}?)\W*", text, re.I)
    if m:
        return (gaming.set_epic_name(m.group(1)), None)
    m = re.fullmatch(r"\W*(?:jarvis\W+)?(?:my )?fortnite (?:stats |api )?key is\s+(\S{20,})\W*", text, re.I)
    if m:
        return (gaming.set_stats_key(m.group(1)), None)

    # ── "what else?" after the short morning greeting (Nov 11) ───────────────────
    if re.fullmatch(r"(?:and |so )?(?:what else|anything else|what else is there|what else is (?:new|going on)|"
                    r"what(?:'s| is) the rest|tell me the rest)(?: today)?(?: sir)?", t):
        import daily
        if daily.REST:
            r = daily.rest_line()
            if r:
                return (r, r)

    # ── the tour (Nov 23) ──
    if re.fullmatch(r"(?:can you |please )?(?:show me around|give me (?:a|the) tour|(?:start|take|do|run|show me) (?:the|a|"
                    r"your) tour|tour me|show me how (?:you work|to use you|jarvis works))(?: please| again)?", t):
        import tour
        r = tour.start_from_anywhere()
        return (r, r)

    # ── the talk / typing keys (Nov 23: "make F9 my talk key", "hold to talk off") ──
    if re.search(r"\b(?:key|keys|keybinds?|button|hotkeys?|shortcuts?|bind)\b|hold(?:ing)? to talk", t):
        import hotkeys
        r = hotkeys.voice_command(t)
        if r:
            return (r, r)

    # ── the clip key: numpad . (Nov 10) ─────────────────────────────────────────
    m = re.fullmatch(r"(?:turn|switch|put) (on|off) (?:the |my )?(?:clip|clipping) (?:key|button|hotkey|shortcut|bind|toggle)|"
                     r"(?:turn|switch) (?:the |my )?(?:clip|clipping) (?:key|button|hotkey|shortcut|bind|toggle) (on|off)|"
                     r"(enable|disable) (?:the |my )?(?:clip|clipping) (?:key|button|hotkey|shortcut|bind|toggle)", t)
    if m:
        import hotkeys
        w = next(g for g in m.groups() if g)
        r = hotkeys.set_clip_key(w in ("on", "enable"))
        return (r, None)
    m = re.fullmatch(r"(?:make|set|change|use|bind) (?:the |my )?(?:clip|clipping) (?:key|button|hotkey|bind)(?: to)? (.+)|"
                     r"(?:make|set|use|bind) (.+?) (?:as |to be |for )?(?:the |my )?(?:clip|clipping) (?:key|button|hotkey|bind)", t)
    if m:
        import hotkeys
        return (hotkeys.choose_clip_key(m.group(1) or m.group(2)), None)
    m = re.fullmatch(r"(?:turn|switch) (on|off) (?:the )?(?:clipping|clips|clip recorder|recording clips)|"
                     r"(?:turn|switch) (?:the )?(?:clipping|clip recorder) (on|off)|(enable|disable) (?:the )?(?:clipping|clip recorder)|"
                     r"(stop|start) clipping(?: again)?|clipping (on|off)", t)
    if m:
        from actions import clips as _cl2
        w = next(g for g in m.groups() if g)
        return (_cl2.set_enabled(w in ("on", "enable", "start")), None)

    # ── your clips (Nov 9) ──────────────────────────────────────────────────────
    from actions import clips as _cl
    _cl.ASK[0] = ask_yes
    m = re.fullmatch(r"(?:open|play|show me|watch|pull up) (?:my |the |that )?(last|latest|newest|most recent|previous|"
                     r"other)? ?clip(?: (?:i|you) (?:just )?(?:made|saved|took))?|(?:open|play|show me) the clip before that", t)
    if m:
        w = "previous" if "before that" in t or (m.group(1) or "") in ("previous", "other") else \
            "that" if "that clip" in t else "last"
        return (_cl.clip_files("open", w), None)
    if re.fullmatch(r"(?:show me|open|pull up|where are) (?:all )?(?:my |the )?clips(?: folder)?|(?:open|show me) (?:my |the )?clip folder", t):
        return (_cl.clip_files("show"), None)
    if re.fullmatch(r"how many clips (?:do i have|have i (?:got|made|saved))|list (?:my |the )?clips|what clips do i have", t):
        return (_cl.clip_files("list"), None)
    m = re.fullmatch(r"(?:delete|remove|trash|get rid of|bin) (?:that|this|the last|my last|the latest|the) clip", t)
    if m:
        r = _cl.clip_files("delete", "that" if re.search(r"\b(?:that|this)\b", t) else "last")
        return (r, r)
    m = re.fullmatch(r"(?:rename|call|name) (?:that|this|the last|my last) clip(?: to| as)? (.{2,60})", t)
    if m:
        return (_cl.clip_files("rename", "that" if re.search(r"\b(?:that|this)\b", t) else "last", name=m.group(1)), None)

    # ── volume ───────────────────────────────────────────────────────────────
    if re.fullmatch(r"(mute)( (the )?(volume|sound|audio|pc|computer|it))?", t):
        return (dc.volume("mute"), None)
    if re.fullmatch(r"(unmute)( (the )?(volume|sound|audio|pc|computer|it))?", t):
        return (dc.volume("unmute"), None)
    m = re.fullmatch(r"(?:set |turn )?(?:the )?volume (?:to |at )?(\d{1,3})(?: ?%| percent)?|volume (\d{1,3})", t)
    if m:
        note_level("volume")
    if m:
        return (dc.volume("set", int(m.group(1) or m.group(2))), None)
    _bit = r"( a (little|bit|little bit|tad|touch)( more)?| some| more)?"
    _what = r"( (it|this|the|my) ?(volume|music|sound|song|audio|spotify)?| the (volume|music|sound))?"
    if re.fullmatch(rf"turn(ed)?{_what} up{_bit}|turn(ed)? up{_what}{_bit}|volume up{_bit}|(a (little|bit) )?louder( please)?|"
                    rf"turn(ed)? on (my|the) music a (little|bit|little bit)|crank it( up)?|make it louder", t):
        if _it_means_brightness(t):
            LAST = ("brightness", {"change": 10})
            note_level("brightness")
            return (dc.brightness(change=10), None)
        if _it_means_app(t):
            import quick_tools
            r = quick_tools.app_volume(app=LEVEL[0][4:], action="up")
            note_level("app:" + quick_tools.LAST_KEY[0] if quick_tools.LAST_KEY[0] else LEVEL[0])
            return (r, None)
        note_level("volume")
        return (dc.volume("up", 10), None)
    if re.fullmatch(rf"turn(ed)?{_what} down{_bit}|turn(ed)? down{_what}{_bit}|volume down{_bit}|(a (little|bit) )?quieter|"
                    rf"lower( the| my)? (volume|music|sound){_bit}|make it quieter", t):
        if _it_means_brightness(t):
            LAST = ("brightness", {"change": -10})
            note_level("brightness")
            return (dc.brightness(change=-10), None)
        if _it_means_app(t):
            import quick_tools
            r = quick_tools.app_volume(app=LEVEL[0][4:], action="down")
            note_level("app:" + quick_tools.LAST_KEY[0] if quick_tools.LAST_KEY[0] else LEVEL[0])
            return (r, None)
        note_level("volume")
        return (dc.volume("down", 10), None)

    # ── smart home (any connected lights) ────────────────────────────────────────────
    sh = _smart_home(t)
    if sh is not None:
        return sh

    # ── calendar ─────────────────────────────────────────────────────────────
    m = re.fullmatch(r"(?:what(?:'s| is| do i have)|anything|do i have anything|what have i got)\s+(?:on\s+)?"
                     r"(?:(?:on |in )?(?:my )?(?:calendar|schedule|agenda)\s*)?(?:for\s+)?"
                     r"(today|tonight|tomorrow|this week|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
                     r"(?: on my (?:calendar|schedule))?", t) or \
        re.fullmatch(r"(?:what(?:'s| is) )?(?:on )?my (?:calendar|schedule|agenda)(?: (today|tomorrow|this week))?", t)
    if m and _have("google"):
        from actions import gcal
        day = (m.group(1) or "today").replace("tonight", "today")
        LAST = ("calendar", {"action": "list", "day": day})
        r = gcal.calendar("list", day=day)
        return (r, r)
    if re.fullmatch(r"what(?:'s| is) next on my (?:calendar|schedule)|(?:when|what)(?:'s| is) my next "
                    r"(?:event|meeting|thing|appointment|class)", t) \
            and _have("google"):
        from actions import gcal
        LAST = ("calendar", {"action": "next"})
        r = gcal.calendar("next")
        return (r, r)
    m = re.fullmatch(r"(?:add|put|schedule)\s+(.+?)\s+(?:to|on|in)\s+(?:my\s+)?(?:calendar|schedule)", t)
    if m and _have("google"):
        from actions import gcal
        LAST = ("calendar", {"action": "add", "text": m.group(1)})
        r = gcal.calendar("add", text=m.group(1))
        return (r, r)
    if re.fullmatch(r"(?:open |show )?(?:connect|link) (?:my )?accounts?(?: window)?|open (?:the )?connect accounts(?: window)?", t):
        from actions import pc_files
        LAST = ("open_connect_accounts", {})
        r = pc_files.open_connect_accounts()
        return (r, r)

    # ── Bluetooth headphones / speakers ──────────────────────────────────────
    m = re.fullmatch(r"(disconnect (?:and|then|&) reconnect|reconnect|re-connect|disconnect|connect)\s+(?:to\s+)?"
                     r"(?:my\s+|the\s+)?(.+?)(?:\s+(?:from|to|on|with|via)\s+(?:the\s+)?bluetooth)?"
                     r"(?:\s+(?:again|please|now|for me))*", t)
    if m and not re.search(r"\b(accounts?|wifi|wi-fi|internet|vpn|server|google|spotify|discord|steam)\b", m.group(2)):
        from actions import bluetooth
        try:
            dn = bluetooth._find(m.group(2), bluetooth.devices())
        except Exception:
            dn = None
        if dn:
            verb = m.group(1)
            action = "reconnect" if ("re" in verb.replace("disconnect", "")) else verb
            LAST = ("bluetooth", {"action": action, "device": dn})
            r = bluetooth.bluetooth(action=action, device=dn)
            return (r, r)

    # ── Spotify ──────────────────────────────────────────────────────────────
    # Opening Spotify is automatic (the moment you say "Spotify"); WHAT to play is the AI's job.
    if re.fullmatch(r"(?:open|launch|start|pull up|boot up) (?:up )?(?:the |my )?spotify(?: app)?", t):
        LAST = ("open_spotify", {})
        return (open_spotify_now(), None)

    # ── apps ─────────────────────────────────────────────────────────────────
    m = re.fullmatch(r"(?:open|launch|start|run|boot up|pull up|load) (?:up )?(?:the )?(roblox(?: player| studio)?)(?: app)?", t)
    if m:
        # Roblox doesn't open reliably the normal way: its installer updates and launches it.
        from actions import pc_files
        app = m.group(1) if m.group(1) != "roblox" else "roblox player"
        if pc_files._find_installer(app):
            LAST = ("run_installer", {"app": app})
            return (pc_files.run_installer(app), None)
    m = re.fullmatch(r"(?:open|launch|start|run|boot up|pull up) (?:up )?(?:the |my )?(.+?)(?: app| application)?", t)
    if m and (len(m.group(1)) < 3 or m.group(1) in ("up", "it", "this", "that", "something", "some", "anything",
                                                       "them", "one", "a", "an", "the", "for me", "please")):
        m = None                             # "open up" with no app name (cut off): not an app called "up"
    if m and not re.search(r"\.(com|net|org|io)\b|website|site|folder|file|tab|link|settings? for", t):
        name = m.group(1)
        try:                                     # a name you taught him ("fruits" = Blox Fruits)
            import brain
            taught = brain.alias_for(name)
        except Exception:
            taught = ""
        if taught and "roblox" not in t:
            from actions import roblox_games
            if roblox_games.pc_app(name) and ("roblox" in taught.lower() or
                                              taught.lower() in {v.lower() for v in roblox_games._load_cache().values()}):
                taught = ""                      # a game on this PC beats a saved Roblox pick (Dec 2: a PC game)
        if taught:
            from actions import roblox_games
            if taught.lower() in {v.lower() for v in roblox_games._load_cache().values()}:
                LAST = ("roblox_game", {"action": "launch", "game": taught})
                r = roblox_games.roblox_game(action="launch", game=taught)
                return (r, r)
            name = taught
        try:
            if not dc.knows(name):                   # b345: nothing called that here: the AI works out what was meant
                print(f"[Quick] 'open {name}': no app, page or site by that name — asking the AI")
                return None
        except Exception as e:
            print(f"[Quick] knows: {e}")
        LAST = ("open_app", {"app_name": name})
        r, later = _soon(lambda: dc.open_app(app_name=name), None)
        if later:                            # launching (a Steam game takes a few seconds): answer now
            return (f"Opening {name} (finishing in the background).", None)
        if any(f in r.lower() for f in _FAIL):
            return None                      # let the AI figure out what was meant
        return (r, None)
    cl = re.fullmatch(r"clothes? (?:on |out of |down |up )?(?:the )?(.+?)(?: app)?", t)   # "clothes on crunchyroll"
    if cl and _open_now(cl.group(1)):                    # = "close Crunchyroll", when it's open (Nov 7)
        t = f"close {cl.group(1)}"
    m = re.fullmatch(r"(?:close|quit|exit|kill|shut) (?:down )?(?:the )?(.+?)(?: app| application)?", t)
    if m and m.group(1) not in ("it", "this", "that", "everything", "all", "pc", "computer", "laptop",
                                 "windows", "jarvis", "yourself", "the pc", "the computer") \
            and not _ABOUT_HIM.search(m.group(1)):     # "shut down Jarvis" / "close your app" is him, not an app
        app = _INSIST.sub("", m.group(1)).strip() or m.group(1)
        r = _careful("close", app, bool(_INSIST.search(t)))   # (force-closing is only "nuke" / "end task on" / "force close")
        return (r, None if r.lower().startswith("closed") else r)
    return None
