"""AI BUDGET + HOW SMART HE IS (Nov 16, asked for by the owner when his credits became $20 a month).

  * SMARTNESS SLIDER: Dumb (Haiku 5.5) · Smart (Sonnet 5.5) · Genius (Opus 5.5) · Max (Fable 5.1, with a warning:
    it costs 5x Smart). "Advanced" picks an exact model instead.
  * BUDGET: $ per week or per month. It doesn't spend everything and then stop — it TUNES ITSELF to last the whole
    week / month: every call's real cost is counted (budget's ledger, fed by claude_client), and from how fast
    money is going it projects the end of the period. Running hot -> ordinary chat steps down a model first, then
    big jobs too, then everything goes to Haiku (which is ~20x cheaper than Sonnet). Running cool -> back up to
    the model you picked (never above it). It also stops the "ask twice when slow" trick and shrinks background
    thinking's share when money is tight. Only if the budget is truly used up does he go instant-only (the
    commands he knows by heart still work) until the next period starts.

Prices: Anthropic's pricing page (platform.claude.com/docs/en/about-claude/pricing), checked Nov 16 2026, $ per
million tokens. Haiku 5.5 has two tiers: a request over 100K tokens of prompt pays 5x on everything.
Config (config/api_keys.json): ai_smartness, ai_model (Advanced; "" = use the slider), ai_budget_on, ai_budget,
ai_budget_period ("week" | "month").
Spend ledger: config/ai_spend.json (per day, per model). Works on every key: friend builds count their own key.
"""
from __future__ import annotations

import datetime
import json
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG = BASE / "config" / "api_keys.json"
LEDGER = BASE / "config" / "ai_spend.json"

# EVERY model the Claude API still serves (Anthropic's pricing + deprecations pages, checked Nov 16 2026), newest
# first in each family. $ per million tokens: input, cache write 5m, cache write 1h, cache read, output.
# OLDER IS NOT CHEAPER: Haiku 4.5 costs 10x Haiku 5.5, Sonnet 4.6 costs 1.5x Sonnet 5.5, Opus 5 / 4.x cost more
# than Opus 5.5, Fable 5 / 5.1 cost more than Fable 5.2. (Opus 3, Opus 4 / 4.1, Sonnet 4 and Haiku 3 / 3.5 are
# retired: requests to them fail, so they aren't offered.)
#           id                            name         family    in     w5      w1     read   out    tag
CATALOG = [("claude-fable-5-2",           "Fable 5.2",  "fable",  8.00, 10.00, 16.00, 0.20, 40.00, "cheapest Fable"),
           ("claude-fable-5-1",           "Fable 5.1",  "fable", 10.00, 12.50, 20.00, 0.25, 50.00, ""),
           ("claude-fable-5",             "Fable 5",    "fable", 10.00, 12.50, 20.00, 1.00, 50.00, ""),
           ("claude-opus-5-5",            "Opus 5.5",   "opus",   4.00,  5.00,  8.00, 0.20, 20.00, "cheapest Opus"),
           ("claude-opus-5",              "Opus 5",     "opus",   5.00,  6.25, 10.00, 0.50, 25.00, ""),
           ("claude-opus-4-8",            "Opus 4.8",   "opus",   5.00,  6.25, 10.00, 0.50, 25.00, ""),
           ("claude-opus-4-7",            "Opus 4.7",   "opus",   5.00,  6.25, 10.00, 0.50, 25.00, ""),
           ("claude-opus-4-6",            "Opus 4.6",   "opus",   5.00,  6.25, 10.00, 0.50, 25.00, ""),
           ("claude-opus-4-5-20251101",   "Opus 4.5",   "opus",   5.00,  6.25, 10.00, 0.50, 25.00, ""),
           ("claude-sonnet-5-5",          "Sonnet 5.5", "sonnet", 2.00,  2.50,  4.00, 0.10, 10.00, "best value"),
           ("claude-sonnet-5",            "Sonnet 5",   "sonnet", 2.00,  2.50,  4.00, 0.20, 10.00, ""),
           ("claude-sonnet-4-6",          "Sonnet 4.6", "sonnet", 3.00,  3.75,  6.00, 0.30, 15.00, ""),
           ("claude-sonnet-4-5-20250929", "Sonnet 4.5", "sonnet", 3.00,  3.75,  6.00, 0.30, 15.00, "retiring Nov 30"),
           ("claude-haiku-5-5",           "Haiku 5.5",  "haiku",  0.10,  0.125, 0.20, 0.01,  0.50, "cheapest of all"),
           ("claude-haiku-4-5-20251001",  "Haiku 4.5",  "haiku",  1.00,  1.25,  2.00, 0.10,  5.00, "")]
