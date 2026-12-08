"""Control the Discord desktop app the way you would by clicking it (Windows UI Automation — no mouse, no login
to your account behind the scenes, which is what gets accounts banned).

  • no_calls(minutes)  — for that long, auto-decline any incoming Discord call the moment it rings.
  • set_status(...)    — set your status to Online / Idle / Do Not Disturb / Invisible.

Discord is Chromium, so its control names can shift between updates. Both actions log what they see in the
window, so if a name has changed it's easy to spot and fix.
"""
import threading
import time

_no_calls_until = 0.0
_watch_started = False

STATUS_WORDS = {
    "online": ["online"],
    "idle": ["idle", "away"],
    "dnd": ["do not disturb", "dnd"],
    "do not disturb": ["do not disturb", "dnd"],
    "invisible": ["invisible", "offline"],
}


def _pressables(hwnd):
    from actions import app_control as ac
    return ac._controls(hwnd, ac.PRESSABLE)


# ── incoming-call auto-decline ────────────────────────────────────────────────
# Nov 9: "the auto decline calls doesn't work at all". It only ever looked inside ONE window, found by title
# (a browser tab called "… | Discord" could win), skipped buttons Windows calls off-screen (all of them while Discord
# is minimized), and never looked at Discord's other windows, where a ringing call can show up. Now it looks at
# EVERY Discord window (minimized and tray-hidden too), and while no-calls is on it logs what a ringing call
# looked like if it couldn't find the Decline button, so a renamed button is easy to fix.
_STORE = None
_seen_windows: set = set()
_last_report = [0.0]


def _store():
    global _STORE
    if _STORE is None:
        from pathlib import Path
        _STORE = Path(__file__).resolve().parent.parent / "config" / "no_calls.json"
    return _STORE


_DISCORD_EXES = {"discord.exe", "discordptb.exe", "discordcanary.exe"}
_DECLINE_NAMES = ("Decline", "Decline Call", "Reject", "Reject Call", "Ignore", "Ignore Call", "Dismiss Call")
_RING_WORDS = ("join call", "accept call", "accept", "answer", "answer call", "join voice", "join video")


def _discord_windows() -> list:
    """[(hwnd, title, visible)] of every top-level Discord window: untitled pop-ups, owned ones, minimized and
    tray-hidden ones too."""
    import ctypes
    from ctypes import wintypes
    import psutil
    u32 = ctypes.windll.user32
    pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() in _DISCORD_EXES}
    out = []
    if not pids:
        return out

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        try:                                           # (an error in here would silently stop the whole list)
            pid = wintypes.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                big = True
                if not u32.IsIconic(hwnd):             # (a minimized window's own size is a tiny 160x28)
                    r = wintypes.RECT()
                    u32.GetWindowRect(hwnd, ctypes.byref(r))
                    big = r.right - r.left > 60 and r.bottom - r.top > 40
                if big:
                    n = u32.GetWindowTextLengthW(hwnd)
                    buf = ctypes.create_unicode_buffer(n + 1)
                    u32.GetWindowTextW(hwnd, buf, n + 1)
                    out.append((int(hwnd), buf.value, bool(u32.IsWindowVisible(hwnd))))
        except Exception:
            pass
        return True
    u32.EnumWindows(cb, 0)
    out.sort(key=lambda w: (not w[2], w[1].lower().endswith("discord")))   # visible pop-ups first
    return out


def _named_buttons(hwnd, names) -> list:
    """[(name, element)] of the buttons in that window called exactly one of `names` (any case) — a quick
    look, not a walk through the whole window."""
    from actions import app_control as ac
    uia, _mod = ac._uia()
    root = uia.ElementFromHandle(hwnd)
    cond = None
    for nm in names:
        c = uia.CreatePropertyConditionEx(ac.NAME_PROP, nm, 1)        # 1 = ignore case
        cond = c if cond is None else uia.CreateOrCondition(cond, c)
    cond = uia.CreateAndCondition(uia.CreatePropertyCondition(ac.CTYPE_PROP, 50000), cond)
    found = root.FindAll(4, cond)
    out = []
    for k in range(min(found.Length, 50)):
        el = found.GetElement(k)
        try:
            if el.CurrentIsEnabled:
                out.append(((el.CurrentName or "").strip(), el))
        except Exception:
            continue
    return out


def _buttons(hwnd) -> list:
    """[(name, element)] of every button in that window (only for the occasional 'what did it look like' log)."""
    from actions import app_control as ac
    uia, _mod = ac._uia()
    root = uia.ElementFromHandle(hwnd)
    found = root.FindAll(4, uia.CreatePropertyCondition(ac.CTYPE_PROP, 50000))
    out = []
    for k in range(min(found.Length, 800)):
        el = found.GetElement(k)
        try:
            nm = (el.CurrentName or "").strip()
            if nm and el.CurrentIsEnabled:
                out.append((nm, el))
        except Exception:
            continue
    return out


