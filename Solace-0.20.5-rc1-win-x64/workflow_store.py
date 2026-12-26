"""Owner-local desktop templates. Never hold a vault lock across a prompt."""
from vault import DATA, database

PATH = DATA / "workflows.db"


def entries():
    if not PATH.exists():
        return {}
    with database(PATH, "workflows") as db:
        return dict(db.execute("SELECT name, body FROM workflows ORDER BY name"))


def change(name, previous, body):
    """Apply only the version shown in the confirmation prompt."""
    PATH.parent.mkdir(exist_ok=True, parents=True)
    with database(PATH, "workflows", write=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS workflows (name TEXT PRIMARY KEY, body TEXT NOT NULL)")
        row = db.execute("SELECT body FROM workflows WHERE name=?", (name,)).fetchone()
        if (row[0] if row else None) != previous:
            return False
        if body is None:
            db.execute("DELETE FROM workflows WHERE name=?", (name,))
        else:
            db.execute("INSERT OR REPLACE INTO workflows VALUES (?, ?)", (name, body))
        return True
