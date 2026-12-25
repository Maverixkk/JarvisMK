import json
import re
import threading
import time

import brain

_lock = threading.Lock()
_buf: list[dict] = []
_last_run = 0.0
_busy = threading.Event()

FEEDBACK = re.compile(
    r"\b(bad job|good job|nice job|great job|well done|perfect|nailed it|that'?s (?:wrong|not (?:what|it|right)|"
    r"bad|annoying|perfect|great|exactly)|not what i (?:wanted|asked|meant)|why did you|you (?:should(?:'ve| have)|"
    r"shouldn'?t)|don'?t (?:ever|do that|say that|play|open|pick|suggest|use|put)|never (?:do|say|play|open|pick|"
    r"suggest|use|put)|stop (?:doing|saying|playing|opening|asking)|i (?:hate|love|like|don'?t like|can'?t stand|"
    r"prefer|want you to|need you to)|always|from now on|next time|every ?time|whenever|instead of|too (?:loud|quiet|"
    r"long|slow|much)|that was (?:bad|good|terrible|great|annoying|weird|wrong))\b", re.I)

_REFUSAL_RULE = re.compile(r"\b(?:do not|don'?t|never|refuse to|decline to|won'?t|should not|shouldn'?t)\s+"
                           r"(?:\w+\s+){0,3}(?P<verb>supply|give|provide|share|tell|answer|help|do|open|follow|pick|"
                           r"choose|play|visit|go|search|find|show|load|watch|download|launch|run|comply|let|take)\b"
                           r"|\b(?:refuse|decline)\b", re.I)
_USER_LIMIT = re.compile(r"\b(?:don'?t|never|stop|no more|quit)\b", re.I)


def _asked_for_limit(rule: str, batch: list) -> bool:
    m = _REFUSAL_RULE.search(rule or "")
    verb = (m.group("verb") if m and m.group("verb") else "") or ""
    if not verb:
        return False
    rx = re.compile(rf"\b(?:don'?t|do not|never|stop|no more|quit)\b[^.?!]{{0,40}}\b{verb}\w*", re.I)
    return any(rx.search(x.get("you") or "") for x in batch)
_SAFETY_RULE = re.compile(
    r"(?=.*\b(?:phone|mouse|click\w*|pin|shut ?down|restart|lock\w*|spy)\b)"
    r"(?=.*\b(?:block\w*|rule|not allowed|isn'?t allowed|refus\w*|can'?t|cannot|at the pc|changed|lift\w*|"
    r"override\w*|exception)\b)", re.I)
_RULE_CHANGED = re.compile(r"\b(?:changed|lifted|removed|override\w*|unblock\w*)\b[^.]{0,40}\brules?\b|"
                           r"\brules?\b[^.]{0,40}\b(?:changed|lifted|removed|no longer)\b", re.I)
_STALE_PHONE_CLICKS = (r"(?:(?=.*\bphone\b)(?=.*\b(?:click\w*|mouse)\b)(?=.*\b(?:block\w*|rule|not allowed|"
                       r"refus\w*|can'?t|cannot|at the pc|changed)\b)|mouse click is needed|claude (?:just )?changed)")

