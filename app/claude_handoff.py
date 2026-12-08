"""ASK CLAUDE — hand a job to the Claude app by voice, then get told when it's done.

  "Jarvis, have Claude fix the save bug in my Roblox game"
     -> opens / finds the Claude app, puts the task in the chat that's open (or a new chat if you say so),
        sends it, and watches. When Claude stops working, he reads Claude's answer, sums it up in one line,
        and tells you — out loud if you're at the PC, on your phone (Discord DM) if you've been away.
  "Tell me when Claude finishes"  -> just watches the chat that's already working.
  "Is Claude done?"               -> checks right now.

No mouse: it uses the app's own buttons and text box (Windows UI Automation, like app_control) and pastes the
text. "Working" = Claude's Stop button is showing; "done" = it's gone (checked twice, so a short pause between
steps doesn't count). Gives up after 3 hours.
"""
import re
import threading
import time

POLL = 4.0
_STOP_RE = re.compile(r"^stop( response| generating| claude)?$", re.I)
_SEND_RE = re.compile(r"^send( message| prompt)?$", re.I)
_INPUT_RE = re.compile(r"prompt|reply|message|help you|write|ask|talk", re.I)
_NEW_RE = re.compile(r"^new chat$", re.I)
_CHROME = re.compile(r"^(copy|retry|edit|share|good response|bad response|claude can make mistakes.*|"
                     r"please double-check responses\.?|claude|minimize|maximize|restore|close|new chat|"
                     r"show sidebar|hide sidebar|search|settings|send message|stop response)$", re.I)
_watch = {"thread": None, "task": "", "since": 0.0, "notify": "auto", "stop": threading.Event()}


def _window(start: bool = True):
    from actions import app_control as ac
    hwnd = ac._find_window("Claude")
    if hwnd or not start:
        return hwnd
    from actions import direct_control as dc
    dc.open_app(app_name="Claude")
    for _ in range(40):                                   # up to ~20 s for it to start
        time.sleep(0.5)
        hwnd = ac._find_window("Claude")
        if hwnd:
            time.sleep(2.0)                               # let the page finish loading
            return hwnd
    return None


def _controls(hwnd, types):
    from actions import app_control as ac
    return ac._controls_full(hwnd, types)


def _busy(hwnd) -> bool:
    from actions import app_control as ac
    return any(_STOP_RE.match(n.strip()) for n, *_ in ac._controls(hwnd, ac.PRESSABLE))


def _texts(hwnd) -> list[str]:
    """Every piece of text in the window, in order (the conversation is in there)."""
    from actions import app_control as ac
    uia, mod = ac._uia()
    root = uia.ElementFromHandle(hwnd)
    cond = uia.CreatePropertyCondition(ac.CTYPE_PROP, 50020)          # Text
    found = root.FindAll(4, cond)
    out = []
    for i in range(min(found.Length, 4000)):
        try:
            n = (found.GetElement(i).CurrentName or "").strip()
            if n and not _CHROME.match(n):
                out.append(n)
        except Exception:
            continue
    return out


def last_answer(hwnd, task: str = "") -> str:
    """Claude's latest answer: the text after your task (or the last stretch of the chat)."""
    texts = _texts(hwnd)
    if not texts:
        return ""
    start = 0
    if task:
        key = re.sub(r"\s+", " ", task.strip())[:40].lower()
        hits = [i for i, t in enumerate(texts) if key and key[:25] in re.sub(r"\s+", " ", t).lower()]
        if hits:
            start = hits[-1] + 1
    answer = texts[start:] if start else texts[-60:]
    return re.sub(r"\s+", " ", " ".join(answer)).strip()[-6000:]


# Nov 17 (owner: "the automatic thingy that tells you something is sent from Jarvis doesn't even work"): it never
# existed; what Jarvis pasted into Claude was only the request itself. Now every message he sends Claude starts with
# this line, so Claude knows it came through Jarvis (said out loud, so words can be misheard) and not typed. No name
# in it on purpose (friend builds share this file).
TAG = "[Sent from Jarvis, my voice assistant. If I said it out loud, a word or two may be misheard.]"


def tagged(task: str) -> str:
    t = (task or "").strip()
    if not t or re.search(r"sent from jarvis", t[:200], re.I):
        return t                                          # (already says so)
    return f"{TAG}\n\n{t}"


def send(task: str, new_chat: bool = False) -> str:
    from actions import app_control as ac
    from actions import winutil
    hwnd = _window(start=True)
    if not hwnd:
        return "Couldn't open the Claude app."
    uia, mod = ac._uia()
    winutil.bring_to_front(hwnd)
    if new_chat:
        hit = ac._pick(_controls(hwnd, ac.PRESSABLE), "New chat")
        if hit and _NEW_RE.match(hit[1].strip()):
            ac._activate(hit[3], mod)
            time.sleep(1.2)
    if _busy(hwnd):
        return "Claude is still working on something in that chat — wait for it, or say 'in a new chat'."
    edits = _controls(hwnd, [ac.EDIT])
    box = next((e for e in reversed(edits) if _INPUT_RE.search(e[0])), None) or (edits[-1] if edits else None)
    if box is None:
        names = "; ".join(n for n, *_ in _controls(hwnd, ac.PRESSABLE)[:25])
        return f"Couldn't find Claude's message box (the app showed: {names or 'nothing'})."
    el = box[3]
    try:
        el.SetFocus()
    except Exception:
        pass
    time.sleep(0.15)
    winutil.paste_text(tagged(task))
    time.sleep(0.4)
    sent = False
    hit = next(((n, ct, en, e) for n, ct, en, e in _controls(hwnd, ac.PRESSABLE) if _SEND_RE.match(n.strip()) and en), None)
    if hit:
        sent = bool(ac._activate(hit[3], mod))
    if not sent:
        winutil.keys("enter")
    for _ in range(20):                                   # did it start? (Stop button appears)
        time.sleep(0.5)
        if _busy(hwnd):
            return "sent"
    return "sent (couldn't see Claude start yet — I'll keep watching)"


