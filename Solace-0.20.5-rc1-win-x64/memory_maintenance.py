"""Review and consolidate related personal facts in the authenticated terminal."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import re

import auth
from evidence import suspicious
from job_context import current_job
from memory_extraction import RULES
from memory_reranker import ALIASES
import permissions
from privacy import check, PrivacyError
import security_audit as audit

USAGE = ("Use /maintain review [page], /maintain merge <keep> <remove>, "
         "/maintain resolve <keep> <remove> or /maintain refresh <key>.")
PAGE_SIZE = 10
AGE_DAYS = 90
STANDARD_KEYS = frozenset(key for key, _ in RULES)


def field(key):
    # Preserve order, numbers and qualifiers even when retrieval would drop them.
    tokens = re.findall("[a-z0-9]+", key)
    parts = tuple(part for word in tokens for part in ALIASES.get(word, word).split())
    # Match the variants the personal fact extractor writes under a single key.
    return {
        ("favorite", "programming", "language"): ("favorite", "language"),
        ("favorite", "code", "editor"): ("favorite", "editor"),
        ("favorite", "colour"): ("favorite", "color"),
    }.get(parts, parts)


def review(rows, page, now):
    groups = defaultdict(list)
    cutoff = now - timedelta(days=AGE_DAYS)
    older = []
    for row in rows:
        label = field(row[1])
        if label:
            groups[label].append(row)
        if datetime.fromisoformat(row[3]) <= cutoff:
            older.append(row)
    lines = []
    for group in groups.values():
        group.sort(key=lambda row: row[1] not in STANDARD_KEYS)
        by_value = {}
        for _, key, value, _ in group:
            if value in by_value:
                lines.append(f"Duplicate | {by_value[value]} and {key}")
            else:
                by_value[value] = key
        keys = list(by_value.values())
        for other in keys[1:]:
            lines.append(f"Possible conflict | {keys[0]} and {other}")
    for _, key, _, updated in sorted(older, key=lambda row: row[3]):
        lines.append(f"Review age | {key} | last updated {updated[:10]}")
    pages = max(1, (len(lines) + PAGE_SIZE - 1) // PAGE_SIZE)
    if not 1 <= page <= pages:
        return f"Choose a review page from 1 to {pages}."
    start = (page - 1) * PAGE_SIZE
    header = f"Reviewed {len(rows)} memories | {len(lines)} findings | page {page}/{pages}"
    return "\n".join([header, *lines[start:start + PAGE_SIZE]]) if lines else header + "\nNo issues found."


def allowed():
    return (current_job.get() is None and auth.session_active()
            and permissions.route_allowed("memory"))


def command(memory, argument):
    if not allowed():
        return "Memory maintenance denied."
    parts = argument.split()
    if not parts:
        return USAGE
    action, *keys = parts
    if action == "review":
        if keys and (len(keys) != 1 or not re.fullmatch("[1-9][0-9]{0,6}", keys[0])):
            return USAGE
        return review(memory.snapshot(), int(keys[0]) if keys else 1, datetime.now(timezone.utc))
    if action not in {"merge", "resolve", "refresh"} or len(keys) != (1 if action == "refresh" else 2):
        return USAGE
    if permissions.MEMORY_MAINTENANCE is not permissions.Decision.CONFIRM:
        return "Memory maintenance denied."
    keys = [memory.validate_key(key) for key in keys]
    if len(keys) == 2 and (keys[0] == keys[1] or not field(keys[0]) or field(keys[0]) != field(keys[1])):
        return "Choose two different keys for the same field from /maintain review."
    records = {row[1]: row for row in memory.snapshot()}
    if not all(key in records for key in keys):
        return "Memory missing. Run /maintain review again."
    selected = [records[key] for key in keys]
    for _, key, value, _ in selected:
        try:
            check({key: value})
        except PrivacyError:
            return "Review blocked by the privacy filter."
        if suspicious(value):
            return "Review blocked by the content filter."
    keep = selected[0]
    if action == "refresh":
        prompt = f"Confirm this fact is current and update its review date?\n{keep[1]} = {ascii(keep[2])}"
    else:
        drop = selected[1]
        if (keep[2] == drop[2]) != (action == "merge"):
            return ("Values differ. Review them with /maintain resolve <keep> <remove>."
                    if action == "merge" else "Values match. Use /maintain merge <keep> <remove>.")
        prompt = (f"Keep {keep[1]} = {ascii(keep[2])} ({keep[3][:10]})\n"
                  f"Permanently remove {drop[1]} = {ascii(drop[2])} ({drop[3][:10]})?")
    try:
        reply = auth.terminal_input(prompt + "\nAllow once? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        reply = ""
    if (not permissions.confirmed(reply) or not allowed()
            or permissions.MEMORY_MAINTENANCE is not permissions.Decision.CONFIRM):
        audit.record("memory.permission", "cancelled", "/maintain")
        return "Maintenance cancelled."
    audit.record("memory.permission", "allowed", "/maintain")
    if not memory.apply_review(selected):
        return "Memory changed during review. Nothing updated. Review again."
    if action == "refresh":
        return f"Confirmed {keys[0]} is current."
    return f"Kept {keys[0]} and removed {keys[1]}."
