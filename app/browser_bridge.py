"""THE JARVIS BROWSER EXTENSION — Jarvis's side (Nov 8: "make an extension for Opera… that helps read and collect
info", "collect what you comment on stuff to get to know you better", "if you delete a search history it deletes
his memory of that search too").

Before, Jarvis could only look at the browser from outside (window titles, history files, Windows accessibility,
which browsers often hide). The extension sits inside the browser and talks to him here.

- Only this PC: a tiny connection on 127.0.0.1 that only the extension can use (it needs the secret in the
  extension's own token.js, which Jarvis writes the first time; web pages can't read it). Nothing leaves the PC.
- Jarvis asks the extension: what's on the current tab (page text, the YouTube video and channel), the open tabs,
  close / switch tabs, and YouTube Music (their playlists, play one, play / pause / next, what's playing).
- The extension tells Jarvis: comments they post (YouTube, Reddit, X), which he learns from — saved in config,
  turned into things he knows about them every few comments; and history they delete, which he forgets too.
"""
import base64
import hashlib
import json
import re
import secrets
import socket
import struct
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
EXT_DIR = BASE / "browser_extension"
TOKEN_FILE = EXT_DIR / "token.js"
COMMENTS = BASE / "config" / "browser_comments.json"
WATCHES = BASE / "config" / "browser_watches.json"
TIME_FILE = BASE / "config" / "browser_time.json"

# set by main.py: say something now / say it when he's free / did they press Stop
on_speak = None
on_notice = None
is_stopped = lambda: False
PORT = 47821
_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
LEARN_EVERY = 6                                       # comments between "what did that tell me about them"

_lock = threading.Lock()
_conns: list = []                                     # connected extensions, newest last
_pending: dict = {}                                   # id -> [Event, reply]
_next_id = [0]
_started = [False]
STATUS = {"error": "", "browser": "", "since": 0.0, "denied_at": 0.0, "denied_browser": "", "denied_why": ""}
_denied_logged = [0.0]


class BridgeError(Exception):
    pass


# ── the secret the extension shows to prove it's the extension ─────────────────────────────────────────────────
def token() -> str:
    try:
        m = re.search(r'token:\s*"([0-9a-f]{32})"', TOKEN_FILE.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    except OSError:
        pass
    t = secrets.token_hex(16)
    try:
        EXT_DIR.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text("// Written by Jarvis on this PC. Private: it's what lets this extension talk to him.\n"
                              f'self.JARVIS = {{ port: {PORT}, token: "{t}" }};\n', encoding="utf-8")
    except OSError as e:
        print(f"[Browser ext] couldn't write the extension's key: {e}")
    return t


# ── a very small WebSocket server (text messages only) ────────────────────────────────────────────────────────
class _Conn:
    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.send_lock = threading.Lock()
        self.ok = False                               # True once it showed the right token
        self.browser = ""
        self.alive = True

    def send(self, obj: dict):
        data = json.dumps(obj).encode("utf-8")
        n = len(data)
        head = bytes([0x81]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536
                                else bytes([127]) + struct.pack(">Q", n))
        with self.send_lock:
            self.sock.sendall(head + data)

    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("closed")
            buf += chunk
        return buf

    def read_message(self) -> str | None:
        """One whole text message (fragments joined), answering pings on the way. None = closed."""
        parts = b""
        while True:
            b1, b2 = self._recv_exact(2)
            op, masked, n = b1 & 0x0F, b2 & 0x80, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            if n > 8_000_000:
                raise ConnectionError("message too big")
            mask = self._recv_exact(4) if masked else b"\0\0\0\0"
            payload = bytes(c ^ mask[i % 4] for i, c in enumerate(self._recv_exact(n)))
            if op == 8:
                return None
            if op == 9:
                with self.send_lock:
                    self.sock.sendall(bytes([0x8A, len(payload[:125])]) + payload[:125])
                continue
            if op == 10:
                continue
            parts += payload
            if b1 & 0x80:
                return parts.decode("utf-8", "replace")


def _handshake(sock: socket.socket) -> bool:
    sock.settimeout(5)
    req = b""
    while b"\r\n\r\n" not in req and len(req) < 16384:
        chunk = sock.recv(4096)
        if not chunk:
            return False
        req += chunk
    head = req.split(b"\r\n\r\n", 1)[0].decode("latin-1")
    h = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in head.split("\r\n")[1:])}
    origin = h.get("origin", "")
    # only a browser extension (never a web page, whose origin is https://…) — and then it still needs the token
    if not origin.startswith(("chrome-extension://", "extension://")) \
            or "websocket" not in h.get("upgrade", "").lower() or "sec-websocket-key" not in h:
        sock.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
        return False
    accept = base64.b64encode(hashlib.sha1((h["sec-websocket-key"] + _GUID).encode()).digest()).decode()
    sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
    sock.settimeout(None)
    return True


def _serve(conn: _Conn):
    want = token()
    try:
        while conn.alive:
            raw = conn.read_message()
            if raw is None:
                break
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if not conn.ok:
                if msg.get("type") == "hello" and secrets.compare_digest(str(msg.get("token", "")), want):
                    conn.ok = True
                    conn.browser = str(msg.get("browser") or "")[:40]
                    with _lock:
                        _conns.append(conn)
                    STATUS.update(browser=conn.browser, since=time.time(), error="")
                    conn.send({"type": "welcome"})
                    print(f"[Browser ext] 🧩 connected ({conn.browser or 'browser'})")
                else:
                    # Nov 21: this used to be silent, so "the extension isn't connected" had no clue in the log.
                    # A wrong key = the browser has an OLD copy of the extension loaded (another folder).
                    hello = msg.get("type") == "hello"
                    STATUS.update(denied_at=time.time(), denied_browser=str(msg.get("browser") or "")[:40],
                                  denied_why="old key" if hello else "no hello")
                    if time.time() - _denied_logged[0] > 600:
                        _denied_logged[0] = time.time()
                        print(f"[Browser ext] ✋ turned away a connection from {STATUS['denied_browser'] or 'a browser'}: "
                              + ("it has an OLD copy of the extension loaded (wrong key). Load it again from "
                                 f"{EXT_DIR}" if hello else "it didn't say hello"))
                    conn.send({"type": "denied"})
                    break
                continue
            _handle(conn, msg)
    except (OSError, ConnectionError):
        pass
    finally:
        conn.alive = False
        with _lock:
            if conn in _conns:
                _conns.remove(conn)
        try:
            conn.sock.close()
        except OSError:
            pass
        if conn.ok:
            print("[Browser ext] disconnected")


def _handle(conn: _Conn, msg: dict):
    t = msg.get("type")
    if t == "ping":
        conn.send({"type": "pong"})
    elif t == "reply":
        with _lock:
            slot = _pending.get(msg.get("id"))
        if slot:
            slot[1] = msg
            slot[0].set()
    elif t == "event":
        kind, data = msg.get("kind"), msg.get("data") or {}
        try:
            if kind == "comment":
                add_comment(data)
            elif kind == "usage":
                add_usage(data.get("day", ""), data.get("totals") or {})
            elif kind == "history_removed":
                import taste
                taste.forget_urls(data.get("urls") or [], everything=bool(data.get("all")))
        except Exception as e:
            print(f"[Browser ext] {kind}: {e}")


