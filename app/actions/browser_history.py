"""Your browser history (Opera GX, Opera, Chrome, Edge, Brave, Vivaldi — every profile), for Jarvis to look through when you ask ("what did I search last night?",
"what's the worst thing I've searched?", "what was that site I was on earlier?").

Reads a copy of the browser's history file (the browser is never touched), every profile. Only on request — nothing
is sent anywhere except the answer to your question.
"""
import datetime
import re
import shutil
import sqlite3
import tempfile
import time
import urllib.parse
from pathlib import Path

_SEARCH_SITES = (  # (domain bit, query parameter, label)
    ("google.", "q", "Google"), ("bing.com", "q", "Bing"), ("duckduckgo.com", "q", "DuckDuckGo"),
    ("youtube.com/results", "search_query", "YouTube"), ("search.yahoo.com", "p", "Yahoo"),
    ("reddit.com/search", "q", "Reddit"), ("tiktok.com/search", "q", "TikTok"), ("twitch.tv/search", "term", "Twitch"),
    ("amazon.com/s", "k", "Amazon"), ("search.brave.com", "q", "Brave"), ("chatgpt.com", "q", "ChatGPT"),
)


def _webkit(ts: float) -> int:
    return int((ts + 11644473600) * 1_000_000)


def _unix(v: int) -> float:
    return v / 1_000_000 - 11644473600


def _when(ts: float) -> str:
    d = datetime.datetime.fromtimestamp(ts)
    today = datetime.date.today()
    day = "today" if d.date() == today else "yesterday" if d.date() == today - datetime.timedelta(days=1) \
        else d.strftime("%a %b %d")
    return f"{day} {d.strftime('%I:%M %p').lstrip('0')}"


def _query(sql: str, args=()):
    """Run sql on a copy of each browser profile's history; all rows together."""
    import taste
    rows = []
    for f in taste.history_files():
        tmp = Path(tempfile.gettempdir()) / f"jarvis_hist_q_{abs(hash(str(f)))}.db"
        try:
            try:
                shutil.copy2(f, tmp)
                con = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
            except OSError:
                con = sqlite3.connect(f"file:{f}?mode=ro&immutable=1", uri=True)
            try:
                rows += con.execute(sql, args).fetchall()
            finally:
                con.close()
        except Exception as e:
            print(f"[History] couldn't read {f.parent.name}: {e}")
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    return rows


def _search_from_url(url: str):
    low = url.lower()
    for bit, param, label in _SEARCH_SITES:
        if bit in low:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get(param)
            if q and q[0].strip():
                return label, q[0].strip()
    return None


def searches(days: float = 7, query: str = "", limit: int = 40):
    """Things you searched for (address bar + search sites), newest first: [(time, site, text)]."""
    since = _webkit(time.time() - days * 86400)
    out = {}
    for url, vt in _query("SELECT u.url, v.visit_time FROM visits v JOIN urls u ON u.id = v.url "
                          "WHERE v.visit_time > ?", (since,)):
        hit = _search_from_url(url)
        if hit:
            key = (hit[0], hit[1].lower())
            out[key] = max(out.get(key, (0, ""))[0], _unix(vt)), hit[1]
    # what you typed in the address bar that went to a search engine
    for term, lvt in _query("SELECT k.term, u.last_visit_time FROM keyword_search_terms k JOIN urls u ON u.id = k.url_id "
                            "WHERE u.last_visit_time > ?", (since,)):
        key = ("Google", (term or "").lower())
        if term and key not in out:
            out[key] = _unix(lvt), term
    rows = [(ts, site, text) for (site, _), (ts, text) in out.items()]
    if query:
        q = query.lower()
        rows = [r for r in rows if q in r[2].lower() or q in r[1].lower()]
    return sorted(rows, reverse=True)[:limit]


def visits(days: float = 2, query: str = "", limit: int = 40):
    """Pages you visited, newest first, repeats folded together: [(time, title, url, count)]."""
    since = _webkit(time.time() - days * 86400)
    rows = _query("SELECT u.url, u.title, v.visit_time FROM visits v JOIN urls u ON u.id = v.url "
                  "WHERE v.visit_time > ? ORDER BY v.visit_time DESC", (since,))
    q = (query or "").lower()
    seen, out = {}, []
    for url, title, vt in rows:
        if q and q not in (title or "").lower() and q not in url.lower():
            continue
        key = (title or url).strip().lower()
        if key in seen:
            out[seen[key]][3] += 1
            continue
        seen[key] = len(out)
        out.append([_unix(vt), (title or "").strip(), url, 1])
    return out[:limit]


def top_sites(days: float = 7, limit: int = 15):
    counts = {}
    since = _webkit(time.time() - days * 86400)
    for (url,) in _query("SELECT u.url FROM visits v JOIN urls u ON u.id = v.url WHERE v.visit_time > ?", (since,)):
        host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
        if host:
            counts[host] = counts.get(host, 0) + 1
    return sorted(counts.items(), key=lambda kv: -kv[1])[:limit]


def browser_history(action: str = "searches", query: str = "", days: float = 0, limit: int = 0, **_) -> str:
    action = (action or "searches").lower()
    try:
        import taste
        if not taste.history_files():
            return "Couldn't find any browser history on this PC."
        if action.startswith("search"):
            rows = searches(days or 7, query, limit or 40)
            if not rows:
                return f"No searches{' matching ' + repr(query) if query else ''} in the last {days or 7:g} days."
            return f"Searches (newest first, last {days or 7:g} days):\n" + "\n".join(
                f"{_when(ts)} · {site}: {text}" for ts, site, text in rows)
        if action.startswith("top") or action.startswith("most"):
            rows = top_sites(days or 7, limit or 15)
            return f"Most visited sites (last {days or 7:g} days): " + "; ".join(f"{h} ({n})" for h, n in rows)
        rows = visits(days or 2, query, limit or 40)
        if not rows:
            return f"No pages{' matching ' + repr(query) if query else ''} in the last {days or 2:g} days."
        return f"Pages visited (newest first, last {days or 2:g} days):\n" + "\n".join(
            f"{_when(ts)} · {title or url[:80]}{f' (x{n})' if n > 1 else ''} — {urllib.parse.urlparse(url).netloc}"
            for ts, title, url, n in rows)
    except Exception as e:
        return f"Couldn't read the browser history: {e}"


TOOLS = {"browser_history": browser_history}
DECLARATIONS = [{
    "name": "browser_history",
    "description": ("Look through the user's browser history on this PC (Opera GX, Chrome, Edge, Brave, Opera, Vivaldi) (you DO have access — use this, "
                    "never say you can't see their history). action 'searches' = what they searched for (Google, "
                    "YouTube, etc. and the address bar); 'visits' = pages/sites they went to; 'top' = most visited "
                    "sites. Use for 'what did I search…', 'worst/weirdest thing I searched', 'what was that site/"
                    "video I was on', 'what have I been looking at'. Be playful but kind about embarrassing ones."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "searches | visits | top"},
        "query": {"type": "string", "description": "only results containing this text (optional)"},
        "days": {"type": "number", "description": "how far back (default 7 for searches, 2 for visits)"},
        "limit": {"type": "number", "description": "max results (default 40)"}},
        "required": ["action"]},
}]
