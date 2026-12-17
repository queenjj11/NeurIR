"""Retrieval stages, fusion, reranking, graph signals and the pipeline, with deterministic fixtures.

``HashingEncoder`` and ``OverlapReranker`` are TEST DOUBLES: they let the pipeline
logic be tested without downloading models. They are never used outside tests,
and real model inference is covered separately in test_neural_inference.py.
"""

import hashlib
import math
import sqlite3

import pytest

from app.adaptive import dense as dense_mod
from app.adaptive import rerank as rerank_mod
from app.adaptive.dense import DenseIndex, EmbeddingCache, EncoderStatus, embed_documents, load_encoder
from app.adaptive.documents import Document
from app.adaptive.evaluation import query_metrics, randomization_test
from app.adaptive.fusion import weighted_rrf
from app.adaptive.pipeline import RetrievalEngine
from app.adaptive.rerank import RerankerStatus, load_reranker
from app.adaptive.service import merge_corpus, paper_identifiers, paper_to_document
from app.adaptive.sparse import BM25FIndex
from app.adaptive.text import analyze
from app.database import init_db
from app.database.connection import connect
from app.graph.builder import GraphBuilder
from app.graph.records import AuthorInput, EntityInput, PaperRecord, PaperRef
from app.schemas import Paper


class HashingEncoder:
    """TEST DOUBLE: normalised hashed bag of stemmed words (not a neural model)."""
    model_id, dimension = "test:hashing-bow", 64

    def __init__(self):
        self.calls = 0

    def encode(self, texts, *, kind):
        self.calls += len(texts)
        out = []
        for t in texts:
            v = [0.0] * self.dimension
            for tok in analyze(t):
                v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.dimension] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class OverlapReranker:
    """TEST DOUBLE: scores a pair by the number of shared stemmed words."""
    name = "test:overlap"

    def score(self, query, texts):
        q = set(analyze(query))
        return [float(len(q & set(analyze(t)))) for t in texts]


def docs():
    return [
        Document(id="d1", title="Graph neural networks for molecules", abstract="We study message passing.", year=2021),
        Document(id="d2", title="A survey of chemistry", abstract="Graph neural networks appear once in this abstract.", year=2015),
        Document(id="d3", title="Protein folding with transformers", abstract="Attention models predict structure.", year=2023),
        Document(id="d4", title="Myocardial infarction outcomes", abstract="Heart attack patients were followed.", year=2019),
        Document(id="d5", title="", abstract="", year=None),  # missing metadata must not crash anything
    ]


# --- sparse ---------------------------------------------------------------------

def test_analyzer_stems_and_drops_stopwords():
    assert analyze("The networks of Networking") == ["network", "network"]
    assert analyze("single-cell RNA-seq") == ["singl", "cell", "singlecel", "rna", "seq", "rnaseq"]


def test_bm25f_title_outweighs_abstract_and_is_deterministic():
    idx = BM25FIndex(docs())
    hits = idx.search({t: 1.0 for t in analyze("graph neural networks")})
    assert [h.index for h in hits[:2]] == [0, 1]  # title match (d1) above abstract-only match (d2)
    assert hits[0].matched["title"] == ["graph", "neural", "network"]
    assert idx.search({t: 1.0 for t in analyze("graph neural networks")}) == hits
    assert idx.search({}) == [] and idx.search({"zzz": 1.0}) == []
    assert [h.index for h in idx.search({"graph": 1.0}, restrict={1})] == [1]


def test_bm25f_matches_hand_computed_score():
    d = [Document(id="a", title="alpha beta", abstract="alpha"), Document(id="b", title="beta", abstract="gamma gamma")]
    idx = BM25FIndex(d, field_weights={"title": 2.0, "abstract": 1.0}, k1=1.2, b=0.75)
    # term "alpha": df=1, N=2 → idf = ln(1 + 1.5/1.5) = ln 2
    pseudo = 2.0 * 1 / (0.25 + 0.75 * 2 / 1.5) + 1.0 * 1 / (0.25 + 0.75 * 1 / 1.5)
    expected = math.log(2) * pseudo / (1.2 + pseudo)
    assert idx.score_terms({"alpha": 1.0})[0].score == pytest.approx(expected)
    assert idx.score_terms({"alpha": 0.5})[0].score == pytest.approx(expected / 2)  # query-term weights scale linearly


# --- fusion ---------------------------------------------------------------------