def _next_to_ring(el, strict: bool = True) -> bool:
    """Is this Decline / Ignore button part of a RINGING call — right next to its Join / Accept button (within a
    few levels up)? A friend request's Accept / Ignore is never a call, and it has no 'call' anywhere near it."""
    from actions import app_control as ac
    uia, _mod = ac._uia()
    walker = uia.ControlViewWalker
    node = el
    for _level in range(3):
        try:
            node = walker.GetParentElement(node)
        except Exception:
            return False
        if node is None:
            return False
        try:
            found = node.FindAll(4, uia.CreatePropertyCondition(ac.CTYPE_PROP, 50000))
            names = []
            for k in range(min(found.Length, 30)):
                try:
                    names.append((found.GetElement(k).CurrentName or "").strip().lower())
                except Exception:
                    continue
            area = " ".join(names) + " " + (node.CurrentName or "").lower()
        except Exception:
            continue
        if any(w in names for w in _RING_WORDS) and (not strict or "call" in area or "ring" in area or "incoming" in area):
            return True
        if len(names) > 12:                       # (we've reached a whole page: too far up)
            return False
    return False


def _decline_button(cands: list):
    """From the candidate buttons, the one that turns away a ringing call (Decline first)."""
    order = {n.lower(): i for i, n in enumerate(_DECLINE_NAMES)}
    for nm, el in sorted(cands, key=lambda c: order.get(c[0].lower(), 99)):
        try:
            # "Decline" beside Accept/Join is a call (friend requests say Ignore, not Decline); a bare "Ignore"
            # also needs the word call / ringing / incoming right there
            if _next_to_ring(el, strict=not nm.lower().startswith(("decline", "reject"))):
                return nm, el
        except Exception:
            continue
    return None


def _decline_now() -> bool:
    from actions import app_control as ac
    for hwnd, title, visible in _discord_windows():
        try:
            cands = _named_buttons(hwnd, _DECLINE_NAMES)
        except Exception:
            continue
        hit = _decline_button(cands) if cands else None
        if hit:
            if ac._activate(hit[1], ac._uia()[1]):
                print(f"[Discord] 📵 pressed '{hit[0]}' in '{title or 'untitled window'}'")
                return True
        new = hwnd not in _seen_windows
        _seen_windows.add(hwnd)
        if (cands or (new and title and not title.lower().endswith("discord"))) and time.time() - _last_report[0] > 60:
            _last_report[0] = time.time()                  # what Discord showed, for fixing a renamed button
            try:
                btns = _buttons(hwnd)
            except Exception:
                btns = []
            print(f"[Discord] no-calls looked at '{title or 'untitled'}' ({'shown' if visible else 'hidden'}): "
                  + "; ".join(n for n, _ in btns[:40]))
    return False


def _call_watcher():
    global _watch_started
    _watch_started = True
    try:
        import comtypes
        comtypes.CoInitializeEx(0x0)
    except Exception:
        pass
    print("[Discord] call watcher running")
    while True:
        try:
            if time.time() < _no_calls_until:
                if _decline_now():
                    print("[Discord] 📵 declined an incoming call (no-calls is on)")
                    time.sleep(3.0)                         # (the same ring won't be pressed twice)
            elif _no_calls_until:
                _set_until(0.0)
                print("[Discord] no-calls time is up: calls are allowed again")
        except Exception as e:
            print(f"[Discord] call watcher: {e}")
        time.sleep(1.5 if time.time() < _no_calls_until else 5.0)


def _set_until(t: float):
    global _no_calls_until
    _no_calls_until = t
    try:
        import json
        _store().parent.mkdir(exist_ok=True)
        _store().write_text(json.dumps({"until": t}), encoding="utf-8")
    except Exception:
        pass


def _start_watcher():
    if not _watch_started:
        threading.Thread(target=_call_watcher, daemon=True, name="discord-calls").start()


def resume():
    """At start-up: a 'no calls for 2 hours' still holds after he restarts."""
    global _no_calls_until
    try:
        import json
        t = float(json.loads(_store().read_text(encoding="utf-8")).get("until", 0))
    except Exception:
        return
    if t > time.time():
        _no_calls_until = t
        _start_watcher()
        print(f"[Discord] no-calls still on for {int((t - time.time()) / 60)} more minutes")


def no_calls(minutes: float = 60, **_) -> str:
    try:
        mins = float(minutes or 60)
    except Exception:
        mins = 60
    if mins <= 0:
        return calls_on()
    _set_until(time.time() + mins * 60)
    _start_watcher()
    human = f"{int(mins)} minutes" if mins < 60 else (f"{mins / 60:g} hour" + ("s" if mins > 60 else ""))
    note = "" if _discord_windows() else " Discord isn't open right now, so there's nothing to turn away yet."
    return f"I'll turn away any Discord calls for the next {human}, sir.{note}"


