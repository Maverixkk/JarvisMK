"""YouTube (rewritten from scratch Nov 22 for the public release plan: none of the original Mark XXXV code is left
in this file).

  play       finds the best normal video (not a Short) for `query` and opens it in their browser: yt-dlp first
             (it keeps up with YouTube's changes and knows the title), then YouTube's own results page read
             directly, and if both fail, the video-only search page.
  summarize  the video's captions, summed up by the AI (one line, then the main points). The link comes from `url`,
             or a small box asks for it. `save` puts the summary on the Desktop.
  get_info   title, channel, views, length and likes of the video at `url`.
  trending   what's trending in a country (`region`, e.g. US).
"""
from __future__ import annotations

import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

_WEB = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/124.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
_ONLY_VIDEOS = "EgIQAQ%3D%3D"                          # (YouTube's "type: video" search filter)
_ID = r"[A-Za-z0-9_-]{11}"
_CAPTION_LANGS = ["en", "es", "fr", "de", "it", "pt", "ja", "ko", "zh", "ru", "ar", "tr"]


def _open(url: str):
    try:
        if sys.platform == "win32":
            import browsers                          # (the browser they chose, not always Chrome)
            browsers.open_url(url)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", url])
        else:
            subprocess.Popen(["xdg-open", url])
    except Exception as e:
        print(f"[YouTube] couldn't open the browser ({e})")


def _search_page(query: str) -> str:
    return f"https://www.youtube.com/results?search_query={quote_plus(query)}&sp={_ONLY_VIDEOS}"


def _get(url: str, timeout: int = 10) -> str:
    import requests
    return requests.get(url, headers=_WEB, timeout=timeout).text


def _video_id(url: str) -> str:
    m = re.search(rf"(?:[?&]v=|youtu\.be/|/embed/|/shorts/|/v/)({_ID})", url or "")
    return m.group(1) if m else ""


def _best_with_ytdlp(query: str):
    """(link, title, channel) of the first proper video yt-dlp finds, or None."""
    try:
        import yt_dlp
    except Exception:
        return None
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": True,
                               "socket_timeout": 10}) as y:
            found = y.extract_info(f"ytsearch5:{query}", download=False) or {}
    except Exception as e:
        print(f"[YouTube] yt-dlp search failed ({e})")
        return None
    for v in found.get("entries") or []:
        v = v or {}
        vid, link = str(v.get("id") or ""), str(v.get("url") or "")
        if not re.fullmatch(_ID, vid) or "/shorts/" in link or (v.get("duration") or 61) <= 60:
            continue                                   # (Shorts, and anything Shorts-length)
        return (f"https://www.youtube.com/watch?v={vid}", str(v.get("title") or query).strip(),
                str(v.get("channel") or v.get("uploader") or "").strip())
    return None


def _best_from_results_page(query: str) -> str:
    """The first video on YouTube's results page that isn't a Short, or ""."""
    try:
        html = _get(_search_page(query))
    except Exception as e:
        print(f"[YouTube] couldn't read the results page ({e})")
        return ""
    for vid in dict.fromkeys(re.findall(rf'"videoId":"({_ID})"', html)):
        if f"/shorts/{vid}" not in html:
            return f"https://www.youtube.com/watch?v={vid}"
    return ""


def _play(p: dict, player=None, speak=None) -> str:
    query = str(p.get("query") or "").strip()
    if not query:
        return "What should I play on YouTube, sir?"
    if player:
        player.write_log(f"[YouTube] Looking for: {query}")
    hit = _best_with_ytdlp(query)
    if hit:
        link, title, channel = hit
        print(f"[YouTube] playing {link} ({title})")
        _open(link)
        return f"Playing on YouTube: {title}" + (f" by {channel}" if channel else "") + "."
    link = _best_from_results_page(query)
    if link:
        print(f"[YouTube] playing {link}")
        _open(link)
        return f"Playing the top YouTube result for '{query}' (couldn't read its title)."
    _open(_search_page(query))
    return f"I couldn't pick a video, so YouTube's results for '{query}' are open."


def _ask_link(question: str) -> str:
    """A small box asking for a video link (when none was given)."""
    try:
        import tkinter as tk
        from tkinter import simpledialog
        root = tk._default_root
        if root is None:
            root = tk.Tk()
            root.withdraw()
        got = simpledialog.askstring("Jarvis", question, parent=root)
        return (got or "").strip()
    except Exception as e:
        print(f"[YouTube] couldn't ask for the link ({e})")
        return ""


def _captions(vid: str) -> str:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        return ""
    try:
        try:                                           # (version 1.x of the package: an object with .list();
            available = YouTubeTranscriptApi().list(vid)   #  older versions: the class method below)
        except AttributeError:
            available = YouTubeTranscriptApi.list_transcripts(vid)
        pick = None
        for finder in (available.find_manually_created_transcript, available.find_generated_transcript):
            try:
                pick = finder(_CAPTION_LANGS)
                break
            except Exception:
                continue
        if pick is None:
            pick = next(iter(available), None)
        if pick is None:
            return ""
        return " ".join((line["text"] if isinstance(line, dict) else getattr(line, "text", "")) for line in pick.fetch())
    except Exception as e:
        print(f"[YouTube] no captions ({e})")
        return ""


