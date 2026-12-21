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


def _type(text: str, gap: float = 0.04):
    pyautogui.write(text, interval=gap)


def _start(app: str):
    pyautogui.press("win")
    time.sleep(0.4)
    _type(app)
    time.sleep(0.5)
    pyautogui.press("enter")
    time.sleep(3.5)


def _in_desktop_app(app: str, who: str, text: str) -> str:
    try:
        _start(app)
    except Exception as e:
        print(f"[Message] couldn't open {app}: {e}")
        return f"Could not open {app}."
    try:
        pyautogui.hotkey("ctrl", "f")
        time.sleep(0.4)
        pyautogui.hotkey("ctrl", "a")
        _type(who)
        time.sleep(1.0)
        pyautogui.press("enter")
        time.sleep(0.8)
        _type(text, 0.03)
        time.sleep(0.2)
        pyautogui.press("enter")
        return f"Message sent to {who} via {app}."
    except Exception as e:
        return f"{app} error: {e}"


def _in_instagram(who: str, text: str) -> str:
    try:
        import browsers
        browsers.open_url("https://www.instagram.com/direct/new/")
        time.sleep(3.5)
        _type(who, 0.05)
        time.sleep(1.5)
        pyautogui.press("down")
        time.sleep(0.3)
        pyautogui.press("enter")
        time.sleep(0.5)
        pyautogui.press("tab", presses=3, interval=0.1)
        pyautogui.press("enter")
        time.sleep(1.5)
        _type(text)
        time.sleep(0.2)
        pyautogui.press("enter")
        return f"Message sent to {who} via Instagram."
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
    print(f"[Message] {kind or platform} -> {who}: {text[:40]}")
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
