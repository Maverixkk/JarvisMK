import asyncio
import hashlib
import json
import re
import secrets
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
API = "https://discord.com/api/v10"
PIN_LEN = 4
TIMEOUT = 90
GRACE = 900
MAX_TRIES = 3

_SENSITIVE = re.compile(
    r"\b(nuke|end[- ]?task|force[- ]?(close|quit|kill)|steel\s*door|barn\s*door|intruder|lock(\s|$|\bmy\b|\bthe\b)|"
    r"shut\s*down|restart\s+my|delete|remove|recycle|screenshot|screen\s*shot|what'?s on my screen|pc check|"
    r"\bip\b|ip address|my address|storage|how much space|disk|find|files?|open (the )?file|document|"
    r"read (my|the).*(message|dm|discord|email|mail)|unread|discord read|messages|gmail|email|inbox|calendar|"
    r"camera|webcam|password|bank|card|where do i live|where i live|my location)\b", re.I)

_token = ""
_owner = ""
_ch = ""
_log = lambda s: None
_session = None
_last_ok = 0.0
_gw_alive = False
_gw_started = False
_lock = threading.Lock()


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(updates: dict):
    d = _cfg()
    d.update(updates)
    try:
        CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    except Exception:
        pass


def has_pin() -> bool:
    c = _cfg()
    return bool(c.get("pin_hash") and c.get("pin_salt"))


def set_pin(pin: str) -> str:
    pin = re.sub(r"\D", "", pin or "")
    if len(pin) != PIN_LEN:
        return f"The PIN must be {PIN_LEN} digits, sir."
    salt = secrets.token_hex(8)
    h = hashlib.sha256((salt + pin).encode()).hexdigest()
    _save({"pin_hash": h, "pin_salt": salt})
    return "PIN set. Sensitive phone commands will ask for it now, sir."


def _check(pin: str) -> bool:
    c = _cfg()
    if not (c.get("pin_hash") and c.get("pin_salt")):
        return False
    return hashlib.sha256((c["pin_salt"] + pin).encode()).hexdigest() == c["pin_hash"]


def _wrong_count() -> int:
    return int(_cfg().get("pin_wrong", 0) or 0)


def _set_wrong(n: int):
    _save({"pin_wrong": max(0, n)})


def is_blocked() -> bool:
    return bool(_cfg().get("phone_blocked"))


def block():
    _save({"phone_blocked": True})


def unblock() -> str:
    _save({"phone_blocked": False, "pin_wrong": 0})
    return "Phone link unlocked, sir."


_SPY = re.compile(
    r"\b(screenshot|screen\s*shot|screen\s*cap|what'?s on (my |the )?screen|see (my|the) screen|show me (my|the) "
    r"screen|my screen|view (my|the) screen|camera|webcam|record (my |the )?(screen|camera)|watch (my|the) screen|"
    r"read (my|the|his|her|their).{0,15}(message|messages|dm|dms|discord|email|mail|text|texts|chat|chats|inbox)|"
    r"my (messages|dms|texts|emails|chats)|unread|listen (to|in|on)|my mic|my microphone|where am i|my location|"
    r"\bgps\b|track me|spy)\b", re.I)


def is_spy(text: str) -> bool:
    return bool(_SPY.search(text or ""))


def recently_ok() -> bool:
    return time.time() - _last_ok < GRACE


def touch():
    global _last_ok
    _last_ok = time.time()


_RELOCK = re.compile(r"(?i)^\W*(lock( the)?( phone)?( link)?|phone( link)? ?lock|secure( the)? phone( link)?|"
                     r"(re-?)?lock (the )?phone|reset (the )?pin|phone reset|re-?lock|require (my )?pin( again)?|"
                     r"lock it down|forget (my )?pin)\W*$")


def is_relock(text: str) -> bool:
    return bool(_RELOCK.match(text or ""))


def relock():
    global _last_ok
    _last_ok = 0.0


_http = None


def _req(method, path, **kw):
    global _http
    import requests
    if _http is None:
        _http = requests.Session()
        _http.headers.update({"Authorization": f"Bot {_token}", "User-Agent": "JarvisMK pinpad"})
    return _http.request(method, API + path, timeout=15, **kw)


def _pad_components():
    rows = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], ["clear", "0", "cancel"]]
    out = []
    for row in rows:
        btns = []
        for key in row:
            label = {"clear": "⌫", "cancel": "✕"}.get(key, key)
            style = 4 if key == "cancel" else 2 if key == "clear" else 1
            btns.append({"type": 2, "style": style, "label": label, "custom_id": f"pin_{key}"})
        out.append({"type": 1, "components": btns})
    return out


def _dots(n: int) -> str:
    return "Enter your PIN:  " + " ".join("●" if i < n else "○" for i in range(PIN_LEN))


def challenge(send, channel_id) -> bool:
    global _session, _last_ok, _ch
    _ch = channel_id
    if not has_pin():
        send("That needs your PIN, sir, but none is set — add one in my window (Connect accounts → Phone PIN).")
        return False
    if not _gw_alive:
        send("Sir, the keypad can't reach your phone right now (no live connection), so that one waits until it can.")
        return False
    try:
        r = _req("POST", f"/channels/{channel_id}/messages",
                 json={"content": _dots(0), "components": _pad_components()})
        msg_id = r.json().get("id")
        if not msg_id:
            return False
    except Exception as e:
        print(f"[Pinpad] couldn't show the keypad: {e}")
        return False
    done = threading.Event()
    with _lock:
        _session = {"msg": msg_id, "channel": channel_id, "digits": "", "tries": 0, "done": done, "ok": False}
    got = done.wait(TIMEOUT)
    with _lock:
        sess = _session
        _session = None
    try:
        _req("DELETE", f"/channels/{channel_id}/messages/{msg_id}")
    except Exception:
        pass
    if not got:
        send("PIN timed out, sir.")
        return False
    if sess and sess.get("ok"):
        _last_ok = time.time()
        return True
    return False


