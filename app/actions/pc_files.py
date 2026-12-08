"""Files on this PC: find files, run installers you've downloaded, and Jarvis's protocols
(barn door = lock the PC, coding session = Claude + Roblox Studio + Roblox).
"""
import ctypes
import datetime
import os
import re
import subprocess
import time
from pathlib import Path

import psutil

HOME = Path.home()
PLACES = {
    "downloads": [HOME / "Downloads"], "desktop": [HOME / "Desktop", HOME / "OneDrive" / "Desktop"],
    "documents": [HOME / "Documents", HOME / "OneDrive" / "Documents"], "pictures": [HOME / "Pictures"],
    "videos": [HOME / "Videos"], "music": [HOME / "Music"],
}
INSTALLER_EXT = {".exe", ".msi", ".msix", ".appinstaller"}
_INSTALL_WORDS = ("install", "setup", "launcher", "bootstrap")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (s or "").lower())
            if w not in {"the", "a", "an", "my", "app", "file", "files", "for", "of", "and", "installer", "setup",
                         "download", "install"}]


def _walk(roots, max_depth=4, limit=20000):
    n = 0
    for root in roots:
        if not root.exists():
            continue
        base = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root):
            depth = len(Path(dirpath).parts) - base
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("node_modules", "__pycache__",
                                                                                      "AppData", "$RECYCLE.BIN")]
            if depth >= max_depth:
                dirnames[:] = []
            for f in filenames:
                n += 1
                if n > limit:
                    return
                yield Path(dirpath) / f


def _when(ts: float) -> str:
    d = datetime.datetime.fromtimestamp(ts)
    days = (datetime.datetime.now() - d).days
    return "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago" if days < 30 else d.strftime("%b %d %Y")


_TYPES = {"html", "htm", "pdf", "txt", "docx", "doc", "png", "jpg", "jpeg", "gif", "mp4", "mp3", "zip", "exe", "json",
          "csv", "xlsx", "pptx", "md", "py", "rbxl", "rbxm", "blend", "wav", "mov", "webp"}


def _close_files(words: list, roots, exts=None, limit: int = 8) -> list:
    """Nothing matched every word: files matching the most of them (a file type said aloud, like "HTML", must match
    the ending). [(mtime, path)], best first."""
    types = {w for w in words if w in _TYPES}
    names = [w for w in words if w not in _TYPES and len(w) >= 3]
    if not names:
        return []
    scored = []
    for f in _walk(roots):
        if exts and f.suffix.lower() not in exts:
            continue
        if types and f.suffix.lower().lstrip(".") not in types | ({"htm", "html"} if types & {"htm", "html"} else set()):
            continue
        n = _norm(f.stem)
        score = sum(1 for w in names if w in n)
        if score:
            try:
                scored.append((score, f.stat().st_mtime, f))
            except OSError:
                continue
    scored.sort(key=lambda s: (-s[0], -s[1]))
    return [(m, f) for _s, m, f in scored[:limit]]


def find_files(query: str = "", where: str = "all", kind: str = "", **_):
    """Search file names in the user's folders (Downloads, Desktop, Documents, Pictures, Videos, Music)."""
    words = _words(query)
    roots = PLACES.get(where.lower(), [p for ps in PLACES.values() for p in ps]) if where else \
        [p for ps in PLACES.values() for p in ps]
    exts = {"installer": INSTALLER_EXT, "image": {".png", ".jpg", ".jpeg", ".gif", ".webp"},
            "video": {".mp4", ".mov", ".mkv", ".webm"}, "document": {".pdf", ".docx", ".txt", ".md", ".xlsx", ".pptx"},
            "audio": {".mp3", ".wav", ".m4a", ".flac"}}.get(kind.lower(), None)
    hits = []
    for f in _walk(roots):
        name = f.name.lower()
        if exts and f.suffix.lower() not in exts:
            continue
        if words and not all(w in _norm(name) for w in words):
            continue
        try:
            st = f.stat()
        except OSError:
            continue
        hits.append((st.st_mtime, f, st.st_size))
    if not hits:
        close = _close_files(words, roots, exts)
        miss = f"No files matching '{query}'" + (f" in {where}." if where and where != "all" else ".")
        if close:                                          # Dec 4 (b340): "Bug Reports HTML" was "Jarvis Reports.html"
            return (miss + " Close ones (some of the words, newest first) — offer these instead of asking for the "
                    "exact name:\n" + "\n".join(f"{f}  ({_when(m)})" for m, f in close))
        return miss
    hits.sort(key=lambda h: -h[0])
    lines = [f"{f}  ({size / 2**20:.1f} MB, {_when(m)})" for m, f, size in hits[:15]]
    return f"{len(hits)} match(es), newest first:\n" + "\n".join(lines)


