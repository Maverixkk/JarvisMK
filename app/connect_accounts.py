import json
import shutil
import sys
import threading
import webbrowser
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal, QObject
from PyQt6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QMenu, QPlainTextEdit, QPushButton, QCheckBox, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import keyvault
keyvault.install()
CFG = BASE / "config" / "api_keys.json"
REGIONS = [("Western America (most US accounts)", "us"), ("Eastern America", "us-e"), ("Central Europe", "eu"),
           ("Western Europe", "eu-w"), ("India", "in"), ("China", "cn")]

STYLE = """
QWidget { background: #0b0f14; color: #e6edf3; font-family: 'Segoe UI'; font-size: 13px; }
QFrame#card { background: #111821; border: 1px solid #1f2a36; border-radius: 10px; }
QLabel { background: transparent; }
QLabel#h { font-size: 16px; font-weight: 600; color: #7dd3fc; }
QLabel#title { font-size: 20px; font-weight: 700; color: #e6edf3; }
QLabel#help { color: #8b98a5; }
QLabel#status { color: #8b98a5; }
QLineEdit, QComboBox, QPlainTextEdit { background: #0b0f14; border: 1px solid #2a3846; border-radius: 6px; padding: 6px 8px; }
QLineEdit:focus { border-color: #38bdf8; }
QPushButton { background: #1f2a36; border: 1px solid #2f3e4e; border-radius: 6px; padding: 6px 12px; }
QPushButton:hover { background: #26384a; }
QPushButton#primary { background: #0ea5e9; border: none; color: #04121c; font-weight: 600; }
QCheckBox { background: transparent; spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #2f3e4e; border-radius: 4px; background: #0b0f14; }
QCheckBox::indicator:checked { background: #0ea5e9; border-color: #0ea5e9; }
QPushButton#link { background: transparent; border: none; color: #38bdf8; text-align: left; padding: 0; }
QFrame#keylist { background: #0b0f14; border: 1px solid #1f2a36; border-radius: 8px; }
QFrame#keyrow { background: transparent; border: none; border-bottom: 1px solid #1f2a36; }
QFrame#keyrow[last="true"] { border-bottom: none; }
QPushButton#icon { background: transparent; border: none; color: #8b98a5; padding: 0; font-size: 13px; }
QPushButton#icon:hover { color: #e6edf3; }
QPushButton#icon:disabled { color: #223040; }
QLabel#badge { background: #4fd1ff; color: #04121c; border-radius: 4px; padding: 1px 7px; font-size: 11px; font-weight: 600; }
QLabel#faint { color: #56616d; }
QMenu { background: #111821; border: 1px solid #1f2a36; padding: 4px; }
QMenu::item { padding: 6px 14px; border-radius: 4px; }
QMenu::item:selected { background: #1f2a36; }
"""