def _bg(fn, *a, **k):
    def run():
        try:
            fn(*a, **k)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


def _respond(interaction_id, interaction_token, content, keep=True):
    data = {"content": content, "components": _pad_components() if keep else []}
    _bg(_req, "POST", f"/interactions/{interaction_id}/{interaction_token}/callback", json={"type": 7, "data": data})


def _ack(interaction_id, interaction_token):
    _bg(_req, "POST", f"/interactions/{interaction_id}/{interaction_token}/callback", json={"type": 6})


_dots_job = {"want": None, "busy": False}


def _show_dots(sess, n: int):
    with _lock:
        _dots_job["want"] = (sess["channel"], sess["msg"], n)
        if _dots_job["busy"]:
            return
        _dots_job["busy"] = True

    def run():
        while True:
            with _lock:
                job, _dots_job["want"] = _dots_job["want"], None
                if job is None or _session is None:
                    _dots_job["busy"] = False
                    return
            ch, msg, k = job
            try:
                _req("PATCH", f"/channels/{ch}/messages/{msg}", json={"content": _dots(k)})
            except Exception:
                pass
    threading.Thread(target=run, daemon=True).start()


def _on_button(custom_id, user_id, interaction_id, interaction_token):
    if str(user_id) != str(_owner):
        try:
            _req("POST", f"/interactions/{interaction_id}/{interaction_token}/callback", json={"type": 6})
        except Exception:
            pass
        return
    with _lock:
        sess = _session
        if not sess:
            try:
                _req("POST", f"/interactions/{interaction_id}/{interaction_token}/callback", json={"type": 6})
            except Exception:
                pass
            return
        key = custom_id.replace("pin_", "")
        if key == "cancel":
            _respond(interaction_id, interaction_token, "Cancelled.", keep=False)
            sess["ok"] = False
            sess["done"].set()
            return
        if key == "clear":
            sess["digits"] = ""
        elif key.isdigit():
            sess["digits"] += key
        n = len(sess["digits"])
        if n < PIN_LEN:
            _ack(interaction_id, interaction_token)
            pending = n
        else:
            pending = None
    if pending is not None:
        _show_dots(sess, pending)
        return
    with _lock:
        if _session is not sess:
            return
        n = len(sess["digits"])
        if n >= PIN_LEN:
            if _check(sess["digits"]):
                _set_wrong(0)
                _respond(interaction_id, interaction_token, "✓", keep=False)
                sess["ok"] = True
                sess["done"].set()
                return
            wrong = _wrong_count() + 1
            _set_wrong(wrong)
            sess["digits"] = ""
            if wrong >= MAX_TRIES:
                block()
                _respond(interaction_id, interaction_token,
                         "Too many wrong PINs — phone control is locked. Unlock it at the PC "
                         "(tray icon → Unlock phone control).", keep=False)
                sess["ok"] = False
                sess["done"].set()
                return
            _respond(interaction_id, interaction_token, f"Wrong PIN ({MAX_TRIES - wrong} left).  " + _dots(0))
            return


async def _gateway():
    global _gw_alive
    import websockets
    url = "wss://gateway.discord.gg/?v=10&encoding=json"
    seq = None
    while True:
        try:
            async with websockets.connect(url, max_size=2**20) as ws:
                hello = json.loads(await ws.recv())
                interval = hello["d"]["heartbeat_interval"] / 1000

                async def beat():
                    while True:
                        await asyncio.sleep(interval)
                        await ws.send(json.dumps({"op": 1, "d": seq}))
                hb = asyncio.create_task(beat())
                await ws.send(json.dumps({"op": 2, "d": {
                    "token": _token, "intents": 0,
                    "properties": {"os": "windows", "browser": "jarvis", "device": "jarvis"}}}))
                _gw_alive = True
                try:
                    async for raw in ws:
                        m = json.loads(raw)
                        if m.get("s") is not None:
                            seq = m["s"]
                        if m.get("op") == 0 and m.get("t") == "INTERACTION_CREATE":
                            d = m["d"]
                            if d.get("type") == 3:
                                u = (d.get("member") or {}).get("user") or d.get("user") or {}
                                _on_button(d["data"]["custom_id"], u.get("id"), d["id"], d["token"])
                        elif m.get("op") in (7, 9):
                            break
                finally:
                    hb.cancel()
        except Exception as e:
            print(f"[Pinpad] gateway dropped ({type(e).__name__}); reconnecting")
        _gw_alive = False
        await asyncio.sleep(5)


def start(token: str, owner_id: str, log=None):
    global _token, _owner, _log, _gw_started
    _token, _owner = token, str(owner_id)
    _log = log or (lambda s: None)
    if _gw_started:
        return
    _gw_started = True

    def run():
        asyncio.new_event_loop().run_until_complete(_gateway())
    threading.Thread(target=run, daemon=True, name="pinpad-gateway").start()
    print("[Pinpad] keypad security on")
