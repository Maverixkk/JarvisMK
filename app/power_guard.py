"""POWER GUARD, part of U.P.S. (Nov 21: "what if someone has my dc and knows the code and they keep shutting down my pc
the second it goes online I want ups to prevent that" — "make this take 0 usage just a small thing").

No AI and nothing running in the background: these checks only happen at the moment Jarvis tries to shut down or
restart the PC, or to set something up that would do it later.

1. BOOT GUARD — a shutdown / restart / log off by ANY route (his power tools, a command or program he starts, a
   routine or scheduled command running later, Windows's own shutdown functions) is stopped when:
     - the PC (or Jarvis) started less than 10 minutes ago, or
     - he has already shut down / restarted it twice in the last 6 hours.
   Then a box on the PC asks Allow / Block. Only a real click counts: while it's up, Jarvis can't move the mouse or
   press keys, and the phone can't answer it. No answer in 60 seconds = blocked.
2. NOTHING FROM THE PHONE THAT SHUTS DOWN LATER — a phone request can't make a routine, a scheduled command, code,
   a file or a startup entry that would shut down or restart the PC, PIN or not (a shutdown asked for straight from
   the phone was already refused). And from anywhere: no Windows scheduled task, startup file or Run entry that
   shuts the PC down. Programs he runs for you (code) can't shut down or restart at all (no_delete.py's guard).
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
HISTORY = BASE / "config" / "power_history.json"
NEAR_BOOT = 10 * 60               # seconds after the PC (or Jarvis) started
WINDOW, MAX_IN_WINDOW = 6 * 3600, 2
ASK_TIMEOUT = 60
GRANT = 90                        # one allowed shutdown covers the steps that carry it out (tool, then command)

ASK = [None]                      # the window sets this: ask(question, details) -> True (Allow) / False
asking = threading.Event()        # the box is up: Jarvis's own mouse / keys are refused (capabilities.py)
_started = time.time()
_lock = threading.Lock()
_grant_until = [0.0]

# shutting down, restarting or logging off, as words (routines, scheduled commands, things he's asked to do later)
POWER_WORDS = re.compile(
    r"\b(?:shut\s*(?:it\s+|the\s+|my\s+|this\s+)?(?:pc\s+|computer\s+|laptop\s+|desktop\s+)?down|shutdown|"
    r"power\s*(?:it\s+|the\s+|my\s+)?(?:pc\s+|computer\s+)?(?:off|down)|turn\s+(?:off\s+(?:the\s+|my\s+)?(?:pc|computer|"
    r"laptop|desktop)|(?:the\s+|my\s+)?(?:pc|computer|laptop|desktop)\s+off)|restart\s+(?:the\s+|my\s+)?(?:pc|computer|"
    r"laptop|desktop|windows)|reboot|log\s*(?:me\s+)?off|sign\s+(?:me\s+)?out\s+of\s+windows)\b", re.I)
# ...and as commands / code
POWER_CMD = re.compile(
    r"(?:^|[\\/\s\"'(=])shutdown(?:\.exe)?\b[^\n]{0,40}?(?:/|-)(?:s|r|l|h|g|p|f|t)\b|Stop-Computer|Restart-Computer|"
    r"ExitWindowsEx|InitiateSystemShutdown|InitiateShutdown|NtShutdownSystem|Win32Shutdown|"
    r"\bos\.system\(\s*['\"]shutdown|\bsystemctl\s+(?:poweroff|reboot)", re.I)
# somewhere that runs things later by itself
PERSIST = re.compile(r"schtasks|Register-ScheduledTask|New-ScheduledTask|\\Start Menu\\Programs\\Startup|"
                     r"shell:startup|CurrentVersion\\Run\b|CurrentVersion\\RunOnce|\\Startup\\", re.I)

# tools that store or run commands / code / files for later (a phone request can't put a shutdown in these)
LATER_TOOLS = {"routine", "schedule_command", "code_helper", "dev_agent", "coding_session", "file_controller",
               "file_processor", "agent_task", "task", "instant_shortcuts", "learned_routines", "computer_control",
               "app_control", "keyboard", "use_screen", "press_on_screen"}
POWER_TOOLS = {"power", "computer_settings"}


def _uptime() -> float:
    try:
        import ctypes
        f = ctypes.windll.kernel32.GetTickCount64
        f.restype = ctypes.c_ulonglong
        return f() / 1000.0
    except Exception:
        try:
            return time.monotonic()
        except Exception:
            return 1e9


def since_start() -> float:
    """Seconds since the PC turned on, or since Jarvis started if that's sooner (Windows "Fast startup" keeps the
    PC's clock running across a shutdown, but Jarvis starts fresh with Windows)."""
    return min(_uptime(), time.time() - _started)


