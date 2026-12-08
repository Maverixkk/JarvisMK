"""Direct PC control: no mouse movement and no typing into the Start menu.

Apps launch straight from the Start-menu index, volume goes through the Windows
audio API, windows are moved with Win32 calls, etc. These replace Mark XXXV's
pyautogui-based open_app / computer_settings / computer_control tools.
"""
import ctypes
import datetime
import difflib
import json
import re
import os
import subprocess
import time
import webbrowser
import winreg
from pathlib import Path

import psutil

from actions.winutil import procs          # (Process, own info dict): never the shared, overwritten p.info

_NO_WINDOW = 0x08000000
_start_apps: dict[str, str] = {}
_start_names: dict[str, str] = {}      # lowercase -> name as Windows shows it

ALIASES = {
    "notepad": "notepad.exe", "task manager": "taskmgr.exe", "command prompt": "cmd.exe",
    "cmd": "cmd.exe", "file explorer": "explorer.exe", "explorer": "explorer.exe",
    "settings": "ms-settings:", "calculator": "calc.exe", "paint": "mspaint.exe",
    "control panel": "control.exe", "spotify": "spotify:", "steam": "steam:",
    "tiktok": "https://www.tiktok.com", "youtube": "https://www.youtube.com", "twitch": "https://www.twitch.tv",
}

# Dec 6 (b345, "pull up my storage settings" -> "I couldn't find an app called 'storage settings'" + "it closed right
# after starting"): Windows settings pages and built-in system tools aren't apps in the Start menu. Opened directly.
SETTINGS_PAGES = {
    "storage": "storagesense", "disk space": "storagesense", "storage sense": "storagesense",
    "display": "display", "screen": "display", "resolution": "display", "monitor": "display",
    "graphics": "display-advancedgraphics", "night light": "nightlight", "hdr": "display-advanced",
    "sound": "sound", "audio": "sound", "volume": "apps-volume", "volume mixer": "apps-volume",
    "sound devices": "sound-devices", "microphone": "privacy-microphone", "mic": "privacy-microphone",
    "camera": "privacy-webcam", "webcam": "privacy-webcam",
    "bluetooth": "bluetooth", "devices": "bluetooth", "printers": "printers", "mouse": "mousetouchpad",
    "touchpad": "devices-touchpad", "keyboard": "typing", "typing": "typing", "pen": "pen", "usb": "usb",
    "autoplay": "autoplay", "wifi": "network-wifi", "wi-fi": "network-wifi", "wi fi": "network-wifi",
    "network": "network", "internet": "network", "ethernet": "network-ethernet", "vpn": "network-vpn",
    "proxy": "network-proxy", "hotspot": "network-mobilehotspot", "airplane mode": "network-airplanemode",
    "data usage": "datausage", "notifications": "notifications", "focus": "quiethours", "focus assist": "quiethours",
    "do not disturb": "quiethours", "power": "powersleep", "sleep": "powersleep", "battery": "batterysaver",
    "power and sleep": "powersleep", "multitasking": "multitasking", "clipboard": "clipboard",
    "about": "about", "pc info": "about", "system": "about", "remote desktop": "remotedesktop",
    "personalization": "personalization", "background": "personalization-background",
    "wallpaper": "personalization-background", "colors": "colors", "colours": "colors", "dark mode": "colors",
    "themes": "themes", "lock screen": "lockscreen", "start": "personalization-start", "start menu": "personalization-start",
    "taskbar": "taskbar", "fonts": "fonts",
    "apps": "appsfeatures", "installed apps": "appsfeatures", "apps and features": "appsfeatures",
    "default apps": "defaultapps", "startup": "startupapps", "startup apps": "startupapps",
    "optional features": "optionalfeatures", "video playback": "videoplayback",
    "accounts": "yourinfo", "your info": "yourinfo", "sign in": "signinoptions", "sign-in": "signinoptions",
    "sign in options": "signinoptions", "email": "emailandaccounts", "family": "family-group",
    "date and time": "dateandtime", "date": "dateandtime", "time": "dateandtime", "clock": "dateandtime",
    "time zone": "dateandtime", "language": "regionlanguage", "region": "regionformatting",
    "speech": "speech", "gaming": "gaming-gamebar", "game bar": "gaming-gamebar", "game mode": "gaming-gamemode",
    "captures": "gaming-gamedvr", "game dvr": "gaming-gamedvr",
    "accessibility": "easeofaccess", "ease of access": "easeofaccess", "narrator": "easeofaccess-narrator",
    "magnifier": "easeofaccess-magnifier", "text size": "easeofaccess-display", "mouse pointer": "easeofaccess-mousepointer",
    "contrast": "easeofaccess-highcontrast", "captions": "easeofaccess-closedcaptioning",
    "privacy": "privacy", "location": "privacy-location", "permissions": "privacy",
    "windows update": "windowsupdate", "update": "windowsupdate", "updates": "windowsupdate",
    "security": "windowsdefender", "windows security": "windowsdefender", "virus": "windowsdefender",
    "recovery": "recovery", "backup": "backup", "activation": "activation", "troubleshoot": "troubleshoot",
    "developers": "developers", "for developers": "developers",
}
SYSTEM_TOOLS = {
    "device manager": "devmgmt.msc", "disk management": "diskmgmt.msc", "services": "services.msc",
    "event viewer": "eventvwr.msc", "task scheduler": "taskschd.msc", "computer management": "compmgmt.msc",
    "registry editor": "regedit.exe", "regedit": "regedit.exe", "system information": "msinfo32.exe",
    "system info": "msinfo32.exe", "resource monitor": "resmon.exe", "performance monitor": "perfmon.exe",
    "disk cleanup": "cleanmgr.exe", "defragment": "dfrgui.exe", "defrag": "dfrgui.exe",
    "sound control panel": "mmsys.cpl", "old sound settings": "mmsys.cpl", "playback devices": "mmsys.cpl",
    "recording devices": "mmsys.cpl", "network connections": "ncpa.cpl", "network adapters": "ncpa.cpl",
    "programs and features": "appwiz.cpl", "uninstall a program": "appwiz.cpl", "power options": "powercfg.cpl",
    "mouse properties": "main.cpl", "system properties": "sysdm.cpl", "environment variables": "sysdm.cpl",
    "internet options": "inetcpl.cpl", "firewall": "firewall.cpl", "user accounts": "netplwiz.exe",
    "recycle bin": "shell:RecycleBinFolder", "this pc": "shell:MyComputerFolder", "my computer": "shell:MyComputerFolder",
    "startup folder": "shell:startup", "fonts folder": "shell:Fonts", "snipping tool": "ms-screenclip:",
    "character map": "charmap.exe", "on-screen keyboard": "osk.exe", "on screen keyboard": "osk.exe",
    "windows terminal": "wt.exe", "terminal": "wt.exe", "powershell": "powershell.exe",
    "dxdiag": "dxdiag.exe", "directx diagnostic": "dxdiag.exe", "system configuration": "msconfig.exe",
    "msconfig": "msconfig.exe", "steps recorder": "psr.exe", "remote desktop connection": "mstsc.exe",
}
# Dec 6 (b346, "anything else that he should just be able to open?" -> "Yes, add all"): built-in Windows apps, the
# panels Windows opens with a shortcut, Steam / Spotify pages, browser pages, pages on sites he uses, and folders.
SYSTEM_TOOLS.update({
    "microsoft store": "ms-windows-store:", "windows store": "ms-windows-store:", "store": "ms-windows-store:",
    "xbox": "xbox:", "xbox app": "xbox:", "clock": "ms-clock:", "alarms": "ms-clock:", "alarms and clock": "ms-clock:",
    "stopwatch": "ms-clock:", "calendar": "outlookcal:", "mail": "outlookmail:", "photos": "ms-photos:",
    "camera": "microsoft.windows.camera:", "camera app": "microsoft.windows.camera:", "phone link": "ms-phone:",
    "your phone": "ms-phone:", "get help": "ms-contact-support:", "feedback hub": "feedback-hub:",
    "volume mixer": "sndvol.exe", "sound mixer": "sndvol.exe", "app volumes": "sndvol.exe",
    # panels (a Windows shortcut, pressed for them)
    "notification center": "keys:win+n", "notification centre": "keys:win+n", "notifications panel": "keys:win+n",
    "action center": "keys:win+a", "quick settings": "keys:win+a", "clipboard history": "keys:win+v",
    "emoji panel": "keys:win+.", "emoji picker": "keys:win+.", "emojis": "keys:win+.", "task view": "keys:win+tab",
    "windows search": "keys:win+s", "search": "keys:win+s",
    # Steam / Spotify pages
    "steam downloads": "steam://open/downloads", "steam library": "steam://open/games", "my steam library":
    "steam://open/games", "steam friends": "steam://open/friends", "steam store": "steam://store",
    "steam settings": "steam://open/settings", "steam game library": "steam://open/games",
    "liked songs": "spotify:collection:tracks", "my liked songs": "spotify:collection:tracks",
    "spotify liked songs": "spotify:collection:tracks",
    # browser pages (in their own browser)
    "browser settings": "browser:settings", "opera settings": "browser:settings", "opera gx settings": "browser:settings",
    "extensions": "browser:extensions", "browser extensions": "browser:extensions", "opera extensions": "browser:extensions",
    "bookmarks": "browser:bookmarks", "browser bookmarks": "browser:bookmarks", "saved passwords": "browser:settings/passwords",
    "passwords page": "browser:settings/passwords", "browser passwords": "browser:settings/passwords",
    # pages on sites
    "youtube history": "https://www.youtube.com/feed/history", "my youtube history": "https://www.youtube.com/feed/history",
    "youtube subscriptions": "https://www.youtube.com/feed/subscriptions", "subscriptions":
    "https://www.youtube.com/feed/subscriptions", "watch later": "https://www.youtube.com/playlist?list=WL",
    "youtube watch later": "https://www.youtube.com/playlist?list=WL", "liked videos": "https://www.youtube.com/playlist?list=LL",
    "creator dashboard": "https://create.roblox.com/dashboard/creations", "roblox creator dashboard":
    "https://create.roblox.com/dashboard/creations", "creator hub": "https://create.roblox.com/dashboard/creations",
    "roblox creations": "https://create.roblox.com/dashboard/creations", "gmail": "https://mail.google.com",
    "my email": "https://mail.google.com", "google drive": "https://drive.google.com", "my drive": "https://drive.google.com",
})

_LOCAL = os.environ.get("LOCALAPPDATA", "")
FOLDERS = {
    "appdata": os.environ.get("APPDATA", ""), "app data": os.environ.get("APPDATA", ""), "roaming": os.environ.get("APPDATA", ""),
    "local appdata": _LOCAL, "local app data": _LOCAL, "temp": os.environ.get("TEMP", ""), "temp files": os.environ.get("TEMP", ""),
    "screenshots": str(Path.home() / "Pictures" / "Screenshots"), "captures": str(Path.home() / "Videos" / "Captures"),
    "xbox captures": str(Path.home() / "Videos" / "Captures"),         # ("clips" = his own clip folder: clips.py)
    "program files": os.environ.get("ProgramFiles", r"C:\Program Files"),
    "program files x86": os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    "recent files": "shell:recent", "recent": "shell:recent", "startup": "shell:startup",
    "roblox": os.path.join(_LOCAL, "Roblox") if _LOCAL else "", "roblox files": os.path.join(_LOCAL, "Roblox") if _LOCAL else "",
    "jarvis": str(Path(__file__).resolve().parent.parent), "jarvis files": str(Path(__file__).resolve().parent.parent),
}


def _steam_games_folder() -> str:
    try:
        from actions import steam_games
        root = steam_games.steam_dir()
        if root:
            libs = [p / "common" for p in steam_games._libraries(root) if (p / "common").exists()]
            return str(libs[0]) if libs else ""
    except Exception:
        pass
    return ""


def folder_for(name: str) -> str:
    """b346: a named folder ('my screenshots folder', 'steam games folder') -> its path ('' if unknown / not here)."""
    k = re.sub(r"[^\w\s]", " ", (name or "").lower())
    k = re.sub(r"^(?:my|the|open|windows)\s+", "", " ".join(k.split()))
    k = re.sub(r"\s+(?:folder|directory|dir)$", "", k).strip()
    if k in ("steam games", "steam", "steam common", "steamapps", "steam library folder", "steam games library"):
        return _steam_games_folder() if "folder" in (name or "").lower() or k != "steam" else ""
    p = FOLDERS.get(k, "")
    if not p or k in ("roblox", "jarvis", "startup", "recent", "clips") and "folder" not in (name or "").lower() \
            and "files" not in k:
        return ""                                       # ("open roblox" is the game; "roblox folder" is the folder)
    return p if p.startswith("shell:") or os.path.isdir(p) else ""


_SETTINGS_WORDS = re.compile(r"^(?:my |the |windows |pc |computer )*(.+?)(?:\s+(?:settings?|options|page|panel|"
                             r"menu|preferences))+$|^(?:settings?|options)\s+(?:for|on)\s+(?:my |the )?(.+)$", re.I)


