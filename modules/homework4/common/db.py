import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

DB = Path(os.environ.get("DATA_DIR", "/data")) / "service.sqlite3"

OUTBOX = """
CREATE TABLE IF NOT EXISTS outbox (
    id TEXT PRIMARY KEY,
    destination TEXT NOT NULL,
    body TEXT NOT NULL
);
"""


@contextmanager
def transaction(write=False):
    DB.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB, timeout=15, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize(schema):
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB)) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript(OUTBOX + schema)
