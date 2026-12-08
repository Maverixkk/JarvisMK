"""'Undo that' (Nov 30, b310): puts back the last thing Jarvis did on the PC, if it was in the last 10 minutes.

Owner, Nov 30: one command that reverses his last action: reopens an app he closed, puts the volume back, brings
back a closed tab.

What can be undone:  an app he closed (opened again) · tabs he closed (opened again) · "minimize everything"
(windows back) · a level he changed (volume, brightness, one app's volume, the audio device, dark / light mode,
power mode: the same as "change it back").
Never: messages he sent, files he deleted (those went to the Recycle Bin), anything older than 10 minutes.
With nothing to undo, "undo that" goes to the AI like before (it may have meant Ctrl+Z in an app).
"""
import os
import time

WINDOW = 10 * 60
_last = [None]          # (kind, data, label, at)


def record(kind: str, data, label: str = ""):
    """Something he just did that can be put back: kind 'app' (list of .exe paths), 'tabs' (list of urls),
    'windows' (minimize everything)."""
    if data is None and kind != "windows":
        return
    _last[0] = (kind, data, label or kind, time.time())


def _level_at() -> float:
    try:
        from actions import quick_commands as qc
        return float(qc.LEVEL[1] or 0)
    except Exception:
        return 0.0


def can_undo() -> bool:
    now = time.time()
    rec = _last[0]
    return bool((rec and now - rec[3] < WINDOW) or (_level_at() and now - _level_at() < WINDOW))


def undo(**_) -> str:
    now = time.time()
    rec = _last[0]
    if rec and now - rec[3] >= WINDOW:
        rec = None
    lvl = _level_at()
    if lvl and now - lvl < WINDOW and (rec is None or lvl > rec[3]):
        from actions import quick_commands as qc
        r = qc.change_back()
        if r:
            return r
    if rec is None:
        return "There's nothing I did in the last few minutes that I can undo, sir."
    _last[0] = None
    kind, data, label, _at = rec
    if kind == "app":
        opened, failed = [], []
        for exe in list(data or [])[:4]:
            try:
                os.startfile(exe)
                opened.append(os.path.splitext(os.path.basename(exe))[0])
            except Exception:
                failed.append(os.path.splitext(os.path.basename(exe))[0])
        if opened:
            return f"Opened {label} again." + (f" Couldn't reopen {', '.join(failed)}." if failed else "")
        return f"I couldn't open {label} again, sir."
    if kind == "tabs":
        import webbrowser
        urls = [u for u in (data or []) if u and u.startswith(("http://", "https://"))][:10]
        for u in urls:
            try:
                webbrowser.open(u)
            except Exception:
                pass
        if not urls:
            return "I couldn't get those tabs back, sir. Ctrl+Shift+T in the browser brings them back."
        return f"Opened {len(urls)} tab{'s' if len(urls) != 1 else ''} again."
    if kind == "windows":
        from actions import direct_control as dc
        return dc.window("bring_back")
    return "There's nothing I can undo right now, sir."


TOOLS = {"undo_last": undo}
DECLARATIONS = [
    {"name": "undo_last",
     "description": ("Undo the last thing YOU (Jarvis) did on the PC in the last 10 minutes: reopen apps you closed, "
                     "reopen browser tabs you closed, bring back windows you minimized, or put a level you changed "
                     "(volume, brightness, an app's volume, audio device, dark / light mode, power mode) back. Use for "
                     "'undo that', 'put that back', 'reverse what you did'. Not for the user's own edits in an app "
                     "(that's Ctrl+Z). Can't undo sent messages or deleted files."),
     "parameters": {"type": "object", "properties": {}, "required": []}},
]
