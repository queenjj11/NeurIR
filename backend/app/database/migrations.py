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
import json

from .identity import collect_paper_identifiers, comparison_key, normalize_orcid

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


def migration(version: str, *, foreign_keys_off: bool = False):
    """Register a migration.

    foreign_keys_off=True is for SQLite's table-rebuild procedure: enforcement is
    switched off around the transaction (it cannot change inside one) so DROP
    TABLE does not cascade, and PRAGMA foreign_key_check must pass before commit.
    """
    parse_version(version)

    def decorator(func: Migration) -> Migration:
        if version in MIGRATIONS:
            raise ValueError(f"duplicate migration version {version}")
        func.foreign_keys_off = foreign_keys_off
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



@migration("0.6.0", foreign_keys_off=True)
def _paper_identity(conn: sqlite3.Connection) -> None:
    """Move paper identity from UNIQUE url/doi columns into paper_identifiers.

    Rebuilds papers (SQLite cannot drop a UNIQUE constraint in place): url/doi
    lose uniqueness, title becomes nullable for reference-only stubs.
    """
    conn.execute("""
        CREATE TABLE papers_rebuilt (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            title TEXT,
            normalized_title TEXT,
            abstract TEXT,
            url TEXT,
            doi TEXT,
            year INTEGER,
            venue TEXT,
            record_status TEXT NOT NULL DEFAULT 'complete'
                CHECK (record_status IN ('complete', 'reference_only')),
            raw_metadata JSON,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        INSERT INTO papers_rebuilt (id, source, title, abstract, url, doi, year, venue, raw_metadata, created_at, updated_at)
        SELECT id, source, title, abstract, url, doi, year, venue, raw_metadata, created_at, updated_at FROM papers
    """)
    conn.execute("DROP TABLE papers")
    conn.execute("ALTER TABLE papers_rebuilt RENAME TO papers")
    conn.execute("CREATE INDEX idx_papers_year ON papers(year)")
    conn.execute("CREATE INDEX idx_papers_source ON papers(source)")
    conn.execute("CREATE INDEX idx_papers_doi ON papers(doi)")
    conn.execute("CREATE INDEX idx_papers_normalized_title ON papers(normalized_title)")

    conn.execute("""
        CREATE TABLE paper_identifiers (
            scheme TEXT NOT NULL,
            value TEXT NOT NULL,
            paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            source TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (scheme, value)
        )
    """)
    conn.execute("CREATE INDEX idx_paper_identifiers_paper ON paper_identifiers(paper_id, scheme)")
    conn.execute("""
        CREATE TABLE paper_provenance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            source TEXT NOT NULL,
            source_key TEXT NOT NULL,
            source_record_id TEXT,
            raw_title TEXT,
            url TEXT,
            matched_by TEXT NOT NULL,
            external_citation_count INTEGER,
            raw_identifiers JSON,
            first_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (paper_id, source, source_key)
        )
    """)
    conn.execute("""
        CREATE TABLE paper_identity_candidates (
            paper_id_a TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            paper_id_b TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'unreviewed'
                CHECK (status IN ('unreviewed', 'same_work', 'different_works')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (paper_id_a, paper_id_b),
            CHECK (paper_id_a < paper_id_b)
        )
    """)

    for row in conn.execute("SELECT id, source, title, url, doi FROM papers ORDER BY created_at, id").fetchall():
        try:
            identifiers = collect_paper_identifiers(doi=row["doi"], url=row["url"])
        except ValueError as exc:
            log.warning("Paper %s keeps no identifiers: %s", row["id"], exc)
            identifiers = []
        for scheme, value in identifiers:
            owner = conn.execute(
                "SELECT paper_id FROM paper_identifiers WHERE scheme = ? AND value = ?", (scheme, value)
            ).fetchone()
            if owner:
                a, b = sorted((owner[0], row["id"]))
                conn.execute(
                    "INSERT OR IGNORE INTO paper_identity_candidates (paper_id_a, paper_id_b, reason) VALUES (?, ?, 'legacy_shared_identifier')",
                    (a, b),
                )
            else:
                conn.execute(
                    "INSERT INTO paper_identifiers (scheme, value, paper_id, source) VALUES (?, ?, ?, 'legacy')",
                    (scheme, value, row["id"]),
                )
        doi = dict(identifiers).get("doi")
        conn.execute(
            "UPDATE papers SET normalized_title = ?, doi = COALESCE(?, doi) WHERE id = ?",
            (comparison_key(row["title"]) if row["title"] else None, doi, row["id"]),
        )
        conn.execute(
            "INSERT INTO paper_provenance (paper_id, source, source_key, raw_title, url, matched_by) VALUES (?, ?, '', ?, ?, 'legacy_import')",
            (row["id"], row["source"], row["title"], row["url"]),
        )


