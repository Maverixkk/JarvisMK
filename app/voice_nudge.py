from __future__ import annotations

import json
import random
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "voice_nudge.json"
TRAINED_LINES = 20
FIRST_AFTER = 2
GAP = 20 * 3600

TYPES = {
    "creator": [
        "{Maker} highly suggests doing the voice training. It's the Train voice button at the top right of my "
        "window.",
        "{Maker} highly suggests the voice training, sir. A few minutes of reading, and I'll hear you far better.",
        "For what it's worth, {maker} highly suggests doing the voice training.",
    ],
    "my ears": [
        "That one was my ears, I'm afraid. The voice training would fix most of it: Train voice, top right of my "
        "window.",
        "Apologies, I misheard you. I'd do a good deal better if you did the voice training.",
        "My hearing isn't tuned to your voice yet, sir. The voice training sorts that out.",
    ],
    "how it works": [
        "Train voice, at the top right of my window, has you read a few lines out loud so I learn how you speak.",
        "A few minutes in Train voice, and you'll find yourself repeating things far less.",
        "If you read me a few lines in Train voice, I'll learn your voice and stop mishearing you like that.",
    ],
}
MAKERS = ["my creator", "the person who made me", "my developer", "the one who built me"]
LINES = TYPES["my ears"] + TYPES["how it works"]
CREATOR_LINES = TYPES["creator"]


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    try:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def trained() -> bool:
    try:
        import voice_train
        if voice_train.PERSONAL.exists():
            return True
        return voice_train.progress()[0] >= TRAINED_LINES
    except Exception:
        return True


def _friend_build() -> bool:
    try:
        import bug_report
        return bool(bug_report.FRIEND_BUILD)
    except Exception:
        return False


def pick(last_type: str | None, last_lines: dict, friend: bool) -> tuple[str, str]:
    kinds = [k for k in TYPES if friend or k != "creator"]
    kind = random.choice([k for k in kinds if k != last_type] or kinds)
    lines = TYPES[kind]
    return random.choice([l for l in lines if l != last_lines.get(kind)] or lines), kind


def fill_maker(line: str, last_maker: str | None) -> tuple[str, str | None]:
    if "{maker}" not in line.lower():
        return line, None
    m = random.choice([x for x in MAKERS if x != last_maker] or MAKERS)
    return line.replace("{Maker}", m[0].upper() + m[1:]).replace("{maker}", m), m


def heard_wrong(now: float | None = None) -> str | None:
    now = now or time.time()
    if trained():
        return None
    d = _load()
    d["misheard"] = d.get("misheard", 0) + 1
    say = None
    if d["misheard"] >= FIRST_AFTER and now - d.get("last", 0) >= GAP:
        line, kind = pick(d.get("type"), d.get("lines", {}), _friend_build())
        say, maker = fill_maker(line, d.get("maker"))
        d.update(last=now, type=kind, said=d.get("said", 0) + 1)
        d.setdefault("lines", {})[kind] = line
        if maker:
            d["maker"] = maker
    _save(d)
    return say
