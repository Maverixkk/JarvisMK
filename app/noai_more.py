from __future__ import annotations

import datetime
import random
import re
import socket
import threading
import time
from urllib.parse import quote, quote_plus

_WEB = {"User-Agent": "JarvisDesktopAssistant/5.1 (Windows voice assistant)"}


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


_PLAY_VERB = (r"(?:play|put on|throw on|blast|bump|shuffle|listen to|i want to (?:hear|listen to)|let me hear|"
              r"can i (?:hear|get)|i wanna (?:hear|listen to))")
_ANY_MUSIC = re.compile(r"(?:some )?(?:music|songs?|tunes|something|anything|a song|a playlist|one of my playlists|"
                        r"a random playlist|something good|some good music|my music|my playlists?)")


def _is_game(x: str) -> bool:
    from actions import direct_control as dc
    try:
        if dc.epic_match(x)[0]:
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
        return None
    m = re.fullmatch(r"(?:add|put|throw)\s+(.+?)\s+(?:to|in|on|into)\s+(?:the|my)\s+queue|queue(?: up)?\s+(.+)", t)
    if m:
        q = re.sub(r"^(?:the song|song|track)\s+", "", (m.group(1) or m.group(2)).strip())
        return _spotify(action="queue", query=q)
    m = re.fullmatch(_PLAY_VERB + r"\s+(?:me\s+)?(.+?)(?:\s+on spotify)?(?:\s+on shuffle)?", t)
    if not m:
        return None
    x = m.group(1).strip()
    if len(x) < 2 or x in ("it", "this", "that", "them", "music", "my music", "the music", "again", "it again"):
        return None
    if re.fullmatch(r"(?:the |that |this )?(?:next|previous|last|same|other) (?:song|track|one)(?: again)?|"
                    r"(?:the )?(?:music|song|track|songs) again|(?:the )?one before(?: this)?|(?:the )?(?:last|previous) "
                    r"(?:song|track) again|(?:it|that|this) (?:again|back)|(?:it|that|this|the music) (?:louder|quieter)", x) \
            or re.search(r"\b(?:volume|brightness|sound up|sound down)\b", x):
        return None
    if re.fullmatch(r"(?:my |all my )?(?:liked|favou?rite|fav|saved|loved) (?:songs|music|tracks)|my likes", x):
        return _qc().try_quick("play my liked songs")
    if re.search(r"\b(?:a game|games?|with me|a round|on (?:roblox|steam|epic|xbox|ps5|switch))\b", x):
        return None
    if re.fullmatch(r"(?:it|dead|along|nice|fair|safe|cool|dumb|around|by ear|hard to get|the victim|pretend|"
                    r"it (?:cool|safe|by ear|straight|smart|down|off)|with (?:fire|it|that)|my cards right)", x):
        return None
    if _ANY_MUSIC.fullmatch(x):
        return _spotify(action="play", query="random", kind="my_playlist")
    if _is_game(x):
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
    if re.match(r"some\s", x):
        return _spotify(action="play", query=x[5:].strip(), kind="playlist")
    tr = re.fullmatch(r"(?:the\s+)?(?:song|track)\s+(.+)|(.+?)\s+by\s+(.+)", x)
    if tr:
        q = tr.group(1) or f"{tr.group(2)} {tr.group(3)}"
        return _spotify(action="play", query=q.strip(), kind="track")
    return _spotify(action="play", query=x, kind="track")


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
                     r"(?:search up|look up|search)\s+(?:for\s+)?(.+)|look\s+(.+?)\s+up", t)
    if m:
        what = next(g for g in m.groups() if g).strip()
        if re.search(r"\b(?:file|files|folder|document|my pc|my computer|this pc)\b", what) or len(what) < 2:
            return None
        _last("google_search", {"query": what})
        _open(f"https://www.google.com/search?q={quote_plus(what)}")
        return (f"Google results for '{what}' are open.", None)
    return None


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
    t2 = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t2)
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
            return None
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
    if re.fullmatch(r"(?:and )?you are|who (?:are|r) (?:you|u)|what are you|what(?:'s| is) your name|who am i talking to|introduce yourself", r0):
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


