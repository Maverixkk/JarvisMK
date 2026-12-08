"""NO PERMANENT DELETING (Nov 20, asked for with the terms of use: "make sure its clear he physically cant delete files";
the owner chose "Block both").

Jarvis's own delete (file_controller.delete_file) already only ever moves things to the Recycle Bin. This closes the
other ways a file could be gone for good:

  1. Keys: Shift+Delete (Windows' "delete permanently") is never sent by him, however it's sent (pyautogui, or
     keybd_event straight to Windows). Delete while YOUR Shift is held down counts too.
  2. Buttons: he never presses "Empty Recycle Bin", "Delete permanently", "Permanently delete", "Delete forever",
     "Empty trash"…, or anything in Windows' "Delete File / Delete Folder / Delete Multiple Items" boxes (that's the
     box that asks "permanently delete?"). app_control and press_on_screen check here first.
  3. Programs he writes and runs (code_helper, dev_agent):
       * Python: a small guard is loaded first (sitecustomize.py on PYTHONPATH) that turns every delete into a move to
         the Recycle Bin (os.remove / unlink / rmdir / removedirs, shutil.rmtree, Path.unlink / rmdir), and refuses
         shell commands that delete (del, erase, rd, rmdir, Remove-Item, rm, Clear-RecycleBin…). Temporary files in
         Windows' temp folder can still be cleaned up normally.
       * Anything else (JavaScript, PowerShell, batch, Ruby, PHP…): the code is read first, and if it deletes files
         it isn't run.
  He still removes his own files the normal way (old backups, clip pieces, old diary days, his caches) — those are
  his, inside his own folder.
What gets worse: he can't empty the Recycle Bin, even when you ask (do it yourself: right-click it, Empty).
"""
from __future__ import annotations

import ctypes
import os
import re
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
GUARD_DIR = BASE / "config" / "no_delete_guard"

LINE = ("I can't permanently delete anything, sir: I'm built so that anything I remove goes to the Recycle Bin, and "
        "emptying it is yours to do (right-click the Recycle Bin, then Empty).")

# buttons / menu items that delete for good
BUTTON_RE = re.compile(r"\b(?:empty (?:the )?(?:recycle ?bin|bin|trash|deleted items|junk)|delete (?:it |them |this |"
                       r"these |all |everything )?(?:permanently|forever|for good)|permanently (?:delete|remove|erase)|"
                       r"(?:delete|remove|erase) (?:all )?(?:items? )?from (?:the )?(?:recycle ?bin|trash)|"
                       r"shift ?\+ ?del(?:ete)?|wipe (?:the )?(?:recycle ?bin|trash)|clear (?:the )?recycle ?bin|"
                       r"(?:secure|shred) (?:delete|erase))\b", re.I)
# Windows' own confirmation boxes for deleting
WINDOW_RE = re.compile(r"^\s*(?:delete (?:file|folder|multiple items|shortcut)|confirm (?:file|folder) delete|"
                       r"empty recycle bin)\s*$", re.I)

# code that deletes: library calls (any language) …
_CODE_RE = re.compile(
    r"(?:\bfs(?:\.promises)?\.(?:unlink|rm|rmdir|remove|emptyDir)(?:Sync)?\b|\b(?:rimraf|del-cli)\b|\bunlink\s*\(|"
    r"\bFileUtils\.(?:rm|remove)|\bFile\.(?:delete|unlink)\b|\bDir\.(?:delete|rmdir|unlink)\b|"
    r"\bFile(?:System)?\.Delete|\bDirectory\.Delete|\bos\.(?:remove|unlink|rmdir|removedirs|RemoveAll|Remove)\b|"
    r"\bshutil\.rmtree\b|\.rmtree\s*\(|SHEmptyRecycleBin|\bDeleteFile[AW]?\b|\bRemoveDirectory[AW]?\b|"
    r"\bremove_(?:file|dir_all|dir)\b|\bClear-RecycleBin\b|\bRemove-Item\b)", re.I)
# … and shell commands (batch / PowerShell / sh files, package.json scripts, the command he runs)
_SHELL_RE = re.compile(
    r"(?:^|[\s&|;(\"'`])(?:(?:del|erase)\s+[/\"'\w%$.\\*]|(?:rd|rmdir)\s+(?:/[sq]|[\"'\w%$.\\])|"
    r"rm\s+(?:-[a-z]*\s+)*[\"'\w~/$.*\\]|ri\s+[-\"'\w$.\\]|shred\s|format\s+[a-z]:)", re.I | re.M)
