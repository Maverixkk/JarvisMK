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

APP = Path(__file__).resolve().parent
ROOT = APP.parent
LOG = APP / "install_log.txt"
VENV_PY = APP / ".venv" / "Scripts" / "python.exe"
VENV_PYW = APP / ".venv" / "Scripts" / "pythonw.exe"
CFG = APP / "config" / "api_keys.json"
MEMORY = Path.home() / "Documents" / "Jarvis Memory"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
PREVIEW = "--preview" in sys.argv
RUNTIME = ROOT / "runtime"
BUNDLED = (RUNTIME / "python.exe").exists()
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis"
START_ON_DELETE = "--delete" in sys.argv

BG, SURF, SURF2, LINE = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
TEXT, DIM, FAINT, ACC, RED = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6", "#e0675c"
ACC_HOVER, RED_HOVER, SURF_HOVER = "#7ba6e0", "#e8786e", "#31312e"
FONT, FONT_SEMI = "Segoe UI", "Segoe UI Semibold"
W, H = 620, 600

VOICE_TIPS = (1, 2)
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

STEPS = [("ready", "Getting ready"), ("parts", "Downloading Jarvis"), ("voice", "Downloading his voice and hearing"),
         ("memory", "Making his memory"), ("updates", "Checking for updates")]
DEL_STEPS = [("close", "Closing Jarvis"), ("links", "Removing shortcuts and scheduled jobs"),
             ("files", "Removing his files")]


def log(msg: str):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%H:%M:%S] ") + msg + "\n")
    except OSError:
        pass


def run(args, on_line=None, timeout=3600) -> int:
    log("$ " + " ".join(str(a) for a in args))
    p = subprocess.Popen([str(a) for a in args], cwd=str(APP), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                         creationflags=NO_WINDOW, env=_clean_env())
    stuck = threading.Timer(timeout, p.kill)
    stuck.daemon = True
    stuck.start()
    try:
        for line in p.stdout:
            line = line.rstrip()
            if line:
                log(line)
                if "OPENSSL_Applink" in line:
                    SSL_CLASH[0] = True
                if on_line:
                    on_line(line)
        return p.wait()
    finally:
        stuck.cancel()


SSL_CLASH = [False]

KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = {"kokoro-v1.0.onnx": 300_000_000, "voices-v1.0.bin": 25_000_000}


def fetch_kokoro(state: dict):
    import urllib.request
    kdir = APP / "models" / "kokoro"
    try:
        kdir.mkdir(parents=True, exist_ok=True)
        for name, size in KOKORO_FILES.items():
            target = kdir / name
            if target.exists() and target.stat().st_size > size:
                state["got"] += target.stat().st_size
                continue
            for attempt in range(3):
                tmp = target.with_suffix(target.suffix + ".part")
                got = 0
                try:
                    req = urllib.request.Request(KOKORO_URL + name, headers={"User-Agent": "Jarvis-setup"})
                    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as fh:
                        while True:
                            chunk = r.read(1 << 20)
                            if not chunk:
                                break
                            fh.write(chunk)
                            got += len(chunk)
                            state["got"] += len(chunk)
                    if tmp.stat().st_size > size:
                        tmp.replace(target)
                        break
                    raise OSError("the download stopped early")
                except Exception as e:
                    state["got"] -= got
                    log(f"voice download {name}, try {attempt + 1}: {e}")
                    tmp.unlink(missing_ok=True)
                    time.sleep(5)
            if not (target.exists() and target.stat().st_size > size):
                state["ok"] = False
                return
        state["ok"] = True
    except Exception as e:
        log(f"voice download: {e}")
        state["ok"] = False


HEARING = r"""
import sys
from faster_whisper import download_model
for name in sys.argv[1:]:
    download_model(name)
    print("HEARD", name, flush=True)
try:
    import openwakeword.utils as u
    if hasattr(u, "download_models"):
        u.download_models(model_names=["hey_jarvis"])
except Exception as e:
    print("wake model note:", e)
"""

