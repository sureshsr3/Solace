"""Classify exceptions without serializing their messages, arguments or traces."""
from collections import Counter
from concurrent.futures import CancelledError

import security_audit as audit
from privacy import PrivacyError
from recovery import CircuitOpen, InterruptedStream, ServiceError
from vault import VaultError


def category(error):
    for kind, label in (
        (TimeoutError, "timeout"),
        (ConnectionError, "connection"),
        ((PermissionError, PrivacyError), "permission"),
        ((CircuitOpen, InterruptedStream, ServiceError), "service"),
        ((VaultError, OSError), "storage"),
        (ValueError, "validation"),
    ):
        if isinstance(error, kind):
            return label
    return "unexpected"


def capture(source, error):
    if isinstance(error, CancelledError):
        return None
    return audit.record("error." + source, "failed", category(error))


def message(source, error):
    reference = capture(source, error)
    if isinstance(error, PrivacyError):
        text = "Privacy filter blocked possible sensitive data. Remove private details and retry."
    elif isinstance(error, CancelledError):
        return "Operation cancelled."
    else:
        text = {
            "timeout": "Operation timed out. Check /recovery.",
            "connection": "Connection failed. Check /diagnostics.",
            "permission": "Access denied. Check permissions.",
            "service": "Service unavailable. Check /recovery.",
            "storage": "Storage unavailable. Check /diagnostics.",
            "validation": "Invalid input or changed data. Check the request and try again.",
            "unexpected": "Operation failed unexpectedly.",
        }[category(error)]
    return f"{text} Error #{reference}. See /errors." if reference else text


def report():
    try:
        rows = audit.recent(errors_only=True)
    except Exception:
        return "Error history unavailable. Check the encrypted audit journal."
    audit.record("audit.view", "success", "/errors")
    if not rows:
        return "No tracked errors in the retained journal."
    counts = Counter(row[5] for row in rows)
    summary = ", ".join(f"{name} {count}" for name, count in counts.most_common())
    lines = [f"Latest {len(rows)} errors | {summary}", "ID | UTC | Run | Source | Category"]
    for number, utc, run, event, _, label in rows:
        lines.append(f"#{number} | {utc} | {run} | {event.removeprefix('error.')} | {label}")
    return "\n".join(lines)
