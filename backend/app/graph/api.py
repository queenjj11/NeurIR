"""Knowledge graph HTTP API (mounted at /api/graph)."""

from __future__ import annotations

import logging
from typing import Literal, Optional

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .. import sources
from ..database import get_db
from . import adapters, queries
from .builder import GraphBuilder
from .records import PaperRecord
from .store import EDGE_TYPES, NODE_TYPES, split_node_id

log = logging.getLogger("neurir.graph.api")
router = APIRouter(prefix="/api/graph", tags=["knowledge graph"])

NodeType = Literal["paper", "author", "institution", "concept", "methodology", "dataset"]
EdgeType = Literal["CITES", "AUTHORED_BY", "AFFILIATED_WITH", "USES_METHODOLOGY", "USES_DATASET",
                   "STUDIES_CONCEPT", "RELATED_TO", "EXTENDS", "CONTRADICTS"]


def _node_or_404(conn, node: str, expected: Optional[str] = None) -> str:
    try:
        node_type, _ = split_node_id(node)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if expected and node_type != expected:
        raise HTTPException(422, f"expected a {expected} node id, got {node_type}")
    if not conn.execute("SELECT 1 FROM graph_nodes WHERE id = ?", (node,)).fetchone():
        raise HTTPException(404, f"node {node} not found")
    return node


@router.get("/schema")
def graph_schema():
    with get_db() as conn:
        rules = [dict(r) for r in conn.execute("SELECT * FROM edge_type_rules ORDER BY edge_type")]
    return {"node_types": list(NODE_TYPES), "edge_types": list(EDGE_TYPES), "edge_rules": rules}


@router.get("/stats")
def graph_stats(top: int = Query(10, ge=1, le=50)):
    with get_db() as conn:
        return queries.stats(conn, top=top)


@router.get("/search")
def search_nodes(q: str = Query(min_length=1, max_length=200), types: list[NodeType] = Query(default=[]),
                 limit: int = Query(20, ge=1, le=100)):
    with get_db() as conn:
        return {"results": queries.search_nodes(conn, q.strip(), node_types=list(types) or None, limit=limit)}


@router.get("/nodes/{node_id}")
def node_details(node_id: str):
    with get_db() as conn:
        _node_or_404(conn, node_id)
        return queries.node_details(conn, node_id)


@router.get("/nodes/{node_id}/edges")
def node_edges(node_id: str, direction: Literal["in", "out", "both"] = "both",
               types: list[EdgeType] = Query(default=[]), limit: int = Query(50, ge=1, le=200),
               offset: int = Query(0, ge=0)):
    with get_db() as conn:
        _node_or_404(conn, node_id)
        return queries.node_edges(conn, node_id, direction=direction, edge_types=list(types) or None,
                                  limit=limit, offset=offset)


@router.get("/neighborhood")
def neighborhood(seed: list[str] = Query(min_length=1, max_length=20), depth: int = Query(1, ge=0, le=3),
                 edge_types: list[EdgeType] = Query(default=[]), node_types: list[NodeType] = Query(default=[]),
                 limit: int = Query(150, ge=1, le=400)):
    with get_db() as conn:
        for s in seed:
            _node_or_404(conn, s)
        return queries.neighborhood(conn, seed, depth=depth, edge_types=list(edge_types) or None,
                                    node_types=list(node_types) or None, limit=limit)


@router.get("/overview")
def overview(limit: int = Query(120, ge=1, le=400)):
    """A starting view: the best-connected papers and their immediate neighbours."""
    with get_db() as conn:
        seeds = [r[0] for r in conn.execute(
            """SELECT n.id FROM graph_nodes n JOIN graph_edges e ON e.src_id = n.id OR e.dst_id = n.id
               WHERE n.node_type = 'paper' GROUP BY n.id ORDER BY COUNT(*) DESC, n.id LIMIT 8""")]
        if not seeds:
            return {"nodes": [], "edges": [], "truncated": False}
        return queries.neighborhood(conn, seeds, depth=1, limit=limit)


