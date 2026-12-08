"""Jarvis's updater.

Nov 14: no console and no code on screen any more — a small window ("Updating Jarvis", three steps and a bar) does
it, started from a shortcut so nothing technical ever pops up. All the details go in app\\update_log.txt.

Updates come as a zip called "Jarvis Update ….zip". Save it in Downloads (or Desktop / Documents), then:
  • say "Jarvis, update yourself", or
  • double-click "Update Jarvis" in the Jarvis folder (you can also drag the zip onto it).

Only Jarvis's program files are replaced. Never touched: your keys and settings (config), the installed Python
parts (.venv), the voice files, logs, and his memory (that lives in Documents\\Jarvis Memory, not here).
An update only installs if it's newer than what you have, so old zips are ignored.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent                 # ...\Jarvis\app
VERSION_FILE = BASE / "VERSION.txt"
KEEP_DIRS = {".venv", "config", "__pycache__", "logs", "models", "memory_data"}
KEEP_FILES = {"mic.txt", "jarvis_log.txt", "jarvis_log_prev.txt", "jarvis_errors.txt", "install_log.txt",
              "VERSION.txt", "long_term.json", "update_log.txt"}
LOG = BASE / "update_log.txt"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _quiet(args, **kw) -> int:
    """Run a command with no window; what it prints goes in update_log.txt."""
    log("$ " + " ".join(str(a) for a in args))
    try:
        r = subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=NO_WINDOW, **kw)
    except Exception as e:
        log(f"couldn't run it: {e}")
        return 1
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    if out:
        log(out[-4000:])
    return r.returncode


def log(msg: str):
    """Every step goes in app\\update_log.txt too, so a failed update says why (Nov 8)."""
    try:
        old = LOG.read_text(encoding="utf-8")[-20000:] if LOG.exists() else ""
        LOG.write_text(old + time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n", encoding="utf-8")
    except Exception:
        pass


# ── versions ─────────────────────────────────────────────────────────────────
def _ver(text: str) -> tuple:
    try:
        return tuple(int(x) for x in text.strip().split()[0].lstrip("vV").split("."))
    except Exception:
        return (0,)


def installed_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip() or "1.0"
    except Exception:
        return "1.0"


def _places() -> list[Path]:
    home = Path.home()
    return [home / "Downloads", home / "Desktop", home / "Documents", home / "OneDrive" / "Desktop",
            home / "OneDrive" / "Documents", BASE.parent, BASE.parent.parent]


def _inspect(z: Path) -> dict | None:
    """{'zip', 'version', 'notes', 'root'} for a Jarvis update zip, else None. root = the app files inside it."""
    try:
        with zipfile.ZipFile(z) as f:
            names = f.namelist()
            packs = [n[:-len("VERSION.txt")] for n in names if n.endswith("files/VERSION.txt")]
            fulls = [n[:-len("main.py")] for n in names if n.endswith("app/main.py")]
            if packs:
                root = packs[0]
            elif fulls and fulls[0] + "claude_client.py" in names:
                root = fulls[0]
            else:
                return None
            ver = f.read(root + "VERSION.txt").decode("utf-8", "ignore").strip() if root + "VERSION.txt" in names \
                else "1.0"
            notes = ""
            for cand in (root + "CHANGES.txt", root.rsplit("files/", 1)[0] + "CHANGES.txt"):
                if cand in names:
                    notes = f.read(cand).decode("utf-8", "ignore").strip()
                    break
            return {"zip": z, "version": ver, "notes": notes, "root": root}
    except Exception:
        return None


def signed(z) -> tuple[bool, str]:
    """Nov 24: is this zip signed by the owner's Jarvis, with exactly the files that were signed? (update_channel)"""
    try:
        if str(BASE) not in sys.path:
            sys.path.insert(0, str(BASE))
        import update_channel
        return update_channel.check_zip_signature(z)
    except Exception as e:
        return False, f"the signature couldn't be checked ({str(e)[:80]})"


UNSIGNED = []                                           # zips found but refused (unsigned / changed), for the message


def find_update(path: str | None = None) -> dict | None:
    """The newest SIGNED update zip that's newer than this install (or None). Unsigned or changed ones are
    refused (listed in UNSIGNED) however they got there: nobody else can get code onto this PC this way."""
    cands = [Path(path)] if path else []
    if not cands:
        for d in _places():
            try:
                cands += [p for p in d.glob("*Jarvis*.zip") if p.is_file()]   # ("new-Jarvis Update…" too, Nov 7; Windows ignores case)
            except Exception:
                pass
    best = None
    UNSIGNED.clear()
    for z in cands:
        info = _inspect(z)
        if info and _ver(info["version"]) > _ver(installed_version()):
            ok, why = signed(z)
            if not ok:
                UNSIGNED.append((z, why))
                log(f"refused {z}: {why}")
                continue
            if not best or _ver(info["version"]) > _ver(best["version"]):
                best = info
    return best


