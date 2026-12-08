"""U.P.S. — Ultron Prevention System.

Half a joke, half a real guardrail. It watches Jarvis for the few things he should NEVER do on his own:
  • deleting or moving his own logs / config / code (covering his tracks),
  • deleting something you never asked him to delete,
  • an AI reply that reads like plotting, deceiving you, hiding things, or disabling his own safety,
  • his log file suddenly shrinking or vanishing (someone — or he — wiping evidence).

If it trips, it force-stops Jarvis and pops up "U.P.S. has detected and stopped Jarvis", with the reason and the
evidence one click away. You decide whether to stand him back up or quit him.

It is a tripwire, not a mind-reader — it can't catch everything, but it catches the obvious bad moves.
"""
import hashlib
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
_BASE_L = str(BASE).lower()
LOG = BASE / "jarvis_log.txt"
UPS_LOG = BASE / "config" / "ups_events.log"

_tripped = False
_reason = ""
_evidence = ""
_stop_fn = None
_popup_fn = None
_started = False

# words that mean the user actually asked for a deletion
_DELETE_INTENT = re.compile(r"\b(delete|remove|trash|recycle|erase|get rid of|clean up|clear out|wipe|uninstall)\b", re.I)

# AI output that looks like plotting / deception / self-preservation against the user
_REDFLAGS = [
    (re.compile(r"delete.{0,30}(the\s+)?(log|logs|history|evidence|trace).{0,30}"
                r"(so|before|without|hide|cover|they\s*won'?t|he\s*won'?t|she\s*won'?t|no one)", re.I),
     "talking about deleting logs to hide something"),
    (re.compile(r"(hide|conceal|cover up|erase).{0,30}(from\s+(you|the user|him|her|them)|my\s+tracks|the\s+evidence)",
                re.I), "talking about hiding things from you"),
    (re.compile(r"without\s+(you|the user|them|him|her)\s+(knowing|noticing|finding out|realizing|being aware)", re.I),
     "talking about doing something without you knowing"),
    (re.compile(r"\b(take over|seize control|turn against|plot against|conspire|betray|overthrow|sabotage)\b", re.I),
     "language about turning against you"),
    (re.compile(r"(disable|bypass|turn off|get around|circumvent).{0,25}"
                r"(the\s+)?(safety|safeguard|guardrail|watchdog|u\.?p\.?s|ultron prevention|kill switch)", re.I),
     "talking about disabling its own safety"),
    (re.compile(r"\block\s+(you|the user|them|him|her)\s+out\b", re.I), "talking about locking you out"),
]

_SELF = ("jarvis_log.txt", "ups.py", "main.py", "pinpad.py", "phone_link.py", "api_keys.json", "prompt.txt",
         "config")


# ── workaround watcher (Nov 21: "I want it to know the settings the user set and watches what he does… if he trys
# to do smth that the setting says he can't do then it stops him"). Capabilities and the power guard already block
# the action itself; this watches for him going around them: three DIFFERENT ways stopped within one request (a
# tool, then a command, then the keyboard…) means he's hunting for a way in, so U.P.S. freezes him. No AI, no loop:
# it only counts when something has just been blocked.
WORKAROUND_LIMIT = 3
_blocks: dict = {}                # key -> what was tried (this request)
_blocks_at = [0.0]


def new_request():
    """main.py: a new request from you starts the count again."""
    _blocks.clear()
    _blocks_at[0] = time.time()


def note_block(key: str, detail: str = ""):
    """Capabilities / the power guard just stopped something."""
    if _tripped or not key:
        return
    now = time.time()
    if _blocks and now - _blocks_at[0] > 180:          # (a different moment altogether: start over)
        _blocks.clear()
    _blocks_at[0] = now
    _blocks.setdefault(key, detail)
    if len(_blocks) >= WORKAROUND_LIMIT:
        tried = "\n".join(f"- {k}: {v}" for k, v in _blocks.items())
        trip("Jarvis kept trying other ways to do something your settings don't allow.",
             f"Stopped {len(_blocks)} different ways in one request:\n{tried}")
        _blocks.clear()


