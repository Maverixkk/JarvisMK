"""PHONE PIN, AT THE ACTION (Nov 17, the owner: "i want an option to make him not ask for the code and also have him
only ask for specific things or certain features and to make it super secure i want it to block him from doing it
not from deciding to do it unless he has the code like its stopped at the action and i also want him to try and
stop it if he knows he cant without it, and make there no workarounds like if i wanted a ss on my monitor and he
said no i cant just ask him to do steps one at a time to do it or even through a different app").

His choices (Nov 17): all four groups locked by default; "Strict" for workarounds; "keypad at the action, else
stop everything".

How it works, for requests from the PHONE only (at the PC nothing ever asks):
  * Every tool belongs to a group: see (screen, camera, mic, pressing on screen), read (messages, email,
    notifications, history, chats), files (files, IP, location, storage), damage (close, delete, lock, end), or
    "control": the general tools that could rebuild any of those step by step (keyboard, typing / pressing in apps,
    multi-step tasks, scheduling something for later, running code, his own settings). A tool not in the list
    counts as control (anything new is locked until it's sorted).
  * The check is AT THE ACTION: in front of every tool when it runs (whether the AI picked it or an instant
    phrase did), and again in front of the screen / camera capture itself (mss, PIL, pyautogui, OpenCV) and the
    keys that make screenshots. Deciding to do something costs nothing; doing it needs the PIN.
  * Locked + no PIN in the last 15 min -> the keypad shows on the phone right then. Right PIN -> it goes ahead
    (and everything is unlocked for 15 min, rolling). No PIN -> it's blocked, and so is every other locked thing
    for the rest of that request (one keypad per request, no trying another way), and he's told to stop and say
    it needs the PIN.
  * Strict: "control" tools are locked whenever ANY group is locked, because they can rebuild any of them.
  * Settings: a master switch (off = he never asks) and one switch per group. They can only be changed at the PC
    (Settings window), never from the phone or by the AI.
Hard rules stay whatever the switches say: the phone never shuts down / restarts the PC, and disarming System Lock
always takes the PIN.
"""
from __future__ import annotations

import inspect
import json
import re
import sys
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "phone_pin.json"

GROUPS = {
    "see": ("Seeing and hearing", "Screenshots, looking at the screen, pressing on screen, camera, mic"),
    "read": ("Reading your stuff", "Messages, Discord, email, notifications, browser history, Claude chats"),
    "files": ("Files and location", "Finding, opening or sending files; IP, location, storage"),
    "damage": ("Damage", "Closing apps, deleting, ending tasks, protocols, locking"),
}
# Nov 21 ("you can't say yes and no to specific ones… they should not be grouped up like that"): each thing has its
# own switch now; the groups above are only headings. Every switch starts on (asked Nov 21).
ITEMS = [
    ("screenshots", "see", "Screenshots", "Taking or sending a screenshot"),
    ("screen", "see", "Looking at your screen", "Seeing your screen to answer, co-work, chess help"),
    ("press", "see", "Pressing on your screen", "Clicking things or controlling your screen"),
    ("camera", "see", "Camera", "Your webcam or a camera app"),
    ("mic", "see", "Microphone", "Listening for a song, voice training"),
    ("recording", "see", "Recording", "Clips, screen recorders, remote-desktop apps"),
    ("messages", "read", "Discord messages", "Reading or sending them"),
    ("email", "read", "Email", "Your Gmail"),
    ("notifications", "read", "Notifications", "Your Windows notifications"),
    ("browser", "read", "Browser", "Open tabs, history and videos"),
    ("claude", "read", "Claude chats", "Your Claude app"),
    ("calendar", "read", "Calendar and contacts", ""),
    ("activity", "read", "What you've been doing", "What's open, played or playing, your week"),
    ("memory", "read", "His memory of you", "What he remembers about you"),
    ("clipboard", "read", "Clipboard", "What you copied"),
    ("files", "files", "Your files", "Finding, opening or sending them"),
    ("pcinfo", "files", "Location and PC info", "IP address, location, Wi-Fi, storage"),
    ("installers", "files", "Installers", "Running a program's installer"),
    ("close", "damage", "Closing apps", "Closing apps and windows"),
    ("delete", "damage", "Deleting", "Deleting things (to the Recycle Bin)"),
    ("power", "damage", "Locking and protocols", "Locking the PC, sleep mode, the protocols"),
    ("jarvis", "damage", "Restarting Jarvis", "Restarting or shutting Jarvis down"),
]
try:                                             # Nov 23: the Claude app is the owner's only (edition.py)
    import edition as _edition
    if _edition.public():
        ITEMS = [it for it in ITEMS if it[0] != "claude"]
        GROUPS["read"] = ("Reading your stuff", "Messages, Discord, email, notifications, browser history")
