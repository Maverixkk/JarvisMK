"""GET TO KNOW YOU — Jarvis asks about you, so his memory grows on purpose instead of only by accident.

Two ways:
  * "Get to know me" / "ask me some questions" / "learn about me" -> he asks one question at a time about the
    things he doesn't know yet (school, friends, what you're making, goals, your routine, taste…), saves each
    answer to the right place (People / Projects / School / Interests…), and keeps going until you say stop.
  * One a day: in the evening, when you're at the PC and not gaming or on Do Not Disturb, he asks ONE quick
    question. "Stop asking me questions" turns that off; "you can ask me questions again" turns it back on.

Never asks about health, money, passwords, addresses or anything private about other people. Questions he's
already asked, or that his memory already answers, are skipped. State: config/get_to_know.json.
"""
import datetime
import json
import random
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "get_to_know.json"
_lock = threading.Lock()
_active = {"until": 0.0}

# (id, question, kind to save it as, skip if his memory already matches this)
QUESTIONS = [
    ("classes", "What classes are you taking this year?", "school", r"\bclasses?\b.*\b(taking|schedule)|\bschedule\b"),
    ("fav_class", "Which class do you actually like, and which one do you dread?", "school", r"favou?rite class"),
    ("grade", "What grade are you in?", "school", r"\b(freshman|sophomore|junior|senior|\d+(st|nd|rd|th) grade)\b"),
    ("best_friends", "Who are the friends you hang out or game with the most?", "person", r"\bbest friend|friends? (he|they) (play|game)"),
    ("friend_games", "What do you usually play with your friends?", "interest", r"plays? .* with (his|their) friends"),
    ("making", "Are you working on anything right now — a game, a build, a video, anything?", "project", r"\b(working on|building|making)\b"),
    ("making_goal", "What would you want the thing you're making to turn into, if it went really well?", "project", r"\bgoal for\b|\bdream for\b"),
    ("goal_year", "What's something you want to get done or get better at this year?", "fact", r"\b(goal|wants? to get better)\b"),
    ("future", "What do you think you want to do when you're older?", "fact", r"\bwhen (he|they)'?r?e? older\b|\bcareer\b|\bwants? to be an?\b"),
    ("weekday", "What does a normal school day look like for you, from when you wake up to when you get home?", "fact", r"\b(wakes? up|gets? home) at\b"),
    ("bedtime", "Roughly when do you usually go to bed on school nights?", "fact", r"\b(bed ?time|goes to (bed|sleep))\b"),
    ("weekend", "What do you usually do on weekends?", "fact", r"\bweekends?\b"),
    ("music_mood", "What do you put on when you need to focus, and what when you're hyped?", "like", r"\b(focus|studying) music\b|\bto focus\b"),
    ("artists", "Who are a few artists you'd never skip?", "like", r"\bfavou?rite (artists?|singer|band)\b"),
    ("shows", "Any shows or YouTubers you never miss?", "like", r"\b(favou?rite|never miss).*(show|youtuber|channel)\b"),
    ("food", "What's your go-to food or snack?", "like", r"\bfavou?rite (food|snack)\b|\bgo-to (food|snack)\b"),
    ("sport", "Do you play any sports or work out?", "interest", r"\b(gym|works? out|plays? (basketball|football|soccer|baseball|tennis))\b"),
    ("pet", "Do you have any pets?", "fact", r"\b(dog|cat|pet)s?\b"),
    ("annoy", "What's something I do that annoys you, so I can stop?", "lesson", r"(?!x)x"),
    ("more_of", "What's something you wish I'd do more of?", "lesson", r"(?!x)x"),
    ("nickname", "Is there a name you'd rather I call you, or is 'sir' good?", "preference", r"\bcall (him|them|the user)\b"),
    ("discord_role", "What do you do in the Discord servers you're in — run them, mod, just chat?", "fact", r"\b(server owner|runs? a (discord )?server|moderat)\b"),
    ("proud", "What's something you've made or done that you're proud of?", "fact", r"\bproud of\b"),
]
_BY_ID = {q[0]: q for q in QUESTIONS}


def _load() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(d: dict):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(d, indent=1), encoding="utf-8")


def active() -> bool:
    return time.time() < _active["until"]


def end():
    if _active["until"]:
        _active["until"] = 0.0
        print("[GetToKnow] ended")


def _known_text() -> str:
    try:
        import brain
        v = brain.vault()
        if not v:
            return ""
        t = (v / "Jarvis Memory.md").read_text(encoding="utf-8")
        try:
            t += "\n" + (v / "Profile.md").read_text(encoding="utf-8")
        except Exception:
            pass
        return t
    except Exception:
        return ""


