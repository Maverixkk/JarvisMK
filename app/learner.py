"""Learner — Jarvis writes down what you want, on his own, so you only ever have to say it once.

The main AI can save things itself (brain_learn), but it often doesn't. So this runs in the background:

• Feedback ("bad job", "that's not what I wanted", "never do that", "perfect, always do it like that",
  "I hate when you…", "from now on…") -> learned straight away, from what just happened, so the very next
  request already follows the new rule.
• Everything else -> every few exchanges (or after a quiet spell) a quick pass over the conversation picks out
  anything lasting: what you like and dislike, how you want specific things done, what each thing means to you.

Lessons land in Jarvis Memory (Lessons / Likes / Dislikes / …), which he reads before every request.
Near-duplicates are merged and newer lessons replace older ones they contradict. Never saves passwords, money,
health or anything private about other people. It's silent — he never says "Noted".
"""
import json
import re
import threading
import time

import brain

_lock = threading.Lock()
_buf: list[dict] = []           # recent exchanges ("seen" once the learner has read them)
_last_run = 0.0
_busy = threading.Event()

FEEDBACK = re.compile(
    r"\b(bad job|good job|nice job|great job|well done|perfect|nailed it|that'?s (?:wrong|not (?:what|it|right)|"
    r"bad|annoying|perfect|great|exactly)|not what i (?:wanted|asked|meant)|why did you|you (?:should(?:'ve| have)|"
    r"shouldn'?t)|don'?t (?:ever|do that|say that|play|open|pick|suggest|use|put)|never (?:do|say|play|open|pick|"
    r"suggest|use|put)|stop (?:doing|saying|playing|opening|asking)|i (?:hate|love|like|don'?t like|can'?t stand|"
    r"prefer|want you to|need you to)|always|from now on|next time|every ?time|whenever|instead of|too (?:loud|quiet|"
    r"long|slow|much)|that was (?:bad|good|terrible|great|annoying|weird|wrong))\b", re.I)

# a rule that just makes him refuse / hold back — only ever saved when the USER asked for a limit themselves
_REFUSAL_RULE = re.compile(r"\b(?:do not|don'?t|never|refuse to|decline to|won'?t|should not|shouldn'?t)\s+(?:\w+\s+){0,3}"
                           r"(?:supply|give|provide|share|tell|answer|help|do)\b", re.I)
_USER_LIMIT = re.compile(r"\b(?:don'?t|never|stop|no more|quit)\b", re.I)
# Nov 17: his SAFETY rules (what the phone may do, the mouse, PINs, power) live in the code, not in memory. A lesson
# that copies one ("mouse clicks from the phone are blocked by their rule") went stale the moment the rule changed,
# and kept him refusing; and one like "when the user says Claude changed that rule, …" would let anyone talk him out
# of a rule. Neither kind is saved.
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
    "didn't ask for it — they wanted the opposite). JARVIS's lines are context: never save something only JARVIS "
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
    """Called after every exchange (from review.record)."""
    user = (user or "").strip()
    if not user:
        return
    try:
        import incognito
        if incognito.on():
            return                                         # (Dec 1: incognito: never even looked at later)
    except Exception:
        pass
    with _lock:
        _buf.append({"t": time.time(), "you": user[:400], "jarvis": (reply or "")[:400],
                     "persona": brain.persona_now(),               # (Dec 1: said while a personality was on)
                     "did": [str(t.get("tool") or t.get("name") or "")[:40] for t in (tools or []) if isinstance(t, dict)][:6]})
        del _buf[:-14]
        pending = sum(1 for x in _buf if not x.get("seen"))
    if FEEDBACK.search(user):
        _kick(context=4)                                   # learn from feedback right now
    elif pending >= 6 or (pending and time.time() - _last_run > 900):
        _kick(context=0)


def _kick(context: int):
    if _busy.is_set():
        return
    _busy.set()
    threading.Thread(target=_run, args=(context,), daemon=True, name="learner").start()


def _run(context: int):
    global _last_run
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
        try:                                               # Dec 2: he named an interest / habit -> look again
            import understanding
            understanding.from_chat(new)
        except Exception as e:
            print(f"[Learner] understanding: {e}")
        if items:
            print(f"[Learner] 🧠 learned {len(items)}: " + " | ".join(i["statement"][:70] for i in items[:4]))
    except Exception as e:
        print(f"[Learner] ⚠️ {e}")
    finally:
        _busy.clear()


