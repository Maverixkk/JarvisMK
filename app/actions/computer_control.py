"""Hands-on PC control: typing, clicking, keys, scrolling, the clipboard, screenshots, finding things on screen
(rewritten from scratch Nov 22 for the public release plan: none of the original Mark XXXV code is left in this
file). Windows only, like the rest of Jarvis. The mouse only moves when this tool is asked to move it.

Actions: type, smart_type (clear the box first; long text goes through the clipboard), click / double_click /
right_click (at x,y or where the mouse is), move, drag, hotkey ("ctrl+c"), press, scroll, copy (read the
clipboard), paste, screenshot (inside the home folder only), wait (up to 30 s), clear_field, focus_window,
screen_find / screen_click (the AI looks at the screen for "the blue Sign in button"), random_data (made-up form
details), user_data (their own details from memory, made-up if missing).
"""
from __future__ import annotations

import base64
import io
import json
import random
import re
import string
import subprocess
import time
from pathlib import Path

try:
    import pyautogui
    pyautogui.FAILSAFE = False  # (Nov 15: a mouse parked in a screen corner, e.g. during a film, blocked every key)
    pyautogui.PAUSE = 0.05
except ImportError:                                    # pragma: no cover
    pyautogui = None

BASE = Path(__file__).resolve().parent.parent
MEMORY = BASE / "memory" / "long_term.json"
_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_FIRST = "Alex Jordan Taylor Morgan Casey Riley Drew Quinn Avery Blake Cameron Dakota Emerson Finley Harper".split()
_LAST = "Smith Johnson Williams Brown Jones Garcia Miller Davis Wilson Moore Taylor Anderson Thomas Jackson".split()
_MAIL = ["gmail.com", "yahoo.com", "outlook.com", "proton.me", "mail.com"]


def _need_keys():
    if pyautogui is None:
        raise RuntimeError("the pyautogui package is missing")


def _short(text: str, n: int = 60) -> str:
    return text if len(text) <= n else text[:n] + "…"


def made_up(kind: str) -> str:
    """Believable fake details for a form (never anyone real)."""
    k = (kind or "").strip().lower()
    first, last = random.choice(_FIRST), random.choice(_LAST)
    if k == "first_name":
        return first
    if k == "last_name":
        return last
    if k == "name":
        return f"{first} {last}"
    if k == "email":
        return f"{first.lower()}.{last.lower()}{random.randint(10, 999)}@{random.choice(_MAIL)}"
    if k == "username":
        return f"{first.lower()}{random.randint(100, 9999)}"
    if k == "password":
        pool = string.ascii_letters + string.digits + "!@#$%"
        chars = [random.choice(string.ascii_uppercase), random.choice(string.digits), random.choice("!@#$%")]
        chars += random.choices(pool, k=9)
        random.shuffle(chars)
        return "".join(chars)
    if k == "phone":
        return f"+1{random.randint(200, 999)}{random.randint(1_000_000, 9_999_999)}"
    if k == "birthday":
        return f"{random.randint(1, 12):02d}/{random.randint(1, 28):02d}/{random.randint(1980, 2000)}"
    if k == "address":
        return f"{random.randint(100, 9999)} {random.choice(['Main St', 'Oak Ave', 'Park Blvd', 'Elm St', 'Cedar Ln'])}"
    if k == "zip_code":
        return str(random.randint(10000, 99999))
    if k == "city":
        return random.choice(["Chicago", "Denver", "Austin", "Seattle", "Phoenix", "Boston"])
    return f"random_{kind}_{random.randint(1000, 9999)}"


def their_detail(field: str) -> str:
    """One of their own details from Jarvis's memory ("name", "email", "city"...), or "" if he doesn't know it."""
    try:
        ident = json.loads(MEMORY.read_text(encoding="utf-8")).get("identity") or {}
        v = ident.get(field) or {}
        return str(v.get("value") if isinstance(v, dict) else v or "")
    except Exception:
        return ""


def _type(text: str) -> str:
    _need_keys()
    time.sleep(0.3)
    pyautogui.write(text, interval=0.03)
    return f"Typed: {_short(text)}"


def _clear() -> str:
    _need_keys()
    pyautogui.hotkey("ctrl", "a")
    time.sleep(0.1)
    pyautogui.press("delete")
    return "Cleared the box."


def _paste(text: str) -> str:
    try:
        import pyperclip
    except ImportError:
        return "I can't use the clipboard on this PC: the pyperclip package is missing."
    _need_keys()
    pyperclip.copy(text)
    time.sleep(0.1)
    pyautogui.hotkey("ctrl", "v")
    return f"Pasted: {_short(text)}"


def _smart_type(text: str, clear_first: bool) -> str:
    _need_keys()
    if clear_first:
        _clear()
        time.sleep(0.1)
    if len(text) > 20:
        try:
            import pyperclip  # noqa: F401
            _paste(text)
            return f"Smart-typed (clipboard): {_short(text)}"
        except ImportError:
            pass
    pyautogui.write(text, interval=0.04)
    return f"Smart-typed: {_short(text)}"


def _click(x, y, button: str = "left", times: int = 1) -> str:
    _need_keys()
    if x is not None and y is not None:
        pyautogui.click(int(x), int(y), button=button, clicks=times)
        return f"{'Double-clicked' if times == 2 else 'Clicked'} ({x}, {y}) [{button}]"
    pyautogui.click(button=button, clicks=times)
    return f"Clicked where the mouse is ({button})."


def _scroll(direction: str, amount: int) -> str:
    _need_keys()
    d = (direction or "down").lower()
    step = amount if d in ("up", "right") else -amount
    (pyautogui.hscroll if d in ("left", "right") else pyautogui.scroll)(step)
    return f"Scrolled {d} ×{amount}"


