"""Code on request (rewritten from scratch Nov 22 for the public release plan: none of the original Mark XXXV code
is left in this file). Windows only, like the rest of Jarvis.

Actions: write (a new file from a description) · edit (change a file as asked) · explain · run (a script, output
back) · build (write, run, fix, up to 3 tries) · optimize (tidy a file) · screen_debug (look at the screen for the
error and say how to fix it) · auto (work out which from the words). New files go on the Desktop unless a path is
given. Running goes through no_delete, so a program can't delete anything for good.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

DESKTOP = Path.home() / "Desktop"
BUILD_TRIES = 3
_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # (his rule: never a console window on screen)

EXTENSIONS = {"python": ".py", "py": ".py", "javascript": ".js", "js": ".js", "typescript": ".ts", "ts": ".ts",
              "html": ".html", "css": ".css", "java": ".java", "cpp": ".cpp", "c": ".c", "bash": ".sh",
              "shell": ".sh", "powershell": ".ps1", "sql": ".sql", "json": ".json", "rust": ".rs", "go": ".go"}
RUNNERS = {".py": [sys.executable], ".js": ["node"], ".ts": ["ts-node"], ".sh": ["bash"],
           ".ps1": ["powershell", "-NoProfile", "-File"], ".rb": ["ruby"], ".php": ["php"]}
# words in a program's output that mean it went wrong
TROUBLE = ("error", "exception", "traceback", "syntaxerror", "nameerror", "typeerror", "stderr", "failed", "crash")

# (intent, words that point to it); checked in this order
_SCREEN = ("screen", "why am i getting", "what's wrong", "screenshot")
_TIDY = ("optimize", "refactor", "clean up", "improve", "make it better")
_CHANGE = ("edit", "update", "modify", "change", "add", "remove", "refactor", "fix", "rename", "replace")
_START = ("run", "execute", "launch", "start")
_BUILD_FILE = ("build", "make it work", "try", "attempt")
_BUILD = ("build", "make it work", "try and", "attempt")
_EXPLAIN = ("explain", "what does", "describe", "analyze")


def _ai(prompt: str) -> str:
    import claude_client as cc
    return cc.complete(prompt, model=cc.smart_model(), max_tokens=8000)


def bare_code(reply: str) -> str:
    """The AI's answer without ``` fences around it."""
    text = (reply or "").strip()
    text = re.sub(r"^```[\w+-]*[ \t]*\r?\n?", "", text)
    return re.sub(r"\r?\n?```\s*$", "", text).strip()


def save_path(output_path: str, language: str) -> Path:
    if output_path:
        p = Path(output_path).expanduser()
        return p if p.is_absolute() else DESKTOP / p
    return DESKTOP / ("jarvis_code" + EXTENSIONS.get((language or "python").lower(), ".py"))


def _load(file_path: str):
    """(text, problem): problem is "" when it read fine."""
    if not file_path:
        return "", "Which file, sir? I need its path."
    p = Path(file_path).expanduser()
    if not p.exists():
        return "", f"I can't find {file_path}."
    try:
        return p.read_text(encoding="utf-8"), ""
    except Exception as e:
        return "", f"I couldn't read {p.name}: {e}"


def _store(path: Path, text: str) -> str:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return f"Saved to {path}."
    except Exception as e:
        return f"I couldn't save it: {e}"


def first_lines(code: str, n: int = 10) -> str:
    rows = code.splitlines()
    return "\n".join(rows[:n]) + (f"\n... and {len(rows) - n} more lines" if len(rows) > n else "")


def went_wrong(output: str) -> bool:
    low = (output or "").lower()
    return any(w in low for w in TROUBLE)


def guess_action(description: str, file_path: str, code: str) -> str:
    words = (description or "").lower()
    has = lambda hints: any(h in words for h in hints)   # noqa: E731
    if has(_SCREEN):
        return "screen_debug"
    if has(_TIDY) and (code or file_path):
        return "optimize"
    if file_path:
        exists = Path(file_path).expanduser().exists()
        if exists and has(_CHANGE):
            return "edit"
        if exists and has(_START):
            return "run"
        if has(_BUILD_FILE):
            return "build"
        if exists:
            return "explain"
    if has(_EXPLAIN) and (code or file_path):
        return "explain"
    return "build" if has(_BUILD) else "write"


def _args(raw) -> list:
    """Command-line arguments, given as a list or as one string ("--size 3")."""
    if not raw:
        return []
    if isinstance(raw, str):
        return raw.split()
    return [str(a) for a in raw]