def system_page(name: str) -> tuple[str, str] | None:
    """(what to open, what to call it) for a Windows settings page or built-in system tool, else None.
    'storage settings' -> ('ms-settings:storagesense', 'Storage settings'); 'device manager' -> ('devmgmt.msc', …)."""
    k = re.sub(r"[^\w\s-]", "", (name or "").lower()).strip()
    k = re.sub(r"^(?:my|the|windows)\s+", "", k).strip()
    if k in SYSTEM_TOOLS:
        return SYSTEM_TOOLS[k], k[:1].upper() + k[1:]
    f = folder_for(name)                                # (b346: AppData, Screenshots, the Steam games folder…)
    if f:
        label = re.sub(r"\s+(?:folder|directory)$", "", k)
        return f, f"your {label} folder"
    m = _SETTINGS_WORDS.match(k)
    page = (m.group(1) or m.group(2) or "").strip() if m else ""
    page = re.sub(r"^(?:my |the |windows |pc |computer )+", "", page).strip()
    if page in SETTINGS_PAGES:
        return f"ms-settings:{SETTINGS_PAGES[page]}", f"{page[:1].upper() + page[1:]} settings"
    if page in SYSTEM_TOOLS:
        return SYSTEM_TOOLS[page], page[:1].upper() + page[1:]
    if k in ("settings", "windows settings", "pc settings"):
        return "ms-settings:", "Settings"
    return None


def knows(name: str) -> bool:
    """b345: is there anything on this PC this name could open (an app, shortcut, Steam / Epic game, known exe, alias,
    settings page, a site they use)? Checked BEFORE launching, so an unknown name goes to the AI to work out
    instead of 'I couldn't find an app called…' plus 'it closed right after starting'."""
    key = (name or "").lower().strip()
    if not key:
        return False
    if system_page(key) or key in ALIASES:
        return True
    try:
        if not _start_apps:
            index_apps()
        if _best(key, _start_apps) or _best(key, _start_menu_shortcuts()) or epic_match(key)[0]:
            return True
    except Exception:
        return True                                      # (unsure: let open_app try, as before)
    if any(k == key or (len(key) > 3 and key in k) or k in key for k in _KNOWN_EXES):
        return True
    try:
        from actions import steam_games
        if steam_games._find(name, steam_games.installed_games()):
            return True
    except Exception:
        pass
    try:
        return bool(_site_for(name))
    except Exception:
        return False


_PANEL_VK = {"win": 0x5B, "n": 0x4E, "a": 0x41, "v": 0x56, ".": 0xBE, "tab": 0x09, "s": 0x53}


def _browser_page(path: str):
    """b346: 'settings' / 'extensions' / 'bookmarks' in THEIR browser (opera://settings in Opera GX)."""
    try:
        import browsers
        b = browsers.preferred() or browsers.default_name()
    except Exception:
        b = "Edge"
    scheme, exe = {"Opera GX": ("opera", "opera"), "Opera": ("opera", "opera"), "Chrome": ("chrome", "chrome"),
                   "Brave": ("brave", "brave"), "Firefox": ("about", "firefox"),
                   "Edge": ("edge", "msedge")}.get(b, ("edge", "msedge"))
    if scheme == "about":
        path = {"settings": "preferences", "extensions": "addons", "bookmarks": "library",
                "settings/passwords": "logins"}.get(path, path)
        url = f"about:{path}"
    else:
        url = f"{scheme}://{path}"
    subprocess.Popen(["cmd", "/c", "start", "", exe, url], creationflags=_NO_WINDOW)


def _open_system(target: str):
    if target.startswith("keys:"):                      # (b346: a Windows panel = its shortcut)
        keys = [_PANEL_VK[k] for k in target[5:].split("+")]   # (not _VK: the media keys)
        for k in keys:
            ctypes.windll.user32.keybd_event(k, 0, 0, 0)
        for k in reversed(keys):
            ctypes.windll.user32.keybd_event(k, 0, 2, 0)
        return
    if target.startswith("browser:"):
        return _browser_page(target[8:])
    if target.startswith("http"):
        __import__("browsers").open_url(target)
        return
    if target.endswith(".msc") or target.endswith(".cpl"):
        subprocess.Popen(["cmd", "/c", "start", "", target], creationflags=_NO_WINDOW)
    else:
        os.startfile(target)


# side tools that should never win just because the name starts with what you said
# ("pull up tiktok" opened TikTok LIVE Studio twice)
_SIDE = ("live studio", "uninstall", "updater", "update", "helper", "crash", "readme", "release notes",
         "documentation", "safe mode", "server", "benchmark", "launcher setup")


_WORD = re.compile(r"[a-z0-9]+")


def _has_word(c: str, w: str) -> bool:
    """App name `c` contains the word `w` (5+ letter words may be slightly misheard: 'modrinth' ~ 'modrith')."""
    return any(x == w or (len(w) >= 5 and difflib.SequenceMatcher(None, w, x).ratio() >= 0.8)
               for x in _WORD.findall(c))


def _best(name: str, choices):
    name = name.lower().strip()
    choices = [c for c in choices if not any(s in c and s not in name for s in _SIDE)]
    if name in choices:
        return name
    # a partial name must be a whole word, or at least 4 letters: a cut-off "open up…" once opened UPlay
    def whole(c, i):
        return (i == 0 or not c[i - 1].isalnum()) and (i + len(name) == len(c) or not c[i + len(name)].isalnum())
    if len(name) < 3:
        return None
    starts = [c for c in choices if c.startswith(name) and (len(name) >= 4 or whole(c, 0))]
    if starts:
        return min(starts, key=len)
    contains = [c for c in choices if name in c and (len(name) >= 4 or whole(c, c.index(name)))]
    if contains:
        return min(contains, key=len)
    # Score by the words said, rare words weighing most: in "minecraft for modrinth", "modrinth" is in 1 app name
    # and "minecraft" in 3, so Modrinth App wins. (Whole-string difflib picked the wrong edition because the
    # filler " for " matched.) "windows"/"microsoft" count here ("minecraft windows"), unlike in _STOP.
    stop = _STOP - _BEST_KEEP
    qw = [w for w in dict.fromkeys(_WORD.findall(name)) if len(w) >= 3 and w not in stop
          and not any(_has_word(x, w) for x in stop if len(x) >= 5)]   # "launch" ~ "launcher": filler too
    if qw:
        df = {w: sum(1 for c in choices if _has_word(c, w)) for w in qw}
        scored = []
        for c in choices:
            hit = frozenset(w for w in qw if df[w] and _has_word(c, w))
            if hit:
                scored.append((sum(1 / df[w] for w in hit), -len(c), c, hit))
        if scored:
            scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
            top = scored[0]
            ties = [x for x in scored[1:] if abs(x[0] - top[0]) < 1e-9]
            # Tied apps, and the words said don't decide between them (each matched a different word, or some word
            # matched none of them: "<game> bedrock" vs two other editions of it): don't guess, the
            # caller hands it to Claude. Tied having matched every word said -> the shorter name, as before.
            if ties and (any(x[3] != top[3] for x in ties) or len(top[3]) < len(qw)):
                return None
            # A word they said that's in NONE of their apps ("BLUE valley") is the name they meant — opening the app
            # that only shares the common word (Farm VALLEY) is a wrong guess. Leave it to Claude.
            squashed = re.sub(r"[^a-z0-9]", "", top[2])
            if any(df[w] == 0 and w not in squashed for w in qw if w not in top[3]):   # ("play ground" = playground)
                return None
            return top[2]
    close = difflib.get_close_matches(name, choices, n=1, cutoff=0.72)
    return close[0] if close else None


def index_apps() -> int:
    global _start_apps
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"],
            capture_output=True, text=True, timeout=30, creationflags=_NO_WINDOW).stdout
        items = json.loads(out) if out.strip() else []
        items = [items] if isinstance(items, dict) else items
        _start_apps = {i["Name"].lower(): i["AppID"] for i in items if i.get("Name")}
        _start_names.update({i["Name"].lower(): i["Name"] for i in items if i.get("Name")})
    except Exception as e:
        print(f"[direct] app index failed: {e}")
    return len(_start_apps)


