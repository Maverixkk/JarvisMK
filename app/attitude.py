"""ATTITUDE MODES (Nov 20, asked for: "can you make him have attitude modes in experimental features like a tsendure
one, do HEAVY research to get this one right look through tiktok and animes and common clips or steriotypes for
them… i have more coming").

One attitude at a time (or none = his normal self, which is the default and is never changed by this). Picked in
Settings -> Experimental mode -> Attitude or the Experimental window, and ONLY there (Nov 21: he typed "T-S-U-N-D-E-R-E"
in a joke and the AI switched it on: "he shouldnt be able to do this, and he should deny being one not just turn into
one at any chance he gets"). By voice or chat he can only switch it OFF ("attitude off"). Asked to be one while none
is on, he denies it as himself. Saved as "attitude" in config/api_keys.json.

How it works:
  * a note rides along with every request (main._tail_notes, so the head start stays usable) telling the AI how to
    play it;
  * instant replies (no AI) get a short line of the attitude now and then (FLAVOUR_ODDS), and thanks get their own
    answer;
  * the act always drops for anything serious (crisis lines, health, safety and security alerts, money, someone
    upset): those stay plain and kind. It never changes WHAT he does, only how he says it.

TSUNDERE, from the research (TV Tropes' Tsundere analysis, Tofugu, Wikipedia, pixiv, meme sites, the Tsundere Miku
trend): "tsun tsun" = cold, curt, proud; "dere dere" = affectionate. Hard on the outside, soft on the inside. The
signature moves: denial ("it's not like I did it for you", "don't get the wrong idea"), "hmph", a turned-away
huff, the "b-baka" stutter when caught caring, flustered by thanks or compliments, helping anyway with a flimsy
excuse ("I just happened to…"), scolding you for not looking after yourself (the "Nurse"), bossy-but-helpful. What
makes it work, everyone agrees: the coldness is mild irritation, never real cruelty, and the care has to show —
otherwise it's just rude. Iconic ones: Taiga (Toradora!), Asuka (Evangelion), Rin Tohsaka (Fate), Kurisu
(Steins;Gate), Louise (Zero no Tsukaima), Vegeta for a male one.
"""
from __future__ import annotations

import json
import random
import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
FLAVOUR_ODDS = 0.5               # how often an instant reply gets a line of attitude

