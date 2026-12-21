from __future__ import annotations

import difflib
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
LOG = BASE / "config" / "memory_changes.json"
DELETED = BASE / "config" / "deleted_memories.jsonl"
FILES = {"Jarvis Memory.md": "Jarvis Memory", "Remembered.md": "Remembered"}
KEEP = 200
BULK = 25

SHOW = None
_lock = threading.Lock()
_quiet = threading.local()


def _read_log() -> list:
    try:
        return json.loads(LOG.read_text(encoding="utf-8"))
    except Exception:
        return []


def _write_log(items: list):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        tmp = LOG.with_name(LOG.name + ".saving")
        tmp.write_text(json.dumps(items[-KEEP:], ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(LOG)
    except Exception as e:
        print(f"[Memory changes] ⚠ couldn't keep the list: {e}")


def _section(lines: list, i: int) -> str:
    for j in range(min(i, len(lines) - 1), -1, -1):
        if lines[j].startswith("## "):
            return lines[j][3:].strip()
    return ""


def plain(line: str) -> str:
    t = re.sub(r"\s*_\([^)]*\)_\s*$", "", line or "")
    t = re.sub(r"(?:\s+\[\[[^\]]+\]\])+\s*$", "", t)
    return t[2:].strip() if t.startswith("- ") else t.strip()


def diff(old: str, new: str) -> tuple[list, list]:
    a, b = (old or "").split("\n"), (new or "").split("\n")
    added, gone = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ("replace", "delete"):
            gone += [(a[i], _section(a, i)) for i in range(i1, i2) if a[i].startswith("- ")]
        if op in ("replace", "insert"):
            added += [(b[j], _section(b, j)) for j in range(j1, j2) if b[j].startswith("- ")]
    moved = {l for l, _s in added} & {l for l, _s in gone}
    return [x for x in added if x[0] not in moved], [x for x in gone if x[0] not in moved]


def record(path, old: str, new: str):
    name = Path(path).name
    if name not in FILES or getattr(_quiet, "on", False):
        return
    if not (old or "").strip() and name != "Remembered.md":
        return
    try:
        added, gone = diff(old, new)
    except Exception as e:
        print(f"[Memory changes] ⚠ {e}")
        return
    if not added and not gone:
        return
    quiet = len(added) + len(gone) > BULK
    cid = f"{int(time.time() * 1000):x}"
    item = {"id": cid, "at": time.time(), "file": name, "quiet": quiet,
            "lines": [{"kind": "added", "line": l, "section": s} for l, s in added] +
                     [{"kind": "removed", "line": l, "section": s} for l, s in gone]}
    with _lock:
        items = _read_log()
        items.append(item)
        _write_log(items)
    print(f"[Memory changes] 📝 {name}: +{len(added)} -{len(gone)}" + (" (bulk, not shown)" if quiet else ""))
    if not quiet and SHOW:
        try:
            SHOW(cid)
        except Exception as e:
            print(f"[Memory changes] ⚠ show: {e}")


def get(cid: str) -> dict | None:
    return next((x for x in reversed(_read_log()) if x.get("id") == cid), None)


def where(item: dict, line: dict) -> str:
    return FILES.get(item.get("file"), item.get("file", "")) + (f"  ›  {line['section']}" if line.get("section") else "")


def _vault():
    import brain
    return brain.vault()


def _redo_line(old_line: str, new_text: str) -> str:
    tail = old_line[len(old_line.rstrip()):]
    keep = ""
    m = re.search(r"((?:\s+\[\[[^\]]+\]\])*(?:\s+_\([^)]*\)_)?)\s*$", old_line)
    if m:
        keep = m.group(1)
    return "- " + new_text.strip() + keep + tail


def _swap_copies(v: Path, old_words: str, new_words: str):
    needle = f" {old_words} (from [[Jarvis Memory]])"
    for f in v.rglob("*.md"):
        if "_Archive" in f.parts or f.name in FILES:
            continue
        try:
            t = f.read_text(encoding="utf-8")
        except Exception:
            continue
        if needle not in t:
            continue
        rows = t.split("\n")
        out = []
        for r in rows:
            if r.startswith("- ") and r.endswith(needle):
                if new_words:
                    out.append(r[: -len(needle)] + f" {new_words} (from [[Jarvis Memory]])")
            else:
                out.append(r)
        import brain
        brain._safe_write(f, "\n".join(out))


def edit(cid: str, n: int, new_text: str) -> tuple[bool, str]:
    item = get(cid)
    if not item or not (0 <= n < len(item.get("lines") or [])):
        return False, "That change isn't in the list any more."
    ln = item["lines"][n]
    cur = ln.get("now") or ln["line"]
    if ln.get("kind") != "added" or ln.get("deleted"):
        return False, "That line isn't in his memory any more."
    v = _vault()
    if not v:
        return False, "His memory folder isn't set up."
    new_text = " ".join((new_text or "").split())
    import brain
    f = v / item["file"]
    lock = brain._lock
    if item["file"] == "Remembered.md":
        import remember
        lock = remember._lock
    with lock:
        try:
            text = f.read_text(encoding="utf-8")
        except Exception:
            return False, "Couldn't open his memory."
        rows = text.split("\n")
        if cur not in rows:
            return False, "He's changed that line since. Open his Memory to edit it."
        i = rows.index(cur)
        new_line = _redo_line(cur, new_text) if new_text else None
        if new_line == cur:
            return True, "No change."
        try:
            DELETED.parent.mkdir(parents=True, exist_ok=True)
            with DELETED.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at": time.time(), "kind": "memory", "what": cur, "file": item["file"],
                                     "now": new_line or "", "from": "Memory updated"}, ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"[Memory changes] ⚠ couldn't keep a copy: {e}")
        if new_line is None:
            rows.pop(i)
        else:
            rows[i] = new_line
        _quiet.on = True
        try:
            brain._safe_write(f, "\n".join(rows))
        finally:
            _quiet.on = False
    try:
        if item["file"] == "Jarvis Memory.md":
            _quiet.on = True
            try:
                _swap_copies(v, plain(cur), plain(new_line) if new_line else "")
            finally:
                _quiet.on = False
    except Exception as e:
        print(f"[Memory changes] ⚠ topic copies: {e}")
    with _lock:
        items = _read_log()
        for x in items:
            if x.get("id") == cid:
                if new_line is None:
                    x["lines"][n]["deleted"] = True
                else:
                    x["lines"][n]["now"] = new_line
        _write_log(items)
    print(f"[Memory changes] ✏ {'deleted' if new_line is None else 'edited'}: {plain(cur)[:90]!r}")
    return True, "Deleted." if new_line is None else "Saved."