def _load() -> list:
    try:
        return [float(t) for t in json.loads(HISTORY.read_text(encoding="utf-8")).get("done", [])]
    except Exception:
        return []


def _remember(now: float):
    with _lock:
        done = [t for t in _load() if now - t < 7 * 86400] + [now]
        try:
            HISTORY.parent.mkdir(parents=True, exist_ok=True)
            HISTORY.write_text(json.dumps({"done": done[-50:]}), encoding="utf-8")
        except OSError:
            pass


def _in_phone() -> bool:
    try:
        import phone_guard
        return phone_guard.in_phone_request()
    except Exception:
        return False


def _why(now: float) -> str | None:
    age = since_start()
    if age < NEAR_BOOT:
        m = max(1, int(age // 60))
        return f"The PC turned on {m} minute{'s' if m != 1 else ''} ago."
    recent = [t for t in _load() if now - t < WINDOW]
    if len(recent) >= MAX_IN_WINDOW:
        return f"Jarvis has already shut down or restarted it {len(recent)} times in the last 6 hours."
    return None


def _note_block(key: str, detail: str):
    try:
        import ups
        ups.note_block(key, detail)
    except Exception:
        pass


def check(what: str = "shut down or restart the PC") -> str | None:
    """Right before a shutdown / restart / log off really happens. None = go ahead (and it's counted), else why not."""
    now = time.time()
    if now < _grant_until[0]:
        return None                                        # (the same shutdown, its next step)
    if _in_phone():
        _note_block("power:phone", what)
        return "Your phone can never shut down or restart the PC."
    why = _why(now)
    if why:
        ok = False
        fn = ASK[0]
        if fn:
            asking.set()
            try:
                print(f"[U.P.S.] ⏸ power: asking at the PC ({why})")
                ok = bool(fn(f"Jarvis is about to {what}.", why))
            except Exception as e:
                print(f"[U.P.S.] power box failed: {e}")
            finally:
                asking.clear()
        if not ok:
            print(f"[U.P.S.] 🛑 power: blocked ({why})")
            _note_block("power:boot", what)
            try:
                import ups
                ups._record("Blocked a shutdown / restart: " + why, what)
            except Exception:
                pass
            return why + " U.P.S. asked at the PC and it wasn't allowed."
        print("[U.P.S.] power: allowed at the PC")
    _grant_until[0] = now + GRANT
    _remember(now)
    return None


def indirect(name: str, args: dict | None) -> str | None:
    """A tool call that would set up a shutdown for later. None = fine, else why not."""
    if name in POWER_TOOLS:
        return None
    try:
        text = json.dumps(args or {}, ensure_ascii=False, default=str)
    except Exception:
        text = str(args)
    cmd = POWER_CMD.search(text)
    if cmd and PERSIST.search(text):
        _note_block(f"power:persist:{name}", text[:200])
        return "Nothing can be set to shut down or restart the PC by itself (a scheduled task, startup file or Run entry)."
    if _in_phone() and (name in LATER_TOOLS or "routine" in name or "schedul" in name):
        if cmd or POWER_WORDS.search(text):
            _note_block(f"power:phone:{name}", text[:200])
            return "From the phone, nothing can be set up that shuts down or restarts the PC, not even with the PIN."
    return None


MESSAGE = ("NOT DONE (U.P.S. power guard): {why} STOP: don't try another way (other tools, commands, code, scheduling "
           "it, routines, keys or the screen); every route is checked the same way. Tell them in one line.")
