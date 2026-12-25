from __future__ import annotations

import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path

GROUPS = {
    "Images": ".jpg .jpeg .png .gif .bmp .webp .svg .ico .heic",
    "Documents": ".pdf .doc .docx .txt .xls .xlsx .ppt .pptx .csv .odt .ods .odp",
    "Videos": ".mp4 .avi .mkv .mov .wmv .flv .webm .m4v",
    "Music": ".mp3 .wav .flac .aac .ogg .wma .m4a",
    "Archives": ".zip .rar .7z .tar .gz .bz2 .xz",
    "Code": ".py .js .ts .html .css .json .xml .cpp .java .cs .go .rs .sh .php",
    "Executables": ".exe .msi .bat .cmd .appimage .deb .rpm",
}
_GROUP_OF = {ext: g for g, exts in GROUPS.items() for ext in exts.split()}
_LEAVE = {".lnk", ".url"}
_PICTURES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def desktop_dir() -> Path:
    from actions.winutil import folder
    return folder("desktop")


def _loose_files():
    for f in desktop_dir().iterdir():
        if f.is_file() and not f.name.startswith(".") and f.suffix.lower() not in _LEAVE:
            yield f


def _size(n: int) -> str:
    return f"{n / 1024:.1f} KB" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} MB"


def set_wallpaper(image: str) -> str:
    pic = Path(image).expanduser().resolve()
    if not pic.exists():
        return f"Image not found: {image}"
    if pic.suffix.lower() not in _PICTURES:
        return f"I can't use a {pic.suffix} file as wallpaper. Use jpg, png, bmp or webp."
    try:
        use = pic
        if pic.suffix.lower() in (".png", ".webp"):
            try:
                from PIL import Image
                fd, tmp = tempfile.mkstemp(suffix=".bmp")
                os.close(fd)
                Image.open(pic).convert("RGB").save(tmp, "BMP")
                use = Path(tmp)
            except ImportError:
                pass
        import ctypes
        if not ctypes.windll.user32.SystemParametersInfoW(20, 0, str(use), 3):
            return "Windows didn't take that picture, so the wallpaper is the same."
        return f"Wallpaper set: {pic.name}"
    except Exception as e:
        return f"I couldn't change the wallpaper: {e}"


def set_wallpaper_from_url(url: str) -> str:
    try:
        import requests
        import io
        from PIL import Image
        got = requests.get(url, timeout=20)
        got.raise_for_status()
        try:
            pic = Image.open(io.BytesIO(got.content)).convert("RGB")
        except Exception:
            return "That link isn't a picture, so I left the wallpaper alone. I need the picture's own link."
        keep = Path(__file__).resolve().parent.parent / "config" / "wallpaper.jpg"
        pic.save(keep, "JPEG", quality=95)
        return set_wallpaper(str(keep))
    except Exception as e:
        return f"I couldn't download that picture: {e}"


def current_wallpaper() -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as k:
            return f"Current wallpaper: {winreg.QueryValueEx(k, 'Wallpaper')[0]}"
    except Exception as e:
        return f"I couldn't read the wallpaper setting: {e}"


def organize(mode: str = "by_type") -> str:
    by_date = (mode or "").lower() == "by_date"
    moved, clashes = [], 0
    for f in list(_loose_files()):
        folder = (datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m") if by_date
                  else _GROUP_OF.get(f.suffix.lower(), "Others"))
        dest = desktop_dir() / folder
        dest.mkdir(exist_ok=True)
        if (dest / f.name).exists():
            clashes += 1
            continue
        shutil.move(str(f), str(dest / f.name))
        moved.append(f"{f.name} → {folder}/")
    said = f"Desktop organized ({'by_date' if by_date else 'by_type'}): {len(moved)} files moved."
    if moved:
        said += "\n" + "\n".join(moved[:8]) + (f"\n... and {len(moved) - 8} more." if len(moved) > 8 else "")
    if clashes:
        said += f"\n{clashes} file(s) left where they were (a file with that name was already there)."
    return said