@router.get("/papers/{node_id}/citations")
def paper_citations(node_id: str, direction: Literal["references", "cited_by", "both"] = "both",
                    depth: int = Query(1, ge=1, le=2), limit: int = Query(200, ge=1, le=400)):
    with get_db() as conn:
        _node_or_404(conn, node_id, "paper")
        return queries.citations(conn, node_id, direction=direction, depth=depth, limit=limit)


@router.get("/papers/{node_id}/related")
def related(node_id: str, limit: int = Query(20, ge=1, le=100)):
    with get_db() as conn:
        _node_or_404(conn, node_id, "paper")
        return {"paper": node_id, "method": "computed from shared graph neighbours; not stored as RELATED_TO",
                "results": queries.related_papers(conn, node_id, limit=limit)}


@router.get("/authors/{node_id}/network")
def author_network(node_id: str, limit: int = Query(100, ge=1, le=400)):
    with get_db() as conn:
        _node_or_404(conn, node_id, "author")
        return queries.author_network(conn, node_id, limit=limit)


@router.get("/concepts/{node_id}")
def concept(node_id: str, limit: int = Query(50, ge=1, le=200)):
    with get_db() as conn:
        _node_or_404(conn, node_id, "concept")
        return queries.concept_overview(conn, node_id, limit=limit)


@router.get("/connection")
def connection(source: str, target: str, max_depth: int = Query(4, ge=1, le=4),
               edge_types: list[EdgeType] = Query(default=[])):
    with get_db() as conn:
        _node_or_404(conn, source)
        _node_or_404(conn, target)
        if source == target:
            raise HTTPException(422, "source and target must differ")
        return queries.connection(conn, source, target, max_depth=max_depth, edge_types=list(edge_types) or None)


@router.get("/identity-candidates")
def identity_candidates(kind: Literal["papers", "authors"] = "papers", limit: int = Query(50, ge=1, le=200)):
    with get_db() as conn:
        if kind == "papers":
            rows = conn.execute(
                """SELECT 'paper:' || paper_id_a AS a, 'paper:' || paper_id_b AS b, reason, status, created_at
                   FROM paper_identity_candidates WHERE status = 'unreviewed' ORDER BY created_at, a LIMIT ?""", (limit,))
        else:
            rows = conn.execute(
                """SELECT 'author:' || author_id_a AS a, 'author:' || author_id_b AS b, reason, status, created_at
                   FROM author_identity_candidates WHERE status = 'unreviewed' ORDER BY created_at, a LIMIT ?""", (limit,))
        pairs = [dict(r) for r in rows]
        nodes = {n["id"]: n for n in queries.nodes_by_id(conn, list({x for p in pairs for x in (p["a"], p["b"])}))}
    return {"kind": kind, "note": "Candidates are never merged automatically.",
            "candidates": [{**p, "a": nodes.get(p["a"]), "b": nodes.get(p["b"])} for p in pairs]}


class IngestSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=400)
    source: Literal["all", "arxiv", "europe-pmc", "crossref"] = "all"
    limit: int = Field(default=15, ge=1, le=40)
    detect_mentions: bool = True


@router.post("/ingest/search")
async def ingest_search(body: IngestSearchRequest):
    papers, failures = await sources.fetch_candidates(body.query.strip(), body.source, body.limit)
    if not papers:
        raise HTTPException(502, {"message": "No source returned results; nothing was ingested.",
                                  "source_failures": failures})
    results, errors = [], []
    with get_db() as conn:
        builder = GraphBuilder(conn)
        for paper in papers:
            try:
                results.append(builder.ingest(adapters.paper_to_record(paper, detect_mentions=body.detect_mentions)))
            except ValueError as exc:
                errors.append({"record": paper.id, "error": str(exc)})
    return _ingest_summary(results, errors, failures)


class IngestRecordsRequest(BaseModel):
    records: list[PaperRecord] = Field(min_length=1, max_length=200)


@router.post("/ingest/records")
def ingest_records(body: IngestRecordsRequest):
    results, errors = [], []
    with get_db() as conn:
        builder = GraphBuilder(conn)
        for i, record in enumerate(body.records):
            try:
                results.append(builder.ingest(record))
            except ValueError as exc:
                errors.append({"record": record.source_record_id or i, "error": str(exc)})
    return _ingest_summary(results, errors, [])


