import datetime
import difflib
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "homework.json"
_lock = threading.Lock()
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)


def _cfg() -> dict:
    try:
        return json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def parse_due(text: str, today: datetime.date | None = None) -> datetime.date | None:
    today = today or datetime.date.today()
    t = (text or "").strip().lower()
    if not t:
        return None
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    if re.search(r"\btoday|tonight\b", t):
        return today
    if re.search(r"\btomorrow|tmrw|tmr\b", t):
        return today + datetime.timedelta(days=1)
    m = re.search(r"\bin (\d+|a|one|two|three|four|five|six|seven) (day|days|week|weeks)\b", t)
    if m:
        n = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}.get(m.group(1))
        n = n or int(m.group(1))
        return today + datetime.timedelta(days=n * (7 if m.group(2).startswith("week") else 1))
    for i, d in enumerate(_DAYS):
        if re.search(rf"\b{d}|\b{d[:3]}\b", t):
            ahead = (i - today.weekday()) % 7 or 7
            if re.search(rf"next (week )?{d[:3]}", t) and i > today.weekday():
                ahead += 7
            return today + datetime.timedelta(days=ahead)
    m = re.search(r"\b(" + "|".join(_MONTHS) + r")[a-z]*\.?\s+(\d{1,2})", t) or \
        re.search(r"\b(\d{1,2})\s+(" + "|".join(_MONTHS) + r")[a-z]*", t)
    if m:
        a, b = m.groups()
        mon, day = (_MONTHS.index(a[:3]) + 1, int(b)) if not a.isdigit() else (_MONTHS.index(b[:3]) + 1, int(a))
        return _future(today, mon, day)
    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t)
    if m:
        mon, day = int(m.group(1)), int(m.group(2))
        if m.group(3):
            y = int(m.group(3))
            try:
                return datetime.date(y + 2000 if y < 100 else y, mon, day)
            except ValueError:
                return None
        return _future(today, mon, day)
    return None


def _future(today, mon, day):
    try:
        d = datetime.date(today.year, mon, day)
    except ValueError:
        return None
    if d < today - datetime.timedelta(days=30):
        d = d.replace(year=today.year + 1)
    return d


def _say_day(d: datetime.date, today: datetime.date | None = None) -> str:
    today = today or datetime.date.today()
    n = (d - today).days
    short = f"{d:%a %b} {d.day}"
    if n == 0:
        return f"today ({short})"
    if n == 1:
        return f"tomorrow ({short})"
    if n == -1:
        return f"yesterday ({short})"
    return f"{d:%A %b} {d.day}" + (f" {d.year}" if d.year != today.year else "")


def _school_on() -> bool:
    try:
        import school_feed
        if not school_feed.connected():
            return False
        import profiles
        return profiles.active("student")
    except Exception:
        return False


def all_items(include_done: bool = False, school: bool = True) -> list[dict]:
    d = _load()
    done_uids = set(d.get("done_uids") or [])
    out = []
    for i in d.get("items") or []:
        if include_done or not i.get("done"):
            out.append(dict(i, source="you"))
    if school and _school_on():
        try:
            import school_feed
            where = school_feed.platform_name()
            for s in school_feed.items():
                is_done = s["uid"] in done_uids
                if include_done or not is_done:
                    out.append({"id": s["uid"], "title": s["title"], "due": s["due"], "time": s.get("time"),
                                "subject": "", "done": is_done, "source": where, "desc": s.get("desc", "")})
        except Exception as e:
            print(f"[Homework] school list: {e}")
    return sorted(out, key=lambda i: (i["due"], i["title"].lower()))


def _between(items, start: datetime.date, end: datetime.date):
    return [i for i in items if start.isoformat() <= i["due"] <= end.isoformat()]


def _label(i: dict) -> str:
    t = i["title"]
    if i.get("subject") and i["subject"].lower() not in t.lower():
        t = f"{i['subject']}: {t}"
    return t


def _plain(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())).strip()


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else "; ".join(names[:-1]) + " and " + names[-1]


def _find(items: list[dict], what: str) -> list[dict]:
    w = _plain(re.sub(r"\b(the|my|one|homework|assignment|hw)\b", " ", (what or "").lower()))
    if not w:
        return []
    exact = [i for i in items if w == _plain(_label(i)) or w == _plain(i["title"])] or \
        [i for i in items if w in _plain(_label(i))]
    if exact:
        return exact
    words = {x for x in w.split() if len(x) > 2}
    by_word = [i for i in items if words & set(re.findall(r"[a-z0-9]+", _label(i).lower()))]
    if by_word:
        return by_word
    names = {_label(i).lower(): i for i in items}
    close = difflib.get_close_matches(w, list(names), n=1, cutoff=0.5)
    return [names[close[0]]] if close else []


