"""SQLite connection management."""

import logging
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger("neurir.db")

# <backend>/data/neurir_research.db, resolved from this file rather than the
# working directory, so every way of starting the API uses the same file
# (in the Docker image this is /app/data, where the volume is mounted).
DEFAULT_DB_PATH = str(Path(__file__).resolve().parents[2] / "data" / "neurir_research.db")


def get_db_path() -> str:
    return os.getenv("NEURIR_DB_PATH") or DEFAULT_DB_PATH


def connect(db_path: str | None = None, *, autocommit: bool = False) -> sqlite3.Connection:
    """Open a connection with WAL journaling and foreign keys enforced.

    autocommit=True disables the sqlite3 module's implicit transactions so the
    caller can issue BEGIN/COMMIT itself; migrations need this because the
    implicit mode does not wrap DDL statements in a transaction.
    """
    path = db_path or get_db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None if autocommit else "")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def get_db(db_path: str | None = None):
    """Yield a connection; commit on success, roll back on error, always close."""
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
