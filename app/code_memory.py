"""b360 (Dec 6, owner: "organize all his memorys from coding sessions into a group … so he learns like how our s brain
works, and how you get better at coding the more i code with you … since theres no chat history he needs to keep
track of things"). His coding memory, in his second brain, as its own cluster on the Memory map:

  Interests/Coding.md                    the hub (glows in the middle of the cluster)
  Coding/<Project>.md                    one per project folder: what it is, how it's built, how to run / test it,
                                         gotchas, decisions, and "Where we left off" (his own S-brain "Where We Left Off")
  Coding/Sessions/<date> <Project>.md    a log per day per project: what was asked, files changed, what's left;
                                         written by code, no AI cost. Compaction summaries land here too.
  Coding/Coding Lessons.md               how YOU want code done, for every project ("back up first", …)

Every note carries "Interests: [[Coding]]" so the map pulls them together. Everything is read back into each Code
mode request (context()), so he picks up where he left off like a chat he's been using for a while.
"""
import datetime
import re
import threading
from pathlib import Path

import brain

_lock = threading.RLock()        # (re-entrant: the session log takes it, then project_note takes it again)
HUB = "Coding"
LESSONS = "Coding Lessons"
SECTIONS = {"about": "What it is", "build": "How it's built", "run": "How to run and test it",
            "gotcha": "Gotchas", "decision": "Decisions", "left_off": "Where we left off"}
_ORDER = ["about", "build", "run", "gotcha", "decision", "left_off"]
_CAP = {"about": 600, "build": 1200, "run": 600, "gotcha": 1400, "decision": 900, "left_off": 900}


def _off() -> bool:
    try:
        import incognito
        return incognito.on()
    except Exception:
        return False


def _root() -> Path | None:
    v = brain.vault()
    return Path(v) if v else None


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _now() -> str:
    return datetime.datetime.now().strftime("%I:%M %p").lstrip("0")


def _ensure_hub(v: Path):
    hub = v / "Interests" / f"{HUB}.md"
    if not hub.exists():
        hub.parent.mkdir(parents=True, exist_ok=True)
        brain._safe_write(hub, f"# {HUB}\n\nPart of [[Interests]]\n\nWhat he's learned from coding with you: one note "
                               f"per project, a log per session, and [[{LESSONS}]].\n")
    les = v / "Coding" / f"{LESSONS}.md"
    if not les.exists():
        les.parent.mkdir(parents=True, exist_ok=True)
        brain._safe_write(les, f"# {LESSONS}\n\nInterests: [[{HUB}]]\n\nHow they want code done, in every project. "
                               f"Follow these every time.\n\n## Lessons\n\n")


def _taken_elsewhere(v: Path, stem: str) -> bool:
    low = stem.lower()
    for p in v.rglob("*.md"):
        if p.stem.lower() == low and p.relative_to(v).parts[0] != "Coding":
            return True
    return False


def _index(v: Path) -> dict:
    """{folder path (lower): note path} for every project note."""
    out = {}
    for p in (v / "Coding").glob("*.md"):
        m = re.search(r"^Folder:\s*`([^`]+)`", _read(p), re.M)
        if m:
            out[m.group(1).strip().lower()] = p
    return out


def project_note(folder: str, create: bool = True) -> Path | None:
    """The project's note (made the first time Code mode connects to the folder)."""
    v = _root()
    if not v or not folder:
        return None
    folder = str(Path(folder))
    with _lock:
        hit = _index(v).get(folder.lower())
        if hit or not create or _off():
            return hit
        _ensure_hub(v)
        stem = brain._safe(Path(folder).name or "Project")
        if _taken_elsewhere(v, stem):                     # (note names are unique across the vault)
            stem = f"{stem} (code)"
        p = v / "Coding" / f"{stem}.md"
        n = 2
        while p.exists():
            p = v / "Coding" / f"{stem} {n}.md"
            n += 1
        body = [f"# {p.stem}", "", f"Interests: [[{HUB}]]", f"Folder: `{folder}`",
                f"Started: {datetime.date.today().isoformat()}", ""]
        for k in _ORDER:
            body += [f"## {SECTIONS[k]}", ""]
        body += ["## Sessions", ""]
        brain._safe_write(p, "\n".join(body))
        print(f"[CodeMemory] 📁 new project note: {p.stem}")
        return p


def _section(text: str, title: str) -> tuple[int, int]:
    m = re.search(rf"^## {re.escape(title)}\s*$", text, re.M)
    if not m:
        return -1, -1
    nxt = re.search(r"^## ", text[m.end():], re.M)
    return m.end(), m.end() + (nxt.start() if nxt else len(text) - m.end())


