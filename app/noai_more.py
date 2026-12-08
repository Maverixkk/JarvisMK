"""NO AI MODE, MORE (Dec 1, b320: "we need to expand the no ai mode like badly like really bad").

Only while No AI mode is on. In normal mode none of this runs: the AI does all of it there, with the tools it
already has (spotify, web_search, youtube_video, system_status, keyboard, window, open_target), in any wording.

  1. close wording   what you said is matched by meaning (the small model Jarvis already has, on the processor) to
                     the closest instant command. Clearly the same: it runs. Probably: "Did you mean ...?" (yes runs
                     it). Locking, sleeping or leaving No AI mode is always asked first.
  2. music           "play Drake", "play Blinding Lights", "play my gym playlist", "play the album Blonde",
                     "play something by Mac Miller", "queue Sicko Mode"
  3. search          "google X", "search for X", "look up X", "search YouTube for X", "play X on YouTube"
  4. quick answers   "who is X" / "what is X" (Wikipedia), "define X" (a free dictionary), "time in Tokyo" (on the
                     PC), "50 dollars in euros" (free exchange rates). Only the words asked about are sent.
  5. small talk      hi, how are you, thanks, who are you, tell me a joke, "what can you do"
  6. PC info         battery, CPU, RAM, free space, IP, is the internet working, how long the PC has been on
  7. keys / windows  "type hello", copy, paste, undo, save, new tab, minimize / maximize / snap this window,
                     "switch to Discord", open Downloads, Wi-Fi / Bluetooth / sound settings...
  9. the "needs the AI" line names the closest thing that does work.
(8, "say that again", was already instant: main._REPEAT, a few more wordings added.)

handle(text) -> (done, say) | None, called by main.py after the usual instant commands found nothing.
refusal(text) -> the line said when nothing here fits either.
"""
from __future__ import annotations

import datetime
import random
import re
import socket
import threading
import time
from urllib.parse import quote, quote_plus

_WEB = {"User-Agent": "JarvisDesktopAssistant/5.1 (Windows voice assistant)"}   # (Wikipedia asks for a name)


def _qc():
    from actions import quick_commands
    return quick_commands


def _last(tool: str, args: dict | None = None):
    _qc().LAST = (tool, args or {})


