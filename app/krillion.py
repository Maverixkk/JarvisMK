"""KRILLION SKILLS (Dec 2, b323; asked for: "I want those exact skills implemented into Jarvis. If Jarvis is asked to
control your screen or play a game for me, or he sees it's Krillion, he can use those skills, or if someone asks for
a niche answer. Make it useful.")

Krillion is a free browser trivia game: each prompt ("Name a spider") has hundreds of valid answers, you give one, and
the rarer it is the more it scores (10 / 15 / 30 / 60 / 85 / 100). This module is Jarvis's know-how for it:
  * SKILL: the method that got 470-585 / 700 in past games (sites, tiers, the 25-second routine, prompt types);
  * BANK: the answer lists the games revealed after past rounds (only from the reveal, never the site's hidden data);
  * on_screen(): is krillion.io or playdaily.org/krillion the window in front / open? (from awareness, no extra loop);
  * context_line(query): the skill goes into his background ONLY when Krillion is open or the request asks for a
    Krillion / niche / nobody-would-think-of-it answer (nothing otherwise, so normal requests stay small);
  * krillion_answer tool: one top pick + two backups for any prompt (AI tool route, any wording);
  * instant(t): "krillion: name a spider" answered at once from the revealed lists (works in Keyless mode too);
  * screen_rules(task): extra rules for screen control when the job or the window in front is Krillion.
Nothing here runs on its own: no timers, no pop-ups. It's used when he asks or when it's already on screen.
"""
from __future__ import annotations

import difflib
import re

# ── the skill (the method, written for Jarvis) ──────────────────────────────────────────────────────────────────────
SKILL = """KRILLION SKILL (the method from past games; use it for Krillion and for any "niche / rarest / nobody would \
think of it" answer):
SCORING: one accepted answer per prompt. Tiers: Plankton 10 · Too Clever 15 (the go-to "obscure" pick everyone \
reaches for, e.g. axolotl, the newest NHL team) · Schooler 30 · Rare 60 · Deep Cut 85 · One in a Krillion 100. Speed \
earns nothing. A dive is 7 prompts, 25 s each; 450+ is the top band. Aim: 85 every time, 100 as the stretch.
TWO SITES, graded differently (check which is open):
- krillion.io (daily dive + Unlimited game 1 free + free themed packs): ONE hand-picked top answer per prompt, chosen \
for its story ("fun factor"), shown with a fun-fact line. Win with a rare, real answer that has a hook (a record, a \
twist, a surprising fact) and that a few players do know: Tapanuli orangutan (new species 2017, under 800 left), Iraq \
for "country with a coastline" (58 km of coast), Gardyloo, Salep, Bánh canh. Refusals may cost the prompt: submit \
only answers you're sure are valid. Never pay for its $5 unlock.
- playdaily.org/krillion ("Krillion Unlimited", free, endless): an answer bank per prompt, ~10 answers at 100; \
anything not in the bank is graded by an AI (probably capped at 85, not proven). A refused answer only costs time: \
try the deepest valid answer first, keep a safer backup ready. Tiers belong to the prompt (the same dish can be 100 \
on one prompt and 60 on another).
THE ROUTINE (25 s): 1) read every word, mark the constraint ("living", "for adults", "with a coastline", "ending in \
-ton"). 2) name the prompt type. 3) skip the first two answers that come to mind AND the clever-obscure one. 4) go \
TWO levels down: category -> sub-group -> a specific named member (spider -> orb weavers -> Basilica Spider = 100; \
one level down, "a rare example of the category", stalls at 60). 5) krillion.io: pick the candidate with the best \
story. 6) stay certain it's valid; spell it the standard way (diacritics optional).
WHAT WINS BY PROMPT TYPE:
- Closed set (species of great ape, NHL team, Shakespeare play): the least-said real member, never the clever one \
(Columbus Blue Jackets won; Utah Mammoth was Too Clever).
- Big famous-people set (an actress, a prime minister): the bank stops early: semi-famous modern names for actress \
(Toni Collette, Rooney Mara, Regina King); 1700s British / early Canadian & NZ PMs for prime minister.
- Nature (fruit, snake, spider, pet): very deep: specific named species, regional ones (Jenipapo, Santa Catalina \
Rattlesnake, Tenrec, Vinegaroon).
- Objects / uses ("made from wire", "attach to a belt"): what ONE trade calls its gear (Dental Ligature, Watch \
Hairspring, Mash Tun Screen, Ice Screw Holder, Prusik Knot).
- Food / drink: dishes one region knows (Klobasnek = Texas-Czech, Amba, Garum, Salep).
- Letter / spelling rules (3-letter animal, ends in -ton, silent letter): tiny real words and small towns (Dzo, Kob, \
Ide; Souderton, Sinton; Ptarmigan).
- Media: forgotten entries and minor characters (SimIsle, Hotel Giant; Funshine in Stranger Things).
- Places: specific NAMED places ("a building" = a named landmark like the Bradbury Building, not a building type).
- Everyday categories (dance, instrument, shade of red, furniture): historical / regional variants and collector or \
trade terms (Gangar, Moresca, Daxophone, Sinopia, Upsdell Red, Semainier, Lambing Chair).
FAILS: a rare-but-known example (60); the famous obscure pick (15); a very obscure off-list answer (85 at best); the \
wrong era for the bank; answers that need explaining to count. On the daily, avoid the answer an AI would suggest \
first: many players ask AIs too, so pick from the less obvious end of your list.
LEARN FROM THE REVEAL ONLY: after a dive, the results screen (playdaily) or The Catch (krillion.io) shows every \
answer by tier; read it and say what the top answers were. Never read the site's network traffic or page data to see \
answers before submitting (that would put fake scores on other players' leaderboards)."""

