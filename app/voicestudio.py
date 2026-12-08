"""VOICESTUDIO — speak with a voice from the VoiceStudio app on this PC (github.com/debpalash/VoiceStudio).

VoiceStudio runs a local server (http://127.0.0.1:3900) with an MCP endpoint at /mcp. Jarvis calls its
`generate_speech` tool (text -> WAV) as the client "jarvis", so it uses whichever voice is bound to Jarvis in
VoiceStudio (or `voicestudio_profile_id` in config, or VoiceStudio's default voice). Which voice that is, is
chosen in VoiceStudio — Jarvis only asks it to speak.

Nothing leaves the PC. If VoiceStudio isn't open or fails, voice_io uses his normal voice for that line.
"""
import base64
import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
CLIENT_ID = "jarvis"
PROTOCOL = "2025-06-18"
_lock = threading.Lock()
_state = {"session": None, "text_arg": None, "props": {}, "ids": 0}
_off_until = [0.0]            # after a failure, don't wait on VoiceStudio again for a little while


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def url() -> str:
    return (_cfg().get("voicestudio_url") or "http://127.0.0.1:3900/mcp").rstrip("/")


def _post(body: dict, session: str | None, timeout: float):
    import requests
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
         "X-VoiceStudio-Client-Id": CLIENT_ID, "MCP-Protocol-Version": PROTOCOL}
    if session:
        h["Mcp-Session-Id"] = session
    return requests.post(url(), headers=h, json=body, timeout=(3, timeout))


def _reply(r, want_id):
    """The JSON-RPC reply from a plain JSON or a server-sent-events response."""
    if "text/event-stream" in (r.headers.get("content-type") or ""):
        for line in r.text.splitlines():
            if line.startswith("data:"):
                try:
                    msg = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if msg.get("id") == want_id:
                    return msg
        raise RuntimeError("VoiceStudio sent no reply")
    return r.json()


def _call(method: str, params: dict, timeout: float = 15):
    _state["ids"] += 1
    rid = _state["ids"]
    r = _post({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}, _state["session"], timeout)
    if r.status_code in (400, 404) and _state["session"]:          # the session expired: start a new one
        _state["session"] = None
        _connect()
        r = _post({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}, _state["session"], timeout)
    if r.status_code >= 400:
        raise RuntimeError(f"VoiceStudio answered {r.status_code}")
    msg = _reply(r, rid)
    if msg.get("error"):
        raise RuntimeError(f"VoiceStudio: {msg['error'].get('message', msg['error'])}")
    return msg.get("result") or {}


def _connect():
    r = _post({"jsonrpc": "2.0", "id": 0, "method": "initialize",
               "params": {"protocolVersion": PROTOCOL, "capabilities": {},
                          "clientInfo": {"name": "jarvis", "version": "1"}}}, None, 10)
    if r.status_code >= 400:
        raise RuntimeError(f"VoiceStudio answered {r.status_code}")
    _state["session"] = r.headers.get("Mcp-Session-Id") or r.headers.get("mcp-session-id")
    _reply(r, 0)
    try:
        _post({"jsonrpc": "2.0", "method": "notifications/initialized"}, _state["session"], 5)
    except Exception:
        pass
    tools = _call("tools/list", {}).get("tools") or []
    gen = next((t for t in tools if t.get("name") == "generate_speech"), None)
    if not gen:
        raise RuntimeError("this VoiceStudio has no generate_speech tool")
    schema = gen.get("inputSchema") or {}
    props = schema.get("properties") or {}
    text = next((k for k in ("text", "input", "prompt", "content") if k in props), None)
    if not text:                                   # else the first required text field
        text = next((k for k in schema.get("required") or [] if (props.get(k) or {}).get("type") == "string"), "text")
    _state["text_arg"], _state["props"] = text, props


def _wav_from(result: dict) -> bytes:
    """WAV bytes from a generate_speech result, whichever way it packs them (audio content, JSON, base64)."""
    cands = []
    for item in result.get("content") or []:
        if item.get("type") == "audio" and item.get("data"):
            cands.append(item["data"])
        elif item.get("type") == "text":
            t = item.get("text") or ""
            try:
                cands.append(json.loads(t))
            except ValueError:
                cands.append(t)
    if result.get("structuredContent"):
        cands.append(result["structuredContent"])

    def strings(o):
        if isinstance(o, str):
            yield o
        elif isinstance(o, dict):
            for v in o.values():
                yield from strings(v)
        elif isinstance(o, list):
            for v in o:
                yield from strings(v)
    for c in cands:
        for s in sorted(strings(c), key=len, reverse=True):
            s = re.sub(r"^data:audio/[\w.+-]+;base64,", "", s.strip())
            if len(s) < 200:
                continue
            try:
                raw = base64.b64decode(s, validate=False)
            except Exception:
                continue
            if raw[:4] == b"RIFF":
                return raw
    raise RuntimeError("VoiceStudio sent back no audio")


def available() -> bool:
    return time.time() >= _off_until[0]


def speak_wav(text: str, timeout: float = 30) -> bytes:
    """text -> WAV bytes in the voice VoiceStudio has for Jarvis."""
    if not available():
        raise RuntimeError("VoiceStudio skipped for now (it failed a moment ago)")
    try:
        with _lock:
            if not _state["text_arg"]:
                _connect()
            args = {_state["text_arg"]: text}
            prof = (_cfg().get("voicestudio_profile_id") or "").strip()
            if prof and "profile_id" in _state["props"]:
                args["profile_id"] = prof
            if "language" in _state["props"]:
                args["language"] = "en"
            return _wav_from(_call("tools/call", {"name": "generate_speech", "arguments": args}, timeout))
    except Exception:
        _off_until[0] = time.time() + 120
        _state["text_arg"] = None
        raise


def test() -> str:
    """For 'use the Voice Studio voice': is it running and does it make sound?"""
    _off_until[0] = 0.0
    wav = speak_wav("Good evening.")
    return f"ok ({len(wav) // 1000} KB)"
