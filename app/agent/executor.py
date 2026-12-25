from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from agent.error_handler import ErrorDecision, analyze_error, generate_fix
from agent.planner import create_plan, replan

_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CODE_TIMEOUT = 120
TRIES = 3
REPLANS = 2


def _desktop() -> Path:
    from actions.winutil import folder
    return folder("desktop")


def _python() -> str:
    exe = Path(sys.executable)
    plain = exe.with_name("python.exe")
    return str(plain) if exe.name.lower() == "pythonw.exe" and plain.exists() else sys.executable


def run_task_code(code: str) -> str:
    import no_delete
    code = (code or "").strip()
    if not code:
        raise RuntimeError("There was no code to run.")
    fd, path = tempfile.mkstemp(suffix=".py", prefix="jarvis_task_")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(code)
    env = no_delete.guarded_env()
    env["PIP_NO_INDEX"] = "1"
    print(f"[Task] running a program I wrote: {path}")
    try:
        done = subprocess.run([_python(), path], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=CODE_TIMEOUT, cwd=str(Path.home()), env=env, creationflags=_HIDDEN)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"The program was still running after {CODE_TIMEOUT} seconds.")
    except Exception as e:
        raise RuntimeError(f"The program didn't run: {e}")
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    out, err = done.stdout.strip(), done.stderr.strip()
    if done.returncode == 0:
        return out or "Done."
    raise RuntimeError(f"The program went wrong: {(err or out)[:400] or 'it stopped with an error'}")


def write_and_run(job: str, speak=None) -> str:
    import claude_client as cc
    if speak:
        speak("I'm writing a little program for this, sir.")
    from actions.winutil import folder
    home = Path.home()
    system = ("You write short, complete Python programs for jobs on a Windows PC. Use the standard library and "
              "packages that are normally installed; never install anything, and never delete files. Reply with the "
              f"code only, no explanation and no ``` fences.\nFolders: Desktop = r'{_desktop()}', Downloads = "
              f"r'{home / 'Downloads'}', Documents = r'{folder('documents')}', Home = r'{home}'.")
    try:
        code = cc.strip_fences(cc.complete(f"Write a Python program that does this:\n\n{job}", system=system,
                                           model=cc.smart_model(), max_tokens=8000))
    except Exception as e:
        raise RuntimeError(f"I couldn't write the program: {e}") from e
    return run_task_code(code)


def _language(text: str) -> str:
    import claude_client as cc
    try:
        return cc.complete(f"Which language is this written in? Reply with just its English name.\n\n{text[:200]}",
                           model=cc.fast_model(), max_tokens=8000).strip() or "English"
    except Exception:
        return "English"


def _in_goal_language(text: str, goal: str) -> str:
    if not goal:
        return text
    lang = _language(goal)
    if lang.lower().startswith("english"):
        return text
    import claude_client as cc
    try:
        print(f"[Task] putting the findings into {lang}")
        return cc.complete(f"Translate all of this into {lang}, keeping every fact, number and the layout. Reply "
                           f"with the translation only.\n\n{text[:4000]}", model=cc.smart_model(),
                           max_tokens=8000).strip()
    except Exception as e:
        print(f"[Task] couldn't translate ({e})")
        return text


def add_findings(params: dict, tool: str, results: dict, goal: str = "") -> dict:
    if not results or tool != "file_controller" or params.get("action") not in ("write", "create_file"):
        return params
    if len(str(params.get("content") or "")) >= 50:
        return params
    found = [r for r in results.values() if r and len(r) > 100 and r not in ("Done.", "Completed.")]
    if not found:
        return params
    print("[Task] adding the earlier findings to the file")
    return dict(params, content=_in_goal_language("\n\n---\n\n".join(found), goal))


def _look_at_screen(p: dict) -> str:
    from actions.screen_processor import screen_process
    shot = screen_process(parameters=p, player=None)
    if not isinstance(shot, dict):
        return str(shot)
    from claude_client import client
    return client.vision(p.get("text") or "Describe what you see.", shot["image_b64"], shot["media_type"])


