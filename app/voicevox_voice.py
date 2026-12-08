"""VOICEVOX as a voice for the attitude modes (experimental, owner only for now).

Nov 22 (owner): "Ok let's use voice vox, it doesn't need to be perfect cause it's an experimental setting", then
"could we make it way smaller if we only include like the voices we need?" -> not the 1.68 GB engine but
voicevox_core (the library inside it), run right here in Jarvis's process:
    voicevox_core/                       (downloaded by Jarvis, ui_voicevox.py; he accepts the voices' terms himself)
        onnxruntime/lib/                 the speech runtime
        dict/open_jtalk_dic_utf_8-1.11/  the Japanese pronunciation dictionary
        models/vvms/*.vvm                voice files (later: only the one with the voice he picks)
VOICEVOX speaks Japanese, so English words are turned into katakana first (the e2k package, which the VOICEVOX
app itself uses for this): English comes out with a Japanese accent. That's expected.

Credit (the voices' terms): "VOICEVOX:四国めたん" etc. is shown in Settings next to the switch.
Default voice: 四国めたん (Shikoku Metan), style ツンツン (tsun-tsun), id 6, in 0.vvm.
"""
import os
import re
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent
DIR = BASE / "voicevox_core"
DICT = DIR / "dict" / "open_jtalk_dic_utf_8-1.11"
VVMS = DIR / "models" / "vvms"
ORT_LIB = DIR / "onnxruntime" / "lib"
DEFAULT_STYLE = 6                        # 四国めたん ツンツン
CREDIT = {2: "四国めたん", 0: "四国めたん", 6: "四国めたん", 4: "四国めたん",
          3: "ずんだもん", 1: "ずんだもん", 7: "ずんだもん", 5: "ずんだもん"}

_lock = threading.Lock()
_syn = None
_loaded: set = set()                     # vvm files already loaded
_style_file: dict = {}                   # style id -> vvm path
_e2k = None
_e2k_cache: dict = {}
_why = [""]


def files_ready() -> bool:
    return DICT.exists() and ORT_LIB.exists() and VVMS.exists() and any(VVMS.glob("*.vvm"))


def available() -> bool:
    if not files_ready():
        _why[0] = "VOICEVOX isn't downloaded yet"
        return False
    try:
        import voicevox_core  # noqa: F401
    except Exception:
        _why[0] = "the VOICEVOX library isn't installed"
        return False
    return True


def why_not() -> str:
    return _why[0]


def style_id() -> int:
    """The style for the attitude that's on (Nov 22: tsundere = tsun-tsun 6, mommy = sweet 0), else the saved one."""
    try:
        import json
        d = json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
        try:
            import attitude
            st = (attitude.MODES.get(str(d.get("attitude") or "").lower()) or {}).get("voice") or {}
            if "voicevox" in st:
                return int(st["voicevox"])
        except Exception:
            pass
        return int(d.get("voicevox_style", DEFAULT_STYLE))
    except Exception:
        return DEFAULT_STYLE


def credit() -> str:
    return f"VOICEVOX:{CREDIT.get(style_id(), 'VOICEVOX')}"


