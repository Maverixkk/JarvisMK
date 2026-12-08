"""'Take a screenshot': grab your main screen (no mouse, no dragging a box), save it where Windows
keeps your clips (C:\\JARVIS - snipsvids), copy it so you can paste it straight into Discord etc.,
open it in Snipping Tool, then minimise Snipping Tool so it's waiting in the taskbar.

Snipping Tool itself can't take a screenshot hands-free (Microsoft's launch options all wait for
you to drag a box with the mouse), so Jarvis takes it and hands it to Snipping Tool.
"""
import ctypes
import datetime
import os
import subprocess
import threading
import time
import winreg
from ctypes import wintypes
from pathlib import Path

SNIP_AUMID = "Microsoft.ScreenSketch_8wekyb3d8bbwe!App"


JARVIS_DIR = Path(r"C:\JARVIS - snipsvids")      # Jarvis's screenshots and clips


def _shots_dir() -> Path:
    try:
        JARVIS_DIR.mkdir(parents=True, exist_ok=True)
        return JARVIS_DIR
    except Exception:
        return windows_screenshots_dir()


def windows_screenshots_dir() -> Path:
    """Windows' own Screenshots folder (where Win+Shift+S / Print Screen snips go)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            v = winreg.QueryValueEx(k, "{B7BEDE81-DF94-4682-A7D8-57A52620B86F}")[0]   # Screenshots folder
            p = Path(os.path.expandvars(v))
            if p.exists():
                return p
    except Exception:
        pass
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            pics = Path(os.path.expandvars(winreg.QueryValueEx(k, "My Pictures")[0]))
    except Exception:
        pics = Path.home() / "Pictures"
    p = pics / "Screenshots"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _grab(which: str = "") -> tuple[bytes, "object"]:
    import mss
    import mss.tools
    import numpy as np
    from actions.screen_processor import _pick_monitor
    try:
        import session_guard
        if session_guard.is_locked():
            raise RuntimeError("the PC is locked, so the screen can't be captured (only the lock screen is up)")
    except RuntimeError:
        raise
    except Exception:
        pass
    with mss.mss() as sct:
        shot = sct.grab(_pick_monitor(sct.monitors, which))
        png = mss.tools.to_png(shot.rgb, shot.size)
        bgr = np.array(shot)[:, :, :3]
    return png, bgr


def _to_clipboard(bgr) -> bool:
    """Put the picture on the clipboard (CF_DIB) so Ctrl+V pastes it anywhere."""
    try:
        import cv2
        ok, bmp = cv2.imencode(".bmp", bgr)
        if not ok:
            return False
        data = bmp.tobytes()[14:]                       # drop the BITMAPFILEHEADER -> DIB
        u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
        k32.GlobalAlloc.restype = ctypes.c_void_p
        k32.GlobalLock.restype = ctypes.c_void_p
        k32.GlobalLock.argtypes = [ctypes.c_void_p]
        k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        u32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
        h = k32.GlobalAlloc(0x0002, len(data))          # GMEM_MOVEABLE
        ptr = k32.GlobalLock(h)
        ctypes.memmove(ptr, data, len(data))
        k32.GlobalUnlock(h)
        for _ in range(5):
            if u32.OpenClipboard(None):
                break
            time.sleep(0.05)
        else:
            return False
        try:
            u32.EmptyClipboard()
            u32.SetClipboardData(8, h)                  # CF_DIB
        finally:
            u32.CloseClipboard()
        return True
    except Exception as e:
        print(f"[Screenshot] clipboard failed: {e}")
        return False


def _snip_progid() -> str | None:
    """The file-type handler id Snipping Tool registers for .png (used by 'Open with')."""
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_CLASSES_ROOT):
        for sub in (r"Software\Classes\.png\OpenWithProgids", r".png\OpenWithProgids"):
            try:
                with winreg.OpenKey(root, sub) as k:
                    i = 0
                    while True:
                        try:
                            name = winreg.EnumValue(k, i)[0]
                        except OSError:
                            break
                        i += 1
                        try:
                            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, name + r"\Application") as a:
                                if "ScreenSketch" in winreg.QueryValueEx(a, "AppUserModelID")[0]:
                                    return name
                        except OSError:
                            continue
            except OSError:
                continue
    return None


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def _open_in_snipping_tool(path: Path) -> bool:
    progid = _snip_progid()
    if progid:
        info = _SHELLEXECUTEINFOW()
        info.cbSize = ctypes.sizeof(info)
        info.fMask = 0x00000001 | 0x00000400            # SEE_MASK_CLASSNAME | SEE_MASK_NOASYNC
        info.lpVerb, info.lpFile, info.lpClass, info.nShow = "open", str(path), progid, 1
        if ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
            return True
    try:                                               # COM: activate Snipping Tool for this file
        import comtypes
        import comtypes.client  # noqa: F401
        from comtypes import GUID, COMMETHOD, HRESULT, IUnknown

        class IShellItemArray(IUnknown):
            _iid_ = GUID("{b63ea76d-1f85-456f-a19c-48159efa858b}")

        class IApplicationActivationManager(IUnknown):
            _iid_ = GUID("{2e941141-7f97-4756-ba1d-9decde894a3d}")
            _methods_ = [
                COMMETHOD([], HRESULT, "ActivateApplication", (["in"], wintypes.LPCWSTR), (["in"], wintypes.LPCWSTR),
                          (["in"], ctypes.c_int), (["out"], ctypes.POINTER(wintypes.DWORD))),
                COMMETHOD([], HRESULT, "ActivateForFile", (["in"], wintypes.LPCWSTR),
                          (["in"], ctypes.POINTER(IShellItemArray)), (["in"], wintypes.LPCWSTR),
                          (["out"], ctypes.POINTER(wintypes.DWORD))),
            ]
        comtypes.CoInitialize()
        mgr = comtypes.CoCreateInstance(GUID("{45BA127D-10A8-46EA-8AB7-56EA9078943C}"),
                                        interface=IApplicationActivationManager)
        pidl = ctypes.c_void_p()
        ctypes.windll.shell32.SHParseDisplayName(str(path), None, ctypes.byref(pidl), 0, None)
        arr = ctypes.POINTER(IShellItemArray)()
        ctypes.windll.shell32.SHCreateShellItemArrayFromIDLists(1, ctypes.byref(pidl), ctypes.byref(arr))
        mgr.ActivateForFile(SNIP_AUMID, arr, "open")
        return True
    except Exception as e:
        print(f"[Screenshot] couldn't hand the file to Snipping Tool ({e}); opening the app")
    try:
        subprocess.Popen(["explorer.exe", f"shell:appsFolder\\{SNIP_AUMID}"])
    except Exception:
        return False
    return False


def _snip_windows() -> list[int]:
    import psutil
    u32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        n = u32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, buf, n + 1)
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            proc = psutil.Process(pid.value).name().lower()
        except Exception:
            proc = ""
        if proc == "snippingtool.exe" or "snipping tool" in buf.value.lower() or "snip & sketch" in buf.value.lower():
            found.append(hwnd)
        return True
    u32.EnumWindows(cb, 0)
    return found


def _minimise_snipping_tool(timeout: float = 8.0, before=()) -> bool:
    """Wait for Snipping Tool's window to show the screenshot, then minimise it."""
    end = time.time() + timeout
    while time.time() < end:
        wins = [w for w in _snip_windows() if w not in before] or _snip_windows()
        if wins:
            time.sleep(1.2)                             # let it finish loading the picture
            for w in _snip_windows():
                ctypes.windll.user32.ShowWindow(w, 6)   # SW_MINIMIZE
            return True
        time.sleep(0.2)
    return False