def _find_installer(app: str):
    """Best installer in Downloads/Desktop for an app, e.g. 'roblox studio' -> RobloxStudioInstaller.exe."""
    words = _words(app)
    if not words:
        return None
    want_studio = "studio" in words
    cands = []
    for f in _walk(PLACES["downloads"] + PLACES["desktop"], max_depth=2):
        if f.suffix.lower() not in INSTALLER_EXT:
            continue
        n = _norm(f.stem)
        if not all(w in n for w in words if w != "player"):
            continue
        if "roblox" in words and want_studio != ("studio" in n):     # Player vs Studio installers
            continue
        try:
            mtime = f.stat().st_mtime
        except OSError:
            continue
        score = (2 if any(k in n for k in _INSTALL_WORDS) else 0) + (1 if "player" in n and "player" in words else 0)
        cands.append((score, mtime, f))
    if not cands:
        return None
    cands.sort(key=lambda c: (-c[0], -c[1]))
    return cands[0][2]


def run_installer(app: str = "", **_):
    """Run the installer for an app from the user's Downloads (or Desktop)."""
    f = _find_installer(app)
    if not f:
        # say WHY plainly: is the app itself on the PC at all? (the old message made it sound like an installer problem)
        installed = False
        try:
            from actions import direct_control as dc
            if not dc._start_apps:
                dc.index_apps()
            installed = any(app.lower() in n for n in dc._start_apps)
        except Exception:
            pass
        if installed:
            return (f"There's no {app} installer in your Downloads, but {app} itself is installed — I can open it the "
                    f"normal way instead.")
        return (f"{app} isn't installed on this PC, and there's no installer for it in your Downloads. Download the "
                f"installer from its website and I'll run it.")
    t0 = time.time()
    try:
        os.startfile(str(f))            # same as double-clicking it (Windows asks if it needs admin)
    except OSError as e:
        return f"Couldn't run {f.name}: {e}"
    stem = _norm(f.stem)[:12]
    for _ in range(16):
        time.sleep(0.25)
        for p in psutil.process_iter(["name", "create_time"]):
            try:
                if (p.info["create_time"] or 0) >= t0 - 1 and (_norm(p.info["name"])[:12] == stem or
                                                             stem[:6] in _norm(p.info["name"])):
                    return f"Running {f.name} from {f.parent.name}."
            except psutil.Error:
                continue
    # Could be waiting at the admin (UAC) prompt, which hides the process from us.
    return f"Started {f.name} from {f.parent.name} (if Windows asks for permission, click Yes)."


def _running(*names) -> bool:
    want = [_norm(n) for n in names]
    for p in psutil.process_iter(["name"]):
        try:
            if any(w in _norm(p.info["name"]) for w in want):
                return True
        except psutil.Error:
            continue
    return False


# ── protocols ────────────────────────────────────────────────────────────────
# Background apps (tray) that barn door also quits — they keep running when their window closes.
QUIT_TOO = ["discord", "spotify", "epicgameslauncher", "steam", "steamwebhelper", "eadesktop", "battle.net",
            "riotclientservices", "riotclientux", "medal", "overwolf", "modrinth app", "opera", "opera_gx_splash",
            "chrome", "msedge", "firefox", "brave", "teams", "ms-teams", "slack", "zoom", "obs64", "whatsapp",
            "telegram", "vlc", "notepad", "code", "robloxplayerbeta", "robloxstudiobeta", "minecraft",
            "javaw", "nvidia app", "geforce experience"]
# Never closed: Jarvis, the Claude app, and Windows itself.
_KEEP = {"claude", "python", "pythonw", "py", "explorer", "dwm", "csrss", "winlogon", "lockapp", "searchhost",
         "startmenuexperiencehost", "shellexperiencehost", "textinputhost", "nvidia overlay", "nvcontainer",
         "systemsettings", "securityhealthsystray", "ctfmon", "widgets", "gamebar", "rtkauduservice64"}
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
                  "Windows.UI.Core.CoreWindow"}


