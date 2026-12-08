"""Talk to Jarvis from your phone: DM your own Discord bot, and he treats it like a spoken request.

How it works: a Discord bot that only YOU own and only answers YOUR account. Jarvis checks your DM with it every
couple of seconds (no extra installs, no ports opened), runs the request on this PC with all his usual tools,
and replies in the DM instead of out loud.

- Text DMs = requests ("open spotify", "is my download done?", "lock my pc").
- Voice messages are transcribed here on the PC (same speech model he uses for your voice).
- Photos / files you send are saved to Downloads\\From phone, and he's told where.
- He can send things back: "send me a screenshot", "send that file to my phone" (send_to_phone tool).
- Messages sent while the PC/Jarvis was off are NOT run later (a "lock my PC" hours later would be bad);
  he tells you which ones he missed.

Setup: tray → Connect accounts… → "Phone (Discord DMs)". Config keys: discord_bot_token, discord_owner_id.
"""
import json
import re
import threading
import time
from pathlib import Path

API = "https://discord.com/api/v10"
BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
STATE = BASE / "config" / "phone_link_state.json"
POLL = 2.0
STALE = 180                       # messages older than this when he sees them aren't run (PC was off / asleep)
_UA = "DiscordBot (https://jarvismk.local, 1.0) JarvisMK"

_link = None                      # the running link (for send_to_phone)


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def configured() -> bool:
    c = _cfg()
    return bool(c.get("discord_bot_token") and str(c.get("discord_owner_id") or "").strip().isdigit())


def bot_name() -> str:
    return _cfg().get("discord_bot_name", "")


def _ts(snowflake: str) -> float:
    try:
        return ((int(snowflake) >> 22) + 1420070400000) / 1000.0
    except Exception:
        return time.time()


class DiscordError(Exception):
    def __init__(self, status, code, msg):
        super().__init__(f"{status} {msg}")
        self.status, self.code = status, code


def api(method: str, path: str, token: str, **kw):
    """Discord REST call with rate-limit handling. Returns parsed JSON (or None)."""
    import requests
    headers = {"Authorization": f"Bot {token}", "User-Agent": _UA}
    for _ in range(4):
        r = requests.request(method, API + path, headers=headers, timeout=20, **kw)
        if r.status_code == 429:
            try:
                wait = float(r.json().get("retry_after", 1))
            except Exception:
                wait = 1.0
            time.sleep(min(wait, 10) + 0.1)
            continue
        if r.status_code >= 400:
            try:
                j = r.json()
            except Exception:
                j = {}
            raise DiscordError(r.status_code, j.get("code", 0), j.get("message", r.text[:200]))
        return r.json() if r.content else None
    raise DiscordError(429, 0, "rate limited")


def setup_check(token: str, owner_id: str) -> str:
    """Used by the Connect accounts window: check the token, open the DM, send a hello. Returns a status line."""
    me = api("GET", "/users/@me", token)
    name = me.get("global_name") or me.get("username") or "your bot"
    data = json.loads(CFG.read_text(encoding="utf-8")) if CFG.exists() else {}
    data["discord_bot_name"] = name
    data["discord_bot_id"] = me.get("id", "")
    CFG.write_text(json.dumps(data, indent=4), encoding="utf-8")
    if not str(owner_id).strip().isdigit():
        return f"✓ Bot '{name}' works. Now paste YOUR Discord user ID and test again."
    ch = api("POST", "/users/@me/channels", token, json={"recipient_id": str(owner_id).strip()})
    try:
        api("POST", f"/channels/{ch['id']}/messages", token,
            json={"content": "Jarvis here, sir. You can DM me requests from now on."})
    except DiscordError as e:
        if e.code == 50007:
            return (f"✓ Bot '{name}' works, but it can't message you yet: add it to a server you're in "
                    f"(click 'Add bot to a server'), then test again.")
        raise
    return f"✓ Linked! '{name}' just messaged you on Discord. DM it anything."


