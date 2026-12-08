"""Obsidian, set up for Jarvis's memory.

Jarvis keeps his second brain as linked notes in a folder (Documents\\Jarvis Memory by default). Obsidian is the
app that shows those notes and the graph of how they connect. This module:

  - installs Obsidian (winget, or Obsidian's official installer from its GitHub releases as a fallback),
  - registers the memory folder as an Obsidian vault, so Obsidian opens straight into it (no "open folder" step),
  - opens the vault on request ("Jarvis, open your memory in Obsidian").

Run from the setup:  python obsidian.py --setup
"""
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

BASE = Path(__file__).resolve().parent
_NO_WINDOW = 0x08000000


def memory_folder() -> Path:
    try:
        cfg = json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        cfg = {}
    p = Path(cfg.get("brain_path") or (Path.home() / "Documents" / "Jarvis Memory"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def exe() -> str:
    for p in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Obsidian" / "Obsidian.exe",
              Path(os.environ.get("LOCALAPPDATA", "")) / "Obsidian" / "Obsidian.exe",
              Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Obsidian" / "Obsidian.exe",
              Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Obsidian" / "Obsidian.exe"):
        if p.exists():
            return str(p)
    return ""


def installed() -> bool:
    return bool(exe())


def _running() -> bool:
    try:
        import psutil
        return any((p.info["name"] or "").lower() == "obsidian.exe" for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def _install_winget() -> bool:
    try:
        subprocess.run(["winget", "install", "-e", "--id", "Obsidian.Obsidian", "--silent",
                        "--accept-package-agreements", "--accept-source-agreements"],
                       timeout=600, creationflags=_NO_WINDOW, capture_output=True)
    except Exception as e:
        print(f"[Obsidian] winget didn't work: {e}")
    return installed()


def _install_direct() -> bool:
    """Obsidian's official installer from github.com/obsidianmd/obsidian-releases (latest release)."""
    import requests
    rel = requests.get("https://api.github.com/repos/obsidianmd/obsidian-releases/releases/latest",
                       headers={"Accept": "application/vnd.github+json"}, timeout=15).json()
    asset = next((a for a in rel.get("assets", []) if re.fullmatch(r"Obsidian-[\d.]+\.exe", a.get("name", ""))), None)
    if not asset:
        return False
    path = Path(tempfile.gettempdir()) / asset["name"]
    with requests.get(asset["browser_download_url"], stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
    subprocess.run([str(path), "/S"], timeout=600)            # silent, just for this Windows user
    try:
        path.unlink()
    except OSError:
        pass
    return installed()


def install() -> str:
    """Install Obsidian if it isn't already. Returns a short status line."""
    if installed():
        return "Obsidian is installed ✓"
    print("[Obsidian] installing…")
    if _install_winget():
        return "Obsidian installed ✓"
    try:
        if _install_direct():
            return "Obsidian installed ✓"
    except Exception as e:
        print(f"[Obsidian] direct install failed: {e}")
    return "Couldn't install Obsidian automatically — get it from obsidian.md/download"


def register_vault(folder: Path | str | None = None) -> str:
    """Add the memory folder to Obsidian's vault list so it opens straight into it. Keeps any vaults they
    already have; only makes Jarvis's the one that opens if no other vault is set to open."""
    folder = Path(folder) if folder else memory_folder()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".obsidian").mkdir(exist_ok=True)
    try:
        import brain                                      # hub notes + graph colours, same as Jarvis makes
        brain.ensure_structure()
    except Exception:
        pass
    cfg_dir = Path(os.environ.get("APPDATA", str(Path.home()))) / "obsidian"
    cfg_file = cfg_dir / "obsidian.json"
    try:
        data = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    except Exception:
        data = {}
    vaults = data.setdefault("vaults", {})
    target = os.path.normcase(os.path.abspath(folder))
    vid = next((k for k, v in vaults.items() if os.path.normcase(os.path.abspath(v.get("path", ""))) == target), None)
    if not vid:
        vid = secrets.token_hex(8)
        vaults[vid] = {"path": str(folder), "ts": int(time.time() * 1000)}
    if not any(v.get("open") for v in vaults.values()):
        vaults[vid]["open"] = True
    if _running():
        return "Close Obsidian once so it picks up Jarvis's memory folder."   # it rewrites this file on exit
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(json.dumps(data), encoding="utf-8")
    return f"Memory folder linked to Obsidian ✓"


def open_vault(note: str = "") -> str:
    if not installed():
        return "Obsidian isn't installed. Run setup again or get it from obsidian.md/download."
    folder = memory_folder()
    register_vault(folder)
    target = folder / f"{note}.md" if note else folder
    try:
        os.startfile("obsidian://open?path=" + urllib.parse.quote(str(target), safe=""))
    except Exception:
        subprocess.Popen([exe()], close_fds=True)
    return "Opened my memory in Obsidian."


def obsidian(action: str = "open", note: str = "", **_) -> str:
    action = (action or "open").lower()
    if action == "install":
        r = install()
        if installed():
            r += ". " + register_vault()
        return r
    return open_vault(note)


TOOLS = {"obsidian": obsidian}
DECLARATIONS = [{
    "name": "obsidian",
    "description": ("Open your second brain (the memory notes you keep) in the Obsidian app — 'open your memory in "
                    "Obsidian', 'show me your notes', 'open my vault'. action 'open' (default; optional note = a note "
                    "name to jump to, e.g. 'Memory' or 'Daily/2026-10-25'); 'install' installs Obsidian if missing "
                    "and links your memory folder to it. For the glowing brain view inside your own window, the "
                    "user clicks 'Memory' instead."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "open | install"},
        "note": {"type": "string", "description": "optional note to open"}},
        "required": []},
}]


if __name__ == "__main__":
    if "--setup" in sys.argv:
        print(install())
        if installed():
            print(register_vault())
    else:
        print(open_vault())
