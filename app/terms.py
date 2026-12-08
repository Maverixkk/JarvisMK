"""TERMS OF USE (Nov 20, asked for: "can you make a disclaimer or terms of service when downloading it and they have
to agree and make it include eveything that might be bad for them like search history being read", then: for every
Jarvis, not just the friend builds).

Every Jarvis (the owner's and every friend build) shows this before ANYTHING starts: no microphone, no awareness or
activity diary, no notifications, no phone link, no AI call, no shortcuts. Agree -> config/terms_agreed.json, and he
starts as usual. Don't agree -> he closes and nothing has run. The friend setup window shows the same text before it
installs anything (and writes the same file, so Jarvis doesn't ask twice).

The "I agree" button only works once the whole text has been scrolled through and the box is ticked.
When the text changes in a way that matters, raise VERSION: everyone is asked again on their next start.

Read it again any time: tray -> "Terms of use", "show me the terms", or the terms_of_use tool. From there you can also
take your agreement back (he closes, and asks again next time).

No PyQt import at the top: the friend setup window (plain Python + tkinter) imports this for the text.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "config" / "terms_agreed.json"

VERSION = 10                     # (2: screen control added, Nov 20; 3: Report a bug, Nov 21; 4: online updates;
                                  #  5: shared wake learning + wake clips, and the legal clauses, Nov 24;
                                  #  6: the install count, updates from GitHub, Nov 25;
                                  #  7: No AI mode look-ups: Wikipedia, a dictionary, exchange rates, Dec 1;
                                  #  8: live camera mode, Dec 4; 9: the last-20-actions list sent with requests;
                                  #  10: Google Docs in Drive, Sub-agents, Code mode + MCP, Dec 6)
DATE = "December 6, 2026"
TITLE = "Before you use Jarvis"
LEAD = ("Jarvis is your assistant on this PC. To help you, he needs to hear you and see what's on your screen, so this "
        "explains plainly what he does, what he doesn't do, and what he can't do. Nothing starts until you agree.")

# the short version, shown first ("@HEARD" lines depend on this PC: see heard_lines())
SHORT = [
    "None of your information is ever sent to us, the Developer, unless you choose to send a bug report or turn on "
    "shared wake word learning (which sends numbers only, never sound or words). We can't see any of it. The only "
    "thing every Jarvis sends is an install count: a random ID, his version and the date.",
    "He can't permanently delete your files. Anything he removes goes to the Recycle Bin, where you can get it back.",
    "@HEARD_SHORT",
    "He acts when you ask. The few things he does on his own (like locking your PC after you've been away) are "
    "listed below, and most of them can be turned off.",
    "To answer you, he sends what you ask, plus notes about you and what's on your PC, to the AI company whose key "
    "you use.",
    "To help you, he keeps track of your open windows, notifications and browser history. When you ask, he can look "
    "at your screen, control your PC, and send messages and emails as you. He's an AI, so he can make mistakes.",
]

# (heading, lines): a line starting with "- " is a bullet point, anything else is a paragraph
SECTIONS = [
    ("1. Who's who", [
        "\"Jarvis\" means this program: the voice assistant, its windows, its browser extension, its updates and "
        "everything it saves on your PC.",
        "\"The Developer\", \"we\", \"us\" and \"our\" mean the person who made Jarvis and gave you this "
        "copy.",
        "\"You\" and \"your\" mean the person using Jarvis on this PC.",
        "\"Your information\" means anything about you or from your PC: what you say, type or search, your "
        "history, files, screens, messages, notifications, memory notes, keys, accounts and settings.",
        "\"Your AI company\" means the company whose AI key you put into Jarvis.",
        "By clicking \"I agree\" you agree to these terms. If you don't agree, don't use Jarvis.",
        "To reach us (a question, or to ask us to delete something you sent), use Report a bug.",
    ]),
    ("2. What Jarvis is", [
        "Jarvis is a free hobby project made by one person, not a company. We provide it \"as is\" and \"as "
        "available\", with no warranty of any kind: no promise that it works, keeps working, is secure, or is "
        "right.",
        "Jarvis's code comes with its own license (LICENSE.txt in his folder). Nothing in these terms takes away "
        "any right that license gives you. These terms cover using the program and the services it connects to.",
        "It isn't made by, linked to or approved by Marvel, Anthropic, Google, OpenAI, Discord, Spotify, Microsoft or "
        "any other company named here.",
        "He runs on an AI. AI gets things wrong: he can mishear you, misunderstand you, do the wrong thing, or say "
        "something false as if it were true. Check anything that matters (homework, health, money, anything legal) "
        "yourself.",
    ]),
    ("3. We never get your information", [
        "- None of your information is ever sent to us. Jarvis has no accounts with us, no tracking "
        "and no ads. Everything he keeps stays on your PC. The only online services we use are GitHub, for updates, "
        "and Google's Firebase, for the things below: a bug report (only when you choose to send one), the install "
        "count, the backup update check, and shared wake word learning (only if you turn it on).",
        "- We can't see, read, collect, store, sell, rent or share your information, because we never have it. "
        "That includes your conversations, browser history, memory, screenshots, files, messages, keys and "
        "passwords.",
        "- The only way we ever see something is if you choose to send it to us yourself, for example a bug "
        "report or a message.",
        "- A bug report (Report a bug, in the tray menu, or say \"report a bug\") is sent only when you press Send. "
        "It holds what went wrong, what you typed, the Jarvis version and, only if you tick it, bug info: errors "
        "and failed actions from his log, his own notes on what he got wrong, and things you asked for that he "
        "can't do yet, with names, file paths, emails, numbers and keys taken out. \"See it\" "
        "shows you the exact text first. It goes over the internet to us through Google's Firebase. It "
        "never includes your conversations, memory, files, contacts or settings.",
        "- Install count: the first time Jarvis starts, and once a day after that, he sends a random ID, his version "
        "number and the date through Google's Firebase, so we know how many people use Jarvis. Nothing else is "
        "sent with it: no name, no PC details, nothing you said or did.",
        "- Updates: every few minutes Jarvis asks GitHub (or Google's Firebase, if GitHub can't be reached) whether a "
        "new version of him is out. Only that question is sent, nothing about you. If there is one, he downloads it, checks it really comes from us "
        "(each update is signed, and one that isn't is thrown away), and tells you. It installs only when you say "
        "so, and your keys, settings and memory are kept. You can still install an update file you're given.",
        "- Shared wake word learning (off unless you turn it on, Settings > Talking: \"Help him hear everyone\"): "
        "when he gets his name wrong, he keeps a short clip of that moment on this PC (see section 5), learns from it "
        "on this PC, and sends only the numbers he learned (about 1 KB, never sound, words or clips) through "
        "Google's Firebase. We combine everyone's numbers and send the result back to every Jarvis. The numbers "
        "are tied to a random ID, not your name, and are deleted once they've been combined. You can turn it off "
        "at any time.",
        "- Like any website or online service, GitHub and Google's Firebase see your internet address (IP address) "
        "when Jarvis connects to them. We don't store it. Their own privacy policies apply to it.",
        "- Because we never have your information, we also can't get it back for you: if you lose your files, "
        "your memory or your keys, we can't recover them.",
        "- The companies Jarvis works with (your AI company, Discord, Spotify, Google and the others in section 7) "
        "do receive what's described there. That's between you and them, under their own terms and privacy "
        "policies. We don't control them and we're not responsible for what they do with it.",
    ]),
    ("4. What he can't do", [
        "- Permanently delete your files. His own delete only ever moves things to the Recycle Bin. He's blocked from "
        "pressing Shift+Delete, emptying the Recycle Bin, pressing \"delete permanently\" buttons, and answering "
        "Windows' \"permanently delete?\" boxes. Programs he writes and runs for you move files to the Recycle Bin "
        "instead of deleting them (temporary files in Windows' temp folder are the only exception), and code in other "
        "languages that deletes files isn't run at all. This means he can't empty the Recycle Bin even if you ask: "
        "that's yours to do. (He does tidy up his own files inside his own folder, like old backups.)",
        "@HEARD_CANT",
        "- Record the sound of your microphone. What you say is turned into text and the sound is thrown away. The "
        "only exceptions are voice training and clips, which you start yourself, and wake word clips, if wake word "
        "learning is on (section 5).",
        "- See what you type. He only notices whether the keyboard or mouse was used lately, and listens for his own "
        "shortcut keys. He never records which keys you press.",
        "- Read the passwords, payment cards or sign-in cookies saved in your browser. He reads your history only.",
        "- Use your webcam unless you ask him to. Live camera mode can only be started at the PC, never from your "
        "phone.",
        "- Take over your mouse and keyboard on his own. He only does it when you ask (screen control, or pressing a "
        "button on screen), and a blue glow shows on your screen the whole time he's using your mouse.",
        "- Take pictures of your screen on his own. He looks only for something you asked for, or in co-work mode "
        "when what you say needs it.",
        "- Shut down or restart your PC from your phone, or run phone messages that arrived while he was off.",
        "- Send anything to us except a bug report you send, or the learned numbers if you turn on shared wake word "
        "learning. He can't update himself without you: an update only happens when you install one.",
    ]),
    ("5. Listening", [
        "- While Jarvis is running, your microphone is on, and he listens for \"Jarvis\". Speech is turned into "
        "text on this PC, so he can tell whether it was for him.",
        "@HEARD_LONG",
        "- In co-work mode he listens and answers without hearing \"Jarvis\", and looks at your screens when what "
        "you say needs them.",
        "- In live camera mode he also listens and answers without hearing \"Jarvis\".",
        "- If you train his voice, recordings of you reading lines are kept on this PC. If you set up the voice "
        "check, a voice print of you is kept on this PC.",
        "- If wake word learning is on, he saves a few seconds of sound (and the words he heard) only at the moments "
        "he gets his name wrong: waking when no one said \"Jarvis\", missing it, or nearly waking. These clips "
        "stay on this PC, are never sent anywhere, and go to the Recycle Bin after two weeks. They can include "
        "other people's voices.",
        "- Phone voice notes are turned into text, then the sound file is deleted.",
        "- He can mistake someone else's voice, a video or a call for you, and act on it.",
    ]),
    ("6. What he sees on your PC", [
        "- All the time: the names of your open windows (which often include the page, video, chat or file you have "
        "open), which one you're looking at, what's playing, which game is running, your downloads, how busy your "
        "graphics card is, and how long since you last touched the mouse or keyboard.",
        "- An activity diary: which apps you used and for how long, what you were doing in them, songs, games, "
        "searches and notifications, kept for 30 days on this PC.",
        "- Your Windows notifications as they arrive, including what they say: Discord messages, emails, game "
        "invites and other alerts.",
        "- Your browser history, every browser and every profile (Chrome, Edge, Brave, Opera, Opera GX, Vivaldi). "
        "He reads it when you ask (\"what did I search last night?\", \"what's the worst thing I've searched?\") "
        "and in the background to learn what you like, such as the YouTube channels you watch. That includes "
        "anything private or embarrassing you've searched or visited.",
        "- The files you opened lately (Windows' Recent list), and he can search the files on your PC.",
        "- Your screens: he can take screenshots of every screen and look at them. He can take a picture with your "
        "webcam when asked.",
        "- Live camera mode, when you turn it on: your webcam stays on and he sees you live. Two pictures from it "
        "are sent to your AI company with each thing you say, including anyone else in view. The pictures are kept "
        "in memory only, never saved. A panel with the live picture shows the whole time. It turns off when you say "
        "so, press Stop or Esc, or after 10 minutes with nothing said.",
        "- Your clipboard: he uses it to paste text (which replaces what you had copied) and can read what's on it.",
        "- The browser extension, if you install it: the page you're on, your open tabs, and the comments you post "
        "on YouTube, Reddit and X, which he learns from (this can be switched off in the extension).",
        "- \"What song is this?\" records a few seconds of your PC's sound to match it, then deletes it.",
        "- Clips: while a game set up for clipping is running (Fortnite by default), he keeps recording the last "
        "30 seconds of your screen and sound, including your Discord call and your voice. \"Clip that\" saves 15 "
        "seconds as a video file.",
    ]),
    ("7. What is sent off your PC", [
        "- To your AI company: everything you ask him, and with every request also his notes about you, your recent "
        "conversation, a list of the last 20 things he did for you, the names of your open windows, what's playing, your recent notifications, and any "
        "screenshots, pictures or files he looks at. It goes to the company whose key you added (Anthropic, Google, "
        "OpenAI, OpenRouter, Groq, xAI, DeepSeek or Mistral). That company's own terms and privacy policy apply to "
        "it, not these. Some free plans are allowed to use what you send to improve or train their AI: check the "
        "company's terms.",
        "- If you add backup keys, the same things can go to the next company in your list when one key fails.",
        "- Without you asking at that moment: learning from your conversations, summarising long conversations, "
        "reviewing his own mistakes and (only if you switch it on) background thinking all send parts of your "
        "conversations and what's on your PC to the AI. This uses your key, and can cost money.",
        "- To Discord: the phone link works through a Discord bot, so the messages, voice notes, screenshots and "
        "files you send between your phone and your PC go through Discord. Unlock alerts are sent there too.",
        "- To the accounts you connect (Spotify, Google with Gmail and Calendar, Steam, YouTube Music, smart lights, "
        "your school calendar link): he uses them as you. With Google he can also make Docs, Sheets and Slides in "
        "your Drive when you pick Google Docs in Tools; he can only see and change the files he makes, not the rest "
        "of your Drive.",
        "- When you pick Sub-agents in Tools, parts of your request go to your AI company as several extra requests "
        "at once, which costs more. In Code mode, the files he reads in the folder you picked go to your AI company, "
        "and tools you connect there (MCP servers, like Roblox Studio) get what he sends them.",
        "- Your rough location, worked out from your internet address (ipapi.co), for the weather (Open-Meteo).",
        "- Web searches, YouTube, Roblox, Fortnite and Steam lookups, and song matching (Shazam).",
        "- In Keyless mode, the words you ask about go to Wikipedia (\"who is...\"), a free dictionary (dictionaryapi.dev, "
        "\"define...\") or a free exchange-rate service (Frankfurter, \"50 dollars in euros\"). Nothing else is sent "
        "with them.",
        "- A check for updates every few minutes (GitHub, or Google's Firebase as a backup): only the question, "
        "nothing about you.",
        "- The install count: a random ID, his version and the date, once a day (Google's Firebase, section 3).",
        "- If you turn on shared wake word learning: the numbers he learned, through Google's Firebase (section 3).",
        "- Nothing goes to us, the Developer, except a bug report when you choose to send one, the install count, "
        "and shared wake word learning numbers if you turn that on (see section 3).",
    ]),
    ("8. What he keeps about you", [
        "- His memory (a folder of notes you can open in Obsidian): things about you, what you like and don't like, "
        "people you mention and how you know them, what he worked out from your history and music, and rules he "
        "learned from you. He writes most of it by himself, without asking each time.",
        "- Your conversations with him (so he remembers after a restart), his logs, the activity diary, your contacts, "
        "birthdays, reminders and homework.",
        "- A backup of his memory every day, the last 7 kept, in his folder.",
        "- Wake word clips, if wake word learning is on (section 5), kept for two weeks.",
        "- All of this is on this PC, not encrypted (only your keys and sign-ins are locked to your Windows account). "
        "Anyone who uses your PC or gets your files can read it.",
        "- If you say or paste a password by accident, he scrubs it before saving, but the AI company still "
        "receives it in that moment.",
        "- To remove everything: delete his folder and his memory folder. Nothing is kept anywhere else by Jarvis "
        "(your AI company and Discord keep their own copies by their own rules).",
    ]),
    ("9. What he can do to your PC and accounts", [
        "- Control apps: press buttons, type, fill in boxes, move and click the mouse, open and close apps, sometimes "
        "forcing them closed (unsaved work can be lost).",
        "- Screen control, when you ask: he takes over your mouse and keyboard and does a job step by step, looking at "
        "your screen after every step. The blue Jarvis glow, with \"Jarvis is using your computer\" in the middle, "
        "shows whenever he's using your mouse. Press Esc or say \"stop\", and screen control stops at once (moving "
        "your own mouse doesn't stop it). Every step sends a picture of that "
        "screen to your AI company. He won't type passwords or codes, buy anything, or send a message unless the job "
        "says to send it, but he can still click the wrong thing.",
        "- Files: find, open, move and rename them. He can't permanently delete them (section 4).",
        "- Run installers you downloaded, install and update games, add parts he needs (for example the song "
        "matcher), and write small programs and run them on your PC when you ask.",
        "- Change settings: volume, Bluetooth, screens, brightness, notifications, and power: lock, sleep, restart "
        "or shut down your PC. A restart or shut-down can lose unsaved work.",
        "- On his own (each can be switched off): a good-morning and a welcome-back, a reminder about a message "
        "you haven't read for 20 minutes, telling you when a download finishes, a short remark when a game starts, "
        "locking your PC after 30 minutes of not being used, and background thinking if you switch it on.",
        "- The lockdown protocols close every app, lock the PC and run a virus scan that can quarantine files. "
        "System Lock covers every screen and blocks the usual keys until your Jarvis PIN is entered: if you forget "
        "your PIN, getting back in can be hard.",
        "- Send messages as you: Discord messages and emails (both read back to you first unless you turn that off), "
        "and messages to your friends or group. A mistake can send the wrong thing to the wrong person, and sent "
        "messages can't be taken back.",
        "- Speak out loud: reminders, messages, what's in your history or notes, where other people can hear.",
        "- Run when Windows starts (if you choose that), and use your PC's processor, graphics card, memory, "
        "battery and internet in the background.",
        "- From your phone: anyone who gets into your Discord account can use the phone link to control your PC. "
        "The phone PIN only protects what you set it to protect. The phone can never restart or shut down the PC.",
    ]),
    ("10. Money, accounts and other services", [
        "- Paid AI keys cost money every time he thinks, including the background features. You pay that bill. "
        "Jarvis has a budget setting, but it can't promise you'll never be charged.",
        "- Automating Discord, games and websites can break those services' own rules. That could get an account "
        "warned, limited or banned. You decide whether to use those features, and you're responsible for it.",
        "- Keep your keys and PIN private. Anyone with your key can use (and spend) it.",
    ]),
    ("11. Other people", [
        "- People near you, and people on calls, can be heard by him (see section 5) and recorded in clips.",
        "- Other people can talk to Jarvis and make him do things on your PC, unless you turn on the voice check.",
        "- In some places it's against the law to record a call or a conversation without everyone's permission. "
        "Tell the people around you, and follow the law where you live.",
        "- Never use Jarvis to spy on, record or message anyone without their permission, or for anything illegal.",
    ]),
    ("12. Your part", [
        "- You use Jarvis at your own risk. Keep backups of anything important.",
        "- As far as the law allows, we aren't responsible for any loss or harm from using Jarvis: lost files or "
        "work, messages or emails sent, money spent on AI, banned accounts, a locked PC, or anything he got wrong. "
        "That includes direct, indirect, accidental and follow-on losses, even if we were told they could happen. "
        "Jarvis is free, so as far as the law allows, the most we could ever owe you is what you paid for it: "
        "nothing.",
        "- Some places don't allow some of these limits. Where that's the case, they apply as far as the law there "
        "allows, and you keep any rights that law gives you that can't be signed away.",
        "- If you use Jarvis to break the law or someone else's rights, or break these terms, and someone makes a "
        "claim against us because of it, you're responsible for it, not us.",
        "- You must be old enough to agree to these terms where you live, and to the terms of your AI company "
        "(many AI companies require you to be 18 or older). Don't use Jarvis if you're under 13.",
        "- We can change Jarvis or these terms, or stop making updates, at any time.",
        "- If you're under 18, a parent or guardian must read these terms and agree to them with you.",
        "- Updates can change what he does. What's new is shown after each update, and when these terms change "
        "you'll be asked to agree again.",
        "- If any part of these terms can't be enforced, the rest still applies. If we don't enforce a part right "
        "away, we can still enforce it later. These terms are the whole agreement between you and us about "
        "Jarvis.",
    ]),
    ("13. Saying no, and turning things off", [
        "- If you don't agree, Jarvis closes and nothing has run. To remove him, delete his folder.",
        "- Most of the above can be turned off: Settings, Keyless mode, performance and sleep mode, \"stop\", the "
        "phone PIN, the suggestions switch, starting with Windows, and the extension's comment learning.",
        "- Read this again any time: tray menu, then \"Terms of use\", or say \"show me the terms\". You can take "
        "your agreement back there: he closes and asks again next time.",
    ]),
]


# ── agreeing ────────────────────────────────────────────────────────────────────────────────────────────────────
def _read() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def agreed() -> bool:
    try:
        return int(_read().get("version", 0)) >= VERSION
    except (TypeError, ValueError):
        return False


def agreed_on() -> str:
    return str(_read().get("date", ""))


def agree(how: str = "window") -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps({"version": VERSION, "date": time.strftime("%B %d, %Y").replace(" 0", " "),
                                "at": int(time.time()), "how": how}, indent=2), encoding="utf-8")
    print(f"[Terms] agreed (version {VERSION}, {how})")


def withdraw() -> None:
    try:
        FILE.unlink()
    except FileNotFoundError:
        pass
    print("[Terms] agreement taken back: Jarvis closes and asks again next start")


def heard_lines() -> dict:
    """The listening lines, true for THIS PC: config/keep_overheard.txt (the owner's own PC only) keeps the words."""
    try:
        keep = (BASE / "config" / "keep_overheard.txt").exists()
    except Exception:
        keep = False
    if keep:
        return {
            "@HEARD_SHORT": "He listens for \"Jarvis\". On this PC, what he hears that isn't for him is also written "
                            "in his log, because whoever set up this PC turned that on.",
            "@HEARD_CANT": "- Keep what he overhears, on other PCs. On this one, the person who set it up turned on "
                           "keeping it in his log, so it can be checked when he misses his name.",
            "@HEARD_LONG": "- On this PC, what he hears that isn't for him is written into his log file in his folder "
                           "(a setting turned on by whoever set up this PC, for fixing missed wake words). He also "
                           "holds the last minute of it in memory so he can tell you're talking to someone else.",
        }
    return {
        "@HEARD_SHORT": "He listens for \"Jarvis\". What he hears that isn't for him is forgotten within a minute and "
                        "never saved.",
        "@HEARD_CANT": "- Keep what he hears that isn't for him. It's never saved: not in his log, his memory or his "
                       "notes. His log only notes that he heard some words.",
        "@HEARD_LONG": "- What he hears that isn't for him (you talking to someone else, people in the room, a call or a "
                       "video) is never saved. He holds the last minute of it in memory only, so he can tell you're "
                       "talking to someone else and stay quiet, then forgets it. If you ask him something within that "
                       "minute, it can be sent along with your request to your AI company, so the AI knows to ignore "
                       "it.",
    }


def _fill(lines: list) -> list:
    h = heard_lines()
    return [h.get(l, l) for l in lines]


def short() -> list:
    return _fill(SHORT)


def sections() -> list:
    return [(head, _fill(lines)) for head, lines in SECTIONS]


def as_plain() -> str:
    """The whole thing as plain text (the friend setup window, a TERMS.txt)."""
    out = [TITLE, f"Version {VERSION}, {DATE}", "", LEAD, "", "The short version"]
    out += [f"  - {s}" for s in short()]
    for head, lines in sections():
        out += ["", head]
        out += [f"  - {l[2:]}" if l.startswith("- ") else l for l in lines]
    return "\n".join(out) + "\n"


def _html() -> str:
    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    h = ["<div style='color:#a3a098; font-size:10pt;'>"]
    h.append("<p style='color:#e9e7e2; font-weight:600; margin:0 0 6px 0;'>The short version</p><ul style='margin:0 0 0 -22px;'>")
    h += [f"<li style='margin-bottom:5px; color:#e9e7e2;'>{esc(s)}</li>" for s in short()]
    h.append("</ul>")
    for head, lines in sections():
        h.append(f"<p style='color:#6a98d6; font-weight:600; margin:18px 0 6px 0;'>{esc(head)}</p>")
        bullets = False
        for l in lines:
            if l.startswith("- "):
                if not bullets:
                    h.append("<ul style='margin:0 0 0 -22px;'>")
                    bullets = True
                h.append(f"<li style='margin-bottom:5px;'>{esc(l[2:])}</li>")
            else:
                if bullets:
                    h.append("</ul>")
                    bullets = False
                h.append(f"<p style='margin:0 0 7px 0;'>{esc(l)}</p>")
        if bullets:
            h.append("</ul>")
    h.append("<p style='color:#6f6d67; margin-top:18px;'>End of the terms.</p></div>")
    return "".join(h)


# ── the window ──────────────────────────────────────────────────────────────────────────────────────────────────
def _window(mode: str = "agree"):
    """mode "agree": I agree / I don't agree (the start-up gate). mode "view": read again, Close, take it back."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QTextBrowser,
                                 QVBoxLayout)

    BG, SURF, SURF2, LINE = "#161615", "#1f1f1d", "#282826", "#2e2e2b"
    TEXT, DIM, FAINT, ACC, RED = "#e9e7e2", "#a3a098", "#6f6d67", "#6a98d6", "#e0675c"

    d = QDialog()
    d.setWindowTitle("Jarvis - Terms of use")
    d.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
    d.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, mode == "agree")
    d.resize(640, 740)
    d.setMinimumSize(480, 520)
    d.setStyleSheet(f"""
        QDialog {{ background: {BG}; }}
        QLabel {{ color: {TEXT}; background: transparent; }}
        QTextBrowser {{ background: {SURF}; border: 1px solid {LINE}; border-radius: 10px; padding: 14px 16px; }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 6px 2px; }}
        QScrollBar::handle:vertical {{ background: {SURF2}; border-radius: 3px; min-height: 30px; }}
        QScrollBar::handle:vertical:hover {{ background: {LINE}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
        QCheckBox {{ color: {TEXT}; spacing: 9px; }}
        QCheckBox:disabled {{ color: {FAINT}; }}
        QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {FAINT}; border-radius: 4px;
                                background: {SURF}; }}
        QCheckBox::indicator:disabled {{ border-color: {LINE}; }}
        QCheckBox::indicator:checked {{ background: {ACC}; border-color: {ACC}; }}
        QPushButton {{ font-family: 'Segoe UI'; font-size: 10pt; border-radius: 8px; padding: 8px 18px; }}
        QPushButton#main {{ background: {ACC}; color: {BG}; border: none; font-weight: 600; }}
        QPushButton#main:hover {{ background: #82abe0; }}
        QPushButton#main:disabled {{ background: {SURF2}; color: {FAINT}; }}
        QPushButton#ghost {{ background: transparent; color: {DIM}; border: 1px solid {LINE}; }}
        QPushButton#ghost:hover {{ color: {TEXT}; border-color: {FAINT}; }}
        QPushButton#link {{ background: transparent; color: {FAINT}; border: none; padding: 8px 0; }}
        QPushButton#link:hover {{ color: {RED}; }}
    """)
    lay = QVBoxLayout(d)
    lay.setContentsMargins(26, 24, 26, 20)
    lay.setSpacing(0)

    t = QLabel(TITLE)
    t.setFont(QFont("Segoe UI", 16, QFont.Weight.DemiBold))
    lay.addWidget(t)
    lead = QLabel(LEAD)
    lead.setWordWrap(True)
    lead.setFont(QFont("Segoe UI", 10))
    lead.setStyleSheet(f"color: {DIM};")
    lay.addSpacing(6)
    lay.addWidget(lead)
    meta = QLabel(f"Version {VERSION}, {DATE}" + (f"   ·   You agreed on {agreed_on()}" if mode == "view" and
                                                   agreed_on() else ""))
    meta.setFont(QFont("Segoe UI", 9))
    meta.setStyleSheet(f"color: {FAINT};")
    lay.addSpacing(6)
    lay.addWidget(meta)
    lay.addSpacing(16)

    body = QTextBrowser()
    body.setOpenExternalLinks(False)
    body.setFont(QFont("Segoe UI", 10))
    body.setHtml(_html())
    body.setFrameShape(QFrame.Shape.NoFrame)
    lay.addWidget(body, 1)
    lay.addSpacing(14)

    d.result_ok = False
    d.taken_back = False
    if mode == "agree":
        hint = QLabel("Scroll to the end to agree.")
        hint.setFont(QFont("Segoe UI", 9))
        hint.setStyleSheet(f"color: {FAINT};")
        lay.addWidget(hint)
        lay.addSpacing(8)
        box = QCheckBox("I've read all of this, and I agree to it")
        box.setFont(QFont("Segoe UI", 10))
        box.setEnabled(False)
        box.setCursor(Qt.CursorShape.PointingHandCursor)
        lay.addWidget(box)
        lay.addSpacing(14)
        row = QHBoxLayout()
        no = QPushButton("I don't agree")
        no.setObjectName("ghost")
        yes = QPushButton("I agree")
        yes.setObjectName("main")
        yes.setEnabled(False)
        for b in (no, yes):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(no)
        row.addStretch(1)
        row.addWidget(yes)
        lay.addLayout(row)

        sb = body.verticalScrollBar()

        def check_end(*_):
            if not box.isEnabled() and sb.value() >= sb.maximum() - 4:
                box.setEnabled(True)
                hint.setText("You've reached the end.")
        sb.valueChanged.connect(check_end)
        sb.rangeChanged.connect(check_end)           # (a big screen that shows it all at once)
        box.toggled.connect(yes.setEnabled)

        def ok():
            d.result_ok = True
            d.accept()
        yes.clicked.connect(ok)
        no.clicked.connect(d.reject)
        d._box, d._yes, d._body, d._hint = box, yes, body, hint
    else:
        row = QHBoxLayout()
        back = QPushButton("Take back my agreement")
        back.setObjectName("link")
        close = QPushButton("Close")
        close.setObjectName("main")
        for b in (back, close):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(back)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        close.clicked.connect(d.accept)

        def take_back():
            from PyQt6.QtWidgets import QMessageBox
            m = QMessageBox(d)
            m.setWindowTitle("Take back your agreement?")
            m.setText("Jarvis will close now, and won't start again until you agree.")
            m.setStyleSheet(f"QMessageBox {{ background: {BG}; }} QLabel {{ color: {TEXT}; }} "
                            f"QPushButton {{ background: {SURF2}; color: {TEXT}; border: 1px solid {LINE}; "
                            f"border-radius: 6px; padding: 6px 14px; }}")
            yes_b = m.addButton("Close Jarvis", QMessageBox.ButtonRole.AcceptRole)
            m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            m.exec()
            if m.clickedButton() is yes_b:
                d.taken_back = True
                d.accept()
        back.clicked.connect(take_back)
    return d


def gate() -> bool:
    """At start-up, before anything else runs. True = agreed (now or before); False = don't start Jarvis."""
    if agreed():
        return True
    from PyQt6.QtWidgets import QApplication
    import sys
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    print("[Terms] not agreed yet: showing the terms before anything starts")
    try:
        d = _window("agree")
        d.show()
        d.raise_()
        d.activateWindow()
        d.exec()
        if d.result_ok:
            agree("window")
            return True
        print("[Terms] not agreed: Jarvis is closing (nothing was started)")
        return False
    except Exception as e:                       # the window itself broke: ask the plain way, never skip the question
        print(f"[Terms] the terms window failed ({e}): asking with a plain box")
        from PyQt6.QtWidgets import QMessageBox
        m = QMessageBox()
        m.setWindowTitle("Jarvis - Terms of use")
        m.setText(TITLE + "\n\n" + LEAD)
        m.setDetailedText(as_plain())
        yes_b = m.addButton("I agree", QMessageBox.ButtonRole.AcceptRole)
        m.addButton("I don't agree", QMessageBox.ButtonRole.RejectRole)
        m.exec()
        if m.clickedButton() is yes_b:
            agree("plain box")
            return True
        return False