def test_weighted_rrf_arithmetic_and_ties():
    fused = weighted_rrf({"a": [("x", 9.0), ("y", 1.0)], "b": [("y", 0.9)]}, {"a": 1.0, "b": 0.5}, k=60)
    by = {f.key: f for f in fused}
    assert by["x"].score == pytest.approx(1 / 61)
    assert by["y"].score == pytest.approx(1 / 62 + 0.5 / 61)
    assert by["y"].contributions["b"] == {"rank": 1, "score": 0.9, "weight": 0.5, "contribution": round(0.5 / 61, 7)}
    tie = weighted_rrf({"a": [("p", 1.0)], "b": [("q", 1.0)]}, {"a": 1.0, "b": 1.0})
    assert [f.key for f in tie] == ["p", "q"]  # deterministic tie-break
    assert weighted_rrf({"a": [("p", 1.0)]}, {"a": 0.0}) == []


def test_graph_weight_cannot_outrank_strong_direct_evidence():
    from app.adaptive.router import GRAPH_WEIGHT_TARGETED
    direct = [(f"d{i}", 1.0) for i in range(10)]
    fused = weighted_rrf({"sparse": direct, "dense": direct, "graph": [("g", 1.0)]},
                         {"sparse": 1.0, "dense": 1.0, "graph": GRAPH_WEIGHT_TARGETED})
    assert [f.key for f in fused][:10] == [k for k, _ in direct]


# --- dense ----------------------------------------------------------------------

def test_dense_index_and_cache_round_trip():
    conn = sqlite3.connect(":memory:")
    conn.execute(EmbeddingCache.DDL)
    cache, enc = EmbeddingCache(conn), HashingEncoder()
    texts = [d.dense_text() for d in docs()]
    first = embed_documents(enc, texts, cache)
    assert cache.misses == 5 and enc.calls == 5
    again = embed_documents(enc, texts, cache)
    assert cache.hits == 5 and enc.calls == 5  # nothing re-encoded
    assert all(x == pytest.approx(y, abs=1e-6) for x, y in zip(again, first))  # float32 round trip
    index = DenseIndex(first)
    q = enc.encode(["heart attack patients"], kind="query")[0]
    assert index.search(q, k=1)[0][0] == 3
    assert len(index.search(q, k=50)) == 5


def test_encoder_and_reranker_failures_are_reported_not_faked(monkeypatch):
    assert load_encoder()[1].status == "disabled_by_configuration"  # conftest disables models
    assert load_reranker()[1].status == "disabled_by_configuration"
    monkeypatch.setenv("NEURIR_DENSE_ENABLED", "auto")
    monkeypatch.setenv("NEURIR_CROSS_ENCODER_ENABLED", "auto")
    monkeypatch.setattr(dense_mod, "_FAILED", {})
    monkeypatch.setattr(rerank_mod, "_FAILED", {})

    def boom(*a, **k):
        raise OSError("weights not found")

    def missing(*a, **k):
        raise ImportError("no sentence_transformers")
    monkeypatch.setattr(dense_mod, "_load_sentence_transformer", missing)
    monkeypatch.setattr(rerank_mod, "_load", boom)
    enc, status = load_encoder(model="any/model")
    assert enc is None and status.status == "sentence_transformers_not_installed" and not status.available
    rr, status = load_reranker(model="any/model")
    assert rr is None and status.status == "model_load_failed:OSError"
    assert load_encoder(provider="mystery")[1].status == "unsupported_provider:mystery"


# --- pipeline -------------------------------------------------------------------

def engine(**kw):
    enc = kw.pop("encoder", HashingEncoder())
    return RetrievalEngine(docs(), encoder=enc, encoder_status=EncoderStatus(enc is not None, "active", model_id="test"),
                           **kw)


def test_fixed_modes_and_explanations():
    e = engine(reranker=OverlapReranker(), reranker_status=RerankerStatus(True, "active", "test"))
    run = e.run("graph neural networks", mode="hybrid", limit=3)
    top = run.results[0]
    assert top.doc_id == "d1" and top.score_type == "rrf"
    assert top.sparse.rank == 1 and top.dense.rank is not None and set(top.retrieved_by) == {"sparse", "dense"}
    assert any("BM25F" in x for x in top.explanation)
    rr = e.run("heart attack patients", mode="hybrid_rerank", limit=3)
    assert rr.results[0].doc_id == "d4" and rr.results[0].score_type == "cross_encoder_logit"
    assert rr.results[0].rank_before_rerank is not None
    assert [s.name for s in rr.stages if s.executed][-1] == "cross_encoder_rerank"


def test_fallbacks_when_models_missing():
    e = RetrievalEngine(docs())
    run = e.run("graph neural networks", mode="adaptive", graph=True)
    assert "dense_unavailable:not_configured" in run.fallbacks
    assert not any(f.startswith("rerank_unavailable") for f in run.fallbacks)  # adaptive does not rerank by default
    assert "rerank_unavailable:not_configured" in e.run("graph neural networks", mode="adaptive", rerank=True).fallbacks
    assert "graph_requested_but_no_graph_available" in run.fallbacks
    assert run.results[0].doc_id == "d1" and run.results[0].dense is None
    dense_only = e.run("graph neural networks", mode="dense")
    assert "dense_only_plan_fell_back_to_sparse" in dense_only.fallbacks and dense_only.results


