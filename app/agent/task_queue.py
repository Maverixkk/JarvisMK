"""Background multi-step tasks, one at a time (rewritten from scratch Nov 22 for the public release plan: none of
the original Mark XXXV code is left in this file).

main.py's agent_task tool: get_queue().submit(goal, priority, speak) -> an 8-character id; get_all_statuses() for
"what's running"; cancel(id). Higher priority goes first, then oldest first. Each task runs on its own thread
through agent.executor.
"""
from __future__ import annotations

import threading
import time
import uuid
from enum import Enum


class TaskStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskPriority(Enum):
    HIGH = 1
    NORMAL = 2
    LOW = 3


_FINISHED = (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED)


class Task:
    def __init__(self, goal: str, priority: int, speak=None, on_complete=None):
        self.task_id = uuid.uuid4().hex[:8]
        self.goal = goal
        self.priority = priority
        self.created_at = time.time()
        self.status = TaskStatus.PENDING
        self.result = None
        self.error = ""
        self.speak = speak
        self.on_complete = on_complete
        self.cancel_flag = threading.Event()

    def order(self):
        return self.priority, self.created_at


class TaskQueue:
    def __init__(self, max_concurrent: int = 1):
        self.max_concurrent = max_concurrent
        self._tasks: dict = {}                            # id -> Task, every task this run
        self._waiting: list = []
        self._busy = 0
        self._on = False
        self._wake = threading.Condition()
        self._runner = None

    def start(self):
        if self._on:
            return
        self._on = True
        threading.Thread(target=self._loop, daemon=True, name="agent-tasks").start()
        print("[Tasks] background task queue on")

    def stop(self):
        self._on = False
        with self._wake:
            self._wake.notify_all()
        print("[Tasks] background task queue off")

    def submit(self, goal: str, priority: TaskPriority = TaskPriority.NORMAL, speak=None, on_complete=None) -> str:
        task = Task(goal, priority.value, speak, on_complete)
        with self._wake:
            self._tasks[task.task_id] = task
            self._waiting.append(task)
            self._waiting.sort(key=Task.order)
            self._wake.notify()
        print(f"[Tasks] queued {task.task_id}: {goal[:60]}")
        return task.task_id

    def cancel(self, task_id: str) -> bool:
        with self._wake:
            task = self._tasks.get(task_id)
            if task is None or task.status in _FINISHED:
                return False
            task.cancel_flag.set()
            task.status = TaskStatus.CANCELLED
        print(f"[Tasks] cancelled {task_id}")
        return True

    def get_all_statuses(self) -> list:
        with self._wake:
            return [{"task_id": t.task_id, "goal": t.goal[:50], "status": t.status.value}
                    for t in self._tasks.values()]

    def _next(self):
        if self._busy >= self.max_concurrent:
            return None
        return next((t for t in self._waiting if t.status == TaskStatus.PENDING and not t.cancel_flag.is_set()),
                    None)

    def _loop(self):
        while self._on:
            with self._wake:
                task = self._next()
                while self._on and task is None:
                    self._wake.wait(1.0)
                    task = self._next()
                if task is None:
                    return
                task.status = TaskStatus.RUNNING
                self._busy += 1
                self._waiting.remove(task)
            threading.Thread(target=self._run, args=(task,), daemon=True, name=f"agent-task-{task.task_id}").start()

    def _executor(self):
        if self._runner is None:
            from agent.executor import AgentExecutor
            self._runner = AgentExecutor()
        return self._runner

    def _run(self, task: Task):
        print(f"[Tasks] running {task.task_id}: {task.goal[:60]}")
        try:
            result = self._executor().execute(goal=task.goal, speak=task.speak, cancel_flag=task.cancel_flag)
        except Exception as e:
            with self._wake:
                task.status, task.error = TaskStatus.FAILED, str(e)
                self._busy -= 1
                self._wake.notify()
            print(f"[Tasks] {task.task_id} failed: {e}")
            return
        with self._wake:
            stopped = task.cancel_flag.is_set()
            task.status = TaskStatus.CANCELLED if stopped else TaskStatus.COMPLETED
            if not stopped:
                task.result = result
            self._busy -= 1
            self._wake.notify()
        if task.on_complete and not stopped:
            try:
                task.on_complete(task.task_id, result)
            except Exception as e:
                print(f"[Tasks] the finished-task callback failed: {e}")
        print(f"[Tasks] {task.task_id} finished")


_queue = TaskQueue()
_started = threading.Lock()


def get_queue() -> TaskQueue:
    with _started:
        _queue.start()
    return _queue