def _threads() -> int:
    """Half the cores (at least 2): the Nov 21 freeze was a voice taking every core."""
    return max(2, (os.cpu_count() or 4) // 2)


def _synth():
    global _syn
    if _syn is not None:
        return _syn
    from voicevox_core.blocking import Onnxruntime, OpenJtalk, Synthesizer
    name = getattr(Onnxruntime, "LIB_VERSIONED_FILENAME", None) or Onnxruntime.LIB_RECOMMENDED_VERSIONED_FILENAME
    ort = Onnxruntime.load_once(filename=str(ORT_LIB / name))
    _syn = Synthesizer(ort, OpenJtalk(str(DICT)), cpu_num_threads=_threads())
    return _syn


def styles() -> list:
    """Every voice in the downloaded files: [(character, style name, id, vvm file name)]."""
    from voicevox_core.blocking import VoiceModelFile
    out = []
    for f in sorted(VVMS.glob("*.vvm")):
        try:
            with VoiceModelFile.open(str(f)) as m:
                for ch in m.metas:
                    for st in ch.styles:
                        out.append((ch.name, st.name, st.id, f.name))
                        _style_file[st.id] = f
        except Exception as e:
            print(f"[VOICEVOX] couldn't read {f.name}: {e}")
    return out


def _ensure_style(sid: int):
    from voicevox_core.blocking import VoiceModelFile
    syn = _synth()
    if sid not in _style_file:
        styles()
    f = _style_file.get(sid)
    if f is None:
        raise RuntimeError(f"no downloaded voice has style {sid}")
    if f not in _loaded:
        with VoiceModelFile.open(str(f)) as m:
            syn.load_voice_model(m)
        _loaded.add(f)
    return syn


def warm() -> bool:
    """Load the runtime, the dictionary and the chosen voice now (so his first line isn't slow)."""
    try:
        _run_job({"warm": True, "sid": style_id()})
        _wk["warm"] = True
        return True
    except Exception as e:
        print(f"[VOICEVOX] not ready: {e}")
        return False


def ready() -> bool:
    """Is her voice loaded (in its own process, or here)?"""
    p = _wk["p"]
    return _syn is not None or bool(_wk["warm"] and p is not None and p.poll() is None)


# ── her voice in its own process (Nov 23, owner: "the orb and menu lag when jap voice speaks or is about to") ─────
#    Making her voice keeps Python busy for a moment per sentence, and while it ran inside Jarvis his window couldn't
#    draw (the orb and menus stuttered just before she spoke and while the next sentence was made). Now a small
#    helper process (this file with --worker, no window) loads the voice and makes the sound; Jarvis just waits for
#    the result, which leaves his window free. If the helper can't start, it's made here as before.
_wk = {"p": None, "lock": threading.Lock(), "failed": 0.0, "warm": False}


def _synth_local(job: dict) -> bytes:
    """Make one sentence's sound where the voice is loaded (the helper process, or here as a fallback)."""
    sid = int(job["sid"])
    syn = _ensure_style(sid)
    if job.get("warm"):
        return b""
    kana, flags = job.get("kana") or "", job.get("flags") or []
    if kana:
        try:
            q = syn.create_audio_query_from_kana(kana, sid)
            q.speed_scale = job.get("speed", EN_SPEED)
            moras = [mo for ap in q.accent_phrases for mo in ap.moras]
            if len(moras) == len(flags):
                for mo, f in zip(moras, flags):
                    if f and mo.vowel_length:
                        mo.vowel_length = max(0.02, mo.vowel_length * job.get("short", SHORT_VOWEL))
            return syn.synthesis(q, sid)
        except Exception as e:
            print(f"[VOICEVOX] couldn't read {kana!r} ({e}); the plain way instead")
    return syn.tts(job["text"], sid)


def _worker():
    import subprocess
    import sys
    import time
    p = _wk["p"]
    if p is not None and p.poll() is None:
        return p
    if time.time() - _wk["failed"] < 60:
        return None
    try:
        p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker"], cwd=str(BASE),
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             creationflags=0x08000000 if os.name == "nt" else 0)    # (no window)
        _wk["p"], _wk["warm"] = p, False
        return p
    except Exception as e:
        _wk["failed"] = time.time()
        print(f"[VOICEVOX] helper process didn't start ({e}); making the voice here")
        return None


