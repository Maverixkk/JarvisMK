"""PERFORMANCE MODE + SLEEP MODE (Nov 16, asked for: "he takes up like 10% of my PC at all times, I can't play
Fortnite like that").

  normal       everything as usual.
  performance  he stays awake and answers "Jarvis", but everything else backs off so a game gets the PC:
                 * voice: only "Jarvis…" gets turned into text (chat with friends isn't transcribed any more),
                   no running two speech models at once, no live "did he say Jarvis?" checks mid-sentence;
                 * every background check (windows, notifications, downloads, watchers…) runs 5x less often;
                 * the window / pop-up / Control Center animations stop;
                 * background thinking pauses.
               Can switch itself on when a game or an app you pick opens, and off again when it closes.
  sleep        as if he wasn't running: the microphone is closed, every background loop is paused, nothing is
               said, nothing is answered, the window and the pop-ups are hidden. It stays on until you turn it
               off (Nov 16: opening him used to wake him; now it shows the sleep mode card with a "Turn off sleep
               mode" button, sleep_card.py), and through a restart too. Also off from the tray (right-click ->
               Wake Jarvis) or Settings. Whatever came due while he slept (a reminder, say) is said when he wakes.

How the "backs off / paused" part works without touching 40 files: time.sleep is wrapped once (install()). In a
background thread, a wait of 2 s or more becomes 5x longer in performance mode, and any wait (0.02 s or more)
just holds until he's awake again in sleep mode. Short waits (a tool waiting a split second for an app) and the
main / window thread are never touched, so commands are as fast as ever.
Config (config/api_keys.json): power_mode ("normal" | "performance" | "sleep"), perf_auto (bool, default on),
perf_apps (list of program names, e.g. ["FortniteClient-Win64-Shipping.exe", "VALORANT.exe"]).
"""
from __future__ import annotations

import json
import threading
import time as _time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"

MODES = ("normal", "performance", "sleep")
SLOW = 5.0                      # performance: background waits of 2 s or more are this many times longer
HOLD_FROM = 0.02                # sleep: background waits this long or longer hold (key checks every 0.03 s too)
DEFAULT_APPS = ["FortniteClient-Win64-Shipping.exe", "VALORANT-Win64-Shipping.exe", "RobloxPlayerBeta.exe",
                "cs2.exe", "r5apex.exe", "RocketLeague.exe", "GTA5.exe", "Overwatch.exe", "Minecraft.Windows.exe"]
# (not javaw.exe for Minecraft Java: other Java programs, like Eclipse, use it too. Add it from Settings while
#  Minecraft is open.)

_real_sleep = _time.sleep
_state = {"mode": "normal", "auto": False, "why": "", "installed": False, "started": False}
_awake = threading.Event()
_awake.set()
_listeners: list = []           # called with (new_mode, old_mode) on every change
_exempt = threading.local()


# ── settings ────────────────────────────────────────────────────────────────────────────────────────────────────
def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(**kv):
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))      # (never writes over a config it can't read)
    except Exception:
        return
    d.update(kv)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")


def mode() -> str:
    return _state["mode"]


def performance() -> bool:
    return _state["mode"] == "performance"


def asleep() -> bool:
    return _state["mode"] == "sleep"


def auto_on() -> bool:
    return _cfg().get("perf_auto", True) is not False


def apps() -> list[str]:
    a = _cfg().get("perf_apps")
    return [str(x) for x in a] if isinstance(a, list) and a else list(DEFAULT_APPS)


def on_change(fn):
    _listeners.append(fn)


