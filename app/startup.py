"""Shortcuts: Desktop, Start menu, and (optionally) Startup so Jarvis runs when Windows starts.

All of them launch Jarvis straight into the tray (pythonw, no console window).
The "start with Windows" choice is stored in config/api_keys.json as "start_with_windows".
"""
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


def start_with_windows() -> bool:
    return bool(_cfg().get("start_with_windows", True))      # on by default


def _shell_folder(csidl: int) -> str:
    """A Windows folder (Desktop, Start menu, Startup) straight from Windows, no PowerShell needed."""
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


def _make_shortcuts(folders: list[str]):
    """Dec 7 (b371, owner: "Jarvis isn't even an app you can open… if I search discord I see the discord app, I
    should see the Jarvis app"): on a new laptop the Start menu shortcut never appeared. It was made by a PowerShell
    with a short time limit and any failure was thrown away. Now: a longer limit, the result is checked, failures
    are logged, and if PowerShell can't do it a small Windows script makes it instead."""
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
    # the fallback: the same shortcut from a tiny VBScript (Windows Script Host, no PowerShell)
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
    data = _cfg()
    data["start_with_windows"] = bool(enabled)
    CFG.write_text(json.dumps(data, indent=4), encoding="utf-8")
    if enabled:
        _make_shortcuts([str(STARTUP_DIR)])
    else:
        try:
            (STARTUP_DIR / "Jarvis.lnk").unlink()
        except FileNotFoundError:
            pass


def ensure_shortcuts():
    """Called on every launch: keeps Desktop/Start-menu (and Startup, if enabled) shortcuts current."""
    try:
        folders = [
            _shell_folder(0x10),                                    # the Desktop (OneDrive's one too)
            _shell_folder(0x02) or str(Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" /
                                       "Start Menu" / "Programs"),   # the Start menu: what Windows search finds
        ]
        if start_with_windows():
            folders.append(str(STARTUP_DIR))
        else:
            try:
                (STARTUP_DIR / "Jarvis.lnk").unlink()
            except FileNotFoundError:
                pass
        _make_shortcuts([f for f in folders if f])
    except Exception as e:
        print(f"[JARVIS] shortcut update skipped: {e}", file=sys.stderr)
