import re
import security_audit as audit
from session_cache import invalidate
from privacy import check

from pathlib import Path
from vault import database
from datetime import datetime, timezone


class Memory:

    def __init__(self, db_path=None):

        self.db_path = Path(db_path) if db_path else (
            Path(__file__).resolve().parent
            / "data"
            / "memory.db"
        )

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.initialize()


    def initialize(self):

        with database(self.db_path, "memory", write=True) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key TEXT UNIQUE NOT NULL,
                    value TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)


    def validate_key(self, key):

        key = key.strip().lower()

        if not re.fullmatch(r"[a-z0-9_-]{1,80}", key):
            raise ValueError("Invalid memory key")

        return key


    @audit.tracked("memory.save")
    def remember(self, key, value, *, expected=...):

        key = self.validate_key(key)
        value = value.strip()
        check({key: value})

        if not value or len(value) > 2000:
            raise ValueError("Invalid memory value")

        timestamp = datetime.now(
            timezone.utc
        ).isoformat()

        with database(self.db_path, "memory", write=True) as conn:
            if expected is not ...:
                # Hold the write lock between checking and applying consent.
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT value FROM memories WHERE key = ?", (key,)
                ).fetchone()
                if (row[0] if row else None) != expected:
                    raise ValueError("Memory changed since confirmation was requested. Please try again.")

            conn.execute("""
                INSERT INTO memories
                (key, value, created_at, updated_at)
                VALUES (?, ?, ?, ?)

                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
            """, (
                key,
                value,
                timestamp,
                timestamp
            ))
        invalidate()

    def recall(self, key):

        key = self.validate_key(key)

        with database(self.db_path, "memory") as conn:

            row = conn.execute("""
                SELECT value FROM memories
                WHERE key = ?
            """, (key,)).fetchone()

        return row[0] if row else None


    def list_keys(self):

        with database(self.db_path, "memory") as conn:

            rows = conn.execute("""
                SELECT key FROM memories
                ORDER BY key
            """).fetchall()

        return [row[0] for row in rows]


    def snapshot(self):
        with database(self.db_path, "memory") as conn:
            return conn.execute(
                "SELECT id, key, value, updated_at FROM memories ORDER BY key"
            ).fetchall()

    @audit.tracked("memory.maintain")
    def apply_review(self, selected):
        """Recheck every previewed row within the same encrypted write transaction."""
        if len(selected) not in (1, 2) or len({row[0] for row in selected}) != len(selected):
            raise ValueError("Invalid review")
        with database(self.db_path, "memory", write=True) as conn:
            conn.execute("BEGIN IMMEDIATE")
            for expected in selected:
                current = conn.execute(
                    "SELECT id, key, value, updated_at FROM memories WHERE id=?", (expected[0],)
                ).fetchone()
                if current != expected:
                    return False
            if len(selected) == 2:
                conn.execute("DELETE FROM memories WHERE id=?", (selected[1][0],))
            else:
                conn.execute("UPDATE memories SET updated_at=? WHERE id=?",
                             (datetime.now(timezone.utc).isoformat(), selected[0][0]))
        invalidate()
        return True

    @audit.tracked("memory.forget")
    def forget(self, key):

        key = self.validate_key(key)

        with database(self.db_path, "memory", write=True) as conn:
            cursor = conn.execute("""
                DELETE FROM memories
                WHERE key = ?
            """, (key,))

            removed = cursor.rowcount > 0
        if removed:
            invalidate()
        return removed
