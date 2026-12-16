"""Data access layer for NeurIR 2.0."""

import sqlite3
import uuid
from typing import Optional
import json
from dataclasses import dataclass

from .identity import comparison_key, normalize_orcid, validate_scheme

def uuids() -> str:
    """Generate a UUID string."""
    return str(uuid.uuid4())

class PaperDAL:
    """Data access layer for papers."""
    
    @staticmethod
    def create(conn: sqlite3.Connection, paper_data: dict) -> str:
        """Create a new paper record. Returns paper ID."""
        cursor = conn.cursor()
        paper_id = uuids()
        
        cursor.execute("""
            INSERT INTO papers (
                id, source, title, abstract, url, doi, year, venue, raw_metadata
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            paper_id,
            paper_data.get("source"),
            paper_data.get("title"),
            paper_data.get("abstract"),
            paper_data.get("url"),
            paper_data.get("doi"),
            paper_data.get("year"),
            paper_data.get("venue"),
            json.dumps(paper_data.get("raw_metadata", {}))
        ))
        
        return paper_id
    
    @staticmethod
    def get(conn: sqlite3.Connection, paper_id: str) -> Optional[dict]:
        """Get a paper by ID."""
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM papers WHERE id = ?", (paper_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    
    @staticmethod
    def find_by_doi(conn: sqlite3.Connection, doi: str) -> Optional[str]:
        """Find paper ID by DOI. Returns paper_id or None."""
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM papers WHERE doi = ?", (doi,))
        row = cursor.fetchone()
        return row[0] if row else None
    
    @staticmethod
    def find_by_url(conn: sqlite3.Connection, url: str) -> Optional[str]:
        """Find paper ID by URL. Returns paper_id or None."""
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM papers WHERE url = ?", (url,))
        row = cursor.fetchone()
        return row[0] if row else None
    
    @staticmethod
    def count(conn: sqlite3.Connection) -> int:
        """Get total paper count."""
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM papers")
        return cursor.fetchone()[0]

@dataclass(frozen=True)
class AuthorResolution:
    author_id: str
    matched_by: str  # "orcid", "identifier:<scheme>" or "new_record"
    identity_status: str  # "resolved" (anchored by an identifier) or "unresolved" (name only)
    possible_matches: tuple[str, ...]  # other authors flagged for review, never merged


class AuthorDAL:
    """Author identity resolution.

    Records are linked only through stable identifiers: ORCID first, then
    source-specific identifiers namespaced by scheme. A name, even with a
    matching affiliation, never links two records; it only flags them in
    author_identity_candidates for later review. Nothing is ever merged.
    """

    @staticmethod
    def resolve(
        conn: sqlite3.Connection,
        name: str,
        *,
        source: str,
        orcid: Optional[str] = None,
        identifiers: Optional[dict[str, str]] = None,
        affiliation: Optional[str] = None,
        source_record_id: Optional[str] = None,
        paper_id: Optional[str] = None,
    ) -> AuthorResolution:
        name = name.strip()
        if not name:
            raise ValueError("author name must not be empty")
        new_orcid = normalize_orcid(orcid) if orcid else None
        ids: list[tuple[str, str]] = [("orcid", new_orcid)] if new_orcid else []
        for scheme, value in (identifiers or {}).items():
            if validate_scheme(scheme) == "orcid":
                raise ValueError("pass ORCID via the orcid argument so it is validated")
            if value and value.strip():
                ids.append((scheme, value.strip()))

        owners: dict[tuple[str, str], str] = {}
        for key in ids:
            row = conn.execute(
                "SELECT author_id FROM author_identifiers WHERE scheme = ? AND value = ?", key
            ).fetchone()
            if row:
                owners[key] = row[0]

        author_id: Optional[str] = None
        matched_by = "new_record"
        if new_orcid and ("orcid", new_orcid) in owners:
            author_id, matched_by = owners[("orcid", new_orcid)], "orcid"
        else:
            # An author already holding a different ORCID is a different person.
            eligible: dict[str, str] = {}
            for (scheme, _), owner in owners.items():
                held = conn.execute("SELECT orcid FROM authors WHERE id = ?", (owner,)).fetchone()[0]
                if not (new_orcid and held and held != new_orcid):
                    eligible.setdefault(owner, scheme)
            if len(eligible) == 1:
                (author_id, scheme), = eligible.items()
                matched_by = f"identifier:{scheme}"

        flagged = {owner: "identifier_conflict" for owner in owners.values() if owner != author_id}

        if author_id is None:
            author_id = uuids()
            conn.execute(
                "INSERT INTO authors (id, name, orcid, normalized_name, identity_status) VALUES (?, ?, ?, ?, ?)",
                (author_id, name, new_orcid, comparison_key(name), "resolved" if any(k not in owners for k in ids) else "unresolved"),
            )
            flagged.update(AuthorDAL._name_candidates(conn, author_id, name, new_orcid, affiliation))
        else:
            if new_orcid:
                conn.execute("UPDATE authors SET orcid = ? WHERE id = ? AND orcid IS NULL", (new_orcid, author_id))
            if ids:
                conn.execute("UPDATE authors SET identity_status = 'resolved' WHERE id = ?", (author_id,))

        for scheme, value in ids:
            if (scheme, value) not in owners:
                conn.execute(
                    "INSERT INTO author_identifiers (scheme, value, author_id, source) VALUES (?, ?, ?, ?)",
                    (scheme, value, author_id, source),
                )
        for other, reason in flagged.items():
            a, b = sorted((author_id, other))
            conn.execute(
                "INSERT OR IGNORE INTO author_identity_candidates (author_id_a, author_id_b, reason) VALUES (?, ?, ?)",
                (a, b, reason),
            )
        conn.execute(
            """INSERT INTO author_provenance
               (author_id, raw_name, source, source_record_id, paper_id, affiliation, matched_by)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (author_id, name, source, source_record_id, paper_id, affiliation, matched_by),
        )
        status = conn.execute("SELECT identity_status FROM authors WHERE id = ?", (author_id,)).fetchone()[0]
        return AuthorResolution(author_id, matched_by, status, tuple(sorted(flagged)))

    @staticmethod
    def _name_candidates(
        conn: sqlite3.Connection, author_id: str, name: str, orcid: Optional[str], affiliation: Optional[str]
    ) -> dict[str, str]:
        affiliation_key = comparison_key(affiliation) if affiliation else None
        out: dict[str, str] = {}
        rows = conn.execute(
            "SELECT id, orcid FROM authors WHERE normalized_name = ? AND id != ?",
            (comparison_key(name), author_id),
        ).fetchall()
        for row in rows:
            if orcid and row["orcid"]:
                continue  # two different ORCIDs: known to be different people
            reason = "same_name"
            if affiliation_key:
                seen = conn.execute(
                    "SELECT affiliation FROM author_provenance WHERE author_id = ? AND affiliation IS NOT NULL",
                    (row["id"],),
                ).fetchall()
                if any(comparison_key(r[0]) == affiliation_key for r in seen):
                    reason = "same_name_and_affiliation"
            out[row["id"]] = reason
        return out


