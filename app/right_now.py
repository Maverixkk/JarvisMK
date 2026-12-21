import threading
import time

FORGET_AFTER = 30 * 60
_lock = threading.Lock()
_state = {"line": "", "at": 0.0}

_SYS = ("You keep ONE short note of what a voice assistant (Jarvis) and its user are in the middle of RIGHT NOW. "
        "You get the note so far and the newest exchange. Write the new note: the task or topic, what's done, what's "
        "still waiting (a question Jarvis asked, a job not finished, something to do after) and any instruction the "
        "user gave for this task, in their words where short. If the newest exchange starts something unrelated, "
        "replace the note. Only what the exchange says: never guess, never judge the user. Max 45 words, plain "
        "sentences, no lead-in. If nothing is ongoing (a one-off question that's answered), reply NONE.")


def update(user: str, reply: str):
    user, reply = (user or "").strip(), (reply or "").strip()
    if not user:
        return
    try:
        import no_ai
        if no_ai.on():
            return
    except Exception:
        pass
    with _lock:
        prev = _state["line"] if time.time() - _state["at"] < FORGET_AFTER else ""
        try:
            import claude_client as cc
            out = cc.complete((f"NOTE SO FAR: {prev}\n" if prev else "NOTE SO FAR: (none)\n")
                              + f"NEWEST EXCHANGE:\nUser: {user[:500]}\nJarvis: {reply[:500]}",
                              system=_SYS, max_tokens=120).strip()
        except Exception as e:
            print(f"[Right now] ⚠ {e}")
            return
        if not out or out.upper().startswith("NONE"):
            _state.update(line="", at=time.time())
            print("[Right now] (nothing ongoing)")
            return
        line = " ".join(out.split())[:400]
        _state.update(line=line, at=time.time())
        print(f"[Right now] 🧭 {line}")


def update_async(user: str, reply: str):
    threading.Thread(target=update, args=(user, reply), daemon=True, name="right-now").start()


def context_line() -> str:
    line = _state["line"]
    if not line or time.time() - _state["at"] > FORGET_AFTER:
        return ""
    return ("[What you and the user are in the middle of right now. Read short asks ('do it', 'that one', 'again', "
            f"'send it') against this first] {line}\n")