_SHELL_FILES = (".bat", ".cmd", ".ps1", ".psm1", ".sh", ".vbs", ".json")

_VK_SHIFT = (0x10, 0xA0, 0xA1)
_VK_DELETE = 0x2E
_held = set()                        # shift keys HE pressed and hasn't let go of yet


def blocked_button(name: str, window_title: str = "") -> bool:
    if _allowed():
        return False
    if BUTTON_RE.search(name or "") or WINDOW_RE.match(window_title or ""):
        return True
    # inside the Recycle Bin itself, "Delete" / "Empty" is for good
    return bool(re.search(r"recycle ?bin|\btrash\b", window_title or "", re.I) and
                re.match(r"\s*(?:empty|delete|remove|erase)\b", name or "", re.I))


def deletes_in(code: str, shell: bool = True) -> str:
    """The first bit of this code that deletes files, or ''. shell: also look for del / rd / rm / Remove-Item…"""
    m = _CODE_RE.search(code or "") or (_SHELL_RE.search(code or "") if shell else None)
    return m.group(0).strip() if m else ""


def _shift_down() -> bool:
    if _held:
        return True
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x10) & 0x8000)
    except Exception:
        return False


def _allowed() -> bool:
    """Nov 21: Settings, Capabilities, "Delete permanently" (or Full access) lifts these guards."""
    try:
        import capabilities
        return capabilities.on("delete")
    except Exception:
        return False


def _blocked(msg: str):
    if _allowed():
        return                                           # (the caller goes ahead)
    print(f"[No delete] blocked: {msg}")
    raise PermissionError("blocked: Jarvis can't permanently delete anything")


# ── 1. keys ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _patch_keybd():
    try:
        u = ctypes.windll.user32
    except Exception:
        return
    orig = u.keybd_event
    if getattr(orig, "_no_delete", False):
        return

    def keybd_event(vk, scan=0, flags=0, extra=0):
        up = bool(int(flags) & 2)
        if int(vk) in _VK_SHIFT:
            (_held.discard if up else _held.add)(int(vk))
        elif int(vk) == _VK_DELETE and not up and _shift_down():
            _blocked("Shift+Delete")
        return orig(vk, scan, flags, extra)
    keybd_event._no_delete = True
    u.keybd_event = keybd_event


_DEL_NAMES = {"delete", "del"}
_SHIFT_NAMES = {"shift", "shiftleft", "shiftright", "lshift", "rshift"}


def _patch_pyautogui():
    try:
        import pyautogui
    except Exception:
        return
    if getattr(pyautogui.hotkey, "_no_delete", False):
        return
    o_hot, o_press, o_down, o_up = pyautogui.hotkey, pyautogui.press, pyautogui.keyDown, pyautogui.keyUp

    def names(ks):
        out = []
        for k in ks:
            out += [str(x).lower() for x in k] if isinstance(k, (list, tuple)) else [str(k).lower()]
        return out

    def hotkey(*ks, **kw):
        n = names(ks)
        if _DEL_NAMES & set(n) and (_SHIFT_NAMES & set(n) or _shift_down()):
            _blocked("Shift+Delete")
        return o_hot(*ks, **kw)

    def press(ks, *a, **kw):
        if _DEL_NAMES & set(names([ks])) and _shift_down():
            _blocked("Delete with Shift held")
        return o_press(ks, *a, **kw)

    def keyDown(k, *a, **kw):
        k2 = str(k).lower()
        if k2 in _SHIFT_NAMES:
            _held.add(0x10)
        elif k2 in _DEL_NAMES and _shift_down():
            _blocked("Shift+Delete")
        return o_down(k, *a, **kw)

    def keyUp(k, *a, **kw):
        if str(k).lower() in _SHIFT_NAMES:
            _held.discard(0x10)
        return o_up(k, *a, **kw)
    for f in (hotkey, press, keyDown, keyUp):
        f._no_delete = True
    pyautogui.hotkey, pyautogui.press, pyautogui.keyDown, pyautogui.keyUp = hotkey, press, keyDown, keyUp


