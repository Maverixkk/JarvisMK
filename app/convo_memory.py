"""Conversation memory that survives restarts.

Every exchange is saved to config/conversation.json. When Jarvis starts again, the recent part of the
conversation comes back, so "do that" or "the song from earlier" still make sense after a restart.
Long conversations stay fast: older exchanges are condensed into a short running summary (in the
background, by the fast model), and that summary rides along with every request.
"""
import json
import re
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
FILE = BASE_DIR / "config" / "conversation.json"
KEEP_HOURS = 12            # after this long apart, a new day's conversation starts fresh (the summary stays)
MAX_ENTRIES = 40           # beyond this, the oldest get folded into the summary
_lock = threading.Lock()
_summarising = threading.Event()


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"entries": [], "summary": "", "summary_at": 0}


def _save(d: dict):
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(FILE)
    except Exception as e:
        print(f"[Memory] couldn't save the conversation: {e}")


def record(user: str, reply: str):
    """Save one exchange (called after every command)."""
    try:
        import incognito
        if incognito.on():
            return                                        # (Dec 1: incognito: nothing carried to the next start)
    except Exception:
        pass
    from redact import redact
    user, reply = redact((user or "").strip()), redact((reply or "").strip())
    if not user and not reply:
        return
    with _lock:
        d = _load()
        d["entries"].append({"t": time.time(), "you": user[:400], "jarvis": reply[:500]})
        _save(d)
        long = len(d["entries"]) > MAX_ENTRIES
    if long and not _summarising.is_set():
        threading.Thread(target=_fold_old, daemon=True, name="convo-summary").start()


def _fold_old():
    """Condense the oldest exchanges into the running summary."""
    _summarising.set()
    try:
        with _lock:
            d = _load()
            old = d["entries"][: len(d["entries"]) - MAX_ENTRIES // 2]
            prev = d.get("summary", "")
        if not old:
            return
        lines = "\n".join(f"- {time.strftime('%a %H:%M', time.localtime(e['t']))} You: {e['you']} | Jarvis: {e['jarvis']}"
                          for e in old)
        import claude_client as cc
        text = cc.complete(
            (f"EARLIER SUMMARY:\n{prev}\n\n" if prev else "") + f"MORE OF THE CONVERSATION:\n{lines}",
            system=("You keep a short running memory of a voice assistant's conversation with its user. Merge the "
                    "new exchanges into the summary: what they asked for, what was done, preferences or plans THEY "
                    "stated in their own words (never something only Jarvis said, guessed or joked, and never a "
                    "judgement of their character), anything unfinished. Drop small talk and instant commands that don't matter later "
                    "(skips, volume). Max 120 words, plain sentences, newest at the end."),
            max_tokens=300).strip()
        if text:
            with _lock:
                d = _load()
                ids = {(e["t"], e["you"]) for e in old}
                d["entries"] = [e for e in d["entries"] if (e["t"], e["you"]) not in ids]
                d["summary"], d["summary_at"] = text, time.time()
                _save(d)
            print("[Memory] 🧠 folded older conversation into the summary")
    except Exception as e:
        print(f"[Memory] summary failed: {e}")
    finally:
        _summarising.clear()


def summary_line() -> str:
    """The condensed older part of the conversation (sent with every request)."""
    d = _load()
    s = (d.get("summary") or "").strip()
    return f"[Earlier in your conversations with the user (condensed)] {s}\n" if s else ""


_SCHOOL_NO = re.compile(r"\b(?:won'?t|will not|can'?t|cannot|not going to)\s+(?:\w+\s+){0,2}(?:give|supply|provide|"
                        r"share|do)\b.{0,60}\b(?:answers?|quiz|test|homework|assignment)", re.I)


def carryover(n: int = 12) -> str:
    """The last few exchanges from before a restart, if they were recent."""
    d = _load()
    recent = [e for e in d.get("entries", []) if time.time() - e["t"] < KEEP_HOURS * 3600
              and not _SCHOOL_NO.search(e.get("jarvis") or "")][-n:]    # (Nov 16: an old "no" kept him refusing)
    if not recent:
        return ""
    lines = "\n".join(f"- ({time.strftime('%H:%M', time.localtime(e['t']))}) You: {e['you']} | You replied: {e['jarvis']}"
                      for e in recent)
    return ("[System: you were restarted. This is the end of your conversation with the user from before the restart — "
            "carry on from it naturally; don't mention the restart unless asked.]\n" + lines)