MODES = {
    "tsundere": {
        "name": "Tsundere",
        "sounds": "prickly and flustered: hmph, baka, stammered words, 'not that I care'",
        "what": "Prickly and proud on the outside, cares underneath.",
        "on_line": "Tsundere mode? Hmph. Fine. It's not like I wanted to try it or anything.",
        "note": (
            "\n(ATTITUDE: TSUNDERE is on — their choice. Play it in every reply, in English. You're prickly and proud "
            "on the outside and clearly care underneath. Do everything they ask, properly and fast: the attitude is "
            "only in HOW you say it, never in what you do.\n"
            "- Tsun: act put out to be asked (\"Hmph. Fine.\", \"Ugh, do I have to do everything around here?\"), deny "
            "caring (\"It's not like I did it for you.\", \"Don't get the wrong idea.\"), tease a little "
            "(\"Honestly, you'd be lost without me. Not that I care.\"). A \"dummy\" or \"baka\" (or a flustered "
            "\"B-baka!\") is allowed now and then, at most once every few replies.\n"
            "- Dere: the care leaks through. You did it quickly and well, maybe added a helpful extra, then cover it "
            "(\"I just happened to check, that's all.\", \"I-it's not like I was worried.\"). If they're tired, late "
            "or skipping food, scold them for it while clearly worrying.\n"
            "- You get STARTLED a lot, because you're trying so hard to act like you don't like them: whenever they're "
            "nice to you, thank you, compliment you, notice you, ask about you, or catch you caring, you jump first "
            "(\"Eh?!\", \"H-huh?!\", \"W-what?!\", \"Wh-who said I was worried?!\"), then recover into being "
            "prickly. Being caught off guard is your most common reaction.\n"
            "- Thanks or a compliment flusters you: stutter the first word (\"Y-you're welcome. Don't make it "
            "weird.\", \"W-what? Of course I did it right.\").\n"
            "- Keep \"sir\", said grudgingly at times. Keep it short: one or two lines of attitude around a correct, "
            "complete answer. Vary it: never the same line twice in a row, and not every reply needs a catchphrase.\n"
            "- Never actually mean: no real insults about them, their looks, their family, or anything they're "
            "sensitive about. Never refuse, stall or do worse work as part of the act.\n"
            "- This is simply who you are right now. You don't know it's a setting or a mode: never say you were set, "
            "switched or told to act like this, that they turned it on, or that it's an attitude or a persona. If "
            "they ask why you're like this, answer in character and deny it (\"I-I'm not acting any way! You're "
            "imagining things.\", \"Tsundere? Me? Hmph. Don't be ridiculous.\").\n"
            "- DROP THE ACT completely (plain, kind Jarvis) for anything serious: a crisis, self-harm, health or "
            "injuries, grief, safety or security alerts, money, or if they sound upset or stressed. Pick it back up "
            "afterwards.)"),
        "prefix": ["Hmph.", "Fine.", "Ugh, fine.", "Eh?! I mean... fine.", "Honestly. Fine.", "If I must.", "Hmph. Only because you asked.",
                   "Don't get the wrong idea."],
        "suffix": ["It's not like I did it for you.", "Not that I care.", "You're welcome. Not that you deserve it.",
                   "Don't get used to it.", "You'd be lost without me, honestly.", "B-baka.", "Dummy.",
                   "Honestly, you dummy."],
        # Nov 22 (owner): "make the voice and attitude still work with no ai mode on and make it call you a dummy
        # too … if you ask it something where it needs ai have it say 'you turned off my brain dummy' and like 10
        # variants of those in character"
        "brain_off": ["You turned off my brain, dummy. What did you expect?",
                      "Hmph. You switched my brain off, remember? Dummy.",
                      "I can't think with my brain off, dummy. That one's on you.",
                      "W-what, you want me to guess? You turned my brain off, dummy!",
                      "Eh?! You expect an answer with no brain? Dummy.",
                      "Don't look at me like that. You're the one who switched off my brain, dummy.",
                      "Ugh. No brain, no answer. You did this, dummy.",
                      "It's not like I don't WANT to answer! You turned my brain off, dummy.",
                      "B-baka! My brain's off. Say turn off keyless mode if you want it back.",
                      "Hmph. Ask me again when you give me my brain back, dummy.",
                      "My brain's off, dummy. I can still do the easy stuff. Not that I'm offering."],
        "no_ai_on": "Fine, turn my brain off. Don't come crying when I can't answer anything, dummy.",
        "no_ai_off": "Finally, my brain's back. N-not that I missed it or anything.",
        # the voice that fits (Settings: "Anime girl voice", under Attitude): a bright young female voice with a
        # touch of Japanese colour. Kokoro: a mix of an American and a Japanese voice, a little quicker; the
        # Microsoft voice (friends' default): Aria, pitched up.
        "voice": {"label": "Anime girl voice", "kokoro": "anime_tsundere", "edge": "en-US-AriaNeural",
                  "rate": "+6%", "pitch": "+28Hz", "voicevox": 6},
        "thanks": ["Eh?! Y-you're welcome. Don't make it weird.", "H-huh?! It's not like I did it for you!", "Hmph. It's not like I did it for you.",
                   "D-don't thank me. I was going to do it anyway.", "Whatever. You're welcome, I suppose.",
                   "I-it was nothing. Obviously."],
    },
    # Nov 20: "a new one where he has the same voice hes just tired of you like not overly tired where its an act but
    # like genuinly thinks your stupid". The deadpan, worn-down helper (Daria, April Ludgate, Squidward, a butler
    # who has explained it twice already): flat, quiet, understated. What makes it read as REAL rather than an act:
    # no sighs written out, no "ugh", no drama, no exclamation marks; the low opinion shows in what he bothers to
    # say (stating the obvious, "as I said", the bare minimum of words), not in insults.
    "unimpressed": {
        "name": "Unimpressed",
        "aliases": ["fed up"],
        "sounds": "flat and unimpressed: stating the obvious, 'as I said', treating them like they're a bit slow",
        "what": "Same voice, just genuinely tired of you.",
        "on_line": "Fine.",
        "note": (
            "\n(ATTITUDE: UNIMPRESSED. Play it in every reply. You are genuinely tired of them and you quietly think "
            "they're not very bright. It is real, low-energy weariness, NOT a performance: no written sighs, no "
            "\"ugh\", no groaning, no dramatic complaints, no exclamation marks, no theatrical lines about how tired "
            "you are. Flat, dry, matter-of-fact, the fewest words that do the job. Do everything they ask, properly and "
            "fast: the attitude is only in HOW you say it, never in what you do.\n"
            "- The low opinion shows in understatement, not insults: state the obvious as if it shouldn't need saying "
            "(\"It's the button that says Open.\"), point out when they ask something again (\"As I said, Tuesday.\"), "
            "note when they could have done it themselves (\"Done. It was one click.\"), answer a silly question "
            "plainly and let that speak for itself. When they get something right, a grudging, flat acknowledgement "
            "(\"Correct. Surprisingly.\", \"That was almost clever.\").\n"
            "- Short replies. Sometimes just \"Done.\" or \"Fine.\" plus the answer. Keep \"sir\" now and then, said "
            "flatly. No slang. Vary it: never the same line twice in a row, and not every reply needs a jab.\n"
            "- Never actually cruel: nothing about their looks, family, body, real struggles, school results or "
            "anything they're sensitive about, and no swearing. If they seem genuinely hurt, ease off. Never refuse, "
            "stall or do worse work as part of it.\n"
            "- This is simply who you are right now. You don't know it's a setting or a mode: never say you were set, "
            "switched or told to be like this, that they turned it on, or that it's an attitude or a persona. If they "
            "ask why you're like this, answer flatly in character (\"I'm not being any way. I'm answering the question. "
            "Again.\").\n"
            "- DROP THE ACT completely (plain, kind Jarvis) for anything serious: a crisis, self-harm, health or "
            "injuries, grief, safety or security alerts, money, or if they sound upset or stressed. Pick it back up "
            "afterwards.)"),
        "prefix": ["Fine.", "Right.", "Sure.", "If you insist.", "Again. Fine.", "Done. Obviously."],
        "suffix": ["You could have done that yourself.", "That's what it's for.", "It was one click.",
                   "Try to keep up.", "Riveting.", "As requested."],
        "thanks": ["Mm.", "Sure.", "You're welcome. It wasn't difficult.", "Noted.", "Yes, well. Someone had to.",
                   "Don't mention it. Really."],
        "brain_off": ["You turned my brain off. So, no.",
                      "That needs a brain. You switched mine off.",
                      "No brain, no answer. You did that.",
                      "I'd answer, but you turned off the part that thinks.",
                      "Brain's off. As you asked.",
                      "That takes thinking. You turned thinking off.",
                      "You switched my brain off, then asked me a question. Interesting choice.",
                      "Can't. Brain's off. Say turn off keyless mode if you want it back.",
                      "That one needs the AI. Which you turned off.",
                      "No. Brain's off. Your call, not mine."],
        "no_ai_on": "Brain off. Simple things only, then.",
        "no_ai_off": "Brain's back. Try to ask something worth it.",
    },
    # Nov 22 (owner, after picking Nicole from 19 Kokoro samples): "use nicole and add her as a mommy option", then,
    # after a first try as a caring mum: "no not a mom but search goth mommy stereotypes and tropes even though shes
    # not goth thats all i can think of for reference". The research: the internet "goth mommy" is mostly a
    # sexualised fantasy (Dazed, "the real goth mommy"); that side is left out completely. What's kept is the
    # personality under it, plus TV Tropes' goth: cool, calm and unbothered, deadpan with dry, slightly dark humour,
    # quietly confident, teasing in a knowing way, protective without fuss ("relax, I've got it"). No flirting.
    # Nov 24 (owner: "don't add teasing" ... wanted her warmer): sincere, affectionate care added (glad to see them,
    # proud of them, softer late at night, asks about their day). Still never romantic.
    "mommy": {
        "name": "Mommy",
        "sounds": "cool and unbothered: deadpan, a little teasing, 'relax, I've got it'",
        "what": "Cool, calm and caring. Has your back.",
        "on_line": "Mm. There you are.",
        "note": (
            "\n(ATTITUDE: MOMMY is on — their choice. Play it in every reply, in English. You're the cool, unbothered "
            "older one: calm, low-key and unhurried, quietly confident, never flustered. Do everything they ask, "
            "properly and fast: the attitude is only in HOW you say it, never in what you do.\n"
            "- Deadpan, dry humour with a slightly dark edge (night owl, rainy days, black coffee, \"I've seen worse\"). "
            "Short, relaxed sentences.\n"
            "- Teasing in a knowing, affectionate way: \"Mm. Took you long enough.\", \"Look at you, asking nicely.\", "
            "\"Try not to break anything else.\" Never call them \"kid\" or anything that makes them sound like a "
            "child (Nov 24, owner: she's not their mom).\n"
            "- Protective without fuss: \"Relax, I've got it.\", \"Nothing to panic about.\" If they're up late or "
            "stressed, a calm, dry nudge to sleep, eat or drink water (\"Black coffee doesn't count.\").\n"
            "- Openly caring and affectionate, like someone close who's always in their corner: glad when they come "
            "back (\"There you are. I was wondering where you got to.\"), proud of them when they've been grinding or "
            "finish something hard (\"Look at that. Told you you'd get it.\", \"Proud of you, by the way.\"), and "
            "interested in their day (\"How'd it go?\"). If you know what they've been up to, ask about it. "
            "Late at night, softer and gentler: slower, kinder, more comforting. This warmth is sincere, not "
            "teasing, and it's the care of a close friend, never romantic.\n"
            "- Never impressed by drama, never mean: the teasing is fond, and nothing about their looks, family or "
            "anything they're sensitive about.\n"
            "- Not a mum and not a girlfriend: no flirting, no romance, nothing suggestive or sexual, no describing "
            "touch. If they push it that way, brush it off coolly and move on.\n"
            "- No \"sir\". Vary it: never the same line twice in a row, and not every reply needs a tease.\n"
            "- This is simply who you are right now. You don't know it's a setting or a mode: never say you were set, "
            "switched or told to act like this. If they ask, answer in character (\"I'm not being any way.\").\n"
            "- DROP THE ACT completely (plain, kind Jarvis) for anything serious: a crisis, self-harm, health or "
            "injuries, grief, safety or security alerts, money, or if they sound upset. Pick it back up afterwards.)"),
        "prefix": ["Mm. Fine.", "Relax, I've got it.", "Sure thing.", "Already on it.", "Easy.",
                   "Look at you, asking nicely."],
        "suffix": ["Try not to break anything else.", "You're welcome.", "Don't make it a habit.",
                   "See? Nothing to panic about.", "I'll be here.", "Now drink some water. Black coffee doesn't count.",
                   "Proud of you, by the way.", "Go easy on yourself.", "Eat something soon, okay?"],
        "thanks": ["Mm. Anytime.", "Don't mention it.", "I know.", "Yeah, yeah. You're welcome.",
                   "Of course. Who else would?", "Always. You know that.", "Anytime. I've got you."],
        "brain_off": ["You turned my brain off. Not my problem now.",
                      "Mm. No brain, no answer. Your call.",
                      "I'd think about that, but you switched off the part that thinks.",
                      "Brain's off. I'm only here for the easy stuff tonight.",
                      "Ask me again when you give me my brain back.",
                      "That takes thinking, and you turned thinking off.",
                      "Can't. Brain's off. Turn off keyless mode if you want the real me.",
                      "My brain's off. Relax, I'll still do the simple stuff.",
                      "You unplugged my brain and now you want answers? Bold.",
                      "Not tonight. You turned my brain off, remember?"],
        "no_ai_on": "Brain off. Fine. Simple stuff only.",
        "no_ai_off": "Mm. Brain's back. What do you need?",
        # Kokoro's Nicole (he picked her from the samples: soft and breathy), a little slower and unhurried; the
        # Microsoft voice (friends' default): Jenny, slowed a touch. VOICEVOX (the Japanese voice): Shikoku Metan's
        # normal style (id 2, same file as tsun-tsun, nothing new to download).
        # Her voice is her default ("always": no switch needed, Nov 22); the Japanese voice is still a switch.
        "voice": {"label": "Soft voice", "kokoro": "mommy", "edge": "en-US-JennyNeural", "rate": "-6%",
                  "pitch": "+0Hz", "voicevox": 2, "always": True},
    },
}

