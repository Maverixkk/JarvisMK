import datetime
import json
import random
import re
import threading
import time
from pathlib import Path
from urllib.parse import quote

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
CACHE = BASE / "config" / "grades.json"
API = "https://api.schoology.com/v1/"
REFRESH = 30 * 60
GOOD = 90.0
FRESH_DAYS = 7
_lock = threading.RLock()


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def keys(cfg: dict | None = None) -> tuple[str, str]:
    c = cfg if cfg is not None else _cfg()
    return str(c.get("schoology_key") or "").strip(), str(c.get("schoology_secret") or "").strip()


def connected(cfg: dict | None = None) -> bool:
    return all(keys(cfg))


def cheers_on(cfg: dict | None = None) -> bool:
    c = cfg if cfg is not None else _cfg()
    return c.get("grade_cheers", True) is not False


def _header(key: str, secret: str) -> str:
    return (f'OAuth realm="Schoology API",oauth_consumer_key="{quote(key, safe="")}",oauth_token="",'
            f'oauth_nonce="{random.SystemRandom().randrange(10 ** 15):015d}",oauth_timestamp="{int(time.time())}",'
            f'oauth_signature_method="PLAINTEXT",oauth_version="1.0",oauth_signature="{quote(secret, safe="")}%26"')


def _get(path: str, who: tuple[str, str], hops: int = 3) -> dict:
    import requests
    m = re.match(r"(?i)https?://api\.schoology\.com/v1/(.*)", path)
    if m:
        path = m.group(1)
    elif "://" in path or path.startswith("/"):
        raise RuntimeError("Schoology sent back an address that isn't Schoology's")
    r = requests.get(API + path, headers={"Authorization": _header(*who), "Accept": "application/json"},
                     timeout=15, allow_redirects=False)
    if r.status_code in (301, 302, 303, 307, 308) and hops > 0:
        return _get(r.headers.get("Location") or "//", who, hops - 1)
    if r.status_code == 401:
        raise RuntimeError("Schoology didn't accept that key. Copy both parts again")
    if r.status_code == 403:
        raise RuntimeError("your school doesn't let this key see that")
    if r.status_code == 429:
        raise RuntimeError("Schoology is busy, try again in a minute")
    if r.status_code != 200:
        raise RuntimeError(f"Schoology had a problem ({r.status_code})")
    try:
        d = r.json()
    except ValueError:
        raise RuntimeError("Schoology's answer wasn't readable")
    return d if isinstance(d, dict) else {}


def _list(v) -> list:
    return v if isinstance(v, list) else [v] if isinstance(v, dict) else []


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _me(who) -> str:
    try:
        d = _get("users/me", who)
        uid = d.get("uid") or d.get("id")
    except RuntimeError as e:
        if "accept that key" in str(e):
            raise
        uid = None
    uid = str(uid or _get("app-user-info", who).get("api_uid") or "")
    if not uid.isdigit():
        raise RuntimeError("Schoology didn't say whose key this is")
    return uid


