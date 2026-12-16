"""Phase 3.1: routing precision fixes, exact-title lookup, ANN index, fusion/rerank experiment functions.

All tests here use test doubles or random vectors (no model inference). ANN tests are
skipped when hnswlib is not installed (it is optional, in requirements-neural.txt)."""

import random
import sys
from pathlib import Path

import pytest

from app.adaptive.documents import Document
from app.adaptive.pipeline import RetrievalEngine, title_key
from app.adaptive.router import select_strategy
from app.adaptive.understanding import interpret
from test_adaptive_retrieval import HashingEncoder, OverlapReranker

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "eval" / "benchmark"))


# --- understanding precision (regressions found by the routing suite) -------------------------
@pytest.mark.parametrize("claim", [
    "Genes regulated by Esrrb transcription factor are sensitive to Mbd3 function.",
    "MafA ubiquitination decreases the recruitment of coavtivator P/CAF by MafA.",
    "Smc5/6 engagment drives the activation of SUMO E3 ligase Mms21 by ATP-dependent remolding.",
    "Rapid up-regulation of interferon-induced genes increases survival of neurons infected by West Nile virus.",
    "PPAR-RXRs can be activated by PPAR ligands.",
])
def test_gene_and_protein_names_are_not_authors(claim):
    i = interpret(claim, reference_year=2026)
    assert i.authors == [] and i.intent != "author"


@pytest.mark.parametrize("query,author", [
    ("papers by R. Jaenisch", "R. Jaenisch"), ("work by Geoffrey Hinton on capsules", "Geoffrey Hinton"),
    ("D. Grobbee et al.", "D. Grobbee"), ("Kazi et al. global disability", "Kazi"),
    ("deep learning by Yann LeCun", "Yann LeCun"),
])
def test_person_names_are_still_authors(query, author):
    i = interpret(query, reference_year=2026)
    assert author in i.authors and i.intent == "author"


@pytest.mark.parametrize("text", ["New drugs for tuberculosis often do not penetrate lesions.",
                                  "current or remote uses of ADHD medications increase cardiovascular risk",
                                  "Emerging functional cross-talk between Keap1 and mitochondria"])
def test_bare_new_current_emerging_are_not_recency(text):
    i = interpret(text, reference_year=2026)
    assert i.temporal is None and i.intent != "recent"


def test_recency_words_still_detected():
    for q in ("recent advances in CAR-T therapy", "latest research on long COVID", "newest methods for protein folding"):
        assert interpret(q, reference_year=2026).temporal.recency


def test_year_inside_long_statement_is_not_a_filter():
    i = interpret("32% of liver transplantation programs required patients to discontinue methadone treatment in 2001.",
                  reference_year=2026)
    assert i.temporal is None and "year_in_statement_not_used_as_filter" in i.ambiguity
    assert "2001" in i.retrieval_text
    short = interpret("methadone liver transplantation in 2001", reference_year=2026)
    assert short.temporal.year_from == short.temporal.year_to == 2001
    cue = interpret("papers on methadone treatment policy in liver transplantation programs published in 2001 and later",
                    reference_year=2026)
    assert cue.temporal.year_from == 2001


def test_quoted_title_does_not_trigger_author_or_recency():
    i = interpret('"CD200R/CD200 Inhibits Osteoclastogenesis: New Mechanism of Osteoclast Control by Mesenchymal Stem Cells"')
    assert i.authors == [] and i.temporal is None and i.intent == "known_item"


def test_mechanism_question_is_not_methodology():
    assert interpret("how does folate deficiency affect homocysteine levels?").intent != "methodology"
    assert interpret("how to quantify homocysteine in plasma").intent == "methodology"


# --- exact title lookup ---------------------------------------------------------------------------
def _docs():
    return [Document(id="t1", title="Birth weight and mammographic density among postmenopausal women in Sweden.",
                     abstract="We studied birth weight and breast density."),
            Document(id="t2", title="Mammographic density and breast cancer risk", abstract="Density predicts risk."),
            Document(id="t3", title="Soil erosion", abstract="Sediment in alpine catchments.")]


def test_title_key_normalises_and_ignores_short_titles():
    assert title_key("Birth weight and mammographic density.") == title_key('"birth WEIGHT and mammographic density"')
    assert title_key("Soil erosion") is None and title_key(None) is None


