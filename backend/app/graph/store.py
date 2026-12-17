"""Entity and edge persistence for the knowledge graph."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Optional

from ..database.identity import comparison_key, normalize_ror, validate_scheme
from ..database.models import uuids

NODE_TYPES = ("paper", "author", "institution", "concept", "methodology", "dataset")
EDGE_TYPES = ("CITES", "AUTHORED_BY", "AFFILIATED_WITH", "USES_METHODOLOGY", "USES_DATASET",
              "STUDIES_CONCEPT", "RELATED_TO", "EXTENDS", "CONTRADICTS")
SYMMETRIC_EDGE_TYPES = ("RELATED_TO", "CONTRADICTS")
EVIDENCE_TYPES = ("source_metadata", "reference_list", "citation_list", "text_mention", "asserted", "legacy")

# node_type -> (table, name column) for the four name-keyed entity types
_NAMED_ENTITIES = {
    "institution": ("institutions", "name"),
    "concept": ("concepts", "label"),
    "methodology": ("methodologies", "name"),
    "dataset": ("datasets", "name"),
}


def node_id(node_type: str, entity_id: str) -> str:
    return f"{node_type}:{entity_id}"


def split_node_id(value: str) -> tuple[str, str]:
    node_type, _, entity_id = value.partition(":")
    if node_type not in NODE_TYPES or not entity_id:
        raise ValueError(f"not a graph node id: {value!r}")
    return node_type, entity_id


@dataclass(frozen=True)
class EntityResolution:
    entity_id: str
    node_id: str
    matched_by: str  # "identifier:<scheme>", "name" or "new_record"
    created: bool


class EntityDAL:
    """Institutions, concepts, methodologies and datasets.

    Linked by identifier (ROR, vocabulary code) first, then by exact
    normalised name. No fuzzy or partial name matching is done.
    """

    @staticmethod
    def resolve(
        conn: sqlite3.Connection,
        node_type: str,
        name: str,
        *,
        source: str,
        identifiers: Optional[dict[str, str]] = None,
        description: Optional[str] = None,
    ) -> EntityResolution:
        if node_type not in _NAMED_ENTITIES:
            raise ValueError(f"not a name-keyed entity type: {node_type!r}")
        table, column = _NAMED_ENTITIES[node_type]
        name = " ".join((name or "").split())
        key = comparison_key(name)
        if not key:
            raise ValueError(f"{node_type} name must not be empty")
        ids: list[tuple[str, str]] = []
        for scheme, value in (identifiers or {}).items():
            validate_scheme(scheme)
            if value and str(value).strip():
                value = normalize_ror(value) if scheme == "ror" else str(value).strip()
                ids.append((scheme, value))

        for scheme, value in ids:
            row = conn.execute(
                "SELECT node_id FROM entity_identifiers WHERE scheme = ? AND value = ?", (scheme, value)
            ).fetchone()
            if row and row[0].startswith(f"{node_type}:"):
                entity = row[0].split(":", 1)[1]
                EntityDAL._attach(conn, node_type, entity, ids, source)
                return EntityResolution(entity, row[0], f"identifier:{scheme}", False)

        row = conn.execute(f"SELECT id FROM {table} WHERE name_key = ?", (key,)).fetchone()
        if row:
            EntityDAL._attach(conn, node_type, row[0], ids, source)
            return EntityResolution(row[0], node_id(node_type, row[0]), "name", False)

        entity = uuids()
        extra_col, extra_val = {
            "institution": ("ror_id", dict(ids).get("ror")),
            "concept": ("source", source),
            "methodology": ("description", description),
            "dataset": ("description", description),
        }[node_type]
        conn.execute(
            f"INSERT INTO {table} (id, {column}, name_key, {extra_col}) VALUES (?, ?, ?, ?)",
            (entity, name, key, extra_val),
        )
        EntityDAL._attach(conn, node_type, entity, ids, source)
        return EntityResolution(entity, node_id(node_type, entity), "new_record", True)

    @staticmethod
    def _attach(conn, node_type: str, entity: str, ids: list[tuple[str, str]], source: str) -> None:
        for scheme, value in ids:
            conn.execute(
                "INSERT OR IGNORE INTO entity_identifiers (scheme, value, node_id, source) VALUES (?, ?, ?, ?)",
                (scheme, value, node_id(node_type, entity), source),
            )
        if node_type == "institution" and dict(ids).get("ror"):
            conn.execute("UPDATE institutions SET ror_id = ? WHERE id = ? AND ror_id IS NULL",
                         (dict(ids)["ror"], entity))


@dataclass(frozen=True)
class EdgeUpsert:
    edge_id: int
    created: bool
    evidence_created: bool


class GraphEdgeDAL:
    """Typed edges, unique per (type, source node, target node, context paper).

    Each source that supports an edge adds a graph_edge_evidence row; repeating
    the same (source, evidence type, source record) refreshes it instead.
    """

    @staticmethod
    def upsert(
        conn: sqlite3.Connection,
        edge_type: str,
        src_id: str,
        dst_id: str,
        *,
        source: str,
        evidence_type: str,
        source_record_id: Optional[str] = None,
        confidence: Optional[float] = None,
        evidence_text: Optional[str] = None,
        extraction_method: Optional[str] = None,
        context_paper_id: Optional[str] = None,
        attributes: Optional[dict] = None,
    ) -> EdgeUpsert:
        if edge_type not in EDGE_TYPES:
            raise ValueError(f"unknown edge type {edge_type!r}")
        if evidence_type not in EVIDENCE_TYPES:
            raise ValueError(f"unknown evidence type {evidence_type!r}")
        if src_id == dst_id:
            raise ValueError("an edge cannot connect a node to itself")
        if edge_type in SYMMETRIC_EDGE_TYPES and src_id > dst_id:
            src_id, dst_id = dst_id, src_id
        row = conn.execute(
            """SELECT id, attributes FROM graph_edges
               WHERE edge_type = ? AND src_id = ? AND dst_id = ? AND COALESCE(context_paper_id, '') = ?""",
            (edge_type, src_id, dst_id, context_paper_id or ""),
        ).fetchone()
        created = row is None
        if created:
            try:
                cursor = conn.execute(
                    "INSERT INTO graph_edges (edge_type, src_id, dst_id, context_paper_id, attributes) VALUES (?, ?, ?, ?, ?)",
                    (edge_type, src_id, dst_id, context_paper_id, json.dumps(attributes or {})),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"cannot create {edge_type} {src_id} -> {dst_id}: {exc}") from exc
            edge = cursor.lastrowid
        else:
            edge = row["id"]
            stored = json.loads(row["attributes"] or "{}")
            merged = {**(attributes or {}), **stored}  # first value seen is kept
            conn.execute(
                "UPDATE graph_edges SET attributes = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (json.dumps(merged), edge),
            )
        evidence_key = (edge, source, evidence_type, source_record_id or "")
        evidence_created = conn.execute(
            "SELECT 1 FROM graph_edge_evidence WHERE edge_id = ? AND source = ? AND evidence_type = ? AND source_record_id = ?",
            evidence_key,
        ).fetchone() is None
        conn.execute(
            """INSERT INTO graph_edge_evidence
                   (edge_id, source, evidence_type, source_record_id, confidence, evidence_text, extraction_method)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (edge_id, source, evidence_type, source_record_id) DO UPDATE SET
                   confidence = COALESCE(excluded.confidence, confidence),
                   evidence_text = COALESCE(excluded.evidence_text, evidence_text),
                   extraction_method = COALESCE(excluded.extraction_method, extraction_method),
                   updated_at = CURRENT_TIMESTAMP""",
            (*evidence_key, confidence, evidence_text, extraction_method),
        )
        return EdgeUpsert(edge, created, bool(evidence_created))