# ── tools ────────────────────────────────────────────────────────────────────
# Where a few common apps actually live (used if the Start-menu launch doesn't start them).
_KNOWN_EXES = {
    "spotify": [r"%APPDATA%\Spotify\Spotify.exe", r"%LOCALAPPDATA%\Microsoft\WindowsApps\Spotify.exe"],
    "steam": [r"%ProgramFiles(x86)%\Steam\steam.exe", r"%ProgramFiles%\Steam\steam.exe"],
    "discord": [r"%LOCALAPPDATA%\Discord\Update.exe --processStart Discord.exe"],
    "opera gx": [r"%LOCALAPPDATA%\Programs\Opera GX\opera.exe", r"%LOCALAPPDATA%\Programs\Opera GX\launcher.exe"],
    "opera": [r"%LOCALAPPDATA%\Programs\Opera GX\opera.exe", r"%LOCALAPPDATA%\Programs\Opera\opera.exe"],
    "chrome": [r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"],
    "claude": [r"%LOCALAPPDATA%\AnthropicClaude\claude.exe", r"%LOCALAPPDATA%\Programs\Claude\Claude.exe"],
    "epic games": [r"%ProgramFiles(x86)%\Epic Games\Launcher\Portal\Binaries\Win32\EpicGamesLauncher.exe"],
}
# Process names to look for when checking an app really started.
_PROC_HINTS = {
    "spotify": ["spotify"], "steam": ["steam", "steamwebhelper"], "discord": ["discord"],
    "opera gx": ["opera"], "opera": ["opera"], "chrome": ["chrome"], "claude": ["claude"],
    "epic games": ["epicgameslauncher"], "notepad": ["notepad"], "calculator": ["calculatorapp", "calc"],
    "file explorer": ["explorer"], "task manager": ["taskmgr"], "roblox": ["robloxplayerbeta", "roblox"],
    "roblox studio": ["robloxstudiobeta", "robloxstudio"], "settings": ["systemsettings"],
}
# "windows"/"microsoft" as launch-check hints matched C:\Windows\explorer.exe and claimed "Opened" falsely.
_STOP = {"the", "app", "application", "game", "my", "open", "launcher", "client", "for", "and", "of", "beta",
         "windows", "microsoft"}
_BEST_KEEP = {"windows", "microsoft"}          # ...but they still tell app NAMES apart in _best


def _tokens(*names) -> list[str]:
    toks = []
    for n in names:
        for w in re.findall(r"[a-z0-9]+", (n or "").lower()):
            if len(w) >= 4 and w not in _STOP:
                toks.append(w)
    return list(dict.fromkeys(toks))


def _match_procs(hints: list[str], since: float | None = None) -> list:
    """Processes whose name/exe matches a hint (optionally only ones started after `since`)."""
    found = []
    for p, info in procs(["name", "exe", "create_time"]):
        name = _norm(_stem(info["name"]))
        exe = _norm(info["exe"] or "")
        if any(h in name or (len(h) >= 5 and h in exe) for h in hints):
            if since is None or (info["create_time"] or 0) >= since - 1:
                found.append(p)
    return found


def _window_with(hints: list[str]) -> bool:
    try:
        import pygetwindow as gw
        return any(w.visible and any(h in _norm(w.title) for h in hints) for w in gw.getAllWindows() if w.title)
    except Exception:
        return False


def _focus_window(hints: list[str]) -> bool:
    try:
        import pygetwindow as gw
        for w in gw.getAllWindows():
            if w.title and any(h in _norm(w.title) for h in hints):
                if w.isMinimized:
                    w.restore()
                try:
                    w.activate()
                except Exception:
                    pass
                return True
    except Exception:
        pass
    return False


# Folders never worth walking for shortcuts: the Desktop holds Jarvis's own folder (a full PyTorch venv under
# config/voice_training/env, models/, .venv) and every open_app used to walk all of it twice.
_SKIP_DIRS = {".venv", "venv", "env", "models", "node_modules", "__pycache__", "site-packages", ".git"}
_JARVIS_DIR = Path(__file__).resolve().parent.parent
_shortcut_cache: dict = {"at": 0.0, "found": {}}
_SHORTCUT_TTL = 600                    # 10 min: new installs show up soon enough


def _is_jarvis_dir(path: str, name: str) -> bool:
    """Jarvis's own folder (or a copy/backup of it: same venvs and models inside)."""
    if os.path.normcase(path) == os.path.normcase(str(_JARVIS_DIR)):
        return True
    return os.path.exists(os.path.join(path, "actions", "direct_control.py")) and os.path.exists(
        os.path.join(path, "main.py"))


def _walk_shortcuts(root: Path, found: dict):
    """*.lnk then *.url (Steam/Epic game shortcuts) under root, in ONE walk, skipping venvs/models/Jarvis itself."""
    lnk, url = {}, {}
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
        dirnames[:] = [d for d in dirnames if d.lower() not in _SKIP_DIRS
                       and not _is_jarvis_dir(os.path.join(dirpath, d), d)]
        for f in filenames:
            stem, ext = os.path.splitext(f)
            ext = ext.lower()
            if ext == ".lnk":
                lnk.setdefault(stem.lower(), os.path.join(dirpath, f))
            elif ext == ".url":
                url.setdefault(stem.lower(), os.path.join(dirpath, f))
    for d in (lnk, url):                       # same precedence as before: a root's .lnk files, then its .url files
        for k, v in d.items():
            found.setdefault(k, v)


def _start_menu_shortcuts() -> dict[str, str]:
    if _shortcut_cache["found"] and time.time() - _shortcut_cache["at"] < _SHORTCUT_TTL:
        return _shortcut_cache["found"]
    found = {}
    for root in (Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
                 Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
                 Path.home() / "Desktop", Path(os.environ.get("PUBLIC", "")) / "Desktop"):
        try:
            if root.is_dir():
                _walk_shortcuts(root, found)
        except Exception:
            continue
    _shortcut_cache.update(at=time.time(), found=found)
    return found


# ── Epic Games, natively (Nov 9: "make open fortnite work natively since it's hard for him to launch Epic stuff") ──
# Epic keeps a list of what's installed (one .item file per game). Each game opens through Epic's own link —
# Epic signs you in and starts it, exactly like pressing Launch in the launcher — no shortcut needed.
_EPIC_SAY = {"fortnite": "Fortnite", "fn": "Fortnite", "fort nite": "Fortnite", "fortnight": "Fortnite",
             "rocket league": "Rocket League", "fall guys": "Fall Guys"}
_EPIC_RUNNING = {"Fortnite": ("fortniteclient-win64-shipping.exe", "fortnitelauncher.exe")}


def epic_games() -> dict:
    """{'Fortnite': 'com.epicgames.launcher://apps/fn%3A…%3AFortnite?action=launch&silent=true', …} — installed ones."""
    out = {}
    d = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
    try:
        items = list(d.glob("*.item"))
    except Exception:
        items = []
    for f in items:
        try:
            m = json.loads(f.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        name, app = m.get("DisplayName") or "", m.get("AppName") or ""
        if not name or not app or m.get("bIsApplication") is False or m.get("MainGameAppName", app) != app:
            continue                                     # (DLC / add-ons have their own .item: skip them)
        ns, cid = m.get("CatalogNamespace") or "", m.get("CatalogItemId") or ""
        ident = f"{ns}%3A{cid}%3A{app}" if ns and cid else app
        out[name] = f"com.epicgames.launcher://apps/{ident}?action=launch&silent=true"
    if "Fortnite" not in out and any(Path(p).exists() for p in (
            r"C:\Program Files\Epic Games\Fortnite", r"D:\Epic Games\Fortnite", r"C:\Epic Games\Fortnite")):
        out["Fortnite"] = "com.epicgames.launcher://apps/fn%3A4fe75bbc5a674f4f9b356b5c90567da5%3AFortnite?action=launch&silent=true"
    return out


def epic_match(name: str):
    """'fortnite' / 'fn' / 'rocket league' -> (display name, launch link), or (None, None)."""
    key = re.sub(r"[^a-z0-9 ]", "", (name or "").lower()).strip()
    key = _EPIC_SAY.get(key, key)
    games = epic_games()
    if not games or not key:
        return None, None
    # exact names only ("open steam" must never find an Epic game that merely has "steam" in its name)
    exact = {re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", g.lower())).strip(): g for g in games}
    g = exact.get(re.sub(r"\s+", " ", key.lower()))
    return (g, games[g]) if g else (None, None)


def epic_running(game: str) -> bool:
    names = _EPIC_RUNNING.get(game)
    if not names:
        return False
    try:
        import psutil
        return any((p.info["name"] or "").lower() in names for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def launch_epic(name: str) -> str | None:
    """Open an installed Epic game the native way. None = not an Epic game we know."""
    game, link = epic_match(name)
    if not game:
        return None
    if epic_running(game):
        return f"{game}'s already open, sir."
    try:
        os.startfile(link)
    except Exception as e:
        return f"Epic wouldn't start {game}: {e}"
    print(f"[Open] 🎮 {game} via Epic's launch link")
    return f"Launching {game}, sir."


def _lnk_target(path: str) -> str:
    """Where a .lnk shortcut points (its local path), or '' if it can't be read. No COM: the file's LinkInfo part."""
    import struct
    try:
        b = Path(path).read_bytes()
        if len(b) < 0x4C or struct.unpack_from("<I", b, 0)[0] != 0x4C:
            return ""
        flags = struct.unpack_from("<I", b, 0x14)[0]
        pos = 0x4C
        if flags & 0x1:                                   # HasLinkTargetIDList
            pos += 2 + struct.unpack_from("<H", b, pos)[0]
        if not flags & 0x2:                               # no LinkInfo (e.g. a shell item only)
            return ""
        li = pos
        li_flags = struct.unpack_from("<I", b, li + 8)[0]
        if not li_flags & 0x1:                            # not a local path (network share)
            return ""
        base_off = struct.unpack_from("<I", b, li + 16)[0]
        suffix_off = struct.unpack_from("<I", b, li + 24)[0]
        rd = lambda o: b[li + o:b.index(b"\0", li + o)].decode("mbcs" if os.name == "nt" else "latin-1", "replace")
        return rd(base_off) + (rd(suffix_off) if suffix_off else "")
    except Exception:
        return ""


def _lnk_ok(path: str) -> bool:
    """False only when the shortcut clearly points at a file that's gone (Windows would pop up "Problem with
    Shortcut... do you want to delete this shortcut?", Nov 20: Roblox moves its exe on every update)."""
    t = _lnk_target(path)
    return not t or Path(t).exists()


def _launch_methods(app_name: str):
    """Ways to start an app, best first. Each is (description, callable)."""
    key = app_name.lower().strip()
    methods = []
    game, link = epic_match(key)
    if game:                                             # an installed Epic game: Epic's own link, first
        methods.append((f"epic link ({game}) via epic", lambda link=link: os.startfile(link)))
    if key in ("roblox", "roblox player"):               # Nov 20: its Start-menu shortcut goes stale on every update;
        try:                                             #  the newest RobloxPlayerBeta.exe always works
            from actions import roblox_games
            exe = roblox_games._player_exe()
            if exe:
                methods.append((f"exe ({Path(exe).name})", lambda exe=exe: subprocess.Popen([exe])))
        except Exception as e:
            print(f"[direct] roblox exe: {e}")
    if not _start_apps:
        index_apps()
    match = _best(key, _start_apps)
    if match:
        app_id = _start_apps[match]
        via = "steam" if "steam://" in app_id.lower() else "epic" if "epicgames" in app_id.lower() else ""
        methods.append((f"start menu ({match}){' via ' + via if via else ''}",
                        lambda: subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"],
                                                 creationflags=_NO_WINDOW)))
    shortcuts = _start_menu_shortcuts()
    lnk = _best(key, shortcuts)
    if lnk and not _lnk_ok(shortcuts[lnk]):
        print(f"[direct] skipping {Path(shortcuts[lnk]).name}: it points at a file that's gone")
        lnk = None
    if lnk:
        methods.append((f"shortcut ({Path(shortcuts[lnk]).name})", lambda: os.startfile(shortcuts[lnk])))
    for k, paths in _KNOWN_EXES.items():
        if k == key or (len(key) > 3 and key in k) or k in key:
            for raw in paths:
                exe, _, args = os.path.expandvars(raw).partition(" --")
                if Path(exe).exists():
                    argv = [exe] + (["--" + args.split(" ", 1)[0], args.split(" ", 1)[1]] if args else [])
                    methods.append((f"exe ({Path(exe).name})", lambda argv=argv: subprocess.Popen(argv)))
    if key in ALIASES:
        methods.append((f"alias ({ALIASES[key]})", lambda: os.startfile(ALIASES[key])))
    methods.append(("by name", lambda: os.startfile(app_name)))
    return match, methods


def shortcuts_is_url(desc: str) -> bool:
    return desc.startswith("shortcut") and desc.endswith(".url)")


def _watch_launch(shown: str, hints, t0: float, limit: float = 60.0):
    """Background: tell them if a launcher-started game never actually opens."""
    import threading

    def run():
        while time.time() - t0 < limit:
            time.sleep(2)
            if _match_procs(hints, since=t0):
                return
        try:
            import voice_io
            if voice_io.on_notice:
                voice_io.on_notice(f"{shown} still hasn't opened, sir. The launcher might need you.")
        except Exception:
            pass
    threading.Thread(target=run, daemon=True, name="launch-watch").start()


def _alternatives(name: str, choices, chosen: str, n: int = 4) -> list:
    """Other apps that also fit what was said, best first ("no, the other one")."""
    q = [w for w in _WORD.findall((name or "").lower()) if len(w) >= 3 and w not in _STOP]
    pool = [c for c in choices if c != chosen]
    scored = sorted(((sum(1 for w in q if _has_word(c, w)), -len(c), c) for c in pool), reverse=True)
    out = [c for sc, _l, c in scored if sc > 0]
    out += [c for c in difflib.get_close_matches((name or "").lower(), pool, n=n, cutoff=0.6) if c not in out]
    return out[:n]


def open_app(app_name: str = "", **_):
    """open_app, plus: when it had to guess between apps, "no, the other one" can take the next guess."""
    key = (app_name or "").lower().strip()

    def running(name: str) -> bool:                       # was it already open BEFORE he opened it?
        try:
            m_ = _best(name, _start_apps) if _start_apps else None
            hints = list(dict.fromkeys([_norm(h) for h in (_PROC_HINTS.get(name) or _PROC_HINTS.get(m_ or "") or [])]
                                       + _tokens(name, m_ or "")))
            return bool(hints and _match_procs(hints))
        except Exception:
            return True                                   # (unsure = treat as theirs: never closed)
    was_open = {key: running(key)}
    r = _open_app_once(app_name)
    try:
        match = _best(key, _start_apps) if _start_apps else None
        if match and match != key and not str(r).startswith(("I couldn't", "I tried")):
            import other_one
            was_open[match] = was_open[key]

            def try_next(nm):
                was_open[nm] = running(nm)
                return _open_app_once(_start_names.get(nm, nm))

            def undo(nm):                                 # close the wrong one only if HE opened it just now
                if not was_open.get(nm, True):
                    close_app(app_name=_start_names.get(nm, nm), confirmed=True, tabs=False)
            other_one.offer("app", match, _alternatives(key, list(_start_apps), match), try_next, undo)
        elif match == key:
            import other_one
            other_one.clear()
    except Exception as e:
        print(f"[direct] other-one: {e}")
    return r


def _open_app_once(app_name: str = "", **_):
    """Launch an app and CHECK that it actually started (process/window), trying other ways if not."""
    key = app_name.lower().strip()
    if not key:
        return "Which app?"
    if re.fullmatch(r"(?:www\.)?[\w-]+\.(?:com|net|org|io|gg|tv|app|co|me|ai|dev)", key):
        __import__("browsers").open_url(f"https://{key}")  # a site name ("chess" was remembered as chess.com)
        return f"Opened {key}."
    sp = system_page(key)                               # (b346: an app with exactly that name still wins: "Camera")
    if sp and "setting" not in key and key in (_start_apps or {}):
        sp = None
    if sp:                                              # (b345: a settings page / system tool, not an app)
        try:
            _open_system(sp[0])
            return f"Opened {sp[1]}."
        except Exception as e:
            print(f"[direct] {sp[0]}: {e}")
    match, methods = _launch_methods(app_name)
    shown = _start_names.get(match, app_name) if match else app_name
    epic_game, _link = epic_match(app_name)
    if epic_game:
        shown = epic_game
        if epic_running(epic_game):                     # really check (it once said "already running" when it wasn't)
            return f"{epic_game}'s already open."
    hints = _PROC_HINTS.get(key) or _PROC_HINTS.get(match or "") or []
    hints = list(dict.fromkeys([_norm(h) for h in hints] + _tokens(app_name, match or "")))
    already = _match_procs(hints) if hints else []
    tried = []
    for desc, launch in methods:
        t0 = time.time()
        try:
            launch()
        except Exception as e:
            tried.append(f"{desc}: {e}")
            continue
        if desc.startswith("alias (http"):
            return f"Opened {shown} in your browser (there's no {shown} app on this PC)."
        # Games started through Steam/Epic take a while and must not be launched twice. He used to wait up to 15 s
        # here (and then try another way: 52 s once) — now he answers within 4 s and keeps watching in the background.
        if " via " in desc or shortcuts_is_url(desc):
            end = t0 + 4
            while time.time() < end:
                time.sleep(0.4)
                if hints and _match_procs(hints, since=t0):
                    return f"Opened {shown}."
            if hints:
                _watch_launch(shown, hints, t0)
            return f"Starting {shown} through {'Steam' if 'steam' in desc else 'its launcher'} — it'll pop up in a moment."
        # Started? (a new process, or — if it was already running in the tray — its window)
        deadline = t0 + (4.0 if not already else 2.5)
        while time.time() < deadline:
            time.sleep(0.25)
            if hints and _match_procs(hints, since=t0):
                return f"Opened {shown}."
            if already and _window_with(hints):
                _focus_window(hints)
                return f"{shown} is open."
        if already:
            _focus_window(hints)
            return f"{shown} was already running; I've brought it up."
        if not hints:          # nothing to verify against: trust the launch
            return f"Started {shown} (couldn't confirm it)."
        tried.append(f"{desc}: nothing started")
        print(f"[direct] open {app_name}: {desc} didn't start it, trying the next way")
    try:                                   # a Steam game that isn't in the Start menu?
        from actions import steam_games
        games = steam_games.installed_games()
        g = steam_games._find(app_name, games)
        if g:
            os.startfile(f"steam://rungameid/{games[g]}")
            return f"Launching {g} through Steam."
    except Exception as e:
        print(f"[direct] steam fallback failed: {e}")
    if match is None and len(methods) <= 1:
        site = _site_for(app_name)
        if site:                           # not an app here, but a site they use: "open chess" -> chess.com
            __import__("browsers").open_url(f"https://{site}")
            try:
                import followups
                followups.pick(app_name, site, [], None, domain="site")
            except Exception:
                pass
            return f"Opened {site} (there's no {app_name} app installed)."
        FAILED_AT[key] = time.time()                   # (b345: verify won't add "it closed right after starting")
        return f"I couldn't find an app called '{app_name}'."
    FAILED_AT[key] = time.time()
    return f"I tried to open {shown} but it didn't start ({'; '.join(tried)[:200]})."


FAILED_AT: dict[str, float] = {}     # b345: app name -> when opening it failed (already said; verify stays quiet)


def _site_for(app_name: str) -> str:
    """A site they visit whose name IS what they said ('chess' -> chess.com, 'monkey type' -> monkeytype.com)."""
    want = re.sub(r"[^a-z0-9]", "", (app_name or "").lower())
    if len(want) < 3:
        return ""
    try:
        from actions import browser_history
        hosts = [h for h, n in browser_history.top_sites(days=60, limit=80) if n >= 2]
    except Exception:
        return ""
    hits = [h for h in hosts if re.sub(r"[^a-z0-9]", "", h.split(".")[-2] if h.count(".") else h) == want]
    return hits[0] if len(hits) == 1 else ""


def find_installed_apps(search: str = "", **_):
    if not _start_apps:
        index_apps()
    names = sorted(n for n in _start_apps if search.lower() in n)
    return ", ".join(names[:150]) or "No matching apps."


# Two kinds of "careful" app, so a default never turns into a wall (Oct 29: "nuke claude" was refused 3 times
# with a wrong reason — "that's me or a part of Windows" — though the user had said Claude isn't part of Jarvis).
#  * _CRITICAL: ending it crashes Windows or logs you out. Refused, with that reason. (Jarvis himself is never in
#    the list of what can be closed at all — his own process is left out by pid.)
#  * _ASK_FIRST: fine to end, but it does something you might not expect. He says what, and does it when you say
#    yes (or ask again). Nothing here is ever closed by a loose match — only when named.
_CRITICAL = {
    "csrss", "winlogon", "wininit", "services", "lsass", "smss", "system", "registry", "svchost", "dwm",
    "fontdrvhost", "sihost", "lsaiso", "memcompression", "secure system",
}
_ASK_FIRST = {
    "claude": "it's the Claude app — Claude reaches this PC through it, so remote help stops until you open it again",
    "explorer": "it's your taskbar, desktop and folders — they vanish for a few seconds until Windows restarts it",
    "python": "it might be a Python script you're running",
    "pythonw": "it might be a Python script you're running",
    "py": "it might be a Python script you're running",
    "cmd": "it's a command window — anything running in it stops",
    "windowsterminal": "it's a terminal — anything running in it stops",
    "taskmgr": "it's Task Manager",
    "msmpeng": "it's Windows Defender's virus scanner",
    "mbamservice": "it's Malwarebytes' protection",
}
# Windows helpers that are noise in "what's running" and never what someone means by an app name.
_HELPERS = {
    "conhost", "openconsole", "taskhostw", "runtimebroker", "searchhost", "searchapp", "searchui",
    "startmenuexperiencehost", "shellexperiencehost", "textinputhost", "ctfmon", "securityhealthsystray",
    "applicationframehost", "systemsettings", "lockapp", "dllhost", "audiodg", "spoolsv", "nvcontainer",
    "nvdisplay.container", "rtkauduservice64", "smartscreen", "widgets", "widgetservice", "phoneexperiencehost",
    "gamebar", "gamebarftserver", "crashpad_handler", "backgroundtaskhost", "nissrv", "securityhealthservice",
}
_PROTECTED = _CRITICAL | set(_ASK_FIRST) | _HELPERS     # (kept: other files / the loose-match shield use it)


CHECK_END = "Still go ahead?"       # (Nov 13: was "Just checking before I… Want me to anyway?" — too chatbot)


def is_check(r) -> bool:
    """A careful-app question ("Before I close X: … Still go ahead?"), not a result."""
    return isinstance(r, str) and r.rstrip().endswith(CHECK_END)


def _guard(stems, confirmed: bool, verb: str) -> str | None:
    """None = go ahead. Otherwise what to say instead: a refusal with the real reason (critical), or a question."""
    crit = [s for s in stems if s in _CRITICAL]
    if crit:
        return (f"But sir, Windows needs {', '.join(crit)}: ending it would crash Windows or log you out. "
                f"Left it running.")
    ask = [s for s in stems if s in _ASK_FIRST]
    if ask and not confirmed:
        why = "; ".join(f"{s}: {_ASK_FIRST[s]}" for s in ask)
        return f"Before I {verb} {', '.join(ask)}: {why}. {CHECK_END}"
    return None


def _stem(name: str) -> str:
    return (name or "").lower().removesuffix(".exe")


def _norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def _my_pids() -> set:
    pids = {os.getpid()}
    try:
        pids |= {p.pid for p in psutil.Process().parents()}
    except psutil.Error:
        pass
    return pids


def _user_processes():
    """[(Process, info)] started by this Windows user (not system services), minus protected ones."""
    import getpass
    me = getpass.getuser().lower()
    mine = _my_pids()
    out = []
    for p, info in procs(["name", "username", "exe"]):
        user = (info["username"] or "").lower()
        if not user.endswith(me) or p.pid in mine:
            continue
        if _stem(info["name"]) in _CRITICAL | _HELPERS:
            continue
        out.append((p, info))
    return out


def _window_titles_by_pid() -> dict:
    titles = {}
    try:
        import pygetwindow as gw
        pid = ctypes.c_ulong()
        for w in gw.getAllWindows():
            if w.title.strip() and w.visible:
                ctypes.windll.user32.GetWindowThreadProcessId(w._hWnd, ctypes.byref(pid))
                titles.setdefault(pid.value, []).append(w.title.strip())
    except Exception:
        pass
    return titles


# Folders that say nothing about WHICH app an exe belongs to (the path tier skips them, so "steam" doesn't match
# every game under steamapps and "windows" doesn't match everything in C:\Windows).
_GENERIC_DIRS = {"programfiles", "programfilesx86", "programdata", "steam", "steamapps", "common", "epicgames",
                 "windows", "system32", "syswow64", "users", "appdata", "local", "roaming", "locallow", "programs",
                 "bin", "bin64", "bin32", "x64", "x86", "win64", "win32", "binaries", "app", "apps", "current",
                 "windowsapps", "microsoft", "desktop", "downloads", "documents"}


def _exe_dirs(exe: str) -> list[str]:
    r"""The exe's folders (raw names) that can name an app: drive, generic folders, the user name and the file
    itself left out. C:\...\steamapps\common\wallpaper_engine\wallpaper32.exe -> ['wallpaper_engine']."""
    parts = re.split(r"[\\/]+", exe or "")[1:-1]
    out = []
    for i, d in enumerate(parts):
        if _norm(d) in _GENERIC_DIRS or (i and parts[i - 1].lower() == "users"):
            continue
        out.append(d)
    return out


def _app_root(info: dict) -> str:
    """Install folder that identifies the app an exe belongs to (several exes, one app: Wallpaper Engine runs
    wallpaper32 + webwallpaper32 + ui32). No telling folder -> the exe itself, so nothing is grouped."""
    exe = info.get("exe") or ""
    dirs = _exe_dirs(exe)
    if not dirs:
        return exe.lower() or _stem(info.get("name"))
    first = dirs[0]
    parts = re.split(r"[\\/]+", exe)
    return "\\".join(parts[:parts.index(first) + 1]).lower()


def _running_index():
    """({exe stem: [(Process, info)]}, {pid: [window titles]}) for this user's apps."""
    by_stem: dict[str, list] = {}
    for p, info in _user_processes():
        by_stem.setdefault(_stem(info["name"]), []).append((p, info))
    return by_stem, _window_titles_by_pid()


def _resolve(app_name: str, by_stem: dict, titles: dict) -> list[tuple[str, list[str]]]:
    r"""THE way close_app, nuke and running_apps find what the user means, as [(tier, [stems])], best tier first:
    exe name exact / starts / contains, the install folder ('wallpaper engine' -> ...\wallpaper_engine\wallpaper32
    .exe), a window title, then every meaningful word of the name found in the exe's name/folders/titles."""
    q = _norm((app_name or "").strip().removesuffix(".exe"))
    if not q:
        return []
    exact = [s for s in by_stem if _norm(s) == q]
    starts = [s for s in by_stem if s not in exact and _norm(s).startswith(q)]
    contains = [s for s in by_stem if s not in exact + starts and q in _norm(s)]
    shielded = q in {_norm(x) for x in _PROTECTED}      # "close claude": never via Claude's Update.exe & co
    by_path = [] if shielded or len(q) < 5 else [
        s for s, ps in by_stem.items() if any(q in _norm(d) for _, i in ps for d in _exe_dirs(i["exe"]))]
    by_title = [s for s, ps in by_stem.items() if any(q in _norm(t) for p, _ in ps for t in titles.get(p.pid, []))]
    toks = [] if shielded else [_norm(t) for t in _tokens(app_name)]
    by_tokens = []
    if len(toks) > 1:                                    # one word is already covered by the tiers above
        for s, ps in by_stem.items():
            hay = " ".join([_norm(s)] + [_norm(d) for _, i in ps for d in _exe_dirs(i["exe"])]
                           + [_norm(t) for p, _ in ps for t in titles.get(p.pid, [])])
            if all(t in hay for t in toks):
                by_tokens.append(s)
    return [(k, v) for k, v in (("exact", exact), ("starts", starts), ("contains", contains), ("path", by_path),
                                ("title", by_title), ("tokens", by_tokens)) if v]


def _pick(app_name: str, by_stem: dict, titles: dict) -> tuple[list[str], bool]:
    """(stems to act on, ambiguous?) from the best tier. Several exes from ONE install folder are one app."""
    tiers = _resolve(app_name, by_stem, titles)
    if not tiers:
        return [], False
    kind, choice = tiers[0]
    choice = sorted(set(choice))
    if len(choice) > 1 and kind != "exact":
        roots = {_app_root(i) for s in choice for _, i in by_stem[s]}
        return choice, len(roots) > 1
    return choice, False


def running_apps(search: str = "", **_):
    """What's running: apps with windows, plus background/tray apps (Steam, Discord...)."""
    by_stem, titles = _running_index()
    windowed, background = {}, set()
    for stem, ps in by_stem.items():
        for p, _ in ps:
            if p.pid in titles:
                windowed.setdefault(stem, []).extend(titles[p.pid])
            else:
                background.add(stem)
    background -= set(windowed)
    if search:
        hits = list(dict.fromkeys(s for _, stems in _resolve(search, by_stem, titles) for s in stems))
        if not hits:
            return f"'{search}' is NOT running."
        return f"'{search}' IS running: " + ", ".join(
            f"{s}{' (window: ' + windowed[s][0] + ')' if s in windowed else ' (in background / system tray)'}"
            for s in hits)
    win_txt = "; ".join(f"{s}: {', '.join(dict.fromkeys(t))[:80]}" for s, t in sorted(windowed.items()))
    return f"Apps with windows: {win_txt or 'none'}\nRunning in background/tray: {', '.join(sorted(background)) or 'none'}"


def _exes_of(procs_) -> list:
    """Nov 30 (b310): the program files of what's about to be closed, so "undo that" can open them again.
    Only top-level ones (a child of another target is started by its parent anyway)."""
    pids = {p.pid for p in procs_}
    out = []
    for p in procs_:
        try:
            if p.ppid() in pids:
                continue
            exe = p.exe()
            if exe and exe not in out:
                out.append(exe)
        except Exception:
            pass
    return out


def _undo_note(exes, names):
    try:
        import undo
        undo.record("app", exes, names)
    except Exception:
        pass


def _close_tab(name: str):
    """b369: "close TikTok" when TikTok is a browser tab, not an app (None = no tab by that name / no extension)."""
    try:
        import browser_bridge
        return browser_bridge.close_matching(name)
    except Exception as e:
        print(f"[Close] tab check: {e}")
        return None


def close_app(app_name: str = "", force: bool = False, confirmed: bool = False, tabs: bool = True, **_):
    if tabs and re.search(r"\stabs?$", app_name.strip(), re.I):     # "close the TikTok tab": a tab, not an app
        bare = re.sub(r"(?i)\s+tabs?$", "", app_name.strip())
        return _close_tab(app_name) or f"No open tab matches '{bare}', sir."
    q = _norm(app_name.removesuffix(".exe"))
    if not q:
        return "Which app should I close, sir?"
    by_stem, titles = _running_index()
    choice, ambiguous = _pick(app_name, by_stem, titles)
    if not choice:
        if q in {_norm(x) for x in _CRITICAL}:
            return _guard([q], confirmed, "close")
        return (tabs and _close_tab(app_name)) or f"{app_name} isn't running, sir."
    if ambiguous:
        return f"Several apps match '{app_name}': {', '.join(choice)}. Which one, sir?"
    stop = _guard(choice, confirmed, "close")
    if stop:
        return stop

    targets = [p for s in choice for p, _ in by_stem[s]]
    exes = _exes_of(targets)
    for p in targets:
        try:
            p.kill() if force else p.terminate()
        except psutil.Error:
            pass
    gone, alive = psutil.wait_procs(targets, timeout=4)
    names = ", ".join(choice)
    if alive and not force:
        return f"Asked {names} to close, but it's still running. Say 'force close {app_name}' to kill it."
    _undo_note(exes, names)
    return f"Closed {names}."


# What people call an app -> its process (so "nuke roblox" doesn't also hit Roblox Studio)
_NUKE_ALIASES = {"roblox": ["robloxplayerbeta"], "roblox player": ["robloxplayerbeta"],
                 "roblox studio": ["robloxstudiobeta"], "studio": ["robloxstudiobeta"], "edge": ["msedge"],
                 "microsoft edge": ["msedge"], "opera gx": ["opera"], "task manager": ["taskmgr"],
                 "file explorer": ["explorer"], "windows explorer": ["explorer"]}
def nuke(app_name: str = "", confirmed: bool = False) -> str:
    """Force-end an app like Task Manager's End task: TerminateProcess on it and everything it started,
    no "save changes?" chance. Only reachable through the exact phrases (nuke / end task on / force close)."""
    raw = (app_name or "").strip()
    q = _norm(raw.removesuffix(".exe"))
    if not q:
        return "Nuke what, sir?"
    by_stem, titles = _running_index()
    if raw.lower() in ("this", "this app", "this window", "the current app", "current app"):
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(ctypes.windll.user32.GetForegroundWindow(), ctypes.byref(pid))
        choice = [s for s, ps in by_stem.items() if any(p.pid == pid.value for p, _ in ps)]
    elif raw.lower() in _NUKE_ALIASES:
        choice = [s for s in _NUKE_ALIASES[raw.lower()] if s in by_stem]
        if not _NUKE_ALIASES[raw.lower()]:
            return f"But sir, Windows needs {raw}. Left it running."
    else:
        choice, ambiguous = _pick(raw, by_stem, titles)
        if ambiguous:
            windowed = [s for s in choice if any(p.pid in titles for p, _ in by_stem[s])]
            if len(windowed) == 1:
                choice = windowed
            else:
                return f"Several things match '{raw}': {', '.join(sorted(set(choice)))}. Which one should I nuke, sir?"
    if not choice:
        if q in {_norm(x) for x in _CRITICAL}:
            return _guard([q], confirmed, "nuke")
        return f"Nothing called {raw} is running, sir."
    choice = sorted(set(choice))
    stop = _guard(choice, confirmed, "nuke")
    if stop:
        return stop
    mine = _my_pids()
    targets = []
    for s in choice:
        for p, _ in by_stem[s]:
            try:
                targets += [c for c in p.children(recursive=True) if c.pid not in mine]
            except psutil.Error:
                pass
            targets.append(p)
    denied = []
    exes = _exes_of(targets)
    for p in targets:
        try:
            p.kill()                                   # TerminateProcess — what Task Manager's End task does
        except psutil.AccessDenied:
            denied.append(p)
        except psutil.Error:
            pass
    gone, alive = psutil.wait_procs(targets, timeout=3)
    pretty = {"robloxplayerbeta": "Roblox", "robloxstudiobeta": "Roblox Studio", "msedge": "Edge",
              "steamwebhelper": "Steam", "epicgameslauncher": "Epic Games", "javaw": "Minecraft"}
    names = " and ".join(dict.fromkeys(pretty.get(s, s[:1].upper() + s[1:]) for s in choice))
    if alive:
        if denied:
            return (f"Windows won't let me end {names}: it's running as administrator. Run me as administrator to "
                    f"nuke it, or end it in Task Manager.")
        return f"Hit {names}, but {len(alive)} process(es) are still hanging on."
    print(f"[Nuke] 💥 ended {', '.join(choice)} ({len(gone)} process(es))")
    _undo_note(exes, names)
    return f"Nuked {names}."


_hidden_by_me: list = []        # windows "minimize everything" put away, so "bring them back" restores just those


def _real_app_window(h: int) -> bool:
    """What Alt-Tab shows: not cloaked (suspended Settings frames, other virtual desktops), not a tool/overlay
    window, not owned by another window."""
    try:
        u32 = ctypes.windll.user32
        if u32.GetWindow(h, 4):                           # GW_OWNER
            return False
        if u32.GetWindowLongW(h, -20) & 0x80:             # GWL_EXSTYLE & WS_EX_TOOLWINDOW
            return False
        cloaked = ctypes.c_int(0)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        return not cloaked.value
    except Exception:
        return True


def _keys(*names):
    vk = {"lwin": 0x5B, "shift": 0x10, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}
    ext = {"left", "up", "right", "down"}
    for n in names:
        ctypes.windll.user32.keybd_event(vk[n], 0, 1 if n in ext else 0, 0)
    for n in reversed(names):
        ctypes.windll.user32.keybd_event(vk[n], 0, (1 if n in ext else 0) | 2, 0)


_SNAP = {"snap_left": ("lwin", "left"), "snap_right": ("lwin", "right"),
         "other_monitor": ("lwin", "shift", "right"), "left_monitor": ("lwin", "shift", "left")}


# ── a window onto a particular screen (Nov 16, from his feature list: "put Spotify open on my right monitor") ──
# Windows' own Win+Shift+Arrow only moves a window to the NEXT screen, wrapping round at the end: "right monitor"
# could land it on the left one. This places it on the screen you name, by where the screens actually are.
class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", ctypes.c_ulong)]


def monitors() -> list[dict]:
    """Every screen, left to right: {"handle", "rect": (l, t, r, b), "work": (l, t, r, b) without the taskbar,
    "primary"}."""
    out = []
    u32 = ctypes.windll.user32
    proc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_RECT), ctypes.c_double)

    def cb(hmon, _hdc, _rc, _data):
        mi = _MONINFO()
        mi.cbSize = ctypes.sizeof(_MONINFO)
        if u32.GetMonitorInfoW(ctypes.c_void_p(hmon), ctypes.byref(mi)):
            r, w = mi.rcMonitor, mi.rcWork
            out.append({"handle": hmon, "rect": (r.left, r.top, r.right, r.bottom),
                        "work": (w.left, w.top, w.right, w.bottom), "primary": bool(mi.dwFlags & 1)})
        return 1
    u32.EnumDisplayMonitors(None, None, proc(cb), 0)
    return sorted(out, key=lambda m: (m["rect"][0], m["rect"][1]))


_SCREEN_WORDS = {"left": "left", "leftmost": "left", "right": "right", "rightmost": "right", "middle": "middle",
                 "center": "middle", "centre": "middle", "main": "main", "primary": "primary", "first": "1",
                 "second": "2", "third": "3", "fourth": "4", "1st": "1", "2nd": "2", "3rd": "3", "one": "1",
                 "two": "2", "three": "3", "other": "other", "next": "other"}


def _which_screen(mons: list[dict], which: str, current: int | None = None) -> int | None:
    """Index into mons (left to right). Main = the middle one when there are three, like the rest of Jarvis
    (screen_monitor in the settings), otherwise Windows' main screen. Numbers count left to right."""
    w = (which or "").lower().strip()
    w = re.sub(r"\s+", " ", re.sub(r"\b(?:my|the|monitor|screen|display)s?\b", " ", w)).strip() or w
    w = re.sub(r"^(\w+) one$", r"\1", w)                  # ("the right one")
    w = _SCREEN_WORDS.get(w, w)
    n = len(mons)
    if w == "left":
        return 0
    if w == "right":
        return n - 1
    if w.isdigit():
        k = int(w)
        return k - 1 if 1 <= k <= n else None
    if w == "other":
        return None if current is None else (current + 1) % n
    primary = next((i for i, m in enumerate(mons) if m["primary"]), 0)
    if w == "primary":
        return primary
    if w in ("main", "middle"):
        try:
            pref = str(json.loads((Path(__file__).resolve().parent.parent / "config" / "api_keys.json")
                                  .read_text(encoding="utf-8")).get("screen_monitor") or "").lower()
        except Exception:
            pref = ""
        if w == "main" and pref and pref not in ("main", "middle", "center", "centre"):
            return _which_screen(mons, pref, current) if pref != "main" else primary
        if n >= 3:
            return n // 2
        return primary if w == "main" else None
    return None


def _screen_of(hwnd, mons) -> int | None:
    h = ctypes.windll.user32.MonitorFromWindow(ctypes.c_void_p(hwnd), 2)      # MONITOR_DEFAULTTONEAREST
    return next((i for i, m in enumerate(mons) if m["handle"] == h), None)


def _screen_name(i: int, n: int) -> str:
    if n == 2:
        return "left" if i == 0 else "right"
    if n == 3:
        return ("left", "middle", "right")[i]
    return {0: "left"}.get(i, "right" if i == n - 1 else f"number {i + 1} (from the left)")


def move_to_monitor(app: str = "", monitor: str = "", **_) -> str:
    """Put an app's window (opening it first if it isn't open) on the screen you name."""
    u32 = ctypes.windll.user32
    mons = monitors()
    if len(mons) < 2:
        return "NOT DONE: Windows only sees one screen right now."
    name = (app or "").strip()
    this = not name or name.lower() in ("this", "it", "this window", "that", "that window", "the window")
    from actions import app_control
    hwnd = u32.GetForegroundWindow() if this else app_control._find_window(name)
    opened = False
    if not hwnd and not this:
        r = str(open_app(name))
        if r.upper().startswith("NOT") or any(k in r.lower() for k in ("couldn't", "can't", "didn't start", "which app")):
            return f"NOT DONE: {name} isn't open and I couldn't open it ({r[:120]})."
        opened = True
        end = time.time() + 15
        while time.time() < end and not hwnd:              # (wait for its window to show up)
            time.sleep(0.4)
            hwnd = app_control._find_window(name)
        if hwnd:
            time.sleep(0.6)                                # (some apps move their own window once, as they start)
    if not hwnd:
        return f"NOT DONE: no window for {name or 'that'} to move."
    cur = _screen_of(hwnd, mons)
    i = _which_screen(mons, monitor, cur)
    if i is None:
        names = ", ".join(_screen_name(k, len(mons)) for k in range(len(mons)))
        return f"NOT DONE: which screen? You have {len(mons)}: {names}."
    label = name if not this else "That window"
    label = label[:1].upper() + label[1:]
    where = _screen_name(i, len(mons))
    if i == cur:
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, 9)
        return f"{label} is {'open and ' if opened else ''}already on your {where} screen."
    was_max = bool(u32.IsZoomed(hwnd))
    if was_max or u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)                            # SW_RESTORE (a maximized window can't be moved)
    rc = _RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(rc))
    wl, wt, wr, wb = mons[i]["work"]
    W, H = min(rc.right - rc.left, wr - wl), min(rc.bottom - rc.top, wb - wt)
    x, y = wl + (wr - wl - W) // 2, wt + (wb - wt - H) // 2
    u32.SetWindowPos(ctypes.c_void_p(hwnd), None, x, y, W, H, 0x0004 | 0x0010)   # NOZORDER | NOACTIVATE
    if was_max:
        u32.ShowWindow(hwnd, 3)                            # maximized again, now on that screen
    if _screen_of(hwnd, mons) != i:
        return f"NOT DONE: Windows didn't let me move {label} (some apps, like ones run as admin, refuse)."
    return f"{'Opened ' + name + ' and put it' if opened else 'Moved ' + label} on your {where} screen."