def test_exact_title_query_is_routed_known_item_and_ranked_first():
    e = RetrievalEngine(_docs(), encoder=HashingEncoder(), reranker=OverlapReranker())
    run = e.run("birth weight and mammographic density among postmenopausal women in sweden", mode="adaptive", limit=3)
    assert run.strategy.name == "known_item" and "known_item:exact_title_match" in run.interpretation.rules_fired
    assert run.results[0].doc_id == "t1" and "title_match" in run.results[0].retrieved_by
    assert "Title equals the query exactly." in run.results[0].explanation
    other = e.run("mammographic density in postmenopausal women", mode="adaptive", limit=3)
    assert "known_item:exact_title_match" not in other.interpretation.rules_fired


def test_short_query_never_matches_short_titles():
    e = RetrievalEngine(_docs(), encoder=HashingEncoder())
    assert not any(s.name == "title_match" for s in e.run("soil erosion", mode="adaptive").stages)


# --- reranking order --------------------------------------------------------------------------------
class FixedReranker:
    name = "fixed"

    def __init__(self, scores):
        self.scores = scores

    def score(self, query, texts):
        return [self.scores[t.split(".")[0]] for t in texts]


def test_rerank_sorts_by_logit_descending_and_breaks_ties_by_fused_rank():
    docs = [Document(id=f"d{i}", title=f"T{i}", abstract="shared words alpha beta") for i in range(4)]
    rr = FixedReranker({"T0": 1.0, "T1": 3.0, "T2": 3.0, "T3": -2.0})
    e = RetrievalEngine(docs, encoder=HashingEncoder(), reranker=rr)
    run = e.run("alpha beta", mode="hybrid_rerank", limit=4)
    by_rank = [r.doc_id for r in run.results]
    assert by_rank[-1] == "d3" and set(by_rank[:2]) == {"d1", "d2"}
    first, second = run.results[0], run.results[1]
    assert first.rerank_score == second.rerank_score == 3.0
    assert first.rank_before_rerank < second.rank_before_rerank  # tie → earlier fused rank wins
    assert all(r.score_type == "cross_encoder_logit" for r in run.results)


# --- experiment functions (eval/benchmark/experiments.py) -------------------------------------------
def test_rrf_is_deterministic_and_weighted():
    from experiments import rrf
    lists = {"sparse": [["a", 9], ["b", 5], ["c", 1]], "dense": [["b", .9], ["c", .8], ["d", .1]]}
    out = rrf(lists, {"sparse": 1, "dense": 1}, k=60)
    assert [d for d, _ in out][:2] == ["b", "c"]
    assert out == rrf(lists, {"sparse": 1, "dense": 1}, k=60)
    assert [d for d, _ in rrf(lists, {"sparse": 1, "dense": 0}, k=60)] == ["a", "b", "c"]
    assert rrf(lists, {"sparse": 1, "dense": 1}, k=60, depth=1)[0][0] in {"a", "b"}


def test_score_fusion_and_rerank_modes():
    from experiments import norm_fusion, rerank
    lists = {"sparse": [["a", 10.0], ["b", 0.0]], "dense": [["b", 0.9], ["a", 0.1]]}
    assert {d for d, _ in norm_fusion(lists, {"sparse": 1, "dense": 1})} == {"a", "b"}
    order = [("a", 0.03), ("b", 0.02), ("c", 0.01), ("d", 0.005)]
    ce = {"a": -1.0, "b": 5.0, "c": 0.0, "d": 9.0}
    assert rerank(order, ce, depth=3, method="replace") == ["b", "c", "a", "d"]  # d stays below the head
    assert rerank(order, ce, depth=3, method="interp", alpha=0.0) == ["a", "b", "c", "d"]  # alpha 0 = fused order
    assert rerank(order, ce, depth=3, method="interp", alpha=1.0) == ["b", "c", "a", "d"]
    assert rerank(order, ce, depth=3, method="rrf")[:1] == ["b"]
    with pytest.raises(KeyError):
        rerank(order, {"a": 1.0}, depth=3)


def _require_ann():
    from app.adaptive.ann import ann_available
    if not ann_available()[0]:
        pytest.skip("hnswlib not installed (optional)")