def _visible_windows():
    """(hwnd, pid, title, class) for normal app windows on the taskbar."""
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):      # GW_OWNER: skip dialogs/popups
            return True
        if user32.GetWindowLongW(hwnd, -20) & 0x80:                            # WS_EX_TOOLWINDOW
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        title = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, title, n + 1)
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        out.append((hwnd, pid.value, title.value, cls.value))
        return True
    user32.EnumWindows(cb, 0)
    return out


def _proc_name(pid) -> str:
    try:
        return psutil.Process(pid).name().lower().removesuffix(".exe")
    except psutil.Error:
        return ""


def barn_door_protocol(**_):
    """Lock the PC (same as Windows+L)."""
    ok = ctypes.windll.user32.LockWorkStation()
    return "Barn door protocol engaged. PC locked." if ok else "Windows refused to lock the PC."


# Apps that hold no unsaved work (or restore it themselves): fine to force-close if they ignore the request.
_SAFE_TO_FORCE = {"discord", "spotify", "steam", "steamwebhelper", "epicgameslauncher", "eadesktop", "battle.net",
                  "riotclientservices", "riotclientux", "medal", "overwolf", "modrinth app", "opera",
                  "opera_gx_splash", "chrome", "msedge", "firefox", "brave", "teams", "ms-teams", "slack", "zoom",
                  "whatsapp", "telegram", "vlc", "robloxplayerbeta", "minecraft", "javaw", "nvidia app",
                  "geforce experience", "wallpaper64", "webwallpaper64", "upc", "ubisoftconnect", "uplay",
                  "malwarebytes", "mbamtray", "wemod", "lghub", "icue", "voicemod", "corsair", "steelseriesgg"}


def steel_door_protocol(lock: bool = True, spare=(), **_):
    """Close every app, then lock the PC. Apps that might hold unsaved work (documents, editors, Roblox
    Studio, Blender, OBS…) are only ASKED to close — if one is waiting on a 'save changes?' prompt it's
    left open behind the lock, so nothing is ever lost. Jarvis and the Claude app stay running."""
    try:
        import workspace
        workspace.snapshot_now("steel door")
    except Exception:
        pass
    me = {os.getpid()}
    try:
        me |= {p.pid for p in psutil.Process().parents()}
    except psutil.Error:
        pass
    WM_CLOSE = 0x0010
    asked = set()
    for hwnd, pid, title, cls in _visible_windows():
        name = _proc_name(pid)
        if pid in me or cls in _SHELL_CLASSES or (name in _KEEP and cls != "CabinetWClass") or name in spare:
            continue                                       # (File Explorer folder windows DO get closed)
        ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        if name:
            asked.add(name)
    # background / tray apps (Discord, Spotify, launchers…) don't close from their window: quit them
    steam = False
    for p in psutil.process_iter(["name"]):
        try:
            n = (p.info["name"] or "").lower().removesuffix(".exe")
            if p.pid in me or n in spare:
                continue
            if n == "steam":
                steam = True
            elif n in _SAFE_TO_FORCE:
                p.terminate()
                asked.add(n)
        except psutil.Error:
            continue
    if steam:
        try:
            os.startfile("steam://exit")                  # Steam's own clean shutdown
            asked.add("steam")
        except OSError:
            pass
    time.sleep(5)
    # still running: force only the safe ones and games; leave anything that may have unsaved work
    for p in psutil.process_iter(["name", "exe"]):
        try:
            n = (p.info["name"] or "").lower().removesuffix(".exe")
            exe = (p.info["exe"] or "").lower()
            if p.pid in me or n in _KEEP or n in spare:
                continue
            if n in _SAFE_TO_FORCE or "\\steamapps\\common\\" in exe or "\\epic games\\" in exe:
                p.kill()
        except psutil.Error:
            continue
    left = sorted({_proc_name(pid) for hwnd, pid, title, cls in _visible_windows()
                   if pid not in me and cls not in _SHELL_CLASSES and _proc_name(pid) not in _KEEP
                   and _proc_name(pid) not in spare} - {""})
    if not lock:
        return f"closed {len(asked - set(left))} app(s)" + (f"; left open (probably asking to save something): "
                                                           f"{', '.join(left)}" if left else "")
    ok = ctypes.windll.user32.LockWorkStation()
    msg = f"Steel door protocol complete: closed {len(asked - set(left))} app(s)"
    if left:
        msg += f"; left open (probably asking to save something): {', '.join(left)}"
    return msg + (". PC locked." if ok else ". Windows refused to lock the PC.")


# ── intruder protocol ──────────────────────────────────────────────────────────
_MB = {"malwarebytes", "mbamtray", "mbam", "mbamservice"}


