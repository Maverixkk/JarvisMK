"""Colours for the Memory screen: "original" (each interest its own colour) or "jarvis" (everything in techy
blues and cyans, like the rest of his HUD). Switched with the small ◐ button on the Memory screen; the choice is
kept in config/memory_colours.txt.

The Jarvis palette keeps every colour DIFFERENT from its neighbours — it squeezes the whole rainbow into the
cyan → blue band (red ends up mid-blue, green ends up deep blue, blue ends up cyan), so groups stay tellable apart.
"""
import colorsys
from pathlib import Path

_FILE = Path(__file__).resolve().parent / "config" / "memory_colours.txt"
THEMES = ("original", "jarvis")
_state = {"name": None, "version": 0}
_cache: dict = {}


def name() -> str:
    # Nov 17 (owner): "make the blue the auto default color and turn the ability to switch off and remove the button".
    # Always Jarvis blue now; the old choice file is ignored.
    return "jarvis"


def version() -> int:
    """Goes up every time the theme changes, so views know to redraw their cached pictures."""
    return _state["version"]


def toggle() -> str:
    return name()                                     # (switching was taken out, Nov 17)


def tint(rgb):
    """The colour to actually draw with, in the current theme."""
    if name() == "original":
        return tuple(rgb)
    rgb = tuple(int(c) for c in rgb)
    out = _cache.get(rgb)
    if out is None:
        h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        if s < 0.18:                                  # whites / greys: icy white with a hint of blue
            h2, s2, v2 = 0.54, 0.12, max(v, 0.9)
        else:
            h2 = 0.50 + 0.15 * ((h - 0.5) % 1.0)      # whole rainbow -> cyan (0.50) .. blue (0.65)
            s2 = 0.45 + 0.45 * s
            v2 = max(v, 0.85)
        r, g, b = colorsys.hsv_to_rgb(h2, s2, v2)
        out = _cache[rgb] = (int(r * 255), int(g * 255), int(b * 255))
    return out
