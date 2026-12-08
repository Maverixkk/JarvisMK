"""WHAT'S PLAYING, in any app (Nov 9) — YouTube or YouTube Music in Opera, a video in VLC or the Media Player,
anything that shows in Windows' own media controls (the box above the volume slider).

"what's playing" (when Spotify isn't playing), "what video is this", "what's playing in my browser",
"pause the video", "skip this one on YouTube Music". Spotify itself is left to the Spotify tool, exactly as before.

Uses Windows' media sessions through PowerShell, so nothing extra has to be installed.
"""
import base64
import json
import re
import subprocess

_PS = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $null = $task.Wait(5000); $task.Result }
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$cur = $mgr.GetCurrentSession()
$want = '__ACTION__'; $who = '__APP__'
$out = @()
foreach ($s in $mgr.GetSessions()) { try {
  $p = Await ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
  $i = $s.GetPlaybackInfo(); $t = $s.GetTimelineProperties()
  $row = [ordered]@{ app = $s.SourceAppUserModelId; title = $p.Title; artist = $p.Artist; album = $p.AlbumTitle;
    status = [string]$i.PlaybackStatus; pos = [int]$t.Position.TotalSeconds; end = [int]$t.EndTime.TotalSeconds;
    current = ($cur -ne $null -and $s.SourceAppUserModelId -eq $cur.SourceAppUserModelId); done = $false }
  if ($want -ne 'status' -and $who -ne '' -and $s.SourceAppUserModelId -eq $who) {
    $op = switch ($want) { 'pause' { $s.TryPauseAsync() } 'play' { $s.TryPlayAsync() } 'next' { $s.TrySkipNextAsync() }
                           'previous' { $s.TrySkipPreviousAsync() } default { $null } }
    if ($op -ne $null) { $row.done = [bool](Await $op ([bool])) }
  }
  $out += [pscustomobject]$row
} catch { } }
$json = ConvertTo-Json -InputObject @($out) -Compress
[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($json))
"""


_ACTIONS = {"status", "pause", "play", "next", "previous"}


def _run(action: str = "status", aumid: str = "") -> list:
    if action not in _ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    script = _PS.replace("__ACTION__", action).replace("__APP__", aumid.replace("'", "''"))
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                       capture_output=True, text=True, encoding="ascii", errors="replace", timeout=20,
                       creationflags=0x08000000)
    out = (r.stdout or "").strip().splitlines()
    if not out:
        err = [l for l in (r.stderr or "").splitlines() if l.strip() and not l.startswith("#<")]
        why = re.sub(r"<[^>]+>", " ", err[-1] if err else "no answer from Windows")
        raise RuntimeError(re.sub(r"_x000D__x000A_|\s+", " ", why).strip()[:160])
    data = json.loads(base64.b64decode(out[-1]).decode("utf-8"))
    return data if isinstance(data, list) else [data]


def app_name(aumid: str) -> str:
    a = (aumid or "").lower()
    for key, name in (("spotify", "Spotify"), ("opera", "Opera GX"), ("chrome", "Chrome"), ("msedge", "Edge"),
                      ("edge", "Edge"), ("firefox", "Firefox"), ("308046b0af4a39cb", "Firefox"), ("brave", "Brave"),
                      ("vlc", "VLC"), ("zunevideo", "Media Player"), ("zunemusic", "Media Player"),
                      ("mediaplayer", "Media Player"), ("discord", "Discord"), ("youtube", "YouTube"),
                      ("applemusic", "Apple Music"), ("itunes", "iTunes"), ("tidal", "TIDAL"), ("amazon", "Amazon Music")):
        if key in a:
            return name
    tail = re.split(r"[\\!/]", aumid or "")[-1]
    return re.sub(r"\.exe$", "", tail, flags=re.I) or "an app"


def _mmss(s: int) -> str:
    s = max(0, int(s or 0))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _line(x: dict) -> str:
    what = x.get("title") or "something"
    by = f" by {x['artist']}" if x.get("artist") and x["artist"] not in what else ""
    when = f" ({_mmss(x['pos'])} of {_mmss(x['end'])})" if x.get("end") else ""
    state = "" if x.get("status") == "Playing" else f", {str(x.get('status', '')).lower()}"
    return f"{app_name(x['app'])}: {what}{by}{when}{state}"


def _pick(rows: list, app: str):
    want = (app or "").lower().strip()
    if want and want not in ("it", "this", "that", "the video", "video", "music"):
        aliases = {"youtube": ("opera", "chrome", "edge", "firefox", "brave", "youtube"), "browser": ("opera", "chrome",
                   "edge", "firefox", "brave", "308046b0af4a39cb"), "opera": ("opera",), "spotify": ("spotify",)}
        keys = next((v for k, v in aliases.items() if k in want), (want,))
        hits = [x for x in rows if any(k in (x["app"] or "").lower() for k in keys) or
                any(k in app_name(x["app"]).lower() for k in keys)]
        return hits[0] if hits else None
    playing = [x for x in rows if x.get("status") == "Playing"]
    return next((x for x in playing if x.get("current")), None) or (playing[0] if playing else None) or \
        next((x for x in rows if x.get("current")), None) or (rows[0] if rows else None)


def playing_not_spotify() -> list:
    """What's PLAYING right now in apps other than Spotify (for 'what's playing' — Spotify keeps its own way)."""
    try:
        return [x for x in _run() if x.get("status") == "Playing" and x.get("title")
                and "spotify" not in (x.get("app") or "").lower()]
    except Exception as e:
        print(f"[Media] {e}")
        return []


def media_now(action: str = "status", app: str = "", **_) -> str:
    act = (action or "status").lower().strip()
    act = {"resume": "play", "skip": "next", "back": "previous", "prev": "previous", "stop": "pause"}.get(act, act)
    if act not in _ACTIONS | {"list", "what"}:
        return "I can say what's playing, or pause, play, skip or go back in one app."
    try:
        rows = _run()
    except Exception as e:
        return f"I couldn't read what's playing: {e}"
    rows = [x for x in rows if x.get("title") or x.get("status") == "Playing"]
    if not rows:
        return "Nothing is playing anywhere right now."
    if act in ("status", "list", "what"):
        x = _pick(rows, app)
        if not x:
            return f"Nothing is playing in {app}. " + "Playing: " + "; ".join(_line(r) for r in rows) + "."
        others = [r for r in rows if r is not x and r.get("status") == "Playing"]
        return _line(x) + "." + ((" Also playing: " + "; ".join(_line(r) for r in others) + ".") if others else "")
    x = _pick(rows, app)
    if not x:
        return f"Nothing is playing in {app}."
    if "spotify" in (x["app"] or "").lower() and not (app or "").lower().startswith("spotify"):
        return "That's Spotify. Use the Spotify controls for it."  # (Spotify stays exactly as it was)
    try:
        after = _run(act, x["app"])
    except Exception as e:
        return f"Couldn't {act} {app_name(x['app'])}: {e}"
    ok = any(r.get("done") for r in after if r["app"] == x["app"])
    verb = {"pause": "Paused", "play": "Playing", "next": "Skipped", "previous": "Went back"}.get(act, act)
    return f"{verb}: {app_name(x['app'])}." if ok else f"{app_name(x['app'])} wouldn't {act}."


TOOLS = {"media_now": media_now}
DECLARATIONS = [{
    "name": "media_now",
    "description": ("What's playing in ANY app that shows in Windows' media controls: YouTube / YouTube Music in the "
                    "browser, VLC, Media Player… (title, artist/channel, time). action 'status' = 'what's playing', "
                    "'what video is this', 'what's on in my browser'; 'pause' | 'play' | 'next' | 'previous' to "
                    "control ONE app (app = 'youtube', 'browser', 'vlc'…). Spotify songs: use the spotify tool, not "
                    "this. To name a song from its sound, identify_song."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "status | pause | play | next | previous"},
        "app": {"type": "string", "description": "which app (optional): youtube, browser, opera, vlc…"}}},
}]
