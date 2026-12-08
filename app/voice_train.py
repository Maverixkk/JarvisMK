"""TRAIN VOICE — teach his speech-to-text YOUR voice, from a script you read out loud.

How it works (the "Train voice" button):
  1. He shows a line ("Jarvis, launch Minecraft."). You press Record and read it.
  2. Words light up as he hears them. When he's heard every word (or you've stopped talking and he got most of
     it) you get Redo / Next.
  3. Next saves the clip WITH the exact words of the line (the right answer is known — it's the script), and
     gives an instant small boost: names he got wrong go into the words he expects, and the way he misheard
     them is remembered (the same learning as when you correct him).
  4. After enough lines, "Learn my voice" trains the speech model on those clip + words pairs (voice_train_learn.py),
     tests it on lines it never trained on, and only switches to it if it hears you better and isn't slower.

It ONLY ever learns from what you read off the script — never from his own guesses in normal use.
Nothing trains unless YOU ask (the button, or "start learning my voice" by voice / phone). While the Train voice screen is open, Jarvis doesn't react to the mic.
Everything stays in config/voice_training/ on this PC (a friend's copy starts empty and learns their voice).
The script is made from THIS install's own apps, games, playlists and artists, so it's about what you say to him.
"""
from __future__ import annotations

import difflib
import json
import random
import re
import threading
import time
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent
DIR = BASE / "config" / "voice_training"
CLIPS = DIR / "clips"
LINES_FILE = DIR / "lines.jsonl"          # one recorded line per row: {"id", "text", "clip", "heard", "at"}
SCRIPT_FILE = DIR / "script.json"
VOCAB_FILE = DIR / "vocab.json"           # names he got wrong while you read: he now expects them
RATE = 16000
MIN_LINES = 80                            # "Learn my voice" unlocks here (~15 minutes of reading)
GOOD_LINES = 120                          # ...and this many is better

_open = threading.Event()                 # the Train voice screen is open: the assistant ignores the mic


def set_open(on: bool):
    import voice_io
    if on:
        _open.set()
        voice_io.training_mode.set()
    else:
        _open.clear()
        voice_io.training_mode.clear()


# ── the script ─────────────────────────────────────────────────────────────────────────────────────────────
_COMMANDS = [
    "Jarvis, what time is it?", "Jarvis, what's the weather like tomorrow?", "Jarvis, set a timer for twenty minutes.",
    "Jarvis, turn the volume up a little.", "Jarvis, turn the volume down to thirty percent.", "Jarvis, pause the music.",
    "Jarvis, skip this song.", "Jarvis, what's playing right now?", "Jarvis, lock the PC.", "Jarvis, take a screenshot.",
    "Jarvis, remind me to take out the trash at eight.", "Jarvis, how many days until Christmas?",
    "Jarvis, open my downloads folder.", "Jarvis, close Chrome.", "Jarvis, silence my notifications for an hour.",
    "Jarvis, what did I miss on Discord?", "Jarvis, show me your memory.", "Jarvis, cancel the timer.",
    "Jarvis, say that again.", "Jarvis, never mind.", "Jarvis, good night.", "Jarvis, are you there?",
    "Jarvis, search YouTube for chess openings.", "Jarvis, play something chill to study to.",
    "Jarvis, turn on shuffle.", "Jarvis, clip that.", "Jarvis, how hot is my graphics card?",
    "Jarvis, restart the browser.", "Jarvis, snap this window to the left.", "Jarvis, set Discord's volume to fifty.",
    "Jarvis, is it going to rain today?", "Jarvis, what's on my calendar this week?", "Jarvis, go back to the last song.",
    "Jarvis, make it louder.", "Jarvis, what was that song called?", "Jarvis, add ten minutes to the timer.",
    "Jarvis, open the Memory screen.", "Jarvis, turn my mic up.", "Jarvis, how long is left on my timer?",
    "Yes, do it.", "No, I said the other one.", "Open it.", "Actually, never mind.", "Yeah, go ahead.",
    "No, stop.", "Play the next one.", "That's the one.", "Not that one, the first one.",
]
# Classic read-aloud sentences (the "Harvard sentences", public domain): every English sound, so the model
# learns your voice in general, not just your commands.
_SENTENCES = [
    "The birch canoe slid on the smooth planks.", "Glue the sheet to the dark blue background.",
    "It's easy to tell the depth of a well.", "These days a chicken leg is a rare dish.",
    "Rice is often served in round bowls.", "The juice of lemons makes fine punch.",
    "The box was thrown beside the parked truck.", "Four hours of steady work faced us.",
    "The boy was there when the sun rose.", "A rod is used to catch pink salmon.",
    "The source of the huge river is the clear spring.", "Kick the ball straight and follow through.",
    "Help the woman get back to her feet.", "A pot of tea helps to pass the evening.",
    "Smoky fires lack flame and heat.", "The soft cushion broke the man's fall.",
    "The salt breeze came across from the sea.", "The small pup gnawed a hole in the sock.",
    "The fish twisted and turned on the bent hook.", "Press the pants and sew a button on the vest.",
    "The swan dive was far short of perfect.", "The beauty of the view stunned the young boy.",
    "Two blue fish swam in the tank.", "Her purse was full of useless trash.",
    "The colt reared and threw the tall rider.", "It snowed, rained, and hailed the same morning.",
    "Read verse out loud for pleasure.", "Hoist the load to your left shoulder.",
    "Take the winding path to reach the lake.", "Wipe the grease off his dirty face.",
]
_TEMPLATES = {
    "app": ["Jarvis, open {}.", "Jarvis, close {}.", "Jarvis, switch to {}."],
    "game": ["Jarvis, launch {}.", "Jarvis, is {} updating?", "Jarvis, start up {}."],
    "roblox": ["Jarvis, launch {} on Roblox.", "Jarvis, get me on {}."],
    "playlist": ["Jarvis, play my {} playlist.", "Jarvis, put on {}."],
    "artist": ["Jarvis, play some {}.", "Jarvis, play {} on Spotify."],
    "contact": ["Jarvis, message {} on Discord.", "Jarvis, what did {} say?"],
}


