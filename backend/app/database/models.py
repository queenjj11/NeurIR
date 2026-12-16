"""Data access layer for NeurIR 2.0."""

import sqlite3
import uuid
from typing import Optional
import json
from dataclasses import dataclass

from .identity import (
    collect_paper_identifiers,
    comparison_key,
    identifiers_from_url,
    normalize_orcid,
    paper_identifier_priority,
    validate_scheme,
)

def uuids() -> str:
    """Generate a UUID string."""
    return str(uuid.uuid4())

PLACEHOLDER_TITLES = {"untitled record", "untitled scholarly record", "untitled"}


def clean_title(title: Optional[str]) -> Optional[str]:
    """Collapse whitespace; provider placeholder titles become None, never data."""
    if not title:
        return None
    text = " ".join(str(title).split())
    return None if comparison_key(text) in PLACEHOLDER_TITLES or not text else text


@dataclass(frozen=True)
class PaperResolution:
    paper_id: str
    matched_by: str  # "identifier:<scheme>" or "new_record"
    created: bool
    possible_matches: tuple[str, ...]  # flagged for review, never merged
    conflicts: tuple[str, ...]  # identifiers not attached because they contradict the match


class PaperDAL:
    """Paper identity resolution.

    Papers are linked only through normalised identifiers (DOI, PMID, PMCID,
    arXiv ID, source-specific IDs, canonical record URL), strongest first.
    Equal titles never link two records; they are flagged in
    paper_identity_candidates. Nothing is ever merged automatically.
    """

    @staticmethod
    def resolve(
        conn: sqlite3.Connection,
        record: dict,
        *,
        source: str,
        source_record_id: Optional[str] = None,
        external_citation_count: Optional[int] = None,
        reference_only: bool = False,
    ) -> PaperResolution:
        ids = collect_paper_identifiers(
            doi=record.get("doi"), arxiv_id=record.get("arxiv_id"), pmid=record.get("pmid"),
            pmcid=record.get("pmcid"), url=record.get("url"), extra=record.get("identifiers"),
        )
        title = clean_title(record.get("title"))
        if not ids and not title:
            raise ValueError("a paper needs at least one identifier or a title")

        owners: dict[tuple[str, str], str] = {}
        for key in ids:
            row = conn.execute("SELECT paper_id FROM paper_identifiers WHERE scheme = ? AND value = ?", key).fetchone()
            if row:
                owners[key] = row[0]

        paper_id: Optional[str] = None
        matched_by = "new_record"
        for key in ids:  # strongest identifier wins
            if key in owners:
                paper_id, matched_by = owners[key], f"identifier:{key[0]}"
                break

        flagged: dict[str, str] = {}
        conflicts: list[str] = []
        attach: list[tuple[str, str]] = []
        held: dict[str, str] = {}
        if paper_id:
            held = {r[0]: r[1] for r in conn.execute(
                "SELECT scheme, value FROM paper_identifiers WHERE paper_id = ? AND scheme IN ('doi','pmid','pmcid','arxiv')",
                (paper_id,))}
        for key in ids:
            owner = owners.get(key)
            if owner == paper_id and owner is not None:
                continue
            if owner is not None:
                # The record says two stored papers are one work: flag, do not merge.
                flagged[owner] = "shared_record_identifiers"
                continue
            scheme, value = key
            if scheme in held and held[scheme] != value:
                conflicts.append(f"{scheme}:{value}")
                continue
            attach.append(key)
        if conflicts:
            for other in flagged:
                flagged[other] = "identifier_conflict"

        doi = next((v for s_, v in ids if s_ == "doi"), None)
        created = paper_id is None
        status = "reference_only" if reference_only or not title else "complete"
        if created:
            paper_id = uuids()
            conn.execute(
                """INSERT INTO papers (id, source, title, normalized_title, abstract, url, doi, year, venue,
                                       record_status, raw_metadata)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (paper_id, source, title, comparison_key(title) if title else None, record.get("abstract") or None,
                 record.get("url"), doi, record.get("year"), record.get("venue"), status,
                 json.dumps(record.get("raw_metadata") or {})),
            )
        else:
            # Fill gaps only; values already stored are never overwritten.
            conn.execute(
                """UPDATE papers SET
                       title = COALESCE(title, ?), normalized_title = COALESCE(normalized_title, ?),
                       abstract = COALESCE(abstract, ?), url = COALESCE(url, ?), doi = COALESCE(doi, ?),
                       year = COALESCE(year, ?), venue = COALESCE(venue, ?),
                       record_status = CASE WHEN ? = 'complete' THEN 'complete' ELSE record_status END,
                       updated_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (title, comparison_key(title) if title else None, record.get("abstract") or None, record.get("url"),
                 doi if "doi" not in conflicts_schemes(conflicts) else None, record.get("year"), record.get("venue"),
                 status, paper_id),
            )
        for scheme, value in attach:
            conn.execute(
                "INSERT INTO paper_identifiers (scheme, value, paper_id, source) VALUES (?, ?, ?, ?)",
                (scheme, value, paper_id, source),
            )
        if created and title:
            flagged.update(PaperDAL._title_candidates(conn, paper_id, title))
        for other, reason in flagged.items():
            if other == paper_id:
                continue
            a, b = sorted((paper_id, other))
            conn.execute(
                "INSERT OR IGNORE INTO paper_identity_candidates (paper_id_a, paper_id_b, reason) VALUES (?, ?, ?)",
                (a, b, reason),
            )
        conn.execute(
            """INSERT INTO paper_provenance (paper_id, source, source_key, source_record_id, raw_title, url, matched_by,
                                             external_citation_count, raw_identifiers)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (paper_id, source, source_key) DO UPDATE SET
                   last_seen_at = CURRENT_TIMESTAMP,
                   external_citation_count = COALESCE(excluded.external_citation_count, external_citation_count),
                   raw_identifiers = excluded.raw_identifiers""",
            (paper_id, source, source_record_id or "", source_record_id, record.get("title"), record.get("url"),
             matched_by, external_citation_count, json.dumps(dict(_raw_ids(record)))),
        )
        return PaperResolution(paper_id, matched_by, created,
                               tuple(sorted(o for o in flagged if o != paper_id)), tuple(conflicts))

    @staticmethod
    def _title_candidates(conn: sqlite3.Connection, paper_id: str, title: str) -> dict[str, str]:
        key = comparison_key(title)
        if len(key.split()) < 4:
            return {}  # short titles ("Introduction", "Editorial") say nothing
        rows = conn.execute("SELECT id FROM papers WHERE normalized_title = ? AND id != ?", (key, paper_id)).fetchall()
        return {r[0]: "same_title" for r in rows}

    @staticmethod
    def create(conn: sqlite3.Connection, paper_data: dict) -> str:
        """Resolve-or-create; kept for existing callers. Returns the paper ID."""
        return PaperDAL.resolve(conn, paper_data, source=paper_data.get("source") or "unknown").paper_id

    @staticmethod
    def get(conn: sqlite3.Connection, paper_id: str) -> Optional[dict]:
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def identifiers(conn: sqlite3.Connection, paper_id: str) -> list[dict]:
        rows = conn.execute(
            "SELECT scheme, value, source FROM paper_identifiers WHERE paper_id = ?", (paper_id,)).fetchall()
        return sorted((dict(r) for r in rows), key=lambda r: (paper_identifier_priority(r["scheme"]), r["value"]))

    @staticmethod
    def find_by_identifier(conn: sqlite3.Connection, scheme: str, value: str) -> Optional[str]:
        try:
            ids = collect_paper_identifiers(extra={scheme: value})
        except ValueError:
            return None
        for key in ids:
            row = conn.execute("SELECT paper_id FROM paper_identifiers WHERE scheme = ? AND value = ?", key).fetchone()
            if row:
                return row[0]
        return None

    @staticmethod
    def find_by_doi(conn: sqlite3.Connection, doi: str) -> Optional[str]:
        return PaperDAL.find_by_identifier(conn, "doi", doi)

    @staticmethod
    def find_by_url(conn: sqlite3.Connection, url: str) -> Optional[str]:
        for key in identifiers_from_url(url) + [("url", url)]:
            found = PaperDAL.find_by_identifier(conn, *key)
            if found:
                return found
        return None

    @staticmethod
    def count(conn: sqlite3.Connection) -> int:
        return conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]