def run_file(path: Path, args: list, timeout: int) -> str:
    runner = RUNNERS.get(path.suffix.lower())
    if not runner:
        return f"I don't have a way to run {path.suffix} files."
    import no_delete                                     # (Nov 20: programs he runs can't delete anything for good)
    blocked = no_delete.check_files([path])
    if blocked:
        return no_delete.refused(blocked)
    try:
        done = subprocess.run(runner + [str(path)] + args, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, cwd=str(path.parent),
                              env=no_delete.guarded_env(), creationflags=_HIDDEN)
    except subprocess.TimeoutExpired:
        return f"It was still running after {timeout} second{'s' if timeout != 1 else ''}, so I stopped it."
    except FileNotFoundError:
        return f"{runner[0]} isn't installed, so I can't run it."
    except Exception as e:
        return f"It didn't run: {e}"
    out, err = done.stdout.strip(), done.stderr.strip()
    parts = ([f"Output:\n{out}"] if out else []) + ([f"Stderr:\n{err}"] if err else [])
    return "\n\n".join(parts) or "It ran and printed nothing."


# ── the actions ───────────────────────────────────────────────────────────────────────────────────────────────
def _new_code(description: str, language: str, output_path: str):
    lang = language or "python"
    code = bare_code(_ai(
        f"Write {lang} code that does this: {description}\n\n"
        "It must work as it is: handle errors and odd input, follow current good practice, and explain the "
        "trickier parts in short comments. Reply with the code only: no explanation and no ``` fences."))
    path = save_path(output_path, lang)
    _store(path, code)
    return code, path


def write(description, language, output_path, player=None) -> str:
    if not description:
        return "What should the code do, sir?"
    if player:
        player.write_log("[Code] Writing...")
    try:
        code, path = _new_code(description, language, output_path)
    except Exception as e:
        return f"I couldn't write it: {e}"
    print(f"[Code] wrote {path}")
    return f"Written and saved to {path}.\n\nStart of it:\n{first_lines(code)}"


def edit(file_path, change, player=None) -> str:
    if not file_path:
        return "Which file should I change, sir? I need its path."
    if not change:
        return "What should I change, sir?"
    text, problem = _load(file_path)
    if problem:
        return problem
    if player:
        player.write_log("[Code] Editing...")
    try:
        new = bare_code(_ai(f"Make this change to the code below: {change}\n\nReply with the whole updated file "
                            f"only: no explanation and no ``` fences.\n\n{text}"))
    except Exception as e:
        return f"I couldn't make the change: {e}"
    said = _store(Path(file_path).expanduser(), new)
    print(f"[Code] edited {file_path}")
    return f"Changed it. {said}\n\nStart of it:\n{first_lines(new)}"


def explain(file_path, code, player=None) -> str:
    if file_path and not code:
        code, problem = _load(file_path)
        if problem:
            return problem
    if not code:
        return "Which code, sir? Give me a file or paste it."
    if player:
        player.write_log("[Code] Reading the code...")
    try:
        return _ai("In 3 to 6 plain sentences, say what this code does, how it does it, and anything important "
                   f"to know about it:\n\n{code[:4000]}").strip()
    except Exception as e:
        return f"I couldn't explain it: {e}"


def run(file_path, args, timeout, player=None) -> str:
    if not file_path:
        return "Which file should I run, sir? I need its path."
    p = Path(file_path).expanduser()
    if not p.exists():
        return f"I can't find {file_path}."
    if player:
        player.write_log(f"[Code] Running {p.name}...")
    return run_file(p, args, timeout)


def build(description, language, output_path, args, timeout, speak=None, player=None) -> str:
    def tell(msg: str) -> str:
        if speak:
            speak(msg)
        return msg

    if not description:
        return "What should I build, sir?"
    if player:
        player.write_log("[Code] Building...")
    try:
        code, path = _new_code(description, language, output_path)
    except Exception as e:
        return tell(f"I couldn't write the first version: {e}")
    output = ""
    for n in range(1, BUILD_TRIES + 1):
        if player:
            player.write_log(f"[Code] Try {n}...")
        output = run_file(path, args, timeout)
        if not went_wrong(output):
            return tell(f"It works, sir, after {n} {'try' if n == 1 else 'tries'}. Saved to {path}.") + \
                f"\n\nOutput:\n{output}"
        print(f"[Code] try {n} went wrong; fixing")
        try:
            code = bare_code(_ai(
                f"This code is meant to: {description}\nIt went wrong with this output:\n{output[:2000]}\n\n"
                f"Fix it. Reply with the whole fixed code only: no explanation and no ``` fences.\n\n{code}"))
            _store(path, code)
        except Exception as e:
            return tell(f"I couldn't fix it on try {n}: {e}")
    return tell(f"I couldn't get it working in {BUILD_TRIES} tries, sir. The last problem was: {output[:200]}") + \
        f"\n\nThe last version is saved at {path}."