def invite_url(bot_id: str) -> str:
    return f"https://discord.com/oauth2/authorize?client_id={bot_id}&scope=bot&permissions=0"


ACCENT = 0x4FD1FF          # Jarvis cyan, the coloured edge on every card


def _status():
    c = _cfg()
    mins = int(c.get("auto_lock_min", 30) or 0)
    on = lambda v: "On" if v else "Off"
    return [
        f"Unlock alerts: {on(c.get('unlock_alerts', True))}",
        f"Auto-lock: {'On, after ' + str(mins) + ' min idle' if mins else 'Off'}",
        f"Light reactions: {on(c.get('lights_react', False))}",
        f"Music ducking: {on(c.get('duck_music', True))}",
    ]


_PROTOCOLS = [
    "**Barn door** — locks the PC instantly",
    "**Steel door** — closes every app (unsaved work is only asked to close), then locks",
    "**System Lock** — reply \"that's not me\" to an unlock alert: locks the PC, closes everything and puts a "
    "SYSTEM LOCK screen up that only your Jarvis PIN gets past (\"disarm\" from here works too)",
    "**Intruder** — steel door plus a virus scan (Malwarebytes, or Windows Defender) that quarantines anything found",
    "**Coding session** — opens Claude (plus VS Code / Roblox Studio if you have them)",
]
try:                                             # Nov 23: owner only (edition.py)
    import edition as _edition
    if _edition.public():
        _PROTOCOLS = [p for p in _PROTOCOLS if not p.startswith("**Coding session**")]
except Exception:
    pass
_SECURITY = [
    "**Unlock alerts** — a DM here when the PC is unlocked or turned on; reply \"that's not me\" to lock it down",
    "**Auto-lock** — locks after 30 min idle (\"auto-lock on/off\")",
    "**Nuke** — \"nuke X\", \"end task on X\" or \"force close X\" force-ends an app",
    "**Check for viruses** — a Malwarebytes scan, or a Windows Defender scan if you don't have Malwarebytes",
    "**No calls** — \"don't let anyone call me for an hour\" declines Discord calls",
    "**Lock the phone** — \"lock the phone\" / \"reset pin\" makes the next sensitive command ask for your PIN again",
    "**Discord status** — \"set my discord to do not disturb / idle / invisible\"",
    "**PC check / screenshot** — silent, nothing saved on the PC",
    "Only your account can use this DM; messages sent while the PC was off never run later",
    "Messages sent as you are read back first; deleting goes to the Recycle Bin and asks first",
]
_ALSO = [
    "**Timers** — \"set a timer for 10 minutes\"",
    "**Where was I?** — reopens the apps you had open",
    "**Weekly recap** — Sundays, or \"what did my week look like?\"",
    "**Away pings** — downloads and game updates, wishlist sales",
]


def _also() -> list:
    """_ALSO with the talk / type keys first, named as they're set now (Nov 23: Settings > Keybinds)."""
    try:
        import hotkeys
        t, y = hotkeys.key_label("talk"), hotkeys.key_label("type")
    except Exception:
        t, y = "Right Alt", "Right Ctrl"
    try:
        how = "hold and talk" if hotkeys.talk_hold() else "tap, then talk"
    except Exception:
        how = "hold and talk"
    keys = ([f"**{t}** — {how} (no wake word)"] if t else []) + \
           ([f"**{y}** — typing bar with suggestions"] if y else [])
    return keys + _ALSO


def info_text() -> str:
    """Plain-text /info (used only if the card can't be sent)."""
    return "\n".join(["**Jarvis — protocols & security**", "", "**Protocols**"] + [f"• {x}" for x in _PROTOCOLS]
                     + ["", "**Security**"] + [f"• {x}" for x in _SECURITY]
                     + ["", "**Also**"] + [f"• {x}" for x in _also()]
                     + ["", "**Status**"] + [f"• {x}" for x in _status()])