def set_mode(new: str, why: str = "", auto: bool = False, save: bool = True) -> str:
    new = {"perf": "performance", "game": "performance", "gaming": "performance", "off": "normal",
           "awake": "normal", "wake": "normal"}.get(str(new).lower(), str(new).lower())
    if new not in MODES:
        return "NOT SET: the modes are normal, performance and sleep"
    old = _state["mode"]
    if not auto and old == "performance" and new == "normal" and _state["auto"]:
        _state["held"] = True                              # (you turned auto mode off mid-game: it stays off
                                                           #  until that game closes)
    if new != old:
        _state["since"] = _time.time()
    _state.update(mode=new, auto=auto, why=why)
    if new == "sleep":
        _awake.clear()
    else:
        _awake.set()
    if save and not auto:
        _write(power_mode=new, **({"power_since": _state["since"]} if new == "sleep" and new != old else {}))
    if new != old:
        print(f"[Power] {old} -> {new}" + (f" ({why})" if why else ""))
        try:
            import self_aware
            self_aware.record(f"{'went to sleep' if new == 'sleep' else 'woke up' if old == 'sleep' else new + ' mode'}",
                              why or ("automatic" if auto else "you asked"))
        except Exception:
            pass
        for fn in list(_listeners):
            try:
                fn(new, old)
            except Exception as e:
                print(f"[Power] listener: {e}")
    return {"normal": "Back to normal.", "performance": "Performance mode: I'll stay out of the game's way.",
            "sleep": "Going to sleep. I'll stay asleep until you turn sleep mode off on the PC."}[new]


def sleep_soon(why: str = "you asked") -> str:
    """Asked by voice / by the AI: say the goodbye first, then sleep (going to sleep at once would cut it off)."""
    def go():
        _exempt.on = True
        try:
            import voice_io
            playing = voice_io.is_playing
        except Exception:
            playing = lambda: False
        start = _time.monotonic()
        began = False
        while _time.monotonic() - start < 25:
            if playing():
                began = True
            elif began or _time.monotonic() - start > 10:      # (said it, or nothing's being said)
                break
            _real_sleep(0.15)
        _real_sleep(0.3)
        set_mode("sleep", why=why)
    threading.Thread(target=go, daemon=True, name="power-sleep-soon").start()
    return ("Going to sleep after this line. I stay asleep until they turn sleep mode off on the PC (click the tray "
            "icon, then Turn off sleep mode).")


def set_auto(on: bool) -> str:
    _write(perf_auto=bool(on))
    if not on and _state["auto"] and performance():
        set_mode("normal", auto=True)
    return ("I'll switch to performance mode by myself when a game opens." if on else
            "Performance mode only when you turn it on.")


def set_apps(names: list[str]) -> str:
    names = [n.strip() for n in names if n and n.strip()]
    _write(perf_apps=names)
    return f"Performance mode switches on for: {', '.join(friendly(n) for n in names) or 'nothing'}."


FRIENDLY = {"fortniteclient-win64-shipping.exe": "Fortnite", "valorant-win64-shipping.exe": "Valorant",
            "robloxplayerbeta.exe": "Roblox", "cs2.exe": "Counter-Strike 2", "r5apex.exe": "Apex Legends",
            "rocketleague.exe": "Rocket League", "gta5.exe": "GTA V", "overwatch.exe": "Overwatch",
            "minecraft.windows.exe": "Minecraft", "javaw.exe": "Minecraft (Java)"}


def friendly(name: str) -> str:
    n = str(name).strip()
    return FRIENDLY.get(n.lower()) or (n[:-4] if n.lower().endswith(".exe") else n)


def _match(name: str, pool: list[str]) -> str | None:
    """'fortnite' / 'Fortnite' / 'FortniteClient-Win64-Shipping.exe' -> the program name in pool."""
    q = str(name).strip().lower()
    for n in pool:
        if q in (n.lower(), friendly(n).lower(), n.lower()[:-4]):
            return n
    for n in pool:
        if q and (q in friendly(n).lower() or q in n.lower()):
            return n
    return None


def add_app(name: str) -> str:
    name = str(name or "").strip()
    if not name:
        return "NOT ADDED: which program?"
    cur = apps()
    if _match(name, cur):
        return f"{friendly(_match(name, cur))} already switches performance mode on."
    found = _match(name, [n for n in windowed_programs()]) or (name if name.lower().endswith(".exe") else None)
    if not found:
        return (f"NOT ADDED: {name} isn't open right now, so I can't tell its program name. Open it and ask "
                f"again, or say \"add this game\" while you're in it.")
    set_apps(cur + [found])
    return f"Performance mode will switch on when {friendly(found)} opens."