def _get_json(url: str, timeout: float = 6.0):
    import requests
    r = requests.get(url, headers=_WEB, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _failed(r: str) -> bool:
    low = (r or "").lower()
    return any(f in low for f in _qc()._FAIL + ("didn't", "nothing on", "no track"))


# ── 2. music ────────────────────────────────────────────────────────────────────────────────────────────────────
_PLAY_VERB = (r"(?:play|put on|throw on|blast|bump|shuffle|listen to|i want to (?:hear|listen to)|let me hear|"
              r"can i (?:hear|get)|i wanna (?:hear|listen to))")
_ANY_MUSIC = re.compile(r"(?:some )?(?:music|songs?|tunes|something|anything|a song|a playlist|one of my playlists|"
                        r"a random playlist|something good|some good music|my music|my playlists?)")


def _is_game(x: str) -> bool:
    from actions import direct_control as dc
    try:
        if dc.epic_match(x):
            return True
    except Exception:
        pass
    try:
        from actions import steam_games
        return bool(steam_games._find(x, steam_games.installed_games()))
    except Exception:
        return False


def _spotify(**p):
    _last("spotify", p)
    from actions.spotify_control import spotify
    try:
        r = spotify(parameters=p)
    except Exception as e:
        r = f"Spotify: {e}"
    return (r, None if not _failed(r) else r)


def _music(t: str):
    if re.search(r"\b(?:video|videos|vid|youtube|yt|you tube)\b", t):
        return None                                        # (YouTube: item 3)
    m = re.fullmatch(r"(?:add|put|throw)\s+(.+?)\s+(?:to|in|on|into)\s+(?:the|my)\s+queue|queue(?: up)?\s+(.+)", t)
    if m:
        q = re.sub(r"^(?:the song|song|track)\s+", "", (m.group(1) or m.group(2)).strip())
        return _spotify(action="queue", query=q)
    m = re.fullmatch(_PLAY_VERB + r"\s+(?:me\s+)?(.+?)(?:\s+on spotify)?(?:\s+on shuffle)?", t)
    if not m:
        return None
    x = m.group(1).strip()
    if len(x) < 2 or x in ("it", "this", "that", "them", "music", "my music", "the music", "again", "it again"):
        return None                                        # (resume / repeat are instant already)
    if re.search(r"\b(?:a game|games?|with me|a round|on (?:roblox|steam|epic|xbox|ps5|switch))\b", x):
        return None                                        # ("play a game with me" isn't a song)
    if _ANY_MUSIC.fullmatch(x):
        return _spotify(action="play", query="random", kind="my_playlist")
    if _is_game(x):                                        # "play Fortnite" is the game, not a song
        from actions import direct_control as dc
        _last("open_app", {"app_name": x})
        r, later = _qc()._soon(lambda: dc.open_app(app_name=x), None)
        return (f"Opening {x} (finishing in the background)." if later else r, None)
    pm = re.fullmatch(r"(my|the|a|some)\s+(.+?)\s+play ?list|play ?list\s+(?:called\s+)?(.+)", x)
    if pm:
        name = (pm.group(2) or pm.group(3)).strip()
        return _spotify(action="play", query=name, kind="my_playlist" if pm.group(1) in (None, "my") else "playlist")
    am = re.fullmatch(r"(?:the\s+)?(.+?)\s+album|(?:the\s+)?album\s+(?:called\s+)?(.+)", x)
    if am:
        return _spotify(action="play", query=(am.group(1) or am.group(2)).strip(), kind="album")
    ar = re.fullmatch(r"(?:some(?:thing)?|anything|songs?|music|stuff|tracks?|some songs|some music)\s+(?:by|from)\s+(.+)|"
                      r"(.+?)(?:'s|s')\s+(?:songs|music|stuff|tracks|playlist)|(?:the\s+)?artist\s+(.+)", x)
    if ar:
        return _spotify(action="play", query=(ar.group(1) or ar.group(2) or ar.group(3)).strip(), kind="artist")
    if re.match(r"some\s", x):                             # "play some Drake" / "some jazz": his own playlist by
        return _spotify(action="play", query=x[5:].strip(), kind="playlist")   # that name first, then Spotify's
    tr = re.fullmatch(r"(?:the\s+)?(?:song|track)\s+(.+)|(.+?)\s+by\s+(.+)", x)
    if tr:
        q = tr.group(1) or f"{tr.group(2)} {tr.group(3)}"
        return _spotify(action="play", query=q.strip(), kind="track")
    return _spotify(action="play", query=x, kind="track")


# ── 3. search ───────────────────────────────────────────────────────────────────────────────────────────────────
def _open(url: str):
    import browsers
    browsers.open_url(url)


def _search(t: str):
    m = re.fullmatch(_PLAY_VERB + r"\s+(?:me\s+)?(.+?)\s+on\s+(?:youtube|yt|you tube)|"
                     r"(?:watch|pull up|put on)\s+(.+?)\s+on\s+(?:youtube|yt|you tube)", t)
    if m:
        what = (m.group(1) or m.group(2)).strip()
        from actions.youtube_video import youtube_video
        _last("youtube_video", {"action": "play", "query": what})
        r = youtube_video(parameters={"action": "play", "query": what}, response=None, player=None) or ""
        return (r or f"Playing {what} on YouTube.", None)
    m = re.fullmatch(r"(?:search|look up|look|find)\s+(?:up\s+)?(?:on\s+)?(?:youtube|yt|you tube)\s+(?:for\s+)?(.+)|"
                     r"(?:search|look up|find)\s+(?:for\s+)?(.+?)\s+(?:on|in)\s+(?:youtube|yt|you tube)|"
                     r"(?:youtube|yt)\s+(?:search\s+)?(?!music\b)(.+)", t)
    if m:
        what = (m.group(1) or m.group(2) or m.group(3)).strip()
        from actions.youtube_video import _search_page
        _last("youtube_search", {"query": what})
        _open(_search_page(what))
        return (f"YouTube results for '{what}' are open.", None)
    m = re.fullmatch(r"google\s+(?:search\s+)?(?:for\s+)?(.+)|"
                     r"(?:search|look up|look|find)\s+(?:up\s+)?(?:on\s+)?(?:google|the web|the internet|online)\s+"
                     r"(?:for\s+)?(.+)|"
                     r"(?:search|look up|find)\s+(?:for\s+)?(.+?)\s+(?:on|in)\s+(?:google|the web|the internet)|"
                     r"(?:search|search up|look up)\s+(?:for\s+)?(.+)|look\s+(.+?)\s+up", t)
    if m:
        what = next(g for g in m.groups() if g).strip()
        if re.search(r"\b(?:file|files|folder|document|my pc|my computer|this pc)\b", what) or len(what) < 2:
            return None                                    # (a file on the PC: not a web search)
        _last("google_search", {"query": what})
        _open(f"https://www.google.com/search?q={quote_plus(what)}")
        return (f"Google results for '{what}' are open.", None)
    return None


# ── 4. quick answers ────────────────────────────────────────────────────────────────────────────────────────────
_PLACES = {
    "east coast": "America/New_York", "eastern time": "America/New_York", "est": "America/New_York",
    "west coast": "America/Los_Angeles", "pacific time": "America/Los_Angeles", "pst": "America/Los_Angeles",
    "central time": "America/Chicago", "cst": "America/Chicago", "mountain time": "America/Denver",
    "new york city": "America/New_York", "nyc": "America/New_York", "la": "America/Los_Angeles",
    "san francisco": "America/Los_Angeles", "seattle": "America/Los_Angeles", "las vegas": "America/Los_Angeles",
    "miami": "America/New_York", "boston": "America/New_York", "atlanta": "America/New_York",
    "washington": "America/New_York", "dallas": "America/Chicago", "houston": "America/Chicago",
    "austin": "America/Chicago", "california": "America/Los_Angeles", "texas": "America/Chicago",
    "florida": "America/New_York", "hawaii": "Pacific/Honolulu", "alaska": "America/Anchorage",
    "arizona": "America/Phoenix", "colorado": "America/Denver", "ohio": "America/New_York",
    "japan": "Asia/Tokyo", "uk": "Europe/London", "england": "Europe/London", "britain": "Europe/London",
    "scotland": "Europe/London", "ireland": "Europe/Dublin", "france": "Europe/Paris", "germany": "Europe/Berlin",
    "spain": "Europe/Madrid", "italy": "Europe/Rome", "netherlands": "Europe/Amsterdam", "holland": "Europe/Amsterdam",
    "belgium": "Europe/Brussels", "switzerland": "Europe/Zurich", "austria": "Europe/Vienna", "poland": "Europe/Warsaw",
    "sweden": "Europe/Stockholm", "norway": "Europe/Oslo", "denmark": "Europe/Copenhagen", "finland": "Europe/Helsinki",
    "portugal": "Europe/Lisbon", "greece": "Europe/Athens", "turkey": "Europe/Istanbul", "russia": "Europe/Moscow",
    "ukraine": "Europe/Kyiv", "kyiv": "Europe/Kyiv", "kiev": "Europe/Kyiv", "india": "Asia/Kolkata",
    "delhi": "Asia/Kolkata", "new delhi": "Asia/Kolkata", "mumbai": "Asia/Kolkata", "china": "Asia/Shanghai",
    "beijing": "Asia/Shanghai", "korea": "Asia/Seoul", "south korea": "Asia/Seoul", "philippines": "Asia/Manila",
    "vietnam": "Asia/Ho_Chi_Minh", "thailand": "Asia/Bangkok", "indonesia": "Asia/Jakarta", "malaysia": "Asia/Kuala_Lumpur",
    "pakistan": "Asia/Karachi", "bangladesh": "Asia/Dhaka", "dubai": "Asia/Dubai", "uae": "Asia/Dubai",
    "saudi arabia": "Asia/Riyadh", "israel": "Asia/Jerusalem", "egypt": "Africa/Cairo", "nigeria": "Africa/Lagos",
    "kenya": "Africa/Nairobi", "south africa": "Africa/Johannesburg", "australia": "Australia/Sydney",
    "new zealand": "Pacific/Auckland", "canada": "America/Toronto", "mexico": "America/Mexico_City",
    "brazil": "America/Sao_Paulo", "argentina": "America/Argentina/Buenos_Aires", "colombia": "America/Bogota",
    "peru": "America/Lima", "chile": "America/Santiago", "taiwan": "Asia/Taipei", "hong kong": "Asia/Hong_Kong",
}
_ZONES: dict = {}


def _zone(place: str):
    import zoneinfo
    p = re.sub(r"^(?:the\s+)?", "", place.strip().lower())
    if p in _PLACES:
        return zoneinfo.ZoneInfo(_PLACES[p])
    if not _ZONES:
        for z in zoneinfo.available_timezones():
            city = z.split("/")[-1].replace("_", " ").lower()
            if "/" in z and not z.startswith(("Etc/", "SystemV/", "US/")):
                _ZONES.setdefault(city, z)
    z = _ZONES.get(p)
    return zoneinfo.ZoneInfo(z) if z else None


def _world_time(t: str):
    m = re.fullmatch(r"(?:what(?:'s| is) the )?(?:current )?time (?:is it |right now |now )?in (.+?)(?: right now| now)?|"
                     r"what time (?:is it |it is )?(?:right now |now )?in (.+?)(?: right now| now)?", t)
    if not m:
        return None
    place = (m.group(1) or m.group(2)).strip()
    try:
        tz = _zone(place)
    except Exception:
        tz = None
    if tz is None:
        return None
    now = datetime.datetime.now(tz)
    here = datetime.datetime.now()
    day = "" if now.date() == here.date() else f" on {now.strftime('%A')}"
    s = f"It's {now.strftime('%I:%M %p').lstrip('0')}{day} in {place.title() if len(place) > 3 else place.upper()}."
    _last("world_time", {"place": place})
    return (s, s)


_CUR = {"dollar": "USD", "dollars": "USD", "usd": "USD", "buck": "USD", "bucks": "USD", "us dollars": "USD",
        "euro": "EUR", "euros": "EUR", "eur": "EUR", "pound": "GBP", "pounds": "GBP", "quid": "GBP", "gbp": "GBP",
        "british pounds": "GBP", "yen": "JPY", "japanese yen": "JPY", "jpy": "JPY", "canadian dollars": "CAD",
        "canadian dollar": "CAD", "cad": "CAD", "australian dollars": "AUD", "australian dollar": "AUD", "aud": "AUD",
        "peso": "MXN", "pesos": "MXN", "mexican pesos": "MXN", "rupee": "INR", "rupees": "INR", "inr": "INR",
        "yuan": "CNY", "rmb": "CNY", "won": "KRW", "franc": "CHF", "francs": "CHF", "swiss francs": "CHF",
        "real": "BRL", "reais": "BRL", "krona": "SEK", "kronor": "SEK", "zloty": "PLN", "lira": "TRY",
        "rand": "ZAR", "new zealand dollars": "NZD", "hong kong dollars": "HKD", "singapore dollars": "SGD",
        "philippine pesos": "PHP"}
_CUR_RX = "|".join(sorted((re.escape(k) for k in _CUR), key=len, reverse=True))
_NUM_RX = r"(\d+(?:[.,]\d+)?|a|one|ten|a hundred|a thousand|hundred|thousand)"
_NUM_WORDS = {"a": 1, "one": 1, "ten": 10, "a hundred": 100, "hundred": 100, "a thousand": 1000, "thousand": 1000}


def _money(raw: str):
    t2 = re.sub(r"^\W*(?:(?:hey |ok |okay )?jarvis\W+)?", "", (raw or "").lower())
    t2 = re.sub(r"[$]\s*([\d.,]+)", r"\1 dollars", t2)
    t2 = re.sub(r"[€]\s*([\d.,]+)", r"\1 euros", t2)
    t2 = re.sub(r"[£]\s*([\d.,]+)", r"\1 pounds", t2)
    t2 = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t2)            # (1,000 -> 1000)
    t2 = re.sub(r"[^\w\s.']", " ", t2).replace("?", " ")
    t2 = re.sub(r"\s+", " ", t2).strip(" .")
    t2 = re.sub(r"^(?:can you |could you |please )+", "", t2)
    m = re.fullmatch(r"(?:convert |how much is |what(?:'s| is) |how many (?:" + _CUR_RX + r") (?:is|are) )?" + _NUM_RX +
                     r" (" + _CUR_RX + r") (?:in|to|into|in to|as) (" + _CUR_RX + r")", t2)
    if not m:
        return None
    n = m.group(1).replace(",", ".")
    amt = float(_NUM_WORDS.get(n, n)) if n in _NUM_WORDS else float(n)
    a, b = _CUR[m.group(2)], _CUR[m.group(3)]
    if a == b:
        return None
    rate = None
    for url in (f"https://api.frankfurter.dev/v1/latest?base={a}&symbols={b}",
                f"https://api.frankfurter.app/latest?from={a}&to={b}"):
        try:
            rate = float(_get_json(url)["rates"][b])
            break
        except Exception as e:
            print(f"[NoAI+] exchange rate ({url.split('/')[2]}): {e}")
    if rate is None:
        r = "I couldn't get today's exchange rate. Check your internet."
        return (r, r)
    out = amt * rate
    fmt = (lambda v: f"{v:,.0f}") if b in ("JPY", "KRW") else (lambda v: f"{v:,.2f}")
    s = f"{fmt(amt) if amt != int(amt) else int(amt)} {a} is about {fmt(out)} {b}."
    _last("currency", {"from": a, "to": b, "amount": amt})
    return (s, s)


