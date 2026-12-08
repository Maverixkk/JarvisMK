"""Jarvis's window, tray icon and the little status dot (Nov 22, public release plan: rewritten so none of the
original Mark XXXV code is left; its old "Classic HUD" home screen, unused since Nov 14, is gone).

JarvisUI (main.py) opens the window (ui_mk.MKWindow, or ui_mk_nov3's previous look if that one fails), runs the tray
icon and the dot at the top of the screen. MainWindow below is only the small base both windows build on.
"""
from __future__ import annotations

import json
import math
import os
import sys
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QBrush, QColor, QFont, QIcon, QPainter, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon, QVBoxLayout, QWidget

# Jarvis's folder (next to the .exe if he's ever packaged as one)
BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG_DIR = BASE_DIR / "config"
API_FILE = CONFIG_DIR / "api_keys.json"


class MainWindow(QMainWindow):
    """What both window looks share: the two signals main.py talks through, the first-start AI key card, and
    closing to the tray instead of quitting. Each look builds its own layout."""
    _log_sig = pyqtSignal(str)
    _state_sig = pyqtSignal(str)
    _overlay = None
    _quitting = False
    on_state_change = None

    def _check_config(self) -> bool:
        """True once there's an AI key (any supported one) and the PC type is saved."""
        try:
            saved = json.loads(API_FILE.read_text(encoding="utf-8"))
        except Exception:
            return False
        try:
            import ai_providers
            has_key = ai_providers.has_any_key(saved)
        except Exception:
            has_key = bool(saved.get("claude_api_key"))
        return bool((has_key or saved.get("no_ai")) and saved.get("os_system"))    # (Nov 24: or No AI mode)

    def _show_setup(self):
        """First start: the card that asks for an AI key (the same one in both looks)."""
        from ui_mk import KeyOverlay
        area = self.centralWidget()
        card = KeyOverlay(area)
        w, h = 420, 330
        card.setGeometry(max(0, (area.width() - w) // 2), max(0, (area.height() - h) // 2), w, h)
        card.done.connect(self._on_setup_done)
        card.no_key.connect(self._on_no_key)
        card.show()
        card.raise_()
        self._overlay = card

    def _on_setup_done(self, key: str, provider: str, os_name: str):
        """Save the key under its provider's own setting (claude_api_key for Claude) and start listening."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        try:
            saved = json.loads(API_FILE.read_text(encoding="utf-8")) if API_FILE.exists() else {}
        except Exception:
            saved = {}
        field = "claude_api_key"
        if provider and provider != "claude":
            try:
                import ai_providers
                field = ai_providers.PROVIDERS[provider]["key"]
                saved["ai_provider"] = provider
            except Exception:
                pass
        saved.update({field: key, "os_system": os_name})
        API_FILE.write_text(json.dumps(saved, indent=4), encoding="utf-8")
        self._ready = True
        if self._overlay is not None:
            self._overlay.hide()
            self._overlay = None
        self._apply_state("LISTENING")
        self._log.append_log("SYS: Set up and ready.")

    def _on_no_key(self):
        """Nov 24: "No key? Continue in No AI mode": start with only the instant commands (a key can be added later)."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        try:
            saved = json.loads(API_FILE.read_text(encoding="utf-8")) if API_FILE.exists() else {}
        except Exception:
            saved = {}
        saved.update({"no_ai": True, "os_system": saved.get("os_system") or "windows"})
        API_FILE.write_text(json.dumps(saved, indent=4), encoding="utf-8")
        try:
            import no_ai
            no_ai._cache["on"] = True
        except Exception:
            pass
        self._ready = True
        if self._overlay is not None:
            self._overlay.hide()
            self._overlay = None
        self._apply_state("LISTENING")

    def _apply_state(self, state: str):
        if self.on_state_change:
            self.on_state_change(state)

    def closeEvent(self, event):
        """The window's close hides it to the tray; Jarvis keeps running until he's told to quit."""
        if self._quitting:
            event.accept()
        else:
            event.ignore()
            self.hide()


class _RootShim:
    """main.py calls ui.root.mainloop() (and protocol(), which nothing needs any more)."""

    def __init__(self, app: QApplication):
        self._app = app

    def mainloop(self):
        self._app.exec()

    def protocol(self, *_):
        return None


class StatusDot(QWidget):
    """Tiny dot at the top-centre of the screen, shown only after you say "Jarvis":
    green = listening to your command, blue = working on it / answering. Hidden otherwise.
    Click-through, always on top, no taskbar entry."""
    SIZE = 22
    COLORS = {"LISTENING": "#22e06b", "RECORDING": "#3dff7f", "THINKING": "#2f8cff",
              "PROCESSING": "#2f8cff", "SPEAKING": "#2f8cff", "MUTED": "#8a2b2b"}

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                            Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput |
                            Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.state = "LISTENING"
        self.enabled = True
        self._engaged = False
        self._phase = 0.0
        self._place()
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._tick)
        self._tmr.start(50)
        self._ontop = QTimer(self)                     # some fullscreen apps push it down
        self._ontop.timeout.connect(self._stay_on_top)
        self._ontop.start(3000)

    def _place(self):
        geo = QApplication.primaryScreen().geometry()
        self.move(geo.x() + (geo.width() - self.SIZE) // 2, geo.y() + 3)

    def _stay_on_top(self):
        if self.isVisible():
            self._place()
            self.raise_()

    def set_state(self, state: str):
        self.state = state
        if state in ("RECORDING", "THINKING", "PROCESSING"):
            self._engaged = True                 # you said "Jarvis" / gave a command
        elif state in ("LISTENING", "MUTED"):
            self._engaged = False                # done: hide again
        show = self.enabled and self._engaged
        if show and not self.isVisible():
            self._place()
            self.show()
            self.raise_()
        elif not show and self.isVisible():
            self.hide()
        self.update()

    def _tick(self):
        self._phase = (self._phase + 0.25) % (2 * math.pi)
        if self.state in ("RECORDING", "THINKING", "PROCESSING", "SPEAKING"):
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = QColor(self.COLORS.get(self.state, "#22e06b"))
        c = QPointF(self.SIZE / 2, self.SIZE / 2)
        pulse = 0.5 + 0.5 * math.sin(self._phase) if self.state != "LISTENING" and self.state != "MUTED" else 0.6
        glow = QRadialGradient(c, self.SIZE / 2)
        glow.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(), int(120 + 100 * pulse)))
        glow.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(QRectF(0, 0, self.SIZE, self.SIZE))
        r = 4.5 if self.state != "RECORDING" else 4.5 + 1.2 * pulse
        p.setBrush(QBrush(col))
        p.drawEllipse(c, r, r)
        p.end()