def _accept_loop(srv: socket.socket):
    while True:
        try:
            sock, addr = srv.accept()
        except OSError:
            time.sleep(1)
            continue
        if addr[0] != "127.0.0.1":
            sock.close()
            continue

        def go(s=sock):
            try:
                if _handshake(s):
                    _serve(_Conn(s))
                else:
                    s.close()
            except OSError:
                try:
                    s.close()
                except OSError:
                    pass
        threading.Thread(target=go, daemon=True, name="browser-ext").start()


def start():
    """Listen for the extension (once). Safe to call more than once."""
    if _started[0]:
        return
    _started[0] = True
    token()

    def listen():
        # Right after a restart the old Jarvis may still be closing (and its old connections linger), so keep trying
        # for a minute. Windows: exclusive, so nothing else can take the port; elsewhere: allow the quick rebind.
        for attempt in range(20):
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                else:
                    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                srv.bind(("127.0.0.1", PORT))
                srv.listen(5)
            except OSError as e:
                srv.close()
                STATUS["error"] = f"port {PORT} is busy ({e})"
                if attempt == 0:
                    print(f"[Browser ext] port {PORT} is busy, trying again for a minute")
                time.sleep(3)
                continue
            STATUS["error"] = ""
            _accept_loop(srv)
            return
        print(f"[Browser ext] can't listen: {STATUS['error']}")
    threading.Thread(target=listen, daemon=True, name="browser-ext-listen").start()
    threading.Thread(target=_watch_loop, daemon=True, name="browser-watches").start()


def not_connected_why() -> str:
    """What to tell you when the extension isn't connected (Nov 21: say WHY, so it can be fixed)."""
    if time.time() - (STATUS.get("denied_at") or 0) < 300 and STATUS.get("denied_why") == "old key":
        return (f"The Jarvis browser extension isn't connected: {STATUS.get('denied_browser') or 'your browser'} has an old "
                f"copy of it loaded. Remove that one and load the extension again from {EXT_DIR} "
                "(the browser's Extensions page, Developer mode, Load unpacked).")
    if STATUS.get("error"):
        return f"The Jarvis browser extension isn't connected: Jarvis can't listen for it ({STATUS['error']})."
    # b370: plain words first: what it needs, what still works without it, and how to add it
    return ("That needs the Jarvis browser extension, which isn't on in your browser. (Listing, switching and closing "
            "tabs work without it.) To add it: open your browser's Extensions page, turn on Developer mode, choose "
            f"Load unpacked and pick {EXT_DIR}.")


def connected() -> bool:
    with _lock:
        return any(c.alive and c.ok for c in _conns)


def ask(cmd: str, args: dict | None = None, timeout: float = 10.0):
    """Ask the extension to do something; returns its result or raises BridgeError."""
    with _lock:
        live = [c for c in _conns if c.alive and c.ok]
        if not live:
            raise BridgeError(not_connected_why())
        conn = live[-1]
        _next_id[0] += 1
        mid = _next_id[0]
        slot = [threading.Event(), None]
        _pending[mid] = slot
    try:
        conn.send({"type": "cmd", "id": mid, "cmd": cmd, "args": args or {}})
        if not slot[0].wait(timeout):
            raise BridgeError(f"The browser extension didn't answer ({cmd}).")
        r = slot[1] or {}
        if not r.get("ok"):
            raise BridgeError(r.get("error") or f"The browser extension couldn't do that ({cmd}).")
        return r.get("result")
    except OSError as e:
        raise BridgeError(f"Lost the browser extension ({e}).")
    finally:
        with _lock:
            _pending.pop(mid, None)


def tab_info() -> dict:
    """{url, title, site, video, channel, channel_url, selection} of the tab they're looking at ({} if unknown)."""
    try:
        return ask("tab_info", {"text": False}) or {}
    except BridgeError:
        return {}


# ── comments: what they post, and what Jarvis learns from it ──────────────────────────────────────────────────
def _load_comments() -> dict:
    try:
        return json.loads(COMMENTS.read_text(encoding="utf-8"))
    except Exception:
        return {"comments": [], "learned_upto": 0}


def _save_comments(d: dict):
    try:
        COMMENTS.parent.mkdir(exist_ok=True)
        COMMENTS.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        print(f"[Browser ext] couldn't save comments: {e}")


def add_comment(c: dict):
    text = re.sub(r"\s+", " ", str(c.get("text") or "")).strip()
    if len(text) < 2:
        return
    item = {"text": text[:2000], "site": str(c.get("site") or "")[:40], "page": str(c.get("page") or "")[:200],
            "url": str(c.get("url") or "")[:300], "channel": str(c.get("channel") or "")[:100],
            "replying_to": str(c.get("replying_to") or "")[:300], "at": float(c.get("at") or time.time())}
    with _lock:
        d = _load_comments()
        if any(x["text"] == item["text"] and abs(x["at"] - item["at"]) < 120 for x in d["comments"][-20:]):
            return
        d["comments"].append(item)
        cut = max(0, len(d["comments"]) - 1000)
        d["comments"] = d["comments"][cut:]
        d["learned_upto"] = max(0, int(d.get("learned_upto", 0)) - cut)
        _save_comments(d)
        due = len(d["comments"]) - d["learned_upto"] >= LEARN_EVERY
    print(f"[Browser ext] 💬 saved a comment you posted on {item['site'] or 'a site'}")
    if due:
        threading.Thread(target=learn_from_comments, daemon=True, name="learn-comments").start()


_learning = threading.Lock()


def learn_from_comments() -> int:
    """Turn the comments since last time into a few lasting things Jarvis knows about them (Jarvis Memory)."""
    if not _learning.acquire(blocking=False):
        return 0
    try:
        with _lock:
            d = _load_comments()
            new = d["comments"][d.get("learned_upto", 0):]
        if not new:
            return 0
        listing = "\n".join(
            f"- on {c['site']}" + (f" ({c['page'][:90]}" + (f" by {c['channel']}" if c.get("channel") else "") + ")"
                                    if c.get("page") else "")
            + (f", replying to \"{c['replying_to'][:120]}\"" if c.get("replying_to") else "")
            + f": \"{c['text'][:400]}\"" for c in new[-40:])
        import claude_client as cc
        j = cc.complete_json(
            "COMMENTS THEY POSTED (newest last):\n" + listing,
            system=("These are comments the user posted online. Pull out at most 4 LASTING things about them worth "
                    "remembering to know them better: interests, games/shows/creators they follow, opinions they "
                    "hold, their sense of humour, things they're working on. Only things the comments clearly show; "
                    "nothing about other people; nothing one-off; nothing about health, money or anything private. "
                    "Each one a short plain sentence about 'they'. Return ONLY JSON: "
                    "{\"facts\": [{\"statement\": \"...\", \"topics\": [\"...\"]}]}  (an empty list is fine)."),
            max_tokens=600) or {}
        facts = (j.get("facts") if isinstance(j, dict) else j) or []
        import brain
        saved = 0
        for f in facts[:4]:
            st = (f.get("statement") or "").strip() if isinstance(f, dict) else str(f).strip()
            if len(st.split()) >= 4:
                brain.learn("fact", st + " (from their comments)", [t for t in (f.get("topics") or [])[:2]]
                            if isinstance(f, dict) else None)
                saved += 1
        with _lock:
            d2 = _load_comments()
            d2["learned_upto"] = len(d2["comments"])
            _save_comments(d2)
        print(f"[Browser ext] 🧠 learned {saved} thing(s) from {len(new)} comment(s)")
        return saved
    except Exception as e:
        print(f"[Browser ext] learning from comments failed: {e}")
        return 0
    finally:
        _learning.release()


