"""The adaptive retrieval engine: one code path for every configuration.

``RetrievalEngine`` holds a corpus (a list of ``Document``), its BM25F index and,
lazily, its dense index. ``run`` executes a plan, either chosen by the adaptive
router or a fixed baseline mode (``sparse``, ``dense``, ``hybrid``,
``hybrid_rerank``). It returns ranked results with every stage's rank and score
and a trace of what ran, what was skipped and why. Benchmarks and the API use
the same engine, so the benchmark measures the code that serves users.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .ann import HnswIndex, ann_available
from .dense import DenseIndex, EmbeddingCache, Encoder, EncoderStatus, embed_documents
from .documents import Document
from .expansion import ExpandedQuery, ExpansionConfig, expand
from .fusion import RRF_K, minmax_combsum, weighted_rrf
from .graph_signals import GraphSignalProvider
from .rerank import CrossEncoderReranker, RerankerStatus
from .router import Strategy, select_strategy
from .sparse import BM25FIndex, DEFAULT_FIELD_WEIGHTS
from .text import analyze, content_words, fold
from .understanding import QueryInterpretation, interpret

ANN_MIN_DOCS = 50_000  # "auto" switches to HNSW from this corpus size (see PHASE_3_1_COMPLETION.md)
Mode = Literal["adaptive", "sparse", "dense", "hybrid", "hybrid_rerank"]

def _z(xs: list[float]) -> list[float]:
    n = len(xs)
    mu = sum(xs) / n
    sd = (sum((x - mu) ** 2 for x in xs) / n) ** 0.5 or 1.0
    return [(x - mu) / sd for x in xs]


FIXED_STRATEGIES: dict[str, dict] = {
    "sparse": dict(weights={"sparse": 1.0}, rerank=False, expansion=False),
    "dense": dict(weights={"dense": 1.0}, rerank=False, expansion=False),
    "hybrid": dict(weights={"sparse": 1.0, "dense": 1.0}, rerank=False, expansion=False),
    "hybrid_rerank": dict(weights={"sparse": 1.0, "dense": 1.0}, rerank=True, expansion=False),
}


class StageTrace(BaseModel):
    name: str
    executed: bool
    reason: Optional[str] = None
    candidates: int = 0
    ms: float = 0.0
    detail: dict = Field(default_factory=dict)


class ListEvidence(BaseModel):
    rank: Optional[int] = Field(None, description="Rank among all documents (None = no match)")
    score: Optional[float] = None
    in_candidates: bool = Field(False, description="Within the stage's candidate depth, so it entered fusion")


class RankedResult(BaseModel):
    doc_id: str
    rank: int
    score: float
    score_type: Literal["cross_encoder_logit", "interpolated", "rrf", "combsum_minmax"]
    rrf_score: float
    sparse: Optional[ListEvidence] = None
    sparse_matches: dict[str, list[str]] = Field(default_factory=dict)
    dense: Optional[ListEvidence] = None
    identifier_match: bool = False
    graph: Optional[ListEvidence] = None
    graph_reasons: list[dict] = Field(default_factory=list)
    rerank_score: Optional[float] = None
    rank_before_rerank: Optional[int] = None
    retrieved_by: list[str] = Field(default_factory=list)
    graph_only: bool = False
    rrf_contributions: dict[str, dict] = Field(default_factory=dict)
    explanation: list[str] = Field(default_factory=list)
    missing_metadata: list[str] = Field(default_factory=list)


class RetrievalRun(BaseModel):
    query: str
    mode: Mode
    interpretation: QueryInterpretation
    strategy: Strategy
    expansion: ExpandedQuery
    results: list[RankedResult]
    stages: list[StageTrace]
    fallbacks: list[str] = Field(default_factory=list)
    models: dict = Field(default_factory=dict)
    corpus_size: int
    timings_ms: dict[str, float]
    rrf_k: int = RRF_K
    scoring_note: str = ("Final order: cross-encoder logits for the reranked top-N, then RRF order. RRF fuses ranks "
                         "only (Σ w/(k+rank)); BM25F scores, cosine similarities and graph scores are shown for "
                         "explanation and are not comparable with each other or calibrated probabilities.")


class _LazyScores:
    """Cosine scores from an ANN search, with exact scores computed on demand for other documents."""

    def __init__(self, known: dict[int, float], index: DenseIndex, qvec):
        self.known, self.index, self.qvec = dict(known), index, qvec

    def __getitem__(self, i: int) -> float:
        if i not in self.known:
            self.known[i] = self.index.score_one(i, self.qvec)
        return self.known[i]

    def __bool__(self) -> bool:
        return True


def title_key(text: Optional[str]) -> Optional[str]:
    """Normalised title for exact lookup; None for titles too short to identify a paper (< 4 words)."""
    words = re.findall(r"[a-z0-9]+", fold(text or ""))
    return " ".join(words) if len(words) >= 4 else None


def _name_tokens(name: str) -> list[str]:
    return re.findall(r"[a-z]+", fold(name or ""))


def author_keys(name: str) -> Optional[tuple[str, Optional[str]]]:
    """(surname, first initial or None) of a person name such as "R. Jaenisch", "Geoffrey Hinton" or "Kazi"."""
    toks = _name_tokens(name)
    if not toks or len(toks[-1]) < 2:
        return None
    return toks[-1], (toks[0][0] if len(toks) > 1 else None)


class RetrievalEngine:
    def __init__(self, documents: list[Document], *, encoder: Optional[Encoder] = None,
                 encoder_status: Optional[EncoderStatus] = None, reranker: Optional[CrossEncoderReranker] = None,
                 reranker_status: Optional[RerankerStatus] = None, graph_conn: Optional[sqlite3.Connection] = None,
                 embedding_cache: Optional[EmbeddingCache] = None, field_weights: Optional[dict[str, float]] = None,
                 dense_index_kind: Optional[str] = None, ann_dir: Optional[str] = None):
        self.documents = documents
        self.encoder, self.encoder_status = encoder, encoder_status or EncoderStatus(encoder is not None, "active" if encoder else "not_configured")
        self.reranker, self.reranker_status = reranker, reranker_status or RerankerStatus(reranker is not None, "active" if reranker else "not_configured")
        self.graph_conn = graph_conn
        self.cache = embedding_cache or EmbeddingCache(None)
        started = time.perf_counter()
        self.sparse = BM25FIndex(documents, field_weights=field_weights or DEFAULT_FIELD_WEIGHTS)
        self.index_ms = {"sparse_index": round((time.perf_counter() - started) * 1000, 2)}
        self._dense: Optional[DenseIndex] = None
        self._graph: Optional[GraphSignalProvider] = None
        self.by_node = {d.graph_node: i for i, d in enumerate(documents) if d.graph_node}
        # Dense index kind: "exact" (default), "hnsw" (FAISS, if installed) or "auto" (HNSW from ANN_MIN_DOCS up).
        self.dense_index_kind = (dense_index_kind or os.getenv("NEURIR_DENSE_INDEX", "exact")).lower()
        self.ann_dir = ann_dir
        self.ann: Optional[HnswIndex] = None
        self.ann_status = "not_requested" if self.dense_index_kind == "exact" else "pending"
        self.pos_by_id = {d.id: i for i, d in enumerate(documents)}
        self.by_title: dict[str, list[int]] = {}
        self.by_surname: dict[str, list[tuple[Optional[str], int]]] = {}
        for i, d in enumerate(documents):
            k = title_key(d.title)
            if k:
                self.by_title.setdefault(k, []).append(i)
            for a in d.authors or []:
                ak = author_keys(a)
                if ak:
                    self.by_surname.setdefault(ak[0], []).append((ak[1], i))

    def author_hits(self, names: list[str]) -> list[int]:
        """Documents whose author list has the surname (and, when given, a matching first initial).
        Ordered by number of requested authors matched, then most recent year, then corpus order."""
        count: dict[int, int] = {}
        for n in names:
            ak = author_keys(n)
            if not ak:
                continue
            for initial, i in self.by_surname.get(ak[0], []):
                if ak[1] is None or initial == ak[1]:
                    count[i] = count.get(i, 0) + 1
        return sorted(count, key=lambda i: (-count[i], -(self.documents[i].year or 0), i))

    # -- lazily built components -------------------------------------------------
    def dense_index(self) -> Optional[DenseIndex]:
        if self.encoder is None:
            return None
        if self._dense is None:
            started = time.perf_counter()
            vectors = embed_documents(self.encoder, [d.dense_text() for d in self.documents], self.cache)
            self._dense = DenseIndex(vectors)
            self.index_ms["dense_index"] = round((time.perf_counter() - started) * 1000, 2)
            self._maybe_ann(vectors)
        return self._dense

    def _maybe_ann(self, vectors) -> None:
        kind = self.dense_index_kind
        if kind == "exact":
            return
        if kind == "auto" and len(self.documents) < ANN_MIN_DOCS:
            self.ann_status = f"exact_below_{ANN_MIN_DOCS}_documents"
            return
        ok, why = ann_available()
        if not ok:
            self.ann_status = why
            return
        model_id = self.encoder_status.model_id or "unknown"
        ids = [d.id for d in self.documents]
        started = time.perf_counter()
        if self.ann_dir:
            self.ann, why = HnswIndex.load(self.ann_dir, model_id=model_id, doc_ids=ids)
            if self.ann is not None:
                self.ann_status = "hnsw_loaded"
                self.index_ms["ann_load"] = round((time.perf_counter() - started) * 1000, 2)
                return
        try:
            self.ann = HnswIndex.build(vectors, ids, model_id=model_id)
        except Exception as exc:  # never let an index failure break retrieval
            self.ann, self.ann_status = None, f"ann_build_failed:{type(exc).__name__}"
            return
        self.index_ms["ann_build"] = round((time.perf_counter() - started) * 1000, 2)
        self.ann_status = "hnsw_built" + (f" (rebuilt: {why})" if self.ann_dir else "")
        if self.ann_dir:
            self.ann.save(self.ann_dir)

    def graph_provider(self) -> Optional[GraphSignalProvider]:
        if self.graph_conn is None:
            return None
        if self._graph is None:
            self._graph = GraphSignalProvider(self.graph_conn)
        return self._graph

    # -- main entry point ---------------------------------------------------------------
    def run(self, query: str, *, mode: Mode = "adaptive", graph: bool = True, limit: int = 20,
            rerank: Optional[bool] = None, rerank_depth: Optional[int] = None,
            rerank_method: Optional[str] = None, rerank_alpha: Optional[float] = None, fusion: Optional[str] = None,
            interpretation: Optional[QueryInterpretation] = None, reference_year: Optional[int] = None,
            apply_temporal_filter: bool = True) -> RetrievalRun:
        t_start = time.perf_counter()
        timings: dict[str, float] = {}
        stages: list[StageTrace] = []
        fallbacks: list[str] = []

        def clock(name: str, since: float) -> float:
            ms = round((time.perf_counter() - since) * 1000, 3)
            timings[name] = ms
            return ms

        t = time.perf_counter()
        interp = interpretation or interpret(query, reference_year=reference_year)
        stages.append(StageTrace(name="query_understanding", executed=True, ms=clock("understanding", t),
                                 detail={"intent": interp.intent, "rules": interp.rules_fired}))

        graph_ok = graph and self.graph_conn is not None
        if graph and self.graph_conn is None and mode == "adaptive":
            fallbacks.append("graph_requested_but_no_graph_available")
        # Exact title lookup: a query that equals a stored title (case, punctuation and quotes ignored) is a
        # known-item request whatever its wording looks like. This is a lookup, not a guess.
        qkey = title_key(query) if mode == "adaptive" and not interp.identifiers else None
        title_hits = self.by_title.get(qkey, []) if qkey else []
        if title_hits:
            update = {"rules_fired": interp.rules_fired + ["known_item:exact_title_match"]}
            if interp.intent != "known_item":
                update.update(intent="known_item", secondary_intents=[interp.intent] + interp.secondary_intents)
            interp = interp.model_copy(update=update)
        if mode == "adaptive":
            strategy = select_strategy(interp, graph_enabled=graph_ok)
            if title_hits:
                strategy.weights["title_match"] = 2.0
                strategy.rule = "query equals a stored paper title"
            author_matches = self.author_hits(interp.authors) if interp.authors else []
            if author_matches:
                strategy.weights["author_match"] = 2.0
        else:
            author_matches = []
        if mode != "adaptive":
            strategy = Strategy(name=f"fixed:{mode}", rule="baseline mode requested", description=f"Fixed {mode} baseline.",
                                **FIXED_STRATEGIES[mode])
        if rerank is not None:
            strategy.rerank = rerank
        if rerank_depth is not None:
            strategy.rerank_depth = rerank_depth
        if rerank_method is not None:
            strategy.rerank_method = rerank_method
        if rerank_alpha is not None:
            strategy.rerank_alpha = rerank_alpha
        if fusion is not None:
            strategy.fusion = fusion
        if not apply_temporal_filter:
            strategy.year_from = strategy.year_to = None
        text_for_terms = interp.retrieval_text if mode == "adaptive" else query

        # Expansion -------------------------------------------------------------------
        t = time.perf_counter()
        if strategy.expansion:
            expanded = expand(interp, config=ExpansionConfig(enabled_kinds=strategy.expansion_kinds),
                              graph_conn=self.graph_conn if graph_ok else None)
        else:
            terms = list(dict.fromkeys(analyze(text_for_terms)))
            expanded = ExpandedQuery(original_text=text_for_terms, original_terms=terms,
                                     display_terms=list(dict.fromkeys(content_words(text_for_terms))),
                                     weighted_terms={x: 1.0 for x in terms}, dense_text=text_for_terms, expansion_mass=0.0)
        stages.append(StageTrace(name="expansion", executed=strategy.expansion, ms=clock("expansion", t),
                                 reason=None if strategy.expansion else "disabled by strategy",
                                 candidates=len(expanded.expansions),
                                 detail={"rejected": len(expanded.rejected), "mass": expanded.expansion_mass}))

        # Temporal filter -------------------------------------------------------------------
        allowed: Optional[set[int]] = None
        if strategy.year_from is not None or strategy.year_to is not None:
            lo, hi = strategy.year_from or -10**9, strategy.year_to or 10**9
            allowed = {i for i, d in enumerate(self.documents) if d.year is not None and lo <= d.year <= hi}
            unknown = sum(1 for d in self.documents if d.year is None)
            if not allowed:
                fallbacks.append(f"temporal_filter_{strategy.year_from}-{strategy.year_to}_matched_nothing_filter_dropped")
                allowed = None
            stages.append(StageTrace(name="temporal_filter", executed=allowed is not None,
                                     candidates=len(allowed) if allowed is not None else len(self.documents),
                                     detail={"year_from": strategy.year_from, "year_to": strategy.year_to,
                                             "excluded_unknown_year": unknown if allowed is not None else 0}))

        depth = strategy.candidate_depth
        rankings: dict[str, list[tuple[str, float]]] = {}
        weights = dict(strategy.weights)
        key = lambda i: str(i)  # fusion keys are document positions

        # Identifier lookup ---------------------------------------------------------------
        id_hits: set[int] = set()
        if strategy.identifier_lookup:
            t = time.perf_counter()
            wanted = {(k, v.lower()) for k, v in interp.identifiers.items()}
            id_hits = {i for i, d in enumerate(self.documents)
                       if any((k, str(v).lower()) in wanted for k, v in d.identifiers.items())}
            rankings["identifier"] = [(key(i), 1.0) for i in sorted(id_hits)]
            stages.append(StageTrace(name="identifier_lookup", executed=True, candidates=len(id_hits),
                                     ms=clock("identifier", t), detail={"identifiers": interp.identifiers}))

        if title_hits:
            rankings["title_match"] = [(key(i), 1.0) for i in title_hits if allowed is None or i in allowed]
            stages.append(StageTrace(name="title_match", executed=True, candidates=len(rankings["title_match"]),
                                     detail={"documents": [self.documents[i].id for i in title_hits]}))
        if author_matches:
            rankings["author_match"] = [(key(i), 1.0) for i in author_matches[:depth] if allowed is None or i in allowed]
            stages.append(StageTrace(name="author_match", executed=True, candidates=len(rankings["author_match"]),
                                     detail={"authors": interp.authors}))

        # Sparse ------------------------------------------------------------------------------
        sparse_all: dict[int, object] = {}
        sparse_rank: dict[int, int] = {}
        if weights.get("sparse", 0) > 0:
            t = time.perf_counter()
            hits = self.sparse.score_terms(expanded.weighted_terms, restrict=allowed)
            ordered = sorted(hits.values(), key=lambda h: (-h.score, h.index))
            sparse_all = {h.index: h for h in ordered}
            sparse_rank = {h.index: r for r, h in enumerate(ordered, 1)}
            rankings["sparse"] = [(key(h.index), round(h.score, 6)) for h in ordered[:depth]]
            for n, sub in enumerate(strategy.subqueries, 1):
                sub_terms = {x: 1.0 for x in analyze(sub)}
                if sub_terms:
                    sub_hits = self.sparse.search(sub_terms, depth // 2, restrict=allowed)
                    rankings[f"sparse_side_{n}"] = [(key(h.index), round(h.score, 6)) for h in sub_hits]
                    weights[f"sparse_side_{n}"] = 0.5 * weights["sparse"]
            stages.append(StageTrace(name="sparse_bm25f", executed=True, candidates=len(rankings["sparse"]),
                                     ms=clock("sparse", t), detail={"matched_documents": len(hits),
                                                                    "query_terms": len(expanded.weighted_terms),
                                                                    "subqueries": len(strategy.subqueries)}))
        # Dense ----------------------------------------------------------------------------------
        dense_scores: Optional[list[float]] = None
        dense_rank: dict[int, int] = {}
        if weights.get("dense", 0) > 0:
            t = time.perf_counter()
            index = self.dense_index()
            if index is None:
                fallbacks.append(f"dense_unavailable:{self.encoder_status.status}")
                weights.pop("dense")
                stages.append(StageTrace(name="dense_biencoder", executed=False, reason=self.encoder_status.status))
                if not any(w > 0 for n, w in weights.items() if n != "graph"):
                    weights["sparse"] = 1.0  # e.g. a dense-only plan falls back to sparse
                    fallbacks.append("dense_only_plan_fell_back_to_sparse")
                    hits = self.sparse.score_terms(expanded.weighted_terms, restrict=allowed)
                    ordered = sorted(hits.values(), key=lambda h: (-h.score, h.index))
                    sparse_all = {h.index: h for h in ordered}
                    sparse_rank = {h.index: r for r, h in enumerate(ordered, 1)}
                    rankings["sparse"] = [(key(h.index), round(h.score, 6)) for h in ordered[:depth]]
            else:
                qvec = self.encoder.encode([expanded.dense_text], kind="query")[0]
                if self.ann is not None and allowed is None:
                    # Approximate search: ranks are known for the returned top-k only; any other
                    # document's cosine is computed exactly from its stored vector when it is shown.
                    hits = [(self.pos_by_id[d], s) for d, s in self.ann.search(qvec, depth)]
                    exact = {i: s for i, s in hits}
                    dense_scores = _LazyScores(exact, index, qvec)
                    ordered_idx = [i for i, _ in hits]
                    index_used = "hnsw"
                else:
                    if self.dense_index_kind != "exact" and self.ann is None:
                        fallbacks.append(f"ann_unavailable_used_exact:{self.ann_status}")
                    dense_scores = index.scores(qvec)
                    candidates = range(len(dense_scores)) if allowed is None else sorted(allowed)
                    ordered_idx = sorted(candidates, key=lambda i: (-dense_scores[i], i))
                    index_used = "exact"
                dense_rank = {i: r for r, i in enumerate(ordered_idx, 1)}
                rankings["dense"] = [(key(i), round(dense_scores[i], 6)) for i in ordered_idx[:depth]]
                stages.append(StageTrace(name="dense_biencoder", executed=True, candidates=len(rankings["dense"]),
                                         ms=clock("dense", t), detail={"model": self.encoder_status.model_id,
                                                                       "dimension": self.encoder_status.dimension,
                                                                       "index": index_used, "index_status": self.ann_status,
                                                                       "encoded_text": expanded.dense_text}))
        # Graph signals ---------------------------------------------------------------------------
        graph_signals: dict[int, object] = {}
        graph_rank: dict[int, int] = {}
        if strategy.graph_modes and graph_ok:
            t = time.perf_counter()
            prelim = weighted_rrf({k: v for k, v in rankings.items()}, weights)
            seeds = [self.documents[int(it.key)].graph_node for it in prelim[:20]
                     if self.documents[int(it.key)].graph_node]
            raw = self.graph_provider().compute(interp, strategy.graph_modes, seeds)
            for node, s in raw.items():
                i = self.by_node.get(node)
                if i is not None and (allowed is None or i in allowed):
                    graph_signals[i] = s
            ordered_g = sorted(graph_signals, key=lambda i: (-graph_signals[i].score, i))
            graph_rank = {i: r for r, i in enumerate(ordered_g, 1)}
            rankings["graph"] = [(key(i), round(graph_signals[i].score, 6)) for i in ordered_g[:depth]]
            direct = {k for name, lst in rankings.items() if name != "graph" for k, _ in lst}
            graph_only = sum(1 for k, _ in rankings["graph"] if k not in direct)
            stages.append(StageTrace(name="graph_signals", executed=True, candidates=len(rankings["graph"]),
                                     ms=clock("graph", t), detail={"modes": strategy.graph_modes, "seeds": len(seeds),
                                                                   "graph_only_candidates": graph_only,
                                                                   "papers_outside_corpus": len(raw) - len(graph_signals)}))
        elif strategy.graph_modes:
            weights.pop("graph", None)
            stages.append(StageTrace(name="graph_signals", executed=False, reason="no knowledge graph available"))
        else:
            weights.pop("graph", None)

        # Fusion -----------------------------------------------------------------------------
        t = time.perf_counter()
        if strategy.fusion == "combsum_minmax":
            fused = minmax_combsum(rankings, weights)
            stages.append(StageTrace(name="fusion_combsum_minmax", executed=True, candidates=len(fused), ms=clock("fusion", t),
                                     detail={"weights": weights, "lists": {k: len(v) for k, v in rankings.items()}}))
        else:
            fused = weighted_rrf(rankings, weights)
            stages.append(StageTrace(name="fusion_weighted_rrf", executed=True, candidates=len(fused), ms=clock("fusion", t),
                                     detail={"weights": weights, "k": RRF_K, "lists": {k: len(v) for k, v in rankings.items()}}))

        # Rerank ---------------------------------------------------------------------------------
        order = [int(it.key) for it in fused]
        fused_by = {int(it.key): it for it in fused}
        rerank_scores: dict[int, float] = {}
        mixed: dict[int, float] = {}
        before: dict[int, int] = {i: r for r, i in enumerate(order, 1)}
        if strategy.rerank:
            t = time.perf_counter()
            if self.reranker is None:
                fallbacks.append(f"rerank_unavailable:{self.reranker_status.status}")
                stages.append(StageTrace(name="cross_encoder_rerank", executed=False, reason=self.reranker_status.status))
            else:
                head = order[:strategy.rerank_depth]
                scores = self.reranker.score(expanded.original_text if mode == "adaptive" else query,
                                             [self.documents[i].dense_text() for i in head])
                rerank_scores = dict(zip(head, scores))
                if strategy.rerank_method == "interp":
                    a = strategy.rerank_alpha
                    zc, zf = _z([rerank_scores[i] for i in head]), _z([fused_by[i].score for i in head])
                    mixed = {i: a * c + (1 - a) * f for i, c, f in zip(head, zc, zf)}
                    head_sorted = sorted(head, key=lambda i: (-mixed[i], before[i]))
                else:
                    head_sorted = sorted(head, key=lambda i: (-rerank_scores[i], before[i]))
                moved = sum(1 for r, i in enumerate(head_sorted, 1) if before[i] != r)
                order = head_sorted + order[strategy.rerank_depth:]
                stages.append(StageTrace(name="cross_encoder_rerank", executed=True, candidates=len(head),
                                         ms=clock("rerank", t), detail={"model": self.reranker.name, "moved": moved,
                                                                        "depth": strategy.rerank_depth,
                                                                        "method": strategy.rerank_method,
                                                                        **({"alpha": strategy.rerank_alpha}
                                                                           if strategy.rerank_method == "interp" else {})}))
        else:
            stages.append(StageTrace(name="cross_encoder_rerank", executed=False, reason="disabled by strategy"))

        # Results --------------------------------------------------------------------------------
        results: list[RankedResult] = []
        for rank, i in enumerate(order[:limit], 1):
            doc, item = self.documents[i], fused_by[i]
            lists = [n for n in item.contributions]
            direct = [n for n in lists if n != "graph"]
            sh = sparse_all.get(i)
            res = RankedResult(
                doc_id=doc.id, rank=rank,
                score=(round(mixed[i], 6) if i in mixed else round(rerank_scores[i], 6) if i in rerank_scores
                       else round(item.score, 7)),
                score_type=("interpolated" if i in mixed else "cross_encoder_logit" if i in rerank_scores
                            else "combsum_minmax" if strategy.fusion == "combsum_minmax" else "rrf"),
                rrf_score=round(item.score, 7),
                sparse=ListEvidence(rank=sparse_rank.get(i), score=round(sh.score, 6) if sh else None,
                                    in_candidates="sparse" in lists) if "sparse" in weights else None,
                sparse_matches={f: sorted(set(v)) for f, v in (sh.matched.items() if sh else [])},
                dense=ListEvidence(rank=dense_rank.get(i), score=round(dense_scores[i], 6) if dense_scores else None,
                                   in_candidates="dense" in lists) if dense_scores is not None else None,
                identifier_match=i in id_hits,
                graph=ListEvidence(rank=graph_rank.get(i), score=round(graph_signals[i].score, 6) if i in graph_signals else None,
                                   in_candidates="graph" in lists) if "graph" in rankings else None,
                graph_reasons=graph_signals[i].reasons if i in graph_signals else [],
                rerank_score=round(rerank_scores[i], 6) if i in rerank_scores else None,
                rank_before_rerank=before[i] if rerank_scores else None,
                retrieved_by=lists, graph_only=bool(lists) and not direct,
                rrf_contributions=item.contributions, missing_metadata=doc.missing_metadata(),
            )
            res.explanation = _explain(res, self.documents, self.by_node)
            results.append(res)
        timings["total"] = round((time.perf_counter() - t_start) * 1000, 3)
        return RetrievalRun(
            query=query, mode=mode, interpretation=interp, strategy=strategy, expansion=expanded, results=results,
            stages=stages, fallbacks=fallbacks, corpus_size=len(self.documents), timings_ms=timings,
            models={"dense": self.encoder_status.as_dict(), "cross_encoder": self.reranker_status.as_dict(),
                    "sparse": self.sparse.config()},
        )


def _explain(r: RankedResult, docs: list[Document], by_node: dict) -> list[str]:
    out: list[str] = []
    if r.identifier_match:
        out.append("Exact identifier match with the query.")
    if "title_match" in r.retrieved_by:
        out.append("Title equals the query exactly.")
    if "author_match" in r.retrieved_by:
        out.append("Author list includes the requested author.")
    if r.sparse and r.sparse.rank:
        fields = ", ".join(f"{f}: {', '.join(t[:4])}" for f, t in r.sparse_matches.items())
        out.append(f"Lexical (BM25F) rank {r.sparse.rank}, score {r.sparse.score:.2f}" + (f" — matched {fields}" if fields else "") + ".")
    elif r.sparse:
        out.append("No query term occurs in the indexed fields.")
    if r.dense and r.dense.rank:
        out.append(f"Semantic (bi-encoder) rank {r.dense.rank}, cosine {r.dense.score:.3f}.")
    if r.graph_reasons:
        labels = []
        for reason in r.graph_reasons[:3]:
            if reason["signal"] == "citation":
                seed = by_node.get(reason.get("via_node"))
                title = docs[seed].title[:60] if seed is not None else "a top result"
                verb = "Cites" if reason.get("relation") == "cites_top_hit" else "Is cited by"
                labels.append(f"{verb} top result “{title}”")
            elif reason["signal"] == "author":
                labels.append(f"Authored by {reason['via']}")
            else:
                labels.append(f"Shares {reason['signal'].replace('_', ' ')} “{reason['via']}”")
        out.append("Knowledge graph: " + "; ".join(labels) + ".")
    if r.graph_only:
        out.append("Found only through the knowledge graph (no direct text match in the candidate pools).")
    if r.rerank_score is not None and r.rank_before_rerank is not None:
        delta = r.rank_before_rerank - r.rank
        move = f"moved up {delta}" if delta > 0 else (f"moved down {-delta}" if delta < 0 else "kept its position")
        out.append(f"Cross-encoder logit {r.rerank_score:.2f}; {move} (fused rank {r.rank_before_rerank}).")
    if r.missing_metadata:
        out.append("Missing metadata: " + ", ".join(r.missing_metadata) + ".")
    return out
