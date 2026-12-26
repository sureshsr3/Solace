"""Bounded background work for local queries within an authenticated session."""
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from collections import Counter
from dataclasses import dataclass
from threading import RLock, Timer
import time
import json
import missions
from scheduling import PRIORITIES, schedule_request, next_deadline, utc_label

import security_audit as audit
import error_tracking
from document_rag import DocumentIndex
from job_context import JobContext, checkpoint, current_job
from local_provider import LocalProvider
from session_reminders import Reminders
from reminder_alerts import DesktopAlerts, SavedReminders
from suggestions import Suggestions
from task_rules import TaskRules
from session_events import EventInbox, TaskEvent
from permissions import BACKGROUND, authorize_command, route_allowed
from semantic_memory import SemanticMemory
from task_store import TaskStore
from session_cache import CURRENT, using_cache
from resource_monitor import CURRENT_MONITOR, SAMPLE_SECONDS, using_monitor
from privacy import check, PrivacyError


class InterruptedTask(RuntimeError):
    pass


@dataclass
class Task:
    command: str
    context: JobContext
    future: Future
    question: str = ""
    priority: str = "normal"
    due: float = 0
    period: int = 0
    latest: str | None = None
    waiting: bool = False
    ready_at: float | None = None
    started: float | None = None

    def status(self):
        if self.context.cancelled.is_set():
            return "cancelled"
        if self.future.done():
            return "failed" if self.future.exception() else "completed"
        if self.waiting:
            return "scheduled"
        return "running" if self.future.running() else "queued"


def execute(command, context, question, memory):
    token = current_job.set(context)
    try:
        checkpoint()
        local = LocalProvider()
        if command == "/local":
            answer = local.generate(question)
        elif command == "/ask-memory":
            answer = SemanticMemory(memory).ask_local(question, local)
        elif command in {"/ask-docs", "/search-docs"}:
            answer = DocumentIndex().command(f"{command} {question}", local)
        else:
            raise ValueError("Unsupported background action")
        checkpoint()
        return "\n".join([*context.notices, answer])
    finally:
        current_job.reset(token)