SYSTEM = (
    "You are the memory of JARVIS, a voice assistant on the user's PC. Read the recent conversation and pull out "
    "anything LASTING worth remembering so the user never has to say it twice. Don't miss a lesson from their "
    "feedback, but every item must be something that will still matter next week.\n"
    "Only save what the USER said, chose or corrected. Something JARVIS refused or declined is NEVER a rule (the user "
    "didn't ask for it — they wanted the opposite). It's their PC and their call: never write a rule that makes "
    "JARVIS refuse, warn about or talk them out of something they ask for because of what it is (a piracy site, "
    "a mod, a sketchy download) — their joking or bragging about it afterwards is not 'don't do that'. "
    "JARVIS's lines are context: never save something only JARVIS "
    "said, guessed or joked (if JARVIS guessed their favourite food and they didn't confirm it, it isn't a fact); "
    "a command (\"make the lights blue\", \"play X\") is not a like or preference; never save judgements of "
    "their character (\"generous\", \"funny\"). If unsure, leave it out.\n"
    "Never write a lesson that makes JARVIS ask first, offer instead of doing, or need exact names for SAFE things "
    "(playing music or videos, opening apps / sites / games, searching, settings he can undo): the user wants him to "
    "use the closest real thing and say what he used, so for a wrong pick the rule is the better pick (\"'fruits' "
    "on Roblox = Blox Fruits\"), not 'ask first'. Ask-first rules are only for risky things: messages, "
    "deleting, closing / shutting down / restarting, buying, protocols. Never write 'their only X are A and B' — "
    "JARVIS's notes only show some of their things.\n"
    "Kinds:\n"
    "- lesson: a rule for how JARVIS should behave, written as an instruction to himself, specific and concrete "
    "(\"When asked to play music while a game is open, keep it at 20% volume\", \"Never open TikTok LIVE Studio — "
    "'tiktok' means the TikTok app or tiktok.com\", \"Answer 'what's playing' with just the song and artist\"). "
    "Feedback is the most important: if the user says bad job / that's wrong / don't do that, work out from the "
    "previous exchange exactly WHAT went wrong and write the rule that prevents it. If they say good job / "
    "perfect, write the rule that keeps doing exactly that.\n"
    "- like / dislike: their taste in specific things (songs, artists, games, videos, apps, food, styles).\n"
    "- shortcut: 'when I say X I mean Y' -> statement 'X = Y'.\n"
    "- preference: how they like things set (volumes, apps, timings, wording).\n"
    "- fact: lasting facts about THEM (where they're at in life, what they're into, routines).\n"
    "- person: someone they know — name, who they are to the user (friend, brother, teammate…) and lasting things "
    "the user said about them (what they play together, their gamer tag). topics = [that person's name].\n"
    "- project: something they're making or working on (a game, a build, a video) — what it is, where it's at. "
    "topics = [the project's name].\n"
    "- school: their classes, subjects, tests / quizzes / projects coming up (WITH the day), what they're studying. "
    "topics = [\"School\"] or the class name.\n"
    "- event: a plan or date that matters (\"going to Sam's on Saturday 11/1\") — include the date.\n"
    "- interest: a hobby / topic they're into. topics = [the interest].\n"
    "DATES: the conversation happened on the day given. Never write 'today', 'tomorrow', 'tonight', 'this "
    "Friday' — write the real date (\"Math quiz on Thu Oct 29\"). Things that are only about that one day "
    "(a quiz tomorrow) belong in event/school with the date; skip them if the date is already past.\n"
    "Don't copy homework, assignments or due dates that JARVIS read out from their homework list or school app — "
    "those are tracked there already. Do save school things the USER tells him.\n"
    "Each statement must be a whole sentence that makes sense on its own a month from now — name the person or "
    "thing (never 'his username' or 'that thing').\n"
    "Every person, project, class and interest you mention goes in topics — that's how each one gets its own note "
    "and his memory grows. Don't save: one-off requests, small talk, anything already in their memory (it's given "
    "to you), passwords, codes, money, health, addresses, phone numbers, or anything sensitive or embarrassing "
    "about other people. If a new item updates or contradicts an existing memory line, include \"replaces\" with "
    "that old line's text.\n"
    "Return JSON: {\"items\": [{\"kind\": ..., \"statement\": ..., \"topics\": [1-2 names], \"replaces\": \"\"}]} "
    "— an empty list if there's nothing lasting.")


PERSONA_NOTE = (
    "\n\n(Lines marked 'in character' happened while JARVIS was playing a character with a different personality. "
    "From those, save ONLY plain real-life facts about the user (people, school, plans, projects, their taste in "
    "things, how they want tasks done). Never save anything about the character or JARVIS himself: compliments or "
    "feelings toward him / her (\"you're so cute\"), the relationship, flirting, nicknames, the roleplay, or lessons "
    "about how he talks or his tone. If unsure, leave it out.)")


def observe(user: str, reply: str, tools: list | None = None):
    user = (user or "").strip()
    if not user:
        return
    try:
        import incognito
        if incognito.on():
            return
    except Exception:
        pass
    with _lock:
        _buf.append({"t": time.time(), "you": user[:400], "jarvis": (reply or "")[:400],
                     "persona": brain.persona_now(),
                     "did": [str(t.get("tool") or t.get("name") or "")[:40] for t in (tools or []) if isinstance(t, dict)][:6]})
        del _buf[:-14]
        pending = sum(1 for x in _buf if not x.get("seen"))
    if FEEDBACK.search(user):
        _kick(context=4)
    elif pending >= 6 or (pending and time.time() - _last_run > 900):
        _kick(context=0)