def _clean_name(n: str) -> str | None:
    n = re.sub(r"\s+", " ", re.sub(r"[\[\]{}#|_*<>\"]", " ", n or "")).strip(" .-")
    if not n or len(n) > 34 or len(n.split()) > 5 or not re.search(r"[A-Za-z]", n):
        return None
    return n


def _names() -> dict[str, list[str]]:
    """This install's own names: what YOU say to him (so a friend's copy gets their own)."""
    out = {k: [] for k in _TEMPLATES}
    try:
        import brain
        v = brain.vault()
        if v:
            for folder, kind in (("Apps", "app"), ("Games", "game"), ("Music/Playlists", "playlist"),
                                 ("Music/Artists", "artist")):
                d = Path(v) / folder
                if d.exists():
                    notes = sorted(d.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)[:25]
                    out[kind] += [f.stem for f in notes]
    except Exception:
        pass
    try:
        from actions import roblox_games as rg
        out["roblox"] += [rg._pretty(n) for n in list(json.loads(rg.CACHE.read_text(encoding="utf-8")).values())[-12:]]
    except Exception:
        pass
    try:
        from actions import contacts
        out["contact"] += contacts.names()[:8]
    except Exception:
        pass
    for k in out:
        out[k] = list(dict.fromkeys(x for x in (_clean_name(n) for n in out[k]) if x))
    return out


def make_script(seed: int | None = None) -> list[dict]:
    """[{"id", "text", "names"}] — ~130 lines: your commands with your own names, everyday commands, and
    read-aloud sentences, mixed so no stretch is all the same kind."""
    rng = random.Random(seed if seed is not None else 7)
    named = []
    names = _names()
    caps = {"app": 14, "game": 14, "roblox": 6, "playlist": 10, "artist": 10, "contact": 4}
    for kind, items in names.items():
        for i, n in enumerate(items[:caps[kind]]):
            t = _TEMPLATES[kind][i % len(_TEMPLATES[kind])]
            named.append({"text": t.format(n), "names": [n]})
    plain = [{"text": t, "names": []} for t in _COMMANDS]
    sents = [{"text": t, "names": []} for t in _SENTENCES]
    for group in (named, plain, sents):
        rng.shuffle(group)
    lines, groups = [], [named, plain, sents]
    while any(groups):                               # 2 named, 2 commands, 1 sentence, repeat
        for g, k in zip(groups, (2, 2, 1)):
            for _ in range(k):
                if g:
                    lines.append(g.pop())
    for i, ln in enumerate(lines):
        ln["id"] = f"L{i:03d}-" + re.sub(r"[^a-z0-9]", "", ln["text"].lower())[:24]
    return lines


def script() -> list[dict]:
    try:
        s = json.loads(SCRIPT_FILE.read_text(encoding="utf-8"))
        if s:
            return s
    except Exception:
        pass
    s = make_script()
    DIR.mkdir(parents=True, exist_ok=True)
    SCRIPT_FILE.write_text(json.dumps(s, indent=1, ensure_ascii=False), encoding="utf-8")
    return s


def recorded() -> list[dict]:
    out = {}
    try:
        for row in LINES_FILE.read_text(encoding="utf-8").splitlines():
            if row.strip():
                r = json.loads(row)
                if (CLIPS / r["clip"]).exists():
                    out[r["id"]] = r                   # a re-record replaces the old one
    except Exception:
        pass
    return list(out.values())


