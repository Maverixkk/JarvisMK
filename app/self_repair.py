from __future__ import annotations

import importlib
import importlib.metadata as md
import json
import re
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
PENDING = BASE / "config" / "repair_pending.json"
CHECKED = BASE / "config" / "repair_checked.json"
LOG = BASE / "repair_log.txt"

PROBES = [
    ("hearing", "import faster_whisper, ctranslate2, tokenizers, av, huggingface_hub; huggingface_hub.snapshot_download"),
    ("microphone", "import sounddevice, numpy"),
    ("voice", "import edge_tts"),
    ("AI", "import anthropic"),
    ("screen", "import mss, PIL, pyautogui, pyperclip, pygetwindow"),
    ("web", "import requests, bs4"),
    ("music", "import spotipy, ytmusicapi"),
    ("PC controls", "import psutil, comtypes, pycaw, screen_brightness_control"),
    ("files", "import docx, pptx, openpyxl, pdfplumber, PyPDF2"),
]
NAMES = {"faster_whisper": "faster-whisper", "huggingface_hub": "huggingface-hub", "bs4": "beautifulsoup4",
         "PIL": "pillow", "docx": "python-docx", "pptx": "python-pptx", "edge_tts": "edge-tts",
         "screen_brightness_control": "screen-brightness-control", "pyautogui": "PyAutoGUI",
         "pygetwindow": "PyGetWindow", "cv2": "opencv-python"}
RUN = [None]
NO_WINDOW = 0x08000000


def _log(msg: str):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + msg + "\n")
    except Exception:
        pass
    print(f"[Repair] {msg}")


def _run(args: list, timeout: int):
    if RUN[0] is not None:
        return RUN[0](args, timeout)
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, cwd=str(BASE), creationflags=NO_WINDOW)


def allowed() -> bool:
    try:
        import edition
        return edition.public()
    except Exception:
        return False


def probe(code: str) -> str:
    try:
        r = _run([sys.executable, "-c", code], 180)
    except subprocess.TimeoutExpired:
        return ""
    return "" if r.returncode == 0 else (r.stderr or r.stdout or "failed").strip()


def culprit(err: str) -> str:
    names = re.findall(r"No module named '([\w.]+)'", err or "")
    if names:
        return names[-1].split(".")[0]
    if re.search(r"\b(ImportError|ModuleNotFoundError|AttributeError)\b", err or ""):
        paths = re.findall(r"site-packages[\\/]+([A-Za-z_][\w]*)", err)
        if paths:
            return paths[-1]
    return ""


def dist_for(top: str) -> str:
    try:
        found = md.packages_distributions().get(top)
        if found:
            return found[0]
    except Exception:
        pass
    return NAMES.get(top, top.replace("_", "-"))


def _version(dist: str) -> str:
    try:
        return md.version(dist)
    except Exception:
        return ""


def _has_dlls(dist: str) -> bool:
    try:
        return any(str(f).lower().endswith((".pyd", ".dll")) for f in (md.distribution(dist).files or []))
    except Exception:
        return False


def _add_pending(dist: str):
    try:
        d = json.loads(PENDING.read_text(encoding="utf-8")) if PENDING.exists() else []
    except Exception:
        d = []
    if dist not in d:
        d.append(dist)
    PENDING.parent.mkdir(exist_ok=True)
    PENDING.write_text(json.dumps(d), encoding="utf-8")


def reinstall(top: str, running: bool = False) -> str:
    dist = dist_for(top)
    if running and top in sys.modules and _has_dlls(dist):
        _add_pending(dist)
        _log(f"{dist} is loaded right now: fixed at the next start")
        return "later"
    ver = _version(dist)
    pkg = f"{dist}=={ver}" if ver else dist
    args = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
            "--timeout", "60", "--retries", "5"] + (["--force-reinstall", "--no-deps"] if ver else []) + [pkg]
    _log(f"putting back {pkg}")
    try:
        r = _run(args, 900)
    except subprocess.TimeoutExpired:
        _log(f"{pkg}: took too long")
        return "failed"
    if r.returncode != 0:
        _log(f"{pkg} failed: {(r.stderr or r.stdout or '').strip()[-300:]}")
        return "failed"
    importlib.invalidate_caches()
    return "fixed"


def fix_error(err: str, running: bool = True) -> str:
    if not allowed():
        return ""
    top = culprit(err)
    return reinstall(top, running) if top else ""


def check(running: bool = False) -> dict:
    out = {}
    for name, code in PROBES:
        err = probe(code)
        state = "ok"
        tried = set()
        for _ in range(3):
            if not err:
                break
            top = culprit(err)
            if not top or top in tried:
                state = "broken"
                break
            tried.add(top)
            got = reinstall(top, running)
            if got != "fixed":
                state = "later" if got == "later" else "broken"
                break
            state = "fixed"
            err = probe(code)
        else:
            if err:
                state = "broken"
        if err and state == "fixed":
            state = "broken"
        if state != "ok":
            _log(f"{name}: {state}" + (f" ({err.splitlines()[-1][:200]})" if err else ""))
        out[name] = state
    return out


def check_once_per_version(version: str) -> dict:
    if not allowed():
        return {}
    try:
        if json.loads(CHECKED.read_text(encoding="utf-8")).get("version") == version:
            return {}
    except Exception:
        pass
    res = check(running=True)
    try:
        CHECKED.parent.mkdir(exist_ok=True)
        CHECKED.write_text(json.dumps({"version": version, "at": time.strftime("%Y-%m-%d %H:%M"), "result": res}),
                           encoding="utf-8")
    except Exception:
        pass
    return res


def fix_pending() -> list:
    if not PENDING.exists() or not allowed():
        return []
    try:
        todo = json.loads(PENDING.read_text(encoding="utf-8"))
    except Exception:
        todo = []
    PENDING.unlink(missing_ok=True)
    done, failed = [], []
    for dist in todo:
        top = next((t for t, ds in md.packages_distributions().items() if dist in ds), dist.replace("-", "_"))
        (done if reinstall(top, running=False) == "fixed" else failed).append(dist)
    if failed:
        try:
            FAILED.write_text(json.dumps(failed), encoding="utf-8")
        except Exception:
            pass
    return done


def summary(res: dict) -> str:
    fixed = [k for k, v in res.items() if v == "fixed"]
    later = [k for k, v in res.items() if v == "later"]
    parts = []
    if fixed:
        parts.append("A part of me was broken (" + ", ".join(fixed) + "), so I fixed it.")
    if later:
        parts.append("Restart me to finish fixing my " + ", ".join(later) + ".")
    return " ".join(parts)


def problem(res: dict) -> str:
    broken = [k for k, v in res.items() if v == "broken"]
    if not broken:
        return ""
    return "My " + ", ".join(broken) + " couldn't be installed, so " + ("it doesn't" if len(broken) == 1 else
                                                                         "they don't") + " work. Run Setup again to fix it."


FAILED = BASE / "config" / "repair_failed.json"


def take_failed() -> list:
    try:
        d = json.loads(FAILED.read_text(encoding="utf-8"))
        FAILED.unlink(missing_ok=True)
        return d if isinstance(d, list) else []
    except Exception:
        return []


if __name__ == "__main__":
    if "--pending" in sys.argv:
        print("fixed:", fix_pending())
    elif "--check" in sys.argv:
        r = check(running=False) if allowed() else {}
        print(json.dumps(r))