STYLE_NEW = """
QWidget { background: #161615; color: #e9e7e2; font-family: 'Segoe UI'; font-size: 13px; }
QFrame#card { background: #1f1f1d; border: 1px solid #2e2e2b; border-radius: 10px; }
QLabel { background: transparent; }
QLabel#h { font-size: 15px; font-weight: 600; color: #e9e7e2; }
QLabel#title { font-size: 20px; font-weight: 600; color: #e9e7e2; }
QLabel#help { color: #a3a098; }
QLabel#status { color: #a3a098; }
QLineEdit, QComboBox, QPlainTextEdit { background: #161615; border: 1px solid #3a3a36; border-radius: 6px; padding: 6px 8px; }
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #6a98d6; }
QComboBox QAbstractItemView { background: #1f1f1d; border: 1px solid #3a3a36; selection-background-color: #282826; }
QPushButton { background: #282826; border: 1px solid #3a3a36; border-radius: 6px; padding: 6px 12px; }
QPushButton:hover { border-color: #6f6d67; }
QPushButton#primary { background: #6a98d6; border: none; color: #161615; font-weight: 600; }
QCheckBox { background: transparent; spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #6f6d67; border-radius: 4px; background: #161615; }
QCheckBox::indicator:checked { background: #6a98d6; border-color: #6a98d6; }
QPushButton#link { background: transparent; border: none; color: #6a98d6; text-align: left; padding: 0; }
QFrame#keylist { background: #161615; border: 1px solid #2e2e2b; border-radius: 8px; }
QFrame#keyrow { background: transparent; border: none; border-bottom: 1px solid #2e2e2b; }
QFrame#keyrow[last="true"] { border-bottom: none; }
QPushButton#icon { background: transparent; border: none; color: #a3a098; padding: 0; font-size: 13px; }
QPushButton#icon:hover { color: #e9e7e2; }
QPushButton#icon:disabled { color: #3a3a36; }
QLabel#badge { background: #6a98d6; color: #161615; border-radius: 4px; padding: 1px 7px; font-size: 11px; font-weight: 600; }
QLabel#faint { color: #6f6d67; }
QMenu { background: #1f1f1d; border: 1px solid #3a3a36; padding: 4px; }
QMenu::item { padding: 6px 14px; border-radius: 4px; }
QMenu::item:selected { background: #282826; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #3a3a36; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""
try:
    import theme as _theme
    _C = _theme.colors()
    if _theme.is_new():
        STYLE = STYLE_NEW
except Exception:
    _C = {"ok": "#4ade80", "bad": "#f87171", "dim": "#8b98a5"}
OK, BAD, MUTED = _C["ok"], _C["bad"], _C["dim"]


def load():
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def forget(*keys):
    data = load()
    for k in keys:
        data.pop(k, None)
    CFG.write_text(json.dumps(data, indent=4), encoding="utf-8")


def save_flag(key: str, value: bool):
    data = load()
    data[key] = bool(value)
    CFG.write_text(json.dumps(data, indent=4), encoding="utf-8")


def save(updates: dict):
    data = load()
    for k, v in updates.items():
        if v in ("", None):
            continue
        data[k] = v
    CFG.write_text(json.dumps(data, indent=4), encoding="utf-8")


class Bus(QObject):
    status = pyqtSignal(object, str, str)
    lights = pyqtSignal()
    call = pyqtSignal(object)


class Window(QWidget):
    def __init__(self, embedded: bool = False):
        super().__init__()
        self.embedded = embedded
        self.setWindowTitle("Jarvis — Connect accounts")
        self.framed = False
        if embedded:
            self.setObjectName("accounts")
            self.setStyleSheet(STYLE)
        try:
            import framed
            if _theme.is_new() and not embedded:
                outer0 = framed.wrap(self, "Connect accounts", {"bg": "#161615", "line": "#2e2e2b",
                                     "text": "#e9e7e2", "faint": "#6f6d67", "surf": "#1f1f1d"}, closable=False)
                framed.fit(self, 620, 760)
                self.framed = True
        except Exception as e:
            print(f"[Accounts] plain window: {e}")
        if not self.framed and not embedded:
            self.resize(620, 760)
        self.bus = Bus()
        self.bus.status.connect(lambda lbl, txt, col: (lbl.setText(txt), lbl.setStyleSheet(f"color:{col}")))
        self.bus.call.connect(lambda fn: fn())
        self.bus.lights.connect(lambda: self._sh_refresh())
        cfg = load()
        outer = outer0 if self.framed else QVBoxLayout(self)
        if self.framed:
            outer.setContentsMargins(10, 0, 10, 0)
        elif embedded:
            outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        try:
            import motion
            motion.elastic(scroll)
            if not embedded:
                motion.spring_in(self)
        except Exception as e:
            print(f"[Accounts] motion: {e}")
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setSpacing(14)
        t = QLabel("Connect accounts")
        t.setObjectName("title")
        if not self.framed and not embedded:
            lay.addWidget(t)
        sub = QLabel("Keys are saved only on this PC. Leave a field empty to keep what's already saved.")
        sub.setObjectName("help")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        lay.addWidget(self._ai_keys_card(cfg))
        try:
            lay.addWidget(self._local_ai_card())
        except Exception as e:
            print(f"[Accounts] local AI: {e}")

        lay.addWidget(self._smart_home_card(cfg))

        self.g_status = self._status()
        gc = BASE / "config" / "google_credentials.json"
        gt = BASE / "config" / "google_token.json"
        self.g_status.setText("Signed in ✓" if gt.exists() else ("Credentials file added — now sign in" if gc.exists()
                                                                   else "Not connected"))
        g_file = QPushButton("Choose credentials file…")
        g_file.clicked.connect(self.pick_google)
        g_sign = QPushButton("Sign in to Google")
        g_sign.setObjectName("primary")
        g_sign.clicked.connect(self.sign_google)
        lay.addWidget(self._card(
            "Google (Calendar + Gmail)",
            "On console.cloud.google.com: new project → enable 'Google Calendar API' AND 'Gmail API' → OAuth consent screen "
            "(External, add yourself as a test user, then Publish app) → Credentials → Create OAuth client ID → "
            "Desktop app → Download JSON. Choose that file here, then sign in.",
            [("", g_file)], self.g_status, ("Sign in", self.sign_google),
            link=("Open Google Cloud credentials", "https://console.cloud.google.com/apis/credentials"),
            buttons=[g_sign]))

        self.sp_id = self._secret(cfg.get("spotify_client_id"), hide=False)
        self.sp_secret = self._secret(cfg.get("spotify_client_secret"))
        self.sp_status = self._status()
        if cfg.get("spotify_client_id") and cfg.get("spotify_client_secret"):
            self.sp_status.setText("Saved ✓ — the first time you play something, click Agree in the browser tab.")
        lay.addWidget(self._card(
            "Spotify (optional — without it, music plays on YouTube Music)",
            "On developer.spotify.com/dashboard: Create app → any name and description → Redirect URI: "
            "http://127.0.0.1:8888/callback (click Add) → tick 'Web API' → Save. Open the app's Settings and copy the "
            "Client ID and Client secret here, then press Save. The first time you ask for music, a browser tab asks "
            "you to Agree. Controlling playback needs Spotify Premium.",
            [("Client ID", self.sp_id), ("Client secret", self.sp_secret)], self.sp_status, ("Save", self.save_spotify),
            link=("Open the Spotify developer dashboard", "https://developer.spotify.com/dashboard")))

        self.steam = self._secret(cfg.get("steam_api_key"))
        self.steam_status = self._status()
        lay.addWidget(self._card(
            "Steam (optional)",
            "Launching your installed games already works. A free Web API key adds friends online and installing "
            "games you own: steamcommunity.com/dev/apikey (any domain name, e.g. localhost).",
            [("Web API key", self.steam)], self.steam_status, ("Test", self.test_steam),
            link=("Get a Steam Web API key", "https://steamcommunity.com/dev/apikey")))

        self.ytm_box = QPlainTextEdit()
        self.ytm_box.setPlaceholderText("Paste the copied cURL (or request headers) here")
        self.ytm_box.setFixedHeight(64)
        self.ytm_status = self._status()
        self.ytm_status.setText("Signed in ✓" if (BASE / "config" / "ytmusic_auth.json").exists() else "Not signed in")
        ytm_in = QPushButton("Sign in")
        ytm_in.setObjectName("primary")
        ytm_in.clicked.connect(self.sign_ytmusic)
        ytm_out = QPushButton("Sign out")
        ytm_out.clicked.connect(self.sign_out_ytmusic)
        lay.addWidget(self._card(
            "YouTube Music (optional)",
            "Playing already works. This adds your playlists, likes and library. On music.youtube.com, signed in: "
            "F12 (or right-click → Inspect) → Network → type browse in the filter → click Library on the page → "
            "right-click a browse line → Copy → Copy as cURL (bash) → paste below. Stays on this PC. Pear Desktop / "
            "YouTube Music Desktop App ask \"Allow Jarvis?\" once: click Allow.",
            [("", self.ytm_box)], self.ytm_status, ("Sign in", self.sign_ytmusic),
            link=("Open YouTube Music", "https://music.youtube.com/"), buttons=[ytm_out, ytm_in]))

        lay.addWidget(self._school_card(cfg))

        self.dc_confirm = QCheckBox("Read the message back to me and wait for a yes before sending")
        self.dc_confirm.setChecked(cfg.get("discord_confirm_send", True) is not False)
        self.dc_confirm.toggled.connect(lambda on: save_flag("discord_confirm_send", bool(on)))
        dc_msg = QFrame()
        dc_msg.setObjectName("card")
        v = QVBoxLayout(dc_msg)
        h = QLabel("Discord messages (sent as you)")
        h.setObjectName("h")
        v.addWidget(h)
        hl = QLabel("Nothing to link — Jarvis sends through the Discord app on this PC. \"Reply with …\" or "
                    "\"tell him …\" goes to whoever last DMed you. With the box unticked he sends straight away and "
                    "then tells you what he sent.")
        hl.setObjectName("help")
        hl.setWordWrap(True)
        v.addWidget(hl)
        v.addWidget(self.dc_confirm)
        lay.addWidget(dc_msg)

        self.dc_token = self._secret(cfg.get("discord_bot_token"))
        self.dc_owner = QLineEdit()
        self.dc_owner.setText(str(cfg.get("discord_owner_id") or ""))
        self.dc_owner.setPlaceholderText("e.g. 123456789012345678")
        self.dc_status = self._status()
        if cfg.get("discord_bot_token") and cfg.get("discord_owner_id"):
            self.dc_status.setText(f"Linked ✓ ({cfg.get('discord_bot_name') or 'your bot'})")
        dc_invite = QPushButton("Add bot to a server")
        dc_invite.clicked.connect(self.invite_discord)
        dc_test = QPushButton("Link")
        dc_test.setObjectName("primary")
        dc_test.clicked.connect(self.test_discord)
        self.dc_pin = QLineEdit()
        self.dc_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.dc_pin.setMaxLength(4)
        try:
            import pinpad
            self.dc_pin.setPlaceholderText("set ✓ (type to change)" if pinpad.has_pin() else "4 digits")
        except Exception:
            self.dc_pin.setPlaceholderText("4 digits")
        dc_pin_btn = QPushButton("Set PIN")
        dc_pin_btn.clicked.connect(self.set_phone_pin)
        lay.addWidget(self._card(
            "Phone (Discord DMs)",
            "DM Jarvis from your phone and he does it on this PC. 1) Open the Developer Portal → New Application "
            "(name it Jarvis) → Bot → Reset Token → copy it here. 2) Click 'Add bot to a server' and pick a server "
            "you're in (make one if needed — it only needs to share a server with you). 3) Discord Settings → "
            "Advanced → turn on Developer Mode, then right-click your own name → Copy User ID → paste it here. "
            "4) Click Link — the bot will DM you. He only ever answers YOUR account.",
            [("Bot token", self.dc_token), ("Your user ID", self.dc_owner),
             ("Security PIN", self.dc_pin)], self.dc_status, None,
            link=("Open the Discord Developer Portal", "https://discord.com/developers/applications"),
            buttons=[dc_invite, dc_test, dc_pin_btn]))

        lay.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        if embedded:
            return
        row = QHBoxLayout()
        row.addStretch(1)
        done = QPushButton("Save and close")
        done.setObjectName("primary")
        done.clicked.connect(self.save_close)
        row.addWidget(done)
        outer.addLayout(row)

    def _smart_home_card(self, cfg):
        from actions import smart_home as sh
        card = QFrame()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        h = QLabel("Smart lights & plugs")
        h.setObjectName("h")
        v.addWidget(h)
        self.sh_summary = QLabel("")
        self.sh_summary.setObjectName("help")
        self.sh_summary.setWordWrap(True)
        v.addWidget(self.sh_summary)
        pick = QHBoxLayout()
        pick.addWidget(QLabel("Your brand"))
        self.sh_brand = QComboBox()
        pick.addWidget(self.sh_brand, 1)
        v.addLayout(pick)
        self.sh_pages = QStackedWidget()
        self.sh_pages.setObjectName("shstack")
        self.sh_pages.setStyleSheet("QStackedWidget#shstack { background: transparent; }")
        v.addWidget(self.sh_pages)

        self.govee = self._secret(cfg.get("govee_api_key"))
        self.govee_status = self._status()
        self._sh_page("govee", "Govee",
                      "In the Govee Home app: Profile → ⚙ Settings → Apply for API Key. Govee emails the key to you.",
                      [("API key", self.govee)], self.govee_status, [("Test", self.test_govee)], ("govee_api_key",))
        self.tuya_id = self._secret(cfg.get("tuya_access_id"), hide=False)
        self.tuya_secret = self._secret(cfg.get("tuya_access_secret"))
        self.tuya_region = QComboBox()
        for label, code in REGIONS:
            self.tuya_region.addItem(label, code)
        i = max(0, self.tuya_region.findData(cfg.get("tuya_region") or "us"))
        self.tuya_region.setCurrentIndex(i)
        self.tuya_status = self._status()
        self._sh_page("tuya", "Smart Life / Tuya",
                      "On iot.tuya.com (free account): Cloud → Create Cloud Project (Smart Home, your region) → "
                      "Devices → Link App Account → scan the QR code with the Smart Life (or Tuya) app. Then copy "
                      "the Access ID and Access Secret from the project's Overview.",
                      [("Access ID", self.tuya_id), ("Access Secret", self.tuya_secret), ("Region", self.tuya_region)],
                      self.tuya_status, [("Test", self.test_tuya)],
                      ("tuya_access_id", "tuya_access_secret", "tuya_region"),
                      link=("Open the Tuya developer site", "https://iot.tuya.com"))
        self.hue_ip = QLineEdit()
        self.hue_ip.setPlaceholderText(cfg.get("hue_bridge_ip") or "leave empty to find it automatically")
        self.hue_status = self._status()
        self._sh_page("hue", "Philips Hue",
                      "This PC must be on the same network as the Hue Bridge. Press the round button on top of the "
                      "bridge, then click Connect within 30 seconds.",
                      [("Bridge IP (optional)", self.hue_ip)], self.hue_status, [("Connect", self.connect_hue)],
                      ("hue_bridge_ip", "hue_username"))
        self.lifx = self._secret(cfg.get("lifx_token"))
        self.lifx_status = self._status()
        self._sh_page("lifx", "LIFX",
                      "Sign in at cloud.lifx.com → your email (top right) → Settings → Personal access tokens → "
                      "Generate New Token → copy it here.",
                      [("Token", self.lifx)], self.lifx_status, [("Test", self.test_lifx)], ("lifx_token",),
                      link=("Open LIFX cloud settings", "https://cloud.lifx.com/settings"))
        self.kasa_user = self._secret(cfg.get("kasa_username"), hide=False)
        self.kasa_pass = self._secret(cfg.get("kasa_password"))
        self.kasa_status = self._status()
        self._sh_page("kasa", "TP-Link Kasa / Tapo",
                      "This PC must be on the same network as the plugs / bulbs. Older Kasa devices need nothing — "
                      "just click Find. Newer Kasa and all Tapo devices need your TP-Link account email and "
                      "password (saved only on this PC). The first time, Jarvis adds a small extra part (~30 s).",
                      [("TP-Link email (optional)", self.kasa_user), ("Password (optional)", self.kasa_pass)],
                      self.kasa_status, [("Find devices", self.test_kasa)],
                      ("kasa_enabled", "kasa_username", "kasa_password"))
        self.sh_brand.currentIndexChanged.connect(self._sh_show)
        on = sh.brands(cfg)
        if on:
            self.sh_brand.setCurrentIndex(list(self._sh_keys).index(on[0]))
        self._sh_show(self.sh_brand.currentIndex())
        self._sh_refresh()
        return card

    def _sh_show(self, i):
        from PyQt6.QtWidgets import QSizePolicy
        self.sh_pages.setCurrentIndex(i)
        for j in range(self.sh_pages.count()):
            self.sh_pages.widget(j).setSizePolicy(QSizePolicy.Policy.Preferred,
                                                  QSizePolicy.Policy.Preferred if j == i else QSizePolicy.Policy.Ignored)
        self.sh_pages.setFixedHeight(self.sh_pages.widget(i).sizeHint().height())

    def _sh_page(self, key, name, help_text, fields, status, actions, keys, link=None):
        if not hasattr(self, "_sh_keys"):
            self._sh_keys = []
        self._sh_keys.append(key)
        self.sh_brand.addItem(name, key)
        page = QWidget()
        page.setObjectName("shpage")
        page.setStyleSheet("QWidget#shpage { background: transparent; }")
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 6, 0, 0)
        hl = QLabel(help_text)
        hl.setObjectName("help")
        hl.setWordWrap(True)
        v.addWidget(hl)
        if link:
            b = QPushButton(link[0] + " ↗")
            b.setObjectName("link")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, u=link[1]: webbrowser.open(u))
            v.addWidget(b)
        grid = QGridLayout()
        for i, (label, w) in enumerate(fields):
            grid.addWidget(QLabel(label), i, 0)
            grid.addWidget(w, i, 1)
        v.addLayout(grid)
        row = QHBoxLayout()
        row.addWidget(status, 1)
        for text, fn in actions:
            btn = QPushButton(text)
            btn.clicked.connect(fn)
            row.addWidget(btn)
        off = QPushButton("Disconnect")
        off.clicked.connect(lambda _, k=keys, s=status, n=name: self._sh_forget(k, s, n))
        row.addWidget(off)
        v.addLayout(row)
        self.sh_pages.addWidget(page)

    def _sh_forget(self, keys, status, name):
        forget(*keys)
        self._clear_device_cache()
        status.setText(f"{name} disconnected.")
        status.setStyleSheet(f"color:{MUTED}")
        self._sh_refresh()

    def _sh_refresh(self):
        from actions import smart_home as sh
        on = sh.brands(load())
        self.sh_summary.setText("Connected: " + ", ".join(sh.BRANDS[b] for b in on) + ". Pick another brand to add it."
                                if on else "Pick your brand and follow its steps. You can connect more than one.")

    def _clear_device_cache(self):
        try:
            (BASE / "config" / "smart_home_devices.json").unlink()
        except FileNotFoundError:
            pass

    def _school_card(self, cfg):
        import school_feed
        card = QFrame()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        h = QLabel("School")
        h.setObjectName("h")
        v.addWidget(h)
        intro = QLabel("Jarvis reads your assignments' due dates from your school app's calendar link, and reminds "
                       "you without you telling him. It can't see what you've handed in (say \"I finished it\").")
        intro.setObjectName("help")
        intro.setWordWrap(True)
        v.addWidget(intro)
        pick = QHBoxLayout()
        pick.addWidget(QLabel("Your school app"))
        self.school_app = QComboBox()
        for key, name, _ in school_feed.PLATFORMS:
            self.school_app.addItem(name, key)
        i = self.school_app.findData(cfg.get("school_platform") or "")
        self.school_app.setCurrentIndex(max(0, i))
        pick.addWidget(self.school_app, 1)
        v.addLayout(pick)
        self.school_help = QLabel("")
        self.school_help.setObjectName("help")
        self.school_help.setWordWrap(True)
        v.addWidget(self.school_help)
        self.school_links = QPlainTextEdit()
        self.school_links.setFixedHeight(64)
        n = len(school_feed.urls(cfg))
        self.school_links.setPlaceholderText(f"saved ✓ ({n} link{'s' if n != 1 else ''}) — paste here to replace" if n
                                             else "Paste the calendar link here (one per line if you have several)")
        v.addWidget(self.school_links)
        row = QHBoxLayout()
        self.school_status = self._status()
        if n:
            self.school_status.setText(f"Connected ✓ ({school_feed.platform_name(cfg)})")
        row.addWidget(self.school_status, 1)
        test = QPushButton("Test")
        test.setObjectName("primary")
        test.clicked.connect(self.test_school)
        row.addWidget(test)
        off = QPushButton("Disconnect")
        off.clicked.connect(self.forget_school)
        row.addWidget(off)
        v.addLayout(row)

        self.grades_box = self._grades_box(cfg)
        v.addWidget(self.grades_box)

        def show_help(_=None):
            self.school_help.setText(school_feed.PLATFORMS[self.school_app.currentIndex()][2])
            self.grades_box.setVisible(self.school_app.currentData() == "schoology")
        self.school_app.currentIndexChanged.connect(show_help)
        show_help()
        return card

    def _grades_box(self, cfg):
        import grades
        box = QWidget()
        box.setObjectName("gradesbox")
        box.setStyleSheet("QWidget#gradesbox { background: transparent; }")
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 10, 0, 0)
        h = QLabel("Grades")
        h.setObjectName("h")
        v.addWidget(h)
        help_ = QLabel("He can congratulate you on good grades, and tell you your grades when you ask. Go to your "
                       "school's Schoology address with /api on the end, and copy the key and the secret. If that page "
                       "doesn't work, your school doesn't allow it. He can only look, and can't change anything.")
        help_.setObjectName("help")
        help_.setWordWrap(True)
        v.addWidget(help_)
        k, s = grades.keys(cfg)
        self.sgy_key, self.sgy_secret = self._secret(k), self._secret(s)
        grid = QGridLayout()
        for i, (label, w) in enumerate((("Key", self.sgy_key), ("Secret", self.sgy_secret))):
            grid.addWidget(QLabel(label), i, 0)
            grid.addWidget(w, i, 1)
        v.addLayout(grid)
        self.grade_cheers = QCheckBox("Congratulate me on good grades")
        self.grade_cheers.setChecked(grades.cheers_on(cfg))
        self.grade_cheers.toggled.connect(lambda on: save_flag("grade_cheers", on))
        v.addWidget(self.grade_cheers)
        row = QHBoxLayout()
        self.grades_status = self._status()
        if k and s:
            self.grades_status.setText("Connected ✓")
        row.addWidget(self.grades_status, 1)
        test = QPushButton("Test")
        test.clicked.connect(self.test_grades)
        row.addWidget(test)
        off = QPushButton("Disconnect")
        off.clicked.connect(self.forget_grades)
        row.addWidget(off)
        v.addLayout(row)
        return box

    def test_grades(self):
        import grades
        saved = grades.keys(load())
        who = (self.sgy_key.text().strip() or saved[0], self.sgy_secret.text().strip() or saved[1])

        def go():
            said = grades.test(who)
            save({"schoology_key": who[0], "schoology_secret": who[1]})
            grades.refresh(0)
            return said
        self._bg(self.grades_status, go)

    def forget_grades(self):
        import grades
        forget("schoology_key", "schoology_secret")
        grades.CACHE.unlink(missing_ok=True)
        for w in (self.sgy_key, self.sgy_secret):
            w.clear()
            w.setPlaceholderText("")
        self.grades_status.setText("Grades disconnected.")
        self.grades_status.setStyleSheet(f"color:{MUTED}")

    def _save_school(self) -> list:
        import school_feed
        links = school_feed.split_links(self.school_links.toPlainText())
        if links:
            data = load()
            data["school_calendar_urls"] = links
            data["school_platform"] = self.school_app.currentData()
            CFG.write_text(json.dumps(data, indent=4), encoding="utf-8")
        elif school_feed.urls():
            save({"school_platform": self.school_app.currentData()})
        return links

    def test_school(self):
        import school_feed
        if self.school_links.toPlainText().strip() and not school_feed.split_links(self.school_links.toPlainText()):
            self.school_status.setText("✗ That isn't a link — it should start with https:// or webcal://")
            self.school_status.setStyleSheet(f"color:{BAD}")
            return
        links = self._save_school() or school_feed.urls()

        def go():
            r = school_feed.test(links)
            school_feed.refresh(force=True)
            return r
        self._bg(self.school_status, go)

    def forget_school(self):
        forget("school_calendar_urls", "school_platform")
        try:
            (BASE / "config" / "school_cache.json").unlink()
        except FileNotFoundError:
            pass
        self.school_links.clear()
        self.school_links.setPlaceholderText("Paste the calendar link here (one per line if you have several)")
        self.school_status.setText("School app disconnected.")
        self.school_status.setStyleSheet(f"color:{MUTED}")

    def _ai_keys_card(self, cfg):
        import ai_providers as ap
        self._ap = ap
        card = QFrame()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        v.setSpacing(10)
        h = QLabel("AI keys")
        h.setObjectName("h")
        v.addWidget(h)
        hl = QLabel("He uses the top key. If it stops working, he moves to the next one down.")
        hl.setObjectName("help")
        hl.setWordWrap(True)
        v.addWidget(hl)
        box = QFrame()
        box.setObjectName("keylist")
        self.ai_list = QVBoxLayout(box)
        self.ai_list.setContentsMargins(0, 0, 0, 0)
        self.ai_list.setSpacing(0)
        v.addWidget(box)
        add_row = QHBoxLayout()
        self.ai_key = self._secret("")
        self.ai_key.setPlaceholderText("Paste a new key")
        add = QPushButton("Add")
        add.setObjectName("primary")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add_row.addWidget(self.ai_key, 1)
        add_row.addWidget(add)
        v.addLayout(add_row)
        self.ai_whose = QWidget()
        wl = QHBoxLayout(self.ai_whose)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.addWidget(QLabel("Whose key is it?"))
        self.ai_pick = QComboBox()
        az = sorted(ap.ORDER, key=lambda k: ap.PROVIDERS[k]["name"].lower())
        for p in az:
            self.ai_pick.addItem(ap.PROVIDERS[p]["name"], p)
        wl.addWidget(self.ai_pick, 1)
        self.ai_whose.hide()
        v.addWidget(self.ai_whose)
        row = QHBoxLayout()
        self.ai_status = self._status()
        row.addWidget(self.ai_status, 1)
        get = QPushButton("Get a key ↗")
        get.setObjectName("link")
        get.setCursor(Qt.CursorShape.PointingHandCursor)
        menu = QMenu(get)
        for p in az:
            menu.addAction(ap.PROVIDERS[p]["name"], lambda u=ap.PROVIDERS[p]["get"]: webbrowser.open(u))
        get.clicked.connect(lambda: menu.exec(get.mapToGlobal(get.rect().bottomLeft())))
        row.addWidget(get, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(row)
        self.ai_key.textChanged.connect(self._ai_guess)
        self.ai_key.returnPressed.connect(self.test_ai)
        add.clicked.connect(self.test_ai)
        self._ai_rows()
        self._ai_check_saved()
        return card

    _free_checked: set = set()

    def _ai_check_saved(self):
        ap = self._ap
        todo = [n for n in ap.order(load()) if ap.provider_of(n) in ("groq", "openrouter")
                and n not in Window._free_checked]
        if not todo:
            return

        def run():
            for n in todo:
                Window._free_checked.add(n)
                try:
                    ap.check_free(n)
                except Exception:
                    pass
            try:
                self.bus.call.emit(self._ai_rows)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def _ai_guess(self, text):
        text = (text or "").strip()
        p = self._ap.detect(text) if text else None
        if p:
            i = self.ai_pick.findData(p)
            if i >= 0:
                self.ai_pick.setCurrentIndex(i)
            self.ai_whose.hide()
            self.ai_status.setText(f"Looks like a {self._ap.PROVIDERS[p]['name']} key.")
            self.ai_status.setStyleSheet(f"color:{MUTED}")
        else:
            self.ai_whose.setVisible(len(text) >= 12)
            if self.ai_status.text().startswith("Looks like"):
                self.ai_status.setText("")

    def _ai_rows(self):
        ap = self._ap
        while self.ai_list.count():
            it = self.ai_list.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        data = load()
        names = ap.order(data)
        if not names:
            e = QLabel("No AI keys yet. Paste one below.")
            e.setObjectName("help")
            e.setContentsMargins(12, 10, 12, 10)
            self.ai_list.addWidget(e)
            return
        switching = ap.failover_on(data) or len(names) < 2
        down = getattr(ap, "_down", {}) or {}
        try:
            free = ap.free_keys()
        except Exception:
            free = {}
        import time as _t
        for i, n in enumerate(names):
            r = QFrame()
            r.setObjectName("keyrow")
            r.setProperty("last", i == len(names) - 1)
            hb = QHBoxLayout(r)
            hb.setContentsMargins(12, 7, 6, 7)
            hb.setSpacing(10)
            num = QLabel(str(i + 1))
            num.setObjectName("faint")
            num.setFixedWidth(12)
            hb.addWidget(num)
            p = ap.provider_of(n) or ""
            hb.addWidget(QLabel(ap.label(n).split(" (")[0]))
            val = str(data.get(n, "") or "")
            if val and not val.startswith("dpapi:") and len(val) > 8:
                tail = QLabel("•••• " + val[-4:])
                tail.setObjectName("faint")
                hb.addWidget(tail)
            hb.addStretch(1)
            if n in free:
                fr = QLabel("Free key")
                fr.setStyleSheet(f"color:{BAD}")
                fr.setToolTip(free[n])
                hb.addWidget(fr)
            d = down.get(n)
            if d and d[0] > _t.time():
                st = QLabel("Not working right now")
                st.setStyleSheet(f"color:{BAD}")
                st.setToolTip(d[1])
            elif i == 0:
                st = QLabel("Main")
                st.setObjectName("badge")
            else:
                st = QLabel("Backup" if switching else "Not used: switching is off")
                st.setObjectName("faint")
            hb.addWidget(st)
            for txt, dd, tip in (("↑", -1, "Move up"), ("↓", 1, "Move down")):
                b = QPushButton(txt)
                b.setObjectName("icon")
                b.setFixedSize(24, 24)
                b.setToolTip(tip)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setEnabled(0 <= i + dd < len(names))
                b.clicked.connect(lambda _, n=n, dd=dd: self._ai_move(n, dd))
                hb.addWidget(b)
            rm = QPushButton("✕")
            rm.setObjectName("icon")
            rm.setFixedSize(24, 24)
            rm.setToolTip("Remove this key")
            rm.setCursor(Qt.CursorShape.PointingHandCursor)
            rm.clicked.connect(lambda _, n=n: self._ai_remove(n))
            hb.addWidget(rm)
            self.ai_list.addWidget(r)

    def _ai_move(self, name, d):
        names = self._ap.order(load())
        i = names.index(name)
        j = i + d
        if 0 <= j < len(names):
            names[i], names[j] = names[j], names[i]
            save({"ai_fallback_order": names})
        self._ai_rows()

    def _ai_remove(self, name):
        names = self._ap.order(load())
        val = str(load().get(name, "") or "")
        end = f" ending {val[-4:]}" if len(val) > 8 and not val.startswith("dpapi:") else ""
        forget(name)
        save({"ai_fallback_order": [n for n in names if n != name]})
        self.ai_status.setText(f"Removed the {self._ap.label(name).split(' (')[0]} key{end}.")
        self.ai_status.setStyleSheet(f"color:{MUTED}")
        if not self._ap.order(load()):
            try:
                import no_ai
                no_ai.set_on(True)
            except Exception as e:
                print(f"[Connect] keyless: {e}")
            self.ai_status.setText(f"Removed the {self._ap.label(name).split(' (')[0]} key{end}. No keys left, so "
                                   "Keyless mode is on: his instant commands still work.")
        self._ai_rows()

    def _save_ai_key(self):
        ap = self._ap
        k = self.ai_key.text().strip()
        if not k:
            return ""
        p = self._ap.detect(k) or self.ai_pick.currentData()
        data = load()
        for n in ap.key_names(p):
            if str(data.get(n, "") or "").strip() == k:
                self.ai_key.clear()
                self.ai_status.setText("That key is already in the list.")
                self.ai_status.setStyleSheet(f"color:{MUTED}")
                return ""
        free = [n for n in ap.key_names(p) if not str(data.get(n, "") or "").strip()]
        if not free:
            self.ai_status.setText(f"Already {ap.MAX_PER} {ap.PROVIDERS[p]['name']} keys: remove one first.")
            return ""
        names = ap.order(data)
        save({free[0]: k, "ai_fallback_order": names + [free[0]]})
        if not names and data.get("no_ai"):
            try:
                import no_ai
                no_ai.set_on(False)
            except Exception as e:
                print(f"[Connect] keyless off: {e}")
        self.ai_key.clear()
        self.ai_whose.hide()
        self._ai_rows()
        return free[0]

    def test_ai(self):
        ap = self._ap
        if not self.ai_key.text().strip():
            self.ai_status.setText("Paste a key first.")
            self.ai_status.setStyleSheet(f"color:{MUTED}")
            return
        n = self._save_ai_key()
        if not n:
            return
        p = ap.provider_of(n)
        key = str(load().get(n, "") or "")
        name = ap.PROVIDERS[p]["name"].split(" (")[0]
        self.bus.status.emit(self.ai_status, f"Added the {name} key. Checking it…", MUTED)

        def run():
            try:
                r = ap.test_key(p, key)
            except Exception as e:
                r = f"NOT WORKING: {e}"
            bad = r.startswith("NOT WORKING")
            free = None
            try:
                free = ap.check_free(n)
            except Exception:
                pass
            if free:
                self.bus.status.emit(self.ai_status, "Some features won't work with a free key.", BAD)
            else:
                self.bus.status.emit(self.ai_status, f"Added the {name} key. " + (r.replace("NOT WORKING: ",
                                     "It isn't working yet: ") if bad else r), BAD if bad else OK)
            try:
                self.bus.call.emit(self._ai_rows)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def _local_ai_card(self):
        import local_ai
        self._la = local_ai
        card = QFrame()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        v.setSpacing(10)
        h = QLabel("Local AI")
        h.setObjectName("h")
        v.addWidget(h)
        hl = QLabel("A free AI that runs on this PC: no key, nothing to pay. It's slower and not as smart as an online "
                    "one. He uses it in Keyless mode, or when your key stops working.")
        hl.setObjectName("help")
        hl.setWordWrap(True)
        v.addWidget(hl)
        self.la_on = QCheckBox("Use local AI")
        self.la_on.setChecked(local_ai.on())
        self.la_on.toggled.connect(lambda on: self._la.set_on(on))
        v.addWidget(self.la_on)
        self.la_pick_row = QWidget()
        self.la_pick_row.setObjectName("shpage")
        self.la_pick_row.setStyleSheet("QWidget#shpage { background: transparent; }")
        pr = QHBoxLayout(self.la_pick_row)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.addWidget(QLabel("Model"))
        self.la_pick = QComboBox()
        self.la_pick.activated.connect(lambda i: self._la.set_model(self.la_pick.itemData(i)))
        pr.addWidget(self.la_pick, 1)
        v.addWidget(self.la_pick_row)
        row = QHBoxLayout()
        self.la_status = self._status()
        row.addWidget(self.la_status, 1)
        self.la_again = QPushButton("Check again")
        self.la_again.clicked.connect(self._la_check)
        row.addWidget(self.la_again, 0, Qt.AlignmentFlag.AlignTop)
        self.la_go = QPushButton("")
        self.la_go.setObjectName("primary")
        self.la_go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.la_go.clicked.connect(self._la_click)
        row.addWidget(self.la_go, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(row)
        self._la_state, self._la_stop = {"step": "checking"}, False
        for w in (self.la_on, self.la_pick_row, self.la_again, self.la_go):
            w.hide()
        self._la_check()
        return card

    def _la_check(self):
        self._la_say("Checking this PC…")

        def run():
            try:
                st = self._la.state()
            except Exception as e:
                print(f"[Accounts] local AI: {e}")
                st = {"step": "install", "rec": self._la.recommend(), "models": [], "model": ""}
            try:
                self.bus.call.emit(lambda: self._la_show(st))
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def _la_say(self, text, colour=None):
        self.la_status.setText(text)
        self.la_status.setStyleSheet(f"color:{colour or MUTED}")

    def _la_show(self, st):
        self._la_state = st
        step, rec = st["step"], st["rec"]
        self.la_on.setVisible(step == "ready")
        self.la_again.setVisible(step == "install")
        self.la_go.setVisible(step != "weak")
        self.la_go.setEnabled(True)
        self.la_pick_row.setVisible(step == "ready" and len(st["models"]) > 1)
        slow = "" if rec["fast"] else " It'll be slow here, because there's no strong graphics card."
        if step == "ready":
            self.la_pick.clear()
            for m in st["models"]:
                self.la_pick.addItem(m["name"], m["name"])
            self.la_pick.setCurrentIndex(max(0, self.la_pick.findData(st["model"])))
            self.la_go.setText("Test")
            self._la_say(f"Ready: {st['model']}." if len(st["models"]) == 1 else "Ready.", OK)
        elif step == "download":
            self.la_go.setText(f"Download ({rec['gb']:.1f} GB)")
            self._la_say(f"Step 2 of 2: download the AI that fits this PC ({rec['model']}).{slow}")
        elif step == "install":
            self.la_go.setText("Get Ollama ↗")
            self._la_say("Step 1 of 2: install Ollama, the free program that runs it (about 2 GB). Then click Check again.")
        else:
            self._la_say(rec["why"])

    def _la_click(self):
        step = self._la_state.get("step")
        if step == "install":
            webbrowser.open(self._la.GET_OLLAMA)
        elif step == "ready":
            self._la_say("Asking it to say hello. The first time can take a few minutes…")
            self.la_go.setEnabled(False)

            def run():
                r = self._la.test()
                bad = r.startswith("NOT WORKING")
                self.bus.status.emit(self.la_status, r.replace("NOT WORKING: ", "It isn't working: "), BAD if bad else OK)
                self.bus.call.emit(lambda: self.la_go.setEnabled(True))
            threading.Thread(target=run, daemon=True).start()
        elif step == "download":
            self._la_stop = False
            self._la_state = dict(self._la_state, step="downloading")
            self.la_go.setText("Stop")
            name = self._la_state["rec"]["model"]
            self._la_say("Starting the download…")

            def run():
                def progress(pct, text):
                    self.bus.status.emit(self.la_status, f"Downloading: {pct}% ({text}). Keep this window open.", MUTED)
                err = self._la.pull(name, progress, lambda: self._la_stop)
                if not err:
                    self._la.set_model(name)
                    self.bus.call.emit(lambda: self.la_go.setEnabled(False))
                    self.bus.status.emit(self.la_status, "Downloaded. Starting it for the first time: this can take "
                                         "a few minutes, only this once.", MUTED)
                    r = self._la.test()
                    if r.startswith("NOT WORKING"):
                        err = r.replace("NOT WORKING: ", "It downloaded, but it isn't working: ")
                    else:
                        self._la.set_on(True)
                st = self._la.state()

                def finish():
                    self.la_on.blockSignals(True)
                    self.la_on.setChecked(self._la.on())
                    self.la_on.blockSignals(False)
                    self._la_show(st)
                    if err:
                        self._la_say(err, MUTED if err.startswith("Stopped") else BAD)
                    else:
                        self._la_say("Ready, and turned on.", OK)
                self.bus.call.emit(finish)
            threading.Thread(target=run, daemon=True).start()
        elif step == "downloading":
            self._la_stop = True
            self.la_go.setEnabled(False)
            self._la_say("Stopping…")

    def _secret(self, value, hide=True):
        e = QLineEdit()
        if value:
            e.setPlaceholderText("saved ✓ (type to replace)")
        if hide:
            e.setEchoMode(QLineEdit.EchoMode.Password)
        return e

    def _status(self):
        s = QLabel("")
        s.setObjectName("status")
        s.setWordWrap(True)
        return s

    def _card(self, title, help_text, fields, status, action, link=None, buttons=None):
        card = QFrame()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        h = QLabel(title)
        h.setObjectName("h")
        v.addWidget(h)
        hl = QLabel(help_text)
        hl.setObjectName("help")
        hl.setWordWrap(True)
        v.addWidget(hl)
        if link:
            b = QPushButton(link[0] + " ↗")
            b.setObjectName("link")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, u=link[1]: webbrowser.open(u))
            v.addWidget(b)
        grid = QGridLayout()
        for i, (label, w) in enumerate(fields):
            grid.addWidget(QLabel(label), i, 0)
            grid.addWidget(w, i, 1)
        v.addLayout(grid)
        row = QHBoxLayout()
        row.addWidget(status, 1)
        if buttons:
            for b in buttons:
                row.addWidget(b)
        else:
            btn = QPushButton(action[0])
            btn.clicked.connect(action[1])
            row.addWidget(btn)
        v.addLayout(row)
        return card

    def _bg(self, label, fn):
        self.bus.status.emit(label, "Checking…", MUTED)

        def run():
            try:
                self.bus.status.emit(label, fn(), OK)
            except Exception as e:
                self.bus.status.emit(label, f"✗ {e}", BAD)
        threading.Thread(target=run, daemon=True).start()

    def _save_fields(self):
        try:
            self._save_ai_key()
        except Exception as e:
            print(f"[Accounts] AI key: {e}")
        save({"govee_api_key": self.govee.text().strip(), "steam_api_key": self.steam.text().strip(),
              "discord_bot_token": self.dc_token.text().strip(), "discord_owner_id": self.dc_owner.text().strip(),
              "tuya_access_id": self.tuya_id.text().strip(), "tuya_access_secret": self.tuya_secret.text().strip(),
              "lifx_token": self.lifx.text().strip(), "kasa_username": self.kasa_user.text().strip(),
              "kasa_password": self.kasa_pass.text(),
              "spotify_client_id": self.sp_id.text().strip(), "spotify_client_secret": self.sp_secret.text().strip()})
        save({"schoology_key": self.sgy_key.text().strip(), "schoology_secret": self.sgy_secret.text().strip()})
        if load().get("tuya_access_id"):
            save({"tuya_region": self.tuya_region.currentData()})
        self._save_school()
        self._clear_device_cache()

    def save_spotify(self):
        self._save_fields()
        c = load()
        ok = c.get("spotify_client_id") and c.get("spotify_client_secret")
        self.sp_status.setText('Saved ✓ — now say "Jarvis, play something" and click Agree in the browser tab '
                               'that opens (one time).' if ok else 'Paste both the Client ID and the Client secret.')
        self.sp_status.setStyleSheet(f"color:{'#4ade80' if ok else '#f87171'}")

    def test_govee(self):
        self._save_fields()
        from actions import smart_home as sh

        def go():
            devs = sh.govee_devices()
            return f"✓ Connected — {len(devs)} light(s): " + ", ".join(d["name"] for d in devs) if devs else \
                "✓ Connected, but no devices found on this Govee account."
        self._test_brand(self.govee_status, go)

    def _test_brand(self, status, fn):
        def go():
            r = fn()
            self._clear_device_cache()
            self.bus.lights.emit()
            return r
        self._bg(status, go)

    def test_tuya(self):
        self._save_fields()
        from actions import smart_home as sh

        def go():
            sh._tuya_token["expires"] = 0
            devs = sh.tuya_devices()
            return (f"✓ Connected — {len(devs)} device(s): " + ", ".join(d["name"] for d in devs)) if devs else \
                "✓ Connected, but no devices are linked to the project (Devices → Link App Account)."
        self._test_brand(self.tuya_status, go)

    def connect_hue(self):
        from actions import smart_home as sh
        ip = self.hue_ip.text().strip()

        def go():
            save(sh.hue_pair(ip))
            devs = sh.hue_devices()
            return f"✓ Connected — {len(devs)} light(s): " + ", ".join(d["name"] for d in devs)
        self._test_brand(self.hue_status, go)

    def test_lifx(self):
        self._save_fields()
        from actions import smart_home as sh

        def go():
            devs = sh.lifx_devices()
            return (f"✓ Connected — {len(devs)} light(s): " + ", ".join(d["name"] for d in devs)) if devs else \
                "✓ Connected, but no lights on this LIFX account."
        self._test_brand(self.lifx_status, go)

    def test_kasa(self):
        self._save_fields()
        from actions import smart_home as sh

        def go():
            try:
                import kasa
            except ImportError:
                import subprocess
                self.bus.status.emit(self.kasa_status, "Adding TP-Link support (one time, about 30 seconds)…", MUTED)
                flags = 0x08000000 if sys.platform == "win32" else 0
                r = subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install",
                                    "--quiet", "python-kasa"], capture_output=True, text=True, creationflags=flags)
                if r.returncode != 0:
                    raise RuntimeError("couldn't add TP-Link support: " + (r.stderr or r.stdout)[-160:])
                import importlib
                importlib.invalidate_caches()
            devs = sh.kasa_devices()
            if not devs:
                raise RuntimeError("no TP-Link devices found on this network (newer ones need your TP-Link "
                                   "email + password above)")
            save({"kasa_enabled": True})
            return f"✓ Found {len(devs)} device(s): " + ", ".join(d["name"] for d in devs)
        self._test_brand(self.kasa_status, go)

    def test_steam(self):
        self._save_fields()
        from actions import steam_games as sg

        def go():
            sg._owned_cache["at"] = 0
            owned = sg.owned_games()
            inst = sg.installed_games()
            if not owned:
                raise RuntimeError("key not accepted, or your game details are private on your Steam profile")
            return f"✓ {len(owned)} games owned, {len(inst)} installed."
        self._bg(self.steam_status, go)

    def sign_ytmusic(self):
        raw = self.ytm_box.toPlainText()
        self.ytm_box.clear()

        def go():
            import ytmusic
            r = ytmusic.sign_in(raw)
            if not r.startswith("Signed in"):
                raise RuntimeError(r)
            return r
        self._bg(self.ytm_status, go)

    def sign_out_ytmusic(self):
        import ytmusic
        self.ytm_status.setText(ytmusic.sign_out())

    def pick_google(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose the OAuth client JSON from Google Cloud",
                                              str(Path.home() / "Downloads"), "JSON (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not (data.get("installed") or data.get("web") or {}).get("client_id"):
                raise ValueError("that doesn't look like an OAuth client file")
            shutil.copy(path, BASE / "config" / "google_credentials.json")
            self.g_status.setText("Credentials file added — now click Sign in to Google")
            self.g_status.setStyleSheet(f"color:{OK}")
        except Exception as e:
            self.g_status.setText(f"✗ {e}")
            self.g_status.setStyleSheet(f"color:{BAD}")

    def sign_google(self):
        from actions import gcal

        def go():
            self.bus.status.emit(self.g_status, "A browser tab opened — choose your Google account and click Allow.",
                                 MUTED)
            gcal.sign_in()
            return "✓ Signed in. " + gcal.calendar("next")
        self._bg(self.g_status, go)

    def set_phone_pin(self):
        import pinpad
        r = pinpad.set_pin(self.dc_pin.text().strip())
        self.dc_pin.clear()
        self.dc_status.setText(r)
        self.dc_status.setStyleSheet(f"color:{OK}" if "set" in r.lower() else f"color:{BAD}")

    def test_discord(self):
        self._save_fields()
        import phone_link

        def go():
            cfg = load()
            if not cfg.get("discord_bot_token"):
                raise RuntimeError("paste the bot token first")
            return phone_link.setup_check(cfg["discord_bot_token"], str(cfg.get("discord_owner_id") or ""))
        self._bg(self.dc_status, go)

    def invite_discord(self):
        self._save_fields()
        import phone_link

        def go():
            cfg = load()
            if not cfg.get("discord_bot_token"):
                raise RuntimeError("paste the bot token first")
            if not cfg.get("discord_bot_id"):
                phone_link.setup_check(cfg["discord_bot_token"], "")
                cfg = load()
            webbrowser.open(phone_link.invite_url(cfg["discord_bot_id"]))
            return "A browser tab opened — pick a server you're in and click Authorize, then click Link."
        self._bg(self.dc_status, go)

    def save_close(self):
        self._save_fields()
        self.close()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    try:
        import app_icon
        app_icon.apply(app)
    except Exception:
        pass
    w = Window()
    w.show()
    sys.exit(app.exec())
