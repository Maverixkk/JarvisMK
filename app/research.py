"""RESEARCH NOTEBOOK (Nov 14): "research the best budget mics for streaming" — a notebook that keeps going.

  * research "<topic>"           he searches the web (in the background — you can keep talking), and writes a
                                 notebook in his memory folder: Research/<Topic>.md — what you wanted to know,
                                 the findings (each with where it came from), and what's still open.
  * "add this page to my mic research"   the page you have open, summed up into the notebook (with its link).
  * "add to my mic research: the Fifine one is $30 at Walmart"   your own note.
  * "dig deeper on the mics"     searches the open questions and adds what's new (nothing repeated).
  * "what have I found about mics?" / "which mic should I get, from my research?"   answered from the notebook.
  * "what am I researching?"     the list.
Findings are never made up: web findings carry their source link; your notes are marked as yours.
"""
import datetime
import json
import re
import threading
import time
from pathlib import Path

SAY = [None]                     # set by main: notice(text) when a background search is done
FOLDER = "Research"
_lock = threading.Lock()
_running = set()


def _vault() -> Path | None:
    import brain
    return brain.vault()


def _title(topic: str) -> str:
    import brain
    t = re.sub(r"^(?:the|my|a|an)\s+", "", (topic or "").strip(), flags=re.I)
    t = re.sub(r"\s+research$", "", t, flags=re.I)
    return brain._title(t)[:70] or "Research"


def _path(topic: str) -> Path | None:
    v = _vault()
    return (v / FOLDER / f"{_title(topic)}.md") if v else None


def _all() -> list[Path]:
    v = _vault()
    return sorted((v / FOLDER).glob("*.md"), key=lambda p: -p.stat().st_mtime) if v and (v / FOLDER).exists() else []


def _find(topic: str) -> Path | None:
    """The notebook they mean: same name, else the one sharing the most words, else the latest (if 'it')."""
    p = _path(topic)
    if p and p.exists():
        return p
    books = _all()
    words = {w for w in re.findall(r"[a-z0-9]+", (topic or "").lower()) if len(w) > 2} - {"research", "the", "my"}
    best, score = None, 0
    for b in books:
        s = len(words & set(re.findall(r"[a-z0-9]+", b.stem.lower())))
        s += len([w for w in words if w.rstrip("s") in b.stem.lower()]) * 0.5
        if s > score:
            best, score = b, s
    if best:
        return best
    if not words and books:
        return books[0]
    return None


def _today() -> str:
    return datetime.date.today().isoformat()


def _new(topic: str, question: str) -> str:
    t = _title(topic)
    return (f"# {t}\n\nType: [[Research]] · started {_today()}\n\n## What I want to know\n{question or topic}\n\n"
            f"## Findings\n\n## Still open\n\n## Sources\n")


def _sections(text: str) -> dict:
    out, cur = {"_head": []}, "_head"
    for ln in text.splitlines():
        m = re.match(r"^## (.+)$", ln)
        if m:
            cur = m.group(1).strip()
            out[cur] = []
            continue
        out.setdefault(cur, []).append(ln)
    return out


def _join(sec: dict) -> str:
    parts = ["\n".join(sec.get("_head", [])).rstrip()]
    for k in ("What I want to know", "Findings", "Still open", "Sources"):
        body = "\n".join(x for x in sec.get(k, []) if x.strip() or False).strip()
        parts.append(f"## {k}\n{body}\n" if body else f"## {k}\n")
    for k, v in sec.items():                               # (anything they added themselves stays)
        if k not in ("_head", "What I want to know", "Findings", "Still open", "Sources"):
            parts.append(f"## {k}\n" + "\n".join(v).strip() + "\n")
    return "\n\n".join(p.rstrip() for p in parts) + "\n"


def _add(path: Path, findings: list, sources: list, open_q: list | None = None) -> int:
    """Append findings (skipping ones already there), sources, and replace the open questions if given."""
    with _lock:
        sec = _sections(path.read_text(encoding="utf-8"))
        have = " ".join(sec.get("Findings", [])).lower()
        n = 0
        for f in findings:
            line = re.sub(r"\s+", " ", f.get("text", "")).strip()
            if not line:
                continue
            key = re.sub(r"[^a-z0-9 ]", "", line.lower())[:60]
            if key and key in re.sub(r"[^a-z0-9 ]", "", have):
                continue
            src = f.get("source") or ""
            sec.setdefault("Findings", []).append(f"- {line}" + (f" ([source]({src}))" if src.startswith("http") else
                                                                  f" ({src})" if src else "") + f" · {_today()}")
            n += 1
        srcs = sec.setdefault("Sources", [])
        for s in sources:
            if s.get("url") and s["url"] not in "\n".join(srcs):
                srcs.append(f"- [{(s.get('title') or s['url'])[:90]}]({s['url']})")
        if open_q is not None:
            sec["Still open"] = [f"- {q}" for q in open_q if q.strip()][:8]
        path.write_text(_join(sec), encoding="utf-8")
    return n


