"""The "clip that" recorder — its OWN background program, started by clips.py only while a game it clips is running
(Fortnite), and stopped the moment the game closes.

Nov 8 rebuild ("make it performance good"): the old one grabbed the screen in Python and squeezed every frame into a
JPEG on the processor. Now the screen is captured ON THE GRAPHICS CARD (Windows Desktop Duplication, FFmpeg's
ddagrab) and encoded by the card's own video encoder (NVIDIA NVENC / AMD AMF / Intel Quick Sync) — the same way
ShadowPlay and the Xbox Game Bar record — into 2-second chunks in a temp folder that's constantly recycled.
Python here only keeps the sound (cheap). "Clip that" glues the last 15 seconds together WITHOUT re-encoding.

Sound: what you HEAR (WASAPI loopback of your speakers / headset — the game and your Discord call) + YOUR VOICE,
cleaned up the way Discord does it ("I want it to hear me, just through Discord so it's not raw like my mic is").
Discord never plays your own voice back to your PC, so it can't be recorded from Discord; instead your mic gets
Discord-style processing when the clip is made: speech noise suppression (RNNoise, voice_clean.rnnn — like
Discord's Krisp), a gate so breathing / keys between words go silent, and evened-out levels.
"clip_mic": false in config leaves your voice out.

Talks to Jarvis over stdin/stdout, one line per message:
  in : SAVE <unix time the clip ends> <seconds> <output .mp4 path>
       STOP
  out: OK <seconds of video> <sound|nosound>      (as soon as the video for that moment is on disk)
       SAVED <path>  /  FAILED <why>  /  ERR <why>
       LOG <text>
It exits by itself when Jarvis closes (stdin ends), and its FFmpeg goes with it (a Windows job object).
"""
import collections
import ctypes
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
FOLDER = Path(os.environ.get("JARVIS_CLIPS", r"C:\JARVIS - snipsvids"))
BUF = Path(os.environ.get("JARVIS_CLIPBUF", Path(tempfile.gettempdir()) / "jarvis_clipbuf"))


def _cfg(key=None, default=None):
    try:
        c = json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        c = {}
    return c if key is None else c.get(key, default)


def _set_cfg(key, value):
    p = BASE / "config" / "api_keys.json"
    try:
        c = json.loads(p.read_text(encoding="utf-8"))
        c[key] = value
        p.write_text(json.dumps(c, indent=4), encoding="utf-8")
    except Exception:
        pass


FPS = int(_cfg("clip_fps", 60))
BITRATE = str(_cfg("clip_bitrate", "20M"))
SEG = 2                       # seconds per chunk on disk
WRAP = 15                     # chunks kept (30 s), recycled in a circle
KEEP_AUDIO = 40.0
RATE = 48000
NOWIN = 0x08000000 if os.name == "nt" else 0

_lock = threading.Lock()
_out_lock = threading.Lock()
_audio = collections.deque()               # what you hear: (start wall time, float32[n,2], rate)
_mic = collections.deque()                 # your mic (raw; cleaned when a clip is made)
_have_sound = [False]
_have_mic = [False]
MODEL = Path(__file__).with_name("voice_clean.rnnn")
_segs = collections.deque(maxlen=WRAP - 1)  # (file, start, end) in stream seconds; the oldest name is being rewritten
_t0 = [None]                                # wall time of stream time 0
_rec = {"proc": None, "how": "", "list_pos": 0}


def say(line: str):
    with _out_lock:
        try:
            sys.stdout.write(line.replace("\n", " ") + "\n")
            sys.stdout.flush()
        except Exception:
            pass


def _ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


# ── FFmpeg goes when we go (even if Jarvis is killed) ───────────────────────────────────────────────────────────
_JOB = [None]


def _job_for(proc):
    if os.name != "nt":
        return
    try:
        k32 = ctypes.windll.kernel32
        if _JOB[0] is None:
            job = k32.CreateJobObjectW(None, None)

            class LIMIT(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32),
                            ("SchedulingClass", ctypes.c_uint32)]

            class IO(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in ("a", "b", "c", "d", "e", "f")]

            class EXT(ctypes.Structure):
                _fields_ = [("Basic", LIMIT), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                            ("PeakJobMemoryUsed", ctypes.c_size_t)]
            info = EXT()
            info.Basic.LimitFlags = 0x2000                     # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            _JOB[0] = job
        k32.AssignProcessToJobObject(_JOB[0], int(proc._handle))
    except Exception as e:
        say(f"LOG couldn't tie the recorder to Jarvis ({e})")