except Exception:
    pass
ITEM_GROUP = {k: g for k, g, _t, _w in ITEMS}
DEFAULTS = {"on": True, **{k: True for k, *_ in ITEMS}}
_TOOL_ITEM = {
    "take_screenshot": "screenshots", "screen_process": "screen", "cowork": "screen", "chess_help": "screen",
    "live_camera": "camera",
    "press_on_screen": "press", "use_screen": "press", "identify_song": "mic", "voice_training": "mic",
    "clip_that": "recording", "clip_settings": "recording",
    "discord_read": "messages", "discord_message": "messages", "send_message": "messages", "gmail": "email",
    "notifications": "notifications", "browser_history": "browser", "browser_tab": "browser",
    "browser_video": "browser", "browser_watch": "browser", "ask_claude": "claude", "calendar": "calendar",
    "contacts": "calendar", "my_activity": "activity", "how_ive_changed": "activity", "weekly_recap": "activity", "briefing": "activity",
    "gaming": "activity", "running_apps": "activity", "media_now": "activity", "memory_note": "memory",
    "brain_search": "memory", "jarvis_info": "memory", "player_feedback": "memory", "clipboard": "clipboard",
    "find_files": "files", "recent_files": "files", "file_controller": "files", "file_processor": "files",
    "clip_files": "files", "pc_info": "pcinfo", "wifi": "pcinfo", "run_installer": "installers",
    "close_app": "close", "power": "power", "barn_door_protocol": "power", "steel_door_protocol": "power",
    "intruder_protocol": "power", "jarvis_power": "power", "restart_jarvis": "jarvis", "shutdown_jarvis": "jarvis",
    "game_updater": "delete", "tracking": "delete",
}

# ── which group each tool is in (None = never locked) ──────────────────────────────────────────────────────────
SAFE = None
_TOOLS = {
    # seeing and hearing
    "screen_process": "see", "take_screenshot": "see", "press_on_screen": "see", "chess_help": "see",
    "cowork": "see", "live_camera": "see", "identify_song": "see", "clip_that": "see", "voice_training": "see",
    # reading your stuff
    "discord_read": "read", "gmail": "read", "notifications": "read", "browser_history": "read",
    "browser_tab": "read", "browser_video": "read", "browser_watch": "read", "calendar": "read",
    "contacts": "read", "my_activity": "read", "how_ive_changed": "read", "weekly_recap": "read", "briefing": "read",
    "player_feedback": "read", "ask_claude": "read", "memory_note": "read", "brain_search": "read",
    "jarvis_info": "read", "clipboard": "read", "discord_message": "read", "send_message": "read",
    "gaming": "read", "running_apps": "read", "media_now": "read",
    # files and location
    "find_files": "files", "recent_files": "files", "file_controller": "files", "file_processor": "files",
    "clip_files": "files", "pc_info": "files", "wifi": "files", "run_installer": "files",
    # damage
    "close_app": "damage", "power": "damage", "barn_door_protocol": "damage", "steel_door_protocol": "damage",
    "intruder_protocol": "damage", "restart_jarvis": "damage", "shutdown_jarvis": "damage",
    # general control: can rebuild any of the above, so locked while anything is (Strict)
    "keyboard": "control", "app_control": "control", "agent_task": "control", "task": "control",
    "schedule_command": "control", "code_helper": "control", "dev_agent": "control", "background_brain": "control",
    "jarvis_settings": "control", "control_center": "control", "browser_control": "control",
    "computer_control": "control", "computer_settings": "control", "desktop_control": "control",
    "save_memory": "control",
    # never locked: they can't show, read, find or break anything
    "ai_budget": SAFE, "app_volume": SAFE, "audio_device": SAFE, "backup": SAFE, "birthdays": SAFE,
    "brain_learn": SAFE, "brightness": SAFE, "clip_settings": SAFE, "coding_session": SAFE, "days_until": SAFE,
    "discord_control": SAFE, "easy_interrupt": SAFE, "failure_report": SAFE, "feature_request": SAFE,
    "find_installed_apps": SAFE, "flight_finder": SAFE, "game_updater": SAFE, "get_to_know": SAFE,
    "homework": SAFE, "instant_shortcuts": SAFE, "jarvis_power": SAFE, "media": SAFE, "mic_input": SAFE,
    "night_voice": SAFE, "open_app": SAFE, "open_connect_accounts": SAFE, "open_target": SAFE, "other_one": SAFE,
    "power_mode": SAFE, "pronounce": SAFE, "quiz_me": SAFE, "recommend_video": SAFE, "reminder": SAFE,
    "research": SAFE, "restore_setup": SAFE, "roblox_game": SAFE, "routine": SAFE, "send_to_phone": SAFE,
    "set_browser": SAFE, "silence_notifications": SAFE, "smart_home": SAFE, "snap_window": SAFE,
    "speaker_check": SAFE, "spotify": SAFE, "steam": SAFE, "steam_sales": SAFE, "stop_asking": SAFE,
    "system_status": SAFE, "theme": SAFE, "timer": SAFE, "tracking": SAFE, "volume": SAFE, "watch_app": SAFE,
    "watchdog_quiet": SAFE, "weather_alerts": SAFE, "weather_report": SAFE, "web_search": SAFE, "window": SAFE,
    "youtube_music": SAFE, "youtube_video": SAFE, "dnd": SAFE, "wallpaper": SAFE, "dot_style": SAFE,
    "no_ai_mode": SAFE, "whats_new": SAFE, "terms_of_use": SAFE, "use_screen": "control", "attitude_mode": SAFE,
    "report_bug": SAFE, "online_update": SAFE, "krillion_answer": SAFE,
    "memory_behind_it": SAFE,      # (b331: shows / deletes one of Jarvis's own memory lines, a copy is kept)
}

