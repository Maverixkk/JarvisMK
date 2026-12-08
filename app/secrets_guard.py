"""SECRETS GUARD: nothing private ever goes out in a friend build, an update or an installer.

Nov 24 (owner: "Fix the signed updates and keys staying out, these are huge if they fail so please make those").
Used by the friend builder (tools\\friend_build\\build_friend.py) before it makes anything, and by the owner's
Jarvis (update_channel.publish) right before an update goes out: anything found = it STOPS, nothing is published.

What counts as a problem:
  * files that must never ship: anything in config\\ but config\\__init__.py (keys, settings, sign-ins, PINs),
    api_keys.json, update_signing_key.json, bug_report_id.json, token.js, .env, *.pem / *.key, and compiled Python
    (__pycache__ / .pyc: built on the owner's PC, they can carry his strings);
  * anything shaped like a secret key (Anthropic, OpenAI, OpenRouter, Groq, xAI, Hugging Face, GitHub, Slack, Google,
    private key blocks), except the Firebase web key, which is public by design;
  * on the owner's PC: the actual VALUES of his keys, tokens and signing key (read from his config\\ just for the
    check, never written anywhere), searched for in every file, whatever its type.
Run by hand: python secrets_guard.py <folder or .zip> [<config folder with the real keys>]
"""
from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

PUBLIC_OK = {"AIzaSyAuOkI_tsouOy-vUKZzdIs-gtVcEkbG87Q"}   # the Firebase WEB key: names the project, the rules guard it
BAD_NAMES = {"api_keys.json", "update_signing_key.json", "bug_report_id.json", "token.js", ".env"}
BAD_SUFFIXES = {".pem", ".key", ".pfx", ".p12", ".pyc"}
KEY_SHAPES = [
    r"sk-ant-[A-Za-z0-9_-]{16,}", r"sk-proj-[A-Za-z0-9_-]{16,}", r"sk-or-v1-[A-Za-z0-9]{16,}",
    r"sk-[A-Za-z0-9]{32,}", r"gsk_[A-Za-z0-9]{20,}", r"xai-[A-Za-z0-9]{20,}", r"hf_[A-Za-z0-9]{20,}",
    r"ghp_[A-Za-z0-9]{20,}", r"github_pat_[A-Za-z0-9_]{20,}", r"xox[abpr]-[A-Za-z0-9-]{10,}",
    r"AIza[0-9A-Za-z_-]{30,}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"ya29\.[0-9A-Za-z_-]{20,}",
]
_SHAPES = [re.compile(p.encode()) for p in KEY_SHAPES]
# a field NAMED like a secret: "api_key", "openai_key", "refresh_token", "client_secret" (not "hotkey" / "keybinds")
SECRET_FIELD = re.compile(r"(?:^|_)(?:api_?)?keys?(?:$|_)|token|secret|refresh|password|passwd|seed|cookie", re.I)
# a value that LOOKS like a key: one long run of key characters with letters and digits; file names, paths and
# process names (Nov 24: "FortniteClient-Win64-Shipping.exe" in the clipping game list stopped 4.14) don't count
_KEYISH = re.compile(r"[A-Za-z0-9_\-+/=]{20,}")
SOURCES: dict[str, str] = {}        # value -> which setting it came from (names only, for the message)


def _keyish(s: str) -> bool:
    return bool(_KEYISH.fullmatch(s) and len(re.findall(r"\d", s)) >= 2 and len(re.findall(r"[A-Za-z]", s)) >= 2
                and "\\" not in s and not re.search(r"\.\w{2,4}$", s))