def _read(f, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = f.read(n - len(buf))
        if not chunk:
            raise RuntimeError("the helper process closed")
        buf += chunk
    return bytes(buf)


def _run_job(job: dict) -> bytes:
    import json
    import time
    with _wk["lock"]:
        p = _worker()
        if p is not None:
            try:
                p.stdin.write((json.dumps(job, ensure_ascii=False) + "\n").encode("utf-8"))
                p.stdin.flush()
                head = json.loads(p.stdout.readline() or b"null")
                if head is None:
                    raise RuntimeError("the helper process ended")
                if head.get("ok"):
                    return _read(p.stdout, int(head.get("n", 0)))
                raise ValueError(head.get("err") or "failed")
            except ValueError:
                raise                                    # (the voice itself failed: same here, don't redo it)
            except Exception as e:
                print(f"[VOICEVOX] helper process: {e}; making the voice here")
                try:
                    p.kill()
                except Exception:
                    pass
                _wk["p"], _wk["warm"], _wk["failed"] = None, False, time.time()
    with _lock:
        return _synth_local(job)


def _worker_main():
    """The helper process: one JSON job per line in, a JSON header line + the WAV bytes out."""
    import json
    import sys
    out = sys.stdout.buffer
    sys.stdout = open(os.devnull, "w", encoding="utf-8")    # (prints must never get into the sound)
    for line in sys.stdin.buffer:
        if not line.strip():
            continue
        try:
            data = _synth_local(json.loads(line))
            head = {"ok": True, "n": len(data)}
        except Exception as e:
            data, head = b"", {"ok": False, "err": str(e)[:300]}
        out.write((json.dumps(head) + "\n").encode("utf-8"))
        out.write(data)
        out.flush()


_PUNCT = {".": "。", ",": "、", "?": "？", "!": "！", ":": "、", ";": "、"}
# Nov 22: "make them say baka only when in japanese but dummy and baka when in english": the Japanese voice says
# "baka" for "dummy" (the English voices keep both).
_JP_WORDS = {"dummy": "バカ", "dummies": "バカ", "baka": "バカ"}
_CONTRACT = {"i'll": "アイル", "i'm": "アイム", "i've": "アイブ", "i'd": "アイド", "it's": "イッツ", "that's": "ザッツ",
             "what's": "ワッツ", "there's": "ゼアズ", "let's": "レッツ", "don't": "ドント", "doesn't": "ダズント",
             "didn't": "ディドゥント", "can't": "キャント", "won't": "ウォント", "isn't": "イズント", "aren't": "アーント",
             "wasn't": "ワズント", "you're": "ユア", "you'll": "ユール", "you've": "ユーブ", "we're": "ウィア",
             "they're": "ゼア", "he's": "ヒーズ", "she's": "シーズ", "couldn't": "クドゥント", "shouldn't": "シュドゥント",
             "wouldn't": "ウドゥント", "haven't": "ハブント", "here's": "ヒアズ", "who's": "フーズ"}
_STUTTER = re.compile(r"\b([A-Za-z])-(?=\1)", re.I)       # "B-baka", "W-what": the stutter is dropped


def _kata(word: str) -> str:
    global _e2k
    w = word.lower().replace("\u2019", "'")
    if w in _JP_WORDS:
        return _JP_WORDS[w]
    if w in _CONTRACT:
        return _CONTRACT[w]
    w = w.replace("'", "")
    if w in _e2k_cache:
        return _e2k_cache[w]
    if _e2k is None:
        from e2k import C2K
        _e2k = C2K()
    k = _e2k(w) or word
    _e2k_cache[w] = k
    return k


def to_japanese(text: str) -> str:
    """English words -> katakana; Japanese, numbers and pauses kept. ("Hmph. Fine." -> "フン。ファイン。")"""
    out = []
    for tok in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?|\d+|[.,?!:;]|[^\sA-Za-z\d.,?!:;]+", _STUTTER.sub("", (text or "").replace("\u2019", "'"))):
        if re.match(r"[A-Za-z]", tok):
            out.append(_kata(tok))
        elif tok in _PUNCT:
            out.append(_PUNCT[tok])
        else:
            out.append(tok)
    return "".join(out)


# ── English, as close as VOICEVOX can get (Nov 22: "could you turn the voicevox into english somehow at least try")
#    VOICEVOX only has Japanese sounds, so it can't speak real English. What's tried here: every English word is
#    its own phrase with the stress Japanese speakers give that loanword (e2k's accent model, the one the VOICEVOX
#    app uses for English), numbers read in English ("30" = "thirty", not "sanjuu"), short capitals spelled out
#    ("PC" = "pee-see"), stutters dropped, and a slightly quicker pace. Falls back to the plain way if anything
#    in a sentence can't be read like this (Japanese text, a sound VOICEVOX doesn't have).
_acc = None
_LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", ["エー", "ビー", "シー", "ディー", "イー", "エフ", "ジー", "エイチ", "アイ",
                                                    "ジェー", "ケー", "エル", "エム", "エヌ", "オー", "ピー", "キュー", "アール",
                                                    "エス", "ティー", "ユー", "ブイ", "ダブリュー", "エックス", "ワイ", "ゼット"]))
_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
_SMALL = set("ァィゥェォャュョヮ")
EN_SPEED = 1.08


