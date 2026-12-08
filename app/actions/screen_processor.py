"""Pictures of the screen or the webcam for the AI to look at (rewritten from scratch Nov 22 for the public release
plan: none of the original Mark XXXV code is left in this file). Windows only, like the rest of Jarvis.

screen_process(parameters) -> {"text", "image_b64", "media_type"} (one screen or the webcam) or
{"text", "images": [...]} (every screen, left to right), or a sentence when no picture could be taken.
Jarvis's own windows are left out of the picture (hide_self); nothing is taken while the PC is locked.
"""
from __future__ import annotations

import base64
import contextlib
import ctypes
import io
import json
from pathlib import Path

import mss
import mss.tools

try:
    from PIL import Image
except ImportError:                                    # pragma: no cover
    Image = None

CONFIG = Path(__file__).resolve().parent.parent / "config" / "api_keys.json"
MAX_SIZE = (1280, 800)                                  # one screen or the webcam
QUALITY = 70
_NOTHING_TO_SEE = ("the PC is locked or the display is asleep, so there's nothing to see. Say exactly that — don't "
                   "guess what's open.")


def _setting(key):
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8")).get(key)
    except Exception:
        return None


def _jpeg(img, size, quality: int) -> bytes:
    img.thumbnail(list(size), Image.BILINEAR)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=False)
    return buf.getvalue()


def _pick_monitor(monitors: list, which: str = "") -> dict:
    """Which screen to look at. Default: your MAIN screen = the middle one when you have three
    (left-to-right), otherwise Windows' primary screen. 'left' / 'right' / 'middle' / 'all' / a number also work.
    Change the default in config/api_keys.json: "screen_monitor": "middle" | "primary" | "left" | "right" | 1-3."""
    screens = monitors[1:] or monitors
    by_x = sorted(screens, key=lambda m: m["left"])
    which = (which or str(_setting("screen_monitor") or "")).lower().strip()
    if which == "all":
        return monitors[0]
    if which == "left":
        return by_x[0]
    if which == "right":
        return by_x[-1]
    if which.isdigit() and 1 <= int(which) <= len(by_x):
        return by_x[int(which) - 1]
    primary = next((m for m in screens if m["left"] == 0 and m["top"] == 0), by_x[0])
    if which == "primary":
        return primary
    if which in ("middle", "main", "center", "centre", "") and len(by_x) >= 3:
        return by_x[len(by_x) // 2]
    return primary


def _hidden():
    """Jarvis's own windows left out of the picture while it's taken (hide_self). Never stops a picture."""
    try:
        import hide_self
        return hide_self.hidden()
    except Exception:
        return contextlib.nullcontext()


def _not_locked():
    try:
        import session_guard
        locked = session_guard.is_locked()
    except Exception:
        return
    if locked:
        raise RuntimeError("the PC is locked")


def _capture_screenshot(which: str = "") -> bytes:
    _not_locked()
    with _hidden(), mss.mss() as sct:                    # (Nov 21: his own windows left out, see hide_self)
        shot = sct.grab(_pick_monitor(sct.monitors, which))
        png = mss.tools.to_png(shot.rgb, shot.size)
    return _jpeg(Image.open(io.BytesIO(png)), MAX_SIZE, QUALITY) if Image else png


def _capture_each_screen() -> list:
    """Every screen as its own picture, left to right (Nov 16, co-work mode: one picture of three screens side by
    side shrinks code and small text until it can't be read). Up to 1568 px each — the most Claude takes in."""
    _not_locked()
    front = None                                     # the screen with the window in front: full size, others smaller
    try:                                             # (Nov 16, owner: "Yes, smaller side screens" — about half the cost)
        from actions import direct_control as _dc
        mons = _dc.monitors()
        i = _dc._screen_of(ctypes.windll.user32.GetForegroundWindow(), mons)
        if i is not None:
            front = mons[i]["rect"][:2]
    except Exception:
        pass
    pictures = []
    with _hidden(), mss.mss() as sct:                    # (Nov 21: his own windows left out, see hide_self)
        screens = sorted(sct.monitors[1:] or sct.monitors, key=lambda m: m["left"])
        n = len(screens)
        names = (["left", "middle", "right"] if n == 3 else ["left", "right"] if n == 2 else
                 ["main"] if n == 1 else [f"screen {i + 1} from the left" for i in range(n)])
        for name, mon in zip(names, screens):
            shot = sct.grab(mon)
            if Image is None:
                pictures.append((name, mss.tools.to_png(shot.rgb, shot.size)))
                continue
            big = n == 1 or front is None or (mon["left"], mon["top"]) == tuple(front)
            pictures.append((name, _jpeg(Image.frombytes("RGB", shot.size, shot.rgb),
                                         (1568, 1568) if big else (1000, 1000), 80)))
    return pictures


# ── the webcam ────────────────────────────────────────────────────────────────────────────────────────────────
def _frame(cv2, index: int, warmup: int):
    cam = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    try:
        if not cam.isOpened():
            return None
        for _ in range(warmup):                          # (the first frames are often black while it adjusts)
            cam.read()
        ok, frame = cam.read()
        return frame if ok else None
    finally:
        cam.release()


def _camera_index(cv2) -> int:
    """The webcam to use: "camera_index" in the settings, or the first one that gives a real picture (saved)."""
    saved = _setting("camera_index")
    if saved is not None:
        try:
            return int(saved)
        except (TypeError, ValueError):
            pass
    print("[Camera] no webcam chosen yet; looking for one...")
    found = 0
    for index in range(6):
        frame = _frame(cv2, index, 5)
        if frame is not None and frame.mean() > 5:       # (a black picture is a camera that isn't really there)
            found = index
            print(f"[Camera] using webcam {index}")
            break
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
        cfg["camera_index"] = found
        CONFIG.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
    except Exception as e:
        print(f"[Camera] couldn't save which webcam to use: {e}")
    return found


def _capture_camera() -> bytes:
    try:                                                 # Dec 4: live camera mode already holds the webcam open
        import live_camera
        held = live_camera.latest_jpeg(MAX_SIZE)
        if held:
            return held
    except Exception:
        pass
    import cv2
    index = _camera_index(cv2)
    frame = _frame(cv2, index, 10)
    if frame is None:
        raise RuntimeError(f"webcam {index} wouldn't give a picture")
    if Image is not None:
        return _jpeg(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), MAX_SIZE, QUALITY)
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])[1].tobytes()