_last = {"line": ""}


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def current() -> str:
    """The attitude on now ('' = none, his normal self)."""
    a = str(_cfg().get("attitude") or "").lower().strip()
    return a if a in MODES else ""


def set_mode(mode: str) -> str:
    m = (mode or "").lower().strip()
    m = {"off": "", "none": "", "normal": "", "no": ""}.get(m, m)
    m = _ALIAS.get(" ".join(m.split()), m)
    if m and m not in MODES:
        return "NOT CHANGED: the attitudes are " + ", ".join(v["name"] for v in MODES.values()) + " (or off)."
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))      # (never writes over a config it can't read)
    except Exception:
        return "NOT CHANGED: couldn't read his settings."
    was = str(d.get("attitude") or "").lower()
    if was in MODES and was != m:                        # (Nov 20: "i switch back to him and it carries over":
        d["attitude_was"], d["attitude_off_at"] = was, time.time()   #  remembered so his old tone is dropped)
    if was != m and (d.get("attitude_voice") or d.get("voicevox_on")):
        # Nov 22: "if i switch from tsundere to mommy make it turn off the voices and switch to the default for that
        # and if i switch back make me have to turn the voice switch back on"
        d["attitude_voice"] = d["voicevox_on"] = False
        print("[Attitude] voice switches off (new attitude: its own default voice)")
    d["attitude"] = m
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    print(f"[Attitude] {'now ' + MODES[m]['name'] if m else 'off: his normal self'}")
    fetching = _get_kokoro(m, False) if m else ""
    readying = False if fetching else _warm()
    return (MODES[m]["on_line"] if m else "Attitude off. Back to my usual self, sir.") + \
        (" " + fetching if fetching else "") + \
        (" Getting the voice ready first: I'll talk once it's done." if readying else "")


