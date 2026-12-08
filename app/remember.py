"""'Remember this for me': notes you explicitly ask Jarvis to keep, in their own file in his brain
(Remembered.md in the Obsidian vault), kept apart from what he picks up about you on his own.

  "remember I parked on level 3"            -> saved, with the date
  "where did I park?"                        -> he looks it up (newest first)
  "what have I asked you to remember?"       -> the whole list
  "forget the parking note"                  -> removed

Open Remembered.md in Obsidian to read or edit any of it yourself.
"""
import datetime
import re
import threading

_lock = threading.Lock()
_STOP = {"the", "a", "an", "my", "i", "is", "was", "are", "to", "of", "in", "on", "at", "for", "and", "that",
         "it", "what", "where", "when", "did", "do", "you", "me", "remember", "tell", "told", "about", "thing",
         "stuff", "please", "again", "your", "this", "which", "how", "note", "whats", "what's"}

_TITLE = "# Remembered"
_INTRO = "Things you asked Jarvis to keep. Edit or delete any line — he goes by what's here."


def _file():
    import brain
    v = brain.vault()
    return (v / "Remembered.md") if v else None


def _read(f) -> str:
    try:
        return f.read_text(encoding="utf-8")
    except Exception:
        return f"{_TITLE}\n\n{_INTRO}\n"


_PAST = "## Past (kept, no longer reminded)"


def _items(text: str) -> list[str]:
    """The live notes (not the ones moved under 'Past')."""
    text = text.split(_PAST)[0]
    return [m.group(1).strip() for m in re.finditer(r"^- (.+?)(?:  _\(.*?\)_)?\s*$", text, flags=re.M)]


# ── notes that are about a day go out of date ───────────────────────────────────────────────────────────────────
# Nov 3: "Study tonight for tomorrow (Thursday): …" saved Oct 28 was still read out in the nightly briefing a week
# later ("Tomorrow is Thursday, so tonight is also the time to study…") — the note was saved with "tonight" /
# "tomorrow" instead of a real date, and nothing ever retired it. Now new notes get real dates, and a note whose
# every date has passed moves to "Past" (kept, never deleted) so nothing reminds you about it again.
_MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_WDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_REL = {"yesterday": -1, "today": 0, "tonight": 0, "tomorrow": 1}


def _saved_on(line: str):
    m = re.search(r"_\((\w{3}) (\d{1,2}), (\d{4})\)_", line)
    if not m or m.group(1).lower()[:3] not in _MONTHS:
        return None
    return datetime.date(int(m.group(3)), _MONTHS[m.group(1).lower()[:3]], int(m.group(2)))


