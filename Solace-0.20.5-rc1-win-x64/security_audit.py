"""Bounded, encrypted event journal for the assistant and vault CLIs."""
import sys
from datetime import datetime, timezone
from functools import wraps
from uuid import uuid4

from vault import DATA, database

LIMIT = 2000
EVENTS = frozenset("""
    error.tool error.terminal error.router error.memory error.api error.stream error.worker error.speech error.storage
    owner.setup owner.change login login.cooldown session session.lock task recovery resources
    command route tool.permission tool.execution memory.permission api api.token
    desktop.permission desktop.execution plan goal workflow browser research agent
    window.permission window.execution
    memory.maintain memory.save memory.forget document.index document.unindex
    privacy evidence audit.view vault.verify vault.backup vault.migrate vault.restore
""".split())
OUTCOMES = frozenset("""
    success failed allowed denied blocked cancelled missing invalid unconfirmed
    opened closed manual idle revoked queued paused resumed removed scheduled reprioritized retry recovered limited
""".split())
TARGETS = frozenset("""
    /errors timeout connection permission storage validation unexpected service
    /maintain /learn /plugins /skill /context /mission /team /vision
    unknown get_current_time list_files web_search
    /apps /open calculator notepad character-map
    /windows /switch /minimize /maximize /restore
    /type /shortcut /move /click
    /snapshot /understand /visual /screen /ocr /inspect /activate /plan /ai-plan /goal /workflow /browser /research /agent
    /find-app chrome edge brave firefox vscode word excel powerpoint onenote
    cloud memory local files time documents search
    /permissions /lock /audit /remember /recall /forget /memories /semantic
    /hybrid /ask-memory /local /index /unindex /docs /search-docs /ask-docs
    /suggest /remind /rules /events /async /persist /tasks /result /cancel /forget-task /schedule /schedules /priority
    /cache /clear-cache /recovery /resources /diagnostics embedding
""".split())
_path = None
_run = None


def start(path=DATA / "audit.db"):
    global _path, _run
    _path = path
    _run = uuid4().hex[:12]


def record(event, outcome, target="unknown"):
    if _path is None:
        return
    if event not in EVENTS or outcome not in OUTCOMES:
        raise ValueError("Unknown audit event or outcome")
    if not isinstance(target, str) or target not in TARGETS:
        target = "unknown"
    try:
        _path.parent.mkdir(exist_ok=True, parents=True)
        with database(_path, "audit", write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, utc TEXT, run TEXT,
                event TEXT, outcome TEXT, target TEXT)""")
            cursor = db.execute("INSERT INTO events(utc,run,event,outcome,target) VALUES(?,?,?,?,?)",
                       (datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                        _run, event, outcome, target))
            db.execute("DELETE FROM events WHERE id <= (SELECT max(id) FROM events) - ?", (LIMIT,))
        return cursor.lastrowid
    except Exception:
        # Never substitute a plaintext log or change a permission decision.
        print("Warning: security audit event could not be saved.", file=sys.stderr)


def recent(*, errors_only=False):
    with database(_path, "audit") as db:
        query = "SELECT id,utc,run,event,outcome,target FROM events"
        if errors_only:
            query += " WHERE event LIKE 'error.%'"
        return db.execute(query + " ORDER BY id DESC LIMIT 20").fetchall()


def report():
    try:
        rows = recent()
    except Exception:
        return "Security audit unavailable. Check the Windows profile and audit database."
    record("audit.view", "success")
    return "\n".join(["ID | UTC | Run | Event | Outcome | Target"] +
                     [" | ".join(map(str, row)) for row in rows])


def tracked(event):
    """Record completion only after the underlying operation has returned."""
    def decorate(func):
        @wraps(func)
        def run(*args, **kwargs):
            try:
                result = func(*args, **kwargs)
            except (KeyboardInterrupt, EOFError):
                record(event, "cancelled")
                raise
            except Exception:
                record(event, "failed")
                raise
            record(event, "missing" if result is False else "success")
            return result
        return run
    return decorate