def calls_on() -> str:
    _set_until(0.0)
    return "I'll let your Discord calls through again, sir."


# ── status ─────────────────────────────────────────────────────────────────────
_TAB = 50019                                       # TabItem: Friends' "Online" tab is one — never the status button
_LINK = 50005                                      # Hyperlink: DMs and channels in the list — never the status button
_STATUS_NAMES = r"online|idle|do not disturb|invisible|offline"
_HIDDEN = ("Discord isn't showing its status button to me right now, so I can't set it without clicking — "
           "and I won't move your mouse.")


def _status_window():
    """Discord's main window, found by its process (titles change with the open chat)."""
    from actions import discord_pc
    return discord_pc._discord_window() or discord_pc._open_discord()


def _is_avatar(name: str, ct: int) -> bool:
    """The account panel's avatar button: 'Set Status', or '<user>, Online' / '…, Do Not Disturb'.
    Never a control called just 'Online' (that's the Friends tab) and never a tab."""
    import re
    if ct in (_TAB, _LINK):
        return False
    low = re.sub(r"\s+", " ", name or "").strip().lower()
    if not low or re.fullmatch(rf"(?:{_STATUS_NAMES}|dnd)", low):
        return False
    # Nov 20: a DM in the list is "Sam (direct message), Pinned, Online" (that FRIEND's status): it was taken for
    # the account button, so "set me invisible" opened that DM and found no Invisible
    if re.search(r"\((?:direct|group) message\)|\bpinned\b|\bmembers?\b|server tag", low):
        return False
    return "set status" in low or bool(re.search(rf"\S\s*,\s*(?:{_STATUS_NAMES})\s*$", low))


def _shown_status(name: str) -> str | None:
    """The status the avatar button's name shows ('yourname, Idle' -> 'idle'), or None if it doesn't say."""
    import re
    m = re.search(rf",\s*({_STATUS_NAMES})\s*$", (name or "").strip().lower())
    return m.group(1) if m else None


def _look(hwnd, tries: int = 5, secs: float = 2.0):
    """Discord's controls, re-looking (~0.4 s apart, on top of _controls_full's own re-looks while it sees only
    minimize / restore / close) while its lazily built tree shows no avatar button yet."""
    from actions import app_control as ac
    items, avatar = [], None
    end = time.time() + secs
    for i in range(max(1, tries)):
        if i:
            if time.time() >= end:
                break
            time.sleep(0.4)
        items = ac._controls_full(hwnd, ac.PRESSABLE)
        avatar = next((it for it in items if it[2] and _is_avatar(it[0], it[1])), None)
        if avatar:
            break
    return items, avatar


def _menu_item(items, words, avatar_name: str, before: set):
    """The popout's entry for the chosen status: a menu item / radio whose name STARTS with the status word
    ('Do Not Disturb\nYou will not receive…'). Not a tab, not the avatar button itself — and any other kind of
    control only if it appeared when the menu opened (a plain 'Online' button that was already there isn't it)."""
    best = None
    for name, ct, enabled, el in items:
        low = " ".join((name or "").lower().split())
        if not enabled or ct == _TAB or name == avatar_name or _is_avatar(name, ct):
            continue
        if any(low == w or low.startswith(w + " ") for w in words):
            menuish = ct in (50011, 50013)                    # menu item / radio button
            if not menuish and (name, ct) in before:
                continue
            if best is None or (menuish and not best[0]):
                best = (menuish, el)
    return best[1] if best else None


def _status_row(items, avatar_name: str, before: set):
    """Newer Discord (Nov 7, "i cant go to dnd or invisible at all"): the popout shows only the CURRENT status as a
    row ("Online ›"); Idle / Do Not Disturb / Invisible are in a side menu that row opens. This finds that row."""
    import re
    best = None
    for name, ct, enabled, el in items:
        low = " ".join((name or "").lower().split())
        if not enabled or ct == _TAB or name == avatar_name or _is_avatar(name, ct):
            continue
        if re.match(rf"(?:{_STATUS_NAMES})\b", low) and "custom" not in low:
            new = (name, ct) not in before
            menuish = ct in (50011, 50013)
            score = (new, menuish)
            if best is None or score > best[0]:
                best = (score, el)
    return best[1] if best and best[0][0] else None   # only a row that came with the popout


