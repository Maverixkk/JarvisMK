"""Meaning-based memory for Jarvis, built ON TOP of the Obsidian vault (the vault stays the real memory).

Every note in the vault and every line of Jarvis Memory gets turned into 384 numbers by a small embedding model
(BAAI/bge-small-en-v1.5, 67 MB, runs on the processor — never the graphics card). Things that MEAN similar stuff
end up with similar numbers, so "play something for homework" finds "likes lofi while studying" even with no
words in common.

The numbers are kept in config/memory_index/ (a side file, like the index at the back of a book) — nothing is
ever written into your notes. Only notes that changed get re-done (by content hash), so after the first build
(a few seconds to a minute, in the background) updates take milliseconds. If anything here isn't available,
Jarvis simply works the old way (newest memories + word search).
"""
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
INDEX_DIR = BASE / "config" / "memory_index"
MODEL_DIR = BASE / "config" / "embed_model"
MODEL = "BAAI/bge-small-en-v1.5"
SKIP_FOLDERS = {"_Archive", "Daily", "Review", ".obsidian", ".trash"}
NOTE_CHARS = 900                 # how much of each note is read for its meaning (title + the start of it)

_lock = threading.Lock()
_state = {"model": None, "items": [], "vecs": None, "ready": False, "building": False, "failed": "",
          "installing": False, "built_at": 0.0}


# ── the model ─────────────────────────────────────────────────────────────────
def _install():
    """One time: pip install fastembed (small; uses the onnxruntime Jarvis already has)."""
    _state["installing"] = True
    try:
        py = Path(sys.executable).with_name("python.exe")
        py = str(py) if py.exists() else sys.executable
        print("[Vectors] installing the meaning-search library (one time, about a minute)...")
        r = subprocess.run([py, "-m", "pip", "install", "-q", "fastembed"], capture_output=True, text=True,
                           timeout=1800, creationflags=0x08000000 if sys.platform == "win32" else 0)
        print(f"[Vectors] install finished (exit {r.returncode}) {(r.stderr or '')[-200:]}")
        return r.returncode == 0
    except Exception as e:
        print(f"[Vectors] install failed: {e}")
        return False
    finally:
        _state["installing"] = False


def _model():
    if _state["model"] is not None:
        return _state["model"]
    try:
        from fastembed import TextEmbedding
    except ImportError:
        if not _install():
            raise RuntimeError("fastembed couldn't be installed")
        import importlib
        importlib.invalidate_caches()
        from fastembed import TextEmbedding
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    _state["model"] = TextEmbedding(MODEL, cache_dir=str(MODEL_DIR), threads=2,
                                    providers=["CPUExecutionProvider"])        # processor only: games keep the GPU
    return _state["model"]


def _norm(m):
    import numpy as np
    m = np.asarray(m, dtype=np.float32)
    n = np.linalg.norm(m, axis=-1, keepdims=True)
    return m / np.maximum(n, 1e-8)


def embed_passages(texts: list[str]):
    return _norm(list(_model().passage_embed(texts)))


def embed_query(text: str):
    return _norm(list(_model().query_embed([text]))[0])


# ── what gets indexed ─────────────────────────────────────────────────────────
def _clean(text: str) -> str:
    t = re.sub(r"^---.*?---\s*", "", text or "", flags=re.S)                     # front matter
    t = re.sub(r"\[\[([^\]|]+)(\|([^\]]+))?\]\]", lambda m: m.group(3) or m.group(1), t)
    t = re.sub(r"_\(\d{4}-\d\d-\d\d\)_", "", t)
    lines = [l for l in t.splitlines() if l.strip() and not re.match(r"\s*(Type: |Linked from|Part of )", l)]
    return re.sub(r"[#*>`]+", "", "\n".join(lines)).strip()