# apps / pages that capture, record, share or hand over the screen
_CAPTURE_APPS = re.compile(r"snip|screen ?clip|screenshot|share ?x|greenshot|lightshot|obs\b|obs studio|streamlabs|"
                           r"xsplit|bandicam|camtasia|game ?bar|xbox game bar|nvidia|geforce|shadowplay|medal|outplayed|"
                           r"teamviewer|anydesk|parsec|rustdesk|remote desktop|mstsc|quick ?assist|chrome remote|"
                           r"splashtop|steam link|moonlight|sunshine|loom|zoom|teams|skype|camera|webcam|"
                           r"ms-screenclip|ms-screensketch|ms-camera|ms-gamebar|remotedesktop", re.I)
# keys that take a picture of the screen or start recording it
_CAPTURE_KEYS = re.compile(r"print\s*screen|prt\s*sc|prtscn|\bsnapshot\b|win(?:dows)?\s*\+\s*shift\s*\+\s*[sr]\b|"
                           r"win(?:dows)?\s*\+\s*alt\s*\+\s*(?:r|g|prt)|win(?:dows)?\s*\+\s*g\b", re.I)


# anything that would run code (a script or program written / opened from the phone could do anything), and the
# PIN's own files
_RUNS_CODE = re.compile(r"\.(?:bat|cmd|ps1|psm1|vbs|vbe|js|jse|wsf|wsh|hta|exe|scr|msi|msix|py|pyw|lnk|reg|"
                        r"ahk|jar)\b|\b(?:powershell|pwsh|cmd\.exe|wscript|cscript|mshta|rundll32|regsvr32|python)\b",
                        re.I)
_PROTECTED = re.compile(r"phone_pin\.json|api_keys\.json|phone_guard|pinpad", re.I)


def _strings(a: dict) -> str:
    return " ".join(str(v) for v in a.values() if isinstance(v, (str, int, float)))


