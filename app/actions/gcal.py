"""Google Calendar: what's on, add events in plain words ("dentist Friday at 3pm"), and spoken reminders.

Setup (once): put the OAuth client file from Google Cloud ("Desktop app") at config/google_credentials.json
(the Connect accounts window does this), then sign in — a browser tab opens, you click Allow, done.
The sign-in is kept in config/google_token.json and refreshed automatically.
"""
import base64
import datetime
import hashlib
import http.server
import json
import os
import secrets
import socket
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
CREDS = BASE_DIR / "config" / "google_credentials.json"
TOKEN = BASE_DIR / "config" / "google_token.json"
SCOPE = ("https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.readonly "
         "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/gmail.readonly "   # + Gmail
         "https://www.googleapis.com/auth/drive.file")   # b352: Google Docs / Sheets / Slides he MAKES (only those)
API = "https://www.googleapis.com/calendar/v3"
_lock = threading.Lock()


def _save_token(tok: dict):
    """The sign-in is saved locked with your Windows account (Nov 14), like the API keys."""
    try:
        import keyvault
        tok = keyvault.lock_secrets(tok)
    except Exception:
        pass
    TOKEN.write_text(json.dumps(tok), encoding="utf-8")


def _read_json(p: Path) -> dict:
    d = json.loads(p.read_text(encoding="utf-8"))
    try:
        import keyvault
        d = keyvault.unlock_all(d)
    except Exception:
        pass
    return d


def _client() -> dict:
    if not CREDS.exists():
        raise RuntimeError("Google Calendar isn't connected yet. Say 'connect accounts' to set it up.")
    data = _read_json(CREDS)
    return data.get("installed") or data.get("web") or data


def connected() -> bool:
    return CREDS.exists() and TOKEN.exists()


# ── sign-in (OAuth with PKCE, browser + local callback) ─────────────────────
def sign_in(timeout: int = 300) -> str:
    c = _client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    redirect = f"http://127.0.0.1:{port}"
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state:
                result["code"] = q.get("code", [""])[0]
                result["error"] = q.get("error", [""])[0]
            ok = bool(result.get("code"))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Jarvis is connected to your Google Calendar, Gmail and Docs. You can close this tab." if ok else \
                "Google sign-in didn't complete. You can close this tab and try again."
            self.wfile.write(f"<html><body style='font-family:sans-serif;background:#0b0f14;color:#e6edf3;"
                             f"padding:40px'><h2>{msg}</h2></body></html>".encode())

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 1
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    import browsers
    browsers.open_url(url)
    end = time.time() + timeout
    while time.time() < end and "code" not in result and not result.get("error"):
        server.handle_request()
    server.server_close()
    if not result.get("code"):
        raise RuntimeError(f"Google sign-in didn't finish ({result.get('error') or 'timed out'}).")
    r = requests.post("https://oauth2.googleapis.com/token", timeout=15, data={
        "client_id": c["client_id"], "client_secret": c.get("client_secret", ""), "code": result["code"],
        "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect})
    tok = r.json()
    if "access_token" not in tok:
        raise RuntimeError(f"Google sign-in failed: {tok.get('error_description') or tok}")
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600))
    _save_token(tok)
    return "Google Calendar connected."


def _access_token() -> str:
    with _lock:
        if not TOKEN.exists():
            raise RuntimeError("Google isn't signed in yet.")
        tok = _read_json(TOKEN)
        if time.time() < tok.get("expires_at", 0) - 60:
            return tok["access_token"]
        c = _client()
        r = requests.post("https://oauth2.googleapis.com/token", timeout=15, data={
            "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
            "refresh_token": tok.get("refresh_token", ""), "grant_type": "refresh_token"})
        new = r.json()
        if "access_token" not in new:
            raise RuntimeError("Google sign-in expired — sign in again from the Connect accounts window.")
        tok.update(access_token=new["access_token"], expires_at=time.time() + int(new.get("expires_in", 3600)))
        _save_token(tok)
        return tok["access_token"]


def _get(path, **params):
    r = requests.get(API + path, headers={"Authorization": f"Bearer {_access_token()}"}, params=params, timeout=15)
    r.raise_for_status()
    return r.json()


# ── events ───────────────────────────────────────────────────────────────────
def _local_tz():
    return datetime.datetime.now().astimezone().tzinfo