def _open_side_menu(el, mod) -> str:
    """Open a menu row's side menu: Expand if it says it can, else focus it and press → (what Discord's own
    keyboard support does), else press it."""
    from actions import winutil
    from actions import app_control as ac
    try:
        pat = el.GetCurrentPattern(ac.P_EXPAND)
        if pat:
            pat.QueryInterface(mod.IUIAutomationExpandCollapsePattern).Expand()
            return "expand"
    except Exception:
        pass
    try:
        el.SetFocus()
        time.sleep(0.15)
        winutil.keys("right")
        return "focus+right"
    except Exception:
        pass
    return ac._activate(el, mod)


def set_status(status: str) -> str:
    from actions import app_control as ac
    from actions import winutil
    key = (status or "").strip().lower()
    words = STATUS_WORDS.get(key)
    if not words:
        return "Status can be online, idle, do not disturb, or invisible, sir."
    pretty = {"dnd": "Do Not Disturb", "do not disturb": "Do Not Disturb"}.get(key, key.title())
    hwnd = _status_window()
    if not hwnd:
        return "Discord isn't open, sir, and I couldn't start it."
    try:
        before = _foreground()
    except Exception:
        before = None
    try:
        winutil.bring_to_front(hwnd)
        items, avatar = _look(hwnd, 5)
        if not avatar:
            print("[Discord] status: no account-panel avatar button. Controls: "
                  + "; ".join(f"{n} ({ct})" for n, ct, *_ in items[:40]))
            return _HIDDEN
        print(f"[Discord] status: opening the menu via {avatar[0]!r}")
        seen = {(n, ct) for n, ct, *_ in items}
        if not ac._activate(avatar[3], ac._uia()[1]):
            return "I found your Discord status button, sir, but it wouldn't open without a click."
        el = None
        opened_side = False
        for i in range(6):
            time.sleep(0.4)
            items = ac._controls_full(hwnd, ac.PRESSABLE)
            el = _menu_item(items, words, avatar[0], seen)
            if el is not None:
                break
            if not opened_side and i >= 1:                # not in the popout itself: open the status side menu
                row = _status_row(items, avatar[0], seen)
                if row is not None:
                    how = _open_side_menu(row, ac._uia()[1])
                    print(f"[Discord] status: opened the status side menu ({how})")
                    opened_side = row
                    seen |= {(n, ct) for n, ct, *_ in items}
                    continue
            if opened_side is not False and i == 4:        # the first way didn't open it: press the row itself
                how = ac._activate(opened_side, ac._uia()[1])
                print(f"[Discord] status: side menu still closed, pressed the row ({how})")
                continue
            if i == 5:
                print(f"[Discord] status: menu open but no '{status}' entry. Controls: "
                      + "; ".join(f"{n} ({ct})" for n, ct, *_ in items[:40]))
                winutil.keys("esc")
                return f"I opened Discord's status menu but couldn't find '{pretty}' in it, sir."
        if not ac._activate(el, ac._uia()[1]):
            winutil.keys("esc")
            return f"I found '{pretty}' in Discord's status menu but it wouldn't press, sir."
        # did it take? the avatar button's name shows the status ('yourname, Do Not Disturb')
        want = {"do not disturb" if w == "dnd" else w for w in words}
        shown = None
        for _ in range(4):
            time.sleep(0.4)
            _items, av = _look(hwnd, 1)
            shown = _shown_status(av[0]) if av else None
            if shown in want:
                break
        if shown in want:
            return f"Status set to {pretty}, sir."
        if shown:
            return f"I picked {pretty} in Discord, sir, but it still shows {shown.title()}."
        return f"Your Discord status should be {pretty} now, sir, but I couldn't double-check it."
    finally:
        if before and before != hwnd:
            try:
                winutil.bring_to_front(before)        # back to whatever you were doing
            except Exception:
                pass


def _foreground():
    import ctypes
    return ctypes.windll.user32.GetForegroundWindow()


def discord_control(action: str = "status", status: str = "", minutes: float = 60, **_) -> str:
    action = (action or "status").lower()
    if action in ("no_calls", "decline_calls", "silence_calls"):
        return no_calls(minutes)
    if action in ("calls_on", "allow_calls"):
        return calls_on()
    if action == "status":
        return set_status(status)
    return "I can set your Discord status, or turn calls away for a while, sir."


TOOLS = {"discord_control": discord_control}
DECLARATIONS = [{
    "name": "discord_control",
    "description": ("Control the user's Discord app. action 'status' sets their status (status = online | idle | "
                    "do not disturb | invisible). action 'no_calls' auto-declines incoming Discord calls for a "
                    "while (minutes, default 60) — 'don't let anyone call me for an hour', 'decline my calls'. "
                    "action 'calls_on' lets calls through again."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "status | no_calls | calls_on"},
        "status": {"type": "string", "description": "online | idle | do not disturb | invisible"},
        "minutes": {"type": "number", "description": "how long to decline calls (action no_calls)"}},
        "required": ["action"]},
}]