# ── video: ask about it, jump to a part, control it ──────────────────────────────────────────────────────────
def _clock(sec) -> str:
    sec = int(sec or 0)
    h, m, x = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{x:02d}" if h else f"{m}:{x:02d}"


def _secs(v) -> float | None:
    """'1:23' / '1:02:03' / '83' / 83 -> seconds."""
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v or "").strip().lower().replace("s", "")
    if re.fullmatch(r"\d+(?::\d{1,2}){1,2}", t):
        out = 0
        for part in t.split(":"):
            out = out * 60 + int(part)
        return float(out)
    try:
        return float(t)
    except ValueError:
        return None


def video(op: str = "info", value=None) -> str:
    op = (op or "info").lower()
    if op in ("seek", "jump", "goto", "go_to"):
        op, value = "seek", _secs(value)
        if value is None:
            return "Jump to when? Give a time like 4:30."
    elif op in ("skip", "forward", "back", "rewind"):
        n = _secs(value) or (10 if op in ("back", "rewind") else 10)
        value, op = (-abs(n) if op in ("back", "rewind") or n < 0 else abs(n)), "skip"
    try:
        r = ask("video", {"op": op, "value": value}) or {}
    except BridgeError as e:
        return str(e)
    where = f"{_clock(r.get('time'))}" + (f" of {_clock(r['duration'])}" if r.get("duration") else "")
    if op == "speed":
        return f"Speed {r.get('rate', 1):g}x."
    if op in ("seek", "skip"):
        return f"At {where}."
    if op in ("pause", "play", "toggle"):
        return "Paused." if r.get("paused") else "Playing."
    return (f"'{r.get('title', '')}': {where}, " + ("paused" if r.get("paused") else "playing")
            + (f", {r['rate']:g}x speed" if r.get("rate", 1) != 1 else "") + ".")


def transcript() -> str:
    """The YouTube video in their browser, as text with times, for answering about it / finding a moment."""
    try:
        r = ask("yt_transcript", timeout=25) or {}
    except BridgeError as e:
        return str(e)
    head = f"VIDEO: {r.get('title', '')}" + (f" by {r['channel']}" if r.get("channel") else "") \
        + (f" ({_clock(r['duration'])} long)" if r.get("duration") else "")
    chapters = "".join(f"\n  {c['time']} {c['title']}" for c in r.get("chapters") or [])
    lines = r.get("lines") or []
    if not lines:
        return (head + (f"\nCHAPTERS:{chapters}" if chapters else "") +
                "\nThis video has no captions or transcript, so I can't see what's said in it.")
    blocks, cur, start = [], [], None
    for t, txt in lines:                                  # ~20-second blocks keep it short
        if start is None:
            start = t
        cur.append(txt)
        if t - start >= 20:
            blocks.append(f"[{_clock(start)}] " + " ".join(cur))
            cur, start = [], None
    if cur:
        blocks.append(f"[{_clock(start)}] " + " ".join(cur))
    body = "\n".join(blocks)
    cut = len(body) > 40000
    return (head + (f"\nCHAPTERS:{chapters}" if chapters else "") + "\nTRANSCRIPT" + (" (first part only)" if cut else "")
            + ":\n" + body[:40000] + "\n(To jump to a moment, call browser_video action=seek value='m:ss' with the "
            "time from the transcript. 'Skip the intro' = the second chapter, or where the real content starts.)")


# ── "skip to the part about the boss fight" (Nov 12) ─────────────────────────────────────────────────────────
_STOPW = set("the a an about where when he she they talks talk talking says say said mentions mention part bit to of "
             "in on and or it is was that this video some".split())


def _words(s: str) -> list:
    return [w for w in re.findall(r"[a-z0-9']+", (s or "").lower()) if w not in _STOPW and len(w) > 1]


