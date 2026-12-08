"""b352 (Dec 6, owner: "i want him to be able to make every thing from here": diagrams, web pages, Word,
PowerPoint, Excel, PDF). These tools exist only while picked in Tools (or in Code mode): jarvis_modes adds them.

Everything is saved in Documents\\Jarvis\\Made and shown IN the chat (b354): diagrams and pages as a picture (the
HTML page is kept beside it; "Open page" opens it), files as a card with Open / Show in folder. PDFs are printed from HTML
by the browser Jarvis already has (Playwright's Chromium), so nothing new is installed.
"""
import datetime
import html as _html
import os
import re
import threading
from pathlib import Path

OUT = Path.home() / "Documents" / "Jarvis" / "Made"
LAST = {"path": "", "png": ""}


def _name(title: str, ext: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", (title or "").strip())[:70].strip(" .") or \
        f"Jarvis {datetime.datetime.now():%Y-%m-%d %H%M}"
    p = OUT / f"{base}{ext}"
    n = 2
    while p.exists():
        p = OUT / f"{base} ({n}){ext}"
        n += 1
    return p


def _open(p: Path):
    """b354: not opened by itself any more: a card in the chat with Open / Show in folder."""
    _card({"kind": "file", "path": str(p)})


def _full_html(title: str, body: str) -> str:
    if re.search(r"<html[\s>]", body or "", re.I):
        return body
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            "content='width=device-width,initial-scale=1'><title>" + _html.escape(title or "Jarvis") + "</title>"
            "<style>body{margin:0;padding:24px;background:#161615;color:#e9e7e2;font-family:'Segoe UI',system-ui,"
            "sans-serif}</style></head><body>" + (body or "") + "</body></html>")


def _picture(html_path: Path) -> str:
    """A PNG of the page beside it (b354: made right away, it's what shows in the chat)."""
    try:
        from playwright.sync_api import sync_playwright
        png = html_path.with_suffix(".png")
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1000, "height": 640}, device_scale_factor=1.5)
            pg.goto(html_path.as_uri())
            pg.wait_for_timeout(700)                     # (charts animate in)
            pg.screenshot(path=str(png), full_page=True)
            b.close()
        LAST["png"] = str(png)
        return str(png)
    except Exception as e:
        print(f"[Make] picture: {e}")
        return ""


def _card(card: dict):
    """b354: shown in the chat (owner: "his tools should be in chat ... not html files in a browser")."""
    try:
        import jarvis_modes
        jarvis_modes.show(card)
    except Exception as e:
        print(f"[Make] card: {e}")


def _html_file(title: str, html: str, what: str) -> str:
    if not (html or "").strip():
        return "NOT DONE: no HTML given."
    p = _name(title, ".html")
    p.write_text(_full_html(title, html), encoding="utf-8")
    LAST["path"] = str(p)
    png = _picture(p)
    if png:
        _card({"kind": "picture", "title": title or p.stem, "png": png, "html": str(p)})
    else:
        _card({"kind": "file", "path": str(p), "title": title})
    print(f"[Make] {what}: {p}")
    return (f"Made the {what}; it's showing in the chat now (saved as {p}). Don't describe how to open it; say in "
            f"one line what it shows.")


def make_visual(title: str = "", html: str = "", **_) -> str:
    return _html_file(title, html, "diagram")


def make_web_page(title: str = "", html: str = "", **_) -> str:
    return _html_file(title, html, "web page")