def _tell(text: str):
    """Report to the user: a DM on their phone (if linked) and a spoken notice when he can speak."""
    print(f"[Intruder] {text}")
    try:
        import phone_link
        if phone_link.configured():
            phone_link.send_to_phone(action="message", text=text)
    except Exception as e:
        print(f"[Intruder] phone message failed: {e}")
    try:
        import voice_io
        if voice_io.on_notice:
            voice_io.on_notice(text)
    except Exception:
        pass


def _start_mb_scan() -> tuple[bool, str]:
    from actions import app_control, direct_control as dc
    opened = dc.open_app(app_name="Malwarebytes")
    r = app_control.app_control(action="press", app="Malwarebytes", target="Scan", wait=30)
    print(f"[Intruder] {opened} {r}")
    if r.startswith("Pressed"):
        return True, "Malwarebytes scan started"
    return False, f"couldn't start the Malwarebytes scan ({r[:120]})"


def _mb_screen():
    """[(name, control type, enabled, element)] of Malwarebytes' window right now (buttons + text)."""
    from actions import app_control as ac
    hwnd = ac._find_window("Malwarebytes")
    if not hwnd:
        return []
    return ac._controls(hwnd, ac.PRESSABLE + [50020])


def _watch_mb_scan(limit_min: int = 120):
    """Wait for the scan to finish; press Quarantine if it found anything. Reports the outcome."""
    from actions import app_control as ac
    start = time.time()
    time.sleep(45)                                         # (the scan screen takes a moment to appear)
    last_dump = 0.0
    while time.time() - start < limit_min * 60:
        try:
            items = _mb_screen()
            texts = " | ".join(n for n, *_ in items)
            low = texts.lower()
            if time.time() - last_dump > 600:              # what the window shows (for fixing this if needed)
                print(f"[Intruder] Malwarebytes shows: {texts[:600]}")
                last_dump = time.time()
            m = re.search(r"(\d+)\s+(?:threats?|items?|detections?)\s+(?:found|detected|identified)", low)
            quarantine = next((it for it in items if it[1] == 50000 and it[2] and
                               re.fullmatch(r"quarantine(?:\s+(?:selected|all|items?|\d+\s+items?))?",
                                            it[0].strip().lower())), None)
            if quarantine:
                time.sleep(3)
                how = ac._activate(quarantine[3], ac._uia()[1])
                time.sleep(15)
                after = " | ".join(n for n, *_ in _mb_screen()).lower()
                n = f"{m.group(1)} " if m else ""
                msg = (f"Intruder protocol: Malwarebytes found {n}threat(s) and I pressed Quarantine"
                       + ("" if how else " (it may not have registered; check Malwarebytes)") + ".")
                if re.search(r"restart|reboot", after):
                    msg += " It wants a restart to finish cleaning up."
                _tell(msg)
                return
            if re.search(r"no (?:threats?|malicious items|malware)(?: were)? (?:found|detected)|"
                         r"0 threats? (?:found|detected)|you're all clear|all clear", low):
                _tell("Intruder protocol: the Malwarebytes scan finished. No threats found.")
                return
        except Exception as e:
            print(f"[Intruder] watching the scan: {e}")
        time.sleep(15)
    _tell(f"Intruder protocol: the Malwarebytes scan hasn't finished after {limit_min} minutes. Check it when "
          f"you're back.")


def _intruder_run():
    import virus_scan
    if not virus_scan.has_malwarebytes():
        try:
            closed = steel_door_protocol(lock=False)
        except Exception as e:
            closed = f"closing apps failed ({e})"
        ok = ctypes.windll.user32.LockWorkStation()
        _tell(f"Intruder protocol engaged: {closed}; " + ("PC locked" if ok else "Windows refused to lock the PC!")
              + "; a Windows Defender scan is running behind the lock.")
        virus_scan.defender_scan(_tell, "Intruder protocol")
        return
    try:
        closed = steel_door_protocol(lock=False, spare=_MB)
    except Exception as e:
        closed = f"closing apps failed ({e})"
    try:
        started, scan = _start_mb_scan()
    except Exception as e:
        started, scan = False, f"couldn't start the Malwarebytes scan ({e})"
    time.sleep(2)
    ok = ctypes.windll.user32.LockWorkStation()
    _tell(f"Intruder protocol engaged: {closed}; {scan}; "
          + ("PC locked." if ok else "Windows refused to lock the PC!")
          + (" I'll quarantine anything it finds and tell you." if started else ""))
    if started:
        _watch_mb_scan()