def _fetch(who, old: dict) -> dict:
    uid = str(old.get("uid") or "") or _me(who)
    sections, path = [], f"users/{uid}/grades"
    for _ in range(8):
        d = _get(path, who)
        sections += _list(d.get("section"))
        path = str((d.get("links") or {}).get("next") or "") if isinstance(d.get("links"), dict) else ""
        if not path:
            break
    classes = dict(old.get("classes") or {})
    want = {str(s.get("section_id")) for s in sections if s.get("section_id")}
    if want - set(classes):
        try:
            for s in _list(_get(f"users/{uid}/sections", who).get("section")):
                classes[str(s.get("id"))] = str(s.get("course_title") or s.get("section_title") or "")
        except RuntimeError as e:
            print(f"[Grades] class names: {e}")
        for sid in sorted(want - set(classes))[:10]:
            try:
                s = _get(f"sections/{sid}", who)
                classes[sid] = str(s.get("course_title") or s.get("section_title") or "")
            except RuntimeError:
                classes[sid] = ""
    items, finals = {}, {}
    for s in sections:
        sid = str(s.get("section_id") or "")
        for f in _list(s.get("final_grade")):
            if f.get("grade") not in (None, "") and (sid not in finals or str(f.get("period_id")) == "final"):
                finals[sid] = str(f["grade"])
        for period in _list(s.get("period")):
            for a in _list(period.get("assignment")):
                g, top = _num(a.get("grade")), _num(a.get("max_points"))
                if g is None or not top or top <= 0 or _num(a.get("exception")) or a.get("pending"):
                    continue
                aid = str(a.get("assignment_id") or "")
                was = (old.get("items") or {}).get(aid) or {}
                items[aid] = {"sid": sid, "grade": g, "max": top, "ts": int(_num(a.get("timestamp")) or 0),
                              "type": str(a.get("type") or ""), "title": was.get("title"),
                              "seen": was.get("seen") or int(time.time())}
    blank = sorted((i for i in items.items() if i[1]["title"] is None), key=lambda i: -(i[1]["ts"] or i[1]["seen"]))
    for aid, i in blank[:12]:
        kind = "discussions" if "discussion" in i["type"] else "assignments"
        try:
            i["title"] = re.sub(r"\s+", " ", str(_get(f"sections/{i['sid']}/{kind}/{aid}", who).get("title") or ""))[:140]
        except RuntimeError:
            i["title"] = ""
    return {"uid": uid, "classes": classes, "finals": finals, "items": items}


def _load() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE)


def _when(i: dict) -> int:
    return i.get("ts") or i.get("seen") or 0


def pct(i: dict) -> float:
    return 100.0 * i["grade"] / i["max"]


def refresh(max_age: float = REFRESH) -> dict:
    who = keys()
    if not all(who):
        return {}
    with _lock:
        old = _load()
        if time.time() - old.get("at", 0) < max_age:
            return old
        try:
            new = _fetch(who, old)
        except Exception as e:
            why = str(e) if isinstance(e, RuntimeError) else f"couldn't reach Schoology ({type(e).__name__})"
            if why != old.get("error"):
                print(f"[Grades] ⚠️ {why}")
            old.update(error=why, at=time.time())
            _save(old)
            return old
        told = set(old.get("told") or [])
        if not old.get("seeded"):
            told |= {a for a, i in new["items"].items() if time.time() - _when(i) > FRESH_DAYS * 86400}
        for a, i in new["items"].items():
            was = (old.get("items") or {}).get(a)
            if was and pct(was) < GOOD <= pct(i):
                told.discard(a)
        new.update(at=time.time(), error="", seeded=True, told=sorted(told & set(new["items"])))
        _save(new)
        return new


def test(who: tuple[str, str]) -> str:
    if not all(who):
        raise RuntimeError("paste both parts first: the key and the secret")
    d = _fetch(who, {})
    n = len(d["items"])
    if not n:
        return "✓ It works. There are no grades on it yet."
    return f"✓ It works. Found {n} grade{'s' if n != 1 else ''} in {len({i['sid'] for i in d['items'].values()})} classes."


_SUBJECTS = [(r"algebra", "algebra"), (r"geometry", "geometry"), (r"calculus", "calculus"), (r"statistics", "statistics"),
             (r"\bmath", "math"), (r"biology", "biology"), (r"chemistry", "chemistry"), (r"physics", "physics"),
             (r"computer|coding|programming", "computer science"), (r"science", "science"), (r"geography", "geography"),
             (r"history|social studies|civics|government", "history"), (r"economics", "economics"),
             (r"psychology", "psychology"), (r"spanish", "Spanish"), (r"french", "French"), (r"german", "German"),
             (r"latin", "Latin"), (r"chinese|mandarin", "Chinese"),
             (r"english|language arts|literature|\bela\b|reading|writing", "English"),
             (r"physical ed|\bp\.?e\b|gym\b", "PE"), (r"health", "health"), (r"theat(?:er|re)|drama", "theater"),
             (r"band\b|orchestra|choir|chorus|music", "music"), (r"\bart\b|drawing|painting|ceramics", "art")]