FAMILIES = ["haiku", "sonnet", "opus", "fable"]
OLDER_NOTE = ("Older doesn't mean cheaper: Haiku 4.5 costs 10x Haiku 5.5, and the older Sonnet and Opus "
              "models all cost the same or more than the newest one.")

# the slider: tier -> the best-value model of that family. Same tuple shape as before: tier, id, name, prices…
MODELS = [(t, *next((c[0], c[1], *c[3:8]) for c in CATALOG if c[0] == mid)) for t, mid in
          (("dumb", "claude-haiku-5-5"), ("smart", "claude-sonnet-5-5"), ("genius", "claude-opus-5-5"))]
# Nov 16 (owner): "take fable out of the options, and take out the budget". Fable stays in CATALOG only so past
# spending is priced right; it isn't offered anywhere and a saved Fable choice falls back to Genius (Opus).
OFFERED = [c for c in CATALOG if c[2] != "fable"]
TIERS = [m[0] for m in MODELS]
TIER_NAMES = {"dumb": "Dumb", "smart": "Smart", "genius": "Genius"}
WEB_SEARCH = 0.01                       # $ per search
HAIKU_BIG = 100_000                     # Haiku 5.5: a prompt over this pays 5x on everything
MAX_WARNING = "The highest model burns through credits extremely fast."
# Recommended budgets (Nov 16), from his own November: ordinary use on Sonnet ran about $0.50-0.90 a day. The
# others scale by price (Haiku ~1/20 of Sonnet, Opus 2x, Fable 5x), rounded to the buttons in Settings.
RECOMMENDED = {"month": {"dumb": 5, "smart": 20, "genius": 40, "max": 100},
               "week": {"dumb": 1, "smart": 5, "genius": 10, "max": 20}}
PRESETS = [1, 5, 10, 20, 40, 100]


def cost_vs_smart(model: str) -> float:
    """How a model's price compares with Sonnet 5.5 (input + output per million)."""
    r = _row(model)
    return (r[3] + r[7]) / 12.0


def cost_label(model: str) -> str:
    x = cost_vs_smart(model)
    if abs(x - 1) < 0.05:
        return "same price as Smart"
    return f"{x:g}x the price of Smart" if x > 1 else f"{1 / x:.0f}x cheaper than Smart"


def _snap(v: float) -> int:
    return next((p for p in PRESETS if p >= v - 0.01), PRESETS[-1])


def recommended(tier: str | None = None, per: str | None = None) -> int:
    """The recommended budget for the model in use (the slider's, or Advanced's) per week / month. The slider's four
    are the table above; any other model scales from Smart's by its price."""
    per = per or period()
    ex = exact_model() if tier is None else ""
    if ex and ex not in [m[1] for m in MODELS]:
        x = cost_vs_smart(ex)
        return _snap(RECOMMENDED[per]["smart"] * x)
    if tier is None:
        tier = MODELS[_target_index()][0] if not ex else next(m[0] for m in MODELS if m[1] == ex)
    return RECOMMENDED[per][tier]


def recommendation_line() -> str:
    return ""                                            # (no budget any more, Nov 16)


_lock = threading.Lock()


# ── settings ────────────────────────────────────────────────────────────────────────────────────────────────────
def _cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(**kv):
    d = json.loads(CFG.read_text(encoding="utf-8"))      # (never writes over a config it can't read)
    d.update(kv)
    CFG.write_text(json.dumps(d, indent=4), encoding="utf-8")
    _cache.clear()          # (Nov 16: a new amount / period showed the OLD "$x of $10" line for up to 20 s)


def smartness() -> str:
    d = _cfg()
    t = d.get("ai_smartness")
    if t == "max":
        return "genius"                                  # (Fable / Max was taken out, Nov 16)
    if t in TIERS:
        return t
    old = (d.get("claude_model") or "").lower()          # (before the slider existed)
    return next((m[0] for m in MODELS if m[1] == old), "smart")


