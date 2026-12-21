import difflib
import json
import re
import threading
import time
from pathlib import Path

FILE = Path(__file__).resolve().parent / "config" / "heard_fixes.json"
_lock = threading.Lock()
_cache = {"at": 0.0, "fixes": []}
_NUM = re.compile(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|"
                  r"forty|fifty|sixty|hundred|half|quarter)\b", re.I)
_EXPLICIT = re.compile(r"^\W*(?:(?:no+|nope|nah)\b[\s,.!]*(?:[^.?!]{0,40}?\s)?)?"
                       r"(?P<kw>i said|i meant|i mean|i was saying|i asked)\b[\s,:]*", re.I)
_NOT_A_FIX = re.compile(r"\b(?:what|know|sure|remember|forgot|forget)\s+$", re.I)
_NO_LEAD = re.compile(r"^\W*no+[\s,.!]+(?:jarvis[\s,.!]+)?", re.I)


def _words(text: str) -> list[str]:
    t = re.sub(r"\bjarvis\b", " ", (text or "").lower())
    return re.findall(r"[a-z0-9']+", t)


def _load() -> list[dict]:
    with _lock:
        if time.time() - _cache["at"] > 5:
            try:
                _cache["fixes"] = json.loads(FILE.read_text(encoding="utf-8"))
            except Exception:
                _cache["fixes"] = []
            _cache["at"] = time.time()
        return list(_cache["fixes"])


def _save(fixes: list[dict]):
    with _lock:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(fixes[-300:], indent=2), encoding="utf-8")
        _cache["fixes"], _cache["at"] = fixes[-300:], time.time()


def sounds_alike(a: str, b: str) -> float:
    x, y = " ".join(_words(a)), " ".join(_words(b))
    if not x or not y:
        return 0.0
    return max(difflib.SequenceMatcher(None, x, y).ratio(),
               difflib.SequenceMatcher(None, x.replace(" ", ""), y.replace(" ", "")).ratio())


def _safe(f: dict) -> bool:
    heard, meant = f.get("heard", ""), f.get("meant", "")
    if len(re.sub(r"[^a-z]", "", heard)) < 3:
        return False
    if f.get("scope") == "start":
        return sounds_alike(heard, meant) >= 0.6
    return True


def apply(text: str) -> tuple[str, bool]:
    fixes = [f for f in _load() if _safe(f) and not f.get("pending")]
    if not fixes or not text:
        return text, False
    w = _words(text)
    joined = " ".join(w)
    for f in fixes:
        if f.get("scope") == "whole" and joined == f["heard"]:
            return f["meant"], True
    for f in sorted((f for f in fixes if f.get("scope") == "start"), key=lambda f: -len(f["heard"])):
        hw = f["heard"].split()
        if w[:len(hw)] == hw and len(w) >= len(hw):
            return " ".join([f["meant"]] + w[len(hw):]), True
    return text, False


def learn(wrong: str, right: str, remember: bool = True) -> str | None:
    a, b = _words(wrong), _words(right)
    if not a or not b or a == b or sounds_alike(wrong, right) < 0.55:
        return None
    if [m.group(0) for m in _NUM.finditer(" ".join(a))] != [m.group(0) for m in _NUM.finditer(" ".join(b))]:
        return None
    ops = [op for op in difflib.SequenceMatcher(None, a, b).get_opcodes() if op[0] != "equal"]
    if not ops or any(op[0] != "replace" for op in ops):
        return None
    _, i1, i2, j1, j2 = ops[0]
    heard, meant = " ".join(a[i1:i2]), " ".join(b[j1:j2])
    if len(ops) == 1 and i1 == 0 and j1 == 0 and not _NUM.search(heard + " " + meant):
        fix = {"heard": heard, "meant": meant, "scope": "start"}
    else:
        fix = {"heard": " ".join(a), "meant": " ".join(b), "scope": "whole"}
    if not _safe(fix):
        return None
    fix["at"] = time.strftime("%Y-%m-%d")
    if remember and fix["scope"] == "start" and len(heard.split()) == 1:
        same = [f for f in _load() if f["heard"] == fix["heard"] and f.get("scope") == "start"
                and f["meant"] == fix["meant"]]
        if not same:
            rest = [f for f in _load() if not (f["heard"] == fix["heard"] and f.get("scope") == "start"
                                               and f.get("pending"))]
            _save(rest + [dict(fix, pending=True)])
            desc = f"\"{fix['heard']}\" → \"{fix['meant']}\" (at the start of a command, noted once)"
            print(f"[Heard] 👂 noted a mishearing (used if it happens again): {desc}")
            return desc
    fixes = [f for f in _load() if not (f["heard"] == fix["heard"] and f.get("scope") == fix["scope"])]
    fixes = [f for f in fixes if not (f["heard"] == fix["meant"] and f["meant"] == fix["heard"])]
    _save(fixes + [fix])
    desc = f"\"{fix['heard']}\" → \"{fix['meant']}\"" + (" (at the start of a command)" if fix["scope"] == "start" else "")
    print(f"[Heard] 👂 learned a mishearing: {desc}")
    if not remember:
        return desc
    try:
        import brain
        brain.learn("correction", f"Speech-to-text heard \"{' '.join(a)}\" when the user said \"{' '.join(b)}\"",
                    ["Speech recognition"])
    except Exception:
        pass
    return desc


def explicit_correction(text: str) -> str | None:
    m = _EXPLICIT.match(text or "")
    if not m or len(text[m.end():].split()) < 1:
        return None
    rest = text[m.end():].strip(" .!?")
    if _NOT_A_FIX.search(text[:m.start("kw")]) or re.fullmatch(r"(?:it|that|this|so|nothing|what)\W*", rest, re.I):
        return None
    return rest or None


def strip_no(text: str) -> str:
    return _NO_LEAD.sub("", text or "").strip()
