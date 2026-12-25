from __future__ import annotations

import json

TEXT = "Classic mode is barely updated and is more buggy and worse feeling in most ways. Still use it?"
NUDGE_TITLE = "You're on the Classic look"
NUDGE_TEXT = ("Classic is barely updated and is more buggy and worse feeling in most ways. "
              "Graphite is the look that gets all the new stuff. Switching restarts Jarvis.")
NUDGE_ROUND = 1
NUDGE_KEY = "classic_nudge_round"
ANSWER = [None]
RUNNING = [None]
RESTART = [None]


def _box(parent, title: str, text: str, stay: str, go: str, go_main: bool) -> bool:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
    import theme
    c = theme.colors()
    d = QDialog(parent)
    d.setWindowTitle(title)
    d.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    d.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    d.setModal(True)
    outer = QVBoxLayout(d)
    outer.setContentsMargins(0, 0, 0, 0)
    box = QFrame()
    box.setObjectName("box")
    box.setStyleSheet(f"QFrame#box {{ background: {c['surf']}; border: 1px solid {c['line']}; border-radius: 12px; }}")
    outer.addWidget(box)
    v = QVBoxLayout(box)
    v.setContentsMargins(22, 18, 22, 16)
    v.setSpacing(8)
    t = QLabel(title)
    t.setFont(QFont("Segoe UI", 12, QFont.Weight.DemiBold))
    t.setStyleSheet(f"color: {c['text']}; background: transparent; border: none;")
    v.addWidget(t)
    b = QLabel(text)
    b.setWordWrap(True)
    b.setFont(QFont("Segoe UI", 10))
    b.setStyleSheet(f"color: {c['dim']}; background: transparent; border: none;")
    v.addWidget(b)
    v.addSpacing(8)
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addStretch()
    no = QPushButton(stay)
    yes = QPushButton(go)
    for btn, main in ((no, not go_main), (yes, go_main)):
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if main:
            btn.setStyleSheet(f"QPushButton {{ background: {c['acc']}; color: {c['on_acc']}; border: none; "
                              f"border-radius: 7px; padding: 7px 16px; font: 600 9pt 'Segoe UI'; }}")
        else:
            btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {c['dim']}; border: 1px solid "
                              f"{c['line']}; border-radius: 7px; padding: 7px 16px; font: 9pt 'Segoe UI'; }}"
                              f"QPushButton:hover {{ color: {c['text']}; }}")
        row.addWidget(btn)
    no.setDefault(True)
    no.clicked.connect(d.reject)
    yes.clicked.connect(d.accept)
    v.addLayout(row)
    d.setFixedWidth(400)
    d.adjustSize()
    if parent is not None:
        try:
            top = parent.window()
            g = top.geometry()
            d.move(g.x() + (g.width() - d.width()) // 2, g.y() + (g.height() - d.height()) // 2)
        except Exception:
            pass
    return d.exec() == QDialog.DialogCode.Accepted


def ask(parent=None) -> bool:
    if ANSWER[0] is not None:
        ok = bool(ANSWER[0])
    else:
        try:
            ok = _box(parent, "Use Classic?", TEXT, "No, keep this look", "Use Classic", go_main=False)
        except Exception as e:
            print(f"[Classic] couldn't ask: {e}")
            ok = True
    if ok:
        _mark_seen()
    return ok


def restart_now(parent, look: str) -> bool:
    if look == RUNNING[0]:
        return False
    if ANSWER[0] is not None:
        return bool(ANSWER[0])
    name = "Classic" if look == "nov3" else "Graphite"
    try:
        return _box(parent, "Restart Jarvis?", f"He needs a quick restart to switch to {name}.", "Not now", "Restart",
                    go_main=True)
    except Exception as e:
        print(f"[Classic] couldn't ask about the restart: {e}")
        return False


def _cfg_path():
    import theme
    return theme.CFG


def _seen() -> bool:
    try:
        return int(json.loads(_cfg_path().read_text(encoding="utf-8")).get(NUDGE_KEY, 0)) >= NUDGE_ROUND
    except Exception:
        return False


def _save(key: str, value) -> bool:
    try:
        p = _cfg_path()
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        d[key] = value
        p.write_text(json.dumps(d, indent=4), encoding="utf-8")
        return True
    except Exception as e:
        print(f"[Classic] couldn't save {key}: {e}")
        return False


def _mark_seen():
    _save(NUDGE_KEY, NUDGE_ROUND)


def due() -> bool:
    try:
        import theme
        return theme.style() == "nov3" and not _seen()
    except Exception:
        return False


def _restart():
    if RESTART[0] is not None:
        return RESTART[0]()
    import sys
    for name in ("__main__", "main"):
        fn = getattr(sys.modules.get(name), "restart_jarvis", None)
        if callable(fn):
            return fn()
    print("[Classic] couldn't restart: Graphite shows after the next restart")


def nudge(parent=None) -> str:
    if not due():
        return ""
    _mark_seen()
    if ANSWER[0] is not None:
        go = bool(ANSWER[0])
    else:
        try:
            go = _box(parent, NUDGE_TITLE, NUDGE_TEXT, "Don't switch", "Switch to Graphite", go_main=True)
        except Exception as e:
            print(f"[Classic] couldn't show the pop-up: {e}")
            return "stay"
    if not go:
        return "stay"
    if _save("window_style", "new"):
        _restart()
    return "switch"