def _lines(text: str, title: str) -> list[str]:
    a, b = _section(text, title)
    return [l for l in text[a:b].splitlines() if l.strip()] if a >= 0 else []


def _set_section(text: str, title: str, lines: list[str]) -> str:
    a, b = _section(text, title)
    block = "\n" + "\n".join(lines) + "\n\n"
    if a < 0:
        return text.rstrip("\n") + f"\n\n## {title}\n" + block
    return text[:a] + block + text[b:].lstrip("\n")


def remember(folder: str, kind: str, text: str) -> str:
    """Add to a project section; left_off REPLACES what was there (it's "where we are now")."""
    kind = (kind or "").lower().replace(" ", "_").replace("-", "_")
    kind = {"where_we_left_off": "left_off", "leftoff": "left_off", "status": "left_off", "next": "left_off",
            "how_to_run": "run", "test": "run", "tests": "run", "architecture": "build", "structure": "build",
            "what_it_is": "about", "overview": "about", "bug": "gotcha", "gotchas": "gotcha",
            "decisions": "decision"}.get(kind, kind)
    text = (text or "").strip()
    if kind not in SECTIONS or not text:
        return f"NOT SAVED: kind is one of {', '.join(SECTIONS)} (and say something)."
    if _off():
        return "Not saved: incognito is on."
    p = project_note(folder)
    if not p:
        return "NOT SAVED: no project folder connected (connect one with code_connect)."
    with _lock:
        t = _read(p)
        title = SECTIONS[kind]
        if kind == "left_off":
            new = [f"_{datetime.date.today().isoformat()} {_now()}_"] + [
                l if l.startswith(("-", "*")) else f"- {l}" for l in text.splitlines() if l.strip()]
        else:
            old = _lines(t, title)
            if any(brain._similar(l.lstrip("- "), text) > 0.86 for l in old):
                return "Already in the project notes."
            new = old + [f"- {text}"]
            while len("\n".join(new)) > _CAP[kind] * 2 and len(new) > 4:   # (the oldest go once a section's long)
                new.pop(0)
        brain._safe_write(p, _set_section(t, title, new))
    return f"Saved to {p.stem} › {SECTIONS[kind]}. Don't mention it unless they ask."


def lesson(text: str) -> str:
    text = (text or "").strip()
    if len(text.split()) < 4:
        return "Too short to be a rule: write the whole thing (when X, do Y). Nothing saved."
    if _off():
        return "Not saved: incognito is on."
    v = _root()
    if not v:
        return "NOT SAVED: no second brain folder."
    with _lock:
        _ensure_hub(v)
        p = v / "Coding" / f"{LESSONS}.md"
        t = _read(p)
        old = _lines(t, "Lessons")
        if any(brain._similar(l.lstrip("- "), text) > 0.86 for l in old):
            return "Already one of the coding lessons."
        brain._safe_write(p, _set_section(t, "Lessons", old + [f"- {text}  _({datetime.date.today().isoformat()})_"]))
    return "Saved as a coding lesson (every project). Don't mention it — just follow it."


def lessons() -> list[str]:
    v = _root()
    if not v:
        return []
    t = _read(v / "Coding" / f"{LESSONS}.md")
    return [re.sub(r"\s+_\(\d{4}-\d\d-\d\d\)_\s*$", "", l).lstrip("- ").strip() for l in _lines(t, "Lessons")]


def projects() -> list[tuple[str, str]]:
    """(note name, folder) for every project he's worked on."""
    v = _root()
    if not v:
        return []
    return sorted(((p.stem, f) for f, p in _index(v).items()), key=lambda x: x[0].lower())


def _session_path(v: Path, proj: str) -> Path:
    return v / "Coding" / "Sessions" / f"{datetime.date.today().isoformat()} {proj}.md"


def _session_file(folder: str) -> Path | None:
    v = _root()
    p = project_note(folder)
    if not v or not p:
        return None
    s = _session_path(v, p.stem)
    if not s.exists():
        s.parent.mkdir(parents=True, exist_ok=True)
        brain._safe_write(s, f"# {s.stem}\n\nInterests: [[{HUB}]]\nProject: [[{p.stem}]]\n\n## Log\n\n")
        t = _read(p)
        brain._safe_write(p, _set_section(t, "Sessions", _lines(t, "Sessions") + [f"- [[{s.stem}]]"]))
    return s


