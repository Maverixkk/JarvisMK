from __future__ import annotations

import re
import time

import pyautogui

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0.08

_KINDS = (("whatsapp", r"whats ?app|\bwapp\b|\bwp\b|\bwa\b"),
          ("instagram", r"insta(?:gram)?|\big\b"),
          ("telegram", r"telegram|\btg\b"))


def _kind(platform: str) -> str:
    low = (platform or "").lower()
    for name, pattern in _KINDS:
        if re.search(pattern, low):
            return name
    return ""


_BROWSERS = ("chrome", "opera", "msedge", "firefox", "brave", "vivaldi", "arc", "zen")


def _type(text: str):
    from actions import winutil
    winutil.paste_text(text)


def _front() -> tuple[str, str]:
    import ctypes
    from actions import pc_files, winutil
    h, pid = winutil.foreground(), ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pc_files._proc_name(pid.value), winutil.title(h)


def _is_front(app: str) -> bool:
    prog, title = _front()
    want = re.sub(r"[^a-z0-9]", "", app.lower())
    if not want or prog in _BROWSERS:
        return False
    return any(want in re.sub(r"[^a-z0-9]", "", x.lower()) for x in (prog, title))


def _start(app: str) -> bool:
    if not _is_front(app):
        pyautogui.press("win")
        time.sleep(0.4)
        pyautogui.write(app, interval=0.04)
        time.sleep(0.5)
        pyautogui.press("enter")
        end = time.time() + 10
        while not _is_front(app):
            if time.time() > end:
                return False
            time.sleep(0.25)
        time.sleep(3)
    return _is_front(app)


def _in_desktop_app(app: str, who: str, text: str) -> str:
    try:
        opened = _start(app)
    except Exception as e:
        print(f"[Message] couldn't open {app}: {e}")
        opened = False
    if not opened:
        return f"NOT SENT: {app} didn't open, so nothing was typed."
    try:
        pyautogui.hotkey("ctrl", "f")
        time.sleep(0.4)
        pyautogui.hotkey("ctrl", "a")
        _type(who)
        time.sleep(1.0)
        pyautogui.press("enter")
        time.sleep(0.8)
        if not _is_front(app):
            return f"NOT SENT: another window came in front of {app}, so I stopped."
        _type(text)
        time.sleep(0.2)
        if not _is_front(app):
            return f"NOT SENT: another window came in front of {app} before I could send it."
        pyautogui.press("enter")
        return f"Sent in {app}, to the first chat it found for {who} (I can't see which one that is)."
    except Exception as e:
        return f"{app} error: {e}"


def _in_instagram(who: str, text: str) -> str:
    try:
        import browsers
        browsers.open_url("https://www.instagram.com/direct/new/")
        end = time.time() + 12
        while not (_front()[0] in _BROWSERS and "instagram" in _front()[1].lower()):
            if time.time() > end:
                return "NOT SENT: Instagram didn't open, so nothing was typed."
            time.sleep(0.25)
        time.sleep(2)
        _type(who)
        time.sleep(1.5)
        pyautogui.press("down")
        time.sleep(0.3)
        pyautogui.press("enter")
        time.sleep(0.5)
        pyautogui.press("tab", presses=3, interval=0.1)
        pyautogui.press("enter")
        time.sleep(1.5)
        if _front()[0] not in _BROWSERS:
            return "NOT SENT: another window came in front of Instagram, so I stopped."
        _type(text)
        time.sleep(0.2)
        pyautogui.press("enter")
        return f"Sent on Instagram, to the first person it found for {who} (I can't see who that is)."
    except Exception as e:
        return f"Instagram error: {e}"


def send_message(parameters: dict, response=None, player=None, session_memory=None) -> str:
    p = parameters or {}
    who = str(p.get("receiver") or "").strip()
    text = str(p.get("message_text") or "").strip()
    platform = str(p.get("platform") or "whatsapp").strip()
    if not who:
        return "Who should I send it to, sir?"
    if not text:
        return "What should the message say, sir?"
    kind = _kind(platform)
    print(f"[Message] {kind or platform} -> {who} ({len(text)} letters)")
    if player:
        player.write_log(f"[msg] Sending to {who} via {kind or platform}...")
    if kind == "instagram":
        result = _in_instagram(who, text)
    elif kind == "whatsapp":
        result = _in_desktop_app("WhatsApp", who, text)
    elif kind == "telegram":
        result = _in_desktop_app("Telegram", who, text)
    else:
        result = _in_desktop_app(platform, who, text)
    print(f"[Message] {result}")
    if player:
        player.write_log(f"[msg] {result}")
    return result
