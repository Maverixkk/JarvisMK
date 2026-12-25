from __future__ import annotations

import json
import os
import re
import shutil
import string
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

try:
    import winreg
except ImportError:
    winreg = None

_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TASK_NAME = "JARVIS_GameUpdater"
_INSTALLED, _RUNNING, _PAUSED, _STARTED = 4, 256, 512, 1024
_UNFINISHED = 2 | 32 | 128 | _RUNNING | _PAUSED | _STARTED


def _done(state: int) -> bool:
    return bool(state & _INSTALLED) and not state & _UNFINISHED


def _in_progress(state: int) -> bool:
    return bool(state & (_RUNNING | _PAUSED | _STARTED))


def _downloading(state: int) -> bool:
    return _in_progress(state) and not state & _PAUSED


NOT_ON_STEAM = {"fortnite": "it comes from the Epic Games Launcher", "minecraft": "it comes from minecraft.net or the Microsoft Store",
                "minecraft launcher": "it comes from minecraft.net or the Microsoft Store",
                "minecraft java edition": "it comes from minecraft.net or the Microsoft Store"}

STORE_IDS = {
    "PUBG: Battlegrounds": ("578080", "pubg", "battlegrounds", "pubg battlegrounds", "pubg: battlegrounds"),
    "Grand Theft Auto V": ("271590", "gta5", "gta v", "grand theft auto v"),
    "Counter-Strike 2": ("730", "cs2", "csgo", "counter-strike 2", "counter strike 2"),
    "Dota 2": ("570", "dota2", "dota 2"),
    "Rust": ("252490", "rust"),
    "Valheim": ("892970", "valheim"),
    "Cyberpunk 2077": ("1091500", "cyberpunk", "cyberpunk 2077"),
    "ELDEN RING": ("1245620", "elden ring"),
    "Apex Legends": ("1172470", "apex", "apex legends"),
    "Goose Goose Duck": ("1568590", "goose goose duck"),
    "Among Us": ("945360", "among us"),
    "Fall Guys": ("1097150", "fall guys"),
    "Rocket League": ("252950", "rocket league"),
    "Warframe": ("230410", "warframe"),
    "Destiny 2": ("1085660", "destiny 2"),
    "Team Fortress 2": ("440", "tf2", "team fortress 2"),
    "Left 4 Dead 2": ("550", "l4d2", "left 4 dead 2"),
    "Paladins": ("444090", "paladins"),
    "SMITE": ("386360", "smite"),
    "War Thunder": ("236390", "war thunder"),
    "World of Warships": ("552990", "world of warships"),
    "Path of Exile": ("238960", "poe", "path of exile"),
    "Lost Ark": ("1599340", "lost ark"),
    "New World: Aeternum": ("1063730", "new world"),
}


def _reg(hive_name: str, path: str, value: str) -> str:
    if winreg is None:
        return ""
    try:
        with winreg.OpenKey(getattr(winreg, hive_name), path) as k:
            return str(winreg.QueryValueEx(k, value)[0])
    except OSError:
        return ""


