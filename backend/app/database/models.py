"""Data access layer for NeurIR 2.0."""

import sqlite3
import uuid
from typing import Optional
import json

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

class AuthorDAL:
    """Data access layer for authors."""
    
    @staticmethod
    def create_or_get(conn: sqlite3.Connection, name: str, orcid: Optional[str] = None) -> str:
        """Create or get author by name/ORCID. Returns author ID."""
        cursor = conn.cursor()
        
        # Try ORCID first
        if orcid:
            cursor.execute("SELECT id FROM authors WHERE orcid = ?", (orcid,))
            row = cursor.fetchone()
            if row:
                return row[0]
        
        # Try exact name match
        cursor.execute("SELECT id FROM authors WHERE name = ?", (name,))
        row = cursor.fetchone()
        if row:
            return row[0]
        
        # Create new
        author_id = uuids()
        cursor.execute("""
            INSERT INTO authors (id, name, orcid, normalized_name)
            VALUES (?, ?, ?, ?)
        """, (author_id, name, orcid, name.lower()))
        
        return author_id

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
