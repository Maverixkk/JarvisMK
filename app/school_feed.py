"""SCHOOL — reads the assignments and due dates from your school app's calendar link, so Jarvis knows what's due
without you telling him.

Almost every school app can give you a private calendar link (iCal / .ics) with your assignments on it. You pick
your app in Connect accounts, follow its steps, paste the link (or several — Google Classroom gives one per
class), and press Test. The link is saved only on this PC (config/api_keys.json: school_platform,
school_calendar_urls) and never printed in logs or failure reports.

It only has DUE DATES, not whether you've handed something in — "I finished the math one" crosses it off.
"""
import datetime
import json
import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
CACHE = BASE / "config" / "school_cache.json"
REFRESH = 2 * 3600

# key, name, how to get the link (shown in Connect accounts)
PLATFORMS = [
    ("schoology", "Schoology",
     "In Schoology open Calendar → click Export (under the calendar) → Share Calendar → copy the iCal link. "
     "No Export button means your school turned calendar sharing off."),
    ("canvas", "Canvas",
     "In Canvas open Calendar → click Calendar Feed (bottom right) → copy the link."),
    ("classroom", "Google Classroom",
     "Classroom puts each class's due dates in Google Calendar. Open Google Calendar on the web → ⚙ Settings → "
     "under 'Settings for my calendars' click a class → copy 'Secret address in iCal format'. Do it for each "
     "class and paste them all (one per line). If your school hides the secret address, it can't be "
     "connected this way — homework reminders by voice still work."),
    ("blackboard", "Blackboard",
     "In Blackboard open Calendar → ⚙ (settings) → Share calendar → Generate link → copy it."),
    ("moodle", "Moodle",
     "In Moodle open Calendar → Import or export calendars → Export calendar → pick 'All courses' and "
     "'Recent and next 60 days' → Get calendar URL → copy it."),
    ("brightspace", "Brightspace (D2L)",
     "In Brightspace open Calendar → Subscribe (if you only see Settings, turn on 'Enable calendar feeds' there "
     "first) → copy the link."),
    ("other", "Other",
     "Any calendar link from your school app works — it usually ends in .ics or starts with webcal://. Look for "
     "'Export', 'Subscribe', 'Share' or 'Calendar feed' in its calendar."),
]
NAMES = {k: n for k, n, _ in PLATFORMS}


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def urls(cfg: dict | None = None) -> list[str]:
    c = cfg if cfg is not None else _cfg()
    v = c.get("school_calendar_urls") or []
    if isinstance(v, str):
        v = [v]
    return [u.strip() for u in v if u and u.strip()]


def connected(cfg: dict | None = None) -> bool:
    return bool(urls(cfg))


def platform_name(cfg: dict | None = None) -> str:
    c = cfg if cfg is not None else _cfg()
    return NAMES.get(c.get("school_platform") or "", "your school app")


def split_links(text: str) -> list[str]:
    return [u for u in re.split(r"[\s,]+", text or "") if re.match(r"(?i)(https?|webcal)://", u)]


# ── reading a calendar (.ics) ────────────────────────────────────────────────────────────────────────────
def _unfold(text: str) -> list[str]:
    out = []
    for line in re.split(r"\r?\n", text):
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def _unescape(v: str) -> str:
    return v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _when(params: str, value: str):
    """(local date, 'HH:MM' or None) from a DTSTART."""
    v = value.strip()
    if "VALUE=DATE" in params.upper() and "T" not in v:
        return datetime.date(int(v[:4]), int(v[4:6]), int(v[6:8])), None
    m = re.match(r"(\d{8})T(\d{2})(\d{2})(\d{2})?(Z?)", v)
    if not m:
        if re.match(r"\d{8}$", v):
            return datetime.date(int(v[:4]), int(v[4:6]), int(v[6:8])), None
        return None, None
    d, hh, mm, _, z = m.groups()
    dt = datetime.datetime(int(d[:4]), int(d[4:6]), int(d[6:8]), int(hh), int(mm))
    if z:
        dt = dt.replace(tzinfo=datetime.timezone.utc).astimezone().replace(tzinfo=None)
    else:
        tz = re.search(r"TZID=([^;:]+)", params)
        if tz:
            try:
                from zoneinfo import ZoneInfo
                dt = dt.replace(tzinfo=ZoneInfo(tz.group(1).strip('"'))).astimezone().replace(tzinfo=None)
            except Exception:
                pass
    # 11:59 pm style deadlines stay on their day; midnight exactly = the end of the day before
    if dt.hour == 0 and dt.minute == 0:
        return (dt - datetime.timedelta(minutes=1)).date(), "11:59 PM"
    return dt.date(), dt.strftime("%I:%M %p").lstrip("0")


