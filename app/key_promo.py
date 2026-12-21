from __future__ import annotations

import json
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
DAY = 86400.0
SHOW = [None]


def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _set(**kv):
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return
    d.update(kv)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")


def _busy() -> bool:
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
        _set(key_promo_first=now)
    if now < float(c.get("key_promo_snooze_until") or 0):
        return False
    if now - float(c.get("key_promo_last") or 0) < 3 * DAY:
        return False
    return not _busy()


def maybe_show() -> bool:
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
    try:
        import ai_providers
        have = bool(ai_providers.saved())
    except Exception:
        return
    was = _had_key[0]
    _had_key[0] = have
    if was is None or was or not have:
        return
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
    try:
        import ai_providers
        short = {"openai": "ChatGPT", "google": "Gemini", "openrouter": "OpenRouter", "groq": "Groq", "xai": "Grok",
                 "deepseek": "DeepSeek", "mistral": "Mistral"}
        return [(p, short.get(p, ai_providers.PROVIDERS[p]["name"])) for p in ai_providers.ORDER if p != "claude"]
    except Exception:
        return []
