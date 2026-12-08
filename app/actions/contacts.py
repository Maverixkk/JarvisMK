"""Your contacts: names -> how to reach them (Discord name, email), plus nicknames.

Kept in config/contacts.json. Jarvis fills it in as you tell him ("Sam's Discord is sam.b",
"Mom's email is ..."), so "message Sam on Discord" or "email Mom" just work.
'trusted' people get messages without the read-back (only if you ask for that).
"""
import difflib
import json
import re
import threading
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "config" / "contacts.json"
_lock = threading.Lock()


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"people": {}}


def _save(d: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def names() -> list[str]:
    ppl = _load().get("people", {})
    return list(ppl) + [a for p in ppl.values() for a in p.get("aliases", [])]


def find(name: str):
    """(name, record) for a name or nickname, or (None, None)."""
    if not name:
        return None, None
    ppl = _load().get("people", {})
    q = _norm(re.sub(r"^(my|the)\s+", "", name.strip(), flags=re.I))
    table = {}
    for n, rec in ppl.items():
        for k in [n] + rec.get("aliases", []) + [rec.get("discord", "")]:
            if k:
                table[_norm(k)] = n
    if q in table:
        return table[q], ppl[table[q]]
    close = difflib.get_close_matches(q, list(table), n=1, cutoff=0.82)
    if close:
        return table[close[0]], ppl[table[close[0]]]
    return None, None


def contacts(action: str = "find", name: str = "", discord: str = "", email: str = "", alias: str = "",
             trusted: bool | None = None, **_) -> str:
    action = (action or "find").lower()
    with _lock:
        d = _load()
        ppl = d.setdefault("people", {})
        if action == "list":
            if not ppl:
                return "No contacts saved yet."
            return "; ".join(f"{n}" + (f" (Discord {r['discord']})" if r.get("discord") else "")
                             + (f" ({r['email']})" if r.get("email") else "") for n, r in sorted(ppl.items()))
        if action in ("add", "update", "set"):
            if not name:
                return "Need a name."
            key, rec = find(name)
            key = key or (name.strip().title() if name.strip().islower() else name.strip())
            rec = ppl.setdefault(key, rec or {})
            if discord:
                rec["discord"] = discord.strip().lstrip("@")
            if email:
                rec["email"] = email.strip()
            if alias:
                rec.setdefault("aliases", [])
                if alias not in rec["aliases"]:
                    rec["aliases"].append(alias.strip())
            if trusted is not None:
                rec["trusted"] = bool(trusted)
            _save(d)
            return f"Saved {key}: " + json.dumps(rec)
        if action in ("remove", "delete"):
            key, _ = find(name)
            if not key:
                return f"No contact called {name}."
            ppl.pop(key, None)
            _save(d)
            return f"Removed {key}."
    key, rec = find(name)
    return f"{key}: {json.dumps(rec)}" if key else f"No contact called '{name}'."


TOOLS = {"contacts": contacts}
DECLARATIONS = [{
    "name": "contacts",
    "description": ("The user's contacts (name -> Discord name, email, nicknames). Save details whenever the user "
                    "tells you them ('Sam's Discord is sam.b'); look someone up before messaging/emailing; "
                    "'trusted' = may message them without reading it back first (only if the user says so)."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "find | add | list | remove"},
        "name": {"type": "string"}, "discord": {"type": "string"}, "email": {"type": "string"},
        "alias": {"type": "string", "description": "a nickname they use for this person"},
        "trusted": {"type": "boolean"}},
        "required": ["action"]},
}]