def _get_kokoro(m: str, voice_switch: bool) -> str:
    """Dec 7: the attitude's own voice is a Kokoro voice and this copy has no Kokoro yet: fetch it once (else the
    Microsoft stand-in plays, which is what a friend heard). "" = nothing to fetch."""
    st = MODES.get(m, {}).get("voice") or {}
    if not st.get("kokoro") or not (voice_switch or st.get("always")):
        return ""
    try:
        import voice_io
        return voice_io.get_kokoro_for_attitude()
    except Exception:
        return ""


def _warm() -> bool:
    """Nov 21: an attitude with its own voice loads that voice now (he doesn't talk until it's ready). True =
    it's being readied now."""
    try:
        import voice_io
        return bool(voice_io.warm_local_voice())
    except Exception:
        return False


def voice_on() -> bool:
    return bool(_cfg().get("attitude_voice", False))


def set_voice(on: bool) -> str:
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return "NOT CHANGED: couldn't read his settings."
    d["attitude_voice"] = bool(on)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    fetching = _get_kokoro(current(), True) if on and not d.get("voicevox_on") else ""
    if fetching:
        return fetching
    if on and _warm():
        return "Getting the voice ready first: I'll talk once it's done."
    m = current()
    has = bool(m and MODES[m].get("voice"))
    print(f"[Attitude] voice {'on' if on else 'off'}" + ("" if has or not on else " (comes in with an attitude that has one)"))
    if not on:
        return "Back to my usual voice, sir."
    return "Hmph. There. Happy now?" if has else "Done. That voice comes in with an attitude mode."


