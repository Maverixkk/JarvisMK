"""WHICH BROWSER — one place every link Jarvis opens goes through (Nov 7, a friend's report: "it keeps using the
wrong browser even when he said don't use that one").

Before: YouTube Music always opened in Chrome if it was installed, everything else in Windows' default browser, and
"don't use that one" had nothing to change, so he said okay and kept doing it.

Now:
- "use Brave" / "open things in Firefox" -> that browser for everything (saved: config "browser").
- "don't use Chrome" / "not that browser" (right after he opened one) -> never that one again (saved:
  "browser_avoid"); the default browser is used unless it's the one turned down, then the next installed one.
- Nothing said -> Windows' default browser, same as always.
"""
import json
import os
import re
import subprocess
import threading
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
_lock = threading.Lock()
LAST = [""]                                          # the browser the last link went to ("not that one")
_LAST_AT = [0.0]


def just_opened(within: float = 600) -> bool:
    """A link went to a browser in the last few minutes (so "don't use that one" means the browser)."""
    import time
    return bool(LAST[0]) and time.time() - _LAST_AT[0] < within

# name -> (words that mean it, where it installs, Chromium-based = can open an app window)
KNOWN = {
    "Opera GX": ((r"opera ?gx", r"\bgx\b"), (r"%LOCALAPPDATA%\Programs\Opera GX\opera.exe",
                                             r"%LOCALAPPDATA%\Programs\Opera GX\launcher.exe"), True),
    "Opera": ((r"\bopera\b(?! ?gx)",), (r"%LOCALAPPDATA%\Programs\Opera\opera.exe",
                                        r"%LOCALAPPDATA%\Programs\Opera\launcher.exe",
                                        r"%ProgramFiles%\Opera\opera.exe"), True),
    "Chrome": ((r"\bchrome\b", r"google chrome", r"\bgoogle\b(?= browser)"),
               (r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"), True),
    "Edge": ((r"\bedge\b", r"microsoft edge"), (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                                              r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"), True),
    "Brave": ((r"\bbrave\b",), (r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
                                r"%ProgramFiles(x86)%\BraveSoftware\Brave-Browser\Application\brave.exe",
                                r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"), True),
    "Vivaldi": ((r"\bvivaldi\b",), (r"%LOCALAPPDATA%\Vivaldi\Application\vivaldi.exe",
                                    r"%ProgramFiles%\Vivaldi\Application\vivaldi.exe"), True),
    "Firefox": ((r"fire ?fox", r"\bmozilla\b"), (r"%ProgramFiles%\Mozilla Firefox\firefox.exe",
                                                r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe"), False),
}
_PROG = (("operagx", "Opera GX"), ("opera gx", "Opera GX"), ("opera", "Opera"), ("chrome", "Chrome"),
         ("brave", "Brave"), ("vivaldi", "Vivaldi"), ("firefox", "Firefox"), ("msedge", "Edge"), ("edge", "Edge"))


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(**kv):
    with _lock:
        d = _cfg()
        for k, v in kv.items():
            if v is None:
                d.pop(k, None)
            else:
                d[k] = v
        try:
            CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
        except Exception as e:
            print(f"[Browser] couldn't save the browser choice: {e}")


def name_of(text: str) -> str:
    """'brave' / 'google chrome' / 'opera gx' -> the browser's name, or ''."""
    t = (text or "").lower()
    for name, (words, _paths, _c) in KNOWN.items():
        if any(re.search(w, t) for w in words):
            return name
    return ""


def exe_of(name: str) -> str:
    for p in (KNOWN.get(name) or ((), (), False))[1]:
        p = os.path.expandvars(p)
        if "%" not in p and Path(p).exists():
            return p
    return ""


def installed() -> list:
    return [n for n in KNOWN if exe_of(n)]


def default_name() -> str:
    """Windows' default browser ('Edge' when none was ever picked)."""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice")
        prog = str(winreg.QueryValueEx(k, "ProgId")[0]).lower()
    except Exception:
        prog = ""
    for key, name in _PROG:
        if key in prog:
            return name
    return "Edge"


def avoided() -> list:
    a = _cfg().get("browser_avoid") or []
    return [x for x in a if x in KNOWN] if isinstance(a, list) else []


def preferred() -> str:
    """The browser links go to: the one they picked, else the default unless they turned it down, else the next
    installed one they haven't turned down. '' = leave it to Windows."""
    pick = _cfg().get("browser") or ""
    if pick in KNOWN and exe_of(pick):
        return pick
    bad = set(avoided())
    d = default_name()
    if d not in bad:
        return d
    for n in [x for x in installed() if x not in bad]:
        return n
    return ""


def is_chromium(name: str) -> bool:
    return bool((KNOWN.get(name) or ((), (), False))[2])


_APP_OK = {"Chrome", "Edge", "Brave", "Vivaldi"}     # take --app (a small window of its own); Opera / Firefox: a tab


def open_url(url: str, app: bool = False) -> str:
    """Open a link in their browser. app=True: its own small window (Chrome, Edge, Brave, Vivaldi; others a tab).
    Returns the browser's name."""
    name = preferred()
    exe = exe_of(name) if name else ""
    LAST[0] = name or default_name()
    _LAST_AT[0] = __import__("time").time()
    try:
        if exe:
            if app and name in _APP_OK:
                subprocess.Popen([exe, f"--app={url}", "--autoplay-policy=no-user-gesture-required"], close_fds=True)
            else:
                subprocess.Popen([exe, url], close_fds=True)
            return name
    except Exception as e:
        print(f"[Browser] couldn't start {name}: {e}")
    webbrowser.open(url)
    return LAST[0]


def set_browser(use: str = "", avoid: str = "", **_) -> str:
    """'use Brave' / 'don't use Chrome' / 'not that one' (avoid='that') / 'use the default again' (use='default')."""
    use, avoid = (use or "").strip(), (avoid or "").strip()
    if use.lower() in ("default", "normal", "reset", "any"):
        _save(browser=None, browser_avoid=None)
        return f"Back to your default browser, {default_name()}."
    if avoid:
        bad = LAST[0] if re.fullmatch(r"(?:that|this|it|that one|this one|that browser|this browser|last|the last one)", avoid.lower()) \
            else name_of(avoid)
        if not bad:
            return f"Which browser shouldn't I use? You have {', '.join(installed()) or 'none I can find'}."
        a = [x for x in avoided() if x != bad] + [bad]
        pick = _cfg().get("browser")
        _save(browser_avoid=a, browser=None if pick == bad else pick)
        now = preferred()
        return (f"No more {bad}. Links open in {now} now." if now else
                f"No more {bad}. I can't find another browser, so Windows will pick.")
    name = name_of(use)
    if not name:
        return f"Which browser? You have {', '.join(installed()) or 'none I can find'}."
    if not exe_of(name):
        return f"I can't find {name} on this PC. You have {', '.join(installed()) or 'none I can find'}."
    _save(browser=name, browser_avoid=[x for x in avoided() if x != name] or None)
    return f"Done. Everything opens in {name} now."


TOOLS = {"set_browser": set_browser}
DECLARATIONS = [
    {"name": "set_browser",
     "description": "Which web browser Jarvis opens links, sites, YouTube and YouTube Music in. Call it whenever "
                    "they say which browser to use or not to use ('use Brave', 'open it in Firefox', 'don't use "
                    "Chrome', 'not that browser' right after you opened something = avoid 'that'). Saved for good.",
     "parameters": {"type": "object", "properties": {
         "use": {"type": "string", "description": "The browser to use, or 'default' to go back to Windows' default"},
         "avoid": {"type": "string", "description": "A browser never to use, or 'that' for the one just used"}}}},
]