def find_moment(query: str):
    """(seconds, why) for the moment in the YouTube video that's about `query`, or (None, reason).
    Chapters first, then the words in the captions, then (if needed) the AI reads the transcript."""
    try:
        r = ask("yt_transcript", timeout=25) or {}
    except BridgeError as e:
        return None, str(e)
    want = _words(query)
    if not want:
        return None, "The part about what?"
    best = None
    for c in r.get("chapters") or []:                    # a chapter called "Boss fight"
        hit = sum(1 for w in want if w in _words(c.get("title", "")))
        if hit and (best is None or hit > best[0]):
            best = (hit, _secs(c.get("time")), f"the chapter '{c.get('title')}'")
    if best and best[0] >= max(1, len(want) - (len(want) > 2)):
        return best[1], best[2]
    lines = r.get("lines") or []
    if not lines:
        return (best[1], best[2]) if best else (None, "This video has no captions or chapters, so I can't find that part.")
    windows = []                                         # ~25-second windows of captions
    i = 0
    while i < len(lines):
        t0, txt = lines[i], []
        j = i
        while j < len(lines) and lines[j][0] - t0[0] < 25:
            txt.append(lines[j][1])
            j += 1
        windows.append((t0[0], " ".join(txt)))
        i = max(i + 1, (i + j) // 2)
    scored = []
    for t, txt in windows:
        ws = _words(txt)
        hit = sum(1 for w in want if any(x == w or x.startswith(w) or w.startswith(x) and len(x) > 3 for x in ws))
        if hit:
            scored.append((hit, -t, t, txt))
    scored.sort(reverse=True)
    def exact(t0):                                       # the caption line in that window where it's said
        best_l = None
        for t, txt in lines:
            if t0 <= t < t0 + 25:
                ws = _words(txt)
                hit = sum(1 for w in want if any(x == w or x.startswith(w) or w.startswith(x) and len(x) > 3 for x in ws))
                if hit and (best_l is None or hit > best_l[0]):
                    best_l = (hit, t, txt)
        return (best_l[1], best_l[2]) if best_l else (t0, "")
    if scored and scored[0][0] == len(want):
        t, txt = exact(scored[0][2])
        return max(0, t - 2), "where it says: " + (txt or scored[0][3])[:80]
    try:                                                 # not said in those words: let the AI read it
        import claude_client as cc
        body = "\n".join(f"[{_clock(t)}] {x}" for t, x in windows)
        if len(body) > 30000:
            body = body[:30000]
        ans = cc.complete(f"Find: {query}\n\nCHAPTERS: " + "; ".join(f"{c['time']} {c['title']}" for c in r.get("chapters") or [])
                          + "\n\nTRANSCRIPT:\n" + body,
                          system="You find moments in a video transcript. Answer with ONLY the time (m:ss or h:mm:ss) "
                                 "where the asked-for part starts, or NONE if it isn't in the video.", max_tokens=12).strip()
        m = re.search(r"\d+(?::\d{1,2}){1,2}", ans or "")
        if m:
            return _secs(m.group(0)), "from the transcript"
    except Exception as e:
        print(f"[Browser ext] find moment: {e}")
    if scored:
        t, txt = exact(scored[0][2])
        return max(0, t - 2), "the closest match: " + (txt or scored[0][3])[:80]
    return None, f"I couldn't find a part about {query} in this video."


def skip_to_part(query: str) -> str:
    t, why = find_moment(query)
    if t is None:
        return why
    r = video("seek", int(t))
    return f"Skipped to {_clock(int(t))}, {why}." if r.startswith("At ") else r


# ── reading: aloud, quiz, notes / save to brain ───────────────────────────────────────────────────────────────
def _chunks(text: str, size: int = 380) -> list:
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+|\n+", text):
        sent = sent.strip()
        if not sent:
            continue
        if len(cur) + len(sent) > size and cur:
            parts.append(cur)
            cur = ""
        cur = (cur + " " + sent).strip()
    if cur:
        parts.append(cur)
    return parts


def read_aloud() -> str:
    try:
        r = ask("tab_info", {"text": True}, timeout=12) or {}
    except BridgeError as e:
        return str(e)
    text = r.get("selection") or r.get("text") or ""
    if not text.strip():
        return "There's nothing on this page I can read out."
    try:
        import voice_io
        if voice_io.quiet_enabled():
            return ("Quiet mode is on, so you can't read it out loud. Tell them in a few words to say 'quiet mode off' "
                    "first.")
    except Exception:
        pass
    if on_speak is None:
        return "Here's the text to read out loud:\n" + text[:6000]
    spoke = 0
    for part in _chunks(text[:20000]):
        if is_stopped():
            return "Stopped reading (they pressed Stop). Say nothing."
        on_speak(part)
        spoke += 1
    return f"Read it all out loud already ({spoke} parts). Don't repeat it; say nothing, or one short line at most."


def _page_or_error():
    r = ask("tab_info", {"text": True}, timeout=12) or {}
    text = (r.get("selection") or r.get("text") or "").strip()
    if not r.get("url"):
        raise BridgeError("I can't see a tab in your browser right now.")
    if not text:
        raise BridgeError("I can't read anything on that page.")
    return r, text


def quiz_page() -> str:
    try:
        info = ask("tab_info", {"text": False}, timeout=12) or {}
    except BridgeError as e:
        return str(e)
    if re.search(r"youtube\.com/(?:watch|shorts/|live/)|youtu\.be/", info.get("url") or ""):
        tr = transcript()                                  # (Nov 12) a video: quiz from what's SAID in it
        if "\nTRANSCRIPT" in tr:
            title = info.get("title", "").replace(" - YouTube", "")[:80]
            return (f"QUIZ MATERIAL — the YouTube video they have open:\n{tr[:30000]}\n\nQuiz them on THIS video: "
                    f"call quiz_me action=start with topic=\"{title}\", then ask questions only from what is said "
                    "in the transcript above (not the comments or the page around it).")
        if "no captions" in tr:
            return (tr + "\nTell them this video has no captions, so you can't quiz them on what's said in it "
                    "(offer to quiz them on the topic in general instead).")
    try:
        r, text = _page_or_error()
    except BridgeError as e:
        return str(e)
    return (f"QUIZ MATERIAL — the page they have open: {r.get('title', '')}\n{text[:15000]}\n\nQuiz them on THIS page: "
            f"call quiz_me action=start with topic=\"{r.get('title', '')[:80]}\", then ask questions only from the "
            "material above.")


def save_page(kind: str = "summary") -> str:
    """'Save this to my brain' / 'make notes from this': a note in Jarvis's memory folder they can find later."""
    try:
        r, text = _page_or_error()
    except BridgeError as e:
        return str(e)
    import brain
    import claude_client as cc
    v = brain.vault()
    if not v:
        return "There's no memory folder to save it in."
    notes = kind == "notes"
    try:
        body = cc.complete(
            f"PAGE: {r.get('title', '')}\nURL: {r.get('url', '')}\n\n{text[:20000]}",
            system=("Write study notes from this page: short headings and bullet points with every key fact, name, "
                    "date and definition. Markdown, no intro." if notes else
                    "Summarise this page for someone's personal notes: 2-3 sentences on what it is, then the key "
                    "points as bullets (facts, names, numbers worth remembering). Markdown, no intro."),
            max_tokens=1500).strip()
    except Exception as e:
        return f"I couldn't write the notes ({e})."
    title = brain._title(re.sub(r"\s+[-–|]\s+[^-–|]{2,40}$", "", r.get("title") or "Saved page"))[:90] or "Saved page"
    folder = v / ("Notes" if notes else "Saved Pages")
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{title}.md"
    when = time.strftime("%Y-%m-%d")
    f.write_text(f"# {title}\n\nType: [[{'Notes' if notes else 'Saved Pages'}]] · saved {when}\n"
                 f"Source: {r.get('url', '')}\n\n{body}\n", encoding="utf-8")
    try:
        brain.touch("Notes" if notes else "Saved Pages", "Hubs", f"[[{title}]]")
    except Exception:
        pass
    return (f"Saved to their memory as '{title}' ({'Notes' if notes else 'Saved Pages'}). They can ask about it any "
            "time (brain_search finds it). Tell them in a few words; don't read the notes out unless asked.")


# ── watching pages ─────────────────────────────────────────────────────────────────────────────────────────────
EVERY = {"price": 60 * 60, "change": 15 * 60, "live": 5 * 60, "text": 10 * 60, "number": 10 * 60}
# (Nov 14, "watch anything"): text = when the page says something (or stops saying it: gone=True, e.g. "Sold out"
# going away = back in stock); number = when a number on the page (the one after look_for, e.g. "followers")
# goes above / below a value. And when the browser isn't open, pages are checked directly instead (no sign-in).


def _plain_probe(url: str) -> dict:
    """The page without the browser (public pages only: no cookies, no JavaScript)."""
    import html as _h
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                               "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
                                               "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "ignore")
    m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
    body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    body = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li|h\d|tr)>", "\n", body)
    text = _h.unescape(re.sub(r"<[^>]+>", " ", body))
    text = "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines() if ln.strip())
    price = None
    for pm in (re.search(r'"price"\s*:\s*"?(\d+(?:[.,]\d{1,2})?)', raw),
               re.search(r'(?:product:price:amount|og:price:amount)["\'][^>]*content=["\'](\d+(?:\.\d{1,2})?)', raw)):
        if pm:
            price = {"price": float(pm.group(1).replace(",", ".")), "currency": ""}
            break
    return {"title": _h.unescape(m.group(1).strip()) if m else url, "price": price, "text": text[:30000],
            "live": bool(re.search(r'"isLiveBroadcast"\s*:\s*true|"isLiveNow"\s*:\s*true', raw))}


def _probe(url: str, kind: str, timeout: float) -> dict:
    """Through the browser when it's open (signed in, JavaScript pages); otherwise directly."""
    if connected():
        try:
            r = ask("probe", {"url": url, "kind": "change" if kind in ("text", "number") else kind},
                    timeout=timeout) or {}
            r["_via"] = "browser"
            return r
        except BridgeError:
            pass
    r = _plain_probe(url)
    r["_via"] = "plain"
    return r


def _number_after(text: str, label: str):
    """The number next to a label: '12,345 followers', 'Followers: 12.3K', 'players online 4,210'."""
    lab = re.escape(label.strip())
    num = r"(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?\b"
    m = re.search(num + r"\s*" + lab, text, re.I) or re.search(lab + r"\W{0,4}" + num, text, re.I)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return v * {"k": 1e3, "m": 1e6}.get((m.group(2) or "").lower(), 1)
