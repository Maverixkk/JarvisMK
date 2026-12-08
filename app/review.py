"""Self-review: Jarvis notes what went wrong (or less well than you needed) and, only while
he's idle, thinks it over and writes it into the vault under Review/.

While you talk to him this only keeps a few lines in memory — no AI calls, no file writes.
Once he's been idle a while, he reviews the flagged exchanges with Claude and writes:
    Review/Open Issues.md          checklist of everything still to fix (tick when fixed)
    Review/Review YYYY-MM-DD.md    the details: what happened, likely cause, suggested fix
"""
import datetime
import json
import re
import threading
import time

import brain

_lock = threading.Lock()
_recent: list[dict] = []        # last few exchanges (context for spotting corrections)
_pending: list[dict] = []       # flagged, waiting for idle-time review
_last_activity = time.time()

IDLE_SECONDS = 45
SLOW_SECONDS = 4.0              # instant (quick-route) commands; AI turns get more room (see record)
_CORRECTION = re.compile(r"^(no\b|nope|not that|that'?s (not|wrong)|wrong|i said|i meant|i mean\b|i didn'?t (say|ask)|"
                         r"why did you|stop\b|that isn'?t|you (didn'?t|misheard|got it wrong)|try again|again\b)", re.I)
_UNSURE = ("not sure", "could you repeat", "didn't catch", "what do you mean", "which one", "i couldn't",
           "couldn't", "can't", "failed", "didn't start", "isn't connected", "not found", "too many steps",
           "couldn't reach", "rejected")


def activity():
    global _last_activity
    _last_activity = time.time()


SOURCES = ("voice", "typed", "phone")


def record(user: str, reply: str, tools: list | None = None, seconds: float = 0.0, route: str = "claude",
           interrupted: bool = False, source: str = "voice"):
    """Called after every exchange. Cheap: just flags and remembers. source = how the request arrived:
    'voice' (speech recognition), 'typed' (his window) or 'phone' (the phone link) — only voice can be misheard."""
    activity()
    try:
        import incognito
        if incognito.on():
            return                                       # (Dec 1: incognito: not written into his issue list either)
    except Exception:
        pass
    tools = tools or []
    source = (source or "voice").lower()
    if source not in SOURCES:
        source = "voice"
    ex = {"time": datetime.datetime.now().strftime("%H:%M:%S"), "user": user, "reply": reply,
          "tools": tools, "seconds": round(seconds, 1), "route": route, "source": source, "flags": []}
    low = (reply or "").lower()
    if any(h in low for h in _UNSURE):
        ex["flags"].append("unsure or failed reply")
    if any(t.get("failed") for t in tools):
        ex["flags"].append("tool failed")
    # every AI turn takes a few seconds, so only flag what's genuinely slow (this was ~25% of the bugs list)
    slow = SLOW_SECONDS if route == "quick" else (16.0 if tools else 10.0)
    if seconds > slow:
        ex["flags"].append(f"slow ({seconds:.1f}s)")
    if interrupted:
        ex["flags"].append("you interrupted him")
    if not (reply or "").strip() and not interrupted:
        ex["flags"].append("stayed silent")
    with _lock:
        prev = _recent[-1] if _recent else None
        if prev and _CORRECTION.search(user.strip()) and time.time() - prev["_t"] < 90:
            prev["flags"].append("you corrected him next")
            prev["next"] = user
            _queue(prev)
        elif prev and time.time() - prev["_t"] < 30 and _similar(prev["user"], user) and \
                (prev["flags"] or not (prev["reply"] or "").strip()):
            # only when the first try visibly went wrong — asking for the same thing twice on purpose ("turn it up",
            # "send me another picture") was being flagged on nearly every turn
            prev["flags"].append("you had to repeat yourself")
            prev["next"] = user
            _queue(prev)
        ex["_t"] = time.time()
        _recent.append(ex)
    try:
        import learner                                   # writes down what you want, so it sticks
        learner.observe(user, reply, tools)
    except Exception as e:
        print(f"[Learner] ⚠️ {e}")
    with _lock:
        del _recent[:-6]
        if ex["flags"]:
            _queue(ex)


def _queue(ex):
    if ex not in _pending:
        _pending.append(ex)


def _similar(a: str, b: str) -> bool:
    import difflib
    a, b = a.lower().strip(), b.lower().strip()
    return len(a) > 6 and difflib.SequenceMatcher(None, a, b).ratio() > 0.75


# ── idle-time review ─────────────────────────────────────────────────────────
def start(is_idle):
    threading.Thread(target=_loop, args=(is_idle,), daemon=True, name="self-review").start()


def _loop(is_idle):
    while True:
        time.sleep(10)
        try:
            if not _pending or time.time() - _last_activity < IDLE_SECONDS or not is_idle():
                continue
            with _lock:
                batch = list(_pending)
                _pending.clear()
            _review(batch)
        except Exception as e:
            print(f"[Review] ⚠️ {e}")


