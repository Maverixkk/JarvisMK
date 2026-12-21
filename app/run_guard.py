from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

RUNS = set(""".exe .com .scr .pif .bat .cmd .ps1 .psm1 .vbs .vbe .js .jse .wsf .wsh .hta .msi .msp .msix .msixbundle
.appx .appxbundle .appinstaller .application .appref-ms .gadget .cpl .msc .reg .inf .jar .py .pyw .pyz .pyc .lnk .url
.scf .sct .chm .iso .img .vhd .vhdx .library-ms .search-ms .settingcontent-ms .diagcab .theme .themepack .xll .xlam
.docm .dotm .xlsm .xltm .pptm .ppam""".split())
ASK = [None]
SAID_NO = 10 * 60

_lock = threading.Lock()
_no: dict = {}


def local_path(target: str) -> str:
    t = (target or "").strip().strip('"')
    if t.lower().startswith("file:"):
        u = urlparse(t)
        p = unquote(u.path)
        if u.netloc and u.netloc.lower() != "localhost":
            return "\\\\" + u.netloc + p.replace("/", "\\")
        return p.lstrip("/").replace("/", "\\")
    return t


def on_network(path) -> bool:
    return str(path).replace("/", "\\").startswith("\\\\")


def runs(path) -> bool:
    name = str(path).replace("/", "\\").rsplit("\\", 1)[-1].rstrip(" .")
    parts = [name] + name.split(":")
    return any(os.path.splitext(x.rstrip(" ."))[1].lower() in RUNS for x in parts if x)


def needs_ok(path) -> bool:
    return on_network(path) or runs(path)


def _in_phone() -> bool:
    try:
        import phone_guard
        return phone_guard.in_phone_request()
    except Exception:
        return False


def open_asking(path, start=None) -> str:
    p = str(path)
    name = p.replace("/", "\\").rstrip("\\").rsplit("\\", 1)[-1]
    key = os.path.normcase(p)
    if _in_phone():
        return f"NOT OPENED: {name} is a program, and those only open from the PC itself."
    if ASK[0] is None:
        return f"NOT OPENED: {name} is a program, and I couldn't ask first."
    if time.time() - _no.get(key, 0) < SAID_NO:
        return f"NOT OPENED: they said no to {name} a moment ago. Don't try another way."
    if not _lock.acquire(blocking=False):
        return "NOT OPENED: there's already a box on the screen asking about another file."

    def wait():
        try:
            import power_guard
            power_guard.asking.set()
            try:
                ok = bool(ASK[0](name, str(Path(p).parent)))
            finally:
                power_guard.asking.clear()
            if not ok:
                _no[key] = time.time()
                print(f"[Open] not opened: {name}")
                return
            print(f"[Open] opened after asking: {name}")
            (start or os.startfile)(p)
        except Exception as e:
            print(f"[Open] {name}: {e}")
        finally:
            _lock.release()
    threading.Thread(target=wait, daemon=True, name="open-ask").start()
    return (f"NOT OPENED YET: {name} is a program, so there's a box on the screen asking first. It opens if they "
            f"click Open. Tell them that in one line; don't try another way.")