# ── which screen: the one the game is on ───────────────────────────────────────────────────────────────────────
def _monitors():
    """[(left, top, width, height, primary)] in Windows' order."""
    if os.name != "nt":
        return []
    u32 = ctypes.windll.user32
    out = []

    class RECT(ctypes.Structure):
        _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]

    class MI(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("rc", RECT), ("work", RECT), ("flags", ctypes.c_uint32)]
    PROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(RECT), ctypes.c_void_p)

    def cb(h, _dc, _r, _p):
        mi = MI()
        mi.cb = ctypes.sizeof(MI)
        u32.GetMonitorInfoW(ctypes.c_void_p(h), ctypes.byref(mi))
        out.append((mi.rc.l, mi.rc.t, mi.rc.r - mi.rc.l, mi.rc.b - mi.rc.t, bool(mi.flags & 1)))
        return 1
    u32.EnumDisplayMonitors(None, None, PROC(cb), None)
    return out


def _game_monitor(pid: int, wait: float = 60):
    """The monitor the game's biggest window is on (waits for the window while the game loads)."""
    if os.name != "nt" or not pid:
        return None
    u32 = ctypes.windll.user32

    class RECT(ctypes.Structure):
        _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
    end = time.time() + wait
    while time.time() < end:
        best = [None, 0]
        PROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

        def cb(h, _p):
            p = ctypes.c_ulong()
            u32.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(p))
            if p.value == pid and u32.IsWindowVisible(ctypes.c_void_p(h)):
                r = RECT()
                u32.GetWindowRect(ctypes.c_void_p(h), ctypes.byref(r))
                area = (r.r - r.l) * (r.b - r.t)
                if area > best[1]:
                    best[0], best[1] = (r.l + r.r) // 2, area
                    best.append(((r.l + r.r) // 2, (r.t + r.b) // 2))
            return 1
        u32.EnumWindows(PROC(cb), None)
        if best[1] > 200 * 200:
            cx, cy = best[-1]
            for i, (l, t, w, h, _pr) in enumerate(_monitors()):
                if l <= cx < l + w and t <= cy < t + h:
                    return i
        time.sleep(2)
    return None


def _run(cmd, timeout=20, cwd=None):
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, creationflags=NOWIN,
                           cwd=cwd)
        return r.returncode, r.stderr.decode(errors="ignore")
    except Exception as e:
        return 1, str(e)


def _dda_sizes(ff, n=6):
    """The size of each screen Desktop Duplication can see, in ITS order (0, 1, …)."""
    sizes = []
    for i in range(n):
        code, err = _run([ff, "-hide_banner", "-f", "lavfi", "-i", f"ddagrab=output_idx={i}:framerate=5",
                          "-frames:v", "1", "-f", "null", "-"], timeout=10)
        m = re.search(r"Video: d3d11[^\n]*?(\d{3,5})x(\d{3,5})", err)
        if code != 0 or not m:
            break
        sizes.append((int(m.group(1)), int(m.group(2))))
    return sizes


def _dda_index(ff, mon_i):
    """Desktop Duplication counts screens its own way: match the game's screen by size (and order among equals)."""
    mons = _monitors()
    sizes = _dda_sizes(ff)
    if mon_i is None or not mons or mon_i >= len(mons):
        mon_i = next((i for i, m in enumerate(mons) if m[4]), 0)
    if not mons or not sizes:
        return 0
    want = (mons[mon_i][2], mons[mon_i][3])
    same = [i for i, s in enumerate(sizes) if s == want]
    if not same:
        return 0
    k = sum(1 for j in range(mon_i) if (mons[j][2], mons[j][3]) == want)      # how many same-size screens before it
    return same[min(k, len(same) - 1)]


# ── the recording pipeline: try the fast ones first ───────────────────────────────────────────────────────────
def _pipelines(ff, out_idx, mon):
    """(name, input+filter args, encoder args) — Desktop Duplication + the graphics card's encoder first."""
    g = str(FPS)
    dda = f"ddagrab=output_idx={out_idx}:framerate={FPS}:draw_mouse=0"
    hw = {
        "nvenc": ["-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ll", "-rc", "cbr", "-b:v", BITRATE, "-g", g, "-bf", "0"],
        "amf": ["-c:v", "h264_amf", "-usage", "lowlatency", "-quality", "speed", "-rc", "cbr", "-b:v", BITRATE, "-g", g, "-bf", "0"],
        "qsv": ["-c:v", "h264_qsv", "-preset", "veryfast", "-b:v", BITRATE, "-g", g, "-bf", "0"],
    }
    out = [("ddagrab+nvenc", ["-f", "lavfi", "-i", dda], hw["nvenc"]),
           ("ddagrab+amf", ["-f", "lavfi", "-i", dda], hw["amf"]),
           ("ddagrab+qsv", ["-f", "lavfi", "-i", dda + ",hwmap=derive_device=qsv,format=qsv"], hw["qsv"])]
    if mon:                                              # older way of grabbing the screen (processor), same encoders
        l, t, w, h = mon[:4]
        gdi = ["-f", "gdigrab", "-framerate", "30", "-draw_mouse", "0", "-offset_x", str(l), "-offset_y", str(t),
               "-video_size", f"{w}x{h}", "-i", "desktop"]
        for k in ("nvenc", "amf", "qsv"):
            out.append((f"gdigrab+{k}", gdi + ["-vf", "format=nv12"], [a if a != g else "30" for a in hw[k]]))
        out.append(("gdigrab+x264", gdi + ["-vf", "scale=-2:'min(720,ih)',format=yuv420p"],
                    ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-crf", "26", "-g", "30"]))
    return out


PIPELINES_OVERRIDE = None        # (tests: a stand-in source + encoder)


def _pick(ff, pid):
    mon_i = _game_monitor(pid)
    mons = _monitors()
    mon = mons[mon_i] if (mon_i is not None and mon_i < len(mons)) else next((m for m in mons if m[4]), None)
    pipes = PIPELINES_OVERRIDE or _pipelines(ff, _dda_index(ff, mon_i) if os.name == "nt" else 0, mon)
    last = _cfg("clip_pipeline", "")
    pipes = sorted(pipes, key=lambda p: p[0] != last)                 # what worked last time, first
    for name, src, enc in pipes:
        code, err = _run([ff, "-hide_banner", "-loglevel", "error", *src, *enc, "-frames:v", "10", "-f", "null", "-"])
        if code == 0:
            if name != last:
                _set_cfg("clip_pipeline", name)
            return name, src, enc
        say(f"LOG {name} not available: {err.strip()[-160:]}")
    return None


def _segment_watcher():
    """Reads FFmpeg's list of finished chunks; works out when stream time 0 was on the wall clock."""
    lst = BUF / "list.csv"
    while _rec["proc"] is not None and _rec["proc"].poll() is None:
        try:
            if lst.exists():
                with open(lst, encoding="utf-8") as f:
                    f.seek(_rec["list_pos"])
                    data = f.read()
                    nl = data.rfind("\n")
                    if nl >= 0:
                        _rec["list_pos"] += len(data[:nl + 1].encode("utf-8"))
                        now = time.time()
                        for row in data[:nl].splitlines():
                            parts = row.rsplit(",", 2)
                            if len(parts) != 3:
                                continue
                            name, a, b = parts[0], float(parts[1]), float(parts[2])
                            with _lock:
                                _segs.append((BUF / Path(name).name, a, b))
                                t0 = now - b                       # it closed no later than now
                                _t0[0] = t0 if _t0[0] is None else min(_t0[0], t0)
        except Exception as e:
            say(f"LOG chunk list: {e}")
        time.sleep(0.15)


def start_recording(pid: int) -> bool:
    ff = _ffmpeg()
    if not ff:
        say("ERR no FFmpeg (imageio-ffmpeg isn't installed)")
        return False
    shutil.rmtree(BUF, ignore_errors=True)
    BUF.mkdir(parents=True, exist_ok=True)
    pick = _pick(ff, pid)
    if not pick:
        say("ERR none of the ways to record the screen work on this PC")
        return False
    name, src, enc = pick
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-nostdin", *src, *enc, "-an",
           "-f", "segment", "-segment_time", str(SEG), "-segment_format", "mp4", "-reset_timestamps", "1",
           "-segment_wrap", str(WRAP), "-segment_list", str(BUF / "list.csv"), "-segment_list_type", "csv",
           str(BUF / "seg%03d.mp4")]                    # (MP4 chunks: every FFmpeg build reads them back)
    flags = NOWIN | (0x00004000 if os.name == "nt" else 0)          # no window, below-normal priority
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         creationflags=flags)
    _job_for(p)
    _rec.update(proc=p, how=name, list_pos=0)
    _t0[0] = None
    _segs.clear()
    threading.Thread(target=_segment_watcher, daemon=True, name="clip-chunks").start()

    def errs():
        for line in p.stderr:
            t = line.decode(errors="ignore").strip()
            if t:
                say(f"LOG ffmpeg: {t[-200:]}")
    threading.Thread(target=errs, daemon=True).start()
    say(f"LOG recording with {name}, {FPS} fps, {BITRATE}")
    return True


def stop_recording():
    p = _rec["proc"]
    _rec["proc"] = None
    if p is not None and p.poll() is None:
        try:
            p.kill()
        except Exception:
            pass
    shutil.rmtree(BUF, ignore_errors=True)


# ── sound: what you hear ──────────────────────────────────────────────────────────────────────────────────────
def _prune(now):
    for dq in (_audio, _mic):
        while dq and dq[0][0] < now - KEEP_AUDIO:
            dq.popleft()


def _mic_core(name: str) -> str:
    """'Microphone (4- Brand X1)' and 'Microphone (Brand X1)' -> 'brand x1' (Windows adds '4- ' and the like;
    Nov 9 the exact match failed and clips took another app's virtual mic)."""
    n = (name or "").lower()
    n = re.sub(r"\b(?:microphone|mic|input)\b|[()]|\b\d+-\s*", " ", n)
    return re.sub(r"\s+", " ", n).strip()


def _wanted_mic() -> str:
    try:
        return (BASE / "mic.txt").read_text(encoding="utf-8").strip().lower()
    except Exception:
        return ""


def _sound():
    try:
        import numpy as np
        import pyaudiowpatch as pyaudio
    except ImportError:
        say("LOG no sound in clips: PyAudioWPatch isn't installed")
        return
    pa = pyaudio.PyAudio()
    try:
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
    except Exception as e:
        say(f"LOG no sound in clips: WASAPI unavailable ({e})")
        return

    def open_stream(dev, gain=1.0, into=None):
        into = _audio if into is None else into
        ch = max(1, min(2, int(dev["maxInputChannels"])))
        rate = int(dev["defaultSampleRate"])

        def cb(data, n, info, status):
            now = time.time()
            x = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
            x = x.reshape(-1, ch)
            if ch == 1:
                x = np.repeat(x, 2, axis=1)
            with _lock:
                into.append((now - len(x) / rate, x * gain, rate))
                _prune(now)
            return (None, pyaudio.paContinue)
        st = pa.open(format=pyaudio.paInt16, channels=ch, rate=rate, input=True, input_device_index=dev["index"],
                     frames_per_buffer=2048, stream_callback=cb)
        st.start_stream()
        return st

    streams = []
    try:                                                   # the game + your Discord call (everything you hear)
        spk = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
        if not spk.get("isLoopbackDevice"):
            for lb in pa.get_loopback_device_info_generator():
                if spk["name"] in lb["name"]:
                    spk = lb
                    break
        streams.append(open_stream(spk))
        _have_sound[0] = True
        say(f"LOG recording what you hear: {spk['name']}")
    except Exception as e:
        say(f"LOG couldn't record PC sound: {e}")
    if _cfg("clip_mic", True):                             # your voice (the same mic Jarvis listens on)
        try:
            want = _mic_core(_wanted_mic())
            devs = [pa.get_device_info_by_index(k) for k in range(pa.get_device_count())]
            devs = [d for d in devs if d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice")]
            mine = [d for d in devs if want and want in _mic_core(d["name"])]
            if want and not mine:
                say(f"LOG your mic ({_wanted_mic()!r}) isn't plugged in; using the default one")
            devs = mine or [d for d in devs if "voicemod" not in d["name"].lower()] or devs
            devs.sort(key=lambda d: (d["hostApi"] != wasapi["index"], "microphone" not in d["name"].lower(),
                                     " mix" in d["name"].lower()))
            mic = devs[0] if devs else pa.get_default_input_device_info()
            streams.append(open_stream(mic, into=_mic))
            _have_mic[0] = True
            say(f"LOG recording your voice: {mic['name']} (cleaned up like Discord when a clip is made)")
        except Exception as e:
            say(f"LOG couldn't record your mic: {e}")
    while True:
        time.sleep(3600)


def _audio_wav(path, wall_start, seconds, source=None):
    """Writes the sound for [wall_start, +seconds] to a WAV; returns how loud its loudest moment was."""
    import numpy as np
    total = max(1, int(seconds * RATE))
    out = np.zeros((total, 2), dtype=np.float32)
    with _lock:
        chunks = list(_audio if source is None else source)
    for start, x, rate in chunks:
        if rate != RATE:
            n = max(1, int(round(len(x) * RATE / rate)))
            idx = np.linspace(0, len(x) - 1, n)
            x = np.stack([np.interp(idx, np.arange(len(x)), x[:, c]) for c in range(2)], axis=1)
        a = int(round((start - wall_start) * RATE))
        lo, hi = max(0, a), min(total, a + len(x))
        if hi > lo:
            out[lo:hi] += x[lo - a: hi - a]
    pcm = (np.clip(out, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    if source is not None:
        _VOICE_LEVEL[0] = _speech_level(out)
    return float(np.abs(out).max()) if out.size else 0.0


_VOICE_LEVEL = [0.0]          # how loud you spoke in the clip being made (raw mic)


def _speech_level(x) -> float:
    """Your speaking level in this stretch of mic: the loud 20 ms moments (not the gaps between words)."""
    import numpy as np
    m = x.mean(axis=1) if x.ndim == 2 else x
    n = len(m) // 960
    if n < 5:
        return 0.0
    rms = np.sqrt((m[:n * 960].reshape(n, 960) ** 2).mean(axis=1))
    floor = float(np.percentile(rms, 20))
    loud = rms[rms > max(floor * 3, 0.002)]
    return float(np.percentile(loud, 90)) if len(loud) >= 5 else 0.0


def _learned_level() -> float:
    """What Jarvis has learned about your speaking level (his own mic, same one)."""
    try:
        return float(json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8")).get("mic_voice_level") or 0)
    except Exception:
        return 0.0


VOICE_TARGET = 0.14           # where your voice is brought to before cleanup (a normal Discord level)


def _voice_gain() -> float:
    """Nov 10 ("the clipping doesn't get my voice"): your mic is quiet (Jarvis measured ~0.03), and the old cleanup's
    gate only opened above 0.025, so most of your words were cut out. Now your voice is brought up to a normal
    level FIRST (from how loud you actually spoke in this clip, or what Jarvis learned), then cleaned."""
    lvl = _VOICE_LEVEL[0] or _learned_level() or 0.03
    return max(1.0, min(20.0, VOICE_TARGET / max(lvl, 1e-4)))


def _voice_chain(gain: float = 1.0) -> str:
    """Discord-style cleanup for your mic: up to a normal level, rumble off, speech noise suppression, a soft gate
    between words (never fully silent, so quiet words survive), even levels."""
    denoise = "arnndn=m=voice_clean.rnnn" if MODEL.exists() else "afftdn=nf=-25"
    return (f"volume={gain:.2f},highpass=f=80,{denoise},"
            "agate=threshold=0.02:ratio=4:attack=5:release=350:range=0.08,"
            "acompressor=threshold=0.1:ratio=3:attack=5:release=150:makeup=2,alimiter=limit=0.9")


# ── saving a clip ─────────────────────────────────────────────────────────────────────────────────────────────
def save(t_end: float, seconds: float, dest: str):
    if _rec["proc"] is None or _rec["proc"].poll() is not None:
        say("ERR not recording")
        return
    deadline = time.time() + SEG + 3                       # the last chunk is still being written: wait for it
    while time.time() < deadline:
        with _lock:
            ready = _t0[0] is not None and _segs and _t0[0] + _segs[-1][2] >= t_end - 0.05
        if ready:
            break
        time.sleep(0.1)
    with _lock:
        t0 = _t0[0]
        segs = list(_segs)
    if t0 is None or not segs:
        say("ERR not recording yet")
        return
    s, e = t_end - seconds - t0, t_end - t0                  # the window, in stream seconds
    use = [x for x in segs if x[2] > s and x[1] < e and x[0].exists()]
    if not use:
        say("ERR nothing recorded for that moment")
        return
    first = use[0][1]
    off = max(0, math.floor(s - first))                    # whole seconds = a keyframe, so the cut is clean
    dur = max(0.5, min(e, use[-1][2]) - (first + off))
    say(f"OK {dur:.1f} {'sound' if _have_sound[0] else 'nosound'} {'mic' if _have_mic[0] else 'nomic'}")
    threading.Thread(target=_mux, args=(use, t0 + first, off, dur, Path(dest)), daemon=True).start()


def _mux(use, wall_first, off, dur, dest: Path):
    ff = _ffmpeg()
    tag = f"cut_{int(time.time() * 1000)}"
    lst, wav, mwav = BUF / f"{tag}.txt", BUF / f"{tag}.wav", BUF / f"{tag}_mic.wav"
    try:
        lst.write_text("".join(f"file '{p.as_posix()}'\n" for p, _a, _b in use), encoding="utf-8")
        _audio_wav(wav, wall_first, off + dur)
        voice = _have_mic[0] and _audio_wav(mwav, wall_first, off + dur, _mic) > 1e-4
        if voice and MODEL.exists():
            shutil.copy2(MODEL, BUF / MODEL.name)          # (FFmpeg finds the model next to it: no path escaping)
        dest.parent.mkdir(parents=True, exist_ok=True)
        cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
               "-i", str(wav)]
        if voice:
            gain = _voice_gain()
            say(f"LOG your voice in this clip: level {_VOICE_LEVEL[0]:.3f}, brought up x{gain:.1f}")
            # track 1 = everything (game + call + you, what players play); track 2 = just you, for editing
            cmd += ["-i", str(mwav), "-filter_complex",
                    f"[2:a]{_voice_chain(gain)},asplit=2[v][vo];"
                    "[1:a][v]amix=inputs=2:duration=first:normalize=0:weights='0.9 1',alimiter=limit=0.97[a]",
                    "-map", "0:v", "-map", "[a]", "-map", "[vo]",
                    "-metadata:s:a:0", "title=Game, call and you", "-metadata:s:a:1", "title=Just your voice",
                    "-disposition:a:0", "default", "-disposition:a:1", "0"]
        else:
            if _have_mic[0]:
                say("LOG no voice in this clip: your mic was silent the whole time")
            cmd += ["-map", "0:v", "-map", "1:a"]
        cmd += ["-ss", str(off), "-t", f"{dur:.3f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(dest)]
        code, err = _run(cmd, timeout=60, cwd=str(BUF))
        if code == 0 and dest.exists():
            say(f"SAVED {dest}")
        else:
            say(f"FAILED {err.strip()[-300:]}")
    except Exception as ex:
        say(f"FAILED {ex}")
    finally:
        for p in (lst, wav, mwav):
            try:
                p.unlink()
            except Exception:
                pass


def main():
    if os.name == "nt":
        try:
            k32 = ctypes.windll.kernel32
            k32.SetPriorityClass(k32.GetCurrentProcess(), 0x00004000)   # below normal: the game comes first
        except Exception:
            pass
    pid = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
    threading.Thread(target=_sound, daemon=True, name="clip-sound").start()
    if not start_recording(pid):
        return
    say("LOG ready")
    stopping = [False]

    def keep_alive():                                   # FFmpeg died mid-game (driver hiccup, screen change): again
        # Nov 14 report: "AcquireNextFrame failed: 887a0026" = Windows took the screen away for a moment (a game
        # going fullscreen, a resolution change, a UAC prompt). It used to give up for good after 5 restarts in the
        # whole session; now it keeps trying for as long as the game runs, waiting longer each time it fails
        # straight away (2, 5, 10, 20, then every 30 s), and the count starts over once a recording has lasted.
        waits = [2, 5, 10, 20, 30]
        fails, started = 0, time.time()
        while not stopping[0]:
            time.sleep(1)
            p = _rec["proc"]
            if stopping[0] or p is None or p.poll() is None:
                if p is not None and p.poll() is None and time.time() - started > 60:
                    fails = 0                            # it's been recording fine for a minute
                continue
            wait = waits[min(fails, len(waits) - 1)]
            say(f"LOG the recorder stopped (code {p.returncode}); starting it again in {wait}s")
            time.sleep(wait)
            if stopping[0]:
                break
            fails += 1
            started = time.time()
            start_recording(pid)
    threading.Thread(target=keep_alive, daemon=True, name="clip-keepalive").start()
    try:
        for line in sys.stdin:
            parts = line.strip().split(" ", 3)
            if parts[0] == "STOP":
                break
            if parts[0] == "SAVE" and len(parts) == 4:
                try:
                    save(float(parts[1]), float(parts[2]), parts[3])
                except Exception as ex:
                    say(f"ERR {ex}")
    finally:
        stopping[0] = True
        stop_recording()


if __name__ == "__main__":
    main()