def _define(t: str):
    m = re.fullmatch(r"(?:define|definition of|what(?:'s| is) the (?:definition|meaning) of|meaning of|"
                     r"what does (?:the word )?(.+?) mean|look up the (?:word|definition of))\s*(?:the word\s+)?(.*)", t)
    if not m:
        return None
    word = (m.group(1) or m.group(2) or "").strip()
    if not word or len(word.split()) > 3:
        return None
    try:
        data = _get_json(f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(word)}")
        mean = data[0]["meanings"][0]
        d = mean["definitions"][0]["definition"].rstrip(".")
        s = f"{word.capitalize()}, {mean.get('partOfSpeech', '')}: {d}.".replace(", :", ":")
    except Exception as e:
        print(f"[NoAI+] dictionary: {e}")
        s = f"I couldn't find '{word}' in the dictionary."
    _last("define", {"word": word})
    return (s, s)


_NOT_TOPICS = re.compile(r"^(?:my|your|our|his|her|their|it|that|this|these|those|the time|the date|the weather|today|"
                         r"tomorrow|up|going on|happening|wrong|next|playing|on|new|left|the plan|the point|the matter|"
                         r"you|i|we|he|she|they|there|here|a good|the best|the worst|better|how)\b")


def _sentences(text: str, n: int = 2) -> str:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z])", (text or "").strip())
    out = " ".join(parts[:n]).strip()
    return out if len(out) < 420 else out[:400].rsplit(" ", 1)[0] + "..."


