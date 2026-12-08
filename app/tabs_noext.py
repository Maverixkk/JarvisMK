"""b370 (owner: "extend the capabilities for people who havnt connected a single thing"): browser tabs WITHOUT the
Jarvis browser extension. Windows UI Automation (the screen-reader system app_control.py uses) can see a browser's
tab strip: every tab is a "tab item" named with its title, with its own close (X) button. So with nothing set up he
can still list tabs, switch to one and close one. No mouse, no screenshots, no keys pressed.

Works with Chromium browsers (Opera / Opera GX, Chrome, Edge, Brave, Vivaldi) and Firefox. Only the title is known
(no address), so matching goes by the title.
"""
import ctypes
import re
from ctypes import wintypes

BROWSERS = {"opera.exe": "Opera", "chrome.exe": "Chrome", "msedge.exe": "Edge", "brave.exe": "Brave",
            "vivaldi.exe": "Vivaldi", "firefox.exe": "Firefox", "launcher.exe": "Opera"}
TAB_ITEM, BUTTON, DOCUMENT = 50019, 50000, 50030
_CLOSE = {"close", "closetab", "closethistab"}
# what browsers add to a tab's name for screen readers
_SUFFIX = re.compile(r"(?:\s*[-,–]\s*(?:audio playing|playing audio|audio muted|muted|memory usage[^,]*|"
                     r"network error|crashed|pinned|loading|camera or microphone recording|"
                     r"sharing (?:your )?screen|bluetooth device connected|this tab is using .*)\s*)+$", re.I)


def clean(name: str) -> str:
    return _SUFFIX.sub("", (name or "").strip()).strip()


def _browser_windows() -> list:
    """[(hwnd, browser name)] of visible browser windows, front-most first."""
    import psutil
    u = ctypes.windll.user32
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        try:
            if not u.IsWindowVisible(h) or u.GetWindow(h, 4):            # (skip owned pop-ups)
                return True
            b = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, b, 64)
            if b.value not in ("Chrome_WidgetWin_1", "MozillaWindowClass"):
                return True
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            name = BROWSERS.get(psutil.Process(pid.value).name().lower())
            if name and u.GetWindowTextLengthW(h) > 0:
                out.append((int(h), name))
        except Exception:
            pass
        return True
    u.EnumWindows(cb, 0)
    return out


def _rect(el):
    r = el.CurrentBoundingRectangle
    return r.left, r.top, r.right, r.bottom


def _inside(a, b) -> bool:
    return a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]


def tabs() -> list:
    """[{title, browser, hwnd, el}] for every tab in every open browser window (page content's own tabs left out)."""
    from actions import app_control as ac
    uia, _mod = ac._uia()
    out = []
    for hwnd, browser in _browser_windows():
        try:
            root = uia.ElementFromHandle(hwnd)
            docs = root.FindAll(4, uia.CreatePropertyCondition(ac.CTYPE_PROP, DOCUMENT))
            pages = [_rect(docs.GetElement(i)) for i in range(min(docs.Length, 20))]
            found = root.FindAll(4, uia.CreatePropertyCondition(ac.CTYPE_PROP, TAB_ITEM))
            for i in range(min(found.Length, 300)):
                el = found.GetElement(i)
                title = clean(el.CurrentName)
                if not title:
                    continue
                r = _rect(el)
                if any(_inside(r, p) for p in pages if p[2] > p[0]):      # (a tab inside a web page, not the browser's)
                    continue
                out.append({"title": title, "browser": browser, "hwnd": hwnd, "el": el})
        except Exception as e:
            print(f"[Tabs] couldn't read {browser}'s tabs: {e}")
    return out


def close(tab: dict) -> bool:
    """Press the tab's own close (X) button."""
    from actions import app_control as ac
    uia, mod = ac._uia()
    try:
        kids = tab["el"].FindAll(4, uia.CreatePropertyCondition(ac.CTYPE_PROP, BUTTON))
        for i in range(kids.Length):
            b = kids.GetElement(i)
            if ac._norm(b.CurrentName) in _CLOSE:
                b.GetCurrentPattern(ac.P_INVOKE).QueryInterface(mod.IUIAutomationInvokePattern).Invoke()
                return True
    except Exception as e:
        print(f"[Tabs] close: {e}")
    return False


def switch(tab: dict) -> bool:
    """Select the tab and bring its browser window to the front."""
    from actions import app_control as ac
    _uia, mod = ac._uia()
    done = bool(ac._activate(tab["el"], mod))
    try:
        u = ctypes.windll.user32
        h = wintypes.HWND(tab["hwnd"])
        if u.IsIconic(h):
            u.ShowWindow(h, 9)                                          # SW_RESTORE
        u.keybd_event(0x12, 0, 0, 0)
        u.keybd_event(0x12, 0, 2, 0)
        u.SetForegroundWindow(h)
    except Exception:
        pass
    return done
