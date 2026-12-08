"""Keep logins out of everything Jarvis saves.

If you paste or say a login by accident ("name@site.com  Passw0rd!23", "my password is …"), the email + password
are replaced with [login removed] before anything is written to disk: the conversation memory, today's Daily
note, the command history and jarvis_log.txt. (What's sent to Claude in the moment is unchanged — he still sees
it, and is told never to keep or use it.) A plain email on its own is left alone.
"""
import re

_EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"
_SECRET = r"(?=[^\s'\"]*[A-Za-z])(?=[^\s'\"]*(?:\d|[!@#$%^&*?]))[^\s'\"<>]{6,64}"
_LOGIN = re.compile(rf"({_EMAIL})(\s*(?:\\n|[\s:|/,;-]|password|pass|pw)*\s*)({_SECRET})(?![\w.]*\.(?:com|net|org)\b)", re.I)
_SAID = re.compile(r"(?i)\b(password|passcode|pass|pw|pwd)(\s*(?:is|:|=|-)\s*)(\S{4,64})")


def redact(text: str) -> str:
    if not text or ("@" not in text and not re.search(r"(?i)\bp(ass|w)", text)):
        return text
    t = _LOGIN.sub("[login removed]", text)
    return _SAID.sub(lambda m: f"{m.group(1)}{m.group(2)}[removed]", t)