def _wiki(t: str):
    m = re.fullmatch(r"(?:who|what)(?:'s|s| is| was| are| were)\s+(.+?)|(?:tell me|what do you know) about\s+(.+?)|"
                     r"(?:wikipedia|wiki)\s+(.+?)|(?:look up|search) (.+?) on wikipedia", t)
    if not m:
        return None
    topic = next(g for g in m.groups() if g).strip()
    topic = re.sub(r"^(?:a|an)\s+", "", topic)
    if _NOT_TOPICS.match(topic) or len(topic) < 2 or len(topic.split()) > 6 or re.search(r"\d", topic):
        return None
    try:
        found = _get_json("https://en.wikipedia.org/w/api.php?action=opensearch&limit=1&namespace=0&format=json"
                          f"&search={quote_plus(topic)}")
        title = (found[1] or [None])[0]
        import difflib
        bare = re.sub(r"^the\s+", "", topic)
        if not title or difflib.SequenceMatcher(None, bare, re.sub(r"^the\s+", "", title.lower())).ratio() < 0.6:
            return None                                    # (a far-off page would be a confident wrong answer)
        page = _get_json(f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'))}")
    except Exception as e:
        print(f"[NoAI+] wikipedia: {e}")
        r = "I couldn't reach Wikipedia. Check your internet."
        return (r, r)
    _last("wikipedia", {"topic": topic, "title": title})
    if page.get("type") == "disambiguation":
        r = f"'{title}' could mean a few things on Wikipedia. Try saying it more exactly."
        return (r, r)
    extract = page.get("extract") or ""
    if not extract:
        return None
    say = "From Wikipedia: " + _sentences(extract, 2)
    return (f"From Wikipedia ({title}): {extract}", say)


# ── 5. small talk ───────────────────────────────────────────────────────────────────────────────────────────────
_JOKES = [
    "I told my computer I needed a break. It said, no problem, I'll go to sleep.",
    "Why did the scarecrow win an award? He was outstanding in his field.",
    "I'm reading a book about anti-gravity. It's impossible to put down.",
    "Why don't skeletons fight each other? They don't have the guts.",
    "Parallel lines have so much in common. It's a shame they'll never meet.",
    "Why did the gamer bring a ladder? To reach the next level.",
    "I would tell you a UDP joke, but you might not get it.",
    "Why was the computer cold? It left its Windows open.",
    "What do you call a fake noodle? An impasta.",
    "Why can't a bicycle stand up on its own? It's two tired.",
    "There are 10 kinds of people: those who understand binary, and those who don't.",
    "I asked the Wi-Fi for a joke. The connection was weak, so it didn't land.",
    "Why did the keyboard break up with the mouse? It felt like it was always being clicked on.",
    "What's a computer's favourite snack? Microchips.",
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "What did the ocean say to the beach? Nothing, it just waved.",
    "Why did the math book look sad? It had too many problems.",
    "I only know 25 letters of the alphabet. I don't know y.",
    "Why don't eggs tell jokes? They'd crack each other up.",
    "What do you call a bear with no teeth? A gummy bear.",
]
_last_joke = [-1]


def _joke() -> str:
    i = random.choice([n for n in range(len(_JOKES)) if n != _last_joke[0]])
    _last_joke[0] = i
    return _JOKES[i]


def what_works() -> tuple[str, str]:
    full = ("In Keyless mode I can still: play music (\"play Drake\", \"play my gym playlist\", pause, skip, repeat), "
            "change the volume and brightness, open and close apps, games and websites, search Google and YouTube, "
            "set timers, alarms and reminders, keep lists, check the weather, the time anywhere and your calendar, "
            "do maths and conversions, money too, look things up on Wikipedia and in the dictionary, tell you about "
            "your PC (battery, CPU, RAM, space, internet), type, copy, paste, move and minimize windows, open "
            "folders and Windows settings, take screenshots, lock or sleep the PC, and tell a joke.")
    say = ("Music, volume, apps and websites, Google and YouTube searches, timers, alarms, reminders, lists, "
           "weather, maths, Wikipedia, your PC's stats, typing and windows. The full list is on screen.")
    return full, say


def _small_talk(t: str, raw: str):
    r0 = re.sub(r"[^\w\s']", " ", (raw or "").lower())
    r0 = re.sub(r"\s+", " ", r0).strip()
    r0 = re.sub(r"^(?:hey |ok |okay |yo )?(?:jarvis|jervis)\s*", "", r0).strip() or "hi"
    r0 = re.sub(r"\s+(?:jarvis|sir|buddy|bro|man|dude)$", "", r0)
    if re.fullmatch(r"(?:hi|hello|hey|hey there|hi there|hello there|yo|sup|what'?s up|wassup|whats good|howdy|hiya|"
                    r"good (?:morning|afternoon|evening|day))", r0):
        h = datetime.datetime.now().hour
        part = "morning" if h < 12 else ("afternoon" if h < 18 else "evening")
        s = f"Good {part}, sir." if r0.startswith("good") or random.random() < 0.5 else random.choice(
            ["Hello, sir.", "Hey. What do you need?", "Right here, sir."])
        return ("hello", s)
    if re.fullmatch(r"how are (?:you|ya|u)(?: doing| today)?|how'?s it going|how (?:have you|you) been|you good|"
                    r"how'?re you|how are things|how'?s your day(?: going)?|what'?s new with you", r0):
        return ("how are you", random.choice(["All systems running, sir.", "Doing well, sir. What do you need?",
                                              "Running smoothly. What can I do?"]))
    if re.fullmatch(r"(?:thanks|thank you|thank u|thx|ty|cheers|appreciate it|much appreciated|thanks a lot|"
                    r"thank you so much|thanks man|thanks buddy)(?: so much| a lot)?", r0):
        try:
            import attitude
            s = attitude.thanks_line("You're welcome.")
        except Exception:
            s = "You're welcome."
        return ("you're welcome", s)
    if re.fullmatch(r"(?:good job|nice job|great job|well done|nice work|good work|nice one|perfect|awesome|"
                    r"you'?re (?:the best|awesome|great)|good boy|love you|i love you)", r0):
        return ("thanked", random.choice(["Thank you, sir.", "Happy to help.", "Anytime, sir."]))
    if re.fullmatch(r"who are you|what are you|what(?:'s| is) your name|who am i talking to|introduce yourself", r0):
        return ("who am I", "I'm Jarvis, your assistant on this PC. Keyless mode is on, so I'm running on my instant "
                            "commands.")
    if re.fullmatch(r"(?:tell me|say|give me|know|got) (?:a |another |one more |any )?(?:joke|jokes|funny joke|dad joke)"
                    r"|(?:make me laugh|joke|another (?:one|joke))|do you know any jokes", r0):
        j = _joke()
        _last("joke", {})
        return (j, j)
    if re.fullmatch(r"what (?:can|else can|do) you do|what (?:commands|things) (?:can i say|do you know|work)|"
                    r"what can i (?:say|ask(?: you)?)|help|help me|what works(?: in (?:no ai|key[ -]?less) mode)?|"
                    r"what (?:can|do) you do (?:in|without) (?:no ai mode|key[ -]?less mode|a key|the ai|ai)", r0):
        _last("jarvis_info", {"action": "no_ai_help"})
        return what_works()
    return None


# ── 6. PC info ──────────────────────────────────────────────────────────────────────────────────────────────────
def _gb(n: float) -> str:
    return f"{n / 2**30:.0f} GB" if n >= 10 * 2**30 else f"{n / 2**30:.1f} GB"


def _local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))                  # (nothing is sent: it only picks the network card)
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def _online() -> bool:
    for host in (("1.1.1.1", 443), ("8.8.8.8", 53)):
        try:
            socket.create_connection(host, timeout=2).close()
            return True
        except OSError:
            continue
    return False


