from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

CFG = Path(__file__).resolve().parent / "config" / "keyless_learned.json"
_lock = threading.Lock()


def _qc():
    from actions import quick_commands
    return quick_commands


def _nm():
    import noai_more
    return noai_more


_LEAD = re.compile(r"^(?:(?:um+|uh+|er+|erm+|hmm+|mm+|like|so|ok|okay|yo|ayo|aye|oi|hey|bro|bruh|dude|man|jarvis|"
                   r"jervis|please|pls|plz|can you|could you|would you|will you|can u|could u|would u|i want you to|"
                   r"i need you to|i'?d like you to|go ahead and|just|quickly|real quick|now|and|then|also|alright|"
                   r"right|well|actually|yeah|yes|kindly)\b[\s,]*)+")
_TAIL = re.compile(r"(?:[\s,]+(?:please|pls|plz|for me|real quick|quick|rn|right now|now|thanks|thank you|thx|ty|"
                   r"jarvis|bro|bruh|dude|man|lol|lmao|ok|okay|asap|already|real fast|if you can|if you could|"
                   r"thanks jarvis|for a sec|for a second))+$")
_SLANG = [(r"\bwanna\b", "want to"), (r"\bgonna\b", "going to"), (r"\bgimme\b", "give me"), (r"\blemme\b", "let me"),
          (r"\bminimise\b", "minimize"), (r"\bmaximise\b", "maximize"), (r"\bvol\b", "volume"),
          (r"\bu\b", "you"), (r"\bur\b", "your"), (r"\bpercent\b", "%"), (r"(\d)\s+%", r"\1%"),
          (r"\bscreen shot\b", "screenshot"), (r"\bspotty\b", "spotify"), (r"\bwi ?fi\b", "wifi")]
_ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
         "ninety": 90}
_UNIT = re.compile(r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|%|percent|degrees?|times|days?|weeks?|miles?|km|"
                   r"kilometers?|pounds?|kilos?|kg|feet|foot|inches?|celsius|fahrenheit|c|f|o'?clock|am|pm|dollars?|"
                   r"multiplied|divided|plus|minus|x)$")
_BEFORE = {"volume", "brightness", "to", "at", "by", "of", "is", "for", "timer", "times", "plus", "minus", "x",
           "between", "from", "multiplied", "divided", "root", "about", "around", "like"}


def amounts(t: str) -> str:
    w = t.split()
    out, i = [], 0
    while i < len(w):
        x = w[i]
        if x in _ONES or x in _TENS or (x in ("a", "one") and i + 1 < len(w) and w[i + 1] == "hundred"):
            j, n = i, 0
            if w[j] in _TENS:
                n = _TENS[w[j]]
                if j + 1 < len(w) and w[j + 1] in _ONES and 0 < _ONES[w[j + 1]] < 10:
                    j += 1
                    n += _ONES[w[j]]
            elif w[j] in _ONES:
                n = _ONES[w[j]]
            else:
                n = 1
            if j + 1 < len(w) and w[j + 1] == "hundred":
                j += 1
                n *= 100
            prev = w[i - 1] if i else ""
            nxt = w[j + 1] if j + 1 < len(w) else ""
            if _UNIT.match(nxt) or prev in _BEFORE or (prev == "and" and "between" in w[:i]):
                out.append(str(n))
                i = j + 1
                continue
        out.append(x)
        i += 1
    return " ".join(out)


_REWRITES = [
    (r"^how many (\w+) (?:is|are|in) ([\d.]+) ?([a-z]+)$", r"\2 \3 in \1"),
    (r"^(?:i need to|i have to|i gotta|i wanna|i want to) (?:be up|wake up|get up) (?:at|by) (.+)$", r"wake me up at \1"),
    (r"^get me up (?:at|by) (.+)$", r"wake me up at \1"),
    (r"^(?:can you )?time ([\d.]+ (?:seconds?|minutes?|hours?))(?: for me)?$", r"set a timer for \1"),
]


def clean(text: str) -> str:
    t = _qc()._clean(text or "")
    for rx, to in _SLANG:
        t = re.sub(rx, to, t)
    prev = None
    while prev != t:
        prev = t
        t = _LEAD.sub("", t).strip(" ,")
        t = _TAIL.sub("", t).strip(" ,")
    t = amounts(t)
    for rx, to in _REWRITES:
        t = re.sub(rx, to, t)
    return t


