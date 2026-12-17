"""Adaptive retrieval HTTP API (mounted at /api/adaptive).

Existing endpoints (/api/search, /api/similar, /api/lab, /api/graph/*) are untouched.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .. import sources
from ..database import get_db, get_db_path
from ..metrics import record
from ..retrieval import make_evidence
from .dense import EmbeddingCache, load_encoder
from .expansion import ExpandedQuery, ExpansionConfig, expand
from .pipeline import RankedResult, RetrievalEngine, StageTrace
from .rerank import load_reranker
from .router import Strategy, select_strategy
from .service import local_documents, merge_corpus, paper_to_document
from .understanding import QueryInterpretation, interpret

log = logging.getLogger("neurir.adaptive")
router = APIRouter(prefix="/api/adaptive", tags=["adaptive retrieval"])
Source = Literal["all", "arxiv", "europe-pmc", "crossref"]


class InterpretResponse(BaseModel):
    interpretation: QueryInterpretation
    strategy: Strategy
    expansion: ExpandedQuery


class ResultPaper(BaseModel):
    id: str
    title: str
    abstract: str = ""
    authors: list[str] = Field(default_factory=list)
    year: Optional[int] = None
    venue: str = ""
    source: str
    url: Optional[str] = None
    doi: Optional[str] = None
    origin: str
    graph_node: Optional[str] = None
    evidence: str = ""


class AdaptiveResult(BaseModel):
    paper: ResultPaper
    retrieval: RankedResult


class AdaptiveSearchResponse(BaseModel):
    query: str
    interpretation: QueryInterpretation
    strategy: Strategy
    expansion: ExpandedQuery
    results: list[AdaptiveResult]
    stages: list[StageTrace]
    fallbacks: list[str]
    models: dict
    corpus: dict
    source_failures: list[str]
    timings_ms: dict[str, float]
    elapsed_ms: float
    scoring_note: str


@router.get("/interpret", response_model=InterpretResponse)
def interpret_query(q: str = Query(min_length=1, max_length=400), graph: bool = True):
    """Interpretation, the strategy the router would pick, and the expansion: no retrieval."""
    interp = interpret(q)
    strategy = select_strategy(interp, graph_enabled=graph)
    with get_db() as conn:
        expanded = expand(interp, config=ExpansionConfig(enabled_kinds=strategy.expansion_kinds),
                          graph_conn=conn if graph else None) if strategy.expansion else expand(
            interp, config=ExpansionConfig(enabled_kinds=[]))
    return InterpretResponse(interpretation=interp, strategy=strategy, expansion=expanded)


@router.get("/status")
def status(load: bool = Query(False, description="Load the models now (can take several seconds on first use)")):
    out = {"dense": None, "cross_encoder": None}
    if load:
        out["dense"] = load_encoder()[1].as_dict()
        out["cross_encoder"] = load_reranker()[1].as_dict()
    with get_db() as conn:
        rows = conn.execute("SELECT model_id, COUNT(*), MAX(dimension) FROM embedding_cache GROUP BY model_id").fetchall()
        papers = conn.execute("SELECT COUNT(*) FROM papers WHERE record_status = 'complete'").fetchone()[0]
    out["embedding_cache"] = [{"model_id": r[0], "vectors": r[1], "dimension": r[2]} for r in rows]
    out["local_graph_papers"] = papers
    out["note"] = "Models load on the first adaptive search; pass load=true to load them now."
    return out


def _result_paper(doc) -> ResultPaper:
    p = doc.payload
    if hasattr(p, "model_dump"):  # live provider record
        return ResultPaper(id=p.id, title=p.title, abstract=p.abstract, authors=p.authors, year=p.year, venue=p.venue,
                           source=p.source, url=p.url, doi=p.doi, origin=doc.origin, graph_node=doc.graph_node)
    return ResultPaper(id=doc.id, title=doc.title, abstract=doc.abstract, authors=doc.authors[:12], year=doc.year,
                       source=(p or {}).get("source", "knowledge graph"), url=None, doi=doc.identifiers.get("doi"),
                       origin=doc.origin, graph_node=doc.graph_node)


@router.get("/search", response_model=AdaptiveSearchResponse)
async def adaptive_search(
    q: str = Query(min_length=2, max_length=400),
    source: Source = "all",
    limit: int = Query(20, ge=1, le=50),
    year_from: Optional[int] = Query(None, ge=1900, le=2100),
    year_to: Optional[int] = Query(None, ge=1900, le=2100),
    include_local: bool = Query(True, description="Also search papers stored in the knowledge graph"),
    graph: bool = Query(True, description="Use knowledge-graph signals"),
    rerank: Optional[bool] = Query(None, description="Override the strategy's reranking decision"),
    mode: Literal["adaptive", "sparse", "dense", "hybrid", "hybrid_rerank"] = "adaptive",
):
    if year_from and year_to and year_from > year_to:
        raise HTTPException(422, "year_from must not be after year_to")
    started = time.perf_counter()
    query = " ".join(q.split())
    interp = interpret(query)
    if year_from is not None or year_to is not None:  # explicit filters override the parsed constraint
        from .understanding import TemporalConstraint
        interp.temporal = TemporalConstraint(year_from=year_from, year_to=year_to, expression="request parameters")

    provider_query = interp.retrieval_text if len(interp.retrieval_text) >= 2 else query
    if interp.authors:
        provider_query = (provider_query + " " + " ".join(interp.authors)).strip()
    queries = [provider_query] + [t for t in interp.comparison_targets[:2] if len(t) >= 2]
    t_fetch = time.perf_counter()
    fetches = [sources.fetch_candidates(qq, source, 30 if i == 0 else 15) for i, qq in enumerate(queries)]
    if interp.identifiers:  # a DOI / PMID / arXiv ID: fetch that record directly as well
        fetches.append(sources.fetch_by_identifiers(interp.identifiers))
    batches = await asyncio.gather(*fetches)
    fetch_ms = round((time.perf_counter() - t_fetch) * 1000, 2)
    papers, failures = [], []
    for found, failed in batches:
        papers.extend(found)
        failures.extend(f for f in failed if f not in failures)
    for f in failures:
        log.warning("Source failed: %s", f)

    def work():
        with get_db() as conn:
            local = local_documents(conn, db_key=get_db_path()) if include_local else []
            if source != "all":  # the source filter applies to stored papers too
                local = [d for d in local if (d.payload or {}).get("source") == sources.SOURCE_LABELS[source]]
            documents, corpus_stats = merge_corpus([paper_to_document(p) for p in papers], local)
            if not documents:
                return None, corpus_stats
            encoder, enc_status = load_encoder() if mode != "sparse" else (None, None)
            # The cross-encoder is loaded only when this request can rerank: no adaptive strategy reranks
            # by default since Phase 3.1, so loading it otherwise costs seconds and memory for nothing.
            wants_rerank = mode == "hybrid_rerank" or (mode == "adaptive" and rerank is True)
            reranker, rr_status = load_reranker() if wants_rerank else (None, None)
            engine = RetrievalEngine(documents, encoder=encoder, encoder_status=enc_status, reranker=reranker,
                                     reranker_status=rr_status, graph_conn=conn if graph else None,
                                     embedding_cache=EmbeddingCache(conn))
            run = engine.run(query, mode=mode, graph=graph, limit=limit, rerank=rerank, interpretation=interp)
            corpus_stats["embedding_cache"] = {"hits": engine.cache.hits, "misses": engine.cache.misses}
            corpus_stats["index_ms"] = engine.index_ms
            return (run, engine), corpus_stats

    outcome, corpus_stats = await asyncio.to_thread(work)
    if outcome is None:
        if failures:  # nothing to rank because sources failed: an upstream error
            raise HTTPException(502, "No results: " + "; ".join(failures) + ", and the knowledge graph has no stored papers.")
        raise HTTPException(404, "No papers matched this query in the live sources or the local knowledge graph.")
    run, engine = outcome
    by_id = {d.id: d for d in engine.documents}
    results = []
    for r in run.results:
        paper = _result_paper(by_id[r.doc_id])
        paper.evidence = make_evidence(paper.abstract, run.expansion.original_text)
        results.append(AdaptiveResult(paper=paper, retrieval=r))
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    record(elapsed)
    corpus_stats["provider_queries"] = queries
    return AdaptiveSearchResponse(
        query=query, interpretation=run.interpretation, strategy=run.strategy, expansion=run.expansion, results=results,
        stages=[StageTrace(name="provider_fetch", executed=True, candidates=len(papers), ms=fetch_ms,
                           detail={"queries": queries, "failures": failures})] + run.stages,
        fallbacks=run.fallbacks + [f"source_unavailable:{f}" for f in failures], models=run.models,
        corpus=corpus_stats, source_failures=failures, timings_ms={"provider_fetch": fetch_ms, **run.timings_ms},
        elapsed_ms=elapsed, scoring_note=run.scoring_note)
