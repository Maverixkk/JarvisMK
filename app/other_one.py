"""'NO, THE OTHER ONE' (Nov 9): when he picks the wrong window, sound device, monitor or app, you don't have to say
the whole thing again. Each pick he makes from several close matches leaves its runners-up here for two minutes;
"no, the other one" / "wrong one" / "not that one" undoes the wrong pick where it can and takes the next one.
Saying it again goes to the one after that.
"""
import threading
import time

WINDOW = 120.0
_lock = threading.Lock()
_last = {}            # kind, label, options (names), at, try (fn name -> result), undo (fn -> None)
_busy = threading.Event()   # while trying the next one, its own pick doesn't replace this list


def offer(kind: str, chosen: str, options: list, try_fn, undo_fn=None):
    """A pick was made: remember the alternatives (best first, not including the one chosen)."""
    if _busy.is_set():
        return
    opts = [o for o in dict.fromkeys(options) if o and o != chosen]
    with _lock:
        _last.clear()
        if opts:
            _last.update(kind=kind, chosen=chosen, options=opts, at=time.time(), try_fn=try_fn, undo_fn=undo_fn)


def clear():
    if _busy.is_set():
        return
    with _lock:
        _last.clear()


def pending() -> bool:
    return bool(_last) and time.time() - _last.get("at", 0) < WINDOW


def next_one(**_) -> str:
    with _lock:
        if not pending():
            return "The other what? Tell me which one you meant."
        opts = _last["options"]
        pick = opts.pop(0)
        wrong = _last["chosen"]
        try_fn, undo_fn = _last["try_fn"], _last["undo_fn"]
        _last["chosen"], _last["at"] = pick, time.time()
        if not opts:
            remaining = False
        else:
            remaining = True
    if undo_fn:
        try:
            undo_fn(wrong)
        except Exception as e:
            print(f"[OtherOne] undo {wrong}: {e}")
    _busy.set()
    try:
        r = str(try_fn(pick))
    except Exception as e:
        r = f"Couldn't switch to {pick}: {e}"
    finally:
        _busy.clear()
    if not remaining:
        with _lock:
            _last.clear()
    return r


TOOLS = {"other_one": next_one}
DECLARATIONS = [{
    "name": "other_one",
    "description": ("'No, the other one' / 'wrong one' / 'not that one' right after you picked a window, speakers / "
                    "headphones, a monitor or an app: undoes the wrong pick and takes the next closest match."),
    "parameters": {"type": "object", "properties": {}},
}]