def _summarise(task: str, answer: str) -> str:
    if not answer:
        return "Claude's finished."
    try:
        import claude_client as cc
        line = cc.complete(f"Task given to Claude: {task or '(the one already running)'}\n\nClaude's answer:\n{answer}",
                           system="Sum up what Claude did or found in ONE short spoken sentence (max 25 words), "
                                  "starting with 'Claude's done:'. Mention if it needs the user (a question, a publish, "
                                  "an error). No markdown.", max_tokens=80).strip()
        return line or "Claude's finished."
    except Exception:
        return "Claude's finished."


def _away() -> bool:
    try:
        import assistant
        return assistant._idle_seconds() > 300
    except Exception:
        return False


def _watch_loop(notice, task, notify, stop):
    hwnd = _window(start=False)
    seen_busy, idle_polls, t0 = False, 0, time.time()
    while not stop.is_set() and time.time() - t0 < 3 * 3600:
        time.sleep(POLL)
        try:
            hwnd = hwnd or _window(start=False)
            if not hwnd:
                continue
            if _busy(hwnd):
                seen_busy, idle_polls = True, 0
                continue
            idle_polls += 1
            if idle_polls >= 2 and (seen_busy or time.time() - t0 > 30):
                break
        except Exception as e:
            print(f"[Claude hand-off] ⚠️ {e}")
    if stop.is_set():
        return
    answer = ""
    try:
        answer = last_answer(hwnd, task) if hwnd else ""
    except Exception as e:
        print(f"[Claude hand-off] couldn't read the answer: {e}")
    line = _summarise(task, answer)
    print(f"[Claude hand-off] ✅ {line}")
    phone = notify == "phone" or (notify == "auto" and _away())
    if phone or notify == "both":
        try:
            import phone_link
            if phone_link.configured():
                phone_link.send_to_phone(action="message", text=line)
                if notify != "both":
                    return
        except Exception as e:
            print(f"[Claude hand-off] phone ping failed: {e}")
    notice(line, note="Claude finished a task the user handed it")
    _watch["thread"] = None


def ask_claude(action: str = "send", task: str = "", new_chat: bool = False, notify: str = "auto", _notice=None, **_) -> str:
    action = (action or "send").lower()
    if action == "status":
        hwnd = _window(start=False)
        if not hwnd:
            return "The Claude app isn't open."
        return "Claude is still working." if _busy(hwnd) else "Claude isn't working on anything right now."
    if action == "cancel_watch":
        _watch["stop"].set()
        return "Stopped watching Claude."
    if action == "send":
        if not (task or "").strip():
            return "What should Claude do?"
        r = send(task.strip(), bool(new_chat))
        if not r.startswith("sent"):
            return r
    elif action != "watch":
        return "ask_claude actions: send | watch | status | cancel_watch."
    if _notice is None:
        return "Sent to Claude." if action == "send" else "Can't watch right now."
    _watch["stop"].set()                                   # one watcher at a time
    stop = threading.Event()
    _watch.update(stop=stop, task=task if action == "send" else "", since=time.time(), notify=notify or "auto")
    th = threading.Thread(target=_watch_loop, args=(_notice, _watch["task"], _watch["notify"], stop), daemon=True,
                          name="claude-watch")
    _watch["thread"] = th
    th.start()
    where = {"phone": " (on your phone)", "voice": " (out loud)", "both": " (out loud and on your phone)"}.get(
        notify, " (out loud, or on your phone if you're away)")
    return (f"Sent to Claude{' in a new chat' if new_chat else ''}. I'll tell you when it's done{where}."
            if action == "send" else f"Watching Claude — I'll tell you when it finishes{where}.")


DECLARATION = {
    "name": "ask_claude",
    "description": ("Send a message to the Claude app ('tell Claude this …', 'paste this into Claude', 'send Claude …': "
                    "task = their message as they said it) or hand it a job and get told when it's done: 'have Claude fix the save bug in Crate a "
                    "Brainrot', 'ask Claude to …' (action send, task = their request in their words, as a clear "
                    "instruction to Claude). 'Tell me / ping me when Claude finishes' = action watch. 'Is Claude done?' "
                    "= status. Goes into the chat that's open unless they say a new chat. notify: phone if they say "
                    "phone / they're leaving, voice if they say tell me, otherwise auto (phone if they're away)."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "send | watch | status | cancel_watch"},
        "task": {"type": "STRING", "description": "what Claude should do (for send)"},
        "new_chat": {"type": "BOOLEAN", "description": "true only if they ask for a new / fresh chat"},
        "notify": {"type": "STRING", "description": "auto (default) | voice | phone | both"}},
        "required": ["action"]},
}


TOOLS = {"ask_claude": ask_claude}
DECLARATIONS = [DECLARATION]
