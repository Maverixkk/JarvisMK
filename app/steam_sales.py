"""Watches your Steam wishlist and pings your phone when something on it goes on sale.

Reads your wishlist (your Steam profile + wishlist must be public), checks what's discounted, and DMs you once
per sale — e.g. "Hollow Knight: Silksong is 25% off (£14.24)." Checks a few times a day. You can also ask
"any wishlist games on sale?" any time.

Needs your Steam set up (Connect accounts → Steam). Nothing is stored but a small note of what it's already
told you about, so it doesn't repeat.
"""
import json
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
SEEN = BASE / "config" / "steam_sales_seen.json"
CHECK_EVERY = 6 * 3600
_UA = {"User-Agent": "Mozilla/5.0 JarvisMK"}
_started = False


def _steamid() -> str | None:
    from actions import steam_games as sg
    return sg.my_steam_id()


def _wishlist() -> list[dict]:
    """[{appid, name, discount_pct, price}] for everything on the wishlist: Steam's IWishlistService + price
    lookups (the old store wishlistdata page was retired — tried last, quietly)."""
    import requests
    sid = _steamid()
    if not sid:
        return []
    # 1) IWishlistService for appids, then price_overview per game (Steam's current wishlist API)
    try:
        r = requests.get("https://api.steampowered.com/IWishlistService/GetWishlist/v1/",
                         headers=_UA, params={"steamid": sid}, timeout=12)
        items = r.json().get("response", {}).get("items", [])
        appids = [str(it.get("appid")) for it in items if it.get("appid")]
        out = []
        for appid in appids[:60]:
            try:
                pr = requests.get("https://store.steampowered.com/api/appdetails", headers=_UA, timeout=10,
                                  params={"appids": appid, "filters": "price_overview,basic", "cc": "us", "l": "en"})
                d = pr.json().get(appid, {})
                if not d.get("success"):
                    continue
                po = (d.get("data") or {}).get("price_overview") or {}
                out.append({"appid": appid, "name": (d.get("data") or {}).get("name", f"app {appid}"),
                            "discount_pct": int(po.get("discount_percent") or 0),
                            "price": po.get("final_formatted", "")})
                time.sleep(0.3)
            except Exception:
                continue
        if out or appids:
            return out
    except Exception as e:
        print(f"[Sales] GetWishlist failed: {e}")
    # 2) last resort: the old store wishlistdata page (Steam retired it; kept in case it comes back)
    try:
        out = []
        for page in range(0, 10):
            r = requests.get(f"https://store.steampowered.com/wishlist/profiles/{sid}/wishlistdata/",
                             headers=_UA, params={"p": page, "cc": "us", "l": "en"}, timeout=12)
            data = r.json() if r.content else {}
            if not isinstance(data, dict) or not data:
                break
            for appid, info in data.items():
                if not str(appid).isdigit():
                    continue
                subs = info.get("subs") or []
                disc = max((int(s.get("discount_pct") or 0) for s in subs), default=0)
                price = ""
                if subs:
                    cents = subs[0].get("price")
                    price = f"${int(cents) / 100:.2f}" if cents not in (None, "") else ""
                out.append({"appid": str(appid), "name": info.get("name", f"app {appid}"),
                            "discount_pct": disc, "price": price})
            if len(data) < 100:
                break
        if out:
            return out
    except Exception as e:
        pass                                     # (retired by Steam — not worth a log line)
    return []


def _seen() -> dict:
    try:
        return json.loads(SEEN.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_seen(d: dict):
    try:
        SEEN.write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass


def on_sale() -> list[dict]:
    return [g for g in _wishlist() if g.get("discount_pct", 0) > 0]


def check_and_alert() -> int:
    """Find new sales and DM them. Returns how many it told you about."""
    try:
        import phone_link
        if not phone_link.configured():
            return 0
    except Exception:
        return 0
    sales = on_sale()
    seen = _seen()
    fresh = []
    for g in sales:
        key = g["appid"]
        if seen.get(key) != g["discount_pct"]:          # new, or a deeper discount than last told
            fresh.append(g)
        seen[key] = g["discount_pct"]
    # drop games no longer on sale from the memory
    live = {g["appid"] for g in sales}
    seen = {k: v for k, v in seen.items() if k in live}
    _save_seen(seen)
    if fresh:
        import phone_link
        top = sorted(fresh, key=lambda g: -g["discount_pct"])[:15]
        lines = [f"[{g['name']}](https://store.steampowered.com/app/{g['appid']}) — **{g['discount_pct']}% off**"
                 + (f" · {g['price']}" if g["price"] else "") for g in top]
        card = {"title": "Wishlist sale" + ("s" if len(top) > 1 else ""), "color": 0x4FD1FF,
                "description": "\n".join(lines)[:4000], "footer": {"text": "JarvisMK · Steam wishlist"}}
        if not phone_link.send_embed(card):
            phone_link.send_to_phone(action="message", text="Wishlist sales:\n" + "\n".join(
                f"{g['name']} — {g['discount_pct']}% off" for g in top))
    return len(fresh)


def steam_sales(**_) -> str:
    """'any wishlist games on sale?' — answered on the spot."""
    try:
        sales = on_sale()
    except Exception as e:
        return f"Couldn't reach your Steam wishlist, sir: {e}"
    if not sales:
        if not _steamid():
            return "I don't have your Steam set up yet, sir — add it in Connect accounts."
        return "Nothing on your wishlist is on sale right now, sir."
    sales.sort(key=lambda g: -g["discount_pct"])
    lines = [f"{g['name']} — {g['discount_pct']}% off" + (f" ({g['price']})" if g["price"] else "")
             for g in sales[:12]]
    return "On sale from your wishlist, sir: " + "; ".join(lines)


def _loop():
    time.sleep(90)                                     # let the rest of Jarvis settle first
    while True:
        try:
            n = check_and_alert()
            if n:
                print(f"[Sales] told you about {n} wishlist sale(s)")
        except Exception as e:
            print(f"[Sales] ⚠️ {e}")
        time.sleep(CHECK_EVERY)


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, daemon=True, name="steam-sales").start()
    print("[Sales] watching your Steam wishlist for sales")


TOOLS = {"steam_sales": steam_sales}
DECLARATIONS = [{
    "name": "steam_sales",
    "description": ("Check the user's Steam wishlist for games currently on sale ('any wishlist games on sale?', "
                    "'is anything I want cheaper right now?'). He also checks a few times a day on his own and "
                    "DMs their phone about new sales."),
    "parameters": {"type": "object", "properties": {}},
}]