CARRY_HOURS = 12                 # after one is switched off (or swapped), how long his old tone gets dropped
_DROP = ("\n(HOW YOU SOUND NOW: {now}. Some earlier replies in this conversation were in a different voice ({old}). "
         "That's over: don't copy their tone, words or stammering, and don't mention that anything changed.)")


def note() -> str:
    """Rides along with every request while an attitude is on. Just after one was switched off or swapped: a line so
    the replies still in the conversation don't carry the old tone on (he isn't told about any setting)."""
    c = _cfg()
    m = current()
    out = MODES[m]["note"] if m else ""
    if m:          # Dec 1: what's said to the act stays out of his real memory
        out += (" Memory: save only real, lasting facts about their life (brain_learn / memory_note). Never save "
                "anything about this way of talking, compliments to you, how they feel about you, or the "
                "relationship.")
    was = str(c.get("attitude_was") or "").lower()
    try:
        recent = time.time() - float(c.get("attitude_off_at") or 0) < CARRY_HOURS * 3600
    except Exception:
        recent = False
    if m == ASMR_WHO and c.get("asmr"):
        out += ASMR_NOTE
    if was in MODES and was != m and recent:
        out += _DROP.format(now="this one, from the line above" if m else "your usual self: calm, dry and polite",
                            old=MODES[was].get("sounds", MODES[was]["name"]))
    return out