# ── 3. programs he runs ─────────────────────────────────────────────────────────────────────────────────────────
_SITE = r'''# Written by Jarvis (no_delete.py). Loaded first in every Python program Jarvis runs for you:
# deleting a file moves it to the Recycle Bin instead, and shell commands that delete are refused.
import os as _os, re as _re, shutil as _shutil, subprocess as _sp, tempfile as _tf, pathlib as _pl

_TMP = _os.path.normcase(_os.path.realpath(_tf.gettempdir()))
_DEL = _os.environ.get("JARVIS_DELETE_OK") != "1"      # (Capabilities: "Delete permanently" on = no delete guard)
# Nov 21, U.P.S. power guard: programs Jarvis runs for you never shut down, restart or log off the PC
_POWER = _re.compile(r"(?:^|[\\/\s\"'(=])shutdown(?:\.exe)?\b[^\n]{0,40}?(?:/|-)(?:s|r|l|h|g|p|f|t)\b|"
                     r"Stop-Computer|Restart-Computer|Win32Shutdown|systemctl\s+(?:poweroff|reboot)", _re.I)
_SHELL = _re.compile(r"(?:^|[\s&|;(\"'])(?:del|erase|rd|rmdir|rm|Remove-Item|ri|Clear-RecycleBin|shred)(?:\s|$)|"
                     r"SHEmptyRecycleBin|Directory\.Delete|File\.Delete", _re.I)
_o_remove, _o_unlink, _o_rmdir, _o_removedirs, _o_rmtree = (_os.remove, _os.unlink, _os.rmdir, _os.removedirs,
                                                             _shutil.rmtree)


def _in_tmp(p):
    try:
        return _os.path.normcase(_os.path.realpath(p)).startswith(_TMP + _os.sep)
    except Exception:
        return False


def _to_bin(p):
    p = _os.fspath(p)
    if _os.environ.get("JARVIS_NO_RECYCLE") == "1":       # (Capabilities: "Delete to the Recycle Bin" is off)
        raise PermissionError("Deleting is switched off in Jarvis's Settings, Capabilities: " + p)
    try:
        import send2trash
        send2trash.send2trash(_os.path.abspath(p))
        return
    except ImportError:
        pass
    import ctypes
    from ctypes import wintypes

    class _OP(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", ctypes.c_uint), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAny", wintypes.BOOL),
                    ("hMap", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
    op = _OP(None, 3, _os.path.abspath(p) + "\0", None, 0x40 | 0x10 | 0x4 | 0x400, False, None, None)
    if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) != 0 or _os.path.lexists(p):
        raise PermissionError("Jarvis can't permanently delete files, and the Recycle Bin couldn't take this: " + p)


def _remove(p, *a, **k):
    return _o_remove(p, *a, **k) if _in_tmp(p) else _to_bin(p)


def _rmdir(p, *a, **k):
    return _o_rmdir(p, *a, **k) if _in_tmp(p) else _to_bin(p)


def _removedirs(p):
    return _o_removedirs(p) if _in_tmp(p) else _to_bin(p)


def _rmtree(p, *a, **k):
    return _o_rmtree(p, *a, **k) if _in_tmp(p) else _to_bin(p)


if _DEL:
    _os.remove, _os.unlink, _os.rmdir, _os.removedirs, _shutil.rmtree = _remove, _remove, _rmdir, _removedirs, _rmtree
_o_pu, _o_pr = _pl.Path.unlink, _pl.Path.rmdir


def _punlink(self, missing_ok=False):
    if not _in_tmp(self):
        if missing_ok and not _os.path.lexists(self):
            return
        return _to_bin(self)
    return _o_pu(self, missing_ok=missing_ok)


def _prmdir(self):
    return _o_pr(self) if _in_tmp(self) else _to_bin(self)


if _DEL:
    _pl.Path.unlink, _pl.Path.rmdir = _punlink, _prmdir


def _check(cmd):
    s = cmd if isinstance(cmd, str) else " ".join(str(c) for c in (cmd or []))
    if _POWER.search(s):
        raise PermissionError("Programs Jarvis runs can't shut down, restart or log off the PC: " + s[:80])
    if _DEL and _SHELL.search(s):
        raise PermissionError("Jarvis can't run commands that delete files: " + s[:80])


def _no_power(*a, **k):
    raise PermissionError("Programs Jarvis runs can't shut down, restart or log off the PC")


try:                                                     # (Windows's own shutdown functions, through ctypes)
    import ctypes as _ct
    _ct.windll.user32.ExitWindowsEx = _no_power
    for _n in ("InitiateSystemShutdownW", "InitiateSystemShutdownExW", "InitiateShutdownW",
               "InitiateSystemShutdownA", "InitiateSystemShutdownExA", "InitiateShutdownA"):
        setattr(_ct.windll.advapi32, _n, _no_power)
except Exception:
    pass


_o_popen_init = _sp.Popen.__init__


def _popen_init(self, args, *a, **k):
    _check(args)
    return _o_popen_init(self, args, *a, **k)


_sp.Popen.__init__ = _popen_init
_o_system = _os.system


def _system(cmd):
    _check(cmd)
    return _o_system(cmd)


_os.system = _system
'''