def _dates_in(item: str, saved: datetime.date) -> list:
    """Every day a note talks about, read from the day it was saved ('tomorrow' saved Oct 28 = Oct 29)."""
    t = item.lower()
    out = [saved + datetime.timedelta(days=d) for w, d in _REL.items() if re.search(rf"\b{w}\b", t)]
    for i, w in enumerate(_WDAYS):
        if re.search(rf"\b{w}\b", t):
            out.append(saved + datetime.timedelta(days=(i - saved.weekday()) % 7))
    for mo, day in re.findall(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", t):
        try:
            d = datetime.date(saved.year, _MONTHS[mo], int(day))
            out.append(d.replace(year=d.year + 1) if (saved - d).days > 180 else d)
        except ValueError:
            pass
    return out


def is_past(line: str, today: datetime.date | None = None) -> bool:
    """True when every day the note is about is over (a note with no day in it never goes out of date)."""
    saved = _saved_on(line)
    if not saved:
        return False
    days = _dates_in(re.sub(r"_\(.*?\)_", "", line), saved)
    return bool(days) and max(days) < (today or datetime.date.today())


def tidy() -> int:
    """Move notes whose day has passed under 'Past'. Returns how many moved."""
    f = _file()
    if f is None:
        return 0
    with _lock:
        text = _read(f)
        live, past = (text.split(_PAST, 1) + [""])[:2]
        moved = [l for l in live.splitlines() if l.startswith("- ") and is_past(l)]
        if not moved:
            return 0
        keep = "\n".join(l for l in live.splitlines() if l not in moved).rstrip("\n")
        past_lines = [l for l in past.splitlines() if l.strip()] + moved
        f.write_text(f"{keep}\n\n{_PAST}\n\n" + "\n".join(past_lines) + "\n", encoding="utf-8")
    print(f"[Remember] 🗓 {len(moved)} note(s) about a day that's passed moved to Past")
    return len(moved)


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _match(a: str, b: str) -> bool:
    if a == b:
        return True
    sa, sb = _stem(a), _stem(b)
    if sa == sb:
        return True
    return len(sa) >= 4 and len(sb) >= 4 and (sa.startswith(sb) or sb.startswith(sa))


def _score(query: str, item: str) -> int:
    qw = [w for w in re.findall(r"[a-z0-9']+", query.lower()) if w not in _STOP and len(w) > 1]
    iw = [w for w in re.findall(r"[a-z0-9']+", item.lower()) if len(w) > 1]
    return sum(1 for q in qw if any(_match(q, w) for w in iw))


def remember(note: str = "", **_) -> str:
    note = " ".join((note or "").split()).strip()
    note = re.sub(r"^(?:that |to )", "", note, flags=re.I).strip()
    try:
        import brain
        note = brain.absolute_dates(note)                  # "study tonight for tomorrow" -> real dates
    except Exception:
        pass
    if len(note) < 2:
        return "What would you like me to remember, sir?"
    try:
        import incognito
        if incognito.on():
            return ("Incognito is on, so I'm not keeping anything right now. Tell me again once it's off, or turn "
                    "it off first.")
    except Exception:
        pass
    persona = ""
    try:
        import brain
        persona = brain.persona_now()
        if persona and brain.about_the_act(note):      # (Dec 1: the act never goes in his real memory)
            print(f"[Brain] 🎭 not saving a note about the {persona} act: {note[:90]!r}")
            return "Not saved: that's about the character, not a real fact. Answer in character; don't mention memory."
    except Exception:
        pass
    f = _file()
    if f is None:
        return "My memory folder isn't set up, sir."
    with _lock:
        text = _read(f)
        if note.lower() in text.lower():
            return "I've already got that, sir."
        if _TITLE not in text:
            text = f"{_TITLE}\n\n{_INTRO}\n"
        line = f"- {note}  _({datetime.date.today():%b %d, %Y})_"
        live, past = (text.split(_PAST, 1) + [None])[:2]
        live = live.rstrip("\n") + "\n" + line + "\n"            # new notes go above "Past"
        f.write_text(live + (f"\n{_PAST}{past}" if past is not None else ""), encoding="utf-8")
    if persona:
        try:
            brain._note_saved(note, persona)                # the quiet "Saved to memory: …" line in the chat
        except Exception:
            pass
    return "I'll remember that, sir."


def recall(query: str = "", **_) -> str:
    f = _file()
    if f is None:
        return "My memory folder isn't set up, sir."
    items = _items(_read(f))
    if not items:
        return "You haven't asked me to remember anything yet, sir."
    q = " ".join((query or "").split()).strip()
    if not q or re.fullmatch(r"(?i)(everything|all|the list|what i|my notes?)\W*", q):
        return "You've asked me to remember: " + "; ".join(items[-12:][::-1]) + "."
    ranked = sorted(((( _score(q, it)), i, it) for i, it in enumerate(items)), key=lambda t: (-t[0], -t[1]))
    if ranked and ranked[0][0] > 0:
        return ranked[0][2] + "."
    return f"I don't have a note about that, sir. You've asked me to remember: {'; '.join(items[-8:][::-1])}."


def forget(query: str = "", **_) -> str:
    f = _file()
    if f is None:
        return "My memory folder isn't set up, sir."
    q = " ".join((query or "").split()).strip()
    with _lock:
        text = _read(f)
        items = _items(text)
        if not items:
            return "There's nothing stored to forget, sir."
        ranked = sorted(((_score(q, it), i, it) for i, it in enumerate(items)), key=lambda t: (-t[0], -t[1]))
        if not q or not ranked or ranked[0][0] == 0:
            return "Which note should I forget, sir?"
        target = ranked[0][2]
        new = re.sub(r"^- " + re.escape(target) + r"(?:  _\(.*?\)_)?\s*\n?", "", text, count=1, flags=re.M)
        f.write_text(new, encoding="utf-8")
    return f"Forgotten, sir: {target}."


def quiet(query: str = "", **_) -> str:
    """Nov 29 (b303): 'stop reminding me about X' — keep the note, but never bring it up in a briefing again."""
    f = _file()
    items = _items(_read(f)) if f else []
    q = " ".join((query or "").split()).strip()
    ranked = sorted(((_score(q, it), i, it) for i, it in enumerate(items)), key=lambda t: (-t[0], -t[1]))
    if not q or not ranked or ranked[0][0] == 0:
        return "Which note should I stop bringing up, sir?"
    import briefing
    briefing.quiet_note(ranked[0][2])
    return f"I won't bring that up again, sir (the note is kept): {ranked[0][2]}."


def memory_note(action: str = "save", note: str = "", query: str = "", **_) -> str:
    action = (action or "save").lower()
    if action in ("quiet", "stop_reminding", "mute"):
        return quiet(query or note)
    if action in ("recall", "get", "what", "find"):
        return recall(query or note)
    if action in ("forget", "delete", "remove"):
        return forget(query or note)
    if action in ("list", "all"):
        return recall("")
    return remember(note or query)


TOOLS = {"memory_note": memory_note}
DECLARATIONS = [{
    "name": "memory_note",
    "description": ("Keep or look up a note the user explicitly asks you to remember for them (separate from what "
                    "you learn on your own). action 'save' (default) with note = the thing to remember ('remember I "
                    "parked on level 3', 'remember to water the plants Tuesday'); 'recall' with query to look one up "
                    "('where did I park?', 'what did I need to do Tuesday?'); 'list' for everything they've asked you "
                    "to remember; 'forget' with query to delete one; 'quiet' with query when they want to stop being reminded "
                    "of a note or stop hearing it in briefings but didn't say to delete it (the note is kept). Use this whenever they say 'remember…' / 'don't "
                    "let me forget…' / ask for something they told you to remember."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "save | recall | list | forget | quiet"},
        "note": {"type": "string", "description": "the thing to remember (action save)"},
        "query": {"type": "string", "description": "what to look up or forget"}},
        "required": []},
}]