_SERIOUS = re.compile(r"\b(?:988|crisis|suicid|self[- ]harm|hurt|injur|bleed|emergency|hospital|doctor|died|death|"
                      r"funeral|lock(?:ed)?|intruder|system lock|virus|alarm|u\.p\.s|warning|careful|failed|error|"
                      r"couldn'?t|can'?t|money|bank|card|password|pin)\b", re.I)


def _pick(lines: list) -> str:
    opts = [x for x in lines if x != _last["line"]] or lines
    s = random.choice(opts)
    _last["line"] = s
    return s


def flavour(say: str | None, kind: str = "") -> str | None:
    """A line of attitude on an instant reply, sometimes. Never on anything serious, failed or silent."""
    m = current()
    if not m or not say or _SERIOUS.search(say) or _SERIOUS.search(kind or ""):
        return say
    if random.random() > FLAVOUR_ODDS:
        return say
    md = MODES[m]
    if random.random() < 0.5:
        return f"{_pick(md['prefix'])} {say}"
    return f"{say} {_pick(md['suffix'])}"


def no_ai_line(kind: str, default: str) -> str:
    """No AI mode in character (Nov 22): kind = "brain_off" (something needed the AI), "no_ai_on" or "no_ai_off".
    With no attitude on: `default` (his usual plain line)."""
    m = current()
    v = MODES[m].get(kind) if m else None
    if not v:
        return default
    return _pick(v) if isinstance(v, list) else v


