"""Sending a message in a chat app (rewritten from scratch Nov 22 for the public release plan: none of the original
Mark XXXV code is left in this file).

Keyboard only (his rule: the mouse is never moved). WhatsApp, Telegram and any other desktop app: opened through
Windows search, the chat found with Ctrl+F, the message typed and sent with Enter. Instagram: its website's
new-message page. Discord has its own, better tool (discord_control); this one is the general fallback.
"""
from __future__ import annotations

import re
import time

import pyautogui

pyautogui.FAILSAFE = False      # (Nov 15: a mouse parked in a screen corner, e.g. during a film, blocked every key)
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
    """Open an app the way a person would: Windows key, its name, Enter."""
    pyautogui.press("win")
    time.sleep(0.4)
    _type(app)
    time.sleep(0.5)
    pyautogui.press("enter")
    time.sleep(3.5)                                  # (the app opening, then its chats loading)


def _in_desktop_app(app: str, who: str, text: str) -> str:
    try:
        _start(app)
    except Exception as e:
        print(f"[Message] couldn't open {app}: {e}")
        return f"Could not open {app}."
    try:
        pyautogui.hotkey("ctrl", "f")                # the chat search box
        time.sleep(0.4)
        pyautogui.hotkey("ctrl", "a")                # (replace anything left in it)
        _type(who)
        time.sleep(1.0)
        pyautogui.press("enter")                     # open the top match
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
        _type(who, 0.05)                             # (the "To:" box has the focus)
        time.sleep(1.5)
        pyautogui.press("down")
        time.sleep(0.3)
        pyautogui.press("enter")                     # pick the first person
        time.sleep(0.5)
        pyautogui.press("tab", presses=3, interval=0.1)
        pyautogui.press("enter")                     # "Chat"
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
