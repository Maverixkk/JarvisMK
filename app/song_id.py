import asyncio
import importlib
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

LISTEN_SECONDS = 4
EXTRA_SECONDS = 6
_install_lock = threading.Lock()


def _ensure_shazamio() -> bool:
    try:
        import shazamio
        return True
    except ImportError:
        pass
    with _install_lock:
        try:
            import shazamio
            return True
        except ImportError:
            pass
        py = Path(sys.executable)
        if py.name.lower() == "pythonw.exe" and py.with_name("python.exe").exists():
            py = py.with_name("python.exe")
        print("[Song ID] installing the music-recognition library (one time)…")
        try:
            r = subprocess.run([str(py), "-m", "pip", "install", "shazamio"], capture_output=True, text=True,
                               timeout=600, creationflags=0x08000000)
            if r.returncode != 0:
                print(f"[Song ID] install failed: {r.stderr[-400:]}")
                return False
        except Exception as e:
            print(f"[Song ID] install failed: {e}")
            return False
        importlib.invalidate_caches()
        try:
            import shazamio
            print("[Song ID] ready ✓")
            return True
        except ImportError:
            return False


def _record_output(seconds: int) -> str | None:
    import pyaudiowpatch as pa
    p = pa.PyAudio()
    try:
        try:
            wasapi = p.get_host_api_info_by_type(pa.paWASAPI)
        except OSError:
            print("[Song ID] WASAPI not available on this PC")
            return None
        dev = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
        if not dev.get("isLoopbackDevice"):
            dev = next((lb for lb in p.get_loopback_device_info_generator()
                        if dev["name"] in lb["name"]), None)
        if not dev:
            print("[Song ID] no loopback device for the speakers")
            return None
        rate = int(dev["defaultSampleRate"])
        ch = int(dev["maxInputChannels"]) or 2
        chunk = 1024
        stream = p.open(format=pa.paInt16, channels=ch, rate=rate, frames_per_buffer=chunk,
                        input=True, input_device_index=dev["index"])
        frames = []
        try:
            until = time.time() + seconds + 1
            while len(frames) < int(rate / chunk * seconds) and time.time() < until:
                if stream.get_read_available() >= chunk:
                    frames.append(stream.read(chunk, exception_on_overflow=False))
                else:
                    time.sleep(0.01)
        finally:
            stream.stop_stream()
            stream.close()
        raw = b"".join(frames)
        if not raw or max(raw) == min(raw):
            return None
        path = Path(tempfile.gettempdir()) / "_jarvis_listen.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(ch)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(raw)
        return str(path)
    finally:
        p.terminate()


def _recognise(path: str) -> dict:
    from shazamio import Shazam

    async def go():
        return await Shazam().recognize(path)
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(go()) or {}
    finally:
        loop.close()


def _spotify_now() -> str:
    try:
        from actions import spotify_control as sc
        cur = sc._client().current_playback() or {}
        it = cur.get("item") or {}
        if cur.get("is_playing") and it.get("name"):
            return f"That's {it['name']} by " + ", ".join(a["name"] for a in it.get("artists", [])) + ", sir."
    except Exception:
        pass
    return ""


def _listen_and_match(seconds: int) -> tuple[str, str] | str:
    try:
        path = _record_output(seconds)
    except Exception as e:
        return f"I couldn't listen to the PC's audio, sir: {e}"
    if not path:
        return "I didn't hear anything playing on the PC, sir."
    try:
        out = _recognise(path)
    except Exception as e:
        return f"Music recognition failed, sir: {e}"
    finally:
        try:
            Path(path).unlink()
        except OSError:
            pass
    track = out.get("track") or {}
    return (track.get("title") or "", track.get("subtitle") or "")


def identify_song(**_) -> str:
    known = _spotify_now()
    if known:
        return known
    if not _ensure_shazamio():
        return "I couldn't set up music recognition, sir — the library wouldn't install."
    got = _listen_and_match(LISTEN_SECONDS)
    if isinstance(got, tuple) and not got[0]:
        got = _listen_and_match(EXTRA_SECONDS)
    if isinstance(got, str):
        return got
    title, artist = got
    if not title:
        return "Couldn't place that one, sir — maybe a bit more of it, or turn it up a touch."
    return f"That's {title}" + (f" by {artist}" if artist else "") + ", sir."


TOOLS = {"identify_song": identify_song}
DECLARATIONS = [{
    "name": "identify_song",
    "description": ("Identify a song playing out of the PC's speakers (a YouTube video, a TikTok, anything audible) "
                    "the way Shazam does — by listening to the PC's audio for a few seconds. Use for 'what song is "
                    "this?', 'what's this song', 'name this song', 'Shazam this'. (For music in the Spotify app, the "
                    "title is already known — this is for everything else.)"),
    "parameters": {"type": "object", "properties": {}},
}]