def window(action: str = "list", title: str = "", monitor: str = "", **_):
    import pygetwindow as gw
    act = (action or "list").lower().strip().replace(" ", "_")
    act = {"show_desktop": "minimize_all", "hide_all": "minimize_all", "restore_all": "bring_back",
           "unminimize_all": "bring_back", "move_to_other_monitor": "other_monitor", "next_monitor": "other_monitor",
           "previous_monitor": "left_monitor", "left": "snap_left", "move_to_monitor": "to_monitor",
           "right": "snap_right", "fullscreen": "maximize"}.get(act, act)
    if act in ("to_monitor", "right_monitor", "left_monitor", "main_monitor", "middle_monitor"):
        return move_to_monitor(title, monitor or act.replace("_monitor", "").replace("to", ""))
    wins = [w for w in gw.getAllWindows() if w.title.strip()]
    if act == "list":
        return "\n".join(dict.fromkeys(w.title for w in wins if w.visible)) or "No windows."
    if act == "minimize_all":
        _hidden_by_me.clear()
        for w in wins:
            try:
                if w.visible and not w.isMinimized and w.width > 0 and \
                        w.title not in ("Program Manager", "Windows Input Experience") and _real_app_window(w._hWnd):
                    w.minimize()
                    _hidden_by_me.append(w._hWnd)
            except Exception:
                pass
        try:
            import undo
            undo.record("windows", None, "your windows")
        except Exception:
            pass
        return "Minimized everything. Say 'bring them back' to restore them."
    if act == "bring_back":
        back = 0
        u32 = ctypes.windll.user32
        for h in reversed(_hidden_by_me):
            try:
                if u32.IsWindow(h) and u32.IsIconic(h):       # (not ones closed or already put back since)
                    u32.ShowWindow(h, 9)                      # SW_RESTORE
                    back += 1
            except Exception:
                pass
        _hidden_by_me.clear()
        return f"Brought back {back} window{'s' if back != 1 else ''}." if back else "I hadn't minimized anything to bring back."
    if not title and act in ("maximize", "minimize"):
        ctypes.windll.user32.ShowWindow(ctypes.windll.user32.GetForegroundWindow(), 3 if act == "maximize" else 6)
        return "Maximized." if act == "maximize" else "Minimized."
    if not title and act in _SNAP:
        _keys(*_SNAP[act])
        return {"snap_left": "Snapped left.", "snap_right": "Snapped right.", "other_monitor": "Moved to your other screen.",
                "left_monitor": "Moved to your other screen.", "maximize": "Maximized.", "minimize": "Minimized."}[act]
    titles = [w.title.lower() for w in wins]
    match = _best(title, titles)
    if not match:
        return f"No window matching '{title}'."
    w = next(w for w in wins if w.title.lower() == match)
    if act != "close" and match != title.lower().strip():
        try:
            import other_one
            alts = _alternatives(title, [t_ for t_ in dict.fromkeys(titles)
                                         if t_ not in ("program manager", "windows input experience")], match)
            other_one.offer("window", match, alts, lambda nm, a=act: window(a, nm))
        except Exception:
            pass
    elif act != "close":
        try:
            import other_one
            other_one.clear()
        except Exception:
            pass

    def _front():
        if w.isMinimized:
            w.restore()
        try:
            w.activate()
        except Exception:
            w.minimize(); w.restore()
    if act == "focus":
        _front()
    elif act in _SNAP:                                    # snap / move a NAMED window (not just the one in front)
        from actions import winutil
        if not winutil.bring_to_front(w._hWnd):           # never send Win+Arrow to some OTHER window
            return f"Windows wouldn't let me bring {w.title} to the front to move it."
        time.sleep(0.15)
        _keys(*_SNAP[act])
    elif act in ("minimize", "maximize", "restore", "close"):
        getattr(w, act)()
    else:
        return f"Unknown window action '{action}'."
    return f"{act.replace('_', ' ')}: {w.title}"


