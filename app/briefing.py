"""BRIEFINGS — what you actually need to know, not just "good morning, it's sunny".

Morning (the first time you sit down each day, folded into his greeting):
  * School / today: your calendar (when Google is connected), homework due today (homework.py — yours and
    your school app's) + anything you asked him to remember that's due (tests, projects…).
  * Messages from people who matter — people in your contacts and your People notes — not every ping.
  * Games that updated overnight, and any waiting to update.
  * If the PC crashed or lost power overnight.
Night (once, around 10 pm by default — "night_brief_at" in config — when you're at the PC and not mid-game):
  * Tomorrow's calendar + anything due tomorrow.
  * Unsaved work still open (Blender / editors mark it with *), Roblox Studio still open.
  (Nov 23: "waiting to publish" from the game notes is no longer mentioned in any briefing: owner's request.)
On demand: "brief me", "what's my day look like", "anything I should know?" -> the briefing tool.

Only the vault is read (never written). Nothing is sent anywhere.
"""
import datetime
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "briefing.json"
_DUE = re.compile(r"\b(due|homework|hw|assignment|test|quiz|exam|essay|project|study|studying|school|class|"
                  r"detention|teacher|worksheet|presentation|deadline|submit|turn in)\b", re.I)
_PUBLISH = re.compile(r"waiting (?:for (?:me|you|the user) )?to publish|waiting to publish|not (?:yet )?published|"
                      r"unpublished|ready to publish", re.I)


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _set_state(**kw):
    d = _state()
    d.update(kw)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(d), encoding="utf-8")


def _cfg() -> dict:
    try:
        return json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


