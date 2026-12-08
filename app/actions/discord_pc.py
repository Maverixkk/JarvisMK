"""Read and send Discord messages as YOU, through the Discord app on this PC (keyboard only, no mouse):
bring Discord up -> Ctrl+K (quick switcher) -> the person / channel -> check the chat really opened
(by Discord's window title) -> paste the message -> Enter -> put you back where you were.

Read-back: by default nothing is sent before you've heard the message read back and said yes (unless the
person is marked trusted in your contacts). Switch that off in Connect accounts → "Discord messages" and he
sends straight away, then tells you what he sent ("discord_confirm_send" in config).

"Reply with …" / "tell him …" with no name = whoever last DMed you (last_dm(): your Discord notifications,
or the DM that's open in Discord). Takes about 2 seconds.
"""
import os
import re
import time

from actions import contacts, winutil


_REPLY_WORDS = {"", "last", "them", "him", "her", "they", "that person", "whoever", "the last person", "sender",
                "whoever messaged me", "whoever dmed me", "the person who messaged me", "reply"}


def confirm_on() -> bool:
    """Read the message back and wait for a yes before sending? (their setting; on unless they turned it off)"""
    try:
        import json
        from pathlib import Path
        cfg = json.loads((Path(__file__).resolve().parent.parent / "config" / "api_keys.json").read_text(encoding="utf-8"))
        return cfg.get("discord_confirm_send", True) is not False
    except Exception:
        return True


