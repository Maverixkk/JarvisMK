"""FEATURE REQUESTS — things you asked Jarvis to do that he has no way to do yet.

When you ask for something none of his tools can do, he says so in one line and asks whether to add it to his
feature list. Say yes and it's saved here, in "Feature Requests.md" in his second brain, so whoever builds him
(you, or Claude working on him) can see what to add next:

    "add that to your feature list" / "what's on your feature list?" / "take X off the feature list"

Each line keeps your own words and the date. Nothing is ever added without your yes.
"""
import datetime
import re
import threading

_lock = threading.Lock()
_TITLE = "# Feature Requests"
_INTRO = ("Things you asked Jarvis to do that he can't do yet. He only adds one when you say yes. "
          "Tick a box (or delete the line) once it's built.")
_HEAD = "## Upcoming"


def _file():
    import brain
    v = brain.vault()
    return (v / "Feature Requests.md") if v else None


def _read(f) -> str:
    try:
        return f.read_text(encoding="utf-8")
    except Exception:
        return f"{_TITLE}\n\n{_INTRO}\n\n{_HEAD}\n"


def _open_items(text: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(r"^- \[ \] (.+?)(?:  _\(.*?\)_)?\s*$", text, flags=re.M)]


def _key(s: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(w) > 2} - {
        "the", "and", "for", "you", "can", "could", "would", "able", "want", "jarvis", "please", "when"}


def add(request: str = "", asked: str = "", **_) -> str:
    request = " ".join((request or "").split()).strip().rstrip(".")
    if len(request) < 4:
        return "What should the feature do? Say it in a few words."
    f = _file()
    if f is None:
        return "My second brain folder isn't set up, so I can't keep a feature list yet."
    with _lock:
        text = _read(f)
        for it in _open_items(text):
            a, b = _key(it), _key(request)
            if a and b and len(a & b) / max(1, min(len(a), len(b))) >= 0.75:
                return f"Already on the feature list: {it}."
        if _HEAD not in text:
            text = text.rstrip("\n") + f"\n\n{_HEAD}\n"
        said = f' — you asked: "{" ".join(asked.split())[:140]}"' if asked and asked.strip() else ""
        line = f"- [ ] {request[:1].upper() + request[1:]}{said}  _({datetime.date.today():%b %d, %Y})_"
        head_at = text.index(_HEAD) + len(_HEAD)
        nxt = re.search(r"^## ", text[head_at:], flags=re.M)
        end = head_at + (nxt.start() if nxt else len(text) - head_at)
        block = text[head_at:end].rstrip("\n")
        text = text[:head_at] + block + "\n" + line + "\n" + ("\n" + text[end:] if nxt else "")
        f.write_text(text, encoding="utf-8")
    print(f"[Features] 📝 added: {request}")
    return f"Added to the feature list: {request}."


def listing() -> str:
    f = _file()
    items = _open_items(_read(f)) if f else []
    if not items:
        return "The feature list is empty."
    return f"{len(items)} on the feature list: " + "; ".join(re.sub(r" — you asked:.*$", "", i) for i in items[-10:]) + "."


def remove(request: str = "", **_) -> str:
    f = _file()
    if f is None:
        return "There's no feature list yet."
    with _lock:
        text = _read(f)
        items = _open_items(text)
        q = _key(request)
        best = max(items, key=lambda it: len(_key(it) & q), default=None) if q else None
        if not best or not (_key(best) & q):
            return "Which one should I take off the feature list?"
        text = re.sub(r"^- \[ \] " + re.escape(best) + r"(?:  _\(.*?\)_)?\s*\n?", "", text, count=1, flags=re.M)
        f.write_text(text, encoding="utf-8")
    return f"Taken off the feature list: {re.sub(r' — you asked:.*$', '', best)}."


def feature_request(action: str = "add", request: str = "", asked: str = "", **_) -> str:
    a = (action or "add").lower()
    if a in ("list", "show", "what"):
        return listing()
    if a in ("remove", "delete", "done", "drop"):
        return remove(request)
    return add(request, asked)


TOOLS = {"feature_request": feature_request}
DECLARATIONS = [{
    "name": "feature_request",
    "description": ("The list of things they asked you to do that you CAN'T do yet (no tool for it). When none of "
                    "your tools can do what they asked, say so in one short line and ask: 'Add it to my "
                    "feature list?'. ONLY after they say yes: action=add with request = the feature in a few plain "
                    "words ('mute someone in a Discord call') and asked = their words. 'What's on your feature "
                    "list?' = list. 'Take X off the feature list' = remove. Never add without their yes."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "add | list | remove"},
        "request": {"type": "string", "description": "the feature, in a few plain words"},
        "asked": {"type": "string", "description": "what they actually said when they asked for it"}},
        "required": ["action"]},
}]
