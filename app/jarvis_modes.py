"""b352 (Dec 6, owner): the typing bar's new buttons and what they change.

  Deep think   - the brain button next to Send. Same model he's set to, but it thinks properly first (adaptive
                 thinking, effort high). It NEVER switches model by itself: if he wants a stronger one he asks in
                 the question box ("Allow me to switch to Opus 5.5?") and only uses it if you press Yes.
  Tools        - the ^ button: a grid like Windows' hidden icons. Making tools (diagrams, pages, Word, PowerPoint,
                 Excel, PDF, Google Docs), helpers (sub-agents), Roblox Studio, control my PC, deep research,
                 look at my screen, watch me, and Schedule (a wheel picker: what you type or say next becomes a
                 scheduled task). Making tools exist ONLY while picked, so he stays quick for normal PC use.
  Code mode    - the </> button by the eye. Only then can he read / write files in one folder, run commands
                 (asks every time) and use MCP servers. He never codes outside it.
  Question box - ask_user: a question with preset answers (like a pop-up with buttons). Typing or saying an
                 answer works too.
  Cautions     - yellow text over the typing bar while something costs more or has risks.
  Doing        - the swirling dots over the typing bar say what he's doing right now.

Everything here is plain Python (no Qt): the window registers its hooks in the lists below (called from any
thread; the window passes them through its own signals).
"""
import re
import threading
import time

# ── hooks the window fills in ──────────────────────────────────────────────────────────────────────────────
DOING = [None]          # fn(text or None): the thinking row's words (None = hide)
CAUTION = [None]        # fn(list[str]): the yellow lines over the typing bar
ASK = [None]            # fn(qid, question, options): show the question box
ASK_HIDE = [None]       # fn(qid): hide it
CHANGED = [None]        # fn(): a mode changed (repaint buttons / chips)
MADE = [None]           # b354: fn(dict): something to show IN the chat (picture, file, changes, steps)
MIC = [None]            # b354: (main) fn(on): the mic button by the typing box: listen, no "Jarvis" needed
DICTATE = [None]        # b354: (window) fn(text, final): what you're saying, typed into the box as you say it
CONTEXT = [None]        # b360: (window) fn(): the Code mode side panel's numbers changed (any thread)
COMPACT = [None]        # b360: (main) fn(): "Compact session" pressed

_lock = threading.Lock()
_st = {"deep": False, "tool": None, "code": False, "code_dir": "", "schedule_at": None,
       "model": None, "model_name": "", "helpers": False}


# ── the Tools menu (key, label, Segoe MDL2 glyph, tip) ────────────────────────────────────────────────────
MENU = [
    ("schedule", "Schedule", "", "Pick a time: what you type or say next is done then"),
    ("helpers", "Sub-agents", "", "Several helpers work on parts of a job at once (costs more)"),
    ("control", "Control my PC", "", "He works your screen: clicks, types and checks as he goes"),
    ("research", "Deep research", "", "Searches many sources and writes up what he finds"),
    ("diagram", "Diagram", "", "Draws a diagram, chart or mock-up and opens it"),
    ("page", "Web page", "", "Makes a web page (a page, a tool, a little game) and opens it"),
    ("doc", "Word doc", "", "Writes a Word document (.docx)"),
    ("slides", "PowerPoint", "", "Makes PowerPoint slides (.pptx)"),
    ("sheet", "Excel sheet", "", "Makes an Excel spreadsheet (.xlsx)"),
    ("pdf", "PDF", "", "Makes a PDF"),
    ("google", "Google Docs", "", "Makes a Google Doc, Sheet or Slides in your Drive"),
    ("roblox", "Roblox Studio", "", "Works in Roblox Studio: scripts, parts, testing"),
    ("screen", "My screen", "", "He looks at your screens with what you say"),
    ("camera", "Watch me", "", "He sees your camera with what you say"),
]
LABEL = {k: l for k, l, _g, _t in MENU}