def _cleanup(text: str, t0: str):
    t = clean(text)
    if not t or t == t0:
        return None
    if _ABOUT_HIM.search(t):
        return None
    qc = _qc()
    r = qc.try_quick(t)
    if r is None:
        r = _nm().instant(t)
    if r is not None:
        print(f"[Keyless] cleaned up: {t0!r} -> {t!r}")
    return r


def _read() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _key(text: str) -> tuple[str, list]:
    k = clean(text)
    nums = re.findall(r"\d+", k)
    return (re.sub(r"\d+", "#", k) if len(nums) == 1 else k), nums


def remember_yes(said: str, phrase: str):
    try:
        k, nums = _key(said)
        if not k or len(k) > 80:
            return
        p = phrase
        if len(nums) == 1:
            if nums[0] not in phrase:
                k = clean(said)
            else:
                p = re.sub(rf"\b{nums[0]}\b", "#", phrase)
        with _lock:
            d = _read()
            d[k] = {"phrase": p, "at": int(time.time())}
            if len(d) > 300:
                for old in sorted(d, key=lambda x: d[x].get("at", 0))[:len(d) - 300]:
                    d.pop(old, None)
            CFG.parent.mkdir(parents=True, exist_ok=True)
            tmp = CFG.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
            tmp.replace(CFG)
        print(f"[Keyless] learned: {k!r} -> {p!r}")
    except Exception as e:
        print(f"[Keyless] couldn't save what was learned: {e}")


def _learned(text: str, t0: str):
    k, nums = _key(text)
    e = _read().get(k)
    if not e:
        return None
    phrase = e["phrase"].replace("#", nums[0]) if "#" in e["phrase"] and nums else e["phrase"]
    print(f"[Keyless] learned wording: {k!r} -> {phrase!r}")
    return _nm().run_phrase(phrase)


_RECENT: dict = {}
_FRESH = 120


def note(said: str, last, done=None):
    if last is None and not said:
        return
    tool, args = (last[0], dict(last[1] or {})) if last else ("", {})
    if tool in ("did_you_mean", "care"):
        return
    _RECENT.clear()
    _RECENT.update(said=_qc()._clean(said or ""), tool=tool, args=args, at=time.time(), done=str(done or "")[:80])


def _kind() -> str:
    r = _RECENT
    tool, a, said = r.get("tool", ""), r.get("args", {}), r.get("said", "")
    if tool == "volume":
        act = str(a.get("action", ""))
        return {"up": "vol_up", "down": "vol_down", "set": "vol_set", "mute": "mute", "unmute": "unmute"}.get(act, "")
    if tool == "brightness":
        if a.get("change") is not None:
            return "br_up" if float(a["change"]) > 0 else "br_down"
        return "br_set" if a.get("level") is not None else ""
    if tool == "timer" and a.get("action") == "set":
        return "timer"
    if tool == "random_pick":
        return "random"
    if tool == "joke":
        return "joke"
    if re.fullmatch(r"(?:nah |no )?(?:skip(?: (?:this|the|that) (?:song|track|one))?(?: it)?|next(?: song| track| one)?|"
                    r"play the next (?:song|track|one)|go to the next (?:song|track))", said) or "skipped" in r.get("done", ""):
        return "skip"
    if re.fullmatch(r"(?:previous|last|go back a|back one)(?: song| track)?|play the (?:previous|last) (?:song|track)", said):
        return "previous"
    return ""


_AGAIN = re.compile(r"(?:(?:do|play|say|flip|roll|skip|go back) (?:it |that |one )?)?(?:again|one more(?: time)?|"
                    r"another(?: one)?|same again|once more)(?: please)?|do (?:it|that) again|skip (?:another|again)|"
                    r"next(?: one)? again")
_MORE = re.compile(r"(?:(?:a |just a )?(?:little|lil|bit|tad|touch|smidge)(?: bit)? |even |some |a bit |a little |"
                   r"a little bit |little bit |way |much |a lot |lots |bit )?(?:more|further)(?: please| still| again)?|"
                   r"keep going|more more|(?:a )?(?:bit|little|lil|tad) (?:louder|quieter|brighter|dimmer|darker|higher|"
                   r"lower|up|down)|(?:louder|quieter|brighter|dimmer|darker|higher|lower)(?: still| again)?|"
                   r"(?:up|down) (?:a bit|a little|more|some)|again")