def _tool(name: str, p: dict, speak=None) -> str:
    if name == "open_app":
        from actions.direct_control import open_app
        return open_app(app_name=p.get("app_name", "")) or "Done."
    if name == "screen_process":
        return _look_at_screen(p)
    if name == "reminder":
        from reminders import reminder
        return reminder(parameters=p) or "Done."
    if name == "cmd_control":
        return write_and_run(str(p.get("task") or p), speak)
    if name == "task_code":
        return run_task_code(str(p.get("code") or ""))
    if name == "generated_code":
        if not p.get("description"):
            raise ValueError("generated_code needs a description.")
        return write_and_run(p["description"], speak)
    plain = {
        "web_search": ("actions.web_search", "web_search", False),
        "game_updater": ("actions.game_updater", "game_updater", True),
        "browser_control": ("actions.browser_control", "browser_control", False),
        "file_controller": ("actions.file_controller", "file_controller", False),
        "code_helper": ("actions.code_helper", "code_helper", True),
        "dev_agent": ("actions.dev_agent", "dev_agent", True),
        "send_message": ("actions.send_message", "send_message", False),
        "youtube_video": ("actions.youtube_video", "youtube_video", False),
        "weather_report": ("actions.weather_report", "weather_action", False),
        "computer_settings": ("actions.computer_settings", "computer_settings", False),
        "desktop_control": ("actions.desktop", "desktop_control", False),
        "computer_control": ("actions.computer_control", "computer_control", False),
        "flight_finder": ("actions.flight_finder", "flight_finder", True),
    }
    if name not in plain:
        print(f"[Task] there's no '{name}' tool; writing a program for it instead")
        return write_and_run(f"Do this: {p}", speak)
    module, func, wants_speak = plain[name]
    import importlib
    fn = getattr(importlib.import_module(module), func)
    extra = {"speak": speak} if wants_speak else {}
    return fn(parameters=p, player=None, **extra) or "Done."


class AgentExecutor:
    MAX_REPLAN_ATTEMPTS = REPLANS

    def execute(self, goal: str, speak=None, cancel_flag: threading.Event | None = None) -> str:
        def say(msg: str) -> str:
            if speak:
                speak(msg)
            return msg

        stopped = lambda: bool(cancel_flag and cancel_flag.is_set())
        print(f"\n[Task] goal: {goal}")
        plan, done, results, replans = create_plan(goal), [], {}, 0
        while True:
            steps = plan.get("steps") or []
            if not steps:
                return say("I couldn't work out the steps for that, sir.")
            failed, why = None, ""
            for step in steps:
                if stopped():
                    say("Stopped that task, sir.")
                    return "Task cancelled."
                num, tool = step.get("step", "?"), step.get("tool", "generated_code")
                params = add_findings(step.get("parameters") or {}, tool, results, goal)
                print(f"\n[Task] step {num}: [{tool}] {step.get('description', '')}")
                ok, n = False, 1
                while n <= TRIES and not stopped():
                    try:
                        results[num] = _tool(tool, params, speak)
                        done.append(step)
                        print(f"[Task] step {num} done: {str(results[num])[:100]}")
                        ok = True
                        break
                    except Exception as e:
                        err = str(e)
                        print(f"[Task] step {num}, try {n}, went wrong: {err}")
                        verdict = analyze_error(step, err, attempt=n)
                        if verdict.get("user_message"):
                            say(verdict["user_message"])
                        choice = verdict["decision"]
                        if choice == ErrorDecision.RETRY:
                            n += 1
                            time.sleep(2)
                            continue
                        if choice == ErrorDecision.SKIP:
                            print(f"[Task] skipping step {num}")
                            done.append(step)
                            ok = True
                            break
                        if choice == ErrorDecision.ABORT:
                            return say(f"I've stopped that task, sir. {verdict.get('reason', '')}".strip())
                        if verdict.get("fix_suggestion") and tool != "generated_code":
                            try:
                                swap = generate_fix(step, err, verdict["fix_suggestion"])
                                say("I'm trying another way, sir.")
                                results[num] = _tool(swap["tool"], swap["parameters"], speak)
                                done.append(step)
                                ok = True
                                break
                            except Exception as fix_err:
                                print(f"[Task] the other way didn't work either: {fix_err}")
                        failed, why = step, err
                        break
                if not ok and stopped():
                    say("Stopped that task, sir.")
                    return "Task cancelled."
                if not ok and failed is None:
                    failed, why = step, "It kept going wrong."
                if failed is not None:
                    break
            if failed is None:
                return self._summarize(goal, done, results, speak)
            if replans >= REPLANS:
                return say(f"I couldn't finish that, sir, even after trying {replans} other ways.")
            if stopped():
                say("Stopped that task, sir.")
                return "Task cancelled."
            say("Let me try that a different way, sir.")
            replans += 1
            plan = replan(goal, done, failed, why)

    def _summarize(self, goal: str, done: list, results: dict, speak=None) -> str:
        import claude_client as cc
        steps = "\n".join(f"- {s.get('description', '')}: {str(results.get(s.get('step', '?'), '(skipped)'))[:600]}"
                          for s in done)
        try:
            line = cc.complete(f'The user asked: "{goal}"\nThe steps, each with what it said:\n{steps}'
                               "\n\nIn one or two natural sentences, tell the user what got done, or the answer if they "
                               "asked for one, calling them sir. If a step says it didn't work, or is waiting for a "
                               "yes, say so; never call it done.", model=cc.fast_model(),
                               max_tokens=8000).strip()
        except Exception:
            line = f"All done, sir: {len(done)} step(s) for {goal[:60]}."
        if speak:
            speak(line)
        return line