def _gb(n: float) -> str:
    return f"{n / 2**30:.0f} GB" if n >= 10 * 2**30 else f"{n / 2**30:.1f} GB"


def _local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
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
            return _qc().try_quick(f"open {name}")
    return None


_BR = r"(?:(?:the|my) )?(?:screen |monitor |display )?(?:brightness|brightness level)"
_BIT = r"(?: (?:a (?:little|bit|little bit|tad|touch)|some|a lot|way|more|a little more|a bit more))*"


def _brightness(t: str):
    t = re.sub(r"\s+(?:please|for me|now|right now|real quick)$", "", t)
    m = re.fullmatch(rf"(?:(?:set|put|change|make|turn|bring|drop|raise|lower) )?{_BR} (?:to |at |up to |down to )?"
                     r"(\d{1,3})(?: ?%| percent)?|(\d{1,3})(?: ?%| percent)? brightness|"
                     r"(?:set|put|make|turn) (?:the |my )?screen (?:brightness )?(?:to |at )(\d{1,3})(?: ?%| percent)?", t)
    if m:
        n = int(next(g for g in m.groups() if g))
        if n > 100:
            return None
        return _set_brightness(level=n, say=f"Brightness {n}%.")
    big = bool(re.search(r"\b(?:a lot|way)\b", t))
    up = re.fullmatch(rf"brighter{_BIT}|(?:turn|bump|crank|raise|increase|put|bring) (?:up )?{_BR}(?: up)?{_BIT}|"
                      rf"{_BR} up{_BIT}|brighten(?: up)?(?: (?:the|my) (?:screen|monitor|display))?(?: up)?{_BIT}|"
                      rf"make (?:the |my )?(?:screen|monitor|display) brighter{_BIT}|"
                      r"(?:the |my )?(?:screen|monitor|display) is (?:way |so |too |really )*(?:dark|dim)", t)
    down = re.fullmatch(rf"dimmer{_BIT}|dim (?:the |my )?(?:screen|monitor|display|brightness)(?: down)?{_BIT}|"
                        rf"(?:turn|bring|lower|decrease|reduce|drop|put) (?:down )?{_BR}(?: down)?{_BIT}|{_BR} down{_BIT}|"
                        rf"make (?:the |my )?(?:screen|monitor|display) (?:darker|dimmer|less bright){_BIT}|"
                        r"(?:the |my )?(?:screen|monitor|display) is (?:way |so |too |really )*bright", t)
    if up or down:
        step = 25 if big else 10
        return _set_brightness(change=step if up else -step, say="Brighter." if up else "Dimmer.")
    return None


