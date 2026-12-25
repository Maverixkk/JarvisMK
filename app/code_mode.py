import datetime
import fnmatch
import os
import re
import shutil
import subprocess
from pathlib import Path

import jarvis_modes as modes

_SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".jarvis_backups", "dist", "build", ".next",
         ".idea", ".vs", "bin", "obj"}


def _root() -> Path:
    if not modes.code_on():
        raise PermissionError("Code mode is off.")
    d = modes.code_dir()
    if not d:
        raise PermissionError("No project folder is connected yet. Connect one with code_connect (ask which folder "
                              "if they haven't said).")
    return Path(d).resolve()


_NO_GO = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin", "system volume information"}


def _too_broad(p: Path) -> str:
    if p.parent == p:
        return "a whole drive"
    if p == Path.home():
        return "your whole user folder"
    if any(part.lower() in _NO_GO for part in p.parts[1:2]):
        return "a Windows system folder"
    return ""


def _search_roots() -> list[Path]:
    h = Path.home()
    roots = [h / "Desktop", h / "Documents", h / "Downloads", h / "source" / "repos", h / "Projects", h]
    roots += [p for p in h.glob("OneDrive*") if p.is_dir()]
    import string
    roots += [Path(f"{d}:\\") for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    return [r for r in roots if r.is_dir()]


def _find(name: str, limit_s: float = 4.0) -> list[Path]:
    import time
    want = name.strip().strip("\"'").lower()
    exact, near, seen, t0 = [], [], set(), time.time()
    for root in _search_roots():
        stack = [(root, 0)]
        while stack and time.time() - t0 < limit_s:
            d, depth = stack.pop()
            try:
                kids = [k for k in d.iterdir() if k.is_dir()]
            except Exception:
                continue
            for k in kids:
                low = k.name.lower()
                if low in _SKIP or low.startswith((".", "$")) or low in _NO_GO or k in seen:
                    continue
                seen.add(k)
                if low == want:
                    exact.append(k)
                elif want in low:
                    near.append(k)
                if depth < 2:
                    stack.append((k, depth + 1))
    return exact or near


def code_connect(path: str = "", create: bool = False, **_) -> str:
    if not modes.code_on():
        return "ERROR: Code mode is off."
    raw = (path or "").strip().strip("\"'")
    if not raw:
        return "Say which folder: a path or its name."
    p = Path(os.path.expandvars(os.path.expanduser(raw)))
    if p.is_absolute() and not p.is_dir() and not create:
        p = Path(p.name)
    if not p.is_absolute():
        hits = _find(p.name or raw)
        hits = [h for h in hits if not _too_broad(h)]
        if len(hits) == 1:
            p = hits[0]
        elif len(hits) > 1:
            return ("Several folders match; ask which one (or connect with the full path):\n"
                    + "\n".join(str(h) for h in hits[:8]))
        elif create:
            p = Path.home() / "Documents" / "Jarvis Projects" / raw
        else:
            return (f"No folder called '{raw}' found on the Desktop, in Documents, Downloads, OneDrive, the user "
                    f"folder or the drives (3 levels down). Ask them where it is, or offer to make a new one.")
    p = p.resolve()
    why = _too_broad(p)
    if why:
        return f"NOT CONNECTED: that's {why}, too much to work in. Ask for the project's own folder."
    made = False
    if not p.is_dir():
        if not create:
            return f"NOT CONNECTED: {p} isn't there."
        p.mkdir(parents=True, exist_ok=True)
        made = True
    modes.set_code_dir(str(p))
    n = sum(1 for _ in p.iterdir())
    known = ""
    try:
        import code_memory
        had = code_memory.project_note(str(p), create=False) is not None
        code_memory.project_note(str(p))
        known = (" You have notes on this project from before (they come with every request now): read them first."
                 if had else " New project: fill in its notes with code_memory as you learn it.")
    except Exception as e:
        print(f"[Code] memory: {e}")
    return (f"{'Made and connected' if made else 'Connected to'} {p} ({n} item{'s' if n != 1 else ''} at the top)."
            f"{known} Say the folder's name in one short line; you can work in it now.")


def _p(path: str) -> Path:
    root = _root()
    p = (root / (path or ".")).resolve()
    if p != root and root not in p.parents:
        raise PermissionError(f"'{path}' is outside the project folder ({root}).")
    return p


def _rel(p: Path) -> str:
    try:
        return str(p.relative_to(_root())).replace("\\", "/") or "."
    except Exception:
        return str(p)


def _newline(p: Path) -> str:
    try:
        raw = p.read_bytes()
    except OSError:
        return os.linesep
    crlf = raw.count(b"\r\n")
    lf = raw.count(b"\n") - crlf
    return os.linesep if not crlf and not lf else ("\r\n" if crlf >= lf else "\n")


def _save(p: Path, text: str, newline: str):
    with open(p, "w", encoding="utf-8", newline=newline) as f:
        f.write(text.replace("\r\n", "\n"))


def _backup(p: Path):
    if p.exists() and p.is_file():
        stamp, n = datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), 1
        b = _root() / ".jarvis_backups" / stamp / _rel(p)
        while b.exists():
            n += 1
            b = _root() / ".jarvis_backups" / f"{stamp}_{n}" / _rel(p)
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, b)