# What each pick tells him (added to that request only).
_TOOL_NOTE = {
    "helpers": ("(They picked SUB-AGENTS: split the job into 2-5 independent parts and give them to send_helpers, "
                "which runs them at the same time, then put the results together for them.)"),
    "control": ("(They picked CONTROL MY PC: do this on the screen with use_screen (it clicks, types and checks), "
                "not by guessing.)"),
    "research": ("(They picked DEEP RESEARCH: search several times from different angles (web_search, read the best "
                 "pages), compare sources, then give a clear write-up with what's sure and what isn't. If it's long, "
                 "offer to put it in a document.)"),
    "diagram": ("(They picked DIAGRAM OR CHART: make it with make_visual: a self-contained HTML page with inline SVG "
                "or a chart, clean and readable in dark mode. Then say in one line what it shows.)"),
    "page": "(They picked WEB PAGE: make it with make_web_page: one self-contained HTML file, then say it's open.)",
    "doc": "(They picked WORD DOCUMENT: write it with make_document, then say where it was saved.)",
    "slides": "(They picked POWERPOINT: make it with make_slides, then say where it was saved.)",
    "sheet": "(They picked EXCEL: make it with make_spreadsheet (real formulas where it adds up), then say where.)",
    "pdf": "(They picked PDF: make it with make_pdf, then say where it was saved.)",
    "google": ("(They picked GOOGLE DOCS: make it in their Google Drive with google_make (doc, sheet or slides), "
               "then say it's open.)"),
    "roblox": ("(They picked ROBLOX STUDIO: use roblox_studio to work in their open Studio: list its tools first if "
               "you need to, read before you change, and test with play mode when it helps.)"),
    "screen": "(They picked LOOK AT MY SCREEN: look with screen_process before you answer.)",
    "camera": "(They picked WATCH ME: look through the camera with live_camera before you answer.)",
}
MAKING = {"diagram", "page", "doc", "slides", "sheet", "pdf", "google"}

# ── state ──────────────────────────────────────────────────────────────────────────────────────────────────
def deep() -> bool:
    return bool(_st["deep"])


def tool() -> str | None:
    return _st["tool"]


def code_on() -> bool:
    return bool(_st["code"])                        # b358: on without a folder; he connects one when asked


def code_dir() -> str:
    return _st["code_dir"]


def schedule_at():
    return _st["schedule_at"]


def active() -> bool:
    """Anything that changes how the next request is handled (the head start is skipped then)."""
    return bool(_st["deep"] or _st["tool"] or code_on() or _st["model"])


def _changed():
    _cautions()
    fn = CHANGED[0]
    if fn:
        try:
            fn()
        except Exception as e:
            print(f"[Modes] changed: {e}")


def set_deep(on: bool):
    _st["deep"] = bool(on)
    print(f"[Modes] deep think {'on' if on else 'off'}")
    _changed()


def set_tool(key: str | None):
    _st["tool"] = key if key in LABEL and key != "schedule" else None
    print(f"[Modes] tool: {_st['tool']}")
    _changed()


def set_code(on: bool, folder: str = ""):
    """b358 (owner: "code mode shouldnt require a folder before starting, make it like claude has"): turning it on
    starts with no folder unless one is given; code_connect hooks one up later."""
    if on and not _st["code"]:
        _st["code_dir"] = ""
    if on and folder:
        _st["code_dir"] = folder
    _st["code"] = bool(on)
    if not on:
        _st["code_dir"] = ""
    where = (" in " + _st["code_dir"]) if _st["code_dir"] else " (no folder yet)"
    print(f"[Modes] code mode {'on' + where if _st['code'] else 'off'}")
    _changed()


def set_code_dir(folder: str):
    _st["code_dir"] = folder
    print(f"[Modes] code mode folder: {folder or '(none)'}")
    _changed()


def set_schedule(when):
    _st["schedule_at"] = when
    _changed()


def take_schedule():
    """The time picked, once (the next message uses it up)."""
    w, _st["schedule_at"] = _st["schedule_at"], None
    if w is not None:
        _changed()
    return w


# ── the model he's allowed to use for this request ─────────────────────────────────────────────────────────
LADDER = [("haiku", "claude-haiku-5-5", "Haiku 5.5"), ("sonnet", "claude-sonnet-5-5", "Sonnet 5.5"),
          ("opus", "claude-opus-5-5", "Opus 5.5"), ("fable", "claude-fable-5-2", "Fable 5.2")]


