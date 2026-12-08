"""'What song is this?' — identifies music playing out of the PC (YouTube, TikTok, anything audible), the way
Shazam does: it listens to the PC's own audio output for a few seconds and matches it.

Records the system output (WASAPI loopback, via PyAudioWPatch — no microphone, just what's already on the
speakers), then recognises it with the `shazamio` library (installed into Jarvis's own Python the first time).
Nothing is kept: the few-second clip is matched and deleted.
"""
import asyncio
import importlib
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

LISTEN_SECONDS = 4          # Shazam usually matches in 3-4 s; if not, it listens once more (it was 7 s, plus ~8 s
EXTRA_SECONDS = 6           # of Claude round trips: 15-24 s per "what song is this", Oct 30 - Nov 2)
_install_lock = threading.Lock()


def _ensure_shazamio() -> bool:
    try:
        import shazamio  # noqa: F401
        return True
    except ImportError:
        pass
    with _install_lock:
        try:
            import shazamio  # noqa: F401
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
            import shazamio  # noqa: F401
            print("[Song ID] ready ✓")
            return True
        except ImportError:
            return False


def _record_output(seconds: int) -> str | None:
    """Record what's coming out of the speakers to a temp WAV. Returns the path, or None if nothing could be
    captured."""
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
            for _ in range(int(rate / chunk * seconds)):
                frames.append(stream.read(chunk, exception_on_overflow=False))
        finally:
            stream.stop_stream()
            stream.close()
        raw = b"".join(frames)
        if not raw or max(raw) == min(raw):
            return None                                   # silence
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
    """If Spotify is the thing playing, it already knows the song — no need to listen at all."""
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
        got = _listen_and_match(EXTRA_SECONDS)                # (a quiet intro / talking over it: one more try)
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
