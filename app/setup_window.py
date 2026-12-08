"""Jarvis setup, as a window (Nov 14: "make the download process consumer friendly… don't show the python stuff…
very easy to understand, not by explaining it a ton but by simplistic design").

Nov 21 redesign ("it opens first to a screen thats like a teaser to jarvis and it has a few options… delete jarvis,
and install… update the ui too since it looks bad compared to what the main menu is"):
- Opens on a welcome screen: what Jarvis is, then Install (or, once installed, Open Jarvis / Install again) and
  Delete Jarvis.
- Same look as Jarvis's own window: graphite, the calm Jarvis blue, rounded buttons and boxes, a dark title bar,
  sharp text on scaled screens. One window size for every screen (the terms used to leave it oversized).
- The key step takes any AI key Jarvis can use (Claude, ChatGPT, Gemini, OpenRouter, Groq, Grok, DeepSeek, Mistral)
  and saves it the way Jarvis's own key screen does, so he doesn't ask for it again on his first start.
- Delete Jarvis closes him, removes his shortcuts, starting with Windows and the jobs he scheduled, and removes his
  folder. Settings and his memory go to the Recycle Bin; the downloaded parts (the big ones) are deleted for good.

"Setup Jarvis" gets Python if it's missing, then opens this window (plain Python, no extra parts needed). Every
command's output goes to app\\install_log.txt, nothing technical on screen.
"""
import ctypes
import json
import math
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path

APP = Path(__file__).resolve().parent                      # ...\Jarvis\app
ROOT = APP.parent                                          # ...\Jarvis
LOG = APP / "install_log.txt"
VENV_PY = APP / ".venv" / "Scripts" / "python.exe"
VENV_PYW = APP / ".venv" / "Scripts" / "pythonw.exe"
CFG = APP / "config" / "api_keys.json"
MEMORY = Path.home() / "Documents" / "Jarvis Memory"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
PREVIEW = "--preview" in sys.argv                         # click through every screen: nothing installs, saves or deletes
# Nov 21 ("i do want to make it one installer"): Jarvis Setup.exe puts him in AppData\Local\Programs\Jarvis with his
# own Python in runtime\ and lists him in Windows' Installed apps, whose Uninstall opens this window with --delete.
RUNTIME = ROOT / "runtime"
BUNDLED = (RUNTIME / "python.exe").exists()
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis"
START_ON_DELETE = "--delete" in sys.argv

# the main window's palette (ui_mk.py: W_BG, W_SURF, W_SURF2, W_LINE, W_TEXT, W_DIM, W_FAINT, W_ACC, W_RED)
BG, SURF, SURF2, LINE = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
TEXT, DIM, FAINT, ACC, RED = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6", "#e0675c"
ACC_HOVER, RED_HOVER, SURF_HOVER = "#7ba6e0", "#e8786e", "#31312e"
FONT, FONT_SEMI = "Segoe UI", "Segoe UI Semibold"
W, H = 620, 600

# Nov 21: the PLEAAASE one always shows first, "Did I mention…" one or two tips after it (never straight after),
# then the rest at random, with the two voice-training tips twice as likely as the others (never the same tip twice
# in a row, and never those two back to back).
VOICE_TIPS = (1, 2)                                        # (their places in TIPS)
TIPS = [
    "The more you use Jarvis, the better he gets. He picks up how you talk and what you like.",
    "PLEAAASE do the voice training. It's the Train voice button at the top of his window, and he'll hear you "
    "way better after it.",
    "Did I mention you should do Train voice? It's at the top right of his window.",
    "Say \u201cstop\u201d any time to cut him off.",
    "Not sure what to ask? Try \u201cwhat can you do?\u201d",
    "Too chatty, or too quiet? Drag the Talking slider in his window.",
    "You choose what he's allowed to do on your PC: Settings, then Capabilities.",
    "You can type to him too. The box at the bottom of his window works the same as talking.",
    "Ask him to remember things: \u201cremember I have practice on Tuesdays.\u201d",
    "Click Memory at the top of his window to see what he knows about you.",
    "Something not working? Say \u201creport a bug\u201d and it goes straight to the developer.",
    "Updates arrive on their own. When one's ready, \u201cUpdate available\u201d shows at the top of his window.",
]

STEPS = [("ready", "Getting ready"), ("parts", "Downloading Jarvis"), ("voice", "Adding extras"),
         ("memory", "Making his memory")]
DEL_STEPS = [("close", "Closing Jarvis"), ("links", "Removing shortcuts and scheduled jobs"),
             ("files", "Removing his files")]


def log(msg: str):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%H:%M:%S] ") + msg + "\n")
    except OSError:
        pass


def run(args, on_line=None, timeout=3600) -> int:
    """Run a command with no window; everything it prints goes to the log (and to on_line, for progress)."""
    log("$ " + " ".join(str(a) for a in args))
    p = subprocess.Popen([str(a) for a in args], cwd=str(APP), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                         creationflags=NO_WINDOW, env=_clean_env())
    end = time.time() + timeout
    for line in p.stdout:
        line = line.rstrip()
        if line:
            log(line)
            if "OPENSSL_Applink" in line:                # (a clash with another program's secure-connection files)
                SSL_CLASH[0] = True
            if on_line:
                on_line(line)
        if time.time() > end:
            p.kill()
            break
    return p.wait()


SSL_CLASH = [False]


def _clean_env() -> dict:
    """This PC's settings for some other Python (PYTHONPATH, PIP_...) would mix into Jarvis's own: left out."""
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("PIP_", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE",
                                        "VIRTUAL_ENV", "CONDA_", "SSLKEYLOGFILE"))}
    # (Nov 24: SSLKEYLOGFILE, set by network tools like Wireshark, made pip crash with "no OPENSSL_Applink")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def bundled_pip() -> Path | None:
    """The pip that comes with Jarvis's own Python (runtime\\Lib\\ensurepip\\_bundled), for setting pip up offline."""
    base = Path(sys.executable).resolve().parent
    found = sorted((base / "Lib" / "ensurepip" / "_bundled").glob("pip-*.whl"))
    return found[-1] if found else None


def ensure_pip() -> bool:
    """Nov 23: a friend's setup made Jarvis's .venv, but putting pip in it failed, and every try after that skipped
    the step (the .venv was there) and failed on "No module named pip". Now pip is checked every time and put back
    the normal way, then straight from the bundled copy; each step's output goes in the log."""
    if run([VENV_PY, "-m", "pip", "--version"]) == 0:
        return True
    log("pip missing in .venv - setting it up")
    run([VENV_PY, "-m", "ensurepip", "--upgrade", "--default-pip"])
    if run([VENV_PY, "-m", "pip", "--version"]) == 0:
        return True
    whl = bundled_pip()
    if whl:
        run([VENV_PY, whl / "pip", "install", "--no-index", "--no-cache-dir", "--disable-pip-version-check", whl])
        if run([VENV_PY, "-m", "pip", "--version"]) == 0:
            return True
    return False


def online() -> bool:
    for host in ("pypi.org", "github.com"):
        try:
            socket.create_connection((host, 443), timeout=6).close()
            return True
        except OSError:
            continue
    return False


def why_failed(text: str) -> str:
    """What pip printed, as one plain line for the person setting up."""
    t = text.lower()
    if "no space left" in t or "errno 28" in t or "not enough space" in t:
        return "Your PC ran out of space. Free up about 3 GB on the C: drive, then try again."
    if "certificate" in t or "ssl" in t:
        return ("Something on this PC or network blocked the download (often antivirus web protection, "
                "or a school or work network). Turn that off for a moment, or use another network, then try again.")
    if "winerror 5" in t or "access is denied" in t or "winerror 225" in t or "permission" in t:
        return "Something on this PC blocked Jarvis's files (often antivirus). Allow Jarvis in it, then try again."
    if "timed out" in t or "timeout" in t or "connection broken" in t or "connection reset" in t \
            or "incompleteread" in t or "remote end closed" in t:
        return "The internet was too slow or kept dropping. Try again; it carries on where it stopped."
    return "Some of Jarvis's parts didn't download. Try again; it carries on where it stopped."


def installed() -> bool:
    return VENV_PY.exists() and not PREVIEW


def version() -> str:
    try:
        return (APP / "VERSION.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def blend(a: str, b: str, t: float) -> str:
    """Colour between a (t=0) and b (t=1)."""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


# ── the key (the same rules as Jarvis's own key screen, ui_mk.KeyOverlay) ───────────────────────────────────────
def _providers():
    sys.path.insert(0, str(APP))
    try:
        import ai_providers
        return ai_providers
    except Exception as e:
        log(f"AI key list missing ({e})")
        return None


def save_key(key: str, provider: str) -> None:
    """The key goes under its own provider's name (claude_api_key for Claude), plus the one setting Jarvis checks
    on start (before Nov 21 setup left it out, so he asked for the key a second time)."""
    if PREVIEW:
        return
    ap = _providers()
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    if provider == "claude" or ap is None:
        d["claude_api_key"] = key
    else:
        d[ap.PROVIDERS[provider]["key"]] = key
        d["ai_provider"] = provider
    d["os_system"] = "windows"
    CFG.parent.mkdir(exist_ok=True)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")


def has_key() -> bool:
    if PREVIEW:
        return False
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return False
    ap = _providers()
    try:
        have = ap.has_any_key(d) if ap else bool(d.get("claude_api_key"))
    except Exception:
        have = bool(d.get("claude_api_key"))
    if have and not d.get("os_system"):                    # (set up before Nov 21: fill in what was missing)
        d["os_system"] = "windows"
        try:
            CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
        except OSError:
            pass
    return have


# ── delete Jarvis ──────────────────────────────────────────────────────────────────────────────────────────────
def _ps(script: str) -> str:
    try:
        return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                              capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW).stdout
    except Exception as e:
        log(f"powershell failed: {e}")
        return ""


