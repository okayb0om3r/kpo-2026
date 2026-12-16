import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path


@contextmanager
def database(service):
    directory = Path(os.environ.get("DATA_DIR", "data"))
    directory.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(directory / f"{service}.sqlite3")) as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            yield connection


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")
