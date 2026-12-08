"""What you and Jarvis are in the middle of right now (Dec 2, b326).

He said Jarvis is "terrible at context". Between requests Jarvis only had the raw recent lines, so a short ask like
"do it", "that one" or "send it again" had to be guessed from them. This keeps one short note of the job in progress
(the topic, what's done, what's waiting, any instruction he gave for it), rewritten by the fast model after every
answer that went through the AI, and sends it with every request.

Instant commands don't update it (no AI call for those). Keyless mode never calls it. Kept in memory only: nothing is
saved to disk, so incognito keeps nothing either (after a restart the old conversation carries over as before).
"""
import threading
import time

FORGET_AFTER = 30 * 60      # 30 min with no AI answer: whatever it was is probably over, so it's not sent any more
_lock = threading.Lock()
_state = {"line": "", "at": 0.0}

_SYS = ("You keep ONE short note of what a voice assistant (Jarvis) and its user are in the middle of RIGHT NOW. "
        "You get the note so far and the newest exchange. Write the new note: the task or topic, what's done, what's "
        "still waiting (a question Jarvis asked, a job not finished, something to do after) and any instruction the "
        "user gave for this task, in their words where short. If the newest exchange starts something unrelated, "
        "replace the note. Only what the exchange says: never guess, never judge the user. Max 45 words, plain "
        "sentences, no lead-in. If nothing is ongoing (a one-off question that's answered), reply NONE.")


def update(user: str, reply: str):
    """Rewrite the note from the newest exchange (run in the background after an AI answer)."""
    user, reply = (user or "").strip(), (reply or "").strip()
    if not user:
        return
    try:
        import no_ai
        if no_ai.on():
            return
    except Exception:
        pass
    with _lock:                                            # (one at a time: answers in a row are read in order)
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