def clean() -> str:
    box = desktop_dir() / f"Desktop Archive {datetime.now():%Y-%m-%d}"
    box.mkdir(exist_ok=True)
    n = 0
    for f in list(_loose_files()):
        if not (box / f.name).exists():
            shutil.move(str(f), str(box / f.name))
            n += 1
    return f"Desktop cleaned: {n} files archived to '{box.name}'."


def list_items() -> str:
    rows = []
    for item in sorted(desktop_dir().iterdir(), key=lambda x: x.name.lower()):
        if item.name.startswith("."):
            continue
        if item.is_dir():
            try:
                inside = sum(1 for _ in item.iterdir())
            except PermissionError:
                inside = "?"
            rows.append(f"Folder: {item.name} ({inside} items)")
        else:
            rows.append(f"File: {item.name} ({_size(item.stat().st_size)})")
    return f"Desktop ({len(rows)} items):\n" + "\n".join(rows) if rows else "Desktop is empty."


def stats() -> str:
    items = list(desktop_dir().iterdir())
    files = [i for i in items if i.is_file()]
    return (f"Desktop: {len(files)} files, {sum(1 for i in items if i.is_dir())} folders, "
            f"{_size(sum(f.stat().st_size for f in files))}. ({desktop_dir()})")


_OK_BUILTINS = ("len str int float bool list dict tuple range enumerate sorted isinstance max min "
                "sum abs zip map filter round reversed any all set").split()
_BAD_ATTRS = {"unlink", "rmdir", "rename", "replace", "chmod", "lchmod", "symlink_to", "hardlink_to", "link_to",
              "os", "sys", "gi_frame", "gi_code", "gi_yieldfrom", "f_globals", "f_locals", "f_builtins", "f_back",
              "f_code", "tb_frame", "tb_next", "cr_frame", "cr_code", "ag_frame", "ag_code", "co_code", "mro",
              "func_globals", "with_traceback"}
_RUNNABLE = {".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".scr", ".pif",
             ".com", ".exe", ".msi", ".reg", ".lnk", ".url", ".dll", ".py", ".pyw", ".cpl", ".inf", ".jar", ".sys"}


def _code_problem(code: str) -> str:
    import ast
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"it isn't valid Python ({e.msg})"
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal)):
            return "it tried to import something"
        if isinstance(n, ast.Attribute) and (n.attr.startswith("_") or n.attr in _BAD_ATTRS):
            return f"it tried to use .{n.attr}"
        if isinstance(n, ast.Name) and n.id.startswith("_"):
            return f"it tried to use {n.id}"
    return ""


def _write_ok(p) -> None:
    real = Path(os.path.realpath(str(p)))
    low = str(real).lower()
    home = str(Path.home()).lower()
    sysdrive = (os.environ.get("SystemDrive") or "C:").lower()
    jarvis = str(Path(__file__).resolve().parent.parent).lower()
    if real.suffix.lower() in _RUNNABLE:
        raise PermissionError(f"not allowed to make a {real.suffix} file")
    if low.startswith(jarvis) or "\\appdata\\" in low + "\\" or "\\start menu\\" in low:
        raise PermissionError("not allowed to write there")
    if low.startswith(sysdrive) and not low.startswith(home + "\\"):
        raise PermissionError("only your own folders can be written to")


class _BoxPath(type(Path())):
    def write_text(self, *a, **k):
        _write_ok(self)
        return super().write_text(*a, **k)

    def write_bytes(self, *a, **k):
        _write_ok(self)
        return super().write_bytes(*a, **k)

    def open(self, mode="r", *a, **k):
        if any(c in mode for c in "wax+"):
            _write_ok(self)
        return super().open(mode, *a, **k)

    def touch(self, *a, **k):
        _write_ok(self)
        return super().touch(*a, **k)

    def mkdir(self, *a, **k):
        _write_ok(self)
        return super().mkdir(*a, **k)

    def _no(self, *a, **k):
        raise PermissionError("the box never deletes, moves or renames")

    unlink = rmdir = rename = replace = chmod = lchmod = symlink_to = hardlink_to = _no


def _copy2(src, dst):
    d = Path(str(dst))
    _write_ok(d / Path(str(src)).name if d.is_dir() else d)
    return shutil.copy2(str(src), str(dst))


def _copytree(src, dst, **_):
    _write_ok(dst)
    return shutil.copytree(str(src), str(dst))