_NODE_TABLES = {
    # node_type: (table, label expression over NEW/OLD row, columns that change the label)
    "paper": ("papers", "COALESCE({r}.title, 'doi:' || {r}.doi)", "title, doi"),
    "author": ("authors", "{r}.name", "name"),
    "institution": ("institutions", "{r}.name", "name"),
    "concept": ("concepts", "{r}.label", "label"),
    "methodology": ("methodologies", "{r}.name", "name"),
    "dataset": ("datasets", "{r}.name", "name"),
}

_EDGE_RULES_0_7_0 = [
    ("CITES", "paper", "paper", 1),
    ("AUTHORED_BY", "paper", "author", 1),
    ("AFFILIATED_WITH", "author", "institution", 1),
    ("USES_METHODOLOGY", "paper", "methodology", 1),
    ("USES_DATASET", "paper", "dataset", 1),
    ("STUDIES_CONCEPT", "paper", "concept", 1),
    ("RELATED_TO", "paper", "paper", 0),
    ("EXTENDS", "paper", "paper", 1),
    ("CONTRADICTS", "paper", "paper", 0),
]


@migration("0.7.0")
def _knowledge_graph(conn: sqlite3.Connection) -> None:
    """Typed property graph over the entity tables, with per-source edge evidence."""
    conn.execute("""
        CREATE TABLE graph_nodes (
            id TEXT PRIMARY KEY,
            node_type TEXT NOT NULL
                CHECK (node_type IN ('paper', 'author', 'institution', 'concept', 'methodology', 'dataset')),
            entity_id TEXT NOT NULL,
            label TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (node_type, entity_id)
        )
    """)
    conn.execute("CREATE INDEX idx_graph_nodes_type ON graph_nodes(node_type)")
    for node_type, (table, label, label_columns) in _NODE_TABLES.items():
        conn.execute(f"""
            CREATE TRIGGER trg_{table}_node_insert AFTER INSERT ON {table} BEGIN
                INSERT INTO graph_nodes (id, node_type, entity_id, label)
                VALUES ('{node_type}:' || NEW.id, '{node_type}', NEW.id, {label.format(r="NEW")});
            END
        """)
        conn.execute(f"""
            CREATE TRIGGER trg_{table}_node_label AFTER UPDATE OF {label_columns} ON {table} BEGIN
                UPDATE graph_nodes SET label = {label.format(r="NEW")} WHERE id = '{node_type}:' || NEW.id;
            END
        """)
        conn.execute(f"""
            CREATE TRIGGER trg_{table}_node_delete AFTER DELETE ON {table} BEGIN
                DELETE FROM graph_nodes WHERE id = '{node_type}:' || OLD.id;
            END
        """)
        conn.execute(f"""
            INSERT INTO graph_nodes (id, node_type, entity_id, label)
            SELECT '{node_type}:' || id, '{node_type}', id, {label.format(r=table)} FROM {table}
        """)

    conn.execute("""
        CREATE TABLE edge_type_rules (
            edge_type TEXT NOT NULL,
            src_type TEXT NOT NULL,
            dst_type TEXT NOT NULL,
            directed INTEGER NOT NULL CHECK (directed IN (0, 1)),
            PRIMARY KEY (edge_type, src_type, dst_type)
        )
    """)
    conn.executemany("INSERT INTO edge_type_rules VALUES (?, ?, ?, ?)", _EDGE_RULES_0_7_0)
    conn.execute("""
        CREATE TABLE graph_edges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            edge_type TEXT NOT NULL,
            src_id TEXT NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
            dst_id TEXT NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
            context_paper_id TEXT REFERENCES papers(id) ON DELETE CASCADE,
            attributes JSON NOT NULL DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CHECK (src_id != dst_id),
            CHECK (edge_type != 'AFFILIATED_WITH' OR context_paper_id IS NOT NULL),
            CHECK (edge_type NOT IN ('RELATED_TO', 'CONTRADICTS') OR src_id < dst_id)
        )
    """)
    conn.execute("""
        CREATE UNIQUE INDEX uq_graph_edges
        ON graph_edges(edge_type, src_id, dst_id, COALESCE(context_paper_id, ''))
    """)
    conn.execute("CREATE INDEX idx_graph_edges_src ON graph_edges(src_id, edge_type)")
    conn.execute("CREATE INDEX idx_graph_edges_dst ON graph_edges(dst_id, edge_type)")
    conn.execute("CREATE INDEX idx_graph_edges_context ON graph_edges(context_paper_id)")
    conn.execute("""
        CREATE TRIGGER trg_graph_edges_type_check BEFORE INSERT ON graph_edges
        WHEN NOT EXISTS (
            SELECT 1 FROM edge_type_rules r
            JOIN graph_nodes s ON s.id = NEW.src_id
            JOIN graph_nodes d ON d.id = NEW.dst_id
            WHERE r.edge_type = NEW.edge_type AND r.src_type = s.node_type AND r.dst_type = d.node_type
        )
        BEGIN
            SELECT RAISE(ABORT, 'edge type not allowed between these node types');
        END
    """)
    conn.execute("""
        CREATE TABLE graph_edge_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            edge_id INTEGER NOT NULL REFERENCES graph_edges(id) ON DELETE CASCADE,
            source TEXT NOT NULL,
            evidence_type TEXT NOT NULL CHECK (evidence_type IN
                ('source_metadata', 'reference_list', 'citation_list', 'text_mention', 'asserted', 'legacy')),
            source_record_id TEXT NOT NULL DEFAULT '',
            confidence REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
            evidence_text TEXT,
            extraction_method TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (edge_id, source, evidence_type, source_record_id)
        )
    """)
    conn.execute("CREATE INDEX idx_graph_edge_evidence_edge ON graph_edge_evidence(edge_id)")
    conn.execute("""
        CREATE TABLE entity_identifiers (
            scheme TEXT NOT NULL,
            value TEXT NOT NULL,
            node_id TEXT NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
            source TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (scheme, value)
        )
    """)
    conn.execute("CREATE INDEX idx_entity_identifiers_node ON entity_identifiers(node_id)")

    for table, column in (("institutions", "name"), ("concepts", "label"),
                          ("methodologies", "name"), ("datasets", "name")):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN name_key TEXT")
        seen: set[str] = set()
        for row in conn.execute(f"SELECT id, {column} FROM {table} ORDER BY created_at, id").fetchall():
            key = comparison_key(row[1])
            if key in seen:
                log.warning("%s %s shares a normalised name with an earlier row; left without name_key", table, row[0])
                continue
            seen.add(key)
            conn.execute(f"UPDATE {table} SET name_key = ? WHERE id = ?", (key, row[0]))
        conn.execute(f"CREATE UNIQUE INDEX uq_{table}_name_key ON {table}(name_key) WHERE name_key IS NOT NULL")
    conn.execute("""
        INSERT INTO entity_identifiers (scheme, value, node_id, source)
        SELECT 'ror', ror_id, 'institution:' || id, 'legacy' FROM institutions WHERE ror_id IS NOT NULL
    """)

    # Legacy relationship tables become typed edges, then are dropped.
    legacy = [
        ("authored_by", "AUTHORED_BY", "'paper:' || paper_id", "'author:' || author_id",
         "json_object('position', author_position)", "NULL", "NULL"),
        ("discusses", "STUDIES_CONCEPT", "'paper:' || paper_id", "'concept:' || concept_id",
         "'{}'", "confidence", "evidence_text"),
        ("uses_method", "USES_METHODOLOGY", "'paper:' || paper_id", "'methodology:' || methodology_id",
         "'{}'", "NULL", "NULL"),
        ("uses_dataset", "USES_DATASET", "'paper:' || paper_id", "'dataset:' || dataset_id",
         "'{}'", "NULL", "NULL"),
    ]
    for table, edge_type, src, dst, attributes, confidence, evidence in legacy:
        rows = conn.execute(
            f"SELECT {src}, {dst}, {attributes}, {confidence}, {evidence} FROM {table}"
        ).fetchall()
        for src_id, dst_id, attrs, conf, text in rows:
            cursor = conn.execute(
                "INSERT INTO graph_edges (edge_type, src_id, dst_id, attributes) VALUES (?, ?, ?, ?)",
                (edge_type, src_id, dst_id, attrs),
            )
            conn.execute(
                "INSERT INTO graph_edge_evidence (edge_id, source, evidence_type, confidence, evidence_text) "
                "VALUES (?, 'legacy', 'legacy', ?, ?)",
                (cursor.lastrowid, conf, text),
            )
        conn.execute(f"DROP TABLE {table}")

    # Re-ingesting a record must not add a second identical provenance row.
    conn.execute("""
        DELETE FROM author_provenance WHERE id NOT IN (
            SELECT MIN(id) FROM author_provenance
            GROUP BY author_id, source, COALESCE(source_record_id, ''), COALESCE(paper_id, ''), raw_name
        )
    """)
    conn.execute("""
        CREATE UNIQUE INDEX uq_author_provenance ON author_provenance(
            author_id, source, COALESCE(source_record_id, ''), COALESCE(paper_id, ''), raw_name)
    """)