def model_name(model: str) -> str:
    m = (model or "").lower()
    for k, _id, nm in LADDER:
        if k in m:
            return nm
    return model or "?"


def stronger_than(model: str) -> list[tuple[str, str]]:
    """(id, name) of the models above this one, weakest first."""
    m = (model or "").lower()
    at = next((i for i, (k, _id, _n) in enumerate(LADDER) if k in m), None)
    if at is None:
        return []
    return [(i, n) for _k, i, n in LADDER[at + 1:]]


def model_override() -> str | None:
    return _st["model"]


def begin_request():
    """A new request: a stronger model allowed last time isn't kept (he asks again)."""
    if _st["model"]:
        _st["model"], _st["model_name"] = None, ""
        _changed()
    _st["helpers"] = False
    _work["rid"] += 1
    _work["steps"], _work["changes"], _work["counts"], _work["pics"] = [], {}, {}, []


# ── b354: what he made / did this request, shown in the chat ───────────────────────────────────────────────
_work = {"rid": 0, "steps": [], "changes": {}, "counts": {}, "pics": []}
# tool -> (counted as, the summary's words for 1 / for n)
_TRACK = {
    "make_visual": ("made", "made a diagram"), "make_web_page": ("made", "made a page"),
    "make_document": ("made", "wrote a document"), "make_slides": ("made", "made slides"),
    "make_spreadsheet": ("made", "made a spreadsheet"), "make_pdf": ("made", "made a PDF"),
    "google_make": ("made", "made a Google file"), "send_helpers": ("helpers", "sent out helpers"),
    "code_write": ("edit", None), "code_edit": ("edit", None), "code_delete": ("edit", None),
    "code_run": ("run", None), "code_read": ("read", None), "code_list": ("read", None),
    "code_search": ("search", None), "code_connect": ("read", None), "roblox_studio": ("tool", None), "mcp": ("tool", None),
    "web_search": ("search", None), "screen_process": ("look", None),
}


def show(card: dict):
    fn = MADE[0]
    if fn:
        try:
            fn(card)
        except Exception as e:
            print(f"[Modes] show: {e}")


def _summary() -> str:
    c = _work["counts"]
    parts = []
    made = [w for w in c.get("made_words", [])]
    if made:
        parts.append(made[0] if len(made) == 1 else f"made {len(made)} things")
    if c.get("helpers"):
        parts.append("sent out helpers")
    if c.get("look"):                                    # (b361: the screen / camera, with its thumbnail)
        parts.append(c.get("look_word", "looked at your screen") if c["look"] == 1 else f"looked {c['look']} times")
    n = len(_work["changes"])
    if n:
        parts.append(f"changed {n} file{'s' if n != 1 else ''}")
    for key, one, many in (("run", "ran a command", "ran {} commands"), ("read", "read a file", "read {} files"),
                           ("search", "searched", "searched {} times"), ("tool", "used a tool", "used {} tools")):
        k = c.get(key, 0)
        if k:
            parts.append(one if k == 1 else many.format(k))
    s = ", ".join(parts[:3]) or "worked"
    return s[0].upper() + s[1:]


def track(name: str, args: dict | None = None):
    """(main, before each tool) A step worth showing: the folding work line in the chat grows."""
    t = _TRACK.get(name)
    if not t or (name == "web_search" and not (code_on() or _st["tool"])):
        return
    kind, words = t
    c = _work["counts"]
    if kind == "made":
        c.setdefault("made_words", []).append(words)
    else:
        c[kind] = c.get(kind, 0) + 1
    _work["steps"].append(phrase_for(name, args))
    _show_steps()


def _show_steps():
    show({"kind": "steps", "rid": _work["rid"], "summary": _summary(), "steps": list(_work["steps"]),
          "pics": list(_work["pics"])})