_wlock = threading.Lock()


def _load_watches() -> list:
    try:
        return json.loads(WATCHES.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_watches(ws: list):
    try:
        WATCHES.parent.mkdir(exist_ok=True)
        WATCHES.write_text(json.dumps(ws, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        print(f"[Browser ext] couldn't save watches: {e}")


def _norm(text: str) -> list:
    """Page text as lines, without the numbers that change all the time (views, likes, '3 minutes ago')."""
    out = []
    for ln in (text or "").splitlines():
        ln = re.sub(r"\d+", "#", re.sub(r"\s+", " ", ln)).strip()
        if len(ln) > 2:
            out.append(ln)
    return out


def _live_url(url: str) -> str:
    m = re.match(r"^(https?://(?:www\.)?youtube\.com/(?:@[\w.-]+|channel/[\w-]+|c/[\w-]+))/?(?:featured|videos|streams)?/?$", url)
    return m.group(1) + "/live" if m else url


def add_watch(kind: str, url: str = "", look_for: str = "", below: float | None = None,
              above: float | None = None, gone: bool = False) -> str:
    kind = (kind or "change").lower()
    if kind not in EVERY:
        return ("I can watch a price, a page for changes, a channel going live, a page saying something (or "
                "stopping saying it), or a number on a page going above or below a value.")
    if kind in ("text", "number") and not (look_for or "").strip():
        return "NOT SAVED: what should I look for on the page? (look_for)"
    if kind == "number" and above is None and below is None:
        return "NOT SAVED: tell me the number to watch for (above or below)."
    if not url:
        info = tab_info()
        url = info.get("url", "")
        if not url:
            return "Which page? Open it in your browser, or tell me the link."
    if kind == "live":
        url = _live_url(url)
    try:
        r = _probe(url, kind, 45)
    except BridgeError as e:
        return str(e)
    except Exception as e:
        return f"I couldn't open that page to watch it: {e}"
    w = {"id": secrets.token_hex(3), "kind": kind, "url": url, "title": (r.get("title") or url)[:120], "via": r.get("_via"),
         "look_for": (look_for or "").strip()[:80], "below": below, "added": time.time(), "checked": time.time()}
    if kind == "price":
        p = (r.get("price") or {}).get("price")
        if not p:
            return "I couldn't find a price on that page, so I can't watch it."
        w.update(price=p, currency=(r.get("price") or {}).get("currency", ""), best=p)
        said = f"I'll tell you when '{w['title'][:60]}' drops below {p:g}" + (f" (or under {below:g})" if below else "") + "."
    elif kind == "live":
        w["live"] = bool(r.get("live"))
        said = (f"They're live right now. I'll tell you next time they go live." if w["live"] else
                f"I'll tell you when they go live.")
    elif kind == "text":
        here = w["look_for"].lower() in (r.get("text") or "").lower()
        w.update(gone=bool(gone), seen=here)
        if gone:
            said = (f"I'll tell you when '{w['title'][:60]}' stops saying '{w['look_for']}'." if here else
                    f"'{w['title'][:60]}' doesn't say '{w['look_for']}' right now — I'll tell you if it does and then stops.")
        else:
            said = (f"It already says '{w['look_for']}'. I'll tell you if it goes away and comes back." if here else
                    f"I'll tell you when '{w['title'][:60]}' says '{w['look_for']}'.")
    elif kind == "number":
        v = _number_after(r.get("text") or "", w["look_for"])
        if v is None:
            return f"I couldn't find a number next to '{w['look_for']}' on that page, so I can't watch it."
        w.update(value=v, above=above, hit=False)
        goal = f"above {above:g}" if above is not None else f"below {below:g}"
        said = f"It's {v:g} {w['look_for']} now. I'll tell you when it's {goal}."
    else:
        w["lines"] = _norm(r.get("text", ""))[:1500]
        said = f"I'll tell you when '{w['title'][:60]}' changes" + (f" (about '{w['look_for']}')" if w["look_for"] else "") + "."
    with _wlock:
        ws = [x for x in _load_watches() if not (x["url"] == url and x["kind"] == kind)]
        if len(ws) >= 25:
            return "I'm already watching 25 pages. Stop one first."
        ws.append(w)
        _save_watches(ws)
    return said


def list_watches() -> str:
    ws = _load_watches()
    if not ws:
        return "I'm not watching any pages right now."
    out = []
    for w in ws:
        what = {"price": f"price (was {w.get('price', 0):g})", "live": "going live", "change": "changes",
                "text": ("stops saying" if w.get("gone") else "says") + f" '{w.get('look_for', '')}'",
                "number": f"{w.get('look_for', '')} " + (f"above {w['above']:g}" if w.get("above") is not None
                                                          else f"below {(w.get('below') or 0):g}")
                }.get(w["kind"], w["kind"])
        if w["kind"] in ("text", "number"):
            out.append(f"- {w['title'][:70]}: {what}")
            continue
        out.append(f"- {w['title'][:70]}: {what}" + (f", about '{w['look_for']}'" if w.get("look_for") else ""))
    return "Watching:\n" + "\n".join(out)


def remove_watch(match: str = "") -> str:
    m = (match or "").lower().strip()
    with _wlock:
        ws = _load_watches()
        keep = [w for w in ws if m and m not in (w["title"] + " " + w["url"]).lower()] if m != "all" else []
        gone = len(ws) - len(keep)
        _save_watches(keep)
    return f"Stopped watching {gone} page(s)." if gone else f"I'm not watching anything matching '{match}'."


def _check(w: dict) -> str | None:
    """One look at a watched page. Returns what to tell them, or None."""
    if w["kind"] in ("price", "live") and w.get("via", "browser") == "browser" and not connected():
        return None                                    # (as before: those wait for the browser)
    try:
        r = _probe(w["url"], w["kind"], 60)
    except BridgeError:
        raise
    except Exception:
        w["checked"] = time.time()
        return None
    w["checked"] = time.time()
    if w.get("via", "browser") != r.get("_via") and w["kind"] in ("change", "text", "number"):
        # (seen through the browser before, directly now, or the other way round: the page looks different,
        #  so start over from this look instead of calling that a change)
        w["via"] = r.get("_via")
        if w["kind"] == "change":
            w["lines"] = _norm(r.get("text", ""))[:1500]
        elif w["kind"] == "text":
            w["seen"] = w["look_for"].lower() in (r.get("text") or "").lower()
        elif w["kind"] == "number":
            v = _number_after(r.get("text") or "", w["look_for"])
            if v is not None:
                w["value"] = v
        return None
    if w["kind"] == "text":
        here = w["look_for"].lower() in (r.get("text") or "").lower()
        was, w["seen"] = w.get("seen"), here
        if w.get("gone"):
            return f"{w['title'][:70]} doesn't say '{w['look_for']}' anymore." if was and not here else None
        return f"{w['title'][:70]} now says '{w['look_for']}'." if here and not was else None
    if w["kind"] == "number":
        v = _number_after(r.get("text") or "", w["look_for"])
        if v is None:
            return None
        w["value"] = v
        crossed = (w.get("above") is not None and v > w["above"]) or (w.get("below") is not None and v < w["below"])
        was, w["hit"] = w.get("hit"), crossed
        return f"{w['title'][:70]}: {w['look_for']} is now {v:g}." if crossed and not was else None
    if w["kind"] == "price":
        p = (r.get("price") or {}).get("price")
        if not p:
            return None
        msg = None
        target = w.get("below")
        if p < w.get("best", w["price"]) - 0.001 and (not target or p <= target):
            msg = f"Price drop: {w['title'][:70]} is now {p:g} (was {w['price']:g})."
            w["best"] = p
        w["now"] = p
        return msg
    if w["kind"] == "live":
        live = bool(r.get("live"))
        was, w["live"] = w.get("live"), live
        return f"{w['title'][:70]} just went live." if live and not was else None
    new = _norm(r.get("text", ""))[:1500]
    if not new:
        return None
    old = set(w.get("lines") or [])
    added = [ln for ln in new if ln not in old]
    w["lines"] = new
    if not old or not added:
        return None
    if w.get("look_for") and not any(word in " ".join(added).lower() for word in w["look_for"].lower().split()):
        return None
    if len(added) < 2 and sum(len(a) for a in added) < 40:     # a tiny tweak (a counter, a timestamp)
        return None
    return f"{w['title'][:70]} changed: " + " | ".join(a[:90] for a in added[:3])


def _watch_loop():
    time.sleep(30)
    while True:
        try:
            with _wlock:                                   # (no browser: public pages are checked directly)
                ws = _load_watches()
            if ws:
                due = [w for w in ws if time.time() - w.get("checked", 0) >= EVERY.get(w["kind"], 900)]
                for w in due[:4]:
                    try:
                        msg = _check(w)
                    except BridgeError:
                        continue
                    with _wlock:
                        cur = _load_watches()
                        for i, x in enumerate(cur):
                            if x["id"] == w["id"]:
                                cur[i] = w
                        _save_watches(cur)
                    if msg:
                        print(f"[Browser ext] 👀 {msg}")
                        if on_notice:
                            import offers
                            offers.say(on_notice, msg, "browser:watch")
        except Exception as e:
            print(f"[Browser ext] watching: {e}")
        time.sleep(60)


# ── time on sites, tab cleanup ─────────────────────────────────────────────────────────────────────────────────
def _load_time() -> dict:
    try:
        return json.loads(TIME_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"days": {}, "nudges": {}, "nudged": {}}


def _site_key(site: str) -> str:
    s = (site or "").lower().strip()
    s = re.sub(r"^https?://", "", s).split("/")[0].replace("www.", "")
    return {"youtube": "youtube.com", "yt": "youtube.com", "reddit": "reddit.com", "twitter": "x.com", "x": "x.com",
            "twitch": "twitch.tv", "roblox": "roblox.com", "tiktok": "tiktok.com", "instagram": "instagram.com",
            "netflix": "netflix.com", "discord": "discord.com", "chess": "chess.com", "github": "github.com"}.get(s, s)


def _minutes(totals: dict, site: str) -> float:
    k = _site_key(site)
    return sum(v for d, v in totals.items() if d == k or d.endswith("." + k)) / 60


def add_usage(day: str, totals: dict):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or ""):
        return
    with _lock:
        d = _load_time()
        cur = d.setdefault("days", {}).setdefault(day, {})
        for site, sec in totals.items():
            if isinstance(sec, (int, float)):
                cur[site[:80]] = max(cur.get(site, 0), int(sec))
        for old in sorted(d["days"])[:-30]:
            d["days"].pop(old)
        msgs = []
        for site, limit in (d.get("nudges") or {}).items():
            mins = _minutes(cur, site)
            if mins < limit:
                continue
            level = int((mins - limit) // 60)                    # at the limit, then every hour past it
            done = d.setdefault("nudged", {}).setdefault(day, {})
            if done.get(site, -1) < level:
                done[site] = level
                h = mins / 60
                msgs.append(f"That's {'well over ' if h >= 1.5 else 'about '}{round(h) if h >= 1.5 else 1} hour{'s' if h >= 1.5 else ''} on {site} today."
                            if h >= 1 else f"That's {int(round(mins, -1)) or int(mins)} minutes on {site} today.")
        for old in sorted(d.get("nudged", {}))[:-3]:
            d["nudged"].pop(old)
        TIME_FILE.parent.mkdir(exist_ok=True)
        TIME_FILE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    for m in msgs:
        if on_notice:
            import offers
            offers.say(on_notice, m, "browser:sitetime")


def time_report(site: str = "", days: int = 1) -> str:
    d = _load_time().get("days", {})
    keys = sorted(d)[-max(1, int(days or 1)):]
    if not keys:
        return "I haven't counted any browser time yet (the extension counts it while the browser is in front)."
    if site:
        mins = sum(_minutes(d[k], site) for k in keys)
        when = "today" if days in (None, 0, 1) else f"in the last {days} days"
        return f"{int(mins // 60)} h {int(mins % 60)} min on {_site_key(site)} {when}." if mins >= 60 else \
            f"{int(mins)} min on {_site_key(site)} {when}."
    tot = {}
    for k in keys:
        for s_, v in d[k].items():
            tot[s_] = tot.get(s_, 0) + v
    top = sorted(tot.items(), key=lambda kv: -kv[1])[:8]
    return "Browser time" + (" today" if len(keys) == 1 else f", last {len(keys)} days") + ": " + \
        "; ".join(f"{s_} {int(v // 3600)}h {int(v % 3600 // 60)}m" if v >= 3600 else f"{s_} {int(v // 60)}m" for s_, v in top)


def set_nudge(site: str, minutes: float | None = None, on: bool = True) -> str:
    k = _site_key(site)
    if not k:
        return "Which site?"
    with _lock:
        d = _load_time()
        if not on or (minutes is not None and minutes <= 0):
            d.setdefault("nudges", {}).pop(k, None)
            said = f"Okay, no more heads-ups about {k}."
        else:
            m = int(minutes or 120)
            d.setdefault("nudges", {})[k] = m
            said = (f"I'll give you a heads-up after {m // 60} hour{'s' if m >= 120 else ''} on {k} in a day, then every "
                    f"hour after that." if m % 60 == 0 else f"I'll give you a heads-up after {m} minutes on {k} in a day.")
        TIME_FILE.parent.mkdir(exist_ok=True)
        TIME_FILE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return said


def close_old(hours: float | None = None) -> str:
    import datetime
    if hours:
        since = time.time() - float(hours) * 3600
    else:
        since = datetime.datetime.combine(datetime.date.today(), datetime.time()).timestamp()   # today
    try:
        closed = ask("close_old", {"since_ms": since * 1000}) or []
    except BridgeError as e:
        return str(e)
    if not closed:
        return "No old tabs to close."
    try:                                              # Nov 30 (b310): "undo that" opens them again
        import undo
        undo.record("tabs", [c.get("url", "") for c in closed if isinstance(c, dict)], "the tabs")
    except Exception:
        pass
    return f"Closed {len(closed)} tab(s) you hadn't looked at" + (" today" if not hours else f" in {hours:g} hours") + \
        ". (Ctrl+Shift+T brings one back.)"


# ── the tool ─────────────────────────────────────────────────────────────────────────────────────────────────
def _not_connected() -> str:
    return not_connected_why()


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def match_tabs(query: str, tabs: list) -> list:
    """b369 (owner: "close Tick tock" said TikTok wasn't running while it was open in a tab): the tabs a spoken name
    means. Part of the title / address first; if nothing, a close-sounding site or title word ("tick tock" = TikTok,
    "you tube" = YouTube), keeping only the best-matching site."""
    import difflib
    m = re.sub(r"\s+tabs?$", "", (query or "").lower().strip()).strip()
    m = re.sub(r"^(?:the|my|that|this)\s+", "", m)
    if not m:
        return []
    hits = [t for t in tabs if m in (t.get("title", "") + " " + t.get("url", "")).lower()]
    if hits:
        return hits
    q = _squash(m)
    if len(q) < 3:
        return []
    scored = []
    for t in tabs:
        host = re.sub(r"^www\.", "", re.sub(r"^[a-z]+://", "", (t.get("url") or "").lower()).split("/")[0])
        words = [w for w in re.split(r"[^a-z0-9]+", (t.get("title") or "").lower()) if len(w) >= 3]
        names = [p for p in host.split(".")[:-1] if len(p) >= 3] + words
        if q in _squash(t.get("title", "")) or q in _squash(host):
            best = 1.0
        else:
            best = max((difflib.SequenceMatcher(None, q, _squash(n)).ratio() for n in names), default=0.0)
        if best >= 0.75:
            scored.append((best, host, t))
    if not scored:
        return []
    top = max(s for s, _, _ in scored)
    sites = {h for s, h, _ in scored if s == top}
    return [t for s, h, t in scored if h in sites]


def _noext_tabs() -> list:
    """b370: the open tabs read through Windows, for when the extension isn't connected ([] if that fails too)."""
    try:
        import tabs_noext
        return tabs_noext.tabs()
    except Exception as e:
        print(f"[Tabs] no-extension read: {e}")
        return []


def close_matching(query: str) -> str | None:
    """Close the tabs a name means. None when no tab matches (so "close X" can keep its own answer). Without the
    extension (b370) the tabs are read and closed through Windows instead."""
    if not connected():
        import tabs_noext
        hits = match_tabs(query, _noext_tabs())
        done = [t for t in hits[:10] if tabs_noext.close(t)]
        if not done:
            return None
        names = "; ".join(t["title"][:50] for t in done[:3])
        return (f"Closed the {names} tab." if len(done) == 1 else f"Closed {len(done)} tabs: {names}.") + \
            " (Ctrl+Shift+T brings it back.)"
    try:
        hits = match_tabs(query, ask("tabs", timeout=4) or [])
        if not hits:
            return None
        ask("close_tabs", {"ids": [t["id"] for t in hits]}, timeout=4)
    except BridgeError:
        return None
    try:
        import undo
        undo.record("tabs", [t.get("url", "") for t in hits], "the tabs")
    except Exception:
        pass
    names = "; ".join(t.get("title", "")[:50] for t in hits[:3])
    return (f"Closed the {names} tab." if len(hits) == 1 else f"Closed {len(hits)} tabs: {names}.")


def switch_matching(query: str) -> str | None:
    if not connected():                                   # b370: through Windows instead
        import tabs_noext
        hits = match_tabs(query, _noext_tabs())
        if not hits or not tabs_noext.switch(hits[0]):
            return None
        return f"Switched to {hits[0]['title'][:80]}."
    try:
        hits = match_tabs(query, ask("tabs", timeout=4) or [])
        if not hits:
            return None
        ask("focus_tab", {"id": hits[0]["id"]}, timeout=4)
    except BridgeError:
        return None
    return f"Switched to {hits[0].get('title', '')[:80]}."


def list_tabs() -> str:
    if not connected():                                   # b370: through Windows instead
        tabs = _noext_tabs()
        if not tabs:
            return "I don't see any browser tabs open."
        many = len({t["browser"] for t in tabs}) > 1
        return f"{len(tabs)} tab{'s' if len(tabs) != 1 else ''} open:\n" + "\n".join(
            f"- {t['title'][:90]}" + (f" ({t['browser']})" if many else "") for t in tabs[:60])
    try:
        tabs = ask("tabs", timeout=4) or []
    except BridgeError as e:
        return str(e)
    if not tabs:
        return "No tabs are open."
    return f"{len(tabs)} tab{'s' if len(tabs) != 1 else ''} open:\n" + "\n".join(
        f"- {t.get('title', '')[:90]}" + (" (playing sound)" if t.get("audible") else "") for t in tabs[:60])


def browser_tab(action: str = "info", match: str = "", on: bool | None = None, site: str = "",
                minutes: float | None = None, hours: float | None = None, days: int = 1, **_) -> str:
    action = (action or "info").lower().strip()
    if action in ("comments", "my_comments"):
        cs = _load_comments()["comments"][-15:]
        if not cs:
            return "I haven't seen any comments from you yet."
        return "Their latest comments (newest last):\n" + "\n".join(
            f"- {time.strftime('%b %d', time.localtime(c['at']))} on {c['site']}"
            + (f" ({c['page'][:70]})" if c.get("page") else "") + f": {c['text'][:200]}" for c in cs)
    if action in ("time", "time_spent", "usage"):
        return time_report(site or match, days)
    if action in ("nudge", "limit", "heads_up"):
        return set_nudge(site or match, minutes, on is not False)
    if action == "status":
        return (f"The browser extension is connected ({STATUS['browser'] or 'browser'})." if connected()
                else _not_connected() + (f" ({STATUS['error']})" if STATUS["error"] else ""))
    if not connected():
        if action == "tabs":                              # b370: these three work without the extension
            return list_tabs()
        if action in ("close", "close_tabs", "switch", "focus"):
            if not (match or "").strip():
                return "Which tab? Say part of its name."
            r = (close_matching if action.startswith("close") else switch_matching)(match)
            return r or f"No open tab matches '{match}'."
        return _not_connected()
    try:
        if action in ("info", "read", "page", "text"):
            r = ask("tab_info", {"text": action != "info"}, timeout=12) or {}
            if not r.get("url"):
                return "I can't see a tab in your browser right now."
            out = [f"Tab: {r.get('title', '')}", f"URL: {r.get('url', '')}"]
            if r.get("video"):
                out.append(f"YouTube video: {r['video']}")
            if r.get("channel"):
                out.append(f"Channel: {r['channel']}" + (f" ({r['channel_url']})" if r.get("channel_url") else ""))
            if r.get("selection"):
                out.append(f"They have this selected: {r['selection'][:3000]}")
            if r.get("text"):
                out.append("Page text:\n" + r["text"][:9000])
            if r.get("error"):
                out.append(f"(Couldn't read inside this page: {r['error']})")
            return "\n".join(out)
        if action == "tabs":
            tabs = ask("tabs") or []
            return "Open tabs:\n" + "\n".join(f"- {t.get('title', '')[:90]}" + (" (playing sound)" if t.get("audible")
                                                                               else "") for t in tabs[:60])
        if action in ("close", "close_tabs", "switch", "focus"):
            m = (match or "").lower().strip()
            if not m:
                return "Which tab? Say part of its name."
            tabs = ask("tabs") or []
            hits = match_tabs(m, tabs)                        # (b369: also a misheard name, "tick tock" = TikTok)
            if not hits:
                return f"No open tab matches '{match}'."
            if action.startswith("close"):
                ask("close_tabs", {"ids": [t["id"] for t in hits]})
                try:                                          # Nov 30 (b310): "undo that" opens them again
                    import undo
                    undo.record("tabs", [t.get("url", "") for t in hits], "the tabs")
                except Exception:
                    pass
                return f"Closed {len(hits)} tab(s): " + "; ".join(t.get("title", "")[:50] for t in hits[:5])
            ask("focus_tab", {"id": hits[0]["id"]})
            return f"Switched to {hits[0].get('title', '')[:80]}."
        if action in ("read_aloud", "read_to_me", "speak"):
            return read_aloud()
        if action in ("save", "save_to_brain", "remember"):
            return save_page("summary")
        if action in ("notes", "make_notes"):
            return save_page("notes")
        if action in ("quiz", "quiz_me"):
            return quiz_page()
        if action in ("close_old", "cleanup", "close_unused"):
            return close_old(hours)
        if action in ("learning", "learn"):
            ask("set_option", {"learn_comments": bool(on)})
            return ("I'll learn from the comments you post." if on else
                    "Okay, I won't look at your comments any more.")
    except BridgeError as e:
        return str(e)
    return ("I can read your current tab, read it out loud, save it to your memory, quiz you on it, list / close / "
            "switch tabs, close old tabs, count time on sites, or show your recent comments.")


def browser_video(action: str = "info", value=None, **_) -> str:
    action = (action or "info").lower()
    if not connected():
        return _not_connected()
    if action in ("part", "find_part", "skip_to_part", "moment") and value:
        return skip_to_part(str(value))
    if action in ("ask", "transcript", "what_said", "find"):
        return transcript()
    return video({"faster": "speed", "slower": "speed", "rewind": "back"}.get(action, action),
                 {"faster": "up", "slower": "down"}.get(action, value))


def browser_watch(action: str = "add", kind: str = "change", url: str = "", look_for: str = "",
                  below: float | None = None, match: str = "", above: float | None = None, gone: bool = False,
                  **_) -> str:
    action = (action or "add").lower()
    if action == "list":
        return list_watches()
    if action in ("remove", "stop", "delete"):
        return remove_watch(match or url)
    if not connected() and not url:
        return _not_connected()                        # (no link and no browser: which page?)
    return add_watch(kind, url, look_for, below, above, bool(gone))


TOOLS = {"browser_tab": browser_tab, "browser_video": browser_video, "browser_watch": browser_watch}
DECLARATIONS = [{
    "name": "browser_tab",
    "description": ("Their web browser, through the Jarvis browser extension (exact, no screenshot). USE IT FIRST "
                    "whenever they mean something in their browser: 'this video / this channel / this page / this "
                    "article', 'look at this' while browsing, 'what am I watching', 'summarize this', 'what does "
                    "this say'. action 'info' = the current tab's title, URL, YouTube video and channel; 'read' = "
                    "that plus the page's text (and what they've selected); 'read_aloud' = read the page (or the "
                    "selection) out loud in your voice ('read this to me'); 'save' = summary of the page saved to "
                    "their memory ('save this to my brain', 'remember this article'; find it later with "
                    "brain_search); 'notes' = study notes from the page saved to their memory ('make notes from "
                    "this'); 'quiz' = quiz them on the page or the YouTube video they're watching, from its transcript ('quiz me on this', 'quiz me on this video', 'test me on what he said'); 'tabs' = open tabs; 'close' / "
                    "'switch' a tab by part of its name (match); 'close_old' = close tabs they haven't looked at "
                    "today (or in `hours`); 'time' = how long they've spent on a site (site, days) or overall; "
                    "'nudge' = give them a heads-up after `minutes` on a site each day (on=false turns it off) — "
                    "ONLY when they ask for it; 'comments' = what they've been commenting lately; 'learning' "
                    "on=true/false = whether it learns from their comments; 'status'. 'tabs', 'close' and 'switch' "
                    "work even without the extension (read through Windows, by tab title). If it says the "
                    "extension isn't connected, fall back to screen_process."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "info | read | read_aloud | save | notes | quiz | tabs | close | "
                                                    "switch | close_old | time | nudge | comments | learning | status"},
        "match": {"type": "string", "description": "close / switch: part of the tab's title or address"},
        "site": {"type": "string", "description": "time / nudge: the site (youtube.com, reddit…)"},
        "minutes": {"type": "number", "description": "nudge: after how many minutes a day"},
        "hours": {"type": "number", "description": "close_old: tabs not looked at in this many hours (default: today)"},
        "days": {"type": "integer", "description": "time: how many days back (default 1 = today)"},
        "on": {"type": "boolean", "description": "learning / nudge: true = on, false = off"}},
        "required": ["action"]},
}, {
    "name": "browser_video",
    "description": ("The video in their browser (YouTube or any site). action 'ask' = the YouTube video's "
                    "transcript with times and chapters: use it to answer 'what did he say about X', 'does he "
                    "mention Y', 'summarize this video', and to find a moment for 'skip to the part about X' / "
                    "'skip the intro' (then seek). 'part' value='the boss fight' = 'skip to the part about the boss "
                    "fight' / 'go to where he talks about X' (finds it and jumps there in one go). 'seek' value='m:ss' jumps there ('restart the video' / 'start it "
                    "over' = seek '0:00'; 'go to 4:30', 'skip to 1 hour 5 minutes' = that time); 'skip' value=seconds (+ ahead, - "
                    "back: 'go back 30 seconds' = -30); 'speed' value=1.5 / 'up' / 'down' / 'normal'; 'pause'; "
                    "'play'; 'info' = where it's at."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "ask | part | seek | skip | speed | pause | play | info"},
        "value": {"type": "string", "description": "seek: 'm:ss'; skip: seconds (negative = back); speed: number "
                                                   "or up / down / normal"}},
        "required": ["action"]},
}, {
    "name": "browser_watch",
    "description": ("Watch a web page for them and speak up when something happens (checked in the background "
                    "while their browser is open). kind 'price' = tell them when the price drops ('tell me when "
                    "this goes on sale'; below = only under that price); 'live' = when a streamer / YouTube channel "
                    "goes live (url = their channel page); 'change' = when the page changes ('tell me when this "
                    "thread gets a reply', 'when they post the update'; look_for = only changes mentioning this). "
                    "kind 'text' = when the page SAYS something (look_for = the words; gone=true = when it STOPS "
                    "saying it, e.g. look_for 'Sold out' gone=true = back in stock); kind 'number' = when the "
                    "number next to look_for ('followers', 'players', 'subscribers') goes above / below a value. "
                    "Works with the browser closed too for public pages (give the url). "
                    "No url = the page they have open. action 'list' / 'remove' (match = part of its name, or "
                    "'all'). Things on the PC (an app opening, a download finishing) are the task tool."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "add | list | remove"},
        "kind": {"type": "string", "description": "price | live | change | text | number"},
        "above": {"type": "number", "description": "number: tell them once it's above this"},
        "gone": {"type": "boolean", "description": "text: tell them when it stops saying look_for"},
        "url": {"type": "string", "description": "the page (default: the tab they have open)"},
        "look_for": {"type": "string", "description": "change: only tell them about changes mentioning this"},
        "below": {"type": "number", "description": "price: only tell them once it's under this"},
        "match": {"type": "string", "description": "remove: part of the page's name or address, or 'all'"}},
        "required": ["action"]},
}]