def _count(p: Path, before: str, after: str, new: bool = False):
    try:
        import difflib
        add = rem = 0
        for l in difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0):
            if l.startswith("+") and not l.startswith("+++"):
                add += 1
            elif l.startswith("-") and not l.startswith("---"):
                rem += 1
        modes.file_changed(str(p), _rel(p), add, rem, new)
    except Exception as e:
        print(f"[Code] count: {e}")


def _err(e: Exception) -> str:
    return f"ERROR: {e}" if isinstance(e, PermissionError) else f"ERROR: {type(e).__name__}: {str(e)[:200]}"


def code_list(path: str = ".", pattern: str = "", **_) -> str:
    try:
        base = _p(path)
        out = []
        for dp, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in _SKIP and not d.startswith("."))
            for f in sorted(files):
                fp = Path(dp) / f
                r = _rel(fp)
                if pattern and not fnmatch.fnmatch(r, pattern) and not fnmatch.fnmatch(f, pattern):
                    continue
                out.append(f"{r}  ({fp.stat().st_size:,} bytes)")
                if len(out) >= 400:
                    return "\n".join(out) + "\n…(more; narrow it with path or pattern)"
        return "\n".join(out) or "(nothing there)"
    except Exception as e:
        return _err(e)


def code_read(path: str = "", start: int = 1, lines: int = 400, **_) -> str:
    try:
        p = _p(path)
        text = p.read_text(encoding="utf-8", errors="replace").splitlines()
        s = max(1, int(start or 1))
        n = max(1, min(int(lines or 400), 1500))
        body = "\n".join(f"{i:>5}  {l}" for i, l in enumerate(text[s - 1:s - 1 + n], start=s))
        more = f"\n…({len(text)} lines in all; read on from {s + n})" if s - 1 + n < len(text) else ""
        return f"{_rel(p)}:\n{body}{more}"
    except Exception as e:
        return _err(e)


def code_search(pattern: str = "", glob: str = "", **_) -> str:
    try:
        rx = re.compile(pattern, re.I)
    except re.error:
        rx = re.compile(re.escape(pattern), re.I)
    try:
        root, out = _root(), []
        for dp, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in _SKIP and not d.startswith(".")]
            for f in files:
                if glob and not fnmatch.fnmatch(f, glob):
                    continue
                fp = Path(dp) / f
                if fp.stat().st_size > 2_000_000:
                    continue
                try:
                    for i, l in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                        if rx.search(l):
                            out.append(f"{_rel(fp)}:{i}: {l.strip()[:160]}")
                            if len(out) >= 200:
                                return "\n".join(out) + "\n…(more)"
                except Exception:
                    continue
        return "\n".join(out) or "No matches."
    except Exception as e:
        return _err(e)


def code_write(path: str = "", content: str = "", **_) -> str:
    try:
        p = _p(path)
        existed = p.exists()
        before = p.read_text(encoding="utf-8", errors="replace") if existed else ""
        _backup(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        _save(p, content or "", _newline(p))
        _count(p, before, content or "", new=not existed)
        return f"{'Rewrote' if existed else 'Created'} {_rel(p)} ({len((content or '').splitlines())} lines)."
    except Exception as e:
        return _err(e)


def code_edit(path: str = "", old: str = "", new: str = "", **_) -> str:
    try:
        p = _p(path)
        text = p.read_text(encoding="utf-8")
        n = text.count(old or "\0\0")
        if n == 0:
            return "NOT CHANGED: that exact text isn't in the file. Read it again and copy it exactly."
        if n > 1:
            return f"NOT CHANGED: that text is in the file {n} times. Include more around it so it's unique."
        _backup(p)
        after = text.replace(old, new, 1)
        _save(p, after, _newline(p))
        _count(p, text, after)
        return f"Edited {_rel(p)}."
    except Exception as e:
        return _err(e)


def _run_all(cmd: str, cwd: str, limit: float):
    import time
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], cwd=cwd,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace", creationflags=flags)
    end, stop = time.time() + limit, modes.CANCEL[0]
    while True:
        try:
            out, err = p.communicate(timeout=0.5)
            return p.returncode, out or "", err or "", ""
        except subprocess.TimeoutExpired:
            why = "they pressed Stop" if stop is not None and stop.is_set() else \
                  f"it ran longer than {limit:.0f}s" if time.time() > end else ""
            if not why:
                continue
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=flags)
        try:
            out, err = p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out, err = "", ""
        return None, out or "", err or "", why


