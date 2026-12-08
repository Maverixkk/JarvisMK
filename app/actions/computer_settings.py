"""PC shortcuts and settings (rewritten from scratch Nov 22 for the public release plan: none of the original
Mark XXXV code is left in this file). Windows only, like the rest of Jarvis.

`action` is one of the names in SHORTCUTS / SPECIAL below (or volume_set, type_text, press_key, reload_n,
scroll_up/down with a `value`). With only a `description`, the AI picks the action. Restart and shut down need
`confirmed=yes` (and the phone can never shut the PC down: that's checked before this tool is reached).
"""
from __future__ import annotations

import subprocess
import time

try:
    import pyautogui
    pyautogui.FAILSAFE = False  # (Nov 15: a mouse parked in a screen corner, e.g. during a film, blocked every key)
    pyautogui.PAUSE = 0.05
except ImportError:                                    # pragma: no cover
    pyautogui = None

_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # (his rule: never a console window on screen)

# action -> the keys a person would press (a tuple is pressed together, a string is one key)
SHORTCUTS = {
    "volume_up": ["volumeup"] * 5, "volume_down": ["volumedown"] * 5,
    "mute": ["volumemute"], "unmute": ["volumemute"], "toggle_mute": ["volumemute"],
    "pause_video": ["space"], "play_pause": ["space"],
    "close_app": [("alt", "f4")], "close_window": [("ctrl", "w")], "close_tab": [("ctrl", "w")],
    "full_screen": ["f11"], "fullscreen": ["f11"],
    "minimize": [("win", "down")], "maximize": [("win", "up")],
    "snap_left": [("win", "left")], "snap_right": [("win", "right")],
    "switch_window": [("alt", "tab")], "show_desktop": [("win", "d")],
    "task_manager": [("ctrl", "shift", "esc")],
    "focus_search": [("ctrl", "l")], "refresh_page": ["f5"], "reload": ["f5"],
    "new_tab": [("ctrl", "t")], "next_tab": [("ctrl", "tab")], "prev_tab": [("ctrl", "shift", "tab")],
    "go_back": [("alt", "left")], "go_forward": [("alt", "right")],
    "zoom_in": [("ctrl", "equal")], "zoom_out": [("ctrl", "minus")], "zoom_reset": [("ctrl", "0")],
    "find_on_page": [("ctrl", "f")],
    "scroll_top": [("ctrl", "home")], "scroll_bottom": [("ctrl", "end")],
    "page_up": ["pageup"], "page_down": ["pagedown"],
    "copy": [("ctrl", "c")], "paste": [("ctrl", "v")], "cut": [("ctrl", "x")],
    "undo": [("ctrl", "z")], "redo": [("ctrl", "y")], "select_all": [("ctrl", "a")], "save": [("ctrl", "s")],
    "enter": ["enter"], "escape": ["escape"],
    "screenshot": [("win", "shift", "s")], "lock_screen": [("win", "l")],
    "open_settings": [("win", "i")], "file_explorer": [("win", "e")], "open_run": [("win", "r")],
}
NEED_OK = {"restart", "shutdown"}


def _keys(seq):
    for k in seq:
        if isinstance(k, tuple):
            pyautogui.hotkey(*k)
        else:
            pyautogui.press(k)


def _ps(script: str, timeout: int = 10):
    subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=timeout,
                   creationflags=_HIDDEN)


def set_volume(percent: int):
    """Master volume to `percent` (0-100), through Windows' own audio controls."""
    percent = max(0, min(100, int(percent)))
    try:
        from comtypes import CLSCTX_ALL
        from ctypes import POINTER, cast
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        speakers = AudioUtilities.GetSpeakers()
        ctl = cast(speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))
        ctl.SetMasterVolumeLevelScalar(percent / 100.0, None)
    except Exception as e:
        print(f"[PC] couldn't set the volume directly ({e})")
        raise


def _brightness(step: int):
    _ps("$b=(Get-WmiObject -Namespace root/wmi -Class WmiMonitorBrightness).CurrentBrightness;"
        f"$n=[math]::Max(0,[math]::Min(100,$b+({step})));"
        "(Get-WmiObject -Namespace root/wmi -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,$n)", 5)


def _screen_off():
    import ctypes
    ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)     # (all windows: "monitor power off")


def _dark_mode():
    """Flip Windows between light and dark (apps and the taskbar together)."""
    import winreg
    path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
        light = winreg.QueryValueEx(k, "AppsUseLightTheme")[0]
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, 0 if light else 1)