def optimize(file_path, code, language, output_path, player=None) -> str:
    if file_path and not code:
        code, problem = _load(file_path)
        if problem:
            return problem
    if not code:
        return "Which code should I tidy up, sir? Give me a file or paste it."
    if player:
        player.write_log("[Code] Tidying...")
    lang = language or "python"
    try:
        new = bare_code(_ai(
            f"Improve this {lang} code: make it faster where that's easy, easier to read (clear names, sensible "
            f"layout), up to date with current {lang} practice (error handling, type hints where they fit), and "
            "drop dead code and needless comments. It must do exactly what it did before. Reply with the code "
            f"only: no explanation and no ``` fences.\n\n{code[:6000]}"))
    except Exception as e:
        return f"I couldn't tidy it: {e}"
    where = Path(file_path).expanduser() if file_path else save_path(output_path, lang)
    said = _store(where, new)
    before, after = len(code.splitlines()), len(new.splitlines())
    return (f"Tidied up. {said}\nIt went from {before} to {after} lines.\n\n"
            f"Start of it:\n{first_lines(new)}")


def _screen_png() -> bytes:
    import io
    import pyautogui
    buf = io.BytesIO()
    pyautogui.screenshot().save(buf, format="PNG")
    return buf.getvalue()


def screen_debug(description, file_path, player=None) -> str:
    if player:
        player.write_log("[Code] Looking at the screen...")
    try:
        png = _screen_png()
    except Exception as e:
        return f"I couldn't see the screen: {e}"
    text = ""
    if file_path:
        text, problem = _load(file_path)
        if problem:
            print(f"[Code] {problem}")
            text = ""
    ask = description or "What error or problem is on the screen, and how is it fixed?"
    extra = f"\n\nThe file it's about:\n```\n{text[:4000]}\n```" if text else ""
    try:
        import claude_client as cc
        answer = cc.complete([cc.image_block(png, "image/png"), {"type": "text", "text": (
            f"This is a screenshot of someone's screen while they code. Their question: {ask}{extra}\n\n"
            "Find any error or problem on it (quote error messages exactly), say in plain words what causes it, "
            "and give a concrete fix. If code is visible, show it corrected in one ``` block.")}],
            model=cc.smart_model(), max_tokens=4000).strip()
    except Exception as e:
        return f"I couldn't work out what's on the screen: {e}"
    if file_path and text:
        fixed = re.search(r"```[\w+-]*\n(.*?)```", answer, re.DOTALL)
        if fixed:
            _store(Path(file_path).expanduser(), fixed.group(1).strip())
            answer += f"\n\nI saved the fixed code to {file_path}."
    return answer


def code_helper(parameters: dict, response=None, player=None, session_memory=None, speak=None) -> str:
    p = parameters or {}
    text = lambda k: str(p.get(k) or "").strip()        # noqa: E731
    action = (text("action") or "auto").lower()
    description, language = text("description"), text("language") or "python"
    output_path, file_path, code = text("output_path"), text("file_path"), text("code")
    args = _args(p.get("args"))
    try:
        timeout = int(p.get("timeout") or 30)
    except (TypeError, ValueError):
        timeout = 30
    if action == "auto":
        action = guess_action(description, file_path, code)
        print(f"[Code] going with: {action}")
    if action == "write":
        return write(description, language, output_path, player)
    if action == "edit":
        return edit(file_path, description or text("instruction"), player)
    if action == "explain":
        return explain(file_path, code, player)
    if action == "run":
        return run(file_path, args, timeout, player)
    if action == "build":
        return build(description, language, output_path, args, timeout, speak, player)
    if action == "optimize":
        return optimize(file_path, code, language, output_path, player)
    if action == "screen_debug":
        return screen_debug(description, file_path, player)
    return f"I don't know the code action '{action}'. I can write, edit, explain, run, build, optimize or " \
           "screen_debug."
