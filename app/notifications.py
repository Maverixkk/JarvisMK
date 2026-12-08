"""Notifications awareness: the pop-ups you get (Discord messages, emails, game invites, Windows alerts) as
they arrive, read from Windows' own notification list — the same place the Action Center shows them.
No setup or permissions needed.

Jarvis sees the last few minutes of them with every request ("any new messages?", "what did Sam say?"),
and can look further back with the notifications tool. Nothing is announced out loud unless you ask.
"""
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

DB = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Notifications" / "wpndatabase.db"
_items: list[dict] = []           # newest last: {"t", "app", "title", "body"}
_lock = threading.Lock()
_started = False
_last_id = [0]
STORE = Path(__file__).resolve().parent / "config" / "notifications.json"   # survives restarts (last 24 h)
KEEP = 24 * 3600


def _load_store():
    try:
        items = json.loads(STORE.read_text(encoding="utf-8"))
        return [i for i in items if time.time() - i.get("t", 0) < KEEP]
    except Exception:
        return []


def _save_store():
    try:
        with _lock:
            data = [i for i in _items if time.time() - i["t"] < KEEP]
        STORE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STORE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STORE)
    except Exception:
        pass


def _filetime(v) -> float:
    """Windows' ArrivalTime (100-ns ticks since 1601) -> unix time; now if it can't be read."""
    try:
        t = int(v) / 10_000_000 - 11644473600
        return t if 1e9 < t <= time.time() + 60 else time.time()
    except Exception:
        return time.time()

_PRETTY = {"discord": "Discord", "spotify": "Spotify", "steam": "Steam", "opera": "Opera GX", "chrome": "Chrome",
           "msedge": "Edge", "outlook": "Outlook", "mail": "Mail", "teams": "Teams", "whatsapp": "WhatsApp",
           "telegram": "Telegram", "epicgames": "Epic Games", "xbox": "Xbox", "malwarebytes": "Malwarebytes",
           "windows.defender": "Windows Security", "securityhealth": "Windows Security", "sechealth": "Windows Security", "gmail": "Gmail",
           "roblox": "Roblox", "phonelink": "Phone Link", "yourphone": "Phone Link"}
_SKIP_APPS = ("jarvis", "python")


def _app_name(primary_id: str) -> str:
    low = (primary_id or "").lower()
    for k, v in _PRETTY.items():
        if k in low:
            return v
    parts = [p for p in re.split(r"[.!_\\\s]+", primary_id or "") if p and not re.fullmatch(r"[0-9a-z]{13}|app|com|microsoft", p.lower())]
    return parts[-1][:24] if parts else "An app"


def _texts(payload) -> list[str]:
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8", errors="ignore")
    try:
        root = ET.fromstring(payload)
        return [t.text.strip() for t in root.iter("text") if t.text and t.text.strip()]
    except Exception:
        return [x.strip() for x in re.findall(r"<text[^>]*>([^<]+)</text>", payload or "") if x.strip()]


