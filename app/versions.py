"""His folder: the one-time move to a new name (asked for in config/rename_to.txt), done by a small helper after he
closes, because a program can't rename the folder it's running from. Also: telling whether a running Python
is him, even through the old folder name after a rename.

(Nov 10: the update safety net that used to live here was removed; it wasn't wanted.)
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent


# ── is a process "him" (also through the old folder name after a rename) ─────────────────────────────────────
def is_me_cmdline(cmdline: list, cwd: str = "") -> bool:
    """A python process running THIS folder's main.py — however the path was written (the old folder name
    still points here after a rename)."""
    main = (BASE / "main.py").resolve()
    for a in cmdline or []:
        if a.lower().endswith("main.py"):
            try:
                p = Path(a)
                if not p.is_absolute() and cwd:
                    p = Path(cwd) / p
                if p.resolve() == main:
                    return True
            except Exception:
                continue
    return False


# ── one-time folder rename ─────────────────────────────────────────────────────────────────────────────────
RENAME_MARK = BASE / "config" / "rename_to.txt"
RENAME_PENDING = BASE / "config" / "rename_pending.txt"
MOVE_ALSO = BASE / "config" / "move_also.json"   # [[path (absolute, or inside his folder), folder inside the new one]]
_HELPER = r'''
import ctypes, os, subprocess, sys, time
import json, shutil
old, new, pids, pyw_old, pyw_new, log = sys.argv[1], sys.argv[2], [int(x) for x in sys.argv[3].split(",") if x], sys.argv[4], sys.argv[5], sys.argv[6]
also = json.loads(sys.argv[7]) if len(sys.argv) > 7 else []
FLAGS = (0x08000000 | 0x00000200) if os.name == "nt" else 0
def say(m):
    with open(log, "a", encoding="utf-8") as f: f.write(time.strftime("%H:%M:%S ") + m + "\n")
def alive(pid):
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not h: return False
    code = ctypes.c_ulong(); ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code)); ctypes.windll.kernel32.CloseHandle(h)
    return code.value == 259
t0 = time.time()
while any(alive(p) for p in pids) and time.time() - t0 < 60: time.sleep(0.5)
time.sleep(2)
if os.name == "nt":       # anything else still running from his folder (the browser extension's helper, the clip
    try:                  # recorder) would hold it open: close those first
        q = old.replace("'", "''")
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne " + str(os.getpid()) + " -and "
                        "$_.ProcessId -ne $PID -and ($_.ExecutablePath -like '" + q + "\\*' -or ($_.Name -like 'python*' "
                        "-and $_.CommandLine -like '*" + q + "\\*')) } | "
                        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
                       capture_output=True, timeout=30, creationflags=0x08000000)
        time.sleep(1)
    except Exception as e: say(f"close leftovers: {e}")
moved = False
for i in range(20):
    try:
        os.rename(old, new); moved = True; break
    except OSError as e:
        say(f"try {i + 1}: {e}"); time.sleep(2)
pending = os.path.join(new if moved else old, "config", "rename_pending.txt")
result = os.path.join(new if moved else old, "config", "rename_result.txt")
try: os.remove(pending)
except OSError: pass
if moved:
    try:
        import _winapi; _winapi.CreateJunction(new, old)
        ctypes.windll.kernel32.SetFileAttributesW(old, 0x2 | 0x4)
    except Exception as e: say(f"link: {e}")
    tidied = 0
    for src, into in also:               # (things that go along: old builds off the Desktop, files to delete)
        s = src if os.path.isabs(src) else os.path.join(new, src)
        if not os.path.exists(s) and not os.path.islink(s): continue
        d = os.path.join(new, into); os.makedirs(d, exist_ok=True)
        t = os.path.join(d, os.path.basename(s.rstrip("\\/")))
        n = 2
        while os.path.exists(t):
            b, e = os.path.splitext(os.path.basename(s.rstrip("\\/"))); t = os.path.join(d, f"{b} ({n}){e}"); n += 1
        try:
            os.rename(s, t); tidied += 1
        except OSError:
            try: shutil.move(s, t); tidied += 1
            except Exception as e: say(f"couldn't move {s}: {e}")
    open(result, "w").write(f"OK {tidied}"); say(f"moved (+{tidied} tidied)")
    subprocess.Popen([pyw_new, os.path.join(new, "main.py"), "--restarted"], cwd=new, creationflags=FLAGS, close_fds=True)
else:
    open(result, "w").write("FAILED"); say("gave up")
    subprocess.Popen([pyw_old, os.path.join(old, "main.py"), "--restarted"], cwd=old, creationflags=FLAGS, close_fds=True)
'''


def maybe_rename() -> bool:
    """If config/rename_to.txt asks for it: hand over to a helper that renames the folder once he's closed,
    leaves a hidden link under the old name (so anything still pointing there keeps working: the Opera
    extension, Windows tasks), and starts him from the new place. True = he should exit now."""
    if os.name != "nt":
        return False
    if RENAME_PENDING.exists():                           # a helper that didn't finish: never try again in a loop
        try:
            RENAME_PENDING.unlink()
        except OSError:
            pass
        try:
            (BASE / "config" / "rename_result.txt").write_text("FAILED", encoding="utf-8")
        except OSError:
            pass
        return False
    if not RENAME_MARK.exists():
        return False
    try:
        new = RENAME_MARK.read_text(encoding="utf-8").strip()
        RENAME_MARK.replace(RENAME_PENDING)               # (taken: a failed helper can't bring him back here)
    except OSError as e:
        print(f"[Versions] rename skipped: {e}")
        return False
    absolute = bool(re.fullmatch(r"[A-Za-z]:\\[A-Za-z0-9 _\\-]{1,80}", new))      # e.g. C:\JarvisMK (Nov 16)
    dest = Path(new) if absolute else BASE.parent / new
    try:
        locked = json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8")).get("system_lock_armed")
    except Exception:
        locked = False
    if absolute:                                          # (same drive only: a move there is instant and safe)
        ok_name = dest.drive.lower() == BASE.drive.lower() and dest.parent.is_dir()
    else:
        ok_name = bool(re.fullmatch(r"[A-Za-z0-9 _-]{1,40}", new)) and new != BASE.name
    if not ok_name or dest.exists() or locked:
        print(f"[Versions] not renaming to {new!r} ({'System Lock is on' if locked else 'bad or taken name'})")
        RENAME_PENDING.unlink(missing_ok=True)
        if locked:
            RENAME_MARK.write_text(new, encoding="utf-8")   # (try again after the lock is off)
        return False
    py = Path(sys.executable)
    if py.name.lower() == "python.exe" and py.with_name("pythonw.exe").exists():
        py = py.with_name("pythonw.exe")
    try:
        rel = py.relative_to(BASE)
        new_py = dest / rel
    except ValueError:
        new_py = py
    base_py = Path(getattr(sys, "_base_executable", sys.executable))   # (outside his folder: it can move it)
    if base_py.name.lower() == "python.exe" and base_py.with_name("pythonw.exe").exists():
        base_py = base_py.with_name("pythonw.exe")
    tmp = Path(os.environ.get("TEMP", str(BASE.parent)))
    helper = tmp / "jarvis_rename_helper.py"
    helper.write_text(_HELPER, encoding="utf-8")
    pids = [os.getpid()]
    try:
        import psutil
        par = psutil.Process().parent()
        if par and str(BASE).lower() in (par.exe() or "").lower():
            pids.append(par.pid)                          # (the venv's pythonw launcher holds the folder too)
    except Exception:
        pass
    try:
        also = json.loads(MOVE_ALSO.read_text(encoding="utf-8")) if MOVE_ALSO.exists() else []
        MOVE_ALSO.unlink(missing_ok=True)
    except Exception:
        also = []
    subprocess.Popen([str(base_py), "-I", str(helper), str(BASE), str(dest), ",".join(map(str, pids)), str(py),
                      str(new_py), str(tmp / "jarvis_rename_log.txt"), json.dumps(also)],
                     cwd=str(tmp), creationflags=0x08000000 | 0x00000200, close_fds=True)
    print(f"[Versions] 📁 moving to {dest} (a helper does it once I've closed)")
    return True


def rename_result() -> str:
    """After a rename: what to tell the user (once)."""
    f = BASE / "config" / "rename_result.txt"
    if not f.exists():
        return ""
    txt = f.read_text(encoding="utf-8", errors="replace").strip()
    try:
        f.unlink()
    except OSError:
        pass
    if txt.startswith("OK"):
        where = "on your Desktop" if BASE.parent.name.lower() == "desktop" else f"at {BASE}"
        n = txt[2:].strip()
        tidy = (" The old Jarvis zips and the Jarvis Dev folder are in 'old stuff' in there, and the leftover Mark "
                "XXXV files are in 'delete this'." if n and n != "0" else "")
        return (f"I've moved myself to the {BASE.name} folder {where}. The old folder name still works behind the "
                f"scenes, so nothing else needs changing.{tidy}")
    return "I tried to rename my folder but Windows wouldn't let me (something had it open). I'm still in the old one."
