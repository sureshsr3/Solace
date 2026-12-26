"""Encrypted, owner-only chat turns. A revision is the number of completed turns."""
from datetime import datetime, timezone
from uuid import uuid4

from vault import database


class Conflict(Exception):
    pass


class Conversations:
    def __init__(self, folder):
        self.path = folder / "conversations.db"

    def listing(self):
        if not self.path.exists():
            return []
        with database(self.path, "conversations") as db:
            return [dict(id=key, title=title, updated=updated, revision=count)
                    for key, title, updated, count in db.execute("""
                        SELECT id, substr(first.question,1,72), latest.updated, latest.revision
                        FROM turns first JOIN (
                            SELECT id, max(updated) updated, count(*) revision FROM turns GROUP BY id
                        ) latest USING(id)
                        WHERE first.seq=1 ORDER BY latest.updated DESC
                    """)]

    def read(self, key):
        if not self.path.exists():
            raise KeyError
        with database(self.path, "conversations") as db:
            result = [dict(mode=mode, question=q, answer=a) for mode, q, a in db.execute(
                "SELECT mode, question, answer FROM turns WHERE id=? ORDER BY seq", (key,))]
        if not result:
            raise KeyError
        return result

    def append(self, key, revision, mode, question, answer):
        with database(self.path, "conversations", write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS turns (
                id TEXT, seq INTEGER, mode TEXT, question TEXT, answer TEXT, updated TEXT,
                PRIMARY KEY(id, seq))""")
            if not key:
                key = uuid4().hex
            current = db.execute("SELECT count(*) FROM turns WHERE id=?", (key,)).fetchone()[0]
            if revision != current:
                raise Conflict
            db.execute("INSERT INTO turns VALUES(?,?,?,?,?,?)",
                       (key, revision + 1, mode, question, answer, datetime.now(timezone.utc).isoformat()))
        return key

    def delete(self, key):
        if not self.path.exists():
            raise KeyError
        with database(self.path, "conversations", write=True) as db:
            db.execute("PRAGMA secure_delete=ON")
            if not db.execute("DELETE FROM turns WHERE id=?", (key,)).rowcount:
                raise KeyError


def context(turns, mode):
    """Select recent same-source pairs, bounding text before model submission."""
    pairs = []
    budget = 3200
    for turn in reversed(turns):
        if turn["mode"] != mode:
            continue
        if budget < 200 or len(pairs) == 4:
            break
        question = turn["question"][:min(800, budget // 2)]
        answer = turn["answer"][:min(1600, budget - len(question))]
        pairs.append((question, answer))
        budget -= len(question) + len(answer)
    return [{"role": role, "content": text} for q, a in reversed(pairs)
            for role, text in (("user", q), ("assistant", a))]