def _query(since_id: int):
    """New toasts since since_id. Opens Windows' database read-only (copies it if it's locked)."""
    sql = ("SELECT n.Id, n.Payload, n.ArrivalTime, h.PrimaryId FROM Notification n "
           "JOIN NotificationHandler h ON h.RecordId = n.HandlerId "
           "WHERE n.Type = 'toast' AND n.Id > ? ORDER BY n.Id")
    try:
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=2)
        try:
            return con.execute(sql, (since_id,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        tmp = Path(tempfile.gettempdir()) / "jarvis_wpn"
        tmp.mkdir(exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            src = Path(str(DB) + suffix)
            if src.exists():
                shutil.copy2(src, tmp / ("wpndatabase.db" + suffix))
        con = sqlite3.connect(str(tmp / "wpndatabase.db"), timeout=2)
        try:
            return con.execute(sql, (since_id,)).fetchall()
        finally:
            con.close()


def _from_jarvis_bot(app: str, title: str) -> bool:
    """A Discord notification from your own Jarvis bot (his replies on your phone link)."""
    if "discord" not in (app or "").lower():
        return False
    try:
        import phone_link
        name = phone_link.bot_name()
    except Exception:
        return False
    return bool(name) and (title or "").strip().lower().startswith(name.lower())


def _loop():
    first = True
    with _lock:
        _items[:] = _load_store()                  # what came in before a restart
    while True:
        try:
            rows = _query(_last_id[0])
            added = 0
            for rid, payload, arrival, primary in rows:
                _last_id[0] = max(_last_id[0], rid)
                app = _app_name(primary)
                if any(s in app.lower() for s in _SKIP_APPS):
                    continue
                txt = _texts(payload)
                if not txt:
                    continue
                if _from_jarvis_bot(app, txt[0]):
                    continue                       # his own phone-link replies aren't "new messages"
                t = _filetime(arrival) if first else time.time()
                if first and time.time() - t > KEEP:
                    continue
                item = {"t": t, "app": app, "title": txt[0][:80], "body": " ".join(txt[1:])[:220]}
                with _lock:
                    if any(i["app"] == item["app"] and i["title"] == item["title"] and i["body"] == item["body"]
                           and abs(i["t"] - t) < 120 for i in _items):
                        continue                   # already have it (from before the restart)
                    _items.append(item)
                    _items.sort(key=lambda i: i["t"])
                    del _items[:-150]
                added += 1
                if not first:
                    print(f"[Notify] 🔔 {app}: {item['title']} — {item['body'][:60]}")
            if first:
                print(f"[Notify] {len(_items)} notification(s) from the last 24 h on hand")
            if added:
                _save_store()
            first = False
        except Exception as e:
            print(f"[Notify] ⚠️ {str(e)[:120]}")
            time.sleep(30)
        time.sleep(4)


def start():
    global _started
    if not _started and DB.exists():
        _started = True
        threading.Thread(target=_loop, daemon=True, name="notifications").start()


def recent(minutes: float = 10, n: int = 5) -> list[dict]:
    """Newest last."""
    with _lock:
        return [i for i in _items if time.time() - i["t"] < minutes * 60][-n:]


def context_line() -> str:
    items = recent(10, 4)
    if not items:
        return ""
    parts = [f"{i['app']} ({int((time.time() - i['t']) // 60)} min ago) — {i['title']}: {i['body'][:120]}" for i in items]
    return "[Notifications in the last 10 minutes] " + " | ".join(parts) + "\n"


def notifications(minutes: float = 60, app: str = "", **_) -> str:
    items = recent(minutes, 30)
    if app:
        items = [i for i in items if app.lower() in i["app"].lower()]
    if not items:
        msg = f"No notifications{' from ' + app if app else ''} in the last {int(minutes)} minutes."
        if not app or "discord" in app.lower():
            msg += " (Discord only pops up notifications while you're not looking at it — use discord_read with action 'unread' to check Discord itself.)"
        return msg
    return "\n".join(f"{time.strftime('%H:%M', time.localtime(i['t']))} {i['app']} — {i['title']}: {i['body']}"
                     for i in items)


TOOLS = {"notifications": notifications}
DECLARATIONS = [{
    "name": "notifications",
    "description": ("The user's recent Windows notifications (Discord messages, emails, invites, alerts) from "
                    "the last 24 hours (kept across restarts). Use for 'any new messages?', 'what did X say?', 'did I "
                    "get a notification'. The last 10 minutes are already in your context. For Discord, ALSO check "
                    "discord_read(action='unread') — Discord doesn't notify for everything."),
    "parameters": {"type": "object", "properties": {
        "minutes": {"type": "number", "description": "how far back (default 60, up to 1440)"},
        "app": {"type": "string", "description": "only this app, e.g. Discord"}},
        "required": []},
}]