def group_of(name: str, args: dict | None = None) -> str | None:
    """The group a call belongs to, or None when it's never locked."""
    a = dict(args or {})
    act = str(a.get("action") or "").lower()
    text = _strings(a)
    if _PROTECTED.search(text):
        return "control"                                   # (the PIN's own settings / keys: never from the phone)
    if name not in ("web_search", "spotify", "youtube_music", "youtube_video", "steam", "roblox_game") and \
            _RUNS_CODE.search(text):
        return "control"                                   # (a script / program could rebuild anything)
    if name in ("open_app", "open_target"):
        what = str(a.get("app_name") or a.get("target") or "")
        return "see" if _CAPTURE_APPS.search(what) else None
    if name == "send_to_phone":
        if act in ("screenshot", "window", "screen", "camera", "photo"):
            return "see"
        if act in ("file", "files"):
            return "files"
        return None
    if name == "window":
        if act == "close":
            return "damage"
        if act in ("list", ""):
            return "read"                                  # (window titles show what's open)
        return None
    if name == "routine" and (a.get("commands") or act in ("create", "add", "make", "edit", "save")):
        return "control"                                   # (a routine full of commands can run anything later)
    if name == "desktop_control" and act in ("wallpaper", "set_wallpaper"):
        return None
    if name == "ai_keys":
        return None if act in ("status", "") else "control"     # (reading the order is fine; changing it isn't)
    if name == "use_screen" and act in ("stop", "status"):
        return None                                        # (Nov 20: stopping screen control is never locked)
    if name == "clip_settings" and act in ("on", "start"):
        return "see"
    if name == "game_updater" and act in ("uninstall", "remove", "delete"):
        return "damage"
    if name == "file_controller" and act in ("delete", "remove", "recycle"):
        return "damage" if not _locked("files", "files") else "files"
    if name == "tracking" and act in ("delete", "clear", "erase"):
        return "damage"
    if name == "jarvis_power" and act in ("sleep",):
        return "damage"                                    # (sleep mode stops the phone link answering)
    if name in _TOOLS:
        return _TOOLS[name]
    return "control"                                       # unknown / new tool: locked until it's sorted


def item_of(name: str, args: dict | None = None, group: str | None = None) -> str | None:
    """The single switch a call needs (Nov 21), or None to go by its whole group (control / never locked)."""
    if group is None or group == "control":
        return None
    a = dict(args or {})
    act = str(a.get("action") or "").lower()
    if name == "send_to_phone":
        return {"camera": "camera", "photo": "camera", "file": "files", "files": "files"}.get(act, "screenshots")
    if name in ("open_app", "open_target"):
        what = str(a.get("app_name") or a.get("target") or "")
        return "camera" if re.search(r"camera|webcam", what, re.I) else "recording"
    if name == "window":
        return "close" if act == "close" else "activity"
    if name == "file_controller" and group == "damage":
        return "delete"
    item = _TOOL_ITEM.get(name)
    return item if item and ITEM_GROUP.get(item) == group else None


# ── settings (config/phone_pin.json; changeable only at the PC) ─────────────────────────────────────────────────
def settings() -> dict:
    """{"on", each item, and each group = True if any of its items is on}. Every switch starts on."""
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    out = {"on": bool(d.get("on", True))}
    for k, g, *_ in ITEMS:
        out[k] = bool(d.get(k, True))                      # (every switch starts on: "make them all on by default")
    for g in GROUPS:
        out[g] = any(out[k] for k, gg, *_ in ITEMS if gg == g)
    return out


def save(key: str, value: bool) -> bool:
    """Only from the PC's Settings window: never while a phone request is running."""
    if key not in DEFAULTS and key not in GROUPS:
        return False
    if in_phone_request():
        print(f"[Phone PIN] ✋ refused to change {key!r} during a phone request")
        return False
    cur = settings()
    d = {k: cur[k] for k in DEFAULTS}                      # (only "on" and the single switches are kept)
    if key in GROUPS:                                      # (a whole group at once: every switch in it)
        for k, g, *_ in ITEMS:
            if g == key:
                d[k] = bool(value)
    else:
        d[key] = bool(value)
    try:
        FILE.parent.mkdir(exist_ok=True)
        FILE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"[Phone PIN] couldn't save: {e}")
        return False
    print(f"[Phone PIN] {key} -> {'on' if value else 'off'}")
    return True


def _locked(group: str | None, item: str | None = None) -> bool:
    if group is None:
        return False
    s = settings()
    if not s["on"]:
        return False
    if group == "control":                                 # Strict: locked while ANY switch is
        return any(s[k] for k, *_ in ITEMS)
    if item in ITEM_GROUP:                                 # (Nov 21: its own switch)
        return bool(s[item])
    return bool(s.get(group, True))


