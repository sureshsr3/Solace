"""Terminal scheduling syntax. Deadlines are stored as UTC epoch seconds."""
from datetime import datetime, timezone
import re

PRIORITIES = ("high", "normal", "low")
USAGE = "Usage: /schedule in 10m | every 1h | at 2030-01-01T09:00-05:00 [high|normal|low] /local <question>"


def schedule_request(text, now):
    parts = text.split(maxsplit=2)
    if len(parts) != 3:
        raise ValueError(USAGE)
    mode, value, request = parts
    if mode.lower() == "at":
        try:
            date = datetime.fromisoformat(value)
            if date.tzinfo is None:
                raise ValueError
            deadline = date.timestamp()
        except (ValueError, OverflowError, OSError):
            raise ValueError("Use an ISO time including a UTC offset or Z.") from None
        if deadline <= now:
            raise ValueError("Choose a future time.")
        return request, deadline, 0
    duration = re.fullmatch(r"([1-9][0-9]{0,7})([smhd])", value.lower())
    if not duration or mode.lower() not in {"in", "every"}:
        raise ValueError(USAGE)
    seconds = int(duration[1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[duration[2]]
    recurring = mode.lower() == "every"
    if seconds > 365 * 86400 or (recurring and seconds < 60):
        raise ValueError("Maximum delay is 365 days. Recurring intervals must be at least 60 seconds.")
    return request, now + seconds, seconds if recurring else 0


def next_deadline(due, interval, now):
    # Coalesce missed runs while keeping the original cadence.
    return due + max(1, int((now - due) // interval) + 1) * interval


def utc_label(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="seconds")
