"""b352 (Dec 6, owner OK'd Google Drive / Docs / Sheets / Slides): google_make makes a Google Doc, Sheet or Slides
deck in their Drive and opens it. Only while "Google Docs" is picked in Tools.

It uses the Google sign-in Jarvis already has (actions/gcal.py) with one more permission, drive.file: Jarvis can
only see and change files HE makes, never the rest of their Drive. A sign-in from before this needs redoing once
(Connect accounts, Google) to give that permission.
"""
import re
import webbrowser

import requests


def _token() -> str:
    from actions import gcal
    if not gcal.connected():
        raise RuntimeError("Google isn't connected. Connect it in Connect accounts (Google), then try again.")
    return gcal._access_token()


def _post(url: str, body: dict) -> dict:
    r = requests.post(url, json=body, headers={"Authorization": f"Bearer {_token()}"}, timeout=40)
    if r.status_code in (401, 403):
        raise PermissionError("Google said no: the sign-in doesn't allow making Docs yet. Sign in to Google again in "
                              "Connect accounts (it now asks to let Jarvis make files in Drive), then try again.")
    r.raise_for_status()
    return r.json()


def _plain(md: str):
    """markdown -> (text, [(start, end, style)]) for a Google Doc (index 1 = the start of the body)."""
    text, styles, at = "", [], 1
    for raw in (md or "").splitlines():
        s = raw.rstrip()
        m = re.match(r"(#{1,3})\s+(.*)", s.strip())
        style = None
        if m:
            style, s = ("HEADING_1", "HEADING_2", "HEADING_3")[len(m.group(1)) - 1], m.group(2)
        elif re.match(r"\s*[-*•]\s+", s):
            s = "• " + re.sub(r"^\s*[-*•]\s+", "", s)
        s = re.sub(r"\*\*([^*]+)\*\*|\*([^*]+)\*", lambda x: x.group(1) or x.group(2), s)
        line = s + "\n"
        if style:
            styles.append((at, at + len(line), style))
        text += line
        at += len(line)
    return text, styles


def google_make(kind: str = "doc", title: str = "", content: str = "", rows: list | None = None,
                slides: list | None = None, **_) -> str:
    kind = (kind or "doc").lower()
    title = title or "Made by Jarvis"
    try:
        if kind.startswith("doc"):
            d = _post("https://docs.googleapis.com/v1/documents", {"title": title})
            did = d["documentId"]
            text, styles = _plain(content)
            if text.strip():
                reqs = [{"insertText": {"location": {"index": 1}, "text": text}}]
                reqs += [{"updateParagraphStyle": {"range": {"startIndex": a, "endIndex": b},
                                                   "paragraphStyle": {"namedStyleType": st},
                                                   "fields": "namedStyleType"}} for a, b, st in styles]
                _post(f"https://docs.googleapis.com/v1/documents/{did}:batchUpdate", {"requests": reqs})
            url = f"https://docs.google.com/document/d/{did}/edit"
        elif kind.startswith("sheet"):
            s = _post("https://sheets.googleapis.com/v4/spreadsheets", {"properties": {"title": title}})
            sid = s["spreadsheetId"]
            if rows:
                _post(f"https://sheets.googleapis.com/v4/spreadsheets/{sid}/values:batchUpdate",
                      {"valueInputOption": "USER_ENTERED",
                       "data": [{"range": "A1", "values": [[str(c) for c in (r if isinstance(r, list) else [r])]
                                                           for r in rows]}]})
            url = f"https://docs.google.com/spreadsheets/d/{sid}/edit"
        elif kind.startswith("slide"):
            p = _post("https://slides.googleapis.com/v1/presentations", {"title": title})
            pid = p["presentationId"]
            reqs = []
            for i, sl in enumerate(slides or []):
                if isinstance(sl, str):
                    sl = {"title": sl}
                t_id, b_id = f"t{i}_jv", f"b{i}_jv"
                reqs.append({"createSlide": {"slideLayoutReference": {"predefinedLayout": "TITLE_AND_BODY"},
                                             "placeholderIdMappings": [
                                                 {"layoutPlaceholder": {"type": "TITLE"}, "objectId": t_id},
                                                 {"layoutPlaceholder": {"type": "BODY"}, "objectId": b_id}]}})
                reqs.append({"insertText": {"objectId": t_id, "text": str(sl.get("title", "")) or " "}})
                bl = sl.get("bullets") or []
                if isinstance(bl, str):
                    bl = bl.splitlines()
                if bl:
                    reqs.append({"insertText": {"objectId": b_id, "text": "\n".join(str(b).strip() for b in bl)}})
            if reqs:
                _post(f"https://slides.googleapis.com/v1/presentations/{pid}:batchUpdate", {"requests": reqs})
            url = f"https://docs.google.com/presentation/d/{pid}/edit"
        else:
            return "kind must be doc, sheet or slides."
    except PermissionError as e:
        return f"NOT DONE: {e}"
    except Exception as e:
        return f"NOT DONE: Google didn't make it ({type(e).__name__}: {str(e)[:160]})."
    try:                                                 # b354: a card in the chat (Open), not a browser tab by itself
        import jarvis_modes
        jarvis_modes.show({"kind": "file", "url": url, "title": title,
                           "what": {"doc": "Google Doc", "she": "Google Sheet", "sli": "Google Slides"}.get(kind[:3], "Google Drive")})
    except Exception:
        webbrowser.open(url)
    return f"Made it in their Google Drive; it's in the chat: {url}"


TOOLS = {"google_make": google_make}
DECLARATIONS = [{
    "name": "google_make",
    "description": ("Make a Google Doc, Sheet or Slides deck in their Google Drive and open it. doc: content in simple "
                    "markdown (# headings, - bullets). sheet: rows (row 1 = header, =formulas work). slides: a list "
                    "of {title, bullets}."),
    "parameters": {"type": "object", "properties": {
        "kind": {"type": "string", "enum": ["doc", "sheet", "slides"]},
        "title": {"type": "string"},
        "content": {"type": "string"},
        "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
        "slides": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"}, "bullets": {"type": "array", "items": {"type": "string"}}}}}},
        "required": ["kind", "title"]}}]