def _items() -> list[dict]:
    """Everything worth finding: each line of Jarvis Memory (by section), and each note (title + its start)."""
    import brain
    out = []
    try:
        for sec, lines in (brain.sections() or {}).items():
            for line in lines:
                text = line.lstrip("- ").strip()
                if text:
                    out.append({"id": f"mem:{sec}:{hashlib.sha1(text.encode()).hexdigest()[:12]}", "kind": "memory",
                                "section": sec, "title": sec, "text": text})
    except Exception as e:
        print(f"[Vectors] couldn't read Jarvis Memory: {e}")
    v = brain.vault()
    if v:
        for p in Path(v).rglob("*.md"):
            rel = p.relative_to(v)
            if set(rel.parts[:-1]) & SKIP_FOLDERS or rel.name == "Jarvis Memory.md":
                continue
            try:
                body = _clean(p.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                continue
            if not body:
                continue
            folder = rel.parts[0] if len(rel.parts) > 1 else ""
            out.append({"id": f"note:{rel.as_posix()}", "kind": "note", "section": folder, "title": p.stem,
                        "text": f"{p.stem}\n{body}"[:NOTE_CHARS]})
    for it in out:
        it["h"] = hashlib.sha1(it["text"].encode("utf-8")).hexdigest()
    return out


# ── the index (a side file — never inside the vault) ──────────────────────────
def _load_saved():
    import numpy as np
    try:
        meta = json.loads((INDEX_DIR / "items.json").read_text(encoding="utf-8"))
        vecs = np.load(INDEX_DIR / "vectors.npy")
        if len(meta) == len(vecs):
            return meta, vecs
    except Exception:
        pass
    return [], None


def _save(items, vecs):
    import numpy as np
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    np.save(INDEX_DIR / "vectors.tmp.npy", vecs)
    (INDEX_DIR / "items.tmp.json").write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    (INDEX_DIR / "vectors.tmp.npy").replace(INDEX_DIR / "vectors.npy")
    (INDEX_DIR / "items.tmp.json").replace(INDEX_DIR / "items.json")


def refresh() -> int:
    """Bring the index up to date with the vault. Only new / changed text is embedded. Returns how many were."""
    import numpy as np
    if _state["building"]:
        return 0
    _state["building"] = True
    try:
        items = _items()
        with _lock:
            old_items, old_vecs = _state["items"], _state["vecs"]
        if old_vecs is None:
            old_items, old_vecs = _load_saved()
        known = {it["h"]: old_vecs[i] for i, it in enumerate(old_items)} if old_vecs is not None else {}
        todo = [it for it in items if it["h"] not in known]
        if todo:
            t0 = time.time()
            fresh = {}
            for i in range(0, len(todo), 32):
                batch = todo[i:i + 32]
                for it, vec in zip(batch, embed_passages([b["text"] for b in batch])):
                    fresh[it["h"]] = vec
            known.update(fresh)
            print(f"[Vectors] 🧭 indexed {len(todo)} new/changed memories in {time.time() - t0:.1f}s "
                  f"({len(items)} in total)")
        vecs = np.stack([known[it["h"]] for it in items]).astype(np.float32) if items else np.zeros((0, 384), np.float32)
        changed = bool(todo) or len(items) != len(old_items)
        with _lock:
            _state["items"], _state["vecs"], _state["ready"] = items, vecs, True
            _state["built_at"] = time.time()
        if changed:
            _save(items, vecs)
        return len(todo)
    except Exception as e:
        _state["failed"] = str(e)[:200]
        print(f"[Vectors] index not available ({e}) — using the old memory lookup")
        return 0
    finally:
        _state["building"] = False


def ready() -> bool:
    return _state["ready"] and _state["vecs"] is not None and len(_state["vecs"]) > 0


def start(interval: float = 60.0):
    """Background: build once, then keep it in step with the vault (a changed note costs milliseconds)."""
    def loop():
        try:
            items, vecs = _load_saved()               # usable at once from last time, while it catches up
            if vecs is not None and len(items):
                with _lock:
                    _state["items"], _state["vecs"], _state["ready"] = items, vecs, True
        except Exception:
            pass
        while True:
            refresh()
            time.sleep(interval)
    threading.Thread(target=loop, daemon=True, name="memory-vectors").start()


# ── searching ─────────────────────────────────────────────────────────────────
def search(query: str, k: int = 8, kind: str | None = None, min_score: float = 0.0) -> list[tuple[float, dict]]:
    """[(similarity 0..1, item)] most similar in MEANING to the query."""
    import numpy as np
    if not ready() or not (query or "").strip():
        return []
    with _lock:
        items, vecs = _state["items"], _state["vecs"]
    q = embed_query(query)
    sims = vecs @ q
    if kind:
        mask = np.array([it["kind"] == kind for it in items])
        sims = np.where(mask, sims, -1.0)
    order = np.argsort(-sims)[:k]
    return [(float(sims[i]), items[i]) for i in order if sims[i] >= min_score]


def status() -> str:
    if ready():
        return f"meaning search on ({len(_state['items'])} memories indexed)"
    if _state["installing"]:
        return "installing the meaning-search library"
    if _state["building"]:
        return "building the meaning index"
    return f"meaning search off ({_state['failed'] or 'not started'})"