# ── the answer lists the games revealed after past rounds (top tier only) ───────────────────────────────────────────
# key = the prompt without "Name a/an"
BANK_IO = {                                              # krillion.io: its one top answer per prompt
    "noodle dish": ["Bánh canh"],
    "species of great ape": ["Tapanuli orangutan"],
    "character from stranger things": ["Funshine"],
    "hot drink": ["Salep"],
    "variety of wine": ["Rkatsiteli"],
    "interjection or exclamation": ["Gardyloo"],
    "country with a coastline": ["Iraq"],
}
BANK = {                                                 # playdaily.org: ~10 top answers per prompt
    "spider that lives in webs": ["Bowl and Doily Spider", "Filmy Dome Spider", "Hammock Spider", "Triangle Weaver",
                                  "Basilica Spider", "Shamrock Orb Weaver", "Arrowhead Orb Weaver",
                                  "Tropical Tent-web Spider", "Rabbit Hutch Spider", "Humped Trashline Orbweaver"],
    "spider": ["Benoitia", "Aname", "Teyl", "Moggridgea", "Cethegus", "Mecysmauchenius", "Aptostichus angelinajolieae",
               "Aptostichus barackobamai", "Stasimopus robertsi", "Mastophora cornigera"],
    "venomous snake": ["Stiletto Snake", "Orsini's Viper", "Long-Glanded Coral Snake", "Samar Cobra", "Rinkhals",
                       "Blue-Spotted Rattlesnake", "Dusky Pygmy Rattlesnake", "Santa Catalina Rattlesnake",
                       "Tancitaran Dusky Rattlesnake", "Baja California Rattlesnake"],
    "pet": ["Short-Tailed Opossum", "Duprasi", "Vinegaroon", "Bichir", "Mudskipper", "Tenrec", "Patagonian Mara",
            "Spiny Mouse"],
    "animal with a three-letter name": ["Ide", "Kob", "Dzo", "Hob", "Ani"],
    "fruit": ["Jenipapo", "Pequi", "Bacuri", "Umbu", "Mangaba", "Araza", "Biriba", "Riberry", "Midyim Berry",
              "Nagoonberry"],
    "food from texas": ["Klobasnek"],
    "food people eat with chopsticks": ["Hiyashi Chūka", "Cao Lầu", "Mì Quảng", "Bánh Hỏi", "Seasoned Fernbrake",
                                        "Hiyayakko", "Ikura Gunkan"],
    "noodle dish": ["Älplermagronen", "Mie Kopyok", "Pancit Buko", "Num Banh Chok"],
    "ingredient in ramen": ["Ago Dashi", "Black Vinegar", "Sudachi"],
    "sauce or condiment": ["Colatura di Alici", "Garum", "Amba", "Nam Prik", "Sauce Gribiche", "Sauce Robert",
                           "Monkey Gland Sauce"],
    "something people use to add crunch to food": ["Puffed Amaranth", "Puffed Millet", "Parsnip Chips", "Fried Capers",
                                                   "Fried Sage", "Rock Sugar", "Pearl Sugar",
                                                   "Dried Shredded Squid Snack"],
    "something people make from wire": ["Hawley Retainer", "Dental Ligature", "Surgical Guide Wire",
                                        "Guitar Pickup Coil", "Deflection Coil", "Watch Hairspring", "Dulcimer String"],
    "something people attach to a belt": ["Satellite Messenger", "Continuous Glucose Monitor Receiver",
                                          "Ice Screw Holder", "Archery Release Aid", "Ticket Punch",
                                          "Dog Training Clicker", "Rangefinder Case", "Film Canister"],
    "something with holes to let water through": ["Mash Tun Screen", "Oyster Cage", "Trash Rack", "Fish Screen",
                                                  "Drain Dome", "Centrifuge Basket", "Gold Pan Classifier"],
    "something people use to keep things from sliding": ["Ground Anchor", "Rope Grab", "Grip Paint", "Roller Catch",
                                                         "Retaining Pin", "Roller Skate Brake", "Belay Brake",
                                                         "Prusik Knot"],
    "something people use to soak up a spill": ["Spill Pillow", "Fuller's Earth", "Zeolite", "Perlite", "Paper Pulp",
                                                "Sodium Polyacrylate", "Coir Pith"],
    "thing sold by the pound": ["Ambergris", "Carborundum", "Shellac", "Lanolin", "Perlite", "Vermiculite",
                                "Fiddleheads", "Lotus Roots"],
    "actress": ["Toni Collette", "Rooney Mara", "Regina King"],
    "famous person named paul": ["Paul Poiret", "Paul Arizin", "Paul Le Mat", "Paul Ben-Victor", "Paul Nash"],
    "prime minister": ["Earl of Wilmington", "Earl of Shelburne", "Duke of Portland", "Earl of Bute",
                       "George Grenville", "Henry Pelham", "Duke of Newcastle", "Mackenzie Bowell", "Richard Seddon",
                       "Michael Joseph Savage"],
    "building": ["Abraj Al-Bait", "Ryugyong Hotel", "Vehicle Assembly Building", "Lever House", "Bradbury Building"],
    "city ending in -ton": ["Redington", "Sinton", "Forreston", "Lynton", "Thaton", "Bealeton", "Souderton",
                            "Brookhampton"],
    "team in the nhl": ["Columbus Blue Jackets"],
    "space agency or rocket company": ["XCOR Aerospace", "Rocket Factory Augsburg", "PLD Space",
                                       "Gilmour Space Technologies", "Agnikul Cosmos", "Galactic Energy",
                                       "Interstellar Technologies"],
    "kind of dance": ["Moresca", "Tourdion", "Furlana", "Trescone", "Ballu Tundu", "Gangar", "Slangpolska",
                      "Bassadanza", "Nizzarda", "Contrapasso"],
    "musical instrument": ["Tibia Curva", "Denis d'or", "Electroencephalophone", "Tambou Bas à Yon Fas", "Daxophone",
                           "Hydraulis", "Organistrum", "Arpeggione", "Lirone", "Alounloun"],
    "shade of red": ["Upsdell Red", "Sinopia", "Cornell Red", "Boston University Red", "Naphthol Red",
                     "Quinacridone Red", "Pyrrole Red", "Stammel", "Rubine Red", "Chianti"],
    "piece of furniture": ["Chiffarobe", "Semainier", "Lit a la Polonaise", "Hall Porters Chair", "Cockfighting Chair",
                           "Orkney Chair", "Lambing Chair", "Loo Table", "Coffin Stool", "Purdonium"],
    "simulation game": ["Production Line", "Hotel Giant", "Orbiter", "SimHealth", "SimIsle", "SimPark", "Afterlife"],
}