_OTHER = re.compile(r"(?:(?:no|nah|wait|oops|nope|uh|ugh)\W+)*(?:go |turn it |do it |the )?"
                    r"(?:(?:the )?other way(?: round)?|(?:the )?opposite(?: way)?|"
                    r"wrong way|reverse(?: it| that)?|go back(?: down| up)?|(?:that'?s |way |it'?s |now )*too much(?: now)?|"
                    r"(?:way |it'?s |that'?s |now |way )*too (?:loud|quiet|bright|dark|dim|high|low|much)(?: now)?|"
                    r"not that (?:loud|bright|much|quiet|dark))")
_MAKE = re.compile(r"(?:(?:no|nah|actually|wait|oh|um|hmm|ok|okay)\W+)*(?:make (?:it|that)|change (?:it|that) to|"
                   r"set (?:it|that) to|put (?:it|that) (?:at|on|to)|do|go to|try|turn (?:it|that) to)(?: like)? "
                   r"(\d{1,3}(?:\.\d+)?)(?:%| %)?(?: (seconds?|secs?|minutes?|mins?|hours?|hrs?))?(?: instead| then)?")
_UPW = re.compile(r"\b(?:louder|higher|up|brighter|quiet|dark|dim|low)\b")
_DOWNW = re.compile(r"\b(?:quieter|lower|down|dimmer|darker|loud|bright|high)\b")


def _level(dev: str, direction: str | None = None, n: int | None = None):
    qc = _qc()
    if dev == "vol":
        phrase = f"set the volume to {n}" if n is not None else f"turn the volume {direction}"
        return qc.try_quick(phrase)
    if n is not None:
        return _nm()._set_brightness(level=n, say=f"Brightness {n}%.")
    return _nm()._set_brightness(change=10 if direction == "up" else -10,
                                 say="Brighter." if direction == "up" else "Dimmer.")


def _follow_up(text: str, t0: str):
    r = _RECENT
    if not r or time.time() - r.get("at", 0) > _FRESH:
        return None
    t = clean(text) or t0
    kind = _kind()
    if not kind:
        return None
    dev = "vol" if kind.startswith("vol") or kind in ("mute", "unmute") else "br" if kind.startswith("br") else ""
    m = _MAKE.fullmatch(t)
    if m:
        n, unit = m.group(1), m.group(2)
        if dev and float(n) <= 100:
            return _level(dev, n=int(float(n)))
        if kind == "timer":
            import timers
            last = str(r["args"].get("duration", ""))
            unit = unit or (re.search(r"(seconds?|minutes?|hours?)", last) or [None, "minutes"])[1]
            if not unit.endswith("s") and float(n) != 1:
                unit += "s"
            dur = f"{n} {unit}"
            timers.cancel_one()
            _qc().LAST = ("timer", {"action": "set", "duration": dur})
            s = timers.set_timer(dur)
            return (s, s)
        return None
    if dev and kind not in ("mute", "unmute"):
        up_now = kind.endswith("up")
        if _OTHER.fullmatch(t):
            if _UPW.search(t) and not _DOWNW.search(t):
                d = "up"
            elif _DOWNW.search(t) and not _UPW.search(t):
                d = "down"
            else:
                d = "down" if up_now else "up"
            if kind.endswith("set") and not (_UPW.search(t) or _DOWNW.search(t)):
                return None
            return _level(dev, d)
        if _MORE.fullmatch(t):
            if re.search(r"\b(?:louder|higher|up|brighter)\b", t):
                d = "up"
            elif re.search(r"\b(?:quieter|lower|down|dimmer|darker)\b", t):
                d = "down"
            elif kind.endswith("set"):
                return None
            else:
                d = "up" if up_now else "down"
            return _level(dev, d)
        return None
    if _AGAIN.fullmatch(t) or (kind in ("skip", "previous") and t in ("more", "one more", "another")):
        phrase = {"skip": "skip this song", "previous": "previous song", "joke": "tell me a joke"}.get(kind)
        if kind == "random":
            a = r["args"]
            phrase = {"coin": "flip a coin", "dice": "roll a dice"}.get(str(a.get("action")))
        if phrase:
            return _nm().run_phrase(phrase)
    return None


