"""PRESS SOMETHING ON SCREEN (Nov 16, from his feature list: "play the Play button on my screen", Fortnite's Play
button, which has no keyboard key and isn't reachable the normal way: games draw their own buttons).

The one exception to "Jarvis never takes over the mouse" (the owner chose it on Nov 16: "Allow it, only when I say"):
  * only when the owner asks for it, right then: at the PC (voice, typing, a Quick actions button), or from his
    phone (added Nov 17, the owner: "I want to be able to use the mouse feature while I'm on my phone, but if I move
    my physical mouse while it's running, it should cancel the action. That way it won't work or interfere when I'm
    actually using the PC");
  * never by himself, never from background thinking, a waiting task or a schedule.
From the phone: it needs the phone PIN if "Seeing and hearing" is locked (phone_guard.py; a PIN entered in the last
15 minutes counts), and if the real mouse moves at any point while
it's working (looking, then hovering the button), it stops and clicks nothing, and doesn't put the mouse back
either (someone's using it).
He looks at the screen the game is on, finds the button, moves the mouse there, clicks, and puts the mouse straight
back where it was. Ordinary apps don't need this: app_control presses their buttons without the mouse.

Heads-up the owner was given: a game's anti-cheat can treat a made-up click as automation. A single click on a menu
button is about as harmless as it gets, but it can't be promised.
"""
from __future__ import annotations

import ctypes
import io
import json
import re
import time

MAX_W = 1280                    # the picture sent to Claude (big buttons stay easy to place; it's quick)
FROM_PHONE = [lambda: False]    # set by main.py: is the request being handled right now from the phone?
MOVED = "CANCELLED: the mouse moved on the PC while I was working, so someone's using it. Nothing was clicked."


def _monitor_rect(screen: str = ""):
    """(left, top, width, height) of the screen to look at: the one you name, or the one the window in front (the
    game) is on."""
    from actions import direct_control as dc
    mons = dc.monitors()
    if not mons:
        return None, "no screens found"
    i = None
    if screen:
        i = dc._which_screen(mons, screen)
    if i is None:
        i = dc._screen_of(ctypes.windll.user32.GetForegroundWindow(), mons)
    if i is None:
        i = next((k for k, m in enumerate(mons) if m["primary"]), 0)
    l, t, r, b = mons[i]["rect"]
    return (l, t, r - l, b - t), ""


def _grab(rect):
    import mss
    from PIL import Image
    l, t, w, h = rect
    with mss.mss() as sct:
        shot = sct.grab({"left": l, "top": t, "width": w, "height": h})
    img = Image.frombytes("RGB", shot.size, shot.rgb)
    if img.width > MAX_W:
        img = img.resize((MAX_W, round(img.height * MAX_W / img.width)), Image.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue(), img.size


_SYSTEM = ("You find one button or clickable thing on a screenshot so it can be clicked. Reply with JSON only: "
           '{"found": true, "x": <int>, "y": <int>, "label": "<what it says>"} with x, y = the CENTRE of that button '
           "in this picture's pixels, or {\"found\": false, \"seen\": \"<a few words on what's on screen>\"}. "
           "Only say found when you can actually see that button; never guess one that isn't there.")


def _locate(jpeg: bytes, size, target: str):
    import claude_client
    w, h = size
    ask = (f"This screenshot is {w}x{h} pixels. Find the button the user means by: \"{target}\". "
           f"Give the centre of the button itself (not text near it).")
    text = claude_client.complete([claude_client.image_block(jpeg, "image/jpeg"), {"type": "text", "text": ask}],
                                  system=_SYSTEM, max_tokens=300)
    obj = claude_client._parse_json(text) or {}
    if not obj.get("found"):
        return None, str(obj.get("seen") or "")
    try:
        x, y = int(round(float(obj["x"]))), int(round(float(obj["y"])))
    except Exception:
        return None, ""
    if not (0 <= x < w and 0 <= y < h):
        return None, ""
    return (x, y, str(obj.get("label") or target)), ""


# ── pressing the same button again, instantly (Nov 17, owner: each phone press took 6-12 s, "yeah it bothers me") ──
# Finding a button means sending the screen to the AI, which is most of those seconds. So every button he finds is
# remembered with a small picture of the screen right round it. Asked for the same button again (same words, its
# label), and that spot of the screen still looks the same, it's pressed straight away: no AI, well under a second.
# If that spot looks different (the page changed, the button moved or is gone), it's found the normal way.
# "Click it again" within 90 s of a press: the same spot straight away (a play button that became pause still counts).
_RECENT: list = []              # {"words", "label", "x", "y", "patch", "at"} newest first
REMEMBER_FOR = 30 * 60          # seconds
PATCH = 36                      # half-size of the remembered square (px)
SAME_ENOUGH = 10.0              # mean difference (0-255) for "still looks the same"
AGAIN_FOR = 90                  # "click it again" within this many seconds: the same spot, no checks
_FILLER = {"the", "a", "an", "button", "on", "in", "of", "my", "screen", "that", "this", "to", "click", "press",
           "hit", "tap", "please", "icon", "thing", "at", "middle", "center", "centre", "video", "player", "it",
           "again", "same", "one", "for", "me", "with"}


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _FILLER}