_KINDS = re.compile(r"\b(test|exam|midterm|quiz|essay|project|presentation|lab|report)\b", re.I)


def subject(course: str) -> str:
    for pat, name in _SUBJECTS:
        if re.search(pat, course or "", re.I):
            return name
    t = re.split(r"\s+[-–:|]\s+|\s*[(\[]", course or "")[0]
    t = re.sub(r"\b(?:[A-Z]*\d[\w.]*|S[12]|H|period|sem(?:ester)?)\b", " ", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -:")
    return (t.title() if t.isupper() else t) if 2 < len(t) <= 32 else ""


def number(p: float) -> str:
    return str(int(p + 0.5) if p >= 100 else min(99, int(p + 0.5)))


def phrase(i: dict, classes: dict) -> str:
    sub, title = subject(classes.get(i["sid"]) or ""), i.get("title") or ""
    kind = _KINDS.search(title)
    n = number(pct(i))
    if kind:
        return f"the {n} on your {sub + ' ' if sub else ''}{kind.group(1).lower()}"
    if sub:
        return f"the {n} in {sub}"
    return f"the {n} on {title}" if 2 < len(title) <= 50 else f"the {n}"


def _news(d: dict) -> list[str]:
    told = set(d.get("told") or [])
    out = []
    for a, i in (d.get("items") or {}).items():
        big = bool(_KINDS.search(i.get("title") or ""))
        if a in told or pct(i) < GOOD or time.time() - _when(i) > FRESH_DAYS * 86400 or (i["max"] < 5 and not big):
            continue
        out.append(((big, pct(i) >= 100, i["max"], _when(i)), a))
    return [a for _, a in sorted(out, reverse=True)]


def peek() -> str:
    if not connected() or not cheers_on():
        return ""
    d = _load()
    news = _news(d)
    return phrase(d["items"][news[0]], d.get("classes") or {}) if news else ""


def cheer() -> str:
    with _lock:
        line = peek()
        if line:
            d = _load()
            d["told"] = sorted(set(d.get("told") or []) | set(_news(d)))
            _save(d)
        return line


def answer(which: str = "") -> str:
    if not connected():
        return ("Grades aren't connected. They can add their Schoology key in Connect accounts, under School (only if "
                "their school lets students have one).")
    d = refresh(600)
    classes, items = d.get("classes") or {}, d.get("items") or {}
    if not items and d.get("error"):
        return f"Couldn't read their grades: {d['error']}."
    w = re.sub(r"\b(my|the|class|grades?|all|in)\b", " ", (which or "").lower()).strip()
    sids = set(classes)
    if w:
        sids = {s for s, n in classes.items() if w in n.lower() or (subject(n) and (w in subject(n).lower()
                                                                    or subject(n).lower() == subject(w).lower()))}
        if not sids:
            return f"No class like '{which}'. Their classes: " + ", ".join(sorted(n for n in classes.values() if n)) + "."
    now = [f"{classes.get(s) or 'a class'}: {g}" for s, g in (d.get("finals") or {}).items() if s in sids]
    last = sorted((i for i in items.values() if i["sid"] in sids), key=lambda i: -_when(i))[:8]
    back = [f"{i.get('title') or 'something'} ({subject(classes.get(i['sid']) or '') or 'a class'}): {i['grade']:g}/{i['max']:g}"
            f" = {number(pct(i))}%, {datetime.date.fromtimestamp(_when(i)):%a %b %d}" for i in last]
    old = f" (Schoology can't be read right now: {d['error']}; this is the last saved copy.)" if d.get("error") else ""
    return ("Class grades: " + "; ".join(now) + ". " if now else "") + \
        ("Latest graded: " + "; ".join(back) + "." if back else "Nothing graded there yet.") + old


_here = {"since": 0.0}


def tick(notice, can_talk: bool, here: bool):
    if not connected():
        return
    refresh()
    now = time.time()
    _here["since"] = (_here["since"] or now) if here else 0.0
    if not here or not can_talk or now - _here["since"] < 240:
        return
    line = cheer()
    if line:
        notice(f"Congratulations on {line}, sir.", key="grades", note="a good new grade on Schoology")