def _read_clipboard() -> str:
    try:
        import pyperclip
        return pyperclip.paste()
    except ImportError:
        _need_keys()
        pyautogui.hotkey("ctrl", "c")
        return "(copied, but I can't read the clipboard here: the pyperclip package is missing)"


def _screenshot_path(asked) -> Path:
    """Inside their home folder only; anything else goes to the Desktop."""
    home = Path.home().resolve()
    default = home / "Desktop" / "jarvis_screenshot.png"
    if asked:
        try:
            p = Path(str(asked)).expanduser().resolve()
            if p.is_relative_to(home):
                p.parent.mkdir(parents=True, exist_ok=True)
                return p
        except Exception:
            pass
    return default


def _screenshot(asked) -> str:
    _need_keys()
    out = _screenshot_path(asked)
    pyautogui.screenshot().save(str(out))
    return f"Screenshot saved: {out}"


def _focus(title: str) -> str:
    if not title:
        return "Which window?"
    safe = title.replace("'", "''")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        f"(New-Object -ComObject WScript.Shell).AppActivate('{safe}')"],
                       capture_output=True, timeout=5, creationflags=_HIDDEN)
        time.sleep(0.3)
        return f"Brought {title} to the front."
    except Exception as e:
        return f"Couldn't bring '{title}' to the front: {e}"


def find_on_screen(what: str):
    """(x, y) of the middle of `what` on screen, as the AI sees it in a screenshot, or None."""
    try:
        _need_keys()
        from claude_client import client
        w, h = pyautogui.size()
        buf = io.BytesIO()
        pyautogui.screenshot().save(buf, format="PNG")
        reply = client.vision(f"Screenshot of a {w}x{h} screen. Where is this: '{what}'? Answer with the pixel "
                              f"coordinates of its centre as x,y, or NOT_FOUND.",
                              image_b64=base64.b64encode(buf.getvalue()).decode(), mime="image/png")
        if "NOT_FOUND" in (reply or "").upper():
            return None
        m = re.search(r"(\d+)\s*,\s*(\d+)", reply or "")
        return (int(m.group(1)), int(m.group(2))) if m else None
    except Exception as e:
        print(f"[Control] couldn't look for '{what}' ({e})")
        return None


def computer_control(parameters: dict, response=None, player=None, session_memory=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "").strip().lower()
    if not action:
        return "What should I do on the PC?"
    if player:
        player.write_log(f"[Control] {action}")
    print(f"[Control] {action} {p}")
    try:
        if action == "type":
            return _type(str(p.get("text") or ""))
        if action == "smart_type":
            return _smart_type(str(p.get("text") or ""), p.get("clear_first", True) not in (False, "false", 0))
        if action in ("click", "left_click"):
            return _click(p.get("x"), p.get("y"))
        if action == "double_click":
            return _click(p.get("x"), p.get("y"), times=2)
        if action == "right_click":
            return _click(p.get("x"), p.get("y"), button="right")
        if action == "move":
            _need_keys()
            x, y = int(p.get("x") or 0), int(p.get("y") or 0)
            pyautogui.moveTo(x, y, duration=0.3)
            return f"Moved the mouse to {x}, {y}."
        if action == "drag":
            _need_keys()
            a = [int(p.get(k) or 0) for k in ("x1", "y1", "x2", "y2")]
            pyautogui.moveTo(a[0], a[1], duration=0.2)
            pyautogui.dragTo(a[2], a[3], duration=0.5, button="left")
            return f"Dragged ({a[0]},{a[1]}) → ({a[2]},{a[3]})"
        if action == "hotkey":
            raw = p.get("keys") or ""
            keys = [k.strip() for k in raw.split("+") if k.strip()] if isinstance(raw, str) else list(raw)
            _need_keys()
            pyautogui.hotkey(*keys)
            return "Pressed " + "+".join(keys) + "."
        if action == "press":
            _need_keys()
            key = str(p.get("key") or "enter")
            pyautogui.press(key)
            return f"Pressed {key}."
        if action == "scroll":
            return _scroll(str(p.get("direction") or "down"), int(p.get("amount") or 3))
        if action == "copy":
            return _read_clipboard()
        if action == "paste":
            return _paste(str(p.get("text") or ""))
        if action == "screenshot":
            return _screenshot(p.get("path"))
        if action == "screen_find":
            spot = find_on_screen(str(p.get("description") or ""))
            return f"{spot[0]},{spot[1]}" if spot else "NOT_FOUND"
        if action == "screen_click":
            what = str(p.get("description") or "")
            spot = find_on_screen(what)
            if not spot:
                return f"I couldn't find '{what}' on the screen."
            time.sleep(0.2)
            _click(spot[0], spot[1])
            return f"Clicked '{what}' at {spot}"
        if action == "wait":
            secs = min(float(p.get("seconds") or 1.0), 30.0)
            time.sleep(secs)
            return f"Waited {secs:g} seconds."
        if action == "clear_field":
            return _clear()
        if action == "focus_window":
            return _focus(str(p.get("title") or ""))
        if action == "random_data":
            return made_up(str(p.get("type") or "name"))
        if action == "user_data":
            field = str(p.get("field") or "name")
            got = their_detail(field)
            if not got:
                got = made_up(field)
                print(f"[Control] no '{field}' in memory; made one up")
            return got
        return f"I don't know the PC control action '{action}'."
    except Exception as e:
        print(f"[Control] {action} failed: {e}")
        return f"That didn't work ({action}): {e}"
