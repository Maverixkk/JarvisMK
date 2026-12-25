import json
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "last_setup.json"
_SKIP = {"jarvis", "jarvismk", "claude", "file explorer", "windows explorer", "task manager", "settings",
         "search", "start", "lock screen", "snipping tool", "windows default lock screen"}
_started = False


def _current_apps() -> list[str]:
    try:
        import awareness
        out = []
        for app, _titles in awareness.open_apps():
            if app and app.lower() not in _SKIP:
                out.append(app)
        return out
    except Exception:
        return []


def _saved() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _keep_last():
    d = _saved()
    b = d.get("before") or {}
    if not d.get("apps") or (b.get("reason") == "steel door" and time.time() - b.get("at", 0) < 12 * 3600):
        return
    d["before"] = {k: d.get(k) for k in ("at", "reason", "apps")}
    try:
        FILE.write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass


def snapshot_now(reason: str = "") -> int:
    apps = _current_apps()
    if not apps:
        return 0
    d = {"at": time.time(), "reason": reason, "apps": apps}
    before = _saved().get("before")
    if reason == "steel door":
        before = dict(d)
    if before:
        d["before"] = before
    try:
        FILE.write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass
    return len(apps)


def _loop():
    while True:
        try:
            snapshot_now("auto")
        except Exception as e:
            print(f"[Workspace] ⚠️ {e}")
        time.sleep(60)


def start():
    global _started
    if _started:
        return
    _started = True
    _keep_last()
    threading.Thread(target=_loop, daemon=True, name="workspace").start()
    print("[Workspace] remembering what you have open")


def restore_setup(**_) -> str:
    data = _saved()
    if not data:
        return "I don't have a saved setup to bring back, sir."
    apps = (data.get("before") or {}).get("apps") or data.get("apps") or []
    if not apps:
        return "I didn't have anything saved to reopen, sir."
    from actions import direct_control as dc
    from actions import pc_files
    try:
        import awareness
        running = {a.lower() for a, _ in awareness.open_apps()}
    except Exception:
        running = set()
    opened, failed = [], []
    for app in apps:
        if app.lower() in running:
            continue
        try:
            r = dc.open_app(app_name=app)
            if pc_files.dc_failed(r):
                failed.append(app)
            else:
                opened.append(app)
            time.sleep(0.4)
        except Exception:
            failed.append(app)
    if not opened and not failed:
        return "Everything from last time is already open, sir."
    msg = ""
    if opened:
        msg = "Bringing back " + ", ".join(opened[:8]) + ", sir."
    if failed:
        msg += (" " if msg else "") + "Couldn't reopen " + ", ".join(failed[:5]) + "."
    return msg.strip()


TOOLS = {"restore_setup": restore_setup}
DECLARATIONS = [{
    "name": "restore_setup",
    "description": ("Reopen the apps the user had open before a restart or steel-door lockdown ('where was I?', "
                    "'restore my setup', 'bring back what I had open', 'open everything from before'). Browsers "
                    "restore their own tabs."),
    "parameters": {"type": "object", "properties": {}},
}]