# â”€â”€ simple markdown (what the AI writes naturally) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def _blocks(md: str):
    """-> list of (kind, data): h1/h2/h3 text, p text, ul [items], ol [items], table [[cells]]"""
    out, lst, kind, table = [], [], None, []
    def flush():
        nonlocal lst, kind, table
        if lst:
            out.append((kind, lst))
        if table:
            out.append(("table", table))
        lst, kind, table = [], None, []
    for raw in (md or "").splitlines():
        line = raw.rstrip()
        s = line.strip()
        if not s:
            flush()
            continue
        if s.startswith("|") and s.endswith("|"):
            if lst:
                out.append((kind, lst)); lst, kind = [], None
            cells = [c.strip() for c in s.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                table.append(cells)
            continue
        if table:
            out.append(("table", table)); table = []
        m = re.match(r"(#{1,3})\s+(.*)", s)
        if m:
            flush()
            out.append((f"h{len(m.group(1))}", m.group(2)))
            continue
        m = re.match(r"[-*â€¢]\s+(.*)", s)
        if m:
            if kind not in (None, "ul"):
                flush()
            kind = "ul"; lst.append(m.group(1)); continue
        m = re.match(r"\d+[.)]\s+(.*)", s)
        if m:
            if kind not in (None, "ol"):
                flush()
            kind = "ol"; lst.append(m.group(1)); continue
        flush()
        if out and out[-1][0] == "p" and not raw.startswith(" "):
            out[-1] = ("p", out[-1][1] + " " + s)
        else:
            out.append(("p", s))
    flush()
    return out


def _runs(text: str):
    """**bold** and *italic* -> [(text, bold, italic)]"""
    parts = re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text or "")
    for p in parts:
        if not p:
            continue
        if p.startswith("**") and p.endswith("**"):
            yield p[2:-2], True, False
        elif p.startswith("*") and p.endswith("*") and len(p) > 2:
            yield p[1:-1], False, True
        else:
            yield p, False, False


def make_document(title: str = "", content: str = "", **_) -> str:
    try:
        import docx
    except Exception:
        return "NOT DONE: the Word library (python-docx) isn't installed."
    d = docx.Document()
    if title:
        d.add_heading(title, 0)
    for kind, data in _blocks(content):
        if kind in ("h1", "h2", "h3"):
            d.add_heading(data, int(kind[1]))
        elif kind == "p":
            para = d.add_paragraph()
            for t, b, i in _runs(data):
                r = para.add_run(t); r.bold, r.italic = b, i
        elif kind in ("ul", "ol"):
            for it in data:
                para = d.add_paragraph(style="List Bullet" if kind == "ul" else "List Number")
                for t, b, i in _runs(it):
                    r = para.add_run(t); r.bold, r.italic = b, i
        elif kind == "table" and data:
            cols = max(len(r) for r in data)
            tb = d.add_table(rows=len(data), cols=cols)
            tb.style = "Light Grid Accent 1"
            for ri, row in enumerate(data):
                for ci in range(cols):
                    cell = tb.cell(ri, ci)
                    cell.text = row[ci] if ci < len(row) else ""
                    if ri == 0:
                        for r in cell.paragraphs[0].runs:
                            r.bold = True
    p = _name(title, ".docx")
    d.save(str(p))
    LAST["path"] = str(p)
    _open(p)
    return f"Wrote the Word document and it's in the chat. Saved as {p}."


def make_slides(title: str = "", slides: list | None = None, **_) -> str:
    try:
        from pptx import Presentation
        from pptx.util import Pt
    except Exception:
        return "NOT DONE: the PowerPoint library (python-pptx) isn't installed."
    pr = Presentation()
    pr.slide_width, pr.slide_height = 12192000, 6858000          # 16:9
    s = pr.slides.add_slide(pr.slide_layouts[0])
    s.shapes.title.text = title or "Slides"
    if len(s.placeholders) > 1:
        s.placeholders[1].text = datetime.date.today().strftime("%B %d, %Y").replace(" 0", " ")
    for sl in slides or []:
        if isinstance(sl, str):
            sl = {"title": sl}
        page = pr.slides.add_slide(pr.slide_layouts[1])
        page.shapes.title.text = str(sl.get("title", ""))
        body = page.placeholders[1].text_frame
        bullets = sl.get("bullets") or []
        if isinstance(bullets, str):
            bullets = [b for b in bullets.splitlines() if b.strip()]
        for i, b in enumerate(bullets):
            para = body.paragraphs[0] if i == 0 else body.add_paragraph()
            txt = str(b)
            para.level = 1 if txt.startswith(("  ", "\t")) else 0
            para.text = txt.strip().lstrip("-â€¢* ")
            para.font.size = Pt(22 if para.level == 0 else 18)
        if sl.get("notes"):
            page.notes_slide.notes_text_frame.text = str(sl["notes"])
    p = _name(title, ".pptx")
    pr.save(str(p))
    LAST["path"] = str(p)
    _open(p)
    return f"Made {len(slides or []) + 1} slides; they're in the chat. Saved as {p}."


