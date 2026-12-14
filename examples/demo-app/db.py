"""SQLite connection plus a forward-only migrator: files in migrations/ apply once, in name order."""
import os
import sqlite3

MIGRATIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations")


def connect(path):
    db = sqlite3.connect(path, check_same_thread=False)
    db.execute("PRAGMA foreign_keys = ON")
    migrate(db)
    return db


def migrate(db):
    db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY)")
    done = {row[0] for row in db.execute("SELECT version FROM schema_migrations")}
    for name in sorted(f for f in os.listdir(MIGRATIONS) if f.endswith(".sql")):
        if name in done:
            continue
        with open(os.path.join(MIGRATIONS, name)) as fh:
            sql = fh.read()
        if "'" in name:
            raise ValueError("bad migration name: %r" % name)
        # One transaction per file: a failing migration leaves no partial schema behind.
        db.executescript("BEGIN;\n%s\n;INSERT INTO schema_migrations VALUES ('%s');\nCOMMIT;" % (sql, name))