def _endpoint_volume():
    from pycaw.pycaw import AudioUtilities
    spk = AudioUtilities.GetSpeakers()
    if hasattr(spk, "EndpointVolume"):
        return spk.EndpointVolume
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume
    return cast(spk.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))


_vol_round = {"at": 0.0, "before": None}      # the volume before his last round of changes ("change it back")


def volume(action: str = "get", level: int | None = None, **_):
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass
    act = (action or "get").lower().strip()
    vol = _endpoint_volume()
    cur = round(vol.GetMasterVolumeLevelScalar() * 100)
    muted = bool(vol.GetMute())
    if act in ("get", "read", "status"):
        return f"Volume is {cur}%{' (muted)' if muted else ''}."
    if act in ("undo", "back", "restore"):
        b = _vol_round["before"]
        if not b:
            return "I haven't changed the volume to put back."
        vol.SetMasterVolumeLevelScalar(b[0] / 100, None)
        vol.SetMute(1 if b[1] else 0, None)
        _vol_round.update(at=0.0, before=None)
        return f"Volume back to {b[0]}%{' (muted)' if b[1] else ''}."
    if time.time() - _vol_round["at"] > 1800:          # a new round of changes: remember how it was
        _vol_round["before"] = (cur, muted)
    _vol_round["at"] = time.time()
    if act == "mute":
        vol.SetMute(1, None); return "Muted."
    if act == "unmute":
        vol.SetMute(0, None); return "Unmuted."
    if act in ("toggle_mute", "toggle"):
        vol.SetMute(0 if muted else 1, None); return "Unmuted." if muted else "Muted."
    step = level or 10
    new = level if act == "set" and level is not None else cur + (step if act == "up" else -step)
    new = max(0, min(100, int(new)))
    vol.SetMute(0, None)
    vol.SetMasterVolumeLevelScalar(new / 100, None)
    return f"Volume {new}%."


