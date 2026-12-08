"""What to do when a step of a multi-step task fails (rewritten from scratch Nov 22 for the public release plan:
none of the original Mark XXXV code is left in this file).

analyze_error -> retry (a passing hiccup), skip (the task works without it), replan (try another way) or abort.
generate_fix -> a replacement step: a short program for the same job, run with the same rules as Jarvis's other
code (nothing deleted for good, no installing).
"""
from __future__ import annotations

import json
from enum import Enum


class ErrorDecision(Enum):
    RETRY = "retry"
    SKIP = "skip"
    REPLAN = "replan"
    ABORT = "abort"


SYSTEM = """A step of a multi-step job on someone's PC failed. Decide what to do next:
retry  - a passing problem (the network, a file in use, bad timing): the same step may work next time
skip   - the job can still succeed without this step
replan - the way it was tried was wrong: another tool or method should be tried
abort  - the job can't be done, or isn't safe to keep doing

Reply with JSON only, no ``` fences:
{"decision": "retry", "reason": "one sentence on why it failed", "fix_suggestion": "what to try instead (for replan)",
 "max_retries": 1, "user_message": "what to tell the user, 15 words at most"}"""


def _verdict(reason: str, fix: str, retries: int, message: str, decision=ErrorDecision.REPLAN) -> dict:
    return {"decision": decision, "reason": reason, "fix_suggestion": fix, "max_retries": retries,
            "user_message": message}


def analyze_error(step: dict, error: str, attempt: int = 1, max_attempts: int = 2) -> dict:
    if attempt >= max_attempts:
        print(f"[Task fix] step {step.get('step')} failed {attempt} times; trying another way")
        return _verdict(f"Failed {attempt} times: {error[:100]}", "Use a different tool or a different method", 0,
                        "That didn't work twice, sir, so I'm trying another way.")
    import claude_client as cc
    ask = (f"The step: tool {step.get('tool')}, \"{step.get('description')}\", critical: {bool(step.get('critical'))}\n"
           f"Its parameters: {json.dumps(step.get('parameters') or {})}\n"
           f"Attempt {attempt}. The error:\n{error[:500]}")
    try:
        got = json.loads(cc.strip_fences(cc.complete(ask, system=SYSTEM, model=cc.fast_model(), max_tokens=8000)))
        choice = str(got.get("decision") or "replan").lower()
        got["decision"] = next((d for d in ErrorDecision if d.value == choice), ErrorDecision.REPLAN)
        if step.get("critical") and got["decision"] == ErrorDecision.SKIP:
            got["decision"] = ErrorDecision.REPLAN       # (a step the job needs can't just be skipped)
            got["user_message"] = "I need that step, sir, so I'm finding another way to do it."
        print(f"[Task fix] {got['decision'].value}: {got.get('reason', '')}")
        return got
    except Exception as e:
        print(f"[Task fix] couldn't work out what went wrong ({e}); trying another way")
        return _verdict(str(e), "Try another way", 1, "Something went wrong, sir; I'm trying another way.")


def generate_fix(step: dict, error: str, fix_suggestion: str) -> dict:
    import claude_client as cc
    base = {"step": step.get("step"), "depends_on": step.get("depends_on", []), "critical": step.get("critical", False)}
    ask = (f"This step of a job failed: tool {step.get('tool')}, \"{step.get('description')}\", parameters "
           f"{json.dumps(step.get('parameters') or {})}.\nThe error: {error[:300]}\nWhat to try instead: "
           f"{fix_suggestion}\n\nWrite a short Python program that does the same job another way. It must not "
           "install anything or delete files. Reply with the code only: no explanation and no ``` fences.")
    try:
        code = cc.strip_fences(cc.complete(ask, model=cc.fast_model(), max_tokens=8000))
        return dict(base, tool="task_code", description=f"Another way to: {step.get('description')}",
                    parameters={"description": fix_suggestion, "code": code})
    except Exception as e:
        print(f"[Task fix] couldn't write a replacement ({e})")
        return dict(base, tool="generated_code", description=f"Another way to: {step.get('description')}",
                    parameters={"description": step.get("description", "")})