SLOTS = [
    ("set the volume to 50", "set the volume to {v}", "n", False,
     "volume 50|make the volume 50|put the volume at 50|change the volume to 50|turn the volume to 50|"
     "make the sound 50|50% volume|set my volume to 50|sound at 50|volume at 50%|put my volume on 50"),
    ("set the brightness to 50", "set the brightness to {v}", "n", False,
     "brightness 50|make the brightness 50|put the brightness at 50|make the screen brightness 50|"
     "change the brightness to 50|screen brightness at 50%|set my screen to 50% brightness|turn the brightness to 50"),
    ("set a timer for 5 minutes", "set a timer for {v}", "d", False,
     "timer 5 minutes|5 minutes timer|time 5 minutes|count down 5 minutes|countdown for 5 minutes|"
     "time me for 5 minutes|start a timer for 5 minutes|put a timer on for 5 minutes|give me a 5 minutes timer|"
     "set timer 5 minutes|start a 5 minutes countdown|time 5 minutes for me"),
    ("wake me up at 7 am", "wake me up at {v}", "c", False,
     "set an alarm for 7 am|alarm at 7 am|alarm for 7 am|i need to be up at 7 am|get me up at 7 am|"
     "wake me at 7 am|set my alarm to 7 am|make an alarm for 7 am"),
    ("open discord", "open {v}", "a", False,
     "launch discord|start discord|pull up discord|boot up discord|open up discord|run discord|fire up discord|"
     "load discord|get discord open|discord open it|start up discord|bring up discord|i want discord open"),
    ("close discord", "close {v}", "a", True,
     "quit discord|exit discord|shut discord|close out of discord|kill discord|get rid of discord|"
     "shut down discord|end discord|turn off discord|exit out of discord"),
    ("switch to discord", "switch to {v}", "a", False,
     "go to discord|show me discord|focus discord|jump to discord|switch over to discord|take me to discord"),
]
_STAND_IN = {"n": "50", "d": "5 minutes", "c": "7 am", "a": "discord"}
_svecs = {"v": None, "owner": []}
_NOT_APPS = {"weather", "music", "settings", "photos", "camera", "clock", "mail", "news", "maps", "tips", "store",
             "phone", "people", "calendar", "movies", "alarms", "feedback", "family", "get help", "video", "videos",
             "media player", "game bar", "solitaire", "sticky notes", "voice recorder", "your phone", "phone link",
             "snipping tool", "this pc", "file explorer", "help", "run", "start", "search", "windows", "microsoft",
             "word", "edge", "teams", "paint", "access", "zoom", "terminal", "notes", "remote", "hub", "connect", "chat",
             "home", "time", "date", "music player", "spotify", "settings app", "control panel", "recorder", "tv"}
_DUR = re.compile(r"\b(\d+(?:\.\d+)?|an?|half an?)\s?(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b")
_CLOCK = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s?(am|pm|a m|p m)\b|\b(?:at|for|to) (\d{1,2})(?::(\d{2}))?\b(?!\s?(?:%|"
                    r"minutes?|mins?|seconds?|hours?))")
_LVL = re.compile(r"\b(\d{1,3})(?:%| %)?(?=\s|$)")


def _apps() -> list:
    try:
        from actions import direct_control as dc
        if not dc._start_apps:
            dc.index_apps()
        names = {n.lower() for n in dc._start_apps} | {n.lower() for n in dc.ALIASES}
    except Exception:
        return []
    return sorted((n for n in names if len(n) >= 3 and n not in _NOT_APPS and re.fullmatch(r"[a-z0-9 .'+&-]+", n)),
                  key=len, reverse=True)


def known_app(name: str) -> bool:
    n = (name or "").lower().strip()
    try:
        from actions import direct_control as dc
        return bool(n) and (n in {x.lower() for x in dc._start_apps} or n in {x.lower() for x in dc.ALIASES})
    except Exception:
        return False


def find_slot(t: str):
    m = _DUR.search(t)
    if m:
        v = m.group(0).replace("half an hour", "30 minutes")
        return "d", v, t[:m.start()] + _STAND_IN["d"] + t[m.end():]
    m = _CLOCK.search(t)
    if m and re.search(r"\b(?:wake|alarm|up at|be up|get me up)\b", t):
        h, mi, ap = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(4), m.group(5), None)
        v = f"{h}:{mi}" if mi else h
        v = f"{v} {ap.replace(' ', '')}" if ap else v
        return "c", v, t[:m.start()] + ("at " if not m.group(1) else "") + _STAND_IN["c"] + t[m.end():]
    m = _LVL.search(t)
    if m and int(m.group(1)) <= 100 and re.search(r"\b(?:volume|sound|brightness|screen|loud|bright)\b", t):
        return "n", m.group(1), t[:m.start()] + _STAND_IN["n"] + t[m.end():]
    for name in _apps():
        mm = re.search(rf"(?<![\w']){re.escape(name)}(?![\w'])", t)
        if mm:
            return "a", name, t[:mm.start()] + _STAND_IN["a"] + t[mm.end():]
    return None


