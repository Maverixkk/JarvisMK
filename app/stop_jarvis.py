"""Stop every running Jarvis started from this folder (used by STOP/RESTART_JARVIS.bat)."""
import os
from pathlib import Path

import psutil

BASE = str(Path(__file__).resolve().parent).lower()
me = psutil.Process()
skip = {me.pid} | {p.pid for p in me.parents()}
killed = 0
for p in psutil.process_iter(["name", "cmdline", "cwd", "exe"]):
    try:
        if p.pid in skip or "python" not in (p.info["name"] or "").lower():
            continue
        cmd = " ".join(p.info["cmdline"] or []).lower()
        here = BASE in cmd or (p.info["cwd"] or "").lower() == BASE or BASE in (p.info["exe"] or "").lower()
        try:                                     # (also through the old folder name, after a rename)
            import versions
            here = here or versions.is_me_cmdline(p.info["cmdline"] or [], p.info["cwd"] or "")
        except Exception:
            pass
        if "main.py" in cmd and here:
            for child in p.children(recursive=True):
                child.kill()
            p.kill()
            killed += 1
    except psutil.Error:
        continue
print(f"Stopped {killed} Jarvis process(es).")
