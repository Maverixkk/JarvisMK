import json
import subprocess
import sys
import time
from pathlib import Path

import psutil

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
CHECK = 1.5
GRACE = 12


def armed() -> bool:
    try:
        return bool(json.loads(CFG.read_text(encoding="utf-8")).get("system_lock_armed"))
    except Exception:
        return True


def jarvis_running() -> bool:
    base = str(BASE).lower()
    for p in psutil.process_iter(["name", "cmdline", "cwd"]):
        try:
            if "python" not in (p.info["name"] or "").lower():
                continue
            cmd = " ".join(p.info["cmdline"] or []).lower()
            if "main.py" in cmd and (base in cmd or (p.info["cwd"] or "").lower() == base):
                return True
            if "main.py" in cmd:
                main = (BASE / "main.py").resolve()
                for a in p.info["cmdline"] or []:
                    if a.lower().endswith("main.py"):
                        try:
                            q = Path(a) if Path(a).is_absolute() else Path(p.info["cwd"] or "") / a
                            if q.resolve() == main:
                                return True
                        except Exception:
                            pass
        except psutil.Error:
            continue
    return False


def start_jarvis():
    py = Path(sys.executable)
    if py.name.lower() == "python.exe" and py.with_name("pythonw.exe").exists():
        py = py.with_name("pythonw.exe")
    subprocess.Popen([str(py), str(BASE / "main.py"), "--restarted"], cwd=str(BASE),
                     creationflags=0x00000008 | 0x00000200, close_fds=True)


def main():
    missing = 0
    while armed():
        if jarvis_running():
            missing = 0
        else:
            missing += 1
            if missing >= 2:
                start_jarvis()
                missing = 0
                time.sleep(GRACE)
                continue
        time.sleep(CHECK)


if __name__ == "__main__":
    main()
