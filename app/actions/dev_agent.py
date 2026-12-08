"""Whole coding projects on request (rewritten from scratch Nov 22 for the public release plan: none of the original
Mark XXXV code is left in this file). Windows only, like the rest of Jarvis.

Plan the files -> write them in order (each one sees the files it uses) -> install what the project needs -> open
it in VS Code -> run it -> fix what broke, up to 5 runs. Projects go in Desktop\\JarvisProjects\\<name>.

Packages (Nov 22, part of the rewrite): a Python project that needs packages gets its own space for them
(<project>\\.venv) that can still use everything Jarvis already has, so nothing is ever installed into Jarvis's own
Python and a project can't break him. Running goes through no_delete, so a program can't delete anything for good.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import site
import subprocess
import sys
import time
from pathlib import Path

PROJECTS = Path.home() / "Desktop" / "JarvisProjects"
RUNS = 5
_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # (his rule: never a console window on screen)
_PY_WORDS = {"python", "python3", "py"}


class OutOfQuota(Exception):
    """The AI said "too many requests" / "out of quota"."""


def _ai(prompt: str) -> str:
    import claude_client as cc
    try:
        return cc.complete(prompt, model=cc.smart_model(), max_tokens=8000)
    except Exception as e:
        low = str(e).lower()
        if "429" in low or "quota" in low or "resource_exhausted" in low:
            raise OutOfQuota(str(e)) from e
        raise


def bare(reply: str) -> str:
    text = (reply or "").strip()
    text = re.sub(r"^```[\w+-]*[ \t]*\r?\n?", "", text)
    return re.sub(r"\r?\n?```\s*$", "", text).strip()


# ── reading what went wrong ───────────────────────────────────────────────────────────────────────────────────
_MISSING = ("no module named", "modulenotfounderror", "importerror")
_PROBLEMS = ("traceback", "exception", "error:", "nameerror", "typeerror", "attributeerror", "valueerror",
             "keyerror", "indexerror", "zerodivisionerror", "filenotfounderror", "permissionerror")


def kind_of_problem(output: str) -> str:
    """missing_package / syntax / import / crash / none."""
    low = (output or "").lower()
    if any(w in low for w in _MISSING):
        return "missing_package"
    if "syntaxerror" in low or "invalid syntax" in low:
        return "syntax"
    if "cannot import" in low:
        return "import"
    return "crash" if any(w in low for w in _PROBLEMS) else "none"


def went_wrong(output: str) -> bool:
    """A run that timed out is a program still going (a server, a window): that counts as working."""
    if not (output or "").strip() or "still running after" in output.lower():
        return False
    return kind_of_problem(output) != "none"


def where_it_broke(output: str, files: list):
    """(project file, line) from the last traceback line that points into the project, else (None, None)."""
    spots = re.findall(r'File ["\']([^"\']+\.py)["\'],\s+line\s+(\d+)', output or "", re.IGNORECASE)
    for raw, line in reversed(spots):
        for f in files:
            if raw == f or raw.endswith(f) or Path(raw).name == Path(f).name:
                return f, int(line)
    return None, None


def missing_package(output: str) -> str:
    m = re.search(r"No module named ['\"]([\w\-.]+)['\"]", output or "", re.IGNORECASE)
    return m.group(1).split(".")[0].replace("_", "-") if m else ""


# ── the project's own space for packages ──────────────────────────────────────────────────────────────────────
def _jarvis_python() -> str:
    """python.exe next to Jarvis's interpreter (pythonw.exe can't report back)."""
    exe = Path(sys.executable)
    plain = exe.with_name("python.exe")
    return str(plain) if exe.name.lower() == "pythonw.exe" and plain.exists() else sys.executable


def project_python(folder: Path) -> Path:
    return folder / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _jarvis_packages() -> list:
    try:
        spots = site.getsitepackages()
    except Exception:
        spots = []
    return [s for s in spots if s.rstrip("\\/").endswith("site-packages") and Path(s).is_dir()]


def has_already(package: str) -> bool:
    """Jarvis already has this package (then the project can use his, and nothing needs installing)."""
    from importlib import metadata
    name = re.split(r"[\s<>=!~;\[]", package.strip(), maxsplit=1)[0]
    try:
        metadata.distribution(name)
        return True
    except Exception:
        return False


def make_space(folder: Path, log=print) -> str:
    """Make <project>\\.venv once (if it isn't there) and return its Python. It can still import what Jarvis
    has (a .pth line pointing at his packages); pip installs only ever land inside it."""
    py = project_python(folder)
    if py.exists():
        return str(py)
    log("Making the project its own space for packages...")
    done = subprocess.run([_jarvis_python(), "-m", "venv", str(folder / ".venv")], capture_output=True, text=True,
                          timeout=180, creationflags=_HIDDEN)
    if done.returncode != 0 or not py.exists():
        raise RuntimeError((done.stderr or done.stdout or "venv failed").strip()[:300])
    own = next((d for d in (folder / ".venv").rglob("site-packages") if d.is_dir()), None)
    if own is not None and _jarvis_packages():
        (own / "jarvis_packages.pth").write_text("\n".join(_jarvis_packages()) + "\n", encoding="utf-8")
    return str(py)


def install(packages: list, folder: Path, log=print) -> str:
    wanted = [str(p).strip() for p in packages or [] if str(p).strip()]
    if not wanted:
        return "It doesn't need any packages."
    if not project_python(folder).exists():
        wanted = [w for w in wanted if not has_already(w)]
        if not wanted:
            return "Everything it needs is already installed."
    try:
        py = make_space(folder, log)
    except Exception as e:
        return f"I couldn't make the project's package space, so nothing was installed: {e}"
    log(f"Installing {', '.join(wanted)} for the project...")
    try:
        done = subprocess.run([py, "-m", "pip", "install", "--disable-pip-version-check"] + wanted,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
                              cwd=str(folder), creationflags=_HIDDEN)
    except subprocess.TimeoutExpired:
        return "Installing took too long; I carried on anyway."
    except Exception as e:
        return f"Installing didn't work ({e}); I carried on anyway."
    if done.returncode == 0:
        return f"Installed for the project: {', '.join(wanted)}."
    return f"Some packages didn't install ({done.stderr.strip()[:200]}); I carried on anyway."


# ── steps ─────────────────────────────────────────────────────────────────────────────────────────────────────
def plan(description: str, language: str) -> dict:
    example = {"project_name": "snake_case_name", "entry_point": "main.py",
               "files": [{"path": "utils/helpers.py", "description": "what it does and offers", "imports": []},
                         {"path": "main.py", "description": "what it does", "imports": ["utils.helpers"]}],
               "run_command": "python main.py", "dependencies": ["requests"]}
    reply = _ai(
        f"Plan the files for this {language} project: {description}\n\n"
        f"Reply with JSON only, shaped like this:\n{json.dumps(example, indent=1)}\n\n"
        "Keep it to the files it really needs, with relative paths. Put files that import nothing from the "
        "project first and the entry point last; list in \"imports\" every project module a file uses (dotted, "
        "like utils.helpers). The entry point must be in the list. \"dependencies\" are only packages from "
        "outside the standard library.")
    try:
        got = json.loads(bare(reply))
    except json.JSONDecodeError as e:
        raise ValueError(f"the plan wasn't valid JSON ({e}): {reply[:300]}") from e
    if not isinstance(got, dict):
        raise ValueError("the plan wasn't a JSON object")
    return got


_RULES = {
    "python": ("Type hints on functions, docstrings on public functions and classes, an if __name__ == "
               "\"__main__\": block in the entry point, and imports that match the file layout exactly (from "
               "utils.helpers import x). No implicit relative imports unless the folder is a package with "
               "__init__.py."),
    "js": "ES modules (import/export), JSDoc on exported functions, and try/catch around awaited calls.",
}


def write_file(item: dict, description: str, files: list, language: str, folder: Path, written: dict) -> str:
    path, uses = item["path"], item.get("imports") or []
    layout = "\n".join(f"  {f['path']}: {f.get('description', '')}" for f in files)
    seen = "".join(f"\n\n{dep.replace('.', '/')}.py (already written; use it as it is):\n"
                   f"{written[dep.replace('.', '/') + '.py'][:2000]}"
                   for dep in uses if dep.replace(".", "/") + ".py" in written)
    rules = _RULES["js" if language.lower() in ("javascript", "typescript", "js", "ts") else "python"] \
        if language.lower() in ("python", "javascript", "typescript", "js", "ts") else ""
    code = bare(_ai(
        f"A {language} project: {description}\nIts files, in order:\n{layout}{seen}\n\n"
        f"Write the whole of {path} ({item.get('description', '')}). "
        + (f"It uses: {', '.join(uses)}. " if uses else "It uses no other project file. ")
        + f"{rules} It must run from the project folder with no placeholders or TODOs, only import the standard "
          "library, the project's packages or the files above, and handle errors around files and the network. "
          "Reply with the code only: no explanation and no ``` fences."))
    target = folder / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(code, encoding="utf-8")
    print(f"[DevAgent] wrote {path} ({len(code)} characters)")
    return code


def open_in_vscode(folder: Path) -> bool:
    home = Path.home()
    for cmd in (shutil.which("code"), home / r"AppData\Local\Programs\Microsoft VS Code\bin\code.cmd",
                Path(r"C:\Program Files\Microsoft VS Code\bin\code.cmd")):
        if cmd and Path(cmd).exists():
            try:
                subprocess.Popen([str(cmd), str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=_HIDDEN)
                time.sleep(1.5)
                return True
            except Exception:
                continue
    print("[DevAgent] VS Code isn't installed (or couldn't start)")
    return False


def run_project(command: str, folder: Path, timeout: int) -> str:
    parts = command.split()
    if not parts:
        return "There's no command to run it with."
    if parts[0].lower() in _PY_WORDS:
        mine = project_python(folder)
        parts[0] = str(mine) if mine.exists() else _jarvis_python()
    import no_delete                                     # (Nov 20: programs he runs can't delete anything for good)
    blocked = no_delete.check_project(folder, command)
    if blocked:
        return no_delete.refused(blocked)
    print(f"[DevAgent] running: {command}")
    try:
        done = subprocess.run(parts, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, cwd=str(folder), env=no_delete.guarded_env(), creationflags=_HIDDEN)
    except subprocess.TimeoutExpired:
        return f"It was still running after {timeout} second{'s' if timeout != 1 else ''} (a server or a window keeps going), so it's working."
    except FileNotFoundError as e:
        return f"That command isn't installed: {e}"
    except Exception as e:
        return f"It didn't run: {e}"
    out, err = done.stdout.strip(), done.stderr.strip()
    parts_ = ([f"STDOUT:\n{out}"] if out else []) + ([f"STDERR:\n{err}"] if err else [])
    return "\n\n".join(parts_) or "It ran and printed nothing."


def fix(output: str, description: str, files: list, codes: dict, language: str, folder: Path, entry: str) -> dict:
    broke, line = where_it_broke(output, list(codes))
    kind = kind_of_problem(output)
    targets = [broke or entry]
    if broke and kind == "import":                       # the files that import the broken one may be wrong too
        dotted = broke.replace("/", ".")[:-3] if broke.endswith(".py") else broke.replace("/", ".")
        targets += [f["path"] for f in files if dotted in (f.get("imports") or []) and f["path"] not in targets]
    fixed = {}
    for path in targets:
        others = "".join(f"\n{p}:\n{c[:1500]}{'...' if len(c) > 1500 else ''}\n" for p, c in codes.items()
                         if p != path and c)[:3500]
        near = f" The problem looks to be around line {line}." if line and path == broke else ""
        try:
            new = bare(_ai(
                f"A {language} project: {description}\nIts files:\n"
                + "\n".join(f"  {f['path']}: {f.get('description', '')}" for f in files)
                + f"\n\nThe other files, for reference only:{others}\n\n"
                  f"Running it went wrong ({kind}):\n{output[:2500]}\n\n"
                  f"Fix {path}.{near} Fix everything the output shows, keep everything that already works, and "
                  "keep imports matching the file layout. Reply with the whole fixed file only: no explanation and "
                  f"no ``` fences.\n\nThe file now:\n{codes.get(path, '')}"))
        except OutOfQuota:
            raise
        except Exception as e:
            print(f"[DevAgent] couldn't fix {path}: {e}")
            continue
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(new, encoding="utf-8")
        fixed[path] = new
        print(f"[DevAgent] fixed {path}")
    return fixed


def build_project(description: str, language: str, project_name: str, timeout: int, speak=None,
                  player=None) -> str:
    def log(msg: str):
        print(f"[DevAgent] {msg}")
        if player:
            player.write_log(f"[DevAgent] {msg}")

    def tell(msg: str) -> str:
        if speak:
            speak(msg)
        return msg

    log("Planning the files...")
    try:
        layout = plan(description, language)
    except OutOfQuota:
        return tell("The AI is out of requests for now, sir. Try again in a moment.")
    except Exception as e:
        return tell(f"I couldn't plan it: {e}")

    name = re.sub(r"[^\w\-]", "_", project_name or str(layout.get("project_name") or "jarvis_project"))
    folder = PROJECTS / name
    folder.mkdir(parents=True, exist_ok=True)
    files = [f for f in layout.get("files") or [] if isinstance(f, dict) and f.get("path")]
    entry = str(layout.get("entry_point") or "main.py")
    command = str(layout.get("run_command") or f"python {entry}")
    log(f"{name}: {len(files)} file(s), starts from {entry}")

    codes: dict = {}
    for item in sorted(files, key=lambda f: len(f.get("imports") or [])):
        log(f"Writing {item['path']}...")
        for second_go in (False, True):
            try:
                codes[item["path"]] = write_file(item, description, files, language, folder, codes)
                time.sleep(0.4)
                break
            except OutOfQuota:
                if second_go:
                    log(f"Still out of requests; skipped {item['path']}.")
                else:
                    log("Out of requests; waiting 20 seconds...")
                    time.sleep(20)
            except Exception as e:
                log(f"Couldn't write {item['path']}: {e}")
                break
    if not codes:
        return tell("I couldn't write any of the files, sir.")

    if layout.get("dependencies"):
        log(install(layout["dependencies"], folder, log))
    open_in_vscode(folder)

    output, installs = "", 0
    for n in range(1, RUNS + 1):
        log(f"Running it (try {n} of {RUNS})...")
        output = run_project(command, folder, timeout)
        log(f"It said: {output[:150]}")
        if not went_wrong(output):
            return tell(f"{name} works, sir, after {n} {'try' if n == 1 else 'tries'}. It's in {folder}.") + \
                f"\n\nOutput:\n{output}"
        if n == RUNS:
            break
        kind = kind_of_problem(output)
        if kind == "missing_package" and installs < 3 and missing_package(output):
            installs += 1
            said = install([missing_package(output)], folder, log)
            log(said)
            if said.startswith("Installed"):
                time.sleep(1)
                continue
        log(f"Fixing it ({kind})...")
        try:
            codes.update(fix(output, description, files, codes, language, folder, entry))
            time.sleep(1)
        except OutOfQuota:
            return tell("The AI ran out of requests while fixing it, sir. The project is saved; you can check it "
                        "in VS Code.")
        except Exception as e:
            log(f"The fix didn't work: {e}")
    return tell(f"I couldn't get {name} fully working in {RUNS} tries, sir. It's saved in {folder} for you to "
                "check in VS Code.") + f"\n\nThe last problem:\n{output[:600]}"


def dev_agent(parameters: dict, response=None, player=None, session_memory=None, speak=None) -> str:
    p = parameters or {}
    description = str(p.get("description") or "").strip()
    if not description:
        return "What should the project do, sir?"
    try:
        timeout = int(p.get("timeout") or 30)
    except (TypeError, ValueError):
        timeout = 30
    return build_project(description, str(p.get("language") or "python").strip(),
                         str(p.get("project_name") or "").strip(), timeout, speak, player)