def saw(pictures: list, what: str = "screen"):
    """b361 (owner: "make him show his photo and allow you to click on it to view what he saw"): the pictures he
    just took (screen / camera, as bytes) go on the work line as small thumbnails; click one for the full picture.
    Kept in memory only, never saved."""
    pics = [p for p in (pictures or []) if p]
    if not pics:
        return False
    c = _work["counts"]
    if not c.get("look"):                                # (looked without the step being tracked: count it now)
        c["look"] = 1
        _work["steps"].append(phrase_for("screen_process"))
    c["look_word"] = "looked through your camera" if what == "camera" else \
        ("looked at your screens" if len(pics) > 1 else "looked at your screen")
    _work["pics"] = (_work["pics"] + pics)[-8:]
    _show_steps()
    return MADE[0] is not None                           # (no window hooked up: the old text line is used)


def file_changed(path: str, name: str, added: int, removed: int, new: bool = False):
    """(code_mode) a file was written / edited this request: counted for the "Changed N files" card."""
    f = _work["changes"].setdefault(path, {"path": path, "name": name, "added": 0, "removed": 0, "new": new})
    f["added"] += added
    f["removed"] += removed
    if _work["steps"]:                                   # (the work line's words catch up: "changed 2 files")
        _show_steps()


def end_request(asked: str = "", reply: str = ""):
    """(main, when the answer is ready, before it's shown) the "Changed N files" card. b360: in Code mode the
    request also goes in the project's session log (written by code, no AI) and its files in the panel's Outputs."""
    changes = list(_work["changes"].values())
    if code_on() and (asked or changes):
        try:
            import code_memory
            code_memory.log_request(_st["code_dir"], asked, changes, list(_work["steps"]), reply)
        except Exception as e:
            print(f"[Modes] code log: {e}")
        for f in changes:
            outs = [o for o in _ctx["outputs"] if o["path"] != f["path"]]
            _ctx["outputs"] = [dict(f)] + outs[:49]
        _ctx_changed()
    if changes:
        show({"kind": "changes", "files": changes})
        _work["changes"] = {}


# ── b360: the Code mode side panel's numbers (owner: "make the side bar … become smth like this") ─────────────
_ctx = {"total": 0, "system": 0, "tools": 0, "memory": 0, "messages": 0, "window": 200_000, "model": "",
        "spent": 0.0, "calls": 0, "outputs": [], "compacts": 0, "compacting": False, "note": ""}


def _ctx_changed():
    fn = CONTEXT[0]
    if fn:
        try:
            fn()
        except Exception as e:
            print(f"[Modes] context: {e}")


def note_usage(model: str, usage, system_chars: int = 0, tools_chars: int = 0, memory_chars: int = 0):
    """(main, after every reply in Code mode) What the last call really read: the total is exact (from the API);
    the split is estimated (about 4 characters a token) and Messages is whatever's left."""
    g = lambda k: int(getattr(usage, k, 0) or (usage.get(k, 0) if isinstance(usage, dict) else 0) or 0)
    total = g("input_tokens") + g("cache_read_input_tokens") + g("cache_creation_input_tokens")
    if total <= 0:
        return
    sysk, toolk, memk = system_chars // 4, tools_chars // 4, memory_chars // 4
    over = sysk + toolk + memk
    if over > total:                                   # (estimates can't add up to more than the real total)
        f = total / over
        sysk, toolk, memk = int(sysk * f), int(toolk * f), int(memk * f)
    _ctx.update(total=total, system=sysk, tools=toolk, memory=memk, messages=max(0, total - sysk - toolk - memk),
                model=model or "")
    try:
        import budget
        _ctx["spent"] += budget.cost(model, usage)
    except Exception:
        pass
    _ctx["calls"] += 1
    _ctx_changed()


def compact_at() -> int:
    try:
        import budget
        return budget.code_compact_at(_ctx["model"])
    except Exception:
        return 150_000


def context_stats() -> dict:
    """Everything the panel shows, in one go."""
    d = dict(_ctx)
    d["outputs"] = list(_ctx["outputs"])
    d["compact_at"] = compact_at()
    d["left"] = max(0, d["compact_at"] - d["total"])
    d["folder"] = _st["code_dir"]
    return d


def set_compacting(on: bool, note: str = ""):
    _ctx["compacting"] = bool(on)
    if note:
        _ctx["note"] = note
    _ctx_changed()


