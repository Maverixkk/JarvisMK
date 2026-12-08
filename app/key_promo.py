"""GET A KEY card (Dec 1, owner: "market to people that chose no key and dont have one attatched that it only takes like
$10 for 2 months of use with him, and ... direct them to claudes api thing since he works best with claude" / "if they
pick yes say 'claude works best with jarvis' 'get a claude key?' then if yes it redirects them and if no then it asks
what type, cause he really does eveyrthing with an api and without it its basically nothing").

Who sees it: No AI mode on AND no AI key saved at all. When: right after he says something needed the AI, from the
very first day (that's when it matters most). Limits so it never nags: at most once every 3 days, never during a game, a call or Do Not Disturb; "Not now"
waits a week; "Don't show again" stops it for good.

The $10 line is from the owner's real spending (config/ai_spend.json, Nov 22 - Dec 1 on the default fast model:
about $0.02-0.15 a day, so roughly $2-3 a month). It says "for everyday use" because the smarter models cost far more.

Steps (the card, ui_mk.KeyPromo): 1) "Jarvis works best with an AI key." Get a key / Not now  2) "Claude works best with
Jarvis. Get a Claude key?" Yes (opens Anthropic's key page) / No  3) "Which AI do you want to use?" the others, each
opens its own key page. Then: "Paste your key in Settings, under AI." Open Settings.

Config (config/api_keys.json): key_promo_first (first time it could have shown), key_promo_last (last shown),
key_promo_snooze_until, key_promo_never.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
DAY = 86400.0
SHOW = [None]                    # set by the window: SHOW[0]() puts the card up (any thread)


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _set(**kv):
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))   # (never writes over a config it can't read)
    except Exception:
        return
    d.update(kv)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")


def _busy() -> bool:
    """A game, a call or Do Not Disturb: not the moment for a card."""
    try:
        import dnd
        if dnd.quiet():
            return True
    except Exception:
        pass
    try:
        import call_watch
        if call_watch.on_call():
            return True
    except Exception:
        pass
    try:
        import gaming
        if gaming._open:
            return True
    except Exception:
        pass
    return False


def eligible(now: float | None = None) -> bool:
    now = time.time() if now is None else now
    try:
        import no_ai
        import ai_providers
        if not no_ai.on() or ai_providers.saved():
            return False
    except Exception:
        return False
    c = _cfg()
    if c.get("key_promo_never"):
        return False
    if not c.get("key_promo_first"):
        _set(key_promo_first=now)                          # (just a record: Dec 1, owner: "it should show on
                                                           #  someones first day, thats when it matters most")
    if now < float(c.get("key_promo_snooze_until") or 0):
        return False
    if now - float(c.get("key_promo_last") or 0) < 3 * DAY:
        return False
    return not _busy()


def maybe_show() -> bool:
    """Called after a 'that needs the AI' reply in No AI mode."""
    if not eligible() or SHOW[0] is None:
        return False
    _set(key_promo_last=time.time())
    print("[KeyPromo] showing the get-a-key card")
    try:
        SHOW[0]()
        return True
    except Exception as e:
        print(f"[KeyPromo] ⚠️ {e}")
        return False


def not_now():
    _set(key_promo_snooze_until=time.time() + 7 * DAY)


def never():
    _set(key_promo_never=True)


def key_page(provider: str) -> str:
    try:
        import ai_providers
        return ai_providers.PROVIDERS[provider]["get"]
    except Exception:
        return "https://console.anthropic.com/settings/keys"


# ── how smart, when a first key is added ── Dec 1 (owner: "when people add a key make it default to the dumbest
# option or make it ask them when they add a key maybe thats better"). Without a choice the slider meant Smart
# (Sonnet), ~10-20x the everyday cost, so a new key would last weeks, not months. Now the moment a first key appears
# (any screen: Settings, setup, the phone), Dumb is saved right away and a card asks; ignoring it keeps Dumb.
SHOW_TIER = [None]
_had_key = [None]


def _ratio(tier: str) -> float:
    try:
        import budget
        d = budget.cost_vs_smart(budget._model_of("dumb"))
        return budget.cost_vs_smart(budget._model_of(tier)) / d if d else 1.0
    except Exception:
        return {"dumb": 1.0, "smart": 20.0, "genius": 40.0}.get(tier, 1.0)


def _tiers() -> list:
    return [("dumb", "Dumb", "cheapest, about $10 for 2 months"),
            ("smart", "Smart", f"about {_ratio('smart'):.0f}x the cost"),
            ("genius", "Genius", f"about {_ratio('genius'):.0f}x the cost")]


class _Tiers:
    def __iter__(self):
        return iter(_tiers())


TIERS = _Tiers()


def watch_keys():
    """Every few seconds (window timer): no key before, a key now -> Dumb + the how-smart card (once ever)."""
    try:
        import ai_providers
        have = bool(ai_providers.saved())
    except Exception:
        return
    was = _had_key[0]
    _had_key[0] = have
    if was is None or was or not have:
        return                                          # (first look, or nothing changed)
    c = _cfg()
    if c.get("key_tier_asked"):
        return
    _set(key_tier_asked=True, ai_smartness="dumb", ai_model="")
    print("[KeyPromo] first key added: smartness set to Dumb, asking which they want")
    if SHOW_TIER[0] is not None:
        try:
            SHOW_TIER[0]()
        except Exception as e:
            print(f"[KeyPromo] ⚠️ {e}")


def pick_tier(tier: str):
    """Their pick on the how-smart card. Picking means they want the AI: No AI mode goes off too."""
    try:
        import budget
        print(f"[KeyPromo] {budget.set_smartness(tier)}")
    except Exception as e:
        print(f"[KeyPromo] ⚠️ {e}")
    try:
        import no_ai
        if no_ai.on():
            no_ai.set_on(False)
    except Exception:
        pass


def others() -> list:
    """(provider id, short name) for every AI except Claude, in the order Settings lists them."""
    try:
        import ai_providers
        short = {"openai": "ChatGPT", "google": "Gemini", "openrouter": "OpenRouter", "groq": "Groq", "xai": "Grok",
                 "deepseek": "DeepSeek", "mistral": "Mistral"}
        return [(p, short.get(p, ai_providers.PROVIDERS[p]["name"])) for p in ai_providers.ORDER if p != "claude"]
    except Exception:
        return []
