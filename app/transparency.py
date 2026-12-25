import json
import re
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
LAST = {}
DECLS = [[]]
BUSY = [lambda: False]
_samples = []
_lock = threading.Lock()


def record(heard: str, reply: str, tools: list, route: str = "claude", source: str = "voice"):
    if any(t.get("tool") == "jarvis_info" and (t.get("args") or {}).get("action", "last") == "last"
           for t in tools or []):
        return
    LAST.clear()
    LAST.update(heard=heard or "", reply=reply or "", tools=list(tools or [])[:12], route=route, source=source,
                at=time.time())


def _short(v, n=90) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[:n - 1] + "…"


_HOW = {"quick": ("as an instant command", "an instant command (no AI)"), "claude": ("through the AI", "the AI"),
        "local_ai": ("with the AI on this PC", "the AI on this PC"), "no_ai": ("without AI", "me, without AI")}


def what_happened(short: bool = False) -> str:
    if not LAST:
        return "I haven't done anything since I started."
    if short:
        names = [t["tool"] for t in LAST["tools"] if t.get("tool")]
        how = _HOW.get(LAST["route"], _HOW["claude"])[0]
        did = (f"and used {', '.join(dict.fromkeys(n.replace('_', ' ') for n in names))}" if names else "and just answered")
        failed = sum(1 for t in LAST["tools"] if t.get("failed"))
        return (f"I heard \"{_short(LAST['heard'], 100)}\", handled it {how}, {did}."
                + (f" {failed} of those failed." if failed else "") + " The details are on screen.")
    ago = int(time.time() - LAST["at"])
    how = _HOW.get(LAST["route"], _HOW["claude"])[1]
    src = {"voice": "heard", "typed": "read (typed)", "phone": "got from your phone"}.get(LAST["source"], "heard")
    lines = [f"I {src}: \"{_short(LAST['heard'], 140)}\" ({ago}s ago), handled by {how}."]
    acts = [t for t in LAST["tools"] if t.get("tool")]
    if acts:
        for t in acts:
            args = {k: v for k, v in (t.get("args") or {}).items() if v not in ("", None, [], {})}
            a = ", ".join(f"{k}={_short(v, 40)}" for k, v in list(args.items())[:5])
            res = _short(t.get("result") or "", 110)
            mark = "FAILED: " if t.get("failed") else ""
            chk = f" [{t['checked']}]" if t.get("checked") else ""
            lines.append(f"- {t['tool']}({a}) -> {mark}{res}{chk}")
    else:
        lines.append("No actions, just an answer.")
    if LAST.get("reply"):
        lines.append(f"I said: \"{_short(LAST['reply'], 160)}\"")
    return "\n".join(lines)


_FRIENDLY = {"spotify": r"spotify|song|playlist|music", "youtube": r"youtube|video", "discord": r"discord",
             "games": r"game|steam|fortnite|roblox|minecraft|epic", "pc": r"window|volume|brightness|monitor|"
             r"bluetooth|audio|power|theme|settings|lock|shut ?down", "files": r"file|folder|download|pdf",
             "memory": r"memory|remember|brain|learn", "browser": r"browser|tab|page|website|opera",
             "email": r"gmail|email|mail", "calendar": r"calendar|event|remind|timer|alarm|schedule",
             "school": r"homework|school|assignment|quiz"}


def _first_sentence(d: str) -> str:
    d = re.sub(r"\s+", " ", d or "")
    m = re.match(r"(.{20,170}?[.!?])(?:\s|$)", d)
    return (m.group(1) if m else d[:170]).strip()


