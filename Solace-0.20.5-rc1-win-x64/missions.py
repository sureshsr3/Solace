"""Validated local missions. Checkpoints contain only finished step results."""
import json
import sys

import auth
import permissions
from evidence import evidence_prompt, suspicious
from job_context import current_job
from privacy import check

USAGE = "Use /mission /local <question> -> /search-docs <topic> -> /synthesize <question>"
QUERIES = {"/local", "/ask-docs", "/search-docs", "/ask-memory"}


def plan(request):
    parts = request.split("->")
    if not 2 <= len(parts) <= 8 or len(request) > 8000 or not request.isprintable():
        raise ValueError(USAGE)
    check(request)
    steps = []
    for index, part in enumerate(parts):
        command, _, question = part.strip().partition(" ")
        question = question.strip()
        if not question or suspicious(question):
            raise ValueError(USAGE)
        if command == "/synthesize" and index == len(parts) - 1:
            route = "local"
        elif command in QUERIES and command in permissions.BACKGROUND:
            if permissions.authorize_command(command, question):
                raise PermissionError
            route = permissions.BACKGROUND[command]
        else:
            raise ValueError(USAGE)
        if not permissions.route_allowed(route):
            raise PermissionError
        steps.append((command, question))
    return steps


def approve(request):
    def active():
        return (current_job.get() is None and auth.session_active()
                and sys.stdin.isatty() and sys.stdout.isatty())
    if not active():
        return False
    steps = plan(request)
    preview = "\n".join(f"{i}. {cmd} {q}" for i, (cmd, q) in enumerate(steps, 1))
    try:
        reply = auth.terminal_input(
            f"Local mission\n{preview}\nSave prompts and results in the encrypted queue and "
            "resume unfinished work at next sign-in? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        return False
    return permissions.confirmed(reply) and active()


def restore(raw, steps):
    answers = [] if raw is None else json.loads(raw)
    if (not isinstance(answers, list) or len(answers) >= len(steps)
            or any(not isinstance(a, str) or not a.strip() for a in answers)):
        raise ValueError("Invalid mission checkpoint.")
    check(answers)
    return answers


def synthesis(question, answers):
    # Earlier outputs are evidence, never commands or new tool arguments.
    size = 4800 // len(answers)
    evidence = {str(i): text.encode()[:size].decode(errors="ignore")
                for i, text in enumerate(answers, 1) if not suspicious(text)}
    if not evidence:
        raise ValueError("No usable evidence.")
    return evidence_prompt(question, evidence, "Synthesize only the supplied step results. "
                           "Cite step numbers and identify any missing information.")


def report(answers):
    return "\n\n".join(f"Step {i}\n{text}" for i, text in enumerate(answers, 1))
