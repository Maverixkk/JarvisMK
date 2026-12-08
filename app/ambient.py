"""Your smart lights (any connected brand that does colour) turn green while he's hearing you, then go straight back to how they were.

Turn it on by saying "react with the lights"; "stop the light show" turns it off. Each time he starts hearing
you, he first notes how your lights look right now (colour / white temperature / brightness), turns them green,
and puts them back exactly like that as soon as you've finished talking. Lights that are switched off are left
alone (he won't light up a dark room). Cloud-based lights (Govee, LIFX) are a little laggy, so the green can trail your voice by
up to a second. Config: lights_react (default off).
"""
import threading
import time

GREEN = (0, 255, 70)
RESTORE_AFTER = 0.8                  # stopped hearing you this long -> lights back to normal
MIN_INTERVAL = 1.2                   # seconds between light calls (the clouds are rate-limited)

_target = "LISTENING"
_target_at = 0.0
_enabled = False
_saved = []                          # [(dev, {power, brightness, colorRgb, colorTemperatureK})] before the green
_last_send_at = 0.0
_thread = None


def enabled() -> bool:
    return _enabled


def _lights():
    from actions import smart_home as sh
    return sh.color_lights()


def _read_state(dev) -> dict | None:
    from actions import smart_home as sh
    return sh.read_state(dev)


def _go_green() -> bool:
    """Remember how each light looks, then turn the ones that are on green. True if anything went green."""
    global _saved
    from actions import smart_home as sh
    saved = []
    for d in _lights():
        st = _read_state(d)
        if st is None:                                # couldn't read it: reuse what we knew last time, if any
            st = next((s for dd, s in _saved if dd.get("id") == d.get("id")), None)
        if not st or st.get("power") == 0:
            continue                                  # off (or unknown): leave it alone
        try:
            if sh.set_rgb(d, GREEN):
                saved.append((d, st))
        except Exception as e:
            print(f"[Ambient] green failed on {d.get('name')}: {e}")
    if saved:
        _saved = saved
    return bool(saved)


def _restore():
    from actions import smart_home as sh
    for dev, st in _saved:
        try:
            sh.restore(dev, st)
        except Exception as e:
            print(f"[Ambient] restore failed on {dev.get('name')}: {e}")


def set_state(state: str):
    """Called on every state change in main. Cheap — just records the target."""
    global _target, _target_at
    if _enabled and state != _target:
        _target, _target_at = state, time.time()


def _worker():
    global _last_send_at
    green = False
    while True:
        try:
            if not _enabled:
                if green:
                    _restore()
                    green = False
                time.sleep(0.5)
                continue
            now = time.time()
            hearing = _target == "RECORDING"
            if hearing and not green and now - _last_send_at >= MIN_INTERVAL:
                green = _go_green()
                _last_send_at = now
            elif not hearing and green and now - _target_at >= RESTORE_AFTER and now - _last_send_at >= MIN_INTERVAL:
                _restore()
                green = False
                _last_send_at = now
        except Exception as e:
            print(f"[Ambient] ⚠️ {e}")
        time.sleep(0.2)


def turn(on: bool) -> str:
    global _enabled
    if on:
        lights = _lights()
        if not lights:
            return "No colour lights are connected, sir — add yours in Connect accounts first."
        _enabled = True
        _set_flag(True)
        _ensure_thread()
        return "Your lights will go green while I'm listening, sir."
    _enabled = False                                  # the worker puts them back if they're green
    _set_flag(False)
    return "Lights back to normal, sir."


def _set_flag(on: bool):
    import json
    from pathlib import Path
    p = Path(__file__).resolve().parent / "config" / "api_keys.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data["lights_react"] = bool(on)
    try:
        p.write_text(json.dumps(data, indent=4), encoding="utf-8")
    except Exception:
        pass


def _ensure_thread():
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_worker, daemon=True, name="ambient")
        _thread.start()


def start():
    """Called at launch: switch on only if it was on last time."""
    global _enabled
    import json
    from pathlib import Path
    try:
        on = json.loads((Path(__file__).resolve().parent / "config" / "api_keys.json")
                        .read_text(encoding="utf-8")).get("lights_react", False)
    except Exception:
        on = False
    if on:
        _enabled = True
        _ensure_thread()
        print("[Ambient] lights go green while Jarvis is listening")