def _num_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    if n < 1000:
        return _ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " " + _num_words(n % 100))
    if n < 1_000_000:
        return _num_words(n // 1000) + " thousand" + ("" if n % 1000 == 0 else " " + _num_words(n % 1000))
    return " ".join(_ONES[int(c)] for c in str(n))


def _moras(kana: str) -> list:
    out = []
    for ch in kana:
        if ch in _SMALL and out:
            out[-1] += ch
        else:
            out.append(ch)
    return out


_VOWEL = {}
for _v, _row in (("ア", "アカサタナハマヤラワガザダバパァャヮ"), ("イ", "イキシチニヒミリギジヂビピィ"),
                 ("ウ", "ウクスツヌフムユルグズヅブプゥュヴ"), ("エ", "エケセテネヘメレゲゼデベペェ"),
                 ("オ", "オコソトノホモヨロヲゴゾドボポォョ")):
    for _c in _row:
        _VOWEL[_c] = _v
_FIX = str.maketrans({"ヂ": "ジ", "ヅ": "ズ", "ヲ": "オ", "ヰ": "イ", "ヱ": "エ", "ヵ": "カ", "ヶ": "ケ"})


def _plain_kana(kana: str) -> str:
    """VOICEVOX's notation has no "ー": a long vowel is written as the vowel itself (ドゥー -> ドゥウ)."""
    out = ""
    for ch in kana.translate(_FIX):
        if ch == "ー":
            v = _VOWEL.get(out[-1]) if out else None
            out += v or ""
        else:
            out += ch
    return out


def _accented(kana: str, word: str) -> str:
    """Katakana with VOICEVOX's accent mark after the stressed mora (a flat word: at the end)."""
    global _acc
    m = _moras(_plain_kana(kana))
    if not m:
        return ""
    h = 0
    try:
        if word.lower() in _JP_WORDS:
            h = 1                                        # (バ'カ)
        else:
            if _acc is None:
                from e2k import AccentPredictor
                _acc = AccentPredictor()
            h = int(_acc(kana))
    except Exception:
        h = 0
    if h < 1 or h > len(m):
        h = len(m)
    return "".join(m[:h]) + "'" + "".join(m[h:])


# Nov 22 ("can you just replicate english with japanese sounds"): Japanese adds a vowel after a lone consonant
# ("it" = i-tto, "like" = ra-i-ku, "stop" = su-to-ppu). Those added vowels are made very short, so the word ends
# (or the cluster runs) almost like the English consonant: "it" ~ "it", "like" ~ "laik", "stop" ~ "stop".
_ADDED = set("トドクグスズフブプツルムヴチジシ")
_CLUSTER = {"ス": "s", "フ": "f", "ク": "ck", "プ": "p", "ト": "t", "ド": "d", "グ": "g", "ブ": "b"}
SHORT_VOWEL = 0.3


def _added_vowels(word: str, m: list) -> list:
    """Which moras of the word's katakana are only there for a vowel Japanese had to add."""
    w = re.sub(r"[^a-z]", "", word.lower())
    flags = [False] * len(m)
    if not w or not m or word.lower() in _JP_WORDS or (word.isupper() and len(word) > 1):
        return flags
    ends_consonant = w[-1] not in "aeiouy" or (w[-1] == "e" and len(w) > 3 and w[-2] not in "aeiouy")
    if ends_consonant and m[-1] in _ADDED:
        flags[-1] = True
    for i in range(len(m) - 1):
        letters = _CLUSTER.get(m[i])
        if letters and m[i + 1][0] not in "アイウエオッンー" and \
                any(l + c for l in letters for c in "lrtpkmnwc" if (l + c) in w):
            flags[i] = True
    return flags


def to_kana_marks(text: str) -> tuple:
    """(an English sentence in VOICEVOX's kana notation, which moras get a very short vowel), or ("", [])."""
    t = _STUTTER.sub("", (text or "").replace("\u2019", "'"))
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", t):
        return "", []                                    # (Japanese in it: the plain way reads that better)
    t = re.sub(r"\d+", lambda m_: " " + _num_words(int(m_.group(0))) + " ", t)
    phrases, flags, end_q = [], [], False
    for tok in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?|[.,?!:;]", t):
        if tok[0].isalpha():
            if tok.isupper() and 2 <= len(tok) <= 5 and tok.lower() not in _JP_WORDS:
                k = "".join(_LETTERS[c] for c in tok)
            else:
                k = _kata(tok)
            k = re.sub(r"[^\u30a0-\u30ff]", "", k)
            if k:
                ph = _accented(k, tok)
                if ph:
                    phrases.append(("/", ph))
                    flags += _added_vowels(tok, _moras(_plain_kana(k)))
        elif phrases:
            if tok == "?":
                end_q = True
            phrases[-1] = ("、", phrases[-1][1])
    if not phrases:
        return "", []
    out = ""
    for i, (sep, ph) in enumerate(phrases):
        out += ph + ("" if i == len(phrases) - 1 else sep)
    return out + ("？" if end_q else ""), flags


def english_on() -> bool:
    """Nov 22: "Attempt English" under the Japanese voice (on: the closer-to-English reading; off: plain Japanese,
    as at first)."""
    try:
        import json
        return bool(json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8")).get(
            "voicevox_english", True))
    except Exception:
        return True