def info_embed() -> dict:
    """/info as a Discord card: sections you can scan at a glance."""
    return {
        "title": "Jarvis — Protocols & Security",
        "color": ACCENT,
        "fields": [
            {"name": "Protocols", "value": "\n".join(_PROTOCOLS)[:1024]},
            {"name": "Security", "value": "\n".join(_SECURITY)[:1024]},
            {"name": "Also", "value": "\n".join(_also())[:1024]},
            {"name": "Status", "value": "\n".join(_status())[:1024]},
        ],
        "footer": {"text": "JarvisMK · say or DM any protocol name to run it"},
    }


def send_embed(embed: dict) -> bool:
    """Send a card to the phone DM. False if the phone link isn't up."""
    if _link is None or not _link.channel:
        return False
    try:
        _link.send_embed(embed)
        return True
    except Exception as e:
        print(f"[Phone] couldn't send a card: {e}")
        return False


class Link:
    def __init__(self, handle, transcribe=None, log=None):
        self.handle = handle                 # handle(text) -> reply text (runs the request like a spoken one)
        self.transcribe = transcribe         # transcribe(path) -> text
        self.log = log or (lambda s: None)
        self.channel = None
        self.token = ""
        self.owner = ""

    # ── helpers ──────────────────────────────────────────────────────────────
    def _api(self, method, path, **kw):
        return api(method, path, self.token, **kw)

    def _load_state(self) -> dict:
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_state(self, last_id: str):
        try:
            STATE.write_text(json.dumps({"channel": self.channel, "owner": self.owner, "last_id": last_id}),
                             encoding="utf-8")
        except Exception:
            pass

    def send(self, text: str):
        text = (text or "").strip() or "Done."
        if getattr(self, "_auto_for", None) and on_auto_reply:
            try:
                on_auto_reply(self._auto_for, text)    # the link answered by itself — Jarvis should know
            except Exception:
                pass
        while text:
            chunk, text = text[:1900], text[1900:]
            self._api("POST", f"/channels/{self.channel}/messages", json={"content": chunk})

    def send_embed(self, embed: dict):
        import datetime
        embed = dict(embed)
        embed.setdefault("timestamp", datetime.datetime.now(datetime.timezone.utc).isoformat())
        self._api("POST", f"/channels/{self.channel}/messages", json={"embeds": [embed]})

    def send_file(self, path: Path, caption: str = ""):
        with open(path, "rb") as f:
            self.send_bytes(Path(path).name, f.read(), caption)

    def send_bytes(self, name: str, data: bytes, caption: str = ""):
        """Send a file straight from memory — nothing is written to disk (traceless)."""
        self._api("POST", f"/channels/{self.channel}/messages",
                  data={"payload_json": json.dumps({"content": caption[:1900]})},
                  files={"files[0]": (name, data)})

    def _typing(self, stop: threading.Event):
        while not stop.is_set():
            try:
                self._api("POST", f"/channels/{self.channel}/typing")
            except Exception:
                pass
            stop.wait(8)

    # ── incoming ─────────────────────────────────────────────────────────────
    def _attachments(self, msg) -> tuple[str, list[str]]:
        """-> (voice transcript, notes about saved files)"""
        import requests
        spoken, notes = [], []
        folder = Path.home() / "Downloads" / "From phone"
        for a in msg.get("attachments") or []:
            name = re.sub(r'[\\/:*?"<>|]', "_", a.get("filename") or "file")
            ctype = (a.get("content_type") or "").lower()
            try:
                data = requests.get(a["url"], timeout=60).content
            except Exception as e:
                notes.append(f"(They sent {name}, but it didn't download: {e})")
                continue
            if ctype.startswith("audio/") or name.lower().endswith((".ogg", ".m4a", ".mp3", ".wav")):
                tmp = BASE / "config" / f"_phone_voice{Path(name).suffix or '.ogg'}"
                tmp.write_bytes(data)
                try:
                    text = self.transcribe(str(tmp)) if self.transcribe else ""
                except Exception as e:
                    text = ""
                    print(f"[Phone] voice message couldn't be transcribed: {e}")
                finally:
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
                if text.strip():
                    spoken.append(text.strip())
                    self.log(f"📱🎤 \"{text.strip()}\"")
                else:
                    notes.append("(They sent a voice message, but I couldn't make out any words.)")
                continue
            folder.mkdir(parents=True, exist_ok=True)
            dest = folder / name
            if dest.exists():
                dest = folder / f"{dest.stem} {time.strftime('%H%M%S')}{dest.suffix}"
            dest.write_bytes(data)
            notes.append(f"(They sent a file from their phone; it's saved at {dest})")
        return " ".join(spoken), notes

    def _process(self, msg):
        transcript, notes = self._attachments(msg)
        text = " ".join(x for x in (msg.get("content", "").strip(), transcript) if x)
        if notes:
            text = (text + "\n" if text else "Here you go.\n") + "\n".join(notes)
        if not text.strip():
            return
        if text.strip().lower() in ("/info", "/info.", "/ info"):
            self.log("📱 You (phone): /info")
            try:
                self.send_embed(info_embed())
            except Exception:
                self.send(info_text())
            return
        self.log(f"📱 You (phone): {text.splitlines()[0][:120]}")
        self._auto_for = text.splitlines()[0][:300]        # replies sent before Jarvis himself answers
        _req.update(active=False, pin_ok=False)
        try:
            import system_lock
            if system_lock.is_not_me(text):            # protective, so instant — no PIN, works even if blocked
                self.send(system_lock.engage())          # one line ("Locked, sir. 4 apps closed.")
                return
        except Exception as e:
            print(f"[Phone] system lock failed: {e}")
            self.send(f"System Lock hit a problem, sir: {e}")
        try:
            import pinpad
            import re as _re
            if _wants_power_off(text):
                self.send("Sir, you told me never to shut the PC down or restart it from your phone — that one "
                          "has to be done at the PC.")
                return
            if pinpad.is_relock(text):
                pinpad.relock()
                self.send("Phone link secured, sir — the next sensitive command will ask for your PIN again.")
                return
            if pinpad.is_blocked():
                self.send("Phone control is locked, sir. Unlock it at the PC (tray icon → Unlock phone control).")
                return
            import system_lock
            if system_lock.is_disarm(text) or (system_lock.armed() and system_lock.is_its_me(text)):
                if not system_lock.armed():
                    self.send("System Lock isn't on, sir.")
                elif pinpad.challenge(self.send, self.channel):  # PIN every time for this one
                    self.send(system_lock.disarm("your phone"))
                return
            # Nov 23: "that was me" after a sign-in / unlock alert. Before, it went to the AI, which had no record
            # of the alert and said it wasn't real.
            if not system_lock.armed():
                import session_guard
                was_me = _re.fullmatch(r"(?:(?:yes|yeah|yep|yup|ya|yea|jarvis|relax|no+|nah)[,\s]+)*(?:it'?s|it is|it was|"
                                       r"that was|that'?s|that is|this is|was) (?:just )?me(?:[,\s]+(?:jarvis|sir))?"
                                       r"[\s.!]*", text.strip(), _re.I)
                if session_guard.alert_recent() and was_me:
                    self.send("Good, sir. Nothing to do then.")
                    return
            # Nov 17 (the owner): no more asking from the WORDS up front. The PIN is asked at the action, when he
            # actually goes to do something locked (phone_guard.py), whatever words were used.
        except Exception as e:
            print(f"[Phone] pinpad check failed: {e}")
            self.send("My security check hit a problem, sir, so I didn't run that. Try again in a moment.")
            return
        self._auto_for = None
        stop = threading.Event()
        threading.Thread(target=self._typing, args=(stop,), daemon=True).start()
        _req["active"] = True                           # screen / camera / messages now ask for the PIN
        try:
            reply = self.handle(text)
        except Exception as e:
            reply = f"Something went wrong on my end, sir: {e}"
        finally:
            _req.update(active=False, pin_ok=False)
            stop.set()
        if reply is not None:
            self.send(reply)
            self.log(f"📱 Jarvis: {reply[:120]}")

    # ── loop ─────────────────────────────────────────────────────────────────
    def _connect(self) -> str:
        c = _cfg()
        self.token = c["discord_bot_token"].strip()
        self.owner = str(c["discord_owner_id"]).strip()
        st = self._load_state()
        if st.get("channel") and st.get("owner") == self.owner:
            self.channel = st["channel"]
        else:
            self.channel = self._api("POST", "/users/@me/channels", json={"recipient_id": self.owner})["id"]
        last = st.get("last_id") if st.get("owner") == self.owner else None
        if not last:
            newest = self._api("GET", f"/channels/{self.channel}/messages", params={"limit": 1}) or []
            last = newest[0]["id"] if newest else "0"
            self._save_state(last)
        return last

    def run(self):
        global _link
        backoff = 5
        while True:
            if not configured():
                time.sleep(30)
                continue
            try:
                last = self._connect()
                _link = self
                try:
                    import pinpad
                    pinpad.start(self.token, self.owner, self.log)
                except Exception as e:
                    print(f"[Phone] pinpad couldn't start: {e}")
                print("[Phone] 📱 linked — DM your Jarvis bot on Discord to give him requests")
                backoff = 5
                while True:
                    msgs = self._api("GET", f"/channels/{self.channel}/messages",
                                     params={"after": last, "limit": 20}) or []
                    missed = []
                    for m in sorted(msgs, key=lambda m: int(m["id"])):
                        last = m["id"]
                        self._save_state(last)          # mark it first, so a "restart yourself" isn't re-run
                        if str(m.get("author", {}).get("id")) != self.owner:
                            continue                     # his own replies / anyone else: ignore
                        if time.time() - _ts(m["id"]) > STALE:
                            missed.append(m.get("content", "").strip() or "(a voice message / file)")
                            continue
                        self._process(m)
                    if missed:
                        lst = "; ".join(f"\"{x[:80]}\"" for x in missed[:5])
                        self.send(f"I was offline when you sent {lst}, so I didn't do "
                                  f"{'it' if len(missed) == 1 else 'those'}. Send again if you still want "
                                  f"{'it' if len(missed) == 1 else 'them'}.")
                    time.sleep(POLL)
            except DiscordError as e:
                if e.status == 401:
                    print("[Phone] ⚠ the Discord bot token was rejected — re-enter it in Connect accounts")
                    time.sleep(120)
                    continue
                print(f"[Phone] ⚠ Discord: {e}")
            except Exception as e:
                print(f"[Phone] ⚠ {type(e).__name__}: {e}")
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)