def steam_folder() -> Path | None:
    for hive, path in (("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Valve\Steam"),
                       ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Valve\Steam"), ("HKEY_CURRENT_USER", r"SOFTWARE\Valve\Steam")):
        got = _reg(hive, path, "InstallPath")
        if got and (Path(got) / "steam.exe").exists():
            return Path(got)
    guesses = [Path(os.environ.get(v, "")) / "Steam" for v in ("ProgramFiles(x86)", "ProgramFiles")]
    guesses += [Path(f"{d}:/Steam") for d in "CDEF"]
    return next((g for g in guesses if (g / "steam.exe").exists()), None)


def epic_folder() -> Path | None:
    for hive, path in (("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\EpicGames\EpicGamesLauncher"),
                       ("HKEY_LOCAL_MACHINE", r"SOFTWARE\EpicGames\EpicGamesLauncher"),
                       ("HKEY_CURRENT_USER", r"SOFTWARE\EpicGames\EpicGamesLauncher")):
        got = _reg(hive, path, "AppDataPath")
        if got and (Path(got) / "Binaries" / "Win64" / "EpicGamesLauncher.exe").exists():
            return Path(got) / "Binaries" / "Win64"
    tail = Path("Epic Games") / "Launcher" / "Portal" / "Binaries" / "Win64"
    guesses = [Path(os.environ.get(v, "")) / tail for v in ("ProgramFiles(x86)", "ProgramFiles")]
    guesses.append(Path(os.environ.get("LOCALAPPDATA", "")) / "EpicGamesLauncher" / "Portal" / "Binaries" / "Win64")
    return next((g for g in guesses if (g / "EpicGamesLauncher.exe").exists()), None)


def steam_libraries(steam: Path) -> list:
    libs = [steam / "steamapps"]
    vdf = steam / "steamapps" / "libraryfolders.vdf"
    try:
        for raw in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
            lib = Path(raw.replace("\\\\", "\\")) / "steamapps"
            if lib.exists() and lib not in libs:
                libs.append(lib)
    except OSError:
        pass
    return libs


def _acf_field(text: str, key: str) -> str:
    m = re.search(rf'"{key}"\s+"([^"]*)"', text)
    return m.group(1) if m else ""


def steam_games(steam: Path) -> list:
    out = []
    for lib in steam_libraries(steam):
        for acf in lib.glob("appmanifest_*.acf"):
            try:
                t = acf.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            gid, name = _acf_field(t, "appid"), _acf_field(t, "name")
            if gid and name:
                num = lambda k: int(_acf_field(t, k) or 0)
                out.append({"id": gid, "name": name, "state": num("StateFlags"), "size": num("SizeOnDisk"),
                            "updated": num("LastUpdated"), "lib": str(lib)})
    return out


def epic_games() -> list:
    folder = Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
    out = []
    for f in (folder.glob("*.item") if folder.exists() else []):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        name = d.get("DisplayName") or d.get("AppName") or ""
        if name:
            out.append({"id": d.get("AppName") or "", "name": name, "changed": f.stat().st_mtime})
    return out


def _running(exe: str) -> bool:
    try:
        got = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}"], capture_output=True, text=True,
                             creationflags=_HIDDEN).stdout
        return exe.lower() in got.lower()
    except Exception:
        return False


def _ago(ts: float, now: float) -> str:
    hours = (now - ts) / 3600
    return "today" if hours < 24 else "yesterday" if hours < 48 else f"{int(hours // 24)} days ago"


def _recent_updates(platform: str = "both", days: int = 7) -> str:
    now, said = time.time(), []
    window = days * 86400
    if platform in ("steam", "both"):
        steam = steam_folder()
        if not steam:
            said.append("Steam isn't installed")
        else:
            games = steam_games(steam)
            fresh = sorted(((g["updated"], g["name"]) for g in games if g["updated"] and now - g["updated"] < window),
                           reverse=True)
            waiting = [g["name"] for g in games if g["state"] & 2 or _in_progress(g["state"])]
            said.append("Steam updated: " + "; ".join(f"{n} ({_ago(t, now)})" for t, n in fresh[:10]) if fresh
                        else f"Steam: nothing updated in the last {days} days")
            if waiting:
                said.append("Waiting to update: " + ", ".join(waiting[:10]))
    if platform in ("epic", "both"):
        changed = sorted((g for g in epic_games() if now - g["changed"] < window), key=lambda g: -g["changed"])
        if changed:
            said.append("Epic games changed lately: " + ", ".join(g["name"] for g in changed[:8]))
    return ". ".join(said) + "." if said else "No game platforms found."