def _psq(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def stop_jarvis(app: Path = None) -> None:
    """Every program running from this Jarvis folder (Jarvis and anything he started from it), except this window."""
    keep = {os.getpid(), os.getppid()}
    _ps("$keep = @(" + ",".join(str(p) for p in keep) + "); $app = " + _psq(str(app or APP)) + "; "
        "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -notin $keep -and "
        "(($_.CommandLine -and $_.CommandLine.ToLower().Contains($app.ToLower())) -or "
        "($_.ExecutablePath -and $_.ExecutablePath.ToLower().StartsWith($app.ToLower()))) } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")


def remove_shortcuts(app: Path = None) -> None:
    """Jarvis.lnk on the Desktop, in the Start menu and in Startup, only when it points into this Jarvis folder."""
    progs = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    _ps("$app = " + _psq(str(app or APP)) + "; $ws = New-Object -ComObject WScript.Shell; "
        "foreach ($d in @([Environment]::GetFolderPath('Desktop'), " + _psq(progs) + ", " + _psq(progs / "Startup")
        + ")) { $p = Join-Path $d 'Jarvis.lnk'; if (Test-Path -LiteralPath $p) { $s = $ws.CreateShortcut($p); "
        "if (($s.TargetPath + ' ' + $s.Arguments + ' ' + $s.WorkingDirectory).ToLower().Contains($app.ToLower())) "
        "{ Remove-Item -LiteralPath $p -Force } } }")


_TASK = re.compile(r"^\\?(JarvisMKReminder_\S+|JARVIS_GameUpdater)$")


def remove_tasks() -> None:
    """Reminders and the game updater Jarvis put in Windows's Task Scheduler."""
    try:
        out = subprocess.run(["schtasks", "/Query", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                             timeout=60, creationflags=NO_WINDOW).stdout
    except Exception as e:
        log(f"couldn't list scheduled jobs: {e}")
        return
    names = {m.group(1) for line in out.splitlines() if (m := _TASK.match(line.split('","')[0].strip('"')))}
    for n in sorted(names):
        subprocess.run(["schtasks", "/Delete", "/TN", n, "/F"], capture_output=True, creationflags=NO_WINDOW)
        log(f"removed scheduled job {n}")


def speech_models() -> list:
    """The speech-recognition models Jarvis downloaded (faster-whisper keeps them in the Hugging Face cache)."""
    roots = [os.environ.get("HF_HUB_CACHE"), os.environ.get("HF_HOME") and os.path.join(os.environ["HF_HOME"], "hub"),
             os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")]
    found = []
    for r in filter(None, roots):
        try:
            found += [Path(r) / d for d in os.listdir(r) if "whisper" in d.lower() and d.startswith("models--")]
        except OSError:
            continue
    return found


def _wipe(p: Path) -> None:
    def again(fn, path, _):
        try:
            os.chmod(path, 0o700)
            fn(path)
        except OSError:
            pass
    shutil.rmtree(p, onerror=again)


def recycle(paths: list) -> list:
    """To the Recycle Bin (Windows's own file move, so they can be put back). Returns what's still there."""
    paths = [str(p) for p in paths if Path(p).exists()]
    if not paths:
        return []
    if os.name == "nt":
        from ctypes import wintypes

        class OP(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", ctypes.c_uint), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
        # FO_DELETE, FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
        op = OP(None, 3, "\0".join(paths) + "\0\0", None, 0x40 | 0x10 | 0x04 | 0x400, False, None, None)
        r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if r:
            log(f"Recycle Bin move returned {r}")
    else:                                                  # (tests on other systems: a stand-in bin)
        b = Path(tempfile.gettempdir()) / "jarvis_test_bin"
        b.mkdir(exist_ok=True)
        for p in paths:
            shutil.move(p, str(b / (Path(p).name + f".{time.time_ns()}")))
    return [p for p in paths if Path(p).exists()]


# ── reinstalling over a Jarvis that's already on this PC (Nov 21: "have an option when installing if it detects one
#    alr there make it ask them if they want to reinstall jarvis and then ask if they want to keep the same memorys or
#    start fresh") ─────────────────────────────────────────────────────────────────────────────────────────────
DEFAULT_CFG = {"claude_api_key": "", "start_with_windows": True, "tts_engine": "edge", "voice": "en-GB-RyanNeural"}


def _installs_in(text: str) -> list:
    """Jarvis folders (the one holding app\\main.py and a set-up app\\.venv) named anywhere in text: a shortcut's
    target, an install location, a running program's command line. Not this one."""
    here = os.path.normcase(str(ROOT.resolve()))
    found = []
    for tok in re.split(r'["\r\n]+|\s+(?=[A-Za-z]:\\)', text or ""):      # (unquoted command lines too)
        tok = tok.strip()
        if len(tok) < 4:
            continue
        p = Path(tok)
        for q in [p] + list(p.parents)[:7]:
            try:
                if (q / "app" / "main.py").is_file() and (q / "app" / ".venv").is_dir():
                    key = os.path.normcase(str(q.resolve()))
                    if key != here and key not in [os.path.normcase(str(f)) for f in found]:
                        found.append(q.resolve())
                    break
            except OSError:
                break
    return found


def other_installs() -> list:
    """Another copy of Jarvis on this PC: from his Jarvis shortcuts, Installed apps, or a copy running now."""
    if os.name != "nt" or PREVIEW:
        return []
    progs = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    out = _ps("$ws = New-Object -ComObject WScript.Shell; foreach ($d in @([Environment]::GetFolderPath('Desktop'), "
              + _psq(progs) + ", " + _psq(progs / "Startup") + ")) { $p = Join-Path $d 'Jarvis.lnk'; "
              "if (Test-Path -LiteralPath $p) { $s = $ws.CreateShortcut($p); $s.TargetPath; $s.Arguments; "
              "$s.WorkingDirectory } }; try { (Get-ItemProperty -LiteralPath " + _psq("HKCU:\\" + UNINSTALL_KEY)
              + " -ErrorAction Stop).InstallLocation } catch {}; "
              "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | ForEach-Object { $_.CommandLine }")
    found = _installs_in(out)
    if found:
        log("another Jarvis on this PC: " + ", ".join(map(str, found)))
    return found


def carry_over(src_app: Path) -> int:
    """Keep his memories: everything he knows and every setting from the old copy, AI key and trained voice too
    (it's a move on the same PC, nothing leaves it). Code files stay the new build's."""
    n = 0
    for sub in ("config", "memory", "models"):
        base = src_app / sub
        for p in base.rglob("*") if base.exists() else []:
            if not p.is_file() or "__pycache__" in p.parts or p.suffix.lower() in (".py", ".pyc"):
                continue
            dst = APP / sub / p.relative_to(base)
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)
                n += 1
            except OSError as e:
                log(f"couldn't bring over {p.name}: {e}")
    log(f"brought over {n} files from {src_app}")
    return n


def remove_old(src_root: Path) -> list:
    """The old copy, after its memories came over (or not): stopped, its shortcuts gone, its downloaded parts deleted,
    the rest to the Recycle Bin, off Installed apps if that entry was for it. Returns what's still there."""
    src_app = src_root / "app"
    stop_jarvis(src_app)
    time.sleep(1.5)
    remove_shortcuts(src_app)
    _wipe(src_app / ".venv")
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
                where = winreg.QueryValueEx(k, "InstallLocation")[0]
            if os.path.normcase(os.path.abspath(where)) == os.path.normcase(str(src_root)):
                forget_install()
        except OSError:
            pass
    left = recycle([src_root])
    log(f"old copy removed: {src_root}" + (f" (still there: {left})" if left else ""))
    return left


def start_fresh_here() -> None:
    """Start fresh in this folder: his settings and memory to the Recycle Bin (the terms they just agreed to and his
    downloaded parts stay), and the build's first settings back."""
    stop_jarvis()
    time.sleep(1.0)
    gone = []
    cfg = APP / "config"
    for p in cfg.iterdir() if cfg.exists() else []:
        if p.name not in ("__init__.py", "__pycache__", "terms_agreed.json", "embed_model"):
            gone.append(p)
    mem = APP / "memory"
    gone += [p for p in mem.iterdir() if p.is_file() and p.suffix.lower() not in (".py", ".pyc")] if mem.exists() else []
    gone += list((APP / "models").glob("whisper-personal-*"))
    left = recycle(gone)
    if left:
        log("still there after starting fresh: " + ", ".join(left))
    cfg.mkdir(exist_ok=True)
    CFG.write_text(json.dumps(DEFAULT_CFG, indent=4), encoding="utf-8")
    log("started fresh in this folder")


# ── his memory, saved for a reinstall (Nov 21: "ask them if they want to save the memory for if they ever reinstall")
SAVED = MEMORY / ".jarvis_saved"                           # (a dot folder: the notes app doesn't show it)
_SKIP_NAMES = ("api_keys", "token", "credential", "secret", "password", "ytmusic_auth", "phone_pin", "signing_key",
               "phone_link_state", "terms_agreed", "capabilities")   # keys and sign-ins never; terms and permissions fresh
_SKIP_DIRS = {"memory_index", "embed_model", "voice_training", "voice_cache", "activity_tmp", "clips", "__pycache__",
              "cache"}


def _memory_files():
    """(file, where it goes under SAVED): his small data files in config/ (the same rules as the daily backup,
    plus no permissions or terms) and his long-term memory."""
    out = []
    cfg = APP / "config"
    for p in cfg.rglob("*") if cfg.exists() else []:
        rel = p.relative_to(cfg)
        if not p.is_file() or set(rel.parts) & _SKIP_DIRS or p.stat().st_size > 20 * 1024 * 1024:
            continue
        if any(k in p.name.lower() for k in _SKIP_NAMES) or p.suffix.lower() not in (".json", ".jsonl", ".txt", ".md"):
            continue
        out.append((p, Path("config") / rel))
    lt = APP / "memory" / "long_term.json"
    if lt.exists():
        out.append((lt, Path("memory") / "long_term.json"))
    return out


def save_memory() -> int:
    """Copy his memory next to his notes (Documents\\Jarvis Memory), so Install can bring it back."""
    files = _memory_files()
    if SAVED.exists():
        _wipe(SAVED)
    SAVED.mkdir(parents=True, exist_ok=True)
    for src, rel in files:
        dst = SAVED / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    (SAVED / "saved.txt").write_text(f"Jarvis {version()}, saved {time.strftime('%Y-%m-%d %H:%M')} when he was "
                                     f"deleted. Installing him again brings this back.\n", encoding="utf-8")
    if os.name == "nt":
        subprocess.run(["attrib", "+h", str(SAVED)], creationflags=NO_WINDOW)
    log(f"memory saved for a reinstall ({len(files)} files)")
    return len(files)


def restore_memory() -> bool:
    """Install: a memory saved when Jarvis was deleted comes back (never over files that are already there,
    except the fresh build's empty ones)."""
    if not (SAVED / "saved.txt").exists():
        return False
    n = 0
    for p in SAVED.rglob("*"):
        rel = p.relative_to(SAVED)
        if not p.is_file() or rel.parts[0] not in ("config", "memory"):
            continue
        dst = APP / rel
        if dst.exists() and dst.stat().st_size > 2:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
        n += 1
    _wipe(SAVED)
    log(f"memory from before restored ({n} files)")
    return True


def forget_install() -> None:
    """Off the Installed apps list (only there when Jarvis Setup.exe installed him)."""
    if os.name != "nt":
        return
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        log("removed from Installed apps")
    except OSError:
        pass


def finish_later(path: Path) -> None:
    """Anything still in use (this window's own folder) goes a few seconds after the window closes."""
    if os.name == "nt" and path.exists():
        subprocess.Popen(f'cmd /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{path}"', creationflags=NO_WINDOW,
                         cwd=tempfile.gettempdir(), close_fds=True)


# ── little drawn widgets (rounded, like the main window) ───────────────────────────────────────────────────────
def first_tips() -> list:
    """Nov 21: "keep the PLEASE do the voice training one as the first always", and "did I mention" "shouldnt ever
    come right after but make it show up within a couple tips of the first one": PLEAAASE, one or two others, then
    "Did I mention…"."""
    others = [i for i in range(len(TIPS)) if i not in VOICE_TIPS]
    return [1] + random.sample(others, random.choice((1, 2))) + [2]


def pick_tip(last: int, queue: list) -> int:
    """The next tip: from the queue while it lasts, then at random (voice-training tips count twice), never the
    one just shown, and the two voice-training tips never back to back."""
    if queue:
        return queue.pop(0)
    choices = [i for i in range(len(TIPS)) if i != last and not (last in VOICE_TIPS and i in VOICE_TIPS)]
    # (3, not 2: a tip that shows more often is also skipped more often for having just shown, and the two
    #  voice tips can't follow each other, so this lands on twice as often in practice)
    return random.choices(choices, weights=[3.0 if i in VOICE_TIPS else 1 for i in choices])[0]


class UI:
    s = 1.0                                                # screen scale (125% / 150% Windows displays)


def px(v: float) -> int:
    return int(round(v * UI.s))


# ── smooth shapes (Dec 2, b330: "its like grainy and not smooth, fix that everywhere in the installer") ─────────────
# Tk draws ovals, rounded boxes and thick lines with no smoothing: every edge pixel is fully on or off. There's no
# image library in the setup's Python, so these few shapes are painted pixel by pixel instead: each pixel gets the
# share of the shape that covers it (distance to the edge), blended with what's under it. Pictures are cached, and
# boxes only paint their four corners this way (straight edges are already sharp).
_SHAPES: dict = {}


def _rgb(c: str):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _mix(a, b, t):
    return a if t <= 0 else b if t >= 1 else tuple(x + (y - x) * t for x, y in zip(a, b))


def _d_rrect(x, y, x1, y1, x2, y2, r):
    """Signed distance from (x, y) to a rounded box (negative inside)."""
    cx, cy, hx, hy = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2 - r, (y2 - y1) / 2 - r
    qx, qy = abs(x - cx) - hx, abs(y - cy) - hy
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def _d_seg(x, y, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


def smooth_image(w: int, h: int, under: str, shapes, ox: float = 0, oy: float = 0):
    """A w x h picture of `shapes` painted smoothly over `under` (pixels nothing touches are see-through).
    shapes: ("rrect", x1, y1, x2, y2, r, fill, outline, line_width) / ("circle", cx, cy, r, fill, outline, line_width)
    / ("line", [x, y, x, y, …], color, width). (ox, oy) shifts the shapes (for painting one corner of a box)."""
    key = (w, h, under, ox, oy, repr(shapes))
    img = _SHAPES.get(key)
    if img is not None:
        return img
    base = _rgb(under)
    rows, see_through = [], []
    for j in range(h):
        row = []
        for i in range(w):
            x, y = i + 0.5 + ox, j + 0.5 + oy
            col, seen = base, 0.0
            for s in shapes:
                if s[0] == "line":
                    pts, color, lw = s[1], s[2], s[3]
                    d = min(_d_seg(x, y, pts[k], pts[k + 1], pts[k + 2], pts[k + 3]) for k in range(0, len(pts) - 2, 2))
                    cov = max(0.0, min(1.0, lw / 2 + 0.5 - d))
                    col, seen = _mix(col, _rgb(color), cov), max(seen, cov)
                    continue
                if s[0] == "rrect":
                    d = _d_rrect(x, y, *s[1:6])
                    fill, line, lw = s[6], s[7], s[8]
                else:
                    d = math.hypot(x - s[1], y - s[2]) - s[3]
                    fill, line, lw = s[4], s[5], s[6]
                outer = max(0.0, min(1.0, 0.5 - d))
                inner = max(0.0, min(1.0, 0.5 - (d + lw))) if line else outer
                if outer <= 0:
                    continue
                f = _rgb(fill) if fill else col
                o = _rgb(line) if line else f
                col = tuple(c * (1 - outer) + oc * (outer - inner) + fc * inner for c, oc, fc in zip(col, o, f))
                seen = max(seen, outer)
            row.append("#%02x%02x%02x" % tuple(int(round(v)) for v in col))
            if seen <= 0:
                see_through.append((i, j))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(width=w, height=h)
    img.put(" ".join(rows))
    for i, j in see_through:
        img.transparency_set(i, j, True)
    _SHAPES[key] = img
    return img


def round_rect(c: tk.Canvas, x1, y1, x2, y2, r, fill, outline=None, tag=None, under=None):
    """A rounded box with smooth corners: the four corners are painted pictures, the rest plain sharp rectangles.
    `under`: the colour it sits on (the canvas's own background unless said)."""
    x1, y1, x2, y2 = (int(round(v)) for v in (x1, y1, x2, y2))
    r = int(round(max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))))
    under = under or c.cget("bg")
    ow = 1 if outline else 0
    kw = dict(outline="", width=0, tags=tag)
    first = None
    if r < 1:
        return c.create_rectangle(x1, y1, x2, y2, fill=outline or fill, **kw) if not ow else (
            c.create_rectangle(x1, y1, x2, y2, fill=outline, **kw),
            c.create_rectangle(x1 + 1, y1 + 1, x2 - 1, y2 - 1, fill=fill, **kw))[0]
    shape = [("rrect", x1, y1, x2, y2, r, fill, outline, ow)]
    # the middle: plain rectangles (sharp already), then the edge lines
    for a, b, cc, d in ((x1 + r, y1, x2 - r, y2), (x1, y1 + r, x2, y2 - r)):
        if cc > a and d > b:
            item = c.create_rectangle(a, b, cc, d, fill=fill, **kw)
            first = first or item
    if ow:
        for a, b, cc, d in ((x1 + r, y1, x2 - r, y1 + 1), (x1 + r, y2 - 1, x2 - r, y2),
                            (x1, y1 + r, x1 + 1, y2 - r), (x2 - 1, y1 + r, x2, y2 - r)):
            if cc > a and d > b:
                c.create_rectangle(a, b, cc, d, fill=outline, **kw)
    # the four corners, painted smooth
    for cx, cy in ((x1, y1), (x2 - r, y1), (x1, y2 - r), (x2 - r, y2 - r)):
        img = smooth_image(r, r, under, shape, ox=cx, oy=cy)
        item = c.create_image(cx, cy, image=img, anchor="nw", tags=tag)
        first = first or item
    return first


class Button(tk.Canvas):
    """kind: primary (blue), danger (red), secondary (grey), ghost (text only)."""
    STYLES = {"primary": (ACC, ACC_HOVER, BG), "danger": (RED, RED_HOVER, BG), "secondary": (SURF2, SURF_HOVER, TEXT),
              "ghost": (None, SURF, DIM)}

    def __init__(self, parent, text, cmd, kind="primary", enabled=True, width=None, bg=BG):
        self.font = (FONT_SEMI if kind in ("primary", "danger") else FONT, 10)
        probe = tk.Label(parent, text=text, font=self.font)
        w = width or probe.winfo_reqwidth() + px(36)
        probe.destroy()
        super().__init__(parent, width=w, height=px(38), bg=bg, highlightthickness=0, bd=0)
        self.text, self.cmd, self.kind, self.pbg = text, cmd, kind, bg
        self.hover = False
        self.enabled = enabled
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Button-1>", lambda e: self.enabled and self.cmd())
        self.bind("<Configure>", lambda e: self.draw())
        self.draw()

    def _set_hover(self, on):
        self.hover = on
        self.draw()

    def set_enabled(self, on):
        self.enabled = bool(on)
        self.draw()

    def set_text(self, t):
        self.text = t
        self.draw()

    def draw(self):
        self.delete("all")
        w, h = int(self["width"]), int(self["height"])
        fill, hov, fg = self.STYLES[self.kind]
        self.configure(cursor="hand2" if self.enabled else "arrow")
        if not self.enabled:
            round_rect(self, 1, 1, w - 1, h - 1, px(8), self.pbg, LINE)
            fg = FAINT
        elif self.kind == "ghost":
            if self.hover:
                round_rect(self, 0, 0, w, h, px(8), SURF)
            fg = (RED if getattr(self, "red_hover", False) else TEXT) if self.hover else DIM
        else:
            f = hov if self.hover else fill
            round_rect(self, 0, 0, w, h, px(8), f, blend(f, self.pbg, 0.45))
        self.create_text(w / 2, h / 2, text=self.text, fill=fg, font=self.font)


class Card(tk.Canvas):
    """A rounded box (SURF, thin line) that holds one widget."""

    def __init__(self, parent, height=None, pad=12, bg=BG, fill=SURF, line=LINE):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=height or 10)
        # Dec 7 (b371, owner: "the box has the sharp corners and the white outline gets overruled"): with pad=1 the
        # square box inside covered the round corners and the outline. It always sits clear of them now.
        self.fill, self.line, self.pad = fill, line, max(px(pad), px(4))
        self.inner = tk.Frame(self, bg=fill)
        self._win = self.create_window(0, 0, window=self.inner, anchor="nw")
        self.bind("<Configure>", self._draw)

    def set_line(self, color):
        self.line = color
        self._draw()

    def _draw(self, _=None):
        w, h = self.winfo_width(), self.winfo_height()
        self.delete("box")
        round_rect(self, 1, 1, w - 1, h - 1, px(10), self.fill, self.line, tag="box")
        self.tag_lower("box")
        self.coords(self._win, self.pad, self.pad)
        self.itemconfigure(self._win, width=max(1, w - 2 * self.pad), height=max(1, h - 2 * self.pad))


class Check(tk.Frame):
    def __init__(self, parent, text, on_change=None, enabled=True, bg=BG):
        super().__init__(parent, bg=bg)
        self.value, self.enabled, self.on_change, self.pbg = False, enabled, on_change, bg
        self.box = tk.Canvas(self, width=px(18), height=px(18), bg=bg, highlightthickness=0, bd=0)
        self.box.pack(side="left")
        self.label = tk.Label(self, text=text, bg=bg, font=(FONT, 10), anchor="w")
        self.label.pack(side="left", padx=(px(10), 0))
        for wdg in (self, self.box, self.label):
            wdg.bind("<Button-1>", lambda e: self.toggle())
        self.draw()

    def set_enabled(self, on):
        self.enabled = on
        self.draw()

    def toggle(self):
        if not self.enabled:
            return
        self.value = not self.value
        self.draw()
        if self.on_change:
            self.on_change(self.value)

    def draw(self):
        c, s = self.box, px(18)
        c.delete("all")
        if self.value:
            shapes = [("rrect", 0, 0, s, s, px(5), ACC, None, 0),
                      ("line", [s * .27, s * .52, s * .44, s * .69, s * .74, s * .34], BG, max(2, px(2)))]
        else:
            shapes = [("rrect", 1, 1, s - 1, s - 1, px(5), SURF, FAINT if self.enabled else LINE, 1)]
        c.create_image(0, 0, image=smooth_image(s, s, self.pbg, shapes), anchor="nw")    # (b330: smooth)
        self.label.configure(fg=TEXT if self.enabled else FAINT)
        for wdg in (self, self.box, self.label):
            wdg.configure(cursor="hand2" if self.enabled else "arrow")


class Choice(tk.Canvas):
    """One of two answers, as a rounded card with a round tick (the picked one gets a blue edge)."""

    def __init__(self, parent, head, line, on_pick, bg=BG):
        super().__init__(parent, width=1, height=px(84), bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.head, self.line, self.on_pick = head, line, on_pick
        self.on, self.hover = False, False
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Enter>", lambda e: self._hov(True))
        self.bind("<Leave>", lambda e: self._hov(False))
        self.bind("<Button-1>", lambda e: self.on_pick())

    def _hov(self, on):
        self.hover = on
        self.draw()

    def set(self, on):
        self.on = on
        self.draw()

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), int(self["height"])
        edge = ACC if self.on else (FAINT if self.hover else LINE)
        card = SURF2 if self.on else SURF
        round_rect(self, 1, 1, w - 1, h - 1, px(10), card, edge)
        r, cx, cy = px(8), px(24), px(26)
        n = 2 * r + 4                                        # (b330: the round tick painted smooth)
        o = n / 2
        shapes = [("circle", o, o, r, None, ACC if self.on else FAINT, max(1.0, 1.5 * UI.s))]
        if self.on:
            shapes.append(("circle", o, o, r * .5, ACC, None, 0))
        self.create_image(cx - o, cy - o, image=smooth_image(n, n, card, shapes), anchor="nw")
        self.create_text(px(42), cy, text=self.head, anchor="w", fill=TEXT, font=(FONT_SEMI, 10))
        self.create_text(px(42), cy + px(14), text=self.line, anchor="nw", fill=DIM, font=(FONT, 9),
                         width=max(10, w - px(56)))


class StepIcon(tk.Canvas):
    def __init__(self, parent, bg=BG):
        super().__init__(parent, width=px(18), height=px(18), bg=bg, highlightthickness=0, bd=0)
        self.state, self.phase = "wait", 0
        self.draw()

    def set(self, state):
        self.state = state
        self.draw()
        if state == "now":
            self._pulse()

    def _pulse(self):
        if self.state != "now" or not self.winfo_exists():
            return
        self.phase = (self.phase + 1) % 40
        self.draw()
        self.after(50, self._pulse)

    def draw(self):
        self.delete("all")
        s = px(18)
        c, r0, lw = s / 2, s / 2 - 1, max(1.0, 1.5 * UI.s)       # (b330: painted smooth)
        if self.state == "done":
            shapes = [("circle", c, c, r0, ACC, blend(ACC, BG, .4), 1),
                      ("line", [s * .29, s * .52, s * .45, s * .67, s * .72, s * .36], BG, max(2, px(2)))]
        elif self.state == "now":
            t = abs(20 - self.phase) / 20                  # 1 → 0 → 1, a slow breath
            r = s * (.18 + .08 * (1 - t))
            shapes = [("circle", c, c, r0, None, ACC, lw), ("circle", c, c, r, blend(ACC, BG, .25 * t), None, 0)]
        else:
            shapes = [("circle", c, c, r0, None, RED if self.state == "fail" else LINE, lw)]
        self.create_image(0, 0, image=smooth_image(s, s, self["bg"], shapes), anchor="nw")


class Bar(tk.Canvas):
    def __init__(self, parent, bg=BG):
        super().__init__(parent, height=px(4), bg=bg, highlightthickness=0, bd=0)
        self.frac = 0.0
        self.bind("<Configure>", lambda e: self.draw())

    def set(self, frac):
        self.frac = max(self.frac, min(1.0, frac))
        self.draw()

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), int(self["height"])
        round_rect(self, 0, 0, w, h, h / 2, SURF2)
        if self.frac > 0:
            round_rect(self, 0, 0, max(h, w * self.frac), h, h / 2, ACC, under=SURF2)   # (its end sits on the track)