def _slot_vecs():
    with _lock:
        if _svecs["v"] is None:
            import memory_vectors
            texts, owner = [], []
            for i, (shape, _run, _k, _ask, more) in enumerate(SLOTS):
                for w in [shape] + [x for x in more.split("|") if x]:
                    texts.append(w)
                    owner.append(i)
            _svecs["v"] = memory_vectors._norm(list(memory_vectors._model().query_embed(texts)))
            _svecs["owner"] = owner
    return _svecs["v"], _svecs["owner"]


def _slots(text: str, t0: str):
    t = clean(text) or t0
    if len(t.split()) > 12 or _ABOUT_HIM.search(t):
        return None
    hit = find_slot(t)
    if not hit:
        return None
    kind, value, shaped = hit
    if kind == "d" and not re.search(r"\b(?:timer|time|count ?down|countdown|clock)\b", t):
        return None
    if kind == "a" and not re.search(r"\b(?:open|launch|start|close|quit|exit|kill|shut|run|boot|fire|load|pull|"
                                     r"bring|switch|go|focus|show|end|rid|take)\b", t):
        return None
    try:
        import memory_vectors
        q = memory_vectors._norm(list(memory_vectors._model().query_embed([shaped])))[0]
        vecs, owner = _slot_vecs()
        sims = (vecs @ q).tolist()
    except Exception as e:
        print(f"[Keyless] slot match unavailable: {e}")
        return None
    best = {}
    for s, i in zip(sims, owner):
        if SLOTS[i][2] == kind and s > best.get(i, -1.0):
            best[i] = s
    if not best:
        return None
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    (i, s), s2 = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0.0)
    shape, run, _k, ask, _more = SLOTS[i]
    phrase = run.format(v=value)
    print(f"[Keyless] slot {kind}={value!r}: {shaped!r} ~ {shape!r} ({s:.2f}, ahead by {s - s2:.2f}) -> {phrase!r}")
    nm = _nm()
    plain = nm.closest(text)
    if plain and plain[0] >= s:
        return None
    if s >= nm._HIGH and s - s2 >= nm._GAP and not ask:
        r = nm.run_phrase(phrase)
        if r is not None:
            return r
    if s >= nm._MID:
        return nm.ask_did_you_mean(text, phrase)
    return None


_ABOUT_HIM = re.compile(r"\b(?:you|your|yours|yourself|you'?re|u|ur)\b")
_QUESTION = re.compile(r"^(?:who|what|whats|what's|when|where|why|how|which|whose|is|are|was|were|does|do|did|can|could|"
                       r"should|would|will|tell me (?:about|who|what|why|how)|explain)\b")


def understand(text: str):
    t0 = _qc()._clean(text or "")
    if not t0:
        return None
    for step in (_learned, _follow_up, _cleanup, _slots):
        try:
            r = step(text, t0)
        except Exception as e:
            print(f"[Keyless] {step.__name__}: {e}")
            r = None
        if r is not None:
            return r
    return None


def offer_search(text: str):
    t = clean(text)
    if not _QUESTION.match(t) or _ABOUT_HIM.search(t) or len(t.split()) < 3 or len(t) > 120:
        return None
    q = re.sub(r"^(?:tell me|explain)\s+", "", t).strip(" ?")

    def go():
        r = _nm()._search(f"google {q}")
        return (r[1] or r[0]) if r else "That didn't work."
    _qc().ask_yes(go)
    return f"I can't answer that without the AI. Want me to search Google for \"{q}\"?"
