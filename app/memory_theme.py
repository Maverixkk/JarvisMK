import colorsys
from pathlib import Path

_FILE = Path(__file__).resolve().parent / "config" / "memory_colours.txt"
THEMES = ("original", "jarvis")
_state = {"name": None, "version": 0}
_cache: dict = {}


def name() -> str:
    return "jarvis"


def version() -> int:
    return _state["version"]


def toggle() -> str:
    return name()


def tint(rgb):
    if name() == "original":
        return tuple(rgb)
    rgb = tuple(int(c) for c in rgb)
    out = _cache.get(rgb)
    if out is None:
        h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        if s < 0.18:
            h2, s2, v2 = 0.54, 0.12, max(v, 0.9)
        else:
            h2 = 0.50 + 0.15 * ((h - 0.5) % 1.0)
            s2 = 0.45 + 0.45 * s
            v2 = max(v, 0.85)
        r, g, b = colorsys.hsv_to_rgb(h2, s2, v2)
        out = _cache[rgb] = (int(r * 255), int(g * 255), int(b * 255))
    return out
