"""CHESS HELP — the real best move from a chess engine (Stockfish), not a guess from looking at the board.

"Jarvis, what's my best move?" (with chess.com / lichess / any board on screen):
  1. Reads the board from a screenshot (Claude's vision, asked for an exact position), then CHECKS it: 8x8,
     one king each, no pawns on the back ranks, sensible piece counts. A bad read is retried once, then he
     says he couldn't read it clearly instead of making something up.
  2. Asks Stockfish (free, the strongest engine there is; downloaded once into config/stockfish, ~50 MB) for
     the best move — about 1.5 seconds of thinking.
  3. Says it in plain words: "Knight from g1 to f3", "Take the bishop on c3 with your pawn", "Castle kingside",
     plus who's better ("you're about a pawn up").
Your side = the side at the bottom of the board unless you say ("I'm black"). Nothing is sent anywhere except
the screenshot to Claude to read the board.
"""
import json
import re
import subprocess
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
DIR = BASE / "config" / "stockfish"
NAMES = {"p": "pawn", "n": "knight", "b": "bishop", "r": "rook", "q": "queen", "k": "king"}
_URLS = ["https://github.com/official-stockfish/Stockfish/releases/latest/download/stockfish-windows-x86-64-avx2.zip",
         "https://github.com/official-stockfish/Stockfish/releases/latest/download/stockfish-windows-x86-64-sse41-popcnt.zip",
         "https://github.com/official-stockfish/Stockfish/releases/latest/download/stockfish-windows-x86-64.zip"]
_lock = threading.Lock()


def _cfg() -> dict:
    try:
        return json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


# ── the position ─────────────────────────────────────────────────────────────────────────────────────────
def parse_board(board: str) -> list[list[str]] | None:
    """FEN board part -> 8x8 grid (rank 8 first), or None if it isn't 8x8."""
    ranks = (board or "").strip().split("/")
    if len(ranks) != 8:
        return None
    grid = []
    for r in ranks:
        row = []
        for ch in r:
            if ch.isdigit():
                row += [""] * int(ch)
            elif ch.lower() in NAMES:
                row.append(ch)
            else:
                return None
        if len(row) != 8:
            return None
        grid.append(row)
    return grid


def problems(board: str) -> list[str]:
    """What's impossible about this position (empty = looks like a real game)."""
    g = parse_board(board)
    if g is None:
        return ["the board isn't 8 ranks of 8 squares"]
    flat = [c for row in g for c in row if c]
    out = []
    for king, side in (("K", "white"), ("k", "black")):
        if flat.count(king) != 1:
            out.append(f"{side} has {flat.count(king)} kings")
    for pawn, side in (("P", "white"), ("p", "black")):
        if flat.count(pawn) > 8:
            out.append(f"{side} has {flat.count(pawn)} pawns")
    if any(c in ("P", "p") for c in g[0] + g[7]):
        out.append("a pawn is on the first or last rank")
    if sum(1 for c in flat if c.isupper()) > 16 or sum(1 for c in flat if c.islower()) > 16:
        out.append("too many pieces for one side")
    return out


def _castling(g) -> str:
    rights = ""
    if g[7][4] == "K":
        rights += ("K" if g[7][7] == "R" else "") + ("Q" if g[7][0] == "R" else "")
    if g[0][4] == "k":
        rights += ("k" if g[0][7] == "r" else "") + ("q" if g[0][0] == "r" else "")
    return rights or "-"


def full_fen(board: str, turn: str) -> str:
    g = parse_board(board)
    return f"{board} {'w' if turn.startswith('w') else 'b'} {_castling(g)} - 0 1"


def _sq(name: str) -> tuple[int, int]:
    return 8 - int(name[1]), "abcdefgh".index(name[0])           # (row in grid, col)


def say_move(board: str, uci: str, me: str) -> str:
    """'g1f3' -> 'Knight from g1 to f3'. Captures, castling and promotions in plain words."""
    g = parse_board(board)
    fr, to = uci[:2], uci[2:4]
    r1, c1 = _sq(fr)
    r2, c2 = _sq(to)
    piece = g[r1][c1]
    target = g[r2][c2]
    kind = NAMES.get(piece.lower(), "piece")
    if kind == "king" and abs(c2 - c1) == 2:
        return "Castle kingside" if c2 > c1 else "Castle queenside"
    promo = NAMES.get(uci[4:5].lower(), "") if len(uci) > 4 else ""
    if not target and kind == "pawn" and c1 != c2:
        line = f"Take the pawn en passant with your pawn, {fr} to {to}"
    elif target:
        line = f"Take the {NAMES.get(target.lower(), 'piece')} on {to} with your {kind} from {fr}"
    else:
        line = f"{kind.capitalize()} from {fr} to {to}"
    if promo:
        line += f", and make it a {promo}"
    return line