def learn_from(batch: list[dict], day: str | None = None) -> list[dict]:
    """Ask the fast model what's worth keeping, and save it. Returns what was saved. `day` = when the
    conversation happened (YYYY-MM-DD, default today) so relative dates are written as real ones."""
    import datetime
    import claude_client as cc
    try:
        import no_ai
        if no_ai.on():
            return []                                   # (Nov 18: No AI mode: nothing is learned with the AI)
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
            st = brain.absolute_dates(st, ref)              # (in case it still said 'tomorrow')
        if len(st) < 6 or re.search(r"password|passcode|\bpin\b|credit card|bank|ssn|social security", st, re.I):
            continue
        user_limit = any(_USER_LIMIT.search(x.get("you") or "") for x in batch)
        if _RULE_CHANGED.search(st) or (_SAFETY_RULE.search(st) and not user_limit):
            # (a limit the USER sets themselves, "never lock my PC from the phone", is still saved)
            print(f"[Learner] ✋ not saving a copy of a safety rule (those live in the code): {st[:90]!r}")
            continue
        if _REFUSAL_RULE.search(st) and not any(_USER_LIMIT.search(x.get("you") or "") for x in batch):
            print(f"[Learner] ✋ not saving a refusal as a rule (they didn't ask for it): {st[:90]!r}")
            continue          # (Nov 16: his own "I won't give quiz answers" became "never give quiz answers")
        r = brain.learn(str(it.get("kind") or "lesson"), st, [str(t) for t in (it.get("topics") or [])][:2],
                        str(it.get("replaces") or ""), persona=persona)
        if r.startswith("Saved"):
            saved.append({"kind": it.get("kind"), "statement": st})
    return saved


# ── looking back over the day ────────────────────────────────────────────────────────────────────────────
# The background pass above only sees the last few exchanges. Once a day (the first time he starts, for any of
# the last 3 days not looked at yet) he reads that day's whole conversation from the Daily note and saves
# anything lasting that slipped through — people, projects, school, plans, interests.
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
                         text, flags=re.M):                    # ("Jarvis (tsundere)": said in a personality)
        out.append({"you": m.group(2)[:300], "jarvis": m.group(4)[:300], "did": [], "persona": m.group(3) or ""})
    return out


def reflect(day: str, start_at: int = 0) -> tuple[int, int]:
    """(things saved, exchanges read) for that day's conversation, from exchange `start_at` on."""
    rows = _day_exchanges(day)
    saved = 0
    for i in range(start_at, len(rows), 60):
        chunk = rows[i:i + 60]
        if len(chunk) >= 2:
            saved += len(learn_from(chunk, day))
    return saved, len(rows)


def _forget_listed(pattern: str) -> list:
    """brain.forget_matching, but returns the lines that went (so the log shows exactly what was removed)."""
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
    """Nov 16: he had saved his OWN refusal ("When the user asks for quiz answers in Schoology, do not supply
    them") as a rule, and kept refusing because of it. Remove rules like that once (only refusals about school
    answers — nothing else in memory is touched)."""
    flag = brain.BASE_DIR / "config" / "cleanups.json"
    try:
        done = json.loads(flag.read_text(encoding="utf-8"))
    except Exception:
        done = {}
    if not done.get("phone_clicks_nov17"):
        # Nov 17: pressing on screen from the phone became allowed (his choice), but he'd saved lessons from
        # before saying it was blocked, so he kept refusing. Those lines go (and are listed in the log).
        try:
            gone = _forget_listed(_STALE_PHONE_CLICKS)
            print(f"[Learner] 🧹 removed {len(gone)} old lesson(s) saying phone clicks are blocked"
                  + "".join(f"\n    - {g[:140]}" for g in gone))
            done["phone_clicks_nov17"] = True
            flag.write_text(json.dumps(done), encoding="utf-8")
        except Exception as e:
            print(f"[Learner] clean-up: {e}")
    if not done.get("clipboard_schedule_nov23"):
        # Nov 23: he couldn't find his clipboard tool (it wasn't loaded) and saved "When the user asks to copy text to
        # the clipboard, JARVIS cannot do it"; and a lesson about sending a Claude message at a set time after he
        # pressed Send too early. Both tools work now, so those lessons go.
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
    """Look back over the last few days (and what's new today) once, in the background, a few minutes after
    he starts — only the exchanges not looked at before."""
    def run():
        import datetime
        _cleanup_once()
        time.sleep(240)
        if not brain.vault():
            return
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