def next_line() -> dict | None:
    """The next line you haven't read. Ran out? A fresh script is made with whatever's new (more lines = better)."""
    done = {r["id"] for r in recorded()}
    for ln in script():
        if ln["id"] not in done:
            return ln
    fresh = make_script(seed=int(time.time()))
    texts = {r["text"] for r in recorded()}
    extra = [ln for ln in fresh if ln["text"] not in texts]
    if not extra:                                   # every line read: a second take of each still helps
        rng = random.Random(len(done))
        extra = [dict(ln) for ln in script() if not re.search(r"-t\d$", ln["id"])]
        rng.shuffle(extra)
        take = 1 + len(done) // max(1, len(extra))
        for ln in extra:
            ln["id"] = re.sub(r"^L\d+-", "", ln["id"]) + f"-t{take}"
    base = len(script())
    for i, ln in enumerate(extra):
        ln["id"] = f"L{base + i:03d}-" + (ln["id"].split("-", 1)[1] if re.match(r"^L\d+-", ln["id"]) else ln["id"])
    SCRIPT_FILE.write_text(json.dumps(script() + extra, indent=1, ensure_ascii=False), encoding="utf-8")
    return extra[0]


def progress() -> tuple[int, int]:
    """(lines read, lines needed to unlock Learn my voice)."""
    return len(recorded()), MIN_LINES