def events_between(start: datetime.datetime, end: datetime.datetime, limit: int = 25) -> list[dict]:
    data = _get("/calendars/primary/events", timeMin=start.isoformat(), timeMax=end.isoformat(),
                singleEvents="true", orderBy="startTime", maxResults=limit)
    out = []
    for e in data.get("items", []):
        if e.get("status") == "cancelled":
            continue
        s = e.get("start", {})
        all_day = "date" in s
        when = datetime.datetime.fromisoformat(s.get("dateTime") or s.get("date"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=_local_tz())
        out.append({"id": e.get("id"), "title": e.get("summary") or "(no title)", "start": when,
                    "all_day": all_day, "location": e.get("location", "")})
    return out


def _describe(evs: list[dict], day_label: str) -> str:
    if not evs:
        return f"Nothing on your calendar {day_label}."
    parts = []
    for e in evs:
        if e["all_day"]:
            parts.append(f"{e['title']} (all day)")
        else:
            parts.append(f"{e['title']} at {e['start'].astimezone():%I:%M %p}".replace(" 0", " "))
    return f"{day_label.capitalize()}: " + "; ".join(parts) + "."


def _day_range(day: str):
    now = datetime.datetime.now().astimezone()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    d = (day or "today").lower().strip()
    if d in ("today", ""):
        return now, today + datetime.timedelta(days=1), "today"
    if d == "tomorrow":
        return today + datetime.timedelta(days=1), today + datetime.timedelta(days=2), "tomorrow"
    if d in ("this week", "week", "next 7 days"):
        return now, today + datetime.timedelta(days=7), "this week"
    names = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    if d in names:
        ahead = (names.index(d) - today.weekday()) % 7 or 7
        start = today + datetime.timedelta(days=ahead)
        return start, start + datetime.timedelta(days=1), f"on {d.capitalize()}"
    try:
        start = datetime.datetime.fromisoformat(d).replace(tzinfo=now.tzinfo)
        return start, start + datetime.timedelta(days=1), f"on {start:%B %d}"
    except ValueError:
        return now, today + datetime.timedelta(days=1), "today"


def calendar(action: str = "list", day: str = "today", text: str = "", **_):
    action = (action or "list").lower()
    try:
        if action in ("list", "agenda", "what"):
            start, end, label = _day_range(day)
            return _describe(events_between(start, end), label)
        if action == "next":
            now = datetime.datetime.now().astimezone()
            evs = [e for e in events_between(now, now + datetime.timedelta(days=14), 5) if not e["all_day"]]
            if not evs:
                return "Nothing coming up in the next two weeks."
            e = evs[0]
            return f"Next up: {e['title']}, {e['start'].astimezone():%A at %I:%M %p}.".replace(" 0", " ")
        if action == "add":
            if not text.strip():
                return "What should I add, and when?"
            r = requests.post(API + "/calendars/primary/events/quickAdd", timeout=15,
                              headers={"Authorization": f"Bearer {_access_token()}"}, params={"text": text})
            r.raise_for_status()
            e = r.json()
            s = e.get("start", {})
            when = s.get("dateTime") or s.get("date") or ""
            try:
                dt = datetime.datetime.fromisoformat(when)
                when = dt.strftime("%A %B %d") if "date" in s and "dateTime" not in s else \
                    dt.astimezone().strftime("%A %B %d at %I:%M %p").replace(" 0", " ")
            except ValueError:
                pass
            return f"Added '{e.get('summary', text)}' on {when}."
        if action == "delete":
            now = datetime.datetime.now().astimezone()
            evs = events_between(now - datetime.timedelta(hours=1), now + datetime.timedelta(days=60), 100)
            q = text.lower().strip()
            hits = [e for e in evs if q and q in e["title"].lower()]
            if not hits:
                return f"I couldn't find an upcoming event called '{text}'."
            e = hits[0]
            requests.delete(f"{API}/calendars/primary/events/{e['id']}", timeout=15,
                            headers={"Authorization": f"Bearer {_access_token()}"}).raise_for_status()
            return f"Deleted '{e['title']}' ({e['start'].astimezone():%A %I:%M %p})."
    except RuntimeError as e:
        return str(e)
    except requests.HTTPError as e:
        return f"Google Calendar error: {e.response.status_code} {e.response.text[:120]}"
    return f"Unknown calendar action '{action}'."


# ── reminders ────────────────────────────────────────────────────────────────
def start_reminders(say, minutes_before: int = 10):
    """Say "You've got <event> in 10 minutes" (and at start time) while Jarvis is running."""
    told = set()

    def loop():
        cache, fetched = [], 0.0
        while True:
            try:
                if connected():
                    now = datetime.datetime.now().astimezone()
                    if time.time() - fetched > 300:
                        cache = [e for e in events_between(now, now + datetime.timedelta(hours=3)) if not e["all_day"]]
                        fetched = time.time()
                    for e in cache:
                        mins = (e["start"] - now).total_seconds() / 60
                        key_soon, key_now = (e["id"], "soon"), (e["id"], "now")
                        if 0 < mins <= minutes_before and key_soon not in told:
                            told.add(key_soon)
                            say(f"{e['title']} in {max(1, round(mins))} minute{'s' if round(mins) > 1 else ''}.")
                        elif -1 <= mins <= 0 and key_now not in told:
                            told.add(key_now)
                            told.add(key_soon)
                            say(f"{e['title']} is starting now.")
            except Exception as ex:
                print(f"[Calendar] reminder check failed: {ex}")
            time.sleep(30)
    threading.Thread(target=loop, daemon=True, name="calendar").start()


TOOLS = {"calendar": calendar}
DECLARATIONS = [{
    "name": "calendar",
    "description": ("The user's Google Calendar. list: events for a day ('today', 'tomorrow', 'friday', "
                    "'this week', or YYYY-MM-DD). next: the next event. add: create an event from plain words "
                    "(text like 'Dentist Friday 3pm' or 'Gym tomorrow 6-7pm'). delete: remove an upcoming event "
                    "by name (only when the user clearly asks)."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "list | next | add | delete"},
        "day": {"type": "string", "description": "For list: today | tomorrow | this week | a weekday | YYYY-MM-DD"},
        "text": {"type": "string", "description": "For add: the event in plain words incl. day/time. For delete: its name"}},
        "required": ["action"]},
}]