def homework(action: str = "list", title: str = "", due: str = "", subject: str = "", when: str = "week", **_) -> str:
    a = (action or "list").lower()
    today = datetime.date.today()
    if a in ("grades", "grade"):
        import grades
        return grades.answer(subject or title)
    if a == "add":
        if not (title or "").strip():
            return "What's the homework?"
        d = parse_due(due)
        if d is None:
            return "When is it due? (Ask them — don't guess.)"
        with _lock:
            data = _load()
            data.setdefault("items", []).append({"id": f"h{int(time.time() * 1000)}", "title": title.strip()[:140],
                                                 "subject": (subject or "").strip()[:40], "due": d.isoformat(),
                                                 "done": False, "added": today.isoformat()})
            _save(data)
        return f"Saved: {title.strip()} — due {_say_day(d)}. I'll remind you the evening before."
    if a in ("done", "finished", "complete", "remove", "delete", "undo"):
        items = all_items(include_done=(a == "undo"))
        hits = _find([i for i in items if i.get("done") == (a == "undo")] if a == "undo" else items, title)
        if not hits:
            left = ", ".join(_label(i) for i in items[:6]) or "nothing"
            return f"I couldn't find '{title}' on the list. On it: {left}."
        if len(hits) > 1:
            return "Which one? " + "; ".join(f"{_label(h)} (due {_say_day(datetime.date.fromisoformat(h['due']))})"
                                            for h in hits[:4])
        h = hits[0]
        with _lock:
            data = _load()
            if h["source"] == "you":
                for i in data.get("items") or []:
                    if i["id"] == h["id"]:
                        if a in ("remove", "delete"):
                            data["items"].remove(i)
                        else:
                            i["done"] = a != "undo"
                        break
            else:
                uids = set(data.get("done_uids") or [])
                uids.discard(h["id"]) if a == "undo" else uids.add(h["id"])
                data["done_uids"] = sorted(uids)
            if a in ("done", "finished", "complete", "undo"):
                log = [x for x in data.get("done_log") or [] if x.get("title") != _label(h)]
                data["done_log"] = (log + ([] if a == "undo" else [{"title": _label(h), "at": today.isoformat()}]))[-20:]
            _save(data)
        return {"undo": f"Put back: {_label(h)}.", "remove": f"Removed: {_label(h)}.",
                "delete": f"Removed: {_label(h)}."}.get(a, f"Crossed off: {_label(h)}.")
    if a == "check":
        try:
            import school_feed
            if not school_feed.connected():
                return "No school app is connected (they can add it in Connect accounts)."
            r = school_feed.refresh(force=True)
            if r.get("error") and not r.get("items"):
                return f"Couldn't read the school calendar: {r['error']}"
        except Exception as e:
            return f"Couldn't read the school calendar: {str(e)[:120]}"
        a, when = "list", "week"
    items = all_items()
    w = (when or "week").lower()
    if w == "today":
        sel, span = _between(items, today, today), _say_day(today, today)
    elif w == "tomorrow":
        t1 = today + datetime.timedelta(days=1)
        sel, span = _between(items, t1, t1), _say_day(t1, today)
    elif w == "all":
        sel, span = _between(items, today - datetime.timedelta(days=2), today + datetime.timedelta(days=120)), "coming up"
    elif w not in ("week", "this week", "") and parse_due(w, today):
        d = parse_due(w, today)
        said = _say_day(d, today)
        sel, span = _between(items, d, d), said if said[:1] in "ty" else f"on {said}"
    else:
        end = today + datetime.timedelta(days=7)
        sel, span = (_between(items, today - datetime.timedelta(days=2), end),
                     f"this week (today is {today:%a %b} {today.day}, through {end:%a %b} {end.day})")
    if not sel:
        extra = ""
        if not _school_on():
            extra = " (Only what they told you — no school app is connected.)"
        return f"Nothing due {span}.{extra}"
    parts = []
    for i in sel:
        d = datetime.date.fromisoformat(i["due"])
        late = " — overdue" if d < today else ""
        parts.append(f"{_label(i)} — due {_say_day(d, today)}{(' ' + i['time']) if i.get('time') and d == today else ''}"
                     f"{late}{' [' + i['source'] + ']' if i['source'] != 'you' else ''}")
    return f"Due {span}: " + "; ".join(parts) + "."