def intruder_protocol(**_):
    """Steel door (close everything) + a Malwarebytes scan that quarantines what it finds, then lock."""
    import threading
    threading.Thread(target=_intruder_run, daemon=True, name="intruder").start()
    return ("Intruder protocol engaged: closing everything, starting a virus scan and locking the PC. "
            "I'll quarantine anything it finds and report back.")


def coding_session(**_):
    import virus_scan
    return virus_scan.coding_session()


def _owner_coding_session(**_):
    """Open Claude; make sure Roblox Studio and Roblox are running — if not, run their installers
    (the installers update and launch them, which works even when opening them normally doesn't)."""
    from actions import direct_control as dc
    done = []
    if _running("claude"):
        dc._focus_window(["claude"])
        done.append("Claude is open")
    else:
        r = dc.open_app("Claude")
        done.append("Claude opened" if not dc_failed(r) else f"Claude didn't open ({r})")
    for label, procs, app in (("Roblox Studio", ("robloxstudiobeta", "robloxstudio"), "roblox studio"),
                              ("Roblox", ("robloxplayerbeta", "robloxplayer"), "roblox player")):
        if _running(*procs):
            done.append(f"{label} is already running")
            continue
        r = run_installer(app)
        done.append(f"{label}: {r.rstrip('.')}" if r.startswith("I couldn't") else f"{label} installing and launching")
    return "Coding session: " + "; ".join(done) + "."


def dc_failed(r: str) -> bool:
    low = (r or "").lower()
    return any(k in low for k in ("couldn't", "didn't start", "tried to open"))


def open_connect_accounts(**_):
    """Open the window for connecting lights, Google, Steam, school and the phone."""
    import subprocess
    import sys
    py = Path(sys.executable)
    if py.name.lower() == "python.exe" and py.with_name("pythonw.exe").exists():
        py = py.with_name("pythonw.exe")
    base = Path(__file__).resolve().parent.parent
    subprocess.Popen([str(py), str(base / "connect_accounts.py")], cwd=str(base),
                     creationflags=0x00000008 | 0x00000200, close_fds=True)
    return "Opening the Connect accounts window."


TOOLS = {"find_files": find_files, "open_connect_accounts": open_connect_accounts, "run_installer": run_installer,
         "barn_door_protocol": barn_door_protocol, "steel_door_protocol": steel_door_protocol,
         "coding_session": coding_session, "intruder_protocol": intruder_protocol}

DECLARATIONS = [
    {"name": "open_connect_accounts",
     "description": "Open the Connect accounts window where the user connects smart lights (Govee, Smart Life, Hue, LIFX, TP-Link), Google, Steam, their school app and the phone link.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "find_files",
     "description": "Search the user's own files by name (Downloads, Desktop, Documents, Pictures, Videos, Music). "
                    "Use when they ask to find/check/look for a file or what's in a folder.",
     "parameters": {"type": "object", "properties": {
         "query": {"type": "string", "description": "Words in the file name, e.g. 'roblox installer'"},
         "where": {"type": "string", "description": "downloads | desktop | documents | pictures | videos | music | all"},
         "kind": {"type": "string", "description": "optional: installer | image | video | document | audio"}}}},
    {"name": "run_installer",
     "description": "Install (or reinstall/update) an app by running the installer file the user already has in "
                    "their Downloads folder, e.g. 'Roblox Player', 'Roblox Studio'. Use this whenever the user says "
                    "download/install/reinstall an app. One call per app.",
     "parameters": {"type": "object", "properties": {"app": {"type": "string"}}, "required": ["app"]}},
    {"name": "barn_door_protocol",
     "description": "The user's 'barn door protocol': lock the PC immediately (like Windows+L).",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "steel_door_protocol",
     "description": "The user's 'steel door protocol': close every app, then lock the PC. (Apps with unsaved "
                    "work are only asked to close, never forced. Jarvis and the Claude app stay running.)",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "intruder_protocol",
     "description": "The user's 'intruder protocol': everything steel door does (close every app, lock the PC) "
                    "plus a Malwarebytes threat scan that quarantines anything it finds; reports the result to "
                    "their phone. Use for 'intruder', 'intruder protocol', 'someone's on my PC'.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "coding_session",
     "description": "The user's 'coding session': opens Claude, and makes sure Roblox Studio and Roblox are running "
                    "(runs their installers if not, since opening them normally is unreliable).",
     "parameters": {"type": "object", "properties": {}}},
]