def _wifi():
    _ps("$w=Get-NetAdapter | Where-Object { $_.PhysicalMediaType -eq 'Native 802.11' } | Select-Object -First 1;"
        "if ($w) { if ($w.Status -eq 'Up') { Disable-NetAdapter -Name $w.Name -Confirm:$false } "
        "else { Enable-NetAdapter -Name $w.Name -Confirm:$false } }")


def _power(kind: str):
    subprocess.run(["shutdown", "/r" if kind == "restart" else "/s", "/t", "10"], capture_output=True,
                   creationflags=_HIDDEN)


SPECIAL = {
    "brightness_up": lambda: _brightness(10), "brightness_down": lambda: _brightness(-10),
    "sleep_display": _screen_off, "screen_off": _screen_off,
    "dark_mode": _dark_mode, "toggle_wifi": _wifi,
    "restart": lambda: _power("restart"), "shutdown": lambda: _power("shutdown"),
}


def type_out(text: str, enter: bool = False):
    """Puts the text where the cursor is (through the clipboard, so any character works)."""
    try:
        import pyperclip
        pyperclip.copy(text)
        time.sleep(0.15)
        pyautogui.hotkey("ctrl", "v")
    except ImportError:
        pyautogui.write(text, interval=0.03)
    if enter:
        time.sleep(0.1)
        pyautogui.press("enter")


def _pick_action(description: str) -> dict:
    """The AI turns "make it louder" into {"action": "volume_up"}."""
    names = sorted(SHORTCUTS) + sorted(SPECIAL) + ["volume_set", "type_text", "press_key", "reload_n", "scroll_up", "scroll_down"]
    try:
        from claude_client import client
        got = client.chat_json(
            f'Someone asked their PC to: "{description}". Pick one action from this list: {", ".join(names)}. '
            'Reply as JSON: {"action": "<name>", "value": <null, or a number for volume_set (0-100) and '
            'reload_n, the exact text for type_text, or a key name like "f5" for press_key>}.',
            system="Reply with valid JSON only.")
        return got if isinstance(got, dict) else {}
    except Exception as e:
        print(f"[PC] couldn't work out the action ({e})")
        return {"action": "_".join(description.lower().split()), "value": None}


def computer_settings(parameters: dict = None, response=None, player=None, session_memory=None) -> str:
    if pyautogui is None:
        return "I can't press keys on this PC: the pyautogui package is missing."
    p = parameters or {}
    asked = str(p.get("action") or "").strip()
    value = p.get("value")
    if not asked and str(p.get("description") or "").strip():
        guess = _pick_action(str(p["description"]).strip())
        asked = str(guess.get("action") or "")
        if value is None:
            value = guess.get("value")
    action = asked.lower().strip().replace(" ", "_").replace("-", "_")
    if not action:
        return "I couldn't tell what to do."
    print(f"[PC] {action} ({value})")
    if player:
        player.write_log(f"[PC] {action}")

    if action in NEED_OK and str(p.get("confirmed") or "").lower() not in ("yes", "true", "1", "confirm"):
        return f"This will {action} the computer. Please confirm by calling again with confirmed=yes."
    try:
        if action == "volume_set":
            level = int(value if value is not None else 50)
            set_volume(level)
            return f"Volume set to {max(0, min(100, level))}%."
        if action in ("type_text", "write_on_screen", "type", "write"):
            text = str(value or p.get("text") or "").strip()
            if not text:
                return "There's nothing to type."
            type_out(text, str(p.get("press_enter") or "").lower() in ("true", "1", "yes"))
            return f"Typed it: {text[:80]}"
        if action == "press_key":
            key = str(value or p.get("key") or "").strip()
            if not key:
                return "Which key?"
            pyautogui.press(key)
            return f"Pressed {key}."
        if action in ("reload_n", "refresh_n", "reload_page_n"):
            times = max(1, int(value or 1))
            for _ in range(times):
                pyautogui.press("f5")
                time.sleep(0.8)
            return f"Reloaded {times} time(s)."
        if action in ("scroll_up", "scroll_down"):
            amount = int(value or 500)
            pyautogui.scroll(amount if action == "scroll_up" else -amount)
            return "Scrolled up." if action == "scroll_up" else "Scrolled down."
        if action in SHORTCUTS:
            _keys(SHORTCUTS[action])
        elif action in SPECIAL:
            SPECIAL[action]()
        else:
            return f"I don't know the PC action '{asked}'."
        return f"Done ({action})."
    except Exception as e:
        print(f"[PC] {action} failed: {e}")
        return f"That didn't work ({action}): {e}"
