"""Database schema migrations for NeurIR 2.0."""

import sqlite3
import logging

log = logging.getLogger("neurir.db.migrations")

# Migration registry
MIGRATIONS = {}

def migration(version: str):
    """Decorator to register a migration."""
    def decorator(func):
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

def run_migrations(db_path: str | None = None) -> None:
    """Run all pending migrations."""
    from .connection import get_db, get_schema_version
    
    current_version = get_schema_version(db_path)
    log.info(f"Current schema version: {current_version}")
    
    # Sort migrations by version
    sorted_versions = sorted(MIGRATIONS.keys())
    
    with get_db(db_path) as conn:
        cursor = conn.cursor()
        
        for version in sorted_versions:
            # Check if already applied
            cursor.execute(
                "SELECT 1 FROM _migrations WHERE version = ?",
                (version,)
            )
            if cursor.fetchone():
                log.debug(f"Skipping already-applied migration {version}")
                continue
            
            log.info(f"Applying migration {version}")
            try:
                MIGRATIONS[version](conn)
                cursor.execute(
                    "INSERT INTO _migrations (version) VALUES (?)",
                    (version,)
                )
                conn.commit()
                log.info(f"Applied migration {version}")
            except Exception as e:
                conn.rollback()
                log.error(f"Migration {version} failed: {e}")
                raise
    
    log.info("All migrations complete")

def get_schema_version(db_path: str | None = None) -> str:
    """Get current schema version."""
    from .connection import get_db
    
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
