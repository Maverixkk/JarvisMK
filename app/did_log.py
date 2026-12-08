"""WHAT HE DID (Dec 4, b340, owner: "he also needs to just be able to see the things he did in like a list of the past
20 things he did so if i say the second smth he would know since he can see he ran a command for that and he knows
its the second since he can see it was the second on that topic").

Every action he takes (AI tools and instant commands) goes on a numbered list of the last 20, with what you said, what
he did, what came of it, and which one of its kind it was ("2nd song played"). The list goes with every request, so
"the second one you played", "the one before that" and "never play this again" point at the right thing. Kept in
memory only; it starts empty after a restart.
"""
from __future__ import annotations

import collections
import re
import threading
import time

KEEP = 20
_items: collections.deque = collections.deque(maxlen=KEEP)
_lock = threading.Lock()
_count = [0]
_SKIP = {"brain_learn", "brain_search", "memory_note", "save_memory", "jarvis_info", "care", "right_now"}

# what kind of thing each action is, for "the 2nd song played" (tool, action) -> a plain name
_KINDS = [
    (r"spotify|ytmusic|youtube_video|play_music|media", r"play|queue|search|^$", "song played"),
    (r"open_app|open_target|app_control|launch", r"", "thing opened"),
    (r"close_app|window", r"close|^$", "thing closed"),
    (r"find_files|recent_files", r"", "file search"),
    (r"file_controller", r"open", "file opened"),
    (r"timer|reminders?", r"", "timer or reminder"),
    (r"web_search", r"", "web search"),
    (r"screen_process|take_screenshot", r"", "look at the screen"),
    (r"discord_message|send_message|gmail", r"", "message"),
]


def _kind(tool: str, args: dict) -> str:
    act = str((args or {}).get("action") or "").lower()
    for t_rx, a_rx, name in _KINDS:
        if re.search(t_rx, tool or "") and (not a_rx or re.search(a_rx, act)):
            return name
    return ""


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _short(v, n: int) -> str:
    s = " ".join(str(v or "").split())
    return s if len(s) <= n else s[:n - 1] + "…"


def add(said: str, tool: str, args: dict | None = None, result="", failed: bool = False):
    if not tool or tool in _SKIP:
        return
    args = {k: v for k, v in dict(args or {}).items() if v not in (None, "", [], {})}
    kind = _kind(tool, args)
    with _lock:
        _count[0] += 1
        nth = 1 + sum(1 for it in _items if kind and it["kind"] == kind)
        _items.append({"n": _count[0], "at": time.time(), "said": _short(said, 90), "tool": tool,
                       "args": _short(", ".join(f"{k}={v}" for k, v in args.items()), 90),
                       "result": _short(result, 110), "failed": bool(failed), "kind": kind, "nth": nth})


def items() -> list:
    with _lock:
        return list(_items)


def _ago(t: float) -> str:
    s = int(time.time() - t)
    return "just now" if s < 60 else f"{s // 60} min ago" if s < 3600 else f"{s // 3600} h ago"


def context_line() -> str:
    """The list for the AI (empty when he hasn't done anything since starting)."""
    rows = items()
    if not rows:
        return ""
    lines = []
    for i, it in enumerate(rows, 1):
        which = f" [{_ordinal(it['nth'])} {it['kind']}]" if it["kind"] else ""
        lines.append(f"{i}. {_ago(it['at'])}: they said \"{it['said']}\" -> {it['tool']}({it['args']})"
                     f" -> {'FAILED: ' if it['failed'] else ''}{it['result']}{which}")
    return ("[What you've done lately, oldest first (your own actions, from the log, so trust this over memory). Use "
            "it for 'the second one', 'the one before', 'that song', 'do that again', 'never play this again': count "
            "only the ones of that kind. The newest of a kind is what's on / open now unless something later "
            "changed it.]\n" + "\n".join(lines) + "\n")