def conflicts_schemes(conflicts: list[str]) -> set[str]:
    return {c.split(":", 1)[0] for c in conflicts}


def _raw_ids(record: dict) -> list[tuple[str, str]]:
    raw = [(k, str(record[k])) for k in ("doi", "arxiv_id", "pmid", "pmcid") if record.get(k)]
    raw += [(k, str(v)) for k, v in (record.get("identifiers") or {}).items() if v]
    return raw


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
            elif not eligible and not owners and paper_id:
                same_paper = AuthorDAL._same_paper_author(conn, paper_id, name, new_orcid)
                if same_paper:
                    author_id, matched_by = same_paper, "same_paper_name"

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
            """INSERT OR IGNORE INTO author_provenance
               (author_id, raw_name, source, source_record_id, paper_id, affiliation, matched_by)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (author_id, name, source, source_record_id, paper_id, affiliation, matched_by),
        )
        status = conn.execute("SELECT identity_status FROM authors WHERE id = ?", (author_id,)).fetchone()[0]
        return AuthorResolution(author_id, matched_by, status, tuple(sorted(flagged)))

    @staticmethod
    def _same_paper_author(conn: sqlite3.Connection, paper_id: str, name: str, orcid: Optional[str]) -> Optional[str]:
        """The author already listed on this paper under the same name, if exactly one.

        Two people with one name rarely co-author a paper, and re-reading the same
        paper (again, or from another source) must not duplicate its authors.
        An ORCID mismatch still separates them.
        """
        rows = conn.execute(
            """SELECT a.id, a.orcid FROM graph_edges e JOIN authors a ON e.dst_id = 'author:' || a.id
               WHERE e.edge_type = 'AUTHORED_BY' AND e.src_id = ? AND a.normalized_name = ?""",
            (f"paper:{paper_id}", comparison_key(name)),
        ).fetchall()
        matches = [r["id"] for r in rows if not (orcid and r["orcid"] and r["orcid"] != orcid)]
        return matches[0] if len(matches) == 1 else None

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
    """Concepts are keyed by their normalised label (case, accents, punctuation folded)."""

    @staticmethod
    def create_or_get(conn: sqlite3.Connection, label: str, source: Optional[str] = None) -> str:
        from ..graph.store import EntityDAL
        return EntityDAL.resolve(conn, "concept", label, source=source or "unknown").entity_id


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
    """Compatibility wrapper: paper-concept links are STUDIES_CONCEPT graph edges."""

    @staticmethod
    def add_discusses(conn: sqlite3.Connection, paper_id: str, concept_id: str, confidence: float = 0.5,
                      evidence: Optional[str] = None, source: str = "unknown") -> None:
        from ..graph.store import GraphEdgeDAL
        GraphEdgeDAL.upsert(conn, "STUDIES_CONCEPT", f"paper:{paper_id}", f"concept:{concept_id}",
                            source=source, evidence_type="asserted", confidence=confidence, evidence_text=evidence)

    @staticmethod
    def get_paper_concepts(conn: sqlite3.Connection, paper_id: str) -> list[dict]:
        rows = conn.execute("""
            SELECT c.id, c.label, MAX(v.confidence) AS confidence, MAX(v.evidence_text) AS evidence_text
            FROM graph_edges e
            JOIN concepts c ON e.dst_id = 'concept:' || c.id
            JOIN graph_edge_evidence v ON v.edge_id = e.id
            WHERE e.edge_type = 'STUDIES_CONCEPT' AND e.src_id = ?
            GROUP BY c.id ORDER BY confidence DESC
        """, (f"paper:{paper_id}",)).fetchall()
        return [dict(r) for r in rows]
