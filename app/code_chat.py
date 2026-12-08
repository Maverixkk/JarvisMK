"""b363 (Dec 6, owner: "make code mode make a fresh chat, but the old chat stays there in the regular mode when you
switch back, and make code chats save well your code chat not chats, but have an option thats easily there called
fresh chat and when you click it it starts a new chat").

ONE code chat, kept apart from the regular one and saved to config/code_chat.json so it's still there after a
restart:
  history  what the AI re-reads (main swaps it in for Code mode; old pictures and thinking are dropped when saved)
  shown    what the chat window shows (who, text), so the window can be rebuilt
  folder   the project folder it was working in (connected again when you come back)
"Fresh chat" empties it (the project notes in his memory stay: that's what carries over).
"""
import json
import os
import threading
import time
from pathlib import Path

FILE = Path(__file__).resolve().parent / "config" / "code_chat.json"
MAX_SHOWN = 300
_lock = threading.RLock()
_st = {"loaded": False, "history": [], "shown": [], "folder": "", "started": 0.0, "gen": 0}


def gen() -> int:
    """Goes up on every Fresh chat, so a request still running can't save the old chat back over the new one."""
    return _st["gen"]
FRESH = [None]          # (window) fn(): the code chat was emptied: clear what's on screen


def _plain(block):
    """An API block (SDK object or dict) as a plain dict that can be saved; None = leave it out."""
    if hasattr(block, "model_dump"):
        try:
            block = block.model_dump(exclude_none=True)
        except Exception:
            block = {"type": getattr(block, "type", "text"), "text": getattr(block, "text", "")}
    if not isinstance(block, dict):
        return None
    t = block.get("type")
    if t in ("thinking", "redacted_thinking"):             # (an old signature can be refused later)
        return None
    if t == "image":
        return {"type": "text", "text": "[a picture was here; it isn't kept]"}
    if t == "tool_result" and isinstance(block.get("content"), list):
        inner = [c for c in (_plain(c) for c in block["content"]) if c]
        block = dict(block, content=inner or [{"type": "text", "text": "(done)"}])
    return block


def _plain_history(history: list) -> list:
    out = []
    for m in history or []:
        c = m.get("content")
        if isinstance(c, list):
            blocks = [b for b in (_plain(b) for b in c) if b]
            if not blocks:
                blocks = [{"type": "text", "text": "(done)"}]
            out.append({"role": m.get("role"), "content": blocks})
        else:
            out.append({"role": m.get("role"), "content": c if isinstance(c, str) else str(c)})
    return out


def _load():
    if _st["loaded"]:
        return
    _st["loaded"] = True
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        _st["history"] = d.get("history") if isinstance(d.get("history"), list) else []
        _st["shown"] = [tuple(x) for x in d.get("shown", []) if isinstance(x, list) and len(x) == 2]
        _st["folder"] = str(d.get("folder") or "")
        _st["started"] = float(d.get("started") or 0)
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"[CodeChat] couldn't read the saved code chat: {e}")


def _write():
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"history": _st["history"], "shown": [list(x) for x in _st["shown"]],
                                   "folder": _st["folder"], "started": _st["started"], "saved": time.time()},
                                  ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, FILE)                               # (a crash mid-save never leaves half a file)
    except Exception as e:
        print(f"[CodeChat] couldn't save the code chat: {e}")


def _incognito() -> bool:
    try:
        import incognito
        return incognito.on()
    except Exception:
        return False


def history() -> list:
    with _lock:
        _load()
        return list(_st["history"])


def shown() -> list:
    with _lock:
        _load()
        return list(_st["shown"])


def folder() -> str:
    with _lock:
        _load()
        return _st["folder"]


def empty() -> bool:
    with _lock:
        _load()
        return not _st["history"] and not _st["shown"]


def save_history(hist: list, folder_: str | None = None):
    """(main, after each Code mode request) what the AI re-reads, saved."""
    with _lock:
        _load()
        _st["history"] = _plain_history(hist)
        if folder_ is not None:
            _st["folder"] = folder_
        if not _st["started"]:
            _st["started"] = time.time()
        if not _incognito():
            _write()


def add_shown(who: str, text: str):
    """(window) a line shown in the code chat."""
    with _lock:
        _load()
        _st["shown"].append((who, text))
        _st["shown"] = _st["shown"][-MAX_SHOWN:]
        if not _incognito():
            _write()


def set_folder(folder_: str):
    with _lock:
        _load()
        if folder_ != _st["folder"]:
            _st["folder"] = folder_ or ""
            if not _incognito():
                _write()


def fresh():
    """Start a new code chat: the old one is gone (his project notes and lessons stay)."""
    with _lock:
        _load()
        _st.update(history=[], shown=[], started=time.time(), gen=_st["gen"] + 1)
        _write()
    fn = FRESH[0]
    if fn:
        try:
            fn()
        except Exception as e:
            print(f"[CodeChat] fresh: {e}")