DECLARATION = {
    "name": "homework",
    "description": ("Homework / assignment tracker (and what their school app says is due, if connected). "
                    "'Math worksheet due Friday' = add (title, due). 'What's due this week / tomorrow?', 'what "
                    "homework do I have' = list. 'I finished / turned in the math one' = done. 'Take X off' = "
                    "remove. 'Check Schoology / my school for new stuff' = check. 'What's my grade in math?', 'did I get "
                    "any grades back?' = grades (subject = the class, if named). Never guess a due date — ask."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "add | list | done | undo | remove | check | grades"},
        "title": {"type": "STRING", "description": "what it is ('math worksheet', 'history essay')"},
        "due": {"type": "STRING", "description": "when it's due: YYYY-MM-DD, or their words ('friday', 'tomorrow')"},
        "subject": {"type": "STRING", "description": "the class, if they said it"},
        "when": {"type": "STRING", "description": "for list: today | tomorrow | week (default) | all | a day ('friday', 'next monday', 'oct 30')"}},
        "required": ["action"]},
}
TOOLS = {"homework": homework}
DECLARATIONS = [DECLARATION]


def due_soon(days: int = 1) -> list[dict]:
    today = datetime.date.today()
    items = all_items(school=False)
    if _school_on():
        try:
            import school_feed
            done = set(_load().get("done_uids") or [])
            items += [{"id": s["uid"], "title": s["title"], "due": s["due"], "time": s.get("time"), "subject": ""}
                      for s in (school_feed._cache().get("items") or []) if s.get("uid") not in done and s.get("due")]
        except Exception:
            pass
    return sorted(_between(items, today, today + datetime.timedelta(days=days)), key=lambda i: (i["due"], i["title"]))


def context_line() -> str:
    try:
        sel = due_soon(1)
    except Exception:
        return ""
    if not sel:
        return ""
    today = datetime.date.today().isoformat()
    parts = [f"{_label(i)} (due {'today' if i['due'] == today else 'tomorrow'})" for i in sel[:5]]
    more = f" and {len(sel) - 5} more" if len(sel) > 5 else ""
    return "[School, due soon: " + "; ".join(parts) + more + "]\n"


def briefing_line(day: str = "today", mark: bool = True) -> str:
    today = datetime.date.today()
    d = today if day == "today" else today + datetime.timedelta(days=1)
    try:
        sel = _between(all_items(), d, d)
    except Exception:
        return ""
    if not sel:
        return ""
    if mark:
        with _lock:
            data = _load()
            data.setdefault("said", {})[("day:" if day == "today" else "eve:") + d.isoformat()] = True
            _save(data)
    return f"Homework due {day}: " + "; ".join(_label(i) for i in sel) + "."


def _evening_at() -> tuple[int, int]:
    try:
        h, m = [int(x) for x in str(_cfg().get("homework_evening_at") or "18:00").split(":")[:2]]
        return h, m
    except Exception:
        return 18, 0


def _gaming() -> bool:
    try:
        import awareness
        return bool(awareness.snapshot().get("game"))
    except Exception:
        return False


def _quiet() -> bool:
    try:
        import dnd
        return dnd.quiet()
    except Exception:
        return False


def _mark(key: str):
    with _lock:
        data = _load()
        said = data.setdefault("said", {})
        said[key] = True
        cutoff = (datetime.date.today() - datetime.timedelta(days=14)).isoformat()
        data["said"] = {k: v for k, v in said.items() if k.split(":", 1)[-1] >= cutoff}
        _save(data)


def _said(key: str) -> bool:
    return bool((_load().get("said") or {}).get(key))


def check_once(notice, proactive_on, idle_seconds, now: datetime.datetime | None = None):
    now = now or datetime.datetime.now()
    today = now.date()
    tomorrow = today + datetime.timedelta(days=1)
    idle = idle_seconds()
    here = idle < 120
    items = all_items()
    h, m = _evening_at()
    key = "eve:" + tomorrow.isoformat()
    due_tmrw = _between(items, tomorrow, tomorrow)
    if due_tmrw and not _said(key) and now >= now.replace(hour=h, minute=m) and now.hour < 23 and not _quiet():
        names = _join([_label(i) for i in due_tmrw[:4]] + ([f"{len(due_tmrw) - 4} more"] if len(due_tmrw) > 4 else []))
        if here:
            _mark(key)
            card = None
            if len(due_tmrw) >= 3:
                card = {"title": f"Due tomorrow  ·  {len(due_tmrw)}",
                        "items": [(_label(i), _card_due(tomorrow, today)) for i in due_tmrw[:8]]}
                names = f"{_count_word(len(due_tmrw))} things"
            if _gaming() and now.hour < 22:
                _say(notice, f"{names} {'is' if len(due_tmrw) == 1 else 'are'} due tomorrow, sir. Study mode?",
                     card=card, question=True,
                     note="offer: routine run 'study mode' if they say yes (homework due tomorrow: "
                          + "; ".join(_label(i) for i in due_tmrw[:8]) + ")")
            else:
                _say(notice, f"{names} {'is' if len(due_tmrw) == 1 else 'are'} due tomorrow.", card=card,
                     note="homework due tomorrow: " + "; ".join(_label(i) for i in due_tmrw[:8]))
            return
        if now.hour >= 20 and idle > 600:
            try:
                import phone_link
                if phone_link.configured():
                    _mark(key)
                    phone_link.send_to_phone(action="message", text=f"Reminder: {names} due tomorrow.")
                    return
            except Exception:
                pass
    key = "day:" + today.isoformat()
    due_today = _between(items, today, today)
    if due_today and not _said(key) and 11 <= now.hour < 16 and here and not _quiet():
        _mark(key)
        names = _join([_label(i) + (f" (by {i['time']})" if i.get("time") else "") for i in due_today[:4]])
        card = None
        if len(due_today) >= 3:
            card = {"title": f"Due today  ·  {len(due_today)}",
                    "items": [(_label(i), f"by {i['time']}" if i.get("time") else "Due today") for i in due_today[:8]]}
            names = f"{_count_word(len(due_today))} things"
        _say(notice, f"Don't forget, sir: {names} {'is' if len(due_today) == 1 else 'are'} due today.", card=card,
             note="homework due today: " + "; ".join(_label(i) for i in due_today[:8]))
        return
    if _school_on() and proactive_on():
        _new_school(notice, here and not _quiet() and not _gaming())


