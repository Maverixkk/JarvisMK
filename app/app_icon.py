import ctypes
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
AUMID = "JarvisMK.Jarvis"


def icon_path() -> Path | None:
    for p in (BASE / "jarvis.ico", BASE / "tools" / "friend_build" / "extra" / "friend_files" / "jarvis.ico"):
        if p.exists():
            return p
    return None


def set_id(aumid: str = AUMID):
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(aumid)
        except Exception:
            pass


def _pythonw() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def tag_window(hwnd: int, aumid: str, name: str, launch: Path):
    try:
        from win32com.propsys import propsys, pscon
        store = propsys.SHGetPropertyStoreForWindow(hwnd, propsys.IID_IPropertyStore)
        ico = icon_path()
        store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(aumid))
        store.SetValue(pscon.PKEY_AppUserModel_RelaunchCommand,
                       propsys.PROPVARIANTType(f'"{_pythonw()}" "{launch}"'))
        store.SetValue(pscon.PKEY_AppUserModel_RelaunchDisplayNameResource, propsys.PROPVARIANTType(name))
        if ico:
            store.SetValue(pscon.PKEY_AppUserModel_RelaunchIconResource, propsys.PROPVARIANTType(f"{ico},0"))
        store.Commit()
    except Exception as e:
        print(f"[Icon] taskbar pin details: {str(e)[:100]}")


def tag_shortcut(lnk: Path, aumid: str = AUMID) -> bool:
    try:
        import pythoncom
        from win32com.shell import shell
        from win32com.propsys import propsys, pscon
        pythoncom.CoInitialize()
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                          shell.IID_IShellLink)
        pf = link.QueryInterface(pythoncom.IID_IPersistFile)
        pf.Load(str(lnk), 2)
        store = link.QueryInterface(propsys.IID_IPropertyStore)
        try:
            if store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() == aumid:
                return False
        except Exception:
            pass
        store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(aumid))
        store.Commit()
        pf.Save(str(lnk), 0)
        return True
    except Exception as e:
        print(f"[Icon] shortcut id: {str(e)[:100]}")
        return False


def _is_his(proc) -> bool:
    try:
        exe = Path(proc.exe())
        return exe.name.lower().startswith(("python", "jarvis")) or BASE in exe.parents
    except Exception:
        return False


def name_sound_now(name: str = "Jarvis") -> int:
    import comtypes
    from pycaw.pycaw import AudioUtilities
    import psutil
    comtypes.CoInitialize()
    try:
        me = psutil.Process()
        mine = {me.pid} | {c.pid for c in me.children(recursive=True) if _is_his(c)}
        ico = icon_path()
        done = 0
        for s in AudioUtilities.GetAllSessions():
            try:
                if s.ProcessId not in mine:
                    if ico and s.ProcessId and s._ctl.GetIconPath() == f"{ico},0" and not _is_his(psutil.Process(s.ProcessId)):
                        s._ctl.SetIconPath("", None)
                        if s._ctl.GetDisplayName() == name:
                            s._ctl.SetDisplayName("", None)
                    continue
                if s._ctl.GetDisplayName() != name:
                    s._ctl.SetDisplayName(name, None)
                    if ico:
                        s._ctl.SetIconPath(f"{ico},0", None)
                    done += 1
            except Exception:
                pass
        return done
    finally:
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass


def start_sound_naming(name: str = "Jarvis"):
    import threading
    import time

    def loop():
        wait = 20
        for n in range(10_000_000):
            try:
                name_sound_now(name)
            except Exception:
                pass
            time.sleep(wait if n < 30 else 120)
    threading.Thread(target=loop, daemon=True, name="sound-name").start()


_filters = []


def apply(app=None, aumid: str = AUMID, name: str = "Jarvis", launch: Path | None = None):
    set_id(aumid)
    try:
        from PyQt6.QtCore import QObject, QEvent
        from PyQt6.QtGui import QIcon
        from PyQt6.QtWidgets import QApplication
        app = app or QApplication.instance()
        p = icon_path()
        if app is None:
            return
        if p:
            app.setWindowIcon(QIcon(str(p)))
        if os.name != "nt":
            return
        target = launch or (BASE / "main.py")

        class _Tagger(QObject):
            def __init__(self):
                super().__init__()
                self.done = set()

            def eventFilter(self, obj, ev):
                try:
                    if ev.type() == QEvent.Type.Show and obj.isWidgetType() and obj.isWindow():
                        h = int(obj.winId())
                        if h not in self.done:
                            self.done.add(h)
                            tag_window(h, aumid, name, target)
                except Exception:
                    pass
                return False
        t = _Tagger()
        app.installEventFilter(t)
        _filters.append(t)
    except Exception:
        pass