class ConceptDAL:
    """Data access layer for concepts."""
    
    @staticmethod
    def create_or_get(conn: sqlite3.Connection, label: str, source: Optional[str] = None) -> str:
        """Create or get concept by label. Returns concept ID."""
        cursor = conn.cursor()
        
        cursor.execute("SELECT id FROM concepts WHERE label = ?", (label,))
        row = cursor.fetchone()
        if row:
            return row[0]
        
        concept_id = uuids()
        cursor.execute("""
            INSERT INTO concepts (id, label, source)
            VALUES (?, ?, ?)
        """, (concept_id, label, source))
        
        return concept_id

class ExtractionDAL:
    """Data access layer for extracted information."""
    
    @staticmethod
    def create_or_update(conn: sqlite3.Connection, paper_id: str, extraction_data: dict) -> str:
        """Create or update extracted information for a paper."""
        cursor = conn.cursor()
        
        # Check if exists
        cursor.execute("SELECT id FROM extracted_information WHERE paper_id = ?", (paper_id,))
        existing = cursor.fetchone()
        
        extraction_id = existing[0] if existing else uuids()
        
        if existing:
            # Update
            cursor.execute("""
                UPDATE extracted_information
                SET research_question = ?,
                    research_objective = ?,
                    methodology = ?,
                    models_algorithms = ?,
                    datasets_used = ?,
                    evaluation_metrics = ?,
                    main_findings = ?,
                    limitations = ?,
                    future_work = ?,
                    extraction_timestamp = CURRENT_TIMESTAMP,
                    extraction_method = ?,
                    confidence_score = ?,
                    evidence_snippets = ?
                WHERE paper_id = ?
            """, (
                extraction_data.get("research_question"),
                extraction_data.get("research_objective"),
                extraction_data.get("methodology"),
                extraction_data.get("models_algorithms"),
                extraction_data.get("datasets_used"),
                extraction_data.get("evaluation_metrics"),
                extraction_data.get("main_findings"),
                extraction_data.get("limitations"),
                extraction_data.get("future_work"),
                extraction_data.get("extraction_method", "manual"),
                extraction_data.get("confidence_score", 0.0),
                json.dumps(extraction_data.get("evidence_snippets", [])),
                paper_id
            ))
        else:
            # Create
            cursor.execute("""
                INSERT INTO extracted_information (
                    id, paper_id, research_question, research_objective,
                    methodology, models_algorithms, datasets_used,
                    evaluation_metrics, main_findings, limitations,
                    future_work, extraction_method, confidence_score,
                    evidence_snippets
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                extraction_id,
                paper_id,
                extraction_data.get("research_question"),
                extraction_data.get("research_objective"),
                extraction_data.get("methodology"),
                extraction_data.get("models_algorithms"),
                extraction_data.get("datasets_used"),
                extraction_data.get("evaluation_metrics"),
                extraction_data.get("main_findings"),
                extraction_data.get("limitations"),
                extraction_data.get("future_work"),
                extraction_data.get("extraction_method", "manual"),
                extraction_data.get("confidence_score", 0.0),
                json.dumps(extraction_data.get("evidence_snippets", []))
            ))
        
        return extraction_id
    
    @staticmethod
    def get(conn: sqlite3.Connection, paper_id: str) -> Optional[dict]:
        """Get extracted information for a paper."""
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM extracted_information WHERE paper_id = ?",
            (paper_id,)
        )
        row = cursor.fetchone()
        if not row:
            return None
        
        data = dict(row)
        # Parse JSON fields
        if data.get("evidence_snippets"):
            data["evidence_snippets"] = json.loads(data["evidence_snippets"])
        return data

class RelationshipDAL:
    """Data access layer for relationships."""
    
    @staticmethod
    def add_discusses(conn: sqlite3.Connection, paper_id: str, concept_id: str, confidence: float = 0.5, evidence: Optional[str] = None) -> None:
        """Add concept relationship to paper."""
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO discusses (paper_id, concept_id, confidence, evidence_text)
            VALUES (?, ?, ?, ?)
        """, (paper_id, concept_id, confidence, evidence))
    
    @staticmethod
    def get_paper_concepts(conn: sqlite3.Connection, paper_id: str) -> list[dict]:
        """Get all concepts discussed in a paper."""
        cursor = conn.cursor()
        cursor.execute("""
            SELECT c.id, c.label, d.confidence, d.evidence_text
            FROM discusses d
            JOIN concepts c ON d.concept_id = c.id
            WHERE d.paper_id = ?
            ORDER BY d.confidence DESC
        """, (paper_id,))
        return [dict(row) for row in cursor.fetchall()]
