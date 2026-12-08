"""PLAYER FEEDBACK — "what are players saying?" turns your game's Discord channels into a to-do list.

Reads the bug-report / feedback / suggestion channels of the servers his Discord bot is in (the same bot as the
phone link), groups what players said — bugs, complaints, suggestions — counts how many people said each
thing, and picks what to fix first. Your own messages and bots are left out.

The full list is saved where it's useful:
  * your Project Notes's Raw folder on the USB ("Raw/Player feedback <date>.md") — that's the inbox Claude
    sorts into your game notes ("sort the raw folder"), if the USB is plugged in;
  * otherwise Jarvis's own vault (Player feedback/).
Setup, once: the bot must be in your game's server with "View Channels" + "Read Message History", and its
"Message Content Intent" switched on (Discord Developer Portal → Bot). He tells you if either is missing.
Only reads — never posts in your server.
"""
import datetime
import json
import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "config" / "player_feedback.json"
_FEEDBACK = re.compile(r"bug|report|feedback|suggest|issue|support|help|complain|idea|problem|glitch|ticket", re.I)
TEXT_TYPES = (0, 5, 11, 12, 15)                 # text, announcement, threads, forum


def _cfg() -> dict:
    try:
        return json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(d: dict):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(d, indent=1), encoding="utf-8")


def _api(method, path, **kw):
    import phone_link
    return phone_link.api(method, path, (_cfg().get("discord_bot_token") or "").strip(), **kw)


def _invite() -> str:
    bot = str(_cfg().get("discord_bot_id") or "").strip()
    return (f"https://discord.com/oauth2/authorize?client_id={bot}&scope=bot&permissions=66560" if bot
            else "the bot's invite link (Discord Developer Portal → OAuth2 → URL Generator: bot, View Channels + Read Message History)")


def find_channels() -> list[dict]:
    """[{id, name, guild, type}] for feedback-looking channels in every server the bot is in."""
    out = []
    for g in _api("GET", "/users/@me/guilds") or []:
        try:
            chans = _api("GET", f"/guilds/{g['id']}/channels") or []
        except Exception as e:
            print(f"[Feedback] {g.get('name')}: {e}")
            continue
        for c in chans:
            if c.get("type") in TEXT_TYPES and _FEEDBACK.search(c.get("name", "")):
                out.append({"id": c["id"], "name": c["name"], "guild": g["name"], "guild_id": g["id"], "type": c["type"]})
    return out


def _messages(ch: dict, since: float, owner: str) -> list[dict]:
    """Player messages in a channel (or in a forum's posts) since a time."""
    targets = [ch]
    if ch.get("type") == 15:                                  # forum: each post is a thread
        try:
            act = _api("GET", f"/guilds/{ch['guild_id']}/threads/active") or {}
            targets = [{"id": t["id"], "name": t.get("name", "")} for t in act.get("threads", [])
                       if t.get("parent_id") == ch["id"]]
            arch = _api("GET", f"/channels/{ch['id']}/threads/archived/public", params={"limit": 25}) or {}
            targets += [{"id": t["id"], "name": t.get("name", "")} for t in arch.get("threads", [])]
        except Exception as e:
            print(f"[Feedback] forum {ch['name']}: {e}")
    out = []
    for t in targets:
        before = None
        for _ in range(5):                                    # up to 500 messages per channel
            params = {"limit": 100}
            if before:
                params["before"] = before
            batch = _api("GET", f"/channels/{t['id']}/messages", params=params) or []
            if not batch:
                break
            stop = False
            for m in batch:
                ts = datetime.datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00")).timestamp()
                if ts < since:
                    stop = True
                    break
                a = m.get("author") or {}
                if a.get("bot") or str(a.get("id")) == owner:
                    continue
                text = (m.get("content") or "").strip()
                if t is not ch and t.get("name"):
                    text = f"[post: {t['name']}] {text}"
                out.append({"who": a.get("global_name") or a.get("username") or "someone", "text": text,
                            "has_content": bool((m.get("content") or "").strip()) or bool(m.get("embeds")),
                            "t": ts, "attach": len(m.get("attachments") or [])})
            before = batch[-1]["id"]
            if stop or len(batch) < 100:
                break
    return out


def _summarise(by_guild: dict) -> str:
    import claude_client as cc
    blocks = []
    for guild, msgs in by_guild.items():
        lines = [f"- {m['who']}: {m['text'][:300]}" + (f" [+{m['attach']} attachment(s)]" if m['attach'] else "")
                 for m in msgs[-250:]]
        blocks.append(f"## {guild} ({len(msgs)} messages)\n" + "\n".join(lines))
    rules = ("You turn players' Discord messages about a Roblox game into a to-do list for the developer. For each "
             "server: group into Bugs, Complaints and Suggestions. Merge messages about the same thing; for each item "
             "give a short title, how many different players mentioned it, one short example quote with who said it. "
             "Order by how many players. Ignore chit-chat. End with 'Fix first:' and the top 3. Markdown, concise.")
    return cc.complete("\n\n".join(blocks), system=rules, model=cc.smart_model() if hasattr(cc, "smart_model") else None,
                       max_tokens=1500).strip()