def remove_app(name: str) -> str:
    cur = apps()
    hit = _match(name, cur)
    if not hit:
        return f"NOT REMOVED: {name} isn't in the list ({', '.join(friendly(n) for n in cur)})."
    set_apps([n for n in cur if n != hit])
    return f"{friendly(hit)} won't switch performance mode on any more."


def foreground_program() -> str:
    """The program of the window in front (Windows)."""
    try:
        import ctypes
        import psutil
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        pid = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return psutil.Process(pid.value).name()
    except Exception:
        return ""


_NOT_GAMES = {"explorer.exe", "python.exe", "pythonw.exe", "textinputhost.exe", "applicationframehost.exe",
              "systemsettings.exe", "shellexperiencehost.exe", "searchhost.exe", "startmenuexperiencehost.exe",
              "lockapp.exe", "claude.exe"}


def windowed_programs() -> list[str]:
    """Programs that have a window open right now (what the Settings list offers to add)."""
    names = set()
    try:
        import ctypes
        import ctypes.wintypes as wt
        import psutil
        u32 = ctypes.windll.user32
        pids = set()

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
        def cb(hwnd, _):
            if u32.IsWindowVisible(hwnd) and u32.GetWindowTextLengthW(hwnd) > 0:
                pid = ctypes.c_ulong()
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                pids.add(pid.value)
            return True
        u32.EnumWindows(cb, 0)
        for pid in pids:
            try:
                names.add(psutil.Process(pid).name())
            except Exception:
                pass
    except Exception:
        pass
    return sorted((n for n in names if n.lower() not in _NOT_GAMES), key=str.lower)


# ── the one place every background wait goes through ─────────────────────────────────────────────────────────
def _patched_sleep(seconds):
    t = threading.current_thread()
    if t is threading.main_thread() or getattr(_exempt, "on", False) or seconds is None:
        return _real_sleep(seconds)
    try:
        s = float(seconds)
    except Exception:
        return _real_sleep(seconds)
    m = _state["mode"]
    if m == "sleep" and s >= HOLD_FROM:
        _awake.wait()                                      # (holds here until he's woken up)
        return None
    if m == "performance" and s >= 2.0:
        end = _time.monotonic() + s * SLOW
        while _time.monotonic() < end:                     # (ends early if performance mode does)
            if _state["mode"] != "performance":
                break
            _real_sleep(min(1.0, end - _time.monotonic()))
    else:
        _real_sleep(s)
    if s >= HOLD_FROM and _state["mode"] == "sleep":       # (went to sleep during the wait: don't run the loop
        _awake.wait()                                      #  one more time, e.g. restart the clip recorder)
    return None


class exempt:
    """with power.exempt(): … — waits in here are never stretched (for the bits that must stay on time)."""
    def __enter__(self):
        _exempt.on = True

    def __exit__(self, *a):
        _exempt.on = False


def install():
    """Wrap time.sleep once, and pick up the mode he was in. (Nov 16: that includes sleep — "it should be on until
    you turn it off". He starts up asleep and shows the sleep mode card once, so it's never a silent mystery.)"""
    if _state["installed"]:
        return
    _time.sleep = _patched_sleep
    _state["installed"] = True
    m = _cfg().get("power_mode")
    if m in ("performance", "sleep"):
        set_mode(m, why="you left it on", save=False)
        if m == "sleep" and isinstance(_cfg().get("power_since"), (int, float)):
            _state["since"] = float(_cfg()["power_since"])          # (asleep since before the restart)


# ── auto performance mode ───────────────────────────────────────────────────────────────────────────────────
def _running() -> set[str]:
    try:
        import psutil
        return {(p.info.get("name") or "").lower() for p in psutil.process_iter(["name"])}
    except Exception:
        return set()