def _kick(context: int):
    if _busy.is_set():
        return
    _busy.set()
    threading.Thread(target=_run, args=(context,), daemon=True, name="learner").start()


def _run(context: int):
    global _last_run
    new = []
    try:
        with _lock:
            new = [x for x in _buf if not x.get("seen")]
            old = [x for x in _buf if x.get("seen")][-context:] if context else []
            batch = old + new
            for x in new:
                x["seen"] = True
        if not new:
            return
        items = learn_from(batch)
        _last_run = time.time()
        try:
            import understanding
            understanding.from_chat(new)
        except Exception as e:
            print(f"[Learner] understanding: {e}")
        if items:
            print(f"[Learner] 🧠 learned {len(items)}: " + " | ".join(i["statement"][:70] for i in items[:4]))
    except Exception as e:
        print(f"[Learner] ⚠️ {e}")
        with _lock:
            for x in new:
                x["tries"] = x.get("tries", 0) + 1
                x["seen"] = x["tries"] >= 3
    finally:
        _busy.clear()


def learn_from(batch: list[dict], day: str | None = None) -> list[dict]:
    import datetime
    import claude_client as cc
    try:
        import no_ai
        if no_ai.on():
            return []
    except Exception:
        pass
    try:
        ref = datetime.date.fromisoformat(day) if day else datetime.date.today()
    except ValueError:
        ref = datetime.date.today()
    secs = brain.sections()
    known = "\n".join(f"{k}: " + " | ".join(v[-40:]) for k, v in secs.items() if v)[-6000:]
    persona = next((x.get("persona") for x in batch if x.get("persona")), "")
    convo = "\n".join(f"YOU: {x['you']}\nJARVIS" + (f" (in character: {x['persona']})" if x.get("persona") else "")
                      + f": {x['jarvis']}" + (f"  [used: {', '.join(x['did'])}]" if x["did"] else "")
                      for x in batch)
    if persona:
        convo += PERSONA_NOTE
    res = cc.complete_json(f"Their memory so far:\n{known or '(empty)'}\n\nThe conversation happened on "
                           f"{ref:%A %B} {ref.day}, {ref.year} (today is {datetime.date.today():%A %B} "
                           f"{datetime.date.today().day}):\n{convo}",
                           system=SYSTEM, max_tokens=1200)
    items = (res or {}).get("items") if isinstance(res, dict) else None
    saved = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        st = str(it.get("statement") or "").strip()
        if str(it.get("kind") or "").lower() in brain._DATED_KINDS:
            st = brain.absolute_dates(st, ref)
        if len(st) < 6 or re.search(r"password|passcode|\bpin\b|credit card|bank|ssn|social security", st, re.I):
            continue
        user_limit = any(_USER_LIMIT.search(x.get("you") or "") for x in batch)
        if _RULE_CHANGED.search(st) or (_SAFETY_RULE.search(st) and not user_limit):
            print(f"[Learner] ✋ not saving a copy of a safety rule (those live in the code): {st[:90]!r}")
            continue
        st_ = brain._NOT_REFUSING.sub(" ", st)
        if _REFUSAL_RULE.search(st_) and not _asked_for_limit(st_, batch):
            print(f"[Learner] ✋ not saving a refusal as a rule (they didn't ask for it): {st[:90]!r}")
            continue
        r = brain.learn(str(it.get("kind") or "lesson"), st, [str(t) for t in (it.get("topics") or [])][:2],
                        str(it.get("replaces") or ""), persona=persona)
        if r.startswith("Saved"):
            saved.append({"kind": it.get("kind"), "statement": st})
    return saved


def _day_exchanges(day: str) -> list[dict]:
    v = brain.vault()
    if not v:
        return []
    try:
        text = (v / "Daily" / f"{day}.md").read_text(encoding="utf-8")
    except Exception:
        return []
    out = []
    for m in re.finditer(r"^- (\d\d:\d\d) \*\*You:\*\* (.*?) → \*\*Jarvis(?: \((\w+)\))?:\*\* (.*?)(?: — \[\[.*)?$",
                         text, flags=re.M):
        out.append({"you": m.group(2)[:300], "jarvis": m.group(4)[:300], "did": [], "persona": m.group(3) or ""})
    return out


