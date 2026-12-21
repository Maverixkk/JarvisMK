import json
import re
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "pronounce.json"
DEFAULTS = {"mic": "Mike", "mics": "Mikes",
            "hmph": "humph", "hmmph": "humph", "tch": "ugh", "b-baka": "bah, baka"}
_lock = threading.Lock()
_cache = {"key": None, "words": dict(DEFAULTS), "rx": None}


def _load() -> dict:
    try:
        st = FILE.stat()
        key = (str(FILE), st.st_mtime_ns, st.st_size)
    except OSError:
        key = (str(FILE), None, None)
    if key == _cache["key"]:
        return _cache["words"]
    words = dict(DEFAULTS)
    try:
        saved = json.loads(FILE.read_text(encoding="utf-8")).get("words") or {}
        for k, v in saved.items():
            if isinstance(k, str) and k.strip():
                if v:
                    words[k.strip().lower()] = str(v)
                else:
                    words.pop(k.strip().lower(), None)
    except Exception:
        pass
    _cache.update(key=key, words=words, rx=_compile(words))
    return words


def _compile(words: dict):
    keys = sorted((k for k in words if k), key=len, reverse=True)
    if not keys:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k) for k in keys) + r")(?!\w)", re.I)


_NOT_NAMES = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february",
              "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
              "today", "tomorrow", "yesterday", "tonight", "please", "though", "too", "again", "anyway", "then"}
_END_NAME = re.compile(r",\s+([A-Z][a-z]+(?:'s)?)(?=[.!?]+(?:\s|$)|$)")


def _flow_names(text: str) -> str:
    return _END_NAME.sub(lambda m: m.group(0) if m.group(1).lower() in _NOT_NAMES else " " + m.group(1), text)


_STUTTER = re.compile(r"(?<![\w-])([A-Za-z])-(?=\1)([A-Za-z][\w']*)", re.I)


def _stutter(text: str) -> str:
    return _STUTTER.sub(lambda m: (m.group(2)[0].upper() if m.group(1).isupper() else m.group(2)[0]) + m.group(2)[1:],
                        text)


def apply(text: str) -> str:
    if not text:
        return text
    text = _flow_names(text)
    words = _load()
    rx = _cache["rx"]
    if rx is not None:
        def swap(m):
            say = words.get(m.group(0).lower(), m.group(0))
            return say[:1].upper() + say[1:] if m.group(0)[:1].isupper() and say else say
        text = rx.sub(swap, text)
    return _stutter(text)


def _save_words(saved: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"words": saved}, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)


def _saved() -> dict:
    try:
        return dict(json.loads(FILE.read_text(encoding="utf-8")).get("words") or {})
    except Exception:
        return {}


def _sounds(say_as: str) -> str:
    s = re.sub(r"[\"“”‘’`]", "", say_as or "").strip().strip(".,!?;:'")
    return re.sub(r"[\s_]+", "-", s)


def pronounce(word: str = "", say_as: str = "", action: str = "set", **_) -> str:
    a = (action or "set").strip().lower()
    w = re.sub(r"[\"“”`]", "", word or "").strip().strip(".,!?;:")
    if a == "list":
        words = _load()
        return ("How I say things: " + "; ".join(f"{k} -> {v}" for k, v in sorted(words.items()))) if words \
            else "No pronunciations saved."
    if not w:
        return "Which word? (The word as it's written in your replies.)"
    with _lock:
        saved = _saved()
        if a in ("remove", "delete", "forget", "reset"):
            if w.lower() in DEFAULTS:
                saved[w.lower()] = ""
            elif not any(k.lower() == w.lower() for k in saved):
                return f"I had nothing saved for how to say '{w}'."
            else:
                saved = {k: v for k, v in saved.items() if k.lower() != w.lower()}
            _save_words(saved)
            _cache["key"] = None
            return f"Removed: I'll read '{w}' normally again."
        s = _sounds(say_as)
        if not s:
            return "How do they say it? Use THEIR sounds, e.g. 'shi vawn' -> say_as 'shi-vawn'."
        if s.lower() == w.lower():
            return f"'{s}' is just how it's written — ask them how it sounds (their own sounds, e.g. 'shi vawn')."
        if len(s) > 60 or len(w) > 60:
            return "That's too long for one word — save one word at a time."
        saved = {k: v for k, v in saved.items() if k.lower() != w.lower()}
        saved[w.lower()] = s
        _save_words(saved)
        _cache["key"] = None
    return f"Saved: '{w}' is now spoken as '{s}' (only out loud; the spelling stays '{w}')."


DECLARATION = {
    "name": "pronounce",
    "description": ("Save how to SAY a word out loud, for good — use it whenever they correct your pronunciation "
                    "('it's pronounced shi vawn', 'you're saying X wrong, it's ...'). Only changes speech; the "
                    "spelling on screen and in messages stays. This is the only way a pronunciation sticks: never "
                    "say you'll pronounce something differently without calling this."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "set (default) | remove | list"},
        "word": {"type": "STRING", "description": "the word exactly as it's WRITTEN in your replies ('Siobhan')"},
        "say_as": {"type": "STRING", "description": (
            "the USER's own sounds, hyphen-joined: they said 'shi vawn' -> 'shi-vawn'. Copy their sounds — never "
            "invent a new spelling of the word (not 'Shivon', not 'Sio-ban').")}},
        "required": ["word"]},
}
TOOLS = {"pronounce": pronounce}
DECLARATIONS = [DECLARATION]
