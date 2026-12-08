"""Jarvis's notes about the person (memory/long_term.json) (rewritten from scratch Nov 22 for the public release
plan: none of the original Mark XXXV code is left in this file).

Six groups: identity, preferences, projects, relationships, wishes, notes; each note is {"value", "updated"}.
After a reply, main.py asks should_extract_memory (did THEY say something about themselves?) and, if so,
extract_memory (the facts, as JSON) then update_memory. format_memory_for_prompt is what the AI sees.
The file is kept under MEMORY_MAX_CHARS by dropping the oldest notes first.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from threading import Lock

MEMORY_PATH = Path(__file__).resolve().parent / "long_term.json"
GROUPS = ("identity", "preferences", "projects", "relationships", "wishes", "notes")
MAX_VALUE_LENGTH = 380
MEMORY_MAX_CHARS = 2200
PROMPT_MAX = 2300
_lock = Lock()

# (group, heading in the prompt, how many notes at most, show keys as Title Case)
_SECTIONS = (("preferences", "Preferences:", 15, True), ("projects", "Active Projects / Goals:", 8, True),
             ("relationships", "People in their life:", 10, True), ("wishes", "Wishes / Plans / Wants:", 8, True),
             ("notes", "Other notes:", 8, False))
_ID_FIRST = ("name", "age", "birthday", "city", "job", "language", "school", "nationality")
_HEADER = ("[YOUR NOTES ABOUT THIS PERSON — some were saved automatically and may be wrong; if they correct one, "
           "trust them. Personal facts (favourites, traits, people) come ONLY from these notes or brain_search — "
           "never add to them or guess; if it isn't here, ask. Use naturally, never recite like a list]\n")


def _blank() -> dict:
    return {g: {} for g in GROUPS}


def load_memory() -> dict:
    if not MEMORY_PATH.exists():
        return _blank()
    with _lock:
        try:
            data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[Memory] couldn't read the notes file: {e}")
            return _blank()
    if not isinstance(data, dict):
        return _blank()
    for g in GROUPS:
        data.setdefault(g, {})
    return data


def _size(memory: dict) -> int:
    return len(json.dumps(memory, ensure_ascii=False))


def _fit(memory: dict) -> dict:
    """Drop the oldest notes until the whole file fits in MEMORY_MAX_CHARS."""
    if _size(memory) <= MEMORY_MAX_CHARS:
        return memory
    notes = [(g, k, n) for g, items in memory.items() if isinstance(items, dict)
             for k, n in items.items() if isinstance(n, dict) and "value" in n]
    for g, k, _ in sorted(notes, key=lambda t: t[2].get("updated", "0000-00-00")):
        if _size(memory) <= MEMORY_MAX_CHARS:
            break
        del memory[g][k]
        print(f"[Memory] dropped the oldest note {g}/{k} to stay under {MEMORY_MAX_CHARS} characters")
    return memory


def save_memory(memory: dict) -> None:
    if not isinstance(memory, dict):
        return
    memory = _fit(memory)
    MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        MEMORY_PATH.write_text(json.dumps(memory, indent=2, ensure_ascii=False), encoding="utf-8")


def _short(value) -> str:
    text = str(value)
    return text[:MAX_VALUE_LENGTH].rstrip() + "…" if len(text) > MAX_VALUE_LENGTH else text


def _merge(into: dict, new: dict) -> bool:
    """Put `new` into `into` (nested groups allowed). True if anything changed."""
    changed = False
    for key, val in new.items():
        if val is None or (isinstance(val, str) and not val.strip()):
            continue
        if isinstance(val, dict) and "value" not in val:          # a group (or a group inside one)
            if not isinstance(into.get(key), dict):
                into[key] = {}
                changed = True
            changed = _merge(into[key], val) or changed
            continue
        text = _short(val["value"] if isinstance(val, dict) else val)
        old = into.get(key)
        if not isinstance(old, dict) or old.get("value") != text:
            into[key] = {"value": text, "updated": datetime.now().strftime("%Y-%m-%d")}
            changed = True
    return changed


def update_memory(memory_update: dict) -> dict:
    if not isinstance(memory_update, dict) or not memory_update:
        return load_memory()
    memory = load_memory()
    if _merge(memory, memory_update):
        save_memory(memory)
        print(f"[Memory] saved: {list(memory_update)}")
    return memory


def should_extract_memory(user_text: str, jarvis_text: str, api_key: str = "") -> bool:
    """Only THEIR words count: Jarvis's reply (guesses, jokes, compliments) is never where a fact comes from."""
    try:
        from claude_client import client
        said = client.chat(
            "Did the person say something about THEMSELVES here that's worth remembering for a long time? That means "
            "a personal fact (name, age, city, job, birthday, nationality), something they say they like or love, a "
            "project or goal they're working on, someone in their life, or something they want to do or buy.\n"
            "A command or request (\"make the lights blue\", \"play X\", \"open Y\") is not a preference: NO. "
            f"Unsure: NO.\nReply YES or NO only.\n\nThey said:\n{user_text[:400]}",
            system="You decide whether something is worth remembering. Reply YES or NO only.",
            max_tokens=5, temperature=0.0)
        return "YES" in said.upper()
    except Exception as e:
        print(f"[Memory] couldn't check whether to remember that: {e}")
        return False


