import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path

from flask import current_app, g


def now():
    return datetime.now(timezone.utc)


def stamp(moment=None):
    return (moment or now()).isoformat(timespec="seconds").replace("+00:00", "Z")


def cutoff(minutes):
    return stamp(now() - timedelta(minutes=minutes))


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 10000")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
    db.commit()


def rows(cursor):
    return [dict(row) for row in cursor.fetchall()]