def _box(out: list) -> dict:
    import builtins
    import types
    allowed = {n: getattr(builtins, n) for n in _OK_BUILTINS}
    allowed["print"] = lambda *a: out.append(" ".join(str(x) for x in a))
    op = os.path
    box = {"__builtins__": allowed, "Path": _BoxPath, "time": types.SimpleNamespace(sleep=time.sleep, time=time.time),
           "os_path": types.SimpleNamespace(**{n: getattr(op, n) for n in (
               "join", "exists", "isfile", "isdir", "getsize", "getmtime", "getctime", "basename", "dirname",
               "splitext", "split", "expanduser", "abspath", "normpath")}),
           "shutil": types.SimpleNamespace(copy2=_copy2, copytree=_copytree, disk_usage=shutil.disk_usage)}
    try:
        import winreg
        box["winreg"] = types.SimpleNamespace(OpenKey=winreg.OpenKey, QueryValueEx=winreg.QueryValueEx,
                                              HKEY_CURRENT_USER=winreg.HKEY_CURRENT_USER)
    except ImportError:
        pass
    return box


def _write_task_code(task: str) -> str:
    from claude_client import client
    ask = (f"Write a few lines of Python for this Windows Desktop task: {task}\n"
           f"The Desktop is {desktop_dir()}.\n"
           "You may only use: Path (to look at files and folders), os_path (join, exists, isfile, isdir, getsize, "
           "getmtime, basename, dirname, splitext), shutil.copy2, shutil.copytree, shutil.disk_usage, time.sleep, "
           "winreg (OpenKey and QueryValueEx on HKEY_CURRENT_USER, reading only), print (for the answer), and basic "
           "built-ins (no getattr). No imports, no names starting with _, no deleting or moving files, no running "
           "programs, no exec or eval, no mouse "
           "or keyboard. Only write a file if the task asks for one. If it can't be done that way, reply with "
           "the single word UNSAFE. Reply with the code only, no explanation and no ``` fences.")
    try:
        return client.chat(ask, system="You write short Python snippets. Reply with code only.")
    except Exception as e:
        return "ERROR: " + str(e)


def _run_task_code(code: str) -> str:
    code = (code or "").strip()
    if not code or code == "UNSAFE":
        return "I can't do that one safely from here."
    if code.startswith("ERROR:"):
        return f"Couldn't work out how to do that: {code[6:].strip()[:200]}"
    if code.startswith("```"):
        code = "\n".join(code.splitlines()[1:-1]).strip()
    why = _code_problem(code)
    if why:
        print(f"[Desktop] task code refused: {why}\n{code[:300]}")
        return f"I didn't run that: {why}, which isn't allowed for Desktop tasks."
    out: list = []
    try:
        exec(compile(code, "<desktop task>", "exec"), _box(out))
        return "\n".join(out) or "Done."
    except Exception as e:
        print(f"[Desktop] the task code failed: {e}\n{code[:300]}")
        return f"That didn't work: {e}"


def desktop_control(parameters: dict = None, response=None, player=None, session_memory=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "").strip().lower()
    task = str(p.get("task") or "").strip()
    if player:
        player.write_log(f"[Desktop] {action or task[:40]}")
    try:
        if action == "wallpaper":
            return set_wallpaper(p["path"]) if p.get("path") else "Which picture, sir? I need its path."
        if action == "wallpaper_url":
            return set_wallpaper_from_url(p["url"]) if p.get("url") else "Which picture, sir? I need its link."
        if action == "current_wallpaper":
            return current_wallpaper()
        if action == "organize":
            return organize(str(p.get("mode") or "by_type"))
        if action == "clean":
            return clean()
        if action == "list":
            return list_items()
        if action == "stats":
            return stats()
        what = task or str(p.get("description") or "").strip() or (action if action != "task" else "")
        if not what:
            return "What should I do on the Desktop?"
        if player:
            player.write_log("[Desktop] Working it out...")
        print(f"[Desktop] task: {what}")
        return _run_task_code(_write_task_code(what))
    except Exception as e:
        print(f"[Desktop] failed: {e}")
        return f"Something went wrong on the Desktop: {e}"
