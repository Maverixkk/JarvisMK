import glob
import os
import subprocess
import threading
from pathlib import Path

_scan_lock = threading.Lock()


def has_malwarebytes() -> bool:
    for k in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(k, "")
        if base and (Path(base) / "Malwarebytes").exists():
            return True
    return False


def _mpcmdrun() -> str:
    pd = os.environ.get("ProgramData", r"C:\ProgramData")
    found = sorted(glob.glob(os.path.join(pd, "Microsoft", "Windows Defender", "Platform", "*", "MpCmdRun.exe")))
    if found:
        return found[-1]
    p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windows Defender" / "MpCmdRun.exe"
    return str(p) if p.exists() else ""


def defender_scan(report, label: str = "Virus scan") -> bool:
    exe = _mpcmdrun()
    if not exe:
        _open_windows_security()
        report(f"{label}: Windows Defender isn't available here (another antivirus may be in charge), so I opened "
               f"Windows Security instead.")
        return False
    if not _scan_lock.acquire(blocking=False):
        report(f"{label}: a scan is already running — I'll tell you when it's done.")
        return False

    def run():
        try:
            r = subprocess.run([exe, "-Scan", "-ScanType", "1"], capture_output=True, text=True,
                               timeout=60 * 60, creationflags=0x08000000)
            print(f"[VirusScan] Defender exit {r.returncode}: {(r.stdout or '')[-300:]}")
            if r.returncode == 0:
                report(f"{label}: Windows Defender finished the quick scan. No threats found.")
            elif r.returncode == 2:
                report(f"{label}: Windows Defender found threat(s) and dealt with them (removed or quarantined). "
                       f"Details are in Windows Security → Protection history.")
            else:
                _open_windows_security()
                report(f"{label}: Windows Defender couldn't run the scan (code {r.returncode}), so I opened Windows "
                       f"Security — press Quick scan there.")
        except subprocess.TimeoutExpired:
            report(f"{label}: the scan is taking over an hour. Check Windows Security when you're back.")
        except Exception as e:
            report(f"{label}: the scan hit a problem ({e}).")
        finally:
            _scan_lock.release()
    threading.Thread(target=run, daemon=True, name="defender-scan").start()
    return True


def _open_windows_security():
    try:
        os.startfile("windowsdefender://threat/")
    except Exception:
        pass


def _tell(text: str):
    try:
        from actions import pc_files
        pc_files._tell(text)
    except Exception:
        print(f"[VirusScan] {text}")


def check_for_viruses() -> tuple[str, str]:
    if defender_scan(_tell, "Virus check"):
        return ("Windows Defender quick scan started in the background.",
                "Running a virus scan with Windows Defender, sir. I'll tell you what it finds.")
    return ("Couldn't start a Windows Defender scan.", "I couldn't start the scan, sir — I opened Windows Security.")