def _patch(x: int, y: int):
    """A small greyscale square of the real screen around (x, y), as numbers (None if it can't be read)."""
    try:
        import mss
        import numpy as np
        with mss.mss() as sct:
            shot = sct.grab({"left": int(x) - PATCH, "top": int(y) - PATCH, "width": 2 * PATCH, "height": 2 * PATCH})
        a = np.frombuffer(shot.rgb, np.uint8).reshape(shot.height, shot.width, 3).astype(np.float32)
        return a.mean(axis=2)
    except Exception:
        return None


def _remember(target: str, label: str, x: int, y: int, patch):
    if patch is None:
        return
    _RECENT.insert(0, {"words": _words(target) | _words(label), "label": label, "x": x, "y": y, "patch": patch,
                       "at": time.time()})
    del _RECENT[12:]


def _recall(target: str):
    """A remembered button that matches what's asked for AND still looks the same on screen, or None."""
    now = time.time()
    again = bool(re.search(r"\b(?:again|same|it|that one)\b", target.lower())) and len(_words(target)) == 0
    want = _words(target)
    if again and _RECENT and now - _RECENT[0]["at"] <= AGAIN_FOR:
        return _RECENT[0]                                  # "click it again" right after: the same spot, even if the
                                                           # button changed look (play turned into pause)
    for e in list(_RECENT):
        if now - e["at"] > REMEMBER_FOR:
            continue
        if not again:
            if not want:
                continue
            overlap = len(want & e["words"]) / len(want)
            if overlap < 0.6:
                continue
        cur = _patch(e["x"], e["y"])
        if cur is None or cur.shape != e["patch"].shape:
            continue
        import numpy as np
        diff = float(np.abs(cur - e["patch"]).mean())
        if diff <= SAME_ENOUGH:
            return e
        if again:
            return None                                    # ("again" = the last one only; it changed, so look)
    return None


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _cursor():
    p = _POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def _near(a, b, px: int = 2) -> bool:
    return abs(a[0] - b[0]) <= px and abs(a[1] - b[1]) <= px


def _click_at(x: int, y: int, watch: bool = False) -> bool:
    """Mouse there, a left click, and straight back to where it was (about a fifth of a second in all).
    watch (from the phone): if the real mouse moves while it hovers, no click, and the mouse is left where the person
    put it. Returns False when it was cancelled like that."""
    u32 = ctypes.windll.user32
    old = _cursor()
    clicked = False
    try:
        u32.SetCursorPos(int(x), int(y))
        time.sleep(0.08)                                   # (games light a button up on hover before a click counts)
        if watch and not _near(_cursor(), (x, y)):
            return False                                   # moved while hovering: someone's on the PC
        u32.mouse_event(0x0002, 0, 0, 0, 0)                # left down
        time.sleep(0.05)
        u32.mouse_event(0x0004, 0, 0, 0, 0)                # left up
        clicked = True
        time.sleep(0.06)
        return True
    finally:
        if not watch or (clicked and _near(_cursor(), (x, y))):
            u32.SetCursorPos(*old)                         # (from the phone, only if nobody grabbed the mouse)


def _front_title() -> str:
    try:
        import ctypes
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(h, buf, 256)
        return buf.value
    except Exception:
        return ""


def press_on_screen(target: str = "", screen: str = "", **_) -> str:
    """(Nov 20: the blue glow is up for the whole press, the looking too, not only the click.)"""
    held = False
    try:
        import mouse_glow
        rect, _err = _monitor_rect(screen)
        mouse_glow.hold(rect)
        held = True
    except Exception:
        pass
    try:
        return _press_on_screen(target, screen)
    finally:
        if held:
            try:
                mouse_glow.release()
            except Exception:
                pass