def compacted(messages_after: int):
    """(main) the older part became a summary: the bar drops right away (the next reply measures it exactly)."""
    _ctx["compacts"] += 1
    _ctx["compacting"] = False
    if _ctx["total"]:
        _ctx["messages"] = max(0, int(messages_after))
        _ctx["total"] = _ctx["system"] + _ctx["tools"] + _ctx["memory"] + _ctx["messages"]
    _ctx["note"] = "Compacted: older messages are now a summary"
    _ctx_changed()


def request_compact():
    """(window) the "Compact session" button."""
    fn = COMPACT[0]
    if fn:
        try:
            fn()
        except Exception as e:
            print(f"[Modes] compact: {e}")


def reset_session():
    """A fresh Code mode session (turned on again): the numbers start over; the notes on disk stay."""
    _ctx.update(total=0, system=0, tools=0, memory=0, messages=0, spent=0.0, calls=0, outputs=[], compacts=0,
                compacting=False, note="")
    _ctx_changed()


def deep_speed(model: str) -> dict:
    """Deep think: the same model, thinking first (adaptive, summarized so the dots can say what he's weighing),
    effort high. Old models that don't take adaptive thinking just get effort high."""
    m = (model or "").lower()
    out = {"output_config": {"effort": "high"}}
    if re.search(r"(opus|sonnet|haiku)-(5|4-[678])\b|fable|mythos", m):
        out["thinking"] = {"type": "adaptive", "display": "summarized"}
    return out


# ── cautions (yellow text over the typing bar) ─────────────────────────────────────────────────────────────
def _cautions():
    # b353 (owner: "to long and warns about nothing that should be warned about"): only what really costs more,
    # in a few words. Code mode and Deep think show by their lit buttons instead.
    lines = []
    if _st["model"]:
        lines.append(f"Using {_st['model_name']}, uses your budget faster")
    if _st["tool"] == "helpers" or _st["helpers"]:
        lines.append("Sub-agents cost several times more")
    fn = CAUTION[0]
    if fn:
        try:
            fn(lines)
        except Exception as e:
            print(f"[Modes] caution: {e}")
    return lines


def _short(p: str) -> str:
    p = (p or "").replace("/", "\\")
    parts = [x for x in p.split("\\") if x]
    return p if len(parts) <= 3 else "…\\" + "\\".join(parts[-2:])


def helpers_used():
    _st["helpers"] = True
    _cautions()


# ── what he's doing (the swirling dots' words) ─────────────────────────────────────────────────────────────
_PHRASE = {
    "web_search": "Searching the web", "screen_process": "Looking at your screen", "use_screen": "Working on your screen",
    "spotify": "Working Spotify", "open_app": "Opening an app", "app_control": "Working in an app",
    "brain_search": "Checking his memory", "brain_learn": "Remembering that", "memory_note": "Remembering that",
    "find_files": "Looking through your files", "send_message": "Sending a message", "discord_message": "Messaging on Discord",
    "gmail": "Checking your email", "calendar": "Checking your calendar", "schedule_command": "Scheduling it",
    "weather_report": "Checking the weather", "keyboard": "Typing", "browser_control": "Using the browser",
    "make_visual": "Drawing it", "make_web_page": "Building the page", "make_document": "Writing the document",
    "make_slides": "Making the slides", "make_spreadsheet": "Making the spreadsheet", "make_pdf": "Making the PDF",
    "google_make": "Making it in Google Drive", "send_helpers": "Sending out helpers", "roblox_studio": "Working in Roblox Studio",
    "ask_user": "Waiting for your answer", "switch_model": "Asking to switch model",
    "code_connect": "Finding the project folder", "code_list": "Looking at the project", "code_read": "Reading code", "code_search": "Searching the code",
    "code_write": "Writing code", "code_edit": "Editing code", "code_run": "Running a command",
    "code_delete": "Asking before deleting", "mcp": "Using a connected tool", "live_camera": "Looking through the camera",
    "pc_info": "Checking your PC", "system_status": "Checking your PC", "tool_search": "Finding the right tool",
}


