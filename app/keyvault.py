"""LOCKED-UP KEYS (Nov 14): the API keys and other secrets in config/api_keys.json are stored encrypted with
Windows' own data protection (DPAPI) — only YOUR Windows account on THIS PC can unlock them. Open the file and you
see "dpapi:AQAAANCM…" instead of the key.

Transparent to the rest of Jarvis (55 files read that config): once installed, reading the config JSON gives the
real values back, and writing it (from Connect accounts, settings…) locks the secret fields again before they
touch the disk. Not Windows / unlocking fails (a different Windows account, a reset PC): the value reads as empty,
so Connect accounts simply asks for it again — nothing crashes.

Also locked (Nov 14): the Google sign-in (config/google_token.json: access + refresh token) and the Google client
secret (config/google_credentials.json).

Secret = a text value whose setting name has key / token / secret / password / pin / webhook / calendar_url in it.
Settings like the model name, your city or switches stay readable.
"""
import base64
import json
import os
import re
import threading
from pathlib import Path

PREFIX = "dpapi:"
_SECRET = re.compile(r"(?:^|_)(?:api_?key|key|token|secret|password|passcode|pin|webhook|calendar_urls?)(?:$|_)|"
                     r"_key$|_token$|_secret$", re.I)
_NOT_SECRET = re.compile(r"^(?:wake_word|hotkey|clip_key|.*_model|.*_voice|voice)$", re.I)
_installed = [False]
_lock = threading.Lock()
_orig = {}


def is_secret(name: str) -> bool:
    return bool(_SECRET.search(name or "")) and not _NOT_SECRET.match(name or "")


# ── Windows DPAPI ──────────────────────────────────────────────────────────────────────────────────────────
def _win() -> bool:
    return os.name == "nt"


def _dpapi(data: bytes, protect: bool) -> bytes | None:
    if not _win():
        return None
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    inp = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out))     # 0x1 = no UI
    if not ok:
        return None
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def lock(value: str) -> str:
    if not isinstance(value, str) or not value or value.startswith(PREFIX):
        return value
    enc = _dpapi(value.encode("utf-8"), True)
    return PREFIX + base64.b64encode(enc).decode("ascii") if enc else value


def unlock(value):
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value
    try:
        dec = _dpapi(base64.b64decode(value[len(PREFIX):]), False)
    except Exception:
        dec = None
    if dec is None:
        print("[Keys] ⚠ a saved key couldn't be unlocked (different Windows account?) — it'll need entering again")
        return ""
    return dec.decode("utf-8")


def _walk(obj, fn, secret=False):
    if isinstance(obj, dict):
        return {k: _walk(v, fn, is_secret(str(k))) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_walk(v, fn, secret) for v in obj]
    if isinstance(obj, str) and (secret or obj.startswith(PREFIX)):
        return fn(obj) if (secret or fn is unlock) else obj
    return obj


def _is_config(obj) -> bool:
    return isinstance(obj, dict) and ("claude_api_key" in obj or "claude_model" in obj or "wake_word" in obj)


# ── transparent: json.load(s) unlocks, json.dump(s) of the config locks ─────────────────────────────────────
def install():
    """Make every json read of the config give real values, and every write lock the secrets again."""
    if _installed[0]:
        return
    _installed[0] = True
    _orig.update(loads=json.loads, dumps=json.dumps, load=json.load, dump=json.dump)

    def loads(s, *a, **k):
        obj = _orig["loads"](s, *a, **k)
        if isinstance(s, (str, bytes, bytearray)) and (PREFIX in (s if isinstance(s, str) else s.decode("utf-8", "ignore"))):
            obj = _walk(obj, unlock)
        return obj

    def load(fp, *a, **k):
        return loads(fp.read(), *a, **k)

    def dumps(obj, *a, **k):
        if _is_config(obj) and _win():
            obj = _walk(obj, lock)
        return _orig["dumps"](obj, *a, **k)

    def dump(obj, fp, *a, **k):
        fp.write(dumps(obj, *a, **k))

    json.loads, json.load, json.dumps, json.dump = loads, load, dumps, dump


def lock_secrets(obj):
    """A copy with the secret fields locked (for files other than the main config, e.g. the Google sign-in)."""
    return _walk(obj, lock) if _win() else obj


def unlock_all(obj):
    """A copy with every locked value unlocked (works even where install() hasn't run)."""
    return _walk(obj, unlock)


def migrate(path: Path) -> int:
    """Lock the plain-text secrets already in the file. Returns how many were locked."""
    if not _win() or not path.exists():
        return 0
    with _lock:
        raw = path.read_text(encoding="utf-8")
        d = (_orig.get("loads") or json.loads)(raw)
        n = [0]

        bad = [0]

        def count(v):
            if isinstance(v, str) and v and not v.startswith(PREFIX):
                n[0] += 1
                out = lock(v)
                if not out.startswith(PREFIX) or unlock(out) != v:     # (must round-trip, or nothing is changed)
                    bad[0] += 1
                return out
            return v
        locked = _walk(d, count)
        if bad[0]:
            print(f"[Keys] ⚠ locking didn't round-trip on this PC — leaving the keys as they were")
            return 0
        if n[0]:
            tmp = path.with_suffix(".tmp")
            tmp.write_text((_orig.get("dumps") or json.dumps)(locked, indent=2), encoding="utf-8")
            tmp.replace(path)
            print(f"[Keys] 🔐 locked {n[0]} key(s) in {path.name} with your Windows account")
        return n[0]
