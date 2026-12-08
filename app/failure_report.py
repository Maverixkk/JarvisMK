"""FAILURE REPORT — one button ("Download failure report" in the Memory screen) that saves a plain-text report
of what's gone wrong, to send to whoever looks after this Jarvis:

    Downloads\\Jarvis Failure Report 1.txt, then 2, 3… (always the next number, even if old ones were deleted)

What's IN it (nothing else):
  * which Jarvis version, and when;
  * errors and crashes (from jarvis_errors.txt) — file paths, user names, emails, IDs and keys scrubbed out;
  * warnings / failed actions from the log (no "You:" / "Jarvis:" conversation lines);
  * his own self-review: the problems he noticed (what was asked, what went wrong, how slow) from the last
    7 days — WITHOUT the raw tool data that's stored under them.
What's NEVER in it: memory / vault notes, contacts, messages, browser history, screenshots, files, settings, keys.
It's plain text, so whoever sends it can open it and read exactly what's in it first.
"""
import datetime
import json
import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "failure_report.json"
DAYS = 7


# ── a fresh start after an update that fixed the last report (Nov 14: "when an update that fixes his failure report
#    comes in and he downloads it make it wipe it so we don't keep getting old stuff") ─────────────────────────────
def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def clear() -> str:
    """Everything before now stays out of future reports (the logs themselves are kept; the report just starts here).
    Run by the update that fixed the last report."""
    d = _state()
    d["cleared_at"] = datetime.datetime.now().isoformat(timespec="minutes")
    for name in ("jarvis_errors.txt", "jarvis_log.txt"):
        try:
            d[f"from_{name}"] = (BASE / name).stat().st_size
        except OSError:
            d[f"from_{name}"] = 0
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(d), encoding="utf-8")
    return f"Failure report starts fresh from {d['cleared_at']}."


def _cleared() -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(_state().get("cleared_at", ""))
    except Exception:
        return None


def _read_new(name: str) -> str:
    """A log file, only what was written since the clear (all of it if it was started over since)."""
    p = BASE / name
    raw = p.read_bytes()
    c = _cleared()
    if c:
        start = int(_state().get(f"from_{name}", 0) or 0)
        if p.stat().st_mtime < c.timestamp():
            return ""                                    # (not written since the clear at all)
        if 0 < start <= len(raw):
            raw = raw[start:]
    return raw.decode("utf-8", errors="ignore")


def _scrub(text: str) -> str:
    t = text or ""
    t = re.sub(r"(?i)([A-Z]:\\\\?Users\\\\?)[^\\\\/\s\"']+", r"\1<user>", t)              # C:\Users\<name>
    t = re.sub(r"(?i)(/home/|/Users/)[^/\s\"']+", r"\1<user>", t)
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<email>", t)
    t = re.sub(r"\b\d{17,20}\b", "<id>", t)                                              # Discord ids
    t = re.sub(r"\b(?:sk-[\w-]{10,}|[A-Za-z0-9_\-]{32,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{20,}|[A-Fa-f0-9]{32,})\b",
               "<key>", t)                                                               # API keys / tokens / hashes
    t = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "<ip>", t)
    t = re.sub(r"(?<![\w-])(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?![\w-])", "<phone>", t)   # (not dates)
    t = re.sub(r"\b\d{1,6}\s+(?:[A-Z][a-z]+\s+){1,4}(?:Street|St|Road|Rd|Avenue|Ave|Circle|Cir|Drive|Dr|Lane|Ln|"
               r"Court|Ct|Boulevard|Blvd|Way|Place|Pl|Trail|Terrace|Parkway|Pkwy)\b\.?", "<address>", t)
    try:
        home = os.path.basename(str(Path.home()))
        if len(home) > 2:
            t = re.sub(re.escape(home), "<user>", t, flags=re.I)
    except Exception:
        pass
    return t


def _version() -> str:
    for f in (BASE / "VERSION.txt", BASE.parent / "VERSION.txt"):
        try:
            v = f.read_text(encoding="utf-8").strip()
            if v:
                return v
        except Exception:
            continue
    return "(no version file)"


def _errors(max_lines: int = 400) -> str:
    """Tracebacks and error lines from jarvis_errors.txt — not the download progress bars that fill it."""
    try:
        raw = _read_new("jarvis_errors.txt")
    except Exception:
        return "(no error log)"
    out, keep = [], 0
    for line in re.split(r"[\r\n]+", raw):
        if re.search(r"it/s\]|B/s|Downloading bytes|Reconstructing|Fetching \d+ files|^\s*\x1b|^\s*$", line):
            continue
        if line.startswith("Traceback"):
            keep = 40
        if keep or re.search(r"Error|Exception|⚠|WARNING|failed|Failed", line):
            out.append(line[:300])
            keep = max(0, keep - 1)
    return "\n".join(out[-max_lines:]) or "(no errors logged)"


def _warnings(max_lines: int = 150) -> str:
    """Warning / failure lines from the log — never the conversation itself."""
    lines = []
    for name in ("jarvis_log_prev.txt", "jarvis_log.txt"):
        try:
            for line in _read_new(name).splitlines():
                if re.search(r"\b(You|Jarvis):|💬|🗣|command:|heard|What happened|Raw", line):
                    continue
                if re.search(r"⚠|✗|failed|Failed|error|Error|couldn't|timed out|Traceback", line):
                    lines.append(line[:250])
        except Exception:
            continue
    return "\n".join(lines[-max_lines:]) or "(none)"


