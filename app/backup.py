"""DAILY BACKUP (Nov 14): a copy of his memory every day, the last 7 kept.

Once a day, while you're away from the PC or idle, he zips:
  * his second brain (the Obsidian vault: every note, plus Jarvis Memory.md), and
  * his own small data files in config/ (routines, birthdays, timers, what you switched off, the Control Center…)
    — never the keys / sign-in files (api_keys.json, *token*, credentials) and never big caches or models.
into JarvisMK\\backups\\Jarvis backup YYYY-MM-DD.zip. Only the newest 7 are kept.
"back up your memory" makes one now; "when was your last backup?" says when.
Nothing is ever restored automatically — restoring is a choice you make (the zip is a normal zip).
"""
import datetime
import threading
import time
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
DEST = BASE / "backups"
KEEP = 7
_lock = threading.Lock()
_SKIP_CFG = ("api_keys", "token", "credential", "secret", "password")
_SKIP_DIRS = {"memory_index", "embed_model", "voice_training", "activity_tmp", "clips", "__pycache__", "cache"}
MAX_FILE = 20 * 1024 * 1024


def _vault():
    try:
        import brain
        return brain.vault()
    except Exception:
        return None


def latest() -> Path | None:
    zs = sorted(DEST.glob("Jarvis backup *.zip"))
    return zs[-1] if zs else None


def make(now: datetime.datetime | None = None) -> str:
    now = now or datetime.datetime.now()
    with _lock:
        DEST.mkdir(exist_ok=True)
        out = DEST / f"Jarvis backup {now:%Y-%m-%d}.zip"
        tmp = out.with_suffix(".part")
        n = 0
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            v = _vault()
            if v and Path(v).exists():
                for p in Path(v).rglob("*"):
                    if p.is_file() and ".trash" not in p.parts and "workspace" not in p.name \
                            and p.stat().st_size <= MAX_FILE:
                        z.write(p, "vault/" + p.relative_to(v).as_posix())
                        n += 1
            cfg = BASE / "config"
            for p in cfg.rglob("*") if cfg.exists() else []:
                rel = p.relative_to(cfg)
                if not p.is_file() or set(rel.parts) & _SKIP_DIRS or p.stat().st_size > MAX_FILE:
                    continue
                if any(s in p.name.lower() for s in _SKIP_CFG) or p.suffix.lower() not in (".json", ".txt", ".md"):
                    continue
                z.write(p, "config/" + rel.as_posix())
                n += 1
        tmp.replace(out)
        for old in sorted(DEST.glob("Jarvis backup *.zip"))[:-KEEP]:
            try:
                old.unlink()
            except OSError:
                pass
    print(f"[Backup] 💾 {out.name}: {n} files")
    try:
        import self_aware
        self_aware.record("made the daily backup", f"{out.name}, {n} files")
    except Exception:
        pass
    return f"Backed up: {n} files, saved as {out.name} in my backups folder (the last {KEEP} days are kept)."


def status() -> str:
    z = latest()
    if not z:
        return "I haven't made a backup yet."
    when = datetime.datetime.fromtimestamp(z.stat().st_mtime)
    count = len(list(DEST.glob("Jarvis backup *.zip")))
    return f"Last backup: {when:%A %I:%M %p}".replace(" 0", " ") + f" ({count} kept, in JarvisMK\\backups)."


_started = [False]


def start(is_idle=lambda: True):
    if _started[0]:
        return
    _started[0] = True

    def loop():
        time.sleep(300)
        while True:
            try:
                z = latest()
                today = datetime.date.today().isoformat()
                if (not z or today not in z.name) and is_idle():
                    make()
            except Exception as e:
                print(f"[Backup] ⚠ {e}")
            time.sleep(1800)
    threading.Thread(target=loop, daemon=True, name="backup").start()


def backup(action: str = "status", **_) -> str:
    return make() if (action or "").lower() in ("now", "make", "backup", "run") else status()


TOOLS = {"backup": backup}
DECLARATIONS = [{
    "name": "backup",
    "description": ("Your daily backup of your memory (the vault) and your small settings files (never keys): "
                    "action 'now' = make one now ('back up your memory'); 'status' = when the last one was. "
                    "The last 7 days are kept in JarvisMK\\backups. Restoring is never automatic: tell them where "
                    "the zip is."),
    "parameters": {"type": "object", "properties": {"action": {"type": "string", "description": "now | status"}},
                   "required": ["action"]},
}]
