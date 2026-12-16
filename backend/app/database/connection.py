"""SQLite database connection management."""

import sqlite3
import os
import logging
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger("neurir.db")

# Default database path
DEFAULT_DB_PATH = "neurir_research.db"

def get_db_path() -> str:
    """Get database path from environment or default."""
    return os.getenv("NEURIR_DB_PATH", DEFAULT_DB_PATH)

def _get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Create a new database connection."""
    path = db_path or get_db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row  # Return rows as dict-like objects
    conn.execute("PRAGMA foreign_keys = ON")  # Enforce foreign keys
    conn.execute("PRAGMA journal_mode = WAL")  # Write-ahead logging for concurrency
    return conn

@contextmanager
def get_db(db_path: str | None = None):
    """Context manager for database connections."""
    conn = _get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        log.error(f"Database error: {e}")
        raise
    finally:
        conn.close()

def init_db(db_path: str | None = None) -> None:
    """Initialize database and run migrations."""
    path = db_path or get_db_path()
    log.info(f"Initializing database at {path}")
    
    with get_db(path) as conn:
        cursor = conn.cursor()
        
        # Check if already initialized
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='_migrations'"
        )
        if cursor.fetchone():
            log.info("Database already initialized")
            return
        
        # Create migrations table
        cursor.execute("""
            CREATE TABLE _migrations (
                id INTEGER PRIMARY KEY,
                version TEXT UNIQUE NOT NULL,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        log.info("Initialized migration tracking table")
    
    # Import here to avoid circular imports
    from .migrations import run_migrations
    run_migrations(db_path)
    log.info("Database initialization complete")

def get_schema_version(db_path: str | None = None) -> str:
    """Get current database schema version."""
    try:
        with get_db(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT version FROM _migrations ORDER BY version DESC LIMIT 1"
            )
            row = cursor.fetchone()
            return row[0] if row else "0.0.0"
    except sqlite3.OperationalError:
        return "not_initialized"

def reset_db(db_path: str | None = None) -> None:
    """
    Delete and reinitialize database (development only).
    WARNING: This destroys all data.
    """
    path = db_path or get_db_path()
    if os.path.exists(path):
        os.remove(path)
        log.warning(f"Deleted database at {path}")
    if os.path.exists(f"{path}-shm"):
        os.remove(f"{path}-shm")
    if os.path.exists(f"{path}-wal"):
        os.remove(f"{path}-wal")
    init_db(path)
    log.info("Database reset and reinitialized")
