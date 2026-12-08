"""Turns a multi-step goal into steps for Jarvis's tools (rewritten from scratch Nov 22 for the public release plan:
none of the original Mark XXXV code is left in this file).

create_plan(goal) -> {"goal": ..., "steps": [{"step", "tool", "description", "parameters", "critical"}]};
replan(...) for what's left after a step failed. If the AI's plan can't be read, one web search for the goal.
"""
from __future__ import annotations

import json

# The tools a step can use, with what each one takes. (cmd_control: anything else, done by a short program Jarvis
# writes; it follows the same rules as his other code: nothing deleted for good, no installing.)
TOOLS = """\
open_app: app_name (required)
web_search: query (required, clear and focused); mode "search" or "compare"; items (list, for compare); aspect
game_updater: action update / install / list / download_status / schedule (required); platform steam / epic / both;
  game_name; app_id; shutdown_when_done (true/false)
browser_control: action go_to / search / click / type / scroll / get_text / press / close (required); url; query; text;
  direction up / down
file_controller: action write / create_file / read / list / delete / move / copy / find / disk_usage / largest
  (required); path ("desktop" means the Desktop); name; content (for write / create_file); count
cmd_control: task (required, what to do in plain words, e.g. "open notes.txt on the Desktop in Notepad")
computer_settings: action (required); description; value
computer_control: action type / click / hotkey / press / scroll / screenshot / screen_find / screen_click (required);
  text; x, y; keys ("ctrl+c"); key; direction; description
screen_process: text (required, what to look for or ask about the screen); angle screen / camera
send_message: receiver, message_text, platform (all required)
reminder: date YYYY-MM-DD, time HH:MM, message (all required)
desktop_control: action wallpaper / organize / clean / list / task (required); path; task
youtube_video: action play / summarize / trending (required); query
weather_report: city (required)
flight_finder: origin, destination, date (all required)
code_helper: action write / edit / run / explain (required); description (required); language; output_path; file_path
dev_agent: description (required); language"""

EXAMPLES = [
    ("research how solar panels work and save it to a text file I can open",
     [("web_search", "find how solar panels work", {"query": "how do solar panels work explained"}),
      ("web_search", "find where solar power is going", {"query": "solar panel efficiency future"}),
      ("file_controller", "save the findings on the Desktop",
       {"action": "write", "path": "desktop", "name": "solar_panels.txt", "content": "SOLAR PANELS\n\n"}),
      ("cmd_control", "open the file", {"task": "open solar_panels.txt on the Desktop in Notepad"})]),
    ("how much is Ethereum worth right now", [("web_search", "look up the price", {"query": "Ethereum price USD now"})]),
    ("show me what's in Downloads and the 3 biggest files",
     [("file_controller", "list Downloads", {"action": "list", "path": "downloads"}),
      ("file_controller", "find the biggest files", {"action": "largest", "path": "downloads", "count": 3})]),
    ("install Rocket League", [("game_updater", "install it from Steam",
                                {"action": "install", "platform": "steam", "game_name": "Rocket League"})]),
    ("text Sam on Discord that I'm running late",
     [("send_message", "send the message", {"receiver": "Sam", "message_text": "I'm running late",
                                            "platform": "Discord"})]),
]


def _examples() -> str:
    rows = []
    for goal, steps in EXAMPLES:
        plan = {"goal": goal, "steps": [{"step": i + 1, "tool": t, "description": d, "parameters": p,
                                         "critical": True} for i, (t, d, p) in enumerate(steps)]}
        rows.append(json.dumps(plan))
    return "\n".join(rows)


SYSTEM = f"""You plan multi-step jobs for Jarvis, a PC assistant. Split the goal into the fewest steps that do it
(5 at most), each using one of these tools:

{TOOLS}

Rules: never use a tool called generated_code (there isn't one). Each step stands alone: its parameters can't refer
to an earlier step's result (a file step that saves research gets the findings added for it). Look things up with
web_search, save with file_controller, open files or run anything else with cmd_control.

Reply with JSON only, no ``` fences, shaped like these examples:
{_examples()}"""


def _ask(text: str, careful: bool) -> dict:
    import claude_client as cc
    reply = cc.complete(text, system=SYSTEM, model=cc.smart_model() if careful else cc.fast_model(), max_tokens=8000)
    plan = json.loads(cc.strip_fences(reply or ""))
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        raise ValueError("the plan has no list of steps")
    for s in plan["steps"]:
        if s.get("tool") == "generated_code":           # (told not to; a search for what it wanted instead)
            print(f"[Planner] step {s.get('step')} asked for generated_code; searching instead")
            s["tool"], s["parameters"] = "web_search", {"query": str(s.get("description") or "")[:200]}
    return plan


def just_search(goal: str) -> dict:
    print("[Planner] couldn't plan it; one web search instead")
    return {"goal": goal, "steps": [{"step": 1, "tool": "web_search", "description": f"Search for: {goal}",
                                     "parameters": {"query": goal}, "critical": True}]}


def create_plan(goal: str, context: str = "") -> dict:
    try:
        plan = _ask(f"Goal: {goal}" + (f"\n\nContext: {context}" if context else ""), careful=False)
    except Exception as e:
        print(f"[Planner] the plan didn't work out ({e})")
        return just_search(goal)
    print(f"[Planner] {len(plan['steps'])} step(s)")
    for s in plan["steps"]:
        print(f"  {s.get('step')}. [{s.get('tool')}] {s.get('description')}")
    return plan


def replan(goal: str, completed_steps: list, failed_step: dict, error: str) -> dict:
    done = "\n".join(f"  - step {s.get('step')} ({s.get('tool')}) is done" for s in completed_steps) or "  (nothing yet)"
    try:
        plan = _ask(f"Goal: {goal}\n\nDone so far:\n{done}\n\nThis step failed: [{failed_step.get('tool')}] "
                    f"{failed_step.get('description')}\nThe error: {error}\n\nPlan only what's still left, a "
                    "different way, without repeating finished steps.", careful=True)
    except Exception as e:
        print(f"[Planner] the new plan didn't work out ({e})")
        return just_search(goal)
    print(f"[Planner] new plan: {len(plan['steps'])} step(s)")
    return plan