def _open_questions() -> list[tuple]:
    asked = set(_load().get("asked") or [])
    known = _known_text()
    out = []
    for q in QUESTIONS:
        if q[0] in asked:
            continue
        if known and re.search(q[3], known, re.I | re.M):
            continue                                     # his memory already has it
        out.append(q)
    return out


def _mark(ids):
    with _lock:
        d = _load()
        d["asked"] = sorted(set(d.get("asked") or []) | set(ids))
        _save(d)


def get_to_know(action: str = "start", **_) -> str:
    a = (action or "start").lower()
    if a in ("daily_off", "off", "stop_daily"):
        with _lock:
            d = _load(); d["daily"] = False; _save(d)
        end()
        return "Okay — no more daily questions. (They can say 'you can ask me questions again' to turn them back on.)"
    if a in ("daily_on", "on"):
        with _lock:
            d = _load(); d["daily"] = True; _save(d)
        return "Daily questions are back on — one a day in the evening, when they're at the PC."
    if a in ("stop", "done", "end"):
        end()
        return "Stopped. Say thanks in a few words."
    if active() and _active.get("ids") and a == "start":
        left = [_BY_ID[i] for i in _active["ids"] if i in _BY_ID]
        _active["until"] = time.time() + 30 * 60
        return ("ALREADY GOING — don't restart. First save their last answer with brain_learn if you haven't "
                "(e.g. their classes = kind school). Then carry on with the next one from this list you haven't "
                "asked yet:\n" + "\n".join(f"- {q[1]}  (kind={q[2]})" for q in left))
    qs = _open_questions()
    if not qs:
        with _lock:                                      # been through them all: start the list again
            d = _load(); d["asked"] = []; _save(d)
        qs = _open_questions()
    if not qs:
        return "You already know the basics — ask them something open: what's new with them lately?"
    pick = qs[:6]
    _mark(q[0] for q in pick)
    _active["until"] = time.time() + 30 * 60
    _active["ids"] = [q[0] for q in pick]
    lines = "\n".join(f"- {q[1]}  (save as kind={q[2]})" for q in pick)
    return ("GET TO KNOW THEM. Ask these ONE at a time, in your own words, warm and short (a butler who's curious, "
            "not a form). After each answer: save it with brain_learn — the right kind (person: one call per "
            "friend named, topics=[their name]; project: topics=[its name]; school; interest; like; fact; lesson) "
            "— then react in a few words and ask the next. Skip one if they already answered it. If an answer "
            "opens something interesting, one follow-up is fine. Never ask about health, money, passwords, "
            "addresses, or private things about other people. Don't call get_to_know start again while it's "
            "going. When they say stop / that's enough, or after these, call get_to_know action=stop.\n" + lines + "\nStart now with the first question.")


# ── one question a day ───────────────────────────────────────────────────────────────────────────────────
def start(notice, proactive_on, idle_seconds):
    def loop():
        time.sleep(600)
        while True:
            try:
                d = _load()
                today = datetime.date.today().isoformat()
                now = datetime.datetime.now()
                ok = (d.get("daily", True) and d.get("last_daily") != today and 16 <= now.hour < 21
                      and proactive_on() and idle_seconds() < 90 and not active())
                if ok:
                    try:
                        import awareness
                        import dnd
                        if awareness.snapshot().get("game") or dnd.quiet():
                            ok = False
                    except Exception:
                        pass
                if ok:
                    qs = _open_questions()
                    if qs:
                        q = random.choice(qs[:8])
                        _active.update(until=time.time() + 180, ids=[q[0]])   # (so he waits for the whole answer)
                        with _lock:
                            d = _load(); d["last_daily"] = today
                            d["asked"] = sorted(set(d.get("asked") or []) | {q[0]}); _save(d)
                        notice(f"Quick question, sir — {q[1][0].lower() + q[1][1:]}", question=True,
                               note=f"the one-a-day get-to-know question (save their answer with brain_learn, "
                                    f"kind={q[2]}; if they'd rather not, drop it; 'stop asking me questions' = "
                                    f"get_to_know action=daily_off)")
            except Exception as e:
                print(f"[GetToKnow] ⚠️ {e}")
            time.sleep(300)
    threading.Thread(target=loop, daemon=True, name="get-to-know").start()
    print("[GetToKnow] one question a day (evenings)")


DECLARATION = {
    "name": "get_to_know",
    "description": ("Learn about the user by asking them questions. 'get to know me', 'ask me some questions', "
                    "'learn more about me' = start (gives you the questions he doesn't know the answers to yet). "
                    "'stop asking me questions' (the one-a-day question) = daily_off; 'you can ask me questions "
                    "again' = daily_on; ending a get-to-know session = stop."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "start | stop | daily_off | daily_on"}}, "required": ["action"]},
}
TOOLS = {"get_to_know": get_to_know}
DECLARATIONS = [DECLARATION]