def _pc_info(t: str):
    import psutil
    if re.fullmatch(r"(?:what(?:'s| is) )?(?:my |the )?battery(?: level| percentage| percent| life| status| at)?|"
                    r"how much battery(?: do i have| is left| have i got)?(?: left)?|am i charging|"
                    r"is (?:my |the )?(?:pc|laptop|computer) charging|how(?:'s| is) (?:my |the )?battery", t):
        b = psutil.sensors_battery()
        if not b:
            s = "This PC doesn't have a battery. It's on wall power."
        else:
            left = ""
            if not b.power_plugged and b.secsleft not in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN):
                h, mnt = divmod(int(b.secsleft) // 60, 60)
                left = f", about {h} hours {mnt} minutes left" if h else f", about {mnt} minutes left"
            s = f"Battery's at {b.percent:.0f}%{', charging' if b.power_plugged else ''}{left}."
        _last("system_status", {"what": "battery"})
        return (s, s)
    if re.fullmatch(r"(?:what(?:'s| is) )?(?:my |the )?(?:cpu|processor)(?: usage| use| load| at)?|how much (?:cpu|processor)"
                    r"(?: am i using| is being used| is in use)?|how busy is my (?:cpu|pc|computer|processor)", t):
        s = f"Your CPU is at {psutil.cpu_percent(interval=0.5):.0f}%."
        _last("system_status", {"what": "cpu"})
        return (s, s)
    if re.fullmatch(r"(?:what(?:'s| is) )?(?:my |the )?(?:ram|memory)(?: usage| use| at)?|how much (?:ram|memory)"
                    r"(?: am i using| is being used| is in use| do i have(?: left| free)?| is (?:left|free))?", t):
        vm = psutil.virtual_memory()
        s = f"RAM is at {vm.percent:.0f}%: {_gb(vm.used)} of {_gb(vm.total)} used."
        _last("system_status", {"what": "ram"})
        return (s, s)
    if re.fullmatch(r"how much (?:storage|space|disk space|free space|room)(?: do i have| is left| have i got)?(?: left)?"
                    r"(?: on (?:my )?(?:pc|computer|c drive|drive|hard drive|ssd))?|(?:my |the )?(?:free space|storage left|"
                    r"disk space|storage)(?: left)?|is my (?:drive|disk|storage|pc) (?:full|almost full)", t):
        parts = []
        for p in psutil.disk_partitions(all=False):
            if "fixed" not in (p.opts or "") and "rw" not in (p.opts or ""):
                continue
            try:
                u = psutil.disk_usage(p.mountpoint)
            except Exception:
                continue
            parts.append(f"{p.mountpoint.rstrip(chr(92))} has {_gb(u.free)} free of {_gb(u.total)}")
        s = ("; ".join(parts[:4]) + ".") if parts else "I couldn't read your drives."
        _last("system_status", {"what": "disk"})
        return (s, s)
    if re.fullmatch(r"what(?:'s| is) my (?:local )?ip(?: address)?|my ip(?: address)?", t):
        s = f"Your PC's address on this network is {_local_ip()}."
        _last("system_status", {"what": "ip"})
        return (s, s)
    if re.fullmatch(r"is (?:my |the )?(?:internet|wi-?fi|wifi|connection) (?:working|down|up|on|out|ok|okay)|"
                    r"am i (?:online|connected)(?: to the internet)?|do i have (?:internet|wi-?fi|wifi)|"
                    r"(?:check|test) (?:my |the )?(?:internet|connection)(?: connection)?|is the wifi working", t):
        s = "Yes, you're online." if _online() else "No, I can't reach the internet from here."
        _last("system_status", {"what": "internet"})
        return (s, s)
    if re.fullmatch(r"how long (?:has|have) (?:my |the |this )?(?:pc|computer|laptop) been (?:on|running|up)|"
                    r"(?:my |the |pc |computer )*uptime|when did (?:i|my pc) (?:turn on|start|boot)(?: my pc| up)?", t):
        secs = int(time.time() - psutil.boot_time())
        d, rem = divmod(secs, 86400)
        h, rem = divmod(rem, 3600)
        mnt = rem // 60
        span = (f"{d} day{'s' if d != 1 else ''}, " if d else "") + (f"{h} hour{'s' if h != 1 else ''} and " if h or d
                                                                     else "") + f"{mnt} minute{'s' if mnt != 1 else ''}"
        s = f"Your PC has been on for {span}."
        _last("system_status", {"what": "uptime"})
        return (s, s)
    if re.fullmatch(r"how(?:'s| is) my (?:pc|computer|laptop|system) (?:doing|running|holding up)|(?:pc|computer|system) "
                    r"(?:status|stats|health)|(?:check|give me) (?:my )?(?:pc|computer|system) (?:status|stats)", t):
        vm = psutil.virtual_memory()
        try:
            free = _gb(psutil.disk_usage("C:\\").free)
        except Exception:
            free = "?"
        s = (f"CPU {psutil.cpu_percent(interval=0.5):.0f}%, RAM {vm.percent:.0f}%, {free} free on C, "
             f"{'online' if _online() else 'offline'}.")
        b = psutil.sensors_battery()
        if b:
            s = s[:-1] + f", battery {b.percent:.0f}%."
        _last("system_status", {})
        return (s, s)
    return None


# ── 7. keys, windows, folders, settings ─────────────────────────────────────────────────────────────────────────
_KEYS = [
    (r"copy(?: (?:that|this|it|the text|what'?s selected))?", "ctrl+c", "Copied."),
    (r"paste(?: (?:it|that|this|it in|that in))?", "ctrl+v", "Pasted."),
    (r"cut(?: (?:that|this|it))?", "ctrl+x", "Cut."),
    (r"select (?:all|everything)", "ctrl+a", "Selected everything."),
    (r"undo(?: (?:that|it|this))?|control z|ctrl z", "ctrl+z", "Undone."),
    (r"redo(?: (?:that|it|this))?", "ctrl+y", "Redone."),
    (r"save(?: (?:it|this|that|the file|my work|my file))?", "ctrl+s", "Saved."),
    (r"(?:open )?(?:a )?new tab", "ctrl+t", "New tab."),
    (r"close (?:this|the|that) tab", "ctrl+w", "Closed the tab."),
    (r"(?:reopen|bring back|restore) (?:the |that )?(?:last )?(?:closed )?tab(?: i closed)?", "ctrl+shift+t", "Reopened it."),
    (r"(?:refresh|reload)(?: (?:the|this) page| it)?", "f5", "Refreshed."),
    (r"(?:press|hit) enter|enter", "enter", "Done."),
    (r"(?:press|hit) (?:escape|esc)", "esc", "Done."),
    (r"(?:press|hit) (?:space|the space ?bar|spacebar)", "space", "Done."),
    (r"(?:press|hit) (?:tab)", "tab", "Done."),
    (r"(?:press|hit) (?:backspace|back space|delete)", "backspace", "Done."),
    (r"zoom in", "ctrl+=", "Zoomed in."),
    (r"zoom out", "ctrl+-", "Zoomed out."),
    (r"(?:reset (?:the )?zoom|zoom (?:back )?to normal)", "ctrl+0", "Zoom reset."),
    (r"(?:alt tab|switch (?:windows|back)|go to the last window|previous window)", "alt+tab", "Switched."),
    (r"(?:go )?full ?screen|make (?:it|this) full ?screen|exit full ?screen", "f11", "Done."),
    (r"find (?:on|in) (?:the |this )?page", "ctrl+f", "Find is open."),
]
_SETTINGS = {
    "wifi": "ms-settings:network-wifi", "wi fi": "ms-settings:network-wifi", "wi-fi": "ms-settings:network-wifi",
    "network": "ms-settings:network", "internet": "ms-settings:network", "bluetooth": "ms-settings:bluetooth",
    "sound": "ms-settings:sound", "audio": "ms-settings:sound", "volume": "ms-settings:sound",
    "display": "ms-settings:display", "screen": "ms-settings:display", "monitor": "ms-settings:display",
    "notification": "ms-settings:notifications", "notifications": "ms-settings:notifications",
    "windows update": "ms-settings:windowsupdate", "update": "ms-settings:windowsupdate",
    "updates": "ms-settings:windowsupdate", "apps": "ms-settings:appsfeatures", "storage": "ms-settings:storagesense",
    "battery": "ms-settings:batterysaver", "power": "ms-settings:powersleep", "mouse": "ms-settings:mousetouchpad",
    "keyboard": "ms-settings:typing", "privacy": "ms-settings:privacy", "personalization": "ms-settings:personalization",
    "personalisation": "ms-settings:personalization", "background": "ms-settings:personalization-background",
    "wallpaper": "ms-settings:personalization-background", "theme": "ms-settings:themes", "themes": "ms-settings:themes",
    "taskbar": "ms-settings:taskbar", "default apps": "ms-settings:defaultapps", "startup": "ms-settings:startupapps",
    "startup apps": "ms-settings:startupapps", "account": "ms-settings:yourinfo", "accounts": "ms-settings:yourinfo",
    "time": "ms-settings:dateandtime", "date": "ms-settings:dateandtime", "date and time": "ms-settings:dateandtime",
    "language": "ms-settings:regionlanguage", "gaming": "ms-settings:gaming-gamebar", "game mode": "ms-settings:gaming-gamemode",
    "night light": "ms-settings:nightlight", "focus assist": "ms-settings:quiethours", "vpn": "ms-settings:network-vpn",
    "printer": "ms-settings:printers", "printers": "ms-settings:printers", "microphone": "ms-settings:privacy-microphone",
    "camera": "ms-settings:privacy-webcam", "webcam": "ms-settings:privacy-webcam", "": "ms-settings:",
}
_FOLDERS = {"downloads": "downloads", "download": "downloads", "documents": "documents", "docs": "documents",
            "desktop": "desktop", "pictures": "pictures", "photos": "pictures", "music": "music", "videos": "videos"}


def _press(keys: str, ok: str):
    from actions import direct_control as dc
    _last("keyboard", {"keys": keys})
    r = dc.keyboard(keys=keys)
    return (ok, None) if r == "Done." else (r, r)


def _keys_windows(t: str, raw: str):
    from actions import direct_control as dc
    # type: keep the words as said (capitals, punctuation), only "Jarvis," and "type" taken off
    m = re.fullmatch(r"\W*(?:(?:hey |ok |okay )?jarvis\W+)?(?:(?:can you|could you|please|now)\s+)*type(?:\s+out|\s+in)?"
                     r"\s+(.+?)(?:[\s,.]+and (?:then )?(?:press|hit) (enter|send))?[\s.]*", raw or "", re.I | re.S)
    if m and re.match(r"(?:can you |could you |please |now )*type\b", t):
        text = m.group(1).strip().strip('"').rstrip(".")
        if text:
            _last("keyboard", {"text": text, "press_enter": bool(m.group(2))})
            r = dc.keyboard(text=text, press_enter=bool(m.group(2)))
            return ("Typed it.", None) if r == "Done." else (r, r)
    for rx, keys, ok in _KEYS:
        if re.fullmatch(rx, t):
            return _press(keys, ok)
    m = re.fullmatch(r"(minimi[sz]e|maximi[sz]e|shrink|make (?:it|this) (?:big|bigger|smaller))(?: (?:this|it|that|the|"
                     r"this|current))?(?: window| app)?", t)
    if m:
        act = "minimize" if m.group(1).startswith(("mini", "shrink")) or m.group(1).endswith("smaller") else "maximize"
        _last("window", {"action": act})
        return (dc.window(act), None)
    m = re.fullmatch(r"(?:snap|move|put|push)(?: (?:this|it|that|the) ?(?:window)?)? (?:to )?(?:the )?(left|right)"
                     r"(?: side| half)?(?: of (?:the|my) screen)?", t)
    if m:
        _last("window", {"action": f"snap_{m.group(1)}"})
        return (dc.window(f"snap_{m.group(1)}"), None)
    m = re.fullmatch(r"(?:open|show me|go to|pull up|bring up)\s+(?:my |the )?(downloads?|documents|docs|desktop|pictures|"
                     r"photos|music|videos)(?: folder)?", t)
    if m:
        target = _FOLDERS[m.group(1)]
        _last("open_target", {"target": target})
        return (dc.open_target(target=target), None)
    m = re.fullmatch(r"(?:open|show me|go to|pull up|bring up|take me to)\s+(?:the |my )?(?:windows\s+)?(.*?)\s*settings?|"
                     r"(?:open|show me|go to|pull up|bring up)\s+(?:the |my )?settings (?:for|on) (?:the |my )?(.+)", t)
    if m:
        what = (m.group(1) if m.group(1) is not None else m.group(2) or "").strip()
        uri = _SETTINGS.get(what)
        if uri is not None:
            _last("open_target", {"target": uri})
            dc.open_target(target=uri)
            return (f"Opened {what + ' ' if what else ''}settings.".replace("Opened  ", "Opened "), None)
    if re.fullmatch(r"(?:open|show me|pull up)\s+(?:the\s+)?control panel", t):
        import subprocess
        subprocess.Popen(["control"])
        _last("open_target", {"target": "control panel"})
        return ("Opened Control Panel.", None)
    m = re.fullmatch(r"(?:switch|swap|go|change|flip|jump) (?:over )?(?:back )?to (?:the |my )?(.+?)(?: window| app)?|"
                     r"(?:bring up|show me|focus(?: on)?) (?:the |my )?(.+?) window", t)
    if m:
        name = (m.group(1) or m.group(2)).strip()
        if name and name not in ("it", "that", "this", "sleep", "bed", "the next song", "next", "dark mode",
                                 "light mode") and not re.search(r"\b(?:mode|song|track|monitor|screen)\b", name):
            r = dc.window("focus", title=name)
            low = str(r).lower()
            if not any(w in low for w in ("no window", "couldn't", "not found", "no matching")):
                _last("window", {"action": "focus", "title": name})
                return (r, None)
            return _qc().try_quick(f"open {name}")          # (not open yet: open it)
    return None


# ── 1. close wording: match by meaning ──────────────────────────────────────────────────────────────────────────
# (phrase it runs, ask first?, other ways to say it). Every phrase it runs is one the instant commands (or this
# file) really answer. The other wordings are there because meaning alone mixes up opposites ("make it louder"
# came out closest to "turn the volume down"): with both directions spelled out, the right one wins clearly.
CANON = [
    ("pause my music", False, "stop the music|pause the song|stop playing music|pause spotify"),
    ("resume the music", False, "keep playing|unpause the music|start the music again|carry on playing"),
    ("skip this song", False, "next song|next track|skip|play the next one|skip to the next song"),
    ("previous song", False, "go back a song|last track|play the one before|play the song before this"),
    ("what's playing", False, "what song is this|what am i listening to|what's this song called|name this song"),
    ("put this song on repeat", False, "loop this song|repeat this track|keep playing this song"),
    ("turn repeat off", False, "stop repeating|stop looping the song"),
    ("play my liked songs", False, "play my favourite songs|shuffle my saved music"),
    ("turn the volume up", False, "make it louder|louder|crank the volume|raise the volume|increase the volume|"
                                  "turn it up|pump up the volume"),
    ("turn the volume down", False, "make it quieter|quieter|lower the volume|decrease the volume|turn it down|"
                                    "it's too loud"),
    ("mute", False, "silence the sound|turn the sound off|mute the volume|mute my pc"),
    ("unmute", False, "turn the sound back on|unmute the volume|bring the sound back"),
    ("what's the volume", False, "how loud is it|what's the volume at|what volume am i on"),
    ("turn the brightness up", False, "make the screen brighter|brighter|raise the brightness|it's too dark"),
    ("turn the brightness down", False, "make the screen darker|dimmer|dim the screen|lower the brightness|"
                                        "it's too bright"),
    ("what time is it", False, "what's the time|tell me the time|current time"),
    ("what's the date", False, "what day is it|what's today's date|what is today"),
    ("what's the weather", False, "how hot is it outside|what's the temperature|is it cold outside|"
                                  "what's it like outside"),
    ("is it going to rain", False, "will it rain today|do i need an umbrella"),
    ("take a screenshot", False, "grab a screenshot|screenshot my screen|capture the screen"),
    ("minimize everything", False, "hide all my windows|show the desktop|clear my screen|minimize all windows"),
    ("bring my windows back", False, "restore my windows|unhide my windows|put my windows back"),
    ("dark mode", False, "switch to dark mode|make windows dark|turn on dark theme"),
    ("light mode", False, "switch to light mode|make windows light|turn on light theme"),
    ("what's on my calendar today", False, "what's my schedule today|do i have anything today|my agenda today"),
    ("what's on my shopping list", False, "read my shopping list|what do i need to buy"),
    ("start a stopwatch", False, "start timing|start the stopwatch"),
    ("stop the stopwatch", False, "stop timing|how long has the stopwatch been going"),
    ("cancel the timer", False, "stop the timer|turn off the timer|kill the timer"),
    ("how much time is left on the timer", False, "how long is left on my timer|timer status"),
    ("flip a coin", False, "toss a coin|heads or tails"), ("roll a dice", False, "roll a die|throw a dice"),
    ("turn on do not disturb", False, "no notifications|silence my notifications|focus mode on"),
    ("turn off do not disturb", False, "notifications back on|turn off focus mode"),
    ("open spotify", False, "launch spotify|start spotify"), ("what's new", False, "what changed in the update"),
    ("what did you just do", False, "what just happened|what did you do"),
    ("how was my week", False, "my weekly recap|recap my week"),
    ("what's my battery", False, "how much battery is left|how much juice does my laptop have|battery level"),
    ("how much ram am I using", False, "how much memory is free|memory usage|ram usage"),
    ("how much storage do I have left", False, "how much space is left|is my drive full|free disk space"),
    ("is my internet working", False, "is the wifi down|am i online|is the internet down"),
    ("how long has my pc been on", False, "pc uptime|when did i turn my computer on"),
    ("how's my pc doing", False, "pc status|computer stats|how is my computer running"),
    ("open my downloads folder", False, "show my downloads|go to downloads"),
    ("open settings", False, "open windows settings|show me the settings"),
    ("open bluetooth settings", False, "bluetooth settings"), ("open wifi settings", False, "wifi settings"),
    ("tell me a joke", False, "tell me something funny|make me laugh|say a joke"),
    ("what can you do", False, "what are you able to do|what commands work|help"),
    ("minimize this window", False, "hide this window|shrink this window"),
    ("maximize this window", False, "make this window bigger|make this window full size"),
    ("new tab", False, "open a new tab"), ("close this tab", False, "close the current tab|get rid of this tab"),
    ("refresh the page", False, "reload this page|reload the page"), ("copy", False, "copy that|copy the text"),
    ("paste", False, "paste it|paste that in"),
    ("lock my pc", True, "lock the computer|lock my screen"),
    ("put the pc to sleep", True, "go to sleep pc|sleep the computer"),
    ("turn off keyless mode", True, "turn the ai back on|use the ai again"),
    ("report a bug", False, "send a bug report|something's broken"),
]
_HIGH, _MID, _LOW, _GAP = 0.86, 0.83, 0.74, 0.03   # (bge-small cosine; checked in noai_more_test.py)
# Opposites: if the words point the other way ("screen is too bright" came out as brightness UP), it switches to the
# other one and asks instead of running.
_OPPOSITE = {"turn the volume up": "turn the volume down", "turn the brightness up": "turn the brightness down",
             "resume the music": "pause my music", "skip this song": "previous song", "dark mode": "light mode",
             "bring my windows back": "minimize everything", "turn on do not disturb": "turn off do not disturb",
             "unmute": "mute", "maximize this window": "minimize this window"}
_OPPOSITE.update({v: k for k, v in list(_OPPOSITE.items())})
_UP = re.compile(r"\b(?:louder|up|raise|increase|brighter|brighten|higher|more|boost|too (?:dark|quiet|dim|low|soft))\b")
_DOWN = re.compile(r"\b(?:quieter|down|lower|decrease|dim|dimmer|darker|less|softer|reduce|too (?:bright|loud|high))\b")
_DIRECTION = {"turn the volume up": _UP, "turn the brightness up": _UP, "turn the volume down": _DOWN,
              "turn the brightness down": _DOWN}
_ABOUT_HIM = {"what can you do", "what did you just do", "tell me a joke"}   # ("what's YOUR favourite song" once
#                                                     came out as "play my liked songs": a question about him only asks)
_vecs = {"v": None, "owner": []}
_vlock = threading.Lock()


def _canon_vecs():
    with _vlock:
        if _vecs["v"] is None:
            import memory_vectors
            texts, owner = [], []
            for i, (phrase, _ask, more) in enumerate(CANON):
                for w in [phrase] + [x for x in more.split("|") if x]:
                    texts.append(w)
                    owner.append(i)
            _vecs["v"] = memory_vectors._norm(list(memory_vectors._model().query_embed(texts)))
            _vecs["owner"] = owner
    return _vecs["v"], _vecs["owner"]


def closest(text: str):
    """(score, phrase, ask_first, gap) of the instant command closest in meaning, or None. gap = how far ahead of the
    next-closest DIFFERENT command it is (a small gap means it isn't sure which one)."""
    t = _qc()._clean(text or "")
    if not t or len(t.split()) > 14:
        return None
    try:
        import memory_vectors
        q = memory_vectors._norm(list(memory_vectors._model().query_embed([t])))[0]
        vecs, owner = _canon_vecs()
        sims = vecs @ q
    except Exception as e:
        print(f"[NoAI+] meaning match unavailable: {e}")
        return None
    best = {}
    for s, i in zip(sims.tolist(), owner):
        if s > best.get(i, -1.0):
            best[i] = s
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    (i, s), s2 = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0.0)
    return float(s), CANON[i][0], CANON[i][1], float(s - s2)