# ── is this a phone request? (set by main.py) ───────────────────────────────────────────────────────────────────
CONTEXT = [lambda: False]       # True while the current thread is working on a request from the phone
_state = threading.local()
_req = {"denied": False, "what": "", "id": 0}


def in_phone_request() -> bool:
    try:
        return bool(CONTEXT[0]())
    except Exception:
        return False


def new_request():
    """Called by main.py when a request starts: a block only lasts for the request it happened in."""
    _req.update(denied=False, what="", id=_req["id"] + 1, passed=set())


def _unlocked() -> bool:
    try:
        import pinpad
        return pinpad.recently_ok()
    except Exception:
        return False


def _ask_pin(what: str) -> bool:
    """The keypad on the phone, right now. Fails closed."""
    try:
        import phone_link
        import pinpad
        link = phone_link._link
        if pinpad.is_blocked() or link is None:
            return False
        link.send(f"That needs your PIN, sir: {what}.")
        return bool(pinpad.challenge(link.send, link.channel))
    except Exception as e:
        print(f"[Phone PIN] keypad failed: {e}")
        return False


def allowed(group: str | None, what: str, item: str | None = None) -> bool:
    """THE check, at the action. True = go ahead."""
    if not in_phone_request():
        return True
    if not _locked(group, item):
        if item is not None:                               # (Nov 21: the tool's own switch let it through, so the
            _req.setdefault("passed", set()).add(group)    #  screen grab it does next isn't asked about again)
        return True
    if _unlocked():
        try:
            import pinpad
            pinpad.touch()
        except Exception:
            pass
        return True
    if _req["denied"]:                                     # already said no in this request: no second keypad
        print(f"[Phone PIN] ✋ blocked ({group}, after an earlier no): {what}")
        return False
    if getattr(_state, "asking", False):
        return False
    _state.asking = True
    try:
        ok = _ask_pin(what)
    finally:
        _state.asking = False
    if not ok:
        _req.update(denied=True, what=what)
        print(f"[Phone PIN] ✋ blocked ({group}): {what} — the rest of this request is blocked too")
    return ok


BLOCKED = ("BLOCKED — {what} needs the phone PIN (the user's own setting) and it wasn't entered, so nothing was done. "
           "STOP this request now: do not try any other way (other tools, other apps, typing keys, doing it step by "
           "step, scheduling it for later); every one of those is blocked too. Tell them in one line that it needs "
           "their PIN, and that it'll work once they enter it.")


def check_tool(name: str, args: dict | None = None) -> str | None:
    """main.py, before any tool runs: None = go ahead, else the message to give the AI."""
    g = group_of(name, args)
    what = _describe(name, g)
    return None if allowed(g, what, item_of(name, args, g)) else BLOCKED.format(what=what)


def _describe(name: str, group: str | None) -> str:
    label = {"see": "looking at or using your screen / camera", "read": "reading your messages and accounts",
             "files": "your files and location", "damage": "closing, deleting or locking things",
             "control": "general PC control (keys, apps, tasks)"}.get(group or "", "that")
    return f"{name.replace('_', ' ')} ({label})"


# ── the same check wrapped round the tool functions themselves (so instant phrases can't skip it) ────────────────
def _wrap(fn, name: str):
    if getattr(fn, "_phone_guarded", False):
        return fn
    try:
        sig = inspect.signature(fn)
    except Exception:
        sig = None

    def guarded(*a, **k):
        args = dict(k)
        if sig is not None and a:
            try:
                args = dict(sig.bind_partial(*a, **k).arguments)
                args.update(args.pop("kwargs", {}) or {})
                if isinstance(args.get("parameters"), dict):
                    args.update(args["parameters"])
            except Exception:
                pass
        g = group_of(name, args)
        if not allowed(g, _describe(name, g), item_of(name, args, g)):
            return (f"NOT DONE: that needs your PIN from the phone ({_describe(name, g)}), and it wasn't entered. "
                    "Nothing was done.")
        return fn(*a, **k)
    try:
        import functools
        functools.update_wrapper(guarded, fn)           # (keeps its name, docs and any attributes set on it)
    except Exception:
        guarded.__name__ = getattr(fn, "__name__", name)
    guarded._phone_guarded = True
    return guarded