@migration("0.8.0")
def _embedding_cache(conn: sqlite3.Connection) -> None:
    """Persistent bi-encoder vectors keyed by model and text hash (Phase 3 dense retrieval)."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS embedding_cache (
            model_id TEXT NOT NULL,
            text_hash TEXT NOT NULL,
            dimension INTEGER NOT NULL CHECK (dimension > 0),
            vector BLOB NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (model_id, text_hash)
        )
    """)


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
            func = MIGRATIONS[version]
            fk_off = getattr(func, "foreign_keys_off", False)
            if fk_off:
                conn.execute("PRAGMA foreign_keys = OFF")
            # Re-check inside the write lock so concurrent starts cannot apply twice.
            conn.execute("BEGIN IMMEDIATE")
            try:
                if conn.execute("SELECT 1 FROM _migrations WHERE version = ?", (version,)).fetchone():
                    conn.execute("ROLLBACK")
                    continue
                func(conn)
                if not conn.in_transaction:
                    raise RuntimeError(f"migration {version} ended the transaction itself")
                if fk_off:
                    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
                    if violations:
                        raise RuntimeError(f"migration {version} left {len(violations)} foreign-key violation(s)")
                conn.execute("INSERT INTO _migrations (version) VALUES (?)", (version,))
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                log.error("Migration %s failed and was rolled back", version)
                raise
            finally:
                if fk_off:
                    conn.execute("PRAGMA foreign_keys = ON")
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