class VideoBubble(tk.Canvas):
    """His bubble as a looping video (Nov 21: "the balls… are like shaking like jittering… and the thing is still
    laggy just make the circle a looping video so its not performance taxing since moving the window around is still
    laggy"), then "the balls are to big it doesnt look like this" (the small pop-up: a fine mesh of tiny dots).
    setup_bubble.zip holds the soft glow once and 157 see-through frames of the dots (6.5 s at 24 a second, made from
    his real bubble's maths with 800 small dots and a gentler wobble, so it reads like the pop-up at this size; the
    pattern repeats every sixth of a turn, so the loop has no seam). Tk takes ~20 ms to unpack a PNG but under 1 ms
    to show one it has, so each frame is unpacked once, the first time it's shown, and kept; while the window is
    being dragged it holds still (and unpacks nothing)."""
    FILE = APP / "setup_bubble.zip"
    _data = None

    @classmethod
    def load(cls):
        if cls._data is None:
            import base64
            import zipfile
            with zipfile.ZipFile(cls.FILE) as z:
                info = json.loads(z.read("info.json"))
                glow = base64.b64encode(z.read("glow.png")).decode()
                frames = [base64.b64encode(z.read(f"{i:04d}.png")).decode() for i in range(int(info["frames"]))]
            cls._data = (info, glow, frames)
        return cls._data

    def __init__(self, parent, bg=BG):
        info, glow, frames = self.load()
        n = int(info["size"])
        super().__init__(parent, width=n, height=n, bg=bg, highlightthickness=0, bd=0)
        self.glow = tk.PhotoImage(master=self, data=glow)
        self.create_image(0, 0, image=self.glow, anchor="nw")
        self.frames, self.fps = frames, float(info["fps"])
        self.ready = VideoBubble._ready = VideoBubble._ready or [None] * len(frames)   # (shared by both screens)
        self.item = self.create_image(0, 0, image=self._frame(0), anchor="nw")
        self.pos, self.i, self._last = 0.0, -1, time.perf_counter()
        self.hold_until, self._where = 0.0, None
        self.winfo_toplevel().bind("<Configure>", self._moved, add="+")
        self._tick()

    _ready = None

    def _frame(self, i):
        img = self.ready[i]
        if img is None:
            img = self.ready[i] = tk.PhotoImage(master=self.winfo_toplevel(), data=self.frames[i])
        return img

    def set_state(self, state):
        pass                                                 # (the video is always his standby look)

    def _moved(self, e):
        try:
            top = self.winfo_toplevel()
        except tk.TclError:
            return
        if e.widget is not top:
            return
        where = (e.x, e.y)
        if where != self._where:                             # (the window moved: hold still while it's dragged)
            self._where = where
            self.hold_until = time.perf_counter() + 0.3

    def _tick(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        now = time.perf_counter()
        dt, self._last = now - self._last, now
        if now < self.hold_until or not self.winfo_viewable():
            self.after(60, self._tick)
            return
        self.pos = (self.pos + min(dt, 0.2) * self.fps) % len(self.frames)
        i = int(self.pos)
        if i != self.i:
            self.i = i
            self.itemconfigure(self.item, image=self._frame(i))
        self.after(max(5, int(500 / self.fps)), self._tick)


def make_bubble(parent, size=240):
    """The looping video when its file is there; otherwise the drawn one."""
    try:
        return VideoBubble(parent)
    except Exception as e:
        log(f"bubble video missing ({e}), drawing it instead")
        return Bubble(parent, size=size)


class Bubble(tk.Canvas):
    """His bubble, the same as the pop-up that shows when you talk to him (ui_mk.ParticleSphere, lattice + pop):
    a slowly turning ball of glowing dots in neat rows, his colour at the rim, white-ish inside, a wavy surface and
    a soft glow behind. Drawn here in plain Python (setup runs before any of his parts are installed).
    Nov 21: "the blue lines… thats not a acurate represntation of him… animate his bubble big in the middle".
    Nov 21 (2nd): "unbelievably laggy when i move it around… jittery… poor texture": it was ~450 separate canvas
    items (a see-through picture per dot) redrawn every frame, which Windows does slowly, and each dot snapped to
    whole pixels. Now every frame is painted into ONE picture (smooth dots placed between pixels, the glow made
    once per colour), so the window only shows one image, and Windows's 1 ms timer keeps the frames even."""
    COLOURS = {"standby": (79, 209, 255), "listening": (61, 255, 176), "thinking": (47, 140, 255)}
    TARGET = {"standby": dict(radius=0.97, amp=0.045, spin=0.16, twist=0.0, bright=0.8),
              "listening": dict(radius=1.0, amp=0.09, spin=0.3, twist=0.0, bright=1.0),
              "thinking": dict(radius=0.93, amp=0.06, spin=1.6, twist=1.2, bright=1.0)}
    GLOW_LEVELS = 64

    def __init__(self, parent, size=240, n=420, bg=BG, state="standby"):
        self.S = px(size)
        super().__init__(parent, width=self.S, height=self.S, bg=bg, highlightthickness=0, bd=0)
        self.bg_rgb = tuple(int(bg[i:i + 2], 16) for i in (1, 3, 5))
        golden = math.pi * (1 + 5 ** 0.5)
        self.pts = []
        for i in range(n):                                   # neat rows (the pop-up look)
            k = i + 0.5
            phi = math.acos(1 - 2 * k / n)
            th = golden * k
            self.pts.append((math.cos(th) * math.sin(phi), math.sin(th) * math.sin(phi), math.cos(phi)))
        rnd = random.Random(7)
        self.dirs = []
        for _ in range(4):
            v = [rnd.gauss(0, 1) for _ in range(3)]
            m = math.sqrt(sum(c * c for c in v)) or 1
            self.dirs.append(tuple(c / m for c in v))
        self.twinkle = [rnd.random() * 6.28 for _ in range(n)]
        self.dot_scale = 0.65 * size / 70 * UI.s
        self.state = state
        self.p = dict(self.TARGET[state])
        self.p["radius"] = 0.82                              # (it opens up a little as it fades in)
        self.col = list(self.COLOURS[state])
        self.fade, self.yaw = 0.0, 0.0
        self._t0 = self._last = time.time()
        self._kernels = {}
        self._base, self._base_key = None, None
        self._glow_map()
        self.img = tk.PhotoImage(master=self, width=self.S, height=self.S)
        self.create_image(0, 0, image=self.img, anchor="nw")
        self._hdr = f"P6 {self.S} {self.S} 255 ".encode()
        self._tick()

    def set_state(self, state):
        if state in self.TARGET:
            self.state = state

    # ── the glow: a distance map made once, coloured with a lookup table (fast, whole-image byte operations) ──
    def _glow_map(self):
        S, c = self.S, self.S / 2
        R = S * 0.40 * self.TARGET["standby"]["radius"] * 1.35
        L = self.GLOW_LEVELS - 1
        out = bytearray(S * S)
        for y in range(S):
            dy2 = (y + 0.5 - c) ** 2
            row = y * S
            for x in range(S):
                f = math.sqrt((x + 0.5 - c) ** 2 + dy2) / R
                out[row + x] = int(L * (1 - f) ** 1.1 + 0.5) if f < 1 else 0
        self._gmap = bytes(out)

    def _glow_base(self, rgb, fade):
        key = (rgb, round(fade, 2))
        if key == self._base_key:
            return self._base
        top, L = 0.26 * fade, self.GLOW_LEVELS - 1
        S = self.S
        base = bytearray(S * S * 3)
        for ch in range(3):
            b, c = self.bg_rgb[ch], rgb[ch]
            table = bytes(int(b + (c - b) * top * min(i, L) / L + 0.5) for i in range(256))
            base[ch::3] = self._gmap.translate(table)
        self._base, self._base_key = bytes(base), key
        return self._base

    def _kernel(self, diam, fx, fy):
        """A smooth round dot of this size, placed at this fraction of a pixel: [(dx, dy, coverage)]."""
        key = (round(diam * 4), round(fx * 4) % 4, round(fy * 4) % 4)
        k = self._kernels.get(key)
        if k is None:
            r = key[0] / 8
            ox, oy = key[1] / 4, key[2] / 4
            k = []
            reach = int(r + 2)
            for dy in range(-reach, reach + 1):
                for dx in range(-reach, reach + 1):
                    cov = r + 0.5 - math.hypot(dx + 0.5 - ox, dy + 0.5 - oy)
                    if cov > 0:
                        k.append((dx, dy, min(1.0, cov)))
            self._kernels[key] = k
        return k

    def _tick(self):
        if not self.winfo_exists():
            return
        if not self.winfo_viewable():                        # (another screen, or minimised: no work)
            self.after(100, self._tick)
            return
        now = time.time()
        dt = min(0.1, now - self._last)
        self._last = now
        t = now - self._t0
        self.fade = min(1.0, self.fade + dt / 0.8)
        tg = self.TARGET[self.state]
        k = min(1.0, dt * 4)
        for key in self.p:
            self.p[key] += (tg[key] - self.p[key]) * (k * 0.6 if key == "radius" else k)
        want = self.COLOURS[self.state]
        self.col = [c + (w - c) * k for c, w in zip(self.col, want)]
        self.yaw += self.p["spin"] * dt
        P, S = self.p, self.S
        R = S * 0.40 * P["radius"]
        cx = cy = S / 2
        rim_rgb = tuple(int(c) for c in self.col)
        buf = bytearray(self._glow_base(tuple(int(round(c / 4) * 4) for c in rim_rgb), self.fade))
        sin, cos = math.sin, math.cos
        ct, st = cos(0.35), sin(0.35)                         # looked at slightly from above
        spin_t = sin(t * 1.3)
        phases = [t * (0.9 + 0.35 * j) for j in range(4)]
        dirs, amp, twist, yaw, bright = self.dirs, P["amp"], P["twist"], self.yaw, P["bright"]
        dots = []
        for i, (x0, y0, z0) in enumerate(self.pts):
            wav = sum(sin((x0 * d[0] + y0 * d[1] + z0 * d[2]) * (3 + j) + phases[j]) for j, d in enumerate(dirs)) / 2.2
            r = 1 + amp * wav
            ang = yaw + twist * z0 * spin_t
            ca, sa = cos(ang), sin(ang)
            x = x0 * ca - y0 * sa
            y = x0 * sa + y0 * ca
            y2 = y * ct - z0 * st
            z2 = y * st + z0 * ct
            depth = (y2 + 1) / 2
            rim = 1 - abs(y2) ** 0.6
            tw = 0.75 + 0.25 * sin(self.twinkle[i] + t * 2.3)
            alpha = min(1.0, (0.30 + 0.70 * depth) * tw * bright * 1.25)
            size = 0.7 + 1.7 * depth + 0.9 * rim * depth
            ab = max(0, min(4, int(alpha * 5)))
            sb = max(0, min(2, int(size / 1.2)))
            a = min(1.0, (ab + 0.5) / 5) * self.fade
            col, a = (rim_rgb, a) if rim > 0.55 else ((225, 245, 255), a * 0.85)
            dots.append((depth, cx + x * r * R, cy - z2 * r * R, (0.9 + 1.0 * sb) * self.dot_scale, col, a))
        dots.sort(key=lambda d: d[0])                         # back to front, so the front dots sit on top
        for _, sx, sy, diam, (cr, cg, cb), a in dots:
            ix, iy = int(sx), int(sy)
            for dx, dy, cov in self._kernel(diam, sx - ix, sy - iy):
                xx, yy = ix + dx, iy + dy
                if 0 <= xx < S and 0 <= yy < S:
                    j = (yy * S + xx) * 3
                    w = a * cov
                    v = buf[j]; buf[j] = int(v + (cr - v) * w)
                    v = buf[j + 1]; buf[j + 1] = int(v + (cg - v) * w)
                    v = buf[j + 2]; buf[j + 2] = int(v + (cb - v) * w)
        self.img.configure(data=self._hdr + bytes(buf), format="PPM")
        spent = (time.time() - now) * 1000
        self.after(max(1, int(16 - spent)), self._tick)       # about 60 frames a second when there's time


# ── the window ─────────────────────────────────────────────────────────────────────────────────────────────────
class Setup:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Jarvis setup")
        root.configure(bg=BG)
        root.geometry(f"{px(W)}x{px(H)}")
        root.resizable(False, False)
        try:
            root.iconbitmap(default=str(APP / "jarvis.ico"))
        except Exception:
            pass
        self._dark_title_bar()
        self.body = None
        self.progress = 0.0
        self.restored = False
        self.reinstall = None                                # {"from": old folder or None (this one), "keep": bool}
        self.others = []
        self._looking = threading.Thread(target=lambda: setattr(self, "others", other_installs()), daemon=True)
        self._looking.start()
        try:                                                 # Nov 20: the terms come first, before anything installs
            sys.path.insert(0, str(APP))
            import terms
            self.terms = terms
        except Exception as e:
            log(f"terms text missing ({e})")
            self.terms = None
        self.ap = _providers()
        self._header()
        # Dec 2 (b329): the Windows title bar is back (owner: "lets do that then"). Without it the header had to drag
        # the window by handing the drag to Windows from inside Python, and that crashed the setup the moment anyone
        # dragged it (0xC0000409). With the real bar Windows moves it the normal way. The bar is painted the window's
        # own colour on Windows 11 (dark on Windows 10), so it sits into the top.
        if START_ON_DELETE:
            self.show_delete()                               # (Uninstall in Windows' Installed apps)
        else:
            self.show_welcome()

    def _dark_title_bar(self):
        if os.name != "nt":
            return
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            on = ctypes.c_int(1)
            for attr in (20, 19):                           # DWMWA_USE_IMMERSIVE_DARK_MODE (newer / older Windows 10)
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), 4) == 0:
                    break
            # Windows 11 only (Windows 10 says no and keeps the dark bar): the bar and its edge in the window's own
            # background, the title text in the header's colour, so the bar sits into the top
            colorref = lambda c: ctypes.c_int(int(c[5:7] + c[3:5] + c[1:3], 16))     # "#RRGGBB" -> 0x00BBGGRR
            for attr, c in ((35, BG), (34, BG), (36, TEXT)):  # DWMWA_CAPTION_COLOR / BORDER_COLOR / TEXT_COLOR
                v = colorref(c)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), 4)
        except Exception:
            pass

    def _hwnd(self):
        self.root.update_idletasks()
        return ctypes.windll.user32.GetParent(self.root.winfo_id())

    def _no_title_bar(self):
        """Take the caption off (the window keeps its taskbar button, Alt+Tab and minimise)."""
        if os.name != "nt":
            return
        try:
            u, h = ctypes.windll.user32, self._hwnd()
            style = u.GetWindowLongW(h, -16)                     # GWL_STYLE
            u.SetWindowLongW(h, -16, style & ~0x00C00000 | 0x00020000 | 0x00080000)   # -WS_CAPTION, +MINIMIZEBOX/SYSMENU
            u.SetWindowPos(h, 0, 0, 0, 0, 0, 0x0027)              # SWP_FRAMECHANGED | NOMOVE | NOSIZE | NOZORDER
        except Exception as e:
            log(f"title bar: {e}")

    def _drag(self, e=None):
        if os.name != "nt":
            return
        try:
            u = ctypes.windll.user32
            u.ReleaseCapture()
            u.SendMessageW(self._hwnd(), 0x00A1, 2, 0)            # WM_NCLBUTTONDOWN on the caption: Windows moves it
        except Exception:
            pass

    def _minimise(self):
        try:
            ctypes.windll.user32.ShowWindow(self._hwnd(), 6) if os.name == "nt" else self.root.iconify()
        except Exception:
            pass

    def _close(self):
        cmd = self.root.protocol("WM_DELETE_WINDOW")             # (the same as Windows' close button would do)
        if cmd:
            self.root.tk.call(cmd)
        else:
            self.root.destroy()

    # ── shared bits ────────────────────────────────────────────────────────────
    def _header(self):
        head = tk.Frame(self.root, bg=BG, height=px(52))
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Label(head, text="Jarvis", bg=BG, fg=TEXT, font=(FONT_SEMI, 13)).pack(side="left", padx=(px(22), 0))
        self.head_sub = tk.Label(head, text="Setup", bg=BG, fg=FAINT, font=(FONT, 10))
        self.head_sub.pack(side="left", padx=(px(10), 0), pady=(px(2), 0))
        # (Nov 24 the Windows title bar was taken off and close / minimise / dragging lived here. Dec 2, b329: the
        # bar is back, so Windows' own close, minimise and dragging are used; see __init__)
        v = version()
        if PREVIEW:
            tk.Label(head, text="Preview: nothing installs, saves or deletes", bg=BG, fg=FAINT, font=(FONT, 9)).pack(
                side="right", padx=px(22))
        elif v:
            tk.Label(head, text=f"Version {v}", bg=BG, fg=FAINT, font=(FONT, 9)).pack(side="right", padx=px(22))
        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x")

    def _clear(self, sub="Setup"):
        if self.body:
            self.body.destroy()
        self.head_sub.configure(text=sub)
        self.body = tk.Frame(self.root, bg=BG)
        self.body.pack(fill="both", expand=True, padx=px(32), pady=(px(26), px(24)))
        return self.body

    def _label(self, parent, text, color=TEXT, size=10, semi=False, wrap=None, **kw):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=(FONT_SEMI if semi else FONT, size),
                        anchor="w", justify="left", wraplength=wrap or px(W - 70), **kw)

    def _title(self, parent, title, line=None):
        self._label(parent, title, TEXT, 16, semi=True).pack(fill="x")
        if line:
            self._label(parent, line, DIM, 10).pack(fill="x", pady=(px(4), 0))

    def _footer(self, parent):
        f = tk.Frame(parent, bg=BG)
        f.pack(fill="x", side="bottom")
        return f

    def ui(self, fn, *a):
        self.root.after(0, lambda: fn(*a))

    # ── 0. welcome ─────────────────────────────────────────────────────────────
    def show_welcome(self):
        f = self._clear("Welcome")
        hour = time.localtime().tm_hour
        part = "morning" if 5 <= hour < 12 else "afternoon" if hour < 18 else "evening"
        self.bubble = make_bubble(f, 250)
        self.bubble.pack(pady=(px(2), px(10)))
        tk.Label(f, text=f"Good {part}. I'm Jarvis.", bg=BG, fg=TEXT, font=(FONT_SEMI, 20)).pack()
        tk.Label(f, text="Say my name and tell me what you need. I'll take it from there.", bg=BG, fg=DIM,
                 font=(FONT, 11), wraplength=px(W - 90), justify="center").pack(pady=(px(6), 0))
        bottom = self._footer(f)
        delete = Button(bottom, "Delete Jarvis", self.show_delete, kind="ghost")
        delete.red_hover = True
        delete.pack(side="left")
        if installed():
            Button(bottom, "Open Jarvis", self.start_jarvis).pack(side="right")
            Button(bottom, "Install again", lambda: self.show_keep(None), kind="secondary").pack(
                side="right", padx=(0, px(10)))
            tk.Label(f, text="Already installed.", bg=BG, fg=FAINT, font=(FONT, 9)).pack(side="bottom", pady=(0, px(14)))
        else:
            Button(bottom, "Install", self.install_clicked, width=px(130)).pack(side="right")
        for b in bottom.winfo_children():
            if getattr(b, "kind", "") in ("primary", "secondary"):
                b.bind("<Enter>", lambda e, b=b: (b._set_hover(True), self.bubble.set_state("listening")), add="+")
                b.bind("<Leave>", lambda e, b=b: (b._set_hover(False), self.bubble.set_state("standby")), add="+")

    def install_clicked(self):
        self._looking.join(5)                                # (looks while the welcome screen is up: done by now)
        if self.others:
            return self.show_found(self.others[0])
        self.reinstall = None
        self.begin_install()

    def show_found(self, src: Path):
        f = self._clear("Reinstall")
        self._title(f, "Jarvis is already on this PC", "Reinstalling puts him here and removes the old copy.")
        card = Card(f, height=px(58), pad=1)
        card.pack(fill="x", pady=(px(22), 0))
        row = tk.Frame(card.inner, bg=SURF)
        row.pack(fill="both", expand=True, padx=px(16))
        tk.Label(row, text="Found in", bg=SURF, fg=FAINT, font=(FONT, 9)).pack(anchor="w", pady=(px(8), 0))
        tk.Label(row, text=str(src), bg=SURF, fg=TEXT, font=(FONT, 10), anchor="w").pack(fill="x")
        bottom = self._footer(f)
        Button(bottom, "Cancel", self.show_welcome, kind="ghost").pack(side="left")
        Button(bottom, "Reinstall Jarvis", lambda: self.show_keep(src), width=px(150)).pack(side="right")

    def show_keep(self, src):
        """src = the old copy's folder, or None for this one (Install again)."""
        f = self._clear("Reinstall")
        self._title(f, "Keep his memories?", "Everything he's learned about you, and your settings.")
        self.keep_pick = None
        opts = tk.Frame(f, bg=BG)
        opts.pack(fill="x", pady=(px(22), 0))
        self.keep_choices = {}
        for key, head, line in (("keep", "Keep them", "He remembers you. Your settings and AI key stay too."),
                                ("fresh", "Start fresh", "Like the first time: no memories, new settings.")):
            c = Choice(opts, head, line, lambda k=key: self._pick_keep(k))
            col = len(self.keep_choices)
            c.grid(row=0, column=col, sticky="ew", padx=(0, px(10)) if col == 0 else 0)
            opts.columnconfigure(col, weight=1, uniform="choice")
            self.keep_choices[key] = c
        bottom = self._footer(f)
        Button(bottom, "Back", (lambda: self.show_found(src)) if src else self.show_welcome, kind="ghost").pack(side="left")
        self.keep_btn = Button(bottom, "Reinstall", lambda: self._go_reinstall(src), enabled=False, width=px(130))
        self.keep_btn.pack(side="right")

    def _pick_keep(self, key):
        self.keep_pick = key == "keep"
        for k, c in self.keep_choices.items():
            c.set(k == key)
        self.keep_btn.set_enabled(True)

    def _go_reinstall(self, src):
        if self.keep_pick is None:
            return
        self.reinstall = {"from": src, "keep": self.keep_pick}
        log(f"reinstall: from {src or 'this folder'}, keep memories: {self.keep_pick}")
        self.begin_install()

    def _do_reinstall(self):
        """In work(), before anything downloads."""
        r = self.reinstall or {}
        src, keep = r.get("from"), r.get("keep", True)
        if src:
            if keep:
                carry_over(Path(src) / "app")
            remove_old(Path(src))
        elif not keep:
            start_fresh_here()
        if not keep:
            recycle([MEMORY])                                # (his notes and anything saved from an old delete)

    def begin_install(self):
        if self.terms is not None and (PREVIEW or not self.terms.agreed()):
            self.show_terms()
        else:
            self.show_progress()

    # ── 1. the terms (Nov 20: "when downloading it… they have to agree") ──────────
    def show_terms(self):
        t = self.terms
        f = self._clear("Terms")
        self._title(f, t.TITLE)
        self._label(f, f"Version {t.VERSION}, {t.DATE}", FAINT, 9).pack(fill="x", pady=(px(2), px(12)))
        bottom = self._footer(f)
        Button(bottom, "Back", self.show_welcome, kind="ghost").pack(side="left")
        self.agree_btn = Button(bottom, "I agree", self.agree_terms, enabled=False, width=px(120))
        self.agree_btn.pack(side="right")
        self.tick = Check(f, "I've read all of this, and I agree to it", enabled=False,
                          on_change=lambda v: self.agree_btn.set_enabled(v))
        self.tick.pack(fill="x", side="bottom", pady=(px(10), px(16)))
        hint = self._label(f, "Scroll to the end to agree.", FAINT, 9)
        hint.pack(fill="x", side="bottom")
        card = Card(f, pad=4)
        card.pack(fill="both", expand=True)
        sb = tk.Scrollbar(card.inner, bg=SURF, troughcolor=SURF, bd=0, highlightthickness=0, activebackground=SURF2,
                          width=px(9), relief="flat", elementborderwidth=0)
        sb.pack(side="right", fill="y", pady=px(6))
        txt = tk.Text(card.inner, bg=SURF, fg=DIM, font=(FONT, 10), wrap="word", relief="flat", bd=0,
                      padx=px(14), pady=px(10), highlightthickness=0, cursor="arrow", spacing3=px(5))
        txt.pack(side="left", fill="both", expand=True)
        txt.tag_configure("lead", foreground=DIM, spacing3=px(10))
        txt.tag_configure("head", foreground=ACC, font=(FONT_SEMI, 10), spacing1=px(12))
        txt.tag_configure("first", foreground=TEXT, font=(FONT_SEMI, 10))
        txt.tag_configure("short", foreground=TEXT, lmargin1=px(8), lmargin2=px(22))
        txt.tag_configure("bullet", lmargin1=px(8), lmargin2=px(22))
        txt.tag_configure("end", foreground=FAINT, spacing1=px(12))
        txt.insert("end", t.LEAD + "\n", "lead")
        txt.insert("end", "The short version\n", "first")
        for line in t.short():
            txt.insert("end", "•  " + line + "\n", "short")
        for head, lines in t.sections():
            txt.insert("end", head + "\n", "head")
            for line in lines:
                if line.startswith("- "):
                    txt.insert("end", "•  " + line[2:] + "\n", "bullet")
                else:
                    txt.insert("end", line + "\n")
        txt.insert("end", "End of the terms.", "end")
        txt.configure(state="disabled")
        self.terms_text = txt

        def moved(first, last):
            sb.set(first, last)
            if float(last) >= 0.999 and not self.tick.enabled:
                self.tick.set_enabled(True)
                hint.configure(text="You've reached the end.")
        txt.configure(yscrollcommand=moved)
        sb.configure(command=txt.yview)

    def agree_terms(self):
        if not self.tick.value:
            return
        try:
            if not PREVIEW:
                self.terms.agree("setup")
        except Exception as e:
            log(f"couldn't save the terms agreement ({e})")
        log("terms agreed")
        self.show_progress()

    # ── 2. working ─────────────────────────────────────────────────────────────
    def _steps(self, f, steps):
        self.rows = {}
        box = tk.Frame(f, bg=BG)
        box.pack(fill="x", pady=(px(26), 0))
        for key, name in steps:
            r = tk.Frame(box, bg=BG)
            r.pack(fill="x", pady=px(7))
            icon = StepIcon(r)
            icon.pack(side="left")
            n = self._label(r, name, FAINT, 10)
            n.pack(side="left", padx=(px(12), 0))
            s = self._label(r, "", FAINT, 9)
            s.pack(side="right")
            self.rows[key] = (icon, n, s)

    def _next_tip(self):
        """A new tip every 7 seconds, fading out and in."""
        if not getattr(self, "tip_text", None) or not self.tip_text.winfo_exists():
            return
        self.tip_i = pick_tip(self.tip_i, self.tip_queue)
        text = TIPS[self.tip_i]

        def fade(k, out):
            if not self.tip_text.winfo_exists():
                return
            t = k / 8 if not out else 1 - k / 8
            self.tip_text.configure(fg=blend(BG, DIM, t))
            self.tip_head.configure(fg=blend(BG, ACC, t))
            if k < 8:
                return self.root.after(30, fade, k + 1, out)
            if out:
                self.tip_text.configure(text=text)
                self.root.after(80, fade, 0, False)
        if self.tip_text["text"]:
            fade(0, True)
        else:
            self.tip_text.configure(text=text)
            fade(0, False)
        self.root.after(7000, self._next_tip)

    def step(self, key, state):
        icon, n, s = self.rows[key]
        icon.set(state)
        if state == "now":
            n.configure(fg=TEXT)
        elif state == "done":
            n.configure(fg=DIM)
            s.configure(text="Done")
        elif state == "fail":
            n.configure(fg=DIM)
            s.configure(text="Didn't finish", fg=RED)

    def show_progress(self):
        f = self._clear("Installing")
        self._title(f, "Setting up Jarvis", "About 10 minutes. You can leave this open.")
        self._steps(f, STEPS)
        self.bar = Bar(f)
        self.bar.pack(fill="x", side="bottom", pady=(0, px(6)))
        self.note = self._label(f, "", FAINT, 9)
        self.note.pack(fill="x", side="bottom", pady=(0, px(10)))
        tip = tk.Frame(f, bg=BG)
        tip.pack(fill="x", side="bottom", pady=(0, px(28)))
        self.tip_head = tk.Label(tip, text="TIP", bg=BG, fg=BG, font=(FONT_SEMI, 8), anchor="w")
        self.tip_head.pack(fill="x")
        self.tip_text = tk.Label(tip, text="", bg=BG, fg=BG, font=(FONT, 10), anchor="w", justify="left",
                                 wraplength=px(W - 70), height=2)
        self.tip_text.pack(fill="x", pady=(px(3), 0))
        self.tip_queue = first_tips()                         # (PLEAAASE first, "Did I mention…" a couple later)
        self.tip_i = -1
        self._next_tip()
        self.progress = 0.0
        if getattr(self, "_worker", None) is not None and self._worker.is_alive():
            return                                           # (already setting up: never two at once)
        self._worker = threading.Thread(target=self.work, daemon=True)
        self._worker.start()

    def set_progress(self, frac, note=None):
        self.progress = max(self.progress, min(1.0, frac))
        self.bar.set(self.progress)
        if note is not None:
            self.note.configure(text=note)

    # ── the actual setup (no window for any of it; all of it in install_log.txt) ───────────────────────────
    def _fake_work(self):
        for key, secs, upto in (("ready", 3, .05), ("parts", 30, .68), ("voice", 9, .88), ("memory", 6, 1.0)):
            self.ui(self.step, key, "now")
            start = self.progress
            for i in range(1, 61):                        # (about 48 seconds in all: long enough to see the tips)
                time.sleep(secs / 60)
                self.ui(self.set_progress, start + (upto - start) * i / 60)
            self.ui(self.step, key, "done")
        time.sleep(0.6)
        self.ui(self.show_key)

    def work(self):
        if PREVIEW:
            return self._fake_work()
        log(f"setup window started (Python {sys.version.split()[0]})")
        try:
            self.ui(self.step, "ready", "now")
            if not online():
                return self.ui(self.show_error, "No internet connection",
                               "Jarvis needs the internet to set up. Connect, then try again.")
            if self.reinstall:
                self._do_reinstall()
            if not VENV_PY.exists():
                base = Path(sys.executable)
                py = base.with_name("python.exe") if base.name.lower() == "pythonw.exe" else base
                if run([py, "-m", "venv", "--without-pip", APP / ".venv"]) != 0 or not VENV_PY.exists():
                    return self.ui(self.show_error, "Setup stopped", "Couldn't get Jarvis ready on this PC.")
            if not ensure_pip():
                log("pip still missing - making the .venv again")
                _wipe(APP / ".venv")
                base = Path(sys.executable)
                py = base.with_name("python.exe") if base.name.lower() == "pythonw.exe" else base
                if run([py, "-m", "venv", "--without-pip", APP / ".venv"]) != 0 or not ensure_pip():
                    if SSL_CLASH[0]:
                        return self.ui(self.show_error, "Setup stopped",
                                       "Another program is blocking Jarvis's secure downloads. Close any VPN or "
                                       "network tools (like Wireshark or Fiddler), restart the PC, then try again.")
                    return self.ui(self.show_error, "Setup stopped",
                                   "Couldn't get Jarvis ready on this PC. Antivirus may be blocking his files: allow "
                                   "Jarvis in it, then try again.")
            self.ui(self.set_progress, 0.05)
            self.ui(self.step, "ready", "done")

            self.ui(self.step, "parts", "now")
            # Nov 23: a friend's setup stopped here. pip gives up after 15 seconds without data, which slow or busy
            # Wi-Fi hits on the big parts, so it now waits longer and tries more times, the main parts get three
            # tries each, and the message says what went wrong (read from what pip printed).
            PIP = [VENV_PY, "-m", "pip", "install", "--disable-pip-version-check", "--timeout", "60", "--retries", "10"]
            said = []

            def pip_text(line):
                said.append(line)
                del said[:-400]
            run(PIP + ["--upgrade", "pip"], pip_text)
            reqs = [l for l in (APP / "requirements.txt").read_text(encoding="utf-8").splitlines()
                    if l.split("#")[0].strip()]
            seen = [0]

            def pip_line(line):
                pip_text(line)
                if line.startswith(("Collecting", "Requirement already satisfied")):
                    seen[0] += 1
                    self.ui(self.set_progress, 0.05 + 0.6 * min(1.0, seen[0] / max(30, len(reqs) * 2.2)))
            if run(PIP + ["-r", APP / "requirements.txt"], pip_line) != 0:
                log("installing together failed - one at a time")
                bad = [r for r in reqs if run(PIP + ["-q", r.split("#")[0].strip()], pip_text) != 0]
                main = [b for b in bad if re.match(r"(?i)(anthropic|pyqt6|faster.whisper|numpy|sounddevice)\b", b)]
                for _ in range(2):                         # the main parts: two more tries
                    del said[:]                            # (the message goes by the last try)
                    main = [b for b in main if run(PIP + [b.split("#")[0].strip()], pip_text) != 0]
                    if not main:
                        break
                    time.sleep(5)
                if bad:
                    log("failed: " + ", ".join(bad) + (" (main: " + ", ".join(main) + ")" if main else ""))
                if main:
                    if not online():
                        return self.ui(self.show_error, "No internet connection",
                                       "The connection dropped. Connect, then try again.")
                    return self.ui(self.show_error, "Setup stopped", why_failed("\n".join(said)))
            self.ui(self.set_progress, 0.68)
            self.ui(self.step, "parts", "done")

            self.ui(self.step, "voice", "now")
            run([VENV_PY, "-m", "playwright", "install", "chromium"])
            self.ui(self.set_progress, 0.8)
            try:
                gpu = subprocess.run(["nvidia-smi"], capture_output=True, creationflags=NO_WINDOW).returncode == 0
            except Exception:
                gpu = False
            if gpu:                                          # faster speech recognition on NVIDIA graphics cards
                run([VENV_PY, "-m", "pip", "install", "nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.*"])
            self.ui(self.set_progress, 0.88)
            self.ui(self.step, "voice", "done")

            self.ui(self.step, "memory", "now")
            try:
                if not (self.reinstall and not self.reinstall.get("keep", True)):
                    self.restored = restore_memory()
            except Exception as e:
                log(f"couldn't bring his memory back: {e}")
            run([VENV_PY, APP / "obsidian.py", "--setup"])
            run([VENV_PY, "-c", "import startup; startup.ensure_shortcuts()"])
            log("RESULT: OK")
            if os.name == "nt":                              # only Start / Setup / Update show in the Jarvis folder
                subprocess.run(["attrib", "+h", str(APP)], creationflags=NO_WINDOW)
            self.ui(self.set_progress, 1.0)
            self.ui(self.step, "memory", "done")
            time.sleep(0.6)
            # Dec 7 (b371, owner: voice, look, capabilities and accounts come "a few steps before you add your key"):
            # Jarvis's own window does those steps on his first start, with his real voice, pop-up and Connect
            # accounts screen, and asks for the key last. (show_key stays for an older Jarvis without them.)
            self.ui(self.show_done if (APP / "first_setup.py").exists() else self.show_key)
        except Exception:
            import traceback
            log("setup window error:\n" + traceback.format_exc())
            self.ui(self.show_error, "Setup stopped", "Something went wrong.")

    # ── 3. the key, then start ─────────────────────────────────────────────────
    def show_key(self):
        if has_key():
            return self.show_done()                          # (setting up again: the key's already there)
        f = self._clear("Almost done")
        self._title(f, "Last step: your AI key", "It's what lets Jarvis think. ChatGPT, Claude, Gemini, "
                                                 "Groq, OpenRouter and others all work.")
        card = Card(f, height=px(46), pad=1)
        card.pack(fill="x", pady=(px(22), 0))
        row = tk.Frame(card.inner, bg=SURF)
        row.pack(fill="both", expand=True)
        self.seen = tk.Label(row, text="", bg=SURF, fg=ACC, font=(FONT, 9))
        self.seen.pack(side="right", padx=(0, px(14)))
        self.key = tk.StringVar()
        self.entry = tk.Entry(row, textvariable=self.key, bg=SURF, fg=TEXT, insertbackground=TEXT, relief="flat",
                              bd=0, highlightthickness=0, font=(FONT, 10), show="•")
        self.entry.pack(side="left", fill="both", expand=True, padx=(px(14), px(8)))
        self.entry.focus_set()
        self.entry.bind("<FocusIn>", lambda e: card.set_line(FAINT))
        self.entry.bind("<FocusOut>", lambda e: card.set_line(LINE))
        self.key_card = card
        self.placeholder = tk.Label(row, text="Paste your key", bg=SURF, fg=FAINT, font=(FONT, 10))
        self.placeholder.place(x=px(14), rely=0.5, anchor="w")
        self.placeholder.bind("<Button-1>", lambda e: self.entry.focus_set())

        # who's key it is, when it can't be told from how it starts (DeepSeek and Mistral keys look plain)
        self.pick_row = tk.Frame(f, bg=BG)
        self._label(self.pick_row, "Whose key is this?", DIM, 9).pack(side="left")
        self.picked = None
        self.pick_btns = {}
        for p in ("deepseek", "mistral"):
            b = Button(self.pick_row, self._pname(p), lambda p=p: self._pick(p), kind="secondary")
            b.configure(height=px(30))
            b.pack(side="left", padx=(px(10), 0))
            self.pick_btns[p] = b

        links = tk.Frame(f, bg=BG)
        links.pack(fill="x", pady=(px(10), 0))
        self.get_link = self._label(links, "Get a key", DIM, 9, cursor="hand2")
        self.get_link.pack(side="left")
        self.get_link.bind("<Button-1>", self._get_key)
        self.get_link.bind("<Enter>", lambda _: self.get_link.configure(fg=TEXT))
        self.get_link.bind("<Leave>", lambda _: self.get_link.configure(fg=DIM))
        # Nov 24 (owner: "an option to say i dont have a key like this "no key?" "continue in no ai mode"")
        self.nokey_link = self._label(links, "Continue in Keyless mode", DIM, 9, cursor="hand2")
        self.nokey_link.pack(side="right")
        self.nokey_link.bind("<Button-1>", lambda _: self.no_key())
        self.nokey_link.bind("<Enter>", lambda _: self.nokey_link.configure(fg=TEXT))
        self.nokey_link.bind("<Leave>", lambda _: self.nokey_link.configure(fg=DIM))
        self._label(links, "No key?", FAINT, 9).pack(side="right", padx=(0, px(6)))
        self.key_note = self._label(f, "", RED, 9)
        self.key_note.pack(fill="x", pady=(px(8), 0))
        self.pick_anchor = links
        bottom = self._footer(f)
        Button(bottom, "Later", self.start_jarvis, kind="ghost").pack(side="left")
        self.go = Button(bottom, "Start Jarvis", self.submit_key, enabled=False, width=px(130))
        self.go.pack(side="right")
        self.key.trace_add("write", lambda *_: self._paint_key())
        self.entry.bind("<Return>", lambda _: self.go.enabled and self.submit_key())

    def _pname(self, p):
        return self.ap.PROVIDERS[p]["name"] if self.ap else p.title()

    def _which(self):
        k = self.key.get().strip()
        if self.ap is None:
            return "claude" if k.startswith("sk-ant-") else None
        return self.ap.detect(k) or self.picked

    def _get_url(self):
        p = self._which()
        return self.ap.PROVIDERS[p]["get"] if (self.ap and p) else ""

    def _get_key(self, ev=None):
        """Nov 23: no AI is the default. With a key already pasted, its own site; otherwise a list, A to Z."""
        url = self._get_url()
        if url:
            webbrowser.open(url)
            return
        if self.ap is None:
            return
        m = tk.Menu(self, tearoff=0, bg=SURF, fg=TEXT, activebackground=SURF2,
                    activeforeground=TEXT, bd=0, font=(FONT, 9))
        for p in sorted(self.ap.ORDER, key=lambda k: self.ap.PROVIDERS[k]["name"].lower()):
            m.add_command(label=self.ap.PROVIDERS[p]["name"], command=lambda u=self.ap.PROVIDERS[p]["get"]: webbrowser.open(u))
        try:
            m.tk_popup(ev.x_root if ev else self.winfo_pointerx(), ev.y_root if ev else self.winfo_pointery())
        finally:
            m.grab_release()

    def _pick(self, p):
        self.picked = p
        for q, b in self.pick_btns.items():
            b.kind = "primary" if q == p else "secondary"
            b.draw()
        self._paint_key()

    def _paint_key(self):
        k = self.key.get().strip()
        if k:
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=px(14), rely=0.5, anchor="w")
        self.key_note.configure(text="")
        known = self.ap.detect(k) if self.ap else None
        unknown = len(k) > 20 and not known and self.ap is not None
        if unknown:
            if not self.pick_row.winfo_ismapped():
                self.pick_row.pack(fill="x", pady=(px(12), 0), after=self.key_card)
        else:
            self.pick_row.pack_forget()
            self.picked = None
            for b in self.pick_btns.values():
                b.kind = "secondary"
                b.draw()
        p = self._which()
        self.seen.configure(text=self._pname(p) if p and k else "")
        self.go.set_enabled(len(k) > 20 and bool(p))

    def submit_key(self):
        k, p = self.key.get().strip(), self._which()
        if not p:
            self.key_note.configure(text="Pick whose key this is first.")
            return
        if p == "claude" and not k.startswith("sk-ant-"):
            self.key_note.configure(text="That doesn't look like a Claude key (they start with sk-ant-).")
            return
        try:
            save_key(k, p)
        except OSError as e:
            log(f"couldn't save the key: {e}")
        log(f"key saved ({p})")
        self.start_jarvis()

    def no_key(self):
        """Start without a key, in No AI mode: only the instant commands work until a key is added."""
        if not PREVIEW:
            try:
                d = json.loads(CFG.read_text(encoding="utf-8"))
            except Exception:
                d = {}
            d.update({"no_ai": True, "os_system": "windows"})
            try:
                CFG.parent.mkdir(exist_ok=True)
                CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
            except OSError as e:
                log(f"couldn't save No AI mode: {e}")
        log("no key: starting in No AI mode")
        self.start_jarvis()

    def show_done(self):
        f = self._clear("Done")
        make_bubble(f, 220).pack(pady=(px(10), px(14)))
        head, line = (("Welcome back", "He remembers you: his memory from before is back. Say “Jarvis” to "
                                       "talk to him.") if self.restored else
                      ("Jarvis is ready", ("Start him to pick his voice and look. " if (APP / "first_setup.py").exists()
                                           else "Say “Jarvis” to talk to him. ") +
                       "He's in your Start menu and on your Desktop too."))
        tk.Label(f, text=head, bg=BG, fg=TEXT, font=(FONT_SEMI, 18)).pack()
        tk.Label(f, text=line, bg=BG, fg=DIM, font=(FONT, 10), wraplength=px(W - 110), justify="center").pack(
            pady=(px(6), 0))
        bottom = self._footer(f)
        Button(bottom, "Start Jarvis", self.start_jarvis, width=px(130)).pack(side="right")

    def start_jarvis(self):
        if PREVIEW:
            return self.root.after(200, self.root.destroy)
        log("starting Jarvis")
        try:
            subprocess.Popen([str(VENV_PYW if VENV_PYW.exists() else VENV_PY), str(APP / "main.py")], cwd=str(APP),
                             creationflags=NO_WINDOW, close_fds=True)
        except Exception as e:
            log(f"couldn't start Jarvis: {e}")
        self.root.after(400, self.root.destroy)

    # ── something went wrong ───────────────────────────────────────────────────
    def show_error(self, title, line):
        f = self._clear("Stopped")
        self._title(f, title, line)
        bottom = self._footer(f)
        Button(bottom, "Details", lambda: os.startfile(str(LOG)) if hasattr(os, "startfile") else None,
               kind="ghost").pack(side="left")
        Button(bottom, "Try again", self.retry, width=px(120)).pack(side="right")

    def retry(self):
        self.show_progress()

    # ── delete Jarvis ──────────────────────────────────────────────────────────
    def show_delete(self):
        f = self._clear("Delete")
        self._title(f, "Delete Jarvis?", "This removes Jarvis from this PC:")
        lst = tk.Frame(f, bg=BG)
        lst.pack(fill="x", pady=(px(14), 0))
        for line in ("The app and the parts it downloaded", "His shortcuts, and starting with Windows",
                     "Reminders and jobs he scheduled", "Your settings and AI key"):
            r = tk.Frame(lst, bg=BG)
            r.pack(fill="x", pady=px(4))
            self._label(r, "•", FAINT, 10).pack(side="left", padx=(px(2), px(10)))
            self._label(r, line, TEXT, 10).pack(side="left")
        self._label(f, "Save his memory for if you reinstall?", TEXT, 11, semi=True).pack(fill="x", pady=(px(22), 0))
        self.keep = None
        opts = tk.Frame(f, bg=BG)
        opts.pack(fill="x", pady=(px(10), 0))
        self.choices = {}
        for key, head, line in (("save", "Save it", "If you install him again, he remembers you."),
                                ("delete", "Delete it too", "He starts fresh if you ever come back.")):
            c = Choice(opts, head, line, lambda k=key: self._choose(k))
            col = len(self.choices)
            c.grid(row=0, column=col, sticky="ew", padx=(0, px(10)) if col == 0 else 0)
            opts.columnconfigure(col, weight=1, uniform="choice")
            self.choices[key] = c
        bottom = self._footer(f)
        Button(bottom, "Cancel", self.show_welcome, kind="ghost").pack(side="left")
        self.del_btn = Button(bottom, "Delete Jarvis", self.begin_delete, kind="danger", enabled=False,
                              width=px(140))
        self.del_btn.pack(side="right")
        self.del_note = self._label(f, "Pick one to go on.", FAINT, 9)
        self.del_note.pack(fill="x", side="bottom", pady=(0, px(16)))

    def _choose(self, key):
        self.keep = key == "save"
        for k, c in self.choices.items():
            c.set(k == key)
        self.del_btn.set_enabled(True)
        self.del_note.configure(text=(
            "His memory stays in Documents\\Jarvis Memory (no keys or sign-ins). Everything else goes to the "
            "Recycle Bin, except the downloaded parts, which are deleted for good." if self.keep else
            "His settings and memory go to the Recycle Bin. The downloaded parts are deleted for good (they're "
            "big, and Install gets them again)."))

    def begin_delete(self):
        if self.keep is None:
            return
        keep = self.keep
        f = self._clear("Deleting")
        self._title(f, "Deleting Jarvis", "This takes a minute.")
        self._steps(f, DEL_STEPS)
        threading.Thread(target=self.delete_work, args=(keep,), daemon=True).start()

    def delete_work(self, keep_memory: bool):
        if PREVIEW:
            for key, secs in (("close", 1.2), ("links", 1.0), ("files", 2.0)):
                self.ui(self.step, key, "now")
                time.sleep(secs)
                self.ui(self.step, key, "done")
            return self.ui(self.show_deleted, [], keep_memory, True)
        log(f"delete started (keep memory: {keep_memory})")
        left = []
        ext = (APP / "browser_extension").exists() and (APP / "browser_extension" / "token.js").exists()
        try:
            self.ui(self.step, "close", "now")
            stop_jarvis()
            time.sleep(1.5)                                  # (let Windows let go of his files)
            self.ui(self.step, "close", "done")

            self.ui(self.step, "links", "now")
            remove_shortcuts()
            remove_tasks()
            self.ui(self.step, "links", "done")

            self.ui(self.step, "files", "now")
            if keep_memory:
                save_memory()
            os.chdir(tempfile.gettempdir())                  # (a folder can't go while this window stands in it)
            for p in [APP / ".venv"] + speech_models():      # the big downloaded parts: for good
                _wipe(p)
            # (with the installer, his own Python is running this window, so it can't move yet: everything else
            #  goes to the Recycle Bin now, and runtime\ is removed a few seconds after the window closes)
            gone = ([p for p in ROOT.iterdir() if p.name.lower() != "runtime"] if BUNDLED else [ROOT]) \
                + ([] if keep_memory else [MEMORY])
            forget_install()
            left = recycle(gone)
            if left:
                log("still there after the Recycle Bin move: " + ", ".join(left))
            self.ui(self.step, "files", "fail" if left else "done")
        except Exception:
            import traceback
            log("delete error:\n" + traceback.format_exc())
            left = left or [str(ROOT)]
        time.sleep(0.4)
        self.ui(self.show_deleted, left, keep_memory, ext)

    def show_deleted(self, left, kept, ext):
        f = self._clear("Deleted")
        if left:
            self._title(f, "Almost all gone", "A few of his files were in use. They'll be removed a few seconds "
                                              "after you close this.")
        else:
            self._title(f, "Jarvis is deleted", "Your settings" + ("" if kept else " and his memory")
                        + " are in the Recycle Bin if you change your mind.")
        notes = []
        if kept:
            notes.append("His memory is saved in Documents\\Jarvis Memory. Install him again and he "
                         "remembers you.")
        if ext:
            notes.append("You added his browser extension: remove it from your browser's Extensions page.")
        if not BUNDLED:
            notes.append("Python stays installed, since other programs can use it.")
        box = tk.Frame(f, bg=BG)
        box.pack(fill="x", pady=(px(18), 0))
        for n in notes:
            self._label(box, n, FAINT, 9).pack(fill="x", pady=px(3))
        bottom = self._footer(f)

        def close():
            if (left or ROOT.exists()) and not PREVIEW:
                finish_later(ROOT)
            self.root.destroy()
        Button(bottom, "Close", close, kind="secondary", width=px(110)).pack(side="right")
        self.root.protocol("WM_DELETE_WINDOW", close)