def guard_registry(tools: dict, module=None):
    """Wrap every function in a TOOLS dict (and the same function on its module, which is what instant phrases
    call)."""
    for name, fn in list((tools or {}).items()):
        if not callable(fn):
            continue
        g = _wrap(fn, name)
        tools[name] = g
        mod = module or sys.modules.get(getattr(fn, "__module__", "") or "")
        attr = getattr(fn, "__name__", "")
        if mod is not None and attr and getattr(mod, attr, None) is fn:
            setattr(mod, attr, g)


# ── the capture itself (whatever route reached it) ──────────────────────────────────────────────────────────────
def _capture_ok(kind: str) -> bool:
    if kind == "screen" and "see" in _req.get("passed", set()):
        return True                                        # (a tool whose own switch is off already took this turn)
    return allowed("see", {"screen": "taking a picture of your screen", "camera": "using your camera"}[kind],
                   "camera" if kind == "camera" else "screenshots")


def _patch_capture():
    try:
        import mss.base as mb
        orig = mb.MSSBase.grab
        if not getattr(orig, "_phone_guarded", False):
            def grab(self, *a, **k):
                if not _capture_ok("screen"):
                    raise PermissionError("blocked: needs the phone PIN")
                return orig(self, *a, **k)
            grab._phone_guarded = True
            mb.MSSBase.grab = grab
    except Exception as e:
        print(f"[Phone PIN] mss: {e}")
    try:
        from PIL import ImageGrab
        orig_ig = ImageGrab.grab
        if not getattr(orig_ig, "_phone_guarded", False):
            def ig(*a, **k):
                if not _capture_ok("screen"):
                    raise PermissionError("blocked: needs the phone PIN")
                return orig_ig(*a, **k)
            ig._phone_guarded = True
            ImageGrab.grab = ig
    except Exception as e:
        print(f"[Phone PIN] PIL: {e}")
    try:
        import pyautogui
        orig_pa = pyautogui.screenshot
        if not getattr(orig_pa, "_phone_guarded", False):
            def pa(*a, **k):
                if not _capture_ok("screen"):
                    raise PermissionError("blocked: needs the phone PIN")
                return orig_pa(*a, **k)
            pa._phone_guarded = True
            pyautogui.screenshot = pa
    except Exception:
        pass
    try:
        import cv2
        orig_vc = cv2.VideoCapture
        if not getattr(orig_vc, "_phone_guarded", False):
            def vc(*a, **k):
                if not _capture_ok("camera"):
                    raise PermissionError("blocked: needs the phone PIN")
                return orig_vc(*a, **k)
            vc._phone_guarded = True
            cv2.VideoCapture = vc
    except Exception:
        pass


def _patch_keys():
    """Keys that take a screenshot / start recording, however they're sent."""
    try:
        from actions import winutil
        orig = winutil.keys
        if getattr(orig, "_phone_guarded", False):
            return

        def keys(*combo):
            if _CAPTURE_KEYS.search("+".join(str(c) for c in combo)) and not allowed("see", "screenshot keys", "screenshots"):
                raise PermissionError("blocked: needs the phone PIN")
            return orig(*combo)
        keys._phone_guarded = True
        winutil.keys = keys
    except Exception as e:
        print(f"[Phone PIN] keys: {e}")


def install(main_tools: list | None = None):
    """Once at start (main.py): capture hooks, key hooks, and every tool registry wrapped."""
    _patch_capture()
    _patch_keys()
    if main_tools is None:                                 # every loaded module with a TOOLS table
        main_tools = []
        for m in list(sys.modules.values()):
            try:                                           # (Nov 20: some libraries' lazy modules raise on any
                t = getattr(m, "TOOLS", None)              #  unknown name, e.g. "No module named 'no_Cryptodome'",
                name = str(getattr(m, "__name__", "") or "")   #  which stopped the whole phone link starting)
            except Exception:
                continue
            if m is not None and isinstance(t, dict) and not name.startswith(("phone_guard",)):
                main_tools.append((t, m))
    n = 0
    for tools, mod in main_tools:
        guard_registry(tools, mod)
        n += len(tools)
    s = settings()
    print("[Phone PIN] " + ("off: the phone never asks for the PIN" if not s["on"] else
                            "on for: " + ", ".join(t for k, _g, t, _w in ITEMS if s[k]) + " (at the action)")
          + f"; {n} tool functions guarded")

