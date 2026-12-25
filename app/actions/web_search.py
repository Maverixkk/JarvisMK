from __future__ import annotations

import re

_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
_BLOCKED = re.compile(r"enable (?:java ?script|js)|ad ?blocker|are you a (?:robot|human)|captcha|access denied|"
                      r"just a moment|verify you are", re.I)
_RESULTS_HINT = ("(These are short snippets. If the answer is cut off, read the best page with web_search "
                 "mode=read query=<its URL>. If none of these are about what was asked, say the search found "
                 "unrelated pages — or search once more with a more specific query.)")


def _claude_search(question: str) -> str:
    from claude_client import search
    return search(question)


def _duck(query: str, how_many: int = 6) -> list:
    try:
        from ddgs import DDGS
    except ImportError:
        from duckduckgo_search import DDGS
    with DDGS() as d:
        hits = d.text(query, max_results=how_many) or []
    return [{"title": h.get("title") or "", "snippet": h.get("body") or "", "url": h.get("href") or ""} for h in hits]


def _results_text(query: str, hits: list) -> str:
    if not hits:
        return f"Nothing came up for: {query}"
    parts = [f"Search results for: {query}", ""]
    for n, h in enumerate(hits, 1):
        block = [f"{n}. {h['title']}" if h.get("title") else f"{n}."]
        block += [f"   {h[k]}" for k in ("snippet", "url") if h.get(k)]
        parts += block + [""]
    parts.append(_RESULTS_HINT)
    return "\n".join(parts).strip()


def _page_text(url: str, limit: int = 6000) -> str:
    try:
        import requests
        from bs4 import BeautifulSoup
        r = requests.get(url, timeout=10, headers=_UA)
        html = r.text if "charset" in r.headers.get("Content-Type", "").lower() else r.content
        soup = BeautifulSoup(html, "html.parser")
        for junk in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
            junk.decompose()
        body = soup.find("main") or soup.find("article") or soup.find(id="content") or soup.body or soup
        text = re.sub(r"\n\s*\n+", "\n", body.get_text("\n", strip=True))
        if len(text) < 400 and _BLOCKED.search(text):
            return ("COULDN'T READ THAT PAGE (it blocks automatic reading). Answer from the search results you "
                    "already have, or read a different result — don't leave them without an answer.")
        title = soup.title.string.strip() if soup.title and soup.title.string else url
        more = "\n...(page continues)" if len(text) > limit else ""
        return f"Page: {title}\n{text[:limit]}{more}"
    except Exception as e:
        return f"Couldn't read that page: {str(e)[:120]}"


def _side_by_side(items: list, aspect: str) -> str:
    try:
        return _claude_search(f"Compare {', '.join(items)} in terms of {aspect}. Give specific facts and data.")
    except Exception as e:
        print(f"[WebSearch] compare with the AI failed ({e}); using DuckDuckGo")
    out = [f"Comparison: {aspect}", ""]
    for it in items:
        try:
            snips = [h["snippet"] for h in _duck(f"{it} {aspect}", 3) if h.get("snippet")][:2]
        except Exception:
            snips = []
        out.append(f"{it}:")
        out += [f"  - {s}" for s in snips] or ["  (nothing found)"]
    return "\n".join(out)


def web_search(parameters: dict, response=None, player=None, session_memory=None) -> str:
    p = parameters or {}
    query = str(p.get("query") or "").strip()
    items = [str(x) for x in (p.get("items") or []) if str(x).strip()]
    aspect = str(p.get("aspect") or "").strip() or "general"
    mode = str(p.get("mode") or "search").strip().lower()
    if items:
        mode = "compare"
    if not query and not items:
        return "What should I look up, sir?"
    if player:
        player.write_log(f"[Search] {query or ', '.join(items)}")
    print(f"[WebSearch] {mode}: {query or items!r}")

    if mode == "compare":
        return _side_by_side(items, aspect)
    if mode in ("read", "open", "fetch") or re.match(r"https?://", query):
        return _page_text(query)
    try:
        hits = _duck(query)
        if hits:
            print(f"[WebSearch] DuckDuckGo: {len(hits)} result(s)")
            return _results_text(query, hits)
        print("[WebSearch] DuckDuckGo found nothing; asking the AI's web search")
    except Exception as e:
        print(f"[WebSearch] DuckDuckGo failed ({e}); asking the AI's web search")
    try:
        return _claude_search(query)
    except Exception as e:
        print(f"[WebSearch] every way failed: {e}")
        return f"I couldn't search the web just now, sir: {e}"
