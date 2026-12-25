from __future__ import annotations

import collections
import ctypes
import re
import threading
import time

IDLE_OFF = 10 * 60
FPS = 5
SEND_SIZE = (768, 768)
PREVIEW = (240, 135)
AGO = 2.0

_state = {"on": False, "paused": False, "since": 0.0, "last": 0.0, "error": ""}
_lock = threading.Lock()
_frames: collections.deque = collections.deque(maxlen=FPS * 4)
_preview = [None]
_listeners: list = []
_thread = [None]
_cam = [None]


def active() -> bool:
    return _state["on"]


def paused() -> bool:
    return _state["on"] and _state["paused"]


def listening() -> bool:
    return _state["on"] and not _state["paused"]


def on_change(fn):
    _listeners.append(fn)


def _tell():
    for fn in list(_listeners):
        try:
            fn(_state["on"], _state["paused"])
        except Exception as e:
            print(f"[Camera] listener: {e}")


def _from_phone() -> bool:
    try:
        import phone_link
        return bool(phone_link._req.get("active"))
    except Exception:
        return False


def _allowed() -> bool:
    try:
        import capabilities
        return capabilities.on("live_camera")
    except Exception:
        return True


def _sleeping() -> bool:
    try:
        import power
        return power.asleep()
    except Exception:
        return False


def _open():
    import cv2
    from actions import screen_processor
    index = screen_processor._camera_index(cv2)
    cam = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not cam.isOpened():
        cam.release()
        return None
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    for _ in range(8):
        cam.read()
    ok, frame = cam.read()
    if not ok or frame is None:
        cam.release()
        return None
    return cam


def _esc_down() -> bool:
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8001)
    except Exception:
        return False


def _run(cam):
    import cv2
    gap = 1.0 / FPS
    fails = 0
    _esc_down()
    while _state["on"] and _cam[0] is cam:
        t0 = time.time()
        if _esc_down():
            threading.Thread(target=stop, args=("Esc pressed",), daemon=True).start()
            break
        ok, frame = cam.read()
        if not ok or frame is None:
            fails += 1
            if fails > 25:
                threading.Thread(target=stop, args=("the webcam stopped giving a picture",), daemon=True).start()
                break
            time.sleep(0.2)
            continue
        fails = 0
        _frames.append((t0, frame))
        try:
            small = cv2.resize(frame, PREVIEW, interpolation=cv2.INTER_AREA)
            _preview[0] = (PREVIEW[0], PREVIEW[1], cv2.cvtColor(small, cv2.COLOR_BGR2RGB).tobytes())
        except Exception:
            pass
        left = gap - (time.time() - t0)
        if left > 0:
            time.sleep(left)
    try:
        cam.release()
    except Exception:
        pass


def start() -> str:
    if _from_phone():
        return "NOT STARTED: live camera mode can only be started at the PC, not from the phone."
    if not _allowed():
        return ("NOT ALLOWED: \"Live camera\" is switched off in Settings, Capabilities, so the camera stayed off. "
                "They can turn it on there.")
    if _sleeping():
        return "NOT STARTED: I'm in sleep mode. Turn sleep mode off first."
    with _lock:
        if _state["on"]:
            _state.update(paused=False, last=time.time())
            return "I'm already watching."
        old = _thread[0]
        if old is not None and old.is_alive():
            old.join(1.5)
        try:
            cam = _open()
        except Exception as e:
            print(f"[Camera] couldn't open the webcam: {e}")
            cam = None
        if cam is None:
            return ("NOT STARTED: the webcam wouldn't open. Another app (Discord, Zoom, OBS, the Camera app) may be "
                    "using it, or it isn't plugged in.")
        now = time.time()
        _frames.clear()
        _state.update(on=True, paused=False, since=now, last=now, error="")
        _cam[0] = cam
        _thread[0] = threading.Thread(target=_run, args=(cam,), daemon=True, name="live-camera")
        _thread[0].start()
    print("[Camera] live camera on")
    _tell()
    return ("Live camera on. I can see you now, and I'm listening the whole time, no need to say my name. Say stop "
            "watching when you're done.")


def stop(why: str = "") -> str:
    with _lock:
        was = _state["on"]
        _state.update(on=False, paused=False)
        _cam[0] = None
        _frames.clear()
        _preview[0] = None
    if was:
        print("[Camera] live camera off" + (f" ({why})" if why else ""))
        _tell()
        return "Camera off." + (f" {why[:1].upper() + why[1:]}." if why else "")
    return "The camera wasn't on."


def pause() -> str:
    if not _state["on"]:
        return ""
    _state["paused"] = True
    print("[Camera] on hold")
    _tell()
    return "Okay, I'll wait. Say I'm back when you want me."


def resume() -> str:
    if not _state["on"]:
        return ""
    _state.update(paused=False, last=time.time())
    print("[Camera] listening again")
    _tell()
    return "I'm here."


def touch():
    _state["last"] = time.time()


def expired() -> bool:
    return _state["on"] and time.time() - _state["last"] > IDLE_OFF


def accept(text: str, answering: bool = False) -> str | None:
    import cowork
    t = " ".join((text or "").split()).strip()
    if not t or cowork.filler(t, answering):
        return None
    touch()
    return t