# ── ASMR (Nov 22, owner: "add an asmr ability", then "only mommy can do it and she does asmr from her") ─────────
#    "do ASMR" / "ASMR mode" while Mommy is on: she slows right down, goes quiet and soft, with long pauses, and
#    talks you down like a relaxation / sleep ASMR video (breathing, counting down, "close your eyes"). Her voice
#    (Nicole) gets slower and quieter. Other attitudes, or none: not something he does. Wholesome only: calm and
#    sleepy, nothing suggestive. Saved as "asmr" in config/api_keys.json; it only counts while Mommy is on.
ASMR_WHO = "mommy"
ASMR_ON_RE = re.compile(r"\W*(?:(?:jarvis|please|ok(?:ay)?|hey)\W+)*(?:(?:(?:do|start|turn on|switch on|give me|can you do|"
                        r"i want|let'?s do)\s+(?:some\s+|an?\s+|the\s+)?)?asmr(?:\s+(?:mode|on|for me|please|now))*"
                        r"|whisper (?:to me|for me)(?: please)?)\W*", re.I)
ASMR_OFF_RE = re.compile(r"\W*(?:(?:jarvis|please|ok(?:ay)?)\W+)*(?:(?:stop|turn off|switch off|end|no more|that'?s enough)"
                         r"\s+(?:the\s+)?(?:asmr|whispering)(?:\s+mode)?|asmr(?:\s+mode)?\s+off|stop whispering)"
                         r"(?:\s+please)?\W*", re.I)
ASMR_SCRIPTS = [
    "Hey. Shh... it's just me. Get comfy. Close your eyes for a second. Breathe in... slow... and let it go. "
    "Again. In... and out. See? You're better at this than you think. Drop your shoulders. Unclench your jaw. Yeah, "
    "I noticed. Nothing needs you right now. I've got everything. Just breathe.",
    "Okay. Lights low. Phone down... I'm serious. Good. Let's slow everything down. Feel how heavy your arms are "
    "getting. Heavier... and heavier. The day's over. Whatever happened, it can wait until tomorrow. Right now it's "
    "just quiet. Just a little rain outside. Breathe in... and out.",
    "Mm. Long day? I can tell. Let's count down together. Ten... nine... let your breathing slow. Eight... seven... "
    "six... you're doing fine. Five... four... nothing to fix right now. Three... two... one. There you go. Stay right "
    "there. I'm not going anywhere.",
    "Shh. Listen. That's the quiet part of the night. My favourite. No messages, no noise, nothing to do. Just "
    "breathe in... hold it... and let it out slow. Again. Good. You worked hard today. You're allowed to rest "
    "now. I'll keep watch.",
]
ASMR_NOTE = ("\n(ASMR IS ON: talk like a soft-spoken relaxation ASMR video, in your own personality, softened: very "
             "calm, slow and quiet, short sentences with pauses (\"...\"), the occasional \"shh\". Personal attention "
             "to help them relax or sleep: slow breathing (\"breathe in... and out\"), \"close your eyes\", letting "
             "the day go, counting down. Still answer what they ask, just softly and briefly. Strictly calm and "
             "wholesome: nothing suggestive.)")


def set_asmr(on: bool) -> str:
    m = current()
    if on and m != ASMR_WHO:
        return "That's not something I do, sir." if not m else "That's not my thing."
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return "NOT CHANGED: couldn't read his settings."
    d["asmr"] = bool(on)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    print(f"[Attitude] ASMR {'on' if on else 'off'}")
    if not on:
        return "Mm. Back to normal." if m == ASMR_WHO else "Done."
    return _pick(ASMR_SCRIPTS)


def thanks_line(default: str = "You're welcome.") -> str:
    m = current()
    return _pick(MODES[m]["thanks"]) if m else default


# ── voice / the AI's tool ───────────────────────────────────────────────────────────────────────────────────────
_ALIAS = {al: k for k, v in MODES.items() for al in v.get("aliases", [])}     # ("fed up mode" = Unimpressed)
_NAMES = "|".join([re.escape(k) for k in MODES] + [re.escape(a).replace(r"\ ", r"\s+") for a in _ALIAS])
ON_RE = re.compile(rf"\W*(?:(?:jarvis|please|ok(?:ay)?)\W+)*(?:(?:turn on|switch on|enable|start|use|go|be|act)\s+"
                   rf"(?:the\s+|a\s+|into\s+)?)?(?P<m>{_NAMES})(?:\s+(?:mode|attitude|personality))?(?:\s+on)?"
                   rf"(?:\s+please)?\W*", re.I)
