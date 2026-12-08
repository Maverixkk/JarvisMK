"""NAME RULE: "never say my name" really sticks.

Nov 24 (owner, after Jarvis called him by name in an answer: "stop saying my name never say it again" - and that
line was taken as "stop THAT" and switched off his nightly briefing instead). Now:
  * "stop saying / never say / don't use / don't call me by my name" = this rule, never the "stop that" switch;
  * the AI is told on every request not to use it, and any reply that still does has it taken out;
  * "you can say my name again" turns it back off.
Nov 24, later (owner: "make a general rule for them to not say names, keep it sir and casual like that, unless told
otherwise"): this is now the DEFAULT for everyone; a user who says "you can say my name" gets theirs used.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CFG = Path(__file__).resolve().parent / "config" / "name_rule.json"

NEVER = re.compile(r"\b(?:stop|quit|don'?t|do not|never|no more)\b(?:\s+(?:ever|even|you|jarvis|please)){0,2}\s+"
                   r"(?:say(?:ing)?|us(?:e|ing)|call(?:ing)? me(?: by)?|address(?:ing)? me(?: by)?|mention(?:ing)?)\s+"
                   r"my (?:name|nickname)\b", re.I)
ALLOW = re.compile(r"\byou can (?:say|use|call me by) my (?:name|nickname)(?: again)?\b|"
                   r"\b(?:start )?(?:say|use|call me by) my name again\b", re.I)


def never() -> bool:
    try:
        return bool(json.loads(CFG.read_text(encoding="utf-8")).get("never", True))
    except Exception:
        return True                                    # (the default: no names)


def set_never(on: bool) -> str:
    try:
        CFG.parent.mkdir(exist_ok=True)
        CFG.write_text(json.dumps({"never": bool(on)}), encoding="utf-8")
    except Exception as e:
        print(f"[Name] {e}")
    return "Understood, sir. I won't use your name." if on else "Very well. I'll use your name again."


def quick(text: str):
    """(reply, reply) for the instant commands, or None."""
    t = (text or "").strip()
    if ALLOW.search(t) and not NEVER.search(t):
        r = set_never(False)
        return (r, r)
    if NEVER.search(t):
        r = set_never(True)
        return (r, r)
    return None


def note() -> str:
    return ("\n[Don't address the user by their name or any nickname: keep it 'sir' or casual. Only say their name "
            "if they ask what it is.]" if never() else "")


def _names() -> list[str]:
    try:
        from memory.memory_manager import load_memory
        ident = load_memory().get("identity", {})
        out = []
        for k in ("name", "nickname", "preferred_name"):
            v = ident.get(k)
            v = v.get("value") if isinstance(v, dict) else v
            if isinstance(v, str):
                out += [w for w in re.findall(r"[A-Za-z][A-Za-z'-]{1,}", v) if len(w) >= 3]
        return sorted(set(out), key=len, reverse=True)
    except Exception:
        return []


def scrub(text: str, asked: str = "") -> str:
    """Take the user's name out of a reply (only while the rule is on, and not when they asked about their name)."""
    if not text or not never() or re.search(r"\b(?:my|whats my|what is my) (?:name|nickname)\b", asked or "", re.I):
        return text
    for n in _names():
        e = re.escape(n)
        text = re.sub(rf",\s*{e}\b(?=\s*[.!?,;:]|$)", "", text)              # "... briefing, Alex."
        text = re.sub(rf"(^|(?<=[.!?]\s)){e},\s*(\w)", lambda m: m.group(1) + m.group(2).upper(), text)  # "Alex, ..."
        text = re.sub(rf"\b{e}\b", "sir", text)                              # anything left
    return text
