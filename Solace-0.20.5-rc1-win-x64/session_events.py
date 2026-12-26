"""Bounded session event history. All operations run under the owning Tasks lock."""
from collections import deque
from dataclasses import dataclass
from typing import Literal

USAGE = "Use /events on, failures, list, clear or off."


@dataclass(frozen=True)
class TaskEvent:
    key: str
    outcome: Literal["completed", "failed"]

    def describe(self):
        return f"Task {self.key} {self.outcome}. Use /result {self.key}."


class EventInbox:
    LIMIT = 20

    def __init__(self):
        self.mode = "off"
        self.history = deque(maxlen=self.LIMIT)
        self.unread = 0

    def clear(self):
        self.history.clear()
        self.unread = 0

    def command(self, argument):
        if argument in {"on", "failures", "off"}:
            if self.mode != argument:
                self.clear()
                self.mode = argument
            return f"Task notices: {self.mode}."
        if argument == "clear":
            self.clear()
            return "Event history cleared."
        if argument == "list":
            self.unread = 0
            rows = [event.describe() for event in self.history]
            return f"Task notices: {self.mode}.\n" + ("\n".join(rows) or "No recent events.")
        return USAGE

    def publish(self, event):
        if self.mode == "off" or (self.mode == "failures" and event.outcome != "failed"):
            return
        self.history.append(event)
        self.unread += 1

    def forget(self, key):
        # Keep unread counts aligned with retained events when a task is removed.
        entries = list(self.history)
        pending = entries[max(0, len(entries) - self.unread):]
        self.unread = sum(event.key != key for event in pending)
        self.history.clear()
        self.history.extend(event for event in entries if event.key != key)

    def drain(self):
        if not self.unread:
            return ""
        count = min(self.unread, 3)
        lines = [event.describe() for event in list(self.history)[-count:]]
        if self.unread > count:
            lines.append(f"{self.unread - count} earlier notices. See /events list for recent events.")
        self.unread = 0
        return "\n".join(lines)