# ── which site, and is it open ──────────────────────────────────────────────────────────────────────────────────────
def site_of(title: str) -> str:
    """'krillion.io' / 'playdaily' / 'krillion' (can't tell which) / '' from a window title or URL."""
    t = (title or "").lower()
    if "krillion" not in t:
        return ""
    if "playdaily" in t or "unlimited" in t or "endless" in t:
        return "playdaily"
    if "krillion.io" in t:
        return "krillion.io"
    return "krillion"


def on_screen() -> tuple[str, bool]:
    """(site, in_front): Krillion open in a window, and whether that window is the one in front. ('', False) if not."""
    try:
        import awareness
        s = awareness.snapshot()
    except Exception:
        return "", False
    title = ((s.get("focused") or ("", ""))[0]) or ""
    site = site_of(title)
    if site:
        return site, True
    for w in s.get("windows") or []:
        site = site_of(w.get("title") or "")
        if site:
            return site, False
    return "", False


_ASKS = re.compile(r"krill?ion|one in a (?:million|krill?ion)|deep ?cut\b|\bniche\b|obscure|nobody (?:would|will|else) "
                   r"(?:think|say|guess|know|pick|get)|no ?one (?:would|will) (?:think|say|guess)|least (?:common|known|"
                   r"likely)|rarest|really rare (?:one|answer|example)|rare answer|hipster (?:answer|pick)", re.I)