def _dpi_aware() -> float:
    """Sharp text on 125% / 150% screens: tell Windows we draw at full resolution, then scale our sizes."""
    if os.name != "nt":
        return 1.0
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            return 1.0
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)   # LOGPIXELSX
        ctypes.windll.user32.ReleaseDC(0, hdc)
        return max(1.0, dpi / 96)
    except Exception:
        return 1.0


_ONE = []                                                   # (keeps the "already open" mark while this runs)


def already_open() -> bool:
    """Nov 23: a friend's log showed two setup windows working on the same folder at once. A second one now brings
    the first to the front and closes."""
    if os.name != "nt" or PREVIEW:
        return False
    try:
        k = ctypes.windll.kernel32
        h = k.CreateMutexW(None, False, "Local\\JarvisSetupWindow")
        if k.GetLastError() == 183:                          # ERROR_ALREADY_EXISTS
            w = ctypes.windll.user32.FindWindowW(None, "Jarvis setup")
            if w:
                ctypes.windll.user32.ShowWindow(w, 9)        # SW_RESTORE
                ctypes.windll.user32.SetForegroundWindow(w)
            return True
        _ONE.append(h)
    except Exception:
        pass
    return False


def main():
    if already_open():
        log("setup window already open - showed that one")
        return
    UI.s = _dpi_aware()
    if os.name == "nt":                                      # (even frame timing for the bubble; undone on exit)
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)
            import atexit
            atexit.register(lambda: ctypes.windll.winmm.timeEndPeriod(1))
        except Exception:
            pass
    root = tk.Tk()
    root.tk.call("tk", "scaling", UI.s * 96 / 72)            # (fonts follow the same scale)
    Setup(root)
    root.mainloop()


if __name__ == "__main__":
    main()