# ── which speakers / headphones / mic Windows uses (Nov 8: "look at every little feature and extend it") ──────────
_audio_prev = {"out": None, "mic": None}           # what it was before he switched, for "switch back"


def _audio_devs(mic: bool) -> tuple[list, str]:
    """([(id, name)], default id) for the connected outputs (or mics)."""
    import comtypes
    try:
        comtypes.CoInitialize()
    except Exception:
        pass
    from pycaw.pycaw import AudioUtilities
    from pycaw.constants import DEVICE_STATE, ERole
    flow = 1 if mic else 0
    devs = [(d.id, d.FriendlyName or "?") for d in AudioUtilities.GetAllDevices(flow, DEVICE_STATE.ACTIVE.value)]
    try:
        default = AudioUtilities.GetDeviceEnumerator().GetDefaultAudioEndpoint(flow, ERole.eMultimedia.value).GetId()
    except Exception:
        default = ""
    return devs, default


def _audio_pick(want: str, devs: list) -> list:
    exact = [d for d in devs if d[1].lower() == (want or "").lower().strip()]
    if exact:
        return exact
    w = re.sub(r"\b(my|the|to|switch|use|output|sound|audio|device|play|through|on|from)\b", " ", (want or "").lower())
    words = [x for x in re.findall(r"[a-z0-9]+", w) if len(x) >= 2]
    if not words:
        return []
    alias = {"headphones": ["headphone", "airpods", "headset", "earbuds", "buds"], "airpods": ["airpods"],
             "speakers": ["speaker"], "speaker": ["speaker"], "headset": ["headset", "headphone"],
             "monitor": ["nvidia high definition", "display", "hdmi", "displayport", "amd high definition"],
             "tv": ["nvidia high definition", "hdmi", "tv"], "earbuds": ["buds", "airpods", "headphone"]}
    scored = []
    for d in devs:
        n = d[1].lower()
        sc = sum(2 for x in words if x in n) + sum(1 for x in words for a in alias.get(x, []) if a in n)
        if sc:
            scored.append((sc, d))
    if not scored:
        return []
    virtual = ("hands-free", "steam streaming", "broadcast", "voicemod", "vb-audio", "virtual")
    scored = [(s_ - (0.5 if any(v in d[1].lower() for v in virtual) and not any(v in w for v in virtual) else 0), d)
              for s_, d in scored]
    top = max(s_ for s_, _ in scored)
    return [d for s_, d in scored if s_ == top]


def audio_device(action: str = "list", device: str = "", mic: bool = False, **_):
    """List / switch the Windows default speakers-headphones (or mic)."""
    act = (action or "list").lower().strip()
    if device and act in ("list", "status", "get", "which"):
        act = "switch"
    kind = "mic" if mic else "output"
    try:
        devs, default = _audio_devs(mic)
    except Exception as e:
        return f"Couldn't read your sound devices: {e}"
    if not devs:
        return f"No {'microphones' if mic else 'speakers or headphones'} are connected."
    name_of = dict(devs)
    if act in ("list", "status", "get", "which"):
        return (f"{'Mic' if mic else 'Sound'} is going {'from' if mic else 'through'} {name_of.get(default, 'an unknown device')}. "
                f"Connected: " + "; ".join(n for _i, n in devs) + ".")
    if act in ("back", "undo", "previous", "switch_back"):
        prev = _audio_prev["mic" if mic else "out"]
        if not prev or prev not in name_of:
            return "I haven't switched it, so there's nothing to switch back to."
        target = [(prev, name_of[prev])]
    else:
        target = _audio_pick(device, devs)
        if not target and act in ("next", "other", "cycle", "toggle") or (not device and len(devs) == 2):
            others = [d for d in devs if d[0] != default]
            target = others[:1]
        if not target:
            return f"I don't see a {kind} like '{device}'. Connected: " + "; ".join(n for _i, n in devs) + "."
        if len(target) > 1:
            return "Which one? " + "; ".join(n for _i, n in target) + "."
    tid, tname = target[0]
    if tid == default:
        return f"It's already on {tname}."
    try:
        from pycaw.pycaw import AudioUtilities
        from pycaw.constants import ERole
        AudioUtilities.SetDefaultDevice(tid, roles=[ERole.eConsole, ERole.eMultimedia, ERole.eCommunications])
    except Exception as e:
        return f"Windows wouldn't switch to {tname}: {e}"
    _audio_prev["mic" if mic else "out"] = default
    try:
        import other_one
        if act not in ("back", "undo", "previous", "switch_back"):
            ranked = [n for _i, n in _audio_pick(device, devs) if n != tname] if device else []
            rest = [n for i_, n in devs if n != tname and n not in ranked and i_ != default]
            was = [n for i_, n in devs if i_ == default]
            other_one.offer("audio", tname, ranked + rest + was,
                            lambda nm, m=mic: audio_device("switch", nm, mic=m))
    except Exception:
        pass
    return f"{'Mic' if mic else 'Sound'} switched to {tname}."


_VK = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def media(action: str = "play_pause", **_):
    vk = _VK.get(action)
    if vk is None:
        return f"Unknown media action '{action}'."
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
    return f"Media: {action}."


# ── brightness, per monitor (Nov 9: "read the brightness on my other monitors and change them; save what they are
# now so if he changes them he can change them back"). Before: it read only the FIRST screen and set EVERY screen to
# that number — so "a bit darker" flattened all monitors to one level. Laptop screens and external monitors (over
# DDC/CI, the monitor's own control line) both work through screen_brightness_control.
_BRIGHT_FILE = _JARVIS_DIR / "config" / "brightness_saved.json"
_bright_last = [0.0]                                    # when he last changed brightness (a "round" of changes)
_ORD = {"first": 1, "1st": 1, "one": 1, "main": 1, "primary": 1, "second": 2, "2nd": 2, "two": 2, "other": 2,
        "third": 3, "3rd": 3, "three": 3, "fourth": 4, "4th": 4, "four": 4}


def _bright_monitors() -> list:
    """[{n, index, name, serial, level}] — level None when that monitor won't say (no DDC/CI)."""
    import screen_brightness_control as sbc
    try:
        info = sbc.list_monitors_info()
    except Exception as e:
        print(f"[Brightness] couldn't list monitors: {e}")
        info = []
    out = []
    for i, m in enumerate(info):
        name = (m.get("name") or m.get("model") or "").strip() or f"Monitor {i + 1}"
        try:
            lv = sbc.get_brightness(display=i)
            lv = lv[0] if isinstance(lv, list) else lv
            lv = int(lv) if lv is not None else None
        except Exception:
            lv = None
        out.append({"n": i + 1, "index": i, "name": name, "serial": str(m.get("serial") or ""), "level": lv,
                    "builtin": "wmi" in str(m.get("method", "")).lower()})
    return out


def _bright_pick(monitor, mons: list) -> list:
    """'' / 'all' -> all; '2' / 'second' / 'main' -> that one; 'laptop' -> the built-in screen; a name part -> it."""
    w = str(monitor or "").lower().strip()
    if not w or w in ("all", "every", "everything", "both", "all monitors", "every monitor", "all screens"):
        return mons
    words = re.findall(r"[a-z0-9]+", w)
    for x in words:
        n = int(x) if x.isdigit() else _ORD.get(x)
        if n and 1 <= n <= len(mons):
            return [mons[n - 1]]
    if any(x in ("laptop", "builtin", "built", "internal") for x in words):
        b = [m for m in mons if m["builtin"]]
        if b:
            return b
    hits = [m for m in mons if any(x in m["name"].lower() for x in words if len(x) >= 2 and x not in ("monitor", "screen", "my", "the"))]
    return hits


def _bright_line(mons: list) -> str:
    if len(mons) == 1:
        m = mons[0]
        return f"{m['name']}: {m['level']}%." if m["level"] is not None else f"{m['name']} won't tell me its brightness."
    return "; ".join(f"{m['n']}) {m['name']} " + (f"{m['level']}%" if m["level"] is not None else "can't be read")
                     for m in mons) + "."


