"""'Why did you do that?' -> the memory behind it, with a Delete memory button (Dec 2, b331).

Owner: "make him able to point to memorys, like if someone asks 'why did you do that i didnt say to do that'". He'd
once said the daily Krillion meant davykrillion.com; later "open krillion.io" opened davykillion.com, and asking why
only got an explanation. Now Jarvis names the memory ("Because I have a memory saying …") and the question pop-up at
the top shows it with Delete memory / Keep it ("like how you ask questions with the ui").

Memories it can point to: a line in his memory (Jarvis Memory.md in his second brain) or a learned instant shortcut
(config/learned_instant.json). A deleted line is copied to config/deleted_memories.jsonl first, so it can be put back.
"""
import difflib
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
DELETED = BASE / "config" / "deleted_memories.jsonl"
MATCH_AT = 0.6            # how close the AI's quote has to be to a saved line to count as that memory

SHOW = None               # set by main: SHOW(spec, on_action) shows the question pop-up
LOG = None                # set by main: LOG(line) writes a line in the chat
_pending = {}             # the memory last pointed to: {"kind", "line" | "phrase", "at"}
_lock = threading.Lock()


def _clean(line: str) -> str:
    """A memory line without its '- ', [[topic]] links and _(date)_."""
    t = re.sub(r"_\(.*?\)_|\[\[.*?\]\]", "", line or "")
    return re.sub(r"\s+", " ", t.lstrip("- ")).strip()


def _words(t: str) -> set:
    return set(re.findall(r"[a-z0-9.']+", (t or "").lower()))


def _score(quote: str, line: str) -> float:
    a, b = _clean(quote).lower(), _clean(line).lower()
    if not a or not b:
        return 0.0
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    wa, wb = _words(a), _words(b)
    overlap = len(wa & wb) / max(1, min(len(wa), len(wb)))
    return max(ratio, overlap * 0.95 if len(wa) >= 3 else 0.0)


def _memory_lines() -> list:
    try:
        import brain
        v = brain.vault()
        if not v:
            return []
        return [r for r in (v / "Jarvis Memory.md").read_text(encoding="utf-8").split("\n") if r.startswith("- ")]
    except Exception:
        return []


def _shortcuts() -> dict:
    try:
        import instant_learn
        return {k: v for k, v in instant_learn._read().items() if v.get("on") and not v.get("depends")}
    except Exception:
        return {}


def find(quote: str):
    """The saved memory the AI is quoting: ("memory", line) / ("shortcut", phrase) / None."""
    best, kind, what = 0.0, "", ""
    for line in _memory_lines():
        s = _score(quote, line)
        if s > best:
            best, kind, what = s, "memory", line
    for phrase, v in _shortcuts().items():
        target = json.dumps(v.get("args") or {}, ensure_ascii=False)
        s = max(_score(quote, phrase), _score(quote, f"{phrase} {target}"))
        if s > best:
            best, kind, what = s, "shortcut", phrase
    return (kind, what) if best >= MATCH_AT else None


def _say(kind: str, what: str) -> str:
    if kind == "shortcut":
        v = _shortcuts().get(what) or {}
        a = v.get("args") or {}
        does = a.get("target") or a.get("game") or a.get("name") or json.dumps(a, ensure_ascii=False)
        return f"\"{what}\" means {v.get('tool', '')} {does}".strip()
    return _clean(what)


def delete(kind: str = "", what: str = "") -> str:
    """Delete the memory pointed to (or the one given). Returns a line for the chat."""
    with _lock:
        if not kind:
            if not _pending or time.time() - _pending.get("at", 0) > 15 * 60:
                return "There's no memory waiting to be deleted."
            kind, what = _pending["kind"], _pending["what"]
        shown = _say(kind, what)
        try:
            DELETED.parent.mkdir(parents=True, exist_ok=True)
            with DELETED.open("a", encoding="utf-8") as f:            # (a copy first: it can be put back)
                f.write(json.dumps({"at": time.time(), "kind": kind, "what": what,
                                    "data": _shortcuts().get(what) if kind == "shortcut" else None},
                                   ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"[Memory why] ⚠ couldn't keep a copy: {e}")
        gone = False
        if kind == "shortcut":
            import instant_learn
            gone = instant_learn.drop(what, why="deleted from 'why did you do that'")
        else:
            import brain
            body = what[2:] if what.startswith("- ") else what
            gone = brain.forget_matching(r"^- " + re.escape(body) + r"\s*$") > 0
        _pending.clear()
    print(f"[Memory why] 🗑 {'deleted' if gone else 'not found any more'}: {shown}")
    return f"Memory deleted: {shown}" if gone else "That memory was already gone."


def _ask(kind: str, what: str):
    """The pop-up at the top: the memory, Delete memory / Keep it."""
    if not SHOW:
        return

    def act(a, _v=None):
        if a == "delete":
            line = delete()
            if LOG:
                LOG(f"SYS: {line}")
        elif a == "keep":
            _pending.clear()
            if LOG:
                LOG("SYS: Memory kept.")

    SHOW({"kind": "ask", "id": "ask", "big": f"Memory: {_say(kind, what)}",
          "buttons": [["Delete memory", "delete"], ["Keep it", "keep"]], "mic": False}, act)


def memory_behind_it(memory: str = "", delete_it: bool = False, **_) -> str:
    if delete_it in (True, "true", "yes", 1):
        return delete()
    hit = find(memory)
    if not hit:
        return ("NO SAVED MEMORY matches that. Don't say a memory made you do it: say honestly why you did it "
                "(a guess, a mishearing) and offer to do what they meant.")
    kind, what = hit
    with _lock:
        _pending.clear()
        _pending.update(kind=kind, what=what, at=time.time())
    try:
        _ask(kind, what)
    except Exception as e:
        print(f"[Memory why] ⚠ pop-up: {e}")
    print(f"[Memory why] 👉 {kind}: {_say(kind, what)[:120]}")
    return (f"FOUND the {kind}: \"{_say(kind, what)}\". A pop-up with a Delete memory button is showing. In your reply "
            f"say plainly that this memory is why (\"Because I have a memory saying …\") and ask if they want it "
            f"deleted. If they then say yes, call memory_behind_it with delete_it=true.")


TOOLS = {"memory_behind_it": memory_behind_it}

DECLARATIONS = [{
    "name": "memory_behind_it",
    "description": ("WHY DID YOU DO THAT: when they ask why you did something, or say they didn't ask for it, and a "
                    "memory or saved shortcut is what made you do it (a line from your memory, e.g. 'davykrillion = "
                    "davykillion.com'): call this with that memory, quoted as it's written in your memory. It shows "
                    "the memory on screen with a Delete memory button. Then tell them: \"Because I have a memory "
                    "saying …, want me to delete it?\". If they say yes, call it again with delete_it=true. Don't call "
                    "it when no memory was behind it."),
    "parameters": {"type": "object", "properties": {
        "memory": {"type": "string", "description": "the memory line that made you do it, word for word"},
        "delete_it": {"type": "boolean", "description": "true only after they said yes to deleting it"}},
        "required": []},
}]