# ── reading it again (tray / voice / the AI tool) ───────────────────────────────────────────────────────────────
SHOW = [None]          # set by the window (GUI thread) to a signal emit
_open = [None]


def show_view():
    """On the GUI thread: open the terms to read. Taking the agreement back closes Jarvis."""
    if _open[0] is not None:
        try:
            _open[0].raise_()
            _open[0].activateWindow()
            return
        except Exception:
            _open[0] = None
    d = _window("view")
    _open[0] = d

    def done(*_):
        _open[0] = None
        if d.taken_back:
            withdraw()
            import os
            os._exit(0)
    d.finished.connect(done)
    d.show()
    d.raise_()
    d.activateWindow()


def terms_of_use(action: str = "show", **_) -> str:
    a = (action or "show").lower().strip()
    if a in ("show", "open") and SHOW[0]:
        try:
            SHOW[0]()
            return "Here are the terms you agreed to."
        except Exception:
            pass
    if a == "status":
        return (f"You agreed to version {VERSION} of the terms" + (f" on {agreed_on()}." if agreed_on() else ".")
                if agreed() else "The terms haven't been agreed to on this PC.")
    return ("The short version of the terms: " + " ".join(short()) +
            " The full text is in my tray menu under Terms of use.")


ASK_RE = re.compile(r"\W*(?:(?:jarvis|please|ok(?:ay)?|hey)\W+)*(?:(?:show|open|read|give)(?: me)? (?:your |the |my )?"
                    r"(?:terms(?: of (?:service|use))?|t ?o ?s|disclaimer|user agreement|agreement)|"
                    r"(?:what(?:'s| is| are| was) (?:in )?(?:your |the )?(?:terms(?: of (?:service|use))?|disclaimer))|"
                    r"what did i agree to|terms of (?:service|use)|disclaimer)(?: again)?(?: please)?\W*", re.I)

TOOLS = {"terms_of_use": terms_of_use}

DECLARATIONS = [{
    "name": "terms_of_use",
    "description": ("Jarvis's terms of use (the disclaimer everyone agrees to before he first starts: what he hears, "
                    "sees, sends and can do). show = open them on screen; text = the short version; status = whether "
                    "and when they were agreed to. Taking the agreement back is only done by the person in the "
                    "terms window, never by you."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "show | text | status"}}, "required": ["action"]},
}]