def _press_on_screen(target: str = "", screen: str = "") -> str:
    target = " ".join((target or "").split()).strip()
    if not target:
        return "NOT DONE: which button? Say what it says (e.g. Play)."
    try:
        import session_guard
        if session_guard.is_locked():
            return "NOT DONE: the PC is locked, so there's no screen to press anything on."
    except Exception:
        pass
    phone = False
    try:
        phone = bool(FROM_PHONE[0]())
    except Exception:
        pass
    if phone:                                              # (the phone PIN: phone_guard, at the action)
        try:
            import phone_guard
            if not phone_guard.allowed("see", "press something on your PC's screen"):
                return "NOT DONE: that needs your PIN from the phone, and it wasn't entered. Nothing was clicked."
        except Exception:
            return "NOT DONE: couldn't check the phone PIN, so nothing was clicked."
    try:                                                   # Nov 20: never anything that deletes for good
        import no_delete
        if no_delete.blocked_button(target, _front_title()):
            return "NOT DONE: " + no_delete.LINE
    except Exception:
        pass
    start = _cursor() if phone else None                   # (the real mouse moving from here on cancels it)
    t0 = time.perf_counter()
    e = _recall(target) if not screen else None
    if e is not None:                                      # the same button, still there: press it straight away
        if phone and not _near(_cursor(), start):
            return MOVED
        if not _click_at(e["x"], e["y"], watch=phone):
            print(f"[Screen press] cancelled (from the phone): the mouse moved while hovering {e['label']!r}")
            return MOVED
        e["at"] = time.time()
        print(f"[Screen press] clicked {e['label']!r} again at {e['x']},{e['y']} from memory "
              f"({time.perf_counter() - t0:.2f}s, asked: {target!r}" + (", from the phone" if phone else "") + ")")
        return f"Pressed {e['label']}."
    rect, err = _monitor_rect(screen)
    if rect is None:
        return f"NOT DONE: {err}."
    try:
        jpeg, size = _grab(rect)
    except Exception as e:
        return f"NOT DONE: couldn't look at the screen ({e})."
    t1 = time.perf_counter()
    try:
        hit, seen = _locate(jpeg, size, target)
    except Exception as e:
        return f"NOT DONE: couldn't work out where the button is ({type(e).__name__}: {e})."
    if hit is None:
        return (f"NOT DONE: I couldn't see a \"{target}\" button on the screen"
                + (f" (what's there: {seen[:120]})" if seen else "") + ". Nothing was clicked.")
    x, y, label = hit
    try:
        import no_delete
        if no_delete.blocked_button(label, _front_title()):
            return "NOT DONE: " + no_delete.LINE
    except Exception:
        pass
    l, t, w, h = rect
    sx, sy = l + x * w / size[0], t + y * h / size[1]
    if phone and not _near(_cursor(), start):
        print(f"[Screen press] cancelled (from the phone): the mouse moved while looking for {target!r}")
        return MOVED
    t2 = time.perf_counter()
    before = _patch(round(sx), round(sy))                  # (how that spot looks before the click: remembered)
    if not _click_at(round(sx), round(sy), watch=phone):
        print(f"[Screen press] cancelled (from the phone): the mouse moved while hovering {label!r}")
        return MOVED
    _remember(target, label, round(sx), round(sy), before)
    print(f"[Screen press] clicked {label!r} at {round(sx)},{round(sy)} (asked: {target!r}"
          + (", from the phone" if phone else "") + f"; look {t1 - t0:.1f}s, find {t2 - t1:.1f}s, "
          f"click {time.perf_counter() - t2:.1f}s)")
    return f"Pressed {label}."


TOOLS = {"press_on_screen": press_on_screen}

DECLARATIONS = [{
    "name": "press_on_screen",
    "description": ("Click a button you can SEE on the screen, by what it says (e.g. Fortnite's 'Play'). For games "
                    "and anything app_control can't reach: it moves the mouse, clicks, and puts the mouse back. ONLY "
                    "when the user asks you to press / click something on screen right now ('press play', 'click "
                    "the ready button'), at the PC or from their phone; never on your own, never as a step you thought "
                    "of. For normal apps use app_control (no mouse). If it says NOT DONE or CANCELLED, nothing was "
                    "clicked: say so (CANCELLED from the phone = someone moved the PC's mouse). To press the same button "
                    "again ('click it again'), pass target 'again': it's instant."),
    "parameters": {"type": "object", "properties": {
        "target": {"type": "string", "description": "What the button says or is, e.g. 'Play', 'Ready up', 'Accept'"},
        "screen": {"type": "string", "description": "Optional: left | right | middle | main. Default: the screen "
                                                    "the window in front (the game) is on."}},
        "required": ["target"]},
}]
