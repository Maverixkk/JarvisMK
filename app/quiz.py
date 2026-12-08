"""QUIZ ME — Jarvis quizzes you out loud on what's coming up, so studying is just talking to him.

"Quiz me" -> he picks your next quiz / test from the homework list (your school app's included, if connected) and
asks one question at a time. You just answer (he listens straight after a question — no "Jarvis" needed). He
says right or wrong in a line, gives the answer when you miss, and keeps going. "Stop" / "that's enough" -> your
score, and what you missed is saved so the next quiz on it starts there.

"Quiz me on the Renaissance", "quiz me for the inequalities quiz", "5 questions on chapter 6 vocab" work too.
Results: config/quizzes.json (only on this PC).
"""
import datetime
import json
import re
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "quizzes.json"
_lock = threading.Lock()
_TESTY = re.compile(r"\b(quiz|quizzes|test|exam|midterm|final|assessment|check ?point)\b", re.I)
_active = {"until": 0.0}           # while a quiz is going, short answers ("stop", "next") go to him, not the
                                   # instant commands (which would pause / skip your music)


def active() -> bool:
    import time
    return time.time() < _active["until"]


def end():
    """You moved on to something else (he used another tool): the quiz is over."""
    if _active["until"]:
        _active["until"] = 0.0
        print("[Quiz] ended (moved on to something else)")


def _load() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(d: dict):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(d, indent=1), encoding="utf-8")


def _key(topic: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (topic or "").lower())).strip()[:60]


def _upcoming(days: int = 14) -> list[dict]:
    try:
        import homework
        today = datetime.date.today()
        items = homework.all_items()
        return [i for i in items if today.isoformat() <= i["due"] <= (today + datetime.timedelta(days=days)).isoformat()]
    except Exception:
        return []


def _when(due: str) -> str:
    try:
        import homework
        # "tomorrow (Fri Oct 30)" -> "tomorrow, Fri Oct 30" (it goes inside brackets here)
        return re.sub(r"^(\w+) \((.+)\)$", r"\1, \2", homework._say_day(datetime.date.fromisoformat(due)))
    except Exception:
        return due


def _past(topic: str) -> str:
    """What happened last time on this (score + what they missed)."""
    k = _key(topic)
    if not k:
        return ""
    best = None
    for name, runs in _load().get("topics", {}).items():
        if runs and (k in name or name in k or len(set(k.split()) & set(name.split())) >= 2):
            best = runs[-1]
    if not best:
        return ""
    missed = "; ".join(best.get("missed") or [])
    return (f"Last time on this ({best['at']}): {best['score']}/{best['total']}."
            + (f" They missed: {missed}. Start with those." if missed else ""))


def quiz_me(action: str = "start", topic: str = "", questions: int = 0, score: int = 0, total: int = 0,
            missed: list | str | None = None, **_) -> str:
    a = (action or "start").lower()
    if a in ("done", "finish", "stop", "end", "score"):
        if not topic or total <= 0:
            return "Say their score out loud; nothing saved (no topic or no questions asked)."
        miss = missed if isinstance(missed, list) else [m.strip() for m in re.split(r";|\n", missed or "") if m.strip()]
        run = {"at": datetime.date.today().isoformat(), "score": int(score), "total": int(total),
               "missed": [str(m)[:120] for m in miss][:12]}
        with _lock:
            d = _load()
            d.setdefault("topics", {}).setdefault(_key(topic), []).append(run)
            d["topics"][_key(topic)] = d["topics"][_key(topic)][-10:]
            _save(d)
        _active["until"] = 0.0
        pct = round(100 * run["score"] / max(1, run["total"]))
        return (f"Saved: {topic} — {run['score']}/{run['total']} ({pct}%). Tell them the score in one line, "
                f"and if they missed any, offer to go over just those.")

    # start: work out what to quiz on
    up = _upcoming()
    tests = [i for i in up if _TESTY.search(i["title"])]
    pick = None
    if topic:
        k = set(_key(topic).split())
        scored = sorted(((len(k & set(_key(i["title"]).split())), i) for i in up),
                        key=lambda x: (-x[0], not _TESTY.search(x[1]["title"]), x[1]["due"]))   # a test beats a packet
        if scored and scored[0][0] >= 1:
            pick = scored[0][1]
    elif tests:
        pick = tests[0]
    if not topic and not pick:
        listed = "; ".join(f"{i['title']} ({_when(i['due'])})" for i in up[:6])
        return ("Nothing that looks like a quiz or test is on their list for the next 2 weeks"
                + (f" (on it: {listed})" if listed else "") + ". Ask what they want to be quizzed on.")
    subject = pick["title"] if pick else topic
    lines = [f"QUIZ on: {subject}" + (f" (due {_when(pick['due'])})" if pick else "") + "."]
    if pick and len(re.findall(r"[A-Za-z]{2,}", pick.get("desc") or "")) >= 3:   # (old cache: "- Link:")
        lines.append(f"From the assignment: {pick['desc']}")
    if topic and pick and _key(topic) not in _key(pick["title"]):
        lines.append(f"They asked for: {topic}.")
    others = [f"{i['title']} ({_when(i['due'])})" for i in tests if i is not pick][:3]
    if others:
        lines.append("Also coming up: " + "; ".join(others) + " (offer one of these next).")
    past = _past(subject)
    if past:
        lines.append(past)
    n = int(questions) if questions and int(questions) > 0 else 0
    import time
    _active["until"] = time.time() + 40 * 60
    lines.append(
        "HOW: You're quizzing them out loud. If you can't tell what the material covers (a vague title like "
        "'Unit 4 quiz' with no class), ask ONE short question first (what class / what it's on). Then ask one "
        "question at a time — short, clear, something a teacher would really ask at their level, a spoken "
        "answer (no long multiple choice). Wait for the answer. Then ONE short line: right ('Correct.') or "
        "wrong + the right answer — then straight into the next question. Mix easy and harder; if they miss "
        "something, come back to it later. Keep count. "
        + (f"Stop after {n} questions. " if n else "Keep going until they say stop / that's enough (offer to stop after 10). ")
        + "At the end call quiz_me action=done with topic, score, total and what they missed, then tell them "
        "the score. Start now with the first question.")
    return "\n".join(lines)


DECLARATION = {
    "name": "quiz_me",
    "description": ("Quiz the user out loud to study: 'quiz me', 'quiz me on the Renaissance', 'help me study for "
                    "my math quiz', '5 questions on chapter 6 vocab'. For 'quiz me on this video / this page / what I'm watching' call browser_tab action=quiz FIRST (it gets the video's transcript). action=start picks their next quiz/test from "
                    "the homework list (or the topic they named) and gives you how to run it. action=done saves "
                    "the score when they stop or the questions run out."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "start | done"},
        "topic": {"type": "STRING", "description": "what to be quizzed on, if they said (or the quiz's name at done)"},
        "questions": {"type": "INTEGER", "description": "how many questions, if they said"},
        "score": {"type": "INTEGER", "description": "done: how many they got right"},
        "total": {"type": "INTEGER", "description": "done: how many questions were asked"},
        "missed": {"type": "STRING", "description": "done: the questions they got wrong, separated by ;"}},
        "required": ["action"]},
}
TOOLS = {"quiz_me": quiz_me}
DECLARATIONS = [DECLARATION]