def say_eval(cp: int | None, mate: int | None) -> str:
    if mate is not None:
        return f"you have mate in {mate}" if mate > 0 else f"they have mate in {-mate} — defend"
    if cp is None:
        return ""
    a = abs(cp)
    who = "you're" if cp > 0 else "they're"
    if a < 40:
        return "it's about equal"
    if a < 120:
        return f"{who} slightly better"
    if a < 250:
        return f"{who} about a pawn or two up"
    if a < 600:
        return f"{who} clearly winning"
    return f"{who} completely winning"


# ── the engine ───────────────────────────────────────────────────────────────────────────────────────────
def _engine_path() -> str:
    own = (_cfg().get("stockfish_path") or "").strip()
    if own and Path(own).exists():
        return own
    for p in list(DIR.glob("*.exe")) + list(DIR.glob("stockfish*")):
        if p.is_file():
            return str(p)
    import shutil
    return shutil.which("stockfish") or ""


def _works(path: str) -> bool:
    try:
        r = subprocess.run([path], input="uci\nquit\n", capture_output=True, text=True, timeout=15,
                           creationflags=0x08000000 if path.lower().endswith(".exe") else 0)
        return "uciok" in r.stdout
    except Exception:
        return False


def install() -> str:
    """Download Stockfish once (the fastest build this processor can run)."""
    import io
    import zipfile
    import requests
    DIR.mkdir(parents=True, exist_ok=True)
    last = ""
    for url in _URLS:
        try:
            print(f"[Chess] downloading Stockfish: {url.rsplit('/', 1)[-1]}")
            r = requests.get(url, timeout=120)
            r.raise_for_status()
            z = zipfile.ZipFile(io.BytesIO(r.content))
            exe = next(n for n in z.namelist() if n.lower().endswith(".exe"))
            out = DIR / "stockfish.exe"
            out.write_bytes(z.read(exe))
            if _works(str(out)):
                return str(out)
            out.unlink(missing_ok=True)                  # this build needs a newer processor: try the next
            last = "that build didn't run on this processor"
        except Exception as e:
            last = str(e)[:100]
    raise RuntimeError(f"couldn't get Stockfish ({last})")


def best_move(fen: str, think: float = 1.5) -> dict:
    path = _engine_path()
    if not path or not _works(path):
        path = install()
    with _lock:
        p = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                             creationflags=0x08000000 if path.lower().endswith(".exe") else 0)
        try:
            cmds = f"uci\nsetoption name Threads value 2\nisready\nposition fen {fen}\ngo movetime {int(think * 1000)}\n"
            p.stdin.write(cmds)
            p.stdin.flush()
            cp = mate = None
            pv = []
            end = time.time() + think + 10
            while time.time() < end:
                line = p.stdout.readline()
                if not line:
                    break
                if line.startswith("info") and " score " in line:
                    m = re.search(r" score (cp|mate) (-?\d+)", line)
                    if m:
                        cp, mate = (int(m.group(2)), None) if m.group(1) == "cp" else (None, int(m.group(2)))
                    m2 = re.search(r" pv (.+)$", line)
                    if m2:
                        pv = m2.group(1).split()
                if line.startswith("bestmove"):
                    mv = line.split()[1]
                    return {"move": None if mv in ("(none)", "0000") else mv, "cp": cp, "mate": mate, "pv": pv}
            raise RuntimeError("the engine didn't answer")
        finally:
            try:
                p.stdin.write("quit\n")
                p.stdin.flush()
            except Exception:
                pass
            p.kill()


# ── reading the board off the screen ─────────────────────────────────────────────────────────────────────
_READ = ("Read the chess position in this screenshot EXACTLY. Reply with JSON only: {\"board\": \"<FEN piece placement "
         "from white's side: rank 8 first, uppercase = white>\", \"bottom\": \"white\" or \"black\" (which side's pieces "
         "are at the bottom of the board on screen), \"turn\": \"white\", \"black\" or \"unknown\" (whose move — from "
         "highlighted last move / clocks / move list; unknown if you can't tell), \"found\": true/false (is there a "
         "chess board at all)}. Check every square, a1 to h8. If the board is flipped (black at the bottom), still write "
         "the FEN from white's side.")


