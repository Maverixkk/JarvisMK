"""Press buttons, pick menu items / tabs and fill in text boxes in ANY app — instantly, without the mouse
and without screenshots. Uses Windows UI Automation (the same system screen readers use): it reads the
app's list of controls straight from Windows and "presses" the right one directly. Your cursor never moves.

  app_control(action="list",  app="Malwarebytes")                 -> what buttons/tabs/fields it has
  app_control(action="press", app="Malwarebytes", target="Scan")  -> presses Scan
  app_control(action="type",  app="Spotify", target="Search", text="lofi")
App can be left empty to mean the window you're looking at.
"""
import difflib
import re
import threading
import time

_local = threading.local()

# UI Automation ids
CT = {50000: "button", 50002: "checkbox", 50003: "dropdown", 50004: "text box", 50005: "link", 50007: "list item",
      50011: "menu item", 50013: "radio button", 50019: "tab", 50024: "tree item", 50031: "split button",
      50020: "text", 50021: "toolbar"}
PRESSABLE = [50000, 50002, 50003, 50005, 50007, 50011, 50013, 50019, 50024, 50031]
EDIT = 50004
P_INVOKE, P_VALUE, P_EXPAND, P_SELECT, P_TOGGLE, P_LEGACY = 10000, 10002, 10005, 10010, 10015, 10018
NAME_PROP, CTYPE_PROP = 30005, 30003


def _uia():
    if getattr(_local, "uia", None) is None:
        import comtypes
        import comtypes.client
        try:
            comtypes.CoInitializeEx(0x0)              # this thread talks to COM (multi-threaded)
        except OSError:
            pass
        _local.mod = comtypes.client.GetModule("UIAutomationCore.dll")
        _local.uia = comtypes.client.CreateObject(_local.mod.CUIAutomation, interface=_local.mod.IUIAutomation)
    return _local.uia, _local.mod


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _find_window(app: str):
    """hwnd of the app's main window ('' = the one you're looking at)."""
    import ctypes
    import awareness
    from actions import winutil
    if not app or _norm(app) in ("this", "it", "thisapp", "thewindow", "current"):
        return ctypes.windll.user32.GetForegroundWindow()
    q = _norm(app)
    best, score = None, 0.0
    for w in awareness.snapshot().get("windows") or []:
        label = _norm(awareness._app_label(w["proc"], w["title"]))
        cands = [label, _norm(w["proc"]), _norm(w["title"])]
        s = max((1.0 if q == c else 0.9 if c.startswith(q) or q in c else
                 difflib.SequenceMatcher(None, q, c).ratio()) for c in cands if c)
        if s > score:
            best, score = w["hwnd"], s
    if best and score >= 0.7:
        return best
    wins = winutil.windows_of([app.replace(" ", "")])
    return wins[0][0] if wins else None


def _controls(hwnd, types):
    uia, mod = _uia()
    root = uia.ElementFromHandle(hwnd)
    cond = uia.CreatePropertyCondition(CTYPE_PROP, types[0])
    for t in types[1:]:                                # "button OR tab OR menu item ..."
        cond = uia.CreateOrCondition(cond, uia.CreatePropertyCondition(CTYPE_PROP, t))
    found = root.FindAll(4, cond)                      # 4 = all descendants
    out = []
    for i in range(min(found.Length, 600)):
        el = found.GetElement(i)
        try:
            name = (el.CurrentName or "").strip()
            if not name and el.CurrentControlType == EDIT:
                name = (el.CurrentHelpText or el.CurrentAutomationId or "").strip()
            if not name or el.CurrentIsOffscreen:
                continue
            out.append((name, el.CurrentControlType, bool(el.CurrentIsEnabled), el))
        except Exception:
            continue
    return out


_CHROME = {"minimize", "minimise", "maximize", "maximise", "restore", "close", "restoredown", "system", "systemmenu"}


def _only_chrome(items) -> bool:
    """Just the title bar's own buttons (minimize / restore / close)?"""
    return bool(items) is False or all(_norm(n) in _CHROME for n, *_ in items)


def _controls_full(hwnd, types):
    """Apps built on web pages (Claude, Discord, Spotify…) only build their button list the first time something
    asks for it — the first look often sees just minimize / restore / close. Look again a moment later."""
    items = _controls(hwnd, types)
    for _ in range(3 if items else 1):                 # (nothing at all = probably a game: one quick re-look)
        if not _only_chrome(items):
            break
        time.sleep(0.6)
        items = _controls(hwnd, types)
    return items


def _pick(items, target):
    q = _norm(target)
    if not q:
        return None
    ranked = []
    for name, ct, enabled, el in items:
        n = _norm(name)
        s = 1.0 if n == q else 0.92 if n.startswith(q) else 0.85 if q in n else \
            difflib.SequenceMatcher(None, q, n).ratio()
        if not enabled:
            s -= 0.3
        ranked.append((s, name, ct, el))
    ranked.sort(key=lambda r: -r[0])
    return ranked[0] if ranked and ranked[0][0] >= 0.72 else None