# "shut down the pc" from the phone is refused (the user's rule). Only an actual REQUEST counts — questions
# about it ("did my pc ever power off?", "when did it restart?") go to Jarvis like anything else. (Even if one
# slipped through, main.py refuses the power tool from the phone anyway.)
_POWER_WORDS = (r"(?:shut\s*(?:it\s+|the\s+|my\s+)?(?:pc\s+|computer\s+)?down|shutdown|power\s*(?:it\s+)?(?:off|down)|"
                r"turn\s+(?:off\s+(?:the\s+|my\s+)?(?:pc|computer|desktop)|(?:the\s+|my\s+)?(?:pc|computer|desktop)\s+off)|"
                r"restart\s+(?:the\s+|my\s+)?(?:pc|computer|desktop)|reboot)")
_ASKING = r"(?:did|does|do|was|were|when|why|has|have|had|is|are|how|what|who|which|where|whats|what's)\b"


def _wants_power_off(text: str) -> bool:
    import re as _re
    t = (text or "").strip().lower()
    if not _re.search(_POWER_WORDS, t) or _re.search(r"\b(yourself|jarvis)\b", t):
        return False
    if _re.match(_ASKING, t):
        return False                                   # a question about it, not a request
    return bool(_re.match(r"(?:(?:please|pls|hey|ok|okay|yo|now|can you|could you|will you|would you|go ahead and|"
                          r"i want you to|i need you to)[\s,]+)*" + _POWER_WORDS, t))


