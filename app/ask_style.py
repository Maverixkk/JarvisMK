import json
from pathlib import Path

CFG = Path(__file__).resolve().parent / "config" / "api_keys.json"

LOUD, POPUP = "ask_out_loud", "ask_popup"
NAMES = {LOUD: "Ask questions out loud", POPUP: "Ask questions with pop-ups"}
NEED_ONE = "Not changed: he needs one way to ask you things. Turn the other one on first."


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _on(key: str) -> bool:
    return _cfg().get(key, True) is not False


def loud() -> bool:
    return _on(LOUD) or not _on(POPUP)


def popup() -> bool:
    return _on(POPUP)


def _set(key: str, on: bool) -> str:
    other = POPUP if key == LOUD else LOUD
    if not on and not _on(other):
        return NEED_ONE
    d = json.loads(CFG.read_text(encoding="utf-8"))
    d[key] = bool(on)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    return f"{NAMES[key]}: {'on' if on else 'off'}."


def set_loud(on: bool) -> str:
    return _set(LOUD, on)


def set_popup(on: bool) -> str:
    return _set(POPUP, on)
