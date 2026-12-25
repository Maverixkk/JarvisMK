import base64
import json
import os
import re
import threading
from pathlib import Path
from time import sleep as _sleep

BASE = Path(__file__).resolve().parent
PREFIX = "dpapi:"
_SECRET = re.compile(r"(?:^|_)(?:api_?key|key|token|secret|password|passcode|pin|webhook|calendar_urls?)(?:$|_)|"
                     r"_key$|_token$|_secret$", re.I)
_NOT_SECRET = re.compile(r"^(?:wake_word|hotkey|clip_key|.*_model|.*_voice|voice)$", re.I)
_installed = [False]
_lock = threading.Lock()
_orig = {}


def is_secret(name: str) -> bool:
    return bool(_SECRET.search(name or "")) and not _NOT_SECRET.match(name or "")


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
    ok = fn(ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out))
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


def install():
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
    guard_file(BASE / "config" / "api_keys.json")


_guarded = [None]
_file_lock = threading.RLock()
_last_read = threading.local()


class _BetweenPrograms:
    def __init__(self, path: Path):
        self.path, self.f = path.with_suffix(".lock"), None

    def __enter__(self):
        try:
            import msvcrt
            self.f = open(self.path, "a+b")
            for _ in range(50):
                try:
                    self.f.seek(0)
                    msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
                    return self
                except OSError:
                    _sleep(0.02)
            self.f.close()
            self.f = None
        except (ImportError, OSError):
            self.f = None
        return self

    def __exit__(self, *_):
        if self.f:
            try:
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            self.f.close()


def _parse(text):
    try:
        d = (_orig.get("loads") or json.loads)(text)
        return d if isinstance(d, dict) else None
    except (ValueError, TypeError):
        return None


def merged(disk: dict, base: dict | None, new: dict) -> dict:
    if base is None:
        base = disk if len(new) * 2 >= len(disk) else {}
    out = dict(disk)
    for k, v in new.items():
        if k not in base or unlock_all(base[k]) != unlock_all(v):
            out[k] = v
    for k in base:
        if k not in new:
            out.pop(k, None)
    return out


def guard_file(path: Path):
    path = Path(path)
    first = _guarded[0] is None
    _guarded[0] = os.path.normcase(os.path.abspath(path))
    if not first:
        return
    o_read, o_write = Path.read_text, Path.write_text

    def mine(p) -> bool:
        return p.name == "api_keys.json" and os.path.normcase(os.path.abspath(p)) == _guarded[0]

    ours = {os.path.normcase(str(BASE / d)) for d in ("config", "memory")}

    def small(p) -> bool:
        return p.parent.name in ("config", "memory") and os.path.normcase(os.path.abspath(p.parent)) in ours

    def swap_in(p, text: str, *a, **k):
        tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            o_write(tmp, text, *a, **k)
            with open(tmp, "r+b") as f:
                os.fsync(f.fileno())
            again(lambda: os.replace(tmp, p))
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def again(fn):
        for i in range(40):
            try:
                return fn()
            except PermissionError:
                if i == 39:
                    raise
                _sleep(0.02)

    def read_text(self, *a, **k):
        if not mine(self):
            if not small(self):
                return o_read(self, *a, **k)
            with _file_lock:
                return again(lambda: o_read(self, *a, **k))
        _last_read.d = None
        with _file_lock:
            text = again(lambda: o_read(self, *a, **k))
        _last_read.d = _parse(text)
        return text

    def write_text(self, data, *a, **k):
        if not mine(self):
            if not small(self) or self.suffix == ".tmp":
                return o_write(self, data, *a, **k)
            with _file_lock:
                try:
                    swap_in(self, data, *a, **k)
                except PermissionError:
                    o_write(self, data, *a, **k)
            return len(data)
        new = _parse(data)
        if new is None:
            raise ValueError("not saved: that isn't a settings file")
        with _file_lock, _BetweenPrograms(self):
            try:
                disk = _parse(again(lambda: o_read(self, encoding="utf-8")))
                if disk is None:
                    self.with_name("api_keys.broken.json").write_bytes(self.read_bytes())
            except FileNotFoundError:
                disk = None
            out = new if disk is None else merged(disk, getattr(_last_read, "d", None), new)
            if _win():
                out = _walk(out, lock)
            text = (_orig.get("dumps") or json.dumps)(out, indent=4)
            swap_in(self, text, encoding="utf-8")
            _last_read.d = new
        return len(data)

    Path.read_text, Path.write_text = read_text, write_text


def lock_secrets(obj):
    return _walk(obj, lock) if _win() else obj


def unlock_all(obj):
    return _walk(obj, unlock)


def migrate(path: Path) -> int:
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
                if not out.startswith(PREFIX) or unlock(out) != v:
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