on_auto_reply = None          # main.py: tell Jarvis when the link answered on its own (so he knows it happened)

# ── PIN on the ACTION, not the words ─────────────────────────────────────────────────────────────────────────
# While a phone request is running, anything that captures the screen / a window / the camera (every route:
# screenshots, "send me an image of my screen", screen_process, window pictures) — and reading messages, email
# and browser history (main.py) — asks for the PIN first. Once per request. At the PC itself: never.
_req = {"active": False, "pin_ok": False}


def require_pin(what: str = "do that", group: str = "see") -> bool:
    """(Kept for older callers.) Nov 17: the phone PIN lives in phone_guard.py, checked at the action."""
    try:
        import phone_guard
        return phone_guard.allowed(group, what)
    except Exception as e:
        print(f"[Phone] PIN check failed: {e}")
        return False                                    # fail closed


def install_gates():
    """Nov 17: the capture itself is guarded in phone_guard.py now (mss, PIL, pyautogui, OpenCV, screenshot keys),
    so every route to a picture of the screen or the camera goes through the PIN check."""
    try:
        import phone_guard
        phone_guard._patch_capture()
        phone_guard._patch_keys()
    except Exception as e:
        print(f"[Phone] ⚠ couldn't put the PIN on screen capture: {e}")


def start(handle, transcribe=None, log=None):
    install_gates()
    t = threading.Thread(target=Link(handle, transcribe, log).run, daemon=True, name="phone-link")
    t.start()


