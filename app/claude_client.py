import base64
import json
import sys
import threading
from pathlib import Path


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


BASE_DIR = _base_dir()
API_FILE = BASE_DIR / "config" / "api_keys.json"

DEFAULT_SMART = "claude-haiku-5-5"
DEFAULT_FAST = "claude-haiku-5-5"


def _cfg() -> dict:
    try:
        return json.loads(API_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def api_key() -> str:
    key = _cfg().get("claude_api_key", "").strip()
    if not key:
        raise RuntimeError("No AI key yet. Enter one on Jarvis's setup screen, or in Connect accounts.")
    return key


def smart_model() -> str:
    try:
        import budget
        return budget.pick("chat")
    except Exception:
        return _cfg().get("claude_model") or DEFAULT_SMART


def big_model() -> str:
    try:
        import budget
        return budget.pick("big")
    except Exception:
        return _cfg().get("claude_big_model") or "claude-sonnet-5-5"


def fast_model() -> str:
    return _cfg().get("claude_fast_model") or DEFAULT_FAST


_client = None
_client_key = None
_lock = threading.Lock()


def anthropic_client():
    global _client, _client_key
    try:
        import no_ai
        if no_ai.on():
            raise no_ai.NoAI("Keyless mode is on")
    except ImportError:
        pass
    try:
        import ai_providers as ap
        names = ap.order()
        if len(names) > 1 and ap.failover_on():
            key_ = tuple(names)
            with _lock:
                if _failover[0] is None or _failover[1] != key_:
                    _failover[0], _failover[1] = ap.FailoverClient(names, _client_for_name), key_
            return _failover[0]
        if names:
            ap.tell_using(names[0], names)
        if names and names[0] != "claude_api_key":
            return _client_for_name(names[0])
    except ImportError:
        pass
    import anthropic
    key = api_key()
    with _lock:
        if _client is None or key != _client_key:
            _client = _Metered(anthropic.Anthropic(api_key=key, max_retries=3,
                                                   timeout=anthropic.Timeout(60.0, connect=8.0)))
            _client_key = key
    return _client


_failover = [None, None]
_extra_claude: dict = {}


def _client_for_name(name: str):
    import ai_providers as ap
    if ap.provider_of(name) != "claude":
        return ap.client_for(name)
    import anthropic
    global _client, _client_key
    key = str(_cfg().get(name, "") or "").strip()
    if not key:
        raise RuntimeError(f"No {ap.label(name)} key yet.")
    with _lock:
        if name == "claude_api_key":
            if _client is None or key != _client_key:
                _client = _Metered(anthropic.Anthropic(api_key=key, max_retries=3,
                                                       timeout=anthropic.Timeout(60.0, connect=8.0)))
                _client_key = key
            return _client
        c = _extra_claude.get(name)
        if c is None or c[1] != key:
            c = _extra_claude[name] = (_Metered(anthropic.Anthropic(api_key=key, max_retries=3,
                                                                    timeout=anthropic.Timeout(60.0, connect=8.0))),
                                       key)
        return c[0]


class BudgetUsedUp(RuntimeError):
    pass


def _meter(model, usage):
    try:
        import budget
        budget.record(model or "", usage)
    except Exception as e:
        print(f"[Budget] couldn't count a call: {e}")


def _check():
    try:
        import budget
        if budget.out_of_budget():
            raise BudgetUsedUp("The AI budget for this period is used up (instant commands still work).")
    except BudgetUsedUp:
        raise
    except Exception:
        pass


def _unsupported(e: Exception, kw: dict) -> bool:
    if not kw.get("extra_body"):
        return False
    msg = str(e).lower()
    bad_request = "400" in msg or "invalid_request" in msg or type(e).__name__ == "BadRequestError"
    return bad_request and any(k in msg for k in ("output_config", "effort", "thinking", "extra inputs"))


class _MeteredStream:
    def __init__(self, cm, model, again=None):
        self._cm, self._model, self._s, self._in, self._out, self._done = cm, model, None, None, 0, False
        self._again = again

    def __enter__(self):
        try:
            self._s = self._cm.__enter__()
        except Exception as e:
            if not self._again or not _unsupported(e, {"extra_body": True}):
                raise
            print(f"[Claude] {self._model} doesn't take the newer settings — asking again without them")
            self._cm = self._again()
            self._s = self._cm.__enter__()
        return self

    def __exit__(self, *exc):
        if not self._done and self._in is not None:
            u = dict(self._in)
            u["output_tokens"] = self._out
            _meter(self._model, u)
            self._done = True
        return self._cm.__exit__(*exc)

    def __iter__(self):
        for ev in self._s:
            t = getattr(ev, "type", "")
            try:
                if t == "message_start":
                    u = ev.message.usage
                    self._in = {k: getattr(u, k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens",
                                                                  "cache_creation_input_tokens")}
                elif t == "message_delta" and getattr(ev, "usage", None) is not None:
                    self._out = getattr(ev.usage, "output_tokens", 0) or self._out
            except Exception:
                pass
            yield ev

    def get_final_message(self):
        msg = self._s.get_final_message()
        if not self._done:
            _meter(self._model, getattr(msg, "usage", None))
            self._done = True
        return msg

    def __getattr__(self, k):
        return getattr(self._s, k)


class _MeteredMessages:
    def __init__(self, m):
        self._m = m

    def create(self, **kw):
        _check()
        try:
            resp = self._m.create(**kw)
        except Exception as e:
            if not _unsupported(e, kw):
                raise
            print(f"[Claude] {kw.get('model')} doesn't take the newer settings — asking again without them")
            kw = {k: v for k, v in kw.items() if k != "extra_body"}
            resp = self._m.create(**kw)
        _meter(kw.get("model"), getattr(resp, "usage", None))
        return resp

    def stream(self, **kw):
        _check()
        plain = {k: v for k, v in kw.items() if k != "extra_body"}
        return _MeteredStream(self._m.stream(**kw), kw.get("model"),
                              (lambda: self._m.stream(**plain)) if kw.get("extra_body") else None)

    def __getattr__(self, k):
        return getattr(self._m, k)


class _Metered:
    def __init__(self, c):
        self._c = c
        self.messages = _MeteredMessages(c.messages)

    def __getattr__(self, k):
        return getattr(self._c, k)


def text_of(resp) -> str:
    parts, cur = [], []
    for b in resp.content:
        if getattr(b, "type", "") == "text":
            cur.append(getattr(b, "text", ""))
        elif cur:
            parts.append("".join(cur))
            cur = []
    if cur:
        parts.append("".join(cur))
    parts = [x.strip() for x in parts if x.strip()]
    return parts[-1] if parts else ""


def image_block(data: bytes | str, mime: str = "image/png") -> dict:
    b64 = data if isinstance(data, str) else base64.b64encode(data).decode()
    if mime == "image/jpg":
        mime = "image/jpeg"
    return {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}}