UPDATE_NOW = r"""
import pathlib, shutil, sys, tempfile
import update, update_channel as uc
have = update.installed_version()
gh = uc._github_latest()
if not gh or uc._ver(gh["version"]) <= uc._ver(have):
    print("UPDATE none", have); sys.exit(0)
tmp = pathlib.Path(tempfile.mkdtemp(prefix="jarvis_setup_update_"))
try:
    dest = tmp / ("Jarvis Update v%s.zip" % gh["version"])
    bad = uc._github_download(gh, dest)
    info = None if bad else update.find_update(str(dest))
    if not info:
        print("UPDATE skipped", bad or "not usable"); sys.exit(0)
    print("UPDATE installing", info["version"], flush=True)
    print(update.install(info))
    (pathlib.Path("config") / "just_updated.json").unlink(missing_ok=True)   # (a new install, not an update)
    print("UPDATE done", info["version"])
finally:
    shutil.rmtree(tmp, ignore_errors=True)
"""


PART_NAMES = {"hearing": "his hearing", "microphone": "the microphone", "voice": "his voice", "AI": "his AI",
              "screen": "seeing your screen", "web": "web search", "PC controls": "PC controls", "files": "files",
              "spotipy": "music", "ytmusicapi": "music", "playwright": "his web browser", "opencv-python": "the camera",
              "yt-dlp": "video downloads", "pyaudiowpatch": "hearing your PC's sound", "edge-tts": "his voice",
              "speechrecognition": "the microphone", "pyaudio": "the microphone", "pyttsx3": "his backup voice",
              "screen-brightness-control": "screen brightness", "pycaw": "volume control",
              "comtypes": "volume control", "pywinauto": "controlling apps", "pyautogui": "mouse and keys",
              "mss": "seeing your screen", "python-docx": "Word files", "python-pptx": "PowerPoint files",
              "openpyxl": "Excel files", "pandas": "spreadsheets", "pdfplumber": "PDF files", "pypdf2": "PDF files",
              "youtube-transcript-api": "YouTube summaries", "duckduckgo-search": "web search", "ddgs": "web search",
              "beautifulsoup4": "web pages", "pydub": "sound files", "imageio-ffmpeg": "sound files",
              "send2trash": "the Recycle Bin", "pyperclip": "the clipboard", "pygetwindow": "windows",
              "pillow": "pictures", "psutil": "PC info"}


def _clean_env() -> dict:
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("PIP_", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE",
                                        "VIRTUAL_ENV", "CONDA_", "SSLKEYLOGFILE"))}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def bundled_pip() -> Path | None:
    base = Path(sys.executable).resolve().parent
    found = sorted((base / "Lib" / "ensurepip" / "_bundled").glob("pip-*.whl"))
    return found[-1] if found else None


def ensure_pip() -> bool:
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
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


def _providers():
    sys.path.insert(0, str(APP))
    try:
        import ai_providers
        return ai_providers
    except Exception as e:
        log(f"AI key list missing ({e})")
        return None