def _save_report(text: str) -> str:
    name = f"Player feedback {datetime.date.today().isoformat()}.md"
    try:
        import briefing
        v = briefing._s_brain()
    except Exception:
        v = None
    body = f"# Player feedback — {datetime.date.today():%b %d, %Y}\n\nFrom the game Discord, gathered by Jarvis.\n\n{text}\n"
    if v and (v / "Raw").exists():
        p = v / "Raw" / name
        p.write_text(body, encoding="utf-8")
        return f"saved to your notes' Raw folder ({name})"
    import brain
    jv = brain.vault()
    if jv:
        d = Path(jv) / "Player feedback"
        d.mkdir(exist_ok=True)
        (d / name).write_text(body, encoding="utf-8")
        return f"saved in my memory under Player feedback/{name}"
    return "not saved (no vault found)"


def player_feedback(action: str = "summary", days: float = 7, channels=None, **_) -> str:
    cfg = _cfg()
    if not (cfg.get("discord_bot_token") or "").strip():
        return "My Discord bot isn't set up (Connect accounts → Phone (Discord DMs)), so I can't read your server."
    action = (action or "summary").lower()
    st = _state()
    try:
        if action in ("channels", "find", "setup"):
            found = find_channels()
            if not found:
                return ("The bot isn't in any server with a bug-report / feedback / suggestion channel. Add it to your "
                        f"game's server: {_invite()} — then ask again.")
            st["channels"] = found
            _save_state(st)
            return "Reading these feedback channels: " + "; ".join(f"#{c['name']} ({c['guild']})" for c in found) + \
                ". (Say which to drop or add, if any.)"
        if action == "set_channels":
            want = [w.strip().lstrip("#").lower() for w in (channels if isinstance(channels, list) else str(channels or "").split(","))]
            pool = find_channels() if want else []
            pool_all = []
            for g in _api("GET", "/users/@me/guilds") or []:
                for c in _api("GET", f"/guilds/{g['id']}/channels") or []:
                    if c.get("type") in TEXT_TYPES:
                        pool_all.append({"id": c["id"], "name": c["name"], "guild": g["name"], "guild_id": g["id"], "type": c["type"]})
            chosen = [c for c in pool_all if c["name"].lower() in want] or pool
            st["channels"] = chosen
            _save_state(st)
            return "Feedback channels set: " + ", ".join(f"#{c['name']} ({c['guild']})" for c in chosen)
        chans = st.get("channels") or find_channels()
        if not chans:
            return ("The bot isn't in any server with a bug-report / feedback / suggestion channel. Add it to your "
                    f"game's server: {_invite()} — then ask again.")
        st["channels"] = chans
        since = time.time() - float(days or 7) * 86400
        owner = str(cfg.get("discord_owner_id") or "")
        by_guild, empty = {}, 0
        for ch in chans:
            try:
                msgs = _messages(ch, since, owner)
            except Exception as e:
                if "403" in str(e) or "Missing Access" in str(e):
                    return (f"The bot can't read #{ch['name']} in {ch['guild']}: give it View Channels + Read Message "
                            "History there.")
                raise
            empty += sum(1 for m in msgs if not m["has_content"])
            msgs = [m for m in msgs if m["text"]]
            by_guild.setdefault(ch["guild"], []).extend(msgs)
        total = sum(len(v) for v in by_guild.values())
        if not total:
            if empty:
                return ("Players did post, but Discord hides message text from the bot: switch on 'Message Content "
                        "Intent' (Discord Developer Portal → your bot → Bot), then ask again.")
            return f"No player messages in the feedback channels in the last {int(days)} days."
        report = _summarise({g: sorted(v, key=lambda m: m["t"]) for g, v in by_guild.items() if v})
        where = _save_report(report)
        st["last"] = time.time()
        _save_state(st)
        return (f"{total} player messages in the last {int(days)} days, grouped ({where}):\n{report}\n"
                "(Tell them the top few briefly — how many players, what to fix first. Don't read the whole list.)")
    except Exception as e:
        return f"Couldn't read the feedback channels: {str(e)[:150]}"


DECLARATION = {
    "name": "player_feedback",
    "description": ("'What are players saying?' / 'any bug reports?' — reads the bug-report / feedback / suggestion "
                    "channels in the user's game Discord servers (via the bot) and groups what players said into "
                    "bugs, complaints and suggestions with counts and what to fix first; saves the full list for "
                    "Claude to file. action 'channels' shows / finds which channels are read; 'set_channels' changes them."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "summary (default) | channels | set_channels"},
        "days": {"type": "NUMBER", "description": "how far back (default 7)"},
        "channels": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "for set_channels: channel names"}},
        "required": []},
}


TOOLS = {"player_feedback": player_feedback}
DECLARATIONS = [DECLARATION]
