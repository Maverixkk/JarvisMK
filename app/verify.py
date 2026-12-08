"""CHECKING HIS OWN WORK (Nov 14, #1). The owner chose "check after he answers": nothing gets slower.

After he does something you asked for, he looks a few seconds later to see whether it REALLY happened, using
what's actually on the PC (running programs, windows, what Windows says is playing, the volume), not his own
"done". If it didn't:
  * harmless things (opening an app, setting the volume) get ONE more try, quietly;
  * if that still didn't work, or it's something he shouldn't redo by himself, he says so in one line
    ("Discord closed again right after it opened, sir.").
It never says anything when everything's fine. "What did you just do?" shows what each check found.

What's checked:
  open_app      the app is still running ~6 s later (catches apps that crash on start)
  close_app     it's still gone ~4 s later (catches apps that restart themselves)
  volume (set)  the volume really is that level
  spotify play  Windows says Spotify is playing (read only: Spotify itself isn't touched)
  media_now     the app is really playing / paused
  youtube_video a YouTube window is open
  roblox_game   Roblox is running ~25 s later
Everything else isn't checked (no reliable way to tell from the PC, or it already checks itself).
"""
import re
import threading
import time

SAY = [None]                         # set by main: notice(text, key=…)
RETRY = {"open_app", "volume"}       # harmless to do once more
_running = {}                        # (tool, target) -> start time  (no piling up the same check)


def _dc():
    from actions import direct_control as dc
    return dc


def _hints(app: str) -> list[str]:
    dc = _dc()
    key = (app or "").lower().strip()
    m = dc._best(key, dc._start_apps) if dc._start_apps else None
    hs = dc._PROC_HINTS.get(key) or dc._PROC_HINTS.get(m or "") or []
    return list(dict.fromkeys([dc._norm(h) for h in hs] + dc._tokens(app, m or "")))


def _running_app(app: str, windows: bool = True) -> bool | None:
    hs = _hints(app)
    if not hs:
        return None
    try:
        if _dc()._match_procs(hs):
            return True
    except Exception:
        return None
    if not windows:
        return False
    ts = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in _titles()]
    return any(h in t for h in hs for t in ts)             # (a launcher that handed over to a differently named program)


def _media(app_word: str):
    """Windows' own 'now playing' for an app: 'Playing' / 'Paused' / None (no session)."""
    try:
        import media_now
        rows = media_now._run()
    except Exception:
        return "?"
    for r in rows:
        if app_word in (r.get("app") or "").lower():
            return r.get("status")
    return None


def _titles() -> list[str]:
    try:
        import awareness
        return [w["title"] for w in awareness._windows()]
    except Exception:
        return []


# ── one check per kind: returns (ok: True / False / None = can't tell, what was found) ──────────────────────
def _check_open(args, result):
    app = args.get("app_name") or ""
    if not app or re.search(r"browser|there's no .* app|\.(?:com|net|org|io|gg|tv)\b|starting .* through", str(result), re.I):
        return None, ""                                # (a website, or a launcher game: it watches those itself)
    # b345: it never opened ("I couldn't find an app called…"), or it's a settings page / system tool (no process of
    # its own): "it closed right after starting" was a second, wrong failure line
    if re.match(r"\s*I (?:couldn't|could not|tried)", str(result)):
        return None, ""
    try:
        if _dc().system_page(app):
            return None, ""
    except Exception:
        pass
    time.sleep(6)
    try:
        if time.time() - _dc().FAILED_AT.get(app.lower().strip(), 0) < 120:
            return None, ""                            # (b345: the failure was already said once)
    except Exception:
        pass
    up = _running_app(app)
    return (None, "") if up is None else (up, "still running" if up else f"{app} isn't running")


def _check_close(args, result):
    """Nov 21: a game was still saving and quitting 4 seconds after the close, and he said it "opened itself
    again". Now: a copy started AFTER the close = it really reopened; the same copy still there = it's still closing,
    so wait (up to ~25 s); still there after that = it didn't close (a different line, not "reopened")."""
    app = args.get("app_name") or ""
    if not app or not str(result).lower().startswith("closed"):
        return None, ""
    hs = _hints(app)
    if not hs:
        return None, ""
    closed_at = float(args.get("_closed_at") or (time.time() - 3))
    try:
        dc = _dc()
        end = time.time() + 25
        time.sleep(4)
        while True:                                       # (watch the whole time: it can quit, then come back)
            if dc._match_procs(hs, since=closed_at + 1):     # (started after the close: a new copy)
                return False, f"{app} is running again (a new copy started after I closed it)"
            if time.time() > end:
                return (True, "stayed closed") if not dc._match_procs(hs) else \
                    (False, f"{app} is still running (it didn't close)")
            time.sleep(2)
    except Exception:
        return None, ""


def _check_volume(args, result):
    if str(args.get("action", "")).lower() != "set" or args.get("level") is None:
        return None, ""
    time.sleep(1)
    try:
        cur = round(_dc()._endpoint_volume().GetMasterVolumeLevelScalar() * 100)
    except Exception:
        return None, ""
    want = int(args["level"])
    return abs(cur - want) <= 2, f"{cur}%"