def phrase_for(name: str, args: dict | None = None) -> str:
    args = args or {}
    if name == "web_search" and args.get("query"):
        return f"Searching for {str(args['query'])[:40]}"
    if name in ("code_read", "code_write", "code_edit") and args.get("path"):
        return f"{_PHRASE[name]}: {str(args['path']).replace(chr(92), '/').split('/')[-1]}"
    if name == "open_app" and args.get("app_name"):
        return f"Opening {str(args['app_name'])[:30]}"
    if name == "send_helpers" and isinstance(args.get("tasks"), list):
        return f"Sending out {len(args['tasks'])} helpers"
    if name in _PHRASE:
        return _PHRASE[name]
    return name.replace("_", " ").capitalize()


def doing(text: str | None):
    fn = DOING[0]
    if fn:
        try:
            fn(text)
        except Exception:
            pass


def doing_tool(name: str, args: dict | None = None):
    doing(phrase_for(name, args))


_think = {"buf": "", "at": 0.0}


def thinking_text(delta: str):
    """Summarized thinking as it streams (deep think): its latest sentence, short, as the dots' words."""
    _think["buf"] = (_think["buf"] + (delta or ""))[-600:]
    if time.time() - _think["at"] < 0.6:
        return
    _think["at"] = time.time()
    t = re.sub(r"[*_#`>]+", "", _think["buf"]).strip()
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", t) if len(p.strip()) > 8]
    if parts:
        s = parts[-1] if len(parts[-1]) > 20 or len(parts) == 1 else parts[-2]
        doing(s if len(s) <= 70 else s[:68].rsplit(" ", 1)[0] + "…")


def thinking_reset():
    _think["buf"], _think["at"] = "", 0.0


# ── the question box ───────────────────────────────────────────────────────────────────────────────────────
_q = {"id": 0, "ev": None, "answer": None}


def pending() -> bool:
    return _q["ev"] is not None and not _q["ev"].is_set()


def answer(text: str) -> bool:
    """A button pressed, or something typed / said while the question is up."""
    if not pending():
        return False
    _q["answer"] = (text or "").strip()
    _q["ev"].set()
    fn = ASK_HIDE[0]
    if fn:
        try:
            fn(_q["id"])
        except Exception:
            pass
    return True


def ask(question: str, options: list[str], timeout: float = 600, cancel=None) -> str | None:
    """Show the question box and wait for the answer (None = no window, stopped or no answer in time)."""
    fn = ASK[0]
    if fn is None:
        return None
    with _lock:
        _q["id"] += 1
        _q["ev"], _q["answer"] = threading.Event(), None
        qid, ev = _q["id"], _q["ev"]
    doing("Waiting for your answer")
    try:
        fn(qid, question, [str(o)[:60] for o in (options or [])][:5])
    except Exception as e:
        print(f"[Modes] ask: {e}")
        _q["ev"] = None
        return None
    t0 = time.time()
    while not ev.wait(0.2):
        if (cancel is not None and cancel.is_set()) or time.time() - t0 > timeout:
            _q["ev"] = None
            h = ASK_HIDE[0]
            if h:
                try:
                    h(qid)
                except Exception:
                    pass
            return None
    _q["ev"] = None
    doing("Thinking")
    return _q["answer"]


CANCEL = [None]          # main sets its stop Event here, so a question box stops waiting when you press Stop
REMOTE = [lambda: False]  # main: True while a phone request is being handled (no buttons there)


def ask_user(question: str = "", options: list | None = None, **_) -> str:
    if REMOTE[0]():
        return "No question box on the phone: ask it in your reply instead."
    opts = [str(o) for o in (options or []) if str(o).strip()][:5]
    if not question.strip():
        return "Give a question."
    a = ask(question.strip(), opts, cancel=CANCEL[0])
    if a is None:
        return "No answer (they didn't answer or stopped). Don't guess: say what you need and stop."
    return f"They answered: {a}"


