"""Virus scans and the coding session for PCs that don't have the owner's exact apps.

Malwarebytes is used when it's installed. When it isn't, Windows Defender (built into Windows) runs a quick scan
in the background — no window, works even while the PC is locked — and removes / quarantines anything it finds
by itself. The result is reported when it finishes.
"""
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
    """Path to Windows Defender's command-line scanner (the newest platform copy first)."""
    pd = os.environ.get("ProgramData", r"C:\ProgramData")
    found = sorted(glob.glob(os.path.join(pd, "Microsoft", "Windows Defender", "Platform", "*", "MpCmdRun.exe")))
    if found:
        return found[-1]
    p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windows Defender" / "MpCmdRun.exe"
    return str(p) if p.exists() else ""


def defender_scan(report, label: str = "Virus scan") -> bool:
    """Start a Windows Defender quick scan in the background; report(text) is called with the result.
    Returns False if a scan is already running or Defender isn't available (report() is told why)."""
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
    """The 'check for viruses' command when Malwarebytes isn't installed. (done, what he says)"""
    if defender_scan(_tell, "Virus check"):
        return ("Windows Defender quick scan started in the background.",
                "Running a virus scan with Windows Defender, sir. I'll tell you what it finds.")
    return ("Couldn't start a Windows Defender scan.", "I couldn't start the scan, sir — I opened Windows Security.")


# ── coding session ────────────────────────────────────────────────────────────
def _vscode() -> bool:
    la, pf = os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", "")
    return any(Path(p).exists() for p in (Path(la) / "Programs" / "Microsoft VS Code" / "Code.exe",
                                          Path(pf) / "Microsoft VS Code" / "Code.exe"))


def _roblox_studio() -> bool:
    la = os.environ.get("LOCALAPPDATA", "")
    return bool(glob.glob(os.path.join(la, "Roblox", "Versions", "*", "RobloxStudioBeta.exe")))


def coding_session(**_) -> str:
    """Open Claude, plus VS Code and Roblox Studio if they're installed. Missing apps are just skipped."""
    from actions import direct_control as dc
    from actions import pc_files
    done = []
    if pc_files._running("claude"):
        dc._focus_window(["claude"])
        done.append("Claude is open")
    else:
        r = dc.open_app("Claude")
        done.append("Claude opened" if not pc_files.dc_failed(r) else "Claude isn't installed (claude.ai/download)")
    if _vscode():
        if pc_files._running("code"):
            done.append("VS Code is open")
        else:
            r = dc.open_app("Visual Studio Code")
            done.append("VS Code opened" if not pc_files.dc_failed(r) else "VS Code didn't open")
    if _roblox_studio():
        if pc_files._running("robloxstudiobeta", "robloxstudio"):
            done.append("Roblox Studio is open")
        else:
            r = dc.open_app("Roblox Studio")
            done.append("Roblox Studio opened" if not pc_files.dc_failed(r) else "Roblox Studio didn't open")
    return "Coding session: " + "; ".join(done) + "."
