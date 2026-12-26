"""Session-scoped notification preferences and encrypted timed reminders."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess

from scheduling import next_deadline
from session_reminders import Reminder, Reminders


def show_toast():
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-File",
                    str(Path(__file__).with_name("reminder_toast.ps1"))],
                   check=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class SavedReminders(Reminders):
    prefix = "s"
    scope = "Saved"

    def load(self, rows):
        self.items = {key: Reminder(text, due, period) for key, text, due, period in rows}
        self.next_id = max((int(key[1:]) for key in self.items), default=0) + 1

    def update(self, store, now, argument=None):
        if argument is None and not any(r.due is not None and r.due <= now for r in self.items.values()):
            return []
        staged = deepcopy(self)
        if argument is None:
            result = staged.drain(now)
        else:
            result = staged.command(argument, now, {})
        if staged.items != self.items:
            try:
                store.save_reminders(staged.items)
            except Exception:
                warning = "Reminder storage unavailable. Changes were not saved."
                return [warning] if argument is None else warning
            self.items, self.next_id = staged.items, staged.next_id
        return result


class DesktopAlerts:
    def __init__(self):
        self.enabled = False
        self.sent = {}
        self.failed = False

    def disable(self):
        self.enabled = False
        self.sent.clear()
        self.failed = False

    def deadlines(self, now, *groups):
        if not self.enabled:
            return []
        pending = {}
        notify = False
        deadlines = []
        for group in groups:
            for key, item in group.items.items():
                if item.due is None:
                    continue
                due = item.due
                last = self.sent.get(key)
                if last and last[0] == due:
                    due = last[1]
                if due is not None and due <= now:
                    notify = True
                    due = next_deadline(due, item.period, now) if item.period else None
                pending[key] = (item.due, due)
                if due is not None:
                    deadlines.append(due)
        self.sent = pending
        if notify:
            try:
                show_toast()
            except (OSError, subprocess.SubprocessError):
                self.failed = True
        return deadlines