def code_smartness() -> str:
    """b358 (owner: "a setting where you can choose how smart he is specfically for code mode"): 'same' = the
    normal slider / Advanced, or one of TIERS just for Code mode."""
    t = _cfg().get("code_smartness")
    return t if t in TIERS else "same"


COMPACT_CHOICES = [("auto", "Auto"), ("60000", "60K"), ("100000", "100K"), ("150000", "150K")]


def code_compact_choice() -> str:
    """b360: when a Code mode chat gets squeezed into a summary ('auto' or a token count, as text)."""
    v = str(_cfg().get("code_compact_at", "auto"))
    return v if v in {k for k, _ in COMPACT_CHOICES} else "auto"


def code_compact_at(model: str = "") -> int:
    """The token count where the older part of a Code mode chat is summed up. Auto: 150K, but 90K on Haiku 5.5
    (over 100K a Haiku 5.5 prompt costs 5x on everything)."""
    v = code_compact_choice()
    if v != "auto":
        return int(v)
    return 90_000 if "haiku-5-5" in (model or "").lower() else 150_000


def set_code_compact_at(v) -> str:
    v = "auto" if str(v).lower() == "auto" else str(v).lower().replace("k", "000")
    if v not in {k for k, _ in COMPACT_CHOICES}:
        return "NOT SET: auto | 60K | 100K | 150K"
    _write(code_compact_at=v)
    return f"Code mode compacts at {dict(COMPACT_CHOICES)[v]}."


def set_code_smartness(tier: str) -> str:
    tier = {"haiku": "dumb", "sonnet": "smart", "opus": "genius"}.get(str(tier).lower(), str(tier).lower())
    if tier not in TIERS and tier != "same":
        return "NOT SET: Code mode smartness is same | dumb | smart | genius"
    _write(code_smartness=tier)
    return ("Code mode: same as normal." if tier == "same"
            else f"Code mode: {TIER_NAMES[tier]} ({_name(_model_of(tier))}).")


def _code_on() -> bool:
    import sys
    m = sys.modules.get("jarvis_modes")
    try:
        return bool(m and m.code_on())
    except Exception:
        return False


def exact_model() -> str:
    m = (_cfg().get("ai_model") or "").strip()
    return "" if any(k in m.lower() for k in ("fable", "mythos")) else m      # (not offered any more)


def budget_on() -> bool:
    """Nov 16 (owner): "take out the budget". Always off: the model is only ever the one he picked, nothing is
    stepped down or stopped. What's been spent is still counted, so "how much have I spent?" works."""
    return False


def budget_amount() -> float:
    try:
        return max(0.5, float(_cfg().get("ai_budget", 20)))
    except Exception:
        return 20.0


def period() -> str:
    return "week" if _cfg().get("ai_budget_period") == "week" else "month"


def _other() -> str:
    """Nov 24 (owner: the AI section was "tuned for claude only"): the provider in use when it isn't Claude, or ''."""
    try:
        import ai_providers as ap
        first = (ap.order() or [""])[0]
        p = ap.provider_of(first) if first else None
        return p if p and p != "claude" else ""
    except Exception:
        return ""


def _not_tracked(p: str) -> str:
    import ai_providers as ap
    return f"Spending isn't tracked here for {ap.PROVIDERS[p]['name']}: check it on their site."


def set_smartness(tier: str) -> str:
    tier = {"haiku": "dumb", "sonnet": "smart", "opus": "genius"}.get(str(tier).lower(), str(tier).lower())
    if tier in ("max", "fable"):
        return "NOT SET: Fable / Max was taken out of the options. The highest is Genius (Opus)."
    if tier not in TIERS:
        return "NOT SET: smartness is dumb | smart | genius"
    _write(ai_smartness=tier, ai_model="")
    p = _other()
    if p:                                              # (another AI: its quick or smart model, by name)
        import ai_providers as ap
        return f"Smartness: {'Quick' if tier == 'dumb' else 'Smart'} ({ap.model_for(p, _model_of(tier))})."
    msg = f"Smartness: {TIER_NAMES[tier]} ({_name(_model_of(tier))})."
    return msg