def _bright_load() -> dict:
    try:
        return json.loads(_BRIGHT_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _bright_store(key: str, mons: list):
    d = _bright_load()
    d[key] = {"at": time.time(), "monitors": [{"name": m["name"], "serial": m["serial"], "n": m["n"], "level": m["level"]}
                                             for m in mons if m["level"] is not None]}
    try:
        _BRIGHT_FILE.parent.mkdir(exist_ok=True)
        _BRIGHT_FILE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    except OSError as e:
        print(f"[Brightness] couldn't save: {e}")


def brightness_snapshot_on_start():
    """First start with this: remember the levels as they are now ('save what they are rn')."""
    if "saved" not in _bright_load():
        mons = _bright_monitors()
        if any(m["level"] is not None for m in mons):
            _bright_store("saved", mons)
            print("[Brightness] 💾 saved your monitors' brightness: " + _bright_line(mons))


def _bright_set(m: dict, value: int) -> bool:
    import screen_brightness_control as sbc
    try:
        sbc.set_brightness(max(0, min(100, int(value))), display=m["index"])
        return True
    except Exception as e:
        print(f"[Brightness] {m['name']}: {e}")
        return False


def brightness(level: int | None = None, change: int | None = None, monitor: str = "", action: str = "", **_):
    act = (action or "").lower().strip()
    mons = _bright_monitors()
    if not mons:
        return "I can't find any monitor whose brightness I can control."
    if act in ("save", "remember"):
        _bright_store("saved", mons)
        return "Saved your brightness: " + _bright_line(mons)
    if act in ("restore", "back", "reset", "undo"):
        d = _bright_load()                            # restore = your saved levels; undo = from before his last round
        snap = (d.get("before") or d.get("saved")) if act == "undo" else (d.get("saved") or d.get("before"))
        if not snap:
            return "I haven't saved any brightness levels to go back to."
        done = []
        for s_ in snap["monitors"]:
            m = next((x for x in mons if s_.get("serial") and x["serial"] == s_["serial"]), None) or \
                next((x for x in mons if x["name"] == s_["name"] and x["n"] == s_.get("n")), None) or \
                next((x for x in mons if x["name"] == s_["name"]), None)
            if m and _bright_set(m, s_["level"]):
                done.append(f"{m['name']} {s_['level']}%")
        return ("Back to " + ", ".join(done) + ".") if done else "None of those monitors are connected right now."
    pick = _bright_pick(monitor, mons)
    if not pick:
        return f"I don't see a monitor called '{monitor}'. You have: " + _bright_line(mons)
    if level is None and change is None:
        return _bright_line(pick)
    if time.time() - _bright_last[0] > 1800:              # a new round of changes: remember how it was before
        _bright_store("before", mons)
    _bright_last[0] = time.time()
    out, failed = [], []
    prior = {m["n"]: m["level"] for m in pick}          # (for "no, the other one": put the wrong one back)
    for m in pick:
        if level is None and m["level"] is None:          # can't go "a bit darker" from a level it won't tell us
            failed.append(m["name"])
            continue
        new = level if level is not None else m["level"] + int(change)
        if _bright_set(m, new):
            m["level"] = max(0, min(100, int(new)))
            out.append(m)
        else:
            failed.append(m["name"])
    if not out:
        return "Couldn't change " + ", ".join(failed) + " (that monitor doesn't let programs set its brightness)."
    if monitor and len(pick) == 1 and len(mons) > 1 and not str(monitor).strip().isdigit():
        try:
            import other_one
            wrong = pick[0]
            levels = {m["n"]: (prior.get(m["n"]) if m["n"] in prior else m["level"]) for m in mons}

            def undo_mon(n_, levels=levels):              # each monitor back to ITS OWN level from before
                lv_ = levels.get(int(n_))
                if lv_ is not None:
                    _bright_set(mons[int(n_) - 1], lv_)
            other_one.offer("monitor", str(wrong["n"]), [str(m["n"]) for m in mons if m["n"] != wrong["n"]],
                            lambda n_, lv=level, ch=change: brightness(level=lv, change=ch, monitor=n_), undo_mon)
        except Exception as e:
            print(f"[Brightness] other-one: {e}")
    line = (f"Brightness {out[0]['level']}%." if len(mons) == 1 else
            "Brightness: " + ", ".join(f"{m['name']} {m['level']}%" for m in out) + ".")
    if failed:
        line += " " + ", ".join(failed) + " won't let me change it."
    return line


def system_status(**_):
    vm, disk = psutil.virtual_memory(), psutil.disk_usage("C:\\")
    lines = [f"CPU {psutil.cpu_percent(interval=0.5)}%",
             f"RAM {vm.percent}% ({vm.used / 2**30:.1f}/{vm.total / 2**30:.1f} GB)",
             f"C: drive {disk.free / 2**30:.0f} GB free",
             f"Up {datetime.timedelta(seconds=int(time.time() - psutil.boot_time()))}"]
    bat = psutil.sensors_battery()
    if bat:
        lines.append(f"Battery {bat.percent:.0f}%{' charging' if bat.power_plugged else ''}")
    top = sorted((i for _, i in procs(["name", "memory_info"])),
                 key=lambda i: i["memory_info"].rss if i["memory_info"] else 0, reverse=True)[:5]
    lines.append("Top memory: " + ", ".join(f"{i['name']} ({i['memory_info'].rss / 2**20:.0f} MB)"
                                            for i in top if i["memory_info"]))
    return "; ".join(lines)


def power(action: str = "", delay_seconds: int = 10, **_):
    if action == "lock":
        return "Locked." if ctypes.windll.user32.LockWorkStation() else "Windows refused to lock."
    if action == "cancel":
        subprocess.run(["shutdown", "/a"]); return "Cancelled the shutdown."
    if action == "shutdown":
        subprocess.run(["shutdown", "/s", "/t", str(delay_seconds)])
        return f"Shutting down in {delay_seconds} seconds. Say 'cancel shutdown' to stop it."
    if action == "restart":
        subprocess.run(["shutdown", "/r", "/t", str(delay_seconds)])
        return f"Restarting in {delay_seconds} seconds. Say 'cancel shutdown' to stop it."
    if action == "sleep":
        # (rundll32 powrprof,SetSuspendState HIBERNATES whenever hibernation is on; this really sleeps)
        try:
            if ctypes.windll.powrprof.SetSuspendState(0, 0, 0):
                return "Sleeping."
        except Exception:
            pass
        subprocess.run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])   # (Modern Standby PCs)
        return "Sleeping."
    if action == "log_off":
        subprocess.run(["shutdown", "/l"]); return "Logging off."
    if action == "screen_off":
        ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2); return "Screen off."
    return f"Unknown power action '{action}'."


def open_target(target: str = "", **_):
    """Websites, folders, files and Windows settings pages."""
    t = target.strip()
    folders = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop",
               "pictures": "Pictures", "music": "Music", "videos": "Videos"}
    if t.lower() in folders:
        path = Path.home() / folders[t.lower()]
        os.startfile(str(path)); return f"Opened {path}."
    if t.startswith("ms-settings:"):
        os.startfile(t); return f"Opened {t}."
    sp = system_page(t)                                 # (b345: "storage settings", "device manager")
    if sp:
        _open_system(sp[0]); return f"Opened {sp[1]}."
    p = Path(os.path.expandvars(os.path.expanduser(t)))
    if p.exists():
        os.startfile(str(p)); return f"Opened {p}."
    # Browser-internal pages (opera://history, chrome://downloads…) must go to that browser.
    m = re.match(r"^(opera|chrome|edge|brave|firefox|about)://", t.lower())
    if m:
        exe = {"opera": "opera", "chrome": "chrome", "edge": "msedge", "brave": "brave",
               "firefox": "firefox", "about": "firefox"}[m.group(1)]
        subprocess.Popen(["cmd", "/c", "start", "", exe, t])
        return f"Opened {t}."
    page = {"history": "history", "browser history": "history", "downloads page": "downloads"}.get(t.lower())
    if page:                                           # in THEIR default browser (Opera, Chrome, Edge…)
        try:
            import browsers
            b = browsers.preferred() or browsers.default_name()
        except Exception:
            b = "Edge"
        scheme, exe = {"Opera GX": ("opera", "opera"), "Opera": ("opera", "opera"), "Chrome": ("chrome", "chrome"),
                       "Brave": ("brave", "brave"), "Firefox": ("about", "firefox"),
                       "Edge": ("edge", "msedge")}.get(b, ("edge", "msedge"))
        if scheme == "about":                          # Firefox has its own addresses for these
            target = "about:downloads" if page == "downloads" else "chrome://browser/content/places/places.xhtml"
        else:
            target = f"{scheme}://{page}"
        subprocess.Popen(["cmd", "/c", "start", "", exe, target])
        return f"Opened {target}."
    url = t if "://" in t else "https://" + t
    import browsers
    browsers.open_url(url)
    return f"Opened {url}."


_THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def _theme_now() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THEME_KEY) as k:
            apps = winreg.QueryValueEx(k, "AppsUseLightTheme")[0]
            try:
                system = winreg.QueryValueEx(k, "SystemUsesLightTheme")[0]
            except OSError:
                system = apps
            return ("light" if apps else "dark") if bool(apps) == bool(system) else "mixed"
    except OSError:
        return "dark"


def theme(mode: str = "dark", **_):
    m = (mode or "dark").lower().strip()
    now = _theme_now()
    if m in ("status", "get", "which", "read"):
        return "Windows is half and half (apps and the taskbar differ)." if now == "mixed" else f"Windows is in {now} mode."
    if m in ("toggle", "switch", "other", "flip"):
        m = "light" if now == "dark" else "dark"
    m = "light" if m.startswith("light") else "dark"
    if m == now:
        return f"Already in {m} mode."
    light = 1 if m == "light" else 0
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THEME_KEY, 0, winreg.KEY_SET_VALUE)
    winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, light)
    winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, light)
    winreg.CloseKey(key)
    try:                                                  # tell open windows / the taskbar right away
        res = ctypes.c_size_t()
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 0x0002, 300, ctypes.byref(res))
    except Exception:
        pass
    return f"{m.title()} mode on."


# ── power mode (Nov 9: "performance mode" / "battery saver mode") ────────────────────────────────────────────
_OVERLAY = {"saver": "961cc777-2547-4f9d-8174-7d86181b8a7a", "balanced": "00000000-0000-0000-0000-000000000000",
            "performance": "ded574b5-45a0-4f42-8737-46345c09c238"}
_PLAN_WORDS = {"performance": ("ultimate performance", "high performance", "performance"),
               "balanced": ("balanced",), "saver": ("power saver", "saver", "battery", "efficiency")}
_power_prev = [None]                   # (plan guid, overlay guid) before he changed it, for "change it back"


def _plans() -> list:
    """[(guid, name, active)] from powercfg."""
    try:
        r = subprocess.run(["powercfg", "/list"], capture_output=True, text=True, encoding="oem", errors="replace",
                           creationflags=_NO_WINDOW, timeout=15)
    except (OSError, ValueError, LookupError, subprocess.TimeoutExpired) as e:
        print(f"[Power] powercfg: {e}")
        return []
    out = []
    for line in (r.stdout or "").splitlines():
        m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\s+\((.+?)\)\s*(\*)?", line, re.I)
        if m:
            out.append((m.group(1).lower(), m.group(2).strip(), bool(m.group(3))))
    return out


class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]


def _guid(s: str):
    import uuid
    return _GUID.from_buffer_copy(uuid.UUID(s).bytes_le)


def _overlay_now() -> str | None:
    try:
        g = _GUID()
        if ctypes.windll.powrprof.PowerGetEffectiveOverlayScheme(ctypes.byref(g)) != 0:
            return None
        import uuid
        return str(uuid.UUID(bytes_le=bytes(g)))
    except Exception:
        return None


def _set_overlay(gid: str) -> bool:
    try:
        f = ctypes.windll.powrprof.PowerSetActiveOverlayScheme
        f.argtypes = [_GUID]                              # (the GUID goes by value)
        return f(_guid(gid)) == 0
    except Exception:
        return False


def _mode_name(plan_name: str, overlay: str | None) -> str:
    if plan_name.lower() == "balanced" and overlay:
        return {v: k for k, v in _OVERLAY.items()}.get(overlay, "balanced").replace("saver", "power saver")
    return plan_name


def power_mode(mode: str = "status", **_) -> str:
    m = (mode or "status").lower().strip()
    m = "performance" if re.search(r"perform|fast|gam|best|max|ultimate|high", m) else \
        "saver" if re.search(r"sav|batter|eco|efficien|low|quiet", m) else \
        "balanced" if re.search(r"balanc|normal|default|recommend|regular", m) else \
        "back" if re.search(r"back|undo|previous|before", m) else "status"
    plans = _plans()
    active = next((p for p in plans if p[2]), None)
    ov = _overlay_now()
    if m == "status":
        if not active:
            return "I couldn't read the power mode."
        return f"Power mode: {_mode_name(active[1], ov)}."
    if m == "back":
        if not _power_prev[0]:
            return "I haven't changed the power mode to put back."
        plan, prev_ov = _power_prev[0]
        subprocess.run(["powercfg", "/setactive", plan], creationflags=_NO_WINDOW, timeout=15)
        if prev_ov:
            _set_overlay(prev_ov)
        _power_prev[0] = None
        now = next((p for p in _plans() if p[2]), None)
        return f"Power mode back to {_mode_name(now[1], _overlay_now()) if now else 'how it was'}."
    def remember():                                       # (only right before a real change)
        if active and _power_prev[0] is None:
            _power_prev[0] = (active[0], ov)
    # a real plan for it if this PC has one (desktops usually have High performance / Power saver) ...
    for word in _PLAN_WORDS[m]:
        plan = next((p for p in plans if word in p[1].lower()), None)
        if plan:
            if plan[2] and (m != "balanced" or not ov or ov == _OVERLAY["balanced"]):
                return f"Already in {plan[1]}."
            remember()
            r = subprocess.run(["powercfg", "/setactive", plan[0]], capture_output=True, text=True,
                               creationflags=_NO_WINDOW, timeout=15)
            if r.returncode == 0:
                if m == "balanced":
                    _set_overlay(_OVERLAY["balanced"])
                return f"{plan[1]} on."
    # ... otherwise Windows 11's power mode slider (only works while the plan is Balanced)
    if ov == _OVERLAY[m] and active and "balanced" in active[1].lower():
        return f"Already in {_mode_name(active[1], ov)}."
    remember()
    bal = next((p for p in plans if "balanced" in p[1].lower()), None)
    if bal and not bal[2]:
        subprocess.run(["powercfg", "/setactive", bal[0]], creationflags=_NO_WINDOW, timeout=15)
    if _set_overlay(_OVERLAY[m]):
        return {"performance": "Best performance on.", "saver": "Best power efficiency on.",
                "balanced": "Balanced on."}[m]
    return "Windows wouldn't change the power mode."