def _web(question: str, already: str = "") -> tuple[list, list, list]:
    """Search, and return (findings [{text, source}], sources [{url, title}], still-open questions)."""
    import claude_client as cc
    resp = cc.anthropic_client().messages.create(
        model=cc.fast_model(), max_tokens=3000,
        system=("Research assistant. Search the web and report SPECIFIC findings (names, prices, numbers, dates, "
                "trade-offs). Cite every finding. Don't repeat what's already known."),
        tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 5}],
        messages=[{"role": "user", "content": question + (f"\n\nALREADY KNOWN (skip):\n{already[:4000]}" if already else "")}])
    text, sources = "", []
    for b in getattr(resp, "content", []) or []:
        if getattr(b, "type", "") != "text":
            continue
        text += b.text
        for c in getattr(b, "citations", None) or []:
            url = getattr(c, "url", "") or (c.get("url") if isinstance(c, dict) else "")
            title = getattr(c, "title", "") or (c.get("title") if isinstance(c, dict) else "")
            if url and all(s["url"] != url for s in sources):
                sources.append({"url": url, "title": title or url})
    if not text.strip():
        raise ValueError("the search came back empty")
    src_list = "\n".join(f"[{i}] {s['title']} {s['url']}" for i, s in enumerate(sources))
    obj = cc.complete_json(
        f"QUESTION: {question}\n\nRESEARCH:\n{text[:12000]}\n\nSOURCES:\n{src_list}",
        system=('Turn this research into notebook entries. JSON: {"findings":[{"text":"one specific finding, one '
                'sentence","source":<index of its source, or -1>}], "open":["question still worth looking into"]}. '
                "Only what the research actually says — nothing added. 3-10 findings, up to 4 open questions."),
        max_tokens=2000) or {}
    findings = []
    for f in obj.get("findings") or []:
        i = f.get("source", -1)
        url = sources[i]["url"] if isinstance(i, int) and 0 <= i < len(sources) else ""
        findings.append({"text": f.get("text", ""), "source": url or "web"})
    return findings, sources, [q for q in obj.get("open") or [] if isinstance(q, str)]


def _bg(topic: str, question: str, deeper: bool):
    path = _find(topic) if deeper else _path(topic)
    key = path.stem if path else topic
    try:
        if not path:
            return
        sec = _sections(path.read_text(encoding="utf-8"))
        known = "\n".join(sec.get("Findings", []))
        q = question or "\n".join(sec.get("What I want to know", [])).strip() or topic
        if deeper:
            opens = [x.lstrip("- ").strip() for x in sec.get("Still open", []) if x.strip()]
            q = (f"{q}\nFocus on: " + "; ".join(opens)) if opens else q
        findings, sources, open_q = _web(q, known)
        n = _add(path, findings, sources, open_q)
        pl = lambda k, w: f"{k} {w}" + ("" if k == 1 else "s")
        msg = (f"Your {path.stem} research is ready: {pl(n, 'finding')}, from {pl(len(sources), 'source')}." if not deeper else
               f"I dug deeper on {path.stem}: {pl(n, 'new finding')}." if n else
               f"I dug deeper on {path.stem} but found nothing new.")
    except Exception as e:
        msg = f"I couldn't finish the {key} research: {e}"
    finally:
        _running.discard(key)
    print(f"[Research] {msg}")
    if SAY[0]:
        try:
            import offers
            offers.say(SAY[0], msg, "tasks")              # (you asked for it: can't be switched off)
        except Exception:
            pass


def start(topic: str, question: str = "") -> str:
    if not (topic or "").strip():
        return "What should I research?"
    v = _vault()
    if not v:
        return "There's no memory folder to keep the notebook in."
    p = _path(topic)
    (v / FOLDER).mkdir(parents=True, exist_ok=True)
    fresh = not p.exists()
    if fresh:
        p.write_text(_new(topic, question), encoding="utf-8")
        try:
            import brain
            brain.touch("Research", "Topics")
        except Exception:
            pass
    if p.stem in _running:
        return f"I'm already researching {p.stem}."
    _running.add(p.stem)
    threading.Thread(target=_bg, args=(topic, question, not fresh), daemon=True, name="research").start()
    return (f"Researching {p.stem} now — I'll tell you when the notebook's ready." if fresh else
            f"You already have a {p.stem} notebook, so I'm adding to it. I'll tell you when it's done.")