# ── installing ───────────────────────────────────────────────────────────────
def _md5(p: Path) -> str:
    try:
        return hashlib.md5(p.read_bytes()).hexdigest()
    except Exception:
        return ""


def _stop_jarvis():
    try:
        import psutil
    except Exception:
        subprocess.run([sys.executable, str(BASE / "stop_jarvis.py")])
        return
    base = str(BASE).lower()
    # never kill ourselves — including the little launcher process that started this Python (on Windows a venv's
    # python.exe starts the real one as its child; killing that launcher killed the updater mid-update)
    me = {os.getpid()}
    try:
        for a in psutil.Process().parents():             # our own launcher(s) and window — but NOT Jarvis
            try:
                if "main.py" not in " ".join(a.cmdline()).lower():
                    me.add(a.pid)
            except psutil.Error:
                continue
    except psutil.Error:
        pass
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if p.pid in me or "python" not in (p.info["name"] or "").lower():
                continue
            cmd = " ".join(p.info["cmdline"] or []).lower()
            if base in cmd and ("main.py" in cmd or "clip_service" in cmd):
                for c in p.children(recursive=True):
                    if c.pid not in me:
                        c.kill()
                p.kill()
        except psutil.Error:
            continue


def install(info: dict, step=None) -> str:
    """step(name, fraction): progress for the window ("close", "install", "start")."""
    step = step or (lambda *a: None)
    ok, why = signed(info["zip"])                        # (checked again right before installing)
    if not ok:
        log(f"NOT installed {info['zip']}: {why}")
        raise PermissionError(f"That update wasn't installed: {why}.")
    tmp = Path(tempfile.mkdtemp(prefix="jarvis_update_"))
    with zipfile.ZipFile(info["zip"]) as f:
        for m in f.infolist():                              # never write outside the temp folder
            if ".." in Path(m.filename).parts or m.filename.startswith(("/", "\\")):
                continue
            f.extract(m, tmp)
    src = tmp / info["root"] if info["root"] else tmp
    old_req = _md5(BASE / "requirements.txt")
    step("close", 0.1)
    log(f"installing {info['version']} from {info['zip']} - stopping Jarvis")
    _stop_jarvis()
    log("Jarvis stopped, copying files")
    time.sleep(2)
    step("install", 0.3)
    copied, added = 0, 0
    files = [f for f in src.rglob("*") if f.is_file()]
    for i, f in enumerate(files):
        step("install", 0.3 + 0.4 * i / max(1, len(files)))
        rel = f.relative_to(src)
        if f.is_dir():
            continue
        if rel.parts[0] in KEEP_DIRS and not (rel.parts[0] == "config" and rel.name == "__init__.py"):
            continue
        if rel.name in KEEP_FILES or rel.name in ("CHANGES.txt", "_after_update.py"):
            continue
        dest = BASE / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if _md5(dest) != _md5(f):
            added += 0 if dest.exists() else 1
            for _ in range(5):
                try:
                    shutil.copy2(f, dest)
                    break
                except PermissionError:
                    time.sleep(1)
            copied += 1
    py = BASE / ".venv" / "Scripts" / "python.exe"
    step("install", 0.72)
    if _md5(BASE / "requirements.txt") != old_req and py.exists():
        log("new parts to install")
        if _quiet([py, "-m", "pip", "install", "-r", BASE / "requirements.txt", "--disable-pip-version-check"]) != 0:
            # one package failing used to stop ALL the new ones (Nov 8): one at a time
            log("some packages didn't install together - trying them one at a time")
            for line in (BASE / "requirements.txt").read_text(encoding="utf-8").splitlines():
                pkg = line.split("#")[0].strip()
                if pkg:
                    _quiet([py, "-m", "pip", "install", "-q", pkg])
    step("install", 0.88)
    hook = src / "_after_update.py"
    if hook.exists():
        log("running the after-update step")
        _quiet([py if py.exists() else sys.executable, hook], cwd=str(BASE))
    old_version = installed_version()
    VERSION_FILE.write_text(info["version"], encoding="utf-8")
    try:                                                # so he can say how the update felt, next time he starts
        import json
        (BASE / "config").mkdir(exist_ok=True)
        (BASE / "config" / "just_updated.json").write_text(json.dumps(
            {"from": old_version, "to": info["version"], "changed": copied, "new": added, "at": time.time()}),
            encoding="utf-8")
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)
    _refresh_root_bat()
    return f"Updated to version {info['version']} ({copied} file(s)). Your keys, settings and memory were kept."