def _set_brightness(level=None, change=None, say="Done."):
    from actions import direct_control as dc
    _last("brightness", {k: v for k, v in (("level", level), ("change", change)) if v is not None})
    try:
        _qc().note_level("brightness")
    except Exception:
        pass
    try:
        r = dc.brightness(level=level, change=change)
    except Exception as e:
        r = f"Couldn't change the brightness: {e}"
    return (say, None) if not _failed(str(r)) else (str(r), str(r))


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
_MORE_WAYS = {
    "turn the volume up": "i can't hear it|i can barely hear it|it's too quiet|make the sound louder|increase volume|"
                          "bump the volume up|pump it up|raise the sound|turn the sound up|more volume",
    "turn the volume down": "it's way too loud|softer|make it softer|bring the volume down|drop the volume|tone it down|turn the sound down|"
                            "that's too loud|less volume|lower the sound",
    "mute": "kill the sound|shut the sound off|cut the sound|go mute|silence my pc",
    "unmute": "unmute my pc|sound back on|turn the audio back on",
    "pause my music": "hold the music|stop the song|freeze the music|pause the track",
    "resume the music": "play the music again|continue the song|keep the music going|resume playing",
    "skip this song": "play the next song|go to the next track|next one please|skip it|skip the track",
    "previous song": "play the last song again|back one song|go back one|play the previous song|rewind a song",
    "what's playing": "who sings this|what's the name of this song|who is this artist",
    "cancel the timer": "never mind the timer|get rid of the timer|delete the timer|forget the timer",
    "how much time is left on the timer": "how much longer on the timer|is the timer almost done|time left on the timer",
    "start a stopwatch": "time how long this takes|start counting up|begin timing",
    "stop the stopwatch": "stop counting|end the stopwatch",
    "what time is it": "do you know what time it is|time please|what's the time now",
    "take a screenshot": "snap a pic of my screen|screen grab|print screen|take a picture of my screen",
    "minimize everything": "show me my desktop|get everything off my screen|hide everything",
    "minimize this window": "put this window away|send this to the taskbar",
    "maximize this window": "make this window full screen|make it fill the screen|expand this window",
    "report a bug": "i found a bug|there's a bug|jarvis is broken|this is bugged",
    "tell me a joke": "know any good jokes|got any jokes|cheer me up with a joke|say something funny",
    "what can you do": "what are you able to do|what do you know how to do|what are your commands|show me what you can do",
    "how much storage do I have left": "how full is my drive|how much disk space do i have",
    "is my internet working": "is my wifi working|check my connection|is the internet working",
    "open my downloads folder": "open my downloads|pull up my downloads|where are my downloads",
}
CANON = [(p, ask, more + ("|" + _MORE_WAYS[p] if p in _MORE_WAYS else "")) for p, ask, more in CANON]
CANON += [
    ("play some music", False, "put on some music|i want some music|put something on|play some songs|"
                               "i want to listen to music|play anything|music please"),
    ("what's the weather tomorrow", False, "weather for tomorrow|tomorrow's weather|forecast for tomorrow|"
                                           "what's it going to be like tomorrow"),
    ("do i need a jacket", False, "should i wear a coat|is it jacket weather|do i need a hoodie"),
    ("zoom in", False, "zoom in a bit|make the text bigger|zoom in more|make the page bigger"),
    ("zoom out", False, "zoom out a bit|make the text smaller|zoom out more|make the page smaller"),
    ("select all", False, "select everything|highlight everything|select the whole thing"),
    ("undo", False, "undo that|control z|undo the last thing i typed|undo my typing"),
    ("save", False, "save it|save this|save my work|save the file"),
    ("press enter", False, "hit enter|press return|press the enter key|hit the enter key"),
    ("go full screen", False, "make it full screen|full screen mode|fullscreen"),
    ("what's tomorrow's date", False, "what day is tomorrow|what's the date tomorrow"),
    ("what's my ip", False, "what's my ip address|show my ip|ip address"),
    ("open task manager", False, "show task manager|pull up task manager|what's using my cpu"),
]
_HIGH, _MID, _LOW, _GAP = 0.86, 0.83, 0.74, 0.03
_OPPOSITE = {"turn the volume up": "turn the volume down", "turn the brightness up": "turn the brightness down",
             "resume the music": "pause my music", "skip this song": "previous song", "dark mode": "light mode",
             "bring my windows back": "minimize everything", "turn on do not disturb": "turn off do not disturb",
             "unmute": "mute", "maximize this window": "minimize this window"}
_OPPOSITE.update({v: k for k, v in list(_OPPOSITE.items())})
_UP = re.compile(r"\b(?:louder|up|raise|increase|brighter|brighten|higher|more|boost|too (?:dark|quiet|dim|low|soft))\b")
_DOWN = re.compile(r"\b(?:quieter|down|lower|decrease|dim|dimmer|darker|less|softer|reduce|too (?:bright|loud|high))\b")
_DIRECTION = {"turn the volume up": _UP, "turn the brightness up": _UP, "turn the volume down": _DOWN,
              "turn the brightness down": _DOWN}
