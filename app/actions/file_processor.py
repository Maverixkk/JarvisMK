"""Doing things with one file: read it, sum it up, convert it, trim it... (rewritten from scratch Nov 22 for the
public release plan: none of the original Mark XXXV code is left in this file). Windows only, like the rest of
Jarvis.

file_processor({"file_path", "action", "instruction", ...}). What it can do depends on the kind of file:
  image   describe / ocr / analyze / read / extract_text (the AI looks), resize, convert, compress, info
  pdf     summarize / analyze / reformat / translate_hint, extract_text, info, to_word
  docx, text (txt md rst log xml)   summarize / analyze / reformat / fix / to_bullet / translate_hint / anything
          else in words, word_count, extract_text
  csv, excel   analyze, stats, info, convert (to_csv / to_excel / to_json), filter, sort, anything else in words
  json    validate, format, analyze / summarize / extract, to_csv
  code    explain / review / fix / optimize / document / summarize / test, run (Python), info
  audio   transcribe (on this PC, Whisper), info, convert, trim
  video   info, trim, extract_audio, extract_frame, compress, transcribe, convert (ffmpeg)
  archive list, extract
  pptx    summarize / analyze, extract_text
Results longer than a few hundred characters are also saved next to the file (<name>_<action>.txt).
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # (his rule: never a console window on screen)

KINDS = {
    "image": "jpg jpeg png gif webp bmp tiff svg ico",
    "video": "mp4 avi mov mkv wmv flv webm m4v 3gp",
    "audio": "mp3 wav ogg m4a aac flac wma opus",
    "code": "py js ts jsx tsx html css java c cpp cs go rs rb php swift kt sh bash ps1 lua r m sql yaml toml",
    "archive": "zip rar tar gz 7z bz2 xz",
    "pdf": "pdf", "docx": "docx doc", "text": "txt md rst log xml", "csv": "csv tsv", "excel": "xlsx xls ods",
    "json": "json", "pptx": "pptx ppt",
}
_KIND_OF = {ext: kind for kind, exts in KINDS.items() for ext in exts.split()}


def kind_of(path: Path) -> str:
    return _KIND_OF.get(path.suffix.lower().lstrip("."), "unknown")


def size_of(path: Path) -> str:
    n = path.stat().st_size
    for unit, step in (("B", 1), ("KB", 1024), ("MB", 1024 ** 2)):
        if n < step * 1024:
            return f"{n} B" if unit == "B" else f"{n / step:.1f} {unit}"
    return f"{n / 1024 ** 3:.1f} GB"


def next_to(src: Path, tag: str, ext: str | None = None) -> Path:
    """Where a result goes: beside the file, as <name>_<tag><ext>."""
    return src.with_name(f"{src.stem}_{tag}{ext or src.suffix}")


def _ai(content) -> str:
    import claude_client as cc
    return cc.complete(content, model=cc.smart_model(), max_tokens=8000).strip()


def _long_saved(path: Path, tag: str, text: str, params: dict, over: int, show: int, label: str) -> str:
    """Long answers are also saved beside the file (unless save=false)."""
    if len(text) > over and params.get("save", True):
        out = next_to(path, tag, ".txt")
        out.write_text(text, encoding="utf-8")
        return f"{text[:show]}...\n\n{label} {out if label.startswith('Full result saved to') else out.name}"
    return text


def _run(cmd: list, timeout: int, **kw):
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=_HIDDEN, **kw)


def _have_ffmpeg() -> bool:
    try:
        _run(["ffmpeg", "-version"], 3)
        return True
    except Exception:
        return False


# ── images ────────────────────────────────────────────────────────────────────────────────────────────────────
_LOOK = {"describe": "Describe this image in detail.",
         "ocr": "Write out all the text you can see in this image, laid out clearly. Only the text.",
         "analyze": "Go through this image in depth: what's in it, the colours, how it's arranged, any text, and "
                    "what it seems to be about.",
         "read": "Read all the text in this image, keeping its layout.",
         "extract_text": "Write out all the text in this image."}
_PIL_FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP", "bmp": "BMP", "tiff": "TIFF"}


def _image_block(img):
    import claude_client as cc
    img = img.convert("RGB") if img.mode not in ("RGB", "L") else img
    img.thumbnail((1568, 1568))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return cc.image_block(buf.getvalue(), "image/jpeg")


def image(path: Path, action: str, params: dict) -> str:
    try:
        from PIL import Image
    except ImportError:
        return "I can't open pictures here: the Pillow package is missing."
    action = action or "describe"
    if action in _LOOK:
        ask = params.get("instruction") or _LOOK[action]
        try:
            said = _ai([{"type": "text", "text": ask}, _image_block(Image.open(path))])
        except Exception as e:
            return f"I couldn't look at the picture: {e}"
        return _long_saved(path, "result", said, params, 500, 300, "Full result saved to:")
    if action == "resize":
        try:
            pic = Image.open(path)
            w, h = pic.size
            width, height, scale = int(params.get("width", 0)), int(params.get("height", 0)), \
                float(params.get("scale", 0))
            if scale:
                size = (int(w * scale), int(h * scale))
            elif width and height:
                size = (width, height)
            elif width:
                size = (width, int(h * width / w))
            elif height:
                size = (int(w * height / h), height)
            else:
                return "How big? Give me a width, a height or a scale."
            out = next_to(path, f"resized_{size[0]}x{size[1]}")
            pic.resize(size, Image.LANCZOS).save(out)
            return f"Resized it from {w}x{h} to {size[0]}x{size[1]}. Saved as {out.name}."
        except Exception as e:
            return f"I couldn't resize it: {e}"
    if action == "convert":
        fmt = str(params.get("format", "png")).lower().strip(".")
        try:
            pic = Image.open(path)
            if fmt == "jpg":
                pic = pic.convert("RGB")
            out = next_to(path, "converted", f".{fmt}")
            pic.save(out, _PIL_FORMATS.get(fmt, fmt.upper()))
            return f"Converted it to {fmt.upper()}. Saved as {out.name}."
        except Exception as e:
            return f"I couldn't convert it: {e}"
    if action == "compress":
        quality = int(params.get("quality", 70))
        try:
            out = next_to(path, f"compressed_q{quality}", ".jpg")
            Image.open(path).convert("RGB").save(out, "JPEG", quality=quality, optimize=True)
            return f"Made it smaller: {size_of(path)} to {size_of(out)}. Saved as {out.name}."
        except Exception as e:
            return f"I couldn't compress it: {e}"
    if action == "info":
        try:
            pic = Image.open(path)
            return f"Picture: {pic.format}, {pic.size[0]}x{pic.size[1]} px, {pic.mode} colour, {size_of(path)}."
        except Exception as e:
            return f"I couldn't read the picture: {e}"
    return image(path, "describe", dict(params, instruction=f"{action}: {params}"))


# ── PDFs ──────────────────────────────────────────────────────────────────────────────────────────────────────
def pdf_text(path: Path, most: int = 50000) -> str:
    pages = []
    try:
        import pdfplumber
        with pdfplumber.open(path) as doc:
            pages = [p.extract_text() or "" for p in doc.pages]
    except ImportError:
        try:
            import PyPDF2
            with open(path, "rb") as fh:
                pages = [p.extract_text() or "" for p in PyPDF2.PdfReader(fh).pages]
        except ImportError:
            return ""
    return "".join(p + "\n" for p in pages)[:most]


_PDF_ASK = {"summarize": "Sum up this PDF briefly:", "analyze": "Go through this document in depth:",
            "translate_hint": "Which language is this document in, and what does it say? Sum it up:",
            "reformat": "Lay this text out cleanly, with a proper structure:"}


def pdf(path: Path, action: str, params: dict) -> str:
    action = action or "summarize"
    if action in ("summarize", "extract_text", "translate_hint", "analyze", "reformat"):
        text = pdf_text(path)
        if not text.strip():
            return "There's no text I can pull out of this PDF (it may be scanned pictures)."
        if action == "extract_text":
            out = next_to(path, "text", ".txt")
            out.write_text(text, encoding="utf-8")
            return f"Pulled out the text ({len(text)} characters). Saved as {out.name}."
        try:
            said = _ai(f"{_PDF_ASK[action]}\n\n{text}")
        except Exception as e:
            return f"The AI couldn't go through it: {e}"
        return _long_saved(path, action, said, params, 600, 400, "Full result saved as")
    if action == "info":
        try:
            import pdfplumber
            with pdfplumber.open(path) as doc:
                return f"PDF: {len(doc.pages)} pages, {size_of(path)}."
        except Exception:
            return f"PDF: {size_of(path)}."
    if action == "to_word":
        text = pdf_text(path)
        if not text:
            return "There's no text in it to put in a Word file."
        try:
            from docx import Document
        except ImportError:
            return "I can't make Word files here: the python-docx package is missing."
        doc = Document()
        doc.add_heading(path.stem, 0)
        for block in text.split("\n\n"):
            if block.strip():
                doc.add_paragraph(block.strip())
        out = next_to(path, "converted", ".docx")
        doc.save(out)
        return f"Made a Word file of it. Saved as {out.name}."
    return f"I can't do '{action}' with a PDF. I can summarize, extract_text, info or to_word."


# ── documents and plain text ──────────────────────────────────────────────────────────────────────────────────
_DOC_ASK = {"summarize": ("Sum up this document briefly:", 40000), "analyze": ("Go through this document:", 40000),
            "reformat": ("Lay this text out cleanly, with proper headings and paragraphs:", 40000),
            "fix": ("Fix the grammar, spelling and style in this text:", 40000),
            "translate_hint": ("Which language is this, and what does it say? Sum it up:", 10000),
            "to_bullet": ("Turn this text into a clear bullet-point summary:", 40000)}


def _doc_text(path: Path, kind: str) -> str:
    if kind != "docx":
        return path.read_text(encoding="utf-8", errors="ignore")
    try:
        from docx import Document
        return "\n".join(p.text for p in Document(path).paragraphs)
    except ImportError:
        return "(The python-docx package is missing, so the Word file can't be opened.)"
    except Exception as e:
        return f"(The Word file couldn't be opened: {e})"


def document(path: Path, kind: str, action: str, params: dict) -> str:
    action = action or "summarize"
    text = _doc_text(path, kind)
    if not text.strip():
        return "The file looks empty."
    if action == "word_count":
        return f"{len(text.split())} words, {len(text)} characters, {text.count(chr(10))} lines."
    if action == "extract_text":
        if kind == "text":
            return text[:2000]
        out = next_to(path, "extracted", ".txt")
        out.write_text(text, encoding="utf-8")
        return f"Pulled out the text. Saved as {out.name}."
    if action in _DOC_ASK:
        ask, most = _DOC_ASK[action]
    else:                                                # anything else, in words
        ask, most = params.get("instruction") or action, 40000
        action = "custom"
    try:
        said = _ai(f"{ask}\n\n{text[:most]}")
    except Exception as e:
        return f"The AI couldn't go through it: {e}"
    return _long_saved(path, action, said, params, 600, 400, "Full result saved as")


# ── spreadsheets ──────────────────────────────────────────────────────────────────────────────────────────────
def _table(path: Path, kind: str):
    import pandas as pd
    if kind == "csv":
        return pd.read_csv(path, sep="\t" if path.suffix.lower() == ".tsv" else ",", encoding="utf-8",
                           encoding_errors="replace")
    return pd.read_excel(path)


def _save_table(df, out: Path):
    if out.suffix.lower() in (".xlsx", ".xls", ".ods"):
        df.to_excel(out.with_suffix(".xlsx"), index=False)
        return out.with_suffix(".xlsx")
    df.to_csv(out, index=False, encoding="utf-8")
    return out


def table(path: Path, kind: str, action: str, params: dict) -> str:
    try:
        import pandas  # noqa: F401  (just checking it's there)
    except ImportError:
        return "I can't open spreadsheets here: the pandas package is missing."
    action = action or "analyze"
    try:
        df = _table(path, kind)
    except Exception as e:
        return f"I couldn't open it: {e}"
    columns = [str(c) for c in df.columns]
    if action == "info":
        return f"{len(df)} rows, {len(columns)} columns: {', '.join(columns)}. {size_of(path)}."
    if action == "stats":
        try:
            return "The numbers:\n" + df.describe(include="all").to_string()[:2000]
        except Exception as e:
            return f"I couldn't work out the numbers: {e}"
    if action == "analyze":
        try:
            return _ai(f"Here's a table with {len(df)} rows and these columns: {columns}. The first rows:\n"
                       f"{df.head(50).to_string()}\n\nWhat stands out: patterns, trends, anything notable?")
        except Exception as e:
            return f"The AI couldn't go through it: {e}"
    if action in ("convert", "to_csv", "to_excel", "to_json"):
        fmt = {"to_csv": "csv", "to_excel": "xlsx", "to_json": "json"}.get(action) or \
            str(params.get("format", "csv")).lower().strip(".")
        try:
            out = next_to(path, "converted", f".{fmt}")
            if fmt == "xlsx":
                df.to_excel(out, index=False)
            elif fmt == "json":
                df.to_json(out, orient="records", force_ascii=False, indent=2)
            elif fmt == "csv":
                df.to_csv(out, index=False, encoding="utf-8")
            else:
                return f"I can convert it to csv, xlsx or json, not {fmt}."
            return f"Converted it to {fmt.upper()}. Saved as {out.name}."
        except Exception as e:
            return f"I couldn't convert it: {e}"
    if action == "filter":
        col, value, how = params.get("column", ""), params.get("value", ""), params.get("condition", "equals")
        if not col or col not in df.columns:
            return f"There's no column called '{col}'. The columns are: {', '.join(columns)}."
        try:
            if how == "contains":
                rows = df[df[col].astype(str).str.contains(str(value), case=False)]
            elif how == "gt":
                rows = df[df[col] > float(value)]
            elif how == "lt":
                rows = df[df[col] < float(value)]
            else:
                rows = df[df[col] == value]
            out = next_to(path, "filtered", ".csv")
            rows.to_csv(out, index=False)
            return f"{len(rows)} rows match. Saved as {out.name}."
        except Exception as e:
            return f"I couldn't filter it: {e}"
    if action == "sort":
        col = params.get("column") or df.columns[0]
        try:
            out = _save_table(df.sort_values(col, ascending=params.get("ascending", True)), next_to(path, "sorted"))
            return f"Sorted it by '{col}'. Saved as {out.name}."
        except Exception as e:
            return f"I couldn't sort it: {e}"
    try:
        return _ai(f"Do this with the table: {action}\nThe table ({len(df)} rows, columns {columns}):\n"
                   f"{df.head(30).to_string()}")
    except Exception as e:
        return f"That didn't work: {e}"


# ── JSON ──────────────────────────────────────────────────────────────────────────────────────────────────────
def json_file(path: Path, action: str, params: dict) -> str:
    action = action or "analyze"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return f"That isn't valid JSON: {e}"
    if action == "validate":
        return f"It's valid JSON: a {type(data).__name__}, {size_of(path)}."
    if action == "format":
        out = next_to(path, "formatted", ".json")
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return f"Tidied it up. Saved as {out.name}."
    if action == "to_csv":
        try:
            import pandas as pd
        except ImportError:
            return "I can't make CSV files here: the pandas package is missing."
        if not isinstance(data, list):
            return "To turn JSON into a CSV, it has to be a list of objects."
        out = next_to(path, "converted", ".csv")
        pd.DataFrame(data).to_csv(out, index=False)
        return f"Made a CSV of it. Saved as {out.name}."
    shown = json.dumps(data, indent=2, ensure_ascii=False)[:8000]
    ask = params.get("instruction") or (f"{action.capitalize()} this JSON data." if action in
                                        ("analyze", "summarize", "extract") else action)
    try:
        return _ai(f"{ask}\n\nThe JSON:\n{shown}")
    except Exception as e:
        return f"The AI couldn't go through it: {e}"


# ── code ──────────────────────────────────────────────────────────────────────────────────────────────────────
_CODE_ASK = {"explain": "Explain clearly what this {ext} code does.",
             "review": "Review this {ext} code: bugs, problems, and what could be better.",
             "fix": "Fix the bugs in this {ext} code and give back the corrected version.",
             "optimize": "Make this {ext} code faster and easier to read.",
             "document": "Add proper documentation and comments to this {ext} code.",
             "summarize": "Sum up what this {ext} code does.",
             "test": "Write unit tests for this {ext} code."}


def _python() -> str:
    exe = Path(sys.executable)
    plain = exe.with_name("python.exe")
    return str(plain) if exe.name.lower() == "pythonw.exe" and plain.exists() else sys.executable


def code(path: Path, action: str, params: dict) -> str:
    action = action or "explain"
    text = path.read_text(encoding="utf-8", errors="ignore")
    ext = path.suffix.lstrip(".")
    if action == "run":
        if ext != "py":
            return f"I can only run Python files from here, not .{ext}."
        import no_delete                                 # (Nov 20: programs he runs can't delete anything for good)
        try:
            done = _run([_python(), str(path)], 30, text=True, encoding="utf-8", errors="replace",
                        cwd=str(path.parent), env=no_delete.guarded_env())
        except subprocess.TimeoutExpired:
            return "It was still running after 30 seconds, so I stopped it."
        except Exception as e:
            return f"It didn't run: {e}"
        said = done.stdout or done.stderr
        return f"Output:\n{said[:2000]}" if said else "It ran and printed nothing."
    if action == "info":
        return f"Code file: {text.count(chr(10))} lines, {len(text.split())} words, {size_of(path)}."
    ask = _CODE_ASK[action].format(ext=ext) if action in _CODE_ASK else (params.get("instruction") or action)
    try:
        said = _ai(f"{ask}\n\n```{ext}\n{text[:30000]}\n```")
    except Exception as e:
        return f"The AI couldn't go through it: {e}"
    if action in ("fix", "optimize", "document") and params.get("save", True):
        out = next_to(path, action)
        block = re.search(r"```(?:\w+)?\n(.*?)```", said, re.DOTALL)
        out.write_text(block.group(1) if block else said, encoding="utf-8")
        return f"{said[:400]}...\n\nSaved as {out.name}."
    return said


# ── sound ─────────────────────────────────────────────────────────────────────────────────────────────────────
def transcribe(path: Path) -> str:
    """Speech in a sound file -> text, on this PC (Whisper)."""
    from faster_whisper import WhisperModel
    parts, _ = WhisperModel("base", device="cpu", compute_type="int8").transcribe(str(path))
    return " ".join(p.text for p in parts).strip()


def audio(path: Path, action: str, params: dict) -> str:
    action = action or "transcribe"
    if action == "transcribe":
        try:
            said = transcribe(path)
        except Exception as e:
            return f"I couldn't transcribe it: {e}"
        if params.get("save", True):
            out = next_to(path, "transcript", ".txt")
            out.write_text(said, encoding="utf-8")
            return f"Transcript saved as {out.name}.\n\nIt starts: {said[:300]}"
        return said
    try:
        from pydub import AudioSegment
    except ImportError:
        if action == "info":
            return f"Sound file, {size_of(path)} (the pydub package would tell me more)."
        return "I can't edit sound here: the pydub package is missing."
    try:
        clip = AudioSegment.from_file(path)
        if action == "info":
            mins, secs = divmod(int(len(clip) / 1000), 60)
            return f"Sound: {mins}m {secs}s, {clip.channels} channel(s), {clip.frame_rate} Hz, {size_of(path)}."
        if action == "convert":
            fmt = str(params.get("format", "mp3")).lstrip(".")
            out = next_to(path, "converted", f".{fmt}")
            clip.export(out, format=fmt)
            return f"Converted it to {fmt.upper()}. Saved as {out.name}."
        if action == "trim":
            start, end = float(params.get("start", 0)), float(params.get("end", 0))
            out = next_to(path, f"trim_{int(start)}s_{int(end)}s")
            clip[int(start * 1000):int(end * 1000) if end else len(clip)].export(out, format=path.suffix.lstrip("."))
            return f"Trimmed it ({int(start)}s to {int(end)}s). Saved as {out.name}."
    except Exception as e:
        return f"That didn't work ({action}): {e}"
    return f"I can't do '{action}' with a sound file. I can transcribe, info, convert or trim."


# ── video ─────────────────────────────────────────────────────────────────────────────────────────────────────
def video(path: Path, action: str, params: dict) -> str:
    action = action or "info"
    if action == "info":
        try:
            done = _run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams",
                         str(path)], 10, text=True)
            data = json.loads(done.stdout)
            mins, secs = divmod(int(float(data.get("format", {}).get("duration", 0))), 60)
            pic = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
            return (f"Video: {mins}m {secs}s, {pic.get('width', '?')}x{pic.get('height', '?')}, "
                    f"{pic.get('r_frame_rate', '?')} fps, {size_of(path)}.")
        except Exception:
            return f"Video file, {size_of(path)}."
    if not _have_ffmpeg():
        return "I need ffmpeg for that, and it isn't installed."
    src = str(path)
    try:
        if action == "extract_audio":
            out = next_to(path, "audio", ".mp3")
            _run(["ffmpeg", "-i", src, "-q:a", "0", "-map", "a", str(out), "-y"], 300)
            return f"Pulled out the sound. Saved as {out.name}."
        if action == "trim":
            out = next_to(path, "trim")
            cmd = ["ffmpeg", "-i", src, "-ss", str(params.get("start", "00:00:00"))]
            if params.get("end"):
                cmd += ["-to", str(params["end"])]
            _run(cmd + ["-c", "copy", str(out), "-y"], 600)
            return f"Trimmed it. Saved as {out.name}."
        if action == "extract_frame":
            when = str(params.get("timestamp", "00:00:01"))
            out = next_to(path, f"frame_{when.replace(':', '')}", ".jpg")
            _run(["ffmpeg", "-i", src, "-ss", when, "-vframes", "1", str(out), "-y"], 30)
            return f"Saved the frame at {when} as {out.name}."
        if action == "compress":
            crf = int(params.get("quality", 28))
            out = next_to(path, f"compressed_crf{crf}", ".mp4")
            _run(["ffmpeg", "-i", src, "-c:v", "libx264", "-crf", str(crf), "-preset", "medium", "-c:a", "copy",
                  str(out), "-y"], 1800)
            return f"Made it smaller: {size_of(path)} to {size_of(out)}. Saved as {out.name}."
        if action == "convert":
            fmt = str(params.get("format", "mp4")).lstrip(".")
            out = next_to(path, "converted", f".{fmt}")
            _run(["ffmpeg", "-i", src, str(out), "-y"], 1800)
            return f"Converted it to {fmt.upper()}. Saved as {out.name}."
        if action == "transcribe":
            fd, tmp = tempfile.mkstemp(suffix=".mp3")
            os.close(fd)
            try:
                _run(["ffmpeg", "-i", src, "-q:a", "0", "-map", "a", tmp, "-y"], 300)
                if not params.get("save", True):
                    return audio(Path(tmp), "transcribe", dict(params, save=False))
                return _video_transcript(path, Path(tmp))
            finally:
                try:
                    os.unlink(tmp)                       # (our own temp file)
                except OSError:
                    pass
    except Exception as e:
        return f"That didn't work ({action}): {e}"
    return (f"I can't do '{action}' with a video. I can info, trim, extract_audio, extract_frame, compress, "
            "transcribe or convert.")


def _video_transcript(video_path: Path, sound: Path) -> str:
    try:
        said = transcribe(sound)
    except Exception as e:
        return f"I couldn't transcribe it: {e}"
    out = next_to(video_path, "transcript", ".txt")
    out.write_text(said, encoding="utf-8")
    return f"Transcript saved as {out.name}.\n\nIt starts: {said[:300]}"


# ── archives and slides ───────────────────────────────────────────────────────────────────────────────────────
def archive(path: Path, action: str, params: dict) -> str:
    action = action or "list"
    if action == "list":
        import tarfile
        import zipfile
        ext = path.suffix.lower()
        try:
            if ext == ".zip":
                with zipfile.ZipFile(path) as z:
                    names = z.namelist()
            elif ext in (".tar", ".gz", ".bz2", ".xz"):
                with tarfile.open(path) as t:
                    names = t.getnames()
            else:
                return f"I can't look inside {ext} files."
        except Exception as e:
            return f"I couldn't look inside it: {e}"
        more = f"\n... and {len(names) - 30} more" if len(names) > 30 else ""
        return f"{len(names)} file{'s' if len(names) != 1 else ''} inside:\n" + "\n".join(names[:30]) + more
    if action == "extract":
        dest = Path(params.get("destination") or path.parent / path.stem)
        dest.mkdir(parents=True, exist_ok=True)
        try:
            if path.suffix.lower() in (".tar", ".gz", ".bz2", ".xz"):
                shutil.unpack_archive(path, dest, filter="data")   # (nothing can land outside the folder)
            else:
                shutil.unpack_archive(path, dest)
            return f"Unpacked it into {dest}."
        except Exception as e:
            return f"I couldn't unpack it: {e}"
    return f"I can't do '{action}' with an archive. I can list or extract."


def slides(path: Path, action: str, params: dict) -> str:
    action = action or "summarize"
    if action not in ("summarize", "extract_text", "analyze"):
        return f"I can't do '{action}' with slides. I can summarize, extract_text or analyze."
    try:
        from pptx import Presentation
        text = "\n".join(f"\n--- Slide {i} ---\n" + "".join(s.text.strip() + "\n" for s in slide.shapes
                                                            if hasattr(s, "text") and s.text.strip())
                         for i, slide in enumerate(Presentation(path).slides, 1))
    except ImportError:
        text = "(The python-pptx package is missing, so the slides can't be opened.)"
    if action == "extract_text":
        out = next_to(path, "text", ".txt")
        out.write_text(text, encoding="utf-8")
        return f"Pulled out the text. Saved as {out.name}."
    try:
        return _ai(f"{'Sum up' if action == 'summarize' else 'Go through'} this presentation:\n{text[:30000]}")
    except Exception as e:
        return f"The AI couldn't go through it: {e}"


def file_processor(parameters: dict, player=None, speak=None) -> str:
    p = parameters or {}
    raw = str(p.get("file_path") or "").strip()
    if not raw:
        return "Which file, sir? I need its path."
    path = Path(raw)
    if not path.exists():
        return f"I can't find {raw}."
    if not path.is_file():
        return f"{raw} is a folder, not a file."
    kind = kind_of(path)
    action = str(p.get("action") or "").lower().strip()
    params = dict(p, instruction=p.get("instruction", ""))
    note = f"[Files] {kind} | {path.name} | {action or 'auto'}"
    print(note)
    if player:
        player.write_log(note)
    if kind == "unknown":
        try:
            start = path.read_text(encoding="utf-8", errors="ignore")[:10000]
            return _ai(f"File: {path.name}\nThe start of it:\n{start}\n\nDo this: "
                       f"{action or params['instruction'] or 'Say what this file contains and what could be done with it.'}")
        except Exception as e:
            return f"I don't know what kind of file {path.suffix} is, and couldn't read it: {e}"
    jobs = {"image": image, "pdf": pdf, "json": json_file, "code": code, "audio": audio, "video": video,
            "archive": archive, "pptx": slides,
            "docx": lambda f, a, x: document(f, "docx", a, x), "text": lambda f, a, x: document(f, "text", a, x),
            "csv": lambda f, a, x: table(f, "csv", a, x), "excel": lambda f, a, x: table(f, "excel", a, x)}
    try:
        return jobs[kind](path, action, params) or "Done."
    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"That didn't work: {e}"