def _netsh(*args) -> str:
    try:
        r = subprocess.run(["netsh", *args], capture_output=True, text=True, encoding="oem", errors="replace",
                           creationflags=_NO_WINDOW, timeout=15)
    except (subprocess.TimeoutExpired, LookupError, OSError) as e:
        return f"(netsh failed: {e})"
    return (r.stdout or "") + (r.stderr or "")


def _wifi_info() -> dict:
    out, info = _netsh("wlan", "show", "interfaces"), {}
    for line in out.splitlines():
        k, _sep, v = line.partition(" : ")
        k = k.strip().lower()
        if _sep and k in ("name", "state", "ssid", "signal") and k not in info:
            info[k] = v.strip()
    return info


_wifi_last = ["Wi-Fi"]       # the adapter's real name, remembered for turning it back on


def wifi(action: str = "status", network: str = "", **_):
    act = (action or "status").lower().strip()
    info = _wifi_info()
    if not info.get("name"):
        raw = _netsh("wlan", "show", "interfaces")
        if "location permission" in raw.lower():
            return ("Windows won't show Wi-Fi details until Location is allowed: Settings > Privacy & security > "
                    "Location, then 'Let desktop apps access your location'.")
        if act == "on":                                   # a switched-off adapter isn't listed by wlan: find it here
            names = re.findall(r"^\s*Disabled\s+\S+\s+\S+\s+(.*(?:Wi-?Fi|WLAN|Wireless).*)$",
                               _netsh("interface", "show", "interface"), re.I | re.M)
            info["name"] = names[0].strip() if names else _wifi_last[0]
        else:
            return "This PC has no Wi-Fi adapter turned on (it's probably on a cable)."
    _wifi_last[0] = info["name"]
    if act in ("status", "get"):
        if info.get("state", "").lower() == "connected":
            return f"Wi-Fi: connected to {info.get('ssid', '?')}, signal {info.get('signal', '?')}."
        return f"Wi-Fi is {info.get('state', 'not connected').lower()}."
    if act in ("networks", "list", "scan"):
        out = _netsh("wlan", "show", "networks")
        names = [l.split(":", 1)[1].strip() for l in out.splitlines() if re.match(r"\s*SSID \d+\s*:", l)]
        names = [n for n in dict.fromkeys(names) if n]
        return ("Wi-Fi networks nearby: " + ", ".join(names[:12]) + ".") if names else "I can't see any Wi-Fi networks."
    if act == "disconnect":
        _netsh("wlan", "disconnect", f"interface={info['name']}")
        return "Disconnected from Wi-Fi."
    if act == "connect":
        out = _netsh("wlan", "show", "profiles")
        saved = [l.split(":", 1)[1].strip() for l in out.splitlines() if "All User Profile" in l]
        low = {x.lower(): x for x in saved}
        pick = low.get(_best(network, list(low)) or "") if network else (saved[0] if len(saved) == 1 else None)
        if not pick:
            return ("Which network? Saved ones: " + ", ".join(saved) + ".") if saved else "There are no saved Wi-Fi networks."
        r = _netsh("wlan", "connect", f"name={pick}", f"interface={info['name']}")
        return f"Connecting to {pick}." if "success" in r.lower() else f"Couldn't connect to {pick}: {r.strip()[:120]}"
    state = "enabled" if act == "on" else "disabled"
    r = subprocess.run(["netsh", "interface", "set", "interface", info["name"], state],
                       capture_output=True, text=True, creationflags=_NO_WINDOW)
    if r.returncode == 0:
        if act == "on" and "software off" in _netsh("wlan", "show", "interfaces").lower():
            return "The adapter's on, but Wi-Fi itself is switched off in Quick Settings. Turn it on there."
        return f"Wi-Fi {act}."
    if act == "off":                                      # switching the adapter needs admin rights; disconnecting doesn't
        _netsh("wlan", "disconnect", f"interface={info['name']}")
        return "Windows needs admin rights to switch Wi-Fi off, so I disconnected it instead."
    return f"Couldn't turn Wi-Fi on: {(r.stdout or r.stderr).strip()[:120]}"


def clipboard(text: str | None = None, **_):
    import pyperclip
    if text is None:
        c = pyperclip.paste()
        return c[:4000] if c else "Clipboard is empty."
    pyperclip.copy(text)
    return "Copied."


def keyboard(text: str = "", keys: str = "", press_enter: bool = False, **_):
    """Only for when the user explicitly asks to type or press keys."""
    import ctypes
    from ctypes import wintypes
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.windll.user32.GetForegroundWindow(), ctypes.byref(pid))
    if pid.value == os.getpid():
        return ("Not typed: the window in front is Jarvis's own, so it would just land in his chat box. Ask the "
                "user to click into the app they want first.")
    import pyautogui
    import pyperclip
    if text:
        old = pyperclip.paste()
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.15)
        pyperclip.copy(old)
    if keys:
        parts = [k.strip().lower() for k in keys.split("+")]
        pyautogui.hotkey(*parts) if len(parts) > 1 else pyautogui.press(parts[0])
    if press_enter:
        pyautogui.press("enter")
    return "Done."


TOOLS = {
    "open_app": open_app, "find_installed_apps": find_installed_apps, "close_app": lambda app_name="", **_: close_app(app_name=app_name),
    "running_apps": running_apps,
    "window": window, "volume": volume, "media": media, "brightness": brightness,
    "system_status": system_status, "power": power, "open_target": open_target, "theme": theme,
    "wifi": wifi, "clipboard": clipboard, "keyboard": keyboard, "audio_device": audio_device,
    "power_mode": power_mode,
}


def _s(desc, **props):
    return {"type": "object", "properties": props}


S, I, B = ({"type": "string"}, {"type": "integer"}, {"type": "boolean"})


def _p(t, d):
    return {**t, "description": d}


DECLARATIONS = [
    {"name": "open_app", "description": "Launch any installed app instantly by name (Chrome, Discord, Spotify, Steam, a game...). Direct launch, no typing.",
     "parameters": {"type": "object", "properties": {"app_name": _p(S, "App name as the user said it")}, "required": ["app_name"]}},
    {"name": "find_installed_apps", "description": "Search installed app names when open_app can't find something.",
     "parameters": {"type": "object", "properties": {"search": _p(S, "Part of the name")}}},
    {"name": "running_apps", "description": "See which apps are running RIGHT NOW, including ones hidden in the system tray/background (Steam, Discord...). Pass search to check one app. ALWAYS use this before saying whether an app is open or closed.",
     "parameters": {"type": "object", "properties": {"search": _p(S, "Optional app to check, e.g. 'steam'")}}},
    {"name": "close_app", "description": "Close a running app by its name (e.g. 'steam', 'discord', 'chrome'). Use the exact app the user named; never guess a different app. For a few apps (the Claude app, File Explorer, a terminal, Python) it first says what closing does and asks: if the user then says yes / insists, call again with confirmed=true. Only Windows' core parts are refused.",
     "parameters": {"type": "object", "properties": {"app_name": S, "confirmed": _p({"type": "boolean"}, "true only after the user said yes to closing that app")}, "required": ["app_name"]}},
    {"name": "window", "description": ("Window management: list open windows; focus / minimize / maximize / restore / close a window "
                    "by title; snap_left / snap_right / other_monitor (move to the next screen) for a NAMED window (or "
                    "the one in front if no title); to_monitor = put an app's window on a PARTICULAR screen (monitor: "
                    "left / right / middle / main / 1-3 counted from the left), opening the app first if it isn't open "
                    "('put Spotify on my right monitor': title='Spotify'; title = the app's name, not its window "
                    "title); minimize_all (show desktop) and bring_back (restore exactly the "
                    "windows minimize_all hid: 'bring them back')."),
     "parameters": {"type": "object", "properties": {"action": _p(S, "list | focus | minimize | maximize | restore | close | snap_left | snap_right | other_monitor | to_monitor | minimize_all | bring_back"), "title": _p(S, "Part of the window title (to_monitor: the app's name)"), "monitor": _p(S, "to_monitor: left | right | middle | main | 1 | 2 | 3")}, "required": ["action"]}},
    {"name": "volume", "description": ("PC master volume: get, set (level 0-100), up/down (level = step, default 10), mute, unmute, "
                    "toggle_mute, undo ('put the volume back', 'change it back': back to how it was before your last "
                    "round of changes)."),
     "parameters": {"type": "object", "properties": {"action": _p(S, "get | set | up | down | mute | unmute | toggle_mute | undo"), "level": I}, "required": ["action"]}},
    {"name": "audio_device", "description": ("Which speakers / headphones (or mic) Windows uses. list = what sound is going through "
                    "now and what's connected; switch (device = part of its name: 'AirPods', 'speakers', 'headphones', "
                    "'monitor') = 'play it through my speakers', 'switch to my AirPods'; back = switch back. mic=true for "
                    "the Windows default microphone (what Discord and other apps use when set to Default); the mic YOU "
                    "listen on is mic_input instead. For CONNECTING Bluetooth headphones use the bluetooth tool."),
     "parameters": {"type": "object", "properties": {"action": _p(S, "list | switch | back"), "device": S, "mic": B}}},
    {"name": "media", "description": "Media keys for whatever is playing (YouTube, Spotify, VLC): play_pause, next, previous, stop.",
     "parameters": {"type": "object", "properties": {"action": _p(S, "play_pause | next | previous | stop")}, "required": ["action"]}},
    {"name": "brightness", "description": ("Screen brightness of EACH monitor (laptop screen and external monitors). Omit "
                    "level/change to read them all. level sets 0-100; change adjusts (+/-), each monitor from its own level. "
                    "monitor = which one: a number ('2'), 'main', 'second', 'laptop', part of its name, or empty/'all'. "
                    "action 'save' = remember the current levels ('save my brightness'); 'restore' = put them back "
                    "('put my brightness back', 'change it back'); 'undo' = only undo your last round of changes."),
     "parameters": {"type": "object", "properties": {"level": I, "change": I, "monitor": S,
                                                     "action": _p(S, "save | restore | undo (else read / set)")}}},
    {"name": "system_status", "description": "CPU, RAM, disk, battery, uptime and top memory users.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "power", "description": "lock, sleep, screen_off, shutdown, restart, log_off, or cancel a pending shutdown. Only when the user clearly asks.",
     "parameters": {"type": "object", "properties": {"action": _p(S, "lock | sleep | screen_off | shutdown | restart | log_off | cancel"), "delay_seconds": I}, "required": ["action"]}},
    {"name": "open_target", "description": "Open a website (youtube.com or full URL) in the user's normal browser, a browser page like 'opera://history' or 'opera://downloads' (the user's browser is Opera GX), a folder ('downloads', 'documents', any path), a file, or a Windows settings page (e.g. 'ms-settings:display', 'ms-settings:sound').",
     "parameters": {"type": "object", "properties": {"target": S}, "required": ["target"]}},
    {"name": "power_mode", "description": ("Windows power mode: 'performance mode' / 'max performance' -> performance; "
                    "'battery saver' / 'power saver' / 'eco mode' -> saver; balanced; status = which one it's on; back = "
                    "what it was before you changed it. (Not shutdown / sleep: that's the power tool.)"),
     "parameters": {"type": "object", "properties": {"mode": _p(S, "performance | balanced | saver | status | back")}, "required": ["mode"]}},
    {"name": "theme", "description": "Windows dark / light mode: set it, toggle it, or status to say which it's in.",
     "parameters": {"type": "object", "properties": {"mode": _p(S, "dark | light | toggle | status")}, "required": ["mode"]}},
    {"name": "wifi", "description": ("Wi-Fi: status (network + signal), networks (what's nearby), connect (network = a saved "
                    "network's name), disconnect, on, off."),
     "parameters": {"type": "object", "properties": {"action": _p(S, "status | networks | connect | disconnect | on | off"), "network": S}, "required": ["action"]}},
    {"name": "clipboard", "description": ("Read the clipboard, or copy text to it: anything at all, like an ID or link "
                                           "you just read off their screen, a name, an address, a reply. When they "
                                           "say 'copy that' / 'put it on my clipboard', do it with this (Ctrl+V "
                                           "then pastes it)."),
     "parameters": {"type": "object", "properties": {"text": _p(S, "Text to copy; omit to read")}}},
    {"name": "keyboard", "description": "Type text and/or press a key combo in the focused app. ONLY when the user explicitly asks you to type or press keys.",
     "parameters": {"type": "object", "properties": {"text": S, "keys": _p(S, "e.g. 'ctrl+t', 'enter'"), "press_enter": B}}},
]
