"""One-time installer for Jarvis's Kokoro voice. Jarvis starts this and closes himself, so no files
are in use; when it's done it starts Jarvis again. Log: install_voice_log.txt

Safe by design:
  1. downloads the voice model (~350 MB from GitHub)
  2. tries a gentle install first (no upgrades to numpy / onnxruntime)
  3. if Kokoro can't speak that way, tries the full install
  4. after each step checks that Kokoro speaks AND that the wake word + speech recognition still load;
     if the full install breaks anything, puts the old versions back and keeps the old voice
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
LOG = open(BASE / "install_voice_log.txt", "w", encoding="utf-8")
CFG = BASE / "config" / "api_keys.json"
KDIR = BASE / "models" / "kokoro"
FILES = {"kokoro-v1.0.onnx": 300_000_000, "voices-v1.0.bin": 25_000_000}
URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
PY = Path(sys.executable).with_name("python.exe") if os.name == "nt" else Path(sys.executable)
PYW = Path(sys.executable).with_name("pythonw.exe") if os.name == "nt" else Path(sys.executable)
NOWIN = 0x08000000 if os.name == "nt" else 0


def log(*a):
    LOG.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    LOG.flush()


def set_cfg(**kw):
    try:
        data = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data.update(kw)
    CFG.write_text(json.dumps(data, indent=4), encoding="utf-8")


def run(args, timeout=1800):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=NOWIN)
    log(f"$ {' '.join(map(str, args[2:]))} -> {r.returncode}")
    if r.returncode != 0:
        log("   ", (r.stderr or r.stdout or "")[-600:].replace("\n", "\n    "))
    return r.returncode == 0


def pip(*args):
    return run([str(PY), "-m", "pip", "install", "-q", "--disable-pip-version-check", *args])


def version(pkg):
    r = subprocess.run([str(PY), "-c", f"from importlib.metadata import version; print(version('{pkg}'))"],
                       capture_output=True, text=True, creationflags=NOWIN)
    return r.stdout.strip() if r.returncode == 0 else None


CORE_CHECK = r"""
import numpy, onnxruntime, av, sounddevice, ctranslate2
from faster_whisper import WhisperModel
import openwakeword
from openwakeword.model import Model
try:
    allp = openwakeword.get_pretrained_model_paths("onnx")
except TypeError:
    allp = openwakeword.get_pretrained_model_paths()
paths = [p for p in allp if 'jarvis' in p.lower() and p.endswith('.onnx')]
assert paths, 'wake word model missing'

try:
    Model(wakeword_models=paths, inference_framework='onnx')
except TypeError:
    Model(wakeword_model_paths=paths)
print('core ok')
"""
VOICE_CHECK = r"""
import sys
from kokoro_onnx import Kokoro
k = Kokoro(sys.argv[1] + '/kokoro-v1.0.onnx', sys.argv[1] + '/voices-v1.0.bin')
s, sr = k.create('Good evening, sir.', voice='bm_george', speed=1.0, lang='en-gb')
assert len(s) > sr * 0.5, 'too short'
print('voice ok')
"""


def core_ok():
    return run([str(PY), "-c", CORE_CHECK], timeout=600)


def voice_ok():
    return run([str(PY), "-c", VOICE_CHECK, str(KDIR)], timeout=600)


def wait_for_jarvis(pid):
    try:
        import psutil
        p = psutil.Process(pid)
        p.wait(timeout=30)
    except Exception:
        time.sleep(3)


def download():
    KDIR.mkdir(parents=True, exist_ok=True)
    for name, size in FILES.items():
        target = KDIR / name
        if target.exists() and target.stat().st_size > size:
            continue
        log(f"downloading {name}...")
        tmp = target.with_suffix(target.suffix + ".part")
        with urllib.request.urlopen(URL + name, timeout=60) as r, open(tmp, "wb") as fh:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
        tmp.replace(target)
        log(f"  {name}: {target.stat().st_size / 2**20:.0f} MB")


def main():
    if len(sys.argv) > 1:
        wait_for_jarvis(int(sys.argv[1]))
    ok = False
    try:
        download()
        before = {p: version(p) for p in ("numpy", "onnxruntime")}
        log("before:", before)
        # 1. gentle: don't touch numpy / onnxruntime
        pip("--no-deps", "kokoro-onnx==0.6.1", "espeakng-loader>=0.2.4")
        pip("phonemizer>=3.4.0", "soundfile", "joblib", "attrs>=18.1", "dlinfo", "typing-extensions")
        if voice_ok() and core_ok():
            ok = True
            log("gentle install works")
        else:
            # 2. full install (may upgrade numpy / onnxruntime)
            log("gentle install not enough; trying the full install")
            pip("kokoro-onnx==0.6.1", "soundfile")
            if voice_ok() and core_ok():
                ok = True
                log("full install works")
            else:
                log("full install broke something or Kokoro still can't speak; restoring the old versions")
                pins = [f"{p}=={v}" for p, v in before.items() if v]
                if pins:
                    pip("--force-reinstall", "--no-deps", *pins)
                log("core after restore:", "ok" if core_ok() else "STILL BROKEN")
    except Exception as e:
        log("error:", e)
    if ok:
        set_cfg(tts_engine="kokoro", kokoro_failed=None)
        log("done: Kokoro voice on")
    else:
        set_cfg(tts_engine="edge", kokoro_failed=time.strftime("%Y-%m-%d %H:%M"))
        log("done: keeping the old voice")
    subprocess.Popen([str(PYW), str(BASE / "main.py"), "--restarted"], cwd=str(BASE),
                     creationflags=0x00000008 | 0x00000200 if os.name == "nt" else 0, close_fds=True)


if __name__ == "__main__":
    main()