def test_temporal_filter_and_empty_filter_fallback():
    e = engine()
    run = e.run("recent graph neural networks", mode="adaptive", reference_year=2023)
    assert {r.doc_id for r in run.results} <= {"d1", "d3"}  # 2021–2023 only; unknown years excluded
    run = e.run("graph neural networks since 2040", mode="adaptive")
    assert any(f.startswith("temporal_filter_2040") for f in run.fallbacks) and run.results


def test_identifier_lookup():
    d = docs()
    d[3].identifiers = {"doi": "10.1000/mi"}
    e = RetrievalEngine(d)
    run = e.run("10.1000/MI", mode="adaptive")
    assert run.strategy.name == "identifier_lookup" and run.results[0].doc_id == "d4" and run.results[0].identifier_match


def test_determinism_and_missing_metadata():
    a = engine().run("graph neural networks for molecules", limit=5)
    b = engine().run("graph neural networks for molecules", limit=5)
    assert [(r.doc_id, r.score) for r in a.results] == [(r.doc_id, r.score) for r in b.results]
    run = engine().run("zzzz qqqq", mode="hybrid", limit=5)  # no lexical match at all: dense still ranks
    assert len(run.results) == 5
    assert any(r.missing_metadata == ["title", "abstract", "year"] for r in run.results)


# --- knowledge graph ---------------------------------------------------------------

@pytest.fixture
def graph_engine(tmp_path):
    path = str(tmp_path / "g.db")
    init_db(path)
    conn = connect(path)
    b = GraphBuilder(conn)
    corpus = [
        ("p1", "Graph neural networks for molecules", "Message passing on molecular graphs.", ["Drug Discovery"], ["p3"], "Ann Lee"),
        ("p2", "Chemistry survey", "An overview of synthesis.", ["Drug Discovery"], [], "Bo Chen"),
        ("p3", "Spectral graph theory", "Eigenvalues of Laplacians.", [], [], "Cy Diaz"),
        ("p4", "Protein folding", "Structure prediction.", ["Proteins"], [], "Ann Lee"),
        ("p5", "Unrelated poetry", "Sonnets.", [], [], "Dee Eve"),
    ]
    for pid, title, abstract, concepts, refs, author in corpus:
        b.ingest(PaperRecord(source="test", source_record_id=pid, title=title, abstract=abstract,
                             identifiers={"testid": pid}, authors=[AuthorInput(name=author)],
                             concepts=[EntityInput(name=c, evidence_type="source_metadata") for c in concepts],
                             methodologies=[EntityInput(name="Graph neural network", evidence_type="asserted")]
                             if pid == "p5" else [],
                             references=[PaperRef(identifiers={"testid": r}) for r in refs]))
    conn.commit()
    node = {v: f"paper:{p}" for p, v in conn.execute("SELECT paper_id, value FROM paper_identifiers WHERE scheme='testid'")}
    documents = [Document(id=pid, title=t, abstract=a, graph_node=node[pid]) for pid, t, a, *_ in corpus]
    yield RetrievalEngine(documents, graph_conn=conn), conn
    conn.close()


def test_graph_signals_promote_but_do_not_dominate(graph_engine, monkeypatch):
    e, _ = graph_engine
    default = e.run("message passing on molecular graphs", mode="adaptive", graph=True, limit=5)
    assert default.strategy.graph_modes == [] and "graph" not in default.strategy.weights  # background lists off by default
    import app.adaptive.router as router
    monkeypatch.setattr(router, "GRAPH_WEIGHT_BACKGROUND", 0.25)  # the mechanism stays available and bounded
    # The bound documented in router.py (a graph-only paper cannot outrank direct evidence) is an RRF
    # property; background lists are off by default, so this exercises them under RRF explicitly.
    run = e.run("message passing on molecular graphs", mode="adaptive", graph=True, limit=5, fusion="rrf")
    assert run.strategy.graph_modes == ["concept", "citation"]
    by = {r.doc_id: r for r in run.results}
    # p3 matches the text (sparse rank 2) and is cited by the top hit: graph evidence may break
    # that near-tie, so the two direct matches share the top two places in either order.
    assert {r.doc_id for r in run.results[:2]} == {"p1", "p3"}
    assert by["p3"].sparse.rank == 2 and any(g["signal"] == "citation" for g in by["p3"].graph_reasons)
    # p2 has no text match; it arrives only through the shared, specific concept, is labelled so,
    # and stays below every direct match.
    assert by["p2"].graph_only and by["p2"].sparse.rank is None
    assert any("only through the knowledge graph" in x for x in by["p2"].explanation)
    assert by["p2"].rank > max(r.rank for r in run.results if r.sparse and r.sparse.rank)
    no_graph = e.run("message passing on molecular graphs", mode="adaptive", graph=False, limit=5)
    assert "p2" not in {r.doc_id for r in no_graph.results}