def set_exact_model(model: str) -> str:
    model = (model or "").strip()
    if any(k in model.lower() for k in ("fable", "mythos")):
        return "NOT SET: Fable was taken out of the options."
    if model and model not in [c[0] for c in OFFERED]:
        hit = next((c[0] for c in OFFERED if c[1].lower() == model.lower()), None)   # ("opus 4.8" -> its id)
        if not hit:
            return (f"NOT SET: '{model}' isn't one of the models on offer: "
                    + ", ".join(c[1] for c in OFFERED))
        model = hit
    _write(ai_model=model)
    return f"Advanced: always {_name(model)}." if model else "Advanced off: back to the smartness slider."


_GONE = "There's no budget any more (it was taken out): I always use the model you picked. I still count what I spend."


def set_budget(amount=None, per: str | None = None, on: bool | None = None) -> str:
    return _GONE


# ── prices + the ledger ─────────────────────────────────────────────────────────────────────────────────────────
def _row(model: str):
    """(family, id, name, input, w5, w1, read, output) for any model id (an alias like claude-haiku-4-5 too)."""
    m = (model or "").lower()
    c = next((c for c in CATALOG if c[0] == m), None) or \
        next((c for c in CATALOG if c[0].startswith(m + "-2") or m.startswith(c[0])), None)
    if c:
        return (c[2], c[0], c[1], *c[3:8])
    fam = next((f for f in ("haiku", "sonnet", "opus", "fable") if f in m), "fable" if "mythos" in m else "sonnet")
    best = next(m_ for m_ in MODELS if m_[0] == TIERS[FAMILIES.index(fam)])
    return (fam, *best[1:])                               # (unknown: priced like the newest of its family)


def _name(model: str) -> str:
    c = next((c for c in CATALOG if c[0] == model), None)
    return c[1] if c else (model or "?")


def _g(o, k, default=0):
    if o is None:
        return default
    if isinstance(o, dict):
        return o.get(k, default) or default
    return getattr(o, k, default) or default


def cost(model: str, usage) -> float:
    """What one reply really cost, in $ (input, both cache kinds, cache reads, output, web searches)."""
    if usage is None:
        return 0.0
    _, _, _, pin, pw5, pw1, pr, pout = _row(model)       # (family, id, name, prices…)
    inp, out = _g(usage, "input_tokens"), _g(usage, "output_tokens")
    cr = _g(usage, "cache_read_input_tokens")
    cw = _g(usage, "cache_creation_input_tokens")
    cc = _g(usage, "cache_creation", None)
    w1 = _g(cc, "ephemeral_1h_input_tokens") if cc is not None else 0
    w5 = _g(cc, "ephemeral_5m_input_tokens") if cc is not None else 0
    if cc is None or (w1 + w5) == 0:
        w1, w5 = cw, 0                                   # (Jarvis caches for an hour: assume the dearer kind)
    mult = 5.0 if "haiku-5-5" in (model or "").lower() and inp + cr + cw > HAIKU_BIG else 1.0
    usd = (inp * pin + w5 * pw5 + w1 * pw1 + cr * pr + out * pout) * mult / 1_000_000
    stu = _g(usage, "server_tool_use", None)
    usd += _g(stu, "web_search_requests") * WEB_SEARCH if stu is not None else 0
    return usd


def _ledger() -> dict:
    try:
        d = json.loads(LEDGER.read_text(encoding="utf-8"))
        return d if isinstance(d.get("days"), dict) else {"days": {}}
    except Exception:
        return {"days": {}}


def record(model: str, usage, what: str = "") -> float:
    """Every Claude call lands here (claude_client wraps the client)."""
    usd = cost(model, usage)
    if usd <= 0:
        return 0.0
    today = datetime.date.today().isoformat()
    with _lock:
        d = _ledger()
        day = d["days"].setdefault(today, {"usd": 0.0, "calls": 0, "by": {}})
        day["usd"] = round(day["usd"] + usd, 6)
        day["calls"] += 1
        day["by"][model] = round(day["by"].get(model, 0) + usd, 6)
        for k in sorted(d["days"])[:-75]:                 # (keep ~10 weeks)
            d["days"].pop(k, None)
        try:
            LEDGER.write_text(json.dumps(d, indent=1), encoding="utf-8")
        except Exception as e:
            print(f"[Budget] couldn't save the ledger: {e}")
    _cache.clear()
    return usd