def owner_secrets(config_dir: Path) -> list[str]:
    """The owner's real secret values, from his config folder (only to search for them)."""
    out: set[str] = set()

    def take(v, field="", mode="named"):
        """mode: 'all' = every value is private (the signing key, the sign-in); 'keys' = api_keys.json, which also
        holds plain settings (Nov 24: its clip_pipeline "ddagrab+nvenc" is also in clip_service.py's code and stopped
        4.14): a value counts if its field is named like a key / token, or it looks like a key itself;
        'named' = other settings files: only fields named like a key / token."""
        if isinstance(v, dict):
            for k, x in v.items():
                take(x, k, mode)
        elif isinstance(v, list):
            for x in v:
                take(x, field, mode)
        elif isinstance(v, str):
            s = v.strip()
            if " " in s or s in PUBLIC_OK or len(s) < 10:
                return
            named = bool(SECRET_FIELD.search(field)) and (len(s) >= 16 or re.search(r"\d", s))
            if mode == "all" or named or (mode == "keys" and _keyish(s)):
                out.add(s)
                SOURCES.setdefault(s, f"{where[0]}: {field or 'a value'}")
    where = [""]
    cfg = Path(config_dir)
    if not cfg.exists():
        return []
    for p in cfg.glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        where[0] = p.name
        take(d, mode="all" if p.name in ("update_signing_key.json", "bug_report_id.json")
             else "keys" if p.name == "api_keys.json" else "named")
    tj = cfg.parent / "browser_extension" / "token.js"
    if tj.exists():
        for m in re.finditer(r"[A-Za-z0-9_-]{16,}", tj.read_text(encoding="utf-8", errors="ignore")):
            out.add(m.group(0))
            SOURCES.setdefault(m.group(0), "browser_extension: token.js")
    return sorted(out)


def _check_one(name: str, data: bytes, secrets: list[bytes]) -> list[str]:
    hits = []
    parts = Path(name.replace("\\", "/")).parts
    low = parts[-1].lower() if parts else ""
    if low in BAD_NAMES or Path(low).suffix in BAD_SUFFIXES or "__pycache__" in parts:
        hits.append(f"{name}: this file must never ship")
    if "config" in parts and low != "__init__.py":
        hits.append(f"{name}: a settings / keys file (config) must never ship")
    for rx in _SHAPES:
        for m in rx.finditer(data):
            if m.group(0).decode(errors="ignore") in PUBLIC_OK:
                continue
            hits.append(f"{name}: something shaped like a secret key ({m.group(0)[:10].decode(errors='ignore')}...)")
    for s in secrets:
        if s in data:
            src = SOURCES.get(s.decode(errors="ignore"), "")
            hits.append(f"{name}: contains one of the owner's real keys / tokens"
                        + (f" (the value of {src})" if src else ""))
    return hits


def scan(path, secrets: list[str] | None = None) -> list[str]:
    """Problems in a folder or a .zip (empty = safe to send)."""
    path = Path(path)
    sec = [s.encode() for s in (secrets or []) if len(s) >= 10]
    hits: list[str] = []
    if path.is_file() and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                data = z.read(info.filename)
                hits += _check_one(info.filename, data, sec)
                if info.filename.lower().endswith(".zip"):      # (a zip inside the zip: looked into too)
                    import io
                    try:
                        with zipfile.ZipFile(io.BytesIO(data)) as inner:
                            for ii in inner.infolist():
                                if not ii.is_dir():
                                    hits += _check_one(f"{info.filename}/{ii.filename}", inner.read(ii.filename), sec)
                    except zipfile.BadZipFile:
                        pass
        return hits
    for p in sorted(path.rglob("*")):
        if p.is_dir():
            if p.name == "__pycache__":
                hits.append(f"{p.relative_to(path)}: compiled Python must never ship")
            continue
        try:
            data = p.read_bytes()
        except Exception:
            continue
        hits += _check_one(str(p.relative_to(path)), data, sec)
    return hits


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    found = scan(sys.argv[1], owner_secrets(Path(sys.argv[2])) if len(sys.argv) > 2 else None)
    for h in found:
        print("STOP:", h)
    print("safe to send" if not found else f"{len(found)} problem(s): NOT safe to send")
    sys.exit(1 if found else 0)