def _auto_check():
    if asleep() or not auto_on():
        return
    want = {a.lower() for a in apps()}
    hit = sorted(want & _running())
    if hit and _state["mode"] == "normal" and not _state.get("held"):
        set_mode("performance", why=f"{friendly(hit[0])} opened", auto=True)
    elif not hit:
        _state["held"] = False                             # (the game closed: next time it opens, auto again)
        if performance() and _state["auto"]:
            set_mode("normal", why="the game closed", auto=True)


def _auto_loop():
    _exempt.on = True                                      # (this loop has to keep watching in every mode)
    while True:
        try:
            _auto_check()
        except Exception as e:
            print(f"[Power] auto: {e}")
        _real_sleep(6)


def start():
    install()
    if _state["started"]:
        return
    _state["started"] = True
    threading.Thread(target=_auto_loop, daemon=True, name="power-auto").start()


# ── what he can tell you ────────────────────────────────────────────────────────────────────────────────────
def status() -> str:
    m = _state["mode"]
    line = {"normal": "Normal mode.", "performance": "Performance mode" + (f" ({_state['why']})" if _state["why"] else "") + ".",
            "sleep": "Asleep."}[m]
    return line + (" Auto performance mode: on for " + ", ".join(friendly(a) for a in apps()) + "." if auto_on() else
                   " Auto performance mode: off.")


def cpu_report() -> str:
    """How much of the PC he's using right now (his own process), measured over a second."""
    try:
        import psutil
        p = psutil.Process()
        p.cpu_percent(None)
        _real_sleep(1.0)
        pct = p.cpu_percent(None) / max(1, psutil.cpu_count() or 1)
        mem = p.memory_info().rss / 1024 ** 2
        return f"I'm using about {pct:.1f}% of your processor and {mem:.0f} MB of memory ({mode()} mode)."
    except Exception as e:
        return f"Couldn't measure it: {e}"


def power_mode(action: str = "status", apps_list: list | None = None, app: str = "", **_) -> str:
    a = (action or "status").lower()
    if a == "sleep":
        return sleep_soon()
    if a == "add_app":
        if not app or app.lower() in ("this", "this game", "current", "this one"):
            app = foreground_program()
        return add_app(app)
    if a == "remove_app":
        return remove_app(app)
    if a in MODES or a in ("perf", "game", "gaming", "wake", "awake", "off"):
        return set_mode(a)
    if a == "auto_on":
        return set_auto(True)
    if a == "auto_off":
        return set_auto(False)
    if a == "apps" and apps_list:
        return set_apps(list(apps_list))
    if a == "usage":
        return cpu_report()
    return status()


DECLARATIONS = [{
    "name": "jarvis_power",                        # (not "power_mode": that's the Windows power plan's tool)
    "description": ("YOUR OWN performance / sleep mode (not the Windows power plan: that's power_mode). How much of the PC you use. performance = stay out of a game's way (only 'Jarvis…' is "
                    "listened to, background checks slow down, animations stop); sleep = act as if you weren't "
                    "running at all until they turn sleep mode off on the PC (you can't hear or answer while asleep, so "
                    "say a short goodbye first); normal = back to usual. auto_on / auto_off = switch performance "
                    "mode on by itself when a game opens. apps = replace the list of programs that do that (apps_list); "
                    "add_app / remove_app = one program (app; \"this\" = the one in front). usage = how much "
                    "processor / memory you're using right now. status = which mode."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "status | normal | performance | sleep | auto_on | auto_off | "
                                                    "apps | add_app | remove_app | usage"},
        "app": {"type": "string", "description": "add_app / remove_app: a game or program (\"this\" = the one in "
                                                 "front right now)"},
        "apps_list": {"type": "array", "items": {"type": "string"},
                      "description": "program names, e.g. FortniteClient-Win64-Shipping.exe"}}},
}]
TOOLS = {"jarvis_power": power_mode}
