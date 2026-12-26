"""In-memory terminal reminders. Called while holding the task queue lock."""
from dataclasses import dataclass

from evidence import suspicious
from privacy import sensitive
from scheduling import next_deadline, schedule_request, utc_label

USAGE = ("Use /remind in 10m <text>, at <ISO time with offset> <text>, every 1h <text>, "
         "after <task ID> <text>, save in 10m <text>, desktop on|off, list, snooze <ID> 5m, done <ID> or clear.")


@dataclass
class Reminder:
    text: str
    due: float | None = None
    period: int = 0
    task: str = ""
    outcome: str = ""

    def status(self):
        if self.task and not self.outcome:
            return f"waiting for task {self.task}"
        if self.due is None:
            return "delivered"
        repeat = f" every {self.period}s" if self.period else ""
        return utc_label(self.due) + repeat


class Reminders:
    LIMIT = 20
    prefix = ""
    scope = "Session"

    def __init__(self):
        self.items = {}
        self.next_id = 1

    def command(self, argument, now, jobs):
        if argument == "clear":
            self.items.clear()
            return "Session reminders cleared."
        if argument == "list":
            return "\n".join(f"{key} | {item.status()} | {item.text}"
                             for key, item in self.items.items()) or "No session reminders."
        parts = argument.split(maxsplit=2)
        if len(parts) == 2 and parts[0] == "done":
            return "Reminder removed." if self.items.pop(parts[1], None) else "Unknown reminder."
        if len(parts) != 3:
            return USAGE
        mode, value, text = parts
        if mode == "snooze":
            item = self.items.get(value)
            if not item:
                return "Unknown reminder."
            if item.task and not item.outcome:
                return "Wait for the task to finish before snoozing."
            try:
                _, deadline, _ = schedule_request(f"in {text} snooze", now)
            except ValueError:
                return USAGE
            if len(text.split()) != 1:
                return USAGE
            item.due = deadline
            return f"Reminder {value} snoozed until {utc_label(deadline)}."
        if mode not in {"in", "at", "every", "after"}:
            return USAGE
        if len(self.items) >= self.LIMIT:
            return "Reminder limit reached. Remove a reminder with /remind done <ID>."
        text = text.strip()
        if (not text or len(text) > 240 or not text.isprintable() or text.startswith("/")
                or sensitive(text) or suspicious(text)):
            return "Use plain reminder text up to 240 characters without sensitive details or commands."
        if mode == "after":
            task = jobs.get(value)
            if task is None or task.status() not in {"running", "scheduled", "queued"}:
                return "Choose an active task from /tasks."
            item = Reminder(text, task=value)
        else:
            try:
                _, deadline, period = schedule_request(argument, now)
                utc_label(deadline)
            except (ValueError, OverflowError, OSError):
                return USAGE
            item = Reminder(text, deadline, period)
        key = self.prefix + str(self.next_id)
        self.next_id += 1
        self.items[key] = item
        return f"{self.scope} reminder {key} | {item.status()} | next regular prompt after trigger."

    def finish(self, task, outcome, now):
        for item in self.items.values():
            if item.task == task and not item.outcome:
                item.outcome = outcome
                item.due = now

    def drain(self, now):
        lines = []
        for key, item in self.items.items():
            if item.due is None or now < item.due:
                continue
            context = f" | task {item.task} {item.outcome}" if item.task else ""
            lines.append(f"Reminder {key}{context} | {item.text}")
            item.due = next_deadline(item.due, item.period, now) if item.period else None
        return lines