def _check_spotify(args, result):
    act = str(args.get("action", "")).lower()
    if not act.startswith("play") and act not in ("resume",):
        return None, ""
    if re.search(r"\b(?:phone|tv|speaker|device|on your [a-z]+)\b", str(result), re.I):
        return None, ""                                # (playing somewhere else: the PC can't see it)
    time.sleep(4)
    s1 = _media("spotify")
    if s1 in ("Playing", "?") or s1 is None:           # (no session = nothing to go on)
        return (None, "") if s1 != "Playing" else (True, "playing")
    time.sleep(3)
    s2 = _media("spotify")
    return (s2 == "Playing", "playing" if s2 == "Playing" else "Spotify isn't playing")


def _check_media(args, result):
    act = str(args.get("action", "")).lower()
    app = (args.get("app") or "").lower().split()[0] if args.get("app") else ""
    if act not in ("play", "pause", "resume", "stop") or not app or "spotify" in app:
        return None, ""
    time.sleep(2)
    s = _media(app)
    if s in (None, "?"):
        return None, ""
    want = "Playing" if act in ("play", "resume") else "Paused"
    return s == want, f"{app} is {s.lower()}"


def _check_youtube(args, result):
    if re.search(r"couldn'?t|no video|not found|which", str(result), re.I):
        return None, ""
    time.sleep(6)
    ts = _titles()
    if not ts:
        return None, ""
    ok = any("youtube" in t.lower() for t in ts)
    return ok, "a YouTube window is open" if ok else "no YouTube window is open"


def _check_roblox(args, result):
    if str(args.get("action", "launch")).lower() not in ("launch", "join", "play", "open") or \
            re.search(r"couldn'?t|not found|which", str(result), re.I):
        return None, ""
    # Nov 15: it only looked once, at 25 s — he'd launched the wrong game, closed it at once, and heard "Roblox
    # didn't start". Now: Roblox showing up at ANY point in those 25 s counts as started.
    for _ in range(13):
        time.sleep(2)
        try:
            if _dc()._match_procs(["robloxplayerbeta"]):
                return True, "Roblox started"
        except Exception:
            return None, ""
    return False, "Roblox isn't running"


CHECKS = {"open_app": _check_open, "close_app": _check_close, "volume": _check_volume, "spotify": _check_spotify,
          "media_now": _check_media, "youtube_video": _check_youtube, "roblox_game": _check_roblox}

_LINES = {"open_app": "{app} didn't stay open, sir — it closed right after starting.",
          "close_app": "{app} opened itself again after I closed it, sir.",
          "volume": "The volume didn't change, sir — it's at {found}.",
          "spotify": "Spotify isn't actually playing, sir.",
          "media_now": "That didn't take, sir: {found}.",
          "youtube_video": "The video didn't open, sir.",
          "roblox_game": "Roblox didn't start, sir."}


def _redo(tool, args):
    dc = _dc()
    if tool == "open_app":
        return dc.open_app(app_name=args.get("app_name", ""))
    if tool == "volume":
        return dc.TOOLS["volume"](**args) if "volume" in getattr(dc, "TOOLS", {}) else None


def _one(t: dict):
    tool, args = t["tool"], dict(t.get("args") or {})
    key = (tool, str(args.get("app_name") or args.get("app") or args.get("level") or ""))
    if time.time() - _running.get(key, 0) < 30:
        return
    _running[key] = time.time()
    if tool == "close_app" and t.get("at"):
        args["_closed_at"] = t["at"]                     # (when it was closed: new copy vs the old one still quitting)
    try:
        ok, found = CHECKS[tool](args, t.get("result", ""))
        if ok is None:
            return
        if ok:
            t["checked"] = f"checked: {found}"
            return
        print(f"[Verify] ✗ {tool}{ {k: v for k, v in args.items() if not k.startswith('_')} }: {found}")
        if tool in RETRY:
            try:
                _redo(tool, args)
                ok2, found2 = CHECKS[tool](args, "Opened" if tool == "open_app" else t.get("result", ""))
            except Exception as e:
                ok2, found2 = False, str(e)
            if ok2:
                t["checked"] = f"checked: didn't work the first time ({found}), worked on the second try"
                try:
                    import self_aware
                    self_aware.record(f"redid {tool} (it didn't work the first time)", found)
                except Exception:
                    pass
                print(f"[Verify] ✓ second try worked: {tool}")
                return
            found = found2 or found
        t["checked"] = f"NOT CONFIRMED: {found}"
        try:
            import self_aware
            self_aware.record(f"checked my own work: {tool} didn't work", found)
        except Exception:
            pass
        app = args.get("app_name") or args.get("app") or "It"
        line = _LINES[tool].format(app=app[:1].upper() + app[1:], found=found)
        if tool == "close_app" and "didn't close" in found:
            line = f"{app[:1].upper() + app[1:]} didn't actually close, sir. It's still running."
        if SAY[0]:
            import offers
            offers.say(SAY[0], line, "verify")
    except Exception as e:
        print(f"[Verify] ⚠ {tool}: {e}")
    finally:
        _running.pop(key, None)


def after(tools: list):
    """Called once a request is done (after he's answered). Checks run in the background."""
    todo = [t for t in tools or [] if t.get("tool") in CHECKS and not t.get("failed") and "checked" not in t]
    for t in todo[:4]:
        threading.Thread(target=_one, args=(t,), daemon=True, name=f"verify-{t['tool']}").start()
