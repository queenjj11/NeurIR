"""Idempotent graph construction from normalised paper records."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field

from ..database.identity import collect_paper_identifiers
from ..database.models import AuthorDAL, PaperDAL
from .records import EntityInput, PaperRecord, PaperRef
from .store import EntityDAL, GraphEdgeDAL, node_id

log = logging.getLogger("neurir.graph")

_ENTITY_EDGES = {"concept": "STUDIES_CONCEPT", "methodology": "USES_METHODOLOGY", "dataset": "USES_DATASET"}


@dataclass
class IngestResult:
    paper_id: str
    paper_created: bool
    matched_by: str
    record_status: str
    authors: int = 0
    edges_created: int = 0
    edges_confirmed: int = 0  # already present; evidence added or refreshed
    references_linked: int = 0
    references_skipped: int = 0
    possible_duplicates: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def _ref_dict(ref: PaperRef) -> dict:
    return {"title": ref.title, "year": ref.year, "doi": ref.doi, "arxiv_id": ref.arxiv_id, "pmid": ref.pmid,
            "pmcid": ref.pmcid, "url": ref.url, "identifiers": ref.identifiers}


def has_identifier(ref: PaperRef) -> bool:
    try:
        return bool(collect_paper_identifiers(doi=ref.doi, arxiv_id=ref.arxiv_id, pmid=ref.pmid, pmcid=ref.pmcid,
                                              url=ref.url, extra=ref.identifiers))
    except ValueError:
        return False


class GraphBuilder:
    """Turns one PaperRecord into nodes and typed edges.

    Re-ingesting the same record changes nothing but last-seen timestamps.
    Missing metadata produces no edge: an author without an affiliation gets
    no AFFILIATED_WITH edge, a reference without any identifier is skipped
    (a title alone cannot identify a paper), and nothing is inferred.
    """

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def _count(self, result: IngestResult, upsert) -> None:
        if upsert.created:
            result.edges_created += 1
        else:
            result.edges_confirmed += 1

    def ingest(self, record: PaperRecord) -> IngestResult:
        resolution = PaperDAL.resolve(
            self.conn, {**_ref_dict(record), "abstract": record.abstract, "venue": record.venue},
            source=record.source, source_record_id=record.source_record_id,
            external_citation_count=record.external_citation_count,
        )
        paper_id = resolution.paper_id
        status = self.conn.execute("SELECT record_status FROM papers WHERE id = ?", (paper_id,)).fetchone()[0]
        result = IngestResult(paper_id, resolution.created, resolution.matched_by, status,
                              possible_duplicates=list(resolution.possible_matches))
        if resolution.conflicts:
            result.warnings.append("identifiers not attached (they contradict the matched paper): "
                                   + ", ".join(resolution.conflicts))
        paper_node = node_id("paper", paper_id)
        record_key = record.source_record_id or ""

        for position, author in enumerate(record.authors, 1):
            try:
                resolved = AuthorDAL.resolve(
                    self.conn, author.name, source=record.source, orcid=author.orcid,
                    identifiers=author.identifiers or None,
                    affiliation=author.affiliations[0].name if author.affiliations else None,
                    source_record_id=record.source_record_id, paper_id=paper_id,
                )
            except ValueError as exc:
                # An invalid ORCID must not attach to anyone: keep the author, drop the ORCID.
                result.warnings.append(f"author {author.name!r}: {exc}; ORCID ignored")
                resolved = AuthorDAL.resolve(
                    self.conn, author.name, source=record.source, identifiers=author.identifiers or None,
                    affiliation=author.affiliations[0].name if author.affiliations else None,
                    source_record_id=record.source_record_id, paper_id=paper_id,
                )
            result.authors += 1
            author_node = node_id("author", resolved.author_id)
            self._count(result, GraphEdgeDAL.upsert(
                self.conn, "AUTHORED_BY", paper_node, author_node, source=record.source,
                evidence_type="source_metadata", source_record_id=record_key, attributes={"position": position},
            ))
            for affiliation in author.affiliations:
                try:
                    institution = EntityDAL.resolve(
                        self.conn, "institution", affiliation.name, source=record.source,
                        identifiers={"ror": affiliation.ror} if affiliation.ror else None,
                    )
                except ValueError as exc:
                    result.warnings.append(f"affiliation {affiliation.name!r}: {exc}")
                    continue
                self._count(result, GraphEdgeDAL.upsert(
                    self.conn, "AFFILIATED_WITH", author_node, institution.node_id, source=record.source,
                    evidence_type="source_metadata", source_record_id=record_key,
                    evidence_text=affiliation.name, context_paper_id=paper_id,
                ))

        for kind, items in (("concept", record.concepts), ("methodology", record.methodologies),
                            ("dataset", record.datasets)):
            for item in items:
                self._link_entity(result, paper_node, kind, item, record.source, record_key)

        for ref in record.references:
            if not has_identifier(ref):
                result.references_skipped += 1
                continue
            cited = PaperDAL.resolve(self.conn, _ref_dict(ref), source=record.source,
                                     source_record_id=None, reference_only=True)
            if cited.paper_id == paper_id:
                result.warnings.append("a reference resolved to the citing paper itself; skipped")
                continue
            self._count(result, GraphEdgeDAL.upsert(
                self.conn, "CITES", paper_node, node_id("paper", cited.paper_id), source=record.source,
                evidence_type="reference_list", source_record_id=record_key,
            ))
            result.references_linked += 1
        return result

    def _link_entity(self, result, paper_node, kind, item: EntityInput, source, record_key) -> None:
        try:
            entity = EntityDAL.resolve(self.conn, kind, item.name, source=source, identifiers=item.identifiers or None)
        except ValueError as exc:
            result.warnings.append(f"{kind} {item.name!r}: {exc}")
            return
        self._count(result, GraphEdgeDAL.upsert(
            self.conn, _ENTITY_EDGES[kind], paper_node, entity.node_id, source=source,
            evidence_type=item.evidence_type, source_record_id=record_key, confidence=item.confidence,
            evidence_text=item.evidence_text, extraction_method=item.extraction_method,
        ))

    def add_citing_papers(self, cited_paper_id: str, citing: list[PaperRef], *, source: str) -> IngestResult:
        """CITES edges from each citing paper to cited_paper_id (from a provider's citation list)."""
        result = IngestResult(cited_paper_id, False, "existing", "")
        target = node_id("paper", cited_paper_id)
        for ref in citing:
            if not has_identifier(ref):
                result.references_skipped += 1
                continue
            citer = PaperDAL.resolve(self.conn, _ref_dict(ref), source=source, reference_only=True)
            if citer.paper_id == cited_paper_id:
                continue
            self._count(result, GraphEdgeDAL.upsert(
                self.conn, "CITES", node_id("paper", citer.paper_id), target, source=source,
                evidence_type="citation_list", source_record_id=cited_paper_id,
            ))
            result.references_linked += 1
        return result

    def assert_relationship(self, edge_type: str, src_paper: str, dst_paper: str, *, source: str,
                            evidence_text: str, confidence: float | None = None) -> bool:
        """RELATED_TO / EXTENDS / CONTRADICTS only with explicit evidence text; never inferred."""
        if edge_type not in ("RELATED_TO", "EXTENDS", "CONTRADICTS"):
            raise ValueError("only RELATED_TO, EXTENDS and CONTRADICTS can be asserted")
        if not evidence_text or not evidence_text.strip():
            raise ValueError("an asserted relationship needs evidence text")
        upsert = GraphEdgeDAL.upsert(
            self.conn, edge_type, node_id("paper", src_paper), node_id("paper", dst_paper), source=source,
            evidence_type="asserted", evidence_text=evidence_text.strip(), confidence=confidence,
        )
        return upsert.created