# ── pieces ───────────────────────────────────────────────────────────────────────────────────────────────
def calendar_line(day: str = "today") -> str:
    try:
        from actions import gcal
        if not gcal.connected():
            last = _state().get("calendar_nudge", 0)
            if time.time() - last > 6 * 86400:
                _set_state(calendar_nudge=time.time())
                return ("(Google Calendar isn't connected, so school events aren't included — mention ONCE, briefly, "
                        "that connecting Google in Connect accounts would add them.)")
            return ""
        now = datetime.datetime.now().astimezone()
        if day == "tomorrow":
            start = (now + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            end = start.replace(hour=23, minute=59)
        else:
            start, end = now, now.replace(hour=23, minute=59)
        evs = gcal.events_between(start, end, 8)
        if not evs:
            return f"Calendar {day}: nothing."
        items = [f"{e['title']} ({'all day' if e['all_day'] else e['start'].astimezone().strftime('%I:%M %p').lstrip('0')})"
                 for e in evs[:6]]
        return f"Calendar {day}: " + "; ".join(items) + "."
    except Exception as e:
        print(f"[Briefing] calendar: {e}")
        return ""


def due_notes() -> str:
    """Things they asked him to remember that sound like school / deadlines."""
    try:
        import remember
        remember.tidy()                                    # (a note about a day that's passed isn't "due")
        f = remember._file()
        items = remember._items(remember._read(f)) if f else []
        # Nov 29 (b303): a game note about a "test" area matched "test", so a game note was read out
        # as a school reminder in every briefing, and "stop reminding me" only saved a lesson this code never reads.
        # Notes he's told to stop bringing up (memory_note action 'quiet') are kept but skipped here.
        quiet = {_norm(q) for q in _state().get("quiet", [])}
        due = [i for i in items if _DUE.search(i) and _norm(i) not in quiet][-5:]
        return ("They asked you to remember: " + "; ".join(due) + ".") if due else ""
    except Exception:
        return ""


def _important_people() -> set:
    out = set()
    try:
        from actions import contacts
        out |= {n.lower() for n in contacts.names()}
    except Exception:
        pass
    try:
        import brain
        v = brain.vault()
        if v and (Path(v) / "People").exists():
            out |= {p.stem.lower() for p in (Path(v) / "People").glob("*.md")}
    except Exception:
        pass
    return {n for n in out if len(n) >= 2}


def messages_line(hours: float = 12) -> str:
    """Discord / message notifications from people who matter (not every ping)."""
    try:
        import notifications
        items = notifications.recent(hours * 60, 150)
    except Exception:
        return ""
    vip = _important_people()
    who, others = {}, 0
    for i in items:
        if i.get("app") not in ("Discord", "WhatsApp", "Telegram", "Messenger", "Phone Link"):
            continue
        name = re.sub(r"\s*\(.*?\)\s*$", "", i.get("title", "")).strip()
        if name.lower() in vip or any(v in name.lower().split() for v in vip):
            who.setdefault(name, []).append(i.get("body", "")[:80])
        else:
            others += 1
    if not who:
        return f"Messages: nothing from the people who matter ({others} other pings)." if others else ""
    parts = [f"{n} ({len(b)}): \"{b[-1]}\"" for n, b in who.items()]
    return "Messages from people who matter: " + "; ".join(parts[:4]) + (f". Plus {others} other pings." if others else ".")


def games_line(days: int = 1) -> str:
    try:
        from actions.game_updater import _recent_updates
        r = _recent_updates("both", days)
        if re.search(r"nothing updated|isn't installed|No game platforms", r) and "Waiting to update" not in r:
            return ""
        return "Games: " + r
    except Exception:
        return ""


def _s_brain() -> Path | None:
    """The user's Project Notes vault (on a USB stick — the drive letter changes)."""
    import string
    for d in string.ascii_uppercase[2:]:
        p = Path(f"{d}:/Project Notes")
        try:
            if (p / "CLAUDE.md").exists():
                return p
        except Exception:
            continue
    return None


_pub_cache: dict = {}                              # vault path -> (its notes' newest mtime + count, the line)


def _vault_stamp(v: Path):
    """(newest .md modification time, how many) under the vault's Wiki — cheap: stats only, no reading."""
    import os
    newest, n = 0.0, 0
    stack = [str(v / "Wiki")]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif e.name.endswith(".md"):
                            newest, n = max(newest, e.stat().st_mtime), n + 1
                    except OSError:
                        continue
        except OSError:
            continue
    return newest, n


def publish_line(vault: Path | None = None) -> str:
    """'Waiting to publish' items from the Project Notes notes (read only). Cached until a note changes."""
    v = vault or _s_brain()
    if not v:
        return ""
    try:
        stamp = _vault_stamp(v)
    except Exception:
        stamp = None
    hit = _pub_cache.get(str(v))
    if stamp is not None and hit and hit[0] == stamp:
        return hit[1]
    line = _publish_line(v)
    if stamp is not None:
        _pub_cache[str(v)] = (stamp, line)
    return line


def _publish_line(v: Path) -> str:
    found = {}
    try:
        for f in (v / "Wiki").rglob("*.md"):
            if ".trash" in f.parts or "For Claude" in f.parts or "JarvisMK" in f.parts or "People" in f.parts:
                continue                                 # (game notes only — not rules, ideas or people)
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                if _PUBLISH.search(line) and not line.lstrip().startswith("#"):
                    t = re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", line)
                    t = re.sub(r"[*_`>]|⚠️|✅|❌", "", t).strip(" -:.")
                    t = re.sub(r"\s+", " ", t)[:160]
                    found.setdefault(f.stem, []).append(t)
    except Exception as e:
        print(f"[Briefing] vault: {e}")
        return ""
    if not found:
        return ""
    # a sub-note already mentioned on its game's page (a sub-note on a game page) isn't said twice
    found = {n: ls for n, ls in found.items()
             if not any(o != n and any(n.lower() in l.lower() for l in ols) for o, ols in found.items())}
    parts = [f"{note}: {'; '.join(dict.fromkeys(lines))[:220]}" for note, lines in found.items()]
    return "Waiting for them to publish (from their game notes): " + " | ".join(parts[:5]) + "."


_overnight = {}                                    # once per boot: {"day": date it was read, "line": …}


def overnight_line() -> str:
    """Did the PC crash / lose power overnight? Read ONCE per run (it shells out to PowerShell Get-WinEvent, which
    is slow): a crash means a reboot, so a Jarvis that's been running since an earlier day has nothing new to say."""
    if _overnight:
        return _overnight["line"] if _overnight["day"] == datetime.date.today() else ""
    try:
        import quick_tools
        r = quick_tools._power_history(1)
        bad = [p for p in r.split("; ") if re.search(r"lost power|crashed|unexpected", p, re.I)]
        line = ("The PC " + bad[0].split(": ", 1)[-1] + " (" + bad[0].split(": ", 1)[0].split("— ")[-1] + ").") \
            if bad else ""
    except Exception as e:
        print(f"[Briefing] overnight: {e}")
        return ""                                     # (not cached: try again next time)
    _overnight.update(day=datetime.date.today(), line=line)
    return line


def unsaved_line() -> str:
    try:
        import awareness
        wins = awareness.snapshot().get("windows") or []
    except Exception:
        return ""
    unsaved, studio = [], False
    for w in wins:
        t = w.get("title") or ""
        label = awareness._app_label(w.get("proc", ""), t)
        if re.match(r"^\s*[*●]", t) or re.search(r"\s\*\s*[-—]|\*$", t):
            unsaved.append(label)
        if (w.get("proc") or "").lower().startswith("robloxstudio"):
            studio = True
    bits = []
    if unsaved:
        bits.append("Unsaved changes in: " + ", ".join(dict.fromkeys(unsaved)))
    if studio:
        bits.append("Roblox Studio is still open (remind them to save)")
    return ". ".join(bits) + "." if bits else ""


# ── putting it together ──────────────────────────────────────────────────────────────────────────────────
def _on(profile: str) -> bool:
    try:
        import profiles
        return profiles.active(profile)
    except Exception:
        return True


def _homework(day: str) -> str:
    try:
        import homework
        return homework.briefing_line(day)
    except Exception:
        return ""


def morning_facts() -> list[str]:
    jobs = {"cal": lambda: calendar_line("today"), "hw": lambda: _homework("today"), "due": due_notes,
            "msg": lambda: messages_line(12),
            "games": lambda: games_line(1) if _on("gamer") else "",
            "night": overnight_line}
    # (Nov 23, owner: "i just didnt want him talking about the games every second": the "waiting to publish" line
    #  from his game notes came up in every greeting, welcome-home and night briefing. It's out of all of them;
    #  publish_line() is still here, unused.)
    return _gather(jobs)


def night_facts() -> list[str]:
    jobs = {"cal": lambda: calendar_line("tomorrow"), "hw": lambda: _homework("tomorrow"), "due": due_notes,
            "unsaved": unsaved_line}
    return _gather(jobs)


GATHER_SECONDS = 6.0                               # ONE deadline for all the facts together (was 25 s per fact)


def _gather(jobs: dict, deadline: float = GATHER_SECONDS) -> list[str]:
    """Run every fact-finder at once; whatever isn't back by the deadline is left out (and logged)."""
    out, took, lock = {}, {}, threading.Lock()

    def run(k, fn):
        t0 = time.perf_counter()
        try:
            v = fn() or ""
        except Exception as e:
            print(f"[Briefing] {k}: {e}")
            v = ""
        with lock:
            took[k] = time.perf_counter() - t0
            out[k] = v
    start = time.perf_counter()
    ts = [threading.Thread(target=run, args=(k, fn), daemon=True, name=f"brief-{k}") for k, fn in jobs.items()]
    for t in ts:
        t.start()
    end = start + deadline
    for t in ts:
        t.join(timeout=max(0.0, end - time.perf_counter()))
    with lock:
        got = dict(out)                                # a fact that lands after this is dropped
        times = dict(took)
    late = [k for k in jobs if k not in got]
    slow = [f"{k} {s:.1f}s" for k, s in times.items() if s > 1.5]
    if slow or late:
        print(f"[Briefing] ⏱ slow: {', '.join(slow) or 'none'}"
              + (f" | dropped (not back in {deadline:.0f}s): {', '.join(late)}" if late else ""))
    return [got[k] for k in jobs if got.get(k)]


_RULES = ("You are J.A.R.V.I.S., a calm British butler AI, giving the user a short spoken {kind} briefing. From "
          "the facts, say only what's worth knowing, most important first (school / deadlines, then messages from "
          "people who matter, then anything else). Skip empty items, don't list numbers or every detail, no "
          "markdown or emoji, 'sir' at most once, never say 'Jarvis'. Max {words} words.")


def compose(kind: str, facts: list[str]) -> str:
    if not facts:
        return "Nothing you need to know about, sir." if kind == "now" else ""
    try:
        import claude_client as cc
        now = datetime.datetime.now()
        text = cc.complete(f"Now: {now:%A %I:%M %p}.\n" + "\n".join(facts),
                           system=_RULES.format(kind=kind, words=60 if kind != "night" else 50), max_tokens=220).strip()
        if text:
            return text
    except Exception as e:
        print(f"[Briefing] compose: {e}")
    return " ".join(f for f in facts if not f.startswith("("))[:400]


def _night_at() -> str:
    return str(_state().get("night_at") or _cfg().get("night_brief_at") or "22:00")


def _say_time(hhmm: str) -> str:
    try:
        h, m = [int(x) for x in hhmm.split(":")[:2]]
        return datetime.time(h, m).strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    except Exception:
        return hhmm


def _set_night(when: str) -> str:
    w = (when or "").strip().lower()
    if w in ("off", "stop", "never", "none", "no"):
        _set_state(night_off=True)
        return "The night briefing is off. (Say 'turn the night briefing back on' to bring it back.)"
    if w in ("on", "back on", "yes"):
        _set_state(night_off=False)
        return f"The night briefing is back on, at {_say_time(_night_at())}."
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", w)
    if not m:
        return "What time? (like '9:30 pm' or 'off')"
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    ap = (m.group(3) or "").replace(".", "")
    if ap == "pm" and h < 12 or (not ap and 5 <= h <= 11):  # "9" at night = 9 pm
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if not (0 <= h < 24 and 0 <= mi < 60):
        return "That isn't a time I can use."
    _set_state(night_at=f"{h:02d}:{mi:02d}", night_off=False)
    return f"The night briefing will come at {_say_time(f'{h:02d}:{mi:02d}')} from now on."


def briefing(kind: str = "now", night_at: str = "", **_) -> str:
    """The tool: 'brief me' / 'what's my day' (now), 'what's tomorrow' (night-style)."""
    if night_at:
        return _set_night(night_at)
    k = (kind or "now").lower()
    if k in ("rest", "what_else", "more"):                # "what else?" after the short morning greeting
        try:
            import daily
            r = daily.rest_line()
            if r:
                return r
        except Exception as e:
            print(f"[Briefing] rest: {e}")
        k = "now"
    facts = night_facts() if k in ("night", "tomorrow", "evening") else morning_facts()
    if not facts:
        return "Nothing worth mentioning right now."
    return "Briefing facts (say the ones worth knowing, most important first, in a few sentences): " + " ".join(facts)


DECLARATION = {
    "name": "briefing",
    "description": ("A real briefing: calendar / school and deadlines they asked you to remember, messages from people "
                    "who matter, games that updated, overnight crashes; "
                    "night version: tomorrow + unsaved work. For 'brief me', 'what's my day look like', 'anything I "
                    "should know', 'what's tomorrow'. There's also an automatic night briefing every night (10 pm "
                    "by default): 'move my night briefing to 9', 'turn the night briefing off / back on' = night_at. "
                    "kind 'rest' = 'what else?' / 'anything else?' / 'what did you leave out?' after your short "
                    "morning greeting: the rest of it (game updates, new apps, the video you'd offer)."),
    "parameters": {"type": "OBJECT", "properties": {
        "kind": {"type": "STRING", "description": "now (default) | night (tomorrow + unsaved work) | rest (what the morning greeting left out)"},
        "night_at": {"type": "STRING", "description": "set when the automatic night briefing comes: '21:00', '9:30 pm', "
                                                      "'off' or 'on'"}}, "required": []},
}


# ── the night one, on its own ────────────────────────────────────────────────────────────────────────────
def _night_due(now: datetime.datetime) -> bool:
    at = _night_at()
    try:
        h, m = [int(x) for x in at.split(":")[:2]]
    except Exception:
        h, m = 22, 0
    start = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if now.hour < 4:                                     # after midnight still counts as last night
        start -= datetime.timedelta(days=1)
    day = (start.date()).isoformat()
    if _state().get("night_off"):
        return False, day
    return now >= start and _state().get("night_done") != day and (now - start) < datetime.timedelta(hours=5), day


def start(notice, proactive_on, idle_seconds):
    def loop():
        while True:
            time.sleep(60)
            try:
                due, day = _night_due(datetime.datetime.now())
                if not due or not proactive_on() or idle_seconds() > 120:
                    continue
                try:
                    import awareness
                    import dnd
                    if awareness.snapshot().get("game") or dnd.quiet():
                        continue                         # mid-game / do not disturb: wait
                except Exception:
                    pass
                _set_state(night_done=day)
                line = compose("night", night_facts())
                if line:
                    at = _say_time(_night_at())
                    notice(f"Your nightly briefing, sir. {re.sub(r'(?i)^(sir[,.]?\s*)', '', line)}",
                           note=f"the AUTOMATIC night briefing — it comes every night at {at} (nobody asked for it "
                                f"this time; that's how it works). If they ask why: it's the nightly {at} briefing. They "
                                f"can move it ('move my night briefing to 9') or turn it off — briefing night_at.")
            except Exception as e:
                print(f"[Briefing] ⚠️ {e}")
    threading.Thread(target=loop, daemon=True, name="briefing").start()


TOOLS = {"briefing": briefing}
DECLARATIONS = [DECLARATION]


def _norm(t: str) -> str:
    return " ".join(str(t).lower().split()).strip(" .!")


def quiet_note(note: str) -> None:
    """Never bring this remembered note up in a briefing again (the note itself is kept)."""
    d = _state()
    q = [x for x in d.get("quiet", []) if _norm(x) != _norm(note)] + [note]
    _set_state(quiet=q)
