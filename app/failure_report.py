import datetime
import json
import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "failure_report.json"
DAYS = 7


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def clear() -> str:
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
    p = BASE / name
    raw = p.read_bytes()
    c = _cleared()
    if c:
        start = int(_state().get(f"from_{name}", 0) or 0)
        if p.stat().st_mtime < c.timestamp():
            return ""
        if 0 < start <= len(raw):
            raw = raw[start:]
    return raw.decode("utf-8", errors="ignore")


def _scrub(text: str) -> str:
    t = text or ""
    t = re.sub(r"(?i)([A-Z]:\\\\?Users\\\\?)[^\\\\/\s\"']+", r"\1<user>", t)
    t = re.sub(r"(?i)(/home/|/Users/)[^/\s\"']+", r"\1<user>", t)
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<email>", t)
    t = re.sub(r"\b\d{17,20}\b", "<id>", t)
    t = re.sub(r"\b(?:sk-[\w-]{10,}|[A-Za-z0-9_\-]{32,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{20,}|[A-Fa-f0-9]{32,})\b",
               "<key>", t)
    t = re.sub(r"\b(?:AIza[\w-]{30,}|gsk_[\w]{20,}|xai-[\w-]{20,}|gh[pousr]_[\w]{20,}|github_pat_[\w]{20,}|"
               r"[\w-]{23,30}\.[\w-]{6,7}\.[\w-]{25,45})", "<key>", t)
    t = re.sub(r"(?i)\b((?:api[_-]?key|key|token|auth|secret|password|bearer)[\"']?\s*[=:]\s*[\"']?|Bearer\s+)[^\s\"'&,;]{8,}",
               r"\1<key>", t)
    t = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "<ip>", t)
    t = re.sub(r"(?<![\w-])(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?![\w-])", "<phone>", t)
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


_QUOTED = re.compile(r"""(?<![A-Za-z0-9])(['"])(?=[^'"]*\s).{6,}?\1(?![A-Za-z0-9])""")


def _warnings(max_lines: int = 150) -> str:
    lines = []
    for name in ("jarvis_log_prev.txt", "jarvis_log.txt"):
        talk = False
        try:
            for line in _read_new(name).splitlines():
                if re.search(r"\b(You|Jarvis):|💬|🗣|🔧|📣|🔔|📝|command:|heard|What happened|Raw|"
                             r"^\[(?:WebSearch|YouTube)\] (?:\w+: |playing )", line):
                    talk = True
                    continue
                talk = talk and not line.startswith("[")
                if talk:
                    continue
                line = re.sub(r"(?i)\b(said|asked|not sent)\b:?.*", r"\1 (left out)", line)
                line = _QUOTED.sub("(left out)", line)
                if re.search(r"⚠|✗|failed|Failed|error|Error|couldn't|timed out|Traceback", line):
                    lines.append(line[:250])
        except Exception:
            continue
    return "\n".join(lines[-max_lines:]) or "(none)"


def _self_review() -> str:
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
        if c and day == c.date().isoformat():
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
        text = re.sub(r"<details>.*?</details>", "", text, flags=re.S)
        text = re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", text)
        text = re.sub(r"^Part of .*$", "", text, flags=re.M)
        out.append(text.strip())
    return "\n\n".join(out) or "(nothing noticed in the last week)"


def _feature_requests() -> str:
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
    import bug_report
    return bug_report.report_bug()


TOOLS = {"failure_report": _open_bug_report}
DECLARATIONS = []