# --- ANN index -----------------------------------------------------------------------------------------
def _vectors(n, dim=32, seed=0):
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(seed)
    m = rng.standard_normal((n, dim)).astype("float32")
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def test_hnsw_matches_exact_search():
    _require_ann()
    import numpy as np
    from app.adaptive.ann import HnswIndex
    m = _vectors(2000)
    ids = [f"doc{i}" for i in range(len(m))]
    idx = HnswIndex.build(m, ids, model_id="m")
    overlap = []
    for q in _vectors(50, seed=1):
        exact = {ids[i] for i in np.argsort(-(m @ q))[:10]}
        overlap.append(len(exact & {d for d, _ in idx.search(q, 10)}) / 10)
    assert sum(overlap) / len(overlap) >= 0.95
    d, s = idx.search(m[7], 1)[0]
    assert d == "doc7" and s == pytest.approx(1.0, abs=1e-5)


def test_hnsw_add_remove_compact_and_persist(tmp_path):
    _require_ann()
    from app.adaptive.ann import HnswIndex
    m = _vectors(300)
    ids = [f"d{i}" for i in range(300)]
    idx = HnswIndex.build(m[:200], ids[:200], model_id="m")
    idx.add(m[200:], ids[200:])
    assert idx.size == 300 and idx.search(m[250], 1)[0][0] == "d250"
    with pytest.raises(ValueError):
        idx.add(m[:1], ["d0"])  # duplicates are refused
    assert idx.remove(["d250", "d251", "missing"]) == 2
    assert "d250" not in {d for d, _ in idx.search(m[250], 20)} and idx.size == 298
    idx.save(tmp_path)
    loaded, why = HnswIndex.load(tmp_path, model_id="m", doc_ids=[i for i in ids if i not in ("d250", "d251")])
    assert why == "loaded" and loaded.size == 298
    assert [d for d, _ in loaded.search(m[10], 5)] == [d for d, _ in idx.search(m[10], 5)]
    assert HnswIndex.load(tmp_path, model_id="other")[1] == "model_mismatch"
    assert HnswIndex.load(tmp_path, model_id="m", doc_ids=ids)[1] == "corpus_mismatch"
    assert HnswIndex.load(tmp_path / "none", model_id="m")[1] == "no_saved_index"
    idx.remove([f"d{i}" for i in range(40)])
    assert idx.needs_compaction()
    idx.compact()
    assert not idx.removed and idx.size == 258 and idx.search(m[100], 1)[0][0] == "d100"


def test_engine_hnsw_results_match_exact_engine(tmp_path):
    _require_ann()
    docs = [Document(id=f"p{i}", title=f"paper {i} about topic {i % 7}", abstract=f"words {i % 5} and {i % 3}",
                     year=2015 + i % 10) for i in range(120)]
    exact = RetrievalEngine(docs, encoder=HashingEncoder(), dense_index_kind="exact")
    ann = RetrievalEngine(docs, encoder=HashingEncoder(), dense_index_kind="hnsw", ann_dir=str(tmp_path))
    a = exact.run("topic 3 words", mode="dense", limit=10)
    b = ann.run("topic 3 words", mode="dense", limit=10)
    # The hashing test encoder produces many exactly tied cosines, and exact search and HNSW may break
    # ties differently, so compare the ranked score sequence; on these 120 documents they must agree.
    assert [r.dense.score for r in a.results] == pytest.approx([r.dense.score for r in b.results], abs=1e-5)
    assert a.results[0].dense.score == pytest.approx(b.results[0].dense.score, abs=1e-5)
    stage = next(s for s in b.stages if s.name == "dense_biencoder")
    assert stage.detail["index"] == "hnsw" and ann.ann_status.startswith("hnsw_built")
    again = RetrievalEngine(docs, encoder=HashingEncoder(), dense_index_kind="hnsw", ann_dir=str(tmp_path))
    again.dense_index()
    assert again.ann_status == "hnsw_loaded"  # persisted index reused
    filtered = ann.run("topic 3 words since 2020", mode="adaptive", limit=5)  # year filter → exact path
    assert all(s.detail.get("index") != "hnsw" for s in filtered.stages if s.name == "dense_biencoder")


def test_engine_falls_back_to_exact_without_ann_library(monkeypatch):
    import app.adaptive.pipeline as pipeline
    monkeypatch.setattr(pipeline, "ann_available", lambda: (False, "hnswlib_not_installed"))
    docs = [Document(id=f"p{i}", title=f"paper {i}", abstract="alpha beta" if i % 2 else "gamma") for i in range(20)]
    e = RetrievalEngine(docs, encoder=HashingEncoder(), dense_index_kind="hnsw")
    run = e.run("alpha beta", mode="dense", limit=5)
    assert e.ann is None and run.results
    assert "ann_unavailable_used_exact:hnswlib_not_installed" in run.fallbacks
    auto = RetrievalEngine(docs, encoder=HashingEncoder(), dense_index_kind="auto")
    auto.dense_index()
    assert auto.ann_status.startswith("exact_below_")


