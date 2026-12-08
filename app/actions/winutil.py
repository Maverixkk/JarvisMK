"""Small Windows helpers shared by the app-control features: find an app's window, bring it to the
front reliably (Windows normally refuses when a background program asks), and type text instantly
(by pasting) — all keyboard / window calls, never the mouse."""
import ctypes
import time
from ctypes import wintypes

u32 = ctypes.windll.user32


def procs(attrs: list[str]) -> list:
    """[(Process, info dict)] for every running process, each with its OWN info dict.

    Never read p.info from psutil.process_iter(attrs=...): psutil caches ONE Process object per PID and overwrites
    its .info on every process_iter call, so another thread asking for other attrs (awareness polls ["exe"] every
    2 s) swaps the dict out from under you -> KeyError 'name' ("running_apps crashed")."""
    import psutil
    out = []
    for p in psutil.process_iter():
        try:
            out.append((p, p.as_dict(attrs=attrs)))
        except psutil.Error:
            continue
    return out


def windows_of(proc_names: list[str]) -> list[tuple[int, str]]:
    """[(hwnd, title)] of visible top-level windows belonging to these processes (e.g. ['discord'])."""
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
    """Make this window the active one. Uses the standard 'tap Alt first' trick so Windows allows it."""
    if not hwnd:
        return False
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)                      # SW_RESTORE
    else:
        u32.ShowWindow(hwnd, 5)                      # SW_SHOW
    u32.keybd_event(0x12, 0, 0, 0)                   # Alt down/up: unlocks SetForegroundWindow
    u32.keybd_event(0x12, 0, 2, 0)
    u32.SetForegroundWindow(hwnd)
    u32.BringWindowToTop(hwnd)
    for _ in range(20):
        if u32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.03)
    return u32.GetForegroundWindow() == hwnd


def keys(*combo: str):
    """Press a key combo, e.g. keys('ctrl', 'k') or keys('enter')."""
    import pyautogui
    pyautogui.PAUSE = 0.02
    if len(combo) == 1:
        pyautogui.press(combo[0])
    else:
        pyautogui.hotkey(*combo)


def paste_text(text: str):
    """Type text instantly by pasting it (keeps emoji / any characters), then put your clipboard back."""
    import pyperclip
    try:
        old = pyperclip.paste()
    except Exception:
        old = None
    pyperclip.copy(text)
    time.sleep(0.03)
    keys("ctrl", "v")
    time.sleep(0.15)                                 # let the app read it before the clipboard goes back
    if old is not None:
        try:
            pyperclip.copy(old)
        except Exception:
            pass