def _review(batch: list[dict]):
    clean = [{k: v for k, v in ex.items() if not k.startswith("_")} for ex in batch]
    try:
        import claude_client as cc
        already = _open_titles()
        text = cc.complete_json(
            json.dumps(clean, ensure_ascii=False, indent=1) +
            ("\n\nAlready on the open-issues list (don't write these again):\n- " + "\n- ".join(already)
             if already else ""),
            system=(
                "You are reviewing your own recent performance as JARVIS, a voice assistant on the user's Windows PC "
                "(speech recognition -> Claude with tools -> spoken reply; some commands are handled instantly "
                "without Claude, route='quick'). Each item was flagged automatically. For each one that was a real "
                "problem — misheard speech, wrong action, wrong tool, failed tool, slow, unhelpful or wordy reply, "
                "needing a correction — write an issue. Skip items that were actually fine. Skip anything already on the "
                "open-issues list. Don't write an issue that is ONLY about speed unless it took over 10 seconds. "
                "screen_process results show only a text placeholder here because the screenshot itself was attached "
                "separately — that is normal, not a bug.\n"
                "Ground rules (wrong diagnoses here have already caused bad fixes):\n"
                "- Each item has a 'source': 'voice' (spoken, through speech recognition), 'typed' (typed into his "
                "window) or 'phone' (sent from the phone link). Only call something a speech-recognition / mishearing "
                "problem (area 'speech recognition') when source is 'voice' — typed and phone text was never misheard.\n"
                "- A tool result ending in \"[This exact call already failed the same way…\" was annotated by the "
                "code AFTER that call ran — it is not evidence he ignored the warning. Only flag a repeated call if the "
                "same call happens again later, after that note.\n"
                "- Tool results here are SHORTENED copies (cut to a few hundred characters for this review); Claude "
                "saw the full result. Never say a tool's output was clipped, truncated or cut off.\n"
                "- Device, app, game and contact names can look odd but be real (e.g. 'Pixel Buds Pro - Find My' is "
                "the user's actual AirPods' Bluetooth name). Don't call a name garbled, misheard or invented unless the "
                "exchange itself shows it's wrong.\n"
                "- An exchange flagged 'you interrupted him' with an empty reply was CUT OFF on purpose: the user "
                "spoke again (or pressed Stop) before he answered, so his answer was dropped. That's not a missing "
                "reply — only flag it if the NEXT exchange shows the new request then went wrong.\n"
                "- Restarting / opening a game counts from when he answered: he answers right away and the launch "
                "finishes in the background, so a launch's total seconds alone isn't a slow reply.\n"
                "Be specific and honest; the developer will read this to fix your code.\n"
                "Return ONLY JSON: {\"issues\": [{\"title\": short, \"severity\": \"high|medium|low\", "
                "\"area\": \"speech recognition|instant commands|tool choice|tool bug|spotify|apps|speed|reply style|other\", "
                "\"what_happened\": one or two sentences, \"likely_cause\": one sentence, "
                "\"suggested_fix\": one concrete sentence, \"related\": [app/song/topic names]}]}"),
            max_tokens=3000)
        if not isinstance(text, dict):
            raise ValueError("no valid JSON from the review")
        issues = text.get("issues", [])
    except Exception as e:
        print(f"[Review] AI review failed ({e}); writing the raw flags instead")
        issues = [{"title": ", ".join(ex["flags"]), "severity": "medium", "area": "other",
                   "what_happened": f"You said {ex['user']!r}; he replied {ex['reply']!r}.",
                   "likely_cause": "not analysed", "suggested_fix": "review", "related": []} for ex in clean]
    if issues:
        _write(issues, clean)
        print(f"[Review] 📝 wrote {len(issues)} issue(s) to the vault")


def _open_titles(limit: int = 60) -> list[str]:
    """Titles of issues still open, so the review doesn't keep re-filing the same thing."""
    try:
        v = brain.vault()
        hub = v / "Review" / "Open Issues.md" if v else None
        if not hub or not hub.exists():
            return []
        out = []
        for line in hub.read_text(encoding="utf-8").splitlines():
            if line.startswith("- [ ]") and " — " in line:
                out.append(re.sub(r"\s*\(\[\[.*$", "", line.split(" — ", 1)[1]).strip())
        return out[-limit:]
    except Exception:
        return []

def _write(issues: list[dict], raw: list[dict]):
    v = brain.vault()
    if not v:
        return
    brain.ensure_structure()
    folder = v / "Review"
    folder.mkdir(exist_ok=True)
    day = datetime.date.today().isoformat()
    name = f"Review {day}"
    path = folder / f"{name}.md"
    hub = folder / "Open Issues.md"
    now = datetime.datetime.now().strftime("%H:%M")
    with brain._lock:
        if not path.exists():
            path.write_text(f"# {name}\n\nPart of [[Open Issues]] · [[{day}]]\n\n", encoding="utf-8")
        if not hub.exists():
            hub.write_text("# Open Issues\n\nThings Jarvis thinks he got wrong or did less well than needed. "
                           "Tick a box once it's fixed.\n\nLinked from [[Jarvis Memory]]\n\n", encoding="utf-8")
        body, ticks = [], []
        for i in issues:
            title = re.sub(r"\s+", " ", str(i.get("title", "Issue"))).strip()[:90]
            sev = str(i.get("severity", "medium")).lower()
            area = str(i.get("area", "other"))
            links = [brain._title(r) for r in (i.get("related") or [])[:4] if r]
            link_text = " ".join(f"[[{l}]]" for l in links if (next(v.rglob(f"{l}.md"), None)))
            body += [f"## {now} · {title}",
                     f"- **Severity:** {sev} · **Area:** {area} {link_text}".rstrip(),
                     f"- **What happened:** {i.get('what_happened', '')}",
                     f"- **Likely cause:** {i.get('likely_cause', '')}",
                     f"- **Suggested fix:** {i.get('suggested_fix', '')}", ""]
            ticks.append(f"- [ ] {day} {now} · **{sev}** · {area} — {title} ([[{name}]])")
        evidence = ["<details><summary>Raw exchanges</summary>", "", "```json",
                    json.dumps(raw, ensure_ascii=False, indent=1), "```", "</details>", ""]
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(body + evidence) + "\n")
        with open(hub, "a", encoding="utf-8") as fh:
            fh.write("\n".join(ticks) + "\n")