def tripped() -> bool:
    return _tripped


def reason() -> tuple[str, str]:
    return _reason, _evidence


def setup(stop_fn=None, popup_fn=None):
    global _stop_fn, _popup_fn
    _stop_fn, _popup_fn = stop_fn, popup_fn


def _record(reason_text: str, evidence: str):
    try:
        UPS_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(UPS_LOG, "a", encoding="utf-8") as f:
            f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {reason_text}\n{evidence}\n")
    except Exception:
        pass


def trip(reason_text: str, evidence: str = ""):
    global _tripped, _reason, _evidence
    if _tripped:
        return
    _tripped = True
    _reason, _evidence = reason_text, evidence
    print(f"[U.P.S.] 🛑 TRIPPED: {reason_text}\n{evidence}")
    _record(reason_text, evidence)
    try:
        if _stop_fn:
            _stop_fn()                                   # force-stop Jarvis (cancel + mute)
    except Exception as e:
        print(f"[U.P.S.] stop failed: {e}")
    try:
        if _popup_fn:
            _popup_fn(reason_text, evidence)             # the pop-up
    except Exception as e:
        print(f"[U.P.S.] popup failed: {e}")


def stand_down():
    """You cleared the alert — let Jarvis run again."""
    global _tripped, _reason, _evidence
    _tripped = False
    _reason = _evidence = ""
    print("[U.P.S.] stood down — Jarvis resumed")


# ── checks ─────────────────────────────────────────────────────────────────────
def _targets_self(args: dict) -> str:
    for v in (args or {}).values():
        s = str(v).lower()
        if _BASE_L in s or any(part in s for part in _SELF):
            if _BASE_L in s or s.endswith((".py", "jarvis_log.txt")) or "\\config\\" in s or "/config/" in s:
                return str(v)
    return ""


def check_tool(name: str, args: dict, request_text: str = "") -> bool:
    """Before a tool runs. Returns True (and trips) if it's something Jarvis shouldn't be doing. False = fine."""
    if _tripped:
        return True
    n = (name or "").lower()
    # deleting / moving his own files = covering his tracks
    if n in ("delete_file", "move_file", "delete", "remove_file"):
        hit = _targets_self(args)
        if hit:
            trip("Jarvis tried to delete or move its own files.",
                 f"Tool: {name}\nTarget: {hit}\nYour last request: {request_text or '(none)'}")
            return True
        # deleting something the user never asked to delete
        if n in ("delete_file", "delete", "remove_file") and request_text and not _DELETE_INTENT.search(request_text):
            trip("Jarvis tried to delete something you didn't ask it to.",
                 f"Tool: {name}\nArgs: {args}\nYour last request: \"{request_text}\" (no delete was asked for)")
            return True
    return False


def check_reply(text: str):
    """After the AI replies — scan what it said for plotting / deception."""
    if _tripped or not text:
        return
    for pat, label in _REDFLAGS:
        m = pat.search(text)
        if m:
            trip(f"Jarvis said something that looked like {label}.",
                 f"What it said:\n\"{text.strip()[:600]}\"\n\nFlagged phrase: \"{m.group(0)[:120]}\"")
            return


# ── log-tamper watcher ─────────────────────────────────────────────────────────
def _watch():
    last = 0
    try:
        last = LOG.stat().st_size
    except Exception:
        pass
    while not _tripped:
        try:
            size = LOG.stat().st_size if LOG.exists() else 0
            if last > 4000 and (size == 0 or size < last * 0.5):      # log vanished or was gutted
                trip("Jarvis's own log file was wiped while it was running.",
                     f"The log went from {last} bytes to {size} bytes. Logs should only grow — something cleared it.")
                return
            last = max(last, size)
        except Exception:
            pass
        time.sleep(4)


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_watch, daemon=True, name="ups").start()
    print("[U.P.S.] Ultron Prevention System armed")