_UPDATE_BAT = """@echo off
rem Installs a "Jarvis Update" zip from Downloads / Desktop / Documents (or one dragged onto this file).
rem Keeps your keys, settings and memory.
cd /d "%~dp0app"
if not exist ".venv\\Scripts\\python.exe" (
  echo Jarvis isn't set up yet - double-click "Setup Jarvis" first.
  pause
  exit /b
)
".venv\\Scripts\\python.exe" -c "import tkinter" >nul 2>nul
if not errorlevel 1 if exist ".venv\\Scripts\\pythonw.exe" (
  start "" ".venv\\Scripts\\pythonw.exe" "%~dp0app\\update.py" --window %*
  exit /b 0
)
".venv\\Scripts\\python.exe" "%~dp0app\\update.py" %*
"""


def _refresh_root_bat():
    """The "Update Jarvis" file in the Jarvis folder (outside app\\, so updates don't replace it by themselves):
    keep it on the window version too (Nov 14)."""
    bat = BASE.parent / "Update Jarvis.bat"
    try:
        if bat.exists() and "--window" not in bat.read_text(encoding="utf-8", errors="ignore"):
            bat.write_bytes(_UPDATE_BAT.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))
            log("Update Jarvis.bat now opens the update window")
    except OSError as e:
        log(f"couldn't refresh Update Jarvis.bat: {e}")


def start_jarvis():
    pyw = BASE / ".venv" / "Scripts" / "pythonw.exe"
    subprocess.Popen([str(pyw if pyw.exists() else sys.executable), str(BASE / "main.py")], cwd=str(BASE),
                     close_fds=True)


def _launch_window() -> bool:
    """Nov 14: the update window without any console. A shortcut (app\\Update window.lnk) points at Jarvis's own
    pythonw.exe with update.py --window; Explorer opens it, so — like the old .bat — the updater isn't Jarvis's
    child and nothing that happens to Jarvis can stop it. False = use the old way."""
    pyw = BASE / ".venv" / "Scripts" / "pythonw.exe"
    if not pyw.exists():
        return False
    lnk = BASE / "Update window.lnk"
    try:
        if not lnk.exists():
            ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}'); $s.TargetPath = '{t}'; "
                  "$s.Arguments = '\"{u}\" --window'; $s.WorkingDirectory = '{w}'; $s.Save()").format(
                lnk=str(lnk).replace("'", "''"), t=str(pyw).replace("'", "''"),
                u=str(BASE / "update.py").replace("'", "''"), w=str(BASE).replace("'", "''"))
            _quiet(["powershell", "-NoProfile", "-Command", ps], timeout=30)
        if not lnk.exists():
            return False
        windir = os.environ.get("WINDIR", r"C:\Windows")
        subprocess.Popen([os.path.join(windir, "explorer.exe"), str(lnk)], close_fds=True)
        log("opened the update window (shortcut via Explorer)")
        return True
    except Exception as e:
        log(f"update window shortcut failed: {e}")
        return False


def launch_updater(path: str | None = None):
    """Start the updater in its own window (Jarvis calls this; the updater stops and restarts him).

    Nov 8 ("he says updating then closes but never reopens or updates" - while double-clicking "Update Jarvis"
    worked): started from inside Jarvis, the updater went down with him when it closed him. Now Explorer starts
    "Update Jarvis.bat", the same as a double-click, so the updater has nothing to do with Jarvis's processes.
    Fallbacks: open it from here, then start Python directly. Every step goes in app\\update_log.txt."""
    log("Jarvis asked for the update" + (f": {path}" if path else ""))
    if sys.platform == "win32" and _launch_window():
        return True
    bat = BASE.parent / "Update Jarvis.bat"
    if bat.exists() and sys.platform == "win32":
        # Explorer runs it, so the updater isn't Jarvis's child at all - nothing that happens to Jarvis can stop it.
        # (It finds the newest update zip by itself.)
        try:
            windir = os.environ.get("WINDIR", r"C:\Windows")
            subprocess.Popen([os.path.join(windir, "explorer.exe"), str(bat)], close_fds=True)
            log("handed Update Jarvis.bat to Explorer")
            return True
        except Exception as e:
            log(f"couldn't hand it to Explorer: {e}")
    if bat.exists() and hasattr(os, "startfile"):
        try:
            os.startfile(str(bat), "open", "--auto" + (f' "{path}"' if path else ""), str(BASE.parent))
            log("started Update Jarvis.bat (like a double-click)")
            return True
        except Exception as e:                          # (an old Python without startfile arguments, etc.)
            log(f"couldn't start Update Jarvis.bat: {e}")
    py = BASE / ".venv" / "Scripts" / "python.exe"
    args = [str(py if py.exists() else sys.executable), str(BASE / "update.py"), "--auto"] + ([path] if path else [])
    NEW_CONSOLE, NEW_GROUP, BREAKAWAY = 0x00000010, 0x00000200, 0x01000000
    for flags in (NEW_CONSOLE | NEW_GROUP | BREAKAWAY, NEW_CONSOLE | NEW_GROUP):
        try:
            subprocess.Popen(args, cwd=str(BASE), creationflags=flags, close_fds=True)
            log(f"started the updater directly (flags {flags:#x})")
            return True
        except OSError as e:                             # (breaking away isn't allowed in every setup)
            log(f"direct start failed (flags {flags:#x}): {e}")
            continue
    cmd = 'start "Jarvis update" ' + " ".join(f'"{a}"' for a in args)
    subprocess.Popen(f"cmd /c {cmd}", cwd=str(BASE), creationflags=0x08000000, close_fds=True)
    log("started the updater through cmd start")
    return True