def log_request(folder: str, asked: str, changes: list[dict], steps: list[str], reply: str = ""):
    """(main, after a Code mode request) one line in today's session log. No AI involved."""
    if _off() or not folder:
        return
    try:
        with _lock:
            s = _session_file(folder)
            if not s:
                return
            ch = ", ".join(f"{c.get('name')} (+{c.get('added', 0)} −{c.get('removed', 0)})" for c in changes[:12])
            q = re.sub(r"\s+", " ", asked or "").strip()[:220]
            said = re.sub(r"\s+", " ", reply or "").strip()[:240]
            line = f"- {_now()} — asked: {q}"
            if ch:
                line += f"\n  - changed: {ch}"
            ran = sum(1 for x in steps if x.startswith("Running"))
            if ran:
                line += f"\n  - ran {ran} command{'s' if ran != 1 else ''}"
            if said:
                line += f"\n  - he said: {said}"
            brain._safe_append(s, line + "\n")
    except Exception as e:
        print(f"[CodeMemory] log: {e}")


def log_summary(folder: str, summary: str, why: str = "compacted"):
    """A compaction summary goes in the session log, so the older part of the chat is never really gone."""
    if _off() or not folder or not summary:
        return
    try:
        with _lock:
            s = _session_file(folder)
            if s:
                brain._safe_append(s, f"\n## Summary ({why} {_now()})\n\n{summary.strip()}\n\n## Log\n\n")
    except Exception as e:
        print(f"[CodeMemory] summary: {e}")


def recent_log(folder: str, n: int = 6) -> list[str]:
    v = _root()
    p = project_note(folder, create=False)
    if not v or not p:
        return []
    files = sorted((v / "Coding" / "Sessions").glob(f"* {p.stem}.md"))[-2:]
    out = []
    for f in files:
        out += [l for l in _read(f).splitlines() if l.startswith("- ")]
    return out[-n:]


def context(folder: str, max_chars: int = 4000) -> str:
    """What goes into every Code mode request: the project's notes, the coding lessons, the last few log lines."""
    parts = []
    les = lessons()
    if les:
        parts.append("CODING LESSONS (how they want code done — follow every time):\n" + "\n".join(f"- {l}" for l in les[-25:]))
    p = project_note(folder, create=False) if folder else None
    if p:
        t = _read(p)
        sec = []
        for k in _ORDER:
            ls = _lines(t, SECTIONS[k])
            if ls:
                body = "\n".join(ls)
                if len(body) > _CAP[k]:
                    body = "…" + body[-_CAP[k]:]
                sec.append(f"{SECTIONS[k]}:\n{body}")
        parts.append(f"PROJECT NOTES ({p.stem}):\n" + ("\n".join(sec) if sec else "(nothing yet — fill them in as you learn "
                                                                              "the project)"))
        log = recent_log(folder)
        if log:
            parts.append("LAST TIME (session log):\n" + "\n".join(log))
    elif not folder:
        pr = projects()
        if pr:
            parts.append("PROJECTS YOU'VE WORKED ON (connect with code_connect + the folder):\n"
                         + "\n".join(f"- {n}: {f}" for n, f in pr[:15]))
    out = "\n".join(parts)
    return out[:max_chars]


def code_memory(action: str = "note", kind: str = "", text: str = "", **_) -> str:
    import jarvis_modes as jm
    a = (action or "note").lower()
    if a == "lesson":
        return lesson(text)
    if a == "read":
        f = jm.code_dir()
        return context(f, 12000) or "Nothing saved yet."
    return remember(jm.code_dir(), kind, text)


TOOLS = {"code_memory": code_memory}
DECLARATIONS = [{
    "name": "code_memory",
    "description": (
        "Your coding memory (their second brain's Coding area). Use it like a careful developer's notes, silently, "
        "in the same turn as your work:\n"
        "• action=note, kind=about|build|run|gotcha|decision — what you learn about THIS project (what it is, how it's "
        "laid out, how to run / test it, traps you hit, choices made and why). One short line each.\n"
        "• action=note, kind=left_off — when you finish a job or stop: where things stand and what's next (replaces "
        "the old one).\n"
        "• action=lesson — when they correct HOW you code ('back up first', 'show me before calling it done'): a rule "
        "for every project, written as 'when X, do Y'.\n"
        "• action=read — the full notes (they're already summarized in every Code mode request)."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "note | lesson | read"},
        "kind": {"type": "string", "description": "about | build | run | gotcha | decision | left_off (for note)"},
        "text": {"type": "string"}},
        "required": ["action"]}}]