def switch_model(model: str = "", reason: str = "", **_) -> str:
    """Ask in the question box to use a stronger model for the rest of this request."""
    import claude_client as cc
    try:
        import ai_providers
        if ai_providers.active() not in ("", "claude", None):
            return "Can't switch: they use another AI provider. Carry on with this model."
    except Exception:
        pass
    cur = _st["model"] or cc.smart_model()
    up = stronger_than(cur)
    if not up:
        return f"Already on the strongest model there is ({model_name(cur)}). Carry on."
    pick = next(((i, n) for i, n in up if model and (model.lower() in i or model.lower() in n.lower())), up[0])
    why = f" {reason.strip().rstrip('.')}." if reason.strip() else ""
    a = ask(f"Allow me to switch to {pick[1]} for this?{why} It's stronger than the one you set, so it uses your "
            f"AI budget faster.", [f"Yes, use {pick[1]}", f"No, stay on {model_name(cur)}"], cancel=CANCEL[0])
    if a and re.match(r"\s*(y|yes|yeah|yep|sure|ok|okay|go|allow|do it|use)", a, re.I):
        _st["model"], _st["model_name"] = pick
        _changed()
        print(f"[Modes] ⬆ allowed to switch to {pick[1]} for this request")
        return f"Allowed. You're now on {pick[1]} for the rest of this request. Carry on with the job."
    return f"Not allowed. Stay on {model_name(cur)} and do your best with it."


# ── tools that exist only in some modes ────────────────────────────────────────────────────────────────────
ASK_DECL = {
    "name": "ask_user",
    "description": ("Ask them a question in a pop-up box with preset answers they click (they can also type or say "
                    "their own). Use it when you truly need a choice from them before you can go on (which one, "
                    "which way, may I). Give 2-4 short options, your recommendation first. Waits for the answer."),
    "parameters": {"type": "object", "properties": {
        "question": {"type": "string", "description": "One short question."},
        "options": {"type": "array", "items": {"type": "string"}, "description": "2-4 short answers."}},
        "required": ["question", "options"]}}
SWITCH_DECL = {
    "name": "switch_model",
    "description": ("Ask them (in the question box) to let you use a stronger AI model for the rest of THIS request, "
                    "only when the job is clearly too hard for you (deep reasoning, a long tricky piece of code). It "
                    "costs them more, so rarely. You stay on your model unless they press Yes."),
    "parameters": {"type": "object", "properties": {
        "model": {"type": "string", "description": "Optional: which one (opus, fable). Default: the next one up."},
        "reason": {"type": "string", "description": "A few words on why it needs a stronger model."}}}}

TOOLS = {"ask_user": ask_user, "switch_model": switch_model}


def _mods():
    """(modules with TOOLS / DECLARATIONS, each loaded only when used)"""
    import importlib
    out = {}
    for name in ("make_things", "helpers", "code_mode", "code_memory", "google_make", "mcp_link"):
        try:
            out[name] = importlib.import_module(name)
        except Exception as e:
            print(f"[Modes] {name}: {e}")
    return out


def extra_tools() -> list[dict]:
    """Declarations added to this request (Claude schema), on top of his normal tools."""
    decls = []                                     # (ask_user is one of his normal tools: main's TOOL_DECLARATIONS)
    if _st["deep"] or code_on():
        decls.append(SWITCH_DECL)
    t = _st["tool"]
    m = _mods()
    if t in MAKING and "make_things" in m:
        want = {"diagram": "make_visual", "page": "make_web_page", "doc": "make_document", "slides": "make_slides",
                "sheet": "make_spreadsheet", "pdf": "make_pdf"}.get(t)
        decls += [d for d in m["make_things"].DECLARATIONS if d["name"] == want]
        if t == "google" and "google_make" in m:
            decls += m["google_make"].DECLARATIONS
    if t == "helpers" and "helpers" in m:
        decls += m["helpers"].DECLARATIONS
    if (t == "roblox" or code_on()) and "mcp_link" in m:
        decls += [d for d in m["mcp_link"].DECLARATIONS if d["name"] == "roblox_studio" or code_on()]
    if code_on() and "code_mode" in m:
        decls += m["code_mode"].DECLARATIONS
        if "code_memory" in m:
            decls += m["code_memory"].DECLARATIONS
        if "make_things" in m:                       # (code mode can make any of them too)
            decls += m["make_things"].DECLARATIONS
    seen, out = set(), []
    for d in decls:
        if d["name"] in seen:
            continue
        seen.add(d["name"])
        out.append({"name": d["name"], "description": d["description"],
                    "input_schema": d.get("parameters") or {"type": "object", "properties": {}}})
    return out