_ON = re.compile(r"\b(?:on|start|enable|activate|resume|unpause|continue|keep|again|back)\b")
_OFF = re.compile(r"\b(?:off|stop|disable|deactivate|end|pause|hold|kill|silence|no more|halt|freeze)\b")
_DIRECTION.update({
    "resume the music": _ON, "pause my music": _OFF,
    "unmute": re.compile(r"\b(?:unmute|back on|back|bring|on)\b"),
    "mute": re.compile(r"\b(?:mute|silence|off|kill|cut|shut)\b"),
    "turn on do not disturb": re.compile(r"\b(?:on|silence|mute|block|no(?: more)? notifications|focus|stop)\b"),
    "turn off do not disturb": re.compile(r"\b(?:off|back on|unsilence|unmute|again|allow)\b"),
    "skip this song": re.compile(r"\b(?:next|skip|forward|ahead|after)\b"),
    "previous song": re.compile(r"\b(?:previous|back|before|last|rewind|earlier)\b"),
    "dark mode": re.compile(r"\b(?:dark|darker|black|night)\b"),
    "light mode": re.compile(r"\b(?:light|lighter|white|day|bright)\b"),
    "minimize everything": re.compile(r"\b(?:minimi[sz]e|hide|clear|desktop|away)\b"),
    "bring my windows back": re.compile(r"\b(?:back|restore|unhide|return|bring)\b"),
    "maximize this window": re.compile(r"\b(?:maximi[sz]e|bigger|big|full|larger|expand)\b"),
    "minimize this window": re.compile(r"\b(?:minimi[sz]e|smaller|small|shrink|hide)\b"),
})
_ABOUT_HIM = {"what can you do", "what did you just do", "tell me a joke"}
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
    t = _qc()._clean(text or "")
    if phrase in _DIRECTION:
        mine, other = _DIRECTION[phrase], _DIRECTION[_OPPOSITE[phrase]]
        if other.search(t) and not mine.search(t):
            return _OPPOSITE[phrase], False
    if _ABOUT_HIM_RX.search(t) and phrase not in _ABOUT_HIM:
        return phrase, False
    return phrase, True


_ABOUT_HIM_RX = re.compile(r"\b(?:you|your|yours|yourself|u|ur)\b")


def closest_n(text: str, n: int = 2) -> list:
    t = _qc()._clean(text or "")
    if not t or len(t.split()) > 14:
        return []
    try:
        import memory_vectors
        q = memory_vectors._norm(list(memory_vectors._model().query_embed([t])))[0]
        vecs, owner = _canon_vecs()
        sims = (vecs @ q).tolist()
    except Exception:
        return []
    best = {}
    for s, i in zip(sims, owner):
        if s > best.get(i, -1.0):
            best[i] = s
    return [(float(s), CANON[i][0]) for i, s in sorted(best.items(), key=lambda kv: -kv[1])[:n]]


def ask_did_you_mean(said: str, phrase: str):
    if _NO_ASK[0]:
        return None

    def go():
        r = run_phrase(phrase)
        if r is not None and not _failed(str(r[0])):
            try:
                import noai_understand
                noai_understand.remember_yes(said, phrase)
                noai_understand.note(phrase, _qc().LAST, r[0])
            except Exception as e:
                print(f"[NoAI+] {e}")
        return (r[1] or r[0]) if r else "That didn't work."
    _qc().ask_yes(go, on_no=lambda: _offer_picks(said, phrase))
    _last("did_you_mean", {"phrase": phrase})
    s = f"Did you mean \"{phrase}\"?"
    return (s, s)


def run_phrase(phrase: str):
    qc = _qc()
    r = qc.try_quick(phrase)
    if r is None:
        r = instant(phrase)
    return r