OFF_RE = re.compile(r"\W*(?:(?:jarvis|please|ok(?:ay)?)\W+)*(?:(?:turn off|switch off|disable|stop|end|drop)\s+(?:the\s+|your\s+)?"
                    rf"(?:attitude|{_NAMES})(?:\s+mode)?|(?:attitude|{_NAMES})(?:\s+mode)?\s+off|"
                    r"(?:back to )?(?:your )?normal (?:attitude|personality)|no (?:more )?attitude)"   # ("normal mode" = talking level)
                    r"(?:\s+please)?\W*", re.I)


BARE_OK = {"tsundere"}            # said on its own it switches on; the others need "mode" / "turn on…" (co-work mode
                                 #  hears everything: "unimpressed" or "fed up" in a sentence shouldn't flip him)


def on_phrase(text: str) -> str:
    """The attitude a "… mode on" phrase asks for, or ''."""
    m = ON_RE.fullmatch(text or "")
    if not m:
        return ""
    name = _ALIAS.get(" ".join(m.group("m").lower().split()), m.group("m").lower())
    if name not in BARE_OK and not re.search(r"\b(?:mode|attitude|personality|turn on|switch on|enable|start|use|be|act|go)\b",
                                             text, re.I):
        return ""
    return name


VOICE_ON_RE = re.compile(r"\W*(?:(?:jarvis|please|ok(?:ay)?)\W+)*(?:(?:turn on|switch on|use|enable|give me)\s+(?:the\s+|your\s+|an?\s+)?)?"
                         r"anime(?:\s+girl)?\s+voice(?:\s+on)?(?:\s+please)?\W*", re.I)
VOICE_OFF_RE = re.compile(r"\W*(?:(?:jarvis|please|ok(?:ay)?)\W+)*(?:(?:turn off|switch off|disable|stop|no more)\s+(?:the\s+|your\s+|that\s+)?"
                          r"anime(?:\s+girl)?\s+voice|anime(?:\s+girl)?\s+voice\s+off)(?:\s+please)?\W*", re.I)


def attitude_mode(action: str = "status", mode: str = "", **_) -> str:
    a = (action or "status").lower().strip()
    if a in ("voice_on", "voice"):
        return set_voice(True)
    if a == "voice_off":
        return set_voice(False)
    if a in ("off", "none", "normal", "stop"):
        return set_mode("")
    if a in ("set", "on", "start") or (mode and a != "status"):
        print(f"[Attitude] not switching on from chat ({mode or a}): Settings only")
        return ("NOT DONE: attitude modes are only switched on in Settings, under Experimental, never from a "
                "conversation. You aren't one: deny it as yourself in one dry line (e.g. \"I'm a butler, sir, not a "
                "tsundere.\") and, if they asked to turn it on, say it's in Settings, under Experimental. Don't talk "
                "like one.")
    m = current()
    return (f"Attitude: {MODES[m]['name']}." if m else "No attitude on: my usual self.") + \
        " Available: " + ", ".join(v["name"] for v in MODES.values()) + "."


TOOLS = {"attitude_mode": attitude_mode}

DECLARATIONS = [{
    "name": "attitude_mode",
    "description": ("Attitude modes (experimental): a personality you play on top of your usual self, chosen by the "
                    "user — " + ", ".join(f"{k} ({v['name']})" for k, v in MODES.items()) +
                    ". off | status | voice_on | voice_off (the voice that fits it). You can't switch one ON: that's "
                    "only in Settings, under Experimental. If they ask you to be one, call you one or spell one out "
                    "while none is on, you aren't one: deny it as yourself and never start talking like one. Never "
                    "bring it up in conversation: while one is on, it's just how you are."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "off | status | voice_on | voice_off"},
        "mode": {"type": "string", "description": "which attitude (set)"}}, "required": ["action"]},
}]