def _steam_window():
    try:
        import pygetwindow as gw
        from actions import winutil
        mine = {h for h, _t in winutil.windows_of(["steam", "steamwebhelper"])}
        return next((w for w in gw.getAllWindows() if w._hWnd in mine and w.width > 200), None)
    except Exception:
        return None


def _pick_first_profile():
    w = _steam_window()
    if not w:
        return
    try:
        import numpy as np
        import pyautogui
        from actions import winutil
        if winutil.foreground() != w._hWnd:
            return
        pic = np.asarray(pyautogui.screenshot(region=(w.left, w.top, w.width, w.height)))[:, :, :3].astype(int)
        h, wd = pic.shape[:2]
        small = w.width < 900 and w.height < 700
        bright_top = int(((pic[: h // 3] > 200).all(axis=2)).sum())
        if not small and bright_top <= 100:
            return
        y0, y1, x0, x1 = h // 3, h * 3 // 4, wd // 5, wd * 4 // 5
        mid = pic[y0:y1, x0:x1]
        colourful = (mid.max(axis=2) > 60) & (mid.max(axis=2) - mid.min(axis=2) > 40)
        if not colourful.any():
            pyautogui.click(w.left + w.width // 3, w.top + w.height // 2)
            return
        cols = np.flatnonzero(colourful.any(axis=0))
        rows = np.flatnonzero(colourful.any(axis=1))
        first = cols[cols < cols[0] + min(90, mid.shape[1] // 4)]
        pyautogui.click(w.left + x0 + int(first.mean()), w.top + y0 + int(rows.mean()))
    except Exception as e:
        print(f"[Games] couldn't check Steam's profile picker ({e})")


def _start_steam(steam: Path) -> bool:
    if _running("steam.exe"):
        return True
    exe = steam / "steam.exe"
    if not exe.exists():
        return False
    subprocess.Popen([str(exe)])
    for _ in range(20):
        time.sleep(1)
        if _running("steam.exe"):
            time.sleep(4)
            _pick_first_profile()
            time.sleep(2)
            return True
    return False


def _steam_link(steam: Path, link: str):
    subprocess.Popen([str(steam / "steam.exe"), link])


def _names(items: list, most: int = 3) -> str:
    more = f" and {len(items) - most} more" if len(items) > most else ""
    return ", ".join(items[:most]) + more


def update_steam(steam: Path, game: str | None = None) -> str:
    if not _start_steam(steam):
        return "Steam wouldn't start."
    games = steam_games(steam)
    if not games:
        return "There are no Steam games installed."
    if game:
        games = [g for g in games if game.lower() in g["name"].lower()]
        if not games:
            return f"Game '{game}' not found. Installed: {_names([g['name'] for g in steam_games(steam)], 5)}..."
    started, busy, fine, failed = [], [], [], []
    for g in games:
        if _done(g["state"]):
            fine.append(g["name"])
        elif _downloading(g["state"]):
            busy.append(g["name"])
        else:
            try:
                _steam_link(steam, f"steam://update/{g['id']}")
                started.append(g["name"])
                time.sleep(0.3)
            except Exception as e:
                failed.append(f"{g['name']}: {e}")
    said = []
    if started:
        said.append(f"Update started for: {_names(started)}.")
    if busy:
        said.append(f"Already updating: {', '.join(busy)}.")
    if fine:
        said.append(f"{fine[0]} is already up to date." if game else f"{len(fine)} game(s) already up to date.")
    if failed:
        said.append(f"Errors: {'; '.join(failed)}.")
    return " ".join(said) or "No games to update."


def find_store_id(game: str, steam: Path | None = None):
    low = game.lower().strip()
    tight = re.sub(r"[^a-z0-9]", "", low)
    for g in steam_games(steam) if steam else []:
        if low in g["name"].lower():
            return str(g["id"]), g["name"]
    for proper, (gid, *aliases) in STORE_IDS.items():
        if tight and tight in [re.sub(r"[^a-z0-9]", "", a) for a in aliases]:
            return gid, proper
    try:
        import requests
        found = requests.get("https://store.steampowered.com/api/storesearch/", timeout=6,
                             params={"term": game, "l": "english", "cc": "US"},
                             headers={"User-Agent": "Mozilla/5.0"}).json().get("items") or []
        if found:
            return str(found[0]["id"]), found[0]["name"]
    except Exception as e:
        print(f"[Games] Steam store search failed ({e})")
    return None, None


def _roomiest_drive():
    best = None
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if os.path.exists(root):
            try:
                free = shutil.disk_usage(root).free / 1024 ** 3
            except OSError:
                continue
            if free > 0 and (best is None or free > best[1]):
                best = (letter, free)
    return best


def _press_install(game: str) -> str:
    drive = _roomiest_drive()
    if not drive:
        return f"Install dialog opened for '{game}'. Could not detect drives."
    letter = drive[0]
    try:
        from pywinauto import Application, findwindows
        from actions import winutil
        box = None
        for _ in range(40):
            time.sleep(0.5)
            mine = {h for h, _t in winutil.windows_of(["steam", "steamwebhelper"])}
            for hwnd in findwindows.find_windows(title_re=r"(?i)(install|steam)", visible_only=True):
                if hwnd not in mine:
                    continue
                try:
                    win = Application(backend="uia").connect(handle=hwnd).window(handle=hwnd)
                    r = win.rectangle()
                    words = " ".join(c.window_text() for c in win.descendants() if c.window_text()).upper()
                    if r.width() > 300 and r.height() > 200 and ("INSTALL" in words or re.search(r"\b[C-F]:", words)):
                        box = win
                        break
                except Exception:
                    continue
            if box:
                break
        if not box:
            raise RuntimeError("Steam's install window didn't appear")
        box.set_focus()
        time.sleep(0.4)
        chose = False
        for kind in ("ListItem", "RadioButton", None):
            for c in (box.descendants(control_type=kind) if kind else box.descendants()):
                t = c.window_text().upper()
                if f"{letter}:" in t and len(t) < 80:
                    c.click_input()
                    chose = True
                    break
            if chose:
                break
        pressed = False
        for b in box.descendants(control_type="Button"):
            if re.search(r"\b(install|next|ok)\b", b.window_text().lower()):
                b.click_input()
                pressed = True
                break
        if pressed:
            return f"{'Selected ' + letter + ': and' if chose else 'Default drive used, but'} clicked Install for '{game}'."
        return f"Please click Install manually in Steam for '{game}'."
    except Exception as e:
        print(f"[Games] couldn't press Install ({e})")
        return f"Please select '{letter}:' and click Install in Steam for '{game}'."


def install_steam(steam: Path, game: str | None = None, store_id: str | None = None) -> str:
    if not game and not store_id:
        return "Which game should I install?"
    if not _start_steam(steam):
        return "Steam wouldn't start."
    have = steam_games(steam)
    mine = next((g for g in have if (store_id and g["id"] == str(store_id)) or
                 (not store_id and game and game.lower() in g["name"].lower())), None)
    if mine:
        if _done(mine["state"]):
            return f"'{mine['name']}' is already installed and up to date."
        if _downloading(mine["state"]):
            return f"'{mine['name']}' is currently downloading or updating."
        if mine["state"] & _UNFINISHED:
            _steam_link(steam, f"steam://update/{mine['id']}")
            return f"'{mine['name']}' has a pending update. Update started."
        return f"'{mine['name']}' is already installed."
    if not store_id and game.lower().strip() in NOT_ON_STEAM:
        return f"{game} isn't on Steam: {NOT_ON_STEAM[game.lower().strip()]}."
    if not store_id:
        store_id, proper = find_store_id(game, steam)
        if not store_id:
            return f"I couldn't find '{game}' on Steam. Its store number (AppID) would do it."
        game = proper or game
    try:
        _steam_link(steam, f"steam://install/{store_id}")
        threading.Thread(target=_press_install, args=(game or str(store_id),), daemon=True,
                         name="steam-install").start()
        return f"Install started for '{game}'. Steam will open the download dialog."
    except Exception as e:
        return f"I couldn't start the install: {e}"


def steam_downloads(steam: Path) -> str:
    games = steam_games(steam)
    now = [g["name"] for g in games if _downloading(g["state"])]
    held = [g["name"] for g in games if g["state"] & _PAUSED]
    later = [g["name"] for g in games if not _done(g["state"]) and not _in_progress(g["state"])]
    said = []
    if now:
        said.append(f"Downloading: {', '.join(now)}.")
    if held:
        said.append(f"Paused: {', '.join(held)}.")
    if later:
        said.append(f"Pending updates: {_names(later, 5)}.")
    return " ".join(said) or "No active downloads or pending updates."


def _shut_down_when_done(steam: Path, speak=None, every: int = 30, give_up_hours: int = 12):
    seen = {}
    for _ in range(24):
        time.sleep(5)
        busy = {g["id"]: g["name"] for g in steam_games(steam) if _in_progress(g["state"])}
        if busy:
            seen.update(busy)
            if speak:
                speak(f"Download started for {', '.join(busy.values())}. I'll shut down when done.")
            break
    else:
        if speak:
            speak("No download started, so I won't shut the PC down.")
        return
    end, quiet = time.time() + give_up_hours * 3600, 0
    while time.time() < end:
        time.sleep(every)
        games = {g["id"]: g for g in steam_games(steam)}
        busy = {i: g["name"] for i, g in games.items() if _in_progress(g["state"])}
        seen.update(busy)
        quiet = 0 if busy else quiet + 1
        if quiet >= 3:
            stopped = [n for i, n in seen.items() if i not in games or not _done(games[i]["state"])]
            if stopped:
                if speak:
                    speak(f"{_names(stopped)} didn't finish downloading, so I'm leaving the PC on.")
                return
            if speak:
                speak("Download complete. Shutting down now.")
            time.sleep(5)
            subprocess.run(["shutdown", "/s", "/t", "10"], creationflags=_HIDDEN)
            return
    if speak:
        speak("Download taking too long. Cancelling auto-shutdown.")


def _watch(steam: Path, speak):
    threading.Thread(target=_shut_down_when_done, kwargs={"steam": steam, "speak": speak}, daemon=True,
                     name="steam-shutdown-watch").start()


def update_epic(folder: Path, game: str | None = None) -> str:
    exe = folder / "EpicGamesLauncher.exe"
    if not exe.exists():
        return "The Epic Games Launcher isn't installed."
    games = epic_games()
    try:
        if game:
            hit = next((g for g in games if game.lower() in g["name"].lower()), None)
            if not hit:
                return f"'{game}' not found in Epic."
            subprocess.Popen([str(exe)])
            return (f"Opened the Epic Games Launcher. If '{hit['name']}' has an update, it's in the Library there; "
                    f"I can't start it from here.")
        subprocess.Popen([str(exe)])
        return f"Opened the Epic Games Launcher; it checks your {len(games)} game(s) for updates itself."
    except Exception as e:
        return f"Epic didn't respond: {e}"


def _schtasks(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, creationflags=_HIDDEN)


def schedule_daily(hour: int = 3, minute: int = 0) -> str:
    _schtasks("/Delete", "/TN", TASK_NAME, "/F")
    run = f'"{sys.executable}" "{Path(__file__).resolve()}" --scheduled'
    last = _schtasks("/Create", "/TN", TASK_NAME, "/TR", run, "/SC", "DAILY", "/ST", f"{hour:02d}:{minute:02d}", "/F")
    if last.returncode == 0:
        return f"Games will update every day at {hour:02d}:{minute:02d}."
    return f"Scheduling failed: {(last.stderr or '').strip()}"


def cancel_daily() -> str:
    return "Scheduled update cancelled." if _schtasks("/Delete", "/TN", TASK_NAME, "/F").returncode == 0 \
        else "No scheduled update found."


def daily_status() -> str:
    got = _schtasks("/Query", "/TN", TASK_NAME, "/FO", "LIST")
    if got.returncode != 0:
        return "There's no daily game update set up."
    nxt = next((ln.strip() for ln in got.stdout.splitlines() if "Next Run" in ln), "")
    return f"Game update scheduled. {nxt}" if nxt else "Game update is scheduled."


def _listing(platform: str) -> str:
    said = []
    if platform in ("steam", "both"):
        steam = steam_folder()
        if not steam:
            said.append("Steam: Not installed.")
        else:
            names = [g["name"] for g in steam_games(steam)]
            said.append(f"Steam ({len(names)} games): {_names(names, 8)}." if names else "Steam: No games found.")
    if platform in ("epic", "both"):
        names = [g["name"] for g in epic_games()]
        said.append(f"Epic ({len(names)} games): {_names(names, 8)}." if names else "Epic: No games found.")
    return " | ".join(said) or "No platforms found."


def game_updater(parameters: dict, player=None, speak=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "update").strip().lower()
    platform = str(p.get("platform") or "both").strip().lower()
    game = str(p.get("game_name") or "").strip() or None
    store_id = str(p.get("app_id") or "").strip() or None
    shut_down = str(p.get("shutdown_when_done") or "").lower() == "true"

    if action == "schedule":
        return schedule_daily(int(p.get("hour", 3)), int(p.get("minute", 0)))
    if action == "cancel_schedule":
        return cancel_daily()
    if action == "schedule_status":
        return daily_status()
    if action in ("recent", "recent_updates", "what_updated", "updates"):
        return _recent_updates(platform)
    if action == "list":
        return _listing(platform)
    if action == "download_status":
        said = []
        if platform in ("steam", "both"):
            steam = steam_folder()
            said.append(steam_downloads(steam) if steam else "Steam: Not installed.")
        if platform in ("epic", "both"):
            said.append("Epic download status not available directly.")
        return " ".join(said)
    if action not in ("install", "update"):
        return f"I don't know the games action '{action}'."

    said = []
    if game and platform == "both":
        steam = steam_folder()
        on_steam = bool(steam) and any(game.lower() in g["name"].lower() for g in steam_games(steam))
        if not on_steam and (any(game.lower() in g["name"].lower() for g in epic_games()) or
                             (game.lower() == "fortnite" and epic_folder())):
            platform = "epic"
    if platform in ("steam", "both"):
        steam = steam_folder()
        if not steam:
            said.append("Steam: Not installed.")
        elif game and not any(game.lower() in g["name"].lower() for g in steam_games(steam)):
            msg = install_steam(steam, game, store_id)
            if shut_down and "started" in msg:
                _watch(steam, speak)
                msg += " I'll shut the PC down when it finishes."
            if player:
                player.write_log(f"[Games] {msg[:100]}")
            if speak:
                speak(msg)
            return msg
        else:
            if game or action == "update":
                said.append(f"Steam: {update_steam(steam, game)}")
            else:
                said.append("Steam: Which game should I install?")
            if shut_down:
                _watch(steam, speak)
                said.append("I'll shut the PC down when it finishes.")
    if platform in ("epic", "both"):
        epic = epic_folder()
        said.append(f"Epic: {update_epic(epic, game)}" if epic else "Epic: Not installed.")
    out = " | ".join(said) or "Nothing to do."
    if player:
        player.write_log(f"[Games] {out[:100]}")
    if speak:
        speak(out)
    return out


if __name__ == "__main__" and "--scheduled" in sys.argv:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    print(f"[Games] scheduled run at {datetime.now():%H:%M}: {game_updater({'action': 'update', 'platform': 'both'})}")