def set_english(on: bool) -> str:
    import json
    cfg = BASE / "config" / "api_keys.json"
    try:
        d = json.loads(cfg.read_text(encoding="utf-8"))
    except Exception:
        return "NOT changed: couldn't read his settings."
    d["voicevox_english"] = bool(on)
    cfg.write_text(json.dumps(d, indent=4), encoding="utf-8")
    return ""


# Nov 23 (owner: "when you dont have attempt english mode on for the jappenese voice it still sounds like shes trying
# so make it where shes normal like fully speaking japeneese like she natually does but dont change the english
# attempt mode"): with Attempt English off, each line is put into natural spoken Japanese first (the AI's fast model;
# the chat text stays English), so she speaks real Japanese. No AI / it fails: the katakana reading, as before.
_JA_SYSTEM = ("Put the line into natural, casual spoken Japanese, the way a Japanese anime girl would say it. Keep the "
              "speaker's tone and attitude (teasing, flustered, sweet, annoyed...). 'Dummy' or 'idiot' = バカ. Names "
              "and app names in katakana. Reply with ONLY the Japanese line: no quotes, no romaji, no notes.")
_ja_cache: dict = {}


def to_real_japanese(sentence: str) -> str:
    """An English line -> natural Japanese for her to say ("" if it can't be done). Japanese stays as it is."""
    s = " ".join((sentence or "").split())
    if not re.search(r"[A-Za-z]", s):
        return s
    if s in _ja_cache:
        return _ja_cache[s]
    import claude_client
    out = claude_client.complete(s, system=_JA_SYSTEM, max_tokens=300)
    out = claude_client.strip_fences(out or "").strip().strip('"\u201c\u201d')
    if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", out):
        return ""                                        # (no Japanese came back)
    out = to_japanese(out)                               # (any English word left: katakana)
    if len(_ja_cache) > 400:
        _ja_cache.clear()
    _ja_cache[s] = out
    return out


def speak_wav(sentence: str) -> bytes:
    """One sentence -> WAV bytes (24 kHz mono) in the chosen voice."""
    ja = ""
    if not english_on():
        try:
            ja = to_real_japanese(sentence)              # (before the lock: the voice isn't held up meanwhile)
        except Exception as e:
            print(f"[VOICEVOX] couldn't put it into Japanese ({str(e)[:80]}); the katakana reading instead")
    kana, flags = "", []
    try:
        if english_on():
            kana, flags = to_kana_marks(sentence)
    except Exception as e:
        print(f"[VOICEVOX] English reading failed ({e}); the plain way instead")
    return _run_job({"sid": style_id(), "text": ja or to_japanese(sentence), "kana": kana, "flags": list(flags),
                     "speed": EN_SPEED, "short": SHORT_VOWEL})


# ── getting it (Nov 22, second version) ─────────────────────────────────────────────────────────────────────────
#    The first version ran VOICEVOX's own downloader, which opened a black console window that showed the terms as
#    unreadable boxes. His words: "this should have a ui not code never show code". Now Jarvis downloads the same
#    pieces himself, from the same GitHub releases VOICEVOX's downloader uses, and his own window (ui_voicevox.py)
#    shows the terms readably, with Accept and Decline, then a progress bar. No console windows.
#    Each file is checked against the fingerprint GitHub publishes for it (sha256), or its size when there is none.
CORE_VER = "0.17.0"
VVM_TAG = "0.16.4"                                    # (the newest voice release VOICEVOX's 0.17.0 downloader takes)
ORT_TAG = "voicevox_onnxruntime-1.17.3"
ORT_ASSET = "voicevox_onnxruntime-win-x64-1.17.3.tgz"
DICT_REPO, DICT_TAG, DICT_ASSET = "r9y9/open_jtalk", "v1.11.1", "open_jtalk_dic_utf_8-1.11.tar.gz"
WHEEL = f"voicevox_core-{CORE_VER}-cp310-abi3-win_amd64.whl"
DEFAULT_VVM = "0.vvm"                                 # (holds 四国めたん, style 6)
E2K = "e2k==0.8.1"
E2K_SHA = "0092d4572b3c846a4e5a7492a179eb2c5ee4f198df3279f17e8cae232b09db9f"      # (matches PyPI's)
DL = DIR / "_downloads"
ACCEPTED = BASE / "config" / "voicevox_terms.json"
_setup = {"busy": False, "step": "", "got": 0, "total": 0, "cancel": False, "result": None}