_ACK = re.compile(r"(?:yes|yeah|yep|yup|ya|no|nope|nah|ok|okay|sure|cool|hmm+|huh|what|right|alright|fine|k)\W*", re.I)


def _meaning(text: str):
    if _ACK.fullmatch(_qc()._clean(text or "") or "x"):
        return None
    hit = closest(text)
    if not hit:
        return None
    score, phrase, ask, gap = hit
    print(f"[NoAI+] closest instant command to {text!r}: {phrase!r} ({score:.2f}, ahead by {gap:.2f})")
    phrase, sure = _check(text, phrase)
    t = _qc()._clean(text or "")
    if _ABOUT_HIM_RX.search(t) and phrase not in _ABOUT_HIM and score < _HIGH:
        return None
    if re.search(r"\b(?:than|like a|as a|kind of|type of|of a|of the sun|of my)\b", t):
        sure = False
    if re.search(r"\b(?:him|her|them|haters?|people|girls?|brother|sister|mom|mum|dad|friends?|kids?|"
                 r"everyone|everybody|someone|somebody|chat|drama|noise of|cool|dead)\b", t):
        return None
    if re.search(r"\b(?:is|are|was|were|been)\b", t) and not re.search(r"\btoo\b", t) and \
            not re.match(r"(?:what|whats|how|is|are|was|where|when|which|who)\b", t):
        sure = False
    if re.search(r"\b(?:shut ?down|shut off|power off|power down|restart|reboot|log ?off|log out|sign out|"
                 r"turn off (?:the |my )?(?:pc|computer|laptop))\b", t) and phrase not in ("lock my pc",
                                                                                         "put the pc to sleep"):
        return None
    if score >= _HIGH and gap >= _GAP and not ask and sure:
        r = run_phrase(phrase)
        if r is not None:
            return r
    if score >= _MID:
        return ask_did_you_mean(text, phrase)
    return None


_SIGNS = ("rock", "paper", "scissors")


def _plain_answers(t: str):
    import datetime
    import random
    today = datetime.date.today()
    m = re.fullmatch(r"(?:how many )?weeks (?:until|till|til|to|before) (christmas|xmas|new years?(?: day| eve)?)", t)
    if m:
        y = today.year
        if m.group(1) in ("christmas", "xmas"):
            day = datetime.date(y, 12, 25)
        elif "eve" in m.group(1):
            day = datetime.date(y, 12, 31)
        else:
            day = datetime.date(y + 1, 1, 1)
        if day < today:
            day = day.replace(year=y + 1)
        d = (day - today).days
        w, r = divmod(d, 7)
        name = "Christmas" if m.group(1) in ("christmas", "xmas") else ("New Year's Eve" if "eve" in m.group(1) else
                                                                         "New Year's Day")
        s = (f"{w} week{'s' if w != 1 else ''}" + (f" and {r} day{'s' if r != 1 else ''}" if r else "")
             + f" until {name}.") if d else f"It's {name} today."
        _last("days_until", {"what": name, "weeks": w, "days": r})
        return (s, s)
    if re.fullmatch(r"(?:how many )?days (?:are )?(?:left|remaining) (?:in|this) (?:the |this )?year|"
                    r"how many days (?:are )?left(?: this year)?", t):
        d = (datetime.date(today.year, 12, 31) - today).days
        s = f"{d} day{'s' if d != 1 else ''} left this year." if d else "Today's the last day of the year."
        _last("days_until", {"what": "the end of the year", "days": d})
        return (s, s)
    m = re.fullmatch(r"(?:what(?:s| is)? (?:a |the )?|how much (?:is )?(?:a |the )?|work out (?:a |the )?)?"
                     r"(?:(\d+(?:\.\d+)?) ?(?:%|percent) )?tip (?:on|for) (?:a )?\$?(\d+(?:\.\d+)?)(?: dollars?| bucks)?"
                     r"(?: bill| check)?(?: at (\d+(?:\.\d+)?) ?(?:%|percent))?", t)
    if m:
        bill = float(m.group(2))
        pct = float(m.group(1) or m.group(3) or 0)
        tips = [pct] if pct else [15, 20]
        parts = [f"{p:g}% is ${bill * p / 100:.2f} (${bill * (1 + p / 100):.2f} in all)" for p in tips]
        s = f"On ${bill:.2f}: " + ", ".join(parts) + "."
        _last("calculate", {"tip_on": bill, "percent": tips})
        return (s, s)
    m = re.fullmatch(r"(?:let'?s )?(?:play )?rock,? paper,? scissors(?:,? shoot)?"
                     r"(?:,? (?:i (?:pick|choose|throw|go) )?(rock|paper|scissors))?", t)
    if m:
        mine = random.choice(_SIGNS)
        theirs = m.group(1)
        if not theirs:
            s = f"{mine.capitalize()}."
        else:
            beats = {"rock": "scissors", "paper": "rock", "scissors": "paper"}
            res = "Draw." if mine == theirs else ("You win." if beats[theirs] == mine else "I win.")
            s = f"{mine.capitalize()}. {res}"
        _last("random_pick", {"game": "rock paper scissors", "pick": mine})
        return (s, s)
    if re.fullmatch(r"(?:just )?(?:say )?yes or no|(?:give me a )?(?:random )?yes or no(?: answer)?", t):
        s = random.choice(["Yes.", "No."])
        _last("random_pick", {"pick": s})
        return (s, s)
    m = re.fullmatch(r"how old (?:am i|would i be|is someone) if (?:i was|i were|i'?m|they were|born) ?(?:born )?(?:in )?"
                     r"((?:19|20)\d\d)", t)
    if m:
        y = int(m.group(1))
        if y > today.year:
            return None
        a = today.year - y
        s = f"{a - 1} or {a}, depending on whether your birthday has come yet this year." if a else "Under a year old."
        _last("calculate", {"born": y, "age": a})
        return (s, s)
    return None