def _check(text: str, phrase: str) -> tuple[str, bool]:
    """(phrase, sure enough to run). The words pointing the other way switch it to the opposite (and only ask);
    a question about him ("your", "you") only asks."""
    t = _qc()._clean(text or "")
    if phrase in _DIRECTION:
        mine, other = _DIRECTION[phrase], _DIRECTION[_OPPOSITE[phrase]]
        if other.search(t) and not mine.search(t):
            return _OPPOSITE[phrase], False
    if re.search(r"\b(?:you|your|yours|u)\b", t) and phrase not in _ABOUT_HIM:
        return phrase, False
    return phrase, True


def run_phrase(phrase: str):
    """Run one instant phrase the way it'd run if he'd said it."""
    qc = _qc()
    r = qc.try_quick(phrase)
    if r is None:
        r = instant(phrase)
    return r


_ACK = re.compile(r"(?:yes|yeah|yep|yup|ya|no|nope|nah|ok|okay|sure|cool|hmm+|huh|what|right|alright|fine|k)\W*", re.I)


def _meaning(text: str):
    if _ACK.fullmatch(_qc()._clean(text or "") or "x"):
        return None                                        # (a stray "yeah" never gets a "Did you mean...?")
    hit = closest(text)
    if not hit:
        return None
    score, phrase, ask, gap = hit
    print(f"[NoAI+] closest instant command to {text!r}: {phrase!r} ({score:.2f}, ahead by {gap:.2f})")
    phrase, sure = _check(text, phrase)
    if score >= _HIGH and gap >= _GAP and not ask and sure:
        r = run_phrase(phrase)
        if r is not None:
            return r
    if score >= _MID:
        def go():
            r = run_phrase(phrase)
            return (r[1] or r[0]) if r else "That didn't work."
        _qc().ask_yes(go)
        _last("did_you_mean", {"phrase": phrase})
        s = f"Did you mean \"{phrase}\"?"
        return (s, s)
    return None