# --- Phase 3.1 frozen defaults: no default reranking, optional interp rerank and CombSUM fusion -------------
def test_adaptive_strategies_do_not_rerank_by_default():
    for q in ("graph neural networks", "what is attention in transformers?", "BERT vs GPT for classification",
              "papers by Geoffrey Hinton", "ResNet on ImageNet", "doi:10.1000/x"):
        assert select_strategy(interpret(q, reference_year=2026)).rerank is False, q


def test_interp_rerank_mixes_logit_and_fused_score():
    docs = [Document(id=f"d{i}", title=f"T{i}", abstract="shared words alpha beta") for i in range(4)]
    rr = FixedReranker({"T0": 1.0, "T1": 3.0, "T2": 3.0, "T3": -2.0})
    e = RetrievalEngine(docs, encoder=HashingEncoder(), reranker=rr)
    base = [r.doc_id for r in e.run("alpha beta", mode="hybrid", limit=4).results]
    zero = e.run("alpha beta", mode="hybrid_rerank", rerank_method="interp", rerank_alpha=0.0, limit=4)
    assert [r.doc_id for r in zero.results] == base  # alpha 0 keeps the fused order
    one = e.run("alpha beta", mode="hybrid_rerank", rerank_method="interp", rerank_alpha=1.0, limit=4)
    assert one.results[-1].doc_id == "d3" and all(r.score_type == "interpolated" for r in one.results)
    assert all(r.rerank_score is not None for r in one.results)  # the raw logit stays visible
    st = next(s for s in one.stages if s.name == "cross_encoder_rerank")
    assert st.detail["method"] == "interp" and st.detail["alpha"] == 1.0


def test_minmax_combsum_fusion():
    from app.adaptive.fusion import minmax_combsum
    out = minmax_combsum({"sparse": [("a", 10.0), ("b", 5.0), ("c", 0.0)], "dense": [("c", 0.9), ("b", 0.8), ("a", 0.1)]},
                         {"sparse": 1.0, "dense": 1.0})
    scores = {it.key: round(it.score, 4) for it in out}
    assert scores == {"a": 1.0, "b": round(0.5 + 0.7 / 0.8, 4), "c": 1.0}
    assert out[0].key == "b"
    assert [it.key for it in out[1:]] == ["a", "c"]  # tie → best single rank, then key
    docs = [Document(id=f"p{i}", title=f"paper {i}", abstract="alpha beta" if i % 2 else "gamma") for i in range(10)]
    run = RetrievalEngine(docs, encoder=HashingEncoder()).run("alpha", mode="hybrid", fusion="combsum_minmax", limit=3)
    assert any(s.name == "fusion_combsum_minmax" for s in run.stages)
    assert all(r.score_type == "combsum_minmax" for r in run.results)


def test_author_lookup_promotes_the_authors_papers():
    docs = [Document(id="a1", title="Stem cell reprogramming", abstract="Pluripotency factors.", authors=["R. Jaenisch", "K. Hochedlinger"], year=2006),
            Document(id="a2", title="Chromatin and imprinting", abstract="DNA methylation.", authors=["Rudolf Jaenisch"], year=2010),
            Document(id="a3", title="Reprogramming review", abstract="Pluripotency factors and stem cell reprogramming.", authors=["S. Yamanaka"], year=2012),
            Document(id="a4", title="Unrelated", abstract="Soil.", authors=["T. Jaenisch"], year=2015)]
    e = RetrievalEngine(docs, encoder=HashingEncoder())
    run = e.run("papers by R. Jaenisch", mode="adaptive", limit=4)
    assert [r.doc_id for r in run.results[:2]] == ["a2", "a1"]  # both R. Jaenisch papers, newest first; T. Jaenisch excluded
    assert "author_match" in run.results[0].retrieved_by and "a4" not in [r.doc_id for r in run.results[:2]]
    topic = e.run("Jaenisch et al. stem cell reprogramming", mode="adaptive", limit=4)
    assert topic.results[0].doc_id == "a1"  # surname only: author list plus topic words
    assert any(s.name == "author_match" for s in topic.stages)
    assert not any(s.name == "author_match" for s in e.run("stem cell reprogramming", mode="adaptive").stages)
