"""b352 (Dec 6, owner: "sub agents"): send_helpers runs 2-5 parts of a job at the same time, each its own AI
conversation, and hands back what each found. Only while "Sub-agents" is picked in Tools (it costs several times
more; the yellow caution says so). Helpers can't touch the PC: they think, write and (with Claude) search the web.
"""
import concurrent.futures as _cf

import claude_client as cc

_SYSTEM = ("You are one helper working on one part of a bigger job for Jarvis, a PC assistant. Do ONLY your part, "
           "thoroughly, and reply with the result itself (facts, a draft, a plan, a list), no greeting. You can't "
           "use the user's PC. Be clear about anything you're unsure of.")


def _one(task: str, context: str) -> str:
    import ai_providers
    model = cc.smart_model()
    kw = dict(model=model, max_tokens=3000, system=_SYSTEM,
              messages=[{"role": "user", "content": (f"The whole job, for context: {context}\n\n" if context else "")
                         + f"Your part: {task}"}])
    if ai_providers.active() == "claude":
        try:
            r = cc.anthropic_client().messages.create(
                **kw, tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 4}],
                extra_body={"output_config": {"effort": "medium"}})
            return cc.text_of(r) or "(no answer)"
        except Exception as e:
            print(f"[Helpers] with web search failed ({e}); trying without")
    r = cc.anthropic_client().messages.create(**kw, extra_body=cc.least_thinking(model))
    return cc.text_of(r) or "(no answer)"


def send_helpers(tasks: list | None = None, context: str = "", **_) -> str:
    tasks = [str(t).strip() for t in (tasks or []) if str(t).strip()][:5]
    if len(tasks) < 2:
        return "Give 2-5 separate parts (a part that needs another's result can't run at the same time)."
    try:
        import jarvis_modes
        jarvis_modes.helpers_used()
        jarvis_modes.doing(f"{len(tasks)} helpers working")
    except Exception:
        pass
    print(f"[Helpers] 🧩 {len(tasks)} helpers: {tasks}")
    out = [""] * len(tasks)
    with _cf.ThreadPoolExecutor(max_workers=len(tasks)) as ex:
        futs = {ex.submit(_one, t, context): i for i, t in enumerate(tasks)}
        for f in _cf.as_completed(futs):
            i = futs[f]
            try:
                out[i] = f.result()
            except Exception as e:
                out[i] = f"(this helper failed: {type(e).__name__}: {str(e)[:120]})"
    return "\n\n".join(f"── Helper {i + 1}: {tasks[i]}\n{out[i][:6000]}" for i in range(len(tasks))) + \
        "\n\n(Put these together for them; don't paste them all.)"


TOOLS = {"send_helpers": send_helpers}
DECLARATIONS = [{
    "name": "send_helpers",
    "description": ("Run 2-5 independent parts of a job at the same time, each by its own helper AI (research "
                    "different things, draft different sections, compare options). They can't use the PC. Returns "
                    "each helper's result; you combine them."),
    "parameters": {"type": "object", "properties": {
        "tasks": {"type": "array", "items": {"type": "string"},
                  "description": "2-5 separate parts, each complete on its own."},
        "context": {"type": "string", "description": "The whole job in a sentence or two."}},
        "required": ["tasks"]}}]
