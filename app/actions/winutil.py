import ctypes
import time
from ctypes import wintypes
from pathlib import Path

u32 = ctypes.windll.user32


_PLACES = {"desktop": 0x10, "documents": 0x05, "pictures": 0x27, "music": 0x0D, "videos": 0x0E}


def folder(name: str) -> Path:
    name = name.lower()
    try:
        buf = ctypes.create_unicode_buffer(260)
        if name in _PLACES and ctypes.windll.shell32.SHGetFolderPathW(None, _PLACES[name], None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
        if name == "downloads":
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as k:
                return Path(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
    except Exception:
        pass
    return Path.home() / name.capitalize()


def procs(attrs: list[str]) -> list:
    import psutil
    out = []
    for p in psutil.process_iter():
        try:
            out.append((p, p.as_dict(attrs=attrs)))
        except psutil.Error:
            continue
    return out


def windows_of(proc_names: list[str]) -> list[tuple[int, str]]:
    import psutil
    want = {p.lower().removesuffix(".exe") for p in proc_names}
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd) or u32.GetWindow(hwnd, 4):
            return True
        n = u32.GetWindowTextLengthW(hwnd)
        if not n:
            return True
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            name = psutil.Process(pid.value).name().lower().removesuffix(".exe")
        except Exception:
            return True
        if name in want:
            buf = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(hwnd, buf, n + 1)
            out.append((hwnd, buf.value))
        return True
    u32.EnumWindows(cb, 0)
    return out


def title(hwnd: int) -> str:
    n = u32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def foreground() -> int:
    return u32.GetForegroundWindow()


def bring_to_front(hwnd: int) -> bool:
    if not hwnd:
        return False
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)
    else:
        u32.ShowWindow(hwnd, 5)
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    u32.SetForegroundWindow(hwnd)
    u32.BringWindowToTop(hwnd)
    for _ in range(20):
        if u32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.03)
    return u32.GetForegroundWindow() == hwnd


def keys(*combo: str):
    import pyautogui
    pyautogui.PAUSE = 0.02
    if len(combo) == 1:
        pyautogui.press(combo[0])
    else:
        pyautogui.hotkey(*combo)


def paste_text(text: str):
    import pyperclip
    try:
        old = pyperclip.paste()
    except Exception:
        old = None
    pyperclip.copy(text)
    time.sleep(0.03)
    keys("ctrl", "v")
    time.sleep(0.15)
    if old is not None:
        try:
            pyperclip.copy(old)
        except Exception:
            pass