class ReactorDot(QWidget):
    """The fancy status indicator: a small animated arc reactor at the top-centre of the screen.
    Listening = mint core + sound bars that move with your voice; working = blue arcs spinning around a
    pulsing core; speaking = ripples flowing out with his voice. Silent, click-through, fades in/out."""
    SIZE = 64
    COLORS = {"RECORDING": (61, 255, 176), "THINKING": (47, 140, 255), "PROCESSING": (47, 140, 255),
              "SPEAKING": (95, 212, 255), "LISTENING": (61, 255, 176), "MUTED": (200, 70, 70)}

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                            Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput |
                            Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.state = "LISTENING"
        self.enabled = True
        self._engaged = False
        self._alpha = 0.0                 # fade 0..1
        self._target = 0.0
        self._lv = 0.0                    # smoothed mic / voice level
        self._col = list(self.COLORS["RECORDING"])
        self._t0 = time.time()
        self._place()
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._tick)
        self._ontop = QTimer(self)
        self._ontop.timeout.connect(self._stay_on_top)
        self._ontop.start(3000)

    def _place(self):
        geo = QApplication.primaryScreen().geometry()
        self.move(geo.x() + (geo.width() - self.SIZE) // 2, geo.y() + 2)

    def _stay_on_top(self):
        if self.isVisible():
            self._place()
            self.raise_()

    def set_state(self, state: str):
        self.state = state
        if state in ("RECORDING", "THINKING", "PROCESSING"):
            self._engaged = True
        elif state in ("LISTENING", "MUTED"):
            self._engaged = False
        self._target = 1.0 if (self.enabled and self._engaged) else 0.0
        if self._target and not self.isVisible():
            self._place()
            self.show()
            self.raise_()
        if not self._tmr.isActive() and (self._target or self.isVisible()):
            self._tmr.start(16)                       # ~60 fps only while it's on screen

    def unsure(self):
        """The wake detector fired but "Jarvis" isn't confirmed yet (Nov 23): listening look, faint."""
        self.state = "RECORDING"
        self._engaged = False
        self._target = 0.18 if self.enabled else 0.0
        if self._target and not self.isVisible():
            self._place()
            self.show()
            self.raise_()
        if not self._tmr.isActive() and (self._target or self.isVisible()):
            self._tmr.start(16)

    def _tick(self):
        self._alpha += (self._target - self._alpha) * 0.18
        want = self.COLORS.get(self.state, self.COLORS["RECORDING"])
        self._col = [c + (w - c) * 0.15 for c, w in zip(self._col, want)]   # colours blend smoothly
        try:
            import voice_io
            lvl = voice_io.mic_level if self.state == "RECORDING" else voice_io.out_level if self.state == "SPEAKING" else 0
        except Exception:
            lvl = 0
        self._lv = self._lv * 0.7 + lvl * 0.3
        if self._target == 0 and self._alpha < 0.02:
            self._alpha = 0.0
            self.hide()
            self._tmr.stop()
            return
        self.update()

    def paintEvent(self, _):
        if self._alpha <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = time.time() - self._t0
        a = self._alpha
        r, g, b = (int(x) for x in self._col)
        c = QPointF(self.SIZE / 2, self.SIZE / 2)
        scale = 0.85 + 0.15 * a                       # tiny "pop" as it fades in
        p.translate(c)
        p.scale(scale, scale)
        p.translate(-c)
        st = self.state

        def col(alpha):
            return QColor(r, g, b, max(0, min(255, int(alpha * a))))

        # soft glow
        glow = QRadialGradient(c, 30)
        glow.setColorAt(0.0, col(110 + 60 * self._lv))
        glow.setColorAt(0.45, col(35))
        glow.setColorAt(1.0, col(0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(c, 30, 30)

        if st == "RECORDING":
            # sound bars around the core, moving with your voice
            n = 28
            for i in range(n):
                ang = 2 * math.pi * i / n
                wob = 0.55 + 0.45 * math.sin(t * 7 + i * 1.9)
                length = 2 + (3 + 9 * self._lv) * wob
                r0 = 14
                x0, y0 = c.x() + r0 * math.cos(ang), c.y() + r0 * math.sin(ang)
                x1, y1 = c.x() + (r0 + length) * math.cos(ang), c.y() + (r0 + length) * math.sin(ang)
                pen = QPen(col(150 + 90 * wob), 1.6)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
            p.setPen(QPen(col(170), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, 10.5, 10.5)
            core = 5 + 2.5 * self._lv + 0.6 * math.sin(t * 4)
        elif st in ("THINKING", "PROCESSING"):
            # arc reactor spinning up
            p.setBrush(Qt.BrushStyle.NoBrush)
            for radius, width, segs, span, speed, alpha in ((11, 2.2, 3, 70, 260, 230), (17, 1.6, 2, 115, -170, 190),
                                                            (23, 1.0, 6, 22, 90, 140)):
                pen = QPen(col(alpha), width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                rect = QRectF(c.x() - radius, c.y() - radius, 2 * radius, 2 * radius)
                for k in range(segs):
                    start = (t * speed + k * 360 / segs) % 360
                    p.drawArc(rect, int(start * 16), int(span * 16))
            core = 4.5 + 1.3 * (0.5 + 0.5 * math.sin(t * 6))
        elif st == "SPEAKING":
            # ripples flowing out with his voice
            p.setBrush(Qt.BrushStyle.NoBrush)
            for k in range(3):
                ph = (t * 0.85 + k / 3) % 1.0
                radius = 8 + ph * 20
                p.setPen(QPen(col((1 - ph) * (120 + 135 * min(1, 0.35 + self._lv))), 1.6))
                p.drawEllipse(c, radius, radius)
            core = 5 + 3 * self._lv
        else:
            core = 4
        # the core
        cg = QRadialGradient(c, core * 1.6)
        cg.setColorAt(0.0, QColor(255, 255, 255, int(235 * a)))
        cg.setColorAt(0.35, col(245))
        cg.setColorAt(1.0, col(0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(cg))
        p.drawEllipse(c, core * 1.6, core * 1.6)
        p.end()


class _PeekBridge(QObject):
    sig = pyqtSignal()


def _ours(obj) -> bool:
    """Was this Qt object made by Jarvis's own Python code? (Only those are safe to hold on to: PyQt knows when
    they're deleted. Unsure -> no.)"""
    try:
        from PyQt6 import sip
        return bool(sip.ispycreated(obj)) and not sip.isdeleted(obj)
    except Exception:
        return False


class _PowerBridge(QObject):
    sig = pyqtSignal(str)          # performance / sleep / normal, from any thread -> the window's thread


class _HeardBridge(QObject):
    sig = pyqtSignal(str)          # Dec 1: what you've said so far, from the listening thread -> under the sphere


class _IncogBridge(QObject):
    sig = pyqtSignal(bool)         # Dec 1: incognito on / off, from any thread -> grey look + the ghost


class _NoteBridge(QObject):
    sig = pyqtSignal(str, str)     # Nov 24: a Windows notification (title, text), from any thread


class _TermsBridge(QObject):
    sig = pyqtSignal()             # Nov 20: "show me the terms", from any thread -> the window's thread


class _CoworkBridge(QObject):
    sig = pyqtSignal(bool, bool)   # co-work on, on hold — from any thread -> the window's thread


class _CameraBridge(QObject):
    sig = pyqtSignal(bool, bool)   # Dec 4: live camera on, on hold — from any thread -> the window's thread


TRAY_MENU_CSS = (
    "QMenu { background: #1f1f1d; color: #e9e7e2; border: 1px solid #2e2e2b; border-radius: 8px; padding: 5px; "
    "font: 9pt 'Segoe UI'; }"
    "QMenu::item { padding: 6px 22px 6px 14px; border-radius: 5px; background: transparent; }"
    "QMenu::item:selected { background: #282826; }"
    "QMenu::item:disabled { color: #6f6d67; }"
    "QMenu::separator { height: 1px; background: #2e2e2b; margin: 5px 8px; }"
    "QMenu::indicator { width: 12px; height: 12px; }"
    "QMenu::indicator:checked { background: #6a98d6; border-radius: 3px; }"
    "QMenu::right-arrow { width: 8px; height: 8px; }")


class JarvisUI:
    def __init__(self, face_path: str, size=None):
        self._app = QApplication.instance() or QApplication(sys.argv)
        self._app.setStyle("Fusion")
        self._app.setQuitOnLastWindowClosed(False)
        self._win = None
        # Nov 14: the original Mark XXXV home screen ("Classic HUD") is gone — it can't be picked, and it's not the
        # fallback any more either. If one of the two JarvisMK looks fails to open, the other one is used.
        order = ["ui_mk_nov3", "ui_mk"] if self._window_style() == "nov3" else ["ui_mk", "ui_mk_nov3"]
        err = None
        for mod in order:
            try:
                self._win = __import__(mod).MKWindow(face_path)
                break
            except Exception as e:
                err = e
                print(f"[UI] {mod} window failed ({e})" + (" — trying the other look" if mod == order[0] else ""))
        if self._win is None:
            raise RuntimeError(f"Jarvis's window couldn't open: {err}")
        self.root = _RootShim(self._app)
        self._dot = self._make_dot(self._dot_style())
        self._dot.enabled = self._dot_enabled()
        self._peek_bridge = _PeekBridge()
        self._peek_bridge.sig.connect(self._do_peek)
        self._heard = None                             # Dec 1: your words under the sphere (made on first use)
        self._heard_bridge = _HeardBridge()
        self._heard_bridge.sig.connect(self._do_heard)
        self._incog_bridge = _IncogBridge()            # Dec 1: incognito (button, voice or the AI tool)
        self._incog_bridge.sig.connect(self._do_incognito)
        try:
            import incognito
            incognito.listeners.append(self._incog_bridge.sig.emit)
        except Exception as e:
            print(f"[UI] incognito: {e}")
        self._power_bridge = _PowerBridge()           # Nov 16: performance / sleep mode
        self._power_bridge.sig.connect(self._apply_power)
        self._note_bridge = _NoteBridge()              # Nov 24: Windows notifications from any thread
        self._note_bridge.sig.connect(self._tray_note)
        self._terms_bridge = _TermsBridge()            # Nov 20: the terms of use, to read again
        try:
            import terms as _terms
            self._terms_bridge.sig.connect(_terms.show_view)
            _terms.SHOW[0] = self._terms_bridge.sig.emit
        except Exception as e:
            print(f"[UI] terms: {e}")
        self._bug_bridge = _TermsBridge()              # Nov 21: Report a bug, from any thread
        try:
            import bug_report as _bug
            self._bug_bridge.sig.connect(_bug.show_view)
            _bug.SHOW[0] = self._bug_bridge.sig.emit
        except Exception as e:
            print(f"[UI] bug report: {e}")
        try:                                           # Nov 20: the blue Jarvis glow (any mouse use, screen control)
            __import__("mouse_glow").install_ui()
        except Exception as e:
            print(f"[UI] glow: {e}")
        self._cowork_bridge = _CoworkBridge()          # Nov 16: co-work mode (its bar at the top of the screen)
        self._cowork_bridge.sig.connect(self._apply_cowork)
        self._cowork_pill = None
        self._camera_bridge = _CameraBridge()          # Dec 4: live camera mode (its panel in the corner)
        self._camera_bridge.sig.connect(self._apply_camera)
        self._camera_pill = None
        self._stopped_timers, self._slept_windows, self._power_sweep = [], [], None
        self._style_watch = QTimer()                   # voice command "use the old dot" writes the setting
        self._style_watch.timeout.connect(self._sync_dot_style)
        self._style_watch.start(1500)
        self._last_fg = None                           # the last real window in front (not the taskbar / a menu)
        self._fg_watch = QTimer()
        self._fg_watch.timeout.connect(self._watch_front)
        self._fg_watch.start(250)
        self._build_tray()
        if not self._win._ready:          # first run: show the key setup screen
            self._show_hud()
        else:
            self._tray.showMessage("J.A.R.V.I.S.", "Online. Click the tray icon to open the HUD.",
                                   self._icon("LISTENING"), 3000)

    # ── system tray ──────────────────────────────────────────────────────────
    # Nov 15: the tray icon in the Nov 3 window look (solid, no glow). Grey = waiting,
    # amber = live (hearing you, thinking, talking), red = muted.
    _STATE_COLORS = {"ASLEEP": "#33332f", "LISTENING": "#a3a098", "RECORDING": "#3b8cff", "SPEAKING": "#3b8cff",
                     "THINKING": "#3b8cff", "PROCESSING": "#3b8cff", "MUTED": "#e0675c"}

    _OLD_COLORS = {"LISTENING": "#00e5ff", "SPEAKING": "#ffb000", "THINKING": "#b388ff",
                   "PROCESSING": "#b388ff", "MUTED": "#ff4d4d"}

    def _icon_old(self, state: str) -> QIcon:
        """The previous look's tray icon (glowing cyan ring), kept for tray -> Window style -> Previous look."""
        col = QColor(self._OLD_COLORS.get("LISTENING" if state == "RECORDING" else state, "#00e5ff"))
        px = QPixmap(64, 64)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        glow = QRadialGradient(QPointF(32, 32), 32)
        glow.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(), 200))
        glow.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
        p.setBrush(QBrush(glow)); p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(0, 0, 64, 64))
        p.setBrush(QBrush(QColor("#001018")))
        p.setPen(QPen(col, 4))
        p.drawEllipse(QRectF(10, 10, 44, 44))
        p.setPen(QPen(col))
        p.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
        p.drawText(QRectF(10, 8, 44, 46), Qt.AlignmentFlag.AlignCenter, "J")
        p.end()
        return QIcon(px)

    def _icon(self, state: str) -> QIcon:
        try:
            if __import__("power").asleep():
                state = "ASLEEP"                       # (a dim, dark icon while he sleeps)
        except Exception:
            pass
        if self._window_style() == "nov3" and state != "ASLEEP":
            return self._icon_old(state)
        col = QColor(self._STATE_COLORS.get(state, "#a3a098"))
        px = QPixmap(64, 64)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)                     # a solid disc in the state's colour (not a ring)
        p.setBrush(QBrush(col))
        p.drawEllipse(QRectF(2, 2, 60, 60))
        p.setPen(QPen(QColor("#8a877f" if state == "ASLEEP" else "#161615")))
        f = QFont("Segoe UI", 26)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.drawText(QRectF(4, 3, 56, 56), Qt.AlignmentFlag.AlignCenter, "J")
        p.end()
        return QIcon(px)

    def _settings_hooks(self):
        """What the Settings window calls when a switch has to change something live (the same code the tray uses)."""
        try:
            import settings
        except Exception as e:
            print(f"[UI] Settings unavailable: {e}")
            return
        win = self._win

        def wake(on):
            if hasattr(win, "_set_wake"):
                win._set_wake(bool(on))
            else:
                self._set_cfg_flag("wake_word_on", bool(on))

        def boost(on):
            if hasattr(win, "_set_boost"):
                win._set_boost(bool(on))
            else:
                data = json.loads(API_FILE.read_text(encoding="utf-8"))
                data["mic_gain"] = None if on else 1.0
                API_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")

        settings.HOOKS.update({
            "status_dot": lambda on: self._act_dot.setChecked(bool(on)),
            "popup_style": lambda k: self.set_dot_style(k),
            "popup_demo": lambda st: self._dot.set_state(st),     # (b371: first setup's pop-up preview)
            "restart": self._restart,
            "window_style": lambda k: self._set_window_style(k),
            "start_with_windows": lambda on: self._act_boot.setChecked(bool(on)),
            "suggestions": lambda on: self._act_pro.setChecked(bool(on)),
            "wake_word": wake,
            "mic_boost": boost,
            "dev": lambda on: self._act_dev.setChecked(bool(on)),
            "connect": lambda: getattr(self, "on_connect_accounts", lambda: None)(),
            "train": self._open_train_voice,
        })

    def _open_settings(self):
        try:
            import settings
            settings.open_panel()
        except Exception as e:
            print(f"[UI] Settings unavailable: {e}")

    def _open_experimental(self):
        try:
            import experimental
            experimental.open_panel()
        except Exception as e:
            print(f"[UI] Experimental unavailable: {e}")

    def _open_train_voice(self):
        """Tray → Train voice: in the new window it's a page; the classic window gets its own small window."""
        try:
            import ui_mk
            if ui_mk.open_train(True):
                return
        except Exception:
            pass
        try:
            import ui_train_voice
            if getattr(self, "_train_win", None) is None:
                w = QWidget()
                w.setWindowTitle("Train voice — JarvisMK")
                w.setStyleSheet("background: #161615;")       # (Nov 18: Calm Graphite, was old navy)
                lay = QVBoxLayout(w)
                lay.setContentsMargins(18, 14, 18, 14)
                lay.addWidget(ui_train_voice.TrainVoicePage())
                w.resize(820, 600)
                self._train_win = w
            self._train_win.show()
            self._train_win.raise_()
            self._train_win.activateWindow()
        except Exception as e:
            print(f"[UI] Train voice unavailable: {e}")

    def _build_tray(self):
        self._tray = QSystemTrayIcon(self._icon("LISTENING"), self._app)
        self._tray.setToolTip("J.A.R.V.I.S. — listening")
        try:                                              # SYSTEM LOCK hides the tray icon while it's up
            import system_lock
            system_lock.tray_hooks.append(lambda on: self._tray.setVisible(not on))
        except Exception:
            pass
        menu = QMenu()
        menu.setStyleSheet(TRAY_MENU_CSS)                # Nov 18: the tray menu in Calm Graphite (was plain Windows)
        try:                                             # Nov 16: the tray menu opens on a spring (motion.py)
            import motion as _motion
            _motion.spring_menu(menu)
        except Exception:
            _motion = None
        self._act_show = QAction("Show HUD", menu)
        self._act_show.triggered.connect(self._toggle_hud)
        self._act_mute = QAction("Mute microphone", menu)
        self._act_mute.triggered.connect(self._win._toggle_mute)
        act_quit = QAction("Quit Jarvis", menu)
        act_quit.triggered.connect(self._quit)
        act_restart = QAction("Restart Jarvis", menu)
        act_restart.triggered.connect(self._restart)
        act_connect = QAction("Connect accounts…", menu)
        act_connect.triggered.connect(lambda: getattr(self, "on_connect_accounts", lambda: None)())
        act_exp = QAction("Experimental…", menu)         # Nov 15: features still being tried out, switched on here
        act_exp.triggered.connect(self._open_experimental)
        act_you = QAction("Your Jarvis…", menu)          # what he's tuned to you — Developer mode only
        act_you.triggered.connect(lambda: __import__("ui_profiles").open_panel())
        self._act_you = act_you
        self._act_dev = QAction("Developer mode", menu)
        self._act_dev.setCheckable(True)
        self._act_dev.setChecked(self._cfg_flag("developer_mode", False))
        act_you.setVisible(self._act_dev.isChecked())
        self._act_dev.toggled.connect(self._toggle_dev)
        act_train = QAction("Train voice…", menu)
        act_train.triggered.connect(self._open_train_voice)
        act_unlock = QAction("Unlock phone control", menu)
        act_unlock.triggered.connect(self._unlock_phone)
        self._act_boot = QAction("Start with Windows", menu)
        self._act_boot.setCheckable(True)
        try:
            import startup
            self._act_boot.setChecked(startup.start_with_windows())
        except Exception:
            pass
        self._act_boot.toggled.connect(self._toggle_boot)
        self._act_dot = QAction("Status dot when I say \"Jarvis\"", menu)
        self._act_dot.setCheckable(True)
        self._act_dot.setChecked(self._dot_enabled())
        self._act_dot.toggled.connect(self._toggle_dot)
        # pop-up style: sphere / arc reactor (the dot ring and the simple dot were retired)
        self._style_menu = QMenu("Pop-up style", menu)
        self._style_menu.setStyleSheet(TRAY_MENU_CSS)
        if _motion:
            _motion.spring_menu(self._style_menu)
        self._style_acts = {}
        for key, name in (("sphere", "Sphere"), ("reactor", "Arc reactor")):
            a = QAction(name, self._style_menu)
            a.setCheckable(True)
            a.setChecked(key == self._dot_style())
            a.triggered.connect(lambda _=False, k=key: self.set_dot_style(k))
            self._style_menu.addAction(a)
            self._style_acts[key] = a
        self._win_menu = QMenu("Window style", menu)
        self._win_menu.setStyleSheet(TRAY_MENU_CSS)
        if _motion:
            _motion.spring_menu(self._win_menu)
        self._win_acts = {}
        for key, name in (("new", "New (JarvisMK)"), ("nov3", "Previous look (Nov 3)")):
            a = QAction(name, self._win_menu)
            a.setCheckable(True)
            a.setChecked(key == self._window_style())
            a.triggered.connect(lambda _=False, k=key: self._set_window_style(k))
            self._win_menu.addAction(a)
            self._win_acts[key] = a
        self._act_pro = QAction("Speak up with suggestions", menu)
        self._act_pro.setCheckable(True)
        self._act_pro.setChecked(self._cfg_flag("proactive", True))
        self._act_pro.toggled.connect(lambda on: self._set_cfg_flag("proactive", on))
        # Nov 15: Pop-up style, Speak up with suggestions, Start with Windows and Train voice are only in the main
        # window now (they were in both). The actions still exist (voice commands keep them ticked), just not shown.
        act_settings = QAction("Settings…", menu)        # Nov 15: every setting in one window (Developer mode and
        act_settings.triggered.connect(self._open_settings)   # Experimental live at the bottom of it now)
        self._settings_hooks()
        menu.addAction(self._act_show); menu.addAction(self._act_mute)
        menu.addAction(self._act_dot); menu.addMenu(self._win_menu)
        # Nov 16: performance mode (games get the PC) + sleep (as if he weren't running)
        self._act_perf = QAction("Performance mode", menu)
        self._act_perf.setCheckable(True)
        self._act_perf.triggered.connect(
            lambda on: __import__("power").set_mode("performance" if on else "normal"))
        self._act_sleep = QAction("Sleep", menu)
        self._act_sleep.triggered.connect(
            lambda: __import__("power").set_mode("normal" if __import__("power").asleep() else "sleep"))
        self._act_cowork = QAction("Co-work mode", menu)   # Nov 16: always listening, looks at your screens
        self._act_cowork.setCheckable(True)
        self._act_cowork.triggered.connect(self._cowork_clicked)
        menu.addSeparator(); menu.addAction(self._act_cowork); menu.addAction(self._act_perf); menu.addAction(self._act_sleep)
        act_new = QAction("What's new", menu)              # Nov 20: the What's New card again
        act_new.triggered.connect(lambda: (self._win.show_whats_new(force=True)
                                           if hasattr(self._win, "show_whats_new") else None))
        act_terms = QAction("Terms of use", menu)          # Nov 20: read the terms again (or take the agreement back)
        act_terms.triggered.connect(lambda: __import__("terms").show_view())
        act_bug = QAction("Report a bug", menu)            # Nov 21: what went wrong + (if they say yes) scrubbed bug info
        act_bug.triggered.connect(lambda: __import__("bug_report").show_view())
        menu.addSeparator(); menu.addAction(act_settings); menu.addAction(act_connect); menu.addAction(act_new)
        menu.addAction(act_terms)
        menu.addAction(act_bug)
        menu.addAction(act_unlock)
        menu.addSeparator(); menu.addAction(act_restart); menu.addAction(act_quit)
        self._tray.setContextMenu(menu)
        self._tray_menu = menu
        self._tray.activated.connect(self._on_tray_click)
        self._win.on_state_change = self._on_state
        self._tray.show()

    def _toggle_dev(self, on: bool):
        """Developer mode: shows what's behind the scenes (the "Your Jarvis…" panel). Off: he just tunes himself
        to you quietly."""
        self._set_cfg_flag("developer_mode", on)
        self._act_you.setVisible(on)

    def _unlock_phone(self):
        try:
            import pinpad
            pinpad.unblock()
            self._tray.showMessage("J.A.R.V.I.S.", "Phone control unlocked.")
        except Exception as e:
            print(f"[Phone] unlock: {e}")

    def _on_state(self, state: str):
        if self._heard:
            try:
                self._heard.on_state(state)
            except Exception as e:
                print(f"[UI] heard words: {e}")
        if state == "WAKING":                         # not sure yet: the pop-up stays faint (Nov 23)
            fn = getattr(self._dot, "unsure", None)
            fn() if fn else self._dot.set_state("RECORDING")
            self._last_state = "RECORDING"
            return
        self._dot.set_state(state)
        self._last_state = state
        self._tray.setIcon(self._icon(state))
        self._tray.setToolTip(self._tip(state))
        self._act_mute.setText("Unmute microphone" if state == "MUTED" or self._win._muted else "Mute microphone")

    @staticmethod
    def _dot_enabled() -> bool:
        try:
            return bool(json.loads(API_FILE.read_text(encoding="utf-8")).get("status_dot", True))
        except Exception:
            return True

    @staticmethod
    def _dot_style() -> str:
        """'sphere' (default) or 'reactor' (arc reactor). Old 'ring' / 'classic' settings map onto these."""
        try:
            d = json.loads(API_FILE.read_text(encoding="utf-8"))
        except Exception:
            d = {}
        st = d.get("dot_style")
        return "reactor" if st in ("reactor", "classic") else "sphere"   # (the dot ring + simple dot were retired)

    @staticmethod
    def _window_style() -> str:
        try:
            st = json.loads(API_FILE.read_text(encoding="utf-8")).get("window_style")
        except Exception:
            st = None
        return st if st in ("new", "nov3") else "new"            # (an old "classic" setting = the new window)

    def _set_window_style(self, key: str):
        try:
            data = json.loads(API_FILE.read_text(encoding="utf-8")) if API_FILE.exists() else {}
            data["window_style"] = key
            API_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")
        except Exception as e:
            print(f"[UI] couldn't save window style: {e}")
        for k, a in self._win_acts.items():
            a.setChecked(k == key)
        self._tray.showMessage("J.A.R.V.I.S.", "Window style changes after a restart (tray → Restart Jarvis).",
                               self._icon("LISTENING"), 3000)

    def _sync_dot_style(self):
        # keep the tray's Show/Hide label true to whether the window is actually open
        try:
            self._act_show.setText("Hide HUD" if self._hud_in_front() else "Show HUD")   # (covered = "Show")
        except Exception:
            pass
        want = self._dot_style()
        if want != self._dot_kind():
            self.set_dot_style(want)

    def _dot_kind(self) -> str:
        if isinstance(self._dot, ReactorDot):
            return "reactor"
        return "sphere"

    @staticmethod
    def _make_dot(style):
        if style is True:
            style = "reactor"
        if style in (False, "classic", "old", "simple", "reactor"):
            return ReactorDot()
        try:
            import ui_mk
            return ui_mk.SpherePop()
        except Exception as e:
            print(f"[UI] sphere pop-up unavailable ({e}); using the arc reactor")
            return ReactorDot()

    def set_dot_style(self, style):
        """Switch the pop-up: 'sphere' / 'reactor' (live, remembered). True/False still work."""
        if style is True:
            style = "reactor"
        elif style is False:
            style = "classic"
        style = {"old": "reactor", "simple": "reactor", "classic": "reactor", "fancy": "sphere",
                 "new": "sphere", "ring": "sphere"}.get(style, style)
        if style not in ("sphere", "reactor"):
            style = "sphere"
        old = self._dot
        state, enabled = old.state, old.enabled
        old.hide()
        self._dot = self._make_dot(style)
        self._dot.enabled = enabled
        self._dot.set_state(state)
        old.deleteLater()
        try:
            data = json.loads(API_FILE.read_text(encoding="utf-8")) if API_FILE.exists() else {}
            data["dot_style"] = style
            API_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")
        except Exception as e:
            print(f"[UI] couldn't save dot style: {e}")
        for k, a in getattr(self, "_style_acts", {}).items():
            a.setChecked(k == style)

    @staticmethod
    def _cfg_flag(key: str, default: bool) -> bool:
        try:
            return bool(json.loads(API_FILE.read_text(encoding="utf-8")).get(key, default))
        except Exception:
            return default

    @staticmethod
    def _set_cfg_flag(key: str, value: bool):
        try:
            data = json.loads(API_FILE.read_text(encoding="utf-8")) if API_FILE.exists() else {}
            data[key] = bool(value)
            API_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")
        except Exception as e:
            print(f"[UI] couldn't save {key}: {e}")

    def _toggle_dot(self, enabled: bool):
        self._dot.enabled = enabled
        self._dot.set_state(self._dot.state)
        try:
            data = json.loads(API_FILE.read_text(encoding="utf-8")) if API_FILE.exists() else {}
            data["status_dot"] = bool(enabled)
            API_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")
        except Exception as e:
            print(f"[UI] couldn't save dot setting: {e}")

    def _toggle_boot(self, enabled: bool):
        def work():
            try:
                import startup
                startup.set_start_with_windows(enabled)
            except Exception as e:
                print(f"[UI] start-with-Windows change failed: {e}")
        threading.Thread(target=work, daemon=True).start()
        self._tray.showMessage("J.A.R.V.I.S.", "Will start with Windows." if enabled
                               else "Won't start with Windows anymore.", self._icon("LISTENING"), 2500)

    # Nov 15: the tray icon toggles again, but by what you can SEE: if the window is in front, a click hides it; if
    # it's hidden, minimised or covered by another app, a click brings it to the front. (Clicking the tray makes the
    # taskbar the front window, so "was it in front" comes from the last real window in front before the click.)
    _SHELL = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
              "TopLevelWindowForOverflowXamlIsland", "Xaml_WindowedPopupClass", "Windows.UI.Core.CoreWindow"}

    def _watch_front(self):
        try:
            import ctypes
            u = ctypes.windll.user32
            h = u.GetForegroundWindow()
            if not h:
                return
            buf = ctypes.create_unicode_buffer(256)
            u.GetClassNameW(h, buf, 256)
            cls = buf.value
            if cls in self._SHELL or "QWindowPopup" in cls:
                return
            self._last_fg = int(h)
        except Exception:
            pass

    def _covered(self) -> bool:
        """b367 (owner: clicking the tray "does nothing" after clicking another window): is another app's window over
        the middle of his window right now? The "last window in front" can be stale (a click on the taskbar, the Start
        menu or a popup isn't counted), so a click used to hide a window that was really behind something."""
        try:
            import ctypes
            import os
            from ctypes import wintypes
            u = ctypes.windll.user32
            me = wintypes.HWND(int(self._win.winId()))
            r = wintypes.RECT()
            if not u.GetWindowRect(me, ctypes.byref(r)) or r.right <= r.left or r.bottom <= r.top:
                return False
            cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
            # b368: walk the windows stacked ABOVE his (not a hit-test: his see-through window can be "clicked through")
            get = ctypes.WINFUNCTYPE(wintypes.HWND, wintypes.HWND, wintypes.UINT)(("GetWindow", u))
            h, n = get(me, 3), 0                       # GW_HWNDPREV = the window just above
            while h and n < 600:
                n += 1
                if u.IsWindowVisible(h) and not u.IsIconic(h):
                    ex = u.GetWindowLongW(h, -20) & 0xFFFFFFFF
                    if not ex & (0x20 | 0x08):         # (skip click-through overlays and always-on-top bars / pop-ups)
                        wr = wintypes.RECT()
                        u.GetWindowRect(h, ctypes.byref(wr))
                        if wr.left <= cx < wr.right and wr.top <= cy < wr.bottom:
                            cloaked = wintypes.DWORD()
                            try:
                                ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
                            except Exception:
                                pass
                            pid = wintypes.DWORD()
                            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                            if not cloaked.value and pid.value != os.getpid():
                                return True            # (another app's real window is over his middle)
                h = get(h, 3)
            return False
        except Exception:
            return False

    def _hud_in_front(self) -> bool:
        if not self._win.isVisible() or self._win.isMinimized():
            return False
        if self._covered():                           # b367: behind another window = not in front, a click brings him
            return False
        if self._last_fg is None:                     # (can't tell: go by whether it's the active window)
            return self._win.isActiveWindow()
        try:
            return self._last_fg == int(self._win.winId())
        except Exception:
            return False

    # ── co-work mode (Nov 16) ────────────────────────────────────────────────
    def cowork_changed(self, on: bool, paused: bool = False):
        """Called from any thread (cowork.py listeners): the work happens on the window's thread."""
        self._cowork_bridge.sig.emit(bool(on), bool(paused))

    def _say(self, text: str):
        fn = getattr(self, "on_say", None)
        if fn and text:
            try:
                fn(text)
            except Exception as e:
                print(f"[Co-work] couldn't say it: {e}")

    def _cowork_clicked(self, on: bool):
        import cowork
        r = cowork.start() if on else cowork.stop()
        if r.startswith("NOT"):
            self._act_cowork.setChecked(False)
        self._say(r)

    def _main_screen_rect(self):
        """Jarvis's main screen: the middle one of three, otherwise Windows' main one."""
        try:
            scr = sorted(QApplication.screens(), key=lambda q: q.geometry().x())
            q = scr[len(scr) // 2] if len(scr) >= 3 else QApplication.primaryScreen()
            return q.availableGeometry()
        except Exception:
            return None

    def _apply_cowork(self, on: bool, paused: bool):
        try:
            self._act_cowork.setChecked(on)
        except Exception:
            pass
        pill = self._cowork_pill
        if on:
            if pill is None or not _ours(pill):
                import cowork
                import cowork_pill
                pill = self._cowork_pill = cowork_pill.CoworkPill()
                pill.hold.connect(lambda: self._say(cowork.pause()))
                pill.back.connect(lambda: self._say(cowork.resume()))
                pill.stop.connect(lambda: self._say(cowork.stop()))
            pill.set_paused(paused)
            if not pill.isVisible():
                pill.show_on(self._main_screen_rect())
        elif pill is not None and _ours(pill):
            pill.hide()

    # ── live camera mode (Dec 4) ─────────────────────────────────────────────
    def camera_changed(self, on: bool, paused: bool = False):
        """Called from any thread (live_camera.py listeners): the work happens on the window's thread."""
        self._camera_bridge.sig.emit(bool(on), bool(paused))

    def _apply_camera(self, on: bool, paused: bool):
        pill = self._camera_pill
        if on:
            if pill is None or not _ours(pill):
                import live_camera
                import live_camera_pill
                pill = self._camera_pill = live_camera_pill.CameraPill()
                pill.hold.connect(lambda: self._say(live_camera.pause()))
                pill.back.connect(lambda: self._say(live_camera.resume()))
                pill.stop.connect(lambda: self._say(live_camera.stop()))
            if not pill.isVisible():
                pill.show_on(self._main_screen_rect())
            pill.set_paused(paused)
        elif pill is not None and _ours(pill):
            pill.hide()

    # ── performance / sleep mode (Nov 16) ────────────────────────────────────
    def power_mode(self, mode: str):
        """Called from any thread (power.py listeners): the work happens on the window's thread."""
        self._power_bridge.sig.emit(mode)

    def _apply_power(self, mode: str):
        self._power_now = mode
        quiet = mode in ("performance", "sleep")
        if quiet:
            if self._power_sweep is None:              # (a check every 1.5 s costs next to nothing)
                self._power_sweep = QTimer()
                self._power_sweep.timeout.connect(self._sweep_timers)
            self._power_sweep.start(1500)
            self._sweep_timers()
        else:
            if self._power_sweep is not None:
                self._power_sweep.stop()
            self._restart_timers(lambda w: True)
        if mode == "sleep":                            # every window hidden (put back on waking)
            self._slept_windows = [w for w in self._app.topLevelWidgets()
                                   if _ours(w) and self._real_window(w) and w.isVisible()]
            for w in self._slept_windows:
                w.hide()
            self._sweep_timers()
        elif self._slept_windows:
            for w in self._slept_windows:
                try:
                    if _ours(w):
                        w.show()
                except Exception:
                    pass
            self._slept_windows = []
        card = getattr(self, "_sleep_card_w", None)
        if mode != "sleep" and card is not None and _ours(card):
            card.hide()                                # (woken some other way: the card goes too)
        elif mode == "sleep":
            try:
                if __import__("power")._state.get("why") == "you left it on":   # started up asleep: say so once
                    QTimer.singleShot(1500, lambda: self._asleep_now() and self._show_sleep_card())
            except Exception:
                pass
        st = getattr(self, "_last_state", "LISTENING")
        self._tray.setToolTip(self._tip(st, mode))
        self._act_perf.setChecked(mode == "performance")
        self._act_sleep.setText("Wake Jarvis" if mode == "sleep" else "Sleep")
        self._tray.setIcon(self._icon(st))

    def _tip(self, state: str, mode: str | None = None) -> str:
        if mode is None:
            mode = getattr(self, "_power_now", "normal")
        if mode == "sleep":
            return "J.A.R.V.I.S. — asleep (click to turn sleep mode off)"
        return f"J.A.R.V.I.S. — {state.lower()}" + (" (performance mode)" if mode == "performance" else "")

    @staticmethod
    def _real_window(w) -> bool:
        """A window of his (not a menu, tooltip or drop-down list that Qt also counts as a window)."""
        try:
            t = w.windowType()
            return t not in (Qt.WindowType.Popup, Qt.WindowType.ToolTip) and not isinstance(w, QMenu)
        except Exception:
            return False

    def _sweep_timers(self):
        """Performance / sleep: the animations of windows you can't see stop (they ran 30-60 times a second even
        when hidden). A window you open (the main window, the pop-up after "Jarvis") gets its animation back."""
        asleep = getattr(self, "_power_now", "normal") == "sleep"
        for w in self._app.topLevelWidgets():
            try:
                shown = w.isVisible() and not w.isMinimized() and not asleep
            except RuntimeError:
                continue
            if shown:
                continue
            try:
                for t in w.findChildren(QTimer):
                    if not _ours(t):                   # (Qt's own internal timers: never touched — a C++ object
                        continue                       #  Qt deletes on its own would crash him if restarted later)
                    if t.isActive() and (asleep or t.interval() <= 50) and not t.isSingleShot():
                        t.stop()
                        self._stopped_timers.append((t, w))
            except RuntimeError:
                pass
        self._restart_timers(lambda w: w.isVisible() and not w.isMinimized() and not asleep)

    def _restart_timers(self, ok):
        keep = []
        for t, w in self._stopped_timers:
            try:
                if not _ours(t) or not _ours(w):       # (closed for good since: forget it)
                    continue
                if ok(w):
                    t.start()
                else:
                    keep.append((t, w))
            except RuntimeError:                       # (the window was closed for good)
                pass
        self._stopped_timers = keep

    def _on_tray_click(self, reason):
        # Windows reports the 2nd of two quick clicks as a DOUBLE click, not a click — that one used to only ever
        # open the window, so clicking a few times in a row "stopped working". Every click toggles now.
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            now = time.time()
            if now - getattr(self, "_tray_click_at", 0.0) < 0.12:     # (the same click reported twice)
                return
            self._tray_click_at = now
            self._toggle_hud()                         # (asleep: shows the sleep mode card, doesn't wake him)

    # Nov 16: "sleep mode should be on until you turn it off not until you open him" — opening him while he's asleep
    # shows the sleep mode card (sleep_card.py) with the button that turns it off.
    def _sleep_card(self):
        card = getattr(self, "_sleep_card_w", None)
        if card is None or not _ours(card):
            import sleep_card
            card = self._sleep_card_w = sleep_card.SleepCard()
            card.wake.connect(self._wake_from_card)
        return card

    def _show_sleep_card(self, toggle: bool = False):
        try:
            import power
            card = self._sleep_card()
            if toggle and card.isVisible():
                card.hide()
                return
            anchor = self._win.frameGeometry() if self._win is not None else None
            card.show_near(anchor, power._state.get("since"))
        except Exception as e:
            print(f"[Power] sleep card: {e}")

    def _wake_from_card(self):
        try:
            import power
            power.set_mode("normal", why="sleep mode turned off")
        except Exception as e:
            print(f"[Power] couldn't wake: {e}")
            return
        self._show_hud()                               # (you opened him to use him)

    def _asleep_now(self) -> bool:
        try:
            return __import__("power").asleep()
        except Exception:
            return False

    def _show_hud(self):
        if self._asleep_now():
            self._show_sleep_card()
            return
        if self._win.isMinimized():                   # a minimised window counts as "visible": restore it
            self._win.showNormal()
        self._win.show(); self._win.raise_(); self._win.activateWindow()
        try:                                          # make sure it really comes to the front
            import ctypes
            from ctypes import wintypes
            hwnd = wintypes.HWND(int(self._win.winId()))
            u32 = ctypes.windll.user32
            # b368 (owner: "requires like 3 clicks to open"): over a full-screen game a plain raise + foreground
            # request can lose, so lift him above everything for a moment (top-most, then back to normal) and
            # join the front app's input queue while asking to be the front window.
            flags = 0x0001 | 0x0002 | 0x0040           # SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW
            u32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, flags)    # HWND_TOPMOST
            u32.SetWindowPos(hwnd, wintypes.HWND(-2), 0, 0, 0, 0, flags)    # HWND_NOTOPMOST (stays on top of the rest)
            fg = u32.GetForegroundWindow()
            fg_thread = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            me_thread = ctypes.windll.kernel32.GetCurrentThreadId()
            joined = bool(fg_thread and fg_thread != me_thread and u32.AttachThreadInput(me_thread, fg_thread, True))
            try:
                u32.keybd_event(0x12, 0, 0, 0); u32.keybd_event(0x12, 0, 2, 0)
                u32.BringWindowToTop(hwnd)
                u32.SetForegroundWindow(hwnd)
            finally:
                if joined:
                    u32.AttachThreadInput(me_thread, fg_thread, False)
        except Exception:
            pass
        self._act_show.setText("Hide HUD")
        try:
            self._last_fg = int(self._win.winId())
        except Exception:
            pass

    def _toggle_hud(self):
        if self._asleep_now():
            self._show_sleep_card(toggle=True)
            return
        front = self._hud_in_front()
        try:                                          # b368: what the click saw, so a wrong toggle can be traced
            print(f"[UI] tray click: visible={self._win.isVisible()} minimised={self._win.isMinimized()} "
                  f"covered={self._covered()} last_front_is_him={self._last_fg == int(self._win.winId())} "
                  f"-> {'hide' if front else 'show'}")
        except Exception:
            pass
        if front:
            self._win.hide(); self._act_show.setText("Show HUD")
            self._last_fg = None if self._last_fg == int(self._win.winId()) else self._last_fg
        else:
            self._show_hud()

    def _restart(self):
        cb = getattr(self, "on_restart", None)
        try:
            import system_lock
            if system_lock.armed():
                system_lock.show()
                return
        except Exception:
            pass
        if cb:
            self._tray.hide()
            cb()

    def _quit(self):
        try:
            import system_lock
            if system_lock.armed():                       # can't quit your way out of SYSTEM LOCK
                system_lock.show()
                return
        except Exception:
            pass
        self._win._quitting = True
        self._tray.hide()
        self._app.quit()
        os._exit(0)

    @property
    def muted(self) -> bool:
        return self._win._muted

    @muted.setter
    def muted(self, v: bool):
        if bool(v) != bool(self._win._muted):
            self._win._toggle_mute()

    @property
    def current_file(self) -> str | None:
        return self._win._drop_zone.current_file()

    # The Stop button, "is he busy?" and "Send now" live on the window itself. Before Nov 7 on_stop was set
    # here and never reached the window, so the Stop button did nothing but print "Stopped.".
    @property
    def on_stop(self):
        return getattr(self._win, "on_stop", None)

    @on_stop.setter
    def on_stop(self, cb):
        self._win.on_stop = cb

    @property
    def is_busy(self):
        return getattr(self._win, "is_busy", None)

    @is_busy.setter
    def is_busy(self, cb):
        self._win.is_busy = cb

    @property
    def on_send_now(self):
        return getattr(self._win, "on_send_now", None)

    @on_send_now.setter
    def on_send_now(self, cb):
        self._win.on_send_now = cb

    def unqueue(self, qid):
        """A message typed while he was busy is being handled now: show it as a normal message (any thread)."""
        sig = getattr(self._win, "_unqueue_sig", None)
        if sig is not None:
            sig.emit(int(qid))

    @property
    def on_text_command(self):
        return self._win.on_text_command

    @on_text_command.setter
    def on_text_command(self, cb):
        self._win.on_text_command = cb

    def set_state(self, state: str):
        """"WAKING" = the wake detector fired but "Jarvis" isn't confirmed: listening, with a faint pop-up."""
        self.state = "RECORDING" if state == "WAKING" else state
        self._win._state_sig.emit(state)

    def peek(self):
        """Maybe he heard "Jarvis" — pop the indicator up now (any thread). It fades by itself if it wasn't."""
        try:
            self._peek_bridge.sig.emit()
        except Exception:
            pass

    def _do_incognito(self, on: bool):
        fn = getattr(self._win, "set_incognito_ui", None)
        if fn:
            fn(on)
        else:                                          # (the Nov 3 look: at least the orb goes grey)
            try:
                import ui_mk
                ui_mk.apply_incognito(on)
            except Exception:
                pass
        try:
            self._win._log_sig.emit("SYS: Incognito on. Nothing from here on is remembered." if on else
                                    "SYS: Incognito off. Remembering again.")
        except Exception:
            pass

    def heard(self, text: str):
        """What you've said so far (any thread): shown under the pop-up sphere, then flies into it."""
        try:
            self._heard_bridge.sig.emit(text or "")
        except Exception:
            pass

    def _do_heard(self, text: str):
        if not getattr(self._dot, "enabled", True):
            return
        if self._heard is None:
            try:
                import ui_mk
                self._heard = ui_mk.HeardWords(orb=self._dot)
                self._heard.state = getattr(self, "_last_state", "LISTENING")
            except Exception as e:
                print(f"[UI] heard words unavailable ({e})")
                self._heard = False
                return
        if self._heard:
            self._heard.orb = self._dot                # (the pop-up style can be switched while he runs)
            self._heard.set_text(text)

    def _do_peek(self):
        fn = getattr(self._dot, "peek", None)
        if fn:
            fn()

    def write_log(self, text: str):
        self._win._log_sig.emit(text)

    def present_input(self):
        """Pop the window up with the cursor in the type box (Right Ctrl). New window only."""
        fn = getattr(self._win, "present_input", None)
        if fn:
            fn()

    def start_timer(self, seconds: float, label: str = "", total: float = 0):
        fn = getattr(self._win, "start_timer", None)
        if fn:
            try:
                fn(seconds, label, total)
            except TypeError:                          # (classic window: no progress carry-over)
                fn(seconds, label)

    def ups_alert(self, reason: str, evidence: str = ""):
        fn = getattr(self._win, "ups_alert", None)
        if fn:
            fn(reason, evidence)

    def ask_power(self, question: str, why: str) -> bool:
        """U.P.S. power guard: Allow / Block on the PC (waits for the answer; False if there's no window)."""
        fn = getattr(self._win, "ask_power", None)
        return bool(fn(question, why)) if fn else False

    def clear_timers(self):
        fn = getattr(self._win, "clear_timers", None)
        if fn:
            fn()

    # b373: the window has had these since Nov 30 (timer / stopwatch rings by id; alarm, reminder, list, weather,
    # note and Yes / No cards), but nothing passed them on, so main.py / timers.py / everyday.py skipped them.
    def ring_set(self, d: dict):
        fn = getattr(self._win, "ring_set", None)
        if fn:
            fn(d)
            return
        if d and not d.get("up"):                       # (a window without rings by id: the plain countdown ring)
            left = d.get("paused_left")
            secs = float(left) if left is not None else max(0.0, float(d.get("end") or time.time()) - time.time())
            self.start_timer(secs, d.get("label", ""), float(d.get("total") or 0))

    def ring_remove(self, rid: str):
        fn = getattr(self._win, "ring_remove", None)
        if fn:
            fn(rid)

    def show_card(self, spec: dict, on_action=None):
        fn = getattr(self._win, "show_card", None)
        if fn:
            fn(spec, on_action)

    def hide_card(self, cid: str):
        fn = getattr(self._win, "hide_card", None)
        if fn:
            fn(cid)

    def _tray_note(self, title: str, text: str):
        tray = getattr(self, "_tray", None)
        if tray is not None:
            tray.showMessage(title, text)

    def windows_note(self, title: str, text: str):
        """Nov 24: a short Windows notification (works while his window is closed)."""
        self._note_bridge.sig.emit(title, text)

    def window_open(self) -> bool:
        try:
            return bool(self._win.isVisible() and not self._win.isMinimized())
        except Exception:
            return False

    def slow_note(self, text: str):
        """Nov 24: a short text note by the status line for a few seconds (new window only)."""
        sig = getattr(self._win, "_slownote_sig", None)
        if sig is not None:
            sig.emit(text)

    def activity(self, text: str):
        """One line for the window's "What I'm doing" panel (new window only)."""
        sig = getattr(self._win, "_act_sig", None)
        if sig is not None:
            sig.emit(text)

    def wait_for_api_key(self):
        """main.py waits here on first start until the key card has been filled in."""
        while not getattr(self._win, "_ready", False):
            time.sleep(0.1)

    def stop_speaking(self):
        if not self.muted:
            self.set_state("LISTENING")