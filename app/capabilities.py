"""CAPABILITIES (Nov 21, asked for: "add a section called… capabilitys… the option to turn off controlling my PC, and then
the option to turn off… deleting stuff, or turn on deleting stuff… a master… all capabilities… that just turns
everything on… he's allowed to do anything when you say to", and then "you need to take great measures to make sure
that these settings are not just surface level suggestions to him, they need to cut it and block it completely").

Settings -> Capabilities. Each thing is on or off; "Full access" turns everything on at once (he still only acts when
asked). Saved in config/capabilities.json. Changing them: only in the Settings window, never by voice, the AI or the
phone.

How it's enforced (several layers, so a switch can't be talked or worked around):
  1. Every tool, at the moment it runs (main._execute_tool -> check_tool) AND wrapped round the tool functions
     themselves (guard_registry), so instant phrases can't skip it. A tool nobody has sorted counts as "Control my PC".
  2. Underneath the tools, in Jarvis's own process (install()):
       * mouse and keyboard: Windows' SetCursorPos / mouse_event / SendInput / keybd_event (pyautogui and screen
         control go through these) refuse while "Control my PC" is off, unless the tool running right now has its own
         capability on (typing a message you asked to send counts as "Send messages"). Media and volume keys always
         work.
       * programs he starts: shutdown / restart / log off, taskkill / Stop-Process, locking, installers (.msi, setup
         exes) and PowerShell / cmd running deletes are refused when their switch is off.
       * ending programs (psutil kill / terminate, os.kill): only his own while "Close apps" is off.
       * the Recycle Bin (send2trash): refused while "Delete to the Recycle Bin" is off (his own cache files excepted).
       * permanent deleting: no_delete.py's guards stay on unless "Delete permanently" is on.
  3. The AI is told which are off (note()), so he says so instead of trying. A blocked call tells him to stop and
     not look for another way.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "capabilities.json"

# (key, title, what, on by default, built)
CAPS = [
    ("control", "Control my PC", "Mouse, keyboard and screen control, typing into apps", True, True),
    ("recycle", "Delete to the Recycle Bin", "Files and folders, so you can get them back",
     True, True),
    ("close", "Close apps and end tasks", "Closing apps and windows, ending stuck programs", True, True),
    ("settings", "Change Windows settings", "Volume, brightness, Wi-Fi, Bluetooth, wallpaper, display", True, True),
    ("code", "Run code he writes", "The coding helper and the developer agent", True, True),
    ("messages", "Send messages and email", "Discord and email", True, True),
    ("lock", "Lock, sleep and the protocols", "Locking the PC, sleep, the security protocols", True, True),
    ("install", "Install and uninstall programs", "Running an installer you asked for, removing games", True, True),
    ("shutdown", "Shut down or restart the PC", "At the PC only", True, True),
    ("live_camera", "Live camera", "Watching you through the webcam when you ask", True, True),
    ("self_settings", "Change his own settings", "Adjusting his settings without asking you first", True, True),
    ("delete", "Delete permanently", "Emptying the Recycle Bin, Shift+Delete, code that deletes for real", False, True),
    ("download", "Download files", "Saving files from the internet to your PC", False, False),
    ("commands", "Run any command", "PowerShell for anything he has no tool for", False, False),
]
TITLE = {k: t for k, t, *_ in CAPS}
DEFAULT = {k: d for k, _t, _w, d, _b in CAPS}
BUILT = {k: b for k, _t, _w, _d, b in CAPS}

_local = threading.local()          # the capability of the tool running on this thread right now
_lock = threading.Lock()


# ── settings ───────────────────────────────────────────────────────────────────────────────────────────────────
def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def full() -> bool:
    return bool(_load().get("full", False))


def state() -> dict:
    d = _load()
    out = {"full": bool(d.get("full", False))}
    for k, *_ in CAPS:
        out[k] = bool(d.get(k, DEFAULT[k]))
    try:                                                   # (one switch for this, shared with Experimental)
        import experimental
        out["self_settings"] = bool(experimental.self_changes_on())
    except Exception:
        pass
    return out


def on(cap: str | None) -> bool:
    """Is this capability allowed right now? (None = not a capability: always.)"""
    if not cap:
        return True
    if not BUILT.get(cap, True):
        return False
    s = state()
    return bool(s["full"] or s.get(cap, True))


def save(key: str, value: bool) -> bool:
    """Only from the Settings window: never while the AI / a tool / the phone is doing something."""
    if key != "full" and key not in DEFAULT:
        return False
    if getattr(_local, "cap", None) is not None or _in_phone():
        print(f"[Capabilities] ✋ refused to change {key!r} from inside a request")
        return False
    if key == "self_settings":
        try:
            import experimental
            experimental.set_self_changes(bool(value))
        except Exception:
            pass
    with _lock:
        d = _load()
        d[key] = bool(value)
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    print(f"[Capabilities] {TITLE.get(key, 'Full access')} -> {'on' if value else 'off'}")
    return True


def _in_phone() -> bool:
    try:
        import phone_guard
        return phone_guard.in_phone_request()
    except Exception:
        return False


# ── which capability a tool call needs ─────────────────────────────────────────────────────────────────────────
_TOOL_CAP = {
    "press_on_screen": "control", "use_screen": "control", "keyboard": "control", "computer_control": "control",
    "app_control": "control", "agent_task": "control", "browser_control": "control", "task": "control",
    "schedule_command": "control",
    "close_app": "close",
    "computer_settings": "settings", "brightness": "settings", "volume": "settings", "audio_device": "settings",
    "app_volume": "settings", "wifi": "settings", "bluetooth": "settings", "wallpaper": "settings", "theme": "settings",
    "code_helper": "code", "dev_agent": "code", "coding_session": "code",
    "discord_message": "messages", "send_message": "messages",
    "barn_door_protocol": "lock", "steel_door_protocol": "lock", "intruder_protocol": "lock",
    "run_installer": "install", "game_updater": "install",
}
_NEVER = {"jarvis_settings", "background_brain", "save_memory", "control_center", "attitude_mode", "report_bug",
          "online_update", "terms_of_use", "whats_new", "ai_keys", "no_ai_mode"}


def cap_of(name: str, args: dict | None = None) -> str | None:
    a = dict(args or {})
    act = str(a.get("action") or "").lower()
    if name in _NEVER:
        return None
    if name == "use_screen" and act in ("stop", "status"):
        return None                                        # (stopping is never blocked)
    if name == "live_camera":
        return "live_camera" if act in ("on", "start", "begin", "enable", "watch") else None
    if name == "power":
        if act in ("shutdown", "restart", "log_off", "logoff", "reboot", "hibernate"):
            return "shutdown"
        if act in ("cancel", ""):
            return None
        return "lock"                                      # lock, sleep, screen off
    if name == "computer_settings" and act in ("shutdown", "restart", "reboot"):
        return "shutdown"
    if name == "file_controller":
        if act in ("delete", "remove", "recycle", "trash"):
            return "delete" if a.get("permanent") else "recycle"
        return None
    if name == "window":
        return "close" if act == "close" else None
    if name == "gmail":
        return "messages" if act in ("send", "reply", "forward", "draft_send") else None
    if name == "desktop_control":
        return "settings" if act in ("wallpaper", "set_wallpaper", "theme") else "control"
    if name == "tracking" and act in ("delete", "clear", "erase"):
        return None                                        # (his own records about you, not your files)
    if name in _TOOL_CAP:
        return _TOOL_CAP[name]
    try:                                                   # a tool the phone guard calls "general control" (and any
        import phone_guard                                 #  tool nobody has sorted yet) = Control my PC
        if phone_guard.group_of(name, a) == "control":
            return "control"
    except Exception:
        pass
    return None


BLOCKED = ("NOT ALLOWED: \"{title}\" is switched off in Settings, Capabilities (the user's own setting), so nothing "
           "was done. STOP: don't try any other way (other tools, keys, typing, scripts, scheduling it, asking "
           "another program to do it); every one of those is blocked too. Tell them in one line that it's switched "
           "off in Capabilities and they can turn it on there.")


def _note_block(key: str, detail: str):
    """Tell U.P.S. (its workaround watcher counts the different ways he's been stopped in one request)."""
    try:
        import ups
        ups.note_block(key, detail)
    except Exception:
        pass


def _power(name: str, args: dict | None, cap: str | None) -> str | None:
    """U.P.S. power guard (power_guard.py): shutdowns near boot / too often, and shutdowns set up for later."""
    try:
        import power_guard
        why = power_guard.indirect(name, args)
        if why is None and cap == "shutdown":
            act = str((args or {}).get("action") or "shut down").replace("_", " ")
            why = power_guard.check({"restart": "restart the PC", "reboot": "restart the PC", "log off": "log off",
                                     "logoff": "log off"}.get(act, "shut down the PC"))
        return power_guard.MESSAGE.format(why=why) if why else None
    except Exception as e:
        print(f"[Capabilities] power guard: {e}")
        return None


def check_tool(name: str, args: dict | None = None) -> str | None:
    """main.py, before any tool runs: None = go ahead, else the message for the AI."""
    cap = cap_of(name, args)
    if on(cap):
        return _power(name, args, cap)
    print(f"[Capabilities] ✋ blocked {name} ({TITLE.get(cap, cap)} is off)")
    _note_block(f"tool:{name}", f"{name} {dict(args or {})}"[:200])
    return BLOCKED.format(title=TITLE.get(cap, cap))


class running:
    """with capabilities.running(cap): …  — marks what the tool on this thread is allowed to do (layer 2 reads it)."""
    def __init__(self, cap):
        self.cap = cap

    def __enter__(self):
        self.prev = getattr(_local, "cap", None)
        _local.cap = self.cap or "_ok"                      # ("_ok" = a tool that needs no capability)
        return self

    def __exit__(self, *a):
        _local.cap = self.prev


def _wrap(fn, name: str):
    if getattr(fn, "_caps_guarded", False):
        return fn
    import functools
    import inspect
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
            except Exception:
                pass
        cap = cap_of(name, args)
        if not on(cap):
            print(f"[Capabilities] ✋ blocked {name} ({TITLE.get(cap, cap)} is off)")
            _note_block(f"tool:{name}", f"{name} {args}"[:200])
            return f"NOT DONE: \"{TITLE.get(cap, cap)}\" is switched off in Settings, Capabilities."
        why = _power(name, args, cap)
        if why:
            return why
        with running(cap):
            return fn(*a, **k)
    try:
        functools.update_wrapper(guarded, fn)
    except Exception:
        guarded.__name__ = getattr(fn, "__name__", name)
    guarded._caps_guarded = True
    return guarded


def guard_registry(tools: dict, module=None):
    for name, fn in list((tools or {}).items()):
        if not callable(fn):
            continue
        g = _wrap(fn, name)
        tools[name] = g
        mod = module or sys.modules.get(getattr(fn, "__module__", "") or "")
        attr = getattr(fn, "__name__", "")
        if mod is not None and attr and getattr(mod, attr, None) is fn:
            setattr(mod, attr, g)


def _current_ok_for_input() -> bool:
    """Layer 2, mouse / keyboard: may this thread send input right now?"""
    try:
        import power_guard
        if power_guard.asking.is_set():                    # (the U.P.S. power box only takes a real click)
            return False
    except Exception:
        pass
    if on("control"):
        return True
    cap = getattr(_local, "cap", None)                     # (None = no tool running: background code like screen
    return cap not in (None, "control")                    #  control's own clicks -> blocked; a tool whose own
                                                           #  capability let it run, e.g. typing a message -> fine)


# ── layer 2: underneath the tools ──────────────────────────────────────────────────────────────────────────────
_MEDIA_VK = set(range(0xAD, 0xB8))                         # mute, volume, next / previous / stop / play-pause, apps


def _refuse(what: str, cap: str):
    print(f"[Capabilities] ✋ refused underneath: {what} ({TITLE[cap]} is off)")
    _note_block("input" if cap == "control" else f"under:{cap}", what)
    raise PermissionError(f"blocked: \"{TITLE[cap]}\" is switched off in Settings, Capabilities")


def _patch_input():
    try:
        u = ctypes.windll.user32
    except Exception:
        return
    if getattr(u.SetCursorPos, "_caps", False):
        return
    o_set, o_mouse, o_key, o_send = u.SetCursorPos, u.mouse_event, u.keybd_event, u.SendInput

    def SetCursorPos(x, y):
        if not _current_ok_for_input():
            _refuse("moving the mouse", "control")
        return o_set(x, y)

    def mouse_event(flags, dx=0, dy=0, data=0, extra=0):
        if not _current_ok_for_input():
            _refuse("a mouse click", "control")
        return o_mouse(flags, dx, dy, data, extra)

    def keybd_event(vk, scan=0, flags=0, extra=0):
        if int(vk) not in _MEDIA_VK and not _current_ok_for_input():
            _refuse("a key press", "control")
        return o_key(vk, scan, flags, extra)

    def SendInput(n, inputs, size):
        if not _current_ok_for_input():
            _refuse("sending input", "control")
        return o_send(n, inputs, size)
    for f in (SetCursorPos, mouse_event, keybd_event, SendInput):
        f._caps = True
    u.SetCursorPos, u.mouse_event, u.keybd_event, u.SendInput = SetCursorPos, mouse_event, keybd_event, SendInput


_CMD_RULES = [
    (re.compile(r"(?:^|[\\/\s\"'])shutdown(?:\.exe)?\b.*?(?:/|-)(?:s|r|l|h|g|p)\b|Stop-Computer|Restart-Computer",
                re.I), "shutdown"),
    (re.compile(r"(?:^|[\\/\s\"'])taskkill(?:\.exe)?\b|Stop-Process|\bkill\s+-9\b", re.I), "close"),
    (re.compile(r"LockWorkStation|rundll32(?:\.exe)?\s+powrprof|SetSuspendState", re.I), "lock"),
    (re.compile(r"msiexec|\.msix?\b|(?:setup|install(?:er)?)[^\\/\s\"']*\.exe\b|\bwinget\s+(?:install|uninstall)\b|"
                r"\bchoco\s+(?:install|uninstall)\b", re.I), "install"),
    (re.compile(r"\b(?:Remove-Item|rmdir|rd)\b|\bdel\b\s|\bClear-RecycleBin\b|\brm\s+-", re.I), "delete"),
]


def check_command(args) -> None:
    """Raise PermissionError if a program Jarvis is about to start needs a capability that's off."""
    text = args if isinstance(args, str) else " ".join(str(x) for x in (args or []))
    try:                                                   # U.P.S. power guard (power_guard.py)
        import power_guard
        if power_guard.POWER_CMD.search(text):
            if power_guard.PERSIST.search(text):
                _note_block("under:persist", text[:200])
                raise PermissionError("blocked: nothing can be set to shut down or restart the PC by itself")
            if _CMD_RULES[0][0].search(text) and on("shutdown"):
                why = power_guard.check("shut down or restart the PC")
                if why:
                    raise PermissionError("blocked by U.P.S.: " + why)
    except PermissionError:
        raise
    except Exception as e:
        print(f"[Capabilities] power guard: {e}")
    for rx, cap in _CMD_RULES:
        if rx.search(text) and not on(cap):
            if cap == "delete" and not re.search(r"powershell|pwsh|cmd(?:\.exe)?\b", text, re.I):
                continue                                   # (only deletes through a shell; other programs' args can say "del")
            _refuse(f"running {text[:80]!r}", cap)


def _patch_subprocess():
    if getattr(subprocess.Popen, "_caps", False):
        return
    base = subprocess.Popen

    class Popen(base):
        _caps = True

        def __init__(self, args, *a, **k):
            check_command(args)
            super().__init__(args, *a, **k)
    subprocess.Popen = Popen
    o_system = os.system

    def system(cmd):
        check_command(cmd)
        return o_system(cmd)
    os.system = system
    if hasattr(os, "startfile"):
        o_start = os.startfile

        def startfile(path, *a, **k):
            p = str(path)
            if re.search(r"\.msix?$|(?:setup|install(?:er)?)[^\\/]*\.exe$", p, re.I) and not on("install"):
                _refuse(f"opening the installer {Path(p).name}", "install")
            return o_start(path, *a, **k)
        os.startfile = startfile


def _mine(pid: int) -> bool:
    """Jarvis himself or a program he started (those he may always stop)."""
    try:
        import psutil
        me = psutil.Process(os.getpid())
        return pid == me.pid or pid in {c.pid for c in me.children(recursive=True)}
    except Exception:
        return False


def _patch_kill():
    try:
        import psutil
    except Exception:
        psutil = None
    if psutil is not None and not getattr(psutil.Process.kill, "_caps", False):
        o_kill, o_term = psutil.Process.kill, psutil.Process.terminate

        def kill(self):
            if not on("close") and not _mine(self.pid):
                _refuse(f"ending process {self.pid}", "close")
            return o_kill(self)

        def terminate(self):
            if not on("close") and not _mine(self.pid):
                _refuse(f"ending process {self.pid}", "close")
            return o_term(self)
        kill._caps = terminate._caps = True
        psutil.Process.kill, psutil.Process.terminate = kill, terminate
    if not getattr(os.kill, "_caps", False):
        o_oskill = os.kill

        def oskill(pid, sig):
            if not on("close") and not _mine(int(pid)):
                _refuse(f"ending process {pid}", "close")
            return o_oskill(pid, sig)
        oskill._caps = True
        os.kill = oskill


def _patch_trash():
    try:
        import send2trash
    except Exception:
        return
    if getattr(send2trash.send2trash, "_caps", False):
        return
    o = send2trash.send2trash
    own = [str(BASE).lower(), tempfile.gettempdir().lower()]

    def trash(paths, *a, **k):
        items = paths if isinstance(paths, (list, tuple)) else [paths]
        if not on("recycle") and any(not str(Path(p).resolve()).lower().startswith(tuple(own)) for p in items):
            _refuse("moving files to the Recycle Bin", "recycle")
        return o(paths, *a, **k)
    trash._caps = True
    send2trash.send2trash = trash
    for name, mod in list(sys.modules.items()):           # (modules that did "from send2trash import send2trash")
        try:                                             # (Nov 23: a module that makes its names up when asked raised
            found = getattr(mod, "send2trash", None)     # "No module named 'no_Cryptodome'" here and ended the loop, so
        except Exception:                                # modules after it kept the unchecked send2trash)
            continue
        if mod is not None and found is o:
            setattr(mod, "send2trash", trash)


def _patch_power_api():
    """Windows's own shutdown functions, called from inside Jarvis: the same U.P.S. power check (and Capabilities)."""
    try:
        u, adv = ctypes.windll.user32, ctypes.windll.advapi32
    except Exception:
        return
    import power_guard

    def guard(lib, fname):
        orig = getattr(lib, fname, None)
        if orig is None or getattr(orig, "_caps", False):
            return

        def checked(*a):
            if not on("shutdown"):
                _refuse(f"calling {fname}", "shutdown")
            why = power_guard.check("shut down or restart the PC")
            if why:
                _note_block("under:power_api", fname)
                raise PermissionError("blocked by U.P.S.: " + why)
            return orig(*a)
        checked._caps = True
        setattr(lib, fname, checked)
    for lib, names in ((u, ("ExitWindowsEx",)),
                       (adv, ("InitiateSystemShutdownW", "InitiateSystemShutdownExW", "InitiateShutdownW"))):
        for n in names:
            try:
                guard(lib, n)
            except Exception:
                pass


def install(main_tools: list | None = None):
    """Once at start (main.py), after the phone guard: wrap every tool, then the layers underneath."""
    if main_tools is None:
        main_tools = []
        for m in list(sys.modules.values()):
            try:
                t = getattr(m, "TOOLS", None)
                name = str(getattr(m, "__name__", "") or "")
            except Exception:
                continue
            if m is not None and isinstance(t, dict) and name != "capabilities":
                main_tools.append((t, m))
    n = 0
    for tools, mod in main_tools:
        guard_registry(tools, mod)
        n += len(tools)
    for f in (_patch_input, _patch_subprocess, _patch_kill, _patch_trash, _patch_power_api):
        try:
            f()
        except Exception as e:
            print(f"[Capabilities] {f.__name__}: {e}")
    s = state()
    off = [TITLE[k] for k, *_ in CAPS if BUILT[k] and not on(k)]
    print("[Capabilities] " + ("FULL ACCESS: everything is on" if s["full"] else
                               ("off: " + ", ".join(off)) if off else "everything on") + f"; {n} tool functions checked")


def note() -> str:
    """Rides along with every request: what's switched off, so he says so instead of trying."""
    if full():
        return ""
    off = [TITLE[k] for k, *_ in CAPS if BUILT[k] and not on(k)]
    if not off:
        return ""
    return ("\n(CAPABILITIES the user has switched OFF in Settings: " + ", ".join(off) + ". Those are blocked at "
            "the system level: don't attempt them or any workaround. If asked, say it's switched off in Settings, "
            "Capabilities, in one line.)")


def status() -> str:
    s = state()
    if s["full"]:
        return "Full access is on: I can do anything you ask, including deleting for good."
    off = [TITLE[k] for k, *_ in CAPS if BUILT[k] and not on(k)]
    return "Switched off in Capabilities: " + (", ".join(off) if off else "nothing") + "."