def _activate(el, mod) -> str:
    """Press it the way the app expects: invoke, toggle, select, expand — or its default action."""
    for pid, iface, call in ((P_INVOKE, "IUIAutomationInvokePattern", "Invoke"),
                             (P_TOGGLE, "IUIAutomationTogglePattern", "Toggle"),
                             (P_SELECT, "IUIAutomationSelectionItemPattern", "Select"),
                             (P_EXPAND, "IUIAutomationExpandCollapsePattern", "Expand"),
                             (P_LEGACY, "IUIAutomationLegacyIAccessiblePattern", "DoDefaultAction")):
        try:
            pat = el.GetCurrentPattern(pid)
            if pat:
                getattr(pat.QueryInterface(getattr(mod, iface)), call)()
                return call.lower()
        except Exception:
            continue
    return ""


def app_control(action: str = "press", app: str = "", target: str = "", text: str = "", wait: float = 0, **_) -> str:
    """wait: keep trying this many seconds (an app that's still opening has no window / buttons yet)."""
    end = time.time() + max(0.0, float(wait or 0))
    while True:
        r = _app_control_once(action, app, target, text)
        if time.time() >= end or not r.startswith(("Couldn't find an open window", "No button like",
                                                    "That window doesn't expose")):
            return r
        time.sleep(0.5)


def _app_control_once(action: str = "press", app: str = "", target: str = "", text: str = "") -> str:
    action = (action or "press").lower()
    t0 = time.perf_counter()
    try:
        hwnd = _find_window(app)
        if not hwnd:
            return f"Couldn't find an open window for '{app}'. Open it first."
        uia, mod = _uia()
        if action == "list":
            items = _controls_full(hwnd, PRESSABLE + [EDIT])
            if not items:
                return "That window doesn't expose any buttons (some games/apps draw their own)."
            seen, parts = set(), []
            for name, ct, enabled, _ in items:
                k = (name, ct)
                if k in seen:
                    continue
                seen.add(k)
                parts.append(f"{name} [{CT.get(ct, 'control')}{'' if enabled else ', disabled'}]")
            note = (" (Only the window's own buttons showed up — this app may draw the rest itself, so the list may "
                    "not be complete; don't tell the user these are its only controls.)") if _only_chrome(items) else \
                (" (Only what's on screen is listed — scroll / open menus to find more.)" if len(parts) > 80 else "")
            return f"Controls ({len(parts)}): " + "; ".join(parts[:80]) + note
        if action == "type":
            if re.fullmatch(r"\s*(?:the\s+)?claude(?:\s+(?:app|desktop))?\s*", app or "", re.I) and \
                    re.search(r"prompt|reply|message|write|ask|chat", target or "prompt", re.I):
                try:                                       # Nov 17: a message typed into the Claude app says it
                    import claude_handoff                  # came from Jarvis, same as "have Claude …" does
                    text = claude_handoff.tagged(text)
                except Exception:
                    pass
            items = _controls(hwnd, [EDIT])
            hit = _pick(items, target) if target else None
            el = hit[3] if hit else (items[0][3] if items and (len(items) == 1 or not target) else None)
            if el is None:
                return ("Couldn't tell which text box to use. Text boxes: " +
                        "; ".join(n for n, *_ in items[:30]) if items else "No text boxes found in that window.")
            try:
                el.GetCurrentPattern(P_VALUE).QueryInterface(mod.IUIAutomationValuePattern).SetValue(text)
                how = "set"
            except Exception:
                from actions import winutil
                el.SetFocus()
                time.sleep(0.05)
                winutil.paste_text(text)
                how = "pasted"
            return f"Typed '{text}' into '{hit[1] if hit else 'the text box'}' ({how}, {time.perf_counter() - t0:.2f}s)."
        # press
        items = _controls(hwnd, PRESSABLE)
        hit = _pick(items, target)
        if not hit and _only_chrome(items):
            items = _controls_full(hwnd, PRESSABLE)
            hit = _pick(items, target)
        if not hit:
            names = list(dict.fromkeys(n for n, *_ in items))[:40]
            return (f"No button like '{target}' in that window. It has: " + "; ".join(names)) if names else \
                "That window doesn't expose any buttons (some games/apps draw their own)."
        try:                                               # Nov 20: never anything that deletes for good
            import ctypes
            import no_delete
            buf = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
            if no_delete.blocked_button(hit[1], buf.value):
                return "NOT DONE: " + no_delete.LINE
        except Exception:
            pass
        how = _activate(hit[3], mod)
        if not how:
            return f"Found '{hit[1]}' but it couldn't be pressed directly."
        return f"Pressed '{hit[1]}' ({CT.get(hit[2], 'control')}) in {time.perf_counter() - t0:.2f}s."
    except Exception as e:
        return f"App control failed: {e}"


TOOLS = {"app_control": app_control}
DECLARATIONS = [{
    "name": "app_control",
    "description": ("Use any app's buttons instantly WITHOUT the mouse or screenshots (Windows UI Automation): "
                    "'press' a button / tab / menu item / checkbox by its name (e.g. Malwarebytes 'Scan', a "
                    "settings toggle), 'type' text into a text box, or 'list' what controls a window has (do that "
                    "first if you're unsure of the exact name, then press). app = the app's name, or empty for the "
                    "window the user is looking at. For multi-step tasks, chain list -> press -> list -> press."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "press | type | list"},
        "app": {"type": "string", "description": "app name, or empty = the focused window"},
        "target": {"type": "string", "description": "the button / tab / text box name"},
        "text": {"type": "string", "description": "for type"},
        "wait": {"type": "number", "description": "seconds to keep trying if the app is still opening (e.g. 10 right after open_app)"}},
        "required": ["action"]},
}]