def add_note(topic: str, note: str = "", page: bool = False) -> str:
    p = _find(topic)
    if not p:
        if not topic:
            return "Which research notebook? (none yet — say 'research <topic>' to start one)"
        v = _vault()
        if not v:
            return "There's no memory folder to keep the notebook in."
        (v / FOLDER).mkdir(parents=True, exist_ok=True)
        p = _path(topic)
        p.write_text(_new(topic, ""), encoding="utf-8")
    if page:
        import browser_bridge as bb
        try:
            r, text = bb._page_or_error()
        except Exception as e:
            return str(e)
        import claude_client as cc
        sec = _sections(p.read_text(encoding="utf-8"))
        q = "\n".join(sec.get("What I want to know", [])).strip() or p.stem
        obj = cc.complete_json(f"RESEARCH QUESTION: {q}\nPAGE: {r.get('title', '')}\n\n{text[:15000]}",
                               system=('What does this page say that matters for the question? JSON: {"findings":'
                                       '["one specific finding per item"]}. Only what the page says. 1-6 items.'),
                               max_tokens=1200) or {}
        fs = [{"text": f, "source": r.get("url", "")} for f in obj.get("findings") or [] if isinstance(f, str)]
        n = _add(p, fs, [{"url": r.get("url", ""), "title": r.get("title", "")}] if r.get("url") else [])
        return f"Added {n} findings from that page to your {p.stem} research." if n else \
            f"That page didn't have anything new for your {p.stem} research."
    if not (note or "").strip():
        return "What should I add?"
    _add(p, [{"text": note.strip(), "source": "your note"}], [])
    return f"Added to your {p.stem} research."


def show(topic: str = "") -> str:
    p = _find(topic)
    if not p:
        return f"You don't have a research notebook on {topic}." if topic else "You don't have any research notebooks yet."
    text = p.read_text(encoding="utf-8")
    text = re.sub(r"<!-- related:start.*?related:end -->", "", text, flags=re.S)
    return f"NOTEBOOK ({p.stem}) — answer from this only, say what's not in it:\n{text[:9000]}"


def listing() -> str:
    books = _all()
    if not books:
        return "You're not researching anything yet."
    out = []
    for b in books[:12]:
        n = len(re.findall(r"^- ", "\n".join(_sections(b.read_text(encoding="utf-8")).get("Findings", [])), re.M))
        out.append(f"{b.stem} ({n} findings)")
    return "Research notebooks: " + ", ".join(out) + "."


def research(action: str = "start", topic: str = "", question: str = "", note: str = "", page: bool = False,
             **_) -> str:
    a = (action or "start").lower()
    if a in ("list", "all"):
        return listing()
    if a in ("show", "ask", "read", "answer"):
        return show(topic)
    if a in ("add", "note"):
        return add_note(topic, note, bool(page))
    if a in ("deeper", "dig", "more", "continue"):
        p = _find(topic)
        if not p:
            return f"There's no {topic} notebook to dig into. Say 'research {topic}' to start one."
        if p.stem in _running:
            return f"I'm already researching {p.stem}."
        _running.add(p.stem)
        threading.Thread(target=_bg, args=(p.stem, question, True), daemon=True, name="research").start()
        return f"Digging deeper on {p.stem} — I'll tell you what I find."
    return start(topic, question)


TOOLS = {"research": research}
DECLARATIONS = [{
    "name": "research",
    "description": ("A research notebook that keeps going over days (saved in their memory folder, with sources): "
                    "action 'start' (topic, question = what they want to find out) = 'research X' / 'look into X "
                    "for me' — runs in the background and tells them when done; 'add' (topic, note = their own "
                    "note, or page=true for the page they have open: 'add this to my X research'); 'deeper' = dig "
                    "into what's still open; 'show' = 'what have I found about X?' / questions about it — answer "
                    "ONLY from the notebook text returned; 'list' = what they're researching. For a quick one-off "
                    "question use web_search instead."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "start | add | deeper | show | list"},
        "topic": {"type": "string"}, "question": {"type": "string"}, "note": {"type": "string"},
        "page": {"type": "boolean"}}, "required": ["action"]},
}]
