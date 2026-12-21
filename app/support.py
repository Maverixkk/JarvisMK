from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
CACHE = BASE / "config" / "support.json"
REPO = "Maverixkk/JarvisMK"
KEEP = 5
REFRESH = 12 * 3600
EVERYONE = re.compile(r"^\W*security update\b", re.I | re.M)
MAX_TRIES = 3


def _ver(text: str) -> tuple:
    m = re.search(r"\d+(?:\.\d+)*", str(text or ""))
    if not m:
        return ()
    t = tuple(int(x) for x in m.group(0).split("."))
    while len(t) > 1 and t[-1] == 0:
        t = t[:-1]
    return t


def _load() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    except Exception:
        pass


def _fetch() -> tuple[list[str], str]:
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases?per_page=30",
                                 headers={"User-Agent": "Jarvis-support", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        rows = json.loads(r.read().decode("utf-8", "replace") or "[]")
    out, need = [], ""
    for rel in rows if isinstance(rows, list) else []:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        v = str(rel.get("tag_name") or "").lstrip("vV")
        if _ver(v):
            out.append(v)
            if EVERYONE.search(str(rel.get("body") or "")) and _ver(v) > _ver(need):
                need = v
    return out, need


def releases(refresh: bool = False) -> list[str]:
    d = _load()
    if refresh or time.time() - float(d.get("fetched", 0)) > REFRESH:
        try:
            got, need = _fetch()
            if got:
                d["releases"], d["need"], d["fetched"] = got, need, time.time()
                _save(d)
        except Exception as e:
            print(f"[Support] couldn't check the release list ({str(e)[:80]}): using the last one")
    vers = sorted({v for v in d.get("releases", []) if _ver(v)}, key=_ver, reverse=True)
    return vers


def min_supported(vers: list[str] | None = None) -> str | None:
    vers = releases() if vers is None else sorted(set(vers), key=_ver, reverse=True)
    uniq = []
    for v in vers:
        if not uniq or _ver(v) != _ver(uniq[-1]):
            uniq.append(v)
    old = uniq[KEEP - 1] if len(uniq) >= KEEP else ""
    need = str(_load().get("need") or "")
    if need not in uniq:
        need = ""
    return max(old, need, key=_ver) or None


def supported(version: str, vers: list[str] | None = None) -> bool:
    v = _ver(version)
    m = min_supported(vers)
    if not v or not m:
        return True
    return v >= _ver(m)


def this_version() -> str:
    for f in (BASE / "VERSION.txt", BASE.parent / "VERSION.txt"):
        try:
            t = f.read_text(encoding="utf-8").strip()
            if t:
                return t[:20]
        except Exception:
            continue
    return ""


def _friend() -> bool:
    try:
        import bug_report
        return bool(bug_report.FRIEND_BUILD)
    except Exception:
        return False


def unsupported() -> bool:
    if not _friend():
        return False
    v = this_version()
    return bool(v) and not supported(v)


def tries_left() -> int:
    d = _load()
    t = d.get("tries", {})
    return max(0, MAX_TRIES - int(t.get(this_version(), 0))) if isinstance(t, dict) else MAX_TRIES


def note_try():
    d = _load()
    t = d.get("tries") if isinstance(d.get("tries"), dict) else {}
    v = this_version()
    t = {v: int(t.get(v, 0)) + 1}
    d["tries"] = t
    _save(d)


def line(what: str = "") -> str:
    v = this_version() or "this version"
    if what == "bug":
        return (f"NOT SENT: this version of Jarvis ({v}) is too old, so bug reports don't go through any more. Update "
                f"Jarvis first (click \"Update required\" at the top, or say \"update yourself\"), then send it again.")
    if what == "wake":
        return (f"Shared wake word learning is paused: this version of Jarvis ({v}) is too old. Your wake word still "
                f"works. Update Jarvis to turn the sharing back on.")
    if what == "updating":
        return (f"This version of Jarvis ({v}) is too old to be supported any more, so I'm updating myself. It only "
                f"takes a few seconds and keeps your settings and memory.")
    return (f"This version of Jarvis ({v}) is no longer supported. Bug reports won't go through and shared wake word "
            f"learning is paused until you update. Click \"Update required\" at the top, or say \"update yourself\".")