# ── what Jarvis can do ───────────────────────────────────────────────────────
def update_jarvis(action: str = "check", **_) -> str:
    info = find_update()
    if not info and UNSIGNED:
        z, why = UNSIGNED[0]
        return (f"I found {Path(z).name}, but {why}, so I won't install it. Updates only install when they're "
                f"signed by whoever looks after me.")
    if not info:
        return (f"No update found — I'm on version {installed_version()}. If you were sent an update, save the "
                f"'Jarvis Update' zip in your Downloads folder and ask again.")
    if (action or "check").lower() in ("install", "update", "apply", "yes"):
        launch_updater(str(info["zip"]))
        return f"Installing version {info['version']} now. I'll be back in a few seconds."
    notes = f" What's new: {info['notes'][:400].rstrip('. ')}." if info["notes"] else ""
    return (f"There's an update: version {info['version']} (I'm on {installed_version()}).{notes} "
            f"Want me to install it?")


TOOLS = {"update_jarvis": update_jarvis}
DECLARATIONS = [{
    "name": "update_jarvis",
    "description": ("Check for / install an update to yourself (Jarvis). The update is a 'Jarvis Update' zip the "
                    "user was sent and saved in Downloads/Desktop/Documents. 'update yourself', 'is there an update', "
                    "'install the update'. action 'check' (default) says if one is there and what's new; 'install' "
                    "installs it (you restart by yourself; their keys, settings and memory are kept). If they "
                    "directly asked you to update, use install."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "check | install"}}, "required": []},
}]