def read_screen(screen: str = "") -> dict:
    import base64
    import claude_client as cc
    from actions.screenshot import _grab
    png, _ = _grab(screen)
    img = cc.image_block(base64.b64encode(png).decode(), "image/png")
    model = cc.big_model() if hasattr(cc, "big_model") else None
    note = ""
    why = ""
    for attempt in range(2):
        content = [img, {"type": "text", "text": _READ + note}]
        try:
            raw = cc.complete(content, model=model, max_tokens=300) or ""
        except Exception as e:
            raw, why = "", f"the vision model call failed ({str(e)[:80]})"
            print(f"[Chess] read attempt {attempt + 1}: vision call failed: {e}")
            note = ""
            continue
        data = _parse_read(raw, cc)
        if data is None:
            # nothing / no JSON came back: that's NOT an impossible position — ask again plainly, no "impossible" note
            print(f"[Chess] read attempt {attempt + 1}: empty/unparseable read: {raw[:200]!r}")
            why = "the vision model returned nothing I could read"
            note = ""
            continue
        if data.get("found") is False:
            return {"error": "I can't see a chess board on your screen."}
        if not isinstance(data.get("board"), str) or not data["board"].strip():
            print(f"[Chess] read attempt {attempt + 1}: reply had no board: {raw[:200]!r}")
            why = "the vision model didn't give me a board"
            note = ""
            continue
        bad = problems(data.get("board", ""))
        if not bad:
            return data
        print(f"[Chess] read attempt {attempt + 1}: impossible position ({'; '.join(bad)}): {raw[:200]!r}")
        why = f"the position it read was impossible: {'; '.join(bad)}"
        note = f" Your last read was impossible ({'; '.join(bad)}): look again carefully."
    return {"error": f"I couldn't read the board clearly enough to trust it — {why}."}


def _parse_read(raw: str, cc=None):
    """The JSON object in the vision model's reply, or None if it's empty / has none."""
    if not (raw or "").strip():
        return None
    try:
        data = json.loads(cc.strip_fences(raw) if cc is not None and hasattr(cc, "strip_fences") else raw)
    except Exception:
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            data = json.loads(m.group(0)) if m else None
        except Exception:
            data = None
    return data if isinstance(data, dict) else None


def chess_help(side: str = "", fen: str = "", screen: str = "", **_) -> str:
    try:
        if fen:
            parts = fen.split()
            board, turn = parts[0], (parts[1] if len(parts) > 1 else "w")
            me = side or ("white" if turn == "w" else "black")
        else:
            data = read_screen(screen)
            if data.get("error"):
                return data["error"]
            board = data["board"]
            me = (side or data.get("bottom") or "white").lower()
            turn = me                                    # they're asking for THEIR move
        bad = problems(board)
        if bad:
            return f"That position isn't possible ({'; '.join(bad)}), so I won't guess a move."
        full = full_fen(board, me)
        r = best_move(full)
        if not r["move"]:
            return "There's no legal move — it's checkmate or stalemate."
        line = say_move(board, r["move"], me)
        ev = say_eval(r["cp"], r["mate"])
        return (f"Best move for {me}: {line} ({r['move']}){'; ' + ev if ev else ''}. "
                f"(Say it plainly in one sentence. If the user says the board was read wrong or they're the other "
                f"colour, ask again with side.)")
    except Exception as e:
        return f"Chess help failed: {str(e)[:150]}"


DECLARATION = {
    "name": "chess_help",
    "description": ("The REAL best chess move from a chess engine (Stockfish) for the board on the user's screen "
                    "(chess.com, lichess…): 'what's my best move', 'what should I play', 'help me with this position'. "
                    "Use this instead of judging the board yourself. side = their colour if they say it (default: the "
                    "side at the bottom of the board)."),
    "parameters": {"type": "OBJECT", "properties": {
        "side": {"type": "STRING", "description": "white | black (their colour), if they said"},
        "fen": {"type": "STRING", "description": "a FEN, only if they gave one"},
        "screen": {"type": "STRING", "description": "'left' / 'right' if the board is on another monitor"}},
        "required": []},
}


TOOLS = {"chess_help": chess_help}
DECLARATIONS = [DECLARATION]
