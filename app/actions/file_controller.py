from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

PLACES = ("desktop", "downloads", "documents", "pictures", "music", "videos")


def where(raw: str) -> Path:
    word = (raw or "").strip()
    if word.lower() == "home":
        return Path.home()
    p = Path(word).expanduser()
    if p.is_absolute() or not word:
        return p
    first, *rest = p.parts
    from actions.winutil import folder
    base = folder(first) if first.lower() in PLACES else Path.home() / ("" if first.lower() == "home" else first)
    return base.joinpath(*rest)


def _keep(target: Path) -> str:
    t = target.resolve()
    from actions.winutil import folder
    home = Path.home().resolve()
    if t == Path(t.anchor) or t == home or t in home.parents or t in [folder(p).resolve() for p in PLACES]:
        return f"I won't move, rename or delete {target} itself. Which file or folder inside it?"
    return ""


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def to_recycle_bin(target: Path) -> bool:
    try:
        import send2trash
        send2trash.send2trash(str(target))
        return True
    except ImportError:
        pass
    import ctypes
    from ctypes import wintypes

    class _Op(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", ctypes.c_uint), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAny", wintypes.BOOL),
                    ("hMap", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
    op = _Op(None, 3, str(target.resolve()) + "\0", None, 0x40 | 0x10 | 0x4 | 0x400, False, None, None)
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not target.exists()


def put_old_in_bin(target: Path) -> bool:
    if not target.is_file() or target.stat().st_size == 0:
        return True
    return to_recycle_bin(target)


def _list(folder: Path) -> str:
    if not folder.exists():
        return f"Path not found: {folder}"
    if not folder.is_dir():
        return f"Not a directory: {folder}"
    rows = []
    for item in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if item.name.startswith("."):
            continue
        rows.append(f"Folder: {item.name}/" if item.is_dir() else f"File: {item.name} ({human_size(item.stat().st_size)})")
    if not rows:
        return f"Directory is empty: {folder}"
    return f"Contents of {folder.name}/ ({len(rows)} items):\n" + "\n".join(rows)


def _ask_before_deleting(target: Path) -> str:
    if not target.exists():
        return f"Not found: {target}"
    what = (f"the folder '{target.name}' ({sum(1 for _ in target.rglob('*'))} items inside)" if target.is_dir()
            else f"the file '{target.name}' ({target.stat().st_size / 1e6:.1f} MB)")
    return (f"NOT DELETED YET. Tell the user you're about to move {what} from {target.parent} to the Recycle Bin "
            f"and ask if that's OK. Only after they say yes, call again with confirmed=true.")


def _delete(target: Path) -> str:
    if not target.exists():
        return f"Not found: {target}"
    if to_recycle_bin(target):
        return f"Moved to Recycle Bin: {target.name} (you can restore it from there)"
    return f"Couldn't move {target.name} to the Recycle Bin, so I left it alone (nothing deleted)."


def _move_or_copy(src: Path, dest_raw: str, copy: bool) -> str:
    if not src.exists():
        return f"Source not found: {src}"
    if not dest_raw.strip():
        return "Where should it go? Nothing was moved or copied."
    dest = where(dest_raw)
    if dest.is_dir():
        dest = dest / src.name
    if dest.exists():
        return (f"NOT DONE: there's already something called '{dest.name}' in {dest.parent}, so I left both alone. "
                "Ask which one to keep, or give the new one another name.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if copy:
        (shutil.copytree if src.is_dir() else shutil.copy2)(str(src), str(dest))
        return f"Copied: {src.name} → {dest.parent.name}/"
    shutil.move(str(src), str(dest))
    return f"Moved: {src.name} → {dest.parent.name}/"


def _rename(target: Path, new_name: str) -> str:
    if not target.exists():
        return f"Not found: {target}"
    if not new_name:
        return "What should the new name be?"
    new = target.with_name(new_name)
    if new.exists() and not new.samefile(target):
        return f"There's already something called '{new_name}' there."
    target.rename(new)
    return f"Renamed {target.name} to {new_name}."


def _read(target: Path, limit: int = 3000) -> str:
    if not target.exists():
        return f"File not found: {target}"
    if not target.is_file():
        return f"Not a file: {target}"
    text = target.read_text(encoding="utf-8", errors="ignore")
    return text if len(text) <= limit else text[:limit] + f"\n\n... (cut short: {len(text)} characters in all)"


def _write(target: Path, text: str, append: bool) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    if not append and not put_old_in_bin(target):
        return f"NOT DONE: I couldn't keep a copy of the old {target.name}, so I left it as it was."
    with open(target, "a" if append else "w", encoding="utf-8") as fh:
        fh.write(text)
    return f"{'Appended to' if append else 'Written to'}: {target.name}"


def _find(folder: Path, name: str, ext: str, limit: int) -> str:
    if not folder.exists():
        return f"Search path not found: {folder}"
    if ext and not ext.startswith("."):
        ext = "." + ext
    hits = []
    for f in folder.rglob(f"*{ext}" if ext else "*"):
        if f.is_file() and (not name or name.lower() in f.name.lower()):
            hits.append(f"{f.name} ({human_size(f.stat().st_size)}) in {f.parent}")
            if len(hits) >= limit:
                break
    if not hits:
        return f"No {name or ext or 'files'} found in {folder.name}/"
    return f"Found {len(hits)} file(s):\n" + "\n".join(hits)


def _largest(folder: Path, count: int) -> str:
    if not folder.exists():
        return f"Path not found: {folder}"
    sized = []
    for f in folder.rglob("*"):
        try:
            if f.is_file():
                sized.append((f.stat().st_size, f))
        except OSError:
            continue
    sized.sort(key=lambda t: t[0], reverse=True)
    if not sized:
        return "There are no files there."
    top = sized[:count]
    return "\n".join([f"Top {len(top)} largest files in {folder.name}/:"] +
                     [f"  {human_size(s):>10}  {f.name}  ({f.parent})" for s, f in top])


def _disk(folder: Path) -> str:
    u = shutil.disk_usage(folder)
    return (f"Disk usage for {folder}: {human_size(u.total)} in all, {human_size(u.used)} used "
            f"({u.used / u.total * 100:.1f}%), {human_size(u.free)} free.")


def _info(target: Path) -> str:
    if not target.exists():
        return f"Not found: {target}"
    st = target.stat()
    when = lambda t: datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")
    return "\n".join([f"  Name: {target.name}", f"  Type: {'Folder' if target.is_dir() else 'File'}",
                      f"  Size: {human_size(st.st_size)}", f"  Location: {target.parent}",
                      f"  Created: {when(st.st_ctime)}", f"  Modified: {when(st.st_mtime)}",
                      f"  Extension: {target.suffix or 'None'}"])


def file_controller(parameters: dict, response=None, player=None, session_memory=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "").strip().lower()
    base = where(str(p.get("path") or "desktop"))
    name = str(p.get("name") or "")
    target = base / name if name else base
    try:
        if action == "list":
            said = _list(base)
        elif action == "create_file":
            if target.exists():
                said = (f"NOT DONE: {target.name} is already there ({target}). Ask before replacing it (write), or use "
                        "another name.")
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(p.get("content") or ""), encoding="utf-8")
                said = f"File created: {target}"
        elif action == "create_folder":
            target.mkdir(parents=True, exist_ok=True)
            said = f"Folder created: {target}"
        elif action in ("delete", "move", "rename") and _keep(target):
            said = _keep(target)
        elif action == "delete":
            said = _delete(target) if p.get("confirmed") else _ask_before_deleting(target)
        elif action in ("move", "copy"):
            said = _move_or_copy(target, str(p.get("destination") or ""), action == "copy")
        elif action == "rename":
            said = _rename(target, str(p.get("new_name") or ""))
        elif action == "read":
            said = _read(target)
        elif action == "write":
            said = _write(target, str(p.get("content") or ""), bool(p.get("append")))
        elif action == "find":
            said = _find(base, name, str(p.get("extension") or ""), int(p.get("max_results") or 20))
        elif action == "largest":
            said = _largest(base, int(p.get("count") or 10))
        elif action == "disk_usage":
            said = _disk(base)
        elif action == "organize_desktop":
            from actions.desktop import organize
            said = organize("by_type")
        elif action == "info":
            said = _info(target)
        else:
            said = f"I don't know the file action '{action}'."
    except PermissionError:
        said = f"Windows wouldn't let me do that ({action}): permission denied."
    except Exception as e:
        said = f"That didn't work ({action}): {e}"
    if player:
        player.write_log(f"[file] {said[:60]}")
    return said
