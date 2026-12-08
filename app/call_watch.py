"""ON A CALL? (Nov 23, owner: "when he detects your on call make him quieter")

Windows keeps track of which apps are using the microphone right now (Settings > Privacy > Microphone shows the
same list). If another app has the mic open (Discord in a voice channel, Zoom, Teams, a browser on Meet...), he
counts you as on a call and speaks at CALL_GAIN of his normal volume until it ends.

Left out: Jarvis himself (any Python), and tools that keep the mic open all the time (OBS, NVIDIA Broadcast,
Voicemeeter, SteelSeries Sonar, Elgato Wave Link, MOTIV Mix), since they'd make him quiet forever.
Checked at most every 3 seconds; anything going wrong = "not on a call" (normal volume).
"""
import threading
import time

CALL_GAIN = 0.45                      # about 7 dB quieter
_IGNORE = ("python", "obs64", "obs32", "\\obs.exe", "nvidia broadcast", "nvidia rtx voice", "voicemeeter",
           "sonar", "wavelink", "wave link", "motiv", "audiorelay", "jarvismk")
_cache = [0.0, ""]                    # checked at, the app using the mic ("" = none)
_lock = threading.Lock()
_said = [""]


def _scan() -> str:
    import winreg
    root = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    found = []

    def walk(path):
        try:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            return
        with k:
            i = 0
            while True:
                try:
                    name = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                if name == "NonPackaged":
                    walk(path + "\\" + name)
                    continue
                try:
                    with winreg.OpenKey(k, name) as sub:
                        start = winreg.QueryValueEx(sub, "LastUsedTimeStart")[0]
                        stop = winreg.QueryValueEx(sub, "LastUsedTimeStop")[0]
                except OSError:
                    continue
                if start and not stop:                 # open right now
                    found.append(name)
    walk(root)
    for name in found:
        low = name.lower().replace("#", "\\")
        if any(x in low for x in _IGNORE):
            continue
        return name.replace("#", "\\").rsplit("\\", 1)[-1]
    return ""


def on_call() -> str:
    """The app that has the mic open ('Discord.exe'), or '' when you're not on a call."""
    now = time.time()
    with _lock:
        if now - _cache[0] < 3:
            return _cache[1]
        try:
            app = _scan()
        except Exception:
            app = ""
        _cache[0], _cache[1] = now, app
    if app != _said[0]:
        print(f"[Voice] 📞 {'on a call (' + app + '): speaking quieter' if app else 'call over: normal volume'}")
        _said[0] = app
    return app


def gain() -> float:
    return CALL_GAIN if on_call() else 1.0