def parse_ics(text: str) -> list[dict]:
    items, cur = [], None
    for line in _unfold(text or ""):
        if line == "BEGIN:VEVENT":
            cur = {}
            continue
        if line == "END:VEVENT":
            if cur is not None and cur.get("due") and not cur.get("cancelled") and not cur.get("repeats"):
                items.append(cur)
            cur = None
            continue
        if cur is None or ":" not in line:
            continue
        head, value = line.split(":", 1)
        name, _, params = head.partition(";")
        name = name.upper()
        if name == "SUMMARY":
            cur["title"] = re.sub(r"\s+", " ", _unescape(value)).strip()
        elif name == "UID":
            cur["uid"] = value.strip()
        elif name == "DTSTART":
            cur["due"], cur["time"] = _when(params, value)
        elif name == "URL":
            cur["url"] = value.strip()
        elif name == "STATUS" and value.strip().upper() == "CANCELLED":
            cur["cancelled"] = True
        elif name == "RRULE":
            cur["repeats"] = True                          # class meetings / repeating events — not homework
        elif name == "DESCRIPTION":
            d = _unescape(value)
            m = re.search(r"https?://\S+", d)
            if m and "url" not in cur:
                cur["url"] = m.group(0)
            d = re.sub(r"<[^>]+>|https?://\S+", " ", d)                   # (some apps send HTML)
            d = re.sub(r"(?i)\b(link|url|attachments?|view( it)?( here)?|click here)\s*:?", " ", d)
            d = re.sub(r"\s+", " ", re.sub(r"^[\s\-–•:]+", "", d)).strip()
            if len(re.findall(r"[A-Za-z]{2,}", d)) >= 3:                     # ("- Link:" alone isn't worth keeping)
                cur["desc"] = d[:400]
    out = []
    for i in items:
        if not i.get("title"):
            continue
        out.append({"uid": i.get("uid") or f"{i['title']}|{i['due']}", "title": i["title"][:140],
                    "due": i["due"].isoformat(), "time": i.get("time"), "url": i.get("url", ""),
                    "desc": i.get("desc", "")})
    return out


def fetch(url: str) -> list[dict]:
    import requests
    u = re.sub(r"(?i)^webcal://", "https://", url.strip())
    r = requests.get(u, timeout=20, headers={"User-Agent": "Mozilla/5.0 (Jarvis calendar reader)"})
    if r.status_code in (401, 403):
        raise RuntimeError("the school app refused the link (it may have been turned off or reset)")
    if r.status_code == 404:
        raise RuntimeError("that link doesn't exist any more — copy a fresh one")
    r.raise_for_status()
    if "BEGIN:VCALENDAR" not in r.text[:2000]:
        raise RuntimeError("that link isn't a calendar (it opened a web page) — copy the calendar / iCal link")
    return parse_ics(r.text)


# ── cache + refresh ──────────────────────────────────────────────────────────────────────────────────────
def _cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def refresh(force: bool = False) -> dict:
    """{'at', 'items', 'error'} — fetched at most every 2 hours unless forced."""
    c = _cache()
    links = urls()
    if not links:
        return {"at": 0, "items": [], "error": ""}
    if not force and time.time() - c.get("at", 0) < REFRESH and "items" in c:
        return c
    items, errors = {}, []
    for n, u in enumerate(links, 1):
        try:
            for it in fetch(u):
                items[it["uid"]] = it
        except Exception as e:
            errors.append(f"link {n}: {str(e)[:120]}")          # (never the link itself — it's private)
    if errors and not items and c.get("items"):
        c["error"] = "; ".join(errors)                          # keep the last good list if the fetch failed
        CACHE.write_text(json.dumps(c, indent=1), encoding="utf-8")
        return c
    out = {"at": time.time(), "items": sorted(items.values(), key=lambda i: (i["due"], i["title"])),
           "error": "; ".join(errors)}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def items(force: bool = False) -> list[dict]:
    try:
        return refresh(force).get("items", [])
    except Exception as e:
        print(f"[School] ⚠️ {str(e)[:120]}")
        return _cache().get("items", [])


def test(links: list[str]) -> str:
    """For the Test button."""
    if not links:
        raise RuntimeError("paste your calendar link first")
    found = {}
    for n, u in enumerate(links, 1):
        try:
            for it in fetch(u):
                found[it["uid"]] = it
        except Exception as e:
            raise RuntimeError(f"link {n}: {e}")
    today = datetime.date.today().isoformat()
    ahead = sorted((i for i in found.values() if i["due"] >= today), key=lambda i: i["due"])
    if not found:
        return "✓ The link works, but there's nothing on it yet."
    nxt = ""
    if ahead:
        d = datetime.date.fromisoformat(ahead[0]["due"])
        nxt = f" Next: {ahead[0]['title']} ({d:%a %b} {d.day})."
    return f"✓ Found {len(found)} item(s), {len(ahead)} still coming up.{nxt}"