_NO_ASK = [False]
_NEED_ADD = re.compile(r"^\W*(?:(?:jarvis|hey jarvis|ok|okay|so)\W+)*(?:i|we)(?:\s*'re|\s*'m| are| am)?\s+"
                       r"(?:need|need more|need some|(?:are |am )?out of|ran out of|have no|don'?t have(?: any)?|"
                       r"(?:are |am )?low on|got no)\s+(?!to\b|you\b|it\b|that\b)(.+?)"
                       r"\s*(?:[,.;!]\s*|\s+)(?:so\s+|and\s+|can you\s+|could you\s+|please\s+)*(?:add|put|stick)\s+"
                       r"(?:it|them|that|those|some)\s+(?:to|on|onto|in)\s+(?:my |the |our )?"
                       r"(shopping|grocery|groceries|to ?do|todo)?\s*list\W*$", re.I)
_IT_OK = re.compile(r"^(?:turn|crank|bring) (?:it|that) (?:up|down)(?: a (?:bit|little|lot))?$|"
                    r"^(?:pause|skip|mute|unmute|stop|resume|play) (?:it|that|this)$")
_RISKY = re.compile(r"\b(?:close|quit|exit|kill|delete|remove|clear|shut|turn off|power|restart|reboot|log ?off|"
                    r"sign out|lock|sleep|hibernate|uninstall|empty|format|send|message|text|email|call)\b")


def _need_add(raw: str):
    m = _NEED_ADD.match(raw or "")
    if not m:
        return None
    what = re.sub(r"\s+(?:and|&)\s+", ", ", m.group(1).strip(" ,."))
    which = (m.group(2) or "shopping").lower()
    which = "to do" if which.replace(" ", "") in ("todo",) else "shopping"
    return f"add {what} to my {which} list"