# ── sending things to the phone (a tool Jarvis can use) ─────────────────────────
def _grab_window(name: str):
    """A picture of ONE window (JPEG bytes), brought to the front first. 'jarvis' / 'your window' = his own."""
    import ctypes
    import io
    import os as _os
    import time as _t
    from PIL import ImageGrab
    u32 = ctypes.windll.user32
    n = (name or "").lower().strip()
    hwnd = 0
    if re.search(r"\b(jarvis|yours?|your (own )?(window|menu|screen|app)|you)\b", n):
        found = []
        pid = _os.getpid()

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def each(h, _):
            p = ctypes.c_ulong()
            u32.GetWindowThreadProcessId(h, ctypes.byref(p))
            if p.value == pid and u32.IsWindowVisible(h):
                buf = ctypes.create_unicode_buffer(256)
                u32.GetWindowTextW(h, buf, 256)
                found.append((h, buf.value))
            return True
        u32.EnumWindows(each, 0)
        found.sort(key=lambda x: (not re.search(r"jarvis", x[1], re.I), x[1] == ""))
        hwnd = found[0][0] if found else 0
    else:
        from actions.app_control import _find_window
        hwnd = _find_window(name) or 0
    if not hwnd:
        return None
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)                              # restore
    u32.SetForegroundWindow(hwnd)
    _t.sleep(0.35)
    import ctypes.wintypes as wt
    r = wt.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    if r.right - r.left < 50 or r.bottom - r.top < 50:
        return None
    img = ImageGrab.grab(bbox=(r.left, r.top, r.right, r.bottom), all_screens=True).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


# b324 (Dec 2): after three screenshots of the right monitor, "then send me a screenshot" sent the main one. A
# screenshot with no screen named goes to the screen he named (or screen control used) in the last 10 minutes.
_last_screen = {"name": "", "at": 0.0}
LAST_SCREEN_FOR = 600


def note_screen(name: str):
    name = (name or "").strip()
    if name:
        _last_screen.update(name=name, at=time.time())


def _screen_or_last(screen: str) -> str:
    if (screen or "").strip():
        note_screen(screen)
        return screen
    if _last_screen["name"] and time.time() - _last_screen["at"] < LAST_SCREEN_FOR:
        print(f"[Phone] 📸 no screen named: the {_last_screen['name']} one, like last time")
        return _last_screen["name"]
    return screen