def _ingest_summary(results, errors, failures) -> dict:
    return {
        "papers_ingested": len(results),
        "papers_created": sum(r.paper_created for r in results),
        "papers_matched_existing": sum(not r.paper_created for r in results),
        "edges_created": sum(r.edges_created for r in results),
        "edges_confirmed": sum(r.edges_confirmed for r in results),
        "paper_ids": [f"paper:{r.paper_id}" for r in results],
        "results": [r.as_dict() for r in results],
        "errors": errors,
        "source_failures": failures,
    }


@router.post("/papers/{node_id}/citations/fetch")
async def fetch_citations(node_id: str):
    """Fetch reference and citing-paper lists from Crossref and Europe PMC, then add CITES edges."""
    with get_db() as conn:
        _node_or_404(conn, node_id, "paper")
        paper_id = node_id.split(":", 1)[1]
        ids = {r[0]: r[1] for r in conn.execute(
            "SELECT scheme, value FROM paper_identifiers WHERE paper_id = ?", (paper_id,))}
    providers: list[dict] = []
    refs_by_source: list[tuple[str, list]] = []
    citing_by_source: list[tuple[str, list]] = []
    async with httpx.AsyncClient(timeout=20, headers={"User-Agent": adapters.USER_AGENT}, follow_redirects=True) as client:
        epmc = None
        if ids.get("europe_pmc"):
            epmc = tuple(ids["europe_pmc"].split(":", 1))
        elif ids.get("pmid"):
            epmc = ("MED", ids["pmid"])
        elif ids.get("pmcid"):
            epmc = ("PMC", ids["pmcid"])
        if epmc:
            try:
                refs, cites = await adapters.europe_pmc_links(epmc[0], epmc[1], client)
                refs_by_source.append(("Europe PMC", refs))
                citing_by_source.append(("Europe PMC", cites))
                providers.append({"provider": "Europe PMC", "status": "ok", "references": len(refs), "citing": len(cites)})
            except (httpx.HTTPError, ValueError) as exc:
                providers.append({"provider": "Europe PMC", "status": "unavailable", "error": type(exc).__name__})
        else:
            providers.append({"provider": "Europe PMC", "status": "not_applicable",
                              "reason": "paper has no PMID, PMCID or Europe PMC identifier"})
        if ids.get("doi"):
            try:
                refs = await adapters.crossref_references(ids["doi"], client)
                refs_by_source.append(("Crossref", refs))
                providers.append({"provider": "Crossref", "status": "ok", "references": len(refs),
                                  "note": None if refs else "no open reference list deposited for this DOI"})
            except (httpx.HTTPError, ValueError) as exc:
                providers.append({"provider": "Crossref", "status": "unavailable", "error": type(exc).__name__})
        else:
            providers.append({"provider": "Crossref", "status": "not_applicable", "reason": "paper has no DOI"})
    linked = skipped = created = 0
    with get_db() as conn:
        builder = GraphBuilder(conn)
        for source, refs in refs_by_source:
            row = conn.execute("SELECT title FROM papers WHERE id = ?", (paper_id,)).fetchone()
            record = PaperRecord(source=source, source_record_id=f"references:{paper_id}",
                                 title=row[0] if row else None, references=refs,
                                 identifiers={"doi": ids["doi"]} if ids.get("doi") else
                                 {k: v for k, v in ids.items() if k in ("pmid", "pmcid", "arxiv", "europe_pmc")})
            result = builder.ingest(record)
            linked += result.references_linked
            skipped += result.references_skipped
            created += result.edges_created
        for source, citing in citing_by_source:
            result = builder.add_citing_papers(paper_id, citing, source=source)
            linked += result.references_linked
            skipped += result.references_skipped
            created += result.edges_created
    return {"paper": node_id, "providers": providers, "links_recorded": linked, "new_edges": created,
            "skipped_without_identifier": skipped,
            "note": "arXiv offers no citation API; arXiv-only papers get links only when another source knows them."}
