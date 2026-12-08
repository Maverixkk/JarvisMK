"""Gmail: send emails (always read back first) and check / search your inbox.

Uses the same Google sign-in as your calendar (Connect accounts -> Google). The sign-in now asks for
Gmail access too; if you connected Google before this was added, connect it once more. Your Google
Cloud project also needs the Gmail API switched on (APIs & Services -> Library -> Gmail API -> Enable).
"""
import base64
import re
from email.message import EmailMessage

import requests

from actions import contacts, gcal

API = "https://gmail.googleapis.com/gmail/v1/users/me"


def _headers():
    return {"Authorization": f"Bearer {gcal._access_token()}"}


def _explain(r) -> str:
    if r.status_code == 403:
        return ("Gmail said no. Either Google was connected before Gmail was added (connect Google again in "
                "Connect accounts), or the Gmail API isn't switched on in your Google Cloud project.")
    if r.status_code == 401:
        return "The Google sign-in expired — connect Google again in Connect accounts."
    return f"Gmail error {r.status_code}: {r.text[:200]}"


def _resolve(to: str) -> str:
    if "@" in to:
        return to.strip()
    key, rec = contacts.find(to)
    return (rec or {}).get("email", "")


def _header(msg, name):
    return next((h["value"] for h in msg.get("payload", {}).get("headers", []) if h["name"].lower() == name), "")


def gmail(action: str = "inbox", to: str = "", subject: str = "", body: str = "", query: str = "",
          confirmed: bool = False, **_) -> str:
    action = (action or "inbox").lower()
    try:
        if action == "send":
            addr = _resolve(to)
            if not addr:
                return (f"No email address for '{to}'. Ask the user for it and save it with contacts "
                        f"(action add, email=...).")
            if not body:
                return "Need what the email should say."
            if not confirmed:
                return (f"NOT SENT YET. Read it back first — 'Email {to} ({addr}), subject \"{subject or '(none)'}\": "
                        f"\"{body}\" — send it?' — and only call again with confirmed=true after they say yes.")
            m = EmailMessage()
            m["To"], m["Subject"] = addr, subject or ""
            m.set_content(body)
            raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
            r = requests.post(f"{API}/messages/send", headers=_headers(), json={"raw": raw}, timeout=20)
            return f"Email sent to {addr}." if r.ok else _explain(r)
        # inbox / search / read
        q = query or ("is:unread in:inbox" if action == "inbox" else "in:inbox")
        r = requests.get(f"{API}/messages", headers=_headers(), params={"q": q, "maxResults": 8}, timeout=20)
        if not r.ok:
            return _explain(r)
        ids = [m["id"] for m in r.json().get("messages", [])]
        if not ids:
            return "No emails match." if query else "No unread emails."
        out = []
        for mid in ids[: (3 if action == "read" else 8)]:
            fmt = "full" if action == "read" else "metadata"
            m = requests.get(f"{API}/messages/{mid}", headers=_headers(), params={"format": fmt}, timeout=20).json()
            line = f"From {_header(m, 'from')} — \"{_header(m, 'subject')}\": {m.get('snippet', '')[:160]}"
            if action == "read":
                line += "\n" + _body_text(m.get("payload", {}))[:1500]
            out.append(line)
        return "\n".join(out)
    except RuntimeError as e:                          # not connected / signed in
        return f"{e} (Connect accounts -> Google)."
    except Exception as e:
        return f"Gmail failed: {e}"


def _body_text(payload) -> str:
    if payload.get("mimeType", "").startswith("text/plain") and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"] + "==").decode(errors="ignore")
    for p in payload.get("parts", []) or []:
        t = _body_text(p)
        if t:
            return t
    if payload.get("mimeType", "").startswith("text/html") and payload.get("body", {}).get("data"):
        html = base64.urlsafe_b64decode(payload["body"]["data"] + "==").decode(errors="ignore")
        return re.sub(r"<[^>]+>", " ", html)
    return ""


TOOLS = {"gmail": gmail}
DECLARATIONS = [{
    "name": "gmail",
    "description": ("The user's Gmail. 'send' an email (ALWAYS read it back and get a yes first, then call with "
                    "confirmed=true; 'to' can be a contact's name or an address), 'inbox' = unread emails, "
                    "'search' with a Gmail query (e.g. 'from:amazon newer_than:7d'), 'read' = full text of the "
                    "best matches."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "send | inbox | search | read"},
        "to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"},
        "query": {"type": "string"},
        "confirmed": {"type": "boolean", "description": "true only after the user said yes to the read-back"}},
        "required": ["action"]},
}]