# ── matching what he heard to the line ────────────────────────────────────────────────────────────────────
_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _num_words(n: int) -> list[str]:
    if n < 20:
        return [_ONES[n]]
    if n < 100:
        return [_TENS[n // 10]] + ([_ONES[n % 10]] if n % 10 else [])
    if n < 1000:
        return [_ONES[n // 100], "hundred"] + (_num_words(n % 100) if n % 100 else [])
    return [str(n)]


def words(text: str) -> list[str]:
    """Lower-case words, numbers spelled out ("20" -> "twenty"), "%" -> "percent", no punctuation."""
    t = (text or "").lower().replace("%", " percent").replace("&", " and ")
    out = []
    for w in re.findall(r"[a-z0-9']+", t):
        w = w.strip("'")
        if not w:
            continue
        if w.isdigit() and len(w) <= 3:
            out += _num_words(int(w))
        elif w.endswith("'s") and len(w) > 2:
            out.append(w)
        else:
            out.append(w)
    return out


def _key(w: str) -> str:
    """Rough sound of a word, so "jarvis" ~ "jarvus", "steam" ~ "steem"."""
    w = re.sub(r"[^a-z]", "", w.lower())
    if not w:
        return ""
    w = w.replace("ph", "f").replace("ck", "k").replace("qu", "kw").replace("x", "ks")
    head, rest = w[0], re.sub(r"[aeiouy]", "", w[1:])
    rest = re.sub(r"(.)\1+", r"\1", rest)
    return head + rest


def _same(a: str, b: str) -> bool:
    if a == b:
        return True
    if _key(a) == _key(b) and len(a) > 2:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def matched(line: str, heard: str) -> list[bool]:
    """For each word of the line: did he hear it? (In order; near-misses count — this lights the words up.)"""
    lw, hw = words(line), words(heard)
    got = [False] * len(lw)
    j = 0
    for i, w in enumerate(lw):
        for k in range(j, min(len(hw), j + 4)):          # look a few heard words ahead (he may add a word)
            if _same(w, hw[k]):
                got[i] = True
                j = k + 1
                break
    return got


# ── recording one line ────────────────────────────────────────────────────────────────────────────────────
class Recorder:
    """Records from Jarvis's own (already boosted) mic stream while you read one line, and works out live which
    words he's heard. Poll .state from the screen."""

    def __init__(self, line: dict):
        self.line = line
        self.n_words = len(words(line["text"]))
        self.frames: list = []
        self.state = {"phase": "idle", "lit": [False] * self.n_words, "heard": "", "msg": ""}
        self._lock = threading.Lock()
        self._stop = threading.Event()

    # mic
    def _tap(self, frame):
        with self._lock:
            self.frames.append(frame.copy())

    def start(self):
        import voice_io
        st = voice_io._active_stream
        if st is None:
            self.state.update(phase="error", msg="The microphone isn't running.")
            return
        self.frames = []
        self._stop.clear()
        self.state.update(phase="recording", lit=[False] * self.n_words, heard="", msg="")
        voice_io._tap[0] = self._tap
        threading.Thread(target=self._watch, args=(st,), daemon=True, name="voice-train-rec").start()

    def cancel(self):
        import voice_io
        self._stop.set()
        voice_io._tap[0] = None
        self.state["phase"] = "idle"

    def audio(self):
        import numpy as np
        with self._lock:
            fr = list(self.frames)
        if not fr:
            return np.zeros(0, np.float32)
        return np.concatenate(fr).astype(np.float32) / 32768.0

    def _watch(self, st):
        """Every half second: what has he heard so far? Done when every word is lit, or you've stopped talking
        and he got most of it. Gives up (Redo) after a long silence or a very long recording."""
        import numpy as np
        import voice_io
        w = st.w
        live_model = w.model if getattr(w, "on_gpu", False) else w.fast
        t0 = time.time()
        spoke_at, last_voice = None, None
        limit = max(10.0, 0.75 * self.n_words + 7.0)
        checked = seen = 0
        while not self._stop.is_set():
            time.sleep(0.1)
            a = self.audio()
            if a.size > seen:                                     # new audio: are you talking right now?
                seen = a.size
                tail = a[-RATE // 5:]
                loud = float(np.sqrt(np.mean(tail * tail))) / max(1.0, st._cur_gain)
                if loud > max(st._speech_floor(), st.noise * 2.5):
                    last_voice = time.time()
                    spoke_at = spoke_at or last_voice
            now = time.time()
            if spoke_at and a.size - checked >= RATE // 2:        # new half second of audio: check the words
                checked = a.size
                try:
                    text, _ = w._decode(live_model, voice_io._level_up(a), 1, w.prompt, False)
                except Exception:
                    text = ""
                lit = matched(self.line["text"], text)
                prev = self.state["lit"]
                self.state.update(heard=text, lit=[x or y for x, y in zip(lit, prev)])
            lit = self.state["lit"]
            share = sum(lit) / max(1, len(lit))
            since_voice = now - last_voice if last_voice else None
            if all(lit) and since_voice is not None and since_voice > 0.5:
                break                                             # every word, and you've finished
            if since_voice is not None and since_voice > 1.3 and share >= 0.5:
                break                                             # you stopped; he got most of it
            if not spoke_at and now - t0 > 8:
                self.state.update(phase="nothing", msg="I didn't hear anything. Check your mic and try again.")
                self._finish(keep=False)
                return
            if now - t0 > limit or (since_voice is not None and since_voice > 4):
                break
        if self._stop.is_set():
            return
        self._finish(keep=True)

    def _finish(self, keep: bool):
        import voice_io
        voice_io._tap[0] = None
        if not keep:
            return
        self.state["phase"] = "checking"
        a = self.audio()
        a = _trim(a)
        st = voice_io._active_stream
        heard = ""
        try:
            heard = st.w._transcribe(st.w.model, a, careful=True)        # the real thing, like a command
        except Exception:
            pass
        lit = [x or y for x, y in zip(matched(self.line["text"], heard), self.state["lit"])]
        share = sum(lit) / max(1, len(lit))
        self.clip = a
        self.heard = heard
        if share >= 0.5:
            self.state.update(phase="done", lit=lit, heard=heard,
                              msg="" if all(lit) else "He missed a word or two. That's fine; it's what he'll learn from.")
        else:
            self.state.update(phase="redo", lit=lit, heard=heard,
                              msg="That didn't match the line. Read it again?")


def _trim(a, margin: float = 0.3):
    """Cut the silence before and after you speak (keeping a little either side)."""
    import numpy as np
    if a.size < RATE // 2:
        return a
    win = RATE // 50
    n = a.size // win
    rms = np.sqrt(np.mean(a[:n * win].reshape(n, win) ** 2, axis=1))
    thr = max(float(np.percentile(rms, 20)) * 3, float(rms.max()) * 0.06)
    on = np.where(rms > thr)[0]
    if not on.size:
        return a
    s = max(0, on[0] * win - int(margin * RATE))
    e = min(a.size, (on[-1] + 1) * win + int(margin * RATE))
    return a[s:e]


# ── Next: save it + the instant boost ─────────────────────────────────────────────────────────────────────
def save(rec: Recorder) -> str:
    """Keep this line (clip + the exact words) and learn what we can from it straight away. Returns what he
    learned, in plain words (or "")."""
    import numpy as np
    import voice_io
    CLIPS.mkdir(parents=True, exist_ok=True)
    line = rec.line
    name = f"{line['id']}.wav"
    a = voice_io._level_up(rec.clip)
    pcm = (np.clip(np.asarray(a, np.float32), -1, 1) * 32767).astype("<i2")
    with wave.open(str(CLIPS / name), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(pcm.tobytes())
    row = {"id": line["id"], "text": line["text"], "clip": name, "heard": rec.heard, "at": time.strftime("%Y-%m-%d %H:%M")}
    with LINES_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    try:
        return instant_learn(line, rec.heard, rec.clip)
    except Exception as e:
        print(f"[Train voice] instant learning skipped: {e}")
        return ""


def learned_vocab() -> list[str]:
    try:
        return json.loads(VOCAB_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def instant_learn(line: dict, heard: str, clip=None) -> str:
    """The small boost you get the moment you press Next:
      * a name in the line he got wrong -> he now expects that name (it goes in the words he listens for)
      * how he misheard it -> remembered, the same way as when you correct him ("sent her" = "set a timer")
      * if the fast "did he say Jarvis?" check missed his name -> that sound now counts as "Jarvis"."""
    import heard_fix
    import voice_io
    text = line["text"]
    out = []
    hw = " ".join(words(heard))
    for n in line.get("names") or []:
        if " ".join(words(n)) not in hw:
            vocab = [v for v in learned_vocab() if v.lower() != n.lower()]
            VOCAB_FILE.write_text(json.dumps(([n] + vocab)[:60], indent=1, ensure_ascii=False), encoding="utf-8")
            out.append(f"he now listens for \"{n}\"")
    if heard and words(heard) != words(text):
        d = heard_fix.learn(heard, text, remember=False)
        if d:
            out.append(f"learned {d}")
    if clip is not None and words(text)[:1] == ["jarvis"]:
        st = voice_io._active_stream
        try:
            fast = st.w._transcribe(st.w.fast, voice_io._level_up(clip))
            if fast and not voice_io.said_wake(fast):
                lead = voice_io.learn_lead(fast, text)
                if lead:
                    out.append(f"\"{lead}\" now counts as \"Jarvis\"")
        except Exception:
            pass
    if out:
        print(f"[Train voice] ⚡ instant boost: {'; '.join(out)}")
    return "; ".join(out)


# ── Learn my voice: set up the training toolkit, train, TEST, switch only if it's better ──────────────────
ENV = DIR / "env"                          # its own Python, so the big training libraries can never break Jarvis
PERSONAL = DIR / "personal.json"           # which trained model is in use, what it replaced, how it tested
MODELS = BASE / "models"
_learn = {"phase": "idle", "pct": 0, "msg": "", "result": None}
_proc = [None]
_STOP = DIR / "stop"
_NO_WINDOW = 0x08000000
_BELOW_NORMAL = 0x00000040                 # training runs at IDLE priority (only spare CPU): Jarvis stays snappy


def learn_state() -> dict:
    return dict(_learn)


def slow_reason() -> str:
    """Nov 24 (owner: "make peple know if things are slow why that is"): why things may be slower right now, or ''.
    Voice training runs on the processor for hours, and launches right after it starts were seen taking 1 s+."""
    p = _proc[0]
    if p is None or p.poll() is not None:
        return ""
    m = re.search(r"about (\d+) min left", str(_learn.get("msg", "")))
    return ("voice training is running in the background" + (f" (about {m.group(1)} min left)" if m else "") +
            ", so things may be a bit slower until it's done")


def _set(phase=None, pct=None, msg=None, result=None):
    if phase is not None:
        _learn["phase"] = phase
    if pct is not None:
        _learn["pct"] = int(pct)
    if msg is not None:
        _learn["msg"] = msg
        print(f"[Train voice] {msg}")
    if result is not None:
        _learn["result"] = result


def _env_python() -> Path:
    import os
    return ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _run(cmd, timeout=7200) -> tuple[int, str]:
    import os
    import subprocess
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout,
                       creationflags=_NO_WINDOW if os.name == "nt" else 0)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _driver_cuda() -> float:
    """Newest CUDA the graphics card's driver supports (from nvidia-smi), 0 if there's no NVIDIA card."""
    try:
        code, out = _run(["nvidia-smi"], timeout=20)
        m = re.search(r"CUDA Version:\s*(\d+)\.(\d+)", out)
        return float(f"{m.group(1)}.{m.group(2)}") if m else 0.0
    except Exception:
        return 0.0


def _setup_env() -> bool:
    """One time: a separate Python with PyTorch (+ the graphics card build if there's an NVIDIA card),
    transformers, peft and the speech engine's converter (same version as Jarvis's, so the result loads)."""
    import sys
    from importlib.metadata import version
    marker = ENV / "ready.json"
    if marker.exists() and _env_python().exists():
        return True
    py = Path(getattr(sys, "_base_executable", sys.executable) or sys.executable)
    if py.name.lower() == "pythonw.exe":
        py = py.with_name("python.exe")
    _set("setup", 1, "Setting up the training toolkit (one time — a ~2.5 GB download, a few minutes)")
    if not _env_python().exists():
        code, out = _run([py, "-m", "venv", ENV], timeout=600)
        if code != 0:
            raise RuntimeError(f"couldn't make the training Python: {out[-300:]}")
    pip = [_env_python(), "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    _run([_env_python(), "-m", "pip", "install", "-q", "--upgrade", "pip"], timeout=600)
    cu = _driver_cuda()
    builds = [b for b, need in (("cu130", 13.0), ("cu128", 12.8), ("cu126", 12.6), ("cu124", 12.4)) if cu >= need]
    gpu = False
    for b in builds:
        _set("setup", 5, f"Downloading PyTorch for your graphics card ({b}, ~2.5 GB, one time)")
        code, out = _run(pip + ["torch", "--index-url", f"https://download.pytorch.org/whl/{b}"])
        if code == 0:
            code, out = _run([_env_python(), "-c", "import torch;print(torch.cuda.is_available())"], timeout=300)
            if "True" in out:
                gpu = True
                break
            _run([_env_python(), "-m", "pip", "uninstall", "-y", "-q", "torch"], timeout=600)
    if not gpu:
        _set("setup", 5, "Downloading PyTorch (processor version — training will be slower)")
        code, out = _run(pip + ["torch", "--index-url", "https://download.pytorch.org/whl/cpu"])
        if code != 0:
            raise RuntimeError(f"couldn't install PyTorch: {out[-300:]}")
    _set("setup", 8, "Installing the rest of the training toolkit")
    code, out = _run(pip + ["transformers", "peft", "numpy", f"ctranslate2=={version('ctranslate2')}"])
    if code != 0:
        raise RuntimeError(f"couldn't install the training toolkit: {out[-300:]}")
    marker.write_text(json.dumps({"gpu": gpu, "at": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")
    return True


def _is_holdout(line_id: str) -> bool:
    """About 1 line in 6 is kept OUT of training, so the test is on lines the new model never learned from."""
    import hashlib
    return int(hashlib.md5(line_id.encode()).hexdigest(), 16) % 6 == 0


def _hf_base(name: str) -> str:
    n = Path(str(name)).name if (Path(str(name)).exists()) else str(name)
    return f"openai/whisper-{n}" if n in ("tiny.en", "base.en", "small.en", "medium.en") else "openai/whisper-small.en"


def _personal() -> dict:
    try:
        return json.loads(PERSONAL.read_text(encoding="utf-8"))
    except Exception:
        return {}


def word_errors(ref: str, hyp: str) -> int:
    """How many words are wrong (substituted, missing or extra) — the usual way speech-to-text is scored."""
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev = cur
    return d[len(h)]


def _read(path: Path):
    import numpy as np
    with wave.open(str(path), "rb") as f:
        return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float32) / 32768.0


def start_learn():
    if _learn["phase"] in ("setup", "training", "testing"):
        return
    _set("setup", 0, "Starting", result=None)
    threading.Thread(target=_learn_run, daemon=True, name="voice-learn").start()


def stop_learn():
    try:
        _STOP.write_text("stop", encoding="utf-8")
    except Exception:
        pass
    p = _proc[0]
    if p is not None:
        try:
            p.kill()
        except Exception:
            pass


def _learn_run():
    import os
    import shutil
    import subprocess
    import voice_io
    try:
        _STOP.unlink(missing_ok=True)
        rows = recorded()
        if len(rows) < MIN_LINES:
            _set("failed", 0, f"Read at least {MIN_LINES} lines first ({len(rows)} so far).")
            return
        train = [r for r in rows if not _is_holdout(r["id"])]
        test = [r for r in rows if _is_holdout(r["id"])]
        if len(test) < 8:                                  # (unlucky split) take a few more for the test
            test, train = test + train[:8 - len(test)], train[8 - len(test):]
        _setup_env()
        if _STOP.exists():
            raise RuntimeError("stopped")
        cfg = voice_io._cfg()
        choice = cfg.get("whisper_gpu_choice") or {}
        base = _personal().get("base") or _hf_base(choice.get("model") or cfg.get("whisper_model") or "small.en")
        MODELS.mkdir(parents=True, exist_ok=True)
        out = MODELS / f"whisper-personal-{time.strftime('%Y%m%d-%H%M')}"
        work = DIR / "work"
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        (work / "lines.json").write_text(json.dumps(
            [{"clip": str(CLIPS / r["clip"]), "text": r["text"]} for r in train], ensure_ascii=False), encoding="utf-8")
        _set("training", 10, f"Learning your voice from {len(train)} lines ({len(test)} kept aside to test it)")
        cmd = [str(_env_python()), str(BASE / "voice_train_learn.py"), "--lines", str(work / "lines.json"),
               "--base", base, "--out", str(out), "--work", str(work), "--stop-file", str(_STOP)]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(DIR),
                             creationflags=(_NO_WINDOW | _BELOW_NORMAL) if os.name == "nt" else 0, bufsize=1)
        _proc[0] = p
        err, res, tail = "", None, []
        for line in p.stdout:
            line = line.strip()
            tail = (tail + [line])[-15:]
            if line.startswith("PROGRESS "):
                _, pct, *msg = line.split(" ", 2)
                _set("training", 10 + int(pct) * 0.75, " ".join(msg))
            elif line.startswith("RESULT "):
                res = json.loads(line[7:])
            elif line.startswith("ERROR "):
                err = line[6:]
        p.wait()
        _proc[0] = None
        if _STOP.exists() or err == "stopped":
            _set("failed", 0, "Stopped. Nothing changed — he's still using the same model.")
            shutil.rmtree(out, ignore_errors=True)
            return
        if p.returncode != 0 or not res:
            (DIR / "last_error.txt").write_text("\n".join(tail), encoding="utf-8")
            raise RuntimeError(err or "training didn't finish")
        _test_and_switch(out, test, base, res)
        shutil.rmtree(work, ignore_errors=True)
    except Exception as e:
        _set("failed", 0, f"Couldn't finish: {str(e)[:200]}. Nothing changed — he's still using the same model.")
    finally:
        _proc[0] = None
        _STOP.unlink(missing_ok=True)


def _test_and_switch(out: Path, test: list[dict], base: str, res: dict):
    """The fair test: the lines kept out of training, through BOTH models exactly the way a command is heard.
    Switch only if the new one gets fewer words wrong, still hears his own test sentence, and isn't slower."""
    import shutil
    from faster_whisper import WhisperModel
    import voice_io
    _set("testing", 88, f"Testing it on {len(test)} lines it never learned from")
    st = voice_io._active_stream
    w = st.w
    gpu = bool(getattr(w, "on_gpu", False))
    cfg = voice_io._cfg()
    compute = ((cfg.get("whisper_gpu_choice") or {}).get("compute") or "float16") if gpu else "int8"
    new = WhisperModel(str(out), device="cuda" if gpu else "cpu", compute_type=compute,
                       **({} if gpu else {"cpu_threads": w.threads}))
    old = w.model
    e_old = e_new = n = 0
    t_old = t_new = 0.0
    examples = []
    for i, r in enumerate(test):
        a = _read(CLIPS / r["clip"])
        t = time.perf_counter()
        h_old = w._transcribe(old, a, careful=True)
        t_old += time.perf_counter() - t
        t = time.perf_counter()
        h_new = w._transcribe(new, a, careful=True)
        t_new += time.perf_counter() - t
        eo, en = word_errors(r["text"], h_old), word_errors(r["text"], h_new)
        e_old, e_new, n = e_old + eo, e_new + en, n + len(words(r["text"]))
        if eo != en and len(examples) < 3:
            examples.append({"line": r["text"], "before": h_old, "after": h_new})
        _set(pct=88 + 10 * (i + 1) / len(test))
    expected, sample = w._speech_sample()
    sane = w._similar(expected, w._transcribe(new, sample))
    result = {"errors_before": e_old, "errors_after": e_new, "words": n, "lines_tested": len(test),
              "lines_trained": res.get("lines"), "speed_before": round(t_old / len(test), 3),
              "speed_after": round(t_new / len(test), 3), "general_check": round(sane, 2), "examples": examples}
    pct = lambda e: min(100, round(100 * e / max(1, n)))
    better = e_new < e_old
    fast_enough = t_new <= t_old * 1.2 + 0.05 * len(test)
    if e_old == 0:
        verdict = "He already hears every one of those test lines perfectly, so there's nothing to improve — kept as is."
    elif not better:
        verdict = (f"The new model didn't beat the current one on your test lines ({pct(e_new)}% words wrong vs "
                   f"{pct(e_old)}%), so I kept the current one. Reading more lines usually fixes that.")
    elif sane < 0.75:
        verdict = "The new model got your lines right but started mishearing other speech, so I kept the current one."
    elif not fast_enough:
        verdict = "The new model hears you better but was slower, so I kept the current one."
    else:
        verdict = None
    if verdict:
        shutil.rmtree(out, ignore_errors=True)
        _set("kept", 100, verdict, result=result)
        return
    # switch: in use right now, and from now on
    prev = _personal()
    was = prev.get("was") or {"whisper_gpu_choice": cfg.get("whisper_gpu_choice"), "whisper_model": cfg.get("whisper_model")}
    w.backup = old                                       # (if the new one ever returns nothing, he falls back)
    w.model = new
    if gpu:
        voice_io._set_cfg("whisper_gpu_choice", {"model": str(out), "compute": compute})
    else:
        voice_io._set_cfg("whisper_model", str(out))
    PERSONAL.write_text(json.dumps({"path": str(out), "base": base, "was": was, "at": time.strftime("%Y-%m-%d %H:%M"),
                                    **result}, indent=1, ensure_ascii=False), encoding="utf-8")
    old_path = prev.get("path")
    if old_path and Path(old_path).exists() and Path(old_path) != out:
        shutil.rmtree(old_path, ignore_errors=True)       # only one trained model kept (the newest)
    _set("done", 100, f"Done — he now hears you better: {pct(e_old)}% of words wrong before, {pct(e_new)}% now "
                      f"(on {len(test)} lines he never trained on). "
                      + ("Same speed." if t_new <= t_old * 1.05 + 0.01 * len(test) else "About the same speed."),
         result=result)


def undo_personal() -> str:
    """Go back to the normal speech model."""
    from faster_whisper import WhisperModel
    import shutil
    import voice_io
    p = _personal()
    if not p:
        return "He's already using the normal speech model."
    was = p.get("was") or {}
    voice_io._set_cfg("whisper_gpu_choice", was.get("whisper_gpu_choice"))
    voice_io._set_cfg("whisper_model", was.get("whisper_model"))
    st = voice_io._active_stream
    try:
        w = st.w
        ch = was.get("whisper_gpu_choice") or {}
        if getattr(w, "on_gpu", False) and ch.get("model"):
            w.model = WhisperModel(ch["model"], device="cuda", compute_type=ch.get("compute") or "float16")
        else:
            w.model = WhisperModel(was.get("whisper_model") or "small.en", device="cpu", compute_type="int8",
                                   cpu_threads=w.threads)
    except Exception as e:
        print(f"[Train voice] undo: reload failed ({e}); it switches back on the next restart")
    PERSONAL.unlink(missing_ok=True)
    if p.get("path") and Path(p["path"]).is_dir() and Path(p["path"]).parent == MODELS:
        shutil.rmtree(p["path"], ignore_errors=True)
    return "Back to the normal speech model. Your recordings are kept, so you can learn again any time."


# ---------- starting it without the Train voice screen ----------
# The button was the only way in, so with the PC locked (or you away, on your phone) it couldn't be started at all.
# Same start_learn() as the button; these only add a way to ask for it and a report when it finishes.
REQUEST = BASE / "config" / "voice_learn_request.json"   # {"start": true} = start once, the next time he launches
_BUSY = ("setup", "training", "testing")


def _report_when_done():
    """Wait for the run to end, then say how it went on the phone (you asked from somewhere you can't see the screen)."""
    def watch():
        while _learn["phase"] in _BUSY:
            time.sleep(15)
        s = dict(_learn)
        msg = f"Voice training finished — {s['msg']}" if s["phase"] in ("done", "kept") else f"Voice training: {s['msg']}"
        print(f"[Train voice] finished ({s['phase']})")
        try:
            import phone_link
            if phone_link.configured():
                print("[Train voice] phone: " + phone_link.send_to_phone(action="message", text=msg))
        except Exception as e:
            print(f"[Train voice] couldn't message the phone: {e}")
    threading.Thread(target=watch, daemon=True, name="voice-learn-report").start()


def voice_training(action: str = "status", **_) -> str:
    a = (action or "status").lower().strip()
    s = learn_state()
    busy = s["phase"] in _BUSY
    done, need = progress()
    if a == "start":
        if busy:
            return f"Already learning their voice: {s['pct']}% — {s['msg']}"
        if done < need:
            return (f"NOT STARTED — they've read {done} lines and learning needs at least {need}. "
                    f"They read more on the Train voice screen.")
        start_learn()
        _report_when_done()
        return (f"Started learning their voice from {done} recorded lines. It runs in the background (spare power only) "
                f"and takes a while; Jarvis has to stay running. When it ends he messages their phone with how it "
                f"went. It only switches to the new model if it hears them better.")
    if a == "stop":
        if not busy:
            return "Nothing is training right now."
        stop_learn()
        return "Stopping the voice training. Nothing changes — he keeps the model he has."
    if busy:
        return f"Learning their voice: {s['pct']}% — {s['msg']}"
    if s["phase"] in ("done", "kept", "failed"):
        return f"Last voice training ({s['phase']}): {s['msg']}"
    p = _personal()
    have = (f" Using a trained model made {p.get('at', '?')} from {p.get('lines_trained', '?')} lines." if p else "")
    return f"Not training. {done} lines recorded (needs {need}).{have}"


def start_if_requested(wait_for_mic_s: int = 600):
    """At launch: if a start was asked for (config/voice_learn_request.json), start it ONCE.
    The request is switched off before starting, so a crash can't make him retrain on every launch.
    Waits for the mic listener first: the final test runs the clips through the live speech model."""
    def go():
        try:
            req = json.loads(REQUEST.read_text(encoding="utf-8"))
        except Exception:
            return
        if not req.get("start"):
            return
        import voice_io
        t0 = time.time()
        while getattr(voice_io, "_active_stream", None) is None and time.time() - t0 < wait_for_mic_s:
            time.sleep(5)
        time.sleep(30)                                     # let the startup jobs settle
        try:
            REQUEST.write_text(json.dumps({"start": False, "started_at": time.strftime("%Y-%m-%d %H:%M")}),
                               encoding="utf-8")
        except Exception as e:
            print(f"[Train voice] couldn't clear the start request, not starting (it would repeat): {e}")
            return
        if getattr(voice_io, "_active_stream", None) is None:
            print("[Train voice] the mic listener never started, so the test can't run — not starting.")
            return
        print("[Train voice] starting (asked for at launch): " + voice_training("start"))
    threading.Thread(target=go, daemon=True, name="voice-learn-request").start()


DECLARATIONS = [{
    "name": "voice_training",
    "description": ("Teach his speech-to-text the user's voice from the lines they read on the Train voice screen. "
                    "'Start learning my voice' / 'train my voice now' = start (works from the phone or with the PC "
                    "locked — no screen needed). 'How's the voice training going?' = status. 'Stop training' = stop. "
                    "Reading new lines still needs the Train voice screen."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "start | status | stop"}}, "required": ["action"]},
}]
TOOLS = {"voice_training": voice_training}