def take_screenshot(screen: str = "", **_) -> str:
    """screen: '' = your main (middle) screen; 'left' / 'right' / 'all'."""
    try:
        png, bgr = _grab(screen)
    except Exception as e:
        return f"Couldn't take the screenshot: {e}"
    path = _shots_dir() / f"Screenshot {datetime.datetime.now():%Y-%m-%d %H%M%S}.png"
    path.write_bytes(png)
    copied = _to_clipboard(bgr)
    before = set(_snip_windows())
    opened = _open_in_snipping_tool(path)
    threading.Thread(target=_minimise_snipping_tool, kwargs={"before": before}, daemon=True).start()
    print(f"[Screenshot] 📸 saved {path} (clipboard: {copied}, in Snipping Tool: {opened})")
    return (f"Screenshot saved to {path.parent.name}\\{path.name}"
            + (", copied to the clipboard" if copied else "")
            + (", opened in Snipping Tool and minimised." if opened else ", Snipping Tool opened and minimised."))


TOOLS = {"take_screenshot": take_screenshot}
DECLARATIONS = [{
    "name": "take_screenshot",
    "description": ("Take a screenshot when the user asks for one: saves it to C:\\JARVIS - snipsvids, copies it "
                    "to the clipboard, opens it in Snipping Tool and minimises Snipping Tool. Main (middle) screen "
                    "unless they name another."),
    "parameters": {"type": "object", "properties": {
        "screen": {"type": "string", "description": "empty = main screen; 'left' | 'right' | 'all'"}},
        "required": []},
}]