class Cancelled(Exception):
    pass


def setting_up() -> str:
    """What the setup is doing right now ("" when it isn't running)."""
    if not _setup["busy"]:
        return ""
    t = _setup["total"]
    pct = f" ({int(100 * _setup['got'] / t)}%)" if t else ""
    return f"{_setup['step']}{pct}"


def progress() -> dict:
    return dict(_setup)


def cancel():
    _setup["cancel"] = True


def _release(repo: str, tag: str) -> dict:
    import requests
    r = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", timeout=30,
                     headers={"Accept": "application/vnd.github+json", "User-Agent": "JarvisMK"})
    if r.status_code == 403 and "rate limit" in r.text.lower():
        raise RuntimeError("GitHub says too many requests from this network right now. Try again in an hour")
    r.raise_for_status()
    return r.json()


def _asset(rel: dict, name: str) -> dict:
    for a in rel.get("assets") or []:
        if a.get("name") == name:
            d = str(a.get("digest") or "")
            return {"name": name, "url": a["browser_download_url"], "size": int(a.get("size") or 0),
                    "sha": d.split(":", 1)[1].lower() if d.startswith("sha256:") else ""}
    raise RuntimeError(f"{name} isn't on VOICEVOX's download page any more")


def _get_text(a: dict) -> str:
    import requests
    r = requests.get(a["url"], timeout=60)
    r.raise_for_status()
    return r.content.decode("utf-8", "replace")


def _ort_terms(body: str) -> str:
    import html
    m = re.search(r"<pre data-voicevox-onnxruntime-terms><code>(.*?)</code></pre>", body or "", re.S)
    return html.unescape(m.group(1)).strip() if m else ""


def _voice_rows(readme: str) -> list:
    """The voices' README table: [(file, character, style, id)]."""
    out = []
    for m in re.finditer(r"^\|\s*(\S+\.vvm)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|", readme or "", re.M):
        out.append((m.group(1), m.group(2), m.group(3), int(m.group(4))))
    return out


def vvm_for(readme: str, sid: int) -> str:
    return next((f for f, _, _, i in _voice_rows(readme) if i == sid), "")


def voice_name(readme: str, sid: int) -> str:
    return next((c for _, c, _, i in _voice_rows(readme) if i == sid), "")


def _ort_ready() -> bool:
    return ORT_LIB.exists() and any(ORT_LIB.glob("*onnxruntime*.dll"))


def get_plan() -> dict:
    """What has to be downloaded, and the terms to show first. Slow (asks GitHub): call it off the window's thread.
    {"terms": [(title, text)], "files": [{name, url, size, sha, kind, label}], "total": bytes}"""
    vrel = _release("VOICEVOX/voicevox_vvm", VVM_TAG)
    orel = _release("VOICEVOX/onnxruntime-builder", ORT_TAG)
    terms_a, readme_a = _asset(vrel, "TERMS.txt"), _asset(vrel, "README.txt")
    terms = [("Voices", _get_text(terms_a))]
    ot = _ort_terms(orel.get("body", ""))
    if ot:
        terms.append(("Speech runtime", ot))
    files = []
    if not _ort_ready():
        files.append(dict(_asset(orel, ORT_ASSET), kind="ort", label="Speech runtime"))
    if not DICT.exists():
        files.append(dict(_asset(_release(DICT_REPO, DICT_TAG), DICT_ASSET), kind="dict",
                          label="Pronunciation dictionary"))
    # Nov 22 ("make the download only download with the single voice not all 26, if i want to add more later they
    # will need to install that single voice"): only the voice file that holds the chosen voice (0.vvm for
    # Shikoku Metan), found from the voices' README table ("| 0.vvm | 四国めたん | ツンツン | 6 |")
    readme = _get_text(readme_a)
    vvm = vvm_for(readme, style_id()) or DEFAULT_VVM
    have = VVMS / vvm
    a = _asset(vrel, vvm)
    if not (have.exists() and have.stat().st_size == a["size"]):
        files.append(dict(a, kind="vvm", label="Voice"))
    vvms = [vvm]
    try:
        import voicevox_core  # noqa: F401
    except Exception:
        files.append(dict(_asset(_release("VOICEVOX/voicevox_core", CORE_VER), WHEEL), kind="wheel",
                          label="VOICEVOX library"))
    return {"terms": terms, "files": files, "total": sum(f["size"] for f in files),
            "readme": readme, "terms_txt": terms[0][1], "vvm_count": len(vvms), "voice": voice_name(readme, style_id())}


