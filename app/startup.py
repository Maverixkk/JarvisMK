import json
import os
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CFG = BASE_DIR / "config" / "api_keys.json"
STARTUP_DIR = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _cfg_or_none() -> dict | None:
    try:
        return json.loads(CFG.read_text(encoding="utf-8")) if CFG.exists() else {}
    except Exception:
        return None


def start_with_windows() -> bool:
    return bool(_cfg().get("start_with_windows", True))


def _shell_folder(csidl: int) -> str:
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0:
            return buf.value
    except Exception:
        pass
    return ""


def _icon() -> str:
    ico = BASE_DIR / "jarvis.ico"
    return str(ico) if ico.exists() else "%SystemRoot%\\System32\\shell32.dll,137"


def _q(s) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def _make_direct(folder: str, pyw: Path, main: Path) -> bool:
    try:
        import pythoncom
        from win32com.shell import shell
        pythoncom.CoInitialize()
        lnk = str(Path(folder) / "Jarvis.lnk")
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                          shell.IID_IShellLink)
        pf = link.QueryInterface(pythoncom.IID_IPersistFile)
        ico, _, num = _icon().rpartition(",")
        want = (str(pyw), f'"{main}"', str(BASE_DIR), (ico, int(num)) if ico else (_icon(), 0))
        if os.path.exists(lnk):
            pf.Load(lnk, 2)
            if (link.GetPath(shell.SLGP_RAWPATH)[0], link.GetArguments(), link.GetWorkingDirectory(),
                    link.GetIconLocation()) == want:
                return True
        link.SetPath(want[0])
        link.SetArguments(want[1])
        link.SetWorkingDirectory(want[2])
        link.SetIconLocation(*want[3])
        link.SetDescription("J.A.R.V.I.S.")
        pf.Save(lnk, 0)
        return os.path.exists(lnk)
    except Exception as e:
        print(f"[JARVIS] shortcuts (direct): {str(e)[:200]}", file=sys.stderr)
        return False


def _make_shortcuts(folders: list[str]):
    pyw = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
    if not pyw.exists():
        print(f"[JARVIS] shortcuts: {pyw} isn't there yet", file=sys.stderr)
        return
    folders = [f for f in folders if f]
    for f in folders:
        try:
            Path(f).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    main = BASE_DIR / "main.py"
    folders = [f for f in folders if not _make_direct(f, pyw, main)]
    if not folders:
        return
    ps = (
        "$ws = New-Object -ComObject WScript.Shell;"
        f"foreach ($d in @({','.join(_q(f) for f in folders)})) {{ $s = $ws.CreateShortcut((Join-Path $d 'Jarvis.lnk'));"
        f"$s.TargetPath = {_q(pyw)}; $s.Arguments = {_q(chr(34) + str(main) + chr(34))};"
        f"$s.WorkingDirectory = {_q(BASE_DIR)}; $s.IconLocation = {_q(_icon())};"
        "$s.Description = 'J.A.R.V.I.S.'; $s.Save() }"
    )
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, text=True, timeout=90, creationflags=0x08000000)
        if r.returncode != 0 and r.stderr.strip():
            print(f"[JARVIS] shortcuts (PowerShell): {r.stderr.strip()[:300]}", file=sys.stderr)
    except Exception as e:
        print(f"[JARVIS] shortcuts (PowerShell): {e}", file=sys.stderr)
    missing = [f for f in folders if not (Path(f) / "Jarvis.lnk").exists()]
    if not missing:
        return
    import tempfile
    vq = lambda s: '"' + str(s).replace('"', '""') + '"'
    lines = ['Set ws = CreateObject("WScript.Shell")']
    for f in missing:
        lines += [f"Set s = ws.CreateShortcut({vq(Path(f) / 'Jarvis.lnk')})",
                  f"s.TargetPath = {vq(pyw)}", f"s.Arguments = {vq(chr(34) + str(main) + chr(34))}",
                  f"s.WorkingDirectory = {vq(BASE_DIR)}", f"s.IconLocation = {vq(_icon())}",
                  's.Description = "J.A.R.V.I.S."', "s.Save"]
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".vbs", delete=False, encoding="utf-16") as t:
            t.write("\r\n".join(lines))
        r = subprocess.run(["cscript", "//nologo", t.name], capture_output=True, text=True, timeout=60,
                           creationflags=0x08000000)
        os.unlink(t.name)
        still = [f for f in missing if not (Path(f) / "Jarvis.lnk").exists()]
        if still:
            print(f"[JARVIS] shortcuts: couldn't make them in {still}: {(r.stderr or r.stdout).strip()[:300]}",
                  file=sys.stderr)
    except Exception as e:
        print(f"[JARVIS] shortcuts (script): {e}", file=sys.stderr)


def set_start_with_windows(enabled: bool):
    data = _cfg_or_none()
    if data is None:
        raise RuntimeError("the settings file can't be read right now")
    was = bool(data.get("start_with_windows", True))
    data["start_with_windows"] = bool(enabled)
    CFG.write_text(json.dumps(data, indent=4), encoding="utf-8")
    try:
        if enabled:
            _make_shortcuts([str(STARTUP_DIR)])
            _tag([str(STARTUP_DIR)])
            if not (STARTUP_DIR / "Jarvis.lnk").exists():
                raise RuntimeError("Windows didn't let me add the shortcut that starts me")
        else:
            try:
                (STARTUP_DIR / "Jarvis.lnk").unlink()
            except FileNotFoundError:
                pass
    except Exception:
        data = _cfg_or_none()
        if data is not None:
            data["start_with_windows"] = was
            CFG.write_text(json.dumps(data, indent=4), encoding="utf-8")
        raise


def ensure_shortcuts():
    try:
        folders = [
            _shell_folder(0x10),
            _shell_folder(0x02) or str(Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" /
                                       "Start Menu" / "Programs"),
        ]
        cfg = _cfg_or_none()
        if cfg is None:
            pass
        elif cfg.get("start_with_windows", True):
            folders.append(str(STARTUP_DIR))
        else:
            try:
                (STARTUP_DIR / "Jarvis.lnk").unlink()
            except FileNotFoundError:
                pass
        _make_shortcuts([f for f in folders if f])
        _tag([f for f in folders if f])
    except Exception as e:
        print(f"[JARVIS] shortcut update skipped: {e}", file=sys.stderr)


def _tag(folders: list[str]):
    try:
        import app_icon
        for f in folders:
            p = Path(f) / "Jarvis.lnk"
            if p.exists():
                app_icon.tag_shortcut(p)
    except Exception as e:
        print(f"[JARVIS] shortcut id skipped: {e}", file=sys.stderr)