class Tasks:
    WORKERS = 2
    MAX_ACTIVE = 8
    MAX_HISTORY = 20

    def __init__(self, memory, *, clock=time.time):
        self.clock = clock
        self.timer = None
        self.busy = 0
        self.memory = memory
        self.cache = CURRENT.get()
        self.monitor = CURRENT_MONITOR.get()
        self.pool = ThreadPoolExecutor(max_workers=self.WORKERS, thread_name_prefix="assistant")
        self.lock = RLock()
        self.events = EventInbox()
        self.reminders = Reminders()
        self.saved_reminders = SavedReminders()
        self.alerts = DesktopAlerts()
        self.suggestions = Suggestions()
        self.rules = TaskRules()
        self.jobs = {}
        self.next_id = 1
        self.closed = False
        self.store = None

    def resume(self, path):
        with self.lock:
            if self.closed or self.store is not None:
                raise RuntimeError("Queue already opened or closed")
            store = TaskStore(path)
            try:
                rows = store.open()
                self.saved_reminders.load(store.load_reminders())
                self.suggestions.load(store.load_scores())
            except Exception as error:
                error_tracking.capture("storage", error)
                store.close()
                audit.record("task", "failed")
                print("Saved tasks unavailable. Check for another session or a damaged queue.")
                return
            self.store = store
            for number, command, question, state, answer, priority, due, period in rows:
                key = f"p{number}"
                if state == "pending":
                    self.jobs[key] = Task(command, JobContext(), Future(), question,
                                          priority, due, period, answer)
                    audit.record("task", "resumed", command)
                    continue
                context = JobContext()
                future = Future()
                if state == "completed":
                    future.set_result(answer)
                elif state == "cancelled":
                    context.cancel()
                    future.cancel()
                elif state == "interrupted":
                    future.set_exception(InterruptedTask())
                else:
                    future.set_exception(RuntimeError("Saved task failed"))
                self.jobs[key] = Task(command, context, future, priority=priority,
                                      latest=answer if command == "/mission" and state == "failed" else None)
            self._dispatch()
            if rows:
                print(f"Loaded {len(rows)} saved tasks. Use /tasks to check their status.")

    def _wake(self):
        with self.lock:
            if not self.closed:
                self._dispatch()

    def resource_report(self):
        with self.lock:
            states = Counter(task.status() for task in self.jobs.values())
            return self.monitor.report(states, self.busy)

    def _dispatch(self):
        """Select only ready work. Keep the executor's own FIFO queue empty."""
        if self.closed:
            return
        if self.timer:
            self.timer.cancel()
            self.timer = None
        now = self.clock()
        ready = []
        deadlines = self.alerts.deadlines(now, self.reminders, self.saved_reminders)
        for key, task in self.jobs.items():
            if task.future.done() or task.future.running():
                continue
            task.waiting = task.due > now
            if task.waiting:
                deadlines.append(task.due)
            else:
                if self.monitor and task.ready_at is None:
                    task.ready_at = self.monitor.clock()
                ready.append((key, task))
        # Stable sort preserves insertion order at equal priority.
        ready.sort(key=lambda pair: PRIORITIES.index(pair[1].priority))
        capacity = self.monitor.worker_limit() if self.monitor else self.WORKERS
        slots = max(0, min(capacity, self.WORKERS) - self.busy)
        if len(ready) > slots and capacity < self.WORKERS:
            # Revisit ready jobs even when all starts have been suspended.
            deadlines.append(now + SAMPLE_SECONDS)
        for key, task in ready[:slots]:
            task.future.set_running_or_notify_cancel()
            if self.monitor:
                task.started = self.monitor.task_started(task.ready_at)
            self.busy += 1
            self.pool.submit(self._worker, key, task)
        if deadlines:
            delay = min(60, min(deadlines) - now)
            self.timer = Timer(delay, self._wake)
            self.timer.daemon = True
            self.timer.start()

    def _mission(self, key, task):
        steps = missions.plan(task.question)
        answers = missions.restore(task.latest, steps)
        for index in range(len(answers), len(steps)):
            with self.lock:
                if self.closed or task.context.cancelled.is_set():
                    raise CancelledError()
            command, question = steps[index]
            if command == "/synthesize":
                command, question = "/local", missions.synthesis(question, answers)
            if command not in BACKGROUND or not route_allowed(BACKGROUND[command]):
                raise PermissionError
            task.context.notices.clear()
            answer = execute(command, task.context, question, self.memory)
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("Empty step result.")
            check(answer)
            answers.append(answer)
            if len(answers) < len(steps):
                snapshot = json.dumps(answers, ensure_ascii=False)
                with self.lock:
                    if self.closed or task.context.cancelled.is_set():
                        raise CancelledError()
                    self.store.checkpoint(key, snapshot)
                    task.latest = snapshot
        return missions.report(answers)

    def _worker(self, key, task):
        saved = key.startswith("p")
        try:
            if saved:
                if task.command == "/mission":
                    missions.plan(task.question)
                elif (task.command not in BACKGROUND or authorize_command(task.command, task.question)
                        or not route_allowed(BACKGROUND[task.command])):
                    audit.record("task", "denied")
                    raise PermissionError("Saved command no longer allowed")
                check(task.question)
                with self.lock:
                    if self.closed or task.context.cancelled.is_set():
                        raise CancelledError()
                    self.store.begin(key)
            with using_cache(self.cache, fresh=bool(task.due)), using_monitor(self.monitor):
                if saved and task.command == "/mission":
                    answer = self._mission(key, task)
                else:
                    answer = execute(task.command, task.context, task.question, self.memory)
            with self.lock:
                if self.closed or task.context.cancelled.is_set():
                    raise CancelledError()
                due = next_deadline(task.due, task.period, self.clock()) if task.period else None
                if saved:
                    self.store.finish(key, "completed", answer, next_due=due)
                if due is not None:
                    self.jobs[key] = Task(task.command, JobContext(), Future(), task.question,
                                          task.priority, due, task.period, answer, waiting=True)
                task.question = ""
                if self.monitor:
                    self.monitor.task_finished("completed", task.started)
                self._publish(key, task, "completed")
                task.future.set_result(answer)
                audit.record("task", "success", task.command)
        except Exception as error:
            with self.lock:
                if self.closed or task.context.cancelled.is_set():
                    error = CancelledError()
                else:
                    error_tracking.capture("worker", error)
                    if saved:
                        try:
                            if task.command == "/mission" and task.latest:
                                self.store.finish(key, "failed", task.latest)
                            else:
                                self.store.finish(key, "failed")
                        except Exception as storage_error:
                            error_tracking.capture("storage", storage_error)
                            error = RuntimeError("Could not save failure state")
                    audit.record("task", "failed", task.command)
                    self._publish(key, task, "failed")
                    if self.monitor:
                        self.monitor.task_finished("failed", task.started)
                task.question = ""
                if not task.future.done():
                    task.future.set_exception(error)
        finally:
            with self.lock:
                self.busy -= 1
                self._dispatch()

    def submit(self, request, *, persist=False, due=0, period=0, return_id=False):
        if persist and self.store is None:
            return "Saved tasks unavailable in this session."
        parts = request.split(maxsplit=1)
        priority = "normal"
        if parts and parts[0].lower() in PRIORITIES:
            priority = parts[0].lower()
            parts = parts[1].split(maxsplit=1) if len(parts) > 1 else []
        command = parts[0].lower() if parts else ""
        question = parts[1] if len(parts) == 2 else ""
        if command not in BACKGROUND or authorize_command(command, question):
            audit.record("task", "denied")
            prefix = "/schedule <timing>" if due else ("/persist" if persist else "/async")
            return f"Usage: {prefix} " + " | ".join(sorted(BACKGROUND)) + " <question>"
        if not route_allowed(BACKGROUND[command]):
            audit.record("task", "denied", command)
            return "Permission denied"
        if sum(not task.future.done() for task in self.jobs.values()) >= self.MAX_ACTIVE:
            return "Task queue full. Wait for a task to finish or cancel a queued or scheduled task."
        if persist:
            key = self.store.enqueue(command, question, priority, due, period)
        else:
            transient = [k for k in self.jobs if not k.startswith("p")]
            if len(transient) >= self.MAX_HISTORY:
                oldest = next(k for k in transient if self.jobs[k].future.done())
                self.events.forget(oldest)
                del self.jobs[oldest]
            key = str(self.next_id)
            self.next_id += 1
        self.jobs[key] = Task(command, JobContext(), Future(), question, priority, due, period)
        audit.record("task", "scheduled" if due else "queued", command)
        self._dispatch()
        if return_id:
            return key
        when = f" for {utc_label(due)}" if due else ""
        message = f"Task {key} submitted{when}. Use /result {key} to read it."
        if self.monitor and not due and self.monitor.worker_limit() == 0:
            message += " Waiting for system resources. See /resources."
        return message

    def change_priority(self, argument):
        parts = argument.lower().split()
        if len(parts) != 2 or parts[1] not in PRIORITIES:
            return "Usage: /priority <id> high|normal|low"
        key, priority = parts
        task = self.jobs.get(key)
        if not task or task.status() not in {"queued", "scheduled"}:
            return "Choose a queued or scheduled task."
        if key.startswith("p"):
            self.store.set_priority(key, priority)
        task.priority = priority
        audit.record("task", "reprioritized", task.command)
        self._dispatch()
        return f"Task {key} priority set to {priority}."

    @staticmethod
    def describe(key, task):
        line = f"{key} | {task.command} | {task.status()} | {task.priority}"
        if task.command == "/mission" and task.question and task.status() in {"queued", "running"}:
            line += f" | {len(json.loads(task.latest or '[]'))}/{len(task.question.split('->'))} saved"
        if task.due and not task.future.done():
            line += f" | due {utc_label(task.due)}"
            if task.period:
                line += f" | every {task.period}s"
        return line

    def cancel(self, task, *, pause=False):
        task.context.cancel()
        if task.future.cancel():
            task.question = ""
        if self.monitor:
            self.monitor.task_finished("paused" if pause else "cancelled", task.started)
        audit.record("task", "paused" if pause else "cancelled", task.command)

    def _publish(self, key, task, outcome):
        self.events.publish(TaskEvent(key, outcome))
        self.rules.publish(task.command, outcome)
        self.reminders.finish(key, outcome, self.clock())

    def notices(self):
        with self.lock:
            lines, actions = self.rules.drain()
            now = self.clock()
            # The prompt can win the race with a timer at the same deadline.
            if self.alerts.enabled:
                self.alerts.deadlines(now, self.reminders, self.saved_reminders)
            lines.extend(self.reminders.drain(now))
            if self.store and not self.closed:
                lines.extend(self.saved_reminders.update(self.store, now))
            if self.alerts.failed:
                lines.append("Windows notification failed. Terminal reminders remain available.")
                self.alerts.failed = False
            notices = self.events.drain()
            if notices:
                lines.append(notices)
            if "queue" in actions:
                counts = Counter(task.status() for task in self.jobs.values())
                lines.append("Tasks | " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
                             if counts else "No tasks remaining.")
            if "resources" in actions:
                lines.append(self.resource_report() if self.monitor else "Resource monitor unavailable.")
            suggestion = self.suggestions.notice(self)
            if suggestion:
                lines.append(suggestion)
            return "\n".join(lines)

    def _remind(self, argument):
        now = self.clock()
        if argument == "desktop off":
            self.alerts.disable()
            return "Windows reminder alerts disabled."
        if argument == "desktop on":
            self.alerts.enabled = True
            return "Generic Windows reminder alerts enabled for this session."
        if argument == "list":
            rows = self.reminders.command(argument, now, self.jobs)
            if self.saved_reminders.items:
                rows += "\nSaved reminders\n" + self.saved_reminders.command("list", now, {})
            return rows
        parts = argument.split()
        if parts and parts[0] == "save":
            if len(parts) < 4 or parts[1] not in {"in", "at", "every"}:
                return "Use /remind save in 10m <text>, at <ISO time> <text> or every 1h <text>."
            argument = argument.split(maxsplit=1)[1]
        elif not (len(parts) >= 2 and parts[0] in {"done", "snooze"} and parts[1].startswith("s")):
            return self.reminders.command(argument, now, self.jobs)
        if not self.store:
            return "Saved reminders unavailable in this session."
        return self.saved_reminders.update(self.store, now, argument)

    def command(self, command, argument):
        if command == "/mission":
            if self.store is None:
                return "Saved tasks unavailable in this session."
            if not missions.approve(argument):
                audit.record("task", "cancelled", command)
                return "Mission cancelled."
            with self.lock:
                if self.closed or sum(not job.future.done() for job in self.jobs.values()) >= self.MAX_ACTIVE:
                    return "Session closed or queue full."
                key = self.store.enqueue(command, argument)
                self.jobs[key] = Task(command, JobContext(), Future(), argument)
                audit.record("task", "queued", command)
                self._dispatch()
                return f"Mission {key} submitted. Use /tasks or /result {key}."
        with self.lock:
            if self.closed:
                return "Session closed."
            if command == "/remind":
                result = self._remind(argument)
                if self.alerts.enabled:
                    self._dispatch()
                return result
            if command == "/suggest":
                return self.suggestions.command(argument, self)
            if command == "/rules":
                return self.rules.command(argument)
            if command == "/events":
                return self.events.command(argument)
            if command == "/schedule":
                request, due, period = schedule_request(argument, self.clock())
                return self.submit(request, persist=True, due=due, period=period)
            if command == "/priority":
                return self.change_priority(argument)
            if command == "/schedules":
                return "\n".join(self.describe(key, job) for key, job in self.jobs.items()
                                  if job.due and not job.future.done()
                                  and not job.context.cancelled.is_set()) or "No active schedules."
            if command in {"/async", "/persist"}:
                return self.submit(argument, persist=command == "/persist")
            if command == "/tasks":
                return "\n".join(self.describe(key, job)
                                 for key, job in self.jobs.items()) or "No tasks this session."
            task = self.jobs.get(argument)
            if task is None:
                return "Unknown task. Use /tasks."
            status = task.status()
            if command == "/forget-task":
                if status in {"queued", "running", "scheduled"}:
                    return "Cancel the task first or wait for it to finish."
                if argument.startswith("p"):
                    self.store.forget(argument)
                self.events.forget(argument)
                del self.jobs[argument]
                audit.record("task", "removed", task.command)
                return f"Task {argument} removed."
            if command == "/cancel" and status in {"queued", "running", "scheduled"}:
                if argument.startswith("p"):
                    self.store.finish(argument, "cancelled")
                self.cancel(task)
                self.reminders.finish(argument, "cancelled", self.clock())
                self._dispatch()
                return f"Task {argument} cancelled."
            if command == "/result" and task.latest is not None and status in {"scheduled", "queued", "running"}:
                if task.command == "/mission":
                    return "Saved mission progress\n" + missions.report(json.loads(task.latest))
                return "Latest completed run:\n" + task.latest
            if command == "/result" and status == "completed":
                return task.future.result()
            if status == "failed":
                if task.command == "/mission" and task.latest:
                    return "Mission failed. Saved steps only.\n" + missions.report(json.loads(task.latest))
                if isinstance(task.future.exception(), InterruptedTask):
                    return f"Task {argument} stopped after repeated interruptions. Submit a new task to try again."
                if isinstance(task.future.exception(), PrivacyError):
                    return "Privacy filter blocked saving this answer."
                return f"Task {argument} failed. Check the local service and retry."
            return f"Task {argument} is {status}."

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.events.command("off")
            self.rules.command("clear")
            self.suggestions = Suggestions()
            self.alerts.disable()
            self.saved_reminders.items.clear()
            self.reminders.items.clear()
            if self.timer:
                self.timer.cancel()
                self.timer = None
            pause = False
            for key, task in self.jobs.items():
                if task.status() in {"queued", "running", "scheduled"}:
                    if key.startswith("p") and task.future.running():
                        pause = True
                    self.cancel(task, pause=key.startswith("p"))
            self.jobs.clear()
            if self.store is not None:
                try:
                    if pause:
                        self.store.pause_running()
                except Exception as error:
                    error_tracking.capture("storage", error)
                    audit.record("task", "failed")
                    print("Unable to save pause state. Running jobs may count as interrupted.")
                finally:
                    self.store.close()
        self.pool.shutdown(wait=False, cancel_futures=True)