def _self_review() -> str:
    """The problems he noticed in the last 7 days — the write-ups only, not the raw exchanges under them."""
    try:
        import brain
        v = brain.vault()
    except Exception:
        v = None
    if not v or not (Path(v) / "Review").exists():
        return "(no self-review notes)"
    cutoff = (datetime.date.today() - datetime.timedelta(days=DAYS)).isoformat()
    c = _cleared()
    if c and c.date().isoformat() > cutoff:
        cutoff = c.date().isoformat()
    out = []
    for f in sorted((Path(v) / "Review").glob("Review *.md")):
        day = f.stem.replace("Review ", "")
        if day < cutoff:
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        if c and day == c.date().isoformat():        # the day of the clear: only what came after it
            keep, on = [], True
            for ln in text.splitlines():
                m = re.match(r"^## (\d{1,2}):(\d{2})", ln)
                if m:
                    on = (int(m.group(1)), int(m.group(2))) >= (c.hour, c.minute)
                if on or ln.startswith("# "):
                    keep.append(ln)
            text = "\n".join(keep)
            if not re.search(r"^## ", text, re.M):
                continue
        text = re.sub(r"<details>.*?</details>", "", text, flags=re.S)                  # raw tool data: left out
        text = re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", text)
        text = re.sub(r"^Part of .*$", "", text, flags=re.M)
        out.append(text.strip())
    return "\n\n".join(out) or "(nothing noticed in the last week)"


def _feature_requests() -> str:
    """The things they asked Jarvis for that he can't do yet (Feature Requests.md) — their own words."""
    try:
        import feature_requests
        f = feature_requests._file()
        items = feature_requests._open_items(feature_requests._read(f)) if f else []
    except Exception:
        items = []
    return "\n".join(f"- {i}" for i in items) or "(none asked for yet)"


def next_path() -> Path:
    dl = Path.home() / "Downloads"
    dl.mkdir(exist_ok=True)
    nums = [int(m.group(1)) for p in dl.glob("Jarvis Failure Report *.txt")
            if (m := re.search(r"Report (\d+)\.txt$", p.name))]
    try:
        last = int(json.loads(STATE.read_text(encoding="utf-8")).get("last", 0))
    except Exception:
        last = 0
    n = max([last] + nums) + 1
    return dl / f"Jarvis Failure Report {n}.txt"


def make() -> Path:
    path = next_path()
    n = int(re.search(r"(\d+)\.txt$", path.name).group(1))
    now = datetime.datetime.now()
    body = (f"JARVIS FAILURE REPORT #{n}\n"
            f"Made: {now:%Y-%m-%d %H:%M}   Version: {_version()}\n"
            f"Only errors, failed actions, Jarvis's own notes on his mistakes (last {DAYS} days) and feature "
            f"requests are in here — "
            f"no memory, contacts, messages, history, screenshots or files. Names, paths, emails and keys are "
            f"scrubbed. Read it before you send it.\n\n"
            + (f"(Starts {_cleared():%Y-%m-%d %H:%M}, when the update that fixed the last report was installed.)\n\n"
               if _cleared() else "") +
            f"=== 1. Errors and crashes ===\n{_scrub(_errors())}\n\n"
            f"=== 2. Warnings and failed actions ===\n{_scrub(_warnings())}\n\n"
            f"=== 3. What Jarvis noticed he got wrong ===\n{_scrub(_self_review())}\n\n"
            f"=== 4. Things asked for that he can't do yet (feature requests) ===\n{_scrub(_feature_requests())}\n")
    path.write_text(body, encoding="utf-8")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    d = _state()
    d.update(last=n, at=now.isoformat())
    STATE.write_text(json.dumps(d), encoding="utf-8")
    return path


def show_in_folder(path: Path):
    """Open Downloads with the report selected (ready to drag into Discord)."""
    try:
        import subprocess
        subprocess.Popen(["explorer", "/select,", str(path)])
    except Exception:
        pass


def failure_report(**_) -> str:
    try:
        p = make()
        show_in_folder(p)
        return f"Saved '{p.name}' in Downloads (opened the folder) — they can send it on Discord."
    except Exception as e:
        return f"Couldn't make the failure report: {str(e)[:120]}"


DECLARATION = {
    "name": "failure_report",
    "description": ("Save a failure report (errors, failed actions, his own notes on mistakes — nothing private) as "
                    "'Jarvis Failure Report N.txt' in Downloads, to send to whoever set up this Jarvis. For 'make a "
                    "failure report', 'send my logs', 'report a bug'."),
    "parameters": {"type": "OBJECT", "properties": {}, "required": []},
}


def _open_bug_report(**_) -> str:
    """Nov 21: "i want the report a bug to now replace the falure report". The report's pieces live on here
    (bug_report.bug_info uses them, and updates still call clear()); asking for one opens Report a bug."""
    import bug_report
    return bug_report.report_bug()


TOOLS = {"failure_report": _open_bug_report}     # (old learned shortcuts still land somewhere sensible)
DECLARATIONS = []                                # (the AI is offered report_bug instead)