def send_to_phone(action: str = "screenshot", path: str = "", text: str = "", screen: str = "", window: str = "",
                  **_) -> str:
    if not configured():
        return "Phone link isn't set up (Connect accounts → Phone (Discord DMs))."
    if _link is None or not _link.channel:
        return "The phone link isn't connected right now."
    action = (action or "screenshot").lower()
    try:
        if action == "screenshot" and (window or "").strip():
            jpg = _grab_window(window)
            if not jpg:
                return f"Couldn't find a window for '{window}' to capture."
            _link.send_bytes("window.jpg", jpg, text or f"{window.strip().title()} window.")
            return f"Sent a picture of the {window.strip()} window to their phone."
        if action == "screenshot":
            import io
            from PIL import Image
            from actions.screenshot import _grab
            png, _bgr = _grab(_screen_or_last(screen))      # mss grab — no Snipping Tool, nothing saved
            img = Image.open(io.BytesIO(png)).convert("RGB")
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=82)
            _link.send_bytes("screen.jpg", buf.getvalue(), text or "Your screen right now.")
            return "Screenshot sent to their phone."
        if action == "status":
            try:
                import awareness
                snap = awareness.snapshot()
                bits = []
                foc = (snap.get("focused") or ("", ""))[0]
                if foc:
                    bits.append(f"On screen: {foc}")
                if snap.get("playing"):
                    bits.append(f"Playing: {snap['playing']}")
                if snap.get("game"):
                    bits.append(f"Game: {snap['game']}")
                opens = snap.get("apps") or snap.get("open") or []
                if opens:
                    bits.append("Open: " + ", ".join(opens[:8]))
                g = snap.get("gpu")
                if g:
                    bits.append(f"GPU {g[0]}% · {g[1]}°C")
                _link.send(text or ("PC check, sir:\n" + "\n".join(bits) if bits else "The PC looks quiet, sir."))
            except Exception as e:
                _link.send(f"Couldn't read the PC's status, sir: {e}")
            return "Sent a status to their phone."
        if action == "file":
            p = Path(path).expanduser()
            if not p.is_file():
                return f"No file at {path}."
            if p.stat().st_size > 9.5 * 1024 * 1024:
                return f"{p.name} is too big to send over Discord (over 10 MB)."
            _link.send_file(p, text)
            return f"Sent {p.name} to their phone."
        if action == "message":
            _link.send(text)
            return "Sent to their phone."
    except Exception as e:
        if "bitblt" in str(e).lower() or "locked" in str(e).lower():
            return "The PC is locked (or the display is asleep), so there's no screen to send — nothing was sent."
        return f"Couldn't send it to the phone: {e}"
    return "action must be screenshot, file or message."


TOOLS = {"send_to_phone": send_to_phone}
DECLARATIONS = [{
    "name": "send_to_phone",
    "description": ("Send something to the user's phone (their Discord DM with you). action 'screenshot' sends a "
                    "picture of the PC screen — done silently, no Snipping Tool, nothing saved ('send me a "
                    "screenshot', 'what's on my screen' when they're on their phone; screen = '' main / 'left' / "
                    "'right' / 'all'); 'status' sends a 'PC check' (what's open/playing, GPU temp); 'file' sends a "
                    "file from the PC (path, under 10 MB) — find it first with find_files; 'message' sends text. "
                    "text = optional caption."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "screenshot | status | file | message"},
        "path": {"type": "string", "description": "full path of the file (action file)"},
        "text": {"type": "string", "description": "caption or message text"},
        "window": {"type": "string", "description": "action screenshot of ONE window instead of a whole screen: an app's name, "
                   "or 'jarvis' for YOUR OWN window ('send me a picture of your window / your menu' = 'jarvis')"},
        "screen": {"type": "string", "description": "which screen: '' = their main screen, 'left', 'right' or "
                   "'all'. 'my right monitor' -> 'right'. If they correct which screen ('no, the right one'), send "
                   "again with that screen."}},
        "required": ["action"]},
}]