def _read_cfg() -> dict:
    for last in (False,) * 9 + (True,):
        try:
            d = json.loads(CFG.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except FileNotFoundError:
            return {}
        except ValueError:
            shutil.copy2(CFG, CFG.with_name("api_keys.broken.json"))
            log("the settings file was damaged: kept as api_keys.broken.json")
            return {}
        except OSError:
            if last:
                raise
            time.sleep(0.2)


def _write_cfg(d: dict) -> None:
    CFG.parent.mkdir(exist_ok=True)
    tmp = CFG.with_name(f"api_keys.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d, indent=4), encoding="utf-8")
    os.replace(tmp, CFG)


def save_key(key: str, provider: str) -> None:
    if PREVIEW:
        return
    ap = _providers()
    d = _read_cfg()
    if provider == "claude" or ap is None:
        d["claude_api_key"] = key
    else:
        d[ap.PROVIDERS[provider]["key"]] = key
        d["ai_provider"] = provider
    d["os_system"] = "windows"
    _write_cfg(d)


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
    if have and not d.get("os_system"):
        d["os_system"] = "windows"
        try:
            _write_cfg(d)
        except OSError:
            pass
    return have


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
    keep = {os.getpid(), os.getppid()}
    _ps("$keep = @(" + ",".join(str(p) for p in keep) + "); $app = " + _psq(str(app or APP)) + "; "
        "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -notin $keep -and "
        "(($_.CommandLine -and $_.CommandLine.ToLower().Contains($app.ToLower())) -or "
        "($_.ExecutablePath -and $_.ExecutablePath.ToLower().StartsWith($app.ToLower()))) } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")


def remove_shortcuts(app: Path = None) -> None:
    progs = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    _ps("$app = " + _psq(str(app or APP)) + "; $ws = New-Object -ComObject WScript.Shell; "
        "foreach ($d in @([Environment]::GetFolderPath('Desktop'), " + _psq(progs) + ", " + _psq(progs / "Startup")
        + ")) { $p = Join-Path $d 'Jarvis.lnk'; if (Test-Path -LiteralPath $p) { $s = $ws.CreateShortcut($p); "
        "if (($s.TargetPath + ' ' + $s.Arguments + ' ' + $s.WorkingDirectory).ToLower().Contains($app.ToLower())) "
        "{ Remove-Item -LiteralPath $p -Force } } }")


_TASK = re.compile(r"^\\?(JarvisMKReminder_\S+|JARVIS_GameUpdater)$")


def remove_tasks() -> None:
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


def obsidian_exe() -> str:
    for p in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Obsidian" / "Obsidian.exe",
              Path(os.environ.get("LOCALAPPDATA", "")) / "Obsidian" / "Obsidian.exe",
              Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Obsidian" / "Obsidian.exe",
              Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Obsidian" / "Obsidian.exe"):
        if p.exists():
            return str(p)
    return ""


def uninstall_obsidian() -> bool:
    _ps("Get-Process -Name Obsidian -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue")
    time.sleep(1.0)
    try:
        r = subprocess.run(["winget", "uninstall", "-e", "--id", "Obsidian.Obsidian", "--silent",
                            "--accept-source-agreements"], capture_output=True, text=True, timeout=300,
                           creationflags=NO_WINDOW)
        log(f"winget uninstall Obsidian: exit {r.returncode}")
    except Exception as e:
        log(f"winget uninstall Obsidian didn't run: {e}")
    if obsidian_exe():
        un = Path(obsidian_exe()).parent / "Uninstall Obsidian.exe"
        if un.exists():
            try:
                subprocess.run([str(un), "/S"], timeout=300, creationflags=NO_WINDOW)
                log("ran Obsidian's own uninstaller")
            except Exception as e:
                log(f"Obsidian's uninstaller didn't run: {e}")
    for _ in range(60):
        if not obsidian_exe():
            log("Obsidian uninstalled")
            return True
        time.sleep(1.0)
    log("Obsidian is still installed after trying to uninstall it")
    return False


def speech_models() -> list:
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
    paths = [str(p) for p in paths if Path(p).exists()]
    if not paths:
        return []
    if os.name == "nt":
        from ctypes import wintypes

        class OP(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", ctypes.c_uint), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
        op = OP(None, 3, "\0".join(paths) + "\0\0", None, 0x40 | 0x10 | 0x04 | 0x400, False, None, None)
        r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if r:
            log(f"Recycle Bin move returned {r}")
    else:
        b = Path(tempfile.gettempdir()) / "jarvis_test_bin"
        b.mkdir(exist_ok=True)
        for p in paths:
            shutil.move(p, str(b / (Path(p).name + f".{time.time_ns()}")))
    return [p for p in paths if Path(p).exists()]


DEFAULT_CFG = {"claude_api_key": "", "start_with_windows": True, "tts_engine": "edge", "voice": "en-GB-RyanNeural"}


def _installs_in(text: str) -> list:
    here = os.path.normcase(str(ROOT.resolve()))
    found = []
    for tok in re.split(r'["\r\n]+|\s+(?=[A-Za-z]:\\)', text or ""):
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


SAVED = MEMORY / ".jarvis_saved"
_SKIP_NAMES = ("api_keys", "token", "credential", "secret", "password", "ytmusic_auth", "phone_pin", "signing_key",
               "phone_link_state", "terms_agreed", "capabilities")
_SKIP_DIRS = {"memory_index", "embed_model", "voice_training", "voice_cache", "activity_tmp", "clips", "__pycache__",
              "cache"}


def _memory_files():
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
    if os.name != "nt":
        return
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        log("removed from Installed apps")
    except OSError:
        pass


def finish_later(path: Path) -> None:
    if os.name == "nt" and path.exists():
        subprocess.Popen(f'cmd /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{path}"', creationflags=NO_WINDOW,
                         cwd=tempfile.gettempdir(), close_fds=True)


def first_tips() -> list:
    others = [i for i in range(len(TIPS)) if i not in VOICE_TIPS]
    return [1] + random.sample(others, random.choice((1, 2))) + [2]


def pick_tip(last: int, queue: list) -> int:
    if queue:
        return queue.pop(0)
    choices = [i for i in range(len(TIPS)) if i != last and not (last in VOICE_TIPS and i in VOICE_TIPS)]
    return random.choices(choices, weights=[3.0 if i in VOICE_TIPS else 1 for i in choices])[0]


class UI:
    s = 1.0


def px(v: float) -> int:
    return int(round(v * UI.s))


_SHAPES: dict = {}


def _rgb(c: str):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _mix(a, b, t):
    return a if t <= 0 else b if t >= 1 else tuple(x + (y - x) * t for x, y in zip(a, b))


def _d_rrect(x, y, x1, y1, x2, y2, r):
    cx, cy, hx, hy = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2 - r, (y2 - y1) / 2 - r
    qx, qy = abs(x - cx) - hx, abs(y - cy) - hy
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def _d_seg(x, y, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


def smooth_image(w: int, h: int, under: str, shapes, ox: float = 0, oy: float = 0):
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
    for a, b, cc, d in ((x1 + r, y1, x2 - r, y2), (x1, y1 + r, x2, y2 - r)):
        if cc > a and d > b:
            item = c.create_rectangle(a, b, cc, d, fill=fill, **kw)
            first = first or item
    if ow:
        for a, b, cc, d in ((x1 + r, y1, x2 - r, y1 + 1), (x1 + r, y2 - 1, x2 - r, y2),
                            (x1, y1 + r, x1 + 1, y2 - r), (x2 - 1, y1 + r, x2, y2 - r)):
            if cc > a and d > b:
                c.create_rectangle(a, b, cc, d, fill=outline, **kw)
    for cx, cy in ((x1, y1), (x2 - r, y1), (x1, y2 - r), (x2 - r, y2 - r)):
        img = smooth_image(r, r, under, shape, ox=cx, oy=cy)
        item = c.create_image(cx, cy, image=img, anchor="nw", tags=tag)
        first = first or item
    return first


class Button(tk.Canvas):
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

    def __init__(self, parent, height=None, pad=12, bg=BG, fill=SURF, line=LINE):
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0, height=height or 10)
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
        c.create_image(0, 0, image=smooth_image(s, s, self.pbg, shapes), anchor="nw")
        self.label.configure(fg=TEXT if self.enabled else FAINT)
        for wdg in (self, self.box, self.label):
            wdg.configure(cursor="hand2" if self.enabled else "arrow")


class Choice(tk.Canvas):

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
        n = 2 * r + 4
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
        c, r0, lw = s / 2, s / 2 - 1, max(1.0, 1.5 * UI.s)
        if self.state == "done":
            shapes = [("circle", c, c, r0, ACC, blend(ACC, BG, .4), 1),
                      ("line", [s * .29, s * .52, s * .45, s * .67, s * .72, s * .36], BG, max(2, px(2)))]
        elif self.state == "now":
            t = abs(20 - self.phase) / 20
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
            round_rect(self, 0, 0, max(h, w * self.frac), h, h / 2, ACC, under=SURF2)


class VideoBubble(tk.Canvas):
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
        self.ready = VideoBubble._ready = VideoBubble._ready or [None] * len(frames)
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
        pass

    def _moved(self, e):
        try:
            top = self.winfo_toplevel()
        except tk.TclError:
            return
        if e.widget is not top:
            return
        where = (e.x, e.y)
        if where != self._where:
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
    try:
        return VideoBubble(parent)
    except Exception as e:
        log(f"bubble video missing ({e}), drawing it instead")
        return Bubble(parent, size=size)


class Bubble(tk.Canvas):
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
        for i in range(n):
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
        self.p["radius"] = 0.82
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
        if not self.winfo_viewable():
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
        ct, st = cos(0.35), sin(0.35)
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
        dots.sort(key=lambda d: d[0])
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
        self.after(max(1, int(16 - spent)), self._tick)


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
        self.reinstall = None
        self.others = []
        self._looking = threading.Thread(target=lambda: setattr(self, "others", other_installs()), daemon=True)
        self._looking.start()
        try:
            sys.path.insert(0, str(APP))
            import terms
            self.terms = terms
        except Exception as e:
            log(f"terms text missing ({e})")
            self.terms = None
        self.ap = _providers()
        self._header()
        if START_ON_DELETE:
            self.show_delete()
        else:
            self.show_welcome()

    def _dark_title_bar(self):
        if os.name != "nt":
            return
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            on = ctypes.c_int(1)
            for attr in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), 4) == 0:
                    break
            colorref = lambda c: ctypes.c_int(int(c[5:7] + c[3:5] + c[1:3], 16))
            for attr, c in ((35, BG), (34, BG), (36, TEXT)):
                v = colorref(c)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), 4)
        except Exception:
            pass

    def _hwnd(self):
        self.root.update_idletasks()
        return ctypes.windll.user32.GetParent(self.root.winfo_id())

    def _no_title_bar(self):
        if os.name != "nt":
            return
        try:
            u, h = ctypes.windll.user32, self._hwnd()
            style = u.GetWindowLongW(h, -16)
            u.SetWindowLongW(h, -16, style & ~0x00C00000 | 0x00020000 | 0x00080000)
            u.SetWindowPos(h, 0, 0, 0, 0, 0, 0x0027)
        except Exception as e:
            log(f"title bar: {e}")

    def _drag(self, e=None):
        if os.name != "nt":
            return
        try:
            u = ctypes.windll.user32
            u.ReleaseCapture()
            u.SendMessageW(self._hwnd(), 0x00A1, 2, 0)
        except Exception:
            pass

    def _minimise(self):
        try:
            ctypes.windll.user32.ShowWindow(self._hwnd(), 6) if os.name == "nt" else self.root.iconify()
        except Exception:
            pass

    def _close(self):
        cmd = self.root.protocol("WM_DELETE_WINDOW")
        if cmd:
            self.root.tk.call(cmd)
        else:
            self.root.destroy()

    def _header(self):
        head = tk.Frame(self.root, bg=BG, height=px(52))
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Label(head, text="Jarvis", bg=BG, fg=TEXT, font=(FONT_SEMI, 13)).pack(side="left", padx=(px(22), 0))
        self.head_sub = tk.Label(head, text="Setup", bg=BG, fg=FAINT, font=(FONT, 10))
        self.head_sub.pack(side="left", padx=(px(10), 0), pady=(px(2), 0))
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
        self._looking.join(5)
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
        r = self.reinstall or {}
        src, keep = r.get("from"), r.get("keep", True)
        if src:
            if keep:
                carry_over(Path(src) / "app")
            remove_old(Path(src))
        elif not keep:
            start_fresh_here()
        if not keep:
            recycle([MEMORY])

    def begin_install(self):
        if self.terms is not None and (PREVIEW or not self.terms.agreed()):
            self.show_terms()
        else:
            self.show_progress()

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
        self._title(f, "Setting up Jarvis", "About 10 to 15 minutes. You can leave this open.")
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
        self.tip_queue = first_tips()
        self.tip_i = -1
        self._next_tip()
        self.progress = 0.0
        if getattr(self, "_worker", None) is not None and self._worker.is_alive():
            return
        self._worker = threading.Thread(target=self.work, daemon=True)
        self._worker.start()

    def set_progress(self, frac, note=None):
        self.progress = max(self.progress, min(1.0, frac))
        self.bar.set(self.progress)
        if note is not None:
            self.note.configure(text=note)

    def _fake_work(self):
        for key, secs, upto in (("ready", 3, .05), ("parts", 30, .55), ("voice", 15, .86), ("memory", 5, .92),
                                ("updates", 4, 1.0)):
            self.ui(self.step, key, "now")
            start = self.progress
            for i in range(1, 61):
                time.sleep(secs / 60)
                self.ui(self.set_progress, start + (upto - start) * i / 60)
            self.ui(self.step, key, "done")
        time.sleep(0.6)
        self.ui(self.show_key)

    def work(self):
        self.missed, self.pip_bad = [], []
        if PREVIEW:
            return self._fake_work()
        log(f"setup window started (Python {sys.version.split()[0]})")
        try:
            self.ui(self.step, "ready", "now")
            if not online():
                return self.ui(self.show_error, "No internet connection",
                               "Jarvis needs the internet to set up. Connect, then try again.")
            if self.reinstall and not self.reinstall.get("done"):
                self._do_reinstall()
                self.reinstall["done"] = True
            self.kokoro = {"got": 0, "ok": None}
            threading.Thread(target=fetch_kokoro, args=(self.kokoro,), daemon=True, name="voice-download").start()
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
                    self.ui(self.set_progress, 0.05 + 0.5 * min(1.0, seen[0] / max(30, len(reqs) * 2.2)))
            if run(PIP + ["-r", APP / "requirements.txt"], pip_line) != 0:
                log("installing together failed - one at a time")
                bad = [r for r in reqs if run(PIP + ["-q", r.split("#")[0].strip()], pip_text) != 0]
                main = [b for b in bad if re.match(r"(?i)(anthropic|pyqt6|faster.whisper|numpy|sounddevice)\b", b)]
                for _ in range(2):
                    del said[:]
                    main = [b for b in main if run(PIP + [b.split("#")[0].strip()], pip_text) != 0]
                    if not main:
                        break
                    time.sleep(5)
                if bad:
                    log("failed: " + ", ".join(bad) + (" (main: " + ", ".join(main) + ")" if main else ""))
                self.pip_bad = [b.split("#")[0].strip() for b in bad if b not in main]
                if main:
                    if not online():
                        return self.ui(self.show_error, "No internet connection",
                                       "The connection dropped. Connect, then try again.")
                    return self.ui(self.show_error, "Setup stopped", why_failed("\n".join(said)))
            self.ui(self.set_progress, 0.55)
            self.ui(self.step, "parts", "done")

            self.ui(self.step, "voice", "now")
            self.ui(self.set_progress, 0.56, "His web browser")
            run([VENV_PY, "-m", "playwright", "install", "chromium"])
            self.ui(self.set_progress, 0.6)
            try:
                gpu = subprocess.run(["nvidia-smi"], capture_output=True, creationflags=NO_WINDOW).returncode == 0
            except Exception:
                gpu = False
            if gpu:
                self.ui(self.set_progress, 0.6, "Graphics card speed-up")
                run([VENV_PY, "-m", "pip", "install", "nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.*"])
            if (APP / "self_repair.py").exists():
                self.ui(self.set_progress, 0.61, "Checking his parts installed right")
                checked = []
                run([VENV_PY, APP / "self_repair.py", "--check"], checked.append, timeout=2400)
                try:
                    res = json.loads(next(l for l in reversed(checked) if l.startswith("{")))
                    self.missed += [PART_NAMES.get(k, k) for k, v in res.items() if v == "broken"]
                except (StopIteration, ValueError):
                    pass
            for b in self.pip_bad:
                if run([VENV_PY, "-m", "pip", "install", "--disable-pip-version-check", "--timeout", "60", b]) != 0:
                    self.missed.append(PART_NAMES.get(re.split(r"[<>=!~\[ ]", b)[0].lower(), "some of his tools"))
            models =["distil-small.en", "tiny.en"] + (["small.en"] if gpu else [])
            heard = 1
            for attempt in range(3):
                self.ui(self.set_progress, 0.62, "His hearing (about 300 MB)" + ("" if not attempt else ", trying again"))
                heard = run([VENV_PY, "-c", HEARING] + models, timeout=1800)
                if heard == 0:
                    break
                log(f"the speech model didn't download (try {attempt + 1} of 3)")
                if (APP / "self_repair.py").exists():
                    run([VENV_PY, APP / "self_repair.py", "--check"], timeout=2400)
                time.sleep(3)
            if heard != 0:
                if not online():
                    return self.ui(self.show_error, "No internet connection",
                                   "His hearing didn't download. Connect, then try again.")
                return self.ui(self.show_error, "Setup stopped",
                               "His hearing didn't download. Try again; it carries on where it stopped.")
            self.ui(self.set_progress, 0.72)
            while self.kokoro["ok"] is None:
                mb = self.kokoro["got"] / 2**20
                self.ui(self.set_progress, 0.72 + 0.08 * min(1.0, mb / 340), f"His voice ({mb:.0f} of about 340 MB)")
                time.sleep(0.5)
            self.ui(self.set_progress, 0.8, "Setting up his voice")
            voiced = run([VENV_PY, APP / "install_voice.py", "--setup"], timeout=2400)
            if voiced != 0:
                log("Kokoro didn't install in setup - see install_voice_log.txt")
                self.missed.append("his natural voice")
            self.ui(self.set_progress, 0.86, "")
            self.ui(self.step, "voice", "done")

            self.ui(self.step, "memory", "now")
            try:
                if not (self.reinstall and not self.reinstall.get("keep", True)):
                    self.restored = restore_memory()
            except Exception as e:
                log(f"couldn't bring his memory back: {e}")
            run([VENV_PY, APP / "obsidian.py", "--setup"])
            run([VENV_PY, "-c", "import startup; startup.ensure_shortcuts()"])
            self.ui(self.set_progress, 0.92)
            self.ui(self.step, "memory", "done")

            self.ui(self.step, "updates", "now")
            self.ui(self.set_progress, 0.93, "Looking for a newer Jarvis")

            def upd_line(line):
                if line.startswith("UPDATE installing"):
                    self.ui(self.set_progress, 0.95, f"Installing version {line.split()[-1]}")
            run([VENV_PY, "-c", UPDATE_NOW], upd_line, timeout=1200)
            log("RESULT: OK")
            if os.name == "nt":
                subprocess.run(["attrib", "+h", str(APP)], creationflags=NO_WINDOW)
            self.ui(self.set_progress, 1.0, "")
            self.ui(self.step, "updates", "done")
            time.sleep(0.6)
            self.ui(self.show_done if (APP / "first_setup.py").exists() else self.show_key)
        except Exception:
            import traceback
            log("setup window error:\n" + traceback.format_exc())
            self.ui(self.show_error, "Setup stopped", "Something went wrong.")

    def show_key(self):
        if has_key():
            return self.show_done()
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
        url = self._get_url()
        if url:
            webbrowser.open(url)
            return
        if self.ap is None:
            return
        m = tk.Menu(self.root, tearoff=0, bg=SURF, fg=TEXT, activebackground=SURF2,
                    activeforeground=TEXT, bd=0, font=(FONT, 9))
        for p in sorted(self.ap.ORDER, key=lambda k: self.ap.PROVIDERS[k]["name"].lower()):
            m.add_command(label=self.ap.PROVIDERS[p]["name"], command=lambda u=self.ap.PROVIDERS[p]["get"]: webbrowser.open(u))
        try:
            m.tk_popup(ev.x_root if ev else self.root.winfo_pointerx(),
                       ev.y_root if ev else self.root.winfo_pointery())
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
        if not PREVIEW:
            try:
                _write_cfg({**_read_cfg(), "no_ai": True, "os_system": "windows"})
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
        missed = list(dict.fromkeys(getattr(self, "missed", [])))
        if missed:
            tk.Label(f, text="These didn't install: " + ", ".join(missed) + ". Jarvis works without them. "
                             "Run Setup again later to add them.", bg=BG, fg=RED, font=(FONT, 10),
                     wraplength=px(W - 110), justify="center").pack(pady=(px(10), 0))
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

    def show_error(self, title, line):
        f = self._clear("Stopped")
        self._title(f, title, line)
        bottom = self._footer(f)
        Button(bottom, "Details", lambda: os.startfile(str(LOG)) if hasattr(os, "startfile") else None,
               kind="ghost").pack(side="left")
        Button(bottom, "Try again", self.retry, width=px(120)).pack(side="right")

    def retry(self):
        self.show_progress()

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
        self.obsidian = None
        if PREVIEW or obsidian_exe():
            self.obsidian = Check(f, "Also uninstall Obsidian, the app that shows his memory")
            self.obsidian.pack(fill="x", pady=(px(18), 0))
            self._label(f, "Leave it if you had it before Jarvis or use it for your own notes.", FAINT, 9) \
                .pack(fill="x", padx=(px(28), 0), pady=(px(2), 0))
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
        obs = bool(self.obsidian and self.obsidian.value)
        f = self._clear("Deleting")
        self._title(f, "Deleting Jarvis", "This takes a minute.")
        steps = list(DEL_STEPS)
        if obs:
            steps.insert(2, ("obsidian", "Uninstalling Obsidian"))
        self._steps(f, steps)
        threading.Thread(target=self.delete_work, args=(keep, obs), daemon=True).start()

    def delete_work(self, keep_memory: bool, obsidian: bool = False):
        self.obsidian_left = False
        if PREVIEW:
            for key, secs in (("close", 1.2), ("links", 1.0)) + ((("obsidian", 1.5),) if obsidian else ()) \
                    + (("files", 2.0),):
                self.ui(self.step, key, "now")
                time.sleep(secs)
                self.ui(self.step, key, "done")
            return self.ui(self.show_deleted, [], keep_memory, True)
        log(f"delete started (keep memory: {keep_memory}, uninstall Obsidian: {obsidian})")
        left = []
        ext = (APP / "browser_extension").exists() and (APP / "browser_extension" / "token.js").exists()
        try:
            self.ui(self.step, "close", "now")
            stop_jarvis()
            time.sleep(1.5)
            if keep_memory:
                try:
                    save_memory()
                except Exception as e:
                    log(f"couldn't save his memory, so nothing was deleted: {e}")
                    return self.ui(self.show_not_deleted)
            self.ui(self.step, "close", "done")

            self.ui(self.step, "links", "now")
            remove_shortcuts()
            remove_tasks()
            self.ui(self.step, "links", "done")

            if obsidian:
                self.ui(self.step, "obsidian", "now")
                try:
                    gone_ok = uninstall_obsidian()
                except Exception as e:
                    log(f"Obsidian uninstall error: {e}")
                    gone_ok = False
                self.obsidian_left = not gone_ok
                self.ui(self.step, "obsidian", "done" if gone_ok else "fail")

            self.ui(self.step, "files", "now")
            os.chdir(tempfile.gettempdir())
            for p in [APP / ".venv"] + speech_models():
                _wipe(p)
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

    def show_not_deleted(self):
        f = self._clear("Delete")
        self._title(f, "Nothing was deleted", "His memory couldn't be saved to your Documents folder, so Jarvis is "
                                              "still here. Close anything using that folder, then try again.")
        bottom = self._footer(f)
        Button(bottom, "Details", lambda: os.startfile(str(LOG)) if hasattr(os, "startfile") else None,
               kind="ghost").pack(side="left")
        Button(bottom, "Back", self.show_welcome, width=px(110)).pack(side="right")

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
        if getattr(self, "obsidian_left", False):
            notes.append("Obsidian couldn't be uninstalled. You can remove it in Windows Settings, then Apps.")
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
        dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)
        ctypes.windll.user32.ReleaseDC(0, hdc)
        return max(1.0, dpi / 96)
    except Exception:
        return 1.0


_ONE = []


def already_open() -> bool:
    if os.name != "nt" or PREVIEW:
        return False
    try:
        k = ctypes.windll.kernel32
        h = k.CreateMutexW(None, False, "Local\\JarvisSetupWindow")
        if k.GetLastError() == 183:
            w = ctypes.windll.user32.FindWindowW(None, "Jarvis setup")
            if w:
                ctypes.windll.user32.ShowWindow(w, 9)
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
    if os.name == "nt":
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)
            import atexit
            atexit.register(lambda: ctypes.windll.winmm.timeEndPeriod(1))
        except Exception:
            pass
    root = tk.Tk()
    root.tk.call("tk", "scaling", UI.s * 96 / 72)
    Setup(root)
    root.mainloop()


if __name__ == "__main__":
    main()