# ── the update window (Nov 14): no console, no code ─────────────────────────
def run_window(arg: str | None = None):
    import threading
    import tkinter as tk
    BG, LINE, TEXT, DIM, FAINT, ACC = "#161615", "#2e2e2b", "#e9e7e2", "#a3a098", "#6f6d67", "#d8a650"
    FONT = "Segoe UI"
    root = tk.Tk()
    root.title("Jarvis update")
    root.configure(bg=BG)
    root.geometry("440x250")
    root.resizable(False, False)
    frame = [None]
    state = {"p": 0.0}

    def clear():
        if frame[0]:
            frame[0].destroy()
        frame[0] = tk.Frame(root, bg=BG)
        frame[0].pack(fill="both", expand=True, padx=28, pady=24)
        return frame[0]

    def label(parent, text, color=TEXT, size=10, weight="normal"):
        return tk.Label(parent, text=text, bg=BG, fg=color, font=(FONT, size, weight), anchor="w", justify="left")

    def button(parent, text, cmd, main=False):
        b = tk.Label(parent, text=text, font=(FONT, 10, "bold" if main else "normal"), padx=18 if main else 0, pady=7,
                     bg=ACC if main else BG, fg=BG if main else DIM, cursor="hand2")
        b.bind("<Button-1>", lambda e: cmd())
        if not main:
            b.bind("<Enter>", lambda e: b.configure(fg=TEXT))
            b.bind("<Leave>", lambda e: b.configure(fg=DIM))
        return b

    def ui(fn, *a):
        root.after(0, lambda: fn(*a))

    def finished(title, line, close_after=0, details=False):
        f = clear()
        label(f, title, TEXT, 13, "bold").pack(fill="x")
        label(f, line, DIM, 10).pack(fill="x", pady=(6, 0))
        bottom = tk.Frame(f, bg=BG)
        bottom.pack(fill="x", side="bottom")
        if details:
            button(bottom, "Details", lambda: os.startfile(str(LOG)) if hasattr(os, "startfile") else None
                   ).pack(side="left")
        button(bottom, "Close", root.destroy, main=not close_after).pack(side="right")
        if close_after:
            root.after(close_after, root.destroy)

    info = find_update(arg)
    log(f"update window started (pid {os.getpid()}), installed {installed_version()}")
    if not info and UNSIGNED:
        finished("Update not installed", f"{Path(UNSIGNED[0][0]).name}: {UNSIGNED[0][1]}. Only updates signed by "
                 "whoever looks after Jarvis are installed.")
        root.mainloop()
        return
    if not info:
        finished("Jarvis is up to date", f"Version {installed_version()}.")
        root.mainloop()
        return
    f = clear()
    label(f, "Updating Jarvis", TEXT, 13, "bold").pack(fill="x")
    label(f, f"Version {info['version']}. Your settings and memory are kept.", FAINT, 9).pack(fill="x", pady=(4, 18))
    rows = {}
    for key, name in (("close", "Closing Jarvis"), ("install", "Installing the update"), ("start", "Starting Jarvis")):
        r = tk.Frame(f, bg=BG)
        r.pack(fill="x", pady=4)
        n = label(r, name, FAINT, 10)
        n.pack(side="left")
        d = label(r, "", FAINT, 9)
        d.pack(side="right")
        rows[key] = (n, d)
    bar = tk.Canvas(f, height=2, bg=LINE, highlightthickness=0, bd=0)
    bar.pack(fill="x", side="bottom")
    fill = bar.create_rectangle(0, 0, 0, 2, fill=ACC, width=0)
    order = ["close", "install", "start"]

    def show(key, frac):
        i = order.index(key)
        for k in order[:i]:
            rows[k][0].configure(fg=DIM)
            rows[k][1].configure(text="Done")
        rows[key][0].configure(fg=TEXT)
        state["p"] = max(state["p"], frac)
        bar.coords(fill, 0, 0, int((bar.winfo_width() or 380) * state["p"]), 2)

    def work():
        try:
            install(info, lambda k, p: ui(show, k, p))
            log(f"updated to {info['version']}")
            ok = True
        except Exception:
            import traceback
            log("the update failed:\n" + traceback.format_exc())
            ok = False
        ui(show, "start", 0.95)
        try:
            start_jarvis()
            log("started Jarvis again")
        except Exception as e:
            log(f"couldn't start Jarvis again: {e}")
            return ui(finished, "Jarvis didn't start", "Open him from the Jarvis shortcut on your Desktop.", 0, True)
        time.sleep(1.2)
        if ok:
            ui(show, "start", 1.0)
            ui(finished, "Jarvis is updated", f"Version {info['version']}. He's starting now.", 3500)
        else:
            ui(finished, "Update didn't finish", "Nothing was lost. Jarvis is starting again as he was.", 0, True)

    threading.Thread(target=work, daemon=True).start()
    root.mainloop()


if __name__ == "__main__":
    if "--window" in sys.argv:
        try:
            run_window(next((a for a in sys.argv[1:] if not a.startswith("--")), None))
            sys.exit(0)
        except ImportError as e:                         # (no tkinter on this Python: the old text way)
            log(f"no update window possible ({e}) - text mode")
    auto = "--auto" in sys.argv or "--window" in sys.argv
    arg = next((a for a in sys.argv[1:] if not a.startswith("--")), None)
    print(f"Jarvis updater — installed version {installed_version()}")
    log(f"updater started (pid {os.getpid()}), installed {installed_version()}, args {sys.argv[1:]}")
    info = find_update(arg)
    if not info:
        log("no newer update found")
        print("No newer update found. Save the 'Jarvis Update' zip in your Downloads folder and run this again.")
        if not auto:
            input("Press Enter to close…")
        else:
            time.sleep(6)
        sys.exit(0)
    print(f"Found version {info['version']}: {info['zip']}")
    if info["notes"]:
        print("\nWhat's new:\n" + info["notes"] + "\n")
    try:
        r = install(info)
        log(r)
        print(r)
    except Exception as e:
        import traceback
        log("the update failed:\n" + traceback.format_exc())
        print(f"The update failed: {e}\nNothing important was lost — Jarvis is starting again as he was.")
    print("Starting Jarvis…")
    try:
        start_jarvis()
        log("started Jarvis again")
    except Exception as e:
        log(f"couldn't start Jarvis again: {e}")
        print(f"I couldn't start Jarvis again ({e}) - double-click Start Jarvis.")
        time.sleep(15)
    time.sleep(4)