def make_spreadsheet(title: str = "", sheets: list | None = None, **_) -> str:
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
    except Exception:
        return "NOT DONE: the Excel library (openpyxl) isn't installed."
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for i, sh in enumerate(sheets or [{"name": "Sheet1", "rows": []}]):
        ws = wb.create_sheet(re.sub(r"[\[\]:*?/\\]", "", str(sh.get("name") or f"Sheet{i + 1}"))[:31] or f"Sheet{i + 1}")
        for r, row in enumerate(sh.get("rows") or [], start=1):
            for c, v in enumerate(row if isinstance(row, list) else [row], start=1):
                if isinstance(v, str):
                    t = v.strip()
                    if re.fullmatch(r"-?\d+(\.\d+)?", t):
                        v = float(t) if "." in t else int(t)
                ws.cell(row=r, column=c, value=v)
                if r == 1:
                    ws.cell(row=r, column=c).font = Font(bold=True)
                    ws.cell(row=r, column=c).fill = PatternFill("solid", fgColor="DDE7F5")
        for c in range(1, ws.max_column + 1):
            width = max((len(str(ws.cell(row=r, column=c).value or "")) for r in range(1, min(ws.max_row, 200) + 1)),
                        default=8)
            ws.column_dimensions[get_column_letter(c)].width = min(50, max(8, width + 2))
        ws.freeze_panes = "A2"
    p = _name(title, ".xlsx")
    wb.save(str(p))
    LAST["path"] = str(p)
    _open(p)
    return f"Made the spreadsheet and it's in the chat. Saved as {p}."


def _md_html(md: str) -> str:
    out = []
    for kind, data in _blocks(md):
        def inl(t):
            t = _html.escape(t)
            t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
            return re.sub(r"\*([^*]+)\*", r"<i>\1</i>", t)
        if kind in ("h1", "h2", "h3"):
            out.append(f"<{kind}>{inl(data)}</{kind}>")
        elif kind == "p":
            out.append(f"<p>{inl(data)}</p>")
        elif kind in ("ul", "ol"):
            out.append(f"<{kind}>" + "".join(f"<li>{inl(i)}</li>" for i in data) + f"</{kind}>")
        elif kind == "table":
            rows = "".join("<tr>" + "".join(f"<{'th' if ri == 0 else 'td'}>{inl(c)}</{'th' if ri == 0 else 'td'}>"
                                            for c in r) + "</tr>" for ri, r in enumerate(data))
            out.append(f"<table>{rows}</table>")
    return "\n".join(out)


_PRINT_CSS = ("<style>@page{margin:18mm}body{font-family:'Segoe UI',Arial,sans-serif;color:#1a1a1a;font-size:11pt;"
              "line-height:1.5}h1{font-size:22pt;margin:0 0 8pt}h2{font-size:15pt;margin:16pt 0 6pt}h3{font-size:12pt}"
              "table{border-collapse:collapse;margin:8pt 0}th,td{border:1px solid #bbb;padding:4pt 8pt;text-align:left}"
              "th{background:#eef2f8}</style>")