def catalogue(topic: str = "") -> str:
    decls = (DECLS[0]() if callable(DECLS[0]) else DECLS[0]) or []
    try:
        import edition
        decls = [d for d in decls if not edition.tool_hidden(d.get("name", ""))]
    except Exception:
        pass
    t = (topic or "").lower().strip()
    if not t or t in ("everything", "anything", "all"):
        groups = {}
        for d in decls:
            text = f"{d.get('name', '')} {d.get('description', '')}".lower()
            for g, rx in _FRIENDLY.items():
                if re.search(rx, text):
                    groups[g] = groups.get(g, 0) + 1
        top = sorted(groups.items(), key=lambda x: -x[1])
        return (f"I have {len(decls)} tools. By area: " + ", ".join(f"{g} ({n})" for g, n in top) +
                ". Ask 'what can you do with <area>' for the details.")
    rx = _FRIENDLY.get(t) or re.escape(t)
    hits = [d for d in decls if re.search(rx, f"{d.get('name', '')} {d.get('description', '')}", re.I)]
    if not hits:
        return f"Nothing in my tools is about '{topic}'. That's NOT BUILT YET — I can add it to my feature list."
    return f"About {topic} I can ({len(hits)} tools):\n" + "\n".join(
        f"- {_first_sentence(d.get('description', ''))}" for d in hits[:12])


_procs: dict = {}


def _usage(sample_s: float = 0.0) -> tuple[float, float]:
    import psutil
    me = psutil.Process()
    now = {(p.pid, p.create_time()): p for p in [me] + me.children(recursive=True) if p.is_running()}
    for k in [k for k in _procs if k not in now]:
        _procs.pop(k, None)
    for k, p in now.items():
        _procs.setdefault(k, p)
    procs = list(_procs.values())
    if sample_s:
        for p in procs:
            try:
                p.cpu_percent(None)
            except Exception:
                pass
        time.sleep(sample_s)
    cpu = ram = 0.0
    for p in procs:
        try:
            cpu += p.cpu_percent(None)
            ram += p.memory_info().rss
        except Exception:
            continue
    return cpu / max(1, psutil.cpu_count() or 1), ram / 1e6


def resources() -> str:
    try:
        cpu, ram = _usage(1.0)
    except Exception as e:
        return f"I couldn't measure myself: {e}"
    with _lock:
        idle = [s for s in _samples if not s[3]]
        busy = [s for s in _samples if s[3]]
    avg = lambda xs, i: sum(x[i] for x in xs) / len(xs)
    line = f"Right now: {cpu:.1f}% of your CPU and {ram:,.0f} MB of memory (me plus my helpers)."
    if idle:
        line += f" Idle average: {avg(idle, 1):.1f}% CPU, {avg(idle, 2):,.0f} MB"
        line += f"; while working: {avg(busy, 1):.1f}% CPU, {avg(busy, 2):,.0f} MB." if busy else "."
        span = (time.time() - _samples[0][0]) / 3600
        line += f" (measured every minute for the last {span:.1f} hours)"
    if len(_samples) >= 60:
        first = sum(s[2] for s in _samples[:10]) / 10
        last = sum(s[2] for s in _samples[-10:]) / 10
        if last > first * 1.5 and last - first > 150:
            line += f" Memory has grown from about {first:,.0f} to {last:,.0f} MB since I started — worth a restart."
    return line


_started = [False]


def start():
    if _started[0]:
        return
    _started[0] = True

    def loop():
        try:
            _usage(0)
        except Exception:
            return
        while True:
            time.sleep(60)
            try:
                cpu, ram = _usage(0)
                with _lock:
                    _samples.append((time.time(), cpu, ram, bool(BUSY[0]())))
                    del _samples[:-1440]
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True, name="resources").start()


def jarvis_info(action: str = "last", topic: str = "", **_) -> str:
    a = (action or "last").lower()
    if a in ("help", "catalogue", "can"):
        return catalogue(topic)
    if a in ("resources", "usage", "cpu", "ram"):
        return resources()
    return what_happened()


TOOLS = {"jarvis_info": jarvis_info}
DECLARATIONS = [{
    "name": "jarvis_info",
    "description": ("About yourself, from real data: action 'last' = 'what did you just do?' / 'what did you hear?' "
                    "(what you heard, how it was handled, every action with its inputs and result); 'help' (topic) = "
                    "'what can you do (with Spotify)?' from your actual tool list — never claim abilities that aren't "
                    "in it; 'resources' = 'how much CPU/RAM are you using?' (measured)."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "last | help | resources"},
        "topic": {"type": "string"}}, "required": ["action"]},
}]