def code_run(command: str = "", timeout: int = 120, **_) -> str:
    try:
        root = _root()
    except Exception as e:
        return _err(e)
    cmd = (command or "").strip()
    if not cmd:
        return "Give a command."
    a = modes.ask(f"Run this command in {root.name}?\n\n{cmd}", ["Run it", "Don't run it"], cancel=modes.CANCEL[0])
    if not modes.said_yes(a, "run"):
        return "NOT RUN: they said no (or didn't answer). Don't try it another way; ask what they'd like."
    try:
        code, out, err, stopped = _run_all(cmd, str(root), max(5, min(int(timeout or 120), 900)))
        out = (out + (("\n[stderr]\n" + err) if err.strip() else "")).strip()
        if len(out) > 8000:
            out = out[:2500] + "\n…(cut)…\n" + out[-5000:]
        if stopped:
            return f"Stopped: {stopped}." + (f" What it said so far:\n{out}" if out else "")
        return f"Exit code {code}.\n{out or '(no output)'}"
    except Exception as e:
        return _err(e)


def code_delete(path: str = "", **_) -> str:
    try:
        p = _p(path)
        if not p.exists():
            return "It isn't there."
        if p == _root():
            return "NOT DONE: that's the whole project folder."
    except Exception as e:
        return _err(e)
    a = modes.ask(f"Delete {_rel(p)}? (A copy goes to .jarvis_backups, so it can be brought back.)",
                  ["Delete it", "Keep it"], cancel=modes.CANCEL[0])
    if not modes.said_yes(a, "delete"):
        return "NOT DELETED: they said no."
    dest = _root() / ".jarvis_backups" / "deleted" / datetime.datetime.now().strftime("%Y%m%d_%H%M%S") / _rel(p)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p), str(dest))
    return f"Deleted {_rel(p)} (kept a copy in .jarvis_backups/deleted)."


TOOLS = {"code_connect": code_connect, "code_list": code_list, "code_read": code_read, "code_search": code_search, "code_write": code_write,
         "code_edit": code_edit, "code_run": code_run, "code_delete": code_delete}
_S = lambda **p: {"type": "object", "properties": p}
DECLARATIONS = [
    {"name": "code_connect", "description": ("Connect Code mode to a project folder (or switch to another). Give a "
     "full path, or just its name (\"Jarvis\", \"my roblox game\") and it's found on the Desktop, Documents, "
     "Downloads, OneDrive, the user folder or the drives. create=true makes a new folder (by name: in "
     "Documents\\Jarvis Projects)."),
     "parameters": dict(_S(path={"type": "string", "description": "A full path or a folder name."},
                           create={"type": "boolean", "description": "Make it if it isn't there (a new project)."}),
                        required=["path"])},
    {"name": "code_list", "description": "List the project's files (paths are relative to the project folder).",
     "parameters": _S(path={"type": "string"}, pattern={"type": "string", "description": "e.g. *.py"})},
    {"name": "code_read", "description": "Read a file with line numbers (400 lines at a time).",
     "parameters": dict(_S(path={"type": "string"}, start={"type": "integer"}, lines={"type": "integer"}),
                        required=["path"])},
    {"name": "code_search", "description": "Search every file for a regex; returns path:line: text.",
     "parameters": dict(_S(pattern={"type": "string"}, glob={"type": "string", "description": "e.g. *.ts"}),
                        required=["pattern"])},
    {"name": "code_write", "description": "Create a file, or replace a whole file (prefer code_edit for changes).",
     "parameters": dict(_S(path={"type": "string"}, content={"type": "string"}), required=["path", "content"])},
    {"name": "code_edit", "description": "Replace one exact, unique piece of a file with new text.",
     "parameters": dict(_S(path={"type": "string"}, old={"type": "string", "description": "Exact text now there."},
                           new={"type": "string"}), required=["path", "old", "new"])},
    {"name": "code_run", "description": ("Run a PowerShell command in the project folder (tests, builds, git, "
     "installs). They're asked to allow it every time. Returns the output."),
     "parameters": dict(_S(command={"type": "string"}, timeout={"type": "integer", "description": "Seconds, max 900."}),
                        required=["command"])},
    {"name": "code_delete", "description": "Delete a file or folder (they're asked first; a copy is kept).",
     "parameters": dict(_S(path={"type": "string"}), required=["path"])},
]