def already_spent(amount) -> str:
    """'I already spent $19 this month' — for money spent before he started counting (or on another app with the
    same key). Counts toward this week / month only."""
    try:
        usd = max(0.0, float(str(amount).replace("$", "")))
    except Exception:
        return "NOT SET: that has to be a dollar amount"
    start, _ = _bounds()
    with _lock:
        d = _ledger()
        d["earlier"] = {"period": f"{period()}:{start.date().isoformat()}", "usd": round(usd, 2)}
        LEDGER.write_text(json.dumps(d, indent=1), encoding="utf-8")
    _cache.clear()
    return f"Noted: ${usd:.2f} already spent this {period()} before I was counting. " + pace_line()


# ── pacing ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _bounds(now: datetime.datetime | None = None):
    now = now or datetime.datetime.now()
    if period() == "week":
        start = datetime.datetime.combine(now.date() - datetime.timedelta(days=now.weekday()), datetime.time())
        end = start + datetime.timedelta(days=7)
    else:
        start = datetime.datetime(now.year, now.month, 1)
        end = datetime.datetime(now.year + (now.month == 12), now.month % 12 + 1, 1)
    return start, end


_cache: dict = {}


def state(now: datetime.datetime | None = None) -> dict:
    """Where the budget stands: spent, left, the pace (projected end-of-period spend / budget) and the level."""
    key = int(time.time() // 20)
    live = now is None
    if live and _cache.get("key") == key:
        return _cache["st"]
    now = now or datetime.datetime.now()
    start, end = _bounds(now)
    days = _ledger()["days"]
    spent = sum(v.get("usd", 0) for k, v in days.items() if start.date().isoformat() <= k <= now.date().isoformat())
    early = _ledger().get("earlier") or {}
    if early.get("period") == f"{period()}:{start.date().isoformat()}":
        spent += float(early.get("usd", 0))               # (what was spent before he started counting)
    budget = budget_amount()
    left = budget - spent
    days_left = max(0.0, (end - now).total_seconds() / 86400)
    frac_today = max(0.25, (now - datetime.datetime.combine(now.date(), datetime.time())).total_seconds() / 86400)
    recent = [float(days.get((now.date() - datetime.timedelta(days=i)).isoformat(), {}).get("usd", 0)) for i in (1, 2)]
    today = float(days.get(now.date().isoformat(), {}).get("usd", 0))
    rate = (sum(recent) + today) / (2 + frac_today)       # $ a day, lately (today counted by how much of it went)
    projected = spent + rate * days_left
    pace = projected / budget if budget else 0
    per_day_left = left / max(days_left, 0.25)
    if left <= 0:
        level = 4                                         # used up: instant-only until the next period
    elif left < budget * 0.08 or pace > 1.5:
        level = 3                                         # everything on Haiku
    elif pace > 1.1:
        level = 2                                         # chat two down, big jobs one down
    elif pace > 0.9:
        level = 1                                         # chat one down
    else:
        level = 0
    st = {"spent": round(spent, 4), "left": round(left, 4), "budget": budget, "pace": round(pace, 3),
          "rate": round(rate, 4), "days_left": round(days_left, 2), "per_day_left": round(per_day_left, 4),
          "level": level, "period": period(), "end": end, "low": left < budget * 0.08}
    if live:
        _cache.update(key=key, st=st)
    return st


def _model_of(tier: str) -> str:
    return next(m[1] for m in MODELS if m[0] == tier)


def _target_index() -> int:
    ex = exact_model()
    if ex:
        return FAMILIES.index(_row(ex)[0])               # (Advanced: its family's place on the slider)
    return TIERS.index(smartness())


def pick(kind: str = "chat") -> str:
    """The model for this request. kind: chat (ordinary) | big (hard, multi-step jobs)."""
    ct = code_smartness()
    if ct != "same" and _code_on():                      # b358: Code mode's own level wins while it's on
        return _model_of(ct)
    ex = exact_model()
    target = _target_index()
    if not budget_on():
        return ex or MODELS[target][1]
    lvl = state()["level"]
    down = {0: 0, 1: 1 if kind == "chat" else 0, 2: 2 if kind == "chat" else 1, 3: 9, 4: 9}[lvl]
    i = max(0, target - down)
    if i == target and ex:
        return ex
    return MODELS[i][1]


def out_of_budget() -> bool:
    """Budget truly used up for this period: no AI calls (instant commands still work)."""
    return budget_on() and state()["level"] >= 4


def hedge_ok() -> bool:
    """May he ask twice when Claude is slow? (doubles the cost of slow replies)"""
    return not budget_on() or state()["pace"] < 0.6


def background_cap(own_cap: float) -> float:
    """Background thinking's daily cap inside a budget: at most 15% of what's left per day."""
    if not budget_on():
        return own_cap
    st = state()
    return max(0.0, min(own_cap, st["per_day_left"] * 0.15)) if st["level"] < 3 else 0.0


# ── what he can tell you ────────────────────────────────────────────────────────────────────────────────────────
def pace_line() -> str:
    if _other():
        return _not_tracked(_other())
    if not budget_on():
        st = state()
        when = "this week" if st["period"] == "week" else "this month"
        return f"${st['spent']:.2f} spent {when}. Always using {_name(pick('chat'))} (the one you picked)."
    st = state()
    when = "this week" if st["period"] == "week" else "this month"
    base = f"${st['spent']:.2f} of ${st['budget']:g} used {when}"
    chat, big = _name(pick("chat")), _name(pick("big"))
    use = f"using {chat}" + (f" (big jobs: {big})" if big != chat else "")
    return {0: f"{base} — on track, {use}.",
            1: f"{base} — a bit fast, so ordinary chat is on {chat} to stay inside it.",
            2: f"{base} — running hot, {use} to make it last.",
            3: (f"{base} — almost used up, everything on {chat} until it resets {st['end']:%b %d}." if st.get("low") else
                f"{base} — spending fast lately (about ${st['rate']:.2f} a day), so everything's on {chat} until it slows "
                f"down. That leaves about ${st['per_day_left']:.2f} a day."),
            4: f"{base} — used up. Only instant commands until {st['end']:%A %b %d}."}[st["level"]]


def spend_summary() -> str:
    if _other():
        return _not_tracked(_other())
    days = _ledger()["days"]
    today = datetime.date.today()
    t = days.get(today.isoformat(), {})
    week = sum(v.get("usd", 0) for k, v in days.items() if k >= (today - datetime.timedelta(days=6)).isoformat())
    lines = [f"Today: ${t.get('usd', 0):.2f} over {t.get('calls', 0)} call(s). Last 7 days: ${week:.2f}."]
    by = t.get("by") or {}
    if by:
        lines.append("Today by model: " + ", ".join(f"{_name(m)} ${v:.2f}" for m, v in sorted(by.items(), key=lambda x: -x[1])))
    lines.append(pace_line())
    return "\n".join(lines)


def ai_budget(action: str = "status", amount=None, per: str = "", smartness: str = "", model: str = "", **_) -> str:
    a = (action or "status").lower()
    if a in ("set", "budget", "off", "on"):
        return _GONE
    if a in ("smartness", "smart", "tier"):
        return set_smartness(smartness or amount or "")
    if a in ("model", "advanced"):
        return set_exact_model(model)
    if a in ("already", "already_spent", "earlier"):
        return already_spent(amount)
    return spend_summary()


DECLARATIONS = [{
    "name": "ai_budget",
    "description": ("Your AI spending and how smart you are. status = what you've spent today / this week or month "
                    "and the model you're using. There is NO budget any more (the user had it taken out): you never "
                    "switch models on your own. smartness = dumb (Haiku) | smart (Sonnet) | genius (Opus) — Fable "
                    "is not offered; with another AI's key there are only two: dumb = its quick model, smart or "
                    "genius = its smart one (say its model name, never Haiku / Sonnet / Opus). model = an exact model id (Advanced), or empty to go back to the slider."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "description": "status | smartness | model | already "
                                                     "(money already spent this period before you counted, e.g. "
                                                     "from the Console: amount)"},
        "amount": {"type": "number", "description": "budget in dollars (action set)"},
        "per": {"type": "string", "description": "week | month (action set)"},
        "smartness": {"type": "string", "description": "dumb | smart | genius"},
        "model": {"type": "string", "description": "exact model id for Advanced, or empty"}}},
}]
TOOLS = {"ai_budget": ai_budget}