def make_pdf(title: str = "", content: str = "", html: str = "", **_) -> str:
    body = html if (html or "").strip() else (f"<h1>{_html.escape(title)}</h1>" if title else "") + _md_html(content)
    if not body.strip():
        return "NOT DONE: nothing to put in the PDF."
    doc = body if re.search(r"<html[\s>]", body, re.I) else \
        f"<!DOCTYPE html><html><head><meta charset='utf-8'>{_PRINT_CSS}</head><body>{body}</body></html>"
    p = _name(title, ".pdf")
    tmp = p.with_suffix(".print.html")
    tmp.write_text(doc, encoding="utf-8")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            pg = b.new_page()
            pg.goto(tmp.as_uri())
            pg.wait_for_timeout(400)
            pg.pdf(path=str(p), format="Letter", print_background=True)
            b.close()
    except Exception as e:
        return f"NOT DONE: couldn't print the PDF ({type(e).__name__}: {str(e)[:120]})."
    finally:
        try:
            tmp.unlink()
        except Exception:
            pass
    LAST["path"] = str(p)
    _open(p)
    return f"Made the PDF and it's in the chat. Saved as {p}."


TOOLS = {"make_visual": make_visual, "make_web_page": make_web_page, "make_document": make_document,
         "make_slides": make_slides, "make_spreadsheet": make_spreadsheet, "make_pdf": make_pdf}

_HTML_P = {"type": "object", "properties": {
    "title": {"type": "string", "description": "Short title (also the file name)."},
    "html": {"type": "string", "description": "The whole page: self-contained HTML with inline CSS / SVG / JS. No "
             "outside files. A CDN script (like Chart.js) is fine."}}, "required": ["title", "html"]}
DECLARATIONS = [
    {"name": "make_visual", "description": "Make a diagram, chart, flowchart, timeline or mock-up as one HTML page "
     "(inline SVG or a chart) and open it. Dark background (#161615), readable labels, no clutter.", "parameters": _HTML_P},
    {"name": "make_web_page", "description": "Make a web page, small web app or game as one self-contained HTML file "
     "and open it in the browser.", "parameters": _HTML_P},
    {"name": "make_document", "description": "Write a Word document (.docx) and open it. Content in simple markdown: "
     "# / ## / ### headings, paragraphs, - bullets, 1. numbered, | tables |, **bold**, *italic*.",
     "parameters": {"type": "object", "properties": {"title": {"type": "string"},
                    "content": {"type": "string", "description": "The document in simple markdown."}},
                    "required": ["title", "content"]}},
    {"name": "make_slides", "description": "Make a PowerPoint deck (.pptx) and open it. A title slide is added first.",
     "parameters": {"type": "object", "properties": {"title": {"type": "string"},
                    "slides": {"type": "array", "items": {"type": "object", "properties": {
                        "title": {"type": "string"},
                        "bullets": {"type": "array", "items": {"type": "string"},
                                    "description": "3-6 short points; start with two spaces for a sub-point."},
                        "notes": {"type": "string", "description": "Speaker notes (optional)."}}}}},
                    "required": ["title", "slides"]}},
    {"name": "make_spreadsheet", "description": "Make an Excel spreadsheet (.xlsx) and open it. Row 1 is the header. A "
     "cell starting with = is a formula (=SUM(B2:B9)).",
     "parameters": {"type": "object", "properties": {"title": {"type": "string"},
                    "sheets": {"type": "array", "items": {"type": "object", "properties": {
                        "name": {"type": "string"},
                        "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}}}}}},
                    "required": ["title", "sheets"]}},
    {"name": "make_pdf", "description": "Make a PDF and open it: give content in simple markdown (like make_document), "
     "or full html for a designed page.",
     "parameters": {"type": "object", "properties": {"title": {"type": "string"},
                    "content": {"type": "string", "description": "Simple markdown."},
                    "html": {"type": "string", "description": "Or a whole HTML page to print instead."}},
                    "required": ["title"]}},
]