def reflect(day: str, start_at: int = 0) -> tuple[int, int]:
    rows = _day_exchanges(day)
    saved = 0
    for i in range(start_at, len(rows), 60):
        chunk = rows[i:i + 60]
        if len(chunk) >= 2:
            saved += len(learn_from(chunk, day))
    return saved, len(rows)


def _forget_listed(pattern: str) -> list:
    v = brain.vault()
    rx = re.compile(pattern, re.I)
    gone = []
    if v:
        try:
            gone = [r[2:] for r in (v / "Jarvis Memory.md").read_text(encoding="utf-8").split("\n")
                    if r.startswith("- ") and rx.search(r)]
        except Exception:
            gone = []
    if gone:
        brain.forget_matching(pattern)
    return gone


def _cleanup_once():
    flag = brain.BASE_DIR / "config" / "cleanups.json"
    try:
        done = json.loads(flag.read_text(encoding="utf-8"))
    except Exception:
        done = {}
    if not done.get("phone_clicks_nov17"):
        try:
            gone = _forget_listed(_STALE_PHONE_CLICKS)
            print(f"[Learner] 🧹 removed {len(gone)} old lesson(s) saying phone clicks are blocked"
                  + "".join(f"\n    - {g[:140]}" for g in gone))
            done["phone_clicks_nov17"] = True
            flag.write_text(json.dumps(done), encoding="utf-8")
        except Exception as e:
            print(f"[Learner] clean-up: {e}")
    if not done.get("clipboard_schedule_nov23"):
        try:
            n = brain.forget_matching(r"(?=.*\bclipboard\b)(?=.*\b(?:cannot|can'?t|unable|not able|no way|isn'?t able|"
                                      r"doesn'?t have|has no)\b)")
            n += brain.forget_matching(r"(?=.*\bclaude message\b)(?=.*\b(?:set time|scheduled?|later|timer|at \d)\b)")
            print(f"[Learner] 🧹 removed {n} old lesson(s) saying he can't copy to the clipboard or send at a set time")
            done["clipboard_schedule_nov23"] = True
            flag.write_text(json.dumps(done), encoding="utf-8")
        except Exception as e:
            print(f"[Learner] clean-up: {e}")
    if done.get("quiz_refusal_nov16"):
        return
    try:
        n = brain.forget_matching(r"(?=.*\b(?:quiz|test|homework|assignment|schoology|answers?)\b)"
                                  r"(?=.*\b(?:do not|don'?t|never|refuse|decline|won'?t|not)\b"
                                  r"(?:\s+\w+){0,3}\s+(?:supply|give|provide|share|answer|help))")
        print(f"[Learner] 🧹 removed {n} saved refusal rule(s) about school answers")
        done["quiz_refusal_nov16"] = True
        flag.write_text(json.dumps(done), encoding="utf-8")
    except Exception as e:
        print(f"[Learner] clean-up: {e}")


def start():
    def run():
        import datetime
        _cleanup_once()
        time.sleep(240)
        if not brain.vault():
            return
        try:
            import no_ai
            if no_ai.on():
                return
        except Exception:
            pass
        state_f = brain.BASE_DIR / "config" / "reflected.json"
        try:
            done = json.loads(state_f.read_text(encoding="utf-8"))
            if not isinstance(done, dict):
                done = {}
        except Exception:
            done = {}
        today = datetime.date.today()
        for back in (3, 2, 1, 0):
            day = (today - datetime.timedelta(days=back)).isoformat()
            try:
                n, total = reflect(day, int(done.get(day, 0)))
            except Exception as e:
                print(f"[Learner] ⚠️ look-back for {day} failed: {e}")
                continue
            if total > int(done.get(day, 0)):
                print(f"[Learner] 📖 looked back over {day}: {n} new thing(s) remembered")
            done[day] = total
            try:
                keep = dict(sorted(done.items())[-30:])
                state_f.write_text(json.dumps(keep), encoding="utf-8")
            except Exception:
                pass
    threading.Thread(target=run, daemon=True, name="learner-reflect").start()