def complete(content, system: str | None = None, model: str | None = None,
             max_tokens: int = 2048, temperature: float | None = None, whole: bool = False) -> str:
    kwargs = dict(
        model=model or fast_model(),
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": content}],
    )
    if system:
        kwargs["system"] = system
    resp = anthropic_client().messages.create(**kwargs, extra_body=least_thinking(kwargs["model"]))
    if whole and getattr(resp, "stop_reason", "") == "max_tokens":
        raise RuntimeError("the answer was too long and got cut off")
    return _answer(resp, kwargs["model"], max_tokens)


def least_thinking(model: str) -> dict:
    m = (model or "").lower()
    if "haiku" in m and "5-5" in m:
        return {"thinking": {"type": "disabled"}}
    if "sonnet" in m and "5-5" in m:
        return {"thinking": {"type": "between_tools"}}
    return {}




def _answer(resp, model, max_tokens) -> str:
    text = text_of(resp)
    if not text:
        kinds = [getattr(b, "type", "?") for b in getattr(resp, "content", []) or []]
        print(f"[Claude] ⚠ {model} returned no text (stop: {getattr(resp, 'stop_reason', '?')}, "
              f"blocks: {kinds}, max_tokens {max_tokens})")
    return text


def search(query: str, max_uses: int = 3) -> str:
    try:
        import ai_providers
        if ai_providers.active() != "claude":
            raise RuntimeError("web search tool is Claude-only")
    except ImportError:
        pass
    resp = anthropic_client().messages.create(
        model=fast_model(),
        max_tokens=1500,
        system="You are a web search assistant. Answer factually and concisely with specific facts.",
        tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": max_uses}],
        messages=[{"role": "user", "content": query}],
    )
    text = text_of(resp)
    if not text:
        raise ValueError("Web search returned nothing.")
    return text