def _write_guard():
    try:
        GUARD_DIR.mkdir(parents=True, exist_ok=True)
        f = GUARD_DIR / "sitecustomize.py"
        if not f.exists() or f.read_text(encoding="utf-8") != _SITE:
            f.write_text(_SITE, encoding="utf-8")
    except Exception as e:
        print(f"[No delete] couldn't write the program guard: {e}")


def guarded_env(env: dict | None = None) -> dict:
    """The environment for a program Jarvis runs: Python loads the no-delete guard first."""
    e = dict(os.environ if env is None else env)
    _write_guard()                                       # (always now: the power guard is in it too, Nov 21)
    if _allowed():                                       # (Delete permanently is on: no delete guard, only power)
        e["JARVIS_DELETE_OK"] = "1"
    e["PYTHONPATH"] = str(GUARD_DIR) + (os.pathsep + e["PYTHONPATH"] if e.get("PYTHONPATH") else "")
    e.pop("PYTHONNOUSERSITE", None)
    try:
        import capabilities
        if not capabilities.on("recycle"):
            e["JARVIS_NO_RECYCLE"] = "1"                 # (and not even to the Recycle Bin)
    except Exception:
        pass
    return e


def check_files(paths) -> str:
    """For code that isn't Python: '' if it's fine to run, else what it would delete with (or that it would shut the
    PC down: never, Nov 21, U.P.S. power guard)."""
    try:
        import power_guard
        for p in paths:
            p = Path(p)
            if p.suffix.lower() not in (".py", ".pyc", ".pyw") and p.is_file() and p.stat().st_size < 2_000_000:
                m = power_guard.POWER_CMD.search(p.read_text(encoding="utf-8", errors="replace"))
                if m:
                    return f"{p.name} would shut down or restart the PC ({m.group(0).strip()[:40]})"
    except Exception:
        pass
    if _allowed():
        return ""
    for p in paths:
        p = Path(p)
        if p.suffix.lower() in (".py", ".pyc", ".pyw") or not p.is_file():
            continue
        try:
            if p.stat().st_size > 2_000_000:
                continue
            if p.suffix.lower() == ".json" and p.name.lower() != "package.json":
                continue
            hit = deletes_in(p.read_text(encoding="utf-8", errors="replace"), p.suffix.lower() in _SHELL_FILES)
        except OSError:
            continue
        if hit:
            return f"{p.name}: {hit}"
    return ""


def check_project(folder, command: str = "") -> str:
    """dev_agent: the run command and every non-Python code file in the project."""
    if _allowed():
        return ""
    hit = deletes_in(command or "")
    if hit:
        return f"the command: {hit}"
    try:
        files = [f for f in Path(folder).rglob("*") if f.is_file() and "node_modules" not in f.parts
                 and ".venv" not in f.parts and f.suffix.lower() in
                 (".js", ".mjs", ".cjs", ".ts", ".ps1", ".bat", ".cmd", ".sh", ".rb", ".php", ".vbs", ".java", ".cs",
                  ".go", ".rs", ".json")]
    except Exception:
        files = []
    return check_files(files[:400])


def refused(what: str) -> str:
    return (f"NOT RUN: this code deletes files ({what}), and I can't permanently delete anything. Change it to move "
            "files to the Recycle Bin (Python's send2trash) or leave them, and I'll run it.")


def install():
    """Once at start (main.py)."""
    _patch_keybd()
    _patch_pyautogui()
    _write_guard()
    print("[No delete] on: no Shift+Delete, no emptying the Recycle Bin, programs he runs delete to the Recycle Bin")