def _why_not(what: str, e: Exception) -> str:
    low = str(e).lower()
    if "bitblt" in low or "locked" in low:
        return f"Could not capture the {what}: {_NOTHING_TO_SEE}"
    return f"Could not capture the {what}: {e}"


def _show_seen(pictures: list, what: str) -> bool:
    """b361: what he saw goes on the chat's work line as a thumbnail you can click (in memory only). True = shown,
    so the old faint "Captured screen" line isn't needed."""
    try:
        import jarvis_modes
        return bool(jarvis_modes.saw(pictures, what))
    except Exception as e:
        print(f"[Vision] thumbnail: {e}")
        return False


def screen_process(parameters: dict, response=None, player=None, session_memory=None):
    """Take the picture; the main AI looks at it."""
    p = parameters or {}
    question = str(p.get("text") or p.get("user_text") or "").strip() or "What do you see?"
    angle = str(p.get("angle") or "screen").lower().strip()
    which = str(p.get("monitor") or "").lower().strip()
    if angle != "camera" and not which:
        try:
            import cowork
            if cowork.active():
                which = "all"                            # (co-work mode: every screen — the owner's choice, Nov 16)
        except Exception:
            pass
    kind = "image/jpeg" if Image is not None else "image/png"
    if angle != "camera" and which in ("all", "every", "both", "all screens", "everything"):
        try:
            shots = _capture_each_screen()
        except Exception as e:
            return _why_not("screens", e)
        if not _show_seen([b for _n, b in shots], "screen") and player:     # (b361: thumbnails in the chat)
            player.write_log(f"[Vision] Captured {len(shots)} screen{'s' if len(shots) != 1 else ''}")
        return {"text": f"[Pictures of each of the user's {len(shots)} screens, left to right, taken just now so you "
                        f"can answer.] Their question: {question}",
                "images": [{"label": f"The {name} screen:", "b64": base64.b64encode(b).decode("utf-8"),
                            "media_type": kind} for name, b in shots]}
    try:
        if angle == "camera":
            picture, kind = _capture_camera(), "image/jpeg"
        else:
            picture = _capture_screenshot(str(p.get("monitor") or ""))
    except Exception as e:
        return _why_not(angle, e)
    if not _show_seen([picture], angle) and player:                   # (b361: a thumbnail in the chat)
        player.write_log(f"[Vision] Captured {angle}")
    return {"text": f"[Image of the user's {'main screen' if angle == 'screen' else 'webcam'}, taken just now so you "
                    f"can answer.] Their question: {question}",
            "image_b64": base64.b64encode(picture).decode("utf-8"), "media_type": kind}

