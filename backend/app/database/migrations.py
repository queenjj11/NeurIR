"""Versioned schema migrations.

Each migration runs inside its own BEGIN IMMEDIATE transaction together with
the row that records it in _migrations, so a failing migration leaves neither
schema changes nor a version record behind. Versions are MAJOR.MINOR.PATCH and
are ordered numerically, not as strings.
"""

import logging
import re
import sqlite3
from typing import Callable

from .connection import connect, get_db_path
from .identity import normalize_orcid, comparison_key

log = logging.getLogger("neurir.db.migrations")

Migration = Callable[[sqlite3.Connection], None]
MIGRATIONS: dict[str, Migration] = {}

_VERSION_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def parse_version(version: str) -> tuple[int, int, int]:
    match = _VERSION_RE.match(version)
    if not match:
        raise ValueError(f"migration version must be MAJOR.MINOR.PATCH: {version!r}")
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def ordered_versions(versions) -> list[str]:
    return sorted(versions, key=parse_version)


def migration(version: str):
    parse_version(version)

    def decorator(func: Migration) -> Migration:
        if version in MIGRATIONS:
            raise ValueError(f"duplicate migration version {version}")
        MIGRATIONS[version] = func
        return func
    return decorator


@migration("0.1.0")
def _init_core_schema(conn: sqlite3.Connection) -> None:
    """Initialize core entity schema."""
    cursor = conn.cursor()
    
    # Papers table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS papers (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL CHECK (source IN ('arXiv', 'Europe PMC', 'Crossref')),
            title TEXT NOT NULL,
            abstract TEXT,
            url TEXT UNIQUE NOT NULL,
            doi TEXT UNIQUE,
            year INTEGER,
            venue TEXT,
            raw_metadata JSON,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_year ON papers(year)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_papers_source ON papers(source)")
    
    # Authors table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS authors (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            orcid TEXT UNIQUE,
            normalized_name TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_authors_name ON authors(name)")
    
    # Institutions table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS institutions (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            ror_id TEXT UNIQUE,
            country TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Concepts table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS concepts (
            id TEXT PRIMARY KEY,
            label TEXT NOT NULL UNIQUE,
            description TEXT,
            source TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Methodologies table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS methodologies (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            description TEXT,
            related_concepts TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Datasets table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS datasets (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            url TEXT,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    log.info("Created core entity tables (v0.1.0)")

@migration("0.2.0")
def _init_relationships_schema(conn: sqlite3.Connection) -> None:
    """Initialize relationship schema."""
    cursor = conn.cursor()
    
    # Authored_by relationship
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS authored_by (
            paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            author_id TEXT NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
            author_position INTEGER,
            PRIMARY KEY (paper_id, author_id)
        )
    """)
    
    # Discusses relationship
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS discusses (
            paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            concept_id TEXT NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
            confidence REAL DEFAULT 0.5,
            evidence_text TEXT,
            PRIMARY KEY (paper_id, concept_id)
        )
    """)
    
    # Uses_method relationship
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS uses_method (
            paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            methodology_id TEXT NOT NULL REFERENCES methodologies(id) ON DELETE CASCADE,
            PRIMARY KEY (paper_id, methodology_id)
        )
    """)
    
    # Uses_dataset relationship
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS uses_dataset (
            paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
            PRIMARY KEY (paper_id, dataset_id)
        )
    """)
    
    log.info("Created relationship tables (v0.2.0)")

@migration("0.3.0")
def _init_extraction_schema(conn: sqlite3.Connection) -> None:
    """Initialize research information extraction schema."""
    cursor = conn.cursor()
    
    # Extracted information
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS extracted_information (
            id TEXT PRIMARY KEY,
            paper_id TEXT NOT NULL UNIQUE REFERENCES papers(id) ON DELETE CASCADE,
            research_question TEXT,
            research_objective TEXT,
            methodology TEXT,
            models_algorithms TEXT,
            datasets_used TEXT,
            evaluation_metrics TEXT,
            main_findings TEXT,
            limitations TEXT,
            future_work TEXT,
            extraction_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            extraction_method TEXT,
            confidence_score REAL DEFAULT 0.0,
            evidence_snippets JSON
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_extracted_paper ON extracted_information(paper_id)")
    
    log.info("Created extraction tables (v0.3.0)")

@migration("0.4.0")
def _init_evaluation_schema(conn: sqlite3.Connection) -> None:
    """Initialize evaluation and experimentation schema."""
    cursor = conn.cursor()
    
    # Benchmark datasets
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS benchmark_datasets (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            description TEXT,
            queries TEXT NOT NULL,
            relevance_judgments TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Experiments
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS experiments (
            id TEXT PRIMARY KEY,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            benchmark_id TEXT REFERENCES benchmark_datasets(id),
            configuration JSON NOT NULL,
            results JSON NOT NULL,
            metrics JSON NOT NULL,
            duration_ms REAL,
            status TEXT CHECK (status IN ('running', 'completed', 'failed')) DEFAULT 'completed'
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_experiments_benchmark ON experiments(benchmark_id)")
    
    log.info("Created evaluation tables (v0.4.0)")


@migration("0.5.0")
def _author_identity_resolution(conn: sqlite3.Connection) -> None:
    """Identifier-based author resolution with provenance and unmerged candidates."""
    conn.execute("""
        ALTER TABLE authors ADD COLUMN identity_status TEXT NOT NULL DEFAULT 'unresolved'
            CHECK (identity_status IN ('resolved', 'unresolved'))
    """)
    conn.execute("""
        CREATE TABLE author_identifiers (
            scheme TEXT NOT NULL,
            value TEXT NOT NULL,
            author_id TEXT NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
            source TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (scheme, value)
        )
    """)
    conn.execute("CREATE INDEX idx_author_identifiers_author ON author_identifiers(author_id)")
    conn.execute("""
        CREATE TABLE author_provenance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            author_id TEXT NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
            raw_name TEXT NOT NULL,
            source TEXT NOT NULL,
            source_record_id TEXT,
            paper_id TEXT REFERENCES papers(id) ON DELETE SET NULL,
            affiliation TEXT,
            matched_by TEXT NOT NULL,
            observed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("CREATE INDEX idx_author_provenance_author ON author_provenance(author_id)")
    conn.execute("""
        CREATE TABLE author_identity_candidates (
            author_id_a TEXT NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
            author_id_b TEXT NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'unreviewed'
                CHECK (status IN ('unreviewed', 'same_person', 'different_people')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (author_id_a, author_id_b),
            CHECK (author_id_a < author_id_b)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_authors_normalized ON authors(normalized_name)")

    # Backfill rows written by schema 0.1.0-0.4.0. Authors merged by name before
    # this version cannot be split: the original records were not kept.
    for row in conn.execute("SELECT id, name, orcid FROM authors").fetchall():
        status = "unresolved"
        orcid = row["orcid"]
        if orcid:
            try:
                canonical = normalize_orcid(orcid)
            except ValueError:
                log.warning("Author %s has an invalid ORCID; leaving it unlinked", row["id"])
            else:
                owner = conn.execute(
                    "SELECT author_id FROM author_identifiers WHERE scheme = 'orcid' AND value = ?",
                    (canonical,),
                ).fetchone()
                if owner:
                    # Two legacy rows carry the same ORCID in different spellings: flag, do not merge.
                    a, b = sorted((owner[0], row["id"]))
                    conn.execute(
                        "INSERT OR IGNORE INTO author_identity_candidates (author_id_a, author_id_b, reason) VALUES (?, ?, 'legacy_shared_orcid')",
                        (a, b),
                    )
                else:
                    conn.execute(
                        "INSERT INTO author_identifiers (scheme, value, author_id, source) VALUES ('orcid', ?, ?, 'legacy')",
                        (canonical, row["id"]),
                    )
                    orcid = canonical
                    status = "resolved"
        conn.execute(
            "UPDATE authors SET normalized_name = ?, orcid = ?, identity_status = ? WHERE id = ?",
            (comparison_key(row["name"]), orcid, status, row["id"]),
        )
        conn.execute(
            "INSERT INTO author_provenance (author_id, raw_name, source, matched_by) VALUES (?, ?, 'legacy', 'legacy_import')",
            (row["id"], row["name"]),
        )


def _ensure_tracking_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS _migrations (
            id INTEGER PRIMARY KEY,
            version TEXT UNIQUE NOT NULL,
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


def _applied_versions(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT version FROM _migrations")}


def run_migrations(db_path: str | None = None) -> list[str]:
    """Apply every pending migration in version order; return the versions applied."""
    conn = connect(db_path, autocommit=True)
    try:
        _ensure_tracking_table(conn)
        unknown = _applied_versions(conn) - MIGRATIONS.keys()
        if unknown:
            raise RuntimeError(
                "Database has migrations this NeurIR build does not know about "
                f"({', '.join(ordered_versions(unknown))}); refusing to run against a newer schema."
            )
        applied: list[str] = []
        for version in ordered_versions(MIGRATIONS):
            # Re-check inside the write lock so concurrent starts cannot apply twice.
            conn.execute("BEGIN IMMEDIATE")
            try:
                if conn.execute("SELECT 1 FROM _migrations WHERE version = ?", (version,)).fetchone():
                    conn.execute("ROLLBACK")
                    continue
                MIGRATIONS[version](conn)
                if not conn.in_transaction:
                    raise RuntimeError(f"migration {version} ended the transaction itself")
                conn.execute("INSERT INTO _migrations (version) VALUES (?)", (version,))
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                log.error("Migration %s failed and was rolled back", version)
                raise
            log.info("Applied migration %s", version)
            applied.append(version)
        return applied
    finally:
        conn.close()


def init_db(db_path: str | None = None) -> list[str]:
    """Bring the database at db_path (default NEURIR_DB_PATH) up to the latest schema."""
    path = db_path or get_db_path()
    applied = run_migrations(path)
    log.info("Database %s at schema %s (%d migration(s) applied now)",
             path, get_schema_version(path), len(applied))
    return applied


def get_schema_version(db_path: str | None = None) -> str:
    """Highest applied version, "0.0.0" if none, "not_initialized" without a tracking table."""
    conn = connect(db_path)
    try:
        versions = _applied_versions(conn)
    except sqlite3.OperationalError:
        return "not_initialized"
    finally:
        conn.close()
    return max(versions, key=parse_version) if versions else "0.0.0"