def two_things(text: str):
    qc = _qc()
    parts = [p for p in qc.steps(text or "") if p]
    if not 2 <= len(parts) <= 3:
        return None
    clean = [qc._clean(p).strip(" .!?") for p in parts]
    if any(_RISKY.search(c) for c in clean):
        return None
    done, said, missed, last = [], [], [], None
    was, _NO_ASK[0] = _NO_ASK[0], True
    try:
        for p, c in zip(parts, clean):
            if re.search(r"\b(?:it|that|this|them|those)\b", c) and not _IT_OK.match(c):
                missed.append(p)
                continue
            r = None
            for fn in (qc.try_quick, instant):
                try:
                    r = fn(p)
                except Exception as e:
                    print(f"[NoAI+] two things: {e}")
                    r = None
                if r is not None:
                    break
            if r is None:
                try:
                    import noai_understand
                    r = noai_understand.understand(p)
                except Exception:
                    r = None
            if r is None:
                r = _meaning(p)
            if r is None or _failed(str(r[0])) or (qc.LAST and qc.LAST[0] == "did_you_mean"):
                missed.append(p)
                continue
            done.append(str(r[0]))
            said.append(str(r[1] or heard_label(qc.LAST, str(r[0])) or "Done"))
            last = qc.LAST
    finally:
        _NO_ASK[0] = was
        qc.PENDING_YES = None
    if not done:
        return None
    if last:
        qc.LAST = last
    s = " ".join(x if x.endswith((".", "!", "?")) else x + "." for x in said)
    if missed:
        s += " I couldn't do " + " or ".join(f"\"{m}\"" for m in missed) + " without the AI."
    return ("; ".join(done) + (f" (not done: {'; '.join(missed)})" if missed else ""), s)


PICKS = [None]
_ORDINAL = {"first": 0, "1": 0, "one": 0, "the first": 0, "second": 1, "2": 1, "two": 1, "third": 2, "3": 2,
            "three": 2, "last": -1}


def _offer_picks(said: str, rejected: str):
    ask_first = {p for p, ask, _m in CANON if ask}
    hits = [p for _s, p in closest_n(said, 6) if p != rejected and p not in ask_first and _s >= _MID - 0.08][:3]
    if not hits:
        return None
    PICKS[0] = (said, hits, time.time())
    _last("keyless_picks", {"said": said, "phrases": hits})
    words = ", ".join(f"\"{h}\"" for h in hits[:-1]) + (f" or \"{hits[-1]}\"" if len(hits) > 1 else f"\"{hits[0]}\"")
    return (f"Was it one of these? {words}", f"Was it one of these? {words}?")


def pick(said: str, phrase: str):
    PICKS[0] = None
    r = run_phrase(phrase)
    if r is not None and not _failed(str(r[0])):
        try:
            import noai_understand
            noai_understand.remember_yes(said, phrase)
            noai_understand.note(phrase, _qc().LAST, r[0])
        except Exception as e:
            print(f"[NoAI+] {e}")
    return r


def _picked(text: str):
    if not PICKS[0]:
        return None
    said, hits, at = PICKS[0]
    if time.time() - at > 90:
        PICKS[0] = None
        return None
    t = _qc()._clean(text or "").strip(" .!?")
    if re.fullmatch(r"(?:no|nope|nah|none|none of them|neither|never ?mind|cancel)(?: (?:of them|thanks|thank you))?", t):
        PICKS[0] = None
        return ("Okay, I'll leave it.", "Okay, I'll leave it.")
    m = re.fullmatch(r"(?:the |number |option )?(first|second|third|last|one|two|three|1|2|3)(?: one)?", t)
    if m:
        i = _ORDINAL.get(m.group(1), 0)
        if i < len(hits):
            return pick(said, hits[i])
    for h in hits:
        if t == _qc()._clean(h):
            return pick(said, h)
    PICKS[0] = None
    return None