# ── the whole thing ─────────────────────────────────────────────────────────────────────────────────────────────
def instant(text: str):
    """Items 2-7 (no meaning match). (done, say) or None."""
    raw = text or ""
    t = _qc()._clean(raw).strip(" .!?")
    if not t and not raw.strip():
        return None
    for step in (lambda: _small_talk(t, raw), lambda: _pc_info(t), lambda: _world_time(t), lambda: _money(raw),
                 lambda: _define(t), lambda: _search(t), lambda: _music(t), lambda: _keys_windows(t, raw),
                 lambda: _wiki(t)):
        try:
            r = step()
        except Exception as e:
            print(f"[NoAI+] ⚠ {e}")
            r = None
        if r is not None:
            return r
    return None


def handle(text: str, expanded: str = ""):
    """No AI mode only: everything above, then the meaning match. (done, say) or None."""
    import no_ai
    if not no_ai.on():
        return None
    for x in dict.fromkeys(s for s in (text, expanded) if s):
        r = instant(x)
        if r is not None:
            return r
    return _meaning(expanded or text)


def refusal(text: str) -> str:
    """Item 9: what he says when nothing fits. Names the closest thing that works, when there is one."""
    import no_ai
    hit = None
    try:
        hit = closest(text)
    except Exception:
        pass
    if hit and hit[0] >= _LOW:
        return f"I can't do that without the AI. The closest thing I can do is \"{hit[1]}\"."
    return no_ai.LINE + " Say \"what can you do\" to hear them."