def run_tool(name: str, args: dict):
    """(main's dispatch) None = not one of these. A tool only works while its mode is on."""
    if name in TOOLS:
        return TOOLS[name](**args)
    m = _mods()
    for key, mod in m.items():
        if name in getattr(mod, "TOOLS", {}):
            allowed = {d["name"] for d in extra_tools()}
            if name not in allowed:
                if key in ("code_mode", "code_memory"):
                    return ("NOT DONE: coding only works in Code mode. Tell them to press the </> button by the eye "
                            "(top left of the chat).")
                return (f"NOT DONE: that tool only works when they pick it in Tools (the ^ button by Send). Tell them "
                        f"which one to pick.")
            return mod.TOOLS[name](**args)
    return None


def all_names() -> set:
    names = set(TOOLS)
    for mod in _mods().values():
        names |= set(getattr(mod, "TOOLS", {}))
    return names


_CODING = re.compile(r"\b(code|coding|script|program(?:ming)?|function|python|javascript|typescript|html|css|lua|luau|"
                     r"c\+\+|c#|java|rust|debug|compile|refactor|repo|bug in|stack trace|traceback|mcp)\b", re.I)


def code_context() -> str:
    """b360: his coding memory for this request. It goes in the request's background block (main._context), which is
    stripped from older requests, so the notes ride along once per request instead of piling up in the chat."""
    if not code_on():
        return ""
    try:
        import code_memory
        body = code_memory.context(_st["code_dir"])
    except Exception as e:
        print(f"[Modes] code memory: {e}")
        body = ""
    keep = ("KEEP YOUR CODING NOTES UP TO DATE with code_memory, silently, as you go (like a developer's own notes): "
            "what the project is / how it's built / how to run it / gotchas / decisions when you learn them; "
            "kind=left_off when you finish a job or stop (where things stand, what's next); action=lesson when they "
            "correct HOW you code. Read the notes below first: they're what you know from earlier sessions.")
    return f"[Code mode memory — {keep}]\n" + (body + "\n" if body else "(nothing saved yet)\n")


def request_note(said: str) -> str:
    """Added to the request: what the picked mode means for this one."""
    notes = []
    t = _st["tool"]
    if t in _TOOL_NOTE:
        notes.append(_TOOL_NOTE[t])
    if _st["deep"]:
        notes.append("(DEEP THINK is on: think it through properly before you act or answer. Stay on your model; if "
                      "the job is clearly beyond it, you may ask with switch_model.)")
    if code_on() and not _st["code_dir"]:
        notes.append("(CODE MODE, no project folder connected yet: you're a careful coding assistant. You can answer "
                     "coding questions and write code in the chat right away. To work on files, connect a folder with "
                     "code_connect: when they name one (\"connect to my Jarvis folder\", a path, \"make a new project "
                     "called X\"), call it with that; it finds the folder by name if there's no path. If it isn't clear "
                     "which folder, ask in one line. Replies here may be longer and technical; nothing you write here "
                     "is spoken in full.)")
    elif code_on():
        notes.append(f"(CODE MODE in {_st['code_dir']}: you're a careful coding assistant for this project. Look "
                     f"before you change (code_list, code_search, code_read), make small exact edits (code_edit), "
                     f"run tests or builds with code_run (it asks them first, every time), never delete without "
                     f"asking, and say plainly what you changed and what's left. To switch projects, use code_connect. "
                     f"Replies here may be longer and "
                     f"technical; nothing you write here is spoken in full.)")
    elif _CODING.search(said or ""):
        notes.append("(If they want you to write, change or debug CODE: you can't outside Code mode. Tell them in one "
                     "line to press the </> button by the eye at the top left of the chat. Don't write code here.)")
    return ("\n" + "\n".join(notes)) if notes else ""
