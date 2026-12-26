"""Encrypted, single-consumer queue for opt-in local queries."""
from contextlib import ExitStack

from privacy import check
from vault import database, locked


class TaskStore:
    LIMIT = 20
    MAX_INTERRUPTS = 3

    def __init__(self, path):
        self.path = path
        self.lease = ExitStack()

    @staticmethod
    def _schema(db):
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, command TEXT NOT NULL,
            question TEXT, state TEXT NOT NULL, answer TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS reminders (
            id TEXT PRIMARY KEY, text TEXT NOT NULL, due REAL, period INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS suggestion_scores (
            topic TEXT PRIMARY KEY, score INTEGER NOT NULL CHECK(score BETWEEN -2 AND 2))""")
        columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
        for name, definition in (("priority", "TEXT DEFAULT 'normal'"),
                                 ("due", "REAL DEFAULT 0"), ("period", "INTEGER DEFAULT 0"),
                                 ("interruptions", "INTEGER DEFAULT 0")):
            if name not in columns:
                db.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")

    def open(self):
        # The OS releases the lease on process death. Snapshot writes use
        # a separate, short-lived lock so they never reacquire this one.
        self.lease.enter_context(locked(self.path.with_suffix(".worker"), wait=False))
        if not self.path.exists():
            return []
        with database(self.path, "tasks", write=True) as db:
            self._schema(db)
            # The exclusive lease proves no earlier worker is still responsible.
            db.execute("""UPDATE jobs SET interruptions=interruptions+1, state='pending'
                          WHERE state='running'""")
            db.execute("""UPDATE jobs SET state='interrupted', question=NULL, answer=NULL
                          WHERE state='pending' AND interruptions>=?""", (self.MAX_INTERRUPTS,))
            return db.execute(
                "SELECT id, command, question, state, answer, priority, due, period FROM jobs ORDER BY id"
            ).fetchall()

    def load_scores(self):
        if not self.path.exists():
            return {}
        with database(self.path, "tasks") as db:
            return dict(db.execute("SELECT topic, score FROM suggestion_scores"))

    def save_scores(self, scores):
        with database(self.path, "tasks", write=True) as db:
            self._schema(db)
            db.execute("DELETE FROM suggestion_scores")
            db.executemany("INSERT INTO suggestion_scores(topic, score) VALUES (?, ?)", scores.items())

    def load_reminders(self):
        if not self.path.exists():
            return []
        with database(self.path, "tasks") as db:
            return db.execute("SELECT id, text, due, period FROM reminders").fetchall()

    def save_reminders(self, items):
        with database(self.path, "tasks", write=True) as db:
            self._schema(db)
            db.execute("DELETE FROM reminders")
            db.executemany("INSERT INTO reminders VALUES (?, ?, ?, ?)",
                           [(key, item.text, item.due, item.period) for key, item in items.items()])

    def close(self):
        self.lease.close()

    def begin(self, key):
        with database(self.path, "tasks", write=True) as db:
            if not db.execute("UPDATE jobs SET state='running' WHERE id=? AND state='pending'",
                              (int(key[1:]),)).rowcount:
                raise RuntimeError("Task no longer pending")

    def pause_running(self):
        with database(self.path, "tasks", write=True) as db:
            db.execute("UPDATE jobs SET state='pending' WHERE state='running'")

    def checkpoint(self, key, answer):
        check(answer)
        if len(answer) > 64000:
            raise ValueError("Mission checkpoint too large.")
        with database(self.path, "tasks", write=True) as db:
            if not db.execute("""UPDATE jobs SET answer=?, interruptions=0
                              WHERE id=? AND command='/mission' AND state='running'""",
                              (answer, int(key[1:]))).rowcount:
                raise RuntimeError("Mission no longer running.")

    def enqueue(self, command, question, priority="normal", due=0, period=0):
        check(question)
        if len(question) > 8000:
            raise ValueError("Saved questions are limited to 8,000 characters.")
        with database(self.path, "tasks", write=True) as db:
            self._schema(db)
            if db.execute("SELECT count(*) FROM jobs").fetchone()[0] >= self.LIMIT:
                raise ValueError("Saved history full. Use /forget-task <id> to free space.")
            row = db.execute(
                "INSERT INTO jobs(command, question, state, priority, due, period) "
                "VALUES(?, ?, 'pending', ?, ?, ?)",
                (command, question, priority, due, period),
            )
            return f"p{row.lastrowid}"

    def set_priority(self, key, priority):
        with database(self.path, "tasks", write=True) as db:
            db.execute("UPDATE jobs SET priority=? WHERE id=?", (priority, int(key[1:])))

    def finish(self, key, state, answer=None, *, next_due=None):
        if answer is not None:
            check(answer)
            if len(answer) > 64000:
                raise ValueError("Result exceeds the saved task size limit.")
        with database(self.path, "tasks", write=True) as db:
            if next_due is not None:
                changed = db.execute(
                    "UPDATE jobs SET due=?, answer=?, state='pending', interruptions=0 "
                    "WHERE id=? AND state='running'",
                    (next_due, answer, int(key[1:])),
                ).rowcount
            else:
                changed = db.execute(
                    "UPDATE jobs SET question=NULL, state=?, answer=? WHERE id=?",
                    (state, answer, int(key[1:])),
                ).rowcount
            if not changed:
                raise RuntimeError("Missing saved task")

    def forget(self, key):
        with database(self.path, "tasks", write=True) as db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DELETE FROM jobs WHERE id=?", (int(key[1:]),))