def resume_line(text: str) -> bool:
    import cowork
    return bool(cowork.RESUME.fullmatch(text or ""))


def preview():
    return _preview[0]


def _jpeg(frame, size=SEND_SIZE, quality: int = 70) -> bytes:
    import cv2
    h, w = frame.shape[:2]
    k = min(size[0] / w, size[1] / h, 1.0)
    if k < 1.0:
        frame = cv2.resize(frame, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def latest_jpeg(size=(1280, 800)) -> bytes | None:
    if not _state["on"] or not _frames:
        return None
    return _jpeg(_frames[-1][1], size)


def pictures() -> list:
    if not _state["on"] or not _frames:
        return []
    now_t, now_f = _frames[-1]
    older = [(t, f) for t, f in list(_frames) if now_t - t >= AGO * 0.75]
    out = []
    if older:
        t, f = older[-1]
        out.append((f"Your webcam about {now_t - t:.0f} seconds ago:", _jpeg(f)))
    out.append(("Your webcam right now:", _jpeg(now_f)))
    return out


_COMMANDY = re.compile(r"\W*(?:open|launch|close|play|pause|skip|next song|previous|turn (?:up|down)|volume|mute|"
                       r"unmute|set (?:a )?(?:timer|reminder|alarm)|remind|text|message|send|call|hold on|i'?m back|"
                       r"stop watching)\b", re.I)


def needs_picture(said: str) -> bool:
    t = " ".join((said or "").split())
    return bool(t) and listening() and not _COMMANDY.match(t)


NOTE = ("\n(LIVE CAMERA MODE is on: their webcam is live and they're talking to you continuously, without saying your "
        "name, like a video call. The pictures attached above are from their webcam, taken just now (and one from a "
        "couple of seconds before, so you can tell what moved). Answer from them in ONE or TWO short sentences, said "
        "out loud, like someone on a call with them; more only if they ask. Describe what you actually see; if it's "
        "unclear or too dark, say so and ask them to hold it closer or turn on a light. Don't call screen_process "
        "for the camera: the pictures are already here. Never guess who a stranger is from their face.)")


def status() -> str:
    if not _state["on"]:
        return "The camera is off."
    mins = int((time.time() - _state["since"]) // 60)
    return f"Live camera is on ({mins} min)" + (", on hold until you say I'm back" if _state["paused"] else "") + "."


def live_camera(action: str = "status", **_) -> str:
    a = (action or "status").lower().strip()
    if a in ("on", "start", "begin", "enable", "watch"):
        return start()
    if a in ("off", "stop", "end", "disable"):
        return stop()
    if a in ("pause", "hold", "wait"):
        return pause() or "The camera isn't on."
    if a in ("resume", "continue", "back", "unpause"):
        return resume() or "The camera isn't on."
    return status()


_ON = re.compile(r"(?:(?:can you |could you |will you |would you )?(?:start |begin )?watch(?:ing)? me(?: live)?|"
                 r"(?:start|turn on|switch on|enable|open|use|put on)\s+(?:the |my |your )?(?:live )?"
                 r"(?:web ?cam|camera|cam)(?: mode)?(?: live)?|(?:go |start )?live (?:camera|cam|video)(?: mode)?(?: on)?|"
                 r"look at me (?:live|through the (?:web ?cam|camera))|(?:start )?(?:a )?video call(?: with me)?)")
_OFF = re.compile(r"(?:stop|quit) watching(?: me)?|(?:stop|end|turn off|switch off|close|disable|exit)\s+(?:the |my |"
                  r"your )?(?:live )?(?:web ?cam|camera|cam|video call)(?: mode)?|live (?:camera|cam|video)(?: mode)? off|"
                  r"(?:camera|web ?cam) off")


def quick(text: str):
    t = re.sub(r"\s+", " ", re.sub(r"[^\w\s'-]", " ", (text or "").lower())).strip()
    t = re.sub(r"^(?:(?:hey|yo|ok|okay|jarvis|please)\s+)+", "", t)
    t = re.sub(r"(?:\s+(?:please|now|for me|jarvis))+$", "", t)
    if _ON.fullmatch(t):
        r = start()
        return (r, r)
    if _OFF.fullmatch(t):
        r = stop()
        return (r, r)
    if active():
        import cowork
        if not cowork.active() and cowork.PAUSE.fullmatch(t):
            r = pause()
            return (r, r)
        if paused() and cowork.RESUME.fullmatch(t):
            r = resume()
            return (r, r)
    return None


TOOLS = {"live_camera": live_camera}

DECLARATIONS = [{
    "name": "live_camera",
    "description": ("Live camera mode: the webcam stays on and you watch live, like a video call, listening the "
                    "whole time (no 'Jarvis' needed); pictures from the webcam come with everything they say. "
                    "on = start it ('watch me', 'turn on the camera', 'can you see what I'm doing as I go'); "
                    "off = stop ('stop watching'); pause = they're talking to someone else; resume; status. "
                    "For ONE quick look at the webcam use screen_process with angle 'camera' instead."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "on | off | pause | resume | status"}}, "required": ["action"]},
}]
