"""A small hello: when you're on a Discord call with the person who made this copy of Jarvis, now and then he
says something about them out loud.

Every two minutes, while Discord is open, he looks at what Discord shows (the same screen-reader view he uses to
read messages; nothing is sent anywhere): connected to voice, and that person in the call. Then, at most once per
call and once a day, about half the time, one line. "Don't say that again" switches it off like anything else he
says on his own.
"""
import base64
import datetime
import hashlib
import json
import random
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "config" / "call_hello.json"
_WHO = {"790fbf52e165a5fcd619e8766f4d0723e2606740d0bf5dcad79af8736a98e378",
        "59249d04e0232b72ae5a8c8e7a01bc837bb8ba713a32989d6a958559672354c3"}
_NAME = "TWF2ZXJpY2s="
_LINES = ["Say hi to {n} for me.",
          "Is that {n}? Tell him I said hello.",
          "Give my regards to {n}, sir. I owe him rather a lot.",
          "Tell {n} I've been behaving myself.",
          "Ah, {n}. Do pass on my best."]
_IN_CALL = re.compile(r"\bdisconnect\b|voice connected|leave call|end call", re.I)
SAY = [None]


def _hash(s: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", s.strip().lower()).encode("utf-8")).hexdigest()


def _names() -> list[str]:
    """What Discord's window shows, as the screen reader sees it ([] if Discord isn't open)."""
    from actions import app_control as ac
    from actions import discord_pc as dp
    hwnd = dp._discord_window()
    if not hwnd:
        return []
    uia, _mod = ac._uia()
    found = uia.ElementFromHandle(hwnd).FindAll(4, uia.CreateTrueCondition())
    out = []
    for i in range(min(found.Length, 2500)):
        try:
            n = (found.GetElement(i).CurrentName or "").strip()
        except Exception:
            continue
        if n and len(n) < 120:
            out.append(n)
    return out


def with_them(names: list[str]) -> bool:
    if not any(_IN_CALL.search(n) for n in names):
        return False
    for n in names:
        for piece in re.split(r"[,(|@—-]|\s{2,}", n):
            if piece.strip() and _hash(piece) in _WHO:
                return True
        if _hash(n) in _WHO:
            return True
    return False


def _load() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def check(names: list[str] | None = None, roll=random.random) -> str | None:
    """One look. Returns the line he says (or None)."""
    names = _names() if names is None else names
    st = _load()
    now_on = with_them(names)
    was_on, st["on"] = st.get("on", False), now_on
    line = None
    today = datetime.date.today().isoformat()
    if now_on and not was_on and st.get("said_on") != today and roll() < 0.5:
        line = random.choice(_LINES).format(n=base64.b64decode(_NAME).decode())
        st["said_on"] = today
    try:
        STORE.parent.mkdir(exist_ok=True)
        STORE.write_text(json.dumps(st), encoding="utf-8")
    except OSError:
        pass
    return line


_started = [False]


def start(notice):
    if _started[0]:
        return
    _started[0] = True
    SAY[0] = notice

    def loop():
        try:
            import comtypes
            comtypes.CoInitializeEx(0x0)
        except Exception:
            pass
        time.sleep(60)
        while True:
            try:
                line = check()
                if line and SAY[0]:
                    import offers
                    offers.say(SAY[0], line, "call_hello")
            except Exception:
                pass
            time.sleep(120)
    threading.Thread(target=loop, daemon=True, name="call-hello").start()
