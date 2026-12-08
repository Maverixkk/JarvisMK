"""WHICH LOOK (Nov 15): the small windows (Connect accounts, Your Jarvis, Experimental, the Control Center circle, the
tray icon) follow tray -> Window style:
  new   -> the new look: warm graphite, one amber accent (amber = on / live), red for errors. No glows.
  nov3  -> the previous look: navy and cyan, the way these windows looked before.
Read once when a window is made; switching the look needs a restart anyway (the tray says so)."""
import json
from pathlib import Path

CFG = Path(__file__).resolve().parent / "config" / "api_keys.json"

NEW = {"bg": "#161615", "surf": "#1f1f1d", "surf2": "#282826", "line": "#2e2e2b", "edge": "#3a3a36",
       "text": "#e9e7e2", "dim": "#a3a098", "faint": "#6f6d67", "acc": "#6a98d6", "ok": "#6a98d6", "bad": "#e0675c",
       "on_acc": "#161615"}
OLD = {"bg": "#0b0f14", "surf": "#111821", "surf2": "#1f2a36", "line": "#1f2a36", "edge": "#223040",
       "text": "#e6edf3", "dim": "#8b98a5", "faint": "#56616d", "acc": "#4fd1ff", "ok": "#4ade80", "bad": "#f87171",
       "on_acc": "#04121c"}


# b372: the Classic main window's own colours (ui_mk_nov3: navy, glowing cyan, mint for "on"). The pieces shown inside
# the main window (chat cards, the typing bar's buttons, Memory, Train voice, What's New, the tour...) use these
# when Window style is Classic, in place of their graphite ones.
CLASSIC = {"bg": "#070b10", "surf": "#0d131a", "surf2": "#111a23", "line": "#1b2633", "edge": "#243447",
           "hover": "#16222e", "text": "#e6edf3", "mid": "#c3ccd5", "dim": "#8b98a5", "faint": "#56616d",
           "acc": "#4fd1ff", "acc_hi": "#8be1ff", "live": "#4fd1ff", "mint": "#3dffb0", "red": "#ff5d6c",
           "on_acc": "#04121c"}


def style() -> str:
    try:
        st = json.loads(CFG.read_text(encoding="utf-8")).get("window_style")
    except Exception:
        st = None
    return "nov3" if st == "nov3" else "new"


def is_new() -> bool:
    return style() == "new"


def colors() -> dict:
    return dict(NEW if is_new() else OLD)