def last_dm(minutes: float = 30) -> dict | None:
    """Who last DMed you on Discord: {'name', 'body', 'mins'} — from Discord's notifications (a DM's title is just
    the person; server messages look like 'Name (#channel, Server)'), else the DM that's open in Discord."""
    try:
        import notifications
        items = [i for i in notifications.recent(minutes, 60) if "discord" in i.get("app", "").lower()]
    except Exception:
        items = []
    for i in reversed(items):
        title = (i.get("title") or "").strip()
        if not title or "#" in title or re.search(r"\(.*\)$", title):
            continue                                   # a server channel or a group chat, not a DM
        return {"name": title, "body": i.get("body", ""), "mins": int((time.time() - i["t"]) // 60)}
    try:
        hwnd = _discord_window()
        title = winutil.title(hwnd) if hwnd else ""
        if title and re.search(r"(^|\|\s)@", title):
            return {"name": _chat_name(title), "body": "", "mins": None}
    except Exception:
        pass
    return None


def context_line() -> str:
    d = last_dm(30)
    if not d or d["mins"] is None:
        return ""
    said = f": \"{d['body'][:120]}\"" if d["body"] else ""
    return (f"[Last Discord DM to the user] from {d['name']} ({d['mins']} min ago){said} — 'reply …', 'tell him/her …', "
            f"'answer that' with no name = discord_message to '{d['name']}'.\n")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _discord_window():
    wins = [w for w in winutil.windows_of(["discord"]) if "discord" in w[1].lower()]
    return wins[0][0] if wins else None


def _open_discord() -> int | None:
    hwnd = _discord_window()
    if hwnd:
        return hwnd
    try:
        os.startfile("discord://")                     # starts Discord, or shows it from the tray
    except Exception:
        from actions import direct_control
        direct_control.open_app(app_name="Discord")
    for _ in range(40):
        time.sleep(0.25)
        hwnd = _discord_window()
        if hwnd:
            time.sleep(1.0)                            # let it finish drawing
            return hwnd
    return None


def _chat_name(title: str) -> str:
    """Which chat Discord is showing, from its window title: '@Sam - Discord' -> 'Sam',
    '#general | Server - Discord' -> 'general', 'Discord | @Sam' -> 'Sam'."""
    t = re.sub(r"^\(\d+\)\s*", "", title or "").strip()
    t = re.sub(r"\s*[-|]\s*Discord\s*$", "", t)
    t = re.sub(r"^Discord\s*[-|]\s*", "", t)
    first = t.split(" | ")[0].strip()
    return first.lstrip("@#").strip()


def _is_group(chat: str) -> bool:
    """A group DM: Discord titles it with its members, "Kayslayer, Oakley, Big TAY, …" (Nov 14: a link for one
    person went to a group of six because his name was in that list)."""
    return len([p for p in (chat or "").split(",") if p.strip()]) >= 2


def _group_instead(chat: str, wants: set) -> bool:
    """It's a group chat, and they asked for a person (not that group by its exact name)."""
    return _is_group(chat) and _norm(chat) not in wants


def _name_ok(chat: str, wants: set) -> bool:
    """Is `chat` the one we want? Whole words or the start of the name only: 'alex' never matches
    "Pizza Palace Crew" just because letters line up, but 'tater' still matches 'tater_tots42'."""
    c = _norm(chat)
    if not c:
        return False
    toks = [t for t in re.split(r"[^a-z0-9]+", (chat or "").lower()) if t]
    joins = {"".join(toks[i:j]) for i in range(len(toks)) for j in range(i + 1, len(toks) + 1)}
    for w in wants:
        if not w:
            continue
        if w == c or (len(w) >= 3 and w in joins):
            return True
        if len(w) >= 4 and len(c) >= 4 and (c.startswith(w) or w.startswith(c)):
            return True
    return False


# ── how recently YOU talked in each chat (relevance) ─────────────────────────────
# Jarvis can't read your Discord history behind the scenes (logging into your account from code is
# "self-botting" — Discord bans accounts for it). So he learns from what passes through him: every message he
# sends for you, and your own messages he sees whenever he reads a chat. A chat you haven't written in for
# STALE_DAYS is ignored when he picks a chat by name (he'll ask instead). Never-seen chats count as unknown,
# not old.
STALE_DAYS = 30
_ACT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "discord_activity.json")


def _act_load() -> dict:
    try:
        import json
        with open(_ACT, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _act_save(d: dict):
    try:
        import json
        os.makedirs(os.path.dirname(_ACT), exist_ok=True)
        with open(_ACT, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
    except Exception as e:
        print(f"[Discord] couldn't save chat activity: {e}")


def note_sent(chat: str, when: float | None = None, me: str = ""):
    """You sent something in `chat` (now, or at `when`). `me` = your Discord name as it shows on messages."""
    if not _norm(chat):
        return
    d = _act_load()
    e = d.setdefault(_norm(chat), {"name": chat})
    t = when or time.time()
    if t > e.get("sent", 0):
        e["sent"] = t
    e["name"] = chat
    if me and _norm(me):
        mine = d.setdefault("_me", [])
        if _norm(me) not in mine:
            mine.append(_norm(me))
    _act_save(d)


def last_sent(chat: str):
    """When you last wrote in this chat, as far as Jarvis knows (None = unknown)."""
    return (_act_load().get(_norm(chat)) or {}).get("sent")


def _stale(chat: str) -> bool:
    t = last_sent(chat)
    return bool(t) and time.time() - t > STALE_DAYS * 86400


def _ago(chat: str) -> str:
    t = last_sent(chat)
    if not t:
        return "never (as far as I know)"
    days = int((time.time() - t) // 86400)
    return f"{days} days ago" if days else "today"


_STAMP = re.compile(r"(?i)\b(today|yesterday)\s+at\s+(\d{1,2}):(\d{2})\s*([ap]m)?|"
                    r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})(?:,?\s+(\d{1,2}):(\d{2})\s*([ap]m)?)?")


def _stamp(text: str):
    """The time written on a Discord message ('Today at 7:46 PM', '10/28/2026 7:46 PM'), or None."""
    import datetime as dt
    m = _STAMP.search(text or "")
    if not m:
        return None
    now = dt.datetime.now()
    try:
        if m.group(1):
            day = now.date() - dt.timedelta(days=1 if m.group(1).lower() == "yesterday" else 0)
            h, mi, ap = int(m.group(2)), int(m.group(3)), (m.group(4) or "").lower()
        else:
            mo, da, yr = int(m.group(5)), int(m.group(6)), int(m.group(7))
            yr += 2000 if yr < 100 else 0
            day = dt.date(yr, mo, da)
            h, mi, ap = int(m.group(8) or 12), int(m.group(9) or 0), (m.group(10) or "").lower()
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
        return dt.datetime.combine(day, dt.time(h % 24, mi)).timestamp()
    except Exception:
        return None


def _learn_from_read(chat: str, msgs: list):
    """While reading a chat: your own newest message there tells us when you last talked in it."""
    mine = set(_act_load().get("_me") or [])
    if not mine or not _norm(chat):
        return
    newest = None
    for m in msgs:
        author = _norm(re.split(r"\s*[,:]\s*", m, 1)[0])
        if author in mine:
            t = _stamp(m)
            if t and (newest is None or t > newest):
                newest = t
    if newest:
        note_sent(chat, newest)


def _relevance_pick(rows: list, wants: set, allow_stale: set):
    """Of the switcher rows whose name matches, the most relevant: Discord's own order (it ranks by how much
    you use a chat), but skipping chats you haven't written in for a month, and preferring ones you wrote in
    recently. Returns (index or None, stale_matches)."""
    best, best_score, stale = None, None, []
    for i, r in enumerate(rows):
        name = r.split(",")[0]
        parts = [p for p in r.split(",") if p.strip()]
        # (a row's extra parts can be "online" / their username, so they count — but a row of 3+ names is a
        #  group, and a person's name somewhere in a group's list is NOT that person)
        if not (_name_ok(name, wants) or (len(parts) < 3 and _name_ok(r, wants))):
            continue
        if _stale(name) and _norm(name) not in allow_stale:
            stale.append(name)
            continue
        t = last_sent(name)
        score = (2 if _norm(name) in wants else 1,                     # exact name first
                 1 if t else 0,                                         # one you've actually talked in
                 t or 0, -i)                                            # most recent, then Discord's order
        if best_score is None or score > best_score:
            best, best_score = i, score
    return best, stale


def _is_bot_dm(chat: str) -> bool:
    """Jarvis's own phone-link bot chat: messages typed there come back to HIM as phone requests."""
    try:
        import phone_link
        b = _norm(phone_link.bot_name())
        return bool(b) and _norm(chat) == b
    except Exception:
        return False


def _switcher_rows(hwnd):
    """The rows Discord's quick switcher is showing (names), read through UI Automation — or None if they
    can't be read (then we fall back to Enter + checking the window title)."""
    try:
        from actions import app_control as ac
        uia, _mod = ac._uia()
        root = uia.ElementFromHandle(hwnd)
        found = root.FindAll(4, uia.CreateTrueCondition())
        box = None
        for i in range(min(found.Length, 4000)):
            el = found.GetElement(i)
            if re.search(r"quick\s*switcher", (el.CurrentName or ""), re.I):
                box = el
                break
        if box is None:
            return None
        items = box.FindAll(4, uia.CreatePropertyCondition(ac.CTYPE_PROP, 50007))     # list items / options
        rows = [re.sub(r"\s+", " ", (items.GetElement(i).CurrentName or "")).strip() for i in range(min(items.Length, 12))]
        rows = [r for r in rows if r]
        return rows or None
    except Exception:
        return None


def _wait_title_change(hwnd, start: str, timeout: float = 2.1) -> str:
    """Wait until Discord's title changes (a chat opened), at most `timeout` — no fixed long sleeps."""
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(0.1)
        if winutil.title(hwnd) != start:
            time.sleep(0.15)
            break
    return _chat_name(winutil.title(hwnd))


def _search_open(hwnd, name: str):
    winutil.keys("esc")                                # close any open popup first
    winutil.keys("ctrl", "k")                          # quick switcher
    time.sleep(0.35)
    winutil.paste_text(name)
    time.sleep(0.8)                                    # results appear


def _open_chat(hwnd, names: list, wants: set, allow_stale: set | None = None):
    """Open the chat we want with the quick switcher (keyboard only) and PROVE it's the right one.
    Returns (ok, chat, note). Never leaves Discord on a wrong chat: Discord's switcher always highlights
    SOMETHING (often the last chat) even when nothing matches, so the old 'press Enter and hope' could open
    a chat that has nothing to do with the name. Now: pick a row whose name matches; if the rows can't be
    read, check the chat that opened; on a miss, go back to where Discord was."""
    start = winutil.title(hwnd)
    start_chat = _chat_name(start)
    if _name_ok(start_chat, wants) and not _group_instead(start_chat, wants):
        return True, start_chat, ""
    seen, opened, stale_seen = [], "", []
    allow_stale = {_norm(x) for x in (allow_stale or set())}
    for name in names[:2]:
        time.sleep(0.15)
        _search_open(hwnd, name)
        rows = _switcher_rows(hwnd)
        if rows is not None:
            seen = rows
            idx, old = _relevance_pick(rows, wants, allow_stale)
            stale_seen += [x for x in old if x not in stale_seen]
            if idx is None:
                winutil.keys("esc")                    # nothing relevant called that: open NOTHING
                continue
            for _ in range(idx):
                winutil.keys("down")
        winutil.keys("enter")
        chat = _wait_title_change(hwnd, start)
        if _name_ok(chat, wants) and not _group_instead(chat, wants) and (not _stale(chat) or _norm(chat) in allow_stale):
            return True, chat, ""
        if _name_ok(chat, wants) and chat not in stale_seen:
            stale_seen.append(chat)
        if winutil.title(hwnd) != start:
            opened = chat
        if rows is None:
            break                                      # blind: one Enter only, don't open a second wrong chat
    if winutil.title(hwnd) != start and start_chat and start_chat.lower() != "discord":
        _search_open(hwnd, start_chat)                 # put Discord back on the chat you had open
        winutil.keys("enter")
        _wait_title_change(hwnd, winutil.title(hwnd))
    else:
        winutil.keys("esc")
    note = ("Discord's search for it shows: " + ", ".join(seen[:6])) if seen else ""
    if stale_seen:
        note = (f"{note + '. ' if note else ''}Skipped as not relevant: "
                + ", ".join(f"'{x}' (you last wrote there {_ago(x)})" for x in stale_seen[:3])
                + f" — chats you haven't messaged in {STALE_DAYS}+ days are ignored unless the user confirms one "
                  f"(then pass opened_ok='<that chat>')")
        opened = opened or stale_seen[0]
    return False, opened, note


def _remember(display: str, username: str, said: str):
    """The user confirmed '@Sam' is who they meant by 'tater_tots42' / 'Sam': save it so next time just works."""
    try:
        args = {"action": "add", "name": display}
        if _norm(username) != _norm(display):
            args["discord"] = username
        if said and _norm(said) not in (_norm(display), _norm(username)):
            args["alias"] = said
        contacts.contacts(**args)
    except Exception as e:
        print(f"[Discord] couldn't save contact: {e}")


def discord_message(to: str = "", message: str = "", confirmed: bool = False, opened_ok: str = "", **_) -> str:
    to = (to or "").strip()
    message = (message or "").strip().strip('"\u201c\u201d').strip()       # no stray quote marks
    via = ""
    if _norm(to) in _OPEN_WORDS:                        # "send it in the chat that's already open"
        return _send_here(message, confirmed)
    if to.lower() in _REPLY_WORDS:                     # "reply with …" = whoever last DMed them
        if not to and not confirm_on() and not confirmed:
            return "NOT SENT. Who is it for? Pass to='last' to reply to whoever last DMed them, or their name."
        d = last_dm(60)
        if not d:
            return ("Who should it go to? There's no recent Discord DM to reply to — ask them who (NOT SENT).")
        to = d["name"]
        via = f" (who DMed you{' ' + str(d['mins']) + ' min ago' if d['mins'] is not None else ''})"
    if not to or not message:
        return "Need who to message and what to say."
    key, rec = contacts.find(to)
    target = (rec or {}).get("discord") or key or to
    who = key or to
    if not confirmed and not (rec or {}).get("trusted") and confirm_on():
        return (f"NOT SENT YET. Read it back to the user first — 'Send {message} to {who}{via} on Discord?' — and "
                f"only call this again with confirmed=true (and to='{who}') after they say yes.")
    hwnd = _open_discord()
    if not hwnd:
        return "Couldn't open Discord, so nothing was sent."
    before = winutil.foreground()
    try:
        if not winutil.bring_to_front(hwnd):
            return "Couldn't bring Discord to the front, so nothing was sent."
        # did the right chat open? Discord's title shows the chat — often their DISPLAY name ("@Sam") even when
        # we searched their username ("tater_tots42"), so accept any name we know them by.
        wants = {_norm(x) for x in [target, key or "", to, opened_ok, *((rec or {}).get("aliases") or [])] if _norm(x)}
        names = list(dict.fromkeys(x for x in [target, *((rec or {}).get("aliases") or []), key or "", to] if x))
        ok, chat, note = _open_chat(hwnd, names, wants, allow_stale={opened_ok} if opened_ok else None)
        if not ok:
            now = _chat_name(winutil.title(hwnd))
            if chat and _is_group(chat):
                return (f"NOT SENT. Searching Discord for '{target}' opened a GROUP chat ({chat}), not {who} on their "
                        f"own, so nothing was sent and I went back to '{now}'. Ask the user: just {who}, or that "
                        f"group? For the group, call again with confirmed=true and opened_ok='{chat}'.")
            if chat and chat.lower() != "discord":
                return (f"NOT SENT YET. Searching Discord for '{target}' opened the chat '{chat}' instead, so I went "
                        f"back to '{now}'. {note + '. ' if note else ''}Ask the user whether '{chat}' is the person "
                        f"they meant. If yes, call discord_message again with confirmed=true and opened_ok='{chat}' "
                        f"(it'll be remembered for next time).")
            return (f"Couldn't find '{target}' in Discord, so nothing was sent. {note + '. ' if note else ''}"
                    f"Discord is still on '{now}'. Ask the user for their exact Discord name.")
        if _is_bot_dm(chat):
            return (f"NOT SENT. '{chat}' is my own phone-link chat — a message there would just come back to me. "
                    f"Ask them who it's for.")
        time.sleep(0.2)
        winutil.keys("esc")                            # make sure no switcher/popup is left over the chat box
        time.sleep(0.15)
        winutil.paste_text(message)
        time.sleep(0.1)
        winutil.keys("enter")
        time.sleep(0.2)
        if opened_ok or (not rec and _norm(chat) != _norm(to)):
            _remember(chat, target, to)
        note_sent(chat or who)
        _learn_my_name(hwnd, message)
        return f"Sent to {chat or who} on Discord: {message}"
    finally:
        if before and before != hwnd:
            time.sleep(0.2)
            winutil.bring_to_front(before)             # back to whatever you were doing


def _learn_my_name(hwnd, message: str):
    """Right after sending, the newest message in the chat is yours: its author is your Discord name."""
    try:
        if _act_load().get("_me"):
            return
        time.sleep(0.4)
        _label, msgs = _read_messages(hwnd, 3)
        for m in reversed(msgs or []):
            if _norm(message)[:20] and _norm(message)[:20] in _norm(m):
                author = re.split(r"\s*[,:]\s*", m, 1)[0].strip()
                if 2 <= len(author) <= 40 and _norm(author) != _norm(message)[:len(_norm(author))]:
                    d = _act_load()
                    d.setdefault("_me", []).append(_norm(author))
                    _act_save(d)
                return
    except Exception:
        pass


def _read_messages(hwnd, count):
    """The messages Discord is showing, read through Windows UI Automation (no screenshots, no mouse).
    Discord (Chromium) builds its accessibility tree the first time it's asked, so retry briefly."""
    from actions import app_control as ac
    uia, _mod = ac._uia()
    LIST, ITEM, TEXT = 50008, 50007, 50020
    for attempt in range(8):
        root = uia.ElementFromHandle(hwnd)
        lists = root.FindAll(4, uia.CreatePropertyCondition(ac.CTYPE_PROP, LIST))
        best, best_n = None, 0
        for i in range(lists.Length):
            el = lists.GetElement(i)
            name = (el.CurrentName or "").lower()
            items = el.FindAll(2, uia.CreatePropertyCondition(ac.CTYPE_PROP, ITEM))   # 2 = children
            n = items.Length
            if name.startswith("messages"):
                n += 10_000                            # Discord labels the chat "Messages in …"
            if n > best_n:
                best, best_n = (el, items), n
        if best and best[1].Length:
            out = []
            items = best[1]
            for i in range(max(0, items.Length - count), items.Length):
                it = items.GetElement(i)
                text = (it.CurrentName or "").strip()
                if not text:
                    parts = it.FindAll(4, uia.CreatePropertyCondition(ac.CTYPE_PROP, TEXT))
                    text = " ".join((parts.GetElement(j).CurrentName or "").strip()
                                    for j in range(min(parts.Length, 40))).strip()
                text = re.sub(r"\s+", " ", text)
                if text:
                    out.append(text[:400])
            if out:
                return (best[0].CurrentName or "").strip(), out
        time.sleep(0.25 if attempt else 0.6)
    return "", []


def _unread(hwnd) -> list[str]:
    """Discord's own unread badges, read through UI Automation: DMs / servers / channels whose label says
    'unread' or 'N mentions' (that's what Discord tells screen readers)."""
    from actions import app_control as ac
    uia, _mod = ac._uia()
    types = [50007, 50024, 50005, 50000, 50025]          # list item, tree item, link, button, custom
    for attempt in range(8):
        root = uia.ElementFromHandle(hwnd)
        cond = uia.CreatePropertyCondition(ac.CTYPE_PROP, types[0])
        for t in types[1:]:
            cond = uia.CreateOrCondition(cond, uia.CreatePropertyCondition(ac.CTYPE_PROP, t))
        found = root.FindAll(4, cond)
        names, total = [], 0
        for i in range(min(found.Length, 1500)):
            try:
                n = re.sub(r"\s+", " ", (found.GetElement(i).CurrentName or "")).strip()
            except Exception:
                continue
            if n:
                total += 1
            if n and re.search(r"\bunread\b|\b\d+\s+mentions?\b|\bnew messages?\b|\bmessage requests?\b", n, re.I) \
                    and n not in names and len(n) < 200:
                names.append(n)
        if total > 20:                                   # the tree is built: this is the real answer
            return names
        time.sleep(0.25 if attempt else 0.6)
    return names


def discord_read(chat: str = "", count: int = 20, action: str = "read", hours: float = 0, **_) -> str:
    """Read the messages in a Discord chat (the one open now, or switch to `chat` first), or list what's
    unread (action='unread')."""
    if (action or "").lower() in ("catchup", "catch_up", "catch up", "missed", "summary"):
        return catch_up(hours)
    count = max(1, min(int(count or 20), 60))
    before = winutil.foreground()
    hwnd = _discord_window()
    if not hwnd:                                         # closed to the tray: bring it back, then step aside
        hwnd = _open_discord()
        if not hwnd:
            return "Discord isn't running."
        if before and before != hwnd:
            time.sleep(0.3)
            winutil.bring_to_front(before)
    if (action or "").lower().startswith("unread") or (action or "").lower() in ("new", "check", "notifications"):
        try:
            items = _unread(hwnd)
        except Exception as e:
            return f"Couldn't check Discord for unread messages: {e}"
        if not items:
            return ("Nothing unread showing in Discord (no unread DMs, mentions or channels). Open chat: "
                    f"'{winutil.title(hwnd)}'.")
        return "Unread in Discord: " + " | ".join(items[:25]) + \
            " — use discord_read with chat=<name> to read any of them."
    if _norm(chat) in _OPEN_WORDS:                      # "read the chat that's open / right now"
        chat = ""
    try:
        if chat:
            key, rec = contacts.find(chat)
            target = (rec or {}).get("discord") or key or chat
            wants = {_norm(x) for x in [target, key or "", chat, *((rec or {}).get("aliases") or [])] if len(_norm(x)) >= 3}
            names = list(dict.fromkeys(x for x in [target, *((rec or {}).get("aliases") or []), key or "", chat] if x))
            if not winutil.bring_to_front(hwnd):
                return "Couldn't bring Discord up to read it."
            ok, opened, note = _open_chat(hwnd, names, wants)
            if not ok:
                now = _chat_name(winutil.title(hwnd))
                went = (f"Discord's search opened '{opened}', which isn't it, so I went back. "
                        if opened and _norm(opened) != _norm(now) else "")
                return (f"Couldn't find a chat called '{chat}' in Discord — nothing was read. {went}"
                        f"{note + '. ' if note else ''}The chat open now is '{now}'. If they meant the open chat, "
                        f"call discord_read with chat='' — otherwise ask who they meant.")
        else:
            here = _chat_name(winutil.title(hwnd))
            wants = {_norm(here)} if here and here.lower() != "discord" else set()
        label, msgs = _read_messages(hwnd, count)
        # Discord's screen-reader tree lags behind a chat switch: make sure the messages are from the chat we
        # wanted, not still the previous one (that's how a 'read <name>' could come back with another chat's text).
        for _ in range(4):
            shown = _chat_name(re.sub(r"^messages in\s+", "", label or "", flags=re.I))
            if not (wants and msgs and re.match(r"(?i)messages in\b", label or "")) or _name_ok(shown, wants):
                break
            time.sleep(0.3)
            label, msgs = _read_messages(hwnd, count)
        shown = _chat_name(re.sub(r"^messages in\s+", "", label or "", flags=re.I))
        if wants and msgs and re.match(r"(?i)messages in\b", label or "") and not _name_ok(shown, wants):
            return (f"NOT READ: asked for '{chat or 'the open chat'}', but the messages Discord shared are from "
                    f"'{shown}'. The chat open now is '{_chat_name(winutil.title(hwnd))}'. Try again in a moment.")
    except Exception as e:
        return f"Couldn't read Discord: {e}"
    finally:
        if chat and before and before != hwnd:
            time.sleep(0.2)
            winutil.bring_to_front(before)
    where = label or winutil.title(hwnd)
    try:
        _learn_from_read(_chat_name(re.sub(r"^messages in\s+", "", label or "", flags=re.I)) or
                         _chat_name(winutil.title(hwnd)), msgs or [])
    except Exception:
        pass
    if not msgs:
        return (f"Discord is open on '{winutil.title(hwnd)}' but it didn't share the message text. "
                f"Offer to look at the screen instead (screen_process) if Discord is visible.")
    return f"{where} — last {len(msgs)} messages, oldest first:\n" + "\n".join(msgs)


# ── "what did I miss on Discord?" (Nov 14) ────────────────────────────────────────────────────────────────
def catch_up(hours: float = 0) -> str:
    """Everything since the last catch-up (or the last `hours`, max 24): DMs and server messages from Discord's
    notifications, grouped by who / where, plus what Discord still shows as unread or mentioning you."""
    import json
    from pathlib import Path
    store = Path(__file__).resolve().parent.parent / "config" / "discord_catchup.json"
    try:
        last = float(json.loads(store.read_text(encoding="utf-8")).get("at", 0))
    except Exception:
        last = 0.0
    since = time.time() - float(hours) * 3600 if hours else max(last, time.time() - 12 * 3600)
    since = max(since, time.time() - 24 * 3600)
    try:
        import notifications
        items = [i for i in notifications.recent((time.time() - since) / 60 + 1, 400)
                 if "discord" in i.get("app", "").lower() and i["t"] >= since]
    except Exception:
        items = []
    groups = {}
    for i in items:
        title = (i.get("title") or "Discord").strip()
        groups.setdefault(title, []).append(i)
    unread = []
    hwnd = _discord_window()
    if hwnd:
        try:
            unread = _unread(hwnd)
        except Exception:
            unread = []
    try:
        store.parent.mkdir(exist_ok=True)
        store.write_text(json.dumps({"at": time.time()}), encoding="utf-8")
    except OSError:
        pass
    when = time.strftime("%I:%M %p", time.localtime(since)).lstrip("0")
    if not groups and not unread:
        return (f"Nothing new on Discord since {when}." if hwnd or items else
                f"Nothing from Discord since {when} (Discord isn't running, so I could only check its notifications).")
    lines = [f"DISCORD SINCE {when}:"]
    for title, its in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        kind = "server/group" if ("#" in title or re.search(r"\(.*\)$", title)) else "DM"
        bodies = " / ".join((x.get("body") or "")[:120] for x in its[-6:])
        lines.append(f"- {title} [{kind}, {len(its)} message(s), last {int((time.time() - its[-1]['t']) // 60)} min ago]: {bodies}")
    if unread:
        lines.append("Still unread in Discord: " + " | ".join(unread[:20]))
    lines.append("(Only the notifications Windows showed: muted chats aren't included. Tell them DMs and @mentions "
                 "first, then busy channels in a sentence; offer to read any chat in full with discord_read.)")
    return "\n".join(lines)


_OPEN_WORDS = {"open", "current", "here", "this chat", "the open chat", "already open", "the chat already open",
               "open chat", "current chat", "this one", "the chat thats open", "chat thats open",
               "right now", "now", "the one thats open", "whats open", "on screen"}
_OPEN_WORDS = {re.sub(r"[^a-z0-9]", "", w) for w in _OPEN_WORDS}


def _send_here(message: str, confirmed: bool) -> str:
    """Send to whatever chat Discord is showing right now — no searching, no guessing a name."""
    if not message:
        return "Need what to say."
    hwnd = _open_discord()
    if not hwnd:
        return "Couldn't open Discord, so nothing was sent."
    chat = _chat_name(winutil.title(hwnd))
    if not chat or chat.lower() == "discord":
        return "NOT SENT. Discord isn't showing a chat right now — ask them which chat or person it's for."
    if _is_bot_dm(chat):
        return (f"NOT SENT. The open chat is '{chat}' — my own phone-link chat (a message there comes back to me). "
                f"Ask them which chat or person it's for.")
    if not confirmed and confirm_on():
        return (f"NOT SENT YET. The chat open is '{chat}'. Read it back — 'Send {message} in {chat}?' — and only "
                f"call again with to='open' and confirmed=true after they say yes.")
    before = winutil.foreground()
    try:
        if not winutil.bring_to_front(hwnd):
            return "Couldn't bring Discord to the front, so nothing was sent."
        if _chat_name(winutil.title(hwnd)) != chat:
            return f"NOT SENT. The open chat changed (was '{chat}') — ask them again."
        time.sleep(0.15)
        winutil.keys("esc")                            # no popup over the chat box
        time.sleep(0.15)
        winutil.paste_text(message)
        time.sleep(0.1)
        winutil.keys("enter")
        time.sleep(0.2)
        note_sent(chat)
        _learn_my_name(hwnd, message)
        return f"Sent in {chat} (the chat that was open) on Discord: {message}"
    finally:
        if before and before != hwnd:
            time.sleep(0.2)
            winutil.bring_to_front(before)


TOOLS = {"discord_message": discord_message, "discord_read": discord_read}
DECLARATIONS = [{
    "name": "discord_message",
    "description": ("Send a Discord message AS THE USER through the Discord app on their PC (a DM to a person, or a "
                    "channel). Call it straight away: it says NOT SENT YET when their setting wants a read-back — "
                    "then read it back, and after a yes call again with confirmed=true. 'to' = a contact's name or "
                    "their exact Discord name / channel; 'reply with …' / 'tell him …' with no name = to 'last' "
                    "(whoever last DMed them); 'send X in the chat that's open / here / in this chat' = to 'open' "
                    "(the chat Discord is showing now — never guess its name). Chats the user hasn't written in for a month are "
                    "skipped when picking by name; if the result names one, ask the user before passing opened_ok."),
    "parameters": {"type": "object", "properties": {
        "to": {"type": "string"}, "message": {"type": "string"},
        "confirmed": {"type": "boolean", "description": "true only after the user said yes to the read-back"},
        "opened_ok": {"type": "string", "description": "the chat name the user confirmed is the right person "
                                                       "(after a 'opened the chat X' reply)"}},
        "required": ["to", "message"]},
}, {
    "name": "discord_read",
    "description": ("Read the recent messages in a Discord chat on the user's PC (DMs or a channel), through the "
                    "Discord app — instant, no screenshots. chat = a person / channel to open first (empty = the "
                    "chat that's open now). Use for 'what did X say', 'read my Discord', 'catch me up on #general'. For "
                    "'any new messages on Discord?' call it with action='unread' first, then read the ones that matter. "
                    "Summarise; don't read out long chats word for word unless asked."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "read (default) | unread = list DMs / servers / channels with "
                                                     "unread messages or mentions (use for 'any new Discord messages?') "
                                                     "| catchup = 'what did I miss on Discord?' (everything since the "
                                                     "last catch-up, grouped; hours = a set window)"},
        "hours": {"type": "number", "description": "catchup: look back this many hours (default: since last catch-up)"},
        "chat": {"type": "string", "description": "person or channel; empty = the open chat"},
        "count": {"type": "number", "description": "how many recent messages (default 20)"}},
        "required": []},
}]