def strip_fences(text: str) -> str:
    clean = text.strip()
    if clean.startswith("```"):
        parts = clean.split("```")
        clean = parts[1] if len(parts) > 1 else clean
        if clean.lstrip().lower().startswith("json"):
            clean = clean.lstrip()[4:]
        elif clean.lstrip().lower().startswith("python"):
            clean = clean.lstrip()[6:]
    return clean.strip().rstrip("`").strip()


def _parse_json(text: str):
    clean = strip_fences(text or "")
    for cand in (clean, clean[clean.find("{"): clean.rfind("}") + 1] if "{" in clean else ""):
        if cand:
            try:
                return json.loads(cand)
            except Exception:
                continue
    return None


def complete_json(content, system: str, max_tokens: int = 3000):
    text = complete(content, system=system + "\nReturn ONLY valid JSON (escape any quotes inside strings). "
                    "Keep it compact.", max_tokens=max_tokens)
    obj = _parse_json(text)
    if obj is not None:
        return obj
    try:
        json.loads(strip_fences(text))
    except Exception as e:
        err = str(e)
    else:
        err = "unknown"
    fixed = complete("This JSON is invalid (" + err + "). Return the corrected, complete JSON only — same content, "
                     "shorter strings if it was cut off:\n\n" + (text or "")[-6000:],
                     system="You repair JSON. Output only valid JSON.", max_tokens=max_tokens)
    return _parse_json(fixed)


class _CompatClient:

    def chat(self, prompt: str, system: str = "You are a component of JARVIS. Be concise, helpful, and precise.",
             model=None, max_tokens: int = 2048, temperature: float = 0.7) -> str:
        return complete(prompt, system=system, max_tokens=max_tokens, temperature=temperature)

    def chat_json(self, prompt: str, system: str = "Return ONLY valid JSON. No markdown fences, no extra text.",
                  model=None, max_tokens: int = 2048) -> dict:
        raw = complete(prompt, system=system, max_tokens=max_tokens, temperature=0.2)
        clean = strip_fences(raw)
        try:
            return json.loads(clean)
        except json.JSONDecodeError:
            start, end = clean.find("{"), clean.rfind("}")
            if start != -1 and end > start:
                return json.loads(clean[start:end + 1])
            raise ValueError(f"Model returned unparseable JSON: {raw[:200]}")

    def vision(self, prompt: str, image_b64: str, mime: str = "image/png",
               system: str = "Analyze the image and describe what you see clearly and concisely.",
               model=None, max_tokens: int = 1024) -> str:
        return complete([image_block(image_b64, mime), {"type": "text", "text": prompt}],
                        system=system, max_tokens=max_tokens, temperature=0.2)

    def multi_turn(self, messages: list[dict], model=None, max_tokens: int = 2048, temperature: float = 0.7) -> str:
        system = "\n".join(m["content"] for m in messages if m["role"] == "system") or None
        convo = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
        kwargs = dict(model=fast_model(), max_tokens=max_tokens, messages=convo)
        if system:
            kwargs["system"] = system
        return _answer(anthropic_client().messages.create(**kwargs, extra_body=least_thinking(kwargs['model'])), kwargs['model'], max_tokens)

client = _CompatClient()
