"""Per-skill revision numbers are independent of the JSON manifest format."""
from vault import DATA, database

PATH = DATA / "skills.db"
LIMIT = 20


def history(name):
    if not PATH.exists():
        return []
    with database(PATH, "skills") as db:
        return db.execute(
            "SELECT revision, recorded, manifest FROM revisions WHERE name=? "
            "ORDER BY revision DESC LIMIT ?", (name, LIMIT)).fetchall()


def save(name, raw):
    PATH.parent.mkdir(exist_ok=True)
    with database(PATH, "skills", write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS revisions (
            name TEXT NOT NULL, revision INTEGER NOT NULL,
            recorded TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            manifest BLOB NOT NULL, PRIMARY KEY(name, revision))""")
        latest = db.execute("SELECT revision, manifest FROM revisions WHERE name=? "
                            "ORDER BY revision DESC LIMIT 1", (name,)).fetchone()
        if latest and latest[1] == raw:
            return latest[0]
        number = latest[0] + 1 if latest else 1
        db.execute("INSERT INTO revisions(name,revision,manifest) VALUES (?,?,?)", (name, number, raw))
        db.execute("DELETE FROM revisions WHERE name=? AND revision<=?", (name, number - LIMIT))
        return number
