from __future__ import annotations

import re
import urllib.parse

_DOMAINS = {
    "pornhub.com", "xvideos.com", "xnxx.com", "xhamster.com", "redtube.com", "youporn.com", "tube8.com",
    "spankbang.com", "eporner.com", "beeg.com", "tnaflix.com", "porn.com", "porntrex.com", "hqporner.com",
    "brazzers.com", "realitykings.com", "bangbros.com", "naughtyamerica.com", "onlyfans.com", "fansly.com",
    "chaturbate.com", "stripchat.com", "bongacams.com", "livejasmin.com", "cam4.com", "myfreecams.com",
    "camsoda.com", "manyvids.com", "clips4sale.com", "rule34.xxx", "rule34.paheal.net", "e621.net", "nhentai.net",
    "hanime.tv", "hentaihaven.xxx", "gelbooru.com", "danbooru.donmai.us", "f95zone.to", "motherless.com",
    "literotica.com", "erome.com", "thothub.to", "coomer.su", "kemono.su", "fapello.com", "simpcity.su",
    "sex.com", "youjizz.com", "4tube.com", "porndig.com", "txxx.com", "hclips.com", "upornia.com",
    "bestgore.com", "theync.com", "kaotic.com", "goregrish.com", "crazyshit.com", "documentingreality.com",
    "liveleak.com", "watchpeopledie.tv", "efukt.com",
    "thepiratebay.org", "1337x.to", "rarbg.to", "yts.mx", "fitgirl-repacks.site", "igg-games.com", "steamunlocked.net",
    "getintopc.com", "oceanofgames.com", "skidrowreloaded.com",
}
_WORDS = re.compile(
    r"\b(porn\w*|xxx|nsfw|hentai|rule ?34|nudes?|onlyfans|fansly|camgirls?|milf|blowjobs?|handjobs?|"
    r"threesome|gangbang|bdsm|fetish\w*|erotic\w*|stripchat|chaturbate|sexting|sex ?cams?|lewd|nsfl|gore ?videos?|"
    r"beheading|snuff)\b", re.I)


def _host(url: str) -> str:
    try:
        h = urllib.parse.urlparse(url if "//" in url else "//" + url).netloc.lower()
    except Exception:
        return ""
    return h.split("@")[-1].split(":")[0].removeprefix("www.")


def bad_domain(url: str) -> bool:
    h = _host(url or "")
    if not h:
        return False
    if h.endswith((".xxx", ".porn", ".adult", ".sex")):
        return True
    parts = h.split(".")
    return any(".".join(parts[i:]) in _DOMAINS for i in range(len(parts) - 1))


def questionable(url: str = "", title: str = "", text: str = "") -> bool:
    if url and bad_domain(url):
        return True
    for s in (title, text, urllib.parse.unquote_plus(url or "")):
        if s and _WORDS.search(s):
            return True
    return False


def allowed() -> bool:
    try:
        import capabilities
        return capabilities.questionable_on()
    except Exception:
        return False