def _download(f: dict, got0: int) -> Path:
    """One file into _downloads, checked against its published fingerprint (or size)."""
    import hashlib
    import requests
    DL.mkdir(parents=True, exist_ok=True)
    out = DL / f["name"]
    if out.exists() and out.stat().st_size == f["size"]:            # (finished last time, then cancelled)
        if not f["sha"] or hashlib.sha256(out.read_bytes()).hexdigest() == f["sha"]:
            _setup["got"] = got0 + f["size"]
            return out
    part = out.with_name(out.name + ".part")
    h = hashlib.sha256()
    n = 0
    with requests.get(f["url"], stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(part, "wb") as fh:
            for chunk in r.iter_content(1 << 16):
                if _setup["cancel"]:
                    raise Cancelled()
                fh.write(chunk)
                h.update(chunk)
                n += len(chunk)
                _setup["got"] = got0 + n
    if f["size"] and n != f["size"]:
        raise RuntimeError(f"{f['name']} came down incomplete ({n} of {f['size']} bytes)")
    if f["sha"] and h.hexdigest() != f["sha"]:
        raise RuntimeError(f"{f['name']} didn't match its published fingerprint, so it wasn't used")
    os.replace(part, out)
    return out


def _unpack(tgz: Path, dest: Path, strip: bool):
    """Unpack a .tgz into dest (into a side folder first, so a half-unpacked one never looks finished). Only plain
    files and folders, and only inside dest."""
    import shutil
    import tarfile
    tmp = dest.with_name(dest.name + "_unpacking")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with tarfile.open(tgz, "r:gz") as t:
        for m in t.getmembers():
            parts = [p for p in m.name.replace("\\", "/").split("/") if p not in ("", ".")]
            if strip:
                parts = parts[1:]
            if not parts or ".." in parts or ":" in parts[0]:
                continue
            target = tmp.joinpath(*parts)
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif m.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                with t.extractfile(m) as src, open(target, "wb") as fh:
                    shutil.copyfileobj(src, fh)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():                                    # (an earlier, broken attempt)
        _recycle(dest)
    os.replace(tmp, dest)


def _recycle(p: Path):
    """To the Recycle Bin (his rule: nothing is deleted for good). send2trash, else Windows' own shell call."""
    try:
        try:
            import send2trash
            send2trash.send2trash(str(p))
            return
        except ImportError:
            pass
        import ctypes
        from ctypes import wintypes

        class _OP(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", ctypes.c_uint), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAny", wintypes.BOOL),
                        ("hMap", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
        op = _OP(None, 3, str(p) + "\0", None, 0x40 | 0x10 | 0x4 | 0x400, False, None, None)   # delete, allow undo
        if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) != 0 or p.exists():
            raise OSError("the Recycle Bin didn't take it")
    except Exception as e:
        print(f"[VOICEVOX] couldn't move {p.name} to the Recycle Bin: {e}")


def _pip(*args):
    import subprocess
    import sys
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":
        py = py.with_name("python.exe")
    q = subprocess.run([str(py), "-m", "pip", "--disable-pip-version-check", *args], capture_output=True, text=True,
                       timeout=900, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if q.returncode != 0:
        raise RuntimeError("couldn't install it: " + ((q.stderr or q.stdout).strip().splitlines() or ["?"])[-1][:200])


def install(plan: dict, done=None):
    """Download and set up everything in the plan, in the background (he accepted the terms in Jarvis's window).
    done(ok, message) when finished. progress() / setting_up() say how far it is."""
    if _setup["busy"]:
        return False
    _setup.update(busy=True, step="Starting…", got=0, total=plan["total"], cancel=False, result=None)

    def run():
        import hashlib
        import json
        import time
        ok, msg = False, ""
        try:
            ACCEPTED.parent.mkdir(exist_ok=True)
            ACCEPTED.write_text(json.dumps({"accepted": time.strftime("%Y-%m-%d %H:%M"), "voices": VVM_TAG,
                                            "runtime": ORT_TAG}), encoding="utf-8")
            got = 0
            vv = [f for f in plan["files"] if f["kind"] == "vvm"]
            for f in plan["files"]:
                if f["kind"] == "vvm":
                    _setup["step"] = "Downloading the voice" if len(vv) == 1 else \
                        f"Downloading voices: {vv.index(f) + 1} of {len(vv)}"
                else:
                    _setup["step"] = f"Downloading the {f['label'].lower()}" if f["kind"] != "wheel" else \
                        "Downloading the VOICEVOX library"
                path = _download(f, got)
                got += f["size"]
                _setup["got"] = got
                if f["kind"] == "ort":
                    _setup["step"] = "Unpacking the speech runtime"
                    _unpack(path, DIR / "onnxruntime", strip=True)
                elif f["kind"] == "dict":
                    _setup["step"] = "Unpacking the pronunciation dictionary"
                    _unpack(path, DIR / "dict", strip=False)
                elif f["kind"] == "vvm":
                    VVMS.mkdir(parents=True, exist_ok=True)
                    os.replace(path, VVMS / f["name"])
                elif f["kind"] == "wheel":
                    _setup["step"] = "Installing the VOICEVOX library"
                    _pip("install", "--no-deps", str(path))
            try:                                         # (VOICEVOX's downloader keeps these next to the voices)
                (DIR / "models" / "TERMS.txt").write_text(plan.get("terms_txt", ""), encoding="utf-8")
                (DIR / "models" / "README.txt").write_text(plan.get("readme", ""), encoding="utf-8")
            except Exception:
                pass
            try:
                import e2k  # noqa: F401
            except Exception:
                _setup["step"] = "Installing the English-to-Japanese helper"
                DL.mkdir(parents=True, exist_ok=True)
                _pip("download", "--no-deps", "-d", str(DL), E2K)
                whl = next(DL.glob("e2k-0.8.1-*.whl"), None)
                if whl is None or hashlib.sha256(whl.read_bytes()).hexdigest() != E2K_SHA:
                    raise RuntimeError("e2k didn't match its published fingerprint, so it wasn't installed")
                _pip("install", str(whl))
            import importlib
            importlib.invalidate_caches()
            ok = available()
            msg = "VOICEVOX is ready." if ok else f"VOICEVOX still isn't ready: {why_not()}."
            if ok and DL.exists():
                _recycle(DL)                             # (the downloaded archives; everything is unpacked now)
        except Cancelled:
            msg = "Stopped. What's already downloaded is kept for next time."
        except Exception as e:
            msg = f"VOICEVOX setup stopped: {e}."
        finally:
            _setup.update(busy=False, step="", result=(ok, msg))
            print(f"[VOICEVOX] {msg}")
            if done:
                try:
                    done(ok, msg)
                except Exception:
                    pass
    threading.Thread(target=run, daemon=True, name="voicevox-setup").start()
    return True


def is_on() -> bool:
    try:
        import json
        return bool(json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8")).get("voicevox_on"))
    except Exception:
        return False


def set_on(on: bool) -> str:
    """The Settings switch (under Attitude, below "Anime girl voice")."""
    import json
    if on and not available():
        return f"NOT changed: {why_not()}."
    cfg = BASE / "config" / "api_keys.json"
    try:
        d = json.loads(cfg.read_text(encoding="utf-8"))
    except Exception:
        return "NOT changed: couldn't read his settings."
    d["voicevox_on"] = bool(on)
    cfg.write_text(json.dumps(d, indent=4), encoding="utf-8")
    if on:
        try:
            import voice_io
            voice_io.warm_local_voice()
            why = voice_io.voicevox_why_not()
            print("[VOICEVOX] on" + (f", but not speaking yet: {why}" if why else ": she speaks with it now"))
        except Exception as e:
            print(f"[VOICEVOX] on, but the voice didn't load: {e}")
    return ""


if __name__ == "__main__" and "--worker" in __import__("sys").argv:
    _worker_main()