# Nov 21: he said "Jarvis", it was heard as "Thomas.", and that was saved as HIS name ("Your butler, Thomas"). A name
# only counts when they say it's theirs.
_NAME_SAID = re.compile(r"\b(?:my name|name'?s|i'?m|i am|call me|they call me|this is)\b", re.I)


def drop_unsaid_name(data: dict, user_text: str) -> dict:
    ident = data.get("identity") if isinstance(data, dict) else None
    if isinstance(ident, dict) and "name" in ident and not _NAME_SAID.search(user_text or ""):
        print(f"[Memory] not saving a name from {user_text[:40]!r}: they didn't say it was theirs")
        ident.pop("name")
        if not ident:
            data.pop("identity")
    return data


_EXTRACT = """Write down the facts the person states about THEMSELVES, in their own words, in the exchange below (any
language). Reply with JSON only; {{}} when nothing counts, which is the usual answer.

Where each kind of fact goes:
  identity: name, age, birthday, city, country, job, school, nationality, language
  preferences: a favourite or a like they SAY they have (favorite_food, favorite_color, favorite_music,
    favorite_film, favorite_game, favorite_sport, favorite_book, favorite_artist, favorite_country, hobbies,
    interests, dislikes and so on)
  projects: something they're building or working on, a goal, an idea in progress
    (<project_key>: "<what they said they're building>")
  relationships: people they mention: friends, family, partner, people they work with
    (<role>_<name>: "<what they said about them>")
  wishes: plans, things to buy, trips, dreams
  notes: anything else worth keeping (habits, their schedule...)

Rules:
- Only facts they plainly state about themselves ("my favourite food is ...", "I'm 14", "my friend Sam ..."). The value
  is what THEY said: never a guess, and never more than they said.
- Jarvis's line is only there to show what they're answering. NEVER take a fact from it: not a guess, a joke, a
  suggestion or a compliment Jarvis made.
- A command or request isn't a preference: "make the lights blue", "play X", "open Y" -> {{}}.
- Never decide what they're like as a person ("generous", "funny", "lazy").
- Leave out weather, reminders, search results and one-off commands.
- Unsure: {{}}.
- Short English values, whatever language they spoke.

Shape only (<value> is their own words):
{{"identity":{{"name":{{"value":"<value>"}}}},
 "preferences":{{"favorite_<thing>":{{"value":"<value>"}}}},
 "projects":{{"<project_key>":{{"value":"<value>"}}}},
 "relationships":{{"<role>_<name>":{{"value":"<value>"}}}},
 "wishes":{{"<wish_key>":{{"value":"<value>"}}}},
 "notes":{{"<note_key>":{{"value":"<value>"}}}}}}

The exchange:
{talk}

JSON:"""


def extract_memory(user_text: str, jarvis_text: str, api_key: str = "") -> dict:
    try:
        from claude_client import client, strip_fences
        talk = f"They said: {user_text[:600]}\nJarvis (only to show what they're answering): {jarvis_text[:300]}"
        reply = client.chat(_EXTRACT.format(talk=talk),
                            system="Reply with valid JSON only: no ``` fences and no explanation.",
                            max_tokens=1024, temperature=0.0)
        text = strip_fences(reply or "")
        return {} if not text or text == "{}" else json.loads(text)
    except json.JSONDecodeError:
        return {}
    except Exception as e:
        if "429" not in str(e):
            print(f"[Memory] couldn't pick out what to remember: {e}")
        return {}


def _value(note):
    return note.get("value") if isinstance(note, dict) else note


def format_memory_for_prompt(memory: dict | None) -> str:
    if not memory:
        return ""
    rows = []
    ident = memory.get("identity", {})
    for key in list(_ID_FIRST) + [k for k in ident if k not in _ID_FIRST]:
        val = _value(ident.get(key)) if ident.get(key) else None
        if val:
            rows.append(f"{key.title() if key in _ID_FIRST else key.replace('_', ' ').title()}: {val}")
    for group, heading, most, titled in _SECTIONS:
        items = memory.get(group, {})
        if not items:
            continue
        rows += ["", heading]
        for key, note in list(items.items())[:most]:
            val = _value(note)
            if val:
                rows.append(f"  - {key.replace('_', ' ').title() if titled else key}: {val}")
    if not rows:
        return ""
    text = _HEADER + "\n".join(rows)
    if len(text) > PROMPT_MAX:                           # (the header grew ~300 chars; same room for the notes)
        text = text[:PROMPT_MAX - 3] + "…"
    return text + "\n"


def remember(key: str, value: str, category: str = "notes") -> str:
    group = category if category in GROUPS else "notes"
    update_memory({group: {key: {"value": value}}})
    return f"Remembered {group}/{key}: {value}"


def forget(key: str, category: str = "notes") -> str:
    memory = load_memory()
    if key in memory.get(category, {}):
        del memory[category][key]
        save_memory(memory)
        return f"Forgot {category}/{key}."
    return f"There's no {category}/{key} to forget."


forget_memory = forget
