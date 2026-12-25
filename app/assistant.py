import ctypes
import datetime
import re
import threading
import time

TICK = 10
AWAY_MIN = 30 * 60
UNREAD_AFTER = 20 * 60
GPU_HOT = 88
_started = False

_MSG_APPS = {"Discord": ("discord",), "WhatsApp": ("whatsapp",), "Telegram": ("telegram",),
             "Phone Link": ("phoneexperiencehost", "yourphone", "phonelink"), "Messenger": ("messenger",),
             "Gmail": ("opera", "chrome", "msedge", "firefox", "brave"), "Outlook": ("outlook", "olk")}
_NOT_A_MESSAGE = re.compile(r"started a call|is calling|incoming call|missed call|went live|is now live|"
                            r"joined the server|update available|friend request", re.I)


def _idle_seconds() -> float:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(li)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return max(0.0, ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0)


def _names(items) -> str:
    who = list(dict.fromkeys(re.sub(r"\s*\(.*?\)\s*$", "", i["title"]).strip() for i in items if i.get("title")))
    if not who:
        return ""
    return who[0] if len(who) == 1 else ", ".join(who[:-1][:3]) + " and " + who[-1]


class Assistant:
    def __init__(self, notice, proactive_on):
        self.notice = notice
        self.proactive_on = proactive_on
        start = time.time()
        self.seen_focus: dict = {app: start for app in _MSG_APPS}
        self.reminded: set = set()
        self.away_since = None
        self.downloading: set = set()
        self.steam_dl: dict = {}
        self.hot_ticks = 0
        self.hot_warned_at = 0.0

    def _track_focus(self, snap):
        title, proc = snap.get("focused") or ("", "")
        proc = (proc or "").lower()
        now = time.time()
        for app, procs in _MSG_APPS.items():
            if proc in procs and (app not in ("Gmail",) or "mail" in (title or "").lower()):
                self.seen_focus[app] = now

    def _unread(self, older_than: float):
        import notifications
        now = time.time()
        out = {}
        for i in notifications.recent(24 * 60, 150):
            app = i.get("app", "")
            if app not in _MSG_APPS or _NOT_A_MESSAGE.search(f"{i.get('title', '')} {i.get('body', '')}"):
                continue
            if i["t"] <= self.seen_focus.get(app, 0) or now - i["t"] < older_than:
                continue
            if (round(i["t"]), i.get("title")) in self.reminded:
                continue
            out.setdefault(app, []).append(i)
        return out

    def _unread_line(self, unread: dict) -> str:
        parts = []
        for app, items in unread.items():
            who = _names(items)
            parts.append(f"{app} messages from {who}" if who else f"unread {app} messages")
        if not parts:
            return ""
        return "You've still got " + " and ".join(parts) + " waiting."

    def _reminder_line(self, unread: dict) -> str:
        parts = []
        for app, items in unread.items():
            who = _names(items)
            parts.append(f"{app} messages from {who}" if who else f"{app} messages")
        if not parts:
            return ""
        return "Sir, you've had unread " + " and ".join(parts) + " for about twenty minutes."

    def _mark(self, unread: dict):
        for items in unread.values():
            for i in items:
                self.reminded.add((round(i["t"]), i.get("title")))

    def _ping(self, text: str, away: bool):
        if away:
            try:
                import phone_link
                if phone_link.configured():
                    phone_link.send_to_phone(action="message", text=text)
                    return
            except Exception as e:
                print(f"[Assistant] phone ping failed: {e}")
        self.notice(text)

    def _downloads(self, snap, away: bool = False):
        cur = {d[:-len(" (downloading)")] for d in snap.get("downloads") or [] if d.endswith("(downloading)")}
        done = {d[:-len(" (just finished)")] for d in snap.get("downloads") or [] if d.endswith("(just finished)")}
        for stem in list(self.downloading - cur):
            hit = next((f for f in done if f.startswith(stem.split(".")[0][:20])), None)
            if hit:
                self._ping(f"Your download's finished, sir: {hit}.", away)
            self.downloading.discard(stem)
        self.downloading |= cur

    def _steam_updates(self, away: bool = False):
        try:
            from actions import steam_games as sg
            cur = sg.downloading_now()
        except Exception:
            return
        for appid in set(self.steam_dl) - set(cur):
            self._ping(f"Your Steam download's finished, sir: {self.steam_dl.get(appid) or 'a game'}.", away)
        self.steam_dl = cur

    def _gpu(self, snap):
        g = snap.get("gpu")
        if not g:
            return
        _use, temp = g
        self.hot_ticks = self.hot_ticks + 1 if temp and temp >= GPU_HOT else 0
        if self.hot_ticks >= 12 and time.time() - self.hot_warned_at > 3600:
            self.hot_warned_at = time.time()
            self.notice(f"Your graphics card's been running hot for a couple of minutes, sir. Something's working it "
                        f"hard.")

    def _returned(self, away_for: float):
        import daily
        hour = datetime.datetime.now().hour
        if hour >= 5 and daily.first_launch_today():
            threading.Thread(target=self._morning, daemon=True).start()
            return
        if time.time() - getattr(self, "_welcomed_at", 0) < 600:
            return
        self._welcomed_at = time.time()
        unread = self._unread(0)
        extra = self._unread_line(unread)
        self._mark(unread)
        mins = int(away_for // 60)
        when = f"{mins // 60} hours" if mins >= 120 else "an hour" if mins >= 60 else f"{mins} minutes"
        self.notice(f"Welcome back, sir. You were gone about {when}." + (f" {extra}" if extra else ""))

    def _morning(self):
        import daily
        try:
            wx = daily.weather()
        except Exception:
            wx = None
        events = None
        try:
            from actions import gcal
            if gcal.connected():
                now = datetime.datetime.now().astimezone()
                events = gcal.events_between(now, now.replace(hour=23, minute=59), 6)
        except Exception:
            pass
        try:
            import briefing
            more = briefing.morning_facts()
        except Exception as e:
            print(f"[Briefing] morning facts failed: {e}")
            more = None
        line = daily.greeting([], wx, None, events, more)
        unread = self._unread(0)
        self._mark(unread)
        self.notice(line)

    def loop(self):
        import awareness
        while True:
            try:
                snap = awareness.snapshot()
                if snap.get("at"):
                    self._track_focus(snap)
                idle = _idle_seconds()
                title = ((snap.get("focused") or ("", ""))[0] or "").lower()
                watching = bool(snap.get("game")) or bool(re.search(
                    r"youtube|netflix|twitch|prime video|disney\+|hulu|crunchyroll|vlc|media player|plex|kick", title))
                if idle >= AWAY_MIN:
                    if self.away_since is None and not watching:
                        self.away_since = time.time() - idle
                elif self.away_since is not None and idle < 5:
                    away_for = time.time() - self.away_since
                    self.away_since = None
                    if self.proactive_on():
                        self._returned(away_for)
                away = self.away_since is not None
                if self.proactive_on():
                    self._downloads(snap, away)
                    self._steam_updates(away)
                if self.proactive_on() and not away and idle < 120 and snap.get("at"):
                    unread = self._unread(UNREAD_AFTER)
                    line = self._reminder_line(unread)
                    if line:
                        self._mark(unread)
                        self.notice(line)
                    self._gpu(snap)
            except Exception as e:
                print(f"[Assistant] ⚠️ {e}")
            time.sleep(TICK)


def start(notice, proactive_on):
    global _started
    if _started:
        return
    _started = True
    a = Assistant(notice, proactive_on)
    threading.Thread(target=a.loop, daemon=True, name="assistant").start()
    print("[Assistant] watching for greetings, welcome-backs, unread messages, downloads and GPU heat")