def test_entity_anchor_signal(graph_engine):
    e, _ = graph_engine
    run = e.run("graph neural networks", mode="adaptive", graph=True, limit=5)
    assert run.strategy.name == "structured" and run.strategy.graph_modes == ["entity_anchor"]
    by = {r.doc_id: r for r in run.results}
    assert by["p5"].graph_only and by["p5"].graph_reasons[0]["via"] == "Graph neural network"
    assert run.results[0].doc_id == "p1"


def test_author_signal_and_graph_concept_expansion(graph_engine):
    e, conn = graph_engine
    run = e.run("papers by Ann Lee on protein folding", mode="adaptive", graph=True, limit=5)
    assert run.strategy.name == "author"
    author_hits = {r.doc_id for r in run.results if any(g["signal"] == "author" for g in r.graph_reasons)}
    assert author_hits == {"p1", "p4"}


# --- live corpus assembly ----------------------------------------------------------

def test_merge_corpus_deduplicates_by_identifier_never_title():
    live = [
        Paper(id="arxiv:2101.00001v2", title="Same", source="arXiv", url="http://arxiv.org/abs/2101.00001v2",
              doi="10.48550/arXiv.2101.00001", external_ids={"arxiv": "2101.00001v2"}),
        Paper(id="crossref:x", title="Same", source="Crossref", url="https://doi.org/10.1000/A", doi="10.1000/a"),
        Paper(id="pmc:1", title="Same", source="Europe PMC", url="https://europepmc.org/articles/PMC9",
              external_ids={"pmcid": "PMC9"}),
        Paper(id="crossref:y", title="Other", source="Crossref", url="https://doi.org/10.1000/a", doi="10.1000/A"),
    ]
    assert paper_identifiers(live[0]) == {"arxiv": "2101.00001"}
    local = [Document(id="graph:g1", title="Stored", identifiers={"pmcid": "PMC9"}, graph_node="paper:g1",
                      concepts=["Proteins"], origin="local_graph"),
             Document(id="graph:g2", title="Only stored", identifiers={"doi": "10.9/z"}, graph_node="paper:g2",
                      origin="local_graph")]
    merged, stats = merge_corpus([paper_to_document(p) for p in live], local)
    ids = [d.id for d in merged]
    assert ids == ["arxiv:2101.00001v2", "crossref:x", "pmc:1", "graph:g2"]  # equal titles are NOT merged
    assert stats["live_duplicates"] == 1 and stats["live_matched_to_graph"] == 1
    assert merged[2].graph_node == "paper:g1" and merged[2].concepts == ["Proteins"] and merged[2].origin == "live+graph"


# --- metrics -------------------------------------------------------------------------

def test_metrics_match_hand_computation():
    m = query_metrics(["a", "x", "b"], {"a": 1, "b": 2, "c": 1}, k_values=(3,))
    ideal = 2 + 1 / math.log2(3) + 1 / math.log2(4)
    assert m["ndcg@3"] == pytest.approx((1 + 2 / math.log2(4)) / ideal)
    assert m["recall@3"] == pytest.approx(2 / 3) and m["p@3"] == pytest.approx(2 / 3)
    assert m["mrr@10"] == 1.0 and m["map@100"] == pytest.approx((1 + 2 / 3) / 3)
    assert query_metrics(["x", "a"], {"a": 1})["mrr@10"] == 0.5
    with pytest.raises(ValueError):
        query_metrics(["a"], {"a": 0})
    assert randomization_test([0.5] * 30, [0.5] * 30) == 1.0
    assert randomization_test([1.0] * 30, [0.0] * 30) < 0.001


def test_adaptive_fusion_default_by_strategy():
    """CombSUM for text-driven strategies (validated in Phase 3.2); RRF where a binary lookup list carries the order."""
    from app.adaptive.router import LOOKUP_STRATEGIES
    docs = [Document(id=f"p{i}", title=f"paper {i} on graph learning", abstract="alpha beta") for i in range(6)]
    e = RetrievalEngine(docs, encoder=HashingEncoder())
    text = e.run("graph learning for molecules", mode="adaptive", limit=3)
    assert text.strategy.name not in LOOKUP_STRATEGIES and text.strategy.fusion == "combsum_minmax"
    assert all(r.score_type == "combsum_minmax" for r in text.results)
    doi = e.run("10.1000/xyz.123", mode="adaptive", limit=3)
    assert doi.strategy.name == "identifier_lookup" and doi.strategy.fusion == "rrf"
    assert e.run("graph learning", mode="hybrid", limit=3).strategy.fusion == "rrf"  # baseline control unchanged