def _new_school(notice, can_speak: bool):
    import school_feed
    fresh = [s for s in school_feed.items() if s["due"] >= datetime.date.today().isoformat()]
    with _lock:
        data = _load()
        seen = set(data.get("seen_uids") or [])
        if not data.get("seeded"):
            data.update(seeded=True, seen_uids=sorted(s["uid"] for s in fresh))
            _save(data)
            return
        new = [s for s in fresh if s["uid"] not in seen]
        if not new or not can_speak:
            return
        data["seen_uids"] = sorted((seen | {s["uid"] for s in new}))[-2000:]
        _save(data)
    where = school_feed.platform_name()
    today = datetime.date.today()

    def far(d):
        n = (d - today).days
        return "" if n <= 1 else f", in {n} days" if n < 21 else f", in {n // 7} weeks"
    bits = [f"{s['title']} (due {_say_day(datetime.date.fromisoformat(s['due']))}"
            f"{far(datetime.date.fromisoformat(s['due']))})" for s in new[:3]]
    more = f", and {len(new) - 3} more" if len(new) > 3 else ""
    note = (f"new assignments just posted in their school app: {'; '.join(bits)}{more} (today is {today:%A %b} "
            f"{today.day}; every due date in it is still to come)")
    if len(new) == 1:
        notice(f"New on {where}, sir: {bits[0]}.", note=note)
        return
    dues = sorted({s["due"] for s in new})
    first = datetime.date.fromisoformat(dues[0])
    when = (f"All due {_short_day(first, today)}." if len(dues) == 1 else f"The first's due {_short_day(first, today)}.")
    _say(notice, f"{_count_word(len(new))} new on {where}, sir. {when}", note=note,
         card={"title": f"{where}  ·  {len(new)} new",
               "items": [(s["title"], _card_due(datetime.date.fromisoformat(s["due"]), today)) for s in new[:8]]
               + ([(f"and {len(new) - 8} more", "")] if len(new) > 8 else [])})


def _count_word(n: int) -> str:
    return ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"][n] if n <= 10 else str(n)


def _short_day(d: datetime.date, today: datetime.date) -> str:
    n = (d - today).days
    if n == 0:
        return "today"
    if n == 1:
        return "tomorrow"
    if n < 7:
        return f"{d:%A}"
    suf = "th" if 11 <= d.day % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(d.day % 10, "th")
    return f"{d:%A} the {d.day}{suf}"


def _card_due(d: datetime.date, today: datetime.date) -> str:
    n = (d - today).days
    return f"Due {d:%a, %b} {d.day}" + (" · today" if n == 0 else " · tomorrow" if n == 1 else f" · in {n} days")


def _say(notice, text: str, card: dict | None = None, **kw):
    try:
        notice(text, card=card, **kw)
    except TypeError:
        notice(text, **kw)


_started = False


def start(notice, proactive_on, idle_seconds):
    global _started
    if _started:
        return
    _started = True

    def loop():
        time.sleep(90)
        while True:
            try:
                check_once(notice, proactive_on, idle_seconds)
            except Exception as e:
                print(f"[Homework] ⚠️ {e}")
            try:
                import grades
                grades.tick(notice, proactive_on() and not _quiet() and not _gaming(), idle_seconds() < 120)
            except Exception as e:
                print(f"[Grades] ⚠️ {type(e).__name__}: {e}")
            time.sleep(60)
    threading.Thread(target=loop, daemon=True, name="homework").start()
    print("[Homework] reminders on")