def _to_desktop(text: str, link: str) -> Path:
    desk = Path.home() / "Desktop"
    desk.mkdir(parents=True, exist_ok=True)
    out = desk / f"youtube_summary_{datetime.now():%Y%m%d_%H%M%S}.txt"
    out.write_text(f"YouTube summary\n\nVideo: {link}\nMade:  {datetime.now():%Y-%m-%d %H:%M}\n\n{text}",
                   encoding="utf-8")
    try:
        if sys.platform == "win32":
            subprocess.Popen(["notepad.exe", str(out)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-t", str(out)])
        else:
            subprocess.Popen(["xdg-open", str(out)])
    except Exception as e:
        print(f"[YouTube] couldn't open the summary ({e})")
    return out


def _summarize(p: dict, player=None, speak=None) -> str:
    try:
        import youtube_transcript_api  # noqa: F401
    except ImportError:
        return "I can't read YouTube captions on this PC: the youtube-transcript-api package is missing."
    link = str(p.get("url") or "").strip() or _ask_link("Please paste the YouTube video URL:")
    if not link:
        return "No link, so no summary, sir."
    if not re.search(r"youtube\.com|youtu\.be", link):
        return "That isn't a YouTube link, sir."
    vid = _video_id(link)
    if not vid:
        return "I couldn't find the video in that link, sir."
    if player:
        player.write_log(f"[YouTube] Summarizing: {link}")
    if speak:
        speak("Reading the captions, sir.")
    words = _captions(vid)
    if not words:
        return "That video has no captions I can read, sir."
    if speak:
        speak("Got them. Summing it up.")
    try:
        from claude_client import client
        cut = 80000
        summary = client.chat(f"Here are the captions of a YouTube video:\n\n{words[:cut]}"
                              + ("..." if len(words) > cut else ""),
                              system=("Sum up this YouTube video: one sentence on what it is, then its 3 to 5 main "
                                      "points. Be direct, call the user 'sir', and write in the captions' "
                                      "language."), max_tokens=2048)
    except Exception as e:
        return f"I couldn't sum it up, sir: {e}"
    if speak:
        speak(summary)
    if p.get("save"):
        return f"Summary complete and saved to Desktop: {_to_desktop(summary, link)}"
    return summary


def _info(p: dict, player=None, speak=None) -> str:
    link = str(p.get("url") or "").strip() or _ask_link("Please paste the YouTube video URL:")
    if not link or not re.search(r"youtube\.com|youtu\.be", link):
        return "I need a YouTube link for that, sir."
    vid = _video_id(link)
    if not vid:
        return "I couldn't find the video in that link, sir."
    if player:
        player.write_log(f"[YouTube] Getting info: {link}")
    try:
        html = _get(f"https://www.youtube.com/watch?v={vid}", 12)
    except Exception as e:
        print(f"[YouTube] couldn't read the video page ({e})")
        return "I couldn't read that video's details, sir."
    facts = []
    for label, pattern in (("Title", r'"title":\{"runs":\[\{"text":"([^"]+)"'),
                           ("Channel", r'"ownerChannelName":"([^"]+)"'),
                           ("Views", r'"viewCount":"(\d+)"'),
                           ("Duration", r'"lengthSeconds":"(\d+)"'),
                           ("Likes", r'"label":"([0-9,.]+[KM]? likes)"')):
        m = re.search(pattern, html)
        if not m:
            continue
        v = m.group(1)
        if label == "Views":
            v = f"{int(v):,}"
        elif label == "Duration":
            s = int(v)
            v = f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
        facts.append(f"{label}: {v}")
    if not facts:
        return "I couldn't read that video's details, sir."
    if speak:
        speak("Here's the video info, sir. " + ". ".join(facts))
    return "\n".join(facts)


def _trending(p: dict, player=None, speak=None) -> str:
    region = str(p.get("region") or "US").strip().upper()
    if player:
        player.write_log(f"[YouTube] Trending in {region}")
    try:
        html = _get(f"https://www.youtube.com/feed/trending?gl={region}", 12)
    except Exception as e:
        print(f"[YouTube] couldn't read trending ({e})")
        html = ""
    titles = re.findall(r'"title":\{"runs":\[\{"text":"([^"]+)"\}\]', html)
    owners = re.findall(r'"ownerText":\{"runs":\[\{"text":"([^"]+)"', html)
    top, seen = [], set()
    for i, t in enumerate(titles):
        if len(t) < 5 or t in seen:
            continue
        seen.add(t)
        top.append((t, owners[i] if i < len(owners) else "Unknown"))
        if len(top) == 8:
            break
    if not top:
        return f"I couldn't get what's trending in {region}, sir."
    if speak:
        speak("Here are the top trending videos, sir. " +
              ". ".join(f"Number {n}: {t} by {c}" for n, (t, c) in enumerate(top[:3], 1)))
    return "\n".join([f"Top trending videos in {region}:"] + [f"{n}. {t} — {c}" for n, (t, c) in enumerate(top, 1)])


_DO = {"play": _play, "summarize": _summarize, "get_info": _info, "trending": _trending}


def youtube_video(parameters: dict, response=None, player=None, session_memory=None, speak=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "play").strip().lower()
    if player:
        player.write_log(f"[YouTube] {action}")
    print(f"[YouTube] {action}: {p}")
    do = _DO.get(action)
    if do is None:
        return f"I don't know the YouTube action '{action}'. I can play, summarize, get_info or trending."
    try:
        return do(p, player, speak) or "Done."
    except Exception as e:
        print(f"[YouTube] {action} failed: {e}")
        return f"That didn't work on YouTube, sir ({action}: {e})."