def heard_label(last, done: str = "") -> str:
    if not last:
        return _tidy(done)
    tool, a = last[0], (last[1] or {})
    try:
        if tool == "volume":
            act = a.get("action")
            if act == "mute":
                return "Muted"
            if act == "unmute":
                return "Unmuted"
            if act in ("up", "down"):
                return f"Volume {act}"
            if a.get("level") is not None:
                return f"Volume {a.get('level')}"
            return "Volume up" if act == "up" else ("Volume down" if act == "down" else "Volume")
        if tool == "brightness":
            if a.get("level") is not None:
                return f"Brightness {a.get('level')}"
            ch = a.get("change")
            return "Brightness " + ("up" if (ch or 0) > 0 else "down") if ch else "Brightness"
        if tool == "timer" and a.get("duration"):
            return f"Timer {a.get('duration')}"
        if tool in ("open_app", "close_app") and a.get("app_name"):
            return ("Open " if tool == "open_app" else "Close ") + str(a["app_name"])
        if tool == "spotify":
            act = (a.get("action") or "").replace("_", " ")
            q = a.get("query") or ""
            return (act.capitalize() + (f" {q}" if q else "")).strip() or "Music"
        if tool == "lists":
            items = a.get("items") or a.get("item") or ""
            items = ", ".join(items) if isinstance(items, list) else str(items)
            name = a.get("list_name") or "list"
            act = a.get("action") or ""
            full = name if name.endswith("list") else f"{name} list"
            if act == "add" and items:
                return f"Add {items} to {full}"
            if act == "remove" and items:
                return f"Take {items} off {full}"
            return f"{name.capitalize()} list"
    except Exception:
        pass
    return _tidy(done)


def _tidy(done) -> str:
    d = re.split(r"(?<=[.!?;])\s", str(done or "").strip())[0]
    if "{" in d:
        return ""
    d = re.sub(r"[^\w\s',%:.\-]", "", d).strip(" .;:")
    d = d[:1].upper() + d[1:]
    return d if len(d) <= 40 else d[:39].rstrip() + "…"


def instant(text: str):
    raw = text or ""
    t = _qc()._clean(raw).strip(" .!?")
    if not t and not raw.strip():
        return None
    for step in (lambda: _plain_answers(t), lambda: _small_talk(t, raw), lambda: _brightness(t), lambda: _pc_info(t), lambda: _world_time(t),
                 lambda: _money(raw),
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
    import no_ai
    if not no_ai.on():
        return None
    r = _picked(expanded or text)
    if r is not None:
        return r
    na = _need_add(text) or _need_add(expanded)
    if na:
        r = _qc().try_quick(na) or instant(na)
        if r is not None:
            _note(na, r)
            return r
    for x in dict.fromkeys(s for s in (text, expanded) if s):
        r = instant(x)
        if r is not None:
            _note(x, r)
            return r
    try:
        r = two_things(expanded or text)
    except Exception as e:
        print(f"[NoAI+] two things: {e}")
        r = None
    if r is not None:
        return r
    try:
        import noai_understand
        r = noai_understand.understand(expanded or text)
    except Exception as e:
        print(f"[NoAI+] understanding: {e}")
        r = None
    if r is None:
        r = _meaning(expanded or text)
    if r is not None:
        _note(expanded or text, r)
    return r


def _note(said: str, r):
    try:
        import noai_understand
        noai_understand.note(said, _qc().LAST, r[0] if isinstance(r, (tuple, list)) else r)
    except Exception:
        pass


def refusal(text: str) -> str:
    import no_ai
    try:
        import noai_understand
        s = noai_understand.offer_search(text)
        if s:
            return s
    except Exception as e:
        print(f"[NoAI+] {e}")
    hits = []
    try:
        hits = [p for s, p in closest_n(text, 2) if s >= _LOW]
    except Exception:
        pass
    if len(hits) == 2:
        return f"I can't do that without the AI. The closest things I can do are \"{hits[0]}\" and \"{hits[1]}\"."
    if hits:
        return f"I can't do that without the AI. The closest thing I can do is \"{hits[0]}\"."
    return no_ai.LINE + " Say \"what can you do\" to hear them."