def asks_for_it(text: str) -> bool:
    return bool(_ASKS.search(text or ""))


def _site_line(site: str) -> str:
    if site == "krillion.io":
        return "krillion.io: ONE hand-picked top answer per prompt, picked for its story; only sure-valid answers."
    if site == "playdaily":
        return "playdaily.org (Krillion Unlimited): ~10 top answers per prompt; a refusal only costs time."
    return "check whether it's krillion.io (one story-led top answer) or playdaily.org (~10 top answers)."


def context_line(query: str = "") -> str:
    """The skill for his background, only when Krillion is open or the request wants a niche answer ('' otherwise)."""
    site, front = on_screen()
    asked = asks_for_it(query)
    if not site and not asked:
        return ""
    head = ""
    if site:
        head = (f"[Krillion is open{' and in front' if front else ' (in the background)'}: {_site_line(site)} If they "
                f"read you a prompt or ask for an answer, it's for this game and there's a 25-second timer: reply with "
                f"ONLY the answer, the name itself and nothing else (never say the prompt back, no backup unless they "
                f"ask, no reasoning), and answer straight away; look at the screen only if you can't tell the prompt. "
                f"krillion_answer gives a considered pick; the revealed lists are in it.]\n")
    return head + f"[{SKILL}]\n"


# ── the revealed lists ──────────────────────────────────────────────────────────────────────────────────────────────
def _norm(prompt: str) -> str:
    t = (prompt or "").lower().strip()
    t = re.sub(r"^(?:krill?ion\W*)?(?:prompt\W*)?(?:name\s+)?(?:an?\s+|the\s+|some\s+)?", "", t)
    t = re.sub(r"[^\w\s'-]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t.replace("3-letter", "three-letter").replace("3 letter", "three-letter")


def bank_lookup(prompt: str, site: str = "") -> tuple[str, list[str]] | None:
    """(site, top answers) the game showed for this exact prompt (close wording ok), or None."""
    p = _norm(prompt)
    if not p:
        return None
    order = [("krillion.io", BANK_IO), ("playdaily", BANK)]
    if site != "krillion.io":
        order.reverse()                                  # (playdaily first unless krillion.io is the one open)
    for where, bank in order:
        hit = difflib.get_close_matches(p, list(bank), n=1, cutoff=0.88)
        if hit:
            return where, bank[hit[0]]
    return None


def _bank_line(prompt: str, site: str = "") -> str | None:
    found = bank_lookup(prompt, site)
    if not found:
        return None
    where, top = found
    if where == "krillion.io":
        return f"On krillion.io the one top answer for that was {top[0]}, sir."
    picks = ", ".join(top[:3])
    return f"From the answers the game revealed, these scored One in a Krillion on playdaily: {picks}, sir."


# ── the tool ────────────────────────────────────────────────────────────────────────────────────────────────────────
_ANSWER_SYS = SKILL + """

HOW TO PICK (b342: the picks kept scoring Too Clever, e.g. Bandy for "a sport played on ice"):
1. Write a LADDER of 10 valid answers from the most said to the rarest.
2. Mark every answer an AI or a trivia fan would reach for as "the obscure one" (Bandy, Axolotl, Ringette, \
Broomball-level picks): those are Too Clever (15), the same as the famous ones. Your first 3-4 "rare" ideas are \
usually exactly these. Cross them all out.
3. Pick from what's left: a specific NAMED member two levels down (a regional variant, a sub-type, a trade or \
local name, a historic form) that is still certainly valid, e.g. ice sport -> Rinkball / Ice Stock Sport / Ice \
Speedway, not Bandy or Curling.
4. If earlier results are given, go DEEPER than whatever scored Too Clever or Plankton.

Reply with JSON only: {"type": "<prompt type>", "ladder": ["...10 answers, common to rare..."], \
"too_clever": ["the obscure ones you crossed out"], "pick": "<one answer>", "why": "<a few words>", \
"backups": [{"answer": "...", "why": "..."}, {"answer": "...", "why": "..."}]}. Every answer must be real and \
certainly valid for the exact wording. The pick is never in too_clever and never in the first half of the ladder."""

_RESULTS: list[str] = []          # (b342: this game's results, "Bandy: Too Clever 15", so the next pick goes deeper)


def note_result(text: str):
    t = " ".join(str(text or "").split())[:80]
    if t and t not in _RESULTS[-1:]:
        _RESULTS.append(t)
        del _RESULTS[:-8]


def krillion_answer(prompt: str = "", site: str = "", avoid: str = "", last_results: str = "", **_) -> str:
    if last_results:
        for r in re.split(r"\s*[;|\n]\s*", str(last_results)):
            note_result(r)
    prompt = (prompt or "").strip()
    if not prompt:
        return "What's the prompt, sir?"
    if not site:
        site = on_screen()[0]
    found = bank_lookup(prompt, site)
    known = ""
    if found:
        where, top = found
        known = f"The game revealed these top answers for this prompt on {where}: {', '.join(top)}."
    import no_ai
    if no_ai.on():
        return _bank_line(prompt, site) or ("A considered niche answer needs an AI key, sir; I only have the answer "
                                            "lists from past games, and that prompt isn't one of them.")
    import claude_client
    ask = (f"Prompt: {prompt}\nSite: {site or 'unknown (assume playdaily.org rules, but prefer a story too)'}\n"
           + (f"Don't use: {avoid}\n" if avoid else "") + (f"{known}\n" if known else "")
           + (f"Earlier results this game (go deeper than these): {'; '.join(_RESULTS)}\n" if _RESULTS else ""))
    try:
        out = claude_client.complete(ask, system=_ANSWER_SYS, model=claude_client.smart_model(), max_tokens=1000)
        j = claude_client._parse_json(out) or {}
    except Exception as e:
        print(f"[Krillion] ⚠ {e}")
        return _bank_line(prompt, site) or f"I couldn't work one out just now ({e})."
    pick = str(j.get("pick") or "").strip()
    crossed = {str(x).strip().lower() for x in (j.get("too_clever") or []) if str(x).strip()}
    if pick.lower() in crossed:                          # (it picked one it had crossed out: take a backup)
        alt = [b for b in (j.get("backups") or []) if isinstance(b, dict) and b.get("answer")
               and str(b["answer"]).strip().lower() not in crossed]
        if alt:
            pick = str(alt[0]["answer"]).strip()
    if not pick:
        return _bank_line(prompt, site) or "I couldn't work one out just now."
    backs = [b for b in (j.get("backups") or []) if isinstance(b, dict) and b.get("answer")][:2]
    line = f"PICK: {pick}" + (f" ({j.get('why')})" if j.get("why") else "")
    if backs:
        line += "\nBACKUPS: " + "; ".join(f"{b['answer']}" + (f" ({b.get('why')})" if b.get("why") else "")
                                          for b in backs)
    if j.get("type"):
        line += f"\nTYPE: {j['type']}"
    if known:
        line += f"\n{known}"
    print(f"[Krillion] {prompt!r} -> {pick}")
    return line + "\n(Say ONLY the pick, the name itself: no prompt said back, no reasons, backups only if they ask.)"


# ── instant: "krillion: name a spider" from the revealed lists ──────────────────────────────────────────────────────
_INSTANT = re.compile(r"(?:jarvis\W+)?(?:krill?ion(?: answer)?\s*(?:for\s+|:\s*)|krill?ion\s+(?=name\b)|"
                      r"one in a krill?ion (?:answer )?for\s+)(.+)", re.I)


def instant(t: str):
    """(label, line) when the prompt is one the game revealed; in Keyless mode also the 'needs a key' line."""
    m = _INSTANT.fullmatch((t or "").strip())
    if not m:
        return None
    line = _bank_line(m.group(1), on_screen()[0])
    if line:
        return ("krillion answer", line)
    try:
        import no_ai
        if no_ai.on():
            return ("krillion answer", "I'd need an AI key to work out a niche answer for that one, sir; it isn't "
                                       "in the answer lists from past games.")
    except Exception:
        pass
    return None


# ── screen control ──────────────────────────────────────────────────────────────────────────────────────────────────
def is_job(task: str) -> bool:
    if re.search(r"krill?ion", task or "", re.I):
        return True
    site, front = on_screen()
    # (b342: "keep playing" while Krillion was open behind his chat wasn't a Krillion job, so its answers were held back)
    return bool(front) or bool(site and re.search(r"\b(?:play|playing|game|keep going|prompt|answer)", task or "", re.I))


def screen_rules(task: str) -> str:
    """Extra system text for screen control when the job or the window in front is Krillion ('' otherwise)."""
    if not is_job(task):
        return ""
    site, _ = on_screen()
    return ("\n\nKRILLION (this job is the game Krillion" + (f", on {site}" if site else "") + "):\n"
            "- Each prompt has a 25 s clock that starts about 1 s after it shows. As soon as a new prompt shows, your "
            "next action is the tool krillion_answer with the EXACT prompt text (args: prompt, site, avoid = answers "
            "already used or refused, last_results = what the previous prompt's answer scored, e.g. 'Bandy: Too "
            "Clever 15'). It gives a considered rare PICK in a few seconds. Then click the answer box "
            "ONCE and type the PICK with \"enter\": true. Never type your own first idea: an answer that comes to "
            "mind at once is what everyone says (Gritty for a football term scored Plankton, 10). Only if fewer "
            "than ~8 s are left, skip the tool and type the deepest specific answer you know (two levels down, "
            "never the famous one).\n"
            "- Refused or Plankton / Too Clever: note it, and for the next prompts go deeper.\n"
            "- Waiting for the next prompt or a result is normal: use wait (1-2 s) and carry on.\n"
            "- NEVER click near ads: an ad above the answer box can move the layout and a click once opened an ad. "
            "Click only the answer box and buttons you can read (BEGIN DESCENT, DIVE, NEXT, DESCEND, SURFACE, VIEW "
            "RESULTS, DIVE AGAIN). If a new tab or ad opens, press ctrl+w and carry on.\n"
            "- One accepted answer ends a prompt. On playdaily a refused answer only costs time: type the backup at "
            "once. On krillion.io submit only answers you're sure are valid.\n"
            "- Never pay or unlock anything ($5 Unlimited / Archive): fail and say so.\n"
            "- Play the whole game unless told otherwise (a krillion.io dive is 7 prompts; playdaily Unlimited shows "
            "'prompt N of 25'). If the game is already open, play it there: never open a new tab. At the end open "
            "the results / The Catch and put the score and a few of the revealed top answers in your done summary. "
            "If they said keep playing, start the next game (DIVE AGAIN) instead of finishing.\n"
            "- The game is fair play only: never open developer tools or page source to see answers.\n"
            + SKILL)


TOOLS = {"krillion_answer": krillion_answer}

DECLARATIONS = [{
    "name": "krillion_answer",
    "description": ("KRILLION / NICHE ANSWERS: works out ONE answer most players would never give (plus two backups) "
                    "for a Krillion prompt (the rare-answer trivia game: krillion.io, playdaily.org) or for any "
                    "request like 'the most niche X', 'a rare one nobody would think of', 'one in a krillion for…'. "
                    "Uses the method from past games and the answer lists the game revealed. Say the pick first, "
                    "short."),
    "parameters": {"type": "object", "properties": {
        "prompt": {"type": "string", "description": "the prompt or category, in full (e.g. 'Name a spider that lives "
                                                    "in webs')"},
        "site": {"type": "string", "description": "krillion.io | playdaily, if known"},
        "avoid": {"type": "string", "description": "answers already used or refused, comma separated"},
        "last_results": {"type": "string", "description": "what earlier answers scored this game, e.g. 'Bandy: Too "
                                                          "Clever 15; Poutine: Plankton 10'"}},
        "required": ["prompt"]},
}]
