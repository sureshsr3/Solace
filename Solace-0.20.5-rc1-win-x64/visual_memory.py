"""One reviewed window summary per authenticated terminal session."""
from contextvars import ContextVar

CURRENT = ContextVar("visual_memory", default=None)
USAGE = "Use /snapshot save <app or ID>, /snapshot compare <app or ID>, /snapshot show or /snapshot clear."


def clear():
    slot = CURRENT.get()
    if slot is not None:
        slot.clear()


def identity(window):
    # A document title may change inside the same application window.
    return (window.key, window.hwnd, window.pid, window.started, window.thread, window.kind)


def describe(summary, labels):
    controls = ", ".join(labels) or "none reported"
    return f"> {summary}\nObserved controls: {controls}"


def compare(slot, summary, labels):
    before = set(slot["labels"])
    now = set(labels)
    lines = ["Observed control labels (partial lists)"]
    if before == now:
        lines.append("No label differences detected.")
    else:
        if now - before:
            lines.append("Only now: " + ", ".join(sorted(now - before)))
        if before - now:
            lines.append("Only earlier: " + ", ".join(sorted(before - now)))
    lines.extend(["Earlier estimate", "> " + slot["summary"], "Current estimate", "> " + summary])
    return "\n".join(lines)


def review(slot, window, summary, labels, *, ask, active):
    if not summary or len(summary) > 1000:
        return None
    reply = ask(f"Window estimate\n{describe(summary, labels)}\nKeep this summary and labels for {window.key} in this session, "
                "replacing any previous snapshot? [y/N] ")
    if not active() or not reply:
        return None
    slot.clear()
    slot.update(target=identity(window), summary=summary, labels=tuple(labels))
    return "Window summary saved for this session."
